import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    # 텍스트 LLM 설정 (gpt-6-luna 추론 모델 기준)
    API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "openai")
    LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-6-luna")
    REASONING_EFFORT: str = os.getenv("REASONING_EFFORT", "low")

    # PostgreSQL 접속 정보 (AsyncPostgresSaver)
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5436/hr_screener_db",
    )

    # 커스텀 Streamable HTTP MCP 서버 (사내 연봉 밴드 조회)
    COMPENSATION_MCP_URL: str = os.getenv("COMPENSATION_MCP_URL", "http://127.0.0.1:8100/tools/mcp")

    # 이력서 수집처: local(로컬 폴더) | gdrive(Google Drive MCP)
    RESUME_SOURCE: str = os.getenv("RESUME_SOURCE", "local")
    GDRIVE_MCP_COMMAND: str = os.getenv("GDRIVE_MCP_COMMAND", "npx -y @modelcontextprotocol/server-gdrive")

    # 심사 카드 발행처: local(마크다운 파일) | notion(Notion MCP)
    PUBLISHER: str = os.getenv("PUBLISHER", "local")
    LOCAL_PUBLISH_DIR: str = os.getenv("LOCAL_PUBLISH_DIR", "published")
    NOTION_MCP_COMMAND: str = os.getenv("NOTION_MCP_COMMAND", "npx -y @notionhq/notion-mcp-server")
    NOTION_TOKEN: str = os.getenv("NOTION_TOKEN", "")
    NOTION_PARENT_PAGE_ID: str = os.getenv("NOTION_PARENT_PAGE_ID", "")

    # Langfuse (키가 비어 있으면 로컬 프롬프트 레지스트리를 쓰고 트레이싱은 끕니다)
    LANGFUSE_PUBLIC_KEY: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    LANGFUSE_SECRET_KEY: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    LANGFUSE_PROMPT_LABEL: str = os.getenv("LANGFUSE_PROMPT_LABEL", "production")

    # 토론·합의 루프 제어
    DEBATE_ROUNDS: int = int(os.getenv("DEBATE_ROUNDS", "2"))
    MAX_RECONCILIATION_ATTEMPTS: int = int(os.getenv("MAX_RECONCILIATION_ATTEMPTS", "2"))

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.LANGFUSE_PUBLIC_KEY and self.LANGFUSE_SECRET_KEY)

settings = Settings()
