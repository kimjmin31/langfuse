"""사내 처우 기준 조회용 커스텀 Streamable HTTP MCP 서버.

FastAPI 앱에 FastMCP의 Streamable HTTP 앱을 마운트합니다. 클라이언트는 POST /tools/mcp 한 엔드포인트로
MCP JSON-RPC 메시지를 보내고, 서버는 같은 HTTP 응답을 스트리밍(chunked)으로 돌려줍니다.

실행: uv run uvicorn compensation_mcp.server:app --app-dir src --port 8100
"""
from fastapi import FastAPI
from fastmcp import FastMCP
from compensation_mcp.salary_band import SALARY_BANDS, evaluate_salary

mcp = FastMCP("CompensationMCP")

@mcp.tool()
def check_salary_band(years_of_exp: int, desired_salary: int | None = None) -> dict:
    """지원자의 연차와 희망 연봉(만원)을 받아 사내 직급별 표준 연봉 밴드와 비교합니다.
    status는 초과 / 부합 / 미달 / 미기재 중 하나입니다."""
    return evaluate_salary(years_of_exp, desired_salary)

@mcp.resource("compensation://salary-bands")
def salary_bands() -> str:
    """사내 직급별 표준 연봉 밴드 표"""
    return "\n".join(f"{grade}: {low}~{high}년차, {bmin}~{bmax}만원" for low, high, grade, bmin, bmax in SALARY_BANDS)

mcp_app = mcp.http_app(path="/mcp", transport="streamable-http")

app = FastAPI(title="Compensation MCP Server", lifespan=mcp_app.lifespan)

@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}

app.mount("/tools", mcp_app)
