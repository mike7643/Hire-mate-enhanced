/**
 * 회사 문항이 지원자에게 물을 수 없는 개인 조건(채용절차법 제4조의3, AGENTS.md 규칙 6)을 묻는지 본다.
 * 주제와 낱말은 backend posting.QuestionGuard와 같다. 저장할 때 backend가 다시 검사한다.
 */
const TOPICS: [string, RegExp][] = [
  ['나이', /나이|연령|생년|몇\s*살|\d+\s*살|\d+\s*세(?!대)/],
  ['성별', /성별|남성|여성|남자|여자/],
  ['혼인 여부', /결혼|혼인|기혼|미혼|배우자|자녀|임신|출산/],
  ['출신 지역', /출신\s*(지역|지)|고향|본적|출생지|태어난\s*곳/],
  [
    '신체 조건',
    /(?<![A-Za-z]\s?)키\s*(가|는|와|및|,)|신장|몸무게|체중|외모|용모|신체|장애\s*(여부|유무|등급)/,
  ],
  ['가족 · 재산', /가족|부모|형제|자매|재산|자가\s*(주택|여부|소유)|주택\s*소유|전세|월세/],
]

/** 문항이 묻는 개인 조건의 주제 이름. 직무 문항이면 null이다 */
export function blockedTopic(text: string): string | null {
  return TOPICS.find(([, pattern]) => pattern.test(text))?.[0] ?? null
}

/** "혼인 여부는", "성별은"처럼 주제 이름 뒤에 붙는 조사 */
export function topicWithParticle(topic: string) {
  const code = topic.charCodeAt(topic.length - 1) - 0xac00
  return topic + (code >= 0 && code % 28 !== 0 ? '은' : '는')
}
