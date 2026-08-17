"""
Step 2 of the pipeline: take the structured extraction and turn it into a
GENERALIZED, reusable runbook -- not "what happened on July 3rd" but
"what to do whenever you see this pattern again". Each remediation step
gets a paired validation check (and rollback where sensible), which is
the actual differentiator of this tool vs. a plain postmortem summary.

similar_past_incidents (from the RAG layer) are optionally passed in as
extra context so the model generalizes across cases instead of overfitting
to a single ticket.

Two entry points:
  - generate_runbook(): builds a brand new runbook from a structured incident
  - enrich_runbook(): called when dedup matches an incident to an EXISTING
    runbook -- appends genuinely new content instead of regenerating from
    scratch, so already-validated steps never silently change.
"""
import uuid
from app.models.schemas import ExtractedIncident, Runbook, RunbookStep, RunbookEnrichment
from app.services.gemini_client import generate_json

SCHEMA_HINT = """{
  "title": "generalized runbook title, e.g. 'Kafka consumer lag causing API timeouts'",
  "trigger_conditions": ["alert or symptom that should point someone to this runbook", "..."],
  "applicable_systems": ["system/service name", "..."],
  "severity_guidance": "short note on how urgently this should be treated, or null",
  "diagnosis_steps": [
    {"step_number": 1, "action": "...", "validation": "how to confirm this diagnostic finding", "rollback": null}
  ],
  "remediation_steps": [
    {"step_number": 1, "action": "...", "validation": "concrete check that this step worked, e.g. a log pattern, metric, or command output", "rollback": "what to do if this step fails or makes it worse, or null"}
  ],
  "preventive_recommendations": ["a generalized improvement to reduce recurrence or catch this faster next time, grounded in lessons_identified, or empty list"],
  "escalation_path": "who/when to escalate to, or null if not inferable",
  "tags": ["short lowercase keyword", "..."]
}"""

GENERALIZATION_PROMPT = """You are an SRE assistant writing a REUSABLE operational runbook based on a \
resolved incident. Generalize the specific incident into steps that would help \
whoever hits a SIMILAR problem in the future -- remove one-off specifics (exact \
timestamps, ticket numbers) but keep concrete, actionable detail (actual commands, \
log patterns, thresholds).

For every remediation step, you MUST include a validation check: something concrete \
the responder can look at to confirm that specific step actually worked (a log line \
to grep for, a metric/threshold, a command and expected output, an API health check).
Add a rollback note for any step that could make things worse if it doesn't work.

For diagnosis_steps: only reference tools, systems, or methods that are explicitly \
mentioned or clearly implied by the source material below (ticket/postmortem/logs) or \
the similar past incidents context. Do NOT invent specific tooling (e.g. naming a SIEM, \
EDR platform, or specific log source) unless the source material actually mentions it -- \
if the source doesn't specify how something would be detected, phrase the diagnosis step \
generically (e.g. "review authentication logs for anomalies" rather than naming a specific \
unmentioned product).

If lessons_identified below contains any gaps or failures, translate them into concrete \
preventive_recommendations -- e.g. "detection took two weeks" should become a recommendation \
about reducing detection time or adding monitoring for the specific signal that was missed. \
If lessons_identified is empty, leave preventive_recommendations empty rather than inventing generic advice.

--- RESOLVED INCIDENT (structured) ---
Title: {title}
Symptoms: {symptoms}
Systems affected: {systems_affected}
Severity: {severity}
Root cause: {root_cause}
Diagnostic steps taken: {diagnostic_steps_taken}
Remediation actions taken: {remediation_actions}
Commands/queries used: {commands_or_queries_used}
Lessons identified (gaps/failures from postmortem): {lessons_identified}

--- SIMILAR PAST INCIDENTS (for context, may be empty) ---
{similar_context}
"""


def generate_runbook(extracted: ExtractedIncident, similar_context: str = "") -> Runbook:
    prompt = GENERALIZATION_PROMPT.format(
        title=extracted.title,
        symptoms=", ".join(extracted.symptoms),
        systems_affected=", ".join(extracted.systems_affected),
        severity=extracted.severity or "unknown",
        root_cause=extracted.root_cause,
        diagnostic_steps_taken="; ".join(extracted.diagnostic_steps_taken),
        remediation_actions="; ".join(extracted.remediation_actions),
        commands_or_queries_used="; ".join(extracted.commands_or_queries_used) or "none",
        lessons_identified="; ".join(extracted.lessons_identified) or "none noted",
        similar_context=similar_context or "(none found)",
    )
    data = generate_json(prompt, SCHEMA_HINT)

    runbook_id = f"rb_{uuid.uuid4().hex[:8]}"
    return Runbook(
        runbook_id=runbook_id,
        source_incident_ids=[extracted.incident_id],
        **data,
    )


ENRICHMENT_SCHEMA_HINT = """{
  "has_new_content": true,
  "new_trigger_conditions": ["a trigger condition not already covered, or empty list"],
  "new_diagnosis_steps": [
    {"action": "...", "validation": "...", "rollback": null}
  ],
  "new_remediation_steps": [
    {"action": "...", "validation": "...", "rollback": null}
  ],
  "new_preventive_recommendations": ["..."],
  "new_tags": ["..."],
  "reasoning": "one sentence explaining the judgment"
}"""

ENRICHMENT_PROMPT = """You are reviewing whether a NEW occurrence of an incident reveals anything not \
already covered by an EXISTING runbook. This incident was already matched to this runbook by \
similarity search -- your job is NOT to re-generalize the whole runbook, only to identify genuinely \
NEW information this specific occurrence adds.

Be conservative: if the new incident is essentially the same as what's already covered (just a \
different service name, timestamp, or minor wording), return has_new_content: false and empty lists. \
Only include something as "new" if it's a diagnosis/remediation step, trigger condition, or lesson \
that a responder following the EXISTING runbook would NOT already have.

Do not duplicate or rephrase anything already present in the existing runbook below.

--- EXISTING RUNBOOK ---
Title: {existing_title}
Trigger conditions: {existing_triggers}
Diagnosis steps: {existing_diagnosis}
Remediation steps: {existing_remediation}
Preventive recommendations: {existing_preventive}

--- NEW INCIDENT OCCURRENCE (structured) ---
Symptoms: {symptoms}
Systems affected: {systems_affected}
Root cause: {root_cause}
Diagnostic steps taken: {diagnostic_steps_taken}
Remediation actions taken: {remediation_actions}
Lessons identified: {lessons_identified}
"""


def enrich_runbook(existing: Runbook, extracted: ExtractedIncident) -> Runbook:
    """
    Called when dedup matches an incident to an existing runbook. Checks whether the new
    occurrence reveals genuinely new content, and if so, APPENDS it -- existing validated
    steps are never modified or removed, only added to. This avoids the non-determinism risk
    of full regeneration silently rewriting already-validated content.
    """
    prompt = ENRICHMENT_PROMPT.format(
        existing_title=existing.title,
        existing_triggers="; ".join(existing.trigger_conditions),
        existing_diagnosis="; ".join(s.action for s in existing.diagnosis_steps),
        existing_remediation="; ".join(s.action for s in existing.remediation_steps),
        existing_preventive="; ".join(existing.preventive_recommendations) or "none",
        symptoms=", ".join(extracted.symptoms),
        systems_affected=", ".join(extracted.systems_affected),
        root_cause=extracted.root_cause,
        diagnostic_steps_taken="; ".join(extracted.diagnostic_steps_taken),
        remediation_actions="; ".join(extracted.remediation_actions),
        lessons_identified="; ".join(extracted.lessons_identified) or "none noted",
    )
    data = generate_json(prompt, ENRICHMENT_SCHEMA_HINT)
    enrichment = RunbookEnrichment(**data)

    if not enrichment.has_new_content:
        return existing

    next_diag_num = len(existing.diagnosis_steps) + 1
    for i, step in enumerate(enrichment.new_diagnosis_steps):
        existing.diagnosis_steps.append(RunbookStep(
            step_number=next_diag_num + i,
            action=step.action, validation=step.validation, rollback=step.rollback,
        ))

    next_rem_num = len(existing.remediation_steps) + 1
    for i, step in enumerate(enrichment.new_remediation_steps):
        existing.remediation_steps.append(RunbookStep(
            step_number=next_rem_num + i,
            action=step.action, validation=step.validation, rollback=step.rollback,
        ))

    for t in enrichment.new_trigger_conditions:
        if t not in existing.trigger_conditions:
            existing.trigger_conditions.append(t)

    for p in enrichment.new_preventive_recommendations:
        if p not in existing.preventive_recommendations:
            existing.preventive_recommendations.append(p)

    for t in enrichment.new_tags:
        if t not in existing.tags:
            existing.tags.append(t)

    return existing