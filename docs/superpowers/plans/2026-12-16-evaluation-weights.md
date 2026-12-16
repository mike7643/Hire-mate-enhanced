# 서류 평가 비중과 중요도 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. 체크박스로 진행을 적는다.

**Goal:** 회사가 영역 비중과 인재상 중요도를, 공고가 줄 중요도를 정하고, 게시하면 고정된 값으로 서류 전형 순서를 세운다.

**Architecture:** 값 타입은 `company` 모듈에 두고 `posting`이 공고의 값을 저장, 고정, 공개한다. `screening`은 저장된 항목 판정에
그 값을 곱해 순서만 계산한다. ai 서버, `ScreeningRubric`, `CandidateRow`, `contract/`는 바꾸지 않는다.

**Tech Stack:** Spring Boot, Flyway, React, TanStack Query, shadcn/ui

**Spec:** `docs/superpowers/specs/2026-12-16-evaluation-weights-design.md`

## Global Constraints

- 영역 비중은 각각 0~100, 5 단위, 합계 100. 처음 값 50, 20, 30. 줄 중요도는 낮음 1, 보통 2, 높음 3. 처음 값 보통.
- MET과 상만 충족으로 센다. 필수 자격요건은 보통으로 센다. 줄이 없는 영역은 0이다.
- 순서 값을 API, AI Chat, 리포트에 내보내지 않는다. 지원자용 공고에 비중, 중요도, 필수를 내보내지 않는다.
- 게시한 공고의 값이 null이면 지금의 개수 순서를 그대로 쓴다.
- 화면 문구와 문서에 중앙점을 쓰지 않는다.

## 파일

| 파일 | 할 일 |
|---|---|
| `V72__add_evaluation_weights.sql` | `companies.evaluation_weights`, `job_postings.evaluation_weights` jsonb null |
| `company/AreaWeights`, `Importance`, `ImportanceMarks`, `EvaluationSettings` | 값 타입 |
| `company/domain/CompanyEvaluation` | 회사 저장 모양 `(AreaWeights areas, ImportanceMarks talents)` |
| `posting/PostingEvaluation` | 공고 저장 모양과 화면에 주는 값 |
| `screening/application/WeightedFit` | 순서 값 계산 (순수 계산) |
| `features/company/EvaluationSettingsForm`, `AreaWeightFields`, `ImportanceSelect` | 설정 탭과 공유 부품 |
| `features/posting/importance.ts`, `EvaluationWeightsBox` | 공고의 줄 중요도와 비중 |

## Review Focus

- 앞뒤 빈칸이 있는 줄에 중요도를 주고 저장 → 줄과 같이 빈칸을 지우고 중요도가 남는다 (Task 2)
- 이 기능 전에 우대사항 필수를 켜 둔 초안을 열거나 바로 게시 → 높음으로 보이고 고정된다 (Task 2)
- 한 영역의 비중이 0이거나 줄이 없다 → 0으로 나누지 않고 나머지 영역으로 선다 (Task 3)
- 게시 뒤 인재상 제목이 바뀐다 → 오류 없이 보통으로 센다 (Task 3)
- 합계는 100이지만 5 단위가 아니거나 음수다(47, 23, 30 / 120, -20, 0) → 400 (Task 1)

### Task 1: 회사 설정 (backend)

**Files:** 위 `company/*`, `Company`, `CompanyService`, `CompanySettingsController`, `api/EvaluationSettingsRequest`, `V72`;
테스트 `company/CompanySettingsTests`, `company/ImportanceMarksTests`

**Produces:**
- `record AreaWeights(int qualification, int preference, int talent)`, `DEFAULT`, `AreaWeights checked()`(어기면 400 `INVALID_WEIGHTS`)
- `enum Importance { LOW, NORMAL, HIGH; int weight() }`
- `record ImportanceMarks(List<String> high, List<String> low)`, `NONE`, `Importance of(String text)`, `ImportanceMarks within(Collection<String> texts)`.
  null은 빈 목록, 같은 글은 한 번, 둘 다에 있으면 high만 남긴다
- `record EvaluationSettings(AreaWeights areas, List<TalentImportance> talents)`,
  `TalentImportance(String title, Importance importance, boolean fromCompanyText)`
- `CompanyService.evaluationSettings(UUID)`, `updateEvaluationSettings(UUID, AreaWeights, Map<String, Importance>)`
- `GET, PUT /api/companies/me/evaluation-settings`. PUT 본문 `{areas, talents: [{title, importance}]}`

- [x] 실패 테스트 `savesEvaluationSettings`: 처음 값은 50, 20, 30이고 인재상은 보통이다. 40, 20, 40과 "협업" HIGH를 저장하고 다시 읽는다.
  회사 글에서 뽑은 요소는 `fromCompanyText`가 true다. 지금 인재상에 없는 제목은 저장하지 않는다.
- [x] 실패 테스트 `rejectsInvalidAreaWeights`: (50, 20, 20), (47, 23, 30), (120, -20, 0)은 400 `INVALID_WEIGHTS`이고 저장값은 그대로다.
- [x] 실패 테스트 `keepsMarksOfTalentsMissingForNow`: 회사 글이 바뀌어 잠깐 빠진 요소의 중요도는 다른 값을 저장해도 남는다.
- [x] 구현, `./gradlew test --tests '*CompanySettingsTests' --tests '*ImportanceMarksTests'` 통과

### Task 2: 공고의 값과 게시 고정 (backend)

**Files:** `posting/PostingEvaluation`, `JobPosting`, `PostingService`, `PostingView`, `PostingContentRequest`, `PostingController`;
테스트 `posting/PostingTests`

**Consumes:** Task 1의 타입과 `CompanyService.evaluationSettings`

**Produces:**
- `record PostingEvaluation(@Nullable AreaWeights areas, ImportanceMarks qualifications, ImportanceMarks preferred, @Nullable ImportanceMarks talents)`.
  `areas`가 null이면 회사 설정을 따른다. `talents`는 게시할 때만 채운다
- `PostingView.evaluation`: `PostingView.Evaluation(@Nullable AreaWeights areas, AreaWeights companyAreas, ImportanceMarks qualifications, ImportanceMarks preferred)`.
  이 기능 전에 게시한 공고면 null
- `PostingContentRequest.evaluation`: `(areas, qualifications, preferred)`. 빼면 저장된 값을 그대로 둔다
- `Optional<PostingEvaluation> PostingService.evaluation(UUID companyId, UUID recruitmentId)`: 게시한 공고의 고정된 값

규칙: `requiredPreferred`와 `evaluation.preferred.high`는 늘 같다. 어느 쪽으로 저장해도 다른 쪽이 따라간다.
필수로 표시한 자격요건과 공고에 없는 줄의 중요도는 지운다.

- [x] 실패 테스트 `importanceFollowsLinesAndLocksOnPublish`: 빈칸이 붙은 줄의 중요도 저장, 공고에 없는 줄 제외, 필수 줄의 중요도 제외,
  본문에서 빠지거나 AI 수정안으로 바뀐 줄 제외, 우대사항 높음이 `required.preferred`에 나타남, 지원자용 공고에 `evaluation` 없음
- [x] 실패 테스트 `publishFreezesEvaluation`: 비중을 정하지 않은 초안은 회사 설정을 따라 바뀌고, 게시한 뒤에는 회사 설정이 바뀌어도 그대로다.
  게시한 뒤 저장은 409. 초안에서 정한 비중은 회사 설정보다 먼저다. 잘못된 비중은 400
- [x] 실패 테스트 `oldRequiredPreferredReadsAsHigh`: DB 칸이 null이고 `required_preferred`만 있는 초안은 높음으로 보이고 게시하면 고정된다
- [x] 실패 테스트 `rubricVersionIgnoresWeights`: 비중과 자격요건 중요도를 바꿔도 `screeningRubric().criteriaVersion()`이 같다
- [x] 구현, `./gradlew test --tests '*PostingTests' --tests '*PostingRubricTests'` 통과

### Task 3: 지원자 순서 (backend)

**Files:** `screening/application/WeightedFit`, `ScreeningService`, `StageOverview`;
테스트 `screening/application/WeightedFitTests`, `screening/ScreeningTests`

**Consumes:** `PostingService.evaluation`, `PostingEvaluation`

**Produces:**
- `WeightedFit.of(PostingEvaluation evaluation, List<ScreeningRubric.Criterion> criteria, List<String> talents)`,
  `long value(Map<String, CriterionMark> marks, Collection<String> highTalents)`. 세 영역의 중요도 합을 곱한 공통 분모로 계산해
  정수로 견준다. 줄이 없는 영역의 분모는 1로 둔다
- `StageOverview.weights`: `@Nullable AreaWeights`. 서류 전형이고 고정된 값이 있을 때만

- [x] 실패 테스트 `WeightedFitTests`: Kafka(HIGH)만 충족 > 오픈소스(LOW)만 충족, 비율은 3:1. 우대사항 8줄을 모두 충족한 값과 1줄짜리를
  모두 충족한 값이 같다. PARTIAL은 0. 빈 영역과 비중 0은 0. 같은 충족은 같은 값
- [x] 실패 테스트 `documentStageSortsByFrozenWeights`: 공고의 줄 중요도로 개수 순서와 다른 순서가 된다. 필수 미충족은 맨 아래.
  게시한 뒤 회사 비중과 인재상 제목을 바꿔도 남은 항목의 순서가 유지된다. `overview.weights`가 게시한 값이다
- [x] 실패 테스트 `oldPostingsKeepCountOrder`: DB 칸을 null로 만든 게시 공고는 개수 순서이고 `overview.weights`는 null이다
- [x] 구현, `./gradlew check` 전체 통과

### Task 4: 회사 설정 탭 (frontend)

**Files:** `lib/api/schema.d.ts`(생성), `features/company/api.ts`, `EvaluationSettingsForm.tsx`, `AreaWeightFields.tsx`, `ImportanceSelect.tsx`,
`pages/hr/SettingsPage.tsx`; 테스트 `EvaluationSettingsForm.test.tsx`

**Produces:**
- `AreaWeightFields({ value, onChange, disabled })`, `weightProblem(areas): string | null`(합계가 모자라거나 넘는 만큼, 5 단위가 아님을 알린다)
- `ImportanceSelect({ label, value, onChange, disabled })`. `Importance` 값은 `LOW | NORMAL | HIGH`, 이름은 낮음, 보통, 높음
- `useEvaluationSettings()`, `useSaveEvaluationSettings()`

- [x] 실패 테스트: 합계가 90이면 `10%가 남았어요`가 보이고 저장 버튼이 꺼진다. 100으로 맞추고 협업을 높음으로 바꿔 저장하면 그 본문을 보낸다.
  회사 글에서 뽑은 인재상에 `회사 글에서 찾음`이 보인다. 인재상이 없으면 회사 소개로 가는 안내가 보인다
- [x] backend를 띄워 `schema.d.ts` 생성, 구현, `npx vitest run src/features/company` 통과

### Task 5: 공고 편집, 게시, 서류 전형 (frontend)

**Files:** `features/posting/importance.ts`, `EvaluationWeightsBox.tsx`, `BulletListField.tsx`, `PostingEditor.tsx`, `api.ts`,
`pages/hr/PostingPublishPage.tsx`, `features/screening/CandidateList.tsx`, `features/report/ReportWindow.tsx`, `DistributionView.tsx`;
테스트 `importance.test.ts`, `PostingEditorImportance.test.tsx`, `CandidateList.test.tsx`, `DistributionView.test.tsx`

**Produces:**
- `importanceOf(marks, line)`, `withImportance(marks, line, level)`, `followMarks(marks, before, after)`
- 편집 상태 `EvaluationDraft { custom: boolean, areas, qualifications, preferred }`. `areas`를 null로 두지 않는다. null이면
  `usePostingRecovery`의 모양 검사에 걸려 저장하지 않은 편집이 새로고침 때 버려진다
- `DistributionView`의 `weighted` prop. `ReportWindow`가 전형 개요의 `weights`로 정한다

- [x] 실패 테스트 `importance.test.ts`: 높음, 낮음, 보통으로 바꾸기. 줄을 고치면 따라가고 지우면 빠진다
- [x] 실패 테스트 `PostingEditorImportance.test.tsx`: 자격요건은 필수를 켜면 중요도 선택이 사라지고 중요도가 지워진다. 우대사항에는 필수가 없고
  중요도만 있다. 저장 본문에 `evaluation`이 있고 `requiredPreferred`는 우대사항 높음 줄이다. `이 공고만 바꾸기`와 `회사 설정으로 되돌리기`.
  합계가 100이 아니면 임시 저장, 다음, AI 요청이 모두 저장하지 않고 이유를 알린다. 저장하지 않은 비중이 새로고침 뒤 복구된다
- [x] 실패 테스트: 전체 지원자 위 `자격요건 50%, 우대사항 20%, 인재상 30% 비중으로 정렬`. `weights`가 null이면 없다.
  리포트 안내는 `weighted`일 때만 보인다. 게시 확인 화면에 `게시하면 비중과 중요도를 바꿀 수 없어요`
- [x] 구현, `npm run check` 통과

### Task 6: 문서와 실제 화면 확인

- [x] `AGENTS.md`에 서류 순서 규칙을 적는다
- [x] 개발 DB를 건드리지 않게 별도 DB와 포트로 backend(stub), 화면을 띄운다. 설정, 공고 작성, 게시, 지원, 마감, 순서를 화면에서 확인한다
- [x] 변경 전체를 설계와 다시 견주고 문제를 고친다
