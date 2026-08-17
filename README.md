# **Automated Runbook Generator**

A Generative AI pipeline that converts resolved incidents (tickets + postmortems + logs) into reusable, validated operational runbooks — for both SRE/infrastructure and cybersecurity incident types.

Built as an academic project (B.Tech CSE, AI & ML) targeting the "Cybersecurity & IT Operations" problem statement, with a specific focus on **runbooks that include validation steps**, not just static[...]

---

## The Problem

When an incident is resolved, the fix usually lives in a ticket, a chat thread, or one engineer's memory — rarely in a form the next responder can act on quickly. Writing a proper runbook by han[...]

This project automates that: submit a raw incident, get back a structured, reusable runbook with a validation check and rollback guidance on every step — and if a similar incident has been seen [...]

---

## Architecture

A 5-stage pipeline (`app/services/pipeline.py`):

```
1. Extract        → LLM parses raw incident text into a structured schema
2. Dedup Check     → embed + cosine similarity vs. existing runbooks (threshold 0.75)
3. Retrieve Context → pull similar past incidents to ground generation (if no match)
4. Generalize/Enrich → new runbook w/ validation+rollback, OR append-only enrichment on match
5. Persist + Index  → save runbook JSON, index into vector store
```

**Key design decision:** on a dedup match, the system does **not** regenerate the whole runbook. Re-running generation on every match risks the LLM's non-determinism silently rewriting already-val[...]

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Backend | Python 3.11 + FastAPI | Async REST API |
| LLM | Gemini `flash-lite-latest` | Switched from `gemini-3.5-flash` after hitting a 20/day quota; flash-lite offers 1,500/day |
| Embeddings | `gemini-embedding-001` (3072-dim) | Cosine-similarity dedup + RAG context retrieval |
| Vector store | Custom NumPy cosine-similarity store | ChromaDB's `chroma-hnswlib` needs a C++ build toolchain unavailable on Windows without Visual C++ Build Tools |
| Persistence | JSON files on disk | Sufficient at prototype scale; storage functions isolated for a future DB swap |
| Frontend | HTML5 / CSS3 / vanilla JS | No framework — Generate + Browse tabs |
| PDF export | `reportlab` | Pure Python, no C++ build dependency (same reasoning as the vector store) |

---

## Setup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Set your Gemini API key (e.g. in a `.env` file or environment variable — see `app/core/config.py` for the exact variable name expected).

Seed the vector store with the sample incidents:

```powershell
python seed.py
```

Run the server (excluding `data/` from the reload watcher, since the pipeline writes to it on every request and would otherwise trigger a mid-request restart):

```powershell
uvicorn app.main:app --reload --reload-dir app
```

Open `frontend/index.html` directly in a browser (or serve it statically). The UI expects the API at `http://localhost:8000/api`.

---

## API

| Endpoint | Method | Description |
|---|---|---|
| `/api/generate-runbook` | POST | Run the full pipeline on a raw incident |
| `/api/runbooks` | GET | List all persisted runbooks |
| `/api/runbooks/{id}` | GET | Get one runbook (JSON) |
| `/api/runbooks/{id}/markdown` | GET | Render as Markdown |
| `/api/runbooks/{id}/pdf` | GET | Render as PDF |

`generate-runbook` request body:

```json
{
  "raw_incident": {
    "ticket_text": "required",
    "postmortem_text": "optional",
    "log_snippets": "optional"
  },
  "force_new": false
}
```

Response includes `matched_existing`, `similar_runbook_ids`, and raw `similarity_scores` (unfiltered, for transparency into the dedup decision).

---

## Preliminary Results

Tested across 9 incidents spanning 4 domains: database/infrastructure, credential/security compromise, CI/CD pipeline failure, and TLS certificate management.

- **Dedup threshold (0.75)** calibrated empirically — not assumed. Initial threshold of 0.82 was too strict and rejected a real duplicate scoring 0.77. Across test runs: true recurrences scored[...]
- **Enrichment verified directly**: two related TLS-certificate incidents took a runbook from v1 → v2, adding a new diagnosis step, a new remediation step, and two new preventive recommendation[...]
- **Idempotency verified**: identical incident submitted twice → zero duplicate content added on the second pass.

### Known limitation

A Redis cache thundering-herd incident scored 0.769 (just above threshold) against an unrelated Postgres connection-pool-exhaustion runbook — both incidents share a downstream symptom (a spike [...]

---

## Other known limitations

- **No input-domain validation** — nothing currently checks whether submitted text is actually an IT/security incident before running the full pipeline. Off-topic input still produces a schema-[...]
- **No concurrency handling** — `storage.save_runbook()` does a direct file write with no locking; concurrent writes to the same runbook could lose an update.
- **Stale vector-index fragility** — if a runbook file is deleted without also clearing its vector-store entry, a dedup match can point at a runbook that no longer exists. The pipeline currentl[...]
- **No redaction of sensitive data** — incident text is sent to the Gemini API as-is; no scrubbing of credentials, IPs, or tokens that might appear in postmortem text.

---

## Project Structure

```
backend/
  app/
    api/routes.py              — FastAPI routes
    core/config.py             — settings (API keys, paths)
    models/schemas.py          — Pydantic schemas
    rag/vector_store.py        — NumPy cosine-similarity store
    services/
      extraction.py            — Stage 1: raw text → structured incident
      runbook_generation.py    — Stage 4: generate_runbook() + enrich_runbook()
      pipeline.py              — orchestration
      storage.py                — JSON persistence
      gemini_client.py         — Gemini API wrapper
    utils/
      markdown_export.py
      pdf_export.py
  data/
    seed_incidents/            — sample incidents for seed.py
    runbooks/                  — persisted runbook JSON (generated)
    extracted_incidents/       — persisted extraction JSON (generated)
    chroma_store/              — vector store JSON (generated)
  seed.py

frontend/
  index.html                   — Generate + Browse UI
```
