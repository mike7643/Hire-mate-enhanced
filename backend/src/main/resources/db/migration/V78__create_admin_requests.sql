-- 관리자 확인 요청: 서버, AI 오류 화면에서 [관리자에게 확인 요청]을 누르면 한 줄씩 쌓는다. 저장만 하고 알리지 않는다.
-- 누가, 언제, 어느 화면에서, 무슨 오류로 눌렀는지만 남긴다. 지원 문서 본문은 넣지 않는다.
CREATE TABLE admin_requests (
    id UUID PRIMARY KEY,
    company_id UUID NOT NULL REFERENCES companies (id),
    member_id UUID NOT NULL REFERENCES members (id),
    member_role VARCHAR(20) NOT NULL CHECK (member_role IN ('HR', 'INTERVIEWER')),
    page VARCHAR(300) NOT NULL,
    error_code VARCHAR(50),
    message VARCHAR(500),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL
);
