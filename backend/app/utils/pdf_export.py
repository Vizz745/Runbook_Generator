"""
Generates a professional, printable PDF version of a Runbook -- same content
as the markdown export, but formatted for a human to read during an actual
incident or hand off to another team (colored severity, callout boxes,
clean typography), not just a plaintext dump.

Uses reportlab (pure Python, no C++ build dependency -- same reasoning that
led us to drop chromadb for the vector store).
"""
import io
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, ListFlowable, ListItem, HRFlowable
)
from app.models.schemas import Runbook

# Brand accent (matches the frontend's amber accent)
ACCENT = colors.HexColor("#B36A00")
ACCENT_LIGHT = colors.HexColor("#FFF4E5")
MUTED = colors.HexColor("#6B7684")
BORDER = colors.HexColor("#D8DEE4")
TEXT = colors.HexColor("#1A1A1A")

SEVERITY_COLORS = {
    "critical": colors.HexColor("#C0392B"),
    "high": colors.HexColor("#D35400"),
    "medium": colors.HexColor("#B36A00"),
    "low": colors.HexColor("#6B7684"),
}


def _severity_color(severity_guidance: str | None):
    if not severity_guidance:
        return MUTED
    lower = severity_guidance.lower()
    for word, color in SEVERITY_COLORS.items():
        if word in lower:
            return color
    return MUTED


def _styles():
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="RBTitle", fontName="Helvetica-Bold", fontSize=18,
        textColor=TEXT, spaceAfter=4, leading=22,
    ))
    styles.add(ParagraphStyle(
        name="RBMeta", fontName="Helvetica", fontSize=9,
        textColor=MUTED, spaceAfter=14,
    ))
    styles.add(ParagraphStyle(
        name="RBSection", fontName="Helvetica-Bold", fontSize=12,
        textColor=ACCENT, spaceBefore=16, spaceAfter=8,
    ))
    styles.add(ParagraphStyle(
        name="RBBody", fontName="Helvetica", fontSize=10,
        textColor=TEXT, leading=14,
    ))
    styles.add(ParagraphStyle(
        name="RBStepAction", fontName="Helvetica-Bold", fontSize=10,
        textColor=TEXT, leading=14, spaceAfter=2,
    ))
    styles.add(ParagraphStyle(
        name="RBStepMeta", fontName="Helvetica", fontSize=9,
        textColor=MUTED, leading=12, leftIndent=12,
    ))
    styles.add(ParagraphStyle(
        name="RBChip", fontName="Helvetica", fontSize=9,
        textColor=TEXT, leading=13,
    ))
    return styles


def _step_flowables(steps, styles):
    """Each step rendered as a numbered action + indented validate/rollback lines."""
    flowables = []
    for s in steps:
        flowables.append(Paragraph(f"{s.step_number}.  {s.action}", styles["RBStepAction"]))
        flowables.append(Paragraph(f"<font color='#1E824C'><b>Validate:</b></font> {s.validation}", styles["RBStepMeta"]))
        if s.rollback:
            flowables.append(Paragraph(f"<font color='#D35400'><b>Rollback:</b></font> {s.rollback}", styles["RBStepMeta"]))
        flowables.append(Spacer(1, 8))
    return flowables


def _bullet_list(items, styles):
    return ListFlowable(
        [ListItem(Paragraph(item, styles["RBBody"]), leftIndent=14) for item in items],
        bulletType="bullet", start="•",
    )


def _callout(text, styles, border_color):
    t = Table([[Paragraph(text, styles["RBBody"])]], colWidths=[6.4 * inch])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFAFA")),
        ("BOX", (0, 0), (-1, -1), 1, BORDER),
        ("LINEBEFORE", (0, 0), (0, -1), 3, border_color),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
    ]))
    return t


def runbook_to_pdf(rb: Runbook) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter,
        topMargin=0.75 * inch, bottomMargin=0.75 * inch,
        leftMargin=0.75 * inch, rightMargin=0.75 * inch,
    )
    styles = _styles()
    story = []

    # Header
    story.append(Paragraph(rb.title, styles["RBTitle"]))
    sev_color = _severity_color(rb.severity_guidance)
    meta_bits = [f"ID: {rb.runbook_id}", f"Version: {rb.version}"]
    story.append(Paragraph("  &nbsp;&middot;&nbsp;  ".join(meta_bits), styles["RBMeta"]))
    if rb.severity_guidance:
        sev_style = ParagraphStyle(
            "SevInline", parent=styles["RBBody"], textColor=sev_color, fontName="Helvetica-Bold",
        )
        story.append(Paragraph(rb.severity_guidance, sev_style))
    story.append(HRFlowable(width="100%", thickness=1, color=BORDER, spaceBefore=10, spaceAfter=4))

    # Trigger conditions
    story.append(Paragraph("TRIGGER CONDITIONS", styles["RBSection"]))
    story.append(_bullet_list(rb.trigger_conditions, styles))

    # Applicable systems
    story.append(Paragraph("APPLICABLE SYSTEMS", styles["RBSection"]))
    story.append(Paragraph(", ".join(rb.applicable_systems), styles["RBBody"]))

    # Diagnosis steps
    story.append(Paragraph("DIAGNOSIS STEPS", styles["RBSection"]))
    story.extend(_step_flowables(rb.diagnosis_steps, styles))

    # Remediation steps
    story.append(Paragraph("REMEDIATION STEPS", styles["RBSection"]))
    story.extend(_step_flowables(rb.remediation_steps, styles))

    # Preventive recommendations
    if rb.preventive_recommendations:
        story.append(Paragraph("PREVENTIVE RECOMMENDATIONS", styles["RBSection"]))
        story.append(_bullet_list(rb.preventive_recommendations, styles))

    # Escalation
    if rb.escalation_path:
        story.append(Paragraph("ESCALATION", styles["RBSection"]))
        story.append(_callout(rb.escalation_path, styles, colors.HexColor("#C0392B")))

    # Tags
    story.append(Spacer(1, 16))
    story.append(Paragraph(f"<i>Tags: {', '.join(rb.tags)}</i>", styles["RBChip"]))

    doc.build(story)
    buffer.seek(0)
    return buffer.read()