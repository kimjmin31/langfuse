import operator
from typing import Annotated, TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

class ScreeningTeamState(TypedDict, total=False):
    """[하위 서류 검증 서브팀 격리 상태] 스크리닝 리드와 도구 사이의 메시지는 서브팀 안에서만 씁니다."""
    resume_path: str
    target_role: str
    chair_instruction: str
    messages: Annotated[list[AnyMessage], add_messages]   # 리드 ⇄ MCP 도구 호출 대화
    tool_rounds: int                                      # 도구 호출 반복 횟수 (무한 루프 차단)
    resume_text: str
    resume_facts: dict
    compensation_check: dict
    applicant_name: str
    years_of_exp: int
    history: Annotated[list[str], operator.add]

class CandidateScreeningState(TypedDict, total=False):
    """[상위 채용 위원회 전역 상태] AsyncPostgresSaver에 저장되는 지원자 심사 상태 스키마"""
    # 입력
    resume_path: str

    # 지원자 기본 정보
    applicant_name: str
    target_role: str
    years_of_exp: int

    # [채용 위원장] 라우팅 결정과 집중 지시
    next_step: str              # screening_team / peer_review
    chair_instruction: str
    supervisor_turns: int

    # [계층형 서류 검증 서브팀] 결과
    resume_text: str
    resume_facts: dict          # 경력·학력·기술·성과·이직 이력·희망 연봉
    compensation_check: dict    # Streamable HTTP MCP 연봉 밴드 판별 결과

    # [실무-인사 토론 네트워크] 결과 (의견별 필드를 분리해 덮어쓰기 충돌 방지)
    tech_review: dict
    hr_review: dict
    debate_log: Annotated[list[dict], operator.add]   # 두 심사위원이 주고받은 메시지
    debate_turn: int

    # [합의 노드] 결과
    conflict_reasons: Annotated[list[str], operator.add]
    is_consensus: bool
    final_decision: str         # 합격 / 불합격 / 조건부합격
    decision_rationale: str
    interview_questions: list[str]
    reconciliation_attempts: int
    supervisor_feedback: str    # 재심의 루프백 때 채용 위원장에게 전달되는 피드백

    # [노션 발행] 결과
    notion_url: str

    # 노드 실행 기록
    history: Annotated[list[str], operator.add]
