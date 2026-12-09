import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, ToolMessage
from shared.core.config import settings
from shared.core.logger import get_logger
from screening.domain.models import ConsensusResult, ResumeFacts, ReviewOpinion, SupervisorDecision
from screening.domain.service.integration_service import CompensationChecker, DossierPublisher, PromptRegistry, ResumeSource
from screening.domain.state import CandidateScreeningState, ScreeningTeamState

logger = get_logger(__name__)

TECH_LEAD = "실무 리드"
HR_OFFICER = "HR 담당관"
MAX_JOB_CHANGES_IN_5Y = 3

@dataclass
class ScreeningDeps:
    """노드가 쓰는 외부 의존성. 테스트에서는 가짜 구현으로 바꿉니다."""
    llm_factory: Callable[[], BaseChatModel]
    prompts: PromptRegistry
    resume_source: ResumeSource
    compensation: CompensationChecker
    publisher: DossierPublisher

def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)

def _debate_text(log: list[dict]) -> str:
    if not log:
        return "(아직 없음)"
    return "\n".join(f"- {m['speaker']} ({m['recommendation']}, {m['score']}점): {m['message']}" for m in log[-6:])

def _tool_artifacts(messages: list) -> dict[str, Any]:
    """서브팀 대화에서 도구별 마지막 성공 결과(artifact)를 꺼냅니다."""
    found: dict[str, Any] = {}
    for message in messages:
        if isinstance(message, ToolMessage) and message.status != "error" and message.artifact is not None:
            found[message.name] = message.artifact
    return found

class ScreeningNodes:
    def __init__(self, deps: ScreeningDeps, tools: list):
        self.deps = deps
        self.tools = tools

    def _compile(self, persona: str, target_role: str, **variables) -> tuple[str, str]:
        prompt = self.deps.prompts.get(persona, target_role)
        text = prompt.compile(target_role=target_role or "미정", today=date.today().isoformat(), **variables)
        return text, f"{prompt.name}@{prompt.version}"

    async def _structured(self, persona: str, target_role: str, schema, **variables):
        text, prompt_ref = self._compile(persona, target_role, **variables)
        result = await self.deps.llm_factory().with_structured_output(schema).ainvoke(text)
        return result, prompt_ref

    # ---------- 최상위 채용 위원장 (Supervisor) ----------
    async def main_supervisor(self, state: CandidateScreeningState) -> dict:
        attempt = state.get("reconciliation_attempts", 0)
        if state.get("compensation_check"):
            facts = state.get("resume_facts", {})
            screening_status = (f"완료 ({facts.get('applicant_name', '')}, {facts.get('years_of_exp', '?')}년차, "
                                f"처우 {state['compensation_check'].get('status', '')})")
        else:
            screening_status = "미완료"

        decision, prompt_ref = await self._structured(
            "chair", state.get("target_role", ""), SupervisorDecision,
            screening_status=screening_status,
            attempt=attempt,
            feedback=state.get("supervisor_feedback") or "없음",
        )
        logger.info("[main_supervisor] 위원장 판단: next=%s (이유: %s)", decision.next_step, decision.reasoning)
        return {
            "next_step": decision.next_step,
            "chair_instruction": decision.instruction,
            "supervisor_turns": state.get("supervisor_turns", 0) + 1,
            "debate_turn": 0,   # 토론은 매 심의마다 새로 시작합니다.
            "history": [f"main_supervisor: {decision.next_step} 지시 - {decision.reasoning} ({prompt_ref})"],
        }

    # ---------- 계층형 서류 검증 서브팀: 스크리닝 리드(Sub-Supervisor) + MCP 도구 ----------
    async def screening_lead(self, state: ScreeningTeamState) -> dict:
        messages = list(state.get("messages", []))
        new_messages = []
        prompt_ref = ""
        if not messages:
            text, prompt_ref = self._compile("screening_lead", state.get("target_role", ""),
                                             chair_instruction=state.get("chair_instruction", ""))
            new_messages.append(HumanMessage(content=text))
            messages += new_messages

        ai_msg = await self.deps.llm_factory().bind_tools(self.tools).ainvoke(messages)
        calls = [c["name"] for c in getattr(ai_msg, "tool_calls", []) or []]
        logger.info("[screening_lead] %s", f"도구 호출: {calls}" if calls else "검증 완료 보고")
        return {
            "messages": new_messages + [ai_msg],
            "tool_rounds": state.get("tool_rounds", 0) + (1 if calls else 0),
            "history": [f"screening_lead: {'도구 호출 ' + ', '.join(calls) if calls else '검증 완료 보고'}"
                        f"{f' ({prompt_ref})' if prompt_ref else ''}"],
        }

    async def extract_facts(self, state: ScreeningTeamState) -> dict:
        """리드가 도구로 모은 결과를 정형 팩트로 정리합니다. 리드가 빠뜨린 도구는 여기서 직접 호출합니다."""
        artifacts = _tool_artifacts(state.get("messages", []))
        history = []

        resume_text = artifacts.get("read_resume")
        if resume_text is None:
            resume_text = await self.deps.resume_source.read_resume(state["resume_path"])
            history.append("extract_facts: 리드가 이력서를 읽지 않아 직접 수집")

        facts, prompt_ref = await self._structured(
            "fact_extractor", state.get("target_role", ""), ResumeFacts,
            chair_instruction=state.get("chair_instruction", ""),
            resume_text=resume_text,
        )

        # 처우 판별은 추출한 팩트와 같은 연차·희망 연봉으로 조회한 결과만 씁니다.
        check = artifacts.get("check_salary_band")
        if not check or (check.get("years_of_exp"), check.get("desired_salary")) != (facts.years_of_exp, facts.desired_salary):
            check = await self.deps.compensation.check(facts.years_of_exp, facts.desired_salary)
            history.append("extract_facts: 추출 팩트 기준으로 처우 MCP 재조회")

        logger.info("[extract_facts] %s, %s년차 / 처우 %s", facts.applicant_name, facts.years_of_exp, check["status"])
        return {
            "resume_text": resume_text,
            "resume_facts": facts.model_dump(),
            "compensation_check": check,
            "applicant_name": facts.applicant_name,
            "target_role": state.get("target_role") or facts.target_role,
            "years_of_exp": facts.years_of_exp,
            "history": history + [f"extract_facts: {facts.applicant_name}, {facts.years_of_exp}년차, "
                                  f"처우 {check['status']} ({prompt_ref})"],
        }

    # ---------- 실무-인사 협업 토론 네트워크 (Peer Collaboration) ----------
    async def _review(self, state: CandidateScreeningState, persona: str, speaker: str, extra: dict) -> tuple[ReviewOpinion, dict]:
        opinion, prompt_ref = await self._structured(
            persona, state.get("target_role", ""), ReviewOpinion,
            chair_instruction=state.get("chair_instruction", ""),
            resume_facts=_dump(state.get("resume_facts", {})),
            debate_log=_debate_text(state.get("debate_log", [])),
            **extra,
        )
        turn = state.get("debate_turn", 0) + 1
        message = {"speaker": speaker, "score": opinion.score, "recommendation": opinion.recommendation,
                   "message": opinion.message_to_peer}
        logger.info("[%s] %s턴: %s (%s점) - %s", speaker, turn, opinion.recommendation, opinion.score, opinion.message_to_peer)
        return opinion, {
            "debate_log": [message],
            "debate_turn": turn,
            "history": [f"{persona}: {turn}턴 {opinion.recommendation} {opinion.score}점 ({prompt_ref})"],
        }

    async def tech_lead(self, state: CandidateScreeningState) -> dict:
        opinion, update = await self._review(state, "tech_lead", TECH_LEAD, {})
        return {**update, "tech_review": opinion.model_dump()}

    async def hr_officer(self, state: CandidateScreeningState) -> dict:
        opinion, update = await self._review(state, "hr_officer", HR_OFFICER, {
            "compensation_check": _dump(state.get("compensation_check", {})),
            "max_job_changes": MAX_JOB_CHANGES_IN_5Y,
        })
        return {**update, "hr_review": opinion.model_dump()}

    # ---------- 평가 충돌 조정 및 합의 (Judge) ----------
    async def consensus(self, state: CandidateScreeningState) -> dict:
        attempt = state.get("reconciliation_attempts", 0) + 1
        logger.info("[consensus] 합의 조정 (%s회차)", attempt)
        result, prompt_ref = await self._structured(
            "consensus", state.get("target_role", ""), ConsensusResult,
            attempt=attempt,
            resume_facts=_dump(state.get("resume_facts", {})),
            compensation_check=_dump(state.get("compensation_check", {})),
            tech_review=_dump(state.get("tech_review", {})),
            hr_review=_dump(state.get("hr_review", {})),
            debate_log=_debate_text(state.get("debate_log", [])),
        )
        forced = not result.is_consensus and attempt >= settings.MAX_RECONCILIATION_ATTEMPTS
        logger.info("   판정: %s / 합의: %s%s", result.final_decision.value, result.is_consensus, " (재심의 한도 도달)" if forced else "")
        return {
            "conflict_reasons": result.conflict_reasons,
            "is_consensus": result.is_consensus,
            "final_decision": result.final_decision.value,
            "decision_rationale": result.decision_rationale,
            "interview_questions": result.interview_questions,
            "supervisor_feedback": result.supervisor_feedback,
            "reconciliation_attempts": attempt,
            "history": [f"consensus: {attempt}회차 {result.final_decision.value}, 합의 {result.is_consensus}"
                        f"{' (재심의 한도 도달로 확정)' if forced else ''} ({prompt_ref})"],
        }

    # ---------- 노션 발행 ----------
    async def publish_notion(self, state: CandidateScreeningState) -> dict:
        logger.info("[publish_notion] 심사 카드 발행")
        url = await self.deps.publisher.publish(dict(state))
        return {"notion_url": url, "history": [f"publish_notion: {url}"]}
