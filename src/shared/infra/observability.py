from typing import Any
from shared.core.config import settings

class ObservabilityManager:
    """Langfuse 관제. LANGFUSE_PUBLIC_KEY / SECRET_KEY / BASE_URL은 SDK가 .env(os.environ)에서 읽습니다.
    키가 비어 있으면 트레이싱을 끄고 None을 돌려줍니다."""

    @staticmethod
    def get_client() -> Any | None:
        if not settings.langfuse_enabled:
            return None
        from langfuse import get_client
        return get_client()

    @staticmethod
    def get_langfuse_handler() -> Any | None:
        if not settings.langfuse_enabled:
            return None
        from langfuse.langchain import CallbackHandler
        return CallbackHandler()

    @staticmethod
    def flush() -> None:
        client = ObservabilityManager.get_client()
        if client is not None:
            client.flush()
