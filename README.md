# 채용 서류 심사 및 면접 가이드 자동화 에이전트 (HR AI Recruiting Screener)

이력서를 수집해 팩트를 추출·검증하고, 실무 기술 리드와 HR 인사 담당관이 토론한 뒤, 평가가 충돌하면 합의 노드에서 조건부 합격 같은 절충안을 도출합니다. 결과는 맞춤형 면접 질문지가 담긴 심사 카드로 발행합니다.

## 워크플로우

```
START → main_supervisor ─┬─(LLM 결정: screening_team)→ screening_team ─┐
          ▲               └─(LLM 결정: peer_review)───────────────────────┤
          │                                                ▼
          │                      tech_lead ⇄ hr_officer  (서로 발언권을 넘김, 최대 DEBATE_ROUNDS 라운드)
          │                                   ▼
          └─(합의 실패, 재심의 < 2회)── consensus ──(합의 또는 재심의 2회)→ publish_notion → END

screening_team (계층형 서브그래프)
  START → screening_lead ⇄ tools(ToolNode: read_resume, check_salary_band) → extract_facts → END
  (리드는 bind_tools로 MCP 도구를 직접 호출, 대화 messages는 서브팀 안에만 격리)
```

| 노드 | 하는 일 |
| --- | --- |
| `main_supervisor` | 채용 위원장. 구조화 출력(`SupervisorDecision`)으로 다음 단계(`screening_team` / `peer_review`)와 집중 지시를 정합니다. 재심의 때 피드백이 이력서 사실 재확인이면 서류 검증을, 관점 보완이면 토론만 다시 지시. 서류 검증 결과가 없으면 라우터가 서브팀으로 보냄(가드) |
| `screening_team` | 스크리닝 리드가 `read_resume`(로컬/Google Drive MCP), `check_salary_band`(커스텀 Streamable HTTP MCP)를 도구 호출로 실행 → `extract_facts`가 `ResumeFacts`로 정리. 리드가 도구를 빠뜨리거나 다른 숫자로 조회하면 `extract_facts`가 직접 수집·재조회. 도구 반복은 4회로 제한 |
| `tech_lead` / `hr_officer` | 위원장 지시 없이 서로 메시지를 주고받는 Peer 토론. 의견이 같으면 1라운드에서 끝나고, 다르면 `DEBATE_ROUNDS` 라운드까지 진행 |
| `consensus` | 충돌 지점(`conflict_reasons`)을 찾고 합격/불합격/조건부합격 중 하나의 판정과 1차 면접 질문 3개를 도출 |
| `publish_notion` | 심사 결과 요약표, 양측 코멘트, 면접 질문지, 토론 기록을 심사 카드로 발행(로컬 마크다운 / Notion MCP) |

## 구조

```
src/
├── compensation_mcp/     # 커스텀 Streamable HTTP MCP 서버 (FastAPI + FastMCP, 직급별 연봉 밴드)
├── shared/               # 설정, 로거, 예외, APIResponse, DB 풀, LLM 팩토리
│   └── infra/            # observability.py(Langfuse 관제), remote_mcp.py(Streamable HTTP·stdio MCP 세션)
├── screening/
│   ├── domain/           # state.py(전역·서브팀 상태), enums.py, models.py(구조화 출력),
│   │                     # service/(workflow_service·integration_service 포트)
│   ├── infrastructure/
│   │   ├── adapters/     # 로컬 이력서·마크다운 발행, MCP 클라이언트(처우·Drive·Notion)
│   │   ├── prompts/      # 직무별 페르소나 프롬프트 원본, 로컬/Langfuse 레지스트리
│   │   └── langgraph/    # nodes.py, tools.py(MCP 도구), workflow.py(서브그래프·조건부 분기), engine.py(ainvoke·이력)
│   ├── application/      # 입력 검증 + 유스케이스
│   └── presentation/     # REST 라우터, Jinja2 화면
├── wiring/               # 설정에 따라 어댑터를 골라 조립
└── main.py               # FastAPI 진입점 + lifespan(AsyncPostgresSaver)
```

## 실행

1. PostgreSQL (이 프로젝트 전용 컨테이너, 5436 포트)

   ```powershell
   docker run -d --name hr-screener-db -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=hr_screener_db -p 127.0.0.1:5436:5432 postgres:17
   ```

   이미 만든 컨테이너는 `docker start hr-screener-db`로 켭니다.

2. `.env.example`을 `.env`로 복사하고 `OPENAI_API_KEY`를 넣습니다. 나머지는 비워 두면 로컬 대체 구현으로 동작합니다.

3. 처우 MCP 서버 (터미널 1)

   ```powershell
   uv run uvicorn compensation_mcp.server:app --app-dir src --port 8100
   ```

4. 심사 API 서버 (터미널 2). Windows에서는 `--loop asyncio:SelectorEventLoop`가 꼭 필요합니다(psycopg 비동기 연결).

   ```powershell
   uv run uvicorn main:app --app-dir src --port 8001 --loop asyncio:SelectorEventLoop
   ```

5. 화면: http://127.0.0.1:8001/ , API 문서: http://127.0.0.1:8001/docs

## API

- `POST /v1/candidate/screen`: `{"thread_id", "resume_path", "target_role"(선택)}`로 전체 파이프라인을 `ainvoke`로 실행
- `GET /v1/candidate/{thread_id}/dossier`: 심사 상태, 실무/HR 토론 내역, 발행된 심사 카드 링크, PostgreSQL 체크포인트 이력

PowerShell에서 한글 본문을 보낼 때는 UTF-8로 보냅니다.

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8001/v1/candidate/screen -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes('{"thread_id":"cand_star_01","resume_path":"samples/resumes/backend_star_expensive.md"}'))
```

## 샘플 이력서 (모두 가상 인물)

| 파일 | 의도한 상황 | 실제 실행 결과 (gpt-6-luna) |
| --- | --- | --- |
| `backend_senior.md` | 성과 우수, 연봉 밴드 26.7% 초과 | 양측 합격 → 합격 |
| `backend_star_expensive.md` | 성과 매우 우수, 연봉 46.7% 초과, 5년 내 이직 4회 | 실무 합격 vs HR 불합격, 2라운드 토론 → "조정 불가" + 초과율 30% 이상 규칙으로 불합격 |
| `backend_mid_risky.md` | 성과 근거 부족, 연봉 37.9% 초과, 잦은 이직 | 양측 불합격 → 불합격 |
| `frontend_junior.md` | 성과 우수, 밴드 부합 | 양측 합격 → 합격 (프론트엔드 루브릭 적용) |

LLM 판단이라 실행할 때마다 결과가 조금씩 다를 수 있습니다.

## 외부 서비스 연동 (.env로 전환)

| 항목 | 기본값(로컬) | 실제 연동 |
| --- | --- | --- |
| 프롬프트 레지스트리 | `catalog.py`의 원본 | `LANGFUSE_PUBLIC_KEY/SECRET_KEY`를 넣고 `uv run python scripts/seed_langfuse_prompts.py`로 등록(내용이 바뀐 프롬프트만 새 버전). 런타임에 `production` 라벨 버전을 받아 쓰고, 없으면 로컬 원본으로 대체 |
| 트레이싱 | 끔 | Langfuse 키가 있으면 `CallbackHandler`로 전 과정을 한 트레이스로 남기고 `thread_id`를 세션 ID로 묶음, `langfuse_tags`(hr_screening 등) 부착 |
| 이력서 수집 | `RESUME_SOURCE=local` (.pdf/.md/.txt) | `RESUME_SOURCE=gdrive`, `resume_path`에 Drive 파일 ID. Google Cloud에서 Drive API를 켜고 OAuth 동의 화면(외부, 본인을 테스트 사용자로 추가)과 **데스크톱 앱** OAuth 클라이언트를 만든 뒤, 키 JSON 경로를 `GDRIVE_OAUTH_PATH`, 로그인 정보 저장 경로를 `GDRIVE_CREDENTIALS_PATH`로 지정하고 `npx -y @modelcontextprotocol/server-gdrive auth`로 로그인 (Windows는 기본 경로 계산이 틀려 두 변수가 필수). 이 패키지(2025.1.14)는 npm에서 지원 중단 표시가 있고 토큰을 갱신하지 않아 **로그인 후 약 1시간이 지나면 다시 `auth`** 해야 함 |
| 심사 카드 발행 | `PUBLISHER=local` (`published/*.md`) | `PUBLISHER=notion`, `NOTION_TOKEN`, `NOTION_PARENT_PAGE_ID`. 통합은 인증 방법 **API 토큰**(내부 통합)으로 만들고, 상위 페이지의 `···` → 연결에서 그 통합을 추가해야 함(안 하면 404 `object_not_found`). `@notionhq/notion-mcp-server` 2.6.1에서 확인 |

프롬프트 이름 규칙은 `hr-screener.{persona}.{role}`입니다. 직무 전용(`tech_lead.backend`, `tech_lead.frontend`)이 없으면 `default`를 씁니다.

## 테스트

```powershell
uv run pytest
```

LLM·MCP·DB 없이 가짜 모델과 MemorySaver로 위원장 라우팅(토론 재지시·서류 재검증·가드), 스크리닝 리드의 도구 호출(정상·누락 시 대체·숫자 불일치 재조회), 분기(조기 합의, 재심의 루프백, 재심의 한도 강제 확정), 직무별 프롬프트 바인딩, 심사 카드 내용, 연봉 밴드 경계값, MCP 프로토콜을 거친 도구 호출, Langfuse 대체 동작을 검증합니다.
