# 지원자 프로필을 PostgreSQL로 옮기기: 작업 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지원자 프로필 저장소를 Neo4j 그래프에서 PostgreSQL `ai` 스키마 표로 옮기고 Neo4j를 프로젝트에서 뺀다. 밖에서 보이는 결과는 그대로다.

**Architecture:** `db/profile_store.py`의 공개 함수 이름과 동작은 그대로 두고 첫 인자만 그래프 드라이버에서 `AsyncSession`으로 바꾼다. 쓰는 쪽은 자기 세션을 넘기고 분석 원본과 함께 커밋한다. 읽는 쪽(도구, Root toolkit, 리포트)은 세션 팩토리(`Sessions`)를 받아 부를 때마다 세션을 연다.

**Tech Stack:** Python 3.13, SQLAlchemy 2 async, Alembic, PostgreSQL 17, pytest + Testcontainers.

**Spec:** `docs/superpowers/specs/2026-12-18-profile-postgres-design.md`

## Global Constraints

- 표는 `ai` 스키마에 둔다. 마이그레이션은 Alembic 리비전 하나, 헤드는 하나 (현재 헤드 `74bd1ef2b592`).
- 표 이름: `ai.application_profiles`, `ai.profile_claims`. 옛 표 `ai.candidate_profiles`, `ai.profile_items`는 같은 리비전에서 지운다.
- 운영의 그래프 프로필은 옮기지 않는다. 옮기는 명령을 만들지 않는다.
- 공개 함수: `save_profile`, `load_profiles`, `load_profile`, `load_company_names`, `profile_owner`. `import_profile`은 지운다.
- 저장은 커밋하지 않는다(flush만). 커밋은 부른 쪽이 한다.
- 조회는 언제나 `company_id`, `recruitment_id`로 거른다 (규칙 4).
- 기존 테스트의 기대값은 바꾸지 않는다. 예외 하나: 기술, 업무 분야 이름은 항목에 저장한 표기 그대로 돌려준다.
- 검사 규칙(`ruff`, `mypy`, 린트 설정)은 고치지 않는다. `# noqa`, `type: ignore`를 새로 달지 않는다.
- 글에 중앙점(U+00B7)을 쓰지 않는다. 새로 쓰는 주석과 문서 포함.
- 작업은 브랜치 `refactor/ai-profile-postgres`에서 한다. `main`에 커밋하지 않는다.

## Review Focus

1. 같은 지원서를 두 Agent가 동시에 저장: 두 저장이 차례로 실행되어 어느 쪽 항목도 사라지거나 두 번 들어가지 않아야 한다. (Task 1 테스트 `test_concurrent_saves_keep_both_agents`)
2. 저장 뒤 부른 쪽의 커밋이 실패: 프로필도 함께 되돌아가야 한다(이제 한 트랜잭션). (Task 2 테스트 `test_profile_rolls_back_with_artifact`)
3. 다른 기업, 채용의 지원서 ID로 조회: 아무것도 돌려주지 않아야 한다. (Task 1 기존 범위 테스트 유지)
4. 프로필 표가 아직 없는 DB(마이그레이션 전)에서 "출신" 검사: 지금처럼 마지막 회사만으로 진행하고 경고를 남겨야 한다. (Task 3 테스트 `test_origin_companies_survive_db_error`)
5. 같은 기술 이름을 대소문자만 다르게 두 항목에 저장: 각 항목은 자기 표기를 돌려준다. (Task 1 테스트 `test_keeps_each_claims_spelling`)

---

### Task 1: 표와 저장소

**Files:**
- Modify: `ai/src/hiremate_ai/db/profile.py` (표 정의 `ApplicationProfileRecord`, `ProfileClaimRecord` 추가, 모듈 설명을 표 기준으로)
- Modify: `ai/src/hiremate_ai/db/profile_store.py` (Cypher를 SQLAlchemy로)
- Delete: `ai/src/hiremate_ai/db/profile_legacy.py`, `ai/tests/db/test_profile_legacy.py`
- Create: `ai/src/hiremate_ai/db/migrations/versions/<rev>_profile_tables.py`
- Modify: `ai/tests/test_profile_store.py`, `ai/tests/db/test_profile.py` (`graph` 대신 `db_session`)

**Interfaces:**
- Produces (`db/profile_store.py`):
  - `async def save_profile(session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_id: UUID, agent: ItemAgent, items: Sequence[NewItem], fields: ProfileFields | None = None, stage_id: UUID | None = None, documents: Sequence[ApplicantDocument] = ()) -> CandidateProfile`
  - `async def load_profiles(session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_ids: Sequence[UUID]) -> list[CandidateProfile]`
  - `async def load_profile(session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_id: UUID) -> CandidateProfile | None`
  - `async def load_company_names(session: AsyncSession, *, company_id: UUID, recruitment_id: UUID, application_ids: Sequence[UUID]) -> set[str]`
  - `async def profile_owner(session: AsyncSession, application_id: UUID) -> tuple[UUID, UUID] | None`
  - `ProfileFields`, `NewItem`, `ProfileScopeError`는 그대로.
- Produces (`db/profile.py`): `ApplicationProfileRecord`(`ai.application_profiles`), `ProfileClaimRecord`(`ai.profile_claims`). `CandidateProfile`, `ProfileItem` 데이터 클래스는 그대로.

표 칸은 설계 문서의 "표" 그대로다. `profile_claims.application_id`는 `application_profiles.application_id`를 가리키고 `ondelete="CASCADE"`. `skills`, `domains`는 `ARRAY(Text)`, 기본값 빈 배열. 항목 순서는 `created_at`, `seq` 순. 돌려줄 때 `skills`, `domains`는 이름 순 튜플(지금과 같음).

- [ ] **Step 1: 브랜치를 만든다**

Run: `git switch -c refactor/ai-profile-postgres`

- [ ] **Step 2: 프로필 테스트를 `db_session`으로 옮기고 새 테스트를 더한다**

`tests/test_profile_store.py`, `tests/db/test_profile.py`에서 `graph` fixture를 `db_session`으로, 함수 첫 인자 `graph`를 `db_session`으로 바꾼다. 확인하는 값은 바꾸지 않는다. 그래프 노드를 직접 세는 테스트(Source, Experience 노드가 지워지는지 등)는 같은 뜻의 표 확인으로 바꾸거나, 표에 그 개념이 없으면 지운다. 지운 테스트는 커밋 메시지에 이름을 적는다. 새 테스트:

```python
async def test_keeps_each_claims_spelling(db_session: AsyncSession) -> None:
    # 같은 기업, 다른 지원서 두 개에 "Kafka", "kafka"를 저장
    ...
    assert first.items[0].skills == ("Kafka",)
    assert second.items[0].skills == ("kafka",)

async def test_concurrent_saves_keep_both_agents(database_url: str) -> None:
    # 세션 두 개로 같은 application_id에 APPLICATION, ASSESSMENT 항목을 asyncio.gather로 저장하고 각각 커밋.
    # 끝나면 테스트가 만든 줄을 지운다 (db_session 롤백 밖이므로)
    ...
    assert {item.agent for item in loaded.items} == {"application", "assessment"}
    assert len(loaded.items) == 2
```

- [ ] **Step 3: 실패를 확인한다**

Run: `cd ai && uv run pytest tests/test_profile_store.py tests/db/test_profile.py -q`
Expected: FAIL (`save_profile`이 아직 드라이버를 받음, 표 없음)

- [ ] **Step 4: 표 정의와 리비전을 만든다**

`db/profile.py`에 두 표를 더하고 `profile_legacy.py`와 그 테스트를 지운 뒤
`cd ai && uv run alembic revision --autogenerate -m "profile tables"`로 리비전을 만든다.
리비전에 두 표 생성과 옛 두 표 삭제만 들어 있는지 읽어 확인한다. downgrade는 옛 표를 다시 만들고 새 표를 지운다.

- [ ] **Step 5: `profile_store.py`를 표 기준으로 다시 쓴다**

- 잠금: `insert(ApplicationProfileRecord).on_conflict_do_nothing()` 뒤 `select(...).with_for_update()`로 프로필 줄을 잠그고 기업, 채용이 다르면 `ProfileScopeError`. 새로 만든 줄의 `status`는 `ProfileStatus.CHECK`, `summary`는 `""`(지금 `_MERGE_PROFILE`과 같게. 실제 값은 기존 `_merge_profile`을 읽어 맞춘다).
- 바꾸기: 같은 `agent`와 `stage_id`(null끼리 같다고 봄)의 항목을 지우고 새 항목을 넣는다. `fields`가 있으면 요약 값을 바꾼다. `updated_at`을 지금으로.
- `session.flush()` 뒤 `load_profiles`로 읽어 돌려준다. 커밋하지 않는다.
- `load_company_names`: 범위 안 지원서들의 `last_company`와 항목의 `experience` 중 비지 않은 것의 집합.
- `ensure_schema`, `import_profile`, `_LOCK_PROFILE`, `_CLAIM_GROUPS`, `_SET_TIMES`와 Cypher 문자열을 지운다. 모듈 설명에서 그래프 이야기를 표 기준으로 고친다.

- [ ] **Step 6: 테스트가 통과하는지 확인한다**

Run: `cd ai && uv run pytest tests/test_profile_store.py tests/db/test_profile.py tests/db/test_migrations.py -q` (마이그레이션 테스트 파일 이름은 `ls tests/db`로 확인)
Expected: PASS

- [ ] **Step 7: 커밋한다**

```bash
git add -A ai/src/hiremate_ai/db ai/tests/test_profile_store.py ai/tests/db
git commit -m "refactor(ai): 지원자 프로필을 PostgreSQL 표에 저장하기"
```

---

### Task 2: 저장하는 쪽

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/store.py` (`graph` 인자 삭제, 이미 연 `session`을 `save_profile`에 넘김)
- Modify: `ai/src/hiremate_ai/db/analysis_store.py` (`graph` 인자 삭제, `_save`의 `profile_owner`를 같은 세션 안에서 부름, `session_artifacts(session)`)
- Modify: `ai/src/hiremate_ai/api/assessment.py`, `ai/src/hiremate_ai/api/interview.py` (`GraphDep` 삭제, `analyze_and_save(data, llm, session)`)
- Modify: `ai/src/hiremate_ai/worker/handlers.py`의 평가, 면접 분기 (`graph` 인자 삭제)
- Test: `ai/tests/agents/analysis/application/test_store.py`, `test_cache.py`, `test_document_index.py`, `ai/tests/agents/analysis/assessment/test_assessment.py`, `ai/tests/agents/analysis/interview/test_interview.py`, `ai/tests/db/test_analysis_artifact.py`, `ai/tests/worker/test_handlers.py`

**Interfaces:**
- Consumes: Task 1의 `save_profile(session, ...)`, `profile_owner(session, ...)`.
- Produces:
  - `DbReviewStore.__init__(self, sessions: Sessions) -> None`
  - `DbAnalysisArtifacts.__init__(self, sessions: Sessions, *, commit: bool = True) -> None`
  - `def session_artifacts(session: AsyncSession) -> DbAnalysisArtifacts`
  - `assessment.analyze_and_save(data: AssessmentInput, llm: LlmClient, session: AsyncSession) -> AnalyzeResult`, `interview.analyze_and_save(data: InterviewAnalysisInput, llm: LlmClient, session: AsyncSession) -> AnalyzeResult`
  - `worker.handlers`의 팩토리에서 `graph` 매개변수 삭제.

- [ ] **Step 1: 테스트를 고치고 새 테스트를 더한다**

나열한 테스트에서 `graph` fixture와 `graph=` 인자를 지우고 `db_session`만 쓴다. 기대값은 그대로. 새 테스트 (`tests/db/test_analysis_artifact.py` 또는 `test_store.py` 중 서류 분석 저장을 다루는 곳):

```python
async def test_profile_rolls_back_with_artifact(db_session: AsyncSession) -> None:
    # 서류 분석 저장 경로에서 save_profile 다음 커밋 직전에 예외를 일으키고(monkeypatch로 session.commit을 실패시킴)
    # 같은 세션을 롤백한 뒤
    assert await load_profile(db_session, company_id=..., recruitment_id=..., application_id=...) is None
```

- [ ] **Step 2: 실패를 확인한다**

Run: `cd ai && uv run pytest tests/agents/analysis tests/db/test_analysis_artifact.py tests/worker -q`
Expected: FAIL (생성자와 함수가 아직 `graph`를 받음)

- [ ] **Step 3: 나열한 소스 파일에서 그래프 인자를 지우고 세션을 넘긴다**

`neo4j`, `db.graph`, `GraphDep`, `graph_driver` import를 모두 지운다. 문서 문자열의 그래프 설명도 고친다.

- [ ] **Step 4: 통과를 확인한다**

Run: `cd ai && uv run pytest tests/agents/analysis tests/db tests/worker -q`
Expected: PASS (읽는 쪽 테스트는 Task 3에서 고치므로 `tests/worker`의 리포트 분기가 실패하면 그 테스트만 Task 3으로 미룬다)

- [ ] **Step 5: 커밋한다**

```bash
git add -A ai/src ai/tests
git commit -m "refactor(ai): 분석 결과를 분석 원본과 한 트랜잭션으로 프로필에 저장하기"
```

---

### Task 3: 읽는 쪽

**Files:**
- Modify: `ai/src/hiremate_ai/tools/profile_lookup.py`, `ai/src/hiremate_ai/tools/profile_search.py`
- Modify: `ai/src/hiremate_ai/agents/root/toolkit.py` (`profile_evidence`, `db_profile_reader`, `db_company_reader`, `profile_toolkit`, `origin_companies`)
- Modify: `ai/src/hiremate_ai/agents/generation/report/enrich.py` (`DbStageItems`)
- Modify: `ai/src/hiremate_ai/api/profile.py`, `ai/src/hiremate_ai/api/report.py`, `ai/src/hiremate_ai/worker/handlers.py`의 리포트 분기
- Test: `ai/tests/test_profile_lookup.py`, `ai/tests/test_profile_read.py`, `ai/tests/test_profile_search.py`, `ai/tests/agents/root/test_toolkit.py`, `test_graph.py`, `test_memory.py`, `ai/tests/root_context.py`, `ai/tests/eval/test_root_eval.py`, `ai/tests/eval/test_dev_search_eval.py`, `ai/tests/worker/test_handlers.py`

**Interfaces:**
- Consumes: Task 1의 읽기 함수(`AsyncSession` 첫 인자). `Sessions` 타입은 `db/analysis_store.py`의 것을 쓴다.
- Produces:
  - `async def read_profile(sessions: Sessions, scope: ToolScope, application_id: UUID) -> CandidateProfile | None`
  - `def profile_tool(sessions: Sessions, *, resolve: ResolveRef) -> BaseTool`
  - `def profile_search(sessions: Sessions, *, terms: TermsOf = simple_terms) -> CandidateSearch`, `search_profiles(sessions: Sessions, scope, concepts, pool, *, terms) `(첫 인자만 바뀜)
  - `profile_evidence(sessions: Sessions)`, `db_profile_reader(sessions: Sessions)`, `db_company_reader(sessions: Sessions)`
  - `def profile_toolkit(sessions: async_sessionmaker[AsyncSession], *, embedder: Embedder | None = None) -> RootToolkit` (`graph` 삭제)
  - `DbStageItems.__init__(self, sessions: Sessions) -> None`
  - `async def read_profile_view(session: AsyncSession, request: ReadRequest) -> CandidateProfileView`, 라우터는 `SessionDep`
  - 테스트 도우미 (`tests/conftest.py`): `def sessions_of(session: AsyncSession) -> Sessions` (넘긴 세션을 빌려 주고 닫지 않음)
- 읽기 함수는 `async with sessions() as session:` 안에서 부른다.
- `origin_companies`의 `except (Neo4jError, DriverError)`는 `except SQLAlchemyError`로 바꾼다.

- [ ] **Step 1: 테스트를 고치고 새 테스트를 더한다**

나열한 테스트에서 `graph` fixture를 `db_session`과 `sessions_of(db_session)`로 바꾼다. 기대값은 그대로. 새 테스트 (`tests/agents/root/test_toolkit.py`):

```python
async def test_origin_companies_survive_db_error(caplog: pytest.LogCaptureFixture) -> None:
    # companies 읽기가 SQLAlchemyError를 내는 toolkit으로 "A사 출신" 검사
    assert await origin_companies(toolkit, context, ["A사 출신"]) == frozenset({"<context의 마지막 회사>"})
    assert "마지막 회사만으로" in caplog.text
```

- [ ] **Step 2: 실패를 확인한다**

Run: `cd ai && uv run pytest tests/test_profile_lookup.py tests/test_profile_read.py tests/test_profile_search.py tests/agents/root tests/worker -q`
Expected: FAIL

- [ ] **Step 3: 나열한 소스 파일에서 드라이버를 세션 팩토리로 바꾼다**

`graph_driver()`를 쓰던 기본값은 `session_factory()`로. 문서 문자열의 사용 예도 고친다.

- [ ] **Step 4: 통과를 확인한다**

Run: `cd ai && uv run pytest -q -m "not eval"` (eval 표시 방법은 `pyproject.toml`의 pytest 설정을 보고 맞춘다)
Expected: PASS

- [ ] **Step 5: 커밋한다**

```bash
git add -A ai/src ai/tests
git commit -m "refactor(ai): 프로필 조회와 검색을 PostgreSQL에서 읽기"
```

---

### Task 4: Neo4j 빼기

**Files:**
- Delete: `ai/src/hiremate_ai/db/graph.py`
- Modify: `ai/src/hiremate_ai/config.py` (`graph_uri`, `graph_user`, `graph_password` 삭제), `ai/.env.example` (`GRAPH_*` 줄 삭제)
- Modify: `ai/pyproject.toml` (`neo4j` 의존성 삭제, `testcontainers[neo4j,postgres]`를 `testcontainers[postgres]`로), `ai/uv.lock` (`uv lock`)
- Modify: `ai/tests/conftest.py` (`_open_graph`, `_closed_graph`, `no_graph`, `graph_server`, `graph`, neo4j import 삭제)
- Modify: `compose.yaml` (neo4j 서비스와 `neo4j-data` 볼륨), `compose.production.yaml` (neo4j 서비스, 볼륨, `GRAPH_URI`, `depends_on`의 neo4j, 비밀번호 주석)
- Modify: `AGENTS.md` (프로필 그래프, Neo4j, `GraphDep`, `graph_driver`, `graph` fixture, `profile_legacy` 설명을 표 기준으로; 규칙 9의 "프로필 그래프(Neo4j)" 삭제), `README.md` (구성도의 Graph, 데이터 표, compose 설명), `ai/tests/samples/README.md`의 관련 줄

- [ ] **Step 1: 남은 참조를 찾는다**

Run: `grep -rniE "neo4j|graph_driver|GraphDep|GRAPH_|profile_legacy|AsyncDriver" --include="*.py" --include="*.toml" --include="*.yaml" --include="*.md" --include=".env.example" . | grep -v "docs/superpowers"`
Expected: 위 파일들만 나온다

- [ ] **Step 2: 나열한 파일에서 지우고 고친 뒤 잠금 파일을 다시 만든다**

Run: `cd ai && uv lock`

- [ ] **Step 3: 참조가 남지 않았는지 확인한다**

Step 1의 명령을 다시 돌린다.
Expected: 출력 없음 (LangGraph의 "graph"는 패턴에 걸리지 않음)

- [ ] **Step 4: 전체 검사를 돌린다**

Run: `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`
Expected: 모두 통과. `docker compose -f compose.yaml config -q`도 통과.

- [ ] **Step 5: 중앙점이 없는지 확인한다**

Run: `git diff main --unified=0 | grep -n $'\u00b7'` (bash에서 실행)
Expected: 출력 없음

- [ ] **Step 6: 커밋한다**

```bash
git add -A
git commit -m "chore(ai): Neo4j 서버와 설정 빼기"
```
