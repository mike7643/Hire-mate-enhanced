"""문서와 지원자 글의 날짜를 지원서 칸 형식(YYYY.MM)으로 바꾼다. 모델이 아니라 코드가 바꾼다."""

import re
from dataclasses import dataclass

_DATE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?:\s*(?:[.\-/]|년)\s*(\d{1,2})(?!\d)\s*월?)?")
_CURRENT = re.compile(r"현재|(?:재직|재학|진행|근무|운영)\s*중|\b(?:present|now|ongoing)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Month:
    """날짜 하나. value는 YYYY.MM, 월이 없으면 None이고 year에 연도만 있다."""

    value: str | None
    year: str


@dataclass(frozen=True)
class Period:
    """기간 글을 읽은 결과. 끝이 없고 current도 아니면 끝을 모른다."""

    start: Month | None
    end: Month | None
    current: bool


def months(text: str) -> list[Month]:
    """글에 적힌 날짜를 앞에서부터. 월이 1~12가 아니면 연도만 있는 것으로 본다."""
    found: list[Month] = []
    for match in _DATE.finditer(text):
        year, month = match.group(1), match.group(2)
        number = int(month) if month else 0
        found.append(Month(f"{year}.{number:02d}" if 1 <= number <= 12 else None, year))
    return found


def parse_period(text: str) -> Period:
    """기간 글(예: 2021.03 ~ 2023.02, 2021년 3월 ~ 현재, 2019 ~ 2020)을 읽는다. 끝이 시작보다 앞서면 끝을 버린다."""
    found = months(text)
    current = _CURRENT.search(text) is not None
    start = found[0] if found else None
    end = found[1] if len(found) > 1 and not current else None
    if start and end and start.value and end.value and end.value < start.value:
        end = None
    return Period(start, end, current)


def marks_current(text: str) -> bool:
    """재직 중, 진행 중, 현재 같은 표시가 있는가."""
    return _CURRENT.search(text) is not None


def parse_month(text: str) -> Month | None:
    """글에 적힌 첫 날짜. 없으면 None이다."""
    found = months(text)
    return found[0] if found else None
