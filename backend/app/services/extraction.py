"""
Step 1 of the pipeline: turn messy human-written incident text
(ticket + postmortem + logs) into a clean structured record.
"""
import uuid
from app.models.schemas import RawIncident, ExtractedIncident
from app.services.gemini_client import generate_json

SCHEMA_HINT = """{
  "title": "short descriptive title",
  "symptoms": ["observable sign 1", "..."],
  "systems_affected": ["service/system name", "..."],
  "severity": "one of: low, medium, high, critical, or null if unknown",
  "root_cause": "concise root cause statement",
  "diagnostic_steps_taken": ["step the responder took to diagnose", "..."],
  "remediation_actions": ["step the responder took to fix it", "..."],
  "commands_or_queries_used": ["any literal command/query mentioned, or empty list"],
  "lessons_identified": ["a gap, failure, or retrospective finding mentioned in the postmortem, or empty list"],
  "tags": ["short lowercase keyword", "..."]
}"""

EXTRACTION_PROMPT = """You are an SRE assistant. Read the following incident data (ticket, \
postmortem, and/or logs) and extract a clean, structured record of what happened.

Be faithful to the source material -- do not invent steps that weren't mentioned. \
If something isn't available (e.g. severity), use null or an empty list rather than guessing.

Pay close attention to any retrospective analysis in the postmortem -- things that went \
WRONG, were MISSED, or took TOO LONG (e.g. "detection took two weeks", "antivirus didn't \
catch it", "encryption didn't help because..."). Capture these separately in \
lessons_identified -- do not fold them into remediation_actions, since those are two \
different things: what was done to fix it, vs. what was learned about what failed.

--- INCIDENT TICKET ---
{ticket_text}

--- POSTMORTEM ---
{postmortem_text}

--- LOG SNIPPETS ---
{log_snippets}
"""


def extract_incident(raw: RawIncident) -> ExtractedIncident:
    prompt = EXTRACTION_PROMPT.format(
        ticket_text=raw.ticket_text or "(none provided)",
        postmortem_text=raw.postmortem_text or "(none provided)",
        log_snippets=raw.log_snippets or "(none provided)",
    )
    data = generate_json(prompt, SCHEMA_HINT)
    incident_id = raw.incident_id or f"inc_{uuid.uuid4().hex[:8]}"
    return ExtractedIncident(incident_id=incident_id, **data)
