from hiremate_ai.llm.call_log import CallRecord, bodiless, without_bodies

RECORD = CallRecord(
    agent="intake.read",
    model="test-model",
    status="ERROR",
    system="지원서 칸을 채운다",
    user="이력서 본문",
    output={"careers": []},
    error="ValidationError: 이력서 본문이 담긴 오류 글",
    input_tokens=10,
    output_tokens=3,
    latency_ms=120,
)


def test_records_keep_bodies_by_default() -> None:
    assert bodiless(RECORD) == RECORD


def test_records_inside_without_bodies_keep_only_the_metadata() -> None:
    with without_bodies():
        saved = bodiless(RECORD)

    assert (saved.system, saved.user, saved.output, saved.error) == ("", "", None, "ValidationError")
    assert (saved.agent, saved.model, saved.input_tokens, saved.output_tokens, saved.latency_ms) == (
        "intake.read",
        "test-model",
        10,
        3,
        120,
    )
    assert bodiless(RECORD) == RECORD
