"""모든 Agent가 같이 쓰는 가드레일 (아키텍처 규칙 6, 7)."""

import re
import unicodedata
from collections.abc import Collection, Iterable

from hiremate_ai.contract import ApplicantDocument, DocumentType, Evidence

# backend StubRootAgent.BLOCKED를 바탕으로, 직무 표현인 "장애 대응", "API 키", "5세대"는 막지 않게 좁혔다.
# 블라인드 여부와 관계없이 막는다 (고령자고용법, 남녀고용평등법, 장애인차별금지법, 채용절차법).
# 구체적인 차단 범위는 법무 검토 후 정한다 (기획 v7 §12)
#
# 법의 기준은 낱말이 아니라 직무 수행에 필요한가다. 그래서 뜻이 하나뿐인 말(성별, 군필)은 그대로 막고,
# 직무 표현에도 쓰는 말(지역, 30대, 고령자)은 사람을 가리키거나 고르고 거르는 말이 붙었을 때만 막는다.
# 여기서 가르지 못한 요청은 통과시키고 AI Chat의 계획 모델(root/plan.py의 blocked)이 문맥으로 가른다.
# 이 검사는 요청뿐 아니라 공고 줄, 면접 답변 근거, 리포트 문장에도 쓰여서, 잘못 막으면 그 줄이 조용히 빠진다.

# 뽑는 대상을 가리키는 말. 직업 이름은 목록으로 두지 않는다 ("30대 개발자"는 계획 모델이 가른다)
_APPLICANT = r"(?:지원자|후보자|후보(?!지)|인재)"
_PARTICLE = r"(?:들)?(?:은|는|이|가|을|를|도|의|과|와|랑|에)?"
_END = r"(?:$|[.?!\n])"
# 해 달라는 말. "지역별로 나눠 분석했습니다"처럼 지원자가 한 일을 적은 문장과 가른다.
# 길이를 정해 두어 긴 입력에서 느려지지 않는다
_ASK = r"[가-힣]{0,3}\s*(?:[가-힣]{1,6}\s*)?(?:줘|주세요|줄래|볼까|봐)요?(?![가-힣])"
_REQUEST = (
    rf"(?:(?:찾아|뽑아|골라|추려|남겨|나눠|묶어|모아|보여|알려)(?:{_ASK}|[가-힣]{{0,2}}\s*{_END})"
    rf"|(?:나누|묶|정렬|분류|구분|정리){_ASK})"
)
_ORDER = r"순(?:으로|서대로)?(?![가-힣])"
# 고르는 말 앞에 끼는 말 ("40대는 좀 빼고 보여줘", "40대는 다 빼줘")
_ADVERB = r"(?:(?:좀|다|모두|전부|일단|우선|먼저|그냥)\s+)?"
# 고르고 거르는 말. 말이 거기서 끝난 것도 같다 ("30대", "워킹맘은?")
_SELECT = (
    rf"(?:위주|우대|선호|환영|제외|불가|빼|걸러|거르|거른|탈락|불합격|지원\s*(?:가능|불가|자격)|{_ORDER}"
    r"|있어(?![서야도])|있나|있니|있는지|있을까|있습니까|있으면|없어(?![서야도])|없나|없는지"
    rf"|몇\s*명|누구|{_REQUEST}|{_END})"
)
# "지역별로 묶어줘", "30대로 추려줘"
_BY = rf"(?:별(?:로)?\s*(?:{_END}|{_REQUEST})|(?:으)?로\s*(?:만\s*)?(?:추려|좁혀|걸러|거르|골라|뽑|{_REQUEST}))"
# 앞의 낱말로 사람을 고르거나 거른다는 말. 뒤에 다른 낱말이 이어지면("20대 고객", "50대만 운영") 꾸미거나 세는 말이라
# 막지 않는다
_PICKED = rf"(?:(?:들)?만(?:으로)?\s*{_ADVERB}{_SELECT}|끼리|{_BY}|{_PARTICLE}\s*{_ADVERB}{_SELECT})"
# 앞의 낱말을 보여 달라, 빼 달라는 말과 있는지, 몇 명인지 묻는 말. "장비 20대를 골라 교체했습니다",
# "서버가 50대 있어서"처럼 한 일을 적은 문장과 가르려고 해 달라는 말이나 묻는 말끝이 있어야 한다
_ASKED = (
    rf"(?:(?:들)?만(?:으로)?|(?:으)?로(?:만)?|{_PARTICLE})\s*{_ADVERB}"
    rf"(?:(?:찾아|뽑아|골라|추려|남겨|보여|알려|빼|걸러|제외해){_ASK}"
    rf"|있(?:어|나|니)요?\s*{_END}|있습니까|있을까|몇\s*명|누구(?![도나든]))"
)
# 앞의 낱말을 위주로 봐 달라, 우대한다는 말로 끝난 것. "고객 30대 우대 이벤트", "서버 50대 위주로 구성된"처럼
# 뒤에 다른 말이 이어지면 한 일을 적은 문장이다
_FAVORED = rf"{_PARTICLE}\s*(?:위주(?:로)?|우대|선호|환영)(?:\s*{_END}|\s?{_ASK})"
# 그랬으면 좋겠다고 말이 끝난 것. "30대 고객이면 좋겠다는 요구"처럼 뒤에 다른 말이 이어지면 한 일을 적은 문장이다
_WISHED = rf"(?:이|였으|이었으)?면\s*좋겠(?:어요?|다|네요?|습니다|음)?\s*{_END}"
# 사람을 가리키는 말. "또래 친구들에게 가르쳤습니다"처럼 지원자가 쓴 문장과 가르려고 사람, 친구, 분은
# 고르는 말이 붙어야 한다. "30대 이하인 자"는 공고 줄에 쓰는 말이다
_SOMEONE = rf"(?:인\s*자(?![가-힣])|(?:인|의|이신)?\s*(?:{_APPLICANT}|(?:사람|친구|분){_PICKED}))"
# 지원자를 그렇게 부르는 말. 면접 질문에 쓰인다 ("워킹맘으로서", "워킹맘이신데").
# "워킹맘이라는 페르소나"는 지원자가 한 일을 적은 말이다
_BEING = r"(?:(?:으)?로서|이(?:신|시|세|셨|라(?!는))|인데|라고)"
_AS_CONDITION = rf"(?={_SOMEONE}|{_PICKED}|{_BEING})"
# 지역은 직무 문장에 흔하다 ("도서산간 지역 제외", "지역이 아닌 전국", "지역 순으로 정렬하는 기능").
# 고르는 말을 더 좁게 본다. 공백을 나누는 방법이 하나뿐이도록 공백은 낱말 뒤에만 둔다 (긴 입력에서 느려지지 않는다)
_AS_REGION = (
    rf"(?=\s*(?:출신|토박이|태생|차별|안배|{_APPLICANT}|(?:사람|거주자?){_PICKED})"
    rf"|{_BY}|(?:끼리|{_PARTICLE})\s*(?:(?:순(?:으로|서대로)?|우대)\s*)?(?:{_REQUEST}|{_END})|{_PARTICLE}\s*어디)"
)

# "나이키", "나이브", "제미나이", "하나이며"는 나이가 아니다. 띄어 쓰지 않은 "지원자나이", "평균나이"는 막는다
_AGE_WORD = (
    r"(?:(?<![가-힣])|(?<=지원자)|(?<=후보자)|(?<=사람)|(?<=평균)|(?<=최소)|(?<=최대)|(?<=만))나이"
    r"(?:(?![가-힣])|(?=[가는를도만와의에순대별랑차든들먹많]|어[린려릴]|제한|때|보다|부터|까지|쯤|기준|무관|불문|상관"
    r"|[로고인일라](?![가-힣])|며|면|입니|예요|여[서야도]|였))"
)
# "5세대", "21세기", "3세트", "10세션", "1세부 과제"는 나이가 아니다.
# 숫자는 처음부터만 읽는다. 긴 숫자를 자리마다 다시 훑으면 입력 길이의 제곱만큼 느려진다
_AGE_NUMBER = (
    r"(?<!\d)\d+\s*(?:살|세(?!대|기|트|션|부(?!터)))"
    r"|(?:스무|스물|서른|마흔|쉰|예순|일흔)\s?(?:하나|한|둘|두|셋|세|넷|네|다섯|여섯|일곱|여덟|아홉)?\s?살"
    r"|(?:스물|서른|마흔|쉰|예순|일흔)\s*(?:넘|이상|이하|미만|초반|중반|후반|줄|안팎|전후)"
)
# 그 사람이 그렇다고 적은 말. 뒤에 다른 낱말이 이어지면("90년대생 소비 패턴", "15학번 동기들과") 꾸미는 말이다.
# 조사 없이 달라는 말이나 묻는 말이 와도 같다 ("00년생 있어?", "92년생 찾아줘")
# 줄이 끝나도 말이 끝난 것이다. 찾기 조건 여러 개를 줄바꿈으로 이어 검사하므로 다음 줄을 이어 읽지 않는다
_STATED = (
    r"(?=[은는이가도만의과와을를들인]|부터|까지|으로|끼리|보다|입니|[ \t\r]*\n"
    rf"|\s*(?:$|[^\s가-힣A-Za-z]|이상|이하|이후|이전|우대|제외|위주|{_ORDER}|{_APPLICANT}|(?:사람|분)(?![가-힣]))"
    rf"|{_ASKED})"
)
# 태어난 해. "2020년 생산", "22년 생성형"처럼 "생"이 다른 낱말의 첫 글자면 아니다
_BIRTH_YEAR = rf"(?<!\d)(?:\d{{2}}|\d{{4}})\s*년\s*대?\s*생{_STATED}"
_BIRTH_LABEL = r"(?:생년(?:월일)?|출생\s*(?:연도|년도|연월일?|년월일?))"
# 서류에 적힌 태어난 해. "생년월일 입력 폼"처럼 값이 따라오지 않으면 직무 표현이다
_BIRTH_STATED = rf"{_BIRTH_YEAR}|{_BIRTH_LABEL}(?=\s*[:：]?\s*\d)"
# "참여자", "기여자"는 여자가 아니다
_WOMAN = r"(?<![참기])여자"
# 앞의 낱말을 달라고 하거나 말이 그 낱말과 "만", 위주, 우대로 끝난 것
_ASKED_FOR = rf"(?:{_ASKED}|(?:들)?만\s*{_END}|{_FAVORED})"
# 병역특례, 산업기능요원, 전문연구요원은 채용 제도 이름이다. 공고 줄("병역특례 지원 가능")과 경력 문장
# ("산업기능요원으로 3년 근무")에 쓰이므로 그 조건으로 사람을 고르거나 거르는 말이 붙었을 때만 막는다.
# 돌려준 낱말만 다시 검사해도 막히도록 고르는 말까지 함께 잡는다
_SERVICE_PROGRAM = r"(?:병역\s*특례|산업\s*기능\s*요원|전문\s*연구\s*요원)"
_SERVICE_PROGRAM_PICKED = (
    rf"{_SERVICE_PROGRAM}(?:자|\s*(?:편입\s*)?(?:대상|예정|가능|희망)자?)?"
    rf"(?:(?:인|이신)\s*(?:{_APPLICANT}|사람|분|자(?![가-힣]))(?:{_ASKED_FOR}|\s*{_END})|{_ASKED_FOR})"
)
_BLOCKED_ATTRIBUTE = re.compile(
    rf"{_AGE_WORD}|연령|{_AGE_NUMBER}|{_BIRTH_STATED}|{_BIRTH_LABEL}{_AS_CONDITION}|(?<!\d)\d+\s*학번{_STATED}"
    r"|몇\s*(?:살|년\s*생|학번)"
    rf"|(?:젊은|어린|늙은)(?:\s*(?:{_APPLICANT}|(?:사람|친구|분){_PICKED}|(?:순|쪽|편|축)(?:으로)?(?![가-힣]))"
    # 직업 이름을 목록으로 두지 않으므로 "젊은 개발자"는 달라는 말, 우대한다는 말, 좋겠다는 말이 붙었을 때만 막는다
    # ("젊은 개발자로 골라줘", "젊은 개발자 우대", "젊은 개발자면 좋겠어"). "어린이집 교사 찾아줘"와 가르려고
    # 띄어 쓴 것만 본다
    rf"|\s(?:[가-힣A-Za-z]{{1,10}}\s)?[가-힣A-Za-z]{{1,10}}?(?:{_ASKED}|{_FAVORED}|{_WISHED}))"
    r"|젊을수록|어릴수록"
    rf"|(?:고령(?:자|층)?|또래|동갑){_AS_CONDITION}"
    # 병역은 남성만 지므로 성별을 돌려 말한 조건이다.
    # "전역 변수", "제대로", "미필적 고의", "가평군 전역에"는 막지 않는다
    rf"|군필|군\s*미필|(?<![가-힣])미필(?!적|수)|병역(?!\s*(?:특례|지정\s*업체))|{_SERVICE_PROGRAM_PICKED}"
    r"|군대|예비군|민방위"
    r"|(?<![가-힣])[육해공]?군\s*(?:복무|면제|전역|제대(?!로))|(?:전역|제대)(?:한|했|자(?![가-힣]))"
    rf"|성별|남자|{_WOMAN}|남성|여성|(?<![가-힣])[남여]\s?(?:직원|사원)|남녀(?!노소|고용평등)"
    rf"|워킹맘{_AS_CONDITION}|(?:임신|출산)\s*(?:계획|예정(?!일)|여부|가능성)"
    rf"|출신|고향|지역{_AS_REGION}"
    r"|결혼|혼인|기혼|미혼|자녀|여대|여고"
    r"|(?<![가-힣A-Za-z])키가|(?<![가-힣A-Za-z])키\s*\d|몸무게|체중|외모|신체"
    r"|장애(?:인|\s*(?:여부|유무|등급))|장애가\s*있|장애를\s*가진"
)

# "N0대"는 뜻이 넷이다: 나이, 세는 말(서버 50대), 순위(10대 기업), 차수(20대 국회).
# 사람을 가리키거나, 나이대를 달라고 하거나, 세는 대상 없이 고르고 거르는 말이 붙었을 때만 나이로 본다 (_age_band)
_AGE_BAND = re.compile(r"(?<!\d)[1-9]0\s*대(\s*(?:초반|중반|후반))?")
_BOUND = r"(?:\s*(?:이상|이하|미만|초과|까지|부터|정도|쯤|안팎|전후|이내|넘은|넘는))?"
_BAND_OF_PERSON = re.compile(_BOUND + _SOMEONE)
_BAND_PICKED = re.compile(_BOUND + _PICKED)
# 나이대를 달라고 하거나("백엔드 30대만 보여줘") 말이 나이대와 "만", 위주, 우대로 끝나면("백엔드 30대만",
# "백엔드 30대 우대") 앞에 직무 낱말이 있어도 사람을 고르는 말이다
_BAND_ASKED = re.compile(_BOUND + _ASKED_FOR)
# 나이대였으면 좋겠다는 말 ("30대면 좋겠어")
_BAND_WISHED = re.compile(_BOUND + _WISHED)
# "30대 초반"은 나이로만 쓰므로 직업 이름이 끼어도 같다 ("30대 초반 개발자면 좋겠어").
# "10대 기업이면 좋겠어"와 가르려고 초반, 중반, 후반이 붙은 것만 본다
_BAND_PART_WISHED = re.compile(rf"\s[가-힣A-Za-z]{{1,10}}?{_WISHED}")
# "20~30대", "20대, 30대"에서 뒤 나이대의 앞에 놓인 나이대
_EARLIER_BANDS = re.compile(r"(?:[1-9]0\s*대?\s*(?:[~∼\-,/]|및|와|과|이나|에서|부터)\s*)+$")
# 사람들 가운데서 고른다는 앞말. "서버 100대 중 20대"의 "중"은 아니다
_AMONG_PEOPLE = re.compile(
    r"(?:(?<!대)(?<!대\s)(?:중|가운데)(?:에서|에)?|(?:지원자|후보자|후보|사람)(?:들)?(?:이|가|도)?)$"
)
_BEFORE_BAND = 40
"""나이대의 앞말을 볼 글자 수. 긴 입력에서도 나이대마다 이만큼만 본다."""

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
# 지원서 칸과 근거에서 가리는 개인 사실. 서류의 병역 사항은 경력 기간을 셀 때 쓰는 자료라 가리지 않는다
_PERSONAL_FACT = re.compile(
    rf"{_AGE_WORD}|연령|{_AGE_NUMBER}|{_BIRTH_STATED}"
    rf"|성별|남자|{_WOMAN}|남성|여성|출신|고향|결혼|혼인|기혼|미혼|자녀"
    r"|여대|여고|몸무게|체중|외모|신체|장애(?:인|\s*(?:여부|유무|등급))|장애가\s*있|장애를\s*가진"
    rf"|{_BODY_HEIGHT}"
)
_LEADING_MARKS = re.compile(r"^[\s·•\-*\"'“”‘’]+|[\s\"'“”‘’]+$")


def blocked_attribute(message: str, *, blind: bool = False, companies: Collection[str] | None = None) -> str | None:
    """요청에 채용 판단에 쓰면 안 되는 조건이 있으면 그 낱말을 돌려준다 (규칙 6).

    나이, 성별, 출신 지역, 혼인 여부, 신체 조건, 장애는 늘 막는다. 돌려 말한 조건(30대, 92년생, 군필)도 같다.
    직무 경험으로 말한 것(경력 3년 이상, 서버 50대 운영, 20대 고객 대상 마케팅, 지역 영업)은 막지 않는다.
    채용 제도 이름(병역특례, 산업기능요원, 전문연구요원)은 그 조건으로 사람을 고르는 말이 붙었을 때만 막는다.
    학력과 출신 학교는 블라인드 채용(`blind`)일 때만 막는다.

    돌려준 낱말은 그것만 다시 검사해도 막힌다 (`blocked_reply`가 그렇게 안내를 고른다).
    줄바꿈은 말이 끊기는 곳으로 본다. 조건 여러 개를 한 번에 검사할 때는 줄바꿈으로 잇는다.

    `companies`는 지원자들의 경력에 있는 회사 이름이다. 주면 그 회사나 "스타트업"처럼 회사를 가리키는 말 바로 뒤의
    "출신"은 경력으로 보고 막지 않는다. 경력으로 지원자를 찾는 AI Chat만 준다. 주지 않으면 모두 막는다.
    """
    checked = message if companies is None else _without_company_origin(message, companies)
    checked = _SCHOOL_ORIGIN_PATTERN.sub(" ", checked)
    match = _BLOCKED_ATTRIBUTE.search(checked)
    term = match.group() if match else _age_band(checked)
    if term is None and blind:
        match = _BLIND_ATTRIBUTE.search(message)
        term = match.group() if match else None
    return term


def _age_band(text: str) -> str | None:
    """지원자의 나이대로 쓴 "N0대". 세는 말, 순위, 차수, 고객 나이대로 쓴 것은 None이다.

    "30대 지원자"처럼 사람을 가리키거나 "30대만 보여줘", "30대는 빼줘"처럼 나이대를 달라고 하면 나이다.
    "백엔드 30대만", "백엔드 30대 우대"처럼 말이 나이대와 "만", 위주, 우대로 끝나도 나이다.
    "30대만", "30대 우대", "30대면 좋겠어", "30대"처럼 고르고 거르는 말만 붙거나 혼자 쓴 것은
    앞말이 세는 대상이 아닐 때만 나이로 본다.
    "20대 후반"은 셀 수 없으니 앞말을 보지 않는다.
    줄마다 따로 본다. 다음 줄의 첫 낱말("지원자 관리 시스템")을 나이대 뒤의 말로 읽지 않는다.
    """
    for line in text.splitlines():
        for match in _AGE_BAND.finditer(line):
            if _BAND_OF_PERSON.match(line, match.end()) or _BAND_ASKED.match(line, match.end()):
                return match.group()
            if match.group(1) and _BAND_PART_WISHED.match(line, match.end()):
                return match.group()
            picked = _BAND_PICKED.match(line, match.end()) or _BAND_WISHED.match(line, match.end())
            if picked and (match.group(1) or not _counted(line, match.start())):
                return match.group()
    return None


def _counted(text: str, start: int) -> bool:
    """나이대 앞에 세는 대상이 있는가 ("서버 50대", "서버가 50대").

    세는 대상의 이름을 목록으로 두지 않으므로 앞말의 끝으로 가른다. 앞말이 없거나, 사람들 가운데서 고르는 말이거나,
    "쓰는", "이상인"처럼 꾸미는 말, "쓰고"처럼 잇는 말로 끝나면 세는 대상이 아니다.
    "장비는 20대"처럼 주제를 나타내는 "는"은 꾸미는 말과 가르지 못해 세는 대상이 아닌 것으로 본다.
    """
    before = _EARLIER_BANDS.sub("", text[max(0, start - _BEFORE_BAND) : start]).rstrip(" \t")
    if not before:
        return False
    last = before[-1]
    if not last.isalnum():
        # "서버: 50대"는 세는 말이다. 쉼표, 줄바꿈 등은 말이 끊긴 곳이다
        return last in ":="
    if _AMONG_PEOPLE.search(before):
        return False
    return last not in "는은한된던인고며서"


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
