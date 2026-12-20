-- 공고 줄마다 담당자가 확인한 서류 판정 기준. 없으면(예전 공고) AI가 분석 때 초안을 써서 판정한다.
ALTER TABLE job_postings ADD COLUMN rubric_criteria jsonb;
