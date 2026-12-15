from uuid import uuid4

import pytest

from hiremate_ai.agents.intake.edits import MAX_EDITS, MAX_NAMES, Typo, Typos, find_typos, fix, replace, texts
from hiremate_ai.agents.intake.types import (
    CompanyQuestion,
    Edit,
    FormSection,
    FormSpec,
    IntakeAnswer,
    IntakeOp,
    IntakePosting,
    IntakeSlots,
    Language,
    Line,
)
from hiremate_ai.agents.intake.undo import Sheet
from hiremate_ai.llm.fake import FakeLlm, LlmCall

FORM = FormSpec(
    sections=[
        FormSection(kind="CAREER", enabled=True, required=False, skills=False),
        FormSection(kind="PROJECT", enabled=True, required=False, skills=True),
    ],
    files="OPTIONAL",
    questions=[CompanyQuestion(id="q1", text="지원 동기", max_length=60)],
)
POSTING = IntakePosting(posting_id=uuid4(), company_name="다온페이", title="백엔드", blind=False, form=FORM)
SLOTS = IntakeSlots.model_validate(
    {
        "careers": [
            {
                "id": "c1",
                "company": "한빛카드",
                "role": "백엔드 개발자",
                "start": "2022.03",
                "lines": [
                    {"id": "l1", "text": "결제 써버를 820ms에서 490ms로 줄엿습니다."},
                    {"id": "l2", "text": "정산 배치를 Kafak로 바꿨습니다."},
                ],
            }
        ],
        "projects": [{"id": "c2", "name": "정산 배치 개선", "skills": ["Sprng", "Kafka"], "lines": []}],
    }
)
ANSWERS = [IntakeAnswer(question_id="q1", text="결제를 더 안정적으로 만들고십습니다.")]


def number(target: str) -> int:
    return next(index for index, text in enumerate(texts(SLOTS, ANSWERS, FORM), 1) if text.target == target)


async def found(*items: Typo, slots: IntakeSlots = SLOTS, blind: bool = False) -> tuple[list[Edit], list[Edit], bool]:
    posting = POSTING.model_copy(update={"blind": blind})
    llm = FakeLlm(Typos(items=list(items)))
    result = await find_typos(llm, posting, slots, ANSWERS, lambda _: None)
    return result.edits, result.names, result.more


async def test_exam_names_are_asked_and_scores_are_not_checked() -> None:
    exam = SLOTS.model_copy(update={"languages": [Language(id="c7", name="토익시헙", score="IHH")]})
    shown: list[str] = []

    def typo(call: LlmCall) -> Typos:
        shown.extend(line for line in call.user.splitlines() if "어학의" in line)
        return Typos(items=[Typo(text=int(shown[0].split(".")[0]), before="토익시헙", after="토익시험")])

    result = await find_typos(FakeLlm(typo), POSTING, exam, ANSWERS, lambda _: None)

    assert [line.split("] ")[1] for line in shown] == ["토익시헙"]
    assert result.edits == []
    assert [(edit.target, edit.after) for edit in result.names] == [("c7.name", "토익시험")]


async def test_typos_are_checked_by_code() -> None:
    l1 = number("c1.l1")
    edits, names, more = await found(
        Typo(text=l1, before="써버를", after="서버를"),
        Typo(text=l1, before="줄엿습니다", after="줄였습니다"),
        Typo(text=l1, before="820ms", after="800ms"),
        Typo(text=l1, before="없는 글", after="있는 글"),
        Typo(text=l1, before="결제 써버를 820ms에서", after="결제 서버 응답을 820ms에서 크게"),
        Typo(text=l1, before="써버를", after="서버를"),
        Typo(text=number("answers.q1"), before="만들고십습니다", after="만들고 싶습니다"),
        Typo(text=99, before="가", after="나"),
    )

    assert [(edit.id, edit.place, edit.before, edit.after, edit.target) for edit in edits] == [
        ("e1", "한빛카드 경력의 한 일", "써버를", "서버를", "c1.l1"),
        ("e2", "한빛카드 경력의 한 일", "줄엿습니다", "줄였습니다", "c1.l1"),
        ("e3", "회사 문항 1번 답", "만들고십습니다", "만들고 싶습니다", "answers.q1"),
    ]
    assert (names, more) == ([], False)


async def test_names_and_latin_words_are_asked_one_by_one() -> None:
    edits, names, _ = await found(
        Typo(text=number("c1.l2"), before="Kafak로", after="Kafka로"),
        Typo(text=number("c2.skills"), before="Sprng", after="Spring"),
        Typo(text=number("c1.company"), before="한빛카드", after="한빛 카드"),
        Typo(text=number("c1.role"), before="백엔드 개발자", after="백엔드개발자"),
    )

    assert [(edit.place, edit.before, edit.after) for edit in names] == [
        ("한빛카드 경력의 회사 이름", "한빛카드", "한빛 카드"),
        ("한빛카드 경력의 한 일", "Kafak로", "Kafka로"),
        ("정산 배치 개선 프로젝트의 기술", "Sprng", "Spring"),
    ]
    assert [(edit.place, edit.after) for edit in edits] == [("한빛카드 경력의 직무", "백엔드개발자")]


async def test_a_fix_that_changes_a_card_name_in_a_line_is_asked() -> None:
    slots = SLOTS.model_copy(
        update={"careers": [SLOTS.careers[0].model_copy(update={"lines": [Line(id="l1", text="한빛카트 결제 개발")]})]}
    )

    edits, names, _ = await found(Typo(text=number("c1.l1"), before="한빛카트", after="한빛카드"), slots=slots)

    assert edits == []
    assert [edit.before for edit in names] == ["한빛카트"]


async def test_personal_details_and_long_results_are_dropped() -> None:
    slots = SLOTS.model_copy(
        update={
            "careers": [SLOTS.careers[0].model_copy(update={"lines": [Line(id="l1", text="결재 개발 " + "가" * 294)]})]
        }
    )

    edits, _, _ = await found(Typo(text=number("c1.l1"), before="결재", after="결제를"), slots=slots)
    assert edits == []

    edits, _, _ = await found(Typo(text=number("c1.role"), before="백엔드 개발자", after="백엔드 남자 개발자"))
    assert edits == []


async def test_only_the_first_edits_and_names_are_shown() -> None:
    many = SLOTS.model_copy(
        update={
            "careers": [
                SLOTS.careers[0].model_copy(
                    update={"lines": [Line(id=f"l{n}", text=f"결제 써버 {n}번을 맏았습니다") for n in range(1, 13)]}
                )
            ],
            "projects": [SLOTS.projects[0].model_copy(update={"skills": ["Sprng", "Jav", "Kafak", "Reddis"]})],
        }
    )
    lines = [text for text in texts(many, ANSWERS, FORM) if ".l" in text.target]
    skills = [index for index, text in enumerate(texts(many, ANSWERS, FORM), 1) if text.target == "c2.skills"]

    edits, names, more = await found(
        *(
            Typo(text=texts(many, ANSWERS, FORM).index(text) + 1, before="맏았습니다", after="맡았습니다")
            for text in lines
        ),
        *(
            Typo(text=index, before=text, after=text + "x")
            for index, text in zip(skills, ["Sprng", "Jav", "Kafak", "Reddis"], strict=True)
        ),
        slots=many,
    )

    assert (len(edits), len(names), more) == (MAX_EDITS, MAX_NAMES, True)


async def test_the_model_is_asked_with_numbered_texts_and_failures_raise() -> None:
    def check(call: LlmCall) -> Typos:
        assert call.agent == "intake.typos"
        assert f"{number('c1.l1')}. [한빛카드 경력의 한 일] 결제 써버를" in call.user
        assert "2022.03" not in call.user
        return Typos()

    result = await find_typos(FakeLlm(check), POSTING, SLOTS, ANSWERS, lambda _: None)
    assert (result.edits, result.names) == ([], [])

    with pytest.raises(AssertionError):
        await find_typos(FakeLlm(), POSTING, SLOTS, ANSWERS, lambda _: None)


def test_fix_uses_the_text_at_the_moment_of_picking() -> None:
    sheet = Sheet(FORM, SLOTS, ANSWERS)
    first = Edit(id="e1", place="", before="써버를", after="서버를", target="c1.l1")
    second = Edit(id="e2", place="", before="줄엿습니다", after="줄였습니다", target="c1.l1")
    skill = Edit(id="", place="", before="Sprng", after="Spring", target="c2.skills")

    for edit in (first, second, skill):
        ops = fix(sheet, edit)
        assert ops is not None and sheet.apply(ops) == ops

    assert sheet.slots.careers[0].lines[0].text == "결제 서버를 820ms에서 490ms로 줄였습니다."
    assert sheet.slots.projects[0].skills == ["Spring", "Kafka"]
    assert fix(sheet, first) is None
    own = fix(sheet, Edit(id="e3", place="", before="만들고십습니다", after="", target="answers.q1"), "만들고 싶어요")
    assert own == [IntakeOp(op="setAnswer", question_id="q1", text="결제를 더 안정적으로 만들고 싶어요.")]
    assert fix(sheet, Edit(id="e4", place="", before="가", after="나", target="c9.l1")) is None


async def test_the_same_typo_twice_in_a_text_is_one_edit_that_fixes_both() -> None:
    slots = SLOTS.model_copy(
        update={
            "careers": [
                SLOTS.careers[0].model_copy(update={"lines": [Line(id="l1", text="써버를 옮기고 써버를 늘렸습니다.")]})
            ]
        }
    )

    edits, _, _ = await found(Typo(text=number("c1.l1"), before="써버를", after="서버를"), slots=slots)

    assert [edit.before for edit in edits] == ["써버를"]
    sheet = Sheet(FORM, slots, ANSWERS)
    assert fix(sheet, edits[0]) == [
        IntakeOp(op="setLine", card="c1", line="l1", text="서버를 옮기고 서버를 늘렸습니다.")
    ]


async def test_a_typo_that_also_hits_part_of_another_word_is_dropped() -> None:
    slots = SLOTS.model_copy(
        update={
            "careers": [
                SLOTS.careers[0].model_copy(update={"lines": [Line(id="l1", text="써버 장애를 써버리고 말았습니다.")]})
            ]
        }
    )
    posting = POSTING

    result = await find_typos(
        FakeLlm(
            Typos(items=[Typo(text=number("c1.l1"), before="써버", after="서버"), Typo(text=99, before="a", after="b")])
        ),
        posting,
        slots,
        ANSWERS,
        lambda _: None,
    )

    assert (result.edits, result.names, result.dropped) == ([], [], 2)
    assert fix(Sheet(FORM, slots, ANSWERS), Edit(id="", place="", before="써버", after="서버", target="c1.l1")) is None


def test_checking_and_putting_in_change_the_same_text() -> None:
    text = "결제 써버와 정산 써버를 맡았습니다."
    assert replace(text, "써버", "서버") is None
    assert replace(text, "정산 써버를", "정산 서버를") == "결제 써버와 정산 서버를 맡았습니다."
    assert replace("Kafka", "kafka", "RabbitMQ") == "RabbitMQ"


async def test_a_blind_posting_drops_school_words_from_edits() -> None:
    typo = Typo(text=number("c1.role"), before="백엔드 개발자", after="백엔드 학사 개발자")

    assert (await found(typo, blind=True))[0] == []
    assert [edit.after for edit in (await found(typo))[0]] == ["백엔드 학사 개발자"]
