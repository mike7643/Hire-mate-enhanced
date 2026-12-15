-- 지원서 구성에 '어학' 칸을 더한다. 이미 저장한 공고는 지원 화면이 바뀌지 않도록 꺼서 맨 뒤에 넣는다.
-- 이미 그 칸이 있는 구성은 그대로 둔다.
UPDATE job_postings
SET application_form = jsonb_set(application_form, '{sections}', application_form->'sections'
    || '[{"kind": "LANGUAGE", "enabled": false, "required": false, "skills": false}]'::jsonb)
WHERE application_form IS NOT NULL
  AND jsonb_typeof(application_form->'sections') = 'array'
  AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(application_form->'sections') s WHERE s->>'kind' = 'LANGUAGE');
