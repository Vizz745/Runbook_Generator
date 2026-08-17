from app.models.schemas import Runbook


def runbook_to_markdown(rb: Runbook) -> str:
    lines = [f"# {rb.title}", ""]
    lines.append(f"**Runbook ID:** `{rb.runbook_id}`  ")
    lines.append(f"**Version:** {rb.version}  ")
    if rb.severity_guidance:
        lines.append(f"**Severity guidance:** {rb.severity_guidance}  ")
    lines.append("")

    lines.append("## Trigger conditions")
    for t in rb.trigger_conditions:
        lines.append(f"- {t}")
    lines.append("")

    lines.append("## Applicable systems")
    lines.append(", ".join(rb.applicable_systems))
    lines.append("")

    lines.append("## Diagnosis steps")
    for s in rb.diagnosis_steps:
        lines.append(f"{s.step_number}. **{s.action}**")
        lines.append(f"   - Validate: {s.validation}")
        if s.rollback:
            lines.append(f"   - Rollback: {s.rollback}")
    lines.append("")

    lines.append("## Remediation steps")
    for s in rb.remediation_steps:
        lines.append(f"{s.step_number}. **{s.action}**")
        lines.append(f"   - Validate: {s.validation}")
        if s.rollback:
            lines.append(f"   - Rollback: {s.rollback}")
    lines.append("")

    if rb.preventive_recommendations:
        lines.append("## Preventive recommendations")
        for p in rb.preventive_recommendations:
            lines.append(f"- {p}")
        lines.append("")

    if rb.escalation_path:
        lines.append("## Escalation")
        lines.append(rb.escalation_path)
        lines.append("")

    if rb.related_incident_ids:
        lines.append("## Related incidents")
        lines.append(", ".join(rb.related_incident_ids))
        lines.append("")

    lines.append(f"*Tags: {', '.join(rb.tags)}*")
    return "\n".join(lines)