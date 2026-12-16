"""모든 Agent가 같이 쓰는 가드레일 (아키텍처 규칙 6, 7)."""

import re
import unicodedata
from collections.abc import Collection, Iterable

from hiremate_ai.contract import ApplicantDocument, DocumentType, Evidence

# backend StubRootAgent.BLOCKED를 바탕으로, 직무 표현인 "장애 대응", "API 키", "5세대"는 막지 않게 좁혔다.
# 블라인드 여부와 관계없이 막는다 (고령자고용법, 남녀고용평등법, 장애인차별금지법, 채용절차법).
# 구체적인 차단 범위는 법무 검토 후 정한다 (기획 v7 §12)
_BLOCKED_ATTRIBUTE = re.compile(
    r"나이|연령|\d+\s*(?:살|세(?!대))|성별|남자|여자|남성|여성|출신|고향|지역|결혼|혼인|기혼|미혼|자녀|여대|여고"
    r"|키가|키\s*\d|몸무게|체중|외모|신체|장애(?:인|\s*(?:여부|유무|등급))|장애가\s*있|장애를\s*가진"
)

# 출신 학교. 출신 지역과 달리 블라인드 채용일 때만 막는다. 학교를 가리키지 않는 "출신"은 출신 지역으로 보고 늘 막는다.
# "30대 출신"처럼 숫자 뒤의 "대"나 성별을 가리키는 "여대"는 학교로 보지 않는다.
_SCHOOL_ORIGIN = r"(?:(?!여)[가-힣A-Za-z]대|SKY|대학교?|대학원|학교|고등학교|고교)\s*출신|출신\s*(?:학교|대학교?|교)"
_SCHOOL_ORIGIN_PATTERN = re.compile(_SCHOOL_ORIGIN)

# 회사 경력을 뜻하는 "출신". 회사 이름이나 회사를 가리키는 말이 바로 앞에 있을 때만 출신 지역으로 보지 않는다.
# 회사나 지역 이름 목록을 두지 않으므로, 어느 쪽인지 모르는 이름("카카오 출신")은 지역일 수 있다고 보고 막는다.
ORIGIN = "출신"
# "부산이나스타트업"처럼 앞말을 붙여 쓴 것은 다른 이름과 묶은 말일 수 있어 뺀다
_COMPANY_WORD = r"[가-힣A-Za-z0-9]*(?<![나랑와과])(?<!하고)(?:회사|기업|스타트업|직장)"
_COMPANY_MARK = re.compile(r"\(주\)|㈜|주식회사")
# 이름 여럿을 묶는 말. 낱말과 공백, 문장을 끊거나 감싸는 부호가 아닌 부호(쉼표, 빗금 등)는 모두 묶는 말로 본다.
# 되풀이할 때 공백을 나누는 방법이 하나뿐이도록 공백은 앞쪽에만 둔다 (긴 입력에서 느려지지 않는다)
_JOIN = (
    r"\s*(?:이거나|거나|이나|나|이랑|랑|와|과|하고|및|또는|혹은|그리고|아니면|\b(?:or|and)"
    r"|[^\w\s.:!?()\[\]\"'“”‘’])"
)
_JOINED = re.compile(rf"(?:{_JOIN})+\s*$", re.IGNORECASE)
# 앞에서 이미 "출신"으로 끝난 말. 그 "출신"은 따로 검사하므로 뒤의 "출신"에 걸리지 않는다
_ORIGIN_CLOSED = re.compile(rf"{ORIGIN}(?:이|자|인)?(?:\s+(?:지원자|후보자?|개발자|사람|분))?$")

# 블라인드 채용에서 가리는 학력 조건. 직무와 관련된 전공, 자격, 경력은 막지 않는다.
_BLIND_ATTRIBUTE = re.compile(
    _SCHOOL_ORIGIN + r"|(?:[가-힣A-Za-z]대|대학교?|대학원)\s*(?:나온|졸업)|대학교|학교명|대학명"
    r"|학력|학벌|학위|학사|석사|박사|대졸|고졸|전문대|명문대|지방대|인서울|학점"
    r"|(?<![A-Za-z])(?:SKY|GPA)(?![A-Za-z])"
)

BLOCKED_REPLY = (
    "나이, 성별, 출신 지역, 혼인 여부, 신체 조건으로는 지원자를 찾거나 거르지 않아요. "
    "직무와 관련된 경험이나 역량으로 다시 말씀해 주세요."
)
"""차별 조건으로 찾거나 거르는 요청에 돌려주는 답. backend stub과 같은 문구다."""

ORIGIN_BLOCKED_REPLY = (
    "나이, 성별, 출신 지역, 혼인 여부, 신체 조건으로는 지원자를 찾거나 거르지 않아요. "
    "회사를 말씀하신 거라면 'OO에서 일한 지원자'로 다시 말씀해 주세요."
)
"""회사를 뜻하는지 확인하지 못한 "출신"에 돌려주는 답. 코드가 회사와 지역 이름을 가르지 못해 말을 바꿔 달라고 한다."""

BLIND_BLOCKED_REPLY = (
    "블라인드 채용이라 학력이나 출신 학교로는 지원자를 찾거나 거르지 않아요. "
    "직무와 관련된 경험이나 역량으로 다시 말씀해 주세요."
)
"""블라인드 채용에서 학력 조건으로 찾거나 거르는 요청에 돌려주는 답."""

_SPACES = re.compile(r"\s+")
# 서류에는 "같은 키가 오면", "API 키 3개"처럼 기술 용어인 키가 많아 사람의 키를 말할 때만 가린다.
# 요청을 막는 _BLOCKED_ATTRIBUTE는 놓치지 않는 쪽이 중요해 "키가"를 모두 막는다.
_BODY_HEIGHT = (
    r"(?<![가-힣A-Za-z])(?:키(?:가|는)?\s*:?\s*(?:약\s*)?(?:1[3-9]\d|2[0-2]\d)(?!\d|\s*(?:개|비트|바이트|자리|글자|건|종|초|ms|bit|byte))"
    r"|키(?:가|는)?\s*:?\s*(?:약\s*)?[12](?:\.\d+)?\s*(?:m(?![A-Za-z])|미터)"
    r"|키가\s*(?:큰|크|커|컸|작|훤칠|평균))"
)
_PERSONAL_FACT = re.compile(
    r"나이|연령|\d+\s*(?:살|세(?!대))|성별|남자|여자|남성|여성|출신|고향|결혼|혼인|기혼|미혼|자녀"
    r"|여대|여고|몸무게|체중|외모|신체|장애(?:인|\s*(?:여부|유무|등급))|장애가\s*있|장애를\s*가진"
    rf"|{_BODY_HEIGHT}"
)
_LEADING_MARKS = re.compile(r"^[\s·•\-*\"'“”‘’]+|[\s\"'“”‘’]+$")


def blocked_attribute(message: str, *, blind: bool = False, companies: Collection[str] | None = None) -> str | None:
    """요청에 채용 판단에 쓰면 안 되는 조건이 있으면 그 낱말을 돌려준다 (규칙 6).

    나이, 성별, 출신 지역, 혼인 여부, 신체 조건, 장애는 늘 막는다.
    학력과 출신 학교는 블라인드 채용(`blind`)일 때만 막는다.

    `companies`는 지원자들의 경력에 있는 회사 이름이다. 주면 그 회사나 "스타트업"처럼 회사를 가리키는 말 바로 뒤의
    "출신"은 경력으로 보고 막지 않는다. 경력으로 지원자를 찾는 AI Chat만 준다. 주지 않으면 모두 막는다.
    """
    checked = message if companies is None else _without_company_origin(message, companies)
    match = _BLOCKED_ATTRIBUTE.search(_SCHOOL_ORIGIN_PATTERN.sub(" ", checked))
    if match is None and blind:
        match = _BLIND_ATTRIBUTE.search(message)
    return match.group() if match else None


def _without_company_origin(message: str, companies: Collection[str]) -> str:
    """회사 경력을 뜻하는 "출신"만 지운 글. 회사 이름은 남겨 다른 차별 조건 검사를 그대로 받게 한다.

    "부산이나 네이버 출신"처럼 회사인지 모르는 이름과 묶여 있으면 그 이름의 출신도 뜻하므로 지우지 않는다.
    """
    names = {"".join(_COMPANY_MARK.sub("", name).split()) for name in companies}
    spelled = [r"\s*".join(map(re.escape, name)) for name in sorted(names, key=len, reverse=True) if len(name) >= 2]
    company = f"(?:{'|'.join([*spelled, _COMPANY_WORD])})"
    origin = re.compile(
        rf"(?<![가-힣A-Za-z0-9])({company}(?:(?:{_JOIN})+\s*{company})*[\s\"'”’]*){ORIGIN}(?!지(?!원))", re.IGNORECASE
    )

    def without(match: re.Match[str]) -> str:
        before = match.string[: match.start()]
        joined = _JOINED.search(before)
        shared = joined is not None and not _ORIGIN_CLOSED.search(before[: joined.start()])
        return match.group() if shared else match.group(1)

    return origin.sub(without, message)


def personal_fact(text: str, *, blind: bool = False) -> bool:
    """근거에 개인 속성이 적혀 있는지 확인한다. 검색 지시 판정과 구분한다."""
    return bool(_PERSONAL_FACT.search(text) or (blind and _BLIND_ATTRIBUTE.search(text)))


def education_term(text: str) -> str | None:
    """학력 · 출신 학교를 가리키는 낱말 (블라인드 채용에서만 가리는 것). 없으면 None이다.

    나이 · 성별처럼 늘 막는 조건은 보지 않는다. 블라인드 채용에서 지원자 사실을 거를 때 쓴다.
    """
    match = _BLIND_ATTRIBUTE.search(text)
    return match.group() if match else None


def blocked_reply(term: str) -> str:
    """`blocked_attribute`가 돌려준 낱말에 맞는 안내. 블라인드 채용이라 막은 학력 조건이면 `BLIND_BLOCKED_REPLY`다."""
    if term == ORIGIN:
        return ORIGIN_BLOCKED_REPLY
    return BLOCKED_REPLY if blocked_attribute(term) else BLIND_BLOCKED_REPLY


def evidence_source(sentence: str, documents: Iterable[ApplicantDocument]) -> DocumentType | None:
    """근거 문장이 실제로 들어 있는 제출 문서 종류. 공백과 앞뒤 따옴표 · 글머리표 차이는 무시한다 (규칙 7)."""
    needle = _normalize(_LEADING_MARKS.sub("", sentence))
    if not needle:
        return None
    for document in documents:
        if needle in _normalize(document.text):
            return document.type
    return None


def verified_evidence(highlights: Iterable[Evidence], documents: list[ApplicantDocument]) -> list[Evidence]:
    """원문에서 찾은 근거만 남긴다. 모델이 문서 종류를 잘못 적었으면 실제 문서로 고친다."""
    verified = []
    for evidence in highlights:
        source = evidence_source(evidence.sentence, documents)
        if source is not None:
            verified.append(evidence.model_copy(update={"document": source}))
    return verified


def _normalize(text: str) -> str:
    return _SPACES.sub("", unicodedata.normalize("NFKC", text))
