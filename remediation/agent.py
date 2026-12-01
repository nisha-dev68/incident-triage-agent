"""
Remediation Agent — the third agent in the Incident Triage pipeline.

Reads IncidentEvents and Diagnoses, proposes fixes as GitHub PR comments,
and sends alerts to Slack/Discord. Requires human approval before any
destructive action (auto-merge is disabled by default).

Input:  watcher/message_bus.jsonl   (IncidentEvent JSONL)
        analyst/diagnoses.jsonl      (Diagnosis JSONL)
Output: remediation/actions.jsonl   (RemediationAction JSONL)
"""

import json
import logging
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.models import IncidentEvent, Diagnosis, RemediationAction, utc_now_iso

# ---- Configuration -------------------------------------------------------

MESSAGE_BUS = Path("watcher/message_bus.jsonl")
DIAGNOSES_BUS = Path("analyst/diagnoses.jsonl")
ACTIONS_BUS = Path("remediation/actions.jsonl")

POLL_INTERVAL = 5.0

# GitHub / Slack configuration (from env)
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "")
GITHUB_REPO = os.getenv("GITHUB_REPO", "")
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "")

# Safety controls
ALLOW_AUTO_MERGE = os.getenv("ALLOW_AUTO_MERGE", "false").lower() == "true"
MAX_TOKEN_BUDGET_PER_INCIDENT = float(os.getenv("MAX_TOKEN_BUDGET_PER_INCIDENT", "0.50"))

# ---- Logging -------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("remediation.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("remediation")


# ---- Helpers -------------------------------------------------------------

def _read_new_items(bus_file: Path, position: int) -> tuple[list[dict], int]:
    """Read new JSONL lines since `position`."""
    if not bus_file.exists():
        return [], 0
    size = bus_file.stat().st_size
    if size <= position:
        return [], size
    with open(bus_file, "r") as f:
        f.seek(position)
        lines = f.readlines()
    items = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except json.JSONDecodeError:
            logger.warning(f"Skipping malformed line: {line[:80]}")
    return items, size


def _emit_action(action: RemediationAction) -> None:
    ACTIONS_BUS.parent.mkdir(parents=True, exist_ok=True)
    with open(ACTIONS_BUS, "a") as f:
        f.write(action.to_json() + "\n")
    logger.info(
        f"[Remediation] Action emitted: {action.incident_id} | "
        f"{action.action_type} | approval={action.requires_approval}"
    )


# ---- GitHub integration --------------------------------------------------

def post_github_pr_comment(diagnosis: Diagnosis) -> str | None:
    """Post a PR comment with the diagnosis and suggested fix."""
    if not GITHUB_TOKEN or not GITHUB_REPO:
        logger.debug("GitHub not configured — skipping PR comment")
        return None

    try:
        import requests

        # Find an open PR related to this incident (simplified: latest PR)
        url = f"https://api.github.com/repos/{GITHUB_REPO}/pulls"
        headers = {
            "Authorization": f"token {GITHUB_TOKEN}",
            "Accept": "application/vnd.github.v3+json",
        }

        # Get open PRs
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code != 200:
            logger.error(f"GitHub PR list failed: {resp.status_code}")
            return None

        prs = resp.json()
        if not prs:
            logger.warning("No open PRs found — creating issue instead")
            # Create an issue instead
            issue_body = _build_pr_body(diagnosis)
            resp = requests.post(
                f"https://api.github.com/repos/{GITHUB_REPO}/issues",
                headers=headers,
                json={"title": f"Incident {diagnosis.incident_id}: {diagnosis.root_cause[:80]}", "body": issue_body},
                timeout=10,
            )
            if resp.status_code in (200, 201):
                issue = resp.json()
                return issue["html_url"]
            return None

        pr = prs[0]  # Use first open PR for demo
        pr_number = pr["number"]

        body = _build_pr_body(diagnosis)
        resp = requests.post(
            f"https://api.github.com/repos/{GITHUB_REPO}/issues/{pr_number}/comments",
            headers=headers,
            json={"body": body},
            timeout=10,
        )

        if resp.status_code in (200, 201):
            comment = resp.json()
            return comment["html_url"]
        else:
            logger.error(f"GitHub comment failed: {resp.status_code} {resp.text}")
            return None

    except ImportError:
        logger.debug("requests not installed — skipping PR comment")
        return None
    except Exception as exc:
        logger.error(f"GitHub error: {exc}")
        return None


def _build_pr_body(diagnosis: Diagnosis) -> str:
    """Build a well-formatted GitHub PR comment body."""
    lines = [
        f"## 🤖 Incident Triage — {diagnosis.incident_id}",
        "",
        f"**Diagnosed at:** {diagnosis.diagnosed_at}",
        f"**Confidence:** {diagnosis.confidence:.0%}",
        f"**Risk Level:** {diagnosis.risk_level}",
        f"**Estimated Token Cost:** ${diagnosis.estimated_cost_usd:.4f}",
        "",
        "### Root Cause",
        diagnosis.root_cause,
        "",
        "### Suggested Fix",
        diagnosis.suggested_fix or "No fix suggested — review evidence manually.",
        "",
        "### Evidence",
    ]
    for ev in diagnosis.evidence:
        lines.append(
            f"- **{ev.get('source', 'unknown')}**: {ev.get('title', '')} "
            f"(relevance {ev.get('score', 0):.0%})"
        )
        lines.append(f"  > {ev.get('content', '')[:200]}")
    lines.extend(
        [
            "",
            "---",
            "*This comment was generated by the Autonomous Incident & FinOps Triage Agent.*",
            "*Review and approve before merging any suggested changes.*",
        ]
    )
    return "\n".join(lines)


# ---- Slack / Discord integration -----------------------------------------

def post_slack_alert(diagnosis: Diagnosis, action_url: str | None = None) -> bool:
    """Send an alert to Slack via webhook."""
    if not SLACK_WEBHOOK_URL:
        logger.debug("Slack webhook not configured — skipping alert")
        return False

    try:
        import requests

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"🚨 Incident: {diagnosis.incident_id}",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Confidence:* {diagnosis.confidence:.0%}"},
                    {"type": "mrkdwn", "text": f"*Risk:* {diagnosis.risk_level}"},
                    {
                        "type": "mrkdwn",
                        "text": f"*Cost:* ${diagnosis.estimated_cost_usd:.4f}",
                    },
                ],
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Root Cause:*\n{diagnosis.root_cause[:500]}",
                },
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Suggested Fix:*\n{diagnosis.suggested_fix[:300]}",
                },
            },
        ]

        if action_url:
            blocks.append(
                {
                    "type": "actions",
                    "elements": [
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "View Details"},
                            "url": action_url,
                        },
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "Approve Fix"},
                            "value": f"approve_{diagnosis.incident_id}",
                            "action_id": "approve_fix",
                        },
                        {
                            "type": "button",
                            "text": {"type": "plain_text", "text": "Reject"},
                            "value": f"reject_{diagnosis.incident_id}",
                            "action_id": "reject_fix",
                        },
                    ],
                }
            )

        resp = requests.post(
            SLACK_WEBHOOK_URL,
            json={"blocks": blocks},
            timeout=10,
        )

        if resp.status_code == 200:
            logger.info(f"Slack alert sent for {diagnosis.incident_id}")
            return True
        else:
            logger.error(f"Slack webhook failed: {resp.status_code}")
            return False

    except ImportError:
        logger.debug("requests not installed — skipping Slack alert")
        return False
    except Exception as exc:
        logger.error(f"Slack error: {exc}")
        return False


# ---- Safety checks -------------------------------------------------------

def _within_token_budget(diagnosis: Diagnosis) -> bool:
    """Check if diagnosis cost is within per-incident budget."""
    return diagnosis.estimated_cost_usd <= MAX_TOKEN_BUDGET_PER_INCIDENT


def _is_safe_risk(diagnosis: Diagnosis) -> bool:
    """Only auto-approve low-risk diagnoses."""
    return diagnosis.risk_level == "low" and diagnosis.confidence >= 0.8


# ---- Main loop -----------------------------------------------------------

def main() -> None:
    bus_position = 0
    diag_position = 0
    mode = "LIVE" if (GITHUB_TOKEN and SLACK_WEBHOOK_URL) else "DEMO"
    logger.info(f"Remediation Agent started in {mode} mode")

    while True:
        try:
            # Read new diagnoses from Analyst
            new_diags, diag_position = _read_new_items(DIAGNOSES_BUS, diag_position)

            for diag in new_diags:
                try:
                    diagnosis = Diagnosis.from_dict(diag)
                    process_diagnosis(diagnosis)
                except Exception as exc:
                    logger.error(f"Failed to process diagnosis: {exc}")

            # Also poll message_bus for raw incidents (fallback)
            # new_events, bus_position = _read_new_items(MESSAGE_BUS, bus_position)
            # for evt in new_events:
            #     ...

            time.sleep(POLL_INTERVAL)

        except KeyboardInterrupt:
            logger.info("Remediation Agent stopped")
            break
        except Exception as exc:
            logger.error(f"Remediation loop error: {exc}")
            time.sleep(5)


def process_diagnosis(diagnosis: Diagnosis) -> None:
    """Given a Diagnosis, create a RemediationAction and notify channels."""
    # Safety checks
    within_budget = _within_token_budget(diagnosis)
    safe_risk = _is_safe_risk(diagnosis)

    # Determine action type
    if not within_budget:
        logger.warning(
            f"Token budget exceeded for {diagnosis.incident_id} "
            f"(${diagnosis.estimated_cost_usd:.2f} > ${MAX_TOKEN_BUDGET_PER_INCIDENT})"
        )
        action_type = "escalate"
        requires_approval = True
    elif safe_risk:
        action_type = "pr_comment"
        requires_approval = not ALLOW_AUTO_MERGE
    else:
        action_type = "escalate"
        requires_approval = True

    # Build body and diff
    body = _build_action_body(diagnosis)
    diff = _generate_diff(diagnosis)

    action = RemediationAction(
        incident_id=diagnosis.incident_id,
        created_at=diagnosis.diagnosed_at,
        action_type=action_type,
        title=f"Fix for {diagnosis.incident_id}: {diagnosis.root_cause[:60]}",
        body=body,
        diff=diff,
        requires_approval=requires_approval,
        auto_merge_on_approval=False,  # Never auto-merge by default
    )

    # Emit to bus
    _emit_action(action)

    # Post to GitHub (if configured)
    if action_type == "pr_comment":
        pr_url = post_github_pr_comment(diagnosis)
        if pr_url:
            # Notify Slack with PR link
            post_slack_alert(diagnosis, pr_url)
        else:
            post_slack_alert(diagnosis)
    else:
        post_slack_alert(diagnosis)


def _build_action_body(diagnosis: Diagnosis) -> str:
    lines = [
        f"## 🔧 Remediation Proposal — {diagnosis.incident_id}",
        "",
        f"**Created:** {diagnosis.diagnosed_at}",
        f"**Root Cause:** {diagnosis.root_cause}",
        f"**Confidence:** {diagnosis.confidence:.0%}",
        f"**Risk Level:** {diagnosis.risk_level}",
        "",
        "### Proposed Fix",
        diagnosis.suggested_fix or "No fix suggested — manual review required.",
        "",
        "### Evidence Summary",
    ]
    for ev in diagnosis.evidence[:3]:
        lines.append(
            f"- [{ev.get('source', 'unknown')}] {ev.get('title', '')} "
            f"(score: {ev.get('score', 0):.0%})"
        )
    lines.extend(
        [
            "",
            "### Approval Required?",
            f"Yes — this action requires human approval before any changes are applied.",
            "",
            "---",
            "*Generated by Incident Triage Remediation Agent*",
        ]
    )
    return "\n".join(lines)


def _generate_diff(diagnosis: Diagnosis) -> str:
    """Generate a simplified diff from the suggested fix."""
    fix = diagnosis.suggested_fix.strip()
    if not fix or "No fix" in fix:
        return "No code change proposed."

    # If the fix looks like a code block, wrap it
    if "```" in fix:
        return fix

    # Otherwise present as a generic diff
    return f"""diff --git a/fix_proposal.py b/fix_proposal.py
new file mode 100644
index 0000000..fix_proposal
--- /dev/null
+++ b/fix_proposal.py
@@ -0,0 +1 @@
+# Proposed fix for {diagnosis.incident_id}
+# {fix[:200]}
"""


if __name__ == "__main__":
    main()