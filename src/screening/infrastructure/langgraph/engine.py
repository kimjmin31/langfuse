from typing import Any
from langchain_core.exceptions import ModelError
from shared.core.exceptions import NotFoundException
from shared.core.logger import get_logger
from shared.infra.database import DatabaseManager
from shared.core.config import settings
from shared.infra.llm import to_model_exception
from shared.infra.observability import ObservabilityManager
from screening.domain.service.workflow_service import CandidateDossier, CheckpointSnapshot, ScreeningResult, ScreeningWorkflowEngine
from screening.infrastructure.langgraph.nodes import ScreeningDeps
from screening.infrastructure.langgraph.workflow import build_workflow_graph

logger = get_logger(__name__)

# 체크포인트 이력에서 보여줄 상태 필드
SNAPSHOT_FIELDS = ("next_step", "applicant_name", "debate_turn", "final_decision", "is_consensus", "reconciliation_attempts", "notion_url")

class LangGraphScreeningEngine(ScreeningWorkflowEngine):
    def __init__(self, db_manager: DatabaseManager, deps: ScreeningDeps):
        self._db_manager = db_manager
        self._base_graph = build_workflow_graph(deps)

    async def run(self, thread_id: str, resume_path: str, target_role: str) -> ScreeningResult:
        handler = ObservabilityManager.get_langfuse_handler()

        async with self._db_manager.pool.connection() as conn:
            app = self._base_graph.compile(checkpointer=self._db_manager.get_checkpointer(conn))
            config: dict[str, Any] = {
                "configurable": {"thread_id": thread_id},
                "recursion_limit": 60,
                "callbacks": [handler] if handler else [],    # Langfuse 트레이싱 (키가 없으면 끔)
                "metadata": {
                    "langfuse_session_id": thread_id,         # 지원자별 세션으로 묶기
                    "langfuse_tags": ["hr_screening", "supervisor_pattern", "hierarchical_team",
                                      "peer_collaboration", settings.LLM_MODEL],
                },
                "run_name": "hr-screening",
            }
            initial_state = {
                "resume_path": resume_path,
                "target_role": target_role,
                "reconciliation_attempts": 0,
                "supervisor_turns": 0,
                "debate_turn": 0,
                "supervisor_feedback": "",
            }
            logger.info("[Engine] 심사 실행: thread=%s, resume=%s", thread_id, resume_path)
            try:
                output = await app.ainvoke(initial_state, config=config)
            except ModelError as exc:
                raise to_model_exception(exc) from exc
            return ScreeningResult(thread_id=thread_id, values=_public(output))

    async def get_dossier(self, thread_id: str) -> CandidateDossier:
        async with self._db_manager.pool.connection() as conn:
            app = self._base_graph.compile(checkpointer=self._db_manager.get_checkpointer(conn))
            history = [s async for s in app.aget_state_history({"configurable": {"thread_id": thread_id}})]
            if not history:
                raise NotFoundException(f"thread_id '{thread_id}'의 심사 이력이 없습니다.")

            snapshots = [
                CheckpointSnapshot(
                    checkpoint_id=s.config["configurable"]["checkpoint_id"],
                    step=s.metadata.get("step", -1),
                    source=s.metadata.get("source", ""),
                    next_nodes=list(s.next),
                    created_at=s.created_at or "",
                    values={k: s.values[k] for k in SNAPSHOT_FIELDS if k in s.values},
                )
                for s in history
            ]
            return CandidateDossier(thread_id=thread_id, final_state=_public(history[0].values), snapshots=snapshots)

def _public(values: dict[str, Any]) -> dict[str, Any]:
    """응답에서 이력서 원문은 뺍니다 (개인정보 원문을 API로 다시 내보내지 않음)."""
    return {k: v for k, v in values.items() if k != "resume_text"}
