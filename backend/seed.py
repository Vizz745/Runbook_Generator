"""
Run this once after setup to push the sample incidents in data/seed_incidents/
through the full pipeline. Includes a deliberate dedup test: incident_003 is a
near-duplicate of incident_001 (same root cause pattern, different service),
so you can verify the RAG dedup logic actually fires instead of just assuming
it does.

Usage:
    cd backend
    python seed.py
"""
import json
from pathlib import Path
from app.models.schemas import RawIncident
from app.services.pipeline import run_pipeline

SEED_DIR = Path(__file__).parent / "data" / "seed_incidents"


def main():
    for f in sorted(SEED_DIR.glob("*.json")):
        data = json.loads(f.read_text())
        raw = RawIncident(**data)
        print(f"\nProcessing {f.name} ...")

        result = run_pipeline(raw)

        if result.similarity_scores:
            print("  Similarity to existing runbooks (raw scores, before threshold):")
            for runbook_id, score in result.similarity_scores:
                print(f"    {runbook_id}: {score:.3f}")
        else:
            print("  No existing runbooks to compare against yet.")

        status = "MATCHED existing (dedup fired)" if result.matched_existing else "created NEW"
        print(f"  -> {status} runbook: {result.runbook.runbook_id} — {result.runbook.title}")


if __name__ == "__main__":
    main()