import json
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hiremate_ai.agents.intake.handlers import Plan
from hiremate_ai.agents.intake.router import router
from hiremate_ai.llm.call_log import CallRecord, bodiless
from hiremate_ai.llm.client import get_llm
from hiremate_ai.llm.fake import FakeLlm, LlmCall

POSTING = {
    "postingId": str(uuid4()),
    "companyName": "다온페이",
    "title": "백엔드 개발자",
    "blind": False,
    "form": {
        "sections": [{"kind": "CAREER", "enabled": True, "required": True, "skills": False}],
        "files": "OPTIONAL",
        "questions": [],
    },
}


def sse_events(text: str) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        fields = [line.split(":", 1) for line in block.split("\n") if line and not line.startswith(":")]
        named = {key: value.strip() for key, value in fields}
        if "event" in named:
            events.append((named["event"], json.loads(named["data"])))
    return events


def client(llm: FakeLlm) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_llm] = lambda: llm
    return TestClient(app)


def body(session: str, input: dict[str, Any]) -> dict[str, Any]:
    return {"session": session, "posting": POSTING, "slots": {}, "answers": [], "input": input}


def test_turn_streams_status_then_the_result_without_logging_bodies() -> None:
    def plan(call: LlmCall) -> Plan:
        record = CallRecord(call.agent, "m", "OK", call.system, call.user, None, None, None, None, 0)
        assert bodiless(record).user == ""
        return Plan(kind="reply", reply="경력부터 알려 주세요.")

    llm = FakeLlm(plan)
    session = str(uuid4())
    http = client(llm)

    started = sse_events(http.post("/agents/intake/turn", json=body(session, {"kind": "START"})).text)
    response = http.post("/agents/intake/turn", json=body(session, {"kind": "MESSAGE", "text": "뭐부터 쓰면 돼?"}))

    assert started[-1][0] == "done"
    assert started[-1][1]["reply"].startswith("지원서를 같이 채워 볼게요.")
    assert response.headers["content-type"].startswith("text/event-stream")
    assert sse_events(response.text) == [
        ("status", {"text": "요청을 살펴보고 있어요", "depth": 0}),
        (
            "done",
            {
                "reply": "경력부터 알려 주세요. 아직 비어 있는 필수 칸: 경력",
                "ops": [],
                "question": None,
                "remaining": 0,
                "resolved": [],
                "sessionLost": False,
            },
        ),
    ]
    assert [call.agent for call in llm.calls] == ["intake.plan"]


def test_unknown_session_is_lost() -> None:
    response = client(FakeLlm()).post("/agents/intake/turn", json=body(str(uuid4()), {"kind": "PICK", "choices": [1]}))

    assert sse_events(response.text)[-1][1]["sessionLost"] is True


def test_session_id_is_required() -> None:
    response = client(FakeLlm()).post("/agents/intake/turn", json=body("", {"kind": "START"}))

    assert response.status_code == 422
