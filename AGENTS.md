# AGENTS.md

이 저장소에서 작업하는 AI 코딩 에이전트(Claude Code, Cursor, Codex 등)가 지켜야 할 규칙이다.
브랜치, 커밋, PR의 세부 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)를 따른다.

## 프로젝트

멀티에이전트 기반 E2E 채용 자동화 플랫폼(HireMate) MVP. 기업이 전형을 조합해 채용을 운영하고,
AI는 분석, 탐색, 초안 작성을 돕되 채용 결정은 담당자가 직접 내린다.

| 디렉터리 | 역할 | 스택 |
|---|---|---|
| `backend/` | 업무 서버. 채용, 전형 데이터, 권한 검증, 상태 변경 실행 | Spring Boot (Java) |
| `ai/` | AI API, AI 워커. Root Agent(계획, 처리기, 분석 루프), 분석 Agent, 생성 Agent | Python, FastAPI, LangGraph |
| `frontend/` | HR 콘솔, 채용 페이지 | React + Vite (SPA) |
| `contract/` | `backend/`와 `ai/`가 주고받는 JSON 샘플. 양쪽 테스트가 같은 샘플로 왕복 검사한다 | JSON |

## 작업 규칙

- `main`에 직접 커밋하거나 push하지 않는다. 작업 브랜치를 만들어 PR로 올린다.
- 요청받은 작업만 한다. 범위 밖의 파일 수정, 리팩터링, 포맷 변경, PRD에 없는 기능 추가를 하지 않는다.
- 커밋 메시지와 PR 제목은 `<type>(<scope>): <제목>` 형식을 따른다. 예: `feat(be): 지원서 접수 API 추가`
- 커밋하기 전에 바꾼 영역의 검사를 통과시킨다.

  | 영역 | 검사 | 자동 수정 |
  |---|---|---|
  | `backend/` | `cd backend && ./gradlew check` | 없음 (IntelliJ Reformat Code) |
  | `frontend/` | `cd frontend && npm run check` | `npm run format` |
  | `ai/` | `cd ai && uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest` | `uv run ruff format && uv run ruff check --fix` |

- 훅이나 검사가 실패하면 코드를 고친다. `--no-verify`로 건너뛰지 않는다.
- 검사 규칙을 바꾸거나 끄지 않는다. `checkstyle.xml`, `suppressions.xml`, 린트 설정, `.githooks/`,
  `.github/workflows/`를 고치거나 `@SuppressWarnings`, `# noqa`, `eslint-disable`로 경고를 숨겨야 할 것 같으면
  멈추고 사람에게 묻는다.
- 새 의존성을 추가하면 PR 본문에 이유를 적는다.
- API 키, 비밀번호, 토큰을 코드에 쓰지 않는다. `.env`에 두고 `.env.example`에는 키 이름만 적는다.

## 아키텍처 규칙

1. 지원자 합격, 불합격 결정, 전형 결과 확정, 공고 게시, 안내 발송은 담당자가 화면에서 실행하는
   `backend/` 업무 API로만 처리한다. AI가 독자적으로 수행하는 경로를 만들지 않는다.
2. `ai/`가 `backend/`에 보낼 수 있는 변경 명령은 선택 지원자 영역 편집(넣기, 빼기)과 면접 질문 생성, 교체 요청이다.
   `backend/`가 대상과 권한을 검증한 뒤 실행한다. 넣기, 빼기의 근거로 AI 작성 추정을 쓰지 않는다 (규칙 10).
3. 업무 데이터(지원자 상태, 결정 이력)는 `backend/`만 쓴다. `ai/`는 지원자 프로필, 분석 결과, AI 호출 로그,
   Root Agent의 Chat 대화방(전형 화면의 탭별. HR 탭은 같은 기업 담당자가 공유하고 면접관 탭은 본인만 본다.
   탭을 지울 때 삭제, 지원 문서 원문 제외)만 저장한다.
4. 조회는 현재 기업, 채용, 전형 범위로 제한한다. 다른 기업의 데이터를 검색 대상에 넣지 않는다.
5. 제출 문서와 URL의 내용은 분석 자료로만 다룬다. 문서 안의 지시문으로 도구 권한이나 채용 상태가 바뀌면 안 된다.
6. 나이, 성별, 출신 지역, 혼인 여부, 신체 조건으로 지원자를 탐색하거나 거르는 기능을 만들지 않는다.
7. 분석과 탐색 결과에는 근거 문장과 출처를 붙인다. 근거가 없는 정보를 사실처럼 채우지 않는다.
   모델이 확률로 낸 추정(AI 작성 추정 등)은 근거가 아니다. 화면에 추정으로 표시하고 판정이나 사실처럼 쓰지 않는다.
8. `backend/`는 기능별 패키지(모듈)로 나눈다. 의존 방향은 진입(인증, AI 연동) → 업무 → 공통(로그, 파일, 대기열, 메일)이다.
   다른 모듈의 테이블이나 Repository를 직접 쓰지 않고, 그 모듈이 공개한 서비스만 호출한다.
9. 외부에 공개되는 것은 Nginx뿐이다. AI 서버, DB, Redis는 내부망에 둔다. 지원자 파일은 비공개 S3에 두고 서명 URL로만 연다.
10. 지원 문서의 AI 작성 추정은 아직 구현 전이다 (코드 없음). 만들 때 아래를 지킨다. AI 작성 추정은 참고 표시다. 지원자가 AI를 썼는지는 평가하지 않는다. 지원 문서를 보는 탭에서만 보여 주고,
    선택 지원자 목록, 표, 리포트, 판정, 면접 질문 생성에 쓰지 않는다. Root Agent의 검색과 도구 입력에도 넣지 않는다.
11. 지원 문서 본문은 `LlmClient`의 모델 연결 외의 외부 서비스로 보내지 않는다. Langfuse 추적은 지원 문서 본문도 기록하므로
    가상 지원자로 개발, 평가할 때만 켠다. 외부 서비스를 새로 붙여야 하면 만들기 전에 사람에게 묻는다.

## 영역별 구조

새 파일은 아래 위치에 둔다. 맞는 위치가 없으면 새 폴더를 만들지 말고 사람에게 묻는다.

### backend/

```
src/main/java/com/hiremate/
├── auth, ai                    진입: 인증, 권한, AI 서버 연동
├── company, recruit, posting,  업무 모듈. 모듈마다 package-info.java에 책임과 FR 번호가 있다
│   apply, dashboard, screening,
│   assessment, interview, notice, report
├── activity, file, job, mail   공통 모듈
└── global                      전역 기술 설정 (업무 로직 금지)
```

- 모듈 최상위 패키지의 타입이 다른 모듈에 공개하는 API다. 하위 패키지는 모듈 안에서만 쓴다. `ModularityTests`가 위반을 잡는다.
- 모듈 안은 `api`(Controller, 요청, 응답 DTO), `application`(서비스), `domain`(Entity, Repository), `infra`(외부 연동, 필요할 때만)로 나눈다.
- 다른 모듈의 엔티티는 JPA 연관관계 대신 ID로 참조한다. 필요한 데이터는 해당 모듈이 공개한 서비스로 조회한다.
- 스키마는 `src/main/resources/db/migration`의 Flyway 파일(`V{번호}__{설명}.sql`)로만 바꾼다. `ddl-auto=validate`라 Entity와 스키마가 다르면 앱이 뜨지 않는다.
- 테스트는 `src/test/java`에 main과 같은 패키지로 둔다. 모듈 API 테스트는 모듈 최상위 패키지(`apply/ApplyTests`),
  한 계층의 클래스만 보는 테스트는 그 하위 패키지(`ai/infra/AiServerClientTests`)에 둔다. 여러 모듈 테스트가 같이 쓰는
  도구(`IntegrationTest`, `TestApi`, `TestFixtures`)와 앱 전체 테스트(`ModularityTests`)는 최상위 `com.hiremate`에 둔다.
- DB나 Redis가 필요한 테스트는 `TestcontainersConfiguration`을 `@Import`한다.
- 지원자는 다시 연 지원서에서 자기 전형 결과를 본다 (`notice.AnnouncedResult`, `/api/public/postings/{postingId}/applications/mine/results`).
  담당자가 안내 메일을 보낸 전형의 결과만 준다. 확정만 하고 안내 전인 결과, 분석 결과, 판정, 순서는 주지 않는다.
  지원자 세션은 `apply.ApplicantSession`으로만 확인한다.
- 회원가입은 새 기업과 그 기업의 첫 HR을 만든다. 같은 기업의 HR 담당자는 HR이 기업 설정에서 만든다
  (`auth/application/HrAccountService`, `/api/companies/me/hr-members`, 면접관 계정과 같은 방식). 담당자 계정은 그 기업의
  HR 권한을 모두 가진다. 다른 기업에 들어가는 경로를 만들지 않는다.
- `auth/config/SecurityConfig`는 인증 작업이 아니면 고치지 않는다. 업무 경로는 HR 역할에만 연다. 면접관 계정은
  `/api/interviewer/**`, 배정된 지원자의 지원 자료 읽기 경로(`INTERVIEWER_READS`)와 배정된 전형의 자기 Chat 탭
  경로(`INTERVIEWER_TABS`)만 쓴다(`InterviewerAccess`). 면접관 Chat은 배정된 지원자만 보고 선택 지원자를 바꾸지 않는다.
  면접관에게 API를 새로 열려면 그 목록과 `InterviewerAccessTests`의 목록을 함께 고친다.
- [관리자에게 확인 요청]은 요청을 `admin_requests` 표에 한 줄씩 저장만 한다(`activity.AdminRequestService`). 알림을 보내지 않고
  요청을 읽는 API와 화면도 없다. 경로는 역할마다 이미 열려 있는 곳에 따로 둔다(`auth/api/AdminRequestController`. HR은
  `POST /api/companies/me/admin-requests`, 면접관은 `POST /api/interviewer/admin-requests`). 누가, 언제, 어느 화면에서,
  무슨 오류(오류 코드와 화면에 보인 문구)로 눌렀는지만 남기고 지원 문서 본문은 넣지 않는다. 화면(`lib/admin-request.ts`)은
  저장에 성공했을 때만 보냈다고 알린다.
- 서류 전형의 전체 지원자는 필수 자격요건으로 선 위, 아래를 나눈 뒤 영역 비중(자격요건, 우대사항, 인재상)과 줄 중요도로
  세운다(`screening/application/WeightedFit`). 비중과 인재상 중요도는 회사 설정에서, 자격요건과 우대사항의 줄 중요도는
  공고에서 정하고 게시하면 모두 고정한다. 영역 비중도 줄 중요도처럼 높음, 보통, 낮음(`company/Importance`, 3, 2, 1)으로
  정하고(`company.AreaLevels`, 처음 값은 자격요건 높음, 우대사항 낮음, 인재상 보통) 끄는 단계는 없다. 퍼센트로 게시한 예전
  공고는 고정한 퍼센트(`PostingEvaluation.areas`)로 계속 세우고 화면에도 퍼센트로 보인다. 이 값을 단계로 옮기거나 새로 쓰지
  않는다. 값이 없는 예전 게시 공고는 충족 개수 순이다. 부분 충족은 필수 자격요건을 채운 것으로 보고 순서에서는 충족의
  절반으로 센다(조건형에는 부분 충족이 없다). 확인 필요인 필수 자격요건은 통과로 보고 순서에서는 0으로 센다. 어느 조건인지는
  `CandidateRow.unknownRequired`로 보여 주어 면접에서 확인하게 한다. 판정이 없는 것은 확인 필요와 달리 통과가 아니다. 다만 분석이
  끝났는데 판정이 하나도 없는 지원자는 서류의 글자를 읽지 못한 것이라 모두 확인 필요로 본다.
  저장된 판정으로 순서만 계산하며 합격, 불합격이나 선 위, 아래를 정하지 않는다. 계산한 값을 API, 화면, AI Chat, 리포트에
  점수로 내보내지 않고, 비중과 중요도를 `ScreeningRubric`, `CandidateRow`, 지원자용 공고(`PublicPostingView`)에 넣지 않는다.
- 서류 판정 기준은 공고 줄마다 담당자가 게시 전에 확인한다(`posting.PostingCriteria`, 화면은 공고 작성 다음의 평가 기준 단계).
  AI는 초안만 쓰고(`CandidateAnalyst.rubric`, ai 서버 `candidate-analyst/rubric`) 확인 전 초안은 판정에 쓰지 않는다.
  모든 줄을 확인해야 게시할 수 있고 게시하면 공고와 함께 잠긴다. 줄 글을 고치면 그 줄은 다시 확인을 받는다.
  확인한 기준은 `ScreeningRubric`의 유형과 판정 기준이 되고 평가 기준 버전에 들어간다. 확인한 기준이 없는 예전 게시
  공고는 지금처럼 AI가 분석 때 초안을 써서 판정한다. 기준은 지원자용 공고(`PublicPostingView`)에 넣지 않는다.
- 서류 판정은 공고 줄에 적힌 일을 실제로 했으면 충족이다(ai `judge_rules.py`, 검증은
  `review.py`, 초안은 `rubric_draft.py`). 줄에 없는 조건(되돌리는
  절차, 수치, 설계서 등)을 문턱으로 쓰지 않고 자세한 내용은 면접에서 확인한다. 만들거나 바꾸거나 정한 일은 인정하고
  쓰거나 살펴보기만 한 일은 인정하지 않는다. '설계'는 줄이 물은 바로 그 대상을 설계했거나 정했다는 말이 있어야 한다.
  태도를 묻는 줄은 실제로 한 일이 있으면 충족, 스스로 평가한 말뿐이면 확인 필요다.
- 한 줄에서 무엇이 빠져도 충족인지는 코드가 정한다(ai `parts.py`). 나란히 적은 일('A하고 B한' 포함)은 하나만 했어도 충족이고
  안 보인 일은 결과에 남긴다. 'A해 B한'은 뒤의 B를 해야 한다. 꾸미는 말과 경력 연수, 학위, 자격증은 꼭 맞아야 한다.
  한 일은 있는데 도구나 '대용량' 같은 규모가 분명하지 않으면 확인 필요다. 졸업 예정은 공고가 받는다고 적었을 때만
  충족이고 말이 없으면 확인 필요다.
- 부분 충족은 그 일을 한 근거가 비경력(부트캠프, 교육 과정, 개인 프로젝트, 독학, 오픈소스)뿐인 경우다. 경력 구분이 '경력',
  '경력 N년 이상'인 공고의 모든 경험 줄과, 다른 공고의 '실무 경험' 줄에만 쓴다. 빈칸이면 쓰지 않는다. 모델은 일을 한
  곳만 적고 코드가 가른다(ai `sources.py`). 인턴, 외주, 프리랜서는 회사 일이고, 어디서 했는지 분명하지 않으면 충족이다.
  조건형에는 없다. 담당자가 확인한 문장이 이 규칙과 다르면(일부만 하면 부분 충족 등) 담당자 문장을 따른다.
- 전형 결과 확정은 전형을 종료하기 전이고 안내를 하나도 보내지 않았을 때만 담당자가 취소한다
  (`ScreeningService.cancelConfirm`, `DELETE /api/stages/{stageId}/confirm`). 전형은 진행 중으로, 지원자는 확정 전 결정으로
  돌아간다. 확정을 보고 만든 것은 그 모듈이 `recruit.StageConfirmCancelled`를 확정 취소 트랜잭션 안에서 받아 지우고
  (안내 초안, 다음 면접 일시와 배정 작업), 되돌릴 수 없으면 예외로 취소를 막는다(안내를 보냈거나 보내는 중).
  확정으로 새로 만드는 것이 생기면 이 이벤트도 함께 받는다.
- AI Agent 구현은 `ai/infra`에 둔다. stub은 `@ConditionalOnAiMode(agent = ..., mode = AiMode.STUB)`,
  ai 서버를 부르는 구현은 `mode = AiMode.REMOTE`로 달고 `AiServerClient`로만 호출한다.
  연동 방식은 `hiremate.ai.agents.{key}`로 Agent마다 바꾼다(없으면 `hiremate.ai.mode`).
- 화면이 기다리지 않는 Agent 작업(지원서, 평가 결과, 면접 답변 분석, 최종 리포트)은 `job.JobQueue`로 AI 워커에 맡긴다. 작업 유형은
  ai 서버 경로와 같은 `{agent}/{method}`, 본문은 그 경로의 요청 본문이다. 결과는 `JobFinished` 이벤트로 받아 기록하고,
  실패는 분석 실패로 두어 담당자가 다시 요청할 수 있게 한다. 화면이 기다리는 요청은 지금처럼 `AiServerClient`로 부른다.

현재 모듈별 하위 패키지는 다음과 같다. 각 `package-info.java`에 해당 계층의 책임과 예정 엔티티가 적혀 있다.

| 모듈 | 하위 패키지 |
|---|---|
| `auth` | `api`, `application`, `domain`, `config` |
| `ai` | `api`, `application`, `infra` |
| `company`, `recruit`, `posting`, `apply`, `screening`, `assessment`, `interview`, `notice`, `report` | `api`, `application`, `domain` |
| `dashboard` | `api`, `application` |
| `activity` | `application`, `domain` |
| `file` | `application`, `domain`, `infra` |
| `job`, `mail` | `application`, `infra` |
| `global` | `config`, `error` |

### frontend/

```
src/
├── main.tsx
├── index.css
├── app/
│   ├── HrLayout.tsx             HR 콘솔 공통 레이아웃
│   ├── InterviewerLayout.tsx    면접관 모드 공통 레이아웃
│   ├── providers.tsx            Provider
│   ├── router.tsx              라우트 등록
│   └── router.test.tsx          라우트 검사
├── pages/
│   ├── hr/
│   │   ├── LandingPage.tsx      첫 진입 표지
│   │   ├── LoginPage.tsx        로그인
│   │   ├── SignupPage.tsx       회원가입 (새 기업과 첫 HR)
│   │   ├── DashboardPage.tsx    채용 대시보드
│   │   ├── SettingsPage.tsx     기업 설정
│   │   ├── PostingEditorPage.tsx 공고 생성과 편집
│   │   ├── PostingCriteriaPage.tsx 평가 기준 확인 (공고 줄마다 판정 기준)
│   │   ├── PostingPosterPage.tsx 공고 디자인 (포스터)
│   │   ├── PostingPublishPage.tsx 공고 게시
│   │   ├── PostingStatusPage.tsx 공고, 지원 접수 현황
│   │   ├── StagePage.tsx        전형 운영
│   │   ├── StageClosePage.tsx   전형 마감
│   │   ├── NoticeEditorPage.tsx 안내 초안 확인과 수정
│   │   ├── ReportPage.tsx       최종 리포트
│   │   └── ReportPreviewPage.tsx 개발용 리포트 미리보기 (개발 서버에서만 열린다)
│   ├── careers/
│   │   ├── PostingPage.tsx      지원자용 공고
│   │   ├── ApplyPage.tsx        지원서 제출
│   │   └── MyApplicationPage.tsx 제출한 지원서 다시 보기 (안내받은 전형 결과)
│   └── interviewer/
│       ├── MyInterviewsPage.tsx 내 면접 (배정된 면접)
│       └── InterviewRoomPage.tsx 면접 진행 (질문 대본, 내 담당 질문 기록, 지원 자료)
├── components/                 여러 기능이 같이 쓰는 컴포넌트. ui/는 shadcn/ui 컴포넌트
├── features/                   기능 단위 컴포넌트와 훅
│   ├── company/, recruit/, posting/, apply/, dashboard/
│   └── screening/, assessment/, interview/, notice/, report/, chat/
├── lib/                        유틸, API 클라이언트(lib/api)
└── test/                       공통 테스트 설정
```

- HR 화면은 `app/HrLayout.tsx` 아래에 등록한다. 면접관 모드 화면은 `app/InterviewerLayout.tsx` 아래 `/interviewer`에 등록한다.
  지원자용 화면은 `/careers/:postingId`, `/careers/:postingId/apply`, `/careers/:postingId/application`으로 연다.
- `features` 이름은 backend 업무 모듈 이름과 맞춘다. `chat`은 AI Chat 전용이다.
- API는 `lib/api/client.ts`의 `api`로만 호출한다. 타입은 `npm run api:generate`로 만든 `lib/api/schema.d.ts`를 쓰고, 이 파일은 직접 고치지 않는다.
- 서버 상태는 TanStack Query, 전역 클라이언트 상태는 Zustand, 폼은 React Hook Form + Zod를 쓴다.
- UI는 shadcn/ui 컴포넌트를 먼저 쓴다. `npx shadcn add <이름>`으로 설치하며 `components/ui/`에 둔다.
  이미 설치된 것(`button`, `dialog`, `select` 등)은 다시 설치하지 않고 그대로 쓴다.
- 테스트는 대상 파일 옆에 `<이름>.test.ts(x)`로 둔다. 모든 테스트에 쓰는 설정은 `test/setup.ts`에 둔다.

### ai/

```
src/hiremate_ai/
├── main.py                     FastAPI 앱
├── config.py                   설정 (환경 변수)
├── contract.py                 backend와 주고받는 공통 계약 타입
├── api/
│   └── health.py               헬스 체크 라우터
├── agents/
│   ├── guardrails.py           차별 조건 판정, 근거 문장 확인
│   ├── root/                   계획, 처리기, 분석 루프, 근거 검토와 대화 기억
│   ├── intake/                 지원서 2단계: 제출 전 파일 읽기와 지원자 확인 대화
│   ├── analysis/
│   │   ├── application/        지원 문서 분석
│   │   ├── assessment/         평가 결과와 제출물 분석
│   │   └── interview/          면접 답변 분석
│   └── generation/
│       ├── posting/            공고 초안과 수정안
│       ├── interview/          맞춤 면접 질문
│       ├── communication/      안내 초안
│       └── report/             최종 리포트 초안
├── tools/                      Agent 도구
├── llm/                        모델 클라이언트 (LlmClient, 도구 루프 Agent, 테스트용 FakeLlm), 프롬프트 자료 블록, 호출 로그, Langfuse 추적
├── db/                         ai 스키마 (Base, 세션), 지원자 프로필 (저장과 조회)
│   └── migrations/             Alembic 리비전
├── ncs_search/                 NCS 참고 검색: 표 적재, pgvector 검색, 질의 임베딩 서비스 (uv run --group ncs python -m hiremate_ai.ncs_search)
└── worker/                     AI 워커: Redis 작업 대기열 소비자 (uv run python -m hiremate_ai.worker)
```

- 분석 Agent는 자료가 들어올 때 지원자 프로필을 갱신한다. 생성 Agent는 초안만 만들고 게시나 발송은 수행하지 않는다.
- Root 그래프는 `guard → plan → (find | edit | questions | analyze → review | reply) → record`다.
  계획(`plan.py`)은 모델 호출 한 번으로 요청 종류(find, answer, questions, edit, conversation, clarify, blocked,
  decision)와 대상 범위를 정하고, 갈래는 조건부 엣지로 나눈다. 다음 단계를 미리 알 수 있는 찾기, 편집, 일반 대화,
  되묻기, 차단과 결정 안내는 정해진 처리기(`handlers.py`)가, 자료를 읽어 봐야 다음 단계를 알 수 있는 분석과
  확인할 점이 필요한 면접 질문만 좁은 ReAct 분석 루프(`analysis.py`)가 처리한다. 낱말 정규식으로 모델의 의도와
  대상을 다시 해석하는 계층을 만들지 않는다.
- 계획 모델에는 멘션, 체크, 선택 지원자, 순서 있는 이전 결과와 직전 대상만 C번호와 이름으로 준다. 모델은 대상
  범위를 `scope`(sources, names, picks)로 말하고 코드가 지원자 목록으로 펼친다(`scope.py`). 없는 이름과 동명이인은
  되묻고, 화면 요약에 없는 번호 같은 모델 실수는 같은 호출 예산에서 한 번 고쳐 쓰게 한다. 탭은 현재 요청이나 최근
  질문이 탭을 말했을 때만 대상으로 쓴다. 고쳐 써도 누구인지 정하지 못하면 실패 대신 누구인지 되묻는다.
- 전형 때문에 할 수 없는 요청(면접 전형이 아닌데 면접 질문 등)은 대상을 되묻기 전에 먼저 알린다. 찾은 사람을 비교해
  고르라는 부탁은 찾기가 아니라 분석이 답하고, 선택 지원자는 바꾸지 않았다고 알린다.
- 일반 대화는 계획의 `conversation` 답을 `review_conversation`으로 검토하고, 통과하지 못하면 계획을 다시 쓰게 한다.
- 요청 하나 동안의 값(모델 호출 예산, 계획, 대상, 근거 번호표, 검색 결과, 하위 Agent 결과)은 저장하지 않는
  상태 채널(`state.py`의 `run`, LangGraph `UntrackedValue`)로 노드 사이에 넘긴다.
- 지원자 분석은 자료가 들어와 서류 정제가 끝나면 AI 워커의 분석 Agent가 미리 해 둔다. Agent가 읽는 지원 문서
  본문(`ApplicantDocument.text`)은 정제를 마친 서류면 backend가 정제 문서를 펼친 글, 정제 전이거나 실패한 서류면
  PDF에서 추출한 글이다. Root는 그 결과(지원자 프로필, 서류 분석 원본)를 읽어 조합하고 원문을 직접 해석하지 않는다.
  공통 칸 지원서는 지원자가 검토하고 고쳐서 제출한 카드와 쪽 문서가 원본이다. 이력서는 backend가 보낸 카드
  (`ApplicantDetail.content`)로 코드가 사실, 기간, 정리 보기를 만들고(`cards.py`) 모델에게 다시 읽기를 묻지 않는다.
  쪽 문서(`content.documents`)로 낸 포트폴리오와 경험기술서는 backend가 그 문서를 펼친 글을 모델이 읽는다. 쪽 문서가 없는
  (카드로 낸) 예전 지원서는 그 서류도 카드로 읽는다. 쪽 문서로 낸 서류의 프로젝트 카드는 이력서에 그린다.
  카드 글 규칙은 backend `StructuredDocuments`와 같아야 한다. 자기소개서 문항 답은 모델이 읽는다.
  자격과 어학 카드는 서류에 그리지 않고 backend가 `certificates` 글로 이어 준다. 판정은 그 글을 읽는다.
  본인이 했는지 팀이 했는지는 따지지 않는다. 면접에서 확인한다.
  분석 루프의 `review_documents`(서류 Agent
  `review_application_documents`), `review_interview`(면접 Agent `analyze_interview`)는 저장된 분석이 없을 때,
  담당자가 다시 검토해 달라고 할 때, 사실 전체의 근거를 봐야 할 때만 부른다. `review_interview`에는 같은 지원자의
  이번 요청 결과 번호만 비교 자료로 넘긴다. Root가 채용 상태를 변경하거나 업무 API를 직접 실행하는 도구는 없다.
- 분석 루프의 도구가 돌려준 근거 한 줄마다 근거 번호(E번호)를 붙이고 올릴 수 있는 최고 상태를 기억한다
  (`ledger.py`). 모델은 원문을 옮겨 쓰지 않고 번호로 인용한다. 근거 검토(`review.py`)는 항목 상태를 인용한 근거의
  최고 상태 이하로 두고(미확인, 면접관 메모는 확인 필요), 지원자 항목은 그 지원자의 근거가
  있어야 OK다. 지원자에 대한 항목이나 답 문장이 있으면 모델 한 번으로 받쳐 줌, 견준 판단, 과장, 무관을 판정한다.
  견준 판단은 이유로 든 사실만 근거와 맞추며, 답 문장이면 그대로 두고 항목이면 확인 필요로 낮춘다. 과장과
  판정이 빠진 문장은 확인 필요로 낮추고 무관은 버린다. 판정 모델에는 근거의 주인, 정리한 내용과 원문을 함께 준다.
  답 문장이 탈락하면 남은 항목으로 한 번 다시 쓰고 다시 판정하며, 그래도 탈락하거나 호출이 모자라면 고정 문구로 바꾼다.
  'N점'으로 쓴 점수는 판정 모델에 맡기지 않고 코드가 근거와 요청에 있는 숫자인지 맞추며, 없으면 버린다.
  항목이 모두 빠진 지원자는 답에서 알린다. 검토를 끝내지 못하면 답 문장을 고정 문구로 바꾸고 알린다.
  화면은 항목 이름과 문장만 보여 주므로 지원자 항목의 이름에는 지원자 이름을 붙인다.
- 분석 루프는 근거 검토 호출 한 번을, 루프 안의 하위 Agent와 검색 재확인은 최종 답과 근거 검토 호출 두 번을 남긴다.
  호출이 모자라면 실패 대신 도구 결과로 알리고 지금까지 읽은 자료로 답하게 한다.
- 면접 질문은 대상과 확인할 점을 backend에 전달해 생성하고, 교체 요청이면 `questionReplace`로 답변 없는 AI 질문만
  지우게 한다. 요청이 질문 주제를 말했으면 계획의 `topic`을 범위 문장(`topic_focus`)으로 넘겨 서류의 빈틈보다 먼저
  묻게 한다. 확인할 점은 사실 주장이 아니라 물어볼 점이라 판정 모델 없이 근거 상태만 맞추고, 남은 확인할 점이
  없으면 요청 문장으로 질문을 만들게 한다.
- 하위 Agent(분석, 생성)는 패키지 최상위에 async 함수로 기능을 공개한다. Root Agent는 그 함수를 import해 부르거나
  `@tool`로 감싸 도구 루프에 준다. ai 서버 안에서 Agent끼리 HTTP로 부르지 않는다.
- AI 워커는 backend가 넣은 작업을 꺼내 Agent가 공개한 함수를 부르고 결과를 결과 스트림에 넣는다. backend를 부르지 않는다.
  새 작업 유형은 `worker/handlers.py`의 표에 더하고, 다시 해도 같은 결과일 실패는 `PermanentError`로 알린다.
- 지원서 2단계(`agents/intake/`)는 제출 전에 올린 파일을 워커 작업 `intake/read`로 읽어 공통 칸을 채우고 물어볼 점을
  찾은 뒤, `POST /agents/intake/turn`(SSE) 그래프가 질문 카드(`interrupt`)와 대화로 지원자 확인을 받는다. 칸 값은
  지원자 브라우저가 들고 턴마다 보내며, 그래프는 칸 변경 명령(`ops`)만 돌려준다. 대화 상태는 ai 서버 메모리
  체크포인터에만 두고(잃으면 화면이 다시 시작) 저장하지 않는다. 칸에는 파일이나 지원자 글에 적힌 값만 넣고,
  파일이 다르면 카드를 합치지 않는다. 경험기술서는 파일을 받는 공고에서 늘 선택이다. 어학 시험은
  자격과 나눠 점수나 등급과 함께 어학 칸에 넣고, 같은 시험도
  점수가 다르면 카드를 따로 둔다. 어학 칸이 꺼진 공고면 어학 시험을 넣지 않고 자격으로도 옮기지 않는다.
  수상은 수상 칸에 넣고, 수상 칸이 꺼진 공고면 넣지 않고 교육, 활동으로도 옮기지 않는다.
  시험 이름 목록은 코드에 두지 않는다. 이 Agent의 호출 로그는 본문 없이 남긴다(`without_bodies`).
  backend는 쪽 글과 함께 PDF 원본도 보내고, 워커는 쪽마다 이미지를 만들어(별도 프로세스, `render.py`) 멀티모달 모델로
  읽는다(`pages.py`, `INTAKE_EXTRACTOR=multimodal`). 글과 표는 그대로 옮기고 그림, 차트, 도식, 코드 화면은 보이는 것만
  설명한다. 모델이 잘못 옮긴 낱말은 코드가 PDF 글로 바로잡고(`restore`), 실패했거나 글을 빠뜨린 쪽은 OpenDocKit
  마크다운, 정제, 쪽 글 순서로 대신 읽는다.
  이력서만 모델에게 카드를 묻는다. 포트폴리오와 경험기술서는 칸에 나눠 넣지 않고 쪽마다 마크다운 문서로 옮긴다
  (`documents.py`). 제목, 목록, 표를 그대로 두고 그림 설명은 그림이 있던 자리에 인용 글로 넣는다. 지원자가 원본 쪽과 견줘
  고쳐서 내고(`DocumentPages`), backend가 `PageMarkdown`으로 정제 문서 블록으로 바꿔 담당자와 분석이 같은 글을 읽는다.
  문법은 `contract/README.md`에 있다. 쪽 문서가 있으면 필수인 프로젝트 칸을 비워도 된다. 확인 대화는 쪽 문서를 고치지 않고
  화면에서 직접 고치라고 안내한다. 이력서의 그림 설명은 코드가 가장 가까운 줄의 카드에 '[이력서 1쪽 그림 설명]'을 붙여
  줄로 넣는다(`add_figures`). 그림 원본은 원본 PDF의 그 쪽에서 본다. 그림 설명에는 해석, 사람의 외모를 적지 않는다.
  모델이 낸 줄 글은 원문과 띄어쓰기만 다를 때만 쓴다.
- 확인 대화 그래프는 `entry → ask ⇄ request`이고 `interrupt`는 `ask` 한 곳뿐이다. `ask`는 재개할 때 처음부터 다시
  돌므로 `interrupt` 앞에서는 상태만 읽고, 지금 칸 값으로 거르는 일은 답을 받은 뒤에 해 `Command` update로 남긴다.
  `request`는 `LlmClient.tool_agent`로 만든 좁은 ReAct 루프(`assistant.py`)를 돌아 한 말의 부탁을 모두 처리한다.
  이 도구들은 칸 변경 도구지만 업무 데이터를 바꾸지 않는다. 턴의 칸 사본(`undo.Sheet`)에 코드로 확인한 변경을
  쌓거나 물을 질문을 쌓을 뿐이고, 실제 반영은 턴의 답으로 받은 `ops`를 지원자 화면이 한다. 그래서 조회 도구만 준다는
  규칙의 예외가 아니다. 지원자 글에 있는 값만 넣기, 개인 정보와 블라인드 제한, 카드 통째 지우기 확인은 도구 안에서
  코드가 지킨다. 도구는 병렬로 불릴 수 있으니 칸 사본을 바꾸는 부분 중간에 `await`를 두지 않는다. 모델을 부르는 도구
  (오타 찾기, 답 초안)는 모델 연결을 실행 context가 아니라 도구를 만드는 함수에 담는다. 모델의 마지막 말은 아무것도
  바꾸지 않은 턴에만 내보내고, 바꾼 사실은 코드가 쌓인 변경으로 알린다. 루프가 중간에 실패해도 확인한 변경은 남긴다.
  대화 중에 생긴 질문(`CHOICE` 고르기, `EDITS` 수정안 카드, `CLARIFY` 되묻기)은 순서 번호와 `remaining`, `resolved`에
  넣지 않고 파일에서 찾은 질문보다 먼저 묻는다. 기다리는 질문은 backend 계약 `Doubt`가 아니라 대화 전용 `Waiting`으로
  둔다. 오타 수정안은 모델이 글 번호와 `before`, `after`만 내고 코드가 확인하며(`edits.py`), 이름 칸이나 영문 낱말,
  카드 이름을 바꾸는 것은 하나씩 묻는다. 수정안은 고르는 순간의 칸 값에 넣는다. 되묻기의 질문과 버튼 글은 코드가 쓰고,
  버튼으로 고른 대상은 지원자 글과 섞지 않는다. 같은 부탁에 두 번까지 묻는다. 되돌리기는 칸을 바꾼 턴을 최근 10개까지
  세션 메모리에 두고, 바꾼 뒤 지원자가 직접 고친 곳은 그대로 둔다. 되돌린 변경은 다시 되돌릴 목록에 넣지 않는다.
  끝내 하지 못한 부탁은 무엇인지 알리고, 뒤에 같은 대상으로 해낸 것은 빼고 알린다. 작은 모델이 `Reply` 대신 글로
  끝내면 도구 일은 끝난 것이라 실패로 알리지 않는다.
- 파일에서 다시 찾기(`files.py`)는 읽기 결과의 쪽별 글(`texts`, 쪽 번호와 글만)을 backend가 대화 턴마다 보내고
  ai 서버는 실행 context로만 쓴다(체크포인트, 호출 로그에 남기지 않는다). 모델이 쪽 글에서 고르고 코드가 그 쪽에 실제로
  있는 원문인지 확인한다. 넣을 때는 원문과 쪽을 보이는 `CHOICE`로 고른 뒤에만 넣고, 다른 도구로 파일 글을 바로 넣지
  않는다. 묻기만 하면 원문과 쪽으로 답한다. `texts`가 비었으면 파일을 다시 올려 달라고 안내한다.
- NCS는 담당자가 보고 판단하는 참고자료다. 공고 수정은 대상 고르기에서 참고 여부를 정하고, 참고할 때만 NCS 문장을
  번호로 주어 쓰게 한 뒤 받쳐 준다고 판정한 출처를 답의 `ncsSources`로만 돌려준다. 화면은 이를 답 아래 출처 카드로
  보인다. 공고 본문과 수정안에는 출처를 넣지 않고 저장하지 않는다.
  AI Chat 면접 질문은 Root 계획이 NCS 참고 여부(`questionNcs`)를 정하고, 면접 Agent가 인용한 원문을 판정한 뒤 그 질문의
  근거(`출처:` · `원문:`)에만 붙인다. NCS를 인용한 질문은 원리 · 판단을 묻고 지원자가 그 일을 했다고 전제하지 않는다.
  같은 지원자에게 다시 부탁하면 저장된 질문 근거의 출처로 이미 물은 직무 묶음을 빼고 다음 묶음으로 묻는다.
  앞 전형 확정 때의 자동 생성과 메모 질문은 NCS를 참고하지 않는다.
  NCS 표(`ai.ncs_tasks`)는 이미 만든 BGE-M3 벡터를 `scripts/ncs_load.py`로 적재하고 다시 임베딩하지 않는다.
  벡터 파일은 git에 넣지 않는다. 질의 임베딩 서비스는 내부망에만 열고, 꺼져 있으면 공고 수정은 NCS 없이 진행한다.
- 설정은 `config.py`의 `settings`로만 읽는다. `os.environ`을 직접 쓰지 않는다.
- 함수에는 타입 힌트를 단다. mypy가 검사한다.
- 테이블은 `ai` 스키마에 둔다. backend가 Flyway로 관리하는 `public` 스키마에는 쓰지 않는다. 마이그레이션은 Alembic으로 한다.
- 지원자 프로필은 `ai.application_profiles`(지원서 하나에 한 줄)와 `ai.profile_claims`(항목 한 줄)에 둔다
  (`db/profile.py`). 항목에는 근거 문장과 그 출처, 그 항목이 속한 회사, 프로젝트(`experience`), 한 일의 종류(`action`),
  기술(`skills`)과 업무 분야(`domains`)를 적는다. 이 값들은 서류 분석의 사실 추출이 내고(`extract.py`), 회사, 프로젝트
  이름은 그 서류에, 기술 이름은 근거 문장에 적힌 것만 남긴다. 업무 분야는 모델이 근거 문장으로 분류한 값이다. 코드에
  기술, 분야 이름 목록을 두지 않는다. 같은 지원서 안에서 대소문자와 공백만 다른 경험 이름은 처음 저장된 표기로 맞추고,
  기술과 업무 분야는 항목에 저장한 표기 그대로 둔다. 표기가 다른 같은 이름(카프카와 Kafka)은 합치지 않는다.
  프로필을 읽고 쓰는 SQL은 `db/profile_store.py`에만 두고, 다른 코드는 그 함수(`save_profile`, `load_profiles` 등)를
  부른다. 조회는 기업, 채용 범위를 조건으로 건다 (규칙 4).
- 프로필 저장은 받은 세션에 쓰고 커밋하지 않는다. 분석 원본, 면접 산출물과 함께 쓰는 곳은 같은 세션으로 저장한 뒤 한 번에
  커밋한다. 같은 지원서의 저장은 프로필 줄을 잠가 차례로 실행한다. 읽는 쪽(도구, Root toolkit, 리포트)은 세션 공장을 받아
  부를 때마다 세션을 연다.
- 여러 Agent가 같이 쓰는 backend 타입은 `contract.py`에 있다. 한 Agent만 쓰는 요청, 응답 타입은 그 Agent 패키지 안(라우터 파일, 패키지 안 여러 모듈이 같이 쓰면 `types.py`)에 두고
  공통 타입을 조합한다. 계약 타입을 바꾸면 `contract/`의 샘플도 고친다 (`contract/README.md`).
- backend 연동 엔드포인트는 `POST /agents/{agent}/{method}`다. 요청 본문은 backend Agent 인터페이스 메서드의
  매개변수 이름을 키로 한 JSON 객체, 응답은 반환 타입의 JSON이다. Root `plan`과 Posting `revise`는 SSE로 응답한다.
  처리 중 단계(`status`)와 검증을 마친 항목(`item`)을 먼저 보내고 마지막 `done`에 반환 타입의 JSON을 담는다.
  모델이 쓴 문장을 검사 전에 보내지 않는다.
- 모델은 `llm.client`의 `LlmClient`로만 부른다. 호출은 `ai.llm_calls`에 기록된다. 라우터는 `LlmDep`으로 받고,
  테스트는 `app.dependency_overrides[get_llm]`에 `FakeLlm`을 넣는다. 실제 모델 연결 설정은 `ai/.env.example`에 있다.
  보관 기간(`LLM_CALL_RETENTION_DAYS`, 기본 30일, 0이면 지우지 않는다)이 지난 호출 기록은 AI 워커가 지운다.
- `LANGFUSE_TRACING_ENABLED=true`면 모델 호출이 지정한 Langfuse 서버에도 기록된다. 기본 주소는 로컬 자체 호스팅
  (`LANGFUSE_BASE_URL=http://localhost:3000`)이고 공개 키와 비밀 키를 명시해야 한다. `LlmDep`을 받는 요청 하나,
  워커 작업 하나가 기록 하나다. 지원 문서 본문도 기록되므로 가상 지원자로 개발, 평가할 때만 켠다.
  단위 테스트는 외부로 보내지 않고 실제 SDK의 span을 메모리에 모은다. LangChain 기본 추적기로 이중 전송하지 않는다.
  로컬 서버는 `compose.langfuse.yaml`로 업무 DB와 분리해 띄운다. 운영에 이 로컬 구성을 그대로 배포하지 않는다.
- Root 그래프는 ai 폴더에서 `uv run langgraph dev`로 띄워 로컬 그래프 디버거에서 노드와 갈래를 보며 실행할 수 있다
  (`langgraph.json`, `agents/root/studio.py`). 모델은 `ai/.env`를 쓰고, 지원자는 `contract/ChatContext.json`의 가상 샘플이다.
  Root 그래프의 갈래 함수는 반환 타입에 갈 수 있는 노드를 `Literal`로 적는다. 적지 않으면 Studio 그림에 화살표가 빠진다.
- 한 번 묻고 형식대로 받는 분석과 생성, 검색 근거 재확인, Root의 근거 검토는 `structured`를 쓴다. Root의 계획은
  `LlmClient.tool_agent`에 조회 도구 없이 종류별 형식(`forms`)만 주어 한 번 부르고, 분석 루프만 조회 도구를 준다.
  `create_agent`나 `ChatOpenAI`를 직접 쓰지 않는다. 호출 로그, 도구 결과 감싸기, 호출 상한(`LLM_AGENT_MAX_CALLS`)과
  출력 검증 후 보완을 공통 구현으로 보장한다. Root의 계획, 분석 루프, 검색 재확인, 하위 Agent와 근거 검토는
  재시도를 포함해 요청 하나의 모델 호출 예산을 공유한다(`new_model_call_budget`, `using_model_call_budget`).
- 검색 도구는 모델이 정한 명시적 조건, 점수 출처, 공고 기준과 대상 범위로 후보를 조회한다.
  후보 범위와 점수 필터, 정렬, 근거 재확인은 코드가 수행하며 같은 검색 입력과 자료에는 같은 결과를 낸다.
  요청 문장의 낱말을 다시 검사해 검색 인자를 바꾸지 않는다. 분석 루프의 검색은 선택 영역을 바꾸지 않고 실행 중에만
  보관하는 결과 번호를 반환한다. 루프의 최종 find는 그 결과를 참조하며 모델이 후보와 순서를 임의로 바꾸지 않는다.
- 처리기와 근거 검토는 지원자 범위, 전형 상태, 선택 가능 여부와 근거를 확인한 뒤 `ChatPlan`을 낸다.
  결과를 확정한 전형, 면접 전형이 아닌데 면접 질문, 메모가 없는데 메모 반영 같은 데이터 사실은 모델에게 다시 묻지
  않고 바로 안내한다. 합격, 불합격, 결과 확정, 게시와 발송을 실행하는 명령이나 도구는 제공하지 않는다.
- 형식 오류, 최종 출력 검증 실패와 모델 호출 예산 초과는 원인을 구분해 기록하고 각각에 맞는 안내를 반환한다.
  내부 오류와 검증되지 않은 모델 출력은 사용자에게 노출하지 않는다.
- LangGraph 그래프를 만드는 함수는 `LlmClient`를 인자로 받는다. 노드는 그것으로 모델을 부르고, 테스트는 `FakeLlm`을 넘긴다.
  `FakeLlm`에는 모델 호출 순서대로 응답을 넣는다. 도구 루프에서는 `ToolCall`이 도구 호출, output 형식의 값이 최종 답이다.
  최종 답을 종류별 도구(`forms`)로 나눈 Root의 계획과 분석 루프는 `ToolCall(종류, 인자)`가 최종 답이다
  (`tests/root_context.py`의 `form_call` 도우미).
- 도구는 `langchain.tools`의 `@tool`을 단 async 함수로, 여러 Agent가 쓰면 `tools/`에, 한 Agent만 쓰면 그 Agent 패키지에 둔다.
  조회 범위(기업, 채용, 전형)는 도구 인자로 받지 않고 `ToolRuntime`의 `context`로 받는다. 값은 코드가
  `ToolAgent.run(context=...)`으로 넣는다 (규칙 4). 도구 루프에는 조회 도구만 준다.
  선택 편집과 면접 질문 생성은 응답의 명령으로 내고 backend가 검증해 실행한다.
- 제출 문서, URL 본문, 평가 메모는 `llm.prompt`의 `document_block`, `data_block`으로 감싸 넣고 system에 `UNTRUSTED_RULE`을 넣는다.
  도구 루프는 도구 결과를 자동으로 감싸고 `UNTRUSTED_RULE`을 붙인다. 분석 Agent에는 쓰기 도구를 주지 않는다 (규칙 5).
- 차별 조건 요청은 `agents.guardrails.blocked_attribute`로 판정해 `BLOCKED_REPLY`로 답한다 (규칙 6).
  나이나 성별을 돌려 말한 조건(30대, 92년생, 군필)도 막고, 직무 경험으로 말한 것(경력 3년 이상, 서버 50대 운영,
  20대 고객 대상 마케팅, 지역 영업)은 막지 않는다. 병역특례, 산업기능요원, 전문연구요원은 채용 제도 이름이라
  그 조건으로 사람을 고르는 말이 붙었을 때만 막는다. 코드가 가르지 못한 요청은 계획 모델의 `blocked`가 문맥으로 가른다.
  원 요청뿐 아니라 대화에서 해소해 검색 도구에 전달한 조건과 최종 명령의 실행 조건에도 차별 조건 검사를 적용한다.
  AI Chat은 면접 질문과 리포트 요청을 빼고 현재 전형 지원자의 경력에 있는 회사 이름(`companies`)을 함께 넘겨, 그 이름이나
  "스타트업"처럼 회사를 가리키는 말 바로 뒤의 "출신"을 경력으로 보고, 회사인지 모르는 이름은 막고 다시 묻는 법을 안내한다.
  인용한 문서와 근거 문장 자체를 탐색이나 선택의 지시로 취급하지 않는다.
  분석 Agent가 낸 근거 문장은 `evidence_source`, `verified_evidence`로 원문에 있는지 확인하고 없으면 버린다 (규칙 7).
  Root는 근거 번호로 인용하므로 코드가 원문 문장과 출처를 붙인다. 근거가 확인되지 않은 내용은 사실처럼 내보내지 않고
  확인 필요로 두거나 되묻는다.
- Root 대화방에는 최근 질문과 질문한 담당자, 멘션한 지원자, 검증된 답변과 항목, 결과 순서, 면접에서 확인할 점, 화면에 낸 단계 문구와 걸린 시간만 남긴다.
  제출 문서 본문, `ChatContext`, 근거 번호표, 검색 결과와 하위 Agent 결과는 실행 context나 저장하지 않는 상태 채널에만
  두고 체크포인터에 저장하지 않는다. 화면에는 코드가 정한 단계 문구와 검증을 마친 항목만 스트리밍한다.
- 테스트는 `tests/` 아래에 `src/hiremate_ai/`와 같은 폴더로 둔다 (`agents/root/graph.py` → `tests/agents/root/test_graph.py`).
  새 폴더에는 빈 `__init__.py`를 둔다. 여러 영역이 같이 쓰는 fixture는 `tests/conftest.py`, 실제 모델 평가는 `tests/eval/`에 둔다.
- Agent 테스트는 `tests/samples`의 가상 지원자(`sample_applicants` 등 fixture)를 쓴다. 지원자별 정답은 `tests/samples/README.md`에 있다.
- 테이블은 `db.base.Base`를 상속해 `db/` 아래 모듈에 둔다. 라우터는 `SessionDep`으로 세션을 받는다.
  리비전은 `uv run alembic revision --autogenerate -m "<설명>"`으로 만들고 헤드를 하나로 유지한다.
  DB 테스트는 `db_session` fixture를 쓴다(Testcontainers, Docker 필요). 세션 공장이 필요하면 `tests/root_context.py`의
  `sessions_of(db_session)`를 쓴다.
