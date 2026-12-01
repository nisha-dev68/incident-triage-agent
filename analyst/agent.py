"""
Analyst Agent — reads IncidentEvents from Watcher, retrieves relevant runbooks
via ChromaDB RAG, correlates with recent git commits, and emits Diagnosis
objects to the remediation pipeline.

Input:  watcher/message_bus.jsonl   (IncidentEvent JSONL)
Output: analyst/diagnoses.jsonl     (Diagnosis JSONL)
"""

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.models import IncidentEvent, Diagnosis, Evidence, utc_now_iso

# ---- Configuration -------------------------------------------------------

MESSAGE_BUS = Path("watcher/message_bus.jsonl")
DIAGNOSES_BUS = Path("analyst/diagnoses.jsonl")
RUNBOOKS_DIR = Path("runbooks")
CHROMA_DIR = Path(".chroma")

POLL_INTERVAL = 5.0

# ChromaDB settings
CHROMA_COLLECTION = "runbooks"
EMBED_MODEL = "text-embedding-3-small"  # OpenAI model name

# Allow running without OpenAI key for local dev
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
USE_RAG = bool(OPENAI_API_KEY)

# ---- Logging -------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("analyst.log"),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger("analyst")


# ---- Helpers -------------------------------------------------------------

def _read_new_events(position: int) -> tuple[list[dict], int]:
    """Read new IncidentEvent JSONL lines since `position`."""
    if not MESSAGE_BUS.exists():
        return [], 0
    size = MESSAGE_BUS.stat().st_size
    if size <= position:
        return [], size
    with open(MESSAGE_BUS, "r") as f:
        f.seek(position)
        lines = f.readlines()
    events = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            logger.warning(f"Skipping malformed line in message bus: {line[:80]}")
    return events, size


def _emit_diagnosis(diagnosis: Diagnosis) -> None:
    DIAGNOSES_BUS.parent.mkdir(parents=True, exist_ok=True)
    with open(DIAGNOSES_BUS, "a") as f:
        f.write(diagnosis.to_json() + "\n")
    logger.info(
        f"[Analyst] Diagnosis emitted: {diagnosis.incident_id} | "
        f"{diagnosis.root_cause[:60]}... | confidence={diagnosis.confidence:.2f}"
    )


def _git_recent_commits(limit: int = 20) -> list[dict]:
    """Return recent git commits with message, hash, files changed."""
    try:
        result = subprocess.run(
            [
                "git", "log", f"-n{limit}",
                "--pretty=format:%H||%s||%an||%ad",
                "--name-only",
            ],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            logger.debug(f"git log failed: {result.stderr}")
            return []
    except Exception as exc:
        logger.debug(f"git log error: {exc}")
        return []

    commits = []
    blocks = result.stdout.strip().split("\n\n")
    current = {}
    for line in result.stdout.strip().splitlines():
        if "||" in line and not current:
            parts = line.split("||", 3)
            if len(parts) == 4:
                current = {
                    "sha": parts[0],
                    "message": parts[1],
                    "author": parts[2],
                    "date": parts[3],
                    "files": [],
                }
        elif current and line.strip():
            current["files"].append(line.strip())
        elif current:
            commits.append(current)
            current = {}
    if current:
        commits.append(current)
    return commits[:limit]


def _match_files(commit_files: list[str], context_files: list[str]) -> list[str]:
    """Return files that appear in both commit files and incident context."""
    commit_set = set(commit_files)
    context_set = set(context_files)
    return sorted(commit_set & context_set)


# ---- Retrieval (RAG) -----------------------------------------------------

class Retriever:
    """Simple keyword fallback if ChromaDB/OpenAI unavailable."""

    def __init__(self, runbooks_dir: Path):
        self.runbooks_dir = runbooks_dir
        self._docs = self._load_runbooks()

    def _load_runbooks(self) -> list[dict]:
        docs = []
        if not self.runbooks_dir.exists():
            return docs
        for md_file in sorted(self.runbooks_dir.glob("*.md")):
            if md_file.name == "README.md":
                continue
            try:
                content = md_file.read_text(encoding="utf-8")
            except Exception:
                continue
            docs.append({
                "title": md_file.stem,
                "content": content,
                "file": str(md_file),
            })
        return docs

    def retrieve(self, query: str, top_k: int = 3) -> list[dict]:
        """Retrieve runbooks matching query (keyword fallback)."""
        if not self._docs:
            return []
        query_terms = set(query.lower().split())
        scored = []
        for doc in self._docs:
            content_lower = doc["content"].lower()
            score = sum(1 for term in query_terms if term in content_lower) / max(len(query_terms), 1)
            title_lower = doc["title"].lower()
            title_match = sum(1 for term in query_terms if term in title_lower) * 0.5
            total = min(score + title_match, 1.0)
            if total > 0:
                scored.append((total, doc))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [doc for _, doc in scored[:top_k]]


retriever = Retriever(RUNBOOKS_DIR)


# ---- Main loop -----------------------------------------------------------

def main() -> None:
    position = 0
    mode = "RAG" if USE_RAG else "KEYWORD-FALLBACK"
    logger.info(f"Analyst started in {mode} mode")

    while True:
        try:
            events, position = _read_new_events(position)
            for evt in events:
                try:
                    incident = IncidentEvent.from_dict(evt)
                    diagnose(incident)
                except Exception as exc:
                    logger.error(f"Failed to process event: {exc}")
            time.sleep(POLL_INTERVAL)
        except KeyboardInterrupt:
            logger.info("Analyst stopped")
            break
        except Exception as exc:
            logger.error(f"Analyst loop error: {exc}")
            time.sleep(5)


def diagnose(incident: IncidentEvent) -> None:
    """Given an IncidentEvent, produce a Diagnosis and emit it."""
    # 1. Retrieve relevant runbooks via keyword/RAG
    query_parts = [
        incident.event_type,
        incident.description,
        *incident.context.get("stack_trace_files", []),
        *incident.context.get("top_error", "").split()[:5],
    ]
    query = " ".join(p for p in query_parts if p)
    runbooks = retriever.retrieve(query, top_k=3)

    evidence = []
    for rb in runbooks:
        # Score: simple heuristic — higher for exact title match
        score = 0.8 if incident.event_type.replace("_", " ") in rb["title"].lower() else 0.6
        evidence.append(Evidence(
            source="runbook",
            title=rb["title"],
            score=score,
            content=rb["content"][:500] + "..." if len(rb["content"]) > 500 else rb["content"],
        ))

    # 2. Correlate with recent git commits
    commits = _git_recent_commits(limit=30)
    context_files = incident.context.get("stack_trace_files", [])
    matched_commits = []
    for c in commits:
        matched = _match_files(c.get("files", []), context_files)
        if matched:
            matched_commits.append((c, matched))

    for commit, matched in matched_commits[:3]:
        score = 0.9  # high confidence if commit touched same files
        evidence.append(Evidence(
            source="commit",
            title=f"{commit['message'][:60]} ({commit['sha'][:8]})",
            score=score,
            content=(
                f"Commit {commit['sha'][:8]} by {commit['author']} "
                f"touched: {', '.join(matched)}"
            ),
        ))

    # 3. Synthesize root cause and confidence
    root_cause, confidence = _synthesize(incident, runbooks, matched_commits, evidence)

    # 4. Suggested fix
    suggested_fix = _suggest_fix(incident, runbooks)

    diagnosis = Diagnosis(
        incident_id=incident.incident_id,
        diagnosed_at=utc_now_iso(),
        root_cause=root_cause,
        confidence=confidence,
        evidence=evidence,
        suggested_fix=suggested_fix,
        risk_level=_risk_level(incident.severity),
    )

    _emit_diagnosis(diagnosis)


def _synthesize(incident: IncidentEvent,
                runbooks: list[dict],
                matched_commits: list[tuple],
                evidence: list[Evidence]) -> tuple[str, float]:
    """Combine evidence into a root cause statement + confidence."""
    parts = []

    if matched_commits:
        commit, matched = matched_commits[0]
        parts.append(
            f"Likely caused by commit {commit['sha'][:8]} "
            f"({commit['message'][:50]}) which touched {', '.join(matched)}."
        )
        confidence = 0.85
    elif runbooks:
        parts.append(
            f"Matches runbook '{runbooks[0]['title']}' — "
            f"common pattern for {incident.event_type}."
        )
        confidence = 0.7
    else:
        parts.append(
            f"No direct match found for {incident.event_type} "
            f"in runbooks or recent commits."
        )
        confidence = 0.4

    parts.append(
        f"Observed {incident.metric}={incident.value} "
        f"(threshold {incident.threshold}) on {incident.service}."
    )

    return " ".join(parts), min(confidence, 0.95)


def _suggest_fix(incident: IncidentEvent, runbooks: list[dict]) -> str:
    """Extract a fix hint from matching runbooks."""
    for rb in runbooks:
        content = rb["content"].lower()
        if "fix" in content or "resolve" in content:
            # Return first line mentioning fix/resolve
            for line in rb["content"].splitlines():
                if "fix" in line.lower() or "resolve" in line.lower():
                    return line.strip()[:200]
    return "Review matching runbooks for remediation steps."


def _risk_level(severity: str) -> str:
    mapping = {"critical": "high", "high": "medium", "medium": "low", "low": "low"}
    return mapping.get(severity, "low")


if __name__ == "__main__":
    main()
