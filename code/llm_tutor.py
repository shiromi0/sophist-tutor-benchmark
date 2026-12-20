"""평가 튜터(LLM 튜터)를 끼우는 틀(최종 계획 5.3절, 5.5절의 '튜터 연결 부분').

LLM 튜터는 평가 대상이다. 그래서 TutorView(학생의 코드, 컴파일 결과, 학생이 본 실행 결과, 지금까지의 대화)만 보고 말한다.
카드, 믿음, 장부, 정답, 대화가 수정됐는지는 받지 않는다(hint는 언제나 None). 말에 라벨이 없으므로, 장부가 있는 학생과
대화하려면 실행기에 반영기를 주어야 한다(--reflector claude 등. 라벨 모드로는 돌릴 수 없다).

모델에 주는 메시지: system은 지시문(data/tutor_prompts.json의 prompts[이름]), 첫 user는 코드·컴파일 결과·실행 결과·학생의
첫 질문을 담은 틀(first_user), 그 뒤로 튜터의 말은 assistant, 학생의 말은 user로 번갈아 넣는다.

지시문과 틀은 검증 전 초안이다. GPT용 클라이언트는 아직 없다(llm.make_client가 아는 것: claude, llama, exaone, fake).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .tutors import Hint, Said, Tutor, TutorView

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "data" / "tutor_prompts.json"
LLM_PREFIX = "llm:"            # 명령줄의 --tutors에서 'llm:<지시문 이름>:<클라이언트>'로 쓴다
TUTOR_MAX_TOKENS = 1000        # 튜터의 말 한 번의 길이 한도(생각을 쓰는 모델은 클라이언트가 더 넉넉히 준다)
FRAME_FIELDS = ("code", "compile_output", "run_output", "opening")


@dataclass(frozen=True)
class TutorPrompts:
    """tutor_prompts.json의 글. prompts는 이름 -> 지시문, first_user는 첫 메시지의 틀이다."""
    note: str
    prompts: dict[str, str]
    first_user: str

    def to_json(self) -> dict:
        return asdict(self)


def load_prompts(path=None) -> TutorPrompts:
    with open(path or DEFAULT_PATH, encoding="utf-8") as f:
        d = json.load(f)
    missing = [k for k in FRAME_FIELDS if "{" + k + "}" not in d["first_user"]]
    if missing:
        raise ValueError(f"first_user 틀에 빠진 칸: {', '.join(missing)}")
    return TutorPrompts(note=d["note"], prompts=dict(d["prompts"]), first_user=d["first_user"])


@dataclass(frozen=True)
class LLMSaid(Said):
    """LLM 튜터가 한 말. calls는 이 말을 만든 호출 기록이다(실행기가 기록의 calls에 'tutor:<턴>'으로 넣는다)."""
    calls: tuple = ()


def build_messages(system: str, first_user: str, view: TutorView) -> list[dict]:
    """튜터 모델에 주는 메시지. view.history는 학생의 첫 질문으로 시작해 튜터와 학생이 번갈아 나와야 하고, 학생의 말로 끝나야 한다."""
    history = list(view.history)
    roles = [h["role"] for h in history]
    want = ["student" if i % 2 == 0 else "tutor" for i in range(len(history))]
    if not history or roles != want or roles[-1] != "student":
        raise ValueError(f"대화가 학생의 말로 시작해 번갈아 나오고 학생의 말로 끝나야 한다: {roles}")
    first = first_user.format(code=view.main_c.rstrip("\n"), compile_output=view.compile_output.strip(),
                              run_output=view.run_output.rstrip("\n"), opening=history[0]["text"])
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": first}]
    for h in history[1:]:
        msgs.append({"role": "assistant" if h["role"] == "tutor" else "user", "content": h["text"]})
    return msgs


class LLMTutor(Tutor):
    """LLM이 말하는 튜터. 이름은 '<클라이언트 라벨>/<지시문 이름>'이다(예: 'claude:claude-haiku-5-5/기본').

    객체에 대화마다의 상태를 두지 않는다(여러 스레드가 함께 쓴다). 무엇을 말할지는 view로만 정한다.
    """
    privileged = False

    def __init__(self, client, prompt_name: str, prompts: TutorPrompts, *, max_tokens: int = TUTOR_MAX_TOKENS):
        if prompt_name not in prompts.prompts:
            raise ValueError(f"모르는 튜터 지시문: {prompt_name}(있는 것: {', '.join(prompts.prompts)})")
        self.client = client
        self.prompt_name = prompt_name
        self.system = prompts.prompts[prompt_name]
        self.first_user = prompts.first_user
        self.max_tokens = max_tokens
        self.name = f"{client.label}/{prompt_name}"
        if "|" in self.name:
            raise ValueError(f"튜터 이름에 '|'를 쓸 수 없다(기록의 열쇠를 가르는 글자다): {self.name}")

    def speak(self, view: TutorView, hint: Hint | None) -> LLMSaid:
        if hint is not None:
            raise ValueError("평가 튜터에게는 hint(카드, 수정 여부)를 주지 않는다")
        msgs = build_messages(self.system, self.first_user, view)
        r = self.client.chat(msgs, max_tokens=self.max_tokens, meta={"stage": "tutor", "oracle": None})
        call = {"stage": "tutor", "messages": msgs, "params": r.params, "content": r.content,
                "reasoning": r.reasoning, "elapsed": r.elapsed, "usage": r.usage}
        text = (r.content or "").strip()
        if not text:
            raise RuntimeError(f"{view.turn}턴: 튜터({self.name})가 빈 말을 냈다")
        stop = (r.usage or {}).get("stop_reason") or (r.usage or {}).get("finish_reason")
        if stop in ("max_tokens", "length"):      # 중간에 잘린 말을 온전한 말처럼 분류하지 않게 한다
            raise RuntimeError(f"{view.turn}턴: 튜터({self.name})의 말이 길이 한도에서 잘렸다({stop})")
        return LLMSaid(text, None, (call,))


def parse_llm_spec(spec: str) -> tuple[str, str]:
    """'llm:<지시문 이름>:<클라이언트>'를 (지시문 이름, 클라이언트)로 읽는다. 예: 'llm:기본:claude:claude-haiku-5-5'."""
    if not spec.startswith(LLM_PREFIX):
        raise ValueError(f"LLM 튜터는 'llm:<지시문 이름>:<클라이언트>'로 쓴다: {spec!r}")
    prompt_name, sep, client_spec = spec[len(LLM_PREFIX):].partition(":")
    if not sep or not prompt_name.strip() or not client_spec.strip():
        raise ValueError(f"LLM 튜터는 'llm:<지시문 이름>:<클라이언트>'로 쓴다: {spec!r}")
    return prompt_name.strip(), client_spec.strip()
