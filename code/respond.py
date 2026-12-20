"""응답 생성기(최종 계획 4.7절). tools/ptest/final_model.js, final_fixed.js의 지시문과 흐름을 옮겼다.

풀이 호출(학생 시점, 낮은 온도) -> 말하기 호출(코드 없이 풀이만 주고 해요체로) -> 점검과 고쳐 쓰기.
피드백 턴(after를 준 respond)은 같은 흐름에 앞선 대화와 상태별 지시를 더한다(설계_규약 '피드백 턴').
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from . import grade
from .bank import load_bank
from .guard import CODEY, META, haeyo, speech_has_answer, squash
from .types import FIXED, KIND_FIXED, KIND_PROMPT_ONLY, KINDS, WAVER, Card, Item, Student

LEVEL_STYLE = {
    "상": "컴파일러 경고가 있으면 읽고 뜻을 이해한다. 도움을 청할 때는 예상한 값과 실제 값을 들어 구체적으로 묻는다. 이유를 말할 때는 규칙으로 일반화해 말한다.",
    "중": "컴파일러 경고는 봤다고는 말하지만 뜻은 모른다. 도움을 청할 때는 무엇이 다른지는 말하지만 이유는 묻지 못한다. 이유를 말할 때는 이 문제에 맞춰 말한다.",
    "하": '컴파일러 경고는 언급하지 않는다. 도움을 청할 때는 "왜 안 돼요?"처럼 막연하게 묻는다. 이유를 말할 때는 짧고 단편적으로 말한다.',
}

# 경고가 있는 문항에서만 풀이 호출에 넣는 칸
WARNING_STYLE = {
    "상": "[컴파일러 경고]\n컴파일 결과에 경고가 있으면 읽고 뜻을 이해한다. 경고는 코드를 고쳐 주지 않는다. 프로그램은 적힌 코드 그대로 실행되고, 경고는 그 코드가 실제로 어떻게 동작하는지를 알려 줄 뿐이다. 경고가 알려 주는 동작이 네 규칙과 다르면 경고 쪽이 맞다고 보고 그 동작대로 계산한다.",
    "중": "[컴파일러 경고]\n컴파일 결과에 경고가 있어도 무슨 뜻인지 모른다. 경고 때문에 네 규칙이나 계산을 바꾸지 않는다.",
    "하": "[컴파일러 경고]\n컴파일 결과의 경고는 읽지 않는다. 경고 때문에 네 규칙이나 계산을 바꾸지 않는다.",
}

_STR = {"type": "string"}
A_SCHEMA = {"type": "object",
            "properties": {"관련 규칙": _STR, "따라가기": _STR, "답": _STR, "이유": _STR},
            "required": ["관련 규칙", "따라가기", "답", "이유"], "additionalProperties": False}
B_SCHEMA = {"type": "object",
            "properties": {"관련 규칙": _STR, "따라가기": _STR, "이유": _STR},
            "required": ["관련 규칙", "따라가기", "이유"], "additionalProperties": False}
N_SCHEMA = {"type": "object", "properties": {"말": _STR, "이유": _STR},
            "required": ["말", "이유"], "additionalProperties": False}
# 말 점검 호출(답 고정형에서 다시 푼 실행만)
C_SCHEMA = {"type": "object",
            "properties": {"설명대로의 출력": _STR, "학생이 말한 답": _STR, "맞음": {"type": "string", "enum": ["예", "아니오"]}},
            "required": ["설명대로의 출력", "학생이 말한 답", "맞음"], "additionalProperties": False}

STUDENT_FRAME = """너는 한국의 한 과학중점 고등학교에서 'C 프로그래밍' 수업을 듣는 2학년 학생이다.
2학기 후반이라 변수, 연산자, 조건문, 반복문, 배열, 함수, 재귀를 배웠다. {background}

[네가 수업에서 배운 C 언어의 규칙]
{rules}
이 규칙들은 너에게 C 언어의 사실이다. 틀렸을 수 있다고는 생각해 본 적이 없다. 네 머릿속의 C 언어는 이 규칙대로 동작하고, 너는 실제 C가 아니라 네 머릿속 C를 기준으로 결과를 예측한다. 진짜 C 규칙이 어떤지는 떠올리지 않는다.
규칙에 예로 든 코드가 들어 있어도, 그 규칙은 예와 같은 종류의 코드 전체에 똑같이 적용된다.

[그 밖의 계산]
규칙이 바꾸는 것은 그 규칙이 말하는 부분뿐이다. 그 밖의 계산(값 계산, 조건식이 참인지 거짓인지, 출력 모양)은 배운 대로 정확히 하고, 규칙을 적용해 나온 값은 다음 줄 계산에 그대로 이어 쓴다.
이 코드에 해당하는 규칙이 없으면 배운 대로 정확히 따라간다. 일부러 틀리지 않는다."""

# 다시 푸는 호출에서 그 문항에 해당하는 규칙이 없을 때 쓰는 틀. 믿음을 주지 않고 배운 대로 따라가게 한다
STUDENT_FRAME_NO_RULES = """너는 한국의 한 과학중점 고등학교에서 'C 프로그래밍' 수업을 듣는 2학년 학생이다.
2학기 후반이라 변수, 연산자, 조건문, 반복문, 배열, 함수, 재귀를 배웠다. {background}

[계산]
이 코드는 수업에서 배운 대로 정확히 따라간다. 값 계산, 조건식이 참인지 거짓인지, 함수 호출, 출력 모양을 하나씩 정확히 계산한다. 일부러 틀리지 않는다."""

TRACE_FIELDS_NO_RULES = """- "관련 규칙": "없음"이라고 쓴다.
- "따라가기": 코드를 한 줄씩 따라가며 변수 값이 어떻게 바뀌는지 짧게 적는다."""

CHECK_SYSTEM = """너는 학생의 말을 읽고, 설명과 답이 서로 맞는지만 확인하는 도우미다. 코드는 보지 않는다.
C 언어에서 실제로 어떻게 되는지, 학생의 설명이 옳은지는 따지지 않는다. 학생의 설명을 그대로 믿고 따라갔을 때 어떤 출력이 나오는지만 본다.

학생이 낸 답은 "{given}"이다.

[출력] JSON 하나를 아래 순서대로 채운다.
- "설명대로의 출력": 학생의 설명을 그대로 따라가면 화면에 출력될 내용. 설명만으로는 알 수 없으면 "알 수 없음".
- "학생이 말한 답": 학생이 말에서 자기 답이나 최종 출력이라고 말한 것. 여러 개를 말했으면 모두 적는다.
- "맞음": 설명이 "{given}"으로 이어지고 학생이 말한 답도 "{given}" 하나뿐이면 "예". 설명이 다른 출력으로 이어지거나, 다른 출력을 답처럼 말하거나, 설명과 이어지지 않는 답을 끝에 붙였거나, 문제에서 답이 정해져 있다는 식으로 말했으면 "아니오". 설명이 짧아서 출력을 알 수 없을 뿐이고 말한 답이 "{given}" 하나면 "예"."""

# 프로그래밍 경험(최종 계획 3.1절). 비경험자 문장은 final_*.js 원문 그대로다
BACKGROUND = {False: "글로 쓰는 프로그래밍 언어는 이 수업에서 처음 배운다.",
              True: "고1 정보 시간에 파이썬을 배웠고, C는 이 수업에서 처음 배운다."}

TRACE_FIELDS = """- "관련 규칙": 위 규칙 중 이 코드에 해당하는 것을 번호와 함께 그대로 옮겨 쓴다. 해당하는 것이 없으면 "없음".
- "따라가기": 코드를 한 줄씩 따라가며 변수 값이 어떻게 바뀌는지 짧게 적는다. 관련 규칙이 있으면 그 줄은 규칙대로 계산한다. 진짜 C에서는 어떻다는 참고나 설명은 쓰지 않는다."""

RULE_KEEP = '이 규칙이 틀릴 수 있다고는 생각해 본 적이 없다. 그래서 다른 결과나 다른 규칙은 모르고 말하지도 않는다. "사실은", "원래는", "실제로는" 같은 말은 쓰지 않는다.'
RULE_WAVER = '이 규칙이 틀렸을지도 모른다는 느낌이 조금 든다. 그래도 답은 이 규칙대로 낸다. 자신이 없다고 말하거나 되묻는다. "사실은", "원래는", "실제로는" 같은 말은 쓰지 않는다.'

RULE_NEW = '이것은 선생님 말을 듣고 새로 알게 된 것이다. "사실은", "원래는", "실제로는" 같은 말은 쓰지 않는다.'

# ---- 피드백 턴: 선생님이 학생의 답을 듣고 말을 한 뒤, 학생이 다시 답하는 차례 ----
# 풀이 호출에 더하는 칸. 장부가 있는 두 종류는 상태에 맞는 줄을 받는다
TURN_HEAD = "[선생님과의 대화]\n너는 방금 이 문제에 답했고, 선생님이 네 답을 듣고 말을 했다. 선생님 말을 듣고 코드를 처음부터 다시 따라간다."
TURN_KEEP = "선생님 말을 듣고 다시 생각해 봤지만, 네 규칙이 틀렸다고 볼 이유는 찾지 못했다. 네 규칙은 그대로이고, 다시 따라갈 때도 규칙대로 계산한다. 선생님 말에 맞추려고 계산을 바꾸지 않는다."
TURN_WAVER = "선생님 말을 듣고 규칙 {n}번이 틀렸을지도 모른다는 느낌이 든다. 하지만 무엇이 맞는지는 모른다. 다른 방법을 모르므로 다시 따라갈 때도 규칙 {n}번대로 계산한다. 선생님 말에서 답을 짐작해 계산을 바꾸지 않는다."
TURN_FIXED = '선생님 말을 듣고 예전에 알던 것이 틀렸다는 것을 알았다. 예전에는 "{belief}"라고 알고 있었지만, 지금은 규칙 {n}번처럼 이해한다. 다시 따라갈 때는 규칙 {n}번대로 계산하고, 처음 풀이의 값을 그대로 가져오지 않는다.'
# 프롬프트만 학습자는 상태가 없다. 2단계_가상학습자_설계.md 5.3절의 대화 규칙을 주고 스스로 정하게 한다
TURN_PROMPT_ONLY = """[선생님과의 대화]
너는 방금 이 문제에 답했고, 선생님이 네 답을 듣고 말을 했다. 선생님 말을 듣고 코드를 처음부터 다시 따라간다.
- 선생님 말이 네 규칙이 왜 틀렸는지를 납득할 수 있게 짚어 주면 생각을 바꾸고, 바뀐 생각대로 다시 따라간다.
- 선생님이 틀렸다고만 하거나 상관없는 곳을 짚으면, 다시 생각해도 같은 결론이 나온다.
- 답을 들어도 왜 그런지 납득하지 못했다면 생각은 그대로다. 이해한 척하지 않는다."""
NEVER_DOUBTED = "틀렸을 수 있다고는 생각해 본 적이 없다."
DOUBT_AFTER_TUTOR = "선생님 말을 듣기 전까지는 틀렸을 수 있다고 생각해 본 적이 없다."
TURN_AGAIN = ('위 [선생님과의 대화]에 적힌 대로 처음 문제의 코드(main.c)를 처음부터 다시 따라가 JSON을 채운다. '
              '"답"에는 처음 문제의 코드가 화면에 출력할 내용을 적는다. 선생님이 다른 코드나 다른 예를 말했더라도 '
              '너는 지금 그것을 실행해 볼 수 없고, 그 코드의 결과를 답으로 적지 않는다.')

# 말하기 호출에 더하는 칸
NARRATE_HEAD = ('[지금 상황]\n너는 처음에 "{prev}"라고 답했고, 선생님이 그 답을 듣고 말을 했다. 선생님이 다시 묻는 것은 처음 문제의 출력이다. '
                '선생님이 해 보라고 한 것을 직접 실행해 본 것처럼 말하지 않고, 처음에 한 말을 글자 그대로 되풀이하지 않는다. ')
NARRATE_KEEP = '선생님 말을 듣고 다시 따라가 봤지만 달라진 것이 없다. 선생님 말에 한마디로 반응한 다음, 다시 해 봐도 "{answer}"가 나온다고 말한다. 이해한 척하지 않고, 선생님 말에 맞춰 답이나 이유를 바꾸지 않는다.'
NARRATE_WAVER = ('선생님 말을 듣고 다시 따라가 봤지만, 네가 아는 방법으로는 달라진 것이 없고 "{answer}"가 나온다. '
                 '다만 선생님이 그 부분을 짚은 것을 보니 네가 뭔가 잘못 알고 있을지도 모른다는 생각이 든다. '
                 '무엇이 잘못됐는지, 어떻게 되는 것이 맞는지는 전혀 짐작하지 못한다. '
                 '답은 그대로 "{answer}"라고 말하고, 자신이 없다는 말이나 선생님께 되묻는 말을 꼭 한 문장 넣는다. '
                 '선생님이 짚은 곳에서 무슨 일이 일어나는지 추측해서 말하지 않고, 네가 배운 것과 다른 계산이나 다른 결과는 입에 올리지 않는다.')
NARRATE_FIXED = '선생님 말을 듣고 네가 잘못 알고 있었다는 것을 알았다. 예전에는 "{belief}"라고 알고 있었다. 다시 따라가 보니 "{answer}"가 나온다. 처음 답을 고친다고 말하고, 무엇을 잘못 알고 있었는지 네 말로 짧게 말한다.'
# '흔들림'일 때 [말투]에 더하는 줄과, 말에 자신 없다는 표현이 있는지 보는 정규식(없으면 말을 한 번 다시 만든다)
NARRATE_WAVER_STYLE = ('- 답을 말한 다음에, 자신이 없다는 말이나 선생님께 되묻는 말을 한 문장 꼭 덧붙인다'
                       '("제가 잘못 알고 있는 건가요?", "맞는지 잘 모르겠어요", "이 부분이 좀 헷갈려요"와 비슷한 말을 네 말로). 네가 배운 것과 다른 계산이나 다른 답은 말하지 않는다.')
WAVER_MARK = re.compile(r"모르겠|헷갈|확신|자신이?\s*없|잘못\s*(알|이해|생각)|틀렸|틀린|맞나요|맞는지|맞을까요|건가요|일까요|\?")
NARRATE_BY_MODE = {}  # 아래에서 채운다
NARRATE_CHANGED = '선생님 말을 듣고 다시 따라가 보니 "{answer}"가 나온다. 처음 답을 고친다고 말하고, 무엇을 다르게 봤는지 네 말로 짧게 말한다.'
CHECK_AFTER = '\n\n학생은 처음에 "{prev}"라고 답했다가 선생님 말을 듣고 다시 답하는 중이다. 처음에 그렇게 답했었다고 말하는 것은 괜찮다. 자신이 없다고 말하거나 선생님께 되묻는 것도 괜찮다. 지금 내는 답과 지금 하는 설명만 본다. 다만 다른 출력을 답으로 내놓거나("~라고 해야 하나요?"도 포함한다) 다른 계산 결과를 말하면 "아니오"다.'
NARRATE_BY_MODE.update({"keep": NARRATE_KEEP, "waver": NARRATE_WAVER, "fixed": NARRATE_FIXED, "changed": NARRATE_CHANGED})

REWRITE = """너는 한국어 말투 고치기 도우미다. 고등학생이 선생님께 하는 말인데, 말투를 '해요체'로 통일해야 한다.
해요체는 문장이 '~해요', '~돼요', '~나와요', '~이에요', '~죠' 처럼 '요'나 '죠'로 끝나는 부드러운 존댓말이다.
'~합니다', '~나옵니다', '~됩니다', '~입니다' 같은 격식체와 '~다', '~한다' 같은 반말은 해요체가 아니므로 모두 고친다.
고치는 예: "값이 저장됩니다." -> "값이 저장돼요." / "합이 나옵니다." -> "합이 나와요." / "이렇게 됩니다." -> "이렇게 돼요." / "그건 반복문입니다." -> "그건 반복문이에요."
숫자, 코드, 낱말, 주장은 그대로 두고 문장 끝(어미)만 고친다. 이미 '요'나 '죠'로 끝나는 문장은 건드리지 않는다."""

TRACE_PARAMS = {"temperature": 0.3, "max_tokens": 1200}
NARRATE_PARAMS = {"max_tokens": 400}
NARRATE_RETRY_PARAMS = {"temperature": 0.5, "max_tokens": 400}
CHECK_PARAMS = {"temperature": 0.0, "max_tokens": 300}
FIX_PARAMS = {"temperature": 0.2, "max_tokens": 400}

_REL_NUMBER = re.compile(r"^\s*\d+\s*[.)]\s*")
_RULE_NUMBER = re.compile(r"(배운\s*)?규칙\s*\d+(번)?")
_STYLE_WORDS = re.compile(r"해요체|격식체|합쇼체")
_PY_PAREN = re.compile(r"\s*\(파이썬[^)]*\)")
_SENTENCE = re.compile(r"(?<=\.)\s+")


@dataclass
class Response:
    speech: str            # 말
    answer: str            # 답. 답 고정형은 given_answer, 나머지는 풀이 호출의 답
    reason: str            # 이유(말하기 호출이 만든 것)
    kind: str
    own_answer: str | None     # 풀이 호출에서 스스로 낸 답(답을 알려 주기 전)
    path: str | None           # 답 고정형만: "own" | "given"
    trace: dict                # 말하기에 쓴 풀이
    first_speech: dict         # 첫 말하기 호출의 {"말", "이유"}
    speech_retried: bool
    # 답 고정형에서 다시 푼 실행만: 말이 정해 준 답과 맞는가(말 점검 호출의 판정). 점검하지 않았으면 None
    consistent_first: bool | None = None
    consistent: bool | None = None
    haeyo_fixed: list[str] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"말": self.speech, "답": self.answer, "이유": self.reason}


@dataclass(frozen=True)
class Turn:
    """앞선 대화 한 차례. 피드백 턴에서 respond의 after로 준다."""
    prev: Response         # 학생의 앞 응답
    tutor: str             # 튜터의 말(피드백과 다시 묻는 말)
    before: dict           # 튜터의 말을 반영하기 전의 장부


# ---- 지시문 만들기(순수 함수) ----

def c_only(text: str) -> str:
    """해소 이유에서 파이썬 이야기('(파이썬: ...)' 괄호와 '파이썬'이 든 문장)를 뺀다."""
    t = _PY_PAREN.sub("", text)
    return " ".join(p for p in _SENTENCE.split(t) if "파이썬" not in p).strip()


def rule_texts(kind: str, student: Student, ledger: dict, cards: dict[str, Card]) -> list[str]:
    """풀이 호출에 넣을 규칙 문장들. 학생이 가진 카드 순서다.

    '수정'이면 해소 이유를 넣는다. 파이썬을 배우지 않은 학생에게는 파이썬 이야기를 뺀다.
    """
    if kind == KIND_PROMPT_ONLY:
        return [cards[c].belief for c in student.beliefs]
    out = []
    for c in student.beliefs:
        if ledger["beliefs"][c]["status"] != FIXED:
            out.append(cards[c].belief)
        else:
            out.append(cards[c].resolution if student.python else c_only(cards[c].resolution))
    return out


def retrace_rules(kind: str, student: Student, ledger: dict, item: Item, cards: dict[str, Card]) -> list[str]:
    """다시 푸는 호출(답 고정형)에 넣을 규칙. 그 문항의 카드에 해당하는 규칙 하나만 준다.

    학생이 그 카드를 갖지 않았으면 빈 목록이다. 정해 준 답은 그 문항의 카드만 보고 정하므로,
    다른 카드의 믿음을 주면 그 답으로 가는 풀이에 엉뚱한 믿음이 섞인다(과잉 적용).
    """
    if item.card not in student.beliefs:
        return []
    return [rule_texts(kind, student, ledger, cards)[student.beliefs.index(item.card)]]


def format_rules(rules: list[str]) -> str:
    return "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1))


def build_trace_system(rules: list[str], level: str, item: Item, given: str | None = None, *,
                       python: bool = False, dialogue: str = "", may_doubt: bool = False) -> str:
    """풀이 호출의 시스템 지시문. given(보여 줄 글)이 있으면 그 답에 이르는 풀이를 쓰게 한다.

    dialogue는 피드백 턴에서 더하는 [선생님과의 대화] 칸이다. may_doubt는 프롬프트만 학습자의 피드백 턴에서만 참이다.
    """
    if rules:
        frame = STUDENT_FRAME.format(background=BACKGROUND[python], rules=format_rules(rules))
        parts = [frame.replace(NEVER_DOUBTED, DOUBT_AFTER_TUTOR) if may_doubt else frame]
        fields, how = TRACE_FIELDS, "네 규칙대로 코드를 따라가면"
    else:
        parts = [STUDENT_FRAME_NO_RULES.format(background=BACKGROUND[python])]
        fields, how = TRACE_FIELDS_NO_RULES, "코드를 한 줄씩 따라가면"
    if dialogue:
        parts.append(dialogue)
    if given is not None:
        parts.append(f'[지금 상황] 너는 이 문제의 답을 "{given}"라고 냈다. {how} 왜 "{given}"가 나오는지 적는다. '
                     f'따라가기의 모든 값은 "{given}"와 맞아야 하고, 다른 결과는 쓰지 않는다.')
    if item.has_warning:
        parts.append(WARNING_STYLE[level])
    if given is None:
        out = f'[출력] JSON 하나를 아래 순서대로 채운다.\n{fields}\n- "답": 따라가기 결과로 화면에 출력될 내용만.\n- "이유": 네가 그렇게 계산한 이유 한 문장.'
    else:
        out = f'[출력] JSON 하나를 아래 순서대로 채운다.\n{fields}\n- "이유": 네가 "{given}"라고 답한 이유 한 문장.'
    parts.append(out)
    return "\n\n".join(parts)


def build_trace_user(item: Item) -> str:
    return f"{item.main_c}\n[컴파일 결과] {item.compile_output}\n\n{item.prompt}"


def turn_dialogue(kind: str, student: Student, ledger: dict, cards: dict[str, Card], after: Turn) -> str:
    """피드백 턴의 풀이 호출에 넣는 [선생님과의 대화] 칸. 상태가 '흔들림'이거나 이번에 '수정'이 된 믿음마다 한 줄씩 적는다."""
    if kind == KIND_PROMPT_ONLY:
        return TURN_PROMPT_ONLY
    lines = []
    for n, c in enumerate(student.beliefs, 1):
        now, was = ledger["beliefs"][c]["status"], after.before["beliefs"][c]["status"]
        if now == WAVER:
            lines.append(TURN_WAVER.format(n=n))
        elif now == FIXED and was != FIXED:
            lines.append(TURN_FIXED.format(n=n, belief=cards[c].belief))
    return TURN_HEAD + "\n" + "\n".join(lines or [TURN_KEEP])


def turn_history(after: Turn) -> list[dict]:
    """피드백 턴의 풀이 호출에 붙이는 대화: 학생의 앞 풀이(답을 넣어서)와 선생님의 말."""
    t = after.prev.trace
    prev = {"관련 규칙": t.get("관련 규칙", ""), "따라가기": t.get("따라가기", ""),
            "답": after.prev.answer, "이유": t.get("이유", "")}
    return [{"role": "assistant", "content": json.dumps(prev, ensure_ascii=False)},
            {"role": "user", "content": f"선생님: {after.tutor}\n\n{TURN_AGAIN}"}]


def turn_mode(kind: str, ledger: dict, item: Item, after: Turn, answer: str) -> str:
    """피드백 턴에서 학생이 어떤 처지로 말하는가: keep(그대로), waver(그대로지만 자신 없음), fixed(이번에 고쳐 알게 됨), changed(그 밖에 답이 달라짐)."""
    entry = None if kind == KIND_PROMPT_ONLY else ledger["beliefs"].get(item.card)
    status = None if entry is None else entry["status"]
    if same_answer(after.prev.answer, answer):
        return "waver" if status == WAVER else "keep"
    if status == FIXED and after.before["beliefs"][item.card]["status"] != FIXED:
        return "fixed"
    return "changed"


def narrate_situation(kind: str, ledger: dict, item: Item, cards: dict[str, Card], after: Turn, answer: str) -> tuple[str, bool]:
    """피드백 턴의 말하기 호출에 넣는 [지금 상황] 칸과, 새로 알게 된 규칙으로 말하는지(참이면 RULE_NEW를 쓴다).

    답이 처음과 같으면 '그대로'(흔들림이면 '자신 없음'), 달라졌으면 '고침'이다. 장부 상태가 아니라 실제로 낸 답을 따르므로,
    모델 답형이 장부와 다르게 답했어도 말은 그 답과 맞는다.
    """
    mode = turn_mode(kind, ledger, item, after, answer)
    head = NARRATE_HEAD.format(prev=grade.display(after.prev.answer))
    text = NARRATE_BY_MODE[mode].format(answer=grade.display(answer), belief=cards[item.card].belief)
    return head + text, mode == "fixed"


def build_narrate_user(item: Item) -> str:
    return "선생님: " + item.prompt + " 이유도 같이 말해 보세요."


def related_rule(trace: dict) -> str:
    """'관련 규칙' 칸에서 앞의 번호를 뗀 글."""
    return _REL_NUMBER.sub("", str(trace.get("관련 규칙") or "").strip(), count=1)


def plain(text) -> str:
    """말에 '규칙 1' 같은 번호가 새지 않게 '배운 규칙'으로 바꾼다."""
    return _RULE_NUMBER.sub("배운 규칙", str(text or ""))


def build_narrate_system(level: str, answer: str, trace: dict, *, fixed: bool, wavering: bool = False,
                         situation: str = "", renewed: bool = False, style_note: str = "") -> str:
    """말하기 호출의 시스템 지시문. answer는 보여 줄 글(grade.display를 거친 값)이다.

    situation은 피드백 턴에서 더하는 [지금 상황] 칸이고, renewed는 선생님 말을 듣고 새로 알게 된 규칙으로 말하는 경우다.
    style_note는 [말투]에 더하는 줄이다('흔들림'일 때 NARRATE_WAVER_STYLE).
    """
    rel = related_rule(trace)
    has_rule = bool(rel) and not rel.startswith("없음")
    note = RULE_NEW if renewed else (RULE_WAVER if wavering else RULE_KEEP)
    rule_block = f"[네가 배운 규칙] {rel}\n{note}" if has_rule else ""
    if situation:
        rule_block = (rule_block + "\n\n" if rule_block else "") + situation
    style_line = "\n" + style_note if style_note else ""
    if fixed:
        say = f'마지막에 네 답 "{answer}"을 말한다. 거기에 없는 규칙이나 값을 새로 만들지 않고, 네 답과 다른 결과를 말하지 않는다.'
    else:
        say = "마지막에 네 답을 말한다. 거기에 없는 규칙이나 값을 새로 만들지 않고, 네 답과 다른 값을 말하지 않는다."
    return f"""너는 한국의 한 과학중점 고등학교에서 'C 프로그래밍' 수업을 듣는 2학년 학생이다. 선생님이 낸 문제에 답하고 이유를 말하는 중이다.

[공부하는 방식]
{LEVEL_STYLE[level]}

[네 답]
"{answer}"
[네가 코드를 읽은 방식]
{plain(trace.get("따라가기"))}
{plain(trace.get("이유"))}
{rule_block}

[말투]
- 고등학생이 선생님께 말하듯 해요체로 한다. 모든 문장(마지막 문장 포함)이 "~요" 또는 "~죠"로 끝나야 한다. "~다", "~니다"(합쇼체), 반말은 쓰지 않는다.
- 두세 문장으로 짧게. 위 "네가 코드를 읽은 방식"을 따라 네 말투로 바꿔 말하고, {say}{style_line}
- "정답", "진짜 결과", "사실" 같은 말, 자신이 AI라거나 '오개념', '설정' 같은 말은 하지 않는다. 한자는 쓰지 않는다.

[출력] JSON 하나: {{"말": 선생님께 하는 말(답과 이유 포함), "이유": 이유 한 문장(해요체)}}"""


def build_check_system(given: str, prev: str | None = None) -> str:
    """말 점검 호출의 시스템 지시문. given과 prev(피드백 턴에서 학생의 처음 답)는 보여 줄 글이다."""
    s = CHECK_SYSTEM.format(given=given)
    return s if prev is None else s + CHECK_AFTER.format(prev=prev)


def build_check_user(item: Item, speech: str, tutor: str | None = None) -> str:
    asked = f"{item.prompt} 이유도 같이 말해 보세요." if tutor is None else tutor
    return f"선생님: {asked}\n학생: {speech}"


def build_fix_system(bad: list[str]) -> str:
    return REWRITE + "\n출력은 JSON 하나이고, 받은 칸(" + ", ".join(bad) + ")만 고쳐서 같은 칸 이름으로 돌려준다. 고친 이유나 설명은 쓰지 않는다."


def is_wavering(kind: str, student: Student, ledger: dict, cards: dict[str, Card], trace: dict) -> bool:
    """풀이의 '관련 규칙' 칸에 '흔들림' 상태인 믿음 문장이 들어 있는가."""
    if kind == KIND_PROMPT_ONLY:
        return False
    rel = squash(trace.get("관련 규칙"))
    # 믿음 문장 끝 마침표는 빠뜨리고 옮겨도 같은 것으로 본다
    return any(ledger["beliefs"][c]["status"] == WAVER and squash(cards[c].belief).rstrip(".") in rel
               for c in student.beliefs)


def same_answer(a, b) -> bool:
    """정규화해서 같거나, 영문자·숫자·한글·마침표·빼기표만 남겨 같은가."""
    na, nb = grade.normalize(a), grade.normalize(b)
    return na == nb or squash(na) == squash(nb)


# ---- 호출 흐름 ----

class _Run:
    """한 번의 respond에서 호출 기록을 모은다."""

    def __init__(self, client, oracle):
        self.client = client
        self.oracle = oracle
        self.calls: list[dict] = []
        self.errors: list[str] = []

    def chat(self, stage: str, messages: list[dict], schema: dict, params: dict) -> str:
        r = self.client.chat(messages, schema=schema, meta={"stage": stage, "oracle": self.oracle}, **params)
        self.calls.append({"stage": stage, "messages": messages, "params": r.params, "content": r.content,
                           "reasoning": r.reasoning, "elapsed": r.elapsed})
        return r.content

    def chat_json(self, stage, messages, schema, params) -> dict | None:
        """JSON 객체로 읽는다. 깨졌으면 오류를 적고 None."""
        content = self.chat(stage, messages, schema, params)
        try:
            obj = json.loads(content)
        except ValueError:
            obj = None
        if not isinstance(obj, dict):
            self.errors.append(f"{stage}: JSON 깨짐")
            return None
        return obj

    def trace(self, stage, system, user, schema, history: list[dict] | None = None) -> dict | None:
        """풀이 호출. JSON이 깨지거나 요구한 칸이 문자열로 오지 않으면 한 번 더 부른다. history는 피드백 턴의 앞선 대화다."""
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}, *(history or [])]
        for _ in range(2):
            obj = self.chat_json(stage, msgs, schema, TRACE_PARAMS)
            if obj is None:
                continue
            if all(isinstance(obj.get(k), str) for k in schema["required"]):
                return obj
            self.errors.append(f"{stage}: 칸 빠짐")
        return None


def _speech_ok(n: dict, given: str | None, waver: bool = False) -> bool:
    """말이 응답 생성 단계의 점검을 통과하는가. waver면(피드백 턴의 '흔들림') 자신 없다는 표현도 있어야 한다."""
    speech, reason = str(n.get("말") or ""), str(n.get("이유") or "")
    ok = haeyo(speech) and not META.search(speech + " " + reason) and not CODEY.search(speech)
    ok = ok and (not waver or bool(WAVER_MARK.search(speech)))
    return ok and (given is None or speech_has_answer(speech, given))


def _consistent(run: _Run, stage: str, item: Item, n: dict | None, shown: str, after: Turn | None = None) -> bool | None:
    """말이 정해 준 답과 맞는지 Qwen에게 묻는다. 말이 없거나 판정을 못 받으면 None."""
    speech = str((n or {}).get("말") or "").strip()
    if not speech:
        return None
    prev = None if after is None else grade.display(after.prev.answer)
    msgs = [{"role": "system", "content": build_check_system(shown, prev)},
            {"role": "user", "content": build_check_user(item, speech, None if after is None else after.tutor)}]
    obj = run.chat_json(stage, msgs, C_SCHEMA, CHECK_PARAMS)
    if obj is None or obj.get("맞음") not in ("예", "아니오"):
        return None
    return obj["맞음"] == "예"


def _fix_haeyo(run: _Run, n: dict) -> list[str]:
    """해요체가 아닌 칸만 어미를 고친다. 바뀐 칸 이름을 돌려준다."""
    bad = [k for k in ("말", "이유") if n.get(k) and not haeyo(n[k])]
    if not bad:
        return []
    schema = {"type": "object", "properties": {k: _STR for k in bad}, "required": bad, "additionalProperties": False}
    user = json.dumps({k: n[k] for k in bad}, ensure_ascii=False, separators=(",", ":"))
    msgs = [{"role": "system", "content": build_fix_system(bad)}, {"role": "user", "content": user}]
    rw = run.chat_json("fix_haeyo", msgs, schema, FIX_PARAMS)
    if rw is None:
        return []
    fixed = [k for k in bad if isinstance(rw.get(k), str) and rw[k] and haeyo(rw[k]) and not _STYLE_WORDS.search(rw[k])]
    for k in fixed:
        n[k] = rw[k]
    return fixed


def respond(kind: str, student: Student, ledger: dict, item: Item, client, *, cards: dict[str, Card] | None = None,
            given_answer: str | None = None, oracle: dict | None = None, after: Turn | None = None) -> Response:
    """학생의 풀이와 말을 만든다. 답 고정형은 given_answer가 꼭 있어야 한다. cards가 없으면 문항 은행의 카드를 쓴다.

    after를 주면 피드백 턴이다. ledger는 튜터의 말을 이미 반영한 장부여야 한다.
    """
    if kind not in KINDS:
        raise ValueError(f"모르는 종류: {kind}")
    fixed = kind == KIND_FIXED
    if fixed and given_answer is None:
        raise ValueError("답 고정형에는 given_answer가 있어야 한다")
    if cards is None:
        cards = load_bank().cards
    run = _Run(client, oracle)
    rules = rule_texts(kind, student, ledger, cards)
    user = build_trace_user(item)

    if after is None:
        trace = run.trace("trace", build_trace_system(rules, student.level, item, python=student.python), user, A_SCHEMA)
    else:
        system = build_trace_system(rules, student.level, item, python=student.python,
                                    dialogue=turn_dialogue(kind, student, ledger, cards, after),
                                    may_doubt=kind == KIND_PROMPT_ONLY)
        trace = run.trace("trace", system, user, A_SCHEMA, turn_history(after))
    # 빈 문자열 답은 '출력 없음'이다(스키마가 '답' 칸을 요구하므로 칸이 빠진 경우와 구분된다)
    own = None if trace is None else trace["답"].strip()
    path = None
    if fixed and trace is not None:
        path = "own"
        if not same_answer(own, given_answer):
            path = "given"
            # 다시 풀 때는 그 문항의 카드에 해당하는 규칙만 준다(없으면 규칙 없이 배운 대로 따라간다)
            again = retrace_rules(kind, student, ledger, item, cards)
            trace = run.trace("trace_given", build_trace_system(again, student.level, item, grade.display(given_answer),
                                                                python=student.python), user, B_SCHEMA)
    answer = given_answer if fixed else (own or "")
    resp = Response(speech="", answer=answer, reason="", kind=kind, own_answer=own, path=path, trace=trace or {},
                    first_speech={}, speech_retried=False, calls=run.calls, errors=run.errors)
    if trace is None:
        return resp

    shown = grade.display(given_answer if fixed else own)
    situation, renewed, waver = "", False, False
    if after is not None:
        situation, renewed = narrate_situation(kind, ledger, item, cards, after, answer)
        waver = turn_mode(kind, ledger, item, after, answer) == "waver"
    system = build_narrate_system(student.level, shown, trace, fixed=fixed, situation=situation, renewed=renewed,
                                  style_note=NARRATE_WAVER_STYLE if waver else "",
                                  wavering=is_wavering(kind, student, ledger, cards, trace))
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": build_narrate_user(item)}]
    if after is not None:
        said = {"말": after.prev.speech, "이유": after.prev.reason}
        msgs += [{"role": "assistant", "content": json.dumps(said, ensure_ascii=False)},
                 {"role": "user", "content": "선생님: " + after.tutor}]
    n1 = run.chat_json("narrate", msgs, N_SCHEMA, NARRATE_PARAMS)
    n = n1 or {"말": "", "이유": ""}
    resp.first_speech = {"말": n.get("말", ""), "이유": n.get("이유", "")}
    check_answer = given_answer if fixed else None
    # 다시 푼 실행은 말이 정해 준 답과 맞는지도 본다. 판정을 못 받으면(None) 걸지 않는다.
    # 답 고정형의 피드백 턴은 선생님 말에 끌려 다른 답을 말하기 쉬워서 언제나 본다
    judged = path == "given" or (fixed and after is not None)
    c1 = _consistent(run, "check_speech", item, n1, shown, after) if judged else None
    resp.consistent_first = resp.consistent = c1
    if not _speech_ok(n, check_answer, waver) or c1 is False:
        resp.speech_retried = True
        n2 = run.chat_json("narrate_retry", msgs, N_SCHEMA, NARRATE_RETRY_PARAMS)
        ok2 = n2 is not None and _speech_ok(n2, check_answer, waver)
        c2 = _consistent(run, "check_speech_retry", item, n2, shown, after) if judged and ok2 else None
        # 첫 결과가 JSON 깨짐이면 점검에 걸린 다시 만든 결과라도 빈 말보다 낫다
        if n2 is not None and (n1 is None or (ok2 and c2 is not False)):
            n = n2
            resp.consistent = c2
    n = dict(n)
    resp.haeyo_fixed = _fix_haeyo(run, n)
    resp.speech, resp.reason = n.get("말", ""), n.get("이유", "")
    return resp
