# 지원서 확인 대화의 수정안 카드 구현 계획

**Spec:** `docs/superpowers/specs/2026-12-15-intake-suggestions-design.md`

계약 샘플(`contract/IntakeTurnResult.json`, `contract/IntakeTurnRequest.json`)은 먼저 고쳐 두었다. 두 작업은 이 계약만 보고
동시에 한다. 같은 파일을 고치지 않는다.

## 공통 규칙

- 저장소의 AGENTS.md를 따른다. 검사 규칙을 끄지 않는다. 의존성을 더하지 않는다.
- 중앙점(U+00B7)을 새로 쓰지 않는다.
- 동작마다 실패하는 테스트를 먼저 쓴다.
- 커밋하지 않는다. root가 검토한 뒤 커밋한다.

## 계약

| 어디 | 더한 것 |
|---|---|
| `IntakeQuestion` | `edits: [{id, place, before, after, target}]`. 없으면 빈 목록 |
| `IntakeInput.kind` | `DISMISS` |
| `IntakeOp` | `index` (정수나 null). `addCard`, `addLine`, `addSkill`, `moveLine`의 자리(0부터). null이면 맨 뒤, 길이를 넘으면 맨 뒤 |
| `setAnswer` | `text`가 빈 글이면 답을 비운다 |

`EDITS` 카드는 `options`가 빈 목록이고 `free`는 true, `index`와 `total`은 0이다. `target`은 지금 `targets`와 같은 참조다
(`c1.l3`, `c1.role`, `c1.skills`, `answers.q1`).

## 작업 1: ai

범위: `ai/`, `AGENTS.md`의 지원서 2단계(`agents/intake/`) 항목.

1. `types.py`, `slots.py`: 계약과 `index`, 빈 `setAnswer`.
2. 오타 찾기: 글 모으기, 모델 호출, 코드 확인, 이름 나누기. 새 모듈 `agents/intake/edits.py`.
3. ReAct 루프: 새 모듈 `agents/intake/assistant.py`. 지금 처리기를 도구로 감싸고 `request` 노드가 부른다. 쓰지 않게 된 계획
   코드는 지운다.
4. `graph.py`: `EDITS`, `CLARIFY` 질문, 답 처리, `DISMISS`.
5. 되묻기 도구: 답을 합쳐 루프를 다시 돈다. 두 번 상한.
6. 되돌리기 도구. 새 모듈 `agents/intake/undo.py`.

`ask` 노드는 재개할 때 처음부터 다시 실행된다. `interrupt` 앞에서 지금 칸 값으로 수정안을 거르면 지원자가 본 번호와
달라진다. 거르기는 답을 받은 뒤에 하고 상태에 저장한다.

## 작업 2: backend와 frontend

범위: `backend/`, `frontend/`, `contract/README.md`.

1. backend 레코드와 `Kind.DISMISS`, `prepare`의 입력 확인.
2. `npm run api:generate`로 `schema.d.ts` 갱신.
3. `intake.ts`: 타입, `applyOps`의 `index`와 빈 `setAnswer`, 수정안 고르기, 닫기, 대화를 잃었을 때 처리.
4. `IntakePanel.tsx`: 수정안 카드. 예시 문구에 "오타 확인해 줘".

## 작업 3: 파일에서 다시 찾기

작업 1을 검토해 커밋한 뒤 시작한다. 계약을 먼저 정해 커밋하고 ai와 backend, frontend로 나눈다.

1. 읽기 결과에 쪽별 파일 글을 더하고, 대화 턴 요청에 넘긴다. 공개 읽기 상태에는 넣지 않는다.
2. ai: 파일 찾기 도구, 원문과 쪽을 보이는 질문, 고른 글 넣기.
3. frontend: 예시 문구와 질문 카드 확인.

## 작업 4: 확인 (root)

1. 두 작업의 변경을 읽고 고칠 점을 작업자에게 보낸다.
2. `./gradlew check`, `npm run check`, ai 검사 네 가지를 함께 돌린다.
3. 로컬 모델과 실제 화면으로 spec의 확인 항목을 해 본다.
