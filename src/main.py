from contextlib import asynccontextmanager
from fastapi import FastAPI
from shared.core.exception_handlers import register_exception_handlers
from shared.core.logger import get_logger
from screening.presentation.routers.v1.router import router as screening_router
from screening.presentation.routers.web_router import router as web_router
from wiring import init_infrastructure, shutdown_infrastructure, wire_dependencies

logger = get_logger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("애플리케이션 시작: PostgreSQL 풀 및 AsyncPostgresSaver 초기화...")
    await init_infrastructure()
    yield
    logger.info("애플리케이션 종료: 리소스 해제...")
    await shutdown_infrastructure()

app = FastAPI(
    title="채용 서류 심사 및 면접 가이드 자동화 에이전트",
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)
wire_dependencies(app)
app.include_router(screening_router)
app.include_router(web_router)
