-- 영역 비중을 퍼센트(areas) 대신 높음, 보통, 낮음 세 단계(levels)로 정한다.
-- 회사 설정과 작성 중 공고만 옮긴다: 40 이상은 높음, 25 이상은 보통, 그 아래는 낮음이다. 예전 기본값 50, 20, 30은
-- 새 기본값(높음, 낮음, 보통)이 된다. 끄는 단계가 없어 0이던 영역은 낮음이 된다.
-- 게시한 공고는 고치지 않는다. 고정한 퍼센트(areas)로 계속 세워 지원자 순서가 그대로다.
CREATE FUNCTION area_level(percent jsonb) RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN percent::int >= 40 THEN 'HIGH' WHEN percent::int >= 25 THEN 'NORMAL' ELSE 'LOW' END
$$;

UPDATE companies
SET evaluation_weights = (evaluation_weights - 'areas') || jsonb_build_object('levels', jsonb_build_object(
        'qualification', area_level(evaluation_weights -> 'areas' -> 'qualification'),
        'preference', area_level(evaluation_weights -> 'areas' -> 'preference'),
        'talent', area_level(evaluation_weights -> 'areas' -> 'talent')))
WHERE jsonb_typeof(evaluation_weights -> 'areas') = 'object';

UPDATE job_postings
SET evaluation_weights = (evaluation_weights - 'areas') || jsonb_build_object('levels', jsonb_build_object(
        'qualification', area_level(evaluation_weights -> 'areas' -> 'qualification'),
        'preference', area_level(evaluation_weights -> 'areas' -> 'preference'),
        'talent', area_level(evaluation_weights -> 'areas' -> 'talent')))
WHERE published_at IS NULL AND jsonb_typeof(evaluation_weights -> 'areas') = 'object';

-- 회사 설정을 따르는 작성 중 공고에 남은 빈 칸을 지운다
UPDATE job_postings
SET evaluation_weights = evaluation_weights - 'areas'
WHERE published_at IS NULL AND jsonb_typeof(evaluation_weights -> 'areas') = 'null';

DROP FUNCTION area_level(jsonb);
