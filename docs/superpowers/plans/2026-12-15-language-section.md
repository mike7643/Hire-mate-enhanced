# 어학 칸 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. 체크박스로 진행을 적는다.

**Goal:** 지원서 공통 칸에 어학(시험 이름, 점수나 등급, 취득 시기)을 더하고 파일 읽기, 확인 대화, 판정, 화면까지 잇는다.

**Architecture:** '교육, 활동' 칸과 같은 길로 계약 타입에 카드를 더한다. 서류 판정과 담당자 화면은 새 열 없이
`applications.certificates` 글(`certificateLines`)에 어학 줄을 더해 받는다.

**Tech Stack:** Spring Boot, Flyway, FastAPI, pydantic, React, Zod

**Spec:** `docs/superpowers/specs/2026-12-15-language-section-design.md`

## Global Constraints

- 종류 `LANGUAGE`, 이름표 `어학`, JSON 키 `languages`, 변경 명령의 카드 이름 `language`. 순서는 맨 뒤.
- name 100자 필수, score 50자 선택, date `YYYY.MM` 선택, 카드 10개까지.
- 새 공고는 켜짐(필수 아님), 기존 공고는 꺼짐. `languages`가 없으면 빈 목록이다.
- 점수는 원문이나 지원자 글에 있는 글만 넣는다. 시험 이름 목록을 코드에 두지 않는다.

## Review Focus

- 이름에 점수까지 적힌 답(`TOEIC 900`, `900`) → 이름 `TOEIC`, 점수 `900` (Task 2)
- 이름과 점수가 떨어져 적힌 표 + 어학 칸 꺼짐 → 자격 `TOEIC 900` (Task 2)
- "오픽 등급은 IH"처럼 떨어진 말 + 어학 칸 꺼짐 → 자격 `오픽 IH` (Task 3)
- 같은 시험 카드가 둘일 때 지우기, 되묻기 버튼이 점수로 구분된다 (Task 3)
- 예전 지원서(`languages` 없음)를 열고 고친다 (Task 1, 5)

### Task 1: 계약과 backend

**Files:** `ApplicationFormSpec`, `ApplicationContent`, `IntakeSlots`, `IntakeOp`, `V71__application_form_language.sql`, `contract/*.json`,
`contract.py`, `intake/types.py`; 테스트 `ApplicationContentTests`, `ApplicationFormSpecTests`, `ApplyTests`, `PostingTests`, `test_contract.py`

**Produces:** Java `ApplicationContent.Language(name, score, date, source)`, `IntakeSlots.Language(id, name, score, date, source)`,
`IntakeOp.language`; Python `ContentLanguage`, `intake.types.Language`, `IntakeOp.language`

- [ ] 실패 테스트: `languages` 없는 저장본은 빈 목록. `certificateLines`는 `정보처리기사 (2020.11)\nTOEIC 900 (2025.03)\nOPIc IH`이고 둘 다 없으면 null.
  꺼진 칸, 빈 이름, 101자 이름, 51자 점수, `2025.13`, 11개는 400. V71을 두 번 돌려도 꺼진 LANGUAGE가 맨 뒤에 한 번만 들어간다.
- [ ] 구현, `./gradlew check`, `uv run pytest tests/test_contract.py`, 커밋

### Task 2: 파일 읽기

**Files:** `intake/slots.py`(`exam_name(name, score) -> str`, `exam_line(name, score) -> str`), `intake/reading.py`(`LanguageFill`, `_language`),
테스트 `test_reading.py`, `test_slots.py`

- [ ] 실패 테스트: 어학 칸 채움, 원문에 없는 점수 비움, 같은 시험 다른 점수는 두 장, 점수 없는 같은 시험은 한 장, 어학 꺼짐이면 자격 카드,
  둘 다 꺼지면 버림, 이름에서 점수 떼기, 요청 칸 목록
- [ ] 구현, 커밋

### Task 3: 확인 대화

**Files:** `handlers.py`, `assistant.py`, `edits.py`, `undo.py`, `doubts.py`(`card_name`); 테스트 `test_graph.py`, `test_edits.py`

- [ ] 실패 테스트: 넣기, 점수 채우기, 다른 점수는 새 카드, `score` 바꾸기, 되돌리기, 어학 꺼짐이면 자격, 점수는 오타 검사에서 빠짐
- [ ] 구현, 커밋

### Task 4: 분석

**Files:** `cards.py`, `judge.py`, `assess.py`; 테스트 `test_cards.py`, `test_assess.py`

- [ ] 실패 테스트: 정리 보기의 `어학` 섹션 `TOEIC 900 (2025.03)`, 블라인드 거르기, 판정 이유 "자격, 어학 칸에"
- [ ] 구현, ai 전체 검사, 커밋

### Task 5: 화면

**Files:** `applicationForm.ts`, `ApplicationFormEditor.tsx`, `structured.ts`, `intake.ts`, `ApplicationSlots.tsx`, `MyApplicationPage.tsx`,
서류 보기와 접수 목록의 이름표, `schema.d.ts`(api-docs로 생성)

- [ ] 실패 테스트: 카드 입력과 제출 내용, 대화 명령 적용, 내 지원서 보기, 저장본에 `languages` 없음
- [ ] 구현, `npm run check`, 커밋

### Task 6: 마무리

- [ ] AGENTS.md에 바뀐 규칙이 있으면 고친다
- [ ] 실제 Gemma로 가상 이력서를 네 번 읽는다 (자격 2장, 어학 3장, 점수 일치)
- [ ] 네 영역 검사, 전체 차이 검토, push, PR, CI 통과 뒤 Rebase and merge
