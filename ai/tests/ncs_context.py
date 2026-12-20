"""공고 수정 테스트가 같이 쓰는 가짜 NCS 참고 조회와 묶음."""

import asyncio

from hiremate_ai.ncs_search.reference import NcsUnavailable
from hiremate_ai.ncs_search.types import NcsTask, NcsUnit

UNIT = "2001020211_23v6"
OTHER_UNIT = "2001020212_23v6"


def task(chunk_id: str = "chunk:1", sentences: list[str] | None = None, unit: str = UNIT) -> NcsTask:
    return NcsTask(
        chunk_id=chunk_id,
        duty_name="응용SW엔지니어링",
        unit_code=unit,
        unit_name="서버프로그램 구현",
        task_name="서버 프로그램 구현하기",
        sentences=sentences or ["서버 프로그램을 구현 한다"],
    )


def units() -> list[NcsUnit]:
    return [
        NcsUnit(
            code=UNIT, name="서버프로그램 구현", duty_name="응용SW엔지니어링", task_names=["서버 프로그램 구현하기"]
        ),
        NcsUnit(
            code=OTHER_UNIT, name="인터페이스 구현", duty_name="응용SW엔지니어링", task_names=["인터페이스 구현하기"]
        ),
    ]


class FakeNcs:
    """단위 목록과 검색 결과를 정해 두고, 검색에 받은 인자를 기록한다.

    unavailable이면 검색이, units_unavailable이면 단위 목록이 실패한다. delay만큼 검색이 늦다.
    full_table이면 전체 직무 자료가 있는 것처럼 요청마다 후보 단위를 찾게 한다. job_unit은 직무에 가장 가까운 단위다.
    """

    def __init__(
        self,
        found: list[NcsTask] | None = None,
        *,
        unit_list: list[NcsUnit] | None = None,
        unavailable: bool = False,
        units_unavailable: bool = False,
        delay: float = 0,
        full_table: bool = False,
        job_unit: str | None = None,
    ) -> None:
        self.found = [task()] if found is None else found
        self.unit_list = units() if unit_list is None else unit_list
        self.unavailable = unavailable
        self.units_unavailable = units_unavailable
        self.delay = delay
        self.full_table = full_table
        self.job_unit = job_unit
        self.searches: list[tuple[str, list[str], list[str]]] = []
        self.shortlists: list[tuple[str, list[str], str]] = []

    async def has_full_table(self) -> bool:
        return self.full_table

    async def units_for(self, request: str, tasks: list[str], job: str) -> list[NcsUnit]:
        self.shortlists.append((request, tasks, job))
        return await self.units()

    async def unit_for_job(self, job: str, units: list[str]) -> str | None:
        if self.unavailable:
            raise NcsUnavailable("down")
        return self.job_unit

    async def units(self) -> list[NcsUnit]:
        if self.units_unavailable:
            raise NcsUnavailable("db down")
        return self.unit_list

    async def search(self, request: str, tasks: list[str], units: list[str]) -> list[NcsTask]:
        self.searches.append((request, tasks, units))
        await asyncio.sleep(self.delay)
        if self.unavailable:
            raise NcsUnavailable("down")
        return self.found
