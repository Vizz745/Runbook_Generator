"""
Core data schemas used across the pipeline.

Flow:
  RawIncident  --(extraction)-->  ExtractedIncident
  ExtractedIncident + similar past incidents --(generalization)--> Runbook
"""
from __future__ import annotations
from typing import List, Optional
from pydantic import BaseModel, Field
from datetime import datetime


class RawIncident(BaseModel):
    """What comes in from the user: pasted ticket text, postmortem doc, log snippets."""
    incident_id: Optional[str] = None
    title: Optional[str] = None
    ticket_text: str
    postmortem_text: Optional[str] = None
    log_snippets: Optional[str] = None
    source: Optional[str] = Field(default="manual_upload")


class ExtractedIncident(BaseModel):
    """Structured output of the extraction step (LLM call #1)."""
    incident_id: str
    title: str
    symptoms: List[str] = Field(description="Observable signs / alerts that fired")
    systems_affected: List[str]
    severity: Optional[str] = None
    root_cause: str
    diagnostic_steps_taken: List[str] = Field(description="What the responder actually did to investigate")
    remediation_actions: List[str] = Field(description="What the responder actually did to fix it")
    commands_or_queries_used: List[str] = Field(default_factory=list)
    lessons_identified: List[str] = Field(
        default_factory=list,
        description="Gaps, failures, or retrospective findings noted in the postmortem -- "
                     "e.g. detection delays, tooling that failed to catch it, process failures. "
                     "NOT remediation actions -- these are things that went wrong or were missing."
    )
    tags: List[str] = Field(default_factory=list, description="For retrieval, e.g. ['database', 'timeout', 'kafka']")


class RunbookStep(BaseModel):
    step_number: int
    action: str
    validation: str = Field(description="How to verify this specific step worked")
    rollback: Optional[str] = Field(default=None, description="What to do if this step fails or makes things worse")


class Runbook(BaseModel):
    runbook_id: str
    title: str
    trigger_conditions: List[str] = Field(description="Alerts/symptoms that should make someone reach for this runbook")
    applicable_systems: List[str]
    severity_guidance: Optional[str] = None
    diagnosis_steps: List[RunbookStep]
    remediation_steps: List[RunbookStep]
    preventive_recommendations: List[str] = Field(
        default_factory=list,
        description="Generalized improvements to reduce recurrence or detection time next time, "
                     "derived from gaps identified in past incidents (e.g. detection tooling, "
                     "monitoring coverage, process changes)."
    )
    escalation_path: Optional[str] = None
    related_incident_ids: List[str] = Field(default_factory=list)
    source_incident_ids: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    version: int = 1


class GenerateRunbookRequest(BaseModel):
    raw_incident: RawIncident
    force_new: bool = Field(default=False, description="Skip dedup check and always create a new runbook")


class GenerateRunbookResponse(BaseModel):
    runbook: Runbook
    matched_existing: bool
    similar_runbook_ids: List[str] = Field(default_factory=list)
    similarity_scores: List[tuple[str, float]] = Field(
        default_factory=list, description="Raw (runbook_id, cosine_similarity) pairs, before threshold filtering -- useful for tuning"
    )

class NewStepDraft(BaseModel):
    action: str
    validation: str
    rollback: Optional[str] = None

class RunbookEnrichment(BaseModel):
    """Output of the enrich step: only what's genuinely NEW, not the full runbook."""
    has_new_content: bool = Field(description="True if this incident reveals anything not already covered")
    new_trigger_conditions: List[str] = Field(default_factory=list)
    new_diagnosis_steps: List[NewStepDraft] = Field(default_factory=list)
    new_remediation_steps: List[NewStepDraft] = Field(default_factory=list)
    new_preventive_recommendations: List[str] = Field(default_factory=list)
    new_tags: List[str] = Field(default_factory=list)
    reasoning: str = Field(description="One sentence on why this was/wasn't judged as new content")    