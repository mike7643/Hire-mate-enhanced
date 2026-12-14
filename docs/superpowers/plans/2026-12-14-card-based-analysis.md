# 본인 여부 빼기, 카드 기준 분석 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 서류 분석에서 본인 여부(actor, role)를 없애고, 공통 칸 지원서는 제출한 카드로 모델 없이 사실, 기간, 정리 보기를 만든다.

**Architecture:** PR 1은 ai 안에서 actor를 쓰는 분기를 먼저 걷어 내고 마지막에 필드와 지시문을 지운다. PR 2는 backend가 `ApplicantDetail.content`로 카드를 보내고, ai `cards.py`가 지금 모델 답과 같은 형식(`ExtractedFact`, `ExtractedPeriod`)과 `DocumentDigest`를 만들어 기존 `merge`, 저장, AI Chat 재사용 경로에 그대로 태운다.

**Tech Stack:** Python 3 (FastAPI, pydantic, pytest, mypy, ruff), Spring Boot (Java), openapi-typescript

**Spec:** `docs/superpowers/specs/2026-12-14-card-based-analysis-design.md`

## Global Constraints

- 중앙점(U+00B7)을 새 글(문서, 주석, 지시문, 커밋 메시지)에 쓰지 않는다. 단 backend `StructuredDocuments`가 그리는 구분자와 기술 줄 접두는 backend 코드의 값을 그대로 옮긴다(글자가 같아야 근거 인용이 맞는다).
- 검사: ai `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`, backend `cd backend && ./gradlew check`, frontend `cd frontend && npm run check`.
- 검사 설정, `# noqa`, `@SuppressWarnings`를 더하지 않는다.
- 커밋 메시지 `<type>(<scope>): <제목>`, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- PR 1 브랜치: `refactor/ai-remove-actor` (지금 브랜치 `feat/card-based-analysis`의 이름을 바꾼다. 설계와 계획 문서가 들어 있다). PR 2 브랜치: PR 1 위에 새로 만든 `feat/card-based-analysis`.

## Review Focus

1. 블라인드 공고의 카드 글: 내보낸 카드 글이 서류 글과 같게 가려져, 카드 사실의 근거가 버려지지 않고 학교 이름이 새지 않아야 한다 (Task 5 테스트).
2. 기간이 없거나 끝이 빈 카드: 기간 없는 카드는 기간을 만들지 않고, 끝이 비면 재직 중(`end=None`)이어야 한다 (Task 7 테스트).
3. 출처 없는 프로젝트 카드(지원자가 직접 쓴 카드, `source=None`): 포트폴리오 서류로 가야 한다 (Task 6 테스트).
4. 저장된 옛 분석 JSON(`actor`, `role` 포함): 읽을 때 오류 없이 무시돼야 한다 (Task 3 테스트).
5. 카드는 있는데 이력서 서류가 없는 지원서(경력 칸이 꺼진 공고): 포트폴리오만 카드 읽기로 가고 오류가 없어야 한다 (Task 9 테스트).

---

## PR 1: 본인 여부 빼기

### Task 1: 서류 분석의 actor 분기 걷어 내기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/judge.py`, `graph.py`, `highlight.py`, `table.py`, `context.py`, `present.py`
- Test: `ai/tests/agents/analysis/application/test_judge.py`, `test_highlight.py`, `test_table.py`, `test_present.py`, `test_graph.py`

**Interfaces:**
- Produces: 이 파일들은 `Fact.actor`, `CriterionResult.role`, `Actor`를 더 읽지 않는다. 필드 삭제는 Task 3이 한다.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_judge.py::test_met_is_kept_for_team_fact`: TEAM 사실만 근거인 항목에 모델이 MET를 답하면 결과 `verdict == Verdict.MET`.
  - `test_highlight.py::test_team_facts_can_be_notable`: `supported=True`인 TEAM 사실 2개가 후보 번호에 들어간다.
  - `test_table.py::test_team_only_source_keeps_level`: 출처 사실이 모두 TEAM이어도 HIGH 수준이 그대로다.
  - `test_present.py::test_verification_follows_supported`: `supported=False` 사실의 항목은 `Verification.UNCONFIRMED`, `supported=True`면 `None`. TEAM이어도 같다.
  - `test_graph.py`의 눈여겨볼 점 후보 테스트에 TEAM 사실이 후보 번호에 들어가는 경우를 더한다.
- [ ] **Step 2: 실행해 실패 확인**: `cd ai && uv run pytest tests/agents/analysis/application -k "team or supported" -v` → FAIL
- [ ] **Step 3: 구현**
  - `judge.py`: `JUDGE_RULES`의 role 줄과 "팀이 한 일" 근거 제외 문구, 사실 줄의 "본인 여부" 표시, 판정 형식의 `role` 필드, `_role`, MET를 낮추는 분기(345행), 결과의 `"role"` 키를 지운다. "계획, 예정, 학습 중인 일은 근거가 아니다"는 남긴다.
  - `graph.py` 260행, `highlight.py` 49, 51, 56, 75행: actor 조건 대신 `fact.supported`만 본다. `_ACTOR` 표시를 지운다.
  - `table.py`: 229~240행의 actor 분기와 `_ACTOR`, `_source`의 actor 반환을 지운다.
  - `context.py` 97행: `[{fact.kind}]`만 붙인다.
  - `present.py`: 194행 `verification=None if fact.supported else Verification.UNCONFIRMED`, 196행 `actor=` 인자 삭제, 213행 actor 조건 삭제.
- [ ] **Step 4: 실행해 통과 확인**: `cd ai && uv run pytest tests/agents/analysis -q` → 모두 PASS. actor를 기대하던 기존 테스트는 새 동작에 맞게 고친다.
- [ ] **Step 5: 커밋**: `refactor(ai): 서류 분석에서 본인 여부 분기 빼기`

### Task 2: AI Chat, 면접 질문, 리포트의 actor 걷어 내기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/root/toolkit.py`, `delegation.py`, `review.py`(모듈 설명), `ai/src/hiremate_ai/agents/generation/interview/agent.py`, `ai/src/hiremate_ai/agents/generation/report/bundle.py`, `enrich.py`
- Test: `ai/tests/agents/root/test_toolkit.py`, `test_delegation.py`, `ai/tests/agents/generation/interview/test_agent.py`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_toolkit.py::test_supported_team_fact_is_ok`: 저장된 분석의 TEAM 사실이 `supported=True`면 항목 상태 `"OK"`, 글이 `fact.statement` 그대로다(본인, 팀 표시 없음).
  - `test_delegation.py::test_items_follow_supported_only`: `supported=True` TEAM 사실은 `Verification.EVIDENCED`, 항목 글에 actor 표시가 없다.
  - `test_agent.py::test_team_fact_is_not_claim_gap`: `supported=True` TEAM 사실로는 CLAIM 후보가 생기지 않고, `supported=False` 사실은 "근거 문장이 주장을 충분히 받치지 못함" 후보가 생긴다.
- [ ] **Step 2: 실행해 실패 확인**: `cd ai && uv run pytest tests/agents/root tests/agents/generation -k "supported or team" -v` → FAIL
- [ ] **Step 3: 구현**
  - `toolkit.py`: `ACTOR_LABELS` 삭제, 570~572행 `cap = "OK" if fact.supported else "CHECK"`, 글은 `fact.statement`. 557행 설명을 고친다.
  - `delegation.py`: `DelegatedItem.actor`와 286~289행 표시, 185~187행을 `supported` 기준으로.
  - `review.py`: 모듈 설명의 "팀 사실을 본인 성과로 올릴 수 없다"를 지운다.
  - `interview/agent.py` 1437~1440행: TEAM, UNCLEAR 분기를 지운다.
  - `bundle.py`의 `role` 필드, `enrich.py`의 `_ROLE_LABELS`와 212, 228~229행을 지운다.
- [ ] **Step 4: 실행해 통과 확인**: `cd ai && uv run pytest tests/agents -q` → PASS
- [ ] **Step 5: 커밋**: `refactor(ai): AI Chat과 면접 질문에서 본인 여부 빼기`

### Task 3: actor 필드, 지시문, 그래프 속성 지우기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/types.py`, `extract.py`, `digest.py`, `reading.py`, `graph.py`(`REVIEW_VERSION`), `ai/src/hiremate_ai/db/profile.py`, `db/profile_store.py`, `AGENTS.md`
- Test: `ai/tests/agents/analysis/application/test_extract.py`, `test_store.py`, `ai/tests/test_profile_store.py`, `ai/tests/db/test_analysis_artifact.py`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_store.py::test_old_review_with_actor_loads`: `actor`, `role`이 든 옛 `ApplicationReview` JSON을 `ApplicationReview.model_validate_json`으로 읽으면 오류가 없다.
  - `test_extract.py::test_rules_do_not_ask_actor`: `"actor" not in EXTRACT_RULES`, `"actor" not in ExtractedFact.model_fields`, `"팀 성과를 개인 성과로 바꾸지 않는다" in EXTRACT_RULES`.
  - `test_digest.py::test_rules_do_not_filter_team`: `"본인 역할만" not in RESUME_RULES and "본인 역할만" not in PORTFOLIO_RULES`.
- [ ] **Step 2: 실행해 실패 확인**: `cd ai && uv run pytest tests/agents/analysis/application/test_store.py tests/agents/analysis/application/test_extract.py tests/agents/analysis/application/test_digest.py -v` → FAIL
- [ ] **Step 3: 구현**
  - `types.py`: `Actor`, `Fact.actor`, `CriterionResult.role` 삭제. `_Record`가 모르는 필드를 무시하는지 확인하고(pydantic 기본은 무시), 아니면 `extra="ignore"`를 둔다.
  - `extract.py`: 33행 actor 규칙, `ExtractedFact.actor`, 208행 삭제.
  - `digest.py`: "팀이 한 일은 빼고 본인 역할만" 두 곳 삭제, `EXPERIENCE_COLUMNS`의 "본인 수행 내용"을 "수행 내용"으로.
  - `reading.py`: `READING_VERSION = "document-reading-2"`. `graph.py`: `REVIEW_VERSION = "2026-12-14.1"`.
  - `profile.py` 14, 92행과 `profile_store.py`의 `actor`(92, 140, 181, 230, 315, 404, 426, 475행)를 지운다. Cypher의 `c.actor = item.actor`도 지운다.
  - `AGENTS.md`: 근거 검토 설명의 "(팀 사실, 역할 불분명, 미확인, 면접관 메모는 확인 필요)"를 "(미확인, 면접관 메모는 확인 필요)"로, 그래프 설명의 "항목에는 수행 주체(actor)와 한 일의 종류(action)를 적는다"를 "항목에는 한 일의 종류(action)를 적는다"로.
- [ ] **Step 4: 전체 검사**: `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest` → 모두 통과. `grep -rnw "Actor\|actor" src --include='*.py' | grep -v agents/intake` 결과가 없다.
- [ ] **Step 5: 커밋 후 PR 1 올리기**: `refactor(ai): 본인 여부 필드와 지시문 지우기`. PR 제목 `refactor(ai): 서류 분석에서 본인 여부 빼기`.

## PR 2: 카드 기준 분석

### Task 4: 카드 형식과 계약 샘플 (ai)

**Files:**
- Modify: `ai/src/hiremate_ai/contract.py`, `contract/ApplicantDetail.json`
- Test: `ai/tests/test_contract.py`

**Interfaces:**
- Produces (`hiremate_ai.contract`):
  - `CardSource(kind: Literal["RESUME", "PORTFOLIO", "CHAT"], pages: list[int] = [])`
  - `ContentCareer(company: str, role: str | None, start: str | None, end: str | None, lines: list[str] = [], source: CardSource | None = None)`
  - `ContentProject(name: str, where: str | None, start: str | None, end: str | None, team: str | None, lines: list[str] = [], skills: list[str] = [], source: CardSource | None = None)`
  - `ContentEducation(school: str, major: str | None, degree: str | None, start: str | None, end: str | None, source: CardSource | None = None)`
  - `ContentCertificate(name: str, date: str | None, source: CardSource | None = None)`
  - `ApplicationContent(careers, projects, education, certificates)` 모두 기본 빈 목록
  - `ApplicantDetail.content: ApplicationContent | None = None`

- [ ] **Step 1: 샘플 고치기**: `contract/ApplicantDetail.json`에 `content`(경력 1장: 한빛카드, 결제플랫폼팀, 2022.03, 끝 없음, 줄 1개 / 프로젝트 1장: 정산 배치 개편, 출처 PORTFOLIO, 기술 Kafka, 줄 1개)를 넣고, 이력서와 포트폴리오 서류의 `text`를 backend가 그 카드로 그린 글(`readingText`)로 바꾼다. 포트폴리오 서류를 하나 더한다.
- [ ] **Step 2: 실패 확인**: `cd ai && uv run pytest tests/test_contract.py -v` → 왕복에서 `content`가 사라져 FAIL
- [ ] **Step 3: 구현**: 위 타입을 `ContractModel`로 `contract.py`에 둔다.
- [ ] **Step 4: 통과 확인**: 같은 명령 → PASS
- [ ] **Step 5: 커밋**: `feat(ai): 지원서 카드를 계약 형식에 더하기`

### Task 5: backend가 카드를 내보내기

**Files:**
- Modify: `backend/src/main/java/com/hiremate/apply/ApplicantDetail.java`, `ApplicationService.java`, `ApplicationContent.java`(가리기 도우미), `frontend/src/lib/api/schema.d.ts`(다시 만듦)
- Test: `backend/src/test/java/com/hiremate/ai/ContractSampleTests.java`, `backend/src/test/java/com/hiremate/apply/ApplyTests.java`

**Interfaces:**
- Produces: `ApplicantDetail(ApplicantInfo info, String phone, String certificates, List<ApplicantDocument> documents, @Schema(nullable = true) ApplicationContent content)`
- Produces: `ApplicationContent masked(UnaryOperator<String> mask)`: 모든 글 칸(회사, 역할, 이름, 소속, 인원, 줄, 기술, 학교, 전공, 학위, 자격 이름)에 mask를 적용한 사본. 기간과 출처는 그대로.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `ApplyTests.detailCarriesSubmittedCards`: 공통 칸 지원서 제출 후 `detail(...).content().projects().get(0).name()`이 제출한 이름과 같다. PDF 지원서는 `content()`가 `null`.
  - `ApplyTests.blindDetailMasksCards`: 블라인드 공고에서 프로젝트 소속에 학교 이름을 넣어 제출하면, `content`의 소속 글이 같은 지원서 이력서나 포트폴리오 서류 `text`에 그대로 들어 있고 학교 이름은 없다.
- [ ] **Step 2: 실패 확인**: `cd backend && ./gradlew test --tests '*ApplyTests*' --tests '*ContractSampleTests*'` → FAIL (`ContractSampleTests`는 Task 4의 샘플 때문에)
- [ ] **Step 3: 구현**: `detail()`에서 `application.getContent()`가 있으면 서류와 같은 마스크로 가린 사본을 넣는다. 저장 때 블라인드면 `BlindMask.mask`, 이름을 가리는 기업이면 `BlindMask.maskApplicant(value, application.getName())`를 함께 쓴다 (`Identity`가 서류에 쓰는 규칙과 같게). `new ApplicantDetail(...)`을 부르는 다른 곳(`detailForAnalysis`, `StubRootAgent`)에 인자를 더한다.
- [ ] **Step 4: 통과 확인**: `cd backend && ./gradlew check` → 통과
- [ ] **Step 5: 화면 타입 다시 만들기**: 로컬 backend를 띄운 뒤(`~/.hiremate/dev-enhanced/dev.sh`) `cd frontend && npm run api:generate && npm run check` → 통과, `schema.d.ts`의 `ApplicantDetail`에 `content`가 생긴다.
- [ ] **Step 6: 커밋**: `feat(be): 지원자 상세에 제출한 카드 더하기`

### Task 6: 카드 글 그리기 규칙 맞추기 (ai)

**Files:**
- Create: `ai/src/hiremate_ai/agents/analysis/application/cards.py`
- Test: `ai/tests/agents/analysis/application/test_cards.py`

**Interfaces:**
- Produces:
  - `card_title(*parts: str | None) -> str`: backend `StructuredDocuments.joined`와 같음 (빈 값 빼고 backend와 같은 구분자로 잇기)
  - `card_period(start: str | None, end: str | None, ongoing: str) -> str | None`: `start`가 없으면 `None`, 있으면 `f"{start} ~ {end or ongoing}"`
  - `SKILL_PREFIX`: backend `StructuredDocuments.project`의 기술 줄 접두와 같은 문자열
  - `drawn_on(project: ContentProject) -> DocumentType`: 출처가 RESUME면 이력서, 그 밖(출처 없음 포함)은 포트폴리오

- [ ] **Step 1: 실패하는 테스트 쓰기**: `test_cards.py::test_titles_match_contract_sample`: Task 4 샘플의 카드로 만든 경력 제목(`card_title(company, role, card_period(start, end, "재직 중"))`), 프로젝트 제목(`card_title(name, card_period(start, end, "진행 중"))`), 기술 줄(`SKILL_PREFIX + ", ".join(skills)`)이 모두 샘플 서류 `text` 안에 있다. `test_cards.py::test_unsourced_project_goes_to_portfolio`: `drawn_on(ContentProject(..., source=None)) == DocumentType.PORTFOLIO`.
- [ ] **Step 2: 실패 확인**: `cd ai && uv run pytest tests/agents/analysis/application/test_cards.py -v` → FAIL
- [ ] **Step 3: 구현**: 위 네 가지를 `cards.py`에 둔다. 모듈 설명에 backend `StructuredDocuments`와 같은 규칙이라는 것을 적는다.
- [ ] **Step 4: 통과 확인**: 같은 명령 → PASS
- [ ] **Step 5: 커밋**: `feat(ai): backend와 같은 카드 글 규칙 두기`

### Task 7: 카드로 사실과 기간 만들기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/cards.py`
- Test: `ai/tests/agents/analysis/application/test_cards.py`

**Interfaces:**
- Consumes: Task 6의 함수, `extract.ExtractedFacts`, `ExtractedFact`, `ExtractedPeriod`, `extract.merge`
- Produces: `card_facts(content: ApplicationContent, document_type: DocumentType) -> ExtractedFacts`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_card_lines_become_facts`: 샘플 포트폴리오에 대해 `card_facts`의 줄 사실 하나가 `statement == evidence[0] == 줄 글`, `kind == "PROJECT"`, `experience == "정산 배치 개편"`, `action == ""`, `domains == []`.
  - `test_card_skills_become_facts`: 기술 Kafka가 `kind == "SKILL"`, `statement == "Kafka"`, `evidence == [SKILL_PREFIX + "Kafka"]`인 사실이 된다.
  - `test_card_periods`: 경력 카드는 `kind == "EMPLOYMENT"`, `start == "2022-03"`, `end is None`, `evidence == [경력 제목]`. 시작이 없는 카드는 기간이 없다.
  - `test_merge_keeps_card_facts`: `merge([샘플 서류], [card_facts(...)], date(2026, 12, 14))`가 줄 사실과 기간을 버리지 않고, 사실의 `experience`가 카드 이름 그대로다.
- [ ] **Step 2: 실패 확인**: `cd ai && uv run pytest tests/agents/analysis/application/test_cards.py -v` → FAIL
- [ ] **Step 3: 구현**: `document_type`이 RESUME면 경력, 이력서 프로젝트, 학력(EDUCATION 기간만), 자격(CERTIFICATE 사실)을, PORTFOLIO면 포트폴리오 프로젝트를 읽는다. 경력 줄의 `experience`는 회사 이름, 프로젝트 줄은 프로젝트 이름이고 `skills`는 그 카드의 기술이다. 기간 날짜는 `start.replace(".", "-")`.
- [ ] **Step 4: 통과 확인**: 같은 명령 → PASS
- [ ] **Step 5: 커밋**: `feat(ai): 제출한 카드로 사실과 기간 만들기`

### Task 8: 카드로 정리 보기 만들기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/cards.py`
- Test: `ai/tests/agents/analysis/application/test_cards.py`

**Interfaces:**
- Consumes: `types.DocumentDigest`, `DigestSection`, `DigestRow`, `extract.quotes_in`
- Produces: `card_digest(document: ApplicantDocument, content: ApplicationContent) -> DocumentDigest | None` (그릴 카드가 없으면 `None`)

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_portfolio_digest_from_cards`: 섹션 하나 `title == "프로젝트"`, `layout == "cards"`, `columns == ["기간", "소속", "내용"]`, 행 `title == "정산 배치 개편"`, `tags == ["Kafka"]`, `quotes`의 문장이 카드 줄.
  - `test_resume_digest_from_cards`: 경력 표 행 `cells == ["2022.03 ~ 재직 중", card_title("한빛카드", "결제플랫폼팀"), 첫 줄]`.
  - `test_card_without_quotable_line_is_dropped`: 줄이 없고 제목도 서류 글에 없는 카드는 행이 생기지 않는다.
- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현**: 이력서는 경력 표(`CAREER_COLUMNS`), 주요 경험 표(`EXPERIENCE_COLUMNS`: 이름, 줄들, 빈 칸), 기술과 자격 섹션. 포트폴리오는 위 칸의 카드 섹션. 행마다 `quotes_in([document], 그 카드의 줄 또는 제목)`이 비면 그 행을 뺀다.
- [ ] **Step 4: 통과 확인** → PASS
- [ ] **Step 5: 커밋**: `feat(ai): 제출한 카드로 서류 정리 보기 만들기`

### Task 9: 서류 읽기와 AI Chat에 카드 읽기 잇기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/reading.py`, `graph.py`(read 노드), `service.py`
- Test: `ai/tests/agents/analysis/application/test_reading.py`, `test_graph.py`, `test_service.py`

**Interfaces:**
- Consumes: `card_facts`, `card_digest`
- Produces: `read_documents(llm, documents, concurrency, *, blind=False, cached=None, content: ApplicationContent | None = None)`. `content`가 있으면 이력서, 포트폴리오 서류는 모델과 저장본을 쓰지 않고 `Reading(card_facts(...), digest=card_digest(...))`를, 저장할 답으로 `reading_type(document)(facts=..., periods=...)`를 돌려준다.
- Produces: `review_application_documents(llm, documents, *, extracted=None, blind=False, content: ApplicationContent | None = None)`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_reading.py::test_card_documents_skip_model`: 응답이 하나도 없는 `FakeLlm`으로 샘플 이력서, 포트폴리오를 `content`와 함께 읽으면 모델을 부르지 않고 사실과 정리 보기가 나온다. 자기소개서를 함께 넣으면 그 서류만 모델을 한 번 부른다.
  - `test_reading.py::test_card_answer_is_saved_shape`: 돌려준 저장 답이 `ResumeReading`, `PortfolioReading`이고 `facts`가 카드 사실과 같다.
  - `test_graph.py::test_review_uses_card_names`: `content`가 있는 지원자 분석 결과의 사실 `experience`가 카드 이름과 같다.
  - `test_reading.py::test_portfolio_only_content`: 경력 카드가 없고 포트폴리오 서류만 있어도 오류 없이 읽는다.
- [ ] **Step 2: 실패 확인** → FAIL
- [ ] **Step 3: 구현**: `graph.read`가 `context.applicant.content`를 `read_documents`에 넘긴다. `review_application_documents`는 `content`가 있으면 카드 서류의 추출을 `card_facts`로 채운다. `reading_recipe`의 지문에 카드 읽기 버전 문자열 `"cards-1"`을 더한다.
- [ ] **Step 4: 전체 검사**: `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest` → 통과
- [ ] **Step 5: 커밋**: `feat(ai): 공통 칸 지원서는 카드로 서류 읽기`

### Task 10: 마무리

- [ ] **Step 1**: `AGENTS.md`의 지원자 분석 설명에 "공통 칸 지원서의 이력서, 포트폴리오는 backend가 보낸 카드(`ApplicantDetail.content`)로 코드가 사실, 기간, 정리 보기를 만든다"를 더한다.
- [ ] **Step 2**: backend, frontend, ai 검사를 모두 돌려 통과를 확인한다.
- [ ] **Step 3**: 커밋 후 PR 2를 PR 1 위에 올린다. 제목 `feat(ai): 제출한 카드를 기준으로 지원서 분석하기`. 본문에 의존성 추가 없음을 적는다.
