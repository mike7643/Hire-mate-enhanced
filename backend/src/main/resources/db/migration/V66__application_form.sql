-- 공고별 지원서 구성. 비어 있으면 지금까지의 PDF 지원서(이력서 · 자기소개서 필수)를 쓴다.
ALTER TABLE job_postings ADD COLUMN application_form jsonb;

-- 공통 칸 지원서(경력 · 프로젝트 · 학력 · 자격 · 회사 문항 답). PDF 지원서는 비어 있다.
ALTER TABLE applications ADD COLUMN content jsonb;

-- 공통 칸 지원서의 서류(자기소개서 등)는 원본 파일이 없을 수 있다.
ALTER TABLE application_documents ALTER COLUMN file_id DROP NOT NULL;
