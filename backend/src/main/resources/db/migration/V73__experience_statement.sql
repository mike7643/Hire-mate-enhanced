-- 지원자가 선택으로 올리는 경험기술서. 서류 종류를 늘리고, 제출 전 읽기 기록에 파일 해시와 쪽 수를 더한다.
ALTER TABLE application_documents DROP CONSTRAINT application_documents_type_check;
ALTER TABLE application_documents ADD CONSTRAINT application_documents_type_check
    CHECK (type IN ('RESUME', 'COVER_LETTER', 'PORTFOLIO', 'EXPERIENCE'));

ALTER TABLE application_readings ADD COLUMN experience_sha256 varchar(64);
ALTER TABLE application_readings ADD COLUMN experience_pages integer NOT NULL DEFAULT 0;
