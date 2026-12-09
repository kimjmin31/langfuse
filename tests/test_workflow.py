"""LLM·MCP·DB 없이 그래프 구조, 위원장 라우팅, 스크리닝 리드의 도구 호출, 토론 분기, 합의 루프백을 검증하는 테스트.

LLM은 스키마별로 미리 정한 결과를 돌려주는 가짜 모델, 체크포인터는 MemorySaver를 씁니다.
"""
import asyncio
import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langgraph.checkpoint.memory import MemorySaver

from screening.domain.enums import Decision
from screening.domain.models import ConsensusResult, ResumeFacts, ReviewOpinion, SupervisorDecision
from screening.infrastructure.adapters.local import MarkdownPublisher
from screening.infrastructure.langgraph.nodes import ScreeningDeps
from screening.infrastructure.langgraph.workflow import build_workflow_graph, route_debate, route_from_supervisor
from screening.infrastructure.prompts.registry import LocalPromptRegistry

FACTS = ResumeFacts(
    applicant_name="한도윤", target_role="백엔드 개발자", years_of_exp=9, desired_salary=9500,
    education="컴퓨터공학 학사", skills=["Kotlin", "Kafka"], career_history=["누리페이 / 백엔드 리드 / 21개월"],
    key_achievements=["p99 820ms -> 140ms"], job_changes_in_5y=3, leave_reasons=["조직 해체"], red_flags=[],
)

READ = [{"name": "read_resume", "args": {}}]
SALARY = [{"name": "check_salary_band", "args": {"years_of_exp": 9, "desired_salary": 9500}}]
NORMAL_LEAD = [READ, SALARY, []]   # 이력서 읽기 → 처우 조회 → 완료 보고

class FakeLLM:
    def __init__(self, tech, hr, consensus, routes=None, lead=None):
        self.tech, self.hr, self.consensus = list(tech), list(hr), list(consensus)
        self.routes = list(routes or ["screening_team", "peer_review", "peer_review"])
        self.lead = list(lead if lead is not None else NORMAL_LEAD)
        self.prompts: list[str] = []
        self.call_id = 0

    def bind_tools(self, tools):
        assert [t.name for t in tools] == ["read_resume", "check_salary_band"]
        return self

    async def ainvoke(self, messages):   # 도구를 바인딩한 스크리닝 리드
        self.prompts.extend(m.content for m in messages if isinstance(m.content, str))
        calls = self.lead.pop(0) if self.lead else []
        tool_calls = []
        for c in calls:
            self.call_id += 1
            tool_calls.append({**c, "id": f"call_{self.call_id}", "type": "tool_call"})
        return AIMessage(content="" if tool_calls else "서류 검증 완료", tool_calls=tool_calls)

    def with_structured_output(self, schema):
        def run(text):
            self.prompts.append(text)
            if schema is SupervisorDecision:
                return SupervisorDecision(next_step=self.routes.pop(0), instruction="처우 격차를 확인하세요.", reasoning="근거")
            if schema is ResumeFacts:
                return FACTS
            if schema is ReviewOpinion:
                is_tech = "실무 기술 리드" in text
                rec = (self.tech if is_tech else self.hr).pop(0)
                return ReviewOpinion(score=4 if rec == "합격" else 2, recommendation=rec,
                                     key_points=["근거"], message_to_peer=f"{'실무' if is_tech else 'HR'}: {rec}")
            if schema is ConsensusResult:
                agreed = self.consensus.pop(0)
                return ConsensusResult(
                    conflict_reasons=["기술 우수 vs 연봉 초과"], is_consensus=agreed,
                    final_decision=Decision.CONDITIONAL, decision_rationale="1차 기술 면접 후 처우 협의",
                    interview_questions=["Q1", "Q2", "Q3"],
                    supervisor_feedback="" if agreed else "이직 사유를 다시 확인",
                )
            raise AssertionError(schema)
        return RunnableLambda(run)

class FakeResumeSource:
    def __init__(self):
        self.paths = []

    async def read_resume(self, resume_path):
        self.paths.append(resume_path)
        return "이력서 원문"

class FakeCompensation:
    def __init__(self):
        self.calls = []

    async def check(self, years_of_exp, desired_salary):
        self.calls.append((years_of_exp, desired_salary))
        return {"years_of_exp": years_of_exp, "desired_salary": desired_salary, "status": "초과",
                "message": "밴드 상한 7500만원을 26.7% 초과", "excess_rate": 26.7}

def run_graph(llm, tmp_path, target_role="백엔드 개발자"):
    resume, comp = FakeResumeSource(), FakeCompensation()
    deps = ScreeningDeps(
        llm_factory=lambda: llm,
        prompts=LocalPromptRegistry(),
        resume_source=resume,
        compensation=comp,
        publisher=MarkdownPublisher(str(tmp_path / "published")),
    )
    app = build_workflow_graph(deps).compile(checkpointer=MemorySaver())
    config = {"configurable": {"thread_id": "t1"}, "recursion_limit": 60}
    result = asyncio.run(app.ainvoke(
        {"resume_path": "resume.md", "target_role": target_role, "reconciliation_attempts": 0, "debate_turn": 0},
        config=config,
    ))
    return result, resume, comp

def node_order(result):
    return [h.split(":")[0] for h in result["history"]]

def test_supervisor_delegates_and_lead_calls_mcp_tools(tmp_path):
    llm = FakeLLM(tech=["합격"], hr=["합격"], consensus=[True])
    result, resume, comp = run_graph(llm, tmp_path)

    assert node_order(result) == [
        "main_supervisor", "screening_lead", "screening_lead", "screening_lead", "extract_facts",
        "tech_lead", "hr_officer", "consensus", "publish_notion",
    ]
    assert resume.paths == ["resume.md"]          # InjectedState로 경로가 주입됨
    assert comp.calls == [(9, 9500)]              # 리드의 도구 호출 1번뿐 (재조회 없음)
    assert result["compensation_check"]["status"] == "초과"
    assert result["chair_instruction"] == "처우 격차를 확인하세요."
    assert "messages" not in result               # 리드-도구 대화는 서브팀 안에 격리
    assert result["notion_url"].startswith("file:")

def test_loopback_supervisor_routes_to_peer_review(tmp_path):
    # 1차 합의 실패 -> 위원장이 토론만 다시 지시 -> 2차 합의 성공
    llm = FakeLLM(tech=["합격"] * 4, hr=["불합격"] * 4, consensus=[False, True])
    result, resume, _ = run_graph(llm, tmp_path)

    order = node_order(result)
    assert order.count("main_supervisor") == 2
    assert order.count("tech_lead") == 4 and order.count("hr_officer") == 4
    assert len(resume.paths) == 1                 # 서류 검증은 다시 하지 않음
    assert result["next_step"] == "peer_review"
    assert result["reconciliation_attempts"] == 2
    assert any("이직 사유를 다시 확인" in p for p in llm.prompts if "위원장" in p)

def test_loopback_supervisor_can_reorder_screening(tmp_path):
    llm = FakeLLM(tech=["합격"] * 4, hr=["불합격"] * 4, consensus=[False, True],
                  routes=["screening_team", "screening_team"], lead=NORMAL_LEAD * 2)
    result, resume, _ = run_graph(llm, tmp_path)

    assert len(resume.paths) == 2                 # 위원장 결정에 따라 서류 재검증
    assert node_order(result).count("extract_facts") == 2

def test_guard_sends_to_screening_when_supervisor_skips_it():
    assert route_from_supervisor({"next_step": "peer_review"}) == "screening_team"
    assert route_from_supervisor({"next_step": "peer_review", "compensation_check": {"status": "부합"}}) == "peer_review"

def test_extract_facts_falls_back_when_lead_skips_tools(tmp_path):
    llm = FakeLLM(tech=["합격"], hr=["합격"], consensus=[True], lead=[[]])
    result, resume, comp = run_graph(llm, tmp_path)

    assert resume.paths == ["resume.md"] and comp.calls == [(9, 9500)]
    assert any("직접 수집" in h for h in result["history"])
    assert any("재조회" in h for h in result["history"])

def test_requery_when_lead_used_different_numbers(tmp_path):
    wrong = [{"name": "check_salary_band", "args": {"years_of_exp": 8, "desired_salary": 9000}}]
    llm = FakeLLM(tech=["합격"], hr=["합격"], consensus=[True], lead=[READ, wrong, []])
    result, _, comp = run_graph(llm, tmp_path)

    assert comp.calls == [(8, 9000), (9, 9500)]
    assert result["compensation_check"]["years_of_exp"] == 9

def test_forced_publish_when_reconciliation_limit_reached(tmp_path):
    llm = FakeLLM(tech=["합격"] * 4, hr=["불합격"] * 4, consensus=[False, False])
    result, _, _ = run_graph(llm, tmp_path)

    assert result["is_consensus"] is False
    assert result["reconciliation_attempts"] == 2
    assert node_order(result)[-1] == "publish_notion"
    assert "재심의 한도 도달" in result["history"][-2]

def test_role_specific_rubric_and_all_variables_bound(tmp_path):
    llm = FakeLLM(tech=["합격"], hr=["합격"], consensus=[True])
    result, _, _ = run_graph(llm, tmp_path, target_role="프론트엔드 개발자")
    tech_prompt = next(p for p in llm.prompts if "실무 기술 리드" in p)

    assert "LCP" in tech_prompt
    assert all("{{" not in p for p in llm.prompts)   # 모든 페르소나 프롬프트의 변수가 채워졌는지
    assert any("hr-screener.tech_lead.frontend@local" in h for h in result["history"])

def test_published_dossier_contains_decision_and_questions(tmp_path):
    llm = FakeLLM(tech=["합격"] * 4, hr=["불합격"] * 4, consensus=[True])
    run_graph(llm, tmp_path)
    text = next((tmp_path / "published").glob("*.md")).read_text(encoding="utf-8")

    assert "조건부합격" in text
    assert "1. Q1" in text
    assert "기술 우수 vs 연봉 초과" in text
    assert "밴드 상한 7500만원" in text

@pytest.mark.parametrize("turns", [1, 3])
def test_route_debate_hands_turn_to_hr_after_tech(turns):
    assert route_debate({"debate_turn": turns}) == "hr_officer"
