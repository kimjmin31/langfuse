"""심사 카드(Dossier) 본문을 마크다운으로 만듭니다. 로컬 발행과 Notion 발행이 같은 내용을 씁니다."""
import json
from typing import Any

def dossier_title(state: dict[str, Any]) -> str:
    return f"[서류심사] {state.get('applicant_name', '지원자')} - {state.get('target_role', '')} ({state.get('final_decision', '')})"

def _review_lines(label: str, review: dict[str, Any]) -> list[str]:
    if not review:
        return [f"### {label}", "- 의견 없음"]
    lines = [f"### {label} ({review.get('score', '-')}점, {review.get('recommendation', '-')})"]
    lines += [f"- {p}" for p in review.get("key_points", [])]
    return lines

def dossier_sections(state: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """(소제목, 줄 목록) 목록. Notion 블록 변환에도 씁니다."""
    facts = state.get("resume_facts", {})
    comp = state.get("compensation_check", {})
    summary = [
        f"- 최종 판정: **{state.get('final_decision', '')}** (합의 {'도달' if state.get('is_consensus') else '미도달'}, 재심의 {state.get('reconciliation_attempts', 0)}회)",
        f"- 판정 근거: {state.get('decision_rationale', '')}",
        f"- 지원 직무: {state.get('target_role', '')} / 경력 {state.get('years_of_exp', 0)}년",
        f"- 처우: {comp.get('message', '확인 안 됨')}",
        f"- 핵심 기술: {', '.join(facts.get('skills', []))}",
    ]
    conflicts = [f"- {c}" for c in state.get("conflict_reasons", [])] or ["- 충돌 없음"]
    reviews = _review_lines("실무 기술 리드", state.get("tech_review", {})) + _review_lines("HR 인사 담당관", state.get("hr_review", {}))
    questions = [f"{i}. {q}" for i, q in enumerate(state.get("interview_questions", []), start=1)]
    debate = [f"- **{m['speaker']}**: {m['message']}" for m in state.get("debate_log", [])]
    return [
        ("심사 결과 요약", summary),
        ("평가 충돌 지점", conflicts),
        ("양측 평가 코멘트", reviews),
        ("1차 면접 맞춤형 질문지", questions),
        ("심사위원 토론 기록", debate),
        ("이력서 팩트", ["```json", json.dumps(facts, ensure_ascii=False, indent=2), "```"]),
    ]

def dossier_markdown(state: dict[str, Any]) -> str:
    parts = [f"# {dossier_title(state)}", ""]
    for heading, lines in dossier_sections(state):
        parts += [f"## {heading}", *lines, ""]
    return "\n".join(parts)
