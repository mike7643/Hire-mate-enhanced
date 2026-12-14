# 포트폴리오 읽기 개선 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 제출 전 파일 읽기(`intake/read`)가 포트폴리오에서 프로젝트 이름, 주제, 배경부터 결과까지 담은 카드 초안을 안정적으로 만들게 한다.

**Architecture:** backend가 작업 본문에 PDF 바이트를 함께 싣고, ai 워커가 OpenDocKit(`IsolatedConverter`)으로 쪽별 마크다운을 얻어 코드로 블록(제목 단계 포함)을 만든다. 정제 모델은 이 경로에서 부르지 않는다. 카드 만들기는 이름을 제목 블록에서 코드가 정하고, 주제마다 카드 하나를 두며, 모델이 낸 줄 글은 원문과 공백만 다를 때만 쓴다. 변환이 꺼졌거나 실패하면 지금 경로(PDFBox 글 + 정제)로 읽는다.

**Tech Stack:** Spring Boot 4 / Jackson 3 (backend), Python 3.13 / pydantic v2 / pytest / FakeLlm (ai), opendockit 0.4.x.

**Spec:** `docs/superpowers/specs/2026-12-14-portfolio-reading-design.md`

## Global Constraints

- 작업은 `docs/portfolio-reading-design` 브랜치에서 한다. `main`에 커밋하지 않는다.
- 커밋 메시지: `<type>(<scope>): <제목>` 한국어, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 중앙점(U+00B7)을 새 글(주석, 문서, 지시문, 커밋)에 쓰지 않는다.
- 검사: ai `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`, backend `cd backend && ./gradlew check`.
- 검사 규칙을 끄거나 `# noqa`로 숨기지 않는다. 필요해 보이면 멈추고 묻는다.
- 그림 설명기(describer)를 OpenDocKit에 넘기지 않는다. 지원 문서 본문은 OpenDocKit 변환과 `LlmClient`로만 간다.
- 카드 줄 상한(20, `MAX_LINES`)과 카드 형식(`IntakeSlots`, backend `ApplicationContent`)은 바꾸지 않는다.
- 이름 최대 100자(`MAX_NAME`), 줄 최대 300자(`MAX_LINE`)는 그대로다.
- 이 Agent의 호출 로그는 본문 없이 남긴다(`without_bodies`, 지금 그대로).
- 실제 지원자 PDF와 그 내용을 저장소에 넣지 않는다. 테스트는 지어낸 마크다운과 `tests/samples`를 쓴다.
- 새 의존성(`opendockit`)의 이유는 PR 본문에 적는다.

## Review Focus

1. 쪽에 제목이 하나도 없는 마크다운(스캔 아닌 단순 문서): 이름은 지금처럼 모델 값이 원문에 있으면 쓴다. Task 4 테스트로 고정.
2. 모델이 `topic_block`으로 제목이 아닌 블록이나 프로젝트 제목 자신을 가리킴: 주제 없이 프로젝트 이름만 쓴다. Task 4 테스트로 고정.
3. 모델이 다듬은 글이 낱말 하나를 바꿈, 또는 이웃하지 않은 블록을 이으라고 함: 원문 블록 글을 쓴다. Task 3 테스트로 고정.
4. OpenDocKit 변환이 예외를 던지거나 빈 글을 냄, 또는 `content`가 없는 예전 작업 본문: 지금 경로로 읽고 작업은 실패하지 않는다. Task 5 테스트로 고정.
5. 이력서(제목 단계가 거의 없음)에 바뀐 지시문이 쓰여도 경력, 학력, 자격 카드가 지금과 같이 나온다. Task 4의 기존 `test_reading.py` 테스트가 그대로 통과해야 한다.

---

### Task 1: 작업 본문에 PDF 바이트 싣기 (backend, 계약, ai 타입)

**Files:**
- Modify: `backend/src/main/java/com/hiremate/apply/IntakeReadRequest.java`
- Modify: `backend/src/main/java/com/hiremate/apply/ApplicationReadingService.java` (`parsed`)
- Modify: `contract/IntakeReadRequest.json`, `contract/README.md` (IntakeReadRequest 설명 한 줄)
- Modify: `ai/src/hiremate_ai/agents/intake/types.py` (`IntakeFile`)
- Test: `backend/src/test/java/com/hiremate/ai/IntakeTests.java`, `backend/src/test/java/com/hiremate/ai/ContractSampleTests.java`(기존 왕복), `ai/tests/test_contract.py`(기존 왕복), `ai/tests/agents/intake/test_reading.py`

**Interfaces:**
- Produces: Java `IntakeReadRequest.File(DocumentType type, List<PdfText.Page> pages, byte[] content)`. JSON 키 `content`, 표준 base64(줄바꿈 없음), 없으면 `null`.
- Produces: ai `IntakeFile.content: Base64Pdf | None = None`. `Base64Pdf`는 `types.py`에 두는 `Annotated[bytes, ...]`로, JSON에서 표준 base64 문자열을 읽고 같은 꼴로 쓴다(`base64.b64decode(validate=True)`, `base64.b64encode(...).decode()`). pydantic 내장 `Base64Bytes`는 줄바꿈을 넣으므로 쓰지 않는다.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - backend `IntakeTests.startPassesPostingAndUnresolvedDoubts`에서 잡은 `IntakeReadRequest`의 각 `File.content()`가 올린 파일의 바이트와 같은지 검사를 더한다.
  - ai `test_reading.py`에 `test_intake_file_reads_base64_content`: `IntakeFile.model_validate({"type": "PORTFOLIO", "pages": [], "content": "JVBERi0="})`의 `content == b"%PDF-"`, `model_dump(mode="json", by_alias=True)["content"] == "JVBERi0="`. `content` 키가 없으면 `None`.
- [ ] **Step 2: 실패 확인**
  Run: `cd backend && ./gradlew test --tests com.hiremate.ai.IntakeTests` → FAIL(`content()` 없음). `cd ai && uv run pytest tests/agents/intake/test_reading.py -k base64` → FAIL.
- [ ] **Step 3: 구현**
  - Java `File`에 `byte[] content`를 더한다(컴팩트 생성자에서 `content == null ? null : content.clone()`). `parsed()`는 `upload.content()`를 넘긴다. 다른 생성 지점은 컴파일러가 알려 준다.
  - 클래스 주석 "파일은 저장하지 않고 Java PDF 파서가 추출한 쪽만 넘긴다"를 "파일은 저장하지 않는다. Java PDF 파서가 추출한 쪽과 PDF 원본을 함께 넘긴다"로 고친다.
  - ai `Base64Pdf`와 `IntakeFile.content`를 더한다.
  - `contract/IntakeReadRequest.json`의 각 문서에 `"content": "JVBERi0="`를 더한다. README에 "content는 ai가 OpenDocKit으로 다시 읽는 PDF 원본(base64)" 한 줄.
- [ ] **Step 4: 통과 확인**
  Run: `cd backend && ./gradlew test --tests com.hiremate.ai.IntakeTests --tests com.hiremate.ai.ContractSampleTests` → PASS. `cd ai && uv run pytest tests/test_contract.py tests/agents/intake` → PASS.
- [ ] **Step 5: 커밋** `feat(be): 파일 읽기 작업에 PDF 원본 싣기`

### Task 2: 마크다운을 블록으로 (ai, 순수 함수)

**Files:**
- Create: `ai/src/hiremate_ai/agents/intake/markdown.py`
- Test: `ai/tests/agents/intake/test_markdown.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class MarkdownBlock: text: str; page: int; heading: int | None` (heading은 `#` 개수 1~6, 제목이 아니면 None).
- Produces: `def markdown_blocks(pages: list[tuple[int, str]]) -> list[MarkdownBlock]`. 입력은 (쪽 번호, 그 쪽 마크다운).

규칙(설계 2절):
- 제목 줄(`^#{1,6}\s+`)은 `#`을 뗀 글로 제목 블록 하나.
- 빈 줄로 나뉜 문단 안에서 글머리(`•`, `-`, `*`, `\d{1,2}[.)]` 뒤 공백)로 시작하는 줄은 새 블록을 시작하고, 그 밖의 줄은 앞 줄에 공백 하나로 잇는다. 글머리 표시는 뗀다.
- `[Image]`만 있는 줄, 빈 글은 버린다. 공백은 하나로 모은다.

- [ ] **Step 1: 실패하는 테스트 쓰기** (`test_markdown.py`)
  - `test_headings_keep_their_level`: `[(1, "# 별빛\n\n### Project - 1\n\n## 성능 개선 캐시 도입")]` → 블록 셋, heading 1, 3, 2, 글 "별빛", "Project - 1", "성능 개선 캐시 도입".
  - `test_wrapped_lines_join_and_bullets_split`: `"결과\n\n속도 개선: 조회를\n200ms로 줄임\n\n• 첫째\n• 둘째\n이어짐"` → "결과", "속도 개선: 조회를 200ms로 줄임", "첫째", "둘째 이어짐", 모두 heading None.
  - `test_image_placeholders_and_pages`: `[(1, "[Image]\n\n가"), (2, "나")]` → ("가", 1), ("나", 2).
- [ ] **Step 2: 실패 확인** `uv run pytest tests/agents/intake/test_markdown.py` → FAIL (모듈 없음).
- [ ] **Step 3: `markdown_blocks` 구현** (`markdown.py`, 모듈 주석은 한 줄로 역할을 적는다).
- [ ] **Step 4: 통과 확인** 같은 명령 → PASS.
- [ ] **Step 5: 커밋** `feat(ai): 파일 읽기용 마크다운 블록 나누기`

### Task 3: 줄 글 규칙 (공백만 다른 수정, 소제목 거르기)

**Files:**
- Modify: `ai/src/hiremate_ai/agents/intake/reading.py`
- Modify: `ai/src/hiremate_ai/agents/intake/slots.py` (`same_letters`)
- Test: `ai/tests/agents/intake/test_reading.py`, `ai/tests/agents/intake/test_slots.py`

**Interfaces:**
- Produces: `slots.same_letters(a: str, b: str) -> bool`: NFKC로 맞추고 모든 공백을 뺀 두 글이 대소문자까지 같으면 True.
- Produces: `reading.Block`에 `heading: int | None = None` 필드.
- Produces: `class LineFill(BaseModel): blocks: list[int]; text: str | None = None`. `CareerFill.lines`, `ProjectFill.lines`가 `list[LineFill]`이 된다(필드 설명: "한 일과 그 배경, 원인, 결과가 적힌 줄. blocks는 이웃한 블록 번호, text는 그 블록 글을 띄어쓰기만 다듬은 글").
- Consumes: 지금 `_Builder._lines(key, document, card, numbers, blocks)` → `_lines(key, document, card, lines: list[LineFill], blocks)`.

규칙:
- `blocks`가 하나이거나 연속 번호(정렬 후 1씩 증가)면 한 줄로 본다. 원문 글은 블록 글을 공백 하나로 이은 것이다. `text`가 있고 `same_letters(text, 원문)`이면 `" ".join(text.split())`을, 아니면 원문을 쓴다.
- 연속이 아니면 각 블록을 따로 한 줄로 두고 `text`는 버린다.
- 줄에 쓴 블록 번호는 모두 `_used_lines`에 표시한다. `line_blocks[line_id]`에는 첫 블록을 둔다.
- 제목 블록(`heading is not None`)은 줄에 넣지 않는다. 공백이 없고 4자 이하인 줄 글도 넣지 않는다.
- 그 뒤 `split_line`(300자 나누기)은 지금처럼 쓴다.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_slots.py::test_same_letters_ignores_only_spacing`: ("R edis 분산락", "Redis 분산락") True, ("Redis", "redis") False, ("Redis 락", "Redis 잠금") False.
  - `test_reading.py`(FakeLlm, 정제 함수로 블록을 고정): 
    - `test_spacing_only_rewrite_is_kept`: 블록 "R edis 기반 세션 분리", 모델 `LineFill(blocks=[n], text="Redis 기반 세션 분리")` → 줄 "Redis 기반 세션 분리".
    - `test_rewrite_with_changed_words_falls_back_to_source`: text "Redis 기반 세션 통합" → 줄 "R edis 기반 세션 분리".
    - `test_adjacent_blocks_join_into_one_line`: 블록 "조회를", "200ms로 줄임"(연속), text "조회를 200ms로 줄임" → 줄 하나.
    - `test_non_adjacent_blocks_stay_separate`: 블록 번호 1, 3 → 줄 둘, text 버림.
    - `test_heading_and_label_blocks_are_not_lines`: 제목 블록과 "결과" 블록을 lines로 줘도 줄에 없다.
  - 기존 테스트의 `lines=[1, 2]` 꼴 FakeLlm 응답을 `lines=[LineFill(blocks=[1]), LineFill(blocks=[2])]`로 고친다(기대값은 그대로).
- [ ] **Step 2: 실패 확인** `uv run pytest tests/agents/intake` → 새 테스트 FAIL.
- [ ] **Step 3: 구현** `same_letters`, `Block.heading`, `LineFill`, `_lines` 규칙. `UnsureLine`, `doubts.py`가 쓰는 `line_blocks` 동작은 그대로 둔다.
- [ ] **Step 4: 통과 확인** `uv run pytest tests/agents/intake && uv run mypy` → PASS.
- [ ] **Step 5: 커밋** `feat(ai): 카드 줄은 띄어쓰기만 다른 수정만 받기`

### Task 4: 이름은 제목에서, 주제마다 카드, 지시문

**Files:**
- Modify: `ai/src/hiremate_ai/agents/intake/reading.py` (`ProjectFill`, `_SYSTEM`, 블록 표시, `_Builder._project`)
- Test: `ai/tests/agents/intake/test_reading.py`

**Interfaces:**
- Consumes: Task 3의 `Block.heading`, `LineFill`.
- Produces: `ProjectFill.topic_block: int | None = None` (설명: "이 카드가 다루는 문제 해결 주제의 제목 블록 번호. 없으면 비운다").
- Produces: 모델에게 주는 블록 줄 `[{n}] (제목{level}) {text}`; 제목이 아니면 지금처럼 `[{n}] {text}`.

규칙(설계 3, 4절):
- 프로젝트 이름: 카드 블록(`fill.blocks` + 줄 블록) 가운데 가장 앞 쪽 번호의 쪽에서, 이 조각(chunk)의 제목 블록 중 `heading`이 가장 작은 것(같으면 앞 번호)의 글. 그 쪽에 제목 블록이 없으면 지금처럼 `_value(fill.name, ...)`.
- 주제: `topic_block`이 이 조각의 제목 블록이고 그 글이 프로젝트 이름과 `compact`로 다르면 이름은 `f"{프로젝트} / {주제}"`. 100자를 넘으면 주제 쪽을 잘라 100자에 맞춘다.
- 코드가 정한 이름도 `personal_fact` 검사를 거친다(걸리면 모델 이름 경로로).
- 같은 이름 카드 합치기(`_card`의 키)는 그대로라 여러 쪽에 걸친 주제가 하나로 모인다.
- `_SYSTEM`에 더하는 규칙(문장은 다듬어도 된다):
  - 포트폴리오는 문제 해결 단위(주제 제목, 배경, 원인이나 문제, 고려 대안, 작업 내용, 결과)로 쓰인 경우가 많다. 주제 하나를 카드 하나로 적고, 주제 제목 블록 번호를 topic_block에 적는다.
  - lines에는 한 일뿐 아니라 배경, 원인이나 문제, 고려 대안, 결과와 수치가 적힌 블록을 원문 순서대로 넣는다. 소제목 낱말만 있는 블록과 그림 속 라벨 조각은 넣지 않는다.
  - 줄바꿈으로 잘린 한 문장은 이웃한 블록 번호를 함께 적어 한 줄로 만든다. text에는 그 글을 띄어쓰기만 바로잡아 적고, 낱말을 바꾸거나 더하거나 빼지 않는다.
  - 기존 "한 일은 블록 번호로만 답한다", "글을 고쳐 쓰거나 요약하거나" 문장은 새 text 규칙과 맞게 고친다(띄어쓰기 외에는 고쳐 쓰지 않는다).

- [ ] **Step 1: 실패하는 테스트 쓰기** (FakeLlm, 제목 단계가 있는 고정 블록: 1 "(1) 별빛", 2 "(3) Project - 1", 3 "(2) 캐시 도입으로 조회 지연 해결", 4 "배경 글", 5 "(2) 인증 흐름 정리", 6 "작업 글"; 모두 1쪽, 6은 2쪽)
  - `test_project_name_comes_from_top_heading`: 모델 name "Project - 1", topic_block None → 카드 이름 "별빛".
  - `test_each_topic_is_its_own_card`: 모델이 topic_block 3(lines 4)과 topic_block 5(lines 6) 카드 둘 → 이름 "별빛 / 캐시 도입으로 조회 지연 해결", "별빛 / 인증 흐름 정리".
  - `test_topic_must_be_a_heading`: topic_block 4 → 이름 "별빛".
  - `test_without_headings_model_name_is_checked`: 제목 블록 없는 문서, 모델 name이 원문에 있으면 그 이름, 없으면 카드 없음(지금 동작).
  - `test_long_topic_is_trimmed_to_name_limit`: 주제 글 150자 → 이름 길이 100, "별빛 / "로 시작.
  - `test_prompt_marks_headings`: FakeLlm이 받은 user 글에 `[1] (제목1) 별빛`이 있다.
- [ ] **Step 2: 실패 확인** `uv run pytest tests/agents/intake/test_reading.py` → 새 테스트 FAIL.
- [ ] **Step 3: 구현** 위 규칙. 이력서 경로는 제목 블록이 없으면 지금과 같아야 한다.
- [ ] **Step 4: 통과 확인** `uv run pytest tests/agents/intake && uv run mypy` → PASS (기존 `test_reading.py` 포함, Review Focus 5).
- [ ] **Step 5: 커밋** `feat(ai): 포트폴리오 카드 이름은 제목에서, 주제마다 카드`

### Task 5: OpenDocKit 연결 (설정, 의존성, 워커)

**Files:**
- Modify: `ai/pyproject.toml`, `ai/uv.lock` (`uv add "opendockit>=0.4.2,<0.5"`)
- Modify: `ai/src/hiremate_ai/config.py` (`intake_extractor`), `ai/.env.example` (`INTAKE_EXTRACTOR=` 한 줄, 설명 주석)
- Create: `ai/src/hiremate_ai/agents/intake/extract.py`
- Modify: `ai/src/hiremate_ai/agents/intake/reading.py` (`read_files`, `_blocks`), `ai/src/hiremate_ai/agents/intake/__init__.py`
- Modify: `ai/src/hiremate_ai/worker/handlers.py` (`intake_handlers`), `ai/src/hiremate_ai/worker/__main__.py`
- Modify: `AGENTS.md` (ai 지원서 2단계 문단에 한 문장)
- Test: `ai/tests/agents/intake/test_extract.py`, `ai/tests/agents/intake/test_reading.py`, `ai/tests/worker/test_handlers.py`

**Interfaces:**
- Consumes: Task 1 `IntakeFile.content`, Task 2 `markdown_blocks`, Task 3 `Block.heading`.
- Produces: `config.Settings.intake_extractor: Literal["opendockit", "pdfbox"] = "opendockit"`.
- Produces: `extract.py`:
  - `MarkdownReader = Callable[[bytes], Awaitable[list[tuple[int, str]]]]` (쪽 번호, 그 쪽 마크다운).
  - `def opendockit_reader(converter: IsolatedConverter) -> MarkdownReader`: `await converter.convert(content, "upload.pdf")`의 `sections`에서 `kind == "page"`인 것을 `(section.index, section.text)`로. `describer`는 넘기지 않는다.
- Produces: `read_files(llm, request, normalize=None, on_file=None, markdown: MarkdownReader | None = None)`, `read_application_files(..., markdown=None)`, `intake_handlers(..., markdown: MarkdownReader | None = None)`.

규칙:
- `_blocks`: `markdown`이 있고 `file.content`가 있으면 먼저 `markdown_blocks(await markdown(file.content))`를 `Block(number, text, (page,), heading)`으로 번호 매겨 쓴다. 예외(`Exception`)나 빈 결과면 경고 로그(문서 종류와 예외 이름만)를 남기고 지금 경로(정제 → 쪽 글 줄)로 간다. 이 경로에서는 `normalize`를 부르지 않는다.
- 쪽 글이 전혀 없는 문서는 지금처럼 읽지 않는다(`ReadDocument.read=False`); OpenDocKit은 그림만 있는 쪽을 읽지 못하므로 판단 기준은 그대로 `pages` 글이다.
- 워커: `settings.intake_extractor == "opendockit"`면 intake 워커 시작 때 `IsolatedConverter(workers=1)`를 `AsyncExitStack`에 넣고 `opendockit_reader(converter)`를 `intake_handlers(markdown=...)`에 준다. 메모리, 시간 한도는 라이브러리 기본값에서 시작한다(설계상 만드는 사람 몫).
- macOS의 spawn 시작 방식 때문에 `IsolatedConverter`는 `__main__` 가드 안의 `main()`에서만 만든다(지금 구조가 그렇다). 임포트 시점에 만들지 않는다.

- [ ] **Step 1: 실패하는 테스트 쓰기**
  - `test_extract.py::test_reader_returns_page_sections`: `convert`가 `ConversionResult(sections=[Section(kind=PAGE, index=2, text="# A")] ...)`를 돌려주는 가짜 converter(같은 `convert` 메서드를 가진 작은 클래스) → `[(2, "# A")]`. describer 인자가 넘어가지 않았는지 확인.
  - `test_reading.py`:
    - `test_markdown_reader_replaces_normalization`: `content`가 있는 파일, `markdown`이 `[(1, "# 별빛\n\n작업 글")]`을 돌려주고 `normalize`가 불리면 실패하는 함수 → 모델이 받은 글에 `(제목1) 별빛`, 정제 안 불림.
    - `test_markdown_failure_falls_back`: `markdown`이 예외 → 정제 경로 블록으로 읽힌다(Review Focus 4).
    - `test_without_content_markdown_is_not_used`: `content=None` → `markdown` 안 불림.
  - `test_handlers.py::test_intake_read_passes_markdown_reader`: `intake_handlers(fake_llm, markdown=reader)`로 만든 처리기가 `content` 있는 요청에서 reader를 부른다.
- [ ] **Step 2: 실패 확인** `uv run pytest tests/agents/intake tests/worker/test_handlers.py` → FAIL.
- [ ] **Step 3: 구현** 의존성 추가(`cd ai && uv add "opendockit>=0.4.2,<0.5"`), 설정, `extract.py`, 경로 연결, 워커 연결, `.env.example`, AGENTS.md 한 문장:
  "제출 전 파일은 backend가 PDF 원본도 함께 보내고, 워커가 OpenDocKit(별도 프로세스, 그림 설명 없음)으로 쪽별 마크다운을 얻어 블록을 만든다(`INTAKE_EXTRACTOR`). 실패하거나 끄면 PDFBox 글과 정제로 읽는다. 포트폴리오 카드 이름은 제목 블록에서 코드가 정하고 주제마다 카드 하나를 두며, 모델이 낸 줄 글은 원문과 띄어쓰기만 다를 때만 쓴다."
- [ ] **Step 4: 통과 확인** `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest` → 모두 PASS.
- [ ] **Step 5: 커밋** `feat(ai): 파일 읽기에 OpenDocKit 마크다운 쓰기`

## 마지막 확인

- [ ] 전체 검사: `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest`, `cd backend && ./gradlew check`. Expected: 모두 통과.
- [ ] 직접 확인(커밋하지 않음): `~/.hiremate/dev-enhanced/dev.sh restart` 후 지원 화면(`/careers/ed859ff7-4fac-4b84-8f6d-da32959d8dd0/apply`)에 같은 이력서와 포트폴리오를 올리고 `application_readings`의 최신 결과를 본다. Expected:
  - 포트폴리오 카드 이름이 "샛별 / …", "달빛 / …" 꼴이고 주제 4개가 카드 4개다.
  - 각 카드에 배경, 원인이나 문제, 작업 내용, 결과 줄이 원문 순서로 있다.
  - "Redis", "chatbot"으로 띄어쓰기가 고쳐진 줄이 있다(모델이 고친 경우).
  - 이력서 카드(프로젝트 3, 학력 3, 자격 5)가 지금과 같다.
  - 같은 파일을 두 번 올려 카드 수와 이름이 같다.
  결과를 사용자에게 보고하고, 3쪽 두 단 영역처럼 남는 한계는 그대로 적는다.
