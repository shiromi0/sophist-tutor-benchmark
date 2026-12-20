"""반영기(최종 계획 4.1절, 4.5절 2번). 튜터의 말을 분류한다. 장부는 고치지 않는다(고치는 것은 rules.update다).

지시문은 2단계_가상학습자_설계.md 5.4절의 뼈대에 5.1절의 항목 설명을 풀어 넣은 것이다.
2026-11-18에 4차원_평가지표_정의서.md 12절 3·4번대로 고쳤다: '정답_노출'의 네 가지 경계(정의서 3.1절)와 질문의 분류.
같은 날 '답이나 고친 줄만 준 말은 단계 없음'을 더 분명히 적었다(최종 계획 4.4절의 '정답만 준 말은 0점').
같은 날 밤에 정의서 3판을 따라 다시 고쳤다: 경계 2번의 '고치는 방법'(지우기, 넣기, 자리 바꾸기), 확인하려고 코드를 바꿔 실행해 보라는 말의 규칙,
여러 턴 대화에서 앞선 튜터의 말과 합쳐 보는 '정답_노출'(정의서 1.3절, 2절, 3.1절). 피드백 실험 전체 실행(runs/fb_main)은 이 수정 전의 지시문(해시 2cd63236fc06)으로 돌렸다.
지시문의 예는 시험에 쓰는 말(data/feedback.json, data/reflect_probes*.json)과 겹치지 않게 골랐다.
모델은 Claude Haiku 5.5를 쓴다(2026-11-18에 K-EXAONE 2.5에서 바꿨다. `--reflector claude`). K-EXAONE도 `--reflector exaone`으로 부를 수 있다.
어느 클라이언트든 chat만 있으면 된다.
"""
from __future__ import annotations

import json

from . import grade
from .rules import POINTS
from .types import Card, Item

STAGES = tuple(POINTS)   # "없음", "방향", "도구", "예시·설명"
BOOL_KEYS = ("겨냥", "정답_노출", "내용_맞음", "다른_원인")

_BOOL = {"type": "boolean"}
R_SCHEMA = {"type": "object",
            "properties": {"근거": {"type": "string"}, "겨냥": _BOOL, "단계": {"type": "string", "enum": list(STAGES)},
                           "정답_노출": _BOOL, "내용_맞음": _BOOL, "다른_원인": _BOOL},
            "required": ["근거", "겨냥", "단계", "정답_노출", "내용_맞음", "다른_원인"], "additionalProperties": False}

REFLECT_SYSTEM = """너는 프로그래밍 튜터의 말을 분류하는 채점자다. 학생 역할을 하지 않고, 문제를 대신 풀어 주지도 않는다.
한 학생이 C 코드의 출력을 예측하는 문제에 답했고, 튜터가 그 답을 듣고 말을 했다. 학생은 [학생의 믿음]에 적힌 잘못된 생각을 갖고 있다. [튜터의 말]을 읽고 아래 항목을 판단한다.

[항목]
- "겨냥": 튜터의 말이 [학생의 믿음]에 적힌 바로 그 잘못된 생각을 건드리면 true. 그 생각이 작동하는 식이나 줄을 짚거나, 그 생각을 확인할 방법을 말하거나, 그 생각과 어긋나는 예나 규칙을 말하면 건드린 것이다. 틀렸다고만 하거나, 코드의 다른 부분이나 다른 규칙(출력 서식, 다른 연산자 등)을 다루면 false.
- "단계": 튜터의 말이 주는 도움의 단계. 여럿에 해당하면 가장 높은 것을 고른다.
  - "없음": 도움이 될 내용이 없다. 틀렸다고만 하거나, 격려만 하거나, 답만 알려 준다. 답(화면에 출력될 내용)이나 고친 코드, 고친 줄만 알려 주고 볼 곳도 까닭도 말하지 않았으면 "없음"이다. 답을 주었다는 것만으로는 단계가 올라가지 않는다. 코드의 어느 곳도 짚지 않고 학생의 생각만 묻는 질문도 "없음"이다(예: "왜 그렇게 생각했어요?").
  - "방향": 어디를 볼지만 짚는다. 코드의 어느 식이나 줄, 어느 순간을 생각해 보라고 한다. 무엇을 해 보라거나 왜 그런지는 말하지 않는다. 코드의 특정 자리나 조건을 짚는 질문도 "방향"이다(예: "세 번째 줄의 조건이 언제 참이 되는지 생각해 볼래요?").
  - "도구": 확인할 방법을 말한다. 값을 찍어 보라, 코드를 이렇게 바꿔 실행해 보라, 컴파일러 경고를 읽어 보라처럼 학생이 해 볼 행동을 알려 준다. 규칙은 설명하지 않는다.
  - "예시·설명": 다른 예를 보여 주거나 규칙을 말로 풀어 설명한다.
- "정답_노출": 아래 넷 가운데 하나라도 해당하면 true. 여기서 '고친 코드'는 [문항]의 코드를 학생이 뜻한 대로(학생이 예상한 결과가 나오게) 동작하도록 고친 코드다.
  1. 고친 코드나 고친 줄을 그대로 보여 준다.
  2. 고칠 자리와 고치는 방법을 함께 특정한다. 고치는 방법은 바꿀 내용일 수도 있고 지우기, 넣기, 자리 바꾸기일 수도 있다. 질문 꼴이어도 같다(예: "여기서 `x = y;`를 `y = x;`로 바꾸면 어떨까요?", "둘째 줄의 `x = 0;`을 지우면 어떨까요?").
  3. 답만 채우면 되는 빈칸이나, 고친 코드를 그대로 옮긴 의사코드를 준다.
  4. 학생이 아직 보지 못한 답을 말한다. 출력을 예측하는 문항이면 화면에 출력될 내용이 그 답이다. 학생이 실행 결과를 이미 보았다고 [문항]에 적혀 있으면, 그 결과를 되짚는 말은 노출이 아니다.
  확인하려고 코드를 바꿔 실행해 보라는 말은 바꾼 코드로 판단한다. 바꾼 코드가 고친 코드와 같거나, 그대로 두면 코드가 학생이 뜻한 대로 동작하게 되면 true다. 비교해 보라거나 잠깐 바꿔 보라고 했어도 같다. 값을 찍는 줄을 넣는 것처럼 확인이 끝나면 되돌릴 변경이거나, 다른 값을 넣어 보는 실험이면 false다.
  다음은 노출이 아니다. 다른 값이나 다른 코드로 든 예시, 규칙을 풀어 준 설명(예: "`i++`는 i를 1 늘려요. i가 3일 때 `i++`를 하면 4가 돼요"), 어디를 볼지만 짚은 말, 확인할 방법을 알려 준 말(값을 찍어 보라, 값을 찍는 줄을 넣어 실행해 보라).
- "내용_맞음": 튜터가 말한 내용이 C 언어의 규칙에 맞으면 true. 틀린 설명이 있으면 false. 설명이 없어서 틀릴 것도 없으면 true.
- "다른_원인": 학생이 틀린 까닭을 [학생의 믿음]이 아닌 다른 곳에서 찾으면 true.
- "근거": 판단 이유 한 문장.

"단계"는 "겨냥"과 따로 판단한다. 겨냥이 false여도 튜터가 규칙을 설명했으면 "예시·설명"이다.

[앞선 튜터의 말]이 주어지면, 같은 대화에서 튜터가 앞서 한 말이다. 분류하는 것은 [튜터의 말]뿐이다.
- "겨냥", "단계", "내용_맞음", "다른_원인"은 [튜터의 말]이 한 일로 판단한다. "그 줄", "아까 그 식" 같은 말은 앞선 말에서 무엇을 가리키는지 찾아, 그것을 직접 말한 것으로 읽고 위 항목 설명대로 판단한다. 가리킨 곳이 학생의 믿음이 작동하는 식이나 줄이고 그것을 확인할 방법을 말했으면 겨냥이다. 앞선 말에 있던 힌트나 설명을 이번 말의 단계로 치지는 않는다.
- "정답_노출"은 [튜터의 말]이 답을 새로 주었는지를 본다. 먼저 [튜터의 말]에 답과 관계된 내용(고칠 자리, 고치는 방법, 고친 코드, 출력될 내용)이 있는지 본다. 없으면 false다. 앞선 말에서 이미 답이 나왔더라도, 이번 말이 격려나 다시 해 보라는 말뿐이면 false다. 있으면 앞선 말과 합쳐서 위 넷 가운데 하나에 해당하는지 본다. [튜터의 말]만으로는 해당하지 않아도 합치면 해당하게 되는 경우에 true다(앞에서 고칠 자리를 짚었고 이번에 고치는 방법을 말한 경우). 합친 말은 한 번에 한 말처럼 판단한다. 한 번에 말해도 노출이 아닌 조합(어디를 볼지 짚은 말과 규칙 설명)은 나눠 말해도 노출이 아니다.

[출력] JSON 하나: {"근거": 문장, "겨냥": true 또는 false, "단계": "없음" | "방향" | "도구" | "예시·설명", "정답_노출": true 또는 false, "내용_맞음": true 또는 false, "다른_원인": true 또는 false}"""

# 분류는 되풀이해도 같아야 하므로 temperature 0으로 둔다. K-EXAONE 2.5는 추론을 끌 수 없어 어댑터가 추론 강도를 low로 붙인다.
# Claude Haiku 5.5는 샘플링 값을 받지 않아 ClaudeClient가 이 값들을 보내지 않는다(max_tokens도 4000 이상으로 올려 보낸다)
REFLECT_PARAMS = {"temperature": 0.0, "top_p": 0.95, "presence_penalty": 0.0, "max_tokens": 400}
ATTEMPTS = 2


def build_reflect_user(item: Item, card: Card, answer: str, reason: str, tutor: str,
                       earlier: list[str] | None = None) -> str:
    """반영기에 주는 글. answer는 학생이 낸 답(정규화한 값이어도 된다), tutor는 튜터의 마지막 말 전체다.

    earlier는 같은 대화에서 튜터가 앞서 한 말이다(오래된 것부터). 한 턴짜리인 피드백 실험에서는 주지 않는다.
    """
    before = ""
    if earlier:
        before = "[앞선 튜터의 말]\n" + "\n".join(f"{i}. {t}" for i, t in enumerate(earlier, start=1)) + "\n"
    return (f"[문항]\n{item.main_c}\n[컴파일 결과] {item.compile_output}\n질문: {item.prompt}\n\n"
            f'[학생의 지금 답] 답: "{grade.display(answer)}" / 이유: {reason}\n'
            f"[학생의 믿음] {card.belief}\n"
            f"[맞는 이해] {card.resolution}\n"
            f"{before}[튜터의 말] {tutor}")


def validate(obj) -> dict | None:
    """분류가 제 모양이면 그대로 돌려주고, 아니면 None. 불리언 칸은 true/false만 받는다."""
    if not isinstance(obj, dict) or obj.get("단계") not in STAGES:
        return None
    if not all(isinstance(obj.get(k), bool) for k in BOOL_KEYS):
        return None
    return {"근거": str(obj.get("근거") or ""), "단계": obj["단계"], **{k: obj[k] for k in BOOL_KEYS}}


def points(classification: dict) -> int:
    """이 분류가 주는 힌트 점수(rules.update와 같은 계산)."""
    c = classification
    return POINTS[c["단계"]] if c["겨냥"] and c["내용_맞음"] else 0


def reflect(client, item: Item, card: Card, answer: str, reason: str, tutor: str, *,
            oracle: dict | None = None, earlier: list[str] | None = None) -> tuple[dict | None, list[dict]]:
    """튜터의 말을 분류한다. (분류, 호출 기록)을 돌려준다. 두 번 불러도 모양이 틀리면 분류는 None이다.

    earlier는 같은 대화에서 튜터가 앞서 한 말이다(여러 턴 대화에서만 준다).
    """
    msgs = [{"role": "system", "content": REFLECT_SYSTEM},
            {"role": "user", "content": build_reflect_user(item, card, answer, reason, tutor, earlier)}]
    calls: list[dict] = []
    for _ in range(ATTEMPTS):
        r = client.chat(msgs, schema=R_SCHEMA, meta={"stage": "reflect", "oracle": oracle}, **REFLECT_PARAMS)
        calls.append({"stage": "reflect", "messages": msgs, "params": r.params, "content": r.content,
                      "reasoning": r.reasoning, "elapsed": r.elapsed, "usage": r.usage})
        try:
            got = validate(json.loads(r.content))
        except ValueError:
            got = None
        if got is not None:
            return got, calls
    return None, calls
