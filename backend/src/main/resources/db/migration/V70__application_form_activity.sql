-- 지원서 구성에 '교육, 활동' 칸을 더한다. 이미 저장한 공고는 지원 화면이 바뀌지 않도록 꺼서 자격 칸 앞에 넣는다.
-- 이미 그 칸이 있는 구성은 그대로 둔다.
UPDATE job_postings
SET application_form = jsonb_set(application_form, '{sections}', (
    SELECT jsonb_agg(section ORDER BY position)
    FROM (
        SELECT element AS section,
               CASE WHEN element->>'kind' = 'CERTIFICATE' THEN ordinality + 0.5 ELSE ordinality END AS position
        FROM jsonb_array_elements(application_form->'sections') WITH ORDINALITY AS item(element, ordinality)
        UNION ALL
        SELECT '{"kind": "ACTIVITY", "enabled": false, "required": false, "skills": false}'::jsonb,
               (SELECT ordinality FROM jsonb_array_elements(application_form->'sections')
                    WITH ORDINALITY AS c(element, ordinality) WHERE element->>'kind' = 'CERTIFICATE')
    ) AS ordered
))
WHERE application_form IS NOT NULL
  AND jsonb_typeof(application_form->'sections') = 'array'
  AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(application_form->'sections') s WHERE s->>'kind' = 'ACTIVITY');
