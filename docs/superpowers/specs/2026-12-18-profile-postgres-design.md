# 지원자 프로필을 PostgreSQL로 옮기기

날짜: 2026-12-18. 상태: 승인됨.

## 왜

지원자 프로필은 Neo4j 그래프에 저장하지만, 읽을 때는 지원서 ID로 프로필을 통째로 꺼내고 선(관계)을 따라가는
검색은 하지 않는다. 같은 일은 이미 쓰는 PostgreSQL로 할 수 있다. Neo4j를 빼면 서버 하나(빈 상태에서도 메모리 약
670MB)와 설정, 테스트 컨테이너가 줄고, 프로필과 분석 원본을 한 트랜잭션으로 저장할 수 있다.

## 목표

- 프로필을 `ai` 스키마의 PostgreSQL 표에 저장하고 Neo4j를 저장소, 설정, 배포, 의존성, 문서에서 뺀다.
- 밖에서 보이는 동작은 지금과 같다. 저장, 조회, 검색, 리포트, 프로필 API의 결과가 같다.
- 프로필 저장과 분석 원본 저장(PostgreSQL)이 한 커밋이 된다.

## 하지 않을 것

- 검색 개선(같은 경험 안의 기술과 업무 분야로 찾기). 다음 PR에서 한다. 다만 표는 그 검색을 할 수 있는 모양으로 만든다.
- 임베딩 추가, 프로필 내용이나 분석 Agent의 출력 변경.

## 실패로 볼 것

- 기존 테스트의 기대값을 바꿔야 통과하는 경우(아래 "달라지는 점"에 적은 것 빼고).
- 조회가 기업, 채용 범위를 벗어나는 경우 (규칙 4).
- 같은 지원서를 동시에 저장할 때 항목이 섞이거나 두 번 들어가는 경우.

## 방법 (고른 것: A)

| 방법 | 내용 | 결정 |
|---|---|---|
| A. 옮기기만 | 저장 위치만 바꾸고 결과는 지금과 같게 | **고름.** 기존 테스트로 바로 맞는지 확인되고 PR이 작다 |
| B. 옮기면서 검색도 고치기 | 기술, 업무 분야, 경험으로 검색 | 결과가 달라질 때 옮기면서 생긴 버그인지 고친 결과인지 가르기 어렵다 |
| C. Neo4j 유지 | 그래프 검색을 실제로 만들기 | 담당자가 "PostgreSQL로 충분"하다고 정함 |

## 표

Alembic 리비전 하나로 만든다.

`ai.application_profiles` (지원서 하나에 한 줄)
- `application_id` uuid 기본 키, `company_id`, `recruitment_id` uuid, (`company_id`, `recruitment_id`) 색인
- `status`, `career_years` (null 가능), `last_company` (null 가능), `summary`, `created_at`, `updated_at`

`ai.profile_claims` (항목 한 줄)
- `id` uuid 기본 키, `application_id` (위 표 참조, 지우면 함께 지움), (`application_id`) 색인
- `seq`, `category`, `agent`, `stage_id` (null 가능), `content`, `evidence` (null 가능), `verification`, `source`
- `experience` (회사, 프로젝트 이름, null 가능), `action` (null 가능)
- `skills`, `domains`: 글 배열. 다음 PR의 검색이 이 칸을 쓴다
- `created_at`

그래프의 Source, Evidence, Experience, Skill, Domain 노드는 따로 표로 두지 않고 항목의 칸이 된다.
지금 이 노드들을 따로 읽는 코드가 없기 때문이다.

## 코드

- `db/profile_store.py`: 함수 이름과 하는 일은 그대로(`save_profile`, `load_profiles`, `load_profile`,
  `load_company_names`, `profile_owner`). 첫 인자가 그래프 드라이버 대신 `AsyncSession`이 된다.
  저장은 커밋하지 않고 flush만 한다. 커밋은 부른 쪽이 분석 원본과 함께 한다.
- 같은 지원서의 저장이 겹치지 않게 프로필 줄을 `INSERT ... ON CONFLICT DO NOTHING` 뒤 `SELECT ... FOR UPDATE`로 잠근다.
- 같은 Agent, 같은 전형의 항목을 지우고 새로 넣는 규칙, 근거 문장 확인, 확인 상태 규칙, `ProfileScopeError`는 그대로다.
- `db/profile.py`: 표 정의를 더하고, 설명을 그래프에서 표로 바꾼다. 돌려주는 `CandidateProfile`, `ProfileItem` 모양은 그대로다.
- 부르는 곳(분석 Agent 3곳, 리포트, 검색과 조회 도구, Root toolkit, 프로필 API, 워커): `GraphDep`, `graph_driver()`를
  `SessionDep`이나 이미 받는 세션으로 바꾼다.
- 지운다: `db/graph.py`, `GRAPH_*` 설정(`config.py`, `.env.example`), `neo4j` 의존성과 testcontainers의 neo4j,
  `compose.yaml`, `compose.production.yaml`의 neo4j 서비스와 볼륨, 테스트의 `graph` fixture
  (프로필 테스트는 `db_session`을 쓴다).
- 문서: AGENTS.md의 프로필 그래프 설명, `tests/samples/README.md`의 관련 줄.

## 달라지는 점

- 기술, 업무 분야 이름의 표기: 그래프는 같은 기업에서 처음 저장된 표기로 돌려주었다(Kafka를 먼저 저장하면 나중의
  kafka도 Kafka로 보임). 표는 항목에 저장한 표기 그대로 돌려준다. 원문 표기를 지키는 쪽이라 더 맞다고 본다.
  이 차이를 확인하는 테스트가 있으면 기대값을 이렇게 고친다.

## 정한 것 (담당자, 2026-12-18)

1. 운영에 이미 쌓인 프로필은 옮기지 않는다. 무시하거나 지워도 된다. 배포 뒤 다시 분석하면 채워진다.
   그래프에서 표로 옮기는 명령은 만들지 않는다.
2. 옮기는 모듈(`db/profile_legacy.py`)과 그 테스트를 지우고, 옛 표(`ai.candidate_profiles`, `ai.profile_items`)는
   새 리비전에서 지운다. 표 안의 자료도 사라진다.

## 빌더에게 맡기는 것

- 정확한 칸 길이, 색인 이름, 리비전 이름.
- 프로필 테스트를 표 기준으로 옮기는 방법. 테스트가 확인하는 동작은 그대로 둔다.
