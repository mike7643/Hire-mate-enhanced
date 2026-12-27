# contract

[지원 문서 JSON 정책](DOCUMENT_JSON_README.md)은 이력서, 자기소개서, 포트폴리오 정리 기준이다.

포스터 디자인과 AI 수정안은 `PosterDesign.json`, `PosterProposal.json`으로 왕복 검사한다.
디자인 제안은 저장/게시 명령이 아니며 담당자가 공고 API로 적용한다.

backend와 ai 서버가 주고받는 JSON의 샘플이다. 파일 하나가 타입 하나이고, 파일 이름은 타입 이름과 같다.

- backend: Java 레코드 (`com.hiremate.*`)
- ai: Pydantic 모델 (`hiremate_ai.contract`, 담당자 타입은 각자의 라우터 파일)

양쪽 테스트가 같은 샘플로 왕복 검사(샘플 → 모델 → JSON이 샘플과 같은지)를 한다. 한쪽만 필드를 바꾸면 그쪽 검사가 실패한다.

샘플을 더할 때는 다음을 함께 고친다.

1. 이 폴더에 `<타입 이름>.json`. 모든 필드를 넣는다. 값이 없는 필드는 `null`로 적는다.
2. `backend/src/test/java/com/hiremate/ai/ContractSampleTests.java`의 `SAMPLES`
3. `ai/tests/test_contract.py`의 `SAMPLES`

`Job` · `JobResult`는 Redis 작업 대기열로 오가는 메시지다. `type`은 ai 서버 경로(`{agent}/{method}`)와 같고,
`payload` · `result`는 그 경로의 요청 · 응답 본문과 같다.

`DocumentTranscribeRequest`는 PDF에서 글자가 나오지 않은 서류를 담당자가 다시 읽게 했을 때의 작업(`application/transcribe`)
요청이다. 글자가 없는 서류의 PDF 원본만 `content`(base64)로 보낸다. `DocumentTranscript`는 그 결과로, 글자를 찾은 쪽만
`pages`에 담고 AI가 쓴 그림 설명은 넣지 않는다. 한 쪽이라도 읽지 못하면 일부만 돌려주지 않고 작업을 실패로 끝낸다.

`InterviewQuestionsRequest`는 면접 질문 생성 요청이다. `questionCount`는 Chat에서 추가할 목표 개수이며,
개수를 생략한 Chat 요청은 backend가 2를 전달한다. 최초 자동 생성은 `null`로 기존 전형 구성을 사용한다.
중복·근거 검사로 유효한 후보가 부족하면 요청 수보다 적게 반환할 수 있고, Chat은 실제 추가 수를 안내한다.

`interviewerRole`은 질문 담당으로 `HR`(인사), `PRACTICAL`(실무)을 사용한다. 면접관은 인사 · 실무 2명이다.
생성 결과와 현재·이전 면접 조회에 포함한다. AI가 만든 질문에는 항상 담당이 있다.
자기소개·인성·조직 적응·리더십·지원 동기는 인사, 직무·경험·문제 해결은 실무로 배정한다.
후속 질문은 원래 질문의 담당을 잇고, 원래 담당이 없으면 실무로 배정한다.
`null`은 담당 칸이 생기기 전에 저장된 질문처럼 배정이 필요한 상태이며 추측으로 채우지 않는다.
backend는 모르는 담당 값을 받으면 질문은 저장하고 담당은 `null`로 둔다.
HR은 시작 전(PENDING) · 진행 중(ACTIVE) 면접에서 질문의 `/role` PUT API로 담당을 바꿀 수 있다.

`InterviewView.Question.parentQuestionId`는 꼬리질문이면 원래 질문의 id, 처음 만든 질문은 `null`이다.
질문 목록은 원래 질문 바로 뒤에 꼬리질문을 둔다. 꼬리질문은 최대 2단계(질문 → 꼬리질문 → 꼬리질문의 꼬리질문)다.

`InterviewFollowUpsRequest`는 면접관이 [꼬리질문 받기]를 눌렀을 때만 보내는 꼬리질문 제안 요청이다(`interview/follow-ups`).
`chain`은 처음 질문부터 꼬리질문을 받을 질문까지(마지막이 지금 질문), `avoid`는 [다시 제안]일 때 앞서 보여 준 제안이다.
`InterviewFollowUps`는 그 응답이다. 답이 충분하면 `needed`가 `false`이고 `suggestions`는 비어 있다(화면은
"추가로 확인할 점이 없어요"). 그 밖에는 서로 다른 확인 포인트(`check`)를 가진 질문을 최대 2개 준다.
제안은 저장하지 않으며, 면접관이 고르거나 직접 쓴 질문만 backend가 원래 질문 아래에 저장한다. 담당은 원래 질문을 잇는다.

`InterviewQuestionDraft`는 생성된 질문 `text`와 생성 시 선택한 자료·확인 목적 `reason`이다.
`interview/questions` API는 이 객체의 목록, 워커는 `questions`에 같은 목록을 반환한다.
backend가 질문과 근거를 함께 저장해 `InterviewView.Question.reason`으로 제공한다.
과거 질문과 배포 전 대기열의 문자열 결과는 근거를 추측하지 않고 `null`로 유지한다.

`ChatContext.interviewerMemos`는 현재 지원자별 현재·이전 면접의 담당자 메모다. 자동 질문 생성에는 전달하지 않는다.
Root가 명시적인 메모 참고 요청을 검토한 경우에만 `ChatPlan.questionMemos`에 실제 원문 인용 하나를 넣는다.
backend가 기업·지원자·전형과 최신 메모를 다시 검증한 뒤 질문 요청의 `memo`로 전달한다.
메모는 사실 판정의 근거가 아니며, 실제 면접 답변에 연결한 추가 확인 질문만 최대 1개 반환한다.
인상뿐이거나 인용·중복 검증에 실패하면 다른 질문으로 대체하지 않고 빈 목록을 반환한다.

`InterviewQuestionsRequest.ncs`가 `SKIP`이 아니면 `interview/questions` API는 질문마다 `ncsCited`를 붙인
`CitedQuestionDraft` 목록을 반환한다. 판정을 통과한 NCS 원문을 인용한 질문만 `true`이고, 근거의 `출처:` · `원문:` 줄로
그 원문을 보인다. `SKIP`이거나 없으면 지금처럼 `InterviewQuestionDraft` 목록이다.

`ChatPlan.questionNcs`는 Chat 면접 질문을 만들 때 NCS를 참고할지(`SKIP`, `REQUESTED`, `HELPFUL`)다. Root 계획이 정하고,
없으면 `SKIP`이다. backend는 `SKIP`이 아닐 때만 질문 요청의 `ncs`로 넘긴다. 메모 질문과 자동 생성에는 넘기지 않는다.

`ChatStatus`는 Root `plan` SSE의 `status` 이벤트 data다. `item` 이벤트 data는 `ChatPlan.items`의 한 항목,
`done` 이벤트 data는 `ChatPlan`이다.

`ChatHistoryTurn`은 대화방의 지난 턴이다. `mentions`는 그때 멘션한 지원자, `steps`는 그때 `status` 이벤트로 낸
단계 문구(같은 문구가 이어지면 한 번), `seconds`는 요청 확인부터 턴을 남기기까지 걸린 시간이다.
두 필드가 생기기 전의 턴은 빈 목록과 `null`이다.

`ChatContext.asker`와 `ChatHistoryTurn.asker`는 질문한 담당자(memberId, name)다. 대화방(`threadId` = 기업:전형:탭)은
전형 화면의 탭마다 하나이고 같은 기업 담당자가 함께 쓰므로 턴마다 남긴다. 이 필드가 생기기 전의 턴은 `null`이다.

`ChatApplied`는 업무 서버가 선택 변경을 검증한 뒤 실제 반영한 응답이다. 원래 질문과 계획이
일치하는 기존 턴의 메시지, 항목과 대상 순서를 보정한다. 대화방이나 턴을 새로 만들지 않는다.

`PosterTurn`은 현재 공고 편집 세션의 사용자 요청, 당시 디자인과 AI 추천 순서다.
포스터 요청은 최근 12개 턴만 `PosterContext.history`로 전달하며 서버 DB에 대화방을 만들지 않는다.
`POST /agents/posting/design`의 선택 필드 `generateOnly`는 기본값이 `false`다. 외부 후보가 부족해
`true`로 호출하면 같은 `context`와 `request`로 대화 도구 선택을 생략하고 새 포스터 디자인을 생성한다.
업무 실행이나 회사 사실의 근거로 사용하지 않고, 이전 디자인의 정확한 선택과 복원에만 사용한다.

`PostingContent.roles`는 한 공고의 직무별 모집 내용(name, career, duties, qualifications, preferred)이다.
기존 공고와 이전 AI 응답에 없으면 빈 목록으로 읽는다. 2개 이상이면 포스터와 그 PDF에 모집 표로 표시하고,
1개이면 포스터 안의 기존 본문 형태로 표시한다. 글 공고 작성 화면과 채용 페이지의 글 본문은 기존 양식을 유지한다. 지원 직무 선택이나 직무별 전형 분리는 포함하지 않는다.
`StageDraft.icon`은 기존 전형 자료와의 호환을 위해 유지한다. 전형 편집 화면에는 아이콘 선택을 제공하지 않는다.
포스터는 전형 이름과 종류로 아이콘을 자동 표시한다. `PosterDesign.stageIcons`는 포스터 챗에서 요청한
전형 이름별 표시 수정이며 AUTO는 자동, NONE은 숨김이다. 공고 전형 데이터와 별도로 디자인에 저장한다.

`InterviewView.singleInterview`는 backend가 전체 전형의 면접 개수를 세어 전달한다.
면접이 한 번이면 최초 생성은 자기소개 + 직무·경험 3개 + 협업·가치관 1개 + 지원 동기 1개다.
Chat 추가 요청은 기존 추가 문항 수를 따른다.

`InterviewView.Question.version`은 답변 자동 저장 버전이다. 화면은 expectedVersion으로 보내고,
응답의 최신 버전으로 다음 저장을 보낸다. AI는 버전을 변경하지 않는다.
면접관 배정·개인 메모는 별도 API에만 두며 AI 계약이나 대화 context에 넣지 않는다.

`NcsSource`는 공고 수정(`posting/revise`) 응답의 `ncsSources` 한 항목이다. 수정안이 참고했고 원문이 받쳐 준다고
판정한 NCS 출처이며, `field`(공고 칸의 JSON 이름) · `number`(그 칸의 몇 번째 줄, 1부터) · `line`(그 줄)과 NCS 원문 위치를 담는다.
HR이 보고 판단하는 참고자료라 Chat 답에만 보이고, 공고와 수정안에는 저장하지 않는다. 참고하지 않았으면 빈 목록이다.

`IntakeReadRequest` · `IntakeReading`은 지원서 2단계의 파일 읽기 작업(`intake/read`)의 요청 · 결과다. 지원자가 제출 전에
올린 이력서 · 포트폴리오 · 경험기술서를 읽어 공통 칸(`IntakeSlots`)을 채우고, 지원자에게 물어볼 점(`doubts`)을 찾는다. 카드마다
짧은 ID(c1)와 출처(`source`: 파일과 쪽, 대화면 `CHAT`)가 붙고, 한 일 줄도 ID(l1)를 가진다. backend는 `doubts`를
그대로 보관했다가 대화를 열 때(`IntakeTurnRequest.input`의 START) 넘긴다.
요청의 문서마다 `content`는 PDF 원본(표준 base64)이다. ai 워커가 쪽 이미지를 만들어 읽을 때 쓰고, 없으면 `pages` 글로 읽는다.
이력서는 공통 칸의 카드로 나눠 넣고, 포트폴리오와 경험기술서는 `slots.documents`에 쪽마다 문서로 옮긴다(`type`, `pages`: 쪽마다
`number`와 `text`). `text`는 마크다운이고 `##` 제목, `###` 소제목, `- ` 목록(4칸 들여쓰면 아래 항목), `1. ` 번호 항목, `|` 표,
`> **그림 설명**` 인용 글만 쓴다. ai `intake/documents.py`가 쓰고 backend `PageMarkdown`과 화면 `pageMarkdown.ts`가 읽으니
문법을 바꾸면 셋을 함께 고친다. 지원자가 고친 문서는 `ApplicationContent.documents`로 제출한다. 확인 대화에는 보내지 않는다.
이력서의 그림 설명은 카드의 줄(`lines`)에 `[이력서 1쪽 그림 설명]`을 앞에 붙여 들어간다. 화면은 이 표시로 그림 설명을 알아본다.
수상(`awards`)은 이름, 기관(`where`), 시기(`date`), 내용(`lines`)이다.
`IntakeTurnRequest` · `IntakeTurnResult`는 확인 대화 한 번(`POST /agents/intake/turn`, SSE `done`)의 요청 · 응답이다.
칸 값은 지원자 브라우저가 들고 매번 보내며, 응답은 칸 변경 명령(`ops`)과 지금 묻는 질문 카드다.
`sessionLost`가 `true`면 ai 서버가 대화를 잃은 것이고, 화면은 `resolved`에 모은 질문을 빼고 START부터 다시 한다.
`IntakeReading.texts`와 `IntakeTurnRequest.texts`는 읽은 파일마다의 쪽별 글(`type`, `pages`: 쪽마다 `number`(1부터)와 `text`)이다.
글자 위치나 배치는 넣지 않는다. 없으면 빈 목록이다. backend는 읽기 결과를 읽기 기록(`application_readings.result`)에
파일 글과 함께 두고, 확인 대화 턴마다 그 공고의 읽기 기록에서 꺼내 `texts`로 넘긴다. 화면은 파일 글을 보내지 않고 받지도
않는다(읽기 상태 API에 넣지 않는다). 기록은 제출하거나 시작한 지 6시간이 지나면 통째로 지우고, ai 서버는 파일 글을 저장하지
않는다. 파일 글이 생기기 전의 기록이면 빈 목록이다.
질문 카드의 `edits`는 수정안 카드의 수정안(`id`, `place`: 어디인지, `before`: 지금 글에서 고칠 부분, `after`: 고친 글,
`target`: 고칠 칸 참조로 `targets`와 같은 모양)이고, 수정안 카드가 아니면 빈 목록이다. 수정안 카드는 `options`가 빈 목록,
`free`가 `true`, `index`와 `total`이 0이다. 번호(1부터)는 `edits`의 순서이고 PICK의 `choices`로 고른다(한 번에 10개까지).
지원자가 고르기 전에는 칸에 넣지 않는다. 입력 종류 `DISMISS`는 수정안 카드의 [그만 볼게요]로, 글과 번호 없이 보낸다.
대화를 잃었을 때 `index`와 `total`이 0인 질문(대화 중에 생긴 질문)에 고른 번호와 `DISMISS`는 다시 연 대화의 다른 질문에
답이 될 수 있어 화면이 다시 보내지 않는다.
변경 명령의 `index`는 `addCard`, `addLine`, `addSkill`, `moveLine`이 들어갈 자리(0부터)다. `null`이거나 음수이거나 길이를 넘으면
맨 뒤다. `setAnswer`의 `text`가 빈 글이면 답을 비운다(이미 빈 답이면 적용하지 않는다).

`RubricDrafts`는 게시 전에 담당자가 확인할 판정 기준 초안이다(`candidate-analyst/rubric`). 요청은 공고 본문(`posting`)과
초안을 쓸 줄(`lines`, 영역과 줄 글)이다. 초안을 쓰지 못한 줄은 `items`에서 빠지고 담당자가 직접 쓴다.
`partial`은 복합 경험형(`COMPOSITE`)에만 있다. `confirm`은 초안이 고른 해석 가운데 담당자가 확정할 점이고 없으면 빈 글이다.
`blocked`가 `true`면 채용 판단에 쓰면 안 되는 조건이라 초안을 쓰지 않았고 판정도 하지 않는다.
backend는 초안을 공고에 남기지만 담당자가 확인하기 전에는 `ScreeningRubric`에 넣지 않는다.
