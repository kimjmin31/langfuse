"""스크리닝 리드에 바인딩하는 MCP 도구.

어댑터(Google Drive MCP / 로컬, 커스텀 Streamable HTTP 처우 MCP)를 LangChain 도구로 감쌉니다.
content는 LLM이 읽는 텍스트, artifact는 다음 노드가 그대로 쓰는 원본 결과입니다.
"""
import json
from typing import Annotated
from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState
from pydantic import Field
from screening.infrastructure.langgraph.nodes import ScreeningDeps

def build_screening_tools(deps: ScreeningDeps) -> list:
    @tool(response_format="content_and_artifact")
    async def read_resume(resume_path: Annotated[str, InjectedState("resume_path")]) -> tuple[str, str]:
        """지원자 이력서 원문을 읽습니다. 인자 없이 호출하세요 (경로는 심사 상태에서 자동으로 주입됩니다)."""
        text = await deps.resume_source.read_resume(resume_path)
        return text, text

    @tool(response_format="content_and_artifact")
    async def check_salary_band(
        years_of_exp: Annotated[int, Field(description="총 경력 연차 (정수)")],
        desired_salary: Annotated[int | None, Field(description="희망 연봉 (만원 단위 정수), 이력서에 없으면 생략")] = None,
    ) -> tuple[str, dict]:
        """사내 처우 MCP 서버에서 연차에 맞는 직급 연봉 밴드와 희망 연봉의 초과/부합/미달 여부를 조회합니다."""
        check = await deps.compensation.check(years_of_exp, desired_salary)
        return json.dumps(check, ensure_ascii=False), check

    return [read_resume, check_salary_band]
