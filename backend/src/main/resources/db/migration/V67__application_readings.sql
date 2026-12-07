-- 지원서를 제출하기 전에 올린 이력서 · 포트폴리오를 AI가 읽은 기록. 파일은 저장하지 않고 해시와 쪽 수만 둔다.
-- 결과(채운 칸, 물어볼 점)는 지원자 화면이 가져가고, 제출하거나 시작한 지 6시간이 지나면 지운다.
CREATE TABLE application_readings (
    id               uuid PRIMARY KEY,
    posting_id       uuid        NOT NULL,
    status           varchar(20) NOT NULL,
    job_id           uuid,
    resume_sha256    varchar(64),
    resume_pages     integer     NOT NULL,
    portfolio_sha256 varchar(64),
    portfolio_pages  integer     NOT NULL,
    result           text,
    started_at       timestamptz NOT NULL,
    finished_at      timestamptz
);

CREATE INDEX application_readings_posting ON application_readings (posting_id);
CREATE INDEX application_readings_started ON application_readings (started_at);
