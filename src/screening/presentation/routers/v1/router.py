from fastapi import APIRouter, Depends, status
from shared.core.schemas import APIResponse
from screening.application.service import CandidateScreeningService
from screening.presentation.dependencies import provide_screening_service
from screening.presentation.schemas import DossierResponse, ScreenCandidateRequest, ScreeningResponse

router = APIRouter(prefix="/v1/candidate", tags=["Candidate Screening API"])

@router.post("/screen", response_model=APIResponse[ScreeningResponse], status_code=status.HTTP_201_CREATED)
async def screen_candidate(
    req: ScreenCandidateRequest,
    service: CandidateScreeningService = Depends(provide_screening_service),
):
    res = await service.screen(req.thread_id, req.resume_path, req.target_role)
    return APIResponse.ok(data=ScreeningResponse.from_result(res))

@router.get("/{thread_id}/dossier", response_model=APIResponse[DossierResponse])
async def get_dossier(
    thread_id: str,
    service: CandidateScreeningService = Depends(provide_screening_service),
):
    res = await service.get_dossier(thread_id)
    return APIResponse.ok(data=DossierResponse.from_dossier(res))
