from pathlib import Path
from shared.core.config import settings
from shared.core.exceptions import BadRequestException
from screening.domain.service.workflow_service import CandidateDossier, ScreeningResult, ScreeningWorkflowEngine
from screening.infrastructure.adapters.local import RESUME_SUFFIXES

class CandidateScreeningService:
    """채용 서류 심사 유스케이스"""

    def __init__(self, workflow_engine: ScreeningWorkflowEngine):
        self._workflow_engine = workflow_engine

    async def screen(self, thread_id: str, resume_path: str, target_role: str = "") -> ScreeningResult:
        if settings.RESUME_SOURCE == "local":
            resume_file = Path(resume_path)
            if resume_file.suffix.lower() not in RESUME_SUFFIXES:
                raise BadRequestException(f"지원하지 않는 이력서 형식입니다. 지원 형식: {', '.join(RESUME_SUFFIXES)}")
            if not resume_file.is_file():
                raise BadRequestException(f"이력서 파일을 찾을 수 없습니다: {resume_path}")
            resume_path = str(resume_file.resolve())

        return await self._workflow_engine.run(thread_id=thread_id, resume_path=resume_path, target_role=target_role.strip())

    async def get_dossier(self, thread_id: str) -> CandidateDossier:
        return await self._workflow_engine.get_dossier(thread_id)
