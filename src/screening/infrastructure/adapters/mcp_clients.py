"""MCP 클라이언트 어댑터. 세션 연결은 shared/infra/remote_mcp.py의 RemoteMCPSessionFactory를 씁니다.

- 연봉 밴드 조회: 커스텀 Streamable HTTP MCP 서버
- 이력서 수집: Google Drive MCP (@modelcontextprotocol/server-gdrive, stdio)
- 심사 카드 발행: Notion MCP (@notionhq/notion-mcp-server, stdio)
"""
import base64
import json
from typing import Any
from fastapi import status
from mcp.types import CallToolResult
from shared.core.exceptions import ExternalServiceException
from shared.core.logger import get_logger
from shared.infra.remote_mcp import RemoteMCPSessionFactory
from screening.domain.service.integration_service import CompensationChecker, DossierPublisher, ResumeSource
from screening.infrastructure.adapters.dossier import dossier_sections, dossier_title
from screening.infrastructure.adapters.local import pdf_to_text

logger = get_logger(__name__)

def _mcp_error(server: str, exc: BaseException) -> ExternalServiceException:
    logger.warning("%s 호출 실패: %r", server, exc)
    return ExternalServiceException(
        f"{server}에 연결하지 못했습니다. 서버가 켜져 있는지, .env 설정이 맞는지 확인하세요.",
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        error_code="MCP_UNAVAILABLE",
    )

def _tool_payload(result: CallToolResult) -> Any:
    """도구 결과에서 구조화 데이터(없으면 텍스트 JSON)를 꺼냅니다."""
    if result.is_error:
        raise RuntimeError(" ".join(getattr(c, "text", "") for c in result.content))
    if result.structured_content is not None:
        data = result.structured_content
        return data["result"] if set(data) == {"result"} else data
    text = "".join(getattr(c, "text", "") for c in result.content)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text

class StreamableHttpCompensationChecker(CompensationChecker):
    def __init__(self, url: str):
        self._url = url

    async def check(self, years_of_exp: int, desired_salary: int | None) -> dict[str, Any]:
        try:
            async with RemoteMCPSessionFactory.connect_streamable_http(self._url) as session:
                result = await session.call_tool(
                    "check_salary_band",
                    arguments={"years_of_exp": years_of_exp, "desired_salary": desired_salary},
                )
                return _tool_payload(result)
        except Exception as exc:
            raise _mcp_error("사내 처우 MCP 서버", exc) from exc

class GoogleDriveMcpResumeSource(ResumeSource):
    """resume_path로 Drive 파일 ID 또는 gdrive:///<파일ID>를 받습니다.
    서버 최초 실행 전 `npx @modelcontextprotocol/server-gdrive auth`로 OAuth 인증을 마쳐야 합니다."""

    def __init__(self, command: str):
        self._command = command

    async def read_resume(self, resume_path: str) -> str:
        uri = resume_path if resume_path.startswith("gdrive:///") else f"gdrive:///{resume_path}"
        try:
            async with RemoteMCPSessionFactory.connect_stdio(self._command) as session:
                result = await session.read_resource(uri)
        except Exception as exc:
            raise _mcp_error("Google Drive MCP", exc) from exc

        texts = []
        for content in result.contents:
            if getattr(content, "text", None) is not None:
                texts.append(content.text)
            elif content.mime_type == "application/pdf":
                texts.append(pdf_to_text(base64.b64decode(content.blob)))
        return "\n".join(texts)

def _notion_blocks(state: dict[str, Any]) -> list[dict]:
    def rich(text: str) -> list[dict]:
        return [{"type": "text", "text": {"content": text[:1900]}}]

    blocks: list[dict] = []
    for heading, lines in dossier_sections(state):
        blocks.append({"object": "block", "type": "heading_2", "heading_2": {"rich_text": rich(heading)}})
        if lines and lines[0].startswith("```"):
            # Notion MCP 서버는 JSON처럼 보이는 문자열을 객체로 바꿔 보내므로(400 오류), key: value 줄로 씁니다.
            data = json.loads("\n".join(lines[1:-1]))
            code = "\n".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in data.items())
            blocks.append({"object": "block", "type": "code", "code": {"rich_text": rich(code), "language": "yaml"}})
            continue
        for line in lines:
            blocks.append({"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich(line.replace("**", ""))}})
    return blocks

class NotionMcpPublisher(DossierPublisher):
    """Notion MCP의 API-post-page 도구로 상위 페이지 아래에 심사 카드 페이지를 만듭니다."""

    def __init__(self, command: str, token: str, parent_page_id: str):
        self._command = command
        self._token = token
        self._parent_page_id = parent_page_id

    async def publish(self, state: dict[str, Any]) -> str:
        arguments = {
            "parent": {"page_id": self._parent_page_id},
            "properties": {"title": [{"text": {"content": dossier_title(state)}}]},
            "children": _notion_blocks(state),
        }
        try:
            async with RemoteMCPSessionFactory.connect_stdio(self._command, {"NOTION_TOKEN": self._token}) as session:
                result = await session.call_tool("API-post-page", arguments=arguments)
                page = _tool_payload(result)
            # Notion API 오류는 is_error 없이 {"object": "error", ...} 본문으로 돌아옵니다.
            if not isinstance(page, dict) or page.get("object") == "error" or not page.get("url"):
                raise RuntimeError(f"Notion 페이지 생성 실패: {str(page)[:500]}")
        except Exception as exc:
            raise _mcp_error("Notion MCP", exc) from exc
        return page["url"]
