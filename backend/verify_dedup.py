"""
Repeatable integration check for runbook deduplication.

Run from the backend folder:
    python verify_dedup.py
"""

import json
from pathlib import Path

from app.models.schemas import RawIncident
from app.services.pipeline import run_pipeline


BACKEND_DIR = Path(__file__).parent
SEED_DIR = BACKEND_DIR / "data" / "seed_incidents"

# These are generated test outputs only. The script clears them before testing.
GENERATED_DATA_DIRS = [
    BACKEND_DIR / "data" / "runbooks",
    BACKEND_DIR / "data" / "extracted_incidents",
    BACKEND_DIR / "data" / "chroma_store",
]


def clear_generated_data():
    """Start from an empty generated-data state."""
    for directory in GENERATED_DATA_DIRS:
        if directory.exists():
            for file_path in directory.glob("*.json"):
                file_path.unlink()


def load_incident(filename: str) -> RawIncident:
    """Load one seed incident into the pipeline input model."""
    file_path = SEED_DIR / filename
    return RawIncident(**json.loads(file_path.read_text(encoding="utf-8")))


def main():
    clear_generated_data()

    # 1. First database incident must create a runbook.
    first = run_pipeline(load_incident("incident_001.json"))
    assert not first.matched_existing, (
        "incident_001 should create a new runbook."
    )
    postgres_runbook_id = first.runbook.runbook_id
    print(f"PASS: incident_001 created {postgres_runbook_id}")

    # 2. Credential-stuffing incident must be considered different.
    second = run_pipeline(load_incident("incident_002.json"))
    assert not second.matched_existing, (
        "incident_002 should create a separate runbook."
    )
    assert second.runbook.runbook_id != postgres_runbook_id, (
        "incident_002 incorrectly reused the database runbook."
    )
    print(f"PASS: incident_002 created {second.runbook.runbook_id}")

    # 3. Near-duplicate database incident must match incident_001's runbook.
    duplicate = run_pipeline(load_incident("incident_003_dedup_test.json"))
    assert duplicate.matched_existing, (
        "incident_003 should match the existing database runbook."
    )
    assert duplicate.runbook.runbook_id == postgres_runbook_id, (
        "incident_003 matched the wrong runbook."
    )
    print(f"PASS: incident_003 matched {duplicate.runbook.runbook_id}")

    # 4. Exactly two runbooks should exist: database + credential stuffing.
    runbook_files = list((BACKEND_DIR / "data" / "runbooks").glob("*.json"))
    assert len(runbook_files) == 2, (
        f"Expected 2 stored runbooks, found {len(runbook_files)}."
    )
    print("\nSUCCESS: deduplication test passed — exactly 2 runbooks exist.")


if __name__ == "__main__":
    main()