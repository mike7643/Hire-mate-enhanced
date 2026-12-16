"""확인 대화 그래프: entry → ask ⇄ request.

ask는 기다리는 질문(Waiting)을 하나씩 interrupt로 묻는다. 파일에서 찾은 질문(Doubt)과 대화 중에 생긴 질문(CHOICE 고르기,
EDITS 수정안 카드, CLARIFY 되묻기)이 있고, 대화 중에 생긴 질문은 순서 번호를 붙이지 않고 먼저 묻는다.
번호를 고르면 그 선택지의 변경을 내고, 글로 답하면 모델 한 번으로 해석한다. 답이 아니면 request로 처리한 뒤 다시 묻는다.
request는 좁은 ReAct 루프(assistant.assist)를 돌고, 쌓인 질문을 기다리는 질문 앞에 넣는다.
ask는 재개할 때 처음부터 다시 실행되므로 interrupt 앞에서는 상태만 읽는다.
지금 칸 값으로 거르는 일은 답을 받은 뒤에 한다.
interrupt 상태(기다리는 질문, 질문 수, 최근 대화)는 ai 서버 프로세스 메모리(InMemorySaver)에만 둔다.
칸 값과 회사 문항 답은 턴마다 화면이 보내고, 실행 context로만 다룬다(체크포인트에 넣지 않는다).
"""

import asyncio
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from hiremate_ai.agents.intake.assistant import assist
from hiremate_ai.agents.intake.dates import parse_month
from hiremate_ai.agents.intake.edits import MAX_EDITS, fix
from hiremate_ai.agents.intake.handlers import Work, allowed_text
from hiremate_ai.agents.intake.reading import FIGURE_MARK
from hiremate_ai.agents.intake.slots import contains, new_id, used_ids
from hiremate_ai.agents.intake.types import (
    CHAT_KINDS,
    FILE_LABELS,
    Edit,
    FileText,
    IntakeInput,
    IntakeOp,
    IntakePosting,
    IntakeQuestion,
    IntakeTurnRequest,
    IntakeTurnResult,
    Waiting,
)
from hiremate_ai.agents.intake.undo import Sheet, Step, remember
from hiremate_ai.llm.chat import ModelCallBudget, new_model_call_budget, using_model_call_budget
from hiremate_ai.llm.client import LlmClient
from hiremate_ai.llm.prompt import UNTRUSTED_RULE, data_block

logger = logging.getLogger(__name__)

MODEL_CALLS = 12
"""턴 하나의 모델 호출 예산. 답 해석 1, 루프 5(assistant.LOOP_CALLS), 오타 찾기 1, 답 초안 2(다시 쓰기 포함),
파일 찾기 1에 형식 오류 다시 묻기 몫 2를 더했다."""
MAX_TURNS = 60
IDLE_SECONDS = 3 * 60 * 60
MAX_SESSIONS = 1000
HISTORY = 12

TURN_LIMIT_REPLY = "더 이상 요청을 받을 수 없어요. 왼쪽에서 직접 고쳐 주세요."
WRONG_NUMBER_REPLY = "그 번호는 없어요. 다시 골라 주세요."
UNCLEAR_REPLY = "답을 알아듣지 못했어요. 번호를 고르거나 날짜를 2023.05처럼 적어 주세요."
EDITS_HELP_REPLY = "어떤 수정안을 고칠지 알아듣지 못했어요. '1, 3번 고쳐 줘', '2번은 ○○로', '그만'처럼 말해 주세요."
NO_QUESTION_REPLY = "지금은 고를 질문이 없어요. 바꿀 내용을 적어 주세요."
DONE_REPLY = "여쭤볼 것은 다 여쭤봤어요. 더 고칠 곳은 눌러서 바로 고치거나 여기에 적어 주세요."
GONE_REPLY = "그사이 글이 바뀐 곳은 고치지 않고 뺐어요."
NOT_APPLIED_REPLY = "고르신 것을 넣지 못했어요. 그사이 왼쪽 내용이 바뀌었으면 직접 고쳐 주세요."
OK_REPLY = "알겠어요."
ANSWER_STATUS = "답을 확인하고 있어요"

_NUMBERS = re.compile(r"^\s*(\d{1,2})(?:\s*(?:,|\s)\s*(\d{1,2}))*\s*번?\s*$")


@dataclass
class TurnContext:
    """턴 하나 동안의 값. 저장하지 않는다. changes는 되돌릴 목록의 사본이고 턴을 마치면 세션에 둔다."""

    llm: LlmClient
    posting: IntakePosting
    sheet: Sheet
    input: IntakeInput
    budget: ModelCallBudget
    status: Callable[[str], None]
    changes: list[list[Step]] = field(default_factory=list)
    texts: list[FileText] = field(default_factory=list)
    """읽어 둔 파일의 쪽별 글. 실행 context로만 쓰고 체크포인트에 넣지 않는다."""
    replies: list[str] = field(default_factory=list)
    resolved: list[str] = field(default_factory=list)

    def apply(self, ops: list[IntakeOp]) -> list[IntakeOp]:
        return self.sheet.apply(ops)


class IntakeState(TypedDict, total=False):
    doubts: list[dict[str, Any]]
    """기다리는 질문 (Waiting)."""
    total: int
    asked: int
    made: int
    """대화 중에 만든 질문 수. 질문 ID(x1, x2)를 매긴다."""
    history: list[dict[str, str]]
    message: str | None
    hints: list[str]
    tries: int


class Interpretation(BaseModel):
    answer: bool = Field(description="지원자 글이 이 질문에 대한 답이면 true")
    option: int | None = Field(default=None, description="고른 선택지 번호 (1부터)")
    date: str | None = Field(default=None, description="답에 적힌 날짜. 지원자 글 그대로")


class EditChange(BaseModel):
    number: int = Field(description="수정안 번호")
    text: str = Field(description="대신 넣을 글. 지원자 글 그대로")


class EditsAnswer(BaseModel):
    # 목록 길이를 막지 않으면 작은 모델이 같은 번호를 끝없이 되풀이해 답이 몇 분씩 걸린다
    kind: Literal["only", "except", "all", "own", "stop", "other", "unclear"] = Field(
        description="only 짚은 수정안만 고침, except 짚은 수정안만 빼고 고침, all 모두 고침, "
        "own 지원자가 새로 적은 글로 고침, stop 그만 보기, other 수정안과 상관없는 다른 부탁, unclear 알 수 없음"
    )
    numbers: list[int] = Field(
        default_factory=list, max_length=MAX_EDITS, description="only, except: 지원자가 짚은 수정안 번호"
    )
    changes: list[EditChange] = Field(
        default_factory=list,
        max_length=MAX_EDITS,
        description="own: 지원자가 새 글로 고쳐 달라고 한 수정안 번호와 그 글",
    )


_INTERPRET_SYSTEM = f"""너는 지원서 확인 질문에 지원자가 글로 한 답을 해석한다.
지원자 글이 질문의 답이면 answer를 true로 하고, 선택지 가운데 하나를 뜻하면 그 번호를, 날짜를 말했으면 날짜 글을 적는다.
질문과 상관없는 요청이나 다른 이야기면 answer를 false로 한다.

{UNTRUSTED_RULE}"""

_EDITS_SYSTEM = f"""너는 오타 수정안 목록을 보고 지원자가 글로 한 답을 해석한다.
- 짚은 것만 고쳐 달라면 only와 그 번호다. "1번이랑 3번"이면 [1, 3]이고, 수정안의 글을 말해도 그 번호다.
- 짚은 것만 빼고 고쳐 달라면 except와 뺄 번호다. "3번 빼고 다", "3번은 두고 나머지"면 [3]이다. 남는 번호는 코드가 센다.
- 모두 고쳐 달라면 all이다.
- 번호를 짚어 수정안에 없는 새 글로 고쳐 달라면 own과 changes다. 넣을 글만 지원자 글 그대로 쓴다.
  "2번은 만들었어요로 고쳐 줘"면 number 2, text "만들었어요"다.
- 고치지 않겠다거나 그만 보겠다고 하면 stop이다.
- 수정안 번호나 수정안의 글을 짚지 않은 다른 부탁이면 other다.
  "되돌려 줘", 다른 칸을 고쳐 달라는 말, 질문은 모두 other다.
- 수정안을 고르려는 말인데 어느 번호인지 알 수 없을 때만 unclear다.

{UNTRUSTED_RULE}"""


DOCUMENTS_INTRO = "{files} 내용은 쪽마다 문서로 옮겼어요. 그림 설명은 AI가 썼으니 원본 쪽과 견줘 꼭 확인해 주세요. "
FIGURES_INTRO = "그림과 차트는 AI가 글로 설명했어요. '그림 설명'이라고 적힌 줄이 맞는지 꼭 확인해 주세요. "


def intro(context: TurnContext, count: int) -> str:
    """START 첫 답. 읽은 파일과 물어볼 점 수를 알린다."""
    read = [document for document in context.input.documents or [] if document.read]
    if read:
        files = "과 ".join(f"{FILE_LABELS[document.type]} {document.pages}쪽" for document in read)
        follow = (
            f"읽기 애매한 곳이 {count}군데 있어서 하나씩 여쭤볼게요."
            if count
            else "왼쪽 내용은 눌러서 바로 고치거나 여기에 적어 주세요."
        )
        drawn = [FILE_LABELS[document.type] for document in read if document.type != "RESUME"]
        figures = DOCUMENTS_INTRO.format(files="와 ".join(drawn)) if drawn else ""
        if not drawn and FIGURE_MARK in context.sheet.slots.model_dump_json():
            figures = FIGURES_INTRO
        return f"{files}을 읽고 왼쪽처럼 정리했어요. {figures}{follow}"
    form = context.posting.form
    if form.enabled("CAREER"):
        text = "지원서를 같이 채워 볼게요. 다닌 회사부터 알려 주세요. 회사, 직무, 기간, 한 일이면 충분해요."
        return text + (" 경력이 없으면 프로젝트부터 얘기해도 돼요." if form.enabled("PROJECT") else "")
    if form.enabled("PROJECT"):
        return "지원서를 같이 채워 볼게요. 해 본 프로젝트부터 알려 주세요. 이름, 기간, 맡은 일이면 충분해요."
    return "지원서를 같이 채워 볼게요. 채울 내용을 알려 주세요."


def question_of(item: Waiting, asked: int, total: int) -> IntakeQuestion:
    """화면의 질문 카드. 대화 중에 생긴 질문은 번호(index, total)를 붙이지 않는다."""
    return IntakeQuestion(
        id=item.id,
        text=item.text,
        quote=item.quote,
        options=[option.label for option in item.options],
        free=item.free is not None or item.kind in ("EDITS", "CLARIFY"),
        multiple=item.multiple,
        targets=item.targets,
        index=0 if item.chat else asked + 1,
        total=0 if item.chat else total,
        edits=item.edits,
    )


def _dump(items: list[Waiting]) -> list[dict[str, Any]]:
    return [item.model_dump(mode="json") for item in items]


def _entry(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask", "request", "__end__"]]:
    context = runtime.context
    if context.input.kind == "START":
        doubts = [Waiting.of(doubt) for doubt in context.input.doubts or []]
        context.replies.append(intro(context, len(doubts)))
        return Command(
            goto="ask",
            update={"doubts": _dump(doubts), "total": len(doubts), "asked": 0, "made": 0, "history": []}
            | _request_cleared(),
        )
    if context.input.kind == "MESSAGE":
        return Command(goto="request", update={"message": context.input.text or "", "hints": [], "tries": 0})
    if context.input.kind == "PICK":
        context.replies.append(NO_QUESTION_REPLY)
    return Command(goto="__end__")


def _request_cleared() -> dict[str, Any]:
    return {"message": None, "hints": [], "tries": 0}


async def _ask(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask", "request", "__end__"]]:
    context = runtime.context
    waiting = state.get("doubts") or []
    if not waiting:
        return Command(goto="__end__")
    item = Waiting.model_validate(waiting[0])
    rest = waiting[1:]
    asked = state.get("asked", 0)
    question = question_of(item, asked, state.get("total", 0))
    # 여기까지는 다시 실행해도 같은 값이다. interrupt 뒤부터가 지원자 답을 처리하는 부분이다
    answer = IntakeInput.model_validate(interrupt(question.model_dump(mode="json", by_alias=True)))
    if answer.kind == "DISMISS":
        if not item.chat:
            return Command(goto="ask")
        context.replies.append(OK_REPLY)
        return Command(goto="ask", update={"doubts": rest})
    if item.kind == "EDITS":
        return await _edits_answer(context, item, rest, answer)
    numbers = answer.choices if answer.kind == "PICK" else _numbers(answer.text or "")
    if item.kind == "CLARIFY":
        return _clarify_answer(context, item, rest, answer, numbers)
    if numbers is not None:
        if (
            not numbers
            or any(not 1 <= number <= len(item.options) for number in numbers)
            or (len(set(numbers)) > 1 and not item.multiple)
        ):
            context.replies.append(WRONG_NUMBER_REPLY)
            return Command(goto="ask")
        picked = [item.options[number - 1] for number in sorted(set(numbers))]
        applied = context.apply(_fresh(context.sheet, [op for option in picked for op in option.ops]))
        done, gone = _fix_all(context, [(edit, None) for option in picked for edit in option.edits])
        if applied or done:
            reply = _done_reply(applied) + (f" {GONE_REPLY}" if gone else "")
        elif gone:
            reply = GONE_REPLY
        else:
            reply = NOT_APPLIED_REPLY if any(option.ops for option in picked) else OK_REPLY
        return _resolve(context, item, rest, asked, choice_reply=reply)
    text = (answer.text or "").strip()
    if item.kind == "CHOICE":
        # 고르지 않고 다른 말을 했다: 되묻기를 접고 그 말을 처리한다
        return Command(goto="request", update={"doubts": rest, "message": text, "hints": [], "tries": 0})
    try:
        answered = await _interpret(context, item, text)
    except Exception as error:
        logger.warning("확인 질문 답을 해석하지 못했다 reason=%s", type(error).__name__)
        context.replies.append(UNCLEAR_REPLY)
        return Command(goto="ask")
    if answered is None:
        return Command(goto="request", update={"message": text, "hints": [], "tries": 0})
    if answered and not context.apply(answered):
        context.replies.append(UNCLEAR_REPLY)
        return Command(goto="ask")
    return _resolve(context, item, rest, asked, choice_reply="")


def _resolve(
    context: TurnContext, item: Waiting, rest: list[dict[str, Any]], asked: int, *, choice_reply: str
) -> Command[Literal["ask", "request", "__end__"]]:
    if item.chat:
        context.replies.append(choice_reply)
        return Command(goto="ask", update={"doubts": rest})
    context.resolved.append(item.id)
    if not any(waiting.get("kind") not in CHAT_KINDS for waiting in rest):
        context.replies.append(DONE_REPLY)
    return Command(goto="ask", update={"doubts": rest, "asked": asked + 1})


def _fresh(sheet: Sheet, ops: list[IntakeOp]) -> list[IntakeOp]:
    """질문을 만든 뒤 화면에서 같은 ID의 줄이 생겼으면 더할 줄에 새 ID를 준다."""
    used = used_ids(sheet.slots)
    fresh: list[IntakeOp] = []
    for op in ops:
        if op.op == "addLine" and op.line in used:
            op = op.model_copy(update={"line": new_id(used, "l")})
        elif op.op == "addLine" and op.line:
            used.add(op.line)
        fresh.append(op)
    return fresh


def _done_reply(ops: list[IntakeOp]) -> str:
    """고른 선택지로 바꾼 것을 알리는 말."""
    kinds = {op.op for op in ops}
    if kinds and kinds <= {"removeCard", "removeLine"}:
        return "지웠어요."
    if kinds and kinds <= {"addCard", "addLine", "addSkill"}:
        return "넣었어요."
    if kinds == {"moveLine"}:
        return "옮겼어요."
    return "고쳤어요."


def _fix_all(context: TurnContext, picks: list[tuple[Edit, str | None]]) -> tuple[int, int]:
    """수정안을 지금 칸 값에 차례로 넣는다. (넣은 수, 그사이 글이 바뀌어 넣지 못한 수)."""
    done = 0
    gone = 0
    for edit, after in picks:
        ops = fix(context.sheet, edit, after)
        if ops is not None and context.apply(ops):
            done += 1
        else:
            gone += 1
    return done, gone


async def _edits_answer(
    context: TurnContext, item: Waiting, rest: list[dict[str, Any]], answer: IntakeInput
) -> Command[Literal["ask", "request", "__end__"]]:
    """수정안 카드의 답. 번호는 지원자가 본 카드(item.edits)의 순서다. 지금 칸 값으로 거르는 것은 여기서 한다."""
    numbers = answer.choices if answer.kind == "PICK" else _numbers(answer.text or "")
    if numbers is not None:
        if not numbers or any(not 1 <= number <= len(item.edits) for number in numbers):
            context.replies.append(WRONG_NUMBER_REPLY)
            return Command(goto="ask")
        return _pick_edits(context, item, rest, dict.fromkeys(numbers))
    text = (answer.text or "").strip()
    try:
        read = await _read_edits(context, item, text)
    except Exception as error:
        logger.warning("수정안 답을 해석하지 못했다 reason=%s", type(error).__name__)
        read = EditsAnswer(kind="unclear")
    if read.kind == "stop":
        context.replies.append(OK_REPLY)
        return Command(goto="ask", update={"doubts": rest})
    if read.kind == "other":
        # 다른 부탁을 먼저 처리하고 카드로 돌아온다. 카드는 접지 않는다
        return Command(goto="request", update={"message": text, "hints": [], "tries": 0})
    picks: dict[int, str | None] = dict.fromkeys(_picked(read, len(item.edits)))
    if read.kind == "own":
        picks.update(_own_words(context, item, text, read))
    if not picks:
        context.replies.append(EDITS_HELP_REPLY)
        return Command(goto="ask")
    return _pick_edits(context, item, rest, picks)


def _picked(read: EditsAnswer, count: int) -> list[int]:
    """수정안대로 고칠 번호. 뺄 번호를 빼고 남는 번호를 세는 일은 모델에게 맡기지 않고 여기서 한다."""
    named = {number for number in read.numbers if 1 <= number <= count}
    if read.kind == "all":
        return list(range(1, count + 1))
    if read.kind == "except" and named:
        return [number for number in range(1, count + 1) if number not in named]
    return sorted(named) if read.kind == "only" else []


def _own_words(context: TurnContext, item: Waiting, text: str, read: EditsAnswer) -> dict[int, str]:
    """지원자가 수정안 대신 넣어 달라고 한 글 (번호: 글). 지원자 글에 있는 글만 받는다."""
    own: dict[int, str] = {}
    for change in read.changes:
        written = " ".join(change.text.split())
        if (
            1 <= change.number <= len(item.edits)
            and written
            and contains(text, written)
            and allowed_text(context.posting, written)
        ):
            own[change.number] = written
    return own


def _pick_edits(
    context: TurnContext, item: Waiting, rest: list[dict[str, Any]], picks: dict[int, str | None]
) -> Command[Literal["ask", "request", "__end__"]]:
    done, gone = _fix_all(context, [(item.edits[number - 1], after) for number, after in sorted(picks.items())])
    left = [edit for number, edit in enumerate(item.edits, 1) if number not in picks]
    remaining = [edit for edit in left if fix(context.sheet, edit) is not None]
    reply = "고쳤어요." if done else ""
    if gone or len(remaining) < len(left):
        reply = f"{reply} {GONE_REPLY}".strip()
    context.replies.append(reply)
    if not remaining:
        return Command(goto="ask", update={"doubts": rest})
    again = item.model_copy(
        update={"edits": remaining, "targets": list(dict.fromkeys(edit.target for edit in remaining))}
    )
    return Command(goto="ask", update={"doubts": [again.model_dump(mode="json"), *rest]})


def _clarify_answer(
    context: TurnContext, item: Waiting, rest: list[dict[str, Any]], answer: IntakeInput, numbers: list[int] | None
) -> Command[Literal["ask", "request", "__end__"]]:
    """되묻기의 답. 처음 부탁과 합쳐 다시 처리한다. 버튼으로 고른 대상은 지원자 글과 섞지 않고 hints로 준다."""
    update: dict[str, Any] = {"doubts": rest, "tries": item.tries}
    if numbers is not None and item.options:
        if len(numbers) != 1 or not 1 <= numbers[0] <= len(item.options):
            context.replies.append(WRONG_NUMBER_REPLY)
            return Command(goto="ask")
        hint = item.options[numbers[0] - 1].hint
        return Command(
            goto="request", update=update | {"message": item.request, "hints": [*item.hints, *([hint] if hint else [])]}
        )
    text = (answer.text or "").strip()
    if not text:
        context.replies.append(WRONG_NUMBER_REPLY if answer.kind == "PICK" else UNCLEAR_REPLY)
        return Command(goto="ask")
    return Command(goto="request", update=update | {"message": f"{item.request}\n{text}", "hints": item.hints})


def _numbers(text: str) -> list[int] | None:
    """번호만 적은 글(예: 2, 1, 3번)이면 그 번호들. 날짜 같은 큰 수는 번호로 보지 않는다."""
    if not _NUMBERS.match(text):
        return None
    return [int(number) for number in re.findall(r"\d{1,2}", text)]


async def _interpret(context: TurnContext, item: Waiting, text: str) -> list[IntakeOp] | None:
    """글 답을 변경으로. 질문의 답이 아니면 None이고, 답인데 쓸 값이 없으면 ValueError다."""
    free = item.free
    if free is not None and len(text) <= 20:
        month = parse_month(text)
        if month is not None and month.value is not None:
            return [IntakeOp(op="set", card=free.card, field=free.field, value=month.value)]
    context.status(ANSWER_STATUS)
    options = "\n".join(f"{number}. {option.label}" for number, option in enumerate(item.options, 1))
    parts = [f"질문: {item.text}"]
    if item.quote is not None:
        parts.append(data_block("document", item.quote.text, label=item.quote.label))
    parts.append("선택지:\n" + (options or "(없음)"))
    if free is not None:
        parts.append("날짜로도 답할 수 있다.")
    parts.append(f"지원자 글:\n{text}")
    with using_model_call_budget(context.budget):
        result = await context.llm.structured(
            Interpretation, agent="intake.answer", system=_INTERPRET_SYSTEM, user="\n\n".join(parts)
        )
    if not result.answer:
        return None
    if result.option is not None and 1 <= result.option <= len(item.options):
        return list(item.options[result.option - 1].ops)
    date = " ".join((result.date or "").split())
    month = parse_month(date) if free is not None and date and contains(text, date) else None
    if free is not None and month is not None and month.value is not None:
        return [IntakeOp(op="set", card=free.card, field=free.field, value=month.value)]
    raise ValueError("답에서 쓸 값을 찾지 못했다")


async def _read_edits(context: TurnContext, item: Waiting, text: str) -> EditsAnswer:
    context.status(ANSWER_STATUS)
    listed = "\n".join(
        f"{number}. {edit.place}: '{edit.before}' → '{edit.after}'" for number, edit in enumerate(item.edits, 1)
    )
    last = len(item.edits)
    user = (
        f"수정안:\n{data_block('edits', listed)}\n\n수정안은 1번부터 {last}번까지 있다. 마지막은 {last}번이다."
        f"\n\n지원자 글:\n{text}"
    )
    with using_model_call_budget(context.budget):
        return await context.llm.structured(EditsAnswer, agent="intake.edits", system=_EDITS_SYSTEM, user=user)


async def _request(state: IntakeState, runtime: Runtime[TurnContext]) -> Command[Literal["ask"]]:
    context = runtime.context
    message = state.get("message") or ""
    history = list(state.get("history") or [])
    work = Work(
        posting=context.posting,
        sheet=context.sheet,
        message=message,
        status=context.status,
        hints=list(state.get("hints") or []),
        history=history,
        changes=context.changes,
        texts=context.texts,
        tries=state.get("tries", 0),
    )
    with using_model_call_budget(context.budget):
        reply = await assist(work, context.llm)
    context.replies.append(reply)
    made = state.get("made", 0)
    new: list[Waiting] = []
    for question in work.questions:
        made += 1
        new.append(question.model_copy(update={"id": f"x{made}"}))
    waiting = list(state.get("doubts") or [])
    if any(question.kind == "EDITS" for question in new):
        # 새 수정안 카드가 앞선 카드를 대신한다
        waiting = [item for item in waiting if item.get("kind") != "EDITS"]
    history.append({"role": "applicant", "text": message})
    if reply:
        history.append({"role": "assistant", "text": reply})
    return Command(
        goto="ask",
        update={"doubts": [*_dump(new), *waiting], "made": made, "history": history[-HISTORY:]} | _request_cleared(),
    )


def build_graph(checkpointer: InMemorySaver) -> CompiledStateGraph[IntakeState, TurnContext, IntakeState, IntakeState]:
    graph = StateGraph(IntakeState, context_schema=TurnContext)
    graph.add_node("entry", _entry)
    graph.add_node("ask", _ask)
    graph.add_node("request", _request)
    graph.add_edge(START, "entry")
    return graph.compile(checkpointer=checkpointer)


async def run_turn(
    graph: CompiledStateGraph[IntakeState, TurnContext, IntakeState, IntakeState],
    llm: LlmClient,
    request: IntakeTurnRequest,
    status: Callable[[str], None],
    changes: list[list[Step]] | None = None,
) -> IntakeTurnResult:
    """대화 한 번. 기다리는 질문이 있으면 지원자 답으로 이어 가고, 없으면 새로 실행한다.

    changes는 세션의 되돌릴 목록이다. 턴을 마치면 되돌린 턴을 빼고 이번 턴의 변경을 더한다.
    """
    context = TurnContext(
        llm=llm,
        posting=request.posting,
        sheet=Sheet(request.posting.form, request.slots, request.answers),
        input=request.input,
        budget=new_model_call_budget(MODEL_CALLS),
        status=status,
        changes=list(changes or []),
        texts=request.texts,
    )
    config: RunnableConfig = {"configurable": {"thread_id": request.session}}
    snapshot = await graph.aget_state(config)
    waiting = any(task.interrupts for task in snapshot.tasks)
    value: Any = (
        Command(resume=request.input.model_dump(mode="json", by_alias=True))
        if waiting and request.input.kind != "START"
        else {}
    )
    # 아무 칸도 바꾸지 않고 끝난 실행은 None을 돌려준다
    result = await graph.ainvoke(value, config, context=context) or {}
    if changes is not None:
        changes[:] = remember(context.changes, context.sheet.steps)
    interrupts = result.get("__interrupt__") or []
    question = IntakeQuestion.model_validate(interrupts[0].value) if interrupts else None
    doubts = result.get("doubts") or []
    return IntakeTurnResult(
        reply="\n".join(reply for reply in context.replies if reply),
        ops=context.sheet.ops,
        question=question,
        remaining=sum(1 for doubt in doubts if doubt.get("kind") not in CHAT_KINDS),
        resolved=context.resolved,
    )


class IntakeSessions:
    """확인 대화 세션들. 쓰지 않은 지 오래된 세션은 지우고, 세션 수와 세션당 턴 수에 상한을 둔다.

    세션마다 되돌릴 변경 목록도 메모리에 둔다.
    """

    def __init__(
        self,
        *,
        idle_seconds: float = IDLE_SECONDS,
        max_sessions: int = MAX_SESSIONS,
        max_turns: int = MAX_TURNS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._saver = InMemorySaver()
        self.graph = build_graph(self._saver)
        self._idle = idle_seconds
        self._max_sessions = max_sessions
        self._max_turns = max_turns
        self._clock = clock
        self._used: dict[str, float] = {}
        self._turns: dict[str, int] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._changes: dict[str, list[list[Step]]] = {}

    async def turn(self, llm: LlmClient, request: IntakeTurnRequest, status: Callable[[str], None]) -> IntakeTurnResult:
        session = request.session
        await self._sweep(keep=session)
        lock = self._locks.setdefault(session, asyncio.Lock())
        async with lock:
            if request.input.kind != "START" and session not in self._used:
                return IntakeTurnResult(reply="", session_lost=True)
            turns = self._turns.get(session, 0)
            self._used[session] = self._clock()
            if turns >= self._max_turns:
                return IntakeTurnResult(reply=TURN_LIMIT_REPLY)
            self._turns[session] = turns + 1
            if request.input.kind == "START":
                await self._saver.adelete_thread(session)
                self._changes[session] = []
            return await run_turn(self.graph, llm, request, status, self._changes.setdefault(session, []))

    async def _sweep(self, *, keep: str) -> None:
        now = self._clock()
        idle = [session for session, used in self._used.items() if now - used > self._idle]
        over = len(self._used) - len(idle) - self._max_sessions + (0 if keep in self._used else 1)
        if over > 0:
            oldest = sorted((used, session) for session, used in self._used.items() if session not in idle)
            idle += [session for _, session in oldest if session != keep][:over]
        for session in idle:
            lock = self._locks.get(session)
            if lock is not None and lock.locked():
                continue
            await self._saver.adelete_thread(session)
            self._used.pop(session, None)
            self._turns.pop(session, None)
            self._locks.pop(session, None)
            self._changes.pop(session, None)
