-- 안내 메일을 요청 뒤에서 보내는 동안의 상태(SENDING)를 받는다
ALTER TABLE notices DROP CONSTRAINT notices_status_check;
ALTER TABLE notices ADD CONSTRAINT notices_status_check
    CHECK (status IN ('DRAFT', 'SENDING', 'SENT', 'PARTIAL', 'EMPTY'));
