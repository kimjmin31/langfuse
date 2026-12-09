from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode
from shared.core.config import settings
from screening.domain.enums import SupervisorRoute
from screening.domain.state import CandidateScreeningState, ScreeningTeamState
from screening.infrastructure.langgraph.nodes import ScreeningDeps, ScreeningNodes
from screening.infrastructure.langgraph.tools import build_screening_tools

MAX_TOOL_ROUNDS = 4   # 스크리닝 리드의 도구 호출 반복 한도

# ---------- 라우터 ----------
def route_from_supervisor(state: CandidateScreeningState) -> str:
    """위원장의 결정을 따르되, 서류 검증 결과가 없으면 토론으로 보낼 수 없으므로 서브팀으로 보냅니다."""
    if not state.get("compensation_check"):
        return SupervisorRoute.SCREENING_TEAM
    return state.get("next_step") or SupervisorRoute.PEER_REVIEW

def route_screening_lead(state: ScreeningTeamState) -> str:
    """리드가 도구를 호출했으면 도구 노드로, 보고를 마쳤거나 반복 한도에 닿으면 팩트 정리로 갑니다."""
    last = state["messages"][-1]
    if getattr(last, "tool_calls", None) and state.get("tool_rounds", 0) <= MAX_TOOL_ROUNDS:
        return "tools"
    return "extract_facts"

def route_debate(state: CandidateScreeningState) -> str:
    """실무 리드와 HR 담당관이 번갈아 발언합니다. 두 사람이 한 번씩 말한 뒤 의견이 같으면 일찍 끝냅니다."""
    turn = state.get("debate_turn", 0)
    if turn % 2 == 1:
        return "hr_officer"
    same = state.get("tech_review", {}).get("recommendation") == state.get("hr_review", {}).get("recommendation")
    if same or turn >= settings.DEBATE_ROUNDS * 2:
        return "consensus"
    return "tech_lead"

def route_after_consensus(state: CandidateScreeningState) -> str:
    if state.get("is_consensus") or state.get("reconciliation_attempts", 0) >= settings.MAX_RECONCILIATION_ATTEMPTS:
        return "publish_notion"
    return "main_supervisor"

# ---------- 그래프 ----------
def build_screening_team(nodes: ScreeningNodes):
    """[하위 서류 검증 서브팀] 스크리닝 리드 ⇄ MCP 도구 → 팩트 정리"""
    team = StateGraph(ScreeningTeamState)
    team.add_node("screening_lead", nodes.screening_lead)
    team.add_node("tools", ToolNode(nodes.tools))
    team.add_node("extract_facts", nodes.extract_facts)

    team.add_edge(START, "screening_lead")
    team.add_conditional_edges("screening_lead", route_screening_lead, {
        "tools": "tools",
        "extract_facts": "extract_facts",
    })
    team.add_edge("tools", "screening_lead")   # 도구 결과를 리드에게 보고
    team.add_edge("extract_facts", END)
    compiled = team.compile()

    async def screening_team(state: CandidateScreeningState) -> dict:
        """[상태 격리 및 변환 래퍼 노드] 상위 상태 → 서브팀 상태로 바꿔 실행하고, 결과만 상위로 돌려줍니다.
        (리드와 도구의 대화 messages는 서브팀 밖으로 내보내지 않습니다)"""
        result = await compiled.ainvoke({
            "resume_path": state["resume_path"],
            "target_role": state.get("target_role", ""),
            "chair_instruction": state.get("chair_instruction", ""),
        })
        keys = ("resume_text", "resume_facts", "compensation_check", "applicant_name", "target_role", "years_of_exp", "history")
        return {k: result[k] for k in keys if k in result}

    return screening_team

def build_workflow_graph(deps: ScreeningDeps) -> StateGraph:
    nodes = ScreeningNodes(deps, build_screening_tools(deps))
    workflow = StateGraph(CandidateScreeningState)

    workflow.add_node("main_supervisor", nodes.main_supervisor)
    workflow.add_node("screening_team", build_screening_team(nodes))
    workflow.add_node("tech_lead", nodes.tech_lead)
    workflow.add_node("hr_officer", nodes.hr_officer)
    workflow.add_node("consensus", nodes.consensus)
    workflow.add_node("publish_notion", nodes.publish_notion)

    workflow.add_edge(START, "main_supervisor")
    workflow.add_conditional_edges("main_supervisor", route_from_supervisor, {
        SupervisorRoute.SCREENING_TEAM: "screening_team",
        SupervisorRoute.PEER_REVIEW: "tech_lead",
    })
    workflow.add_edge("screening_team", "tech_lead")

    # 두 심사위원은 위원장 지시 없이 서로에게 직접 발언권을 넘깁니다 (Handoff).
    debate_targets = {"tech_lead": "tech_lead", "hr_officer": "hr_officer", "consensus": "consensus"}
    workflow.add_conditional_edges("tech_lead", route_debate, debate_targets)
    workflow.add_conditional_edges("hr_officer", route_debate, debate_targets)

    workflow.add_conditional_edges("consensus", route_after_consensus, {
        "publish_notion": "publish_notion",
        "main_supervisor": "main_supervisor",   # 판정 보류 시 재심의 피드백을 들고 루프백
    })
    workflow.add_edge("publish_notion", END)
    return workflow
