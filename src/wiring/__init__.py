from fastapi import FastAPI
from shared.core.config import settings
from shared.infra.database import db_manager
from shared.infra.llm import get_llm
from shared.infra.observability import ObservabilityManager
from screening.application.service import CandidateScreeningService
from screening.domain.service.integration_service import DossierPublisher, ResumeSource
from screening.infrastructure.adapters.local import LocalResumeSource, MarkdownPublisher
from screening.infrastructure.adapters.mcp_clients import (
    GoogleDriveMcpResumeSource,
    NotionMcpPublisher,
    StreamableHttpCompensationChecker,
)
from screening.infrastructure.langgraph.engine import LangGraphScreeningEngine
from screening.infrastructure.langgraph.nodes import ScreeningDeps
from screening.infrastructure.prompts.registry import create_prompt_registry
from screening.presentation.dependencies import provide_screening_service

def _resume_source() -> ResumeSource:
    if settings.RESUME_SOURCE == "gdrive":
        return GoogleDriveMcpResumeSource(settings.GDRIVE_MCP_COMMAND)
    return LocalResumeSource()

def _publisher() -> DossierPublisher:
    if settings.PUBLISHER == "notion":
        return NotionMcpPublisher(settings.NOTION_MCP_COMMAND, settings.NOTION_TOKEN, settings.NOTION_PARENT_PAGE_ID)
    return MarkdownPublisher(settings.LOCAL_PUBLISH_DIR)

screening_engine = LangGraphScreeningEngine(
    db_manager=db_manager,
    deps=ScreeningDeps(
        llm_factory=get_llm,
        prompts=create_prompt_registry(),
        resume_source=_resume_source(),
        compensation=StreamableHttpCompensationChecker(settings.COMPENSATION_MCP_URL),
        publisher=_publisher(),
    ),
)

def create_screening_service() -> CandidateScreeningService:
    return CandidateScreeningService(workflow_engine=screening_engine)

async def init_infrastructure() -> None:
    await db_manager.initialize()

async def shutdown_infrastructure() -> None:
    await db_manager.close()
    ObservabilityManager.flush()   # 남은 트레이스 전송

def wire_dependencies(app: FastAPI) -> None:
    app.dependency_overrides.update({provide_screening_service: create_screening_service})
