"""연봉 밴드 MCP 서버, 프롬프트 레지스트리, 응용 서비스 입력 검증 테스트"""
import asyncio
import pytest
from fastmcp import Client

from compensation_mcp.salary_band import evaluate_salary
from compensation_mcp.server import mcp
from screening.application.service import CandidateScreeningService
from screening.infrastructure.adapters.mcp_clients import _tool_payload
from screening.infrastructure.prompts.registry import LangfusePromptRegistry, LocalPromptRegistry
from shared.core.exceptions import BadRequestException

@pytest.mark.parametrize("years, desired, status, grade", [
    (9, 9500, "초과", "과장"),
    (9, 7500, "부합", "과장"),    # 상한 경계
    (10, 7500, "부합", "차장"),   # 하한 경계
    (2, 3000, "미달", "사원"),
    (4, None, "미기재", "대리"),
])
def test_salary_band(years, desired, status, grade):
    result = evaluate_salary(years, desired)
    assert (result["status"], result["grade"]) == (status, grade)

def test_salary_excess_rate():
    assert evaluate_salary(9, 9500)["excess_rate"] == 26.7

def test_mcp_tool_over_protocol():
    """FastMCP 클라이언트로 MCP 프로토콜을 거쳐 도구를 호출하고, 어댑터의 결과 파싱을 검증합니다."""
    async def call():
        async with Client(mcp) as client:
            tools = [t.name for t in await client.list_tools()]
            result = await client.call_tool("check_salary_band", {"years_of_exp": 4, "desired_salary": 8000})
            return tools, result

    tools, result = asyncio.run(call())
    assert "check_salary_band" in tools
    payload = _tool_payload(result)
    assert payload["status"] == "초과" and payload["grade"] == "대리"

def test_local_registry_falls_back_to_default_role():
    prompt = LocalPromptRegistry().get("tech_lead", "데이터 분석가")
    assert prompt.name == "hr-screener.tech_lead.default"
    assert "{{target_role}}" in prompt.template

class BrokenLangfuse:
    def get_prompt(self, *args, **kwargs):
        raise RuntimeError("not found")

class FakeLangfuse:
    class Prompt:
        version = 7
        prompt = "Langfuse 버전 {{target_role}}"

    def __init__(self):
        self.requested = []

    def get_prompt(self, name, **kwargs):
        self.requested.append(name)
        if name.endswith(".backend"):
            raise RuntimeError("not found")
        return self.Prompt()

def test_langfuse_registry_uses_default_when_role_prompt_missing():
    client = FakeLangfuse()
    prompt = LangfusePromptRegistry(client, "production").get("tech_lead", "백엔드 개발자")
    assert client.requested == ["hr-screener.tech_lead.backend", "hr-screener.tech_lead.default"]
    assert prompt.version == "langfuse-v7"
    assert prompt.compile(target_role="백엔드") == "Langfuse 버전 백엔드"

def test_langfuse_registry_skips_known_missing_prompt():
    client = FakeLangfuse()
    registry = LangfusePromptRegistry(client, "production")
    registry.get("tech_lead", "백엔드 개발자")
    registry.get("tech_lead", "백엔드 개발자")
    assert client.requested.count("hr-screener.tech_lead.backend") == 1

def test_langfuse_registry_falls_back_to_local_on_error():
    prompt = LangfusePromptRegistry(BrokenLangfuse(), "production").get("hr_officer", "백엔드 개발자")
    assert prompt.version == "local"

@pytest.mark.parametrize("path", ["resume.docx", "missing.md"])
def test_service_rejects_bad_resume_path(path):
    service = CandidateScreeningService(workflow_engine=None)
    with pytest.raises(BadRequestException):
        asyncio.run(service.screen("t1", path))
