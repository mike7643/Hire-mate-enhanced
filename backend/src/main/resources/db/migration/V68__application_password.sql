-- 지원자가 나중에 지원서를 조회하고 고칠 때 쓰는 비밀번호의 해시. 공통 칸 지원서로 낸 지원서만 있다
ALTER TABLE applications ADD COLUMN password_hash VARCHAR(255);
