from fastapi import APIRouter, HTTPException
from fastapi.responses import PlainTextResponse
from app.models.schemas import GenerateRunbookRequest, GenerateRunbookResponse, Runbook
from app.services.pipeline import run_pipeline
from app.services import storage
from app.utils.markdown_export import runbook_to_markdown
from fastapi.responses import Response
from app.utils.pdf_export import runbook_to_pdf

router = APIRouter()


@router.post("/generate-runbook", response_model=GenerateRunbookResponse)
def generate_runbook_endpoint(req: GenerateRunbookRequest):
    try:
        return run_pipeline(req.raw_incident, force_new=req.force_new)
    except ValueError as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.get("/runbooks", response_model=list[Runbook])
def list_runbooks_endpoint():
    return storage.list_runbooks()


@router.get("/runbooks/{runbook_id}", response_model=Runbook)
def get_runbook_endpoint(runbook_id: str):
    rb = storage.load_runbook(runbook_id)
    if not rb:
        raise HTTPException(status_code=404, detail="Runbook not found")
    return rb


@router.get("/runbooks/{runbook_id}/markdown", response_class=PlainTextResponse)
def get_runbook_markdown_endpoint(runbook_id: str):
    rb = storage.load_runbook(runbook_id)
    if not rb:
        raise HTTPException(status_code=404, detail="Runbook not found")
    return runbook_to_markdown(rb)

@router.get("/runbooks/{runbook_id}/pdf")
def get_runbook_pdf_endpoint(runbook_id: str):
    rb = storage.load_runbook(runbook_id)
    if not rb:
        raise HTTPException(status_code=404, detail="Runbook not found")
    pdf_bytes = runbook_to_pdf(rb)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{runbook_id}.pdf"'},
    )