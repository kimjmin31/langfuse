"""에이전트의 구조화 출력(with_structured_output) 스키마"""
from typing import Literal
from pydantic import BaseModel, Field
from screening.domain.enums import Decision

Recommendation = Literal["합격", "불합격", "보류"]

class SupervisorDecision(BaseModel):
    """채용 위원장의 다음 단계 라우팅 결정"""
    next_step: Literal["screening_team", "peer_review"] = Field(
        description="서류 검증(팩트 추출·처우 확인)이 필요하면 'screening_team', 검증된 팩트로 심사위원 토론을 진행하면 'peer_review'"
    )
    instruction: str = Field(description="다음 단계 담당자에게 내리는 집중 지시 (3줄 이내)")
    reasoning: str = Field(description="위원장으로서 해당 결정을 내린 근거")

class ResumeFacts(BaseModel):
    """이력서에서 추출하는 정형 팩트"""
    applicant_name: str = Field(description="지원자 이름")
    target_role: str = Field(description="지원 직무 (이력서에 없으면 빈 문자열)")
    years_of_exp: int = Field(ge=0, description="총 경력 연차 (정수, 신입은 0)")
    desired_salary: int | None = Field(None, description="희망 연봉 (만원 단위 정수), 없으면 null")
    salary_negotiable: bool | None = Field(
        None, description="이력서에 '조정 불가' 등 협의 불가가 명시되면 false, '협의 가능'이면 true, 언급이 없으면 null"
    )
    education: str = Field(description="최종 학력 요약")
    skills: list[str] = Field(description="핵심 기술 스택")
    career_history: list[str] = Field(description="회사별 경력 '회사명 / 직무 / 기간(개월)' 한 줄씩")
    key_achievements: list[str] = Field(description="정량 성과가 드러나는 프로젝트 성과")
    job_changes_in_5y: int = Field(ge=0, description="최근 5년 안의 이직 횟수")
    leave_reasons: list[str] = Field(description="이력서에 적힌 퇴사·이직 사유 (없으면 빈 목록)")
    red_flags: list[str] = Field(description="경력 공백, 기간 불일치 등 검증이 필요한 사항")

class ReviewOpinion(BaseModel):
    """실무 리드 / HR 담당관이 토론 한 턴에 내는 평가"""
    score: int = Field(ge=1, le=5, description="1~5점")
    recommendation: Recommendation = Field(description="합격 / 불합격 / 보류 중 하나")
    key_points: list[str] = Field(description="판단 근거 2~4개")
    message_to_peer: str = Field(description="상대 심사위원에게 보내는 메시지 (반박·질문·양보)")

class ConsensusResult(BaseModel):
    """합의 노드(Judge)의 단일 판정"""
    conflict_reasons: list[str] = Field(description="두 심사위원 의견이 충돌한 지점 (충돌이 없으면 빈 목록)")
    is_consensus: bool = Field(description="두 의견을 하나의 판정으로 조율하는 데 성공했으면 true, 정보가 더 필요하면 false")
    final_decision: Decision = Field(description="합격 / 불합격 / 조건부합격 중 하나")
    decision_rationale: str = Field(description="판정 근거와 절충 조건 (예: 1차 기술 면접 후 직급 협의 전제)")
    interview_questions: list[str] = Field(min_length=3, max_length=3, description="1차 면접에서 검증할 맞춤형 질문 3개")
    supervisor_feedback: str = Field(description="합의 실패 시 재심의에서 확인할 사항, 합의했으면 빈 문자열")
