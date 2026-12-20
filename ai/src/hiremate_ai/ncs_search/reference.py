"""Agent가 쓰는 NCS 참고 조회. 질의 임베딩은 서비스에 맡기고 검색은 ai DB에서 한다."""

from functools import cache
from typing import Annotated, Protocol

import httpx
from fastapi import Depends
from pydantic import BaseModel, ValidationError
from sqlalchemy import exists, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from hiremate_ai.config import settings
from hiremate_ai.db.ncs import NcsReferenceRow
from hiremate_ai.db.session import session_factory
from hiremate_ai.ncs_search.search import TOP_K, fuse, lead_with_each_unit, search_reference, search_tasks
from hiremate_ai.ncs_search.store import load_units
from hiremate_ai.ncs_search.types import NcsTask, NcsUnit, QueryVectors

SHORTLIST_DEPTH = 100
"""문장마다 찾는 묶음 수. 단위별 첫 묶음을 고를 때도 이만큼 본다."""
SHORTLIST_SIZE = 50
"""후보 능력단위를 뽑을 묶음 수."""


class NcsUnavailable(Exception):
    """임베딩 서비스에 닿지 못했거나 서비스가 요청을 거절했다. 부르는 쪽은 NCS 없이 진행한다."""


class _Vectors(BaseModel):
    vectors: list[QueryVectors]


class EmbedClient:
    """질의 임베딩 서비스(hiremate_ai.ncs_search)의 클라이언트."""

    def __init__(self, http: httpx.AsyncClient, base_url: str) -> None:
        self._http = http
        self._url = f"{base_url.rstrip('/')}/embed"

    async def embed(self, texts: list[str]) -> list[QueryVectors]:
        try:
            response = await self._http.post(self._url, json={"texts": texts})
            response.raise_for_status()
            vectors = _Vectors.model_validate_json(response.content).vectors
        except (httpx.HTTPError, ValidationError) as error:
            raise NcsUnavailable(type(error).__name__) from error
        if len(vectors) != len(texts):
            raise NcsUnavailable("벡터 수가 글 수와 다릅니다.")
        return vectors


class NcsReference(Protocol):
    async def units(self) -> list[NcsUnit]:
        """모델이 고를 능력단위 목록. 표가 비어 있으면 빈 목록이다."""
        ...

    async def has_full_table(self) -> bool:
        """전체 직무 자료가 있는가. 있으면 units 대신 units_for로 후보를 추린다."""
        ...

    async def units_for(self, request: str, tasks: list[str], job: str) -> list[NcsUnit]:
        """전체 직무 자료에서 요청이나 업무 문장(tasks, 비어 있을 수 있다)과 가까운 능력단위.

        임베딩 실패는 NcsUnavailable이다.
        """
        ...

    async def unit_for_job(self, job: str, units: list[str]) -> str | None:
        """전체 직무 자료의 units 가운데 직무 이름에 가장 가까운 단위. 임베딩 실패는 NcsUnavailable이다."""
        ...

    async def search(self, request: str, tasks: list[str], units: list[str]) -> list[NcsTask]:
        """원문 요청, NCS식 업무 문장, 고른 능력단위로 찾은 묶음. 임베딩 실패는 NcsUnavailable이다."""
        ...


class DbNcsReference:
    """ai DB의 NCS 표와 임베딩 서비스로 찾는다. 표는 적재할 때만 바뀌어 능력단위 목록을 기억해 둔다."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], embed: EmbedClient) -> None:
        self._sessions = sessions
        self._embed = embed
        self._units: list[NcsUnit] = []

    async def units(self) -> list[NcsUnit]:
        if not self._units:
            try:
                async with self._sessions() as session:
                    self._units = await load_units(session)
            except SQLAlchemyError as error:
                raise NcsUnavailable(type(error).__name__) from error
        return self._units

    async def has_full_table(self) -> bool:
        try:
            async with self._sessions() as session:
                return bool(await session.scalar(select(exists().select_from(NcsReferenceRow))))
        except SQLAlchemyError as error:
            raise NcsUnavailable(type(error).__name__) from error

    async def units_for(self, request: str, tasks: list[str], job: str) -> list[NcsUnit]:
        """요청, 업무 문장, 직무 이름을 뺀 업무 문장으로 각각 찾아 합친다.

        업무 문장은 모델이 쓸 때마다 달라지므로 요청으로도 찾는다. 직무 이름을 뺀 문장은 직무 이름에 끌려
        다른 업무의 단위만 남지 않게 한다.
        """
        joined = " ".join(tasks)
        texts = [f"{job} {request}", f"{job} {joined}", joined] if joined else [f"{job} {request}"]
        vectors = await self._embed.embed(list(dict.fromkeys(text.strip() for text in texts)))
        try:
            async with self._sessions() as session:
                lists = [await search_reference(session, vector, top_k=SHORTLIST_DEPTH) for vector in vectors]
        except SQLAlchemyError as error:
            raise NcsUnavailable(type(error).__name__) from error
        by_id = {task.chunk_id: task for ranked in lists for task in ranked}
        ranking = fuse([[task.chunk_id for task in ranked] for ranked in lists], depth=SHORTLIST_DEPTH)
        found = [by_id[chunk] for chunk in ranking[:SHORTLIST_SIZE]]
        result: dict[str, NcsUnit] = {}
        for task in found:
            if task.unit_code not in result:
                result[task.unit_code] = NcsUnit(
                    code=task.unit_code, name=task.unit_name, duty_name=task.duty_name, task_names=[]
                )
            if task.task_name and task.task_name not in result[task.unit_code].task_names:
                result[task.unit_code].task_names.append(task.task_name)
        return list(result.values())

    async def unit_for_job(self, job: str, units: list[str]) -> str | None:
        vector = (await self._embed.embed([job]))[0]
        try:
            async with self._sessions() as session:
                found = await search_reference(session, vector, units=units, top_k=1)
        except SQLAlchemyError as error:
            raise NcsUnavailable(type(error).__name__) from error
        return found[0].unit_code if found else None

    async def search(self, request: str, tasks: list[str], units: list[str]) -> list[NcsTask]:
        converted_text = " ".join(tasks) or request
        if converted_text == request:
            original = (await self._embed.embed([request]))[0]
            converted = original
        else:
            original, converted = await self._embed.embed([request, converted_text])
        # DB 오류와, 거리 조회와 행 조회 사이에 표를 다시 적재해 행이 사라진 경우(KeyError)는 NCS 없이 진행한다
        try:
            async with self._sessions() as session:
                if await session.scalar(select(exists().select_from(NcsReferenceRow))):
                    found = await search_reference(session, original, converted, units, top_k=SHORTLIST_DEPTH)
                    return lead_with_each_unit(found, units)[:TOP_K]
                return await search_tasks(session, original, converted, units)
        except (SQLAlchemyError, KeyError) as error:
            raise NcsUnavailable(type(error).__name__) from error


@cache
def get_ncs() -> NcsReference:
    """FastAPI 의존성. 프로세스에 하나만 만든다. 테스트는 app.dependency_overrides[get_ncs]로 바꾼다."""
    http = httpx.AsyncClient(timeout=settings.ncs_embed_timeout_seconds)
    return DbNcsReference(session_factory(), EmbedClient(http, settings.ncs_embed_url))


NcsDep = Annotated[NcsReference, Depends(get_ncs)]
