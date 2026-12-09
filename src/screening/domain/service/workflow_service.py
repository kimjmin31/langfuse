from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

@dataclass(frozen=True)
class ScreeningResult:
    """파이프라인 실행 결과를 응용 서비스로 전달하는 도메인 결과 객체"""
    thread_id: str
    values: dict[str, Any]

@dataclass(frozen=True)
class CheckpointSnapshot:
    """체크포인트 한 건의 요약"""
    checkpoint_id: str
    step: int
    source: str
    next_nodes: list[str]
    created_at: str
    values: dict[str, Any] = field(default_factory=dict)

@dataclass(frozen=True)
class CandidateDossier:
    thread_id: str
    final_state: dict[str, Any]
    snapshots: list[CheckpointSnapshot]

@runtime_checkable
class ScreeningWorkflowEngine(Protocol):
    """채용 심사 멀티 에이전트 워크플로우 엔진 포트"""

    async def run(self, thread_id: str, resume_path: str, target_role: str) -> ScreeningResult: ...

    async def get_dossier(self, thread_id: str) -> CandidateDossier: ...
