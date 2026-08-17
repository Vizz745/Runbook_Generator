"""
Orchestrates the full flow for one incoming incident:

  1. Extract structured data from raw incident text
  2. Check the RAG layer for an existing runbook that already covers this case
     -> if found and not force_new, return that runbook (dedup)
  3. Otherwise, pull similar past INCIDENTS as grounding context
  4. Generate a new generalized runbook
  5. Persist it + index it in both RAG collections (incidents + runbooks)
"""
from app.models.schemas import RawIncident, GenerateRunbookResponse, ExtractedIncident
from app.services.extraction import extract_incident
from app.services.runbook_generation import generate_runbook
from app.services import storage
from app.services import runbook_generation as generate_runbook_module
from app.rag import vector_store


def run_pipeline(raw: RawIncident, force_new: bool = False) -> GenerateRunbookResponse:
    extracted = extract_incident(raw)
    storage.save_extracted_incident(extracted)

    similarity_scores = vector_store.debug_similarity_scores(
        title=extracted.title, symptoms=extracted.symptoms, tags=extracted.tags
    )

    if not force_new:
        similar_runbook_ids = [
            rb_id for rb_id, score in similarity_scores if score >= vector_store.DEDUP_SIMILARITY_THRESHOLD
        ]
        if similar_runbook_ids:
            existing = storage.load_runbook(similar_runbook_ids[0])
            if existing:
                if extracted.incident_id not in existing.source_incident_ids:
                    existing.source_incident_ids.append(extracted.incident_id)
                    existing = generate_runbook_module.enrich_runbook(existing, extracted)
                    existing.version += 1
                    storage.save_runbook(existing)
                vector_store.index_incident(
                    extracted.incident_id, extracted.title, extracted.symptoms, extracted.tags
                )
                return GenerateRunbookResponse(
                    runbook=existing, matched_existing=True, similar_runbook_ids=similar_runbook_ids,
                    similarity_scores=similarity_scores,
                )

    similar_incident_ids = vector_store.find_similar_incidents(
        title=extracted.title, symptoms=extracted.symptoms, tags=extracted.tags
    )
    similar_context = _build_similar_context(similar_incident_ids, exclude_id=extracted.incident_id)

    runbook = generate_runbook(extracted, similar_context=similar_context)

    storage.save_runbook(runbook)
    vector_store.index_incident(extracted.incident_id, extracted.title, extracted.symptoms, extracted.tags)
    vector_store.index_runbook(runbook.runbook_id, runbook.title, runbook.trigger_conditions, runbook.tags)

    return GenerateRunbookResponse(
        runbook=runbook, matched_existing=False, similar_runbook_ids=[], similarity_scores=similarity_scores,
    )


def _build_similar_context(similar_incident_ids: list[str], exclude_id: str) -> str:
    """
    Pulls the full structured record (not just the ID) of each similar past incident,
    so the generalization prompt is actually grounded in what happened before --
    this is what makes runbook generation improve as more incidents are processed,
    instead of every runbook being generated from a single data point.
    """
    summaries = []
    for incident_id in similar_incident_ids:
        if incident_id == exclude_id:
            continue
        past = storage.load_extracted_incident(incident_id)
        if not past:
            continue
        summaries.append(
            f"- [{past.incident_id}] {past.title}\n"
            f"  Symptoms: {', '.join(past.symptoms)}\n"
            f"  Root cause: {past.root_cause}\n"
            f"  Remediation: {'; '.join(past.remediation_actions)}"
        )
    if not summaries:
        return ""
    return "The following similar past incidents may share the same underlying pattern:\n" + "\n".join(summaries)