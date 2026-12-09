import os
import shlex
import shutil
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client
from shared.core.logger import get_logger

logger = get_logger(__file__)

class RemoteMCPSessionFactory:
    """원격(Streamable HTTP) / 로컬 프로세스(stdio) MCP 세션 생성 매니저"""

    @staticmethod
    @asynccontextmanager
    async def connect_streamable_http(endpoint_url: str) -> AsyncGenerator[ClientSession, None]:
        """단일 HTTP 엔드포인트(POST)로 JSON-RPC를 보내고 응답을 스트리밍(chunked)으로 받는 세션"""
        logger.debug("[Remote MCP] Streamable HTTP 연결 시도: %s", endpoint_url)
        async with streamable_http_client(endpoint_url) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                logger.debug("[Remote MCP] 세션 핸드셰이크 완료: %s", endpoint_url)
                yield session

    @staticmethod
    @asynccontextmanager
    async def connect_stdio(command: str, env: dict[str, str] | None = None) -> AsyncGenerator[ClientSession, None]:
        """npx 등으로 띄우는 기성 MCP 서버(Google Drive, Notion) 세션"""
        program, *args = shlex.split(command)
        params = StdioServerParameters(
            command=shutil.which(program) or program,   # Windows에서는 npx.cmd 경로로 바꿔야 실행됩니다.
            args=args,
            env={**os.environ, **(env or {})},
        )
        logger.debug("[Remote MCP] stdio 서버 실행: %s", command)
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session
