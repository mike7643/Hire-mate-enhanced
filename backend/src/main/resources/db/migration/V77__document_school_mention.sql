-- 서류에 출신 학교를 다닌 문맥으로 썼는지. 블라인드 채용 서류 전형이 목록을 볼 때마다 모든 본문을 읽지 않게 저장해 둔다.
-- 이 열이 생기기 전의 서류는 null이고 backend가 시작한 뒤 채운다.
alter table application_documents add column school_mentioned boolean;
create index idx_application_documents_school_unchecked on application_documents (id) where school_mentioned is null;
