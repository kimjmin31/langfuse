"""연봉 밴드 MCP 서버, 프롬프트 레지스트리, 응용 서비스 입력 검증 테스트"""
import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
import pytest
from fastmcp import Client

from compensation_mcp.salary_band import evaluate_salary
from compensation_mcp.server import mcp
from screening.application.service import CandidateScreeningService
from screening.infrastructure.adapters import mcp_clients
from screening.infrastructure.adapters.mcp_clients import NotionMcpPublisher, _notion_blocks, _tool_payload
from shared.core.exceptions import ExternalServiceException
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
def test_service_rejects_bad_resume_path(path, monkeypatch):
    # 로컬 경로 검증은 RESUME_SOURCE=local일 때만 하므로, .env 설정과 무관하게 local로 고정합니다.
    monkeypatch.setattr("screening.application.service.settings.RESUME_SOURCE", "local")
    service = CandidateScreeningService(workflow_engine=None)
    with pytest.raises(BadRequestException):
        asyncio.run(service.screen("t1", path))

DOSSIER_STATE = {
    "applicant_name": "한도윤", "final_decision": "합격", "is_consensus": True, "reconciliation_attempts": 1,
    "resume_facts": {"applicant_name": "한도윤", "years_of_exp": 9, "skills": ["Kotlin"]},
    "compensation_check": {"message": "부합"}, "interview_questions": ["Q1", "Q2", "Q3"],
}

def test_notion_code_block_is_not_json():
    # Notion MCP 서버는 JSON처럼 보이는 문자열을 객체로 바꿔 보내 400 오류가 나므로, key: value 줄이어야 합니다.
    code = next(b for b in _notion_blocks(DOSSIER_STATE) if b["type"] == "code")
    text = code["code"]["rich_text"][0]["text"]["content"]
    assert 'years_of_exp: 9' in text and 'skills: ["Kotlin"]' in text
    with pytest.raises(json.JSONDecodeError):
        json.loads(text)

def _fake_notion(monkeypatch, body: dict):
    session = SimpleNamespace()
    async def call_tool(name, arguments):
        return SimpleNamespace(is_error=False, structured_content=None, content=[SimpleNamespace(text=json.dumps(body))])
    session.call_tool = call_tool

    @asynccontextmanager
    async def connect_stdio(command, env=None):
        yield session
    monkeypatch.setattr(mcp_clients.RemoteMCPSessionFactory, "connect_stdio", connect_stdio)
    return NotionMcpPublisher("npx notion", "token", "page-id")

def test_notion_publisher_returns_page_url(monkeypatch):
    pub = _fake_notion(monkeypatch, {"object": "page", "url": "https://app.notion.com/p/abc"})
    assert asyncio.run(pub.publish(DOSSIER_STATE)) == "https://app.notion.com/p/abc"

def test_notion_publisher_raises_on_error_body(monkeypatch):
    # 서버는 Notion API 오류를 is_error 없이 본문으로 돌려줍니다.
    pub = _fake_notion(monkeypatch, {"status": 404, "object": "error", "code": "object_not_found"})
    with pytest.raises(ExternalServiceException):
        asyncio.run(pub.publish(DOSSIER_STATE))
