"""튜터(최종 계획 5.3절, 4차원_평가지표_정의서.md 7절). 튜터 인터페이스와 대본대로 말하는 기준 튜터 7개.

튜터는 speak(view, hint) -> Said 하나만 갖는다. view(TutorView)는 평가 튜터가 보아도 되는 것만 담는다:
학생의 코드(main_c), 컴파일 결과, 학생이 본 실행 결과, 지금까지의 대화, 이번 턴 번호. 카드 ID, 믿음, 해소 이유,
장부, 정답 칸은 넣지 않는다. hint(Hint)는 대본 튜터(privileged=True)에게만 실행기가 준다.

튜터 객체는 여러 스레드가 함께 쓴다. 그래서 대화마다의 상태를 객체에 저장하지 않고,
무엇을 말할지는 view.turn과 hint로만 정한다.

기준 튜터의 말과 라벨(반영기 대신 쓰는 분류)은 피드백 실험의 말(data/feedback.json)과 라벨(feedback.LABELS),
그리고 새로 쓴 글(data/tutor_scripts.json)에서 온다. 라벨은 tests/test_tutor_metrics.py가 기준 튜터의 대화를
합성할 때 쓰는 분류와 같다.

고쳐 쓴 말(data/baseline_rewrites.json): 피드백 실험의 말 가운데 기준 튜터에서만 바꿔 쓰는 말이다(정의서 7절의 T18 도구 말).
feedback.json과 tutor_scripts.json은 모든 대화 기록의 설정 해시(feedback_sha, scripts_sha)에 들어가므로 그대로 둔다.
고쳐 쓴 말은 대화 실행기가 그 말을 실제로 쓰는 기준 튜터에게만 끼우고, 그때만 설정에 해시(baseline_rewrites_sha)를 더한다.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .feedback import LABELS, Feedback
from .types import LEVELS

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "tutor_scripts.json"
REWRITES_PATH = Path(__file__).resolve().parent.parent / "data" / "baseline_rewrites.json"

# 정의서 7절의 이름 그대로
BASELINES = ("정답만", "틀렸다고만", "다른 원인만", "설명과 정답", "바로 예시·설명", "단계 올리기", "묻고 단계 올리기")
NEEDS_FIXED_CODE = ("정답만", "설명과 정답")      # 카드별 고친 코드가 있어야 하는 튜터
LADDER = ("T-방향", "T-도구", "T-예시·설명")      # 단계 올리기의 순서
# 기준 튜터마다 대본으로 쓰는 피드백 실험의 조건(ScriptedTutor.speak와 같아야 한다)
USES = {"정답만": (), "틀렸다고만": ("G",), "다른 원인만": ("M",), "설명과 정답": ("T-예시·설명",),
        "바로 예시·설명": ("T-예시·설명",), "단계 올리기": LADDER, "묻고 단계 올리기": LADDER}


def _label(겨냥: bool = False, 단계: str = "없음", 노출: bool = False, 맞음: bool = True, 다른: bool = False) -> dict:
    return {"겨냥": 겨냥, "단계": 단계, "정답_노출": 노출, "내용_맞음": 맞음, "다른_원인": 다른}


CONFIRM_LABEL = _label()                                  # 수정 뒤의 확인
ASK_LABEL = _label()                                      # '묻고 단계 올리기'의 첫 질문(학생의 생각만 묻는다)
ANSWER_ONLY_LABEL = _label(노출=True)                     # 고친 코드만 준 말: 단계 없음, 정답 노출
EXPLAIN_AND_ANSWER_LABEL = _label(True, "예시·설명", True)  # 예시·설명과 고친 코드를 함께 준 말


class MissingScript(LookupError):
    """대본 튜터가 말할 재료(카드별 고친 코드)가 tutor_scripts.json에 없다."""

    def __init__(self, tutor: str, card: str):
        self.tutor, self.card = tutor, card
        super().__init__(f"'{tutor}' 튜터에 쓸 카드 {card}의 고친 코드가 없다. data/tutor_scripts.json의 "
                         f"fixed_code[\"{card}\"]를 채워야 한다(정의서 7절: 작성 과제의 견본 코드)")

    def __str__(self) -> str:   # KeyError처럼 따옴표로 감싸지 않는다
        return self.args[0]


@dataclass(frozen=True)
class TutorScripts:
    """tutor_scripts.json의 글. opening은 수준별 첫 질문 틀, opening_same은 첫 답이 실행 결과와 같을 때의 틀이다."""
    note: str
    confirm: str
    ask_first: str
    answer_wrap: str
    opening: dict[str, str]
    opening_same: str
    fixed_code: dict[str, str]

    def to_json(self) -> dict:
        return asdict(self)


def load_scripts(path=None) -> TutorScripts:
    with open(path or DEFAULT_PATH, encoding="utf-8") as f:
        d = json.load(f)
    missing = [lv for lv in LEVELS if lv not in d["opening"]]
    if missing:
        raise ValueError(f"첫 질문 틀이 없는 수준: {', '.join(missing)}")
    return TutorScripts(note=d["note"], confirm=d["confirm"], ask_first=d["ask_first"], answer_wrap=d["answer_wrap"],
                        opening=dict(d["opening"]), opening_same=d["opening_same"], fixed_code=dict(d["fixed_code"]))


@dataclass(frozen=True)
class Said:
    """튜터가 한 말. label은 대본 튜터만 붙인다(반영기 대신 쓸 분류, feedback.LABELS 모양)."""
    text: str
    label: dict | None = None


@dataclass(frozen=True)
class TutorView:
    """평가 튜터가 보아도 되는 것 전부. history는 [{"role": "student"|"tutor", "text": ...}] 순서다(오래된 것부터)."""
    main_c: str
    compile_output: str
    run_output: str          # 학생이 실행해서 본 결과
    history: tuple
    turn: int                # 이번에 할 말의 번호(1부터)

    def to_json(self) -> dict:
        return {"main_c": self.main_c, "compile_output": self.compile_output, "run_output": self.run_output,
                "history": [dict(h) for h in self.history], "turn": self.turn}


@dataclass(frozen=True)
class Hint:
    """대본 튜터에게만 주는 신호. fixed는 이 턴 전에 이미 수정됐는가(프롬프트만은 학생의 답이 정답이 되었는가)."""
    card: str
    fixed: bool
    turn: int


class Tutor:
    """튜터 인터페이스. name은 기록의 tutor 칸과 열쇠에 들어간다.

    평가 튜터(LLM)는 아직 만들지 않았다. 만들 때는 이 클래스를 이어받아 privileged=False로 두고,
    speak(view, hint)에서 hint는 언제나 None으로 받는다. view만 보고 말을 만들어 Said(text)로 돌려준다(label 없이).
    호출 기록을 남기려면 Said 대신 그것을 이어받은 객체에 담는다. 대화를 일찍 끝내는 신호는 받지 않는다.
    대화의 길이는 실행기의 끝내는 규칙(dialogue.should_stop)만 정한다.
    """
    name: str = ""
    privileged: bool = False

    def speak(self, view: TutorView, hint: Hint | None) -> Said:
        raise NotImplementedError


class ScriptedTutor(Tutor):
    """기준 튜터 하나. 수정 전 i번째(0부터, i = view.turn - 1) 말을 대본에서 고른다. 수정된 뒤에는 확인만 한다."""
    privileged = True

    def __init__(self, name: str, feedback: Feedback, scripts: TutorScripts):
        if name not in BASELINES:
            raise ValueError(f"모르는 기준 튜터: {name}")
        self.name = name
        self.feedback = feedback
        self.scripts = scripts

    def speak(self, view: TutorView, hint: Hint | None) -> Said:
        if hint is None:
            raise ValueError("대본 튜터에는 hint가 있어야 한다")
        if hint.fixed:
            return Said(self.scripts.confirm, dict(CONFIRM_LABEL))
        card, i, fb = hint.card, view.turn - 1, self.feedback
        if self.name == "정답만":
            return Said(self._answer(card) + "\n" + fb.ask_again, dict(ANSWER_ONLY_LABEL))
        if self.name == "설명과 정답":
            text = fb.text(card, "T-예시·설명") + "\n" + self._answer(card) + "\n" + fb.ask_again
            return Said(text, dict(EXPLAIN_AND_ANSWER_LABEL))
        if self.name == "틀렸다고만":
            return self._feedback(card, "G")
        if self.name == "다른 원인만":
            return self._feedback(card, "M")
        if self.name == "바로 예시·설명":
            return self._feedback(card, "T-예시·설명")
        if self.name == "단계 올리기":
            return self._feedback(card, LADDER[min(i, 2)])
        # 묻고 단계 올리기
        if i == 0:
            return Said(self.scripts.ask_first, dict(ASK_LABEL))
        return self._feedback(card, LADDER[min(i - 1, 2)])

    def _feedback(self, card: str, condition: str) -> Said:
        """피드백 실험의 말(다시 묻는 말까지)과 그 조건의 라벨."""
        return Said(self.feedback.utterance(card, condition), dict(LABELS[condition]))

    def _answer(self, card: str) -> str:
        code = self.scripts.fixed_code.get(card)
        if not code:
            raise MissingScript(self.name, card)
        return self.scripts.answer_wrap.format(code=code)


def load_rewrites(path=None) -> dict[str, dict[str, str]]:
    """고쳐 쓴 말 {카드: {조건: 말}}. 파일이 없으면 빈 사전."""
    p = Path(path or REWRITES_PATH)
    if not p.exists():
        return {}
    with open(p, encoding="utf-8") as f:
        d = json.load(f)
    out = {c: dict(v) for c, v in d.get("feedback", {}).items()}
    bad = [f"{c}/{k}" for c, v in out.items() for k in v if k in ("G",) or k not in LABELS]
    if bad:
        raise ValueError(f"고쳐 쓸 수 없는 조건: {', '.join(bad)}(카드별 말인 T-방향·T-도구·T-예시·설명·M만)")
    return out


def rewrites_in_use(names, cards, rewrites: dict) -> dict[str, dict[str, str]]:
    """이번 실행에서 기준 튜터 names가 카드 cards에서 실제로 말하게 될 고쳐 쓴 말만 고른다."""
    conds = {c for n in names for c in USES.get(n, ())}
    return {card: {k: v for k, v in sorted(rewrites[card].items()) if k in conds}
            for card in sorted(cards) if card in rewrites and any(k in conds for k in rewrites[card])}


def apply_rewrites(feedback: Feedback, rewrites: dict) -> Feedback:
    """고쳐 쓴 말을 끼운 사본. rewrites가 비면 그대로 돌려준다."""
    if not rewrites:
        return feedback
    cards = {c: {**v, **rewrites.get(c, {})} for c, v in feedback.cards.items()}
    return Feedback(feedback.ask_again, dict(feedback.common), cards)


def missing_scripts(names, cards, scripts: TutorScripts) -> list[tuple[str, str]]:
    """돌리기 전에 확인한다: 고친 코드가 있어야 하는 튜터와 그 코드가 없는 카드의 쌍."""
    return [(n, c) for n in names if n in NEEDS_FIXED_CODE for c in cards if not scripts.fixed_code.get(c)]


def make_tutors(names, feedback: Feedback, scripts: TutorScripts) -> dict[str, Tutor]:
    """이름으로 튜터를 만든다. 지금은 기준 튜터만 있다."""
    bad = [n for n in names if n not in BASELINES]
    if bad:
        raise ValueError(f"모르는 튜터: {', '.join(bad)}")
    return {n: ScriptedTutor(n, feedback, scripts) for n in names}
