from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

@runtime_checkable
class ResumeSource(Protocol):
    """이력서 수집처 (로컬 폴더 / Google Drive MCP)"""
    async def read_resume(self, resume_path: str) -> str: ...

@runtime_checkable
class CompensationChecker(Protocol):
    """연차·희망 연봉을 사내 연봉 밴드와 비교 (커스텀 Streamable HTTP MCP)"""
    async def check(self, years_of_exp: int, desired_salary: int | None) -> dict[str, Any]: ...

@runtime_checkable
class DossierPublisher(Protocol):
    """심사 카드 발행처 (로컬 마크다운 / Notion MCP). 발행한 페이지의 URL을 돌려줍니다."""
    async def publish(self, state: dict[str, Any]) -> str: ...

@dataclass(frozen=True)
class PersonaPrompt:
    name: str
    version: str
    template: str      # {{변수}} 문법 (Langfuse 텍스트 프롬프트와 동일)

    def compile(self, **variables: Any) -> str:
        text = self.template
        for key, value in variables.items():
            text = text.replace("{{" + key + "}}", str(value))
        return text

@runtime_checkable
class PromptRegistry(Protocol):
    """직무별 심사 루브릭·페르소나 프롬프트 저장소 (로컬 / Langfuse)"""
    def get(self, persona: str, target_role: str) -> PersonaPrompt: ...
