from fastapi import status
from langchain.chat_models import init_chat_model
from langchain_core.exceptions import (
    ModelAPIError,
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelNotFoundError,
    ModelPermissionDeniedError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.language_models import BaseChatModel
from shared.core.config import settings
from shared.core.exceptions import ExternalServiceException
from shared.core.logger import get_logger

logger = get_logger(__name__)

def get_llm() -> BaseChatModel:
    """모든 심사 에이전트가 공유하는 텍스트 추론 모델"""
    if not settings.API_KEY:
        raise ExternalServiceException(
            ".env에 OPENAI_API_KEY가 비어 있습니다. 키를 입력한 뒤 서버를 다시 실행하세요.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error_code="MODEL_KEY_MISSING",
        )
    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=settings.LLM_PROVIDER,
        api_key=settings.API_KEY,
        reasoning_effort=settings.REASONING_EFFORT,
    )

def to_model_exception(exc: ModelError) -> ExternalServiceException:
    """LangChain 표준 모델 예외를 사용자에게 보여줄 비즈니스 예외로 바꿉니다."""
    model_name = f"텍스트 모델({settings.LLM_MODEL})"
    logger.warning("%s 호출 실패: %s", model_name, exc)

    if isinstance(exc, ModelRateLimitError):
        return ExternalServiceException(
            f"{model_name} 사용량 한도를 초과했습니다. 잠시 후 다시 시도하세요.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            error_code="MODEL_RATE_LIMITED",
        )
    if isinstance(exc, (ModelAPIError, ModelConnectionError, ModelTimeoutError)):
        return ExternalServiceException(
            f"{model_name} 서비스가 일시적으로 응답하지 않습니다. 잠시 후 다시 시도하세요.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="MODEL_UNAVAILABLE",
        )
    if isinstance(exc, (ModelAuthenticationError, ModelPermissionDeniedError, ModelNotFoundError)):
        return ExternalServiceException(
            f"{model_name}을 사용할 수 없습니다. .env의 API 키와 모델 이름, 해당 키의 모델 사용 권한을 확인하세요.",
            status_code=status.HTTP_502_BAD_GATEWAY,
            error_code="MODEL_ACCESS_DENIED",
        )
    return ExternalServiceException(
        f"{model_name} 호출 중 오류가 발생했습니다.",
        status_code=status.HTTP_502_BAD_GATEWAY,
        error_code="MODEL_ERROR",
    )
