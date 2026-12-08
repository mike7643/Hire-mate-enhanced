-- 지원자가 이메일과 비밀번호로 지원서를 다시 열 때 연달아 틀린 횟수와 잠금 시각, 마지막으로 고친 시각
ALTER TABLE applications ADD COLUMN lookup_failures INT NOT NULL DEFAULT 0;
ALTER TABLE applications ADD COLUMN lookup_locked_until TIMESTAMP WITH TIME ZONE;
ALTER TABLE applications ADD COLUMN revised_at TIMESTAMP WITH TIME ZONE;
