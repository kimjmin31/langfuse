from dataclasses import asdict
from typing import Any
from pydantic import BaseModel, Field
from screening.domain.service.workflow_service import CandidateDossier, ScreeningResult

class ScreenCandidateRequest(BaseModel):
    thread_id: str = Field(min_length=2, description="지원자별 심사 세션 식별자")
    resume_path: str = Field(min_length=1, description="이력서 경로 (local: 서버의 .pdf/.md/.txt 경로, gdrive: Drive 파일 ID)")
    target_role: str = Field("", description="지원 직무 (비우면 이력서에서 추출)")

class ScreeningResponse(BaseModel):
    thread_id: str
    applicant_name: str = ""
    target_role: str = ""
    years_of_exp: int = 0
    final_decision: str = ""
    is_consensus: bool = False
    decision_rationale: str = ""
    conflict_reasons: list[str] = []
    interview_questions: list[str] = []
    tech_review: dict[str, Any] = {}
    hr_review: dict[str, Any] = {}
    compensation_check: dict[str, Any] = {}
    debate_log: list[dict[str, Any]] = []
    reconciliation_attempts: int = 0
    notion_url: str = ""
    resume_facts: dict[str, Any] = {}
    history: list[str] = []

    @classmethod
    def from_values(cls, thread_id: str, values: dict[str, Any]) -> "ScreeningResponse":
        known = {k: v for k, v in values.items() if k in cls.model_fields}
        return cls(thread_id=thread_id, **known)

    @classmethod
    def from_result(cls, result: ScreeningResult) -> "ScreeningResponse":
        return cls.from_values(result.thread_id, result.values)

class CheckpointSnapshotResponse(BaseModel):
    checkpoint_id: str
    step: int
    source: str
    next_nodes: list[str]
    created_at: str
    values: dict[str, Any]

class DossierResponse(BaseModel):
    thread_id: str
    final_state: ScreeningResponse
    snapshots: list[CheckpointSnapshotResponse]

    @classmethod
    def from_dossier(cls, dossier: CandidateDossier) -> "DossierResponse":
        return cls(
            thread_id=dossier.thread_id,
            final_state=ScreeningResponse.from_values(dossier.thread_id, dossier.final_state),
            snapshots=[CheckpointSnapshotResponse(**asdict(s)) for s in dossier.snapshots],
        )
