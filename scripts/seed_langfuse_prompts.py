"""로컬 프롬프트 원본을 Langfuse Prompt Registry에 등록합니다.

실행: uv run python scripts/seed_langfuse_prompts.py
내용이 바뀐 프롬프트만 새 버전으로 등록하고, production 라벨을 그 버전으로 옮깁니다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from shared.core.config import settings  # noqa: E402
from screening.infrastructure.prompts.catalog import PROMPT_CATALOG  # noqa: E402
from shared.infra.observability import ObservabilityManager  # noqa: E402

def main() -> None:
    client = ObservabilityManager.get_client()
    if client is None:
        sys.exit(".env에 LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY를 넣은 뒤 실행하세요.")
    for name, template in PROMPT_CATALOG.items():
        try:
            current = client.get_prompt(name, label=settings.LANGFUSE_PROMPT_LABEL, type="text", cache_ttl_seconds=0, max_retries=1)
        except Exception:   # 아직 등록되지 않은 이름
            current = None
        if current is not None and current.prompt == template:
            print(f"변경 없음: {name} v{current.version}")
            continue
        prompt = client.create_prompt(
            name=name,
            prompt=template,
            type="text",
            labels=[settings.LANGFUSE_PROMPT_LABEL],
            tags=["hr-screener"],
            commit_message="로컬 원본 동기화",
        )
        print(f"등록: {name} v{prompt.version}")
    client.flush()

if __name__ == "__main__":
    main()
