from pathlib import Path
from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from shared.core.exceptions import SharedException
from screening.application.service import CandidateScreeningService
from screening.presentation.dependencies import provide_screening_service
from screening.presentation.schemas import DossierResponse

templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")

router = APIRouter(tags=["Candidate Screening Web"])

@router.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"error": None, "form": {}})

@router.post("/web/screen", response_class=HTMLResponse)
async def screen_from_form(
    request: Request,
    thread_id: str = Form(),
    resume_path: str = Form(),
    target_role: str = Form(""),
    service: CandidateScreeningService = Depends(provide_screening_service),
):
    try:
        await service.screen(thread_id, resume_path, target_role)
    except SharedException as exc:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"error": exc.message, "form": {"thread_id": thread_id, "resume_path": resume_path, "target_role": target_role}},
            status_code=exc.status_code,
        )
    return RedirectResponse(url=f"/web/{thread_id}/dossier", status_code=status.HTTP_303_SEE_OTHER)

@router.get("/web/{thread_id}/dossier", response_class=HTMLResponse)
async def dossier_page(
    request: Request,
    thread_id: str,
    service: CandidateScreeningService = Depends(provide_screening_service),
):
    dossier = DossierResponse.from_dossier(await service.get_dossier(thread_id))
    return templates.TemplateResponse(request, "dossier.html", {"d": dossier})
