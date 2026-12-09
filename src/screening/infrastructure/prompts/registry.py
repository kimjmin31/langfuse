from typing import Any
from shared.core.config import settings
from shared.core.logger import get_logger
from shared.infra.observability import ObservabilityManager
from screening.domain.service.integration_service import PersonaPrompt, PromptRegistry
from screening.infrastructure.prompts.catalog import PROMPT_CATALOG, prompt_name, role_slug

logger = get_logger(__name__)

def _candidate_names(persona: str, target_role: str) -> list[str]:
    """직무 전용 프롬프트를 먼저, 없으면 default 프롬프트를 찾습니다."""
    names = [prompt_name(persona, role_slug(target_role))]
    default = prompt_name(persona, "default")
    if default not in names:
        names.append(default)
    return names

class LocalPromptRegistry(PromptRegistry):
    def get(self, persona: str, target_role: str) -> PersonaPrompt:
        for name in _candidate_names(persona, target_role):
            if name in PROMPT_CATALOG:
                return PersonaPrompt(name=name, version="local", template=PROMPT_CATALOG[name])
        raise KeyError(f"프롬프트가 없습니다: {persona}")

class LangfusePromptRegistry(PromptRegistry):
    """Langfuse Prompt Registry에서 label(기본 production)이 붙은 버전을 받아 씁니다.
    Langfuse에 해당 이름이 없거나 연결에 실패하면 로컬 원본으로 대체합니다."""

    def __init__(self, client: Any, label: str):
        self._client = client
        self._label = label
        self._local = LocalPromptRegistry()
        self._missing: set[str] = set()   # Langfuse에 없는 이름은 다시 조회하지 않습니다 (서버를 다시 켜면 초기화)

    def get(self, persona: str, target_role: str) -> PersonaPrompt:
        for name in _candidate_names(persona, target_role):
            if name in self._missing:
                continue
            try:
                prompt = self._client.get_prompt(name, label=self._label, type="text", max_retries=1)
            except Exception as exc:  # Langfuse SDK는 이름 없음·네트워크 오류를 모두 일반 예외로 던집니다.
                logger.debug("Langfuse 프롬프트 조회 실패 (%s): %s", name, exc)
                self._missing.add(name)
                continue
            return PersonaPrompt(name=name, version=f"langfuse-v{prompt.version}", template=prompt.prompt)
        logger.warning("Langfuse에 %s 프롬프트가 없어 로컬 원본을 씁니다.", persona)
        return self._local.get(persona, target_role)

def create_prompt_registry() -> PromptRegistry:
    client = ObservabilityManager.get_client()
    if client is None:
        return LocalPromptRegistry()
    return LangfusePromptRegistry(client, settings.LANGFUSE_PROMPT_LABEL)
