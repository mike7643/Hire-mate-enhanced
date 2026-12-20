import asyncio

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hiremate_ai.api import deadline
from hiremate_ai.api.deadline import DeadlineMiddleware

HEADER = deadline.HEADER.decode()


def _app(cancelled: list[bool]) -> FastAPI:
    app = FastAPI()
    app.add_middleware(DeadlineMiddleware)

    async def work(seconds: float) -> dict[str, str]:
        try:
            await asyncio.sleep(seconds)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return {"status": "done"}

    @app.post("/slow")
    async def slow() -> dict[str, str]:
        return await work(0.1)

    @app.post("/stuck")
    async def stuck() -> dict[str, str]:
        return await work(30)

    @app.post("/inner")
    async def inner() -> dict[str, str]:
        raise TimeoutError("모델 호출 시간 초과")

    return app


def test_a_request_past_the_backend_wait_is_stopped_with_504() -> None:
    cancelled: list[bool] = []

    response = TestClient(_app(cancelled)).post("/stuck", headers={HEADER: "1"})

    assert response.status_code == 504
    assert cancelled == [True]


def test_a_request_within_the_wait_or_without_the_header_finishes() -> None:
    cancelled: list[bool] = []
    client = TestClient(_app(cancelled))

    assert client.post("/slow", headers={HEADER: "60"}).json() == {"status": "done"}
    assert client.post("/slow").json() == {"status": "done"}
    assert client.post("/slow", headers={HEADER: "soon"}).json() == {"status": "done"}
    assert cancelled == []


def test_a_timeout_raised_while_handling_is_not_reported_as_the_deadline() -> None:
    client = TestClient(_app([]), raise_server_exceptions=False)

    assert client.post("/inner", headers={HEADER: "60"}).status_code == 500
