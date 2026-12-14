# 지원서 '교육, 활동' 칸 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 공통 칸 지원서에 '교육, 활동'(ACTIVITY) 칸을 더하고, 파일 읽기 모델이 칸을 항목 내용으로 고르게 한다.

**Architecture:** 칸 종류 `ACTIVITY`와 카드 `Activity(name, where, start, end, lines, source)`를 backend 계약 타입, ai 계약 타입,
contract 샘플에 함께 더한다(Task 1). backend가 검증, 저장된 공고 이전, 이력서 그리기를 맡고(Task 2), ai 파일 읽기가 카드를
채우며(Task 3), ai 분석은 그리기만 하고 사실과 경력 개월에서는 뺀다(Task 4). 화면은 학력 카드 모양을 따른다(Task 5).

**Tech Stack:** Spring Boot (Java, Flyway, JUnit), Python (pydantic, pytest), React (React Hook Form, Zod, Vitest)

**Spec:** `docs/superpowers/specs/2026-12-14-activity-section-design.md`

## Global Constraints

- 칸 종류 `ACTIVITY`, 이름 `교육, 활동`, JSON 키 `activities`. 칸 순서는 CAREER, PROJECT, EDUCATION, ACTIVITY, CERTIFICATE.
- 카드: name 필수 100자 이하(`MAX_NAME`), where 50자 이하(`MAX_LABEL`), start와 end는 `YYYY.MM`이고 둘 다 비워도 된다,
  lines는 프로젝트와 같은 규칙(`MAX_LINES`=20, `MAX_LINE`=300), source. 칸 하나에 카드 20개(`MAX_ACTIVITIES`).
- 새 공고 기본값: 켜짐, 필수 아님. 블라인드에서도 켤 수 있다. 기존 공고에는 꺼진 칸으로 넣는다.
- 저장본에 `activities`가 없으면 빈 목록이다.
- 교육, 활동 카드는 사실, 기간, 경력 개월에 쓰지 않는다.
- 중앙점(U+00B7)을 새로 쓰지 않는다. 쉼표나 '와/과'를 쓴다.
- 실제 지원자 파일과 그 내용은 저장소에 넣지 않는다. 테스트는 가상 지원자를 쓴다.
- 검사: backend `./gradlew check`, frontend `npm run check`, ai `uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`.

## Review Focus

1. 이미 저장된 공고(`application_form`에 칸 넷)를 읽고 고칠 때 `validate`가 실패하지 않는다. → Task 2 리비전 테스트.
2. `activities`가 없는 예전 지원서 저장본을 backend와 ai가 빈 목록으로 읽는다. → Task 1 테스트.
3. 공고에서 ACTIVITY를 끈 경우 파일 읽기가 교육, 활동 항목을 다른 칸으로 옮기지 않고 버린다. → Task 3 테스트.
4. 블라인드 공고의 정리 보기에서 학교 이름이 들어간 교육, 활동 카드가 빠진다. → Task 4 테스트.
5. 교육, 활동 카드의 기간(교육, 과정 같은 낱말이 없는 '노을 4기')이 면접 Agent 경력 개월에 들어가지 않는다. → Task 4 테스트.

---

### Task 1: 계약 타입과 샘플

**Files:**
- Modify: `backend/src/main/java/com/hiremate/posting/ApplicationFormSpec.java` (SectionKind에 `ACTIVITY("교육, 활동")`, `defaults()`)
- Modify: `backend/src/main/java/com/hiremate/apply/ApplicationContent.java` (record `Activity`, 생성자 매개변수 `activities`)
- Modify: `backend/src/main/java/com/hiremate/apply/IntakeSlots.java` (record `Activity`, 필드 `activities`)
- Modify: `backend/src/main/java/com/hiremate/ai/application/IntakeOp.java` (`IntakeSlots.Activity activity`)
- Modify: 위 생성자를 부르는 곳 (`TestFixtures`, `ApplyTests` 등 컴파일러가 알려 주는 곳)
- Modify: `ai/src/hiremate_ai/contract.py` (`ContentActivity`, `ApplicationContent.activities`)
- Modify: `ai/src/hiremate_ai/agents/intake/types.py` (`SectionKind`, `SECTION_LABELS`, `Activity`, `IntakeSlots.activities`, `IntakeOp.activity`)
- Modify: `contract/ApplicantDetail.json`, `contract/IntakeReadRequest.json`, `contract/IntakeTurnRequest.json`,
  `contract/IntakeTurnResult.json`, `contract/IntakeReading.json`, 그 밖에 form sections나 content가 든 샘플
- Test: `backend/.../ai/ContractSampleTests.java`, `ai/tests/test_contract.py`, `ai/tests/agents/intake/test_slots.py`

**Interfaces:**
- Produces (Java):
  - `ApplicationContent(List<Career> careers, List<Project> projects, List<Education> education, List<Activity> activities, List<Certificate> certificates, List<Answer> answers)`
  - `ApplicationContent.Activity(String name, String where, String start, String end, List<String> lines, CardSource source)`
  - `IntakeSlots(careers, projects, education, activities, certificates)`, `IntakeSlots.Activity(String id, String name, String where, String start, String end, boolean current, List<Line> lines, CardSource source)`
  - `IntakeOp`의 addCard 대상에 `activity`
- Produces (Python):
  - `contract.ContentActivity(name: str, where: str | None, start: str | None, end: str | None, lines: list[str], source: CardSource | None)`, `ApplicationContent.activities: list[ContentActivity] = []`
  - `intake.types.Activity(id, name, where, start, end, current, lines: list[Line], source)`, `IntakeSlots.activities`, `IntakeOp.activity`
  - `SectionKind`에 `"ACTIVITY"`, `SECTION_LABELS["ACTIVITY"] == "교육, 활동"`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - contract 샘플 `ApplicantDetail.json`의 content에 activities 카드 하나(name `가상 백엔드 과정`, where `가상 교육원`,
    start `2025.01`, end `2025.06`, lines 한 줄, source RESUME), 폼 구성이 든 샘플마다 ACTIVITY 칸을 EDUCATION 다음에 넣는다.
  - ai `test_contract.py`: `test_content_without_activities_reads_empty` — `ApplicationContent.model_validate({"careers": []})`의
    `activities == []`.
  - backend `ApplicationContentTests`(없으면 `ApplyTests` 안에): JSON에 activities가 없는 content를 Jackson으로 읽으면
    `activities()`가 빈 목록이다.
- [ ] **Step 2: 실패 확인**
  Run: `cd ai && uv run pytest tests/test_contract.py -q` → FAIL (activities 없음, 샘플 왕복 불일치)
  Run: `cd backend && ./gradlew test --tests '*ContractSampleTests' --tests '*ApplyTests'` → 컴파일 실패 또는 FAIL
- [ ] **Step 3: 타입 구현** — 위 Interfaces 그대로. Java record는 compact 생성자에서 null 목록을 `List.of()`로 둔다(IntakeSlots와 같다).
  `defaults()`에 `new FormSection(SectionKind.ACTIVITY, true, false, false)`를 EDUCATION 다음에 넣는다.
- [ ] **Step 4: 통과 확인** — 위 두 명령 PASS. 이어 `cd ai && uv run pytest tests/agents/intake -q` PASS.
- [ ] **Step 5: Commit** — `feat: 지원서 교육, 활동 칸 계약 타입 추가`

### Task 2: backend 검증, 저장된 공고 이전, 이력서 그리기

**Files:**
- Modify: `backend/src/main/java/com/hiremate/apply/ApplicationContent.java` (`checked`, `MAX_ACTIVITIES = 20`)
- Modify: `backend/src/main/java/com/hiremate/apply/StructuredDocuments.java`
- Create: `backend/src/main/resources/db/migration/V70__application_form_activity.sql`
- Test: `backend/src/test/java/com/hiremate/apply/ApplyTests.java`, `StructuredDocumentsTests.java`,
  `backend/src/test/java/com/hiremate/posting/ApplicationFormSpecTests.java`, `PostingTests.java`

**Interfaces:**
- Consumes: Task 1의 `ApplicationContent.Activity`, `SectionKind.ACTIVITY`
- Produces: 이력서 서류의 '교육, 활동' 섹션. 카드마다 `Section(제목=joined(name, where, period(start, end, "진행 중")), 블록=lines 목록)`

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `ApplyTests`: 켠 ACTIVITY 칸에 카드 하나로 제출하면 저장되고, 이름이 빈 카드, 101자 이름, 51자 where, `2025.13` 기간,
    21개 카드, 끈 칸의 카드는 각각 400 INVALID_INPUT.
  - `ApplicationFormSpecTests`: `defaults()`의 ACTIVITY가 켜짐, 필수 아님. `validate(true)`(블라인드)가 켠 ACTIVITY를 받는다.
  - `StructuredDocumentsTests`: 카드 `가상 백엔드 과정 / 가상 교육원 / 2025.01~2025.06 / 줄 하나`를 그리면 이력서에
    제목 `교육, 활동` 섹션이 학력 섹션 다음에 있고, 카드 제목 글이 `가상 백엔드 과정`, `가상 교육원`, `2025.01`을 담고 줄이 목록이다.
    포트폴리오에서 온 활동 카드도 이력서에 그린다.
  - `PostingTests`: 칸 넷만 있는 `application_form` JSON을 DB에 직접 넣은 공고(리비전 전 상태)를 Flyway 리비전 뒤에 읽으면
    `validate`를 통과하고 ACTIVITY가 꺼져 CERTIFICATE 앞에 있다. 리비전을 테스트에서 직접 실행하기 어렵다면
    리비전 SQL을 같은 JSON에 적용해 결과를 견준다.
- [ ] **Step 2: 실패 확인** — `cd backend && ./gradlew test --tests '*ApplyTests' --tests '*StructuredDocumentsTests' --tests '*ApplicationFormSpecTests' --tests '*PostingTests'` → FAIL
- [ ] **Step 3: 구현**
  - `checked`: 카드 정리(`clean`), 개수 상한, `section(form, ACTIVITY, n)`, `filled(name, MAX_NAME)`, `within(where, MAX_LABEL)`,
    `lines(lines)`, `period(start, end, false)`, 출처 확인 목록에 activities 추가.
  - `StructuredDocuments.resume`: ACTIVITY 칸 차례에 `content.activities()`가 있으면 섹션. 출처와 관계없이 이력서에 그린다.
  - V70: `application_form`이 null이 아닌 행마다 `sections` 배열에서 CERTIFICATE 앞에
    `{"kind":"ACTIVITY","enabled":false,"required":false,"skills":false}`를 넣는다(이미 있으면 그대로).
- [ ] **Step 4: 통과 확인** — 위 명령 PASS, 이어 `./gradlew check` PASS.
- [ ] **Step 5: Commit** — `feat(be): 교육, 활동 칸 검증과 이력서 그리기`

### Task 3: ai 파일 읽기

**Files:**
- Modify: `ai/src/hiremate_ai/agents/intake/slots.py` (`MAX_CARDS`, `SECTION_KEYS`, `NAME_FIELDS`, `FIELDS`, `_OP_CARDS`, 줄을 다루는 칸 목록)
- Modify: `ai/src/hiremate_ai/agents/intake/reading.py` (`ActivityFill`, `Fill.activities`, `_SECTION_NAMES`, `_Builder.add`, `_activity`, `_name`, `_SYSTEM`)
- Modify: `ai/src/hiremate_ai/agents/intake/handlers.py`, `doubts.py` (칸 키 표와 줄을 가진 칸 목록에 activities)
- Test: `ai/tests/agents/intake/test_reading.py`, `test_slots.py`, `test_graph.py`

**Interfaces:**
- Consumes: Task 1의 `intake.types.Activity`, `IntakeSlots.activities`, `IntakeOp.activity`
- Produces: `ActivityFill(name: str, where: str | None, period: str | None, current: bool, blocks: list[int], lines: list[LineFill], unsure: list[UnsureLine])`

- [ ] **Step 1: 실패하는 테스트 쓰기** (`fixed_blocks`, `FakeLlm` 사용)
  - `test_activity_card_keeps_source_name_and_lines`: 블록 `가상 백엔드 과정 (2025.01 ~ 2025.06)`, `가상 교육원`, 줄 블록 하나.
    `Fill(activities=[ActivityFill(name="가상 백엔드 과정", where="가상 교육원", period="2025.01 ~ 2025.06", blocks=[1, 2], lines=[LineFill(blocks=[3])])])`
    → `slots.activities[0]`의 name, where, start `2025.01`, end `2025.06`, 줄 하나, source 쪽 `[1]`.
  - `test_activity_off_drops_cards`: 폼에서 ACTIVITY를 끄면 같은 Fill로 `slots.activities == []`이고 다른 칸도 비어 있다.
  - `test_activity_name_not_in_source_is_dropped`: 원문에 없는 이름이면 카드가 없다.
  - `test_system_prompt_names_activities_by_content`: 요청 칸 목록(`_sections`)에 `activities`가 들어가고, 프롬프트에
    `항목 내용으로 고른다`와 `activities:`가 있다.
  - `test_slots.py`: `addCard`에 activity, `addLine`과 `setLine`이 활동 카드에도 된다. 칸을 끄면 addCard가 거절된다.
- [ ] **Step 2: 실패 확인** — `cd ai && uv run pytest tests/agents/intake -q` → FAIL
- [ ] **Step 3: 구현**
  - `_activity`는 `_education`(이름, 기간)과 `_career`(줄, unsure)를 합친 모양. 이름은 `_value`로 원문 확인.
  - `_SYSTEM`의 칸 규칙을 설계의 '모델 지시문의 칸 규칙' 일곱 줄로 바꾼다(120자 줄 제한 안에서 나눈다).
  - `CertificateFill.name`의 설명을 `자격증, 면허, 어학 시험 이름`으로, `EducationFill.school`을 `학교 이름`으로 둔다.
- [ ] **Step 4: 통과 확인** — `uv run pytest tests/agents/intake tests/worker -q` PASS, `uv run ruff check && uv run mypy` 통과.
- [ ] **Step 5: Commit** — `feat(ai): 파일 읽기가 교육, 활동 카드를 채우기`

### Task 4: ai 분석 그리기와 경력 개월

**Files:**
- Modify: `ai/src/hiremate_ai/agents/analysis/application/cards.py` (`card_digest`, 카드 글 규칙)
- Modify: `ai/src/hiremate_ai/agents/generation/interview/agent.py` (`_career_evident`)
- Test: `ai/tests/agents/analysis/application/test_cards.py`, `ai/tests/agents/generation/interview/test_agent.py`

**Interfaces:**
- Consumes: Task 1의 `ContentActivity`, Task 2의 이력서 '교육, 활동' 섹션 글 모양(카드 글 규칙은 backend와 같아야 한다)

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_cards.py`:
    - `test_activity_cards_make_no_facts`: activities만 있는 content의 `card_facts(…, RESUME)`가 사실과 기간이 없다.
    - `test_digest_lists_activities`: `card_digest`에 제목 `교육, 활동` 섹션이 있고 항목이 카드 제목 글이다.
    - `test_blind_digest_drops_school_activity`: 블라인드면 이름에 `가상대학교`가 든 활동 카드가 빠진다.
  - `test_agent.py`: `test_activity_periods_are_not_career`: 공통 칸 지원자(content에 activities `노을 4기 2023.01~2026.07`,
    careers 없음), 이력서 글에 그 카드 제목 줄이 있을 때 조건 `경력 3년 이상` 빈틈에 `_career_evident`가 False.
- [ ] **Step 2: 실패 확인** — `cd ai && uv run pytest tests/agents/analysis/application/test_cards.py tests/agents/generation/interview/test_agent.py -q -k "activit"` → FAIL
- [ ] **Step 3: 구현**
  - `card_digest`: 자격 섹션과 같은 방식으로 `교육, 활동` 섹션(블라인드면 `education_term`에 걸리는 카드 제외).
  - `_career_evident`: 지원자에 content가 있으면 활동 카드 제목 글(이름, 기관, 기간을 이은 글)과 같은 줄을 `lines`에서 뺀 뒤 센다.
- [ ] **Step 4: 통과 확인** — 위 명령 PASS, 이어 ai 전체 검사 통과.
- [ ] **Step 5: Commit** — `feat(ai): 분석이 교육, 활동 카드를 그리고 경력에서 빼기`

### Task 5: 화면

**Files:**
- Modify: `frontend/src/lib/api/schema.d.ts` (`npm run api:generate`, 로컬 backend가 Task 2 코드로 떠 있어야 한다)
- Modify: `frontend/src/features/apply/structured.ts`, `intake.ts`, `ApplicationSlots.tsx`
- Modify: `frontend/src/features/posting/applicationForm.ts`, `ApplicationFormEditor.tsx`
- Modify: `frontend/src/pages/careers/MyApplicationPage.tsx`
- Test: `structured` 관련 테스트(`StructuredApplicationForm.test.tsx`), `intake.test.ts`, `ApplicationFormEditor.test.tsx`, `MyApplicationPage.test.tsx`

**Interfaces:**
- Consumes: Task 1의 JSON 모양(`activities`, `ACTIVITY`, IntakeOp `activity`)

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `StructuredApplicationForm.test.tsx`: 켠 '교육, 활동' 칸에서 카드를 더해 이름, 기관, 기간, 줄을 쓰고 제출하면 요청 본문
    `activities[0]`이 그 값이다. 이름을 비우면 제출되지 않는다.
  - `intake.test.ts`: `addCard`의 `activity`가 칸에 들어가고 slots ↔ 폼 값 변환이 activities를 지킨다.
  - `ApplicationFormEditor.test.tsx`: '교육, 활동' 켜기 체크가 있고 블라인드에서도 켤 수 있다.
  - `MyApplicationPage.test.tsx`: 제출한 활동 카드가 이름과 기간으로 보인다.
- [ ] **Step 2: 실패 확인** — `cd frontend && npx vitest run src/features/apply src/features/posting/ApplicationFormEditor.test.tsx src/pages/careers/MyApplicationPage.test.tsx` → FAIL
- [ ] **Step 3: 구현** — 학력 카드(`EducationCards`)와 프로젝트 줄 편집을 따라 `ActivityCards`를 만든다. 라벨 `교육, 활동`.
- [ ] **Step 4: 통과 확인** — 위 명령 PASS, 이어 `npm run check` PASS.
- [ ] **Step 5: Commit** — `feat(fe): 지원서 교육, 활동 칸 화면`

## 마지막 확인

- backend `./gradlew check`, frontend `npm run check`, ai 검사 전체를 다시 돌린다. Expected: 모두 통과.
- 로컬 스택을 새 코드로 다시 띄운다(`~/.hiremate/dev-enhanced/dev.sh restart`). 지원 화면 공고의 구성에 ACTIVITY를 켠다.
- 사용자의 이력서를 `INTAKE_EXTRACTOR=opendockit`과 `pdfbox`로 두 번씩 읽는다(스크래치 스크립트, 저장소에 넣지 않는다).
  Expected, 네 번 모두:
  - 교육, 활동: 가상 백엔드 과정, 노을 4기, 수상 2건
  - 학력: 가상대학교
  - 프로젝트: 샛별, 달빛, 가상 오픈소스 기여
  - 자격: 자격 3개
- 같은 포트폴리오를 한 번 읽어 주제 카드 4개가 그대로인지 본다.
- 결과를 PR 본문에 적는다(파일 내용은 적지 않는다).
