-- 서류 전형 순서에 쓰는 영역 비중(자격요건, 우대사항, 인재상)과 중요도.
-- 회사 칸이 비어 있으면 처음 값(50, 20, 30과 모두 보통)이다.
ALTER TABLE companies ADD COLUMN evaluation_weights jsonb;

-- 공고 칸은 작성 중이면 HR이 정한 값, 게시했으면 그때 고정한 값이다.
-- 게시한 공고가 비어 있으면 이 칸이 생기기 전에 게시한 것이라 충족 개수 순서를 그대로 쓴다.
ALTER TABLE job_postings ADD COLUMN evaluation_weights jsonb;
