import asyncio
import logging

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)

# backend(AiServerClient)가 응답을 한 번에 받는 호출에 붙이는 헤더. 그 요청을 backend가 기다리는 시간(초)이다.
HEADER = b"x-hiremate-timeout-seconds"
# backend가 포기하기 조금 전에 멈춰, 시간 초과가 연결 끊김이 아니라 이 서버의 504로 전해지게 한다
MARGIN_SECONDS = 2.0


class DeadlineMiddleware:
    """backend가 기다리는 시간이 지난 요청을 멈춘다.

    기다리는 시간은 backend 한 곳(hiremate.ai.timeout)에서 정하고 요청마다 헤더로 받는다. backend가 포기한 뒤에도
    모델을 계속 부르면 한 번에 하나만 처리하는 로컬 모델이 아무도 받지 않을 답에 묶인다. 헤더가 없는 요청(SSE, 워커)은
    그대로 둔다.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        seconds = _budget(scope)
        if seconds is None:
            await self.app(scope, receive, send)
            return
        started = False

        async def tracked(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        deadline = asyncio.timeout(seconds)
        try:
            async with deadline:
                await self.app(scope, receive, tracked)
        except TimeoutError:
            # 처리 중에 난 다른 시간 초과나 이미 보내기 시작한 응답은 건드리지 않는다
            if not deadline.expired() or started:
                raise
            log.warning("요청이 backend가 기다리는 %.0f초 안에 끝나지 않아 멈췄다: %s", seconds, scope.get("path"))
            response = JSONResponse({"detail": "The request did not finish in time."}, status_code=504)
            await response(scope, receive, send)


def _budget(scope: Scope) -> float | None:
    if scope["type"] != "http":
        return None
    for name, value in scope["headers"]:
        if name == HEADER:
            try:
                seconds = float(value.decode("latin-1"))
            except ValueError:
                return None
            return max(seconds - MARGIN_SECONDS, 1.0) if seconds > 0 else None
    return None
