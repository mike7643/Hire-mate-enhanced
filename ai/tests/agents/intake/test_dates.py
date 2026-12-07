from hiremate_ai.agents.intake.dates import Month, marks_current, parse_month, parse_period


def test_dotted_period_becomes_two_months() -> None:
    period = parse_period("2021.03 ~ 2023.02")
    assert (period.start, period.end, period.current) == (Month("2021.03", "2021"), Month("2023.02", "2023"), False)


def test_korean_period_with_current_marker_has_no_end() -> None:
    period = parse_period("2021년 3월 ~ 현재")
    assert period.start == Month("2021.03", "2021")
    assert period.end is None
    assert period.current


def test_year_only_period_keeps_only_years() -> None:
    period = parse_period("2019 ~ 2020")
    assert period.start == Month(None, "2019")
    assert period.end == Month(None, "2020")


def test_end_before_start_is_dropped() -> None:
    assert parse_period("2023.05 - 2021.01").end is None


def test_the_word_for_employment_period_is_not_a_current_marker() -> None:
    assert not marks_current("재직 기간 2021.03 ~ 2023.02")
    assert marks_current("재직 중")
    assert marks_current("2020.01 - Present")


def test_single_month() -> None:
    assert parse_month("취득 2020/7") == Month("2020.07", "2020")
    assert parse_month("없음") is None
