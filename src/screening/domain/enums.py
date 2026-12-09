from enum import StrEnum

class Decision(StrEnum):
    """합의 노드의 최종 판정"""
    PASS = "합격"
    FAIL = "불합격"
    CONDITIONAL = "조건부합격"

class SupervisorRoute(StrEnum):
    """채용 위원장이 고르는 다음 단계"""
    SCREENING_TEAM = "screening_team"
    PEER_REVIEW = "peer_review"
