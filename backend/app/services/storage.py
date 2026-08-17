"""
Simple file-based persistence for runbooks and extracted incidents (JSON on disk).
Good enough for a prototype/demo. Swap for a real DB (Postgres) later
if this goes beyond hackathon scale -- nothing else in the app depends
on this being files, since it's all accessed through these functions.
"""
import json
from pathlib import Path
from app.models.schemas import Runbook, ExtractedIncident

RUNBOOKS_DIR = Path(__file__).resolve().parents[2] / "data" / "runbooks"
RUNBOOKS_DIR.mkdir(parents=True, exist_ok=True)

INCIDENTS_DIR = Path(__file__).resolve().parents[2] / "data" / "extracted_incidents"
INCIDENTS_DIR.mkdir(parents=True, exist_ok=True)


def save_runbook(runbook: Runbook) -> None:
    path = RUNBOOKS_DIR / f"{runbook.runbook_id}.json"
    path.write_text(runbook.model_dump_json(indent=2))


def load_runbook(runbook_id: str) -> Runbook | None:
    path = RUNBOOKS_DIR / f"{runbook_id}.json"
    if not path.exists():
        return None
    return Runbook.model_validate_json(path.read_text())


def list_runbooks() -> list[Runbook]:
    return [Runbook.model_validate_json(p.read_text()) for p in RUNBOOKS_DIR.glob("*.json")]


def save_extracted_incident(incident: ExtractedIncident) -> None:
    path = INCIDENTS_DIR / f"{incident.incident_id}.json"
    path.write_text(incident.model_dump_json(indent=2))


def load_extracted_incident(incident_id: str) -> ExtractedIncident | None:
    path = INCIDENTS_DIR / f"{incident_id}.json"
    if not path.exists():
        return None
    return ExtractedIncident.model_validate_json(path.read_text())