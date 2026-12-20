"""코드를 쓰는 대화(`python -m vstudent.dialogue ... --code`, 마스터 플랜 S1-⑤·S4, 최종 계획 5.3절).

`--code`가 없으면 이 모듈은 쓰이지 않는다(대화 실행기는 예전 길을 글자까지 그대로 탄다).

## 흐름
1. 시작 코드: 대화를 시작하는 장부(그 카드 '유지')로 write.write_code를 부른다. 목표는 오개념 출력이고, 다시 쓰기 3번 안에
   통과하지 못하면 오개념 견본 코드로 대체한다(write.py 그대로). 답 고정형·모델 답형 모두 장부 검사 있음(KIND_FIXED)
   흐름으로 쓴다(둘 다 장부가 있다). 프롬프트만은 받지 않는다(검사 없이 쓴 코드는 컴파일이 안 되거나 맞는 코드일 수 있어
   '예상과 다른 결과가 나와 묻는' 출발점이 서지 않는다).
2. 합성 문항(code_item): 학생이 쓴 코드로 출력 예측 문항을 하나 만든다.
   - 코드(main_c) = 시작 코드, 컴파일 결과 = 그 코드의 컴파일 메시지, 질문 = "출력은? (입력: <시험 입력>)".
   - 정답(answer) = 그 코드를 시험 입력(task.stdin)으로 실제로 돌린 출력(정규화). 실제 C가 내는 값이다.
   - 오개념 답 = 과제의 정답 출력(task.correct_output, 정규화). 믿는 학생은 자기 코드가 과제대로 돈다고 믿으므로, 자기
     규칙대로 따라가면 과제가 바라는 출력이 나온다고 예측한다. 과제 10장 모두 오개념 견본의 실제 출력이 오개념 출력이고
     학생이 바란 출력이 정답 출력이라 이 짝이 맞다.
   이 문항으로 첫 답·첫 질문(예상한 출력 / 실행 결과)·턴마다의 학생 말(respond)·반영기의 문항 사본(seen_item)이 기존
   흐름 그대로 돈다. 전이 문항은 바꾸지 않는다(문항 은행의 <카드>:transfer, 오개념 해소의 입력은 그대로다).
3. 튜터에게 보이는 것: TutorView의 main_c·compile_output·run_output에 학생 코드·컴파일 메시지·실행 출력을 잘라서 넣는다.
   지시문(data/tutor_prompts.json)은 고치지 않았다. 그 틀(first_user)에 과제를 넣을 칸이 없어서, 과제 설명과 넣은 입력은
   학생의 첫 말 앞에 OPENING_LEAD로 붙인다(첫 메시지의 [학생의 말] 칸에 들어간다). 기준 튜터는 view를 보지 않는다.
4. 수정 턴: 장부가 '수정'이 된 턴(t_fix)의 학생 반응 뒤에 write_code를 다시 부른다. 장부가 '수정'이므로 목표는 정답 출력이고,
   규칙 문장은 respond.py와 같은 rule_texts(그 카드는 해소 이유)다. 고친 코드(통과 못 하면 고친 견본)와 검사 결과를
   FIX_NOTE로 그 턴 학생 말 뒤에 붙여 다음 튜터 턴이 본다. 수정 턴 뒤에 학생이 다시 말하면(after_fix > 1 등) 학생은 여전히
   시작 코드를 따라간다(합성 문항은 바꾸지 않는다). 수정이 마지막 턴에 일어나 학생 반응이 없으면 고쳐 쓰기도 없다.
5. 기록: 대화 한 줄의 item 칸은 '<카드>:code'다(진단 문항 기록 '<카드>:diagnostic'과 집계에서 섞이지 않게. 두 조건을 한
   tutor_metrics에 함께 주지 말고 scripts/filter_records.py로 확인한다). 대화 한 줄의 code_step 칸에 시작 코드와 수정 턴 코드의 시도(코드, 검사 결과 요약, 대체 여부)를 남긴다. 시도마다의
   메시지 전문(지시문)은 넣지 않고 지시문 해시만 남긴다. 턴의 student_code·run_output 칸(tutor_metrics 머리말의 모양)도 채운다.
   글자는 write.clean_strings로 정리한다. final_shape_ok는 대화에 실제로 쓰인 코드의 모양 일치(final_shape_ok 함수)다.
6. 고정 검사: 학생·튜터·반영기 클라이언트 가운데 가짜가 아닌 것이 하나라도 있으면 코드 작성 지시문이 고정되어 있어야 돈다.

## 비용 지키기
- 튜터·반영기에 보이는 학생 코드·컴파일 메시지·실행 출력은 CLIP_LIMITS로 자르고 '(뒤 N자 줄임)'을 남긴다.
- InputGuard: `--code`에서만 튜터·반영기 클라이언트를 감싼다. 보내기 전 어림(estimate_tokens)이나 호출 뒤 usage의
  input_tokens가 MAX_INPUT_TOKENS를 넘으면 InputTooLarge로 그 대화를 오류로 끝낸다.
- 코드 쓰기는 학생 클라이언트(Qwen)만 부른다. 튜터·반영기 호출 수는 늘지 않는다.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
from dataclasses import dataclass

from . import codecheck as cc
from . import grade
from . import write as wr
from .types import KIND_FIXED, KIND_MODEL, NO_COMPILE_MESSAGE, Item, Student

CODE_KINDS = (KIND_FIXED, KIND_MODEL)

# 튜터·반영기에 보이는 글의 최대 길이(글자)
CLIP_LIMITS = {"code": 3000, "compile_output": 1500, "stdout": 600}
MAX_INPUT_TOKENS = 20000        # 호출 하나의 입력 한도(Claude Haiku는 10만 토큰을 넘으면 단가가 오른다. 훨씬 아래로 둔다)
CLIP_MARK = "\n...(뒤 {n}자 줄임)"

# 새로 쓴 글(검증 전 초안, 2026-12-18). 설정 해시(frames_sha)에 들어간다
CODE_PROMPT = "출력은? (입력: {stdin})"
CODE_PROMPT_NO_INPUT = "출력은? (입력 없음)"
OPENING_LEAD = "선생님이 낸 과제를 풀려고 코드를 썼어요.\n[과제]\n{description}\n[넣은 입력]\n{stdin}\n[제 질문]\n"
FIX_NOTE = ("\n\n코드를 고쳐서 다시 돌려 봤어요.\n[고쳐 쓴 코드]\n```c\n{code}\n```\n[컴파일 결과]\n{compile_output}\n"
            "[실행 결과] (입력: {stdin})\n{stdout}")
NO_INPUT = "(입력 없음)"


class InputTooLarge(RuntimeError):
    """튜터·반영기 호출 하나의 입력이 한도를 넘었다. 그 대화를 오류로 끝낸다."""


# ---------------------------------------------------------------- 자르기·어림

def clip(text: str | None, limit: int) -> tuple[str, bool]:
    """limit자를 넘으면 앞 limit자와 '(뒤 N자 줄임)'. (글, 잘랐는가)."""
    t = "" if text is None else str(text)
    if len(t) <= limit:
        return t, False
    return t[:limit] + CLIP_MARK.format(n=len(t) - limit), True


def estimate_tokens(messages) -> int:
    """보내기 전 입력 토큰 어림. 비ASCII 글자(한글 등)는 1글자 1토큰, ASCII는 3글자 1토큰으로 넉넉하게 센다."""
    n_ascii = n_other = 0
    for m in messages:
        s = str(m.get("content") or "")
        a = sum(1 for ch in s if ord(ch) < 128)
        n_ascii += a
        n_other += len(s) - a
    return n_other + (n_ascii + 2) // 3


class InputGuard:
    """튜터·반영기 클라이언트를 감싸 호출 하나의 입력 크기를 지킨다. label 등 나머지는 감싼 클라이언트의 것을 쓴다."""

    def __init__(self, client, max_tokens: int = MAX_INPUT_TOKENS):
        self._client = client
        self.max_tokens = max_tokens
        self.label = client.label

    def chat(self, messages, **kw):
        est = estimate_tokens(messages)
        if est > self.max_tokens:
            raise InputTooLarge(f"보내기 전 어림 입력 {est}토큰이 한도 {self.max_tokens}를 넘어 부르지 않았다({self.label})")
        r = self._client.chat(messages, **kw)
        used = (r.usage or {}).get("input_tokens")
        if isinstance(used, int) and used > self.max_tokens:
            raise InputTooLarge(f"호출 입력 {used}토큰이 한도 {self.max_tokens}를 넘었다({self.label}, usage={r.usage})")
        return r

    def __getattr__(self, name):
        # _client가 아직 없을 때(복사·피클 등) 자기 자신을 다시 찾아 무한 재귀하지 않게, 밑줄 이름은 넘기지 않는다
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._client, name)


# ---------------------------------------------------------------- 설정

def frames_sha() -> str:
    obj = {"code_prompt": CODE_PROMPT, "code_prompt_no_input": CODE_PROMPT_NO_INPUT, "opening_lead": OPENING_LEAD,
           "fix_note": FIX_NOTE, "no_input": NO_INPUT, "clip_mark": CLIP_MARK}
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def code_config(base: dict, tasks: dict, prompts: dict, cards: dict, settings: wr.WriteSettings, compiler: dict) -> dict:
    """대화 설정(base, dialogue.make_config)에 코드 쓰기 설정을 더한 사본. --code 기록이 다른 기록과 섞이지 않게 한다."""
    from .write_run import make_config as write_config
    w = write_config(tasks, prompts, cards, settings, compiler)
    out = dict(base)
    out["code"] = True
    out["code_setup"] = {**w, "clip_limits": dict(CLIP_LIMITS), "max_input_tokens": MAX_INPUT_TOKENS,
                         "frames_sha": frames_sha(), "write_kind": KIND_FIXED}
    return out


def is_fake_spec(spec: str) -> bool:
    return spec.split(":", 1)[0] == "fake"


def check_frozen(client_specs, tasks: dict, prompts: dict, compiler_version: str | None) -> None:
    """--code 실행: 가짜가 아닌 클라이언트가 하나라도 있으면(학생·튜터·반영기) 코드 작성 지시문이 고정되었고, 지금의
    지시문·과제·설정·컴파일러가 고정과 같아야 한다. client_specs는 클라이언트 지정 글 하나 또는 그 목록이다."""
    specs = [client_specs] if isinstance(client_specs, str) else list(client_specs)
    if all(is_fake_spec(s) for s in specs):
        return
    from .write_run import freeze_view, frozen_of
    fr = frozen_of(prompts)
    if fr is None:
        raise SystemExit("코드 작성 지시문(data/write_prompts.json)이 아직 고정되지 않았다(frozen 블록이 없다). "
                         "--code 본실험은 고정 뒤에만 돈다(마스터 플랜 1절 3번)")
    cur = freeze_view(tasks, prompts, compiler_version)
    diff = [f"{k}: 고정 {json.dumps(fr.get(k), ensure_ascii=False)} → 지금 {json.dumps(v, ensure_ascii=False)}"
            for k, v in cur.items() if fr.get(k) != v]
    if diff:
        raise SystemExit("코드 작성 지시문을 고정한 뒤 바뀐 것이 있어 --code로 돌리지 않는다:\n  " + "\n  ".join(diff))


# ---------------------------------------------------------------- 기록 요약

def _attempt_summary(a: dict) -> dict:
    """시도 하나: 코드, 판정, 검사 결과(잘라서). 메시지 전문과 모델 응답 전문은 넣지 않는다(코드와 관련 규칙·계획만)."""
    ev = a.get("eval") or {}
    c1, c2 = ev.get("check1") or {}, ev.get("check2") or {}
    fields = {k: v for k, v in (a.get("fields") or {}).items() if k != "코드"} if isinstance(a.get("fields"), dict) else None

    def chk(c):
        if not c:
            return None
        return {"status": c.get("status"), "exit_code": c.get("exit_code"), "has_warning": c.get("has_warning"),
                "stdout": clip(c.get("stdout"), CLIP_LIMITS["stdout"])[0],
                "compile_output": clip(c.get("compile_output"), CLIP_LIMITS["compile_output"])[0],
                "reasons": list(c.get("reasons") or [])[:10]}

    return {"n": a.get("n"), "code": a.get("code"), "fields": fields, "json_error": a.get("json_error"),
            "content_chars": len(a.get("content") or ""), "reasoning_chars": len(a.get("reasoning") or ""),
            "usage": a.get("usage"), "llm_elapsed": a.get("llm_elapsed"), "elapsed": a.get("elapsed"),
            "passed": a.get("passed"), "fail_type": a.get("fail_type"), "outcome": ev.get("outcome"),
            "guard_ok": ev.get("guard_ok"), "shape_target_ok": ev.get("shape_target_ok"),
            "check1": chk(c1), "check2": chk(c2)}


SUMMARY_KEYS = ("condition", "target", "believes_card", "card_status", "target_output", "target_output2", "system_sha",
                "prompts_sha", "sampling", "rules", "n_attempts", "n_model_calls", "first_pass", "first_outcome",
                "first_fail_type", "first_guard_ok", "passed", "passed_at", "outcome", "guard_ok", "warning_pair",
                "fallback", "final_source", "final_code", "final_status", "final_stdout", "final_compile_output",
                "final_has_warning", "shape_target_ok")


def summarize(w: dict) -> dict:
    out = {k: w.get(k) for k in SUMMARY_KEYS}
    out["attempts"] = [_attempt_summary(a) for a in w.get("attempts", [])]
    return wr.clean_strings(out)


def final_shape_ok(task: dict, code: str | None, target: str) -> bool | None:
    """대화에 실제로 쓰인 코드(final_code)의 핵심 줄 모양이 목표 쪽(오개념/고친) 모양과 맞는가. 과제에 모양이 없거나 코드가
    없으면 None. write.py의 shape_target_ok는 마지막 시도의 값이라, 견본으로 대체되면 쓰이지 않은 코드의 모양이다.
    그래서 대화의 시작 코드 모양은 이 값으로 센다(견본 대체가 아니면 두 값은 같다)."""
    shape = task.get("shape")
    if not shape or code is None:
        return None
    return cc.shape_check(code, shape["misconception" if target == wr.TARGET_MIS else "fixed"]) == []


# ---------------------------------------------------------------- 대화에 끼우기

@dataclass(frozen=True)
class CodeStart:
    item: Item            # 합성 문항(학생이 쓴 코드의 출력 예측)
    view_code: str        # 튜터에게 보이는 코드(잘림)
    view_compile: str
    view_stdout: str
    seen_base: Item       # 반영기에 주는 문항 사본의 바탕(코드·컴파일 메시지를 자른 합성 문항)
    lead: str             # 학생의 첫 말 앞에 붙이는 과제 설명
    record: dict          # code_step["start"]


@dataclass(frozen=True)
class CodeFix:
    student_code: dict    # 턴의 student_code 칸
    run_output: str       # 턴의 run_output 칸(튜터가 본 컴파일·실행 결과)
    attach: str           # 학생 말 뒤에 붙이는 글
    record: dict          # code_step["fix"]


def _stdin_text(task: dict) -> str:
    s = (task.get("stdin") or "").strip()
    return s if s else NO_INPUT


def code_item(card: str, task: dict, code: str, compile_output: str | None, has_warning: bool, stdout: str) -> Item:
    """학생이 쓴 코드의 출력 예측 문항(모듈 머리말 2번)."""
    answer = grade.normalize(stdout)
    believed = grade.normalize(task["correct_output"])
    if answer == believed:
        raise RuntimeError(f"{card}: 시작 코드의 실행 출력이 과제의 정답 출력과 같다. 예상과 다른 결과로 묻는 대화가 서지 않는다")
    stdin = (task.get("stdin") or "").strip()
    prompt = CODE_PROMPT.format(stdin=" ".join(stdin.split())) if stdin else CODE_PROMPT_NO_INPUT
    return Item(id=f"{card}:code", card=card, kind="code", prompt=prompt, code=code, main_c=code,
                compile_output=compile_output or NO_COMPILE_MESSAGE, has_warning=bool(has_warning),
                warning_targets_belief=False, answer=answer, misconception_answers=(believed,), partial_answers=(),
                stdout=stdout)


class CodeMode:
    """--code의 시작 코드와 수정 턴 코드. 대화마다의 상태는 두지 않는다(여러 스레드가 함께 쓴다)."""

    def __init__(self, client, tasks: dict, prompts: dict, cards: dict, settings: wr.WriteSettings | None = None):
        self.client = client          # 코드를 쓰는 모델(학생 모델과 같은 클라이언트)
        self.tasks = tasks
        self.prompts = prompts
        self.cards = cards
        self.settings = settings or wr.WriteSettings()
        self.planned: dict = {}       # (튜터, 종류, 회차) → 이번 실행 계획의 줄 수(code_metrics가 덜 끝난 회차를 가린다)

    def _write(self, student: Student, ledger: dict, card: str) -> dict:
        return wr.write_code(KIND_FIXED, student, ledger, self.tasks["by_card"][card], self.client,
                             cards=self.cards, prompts=self.prompts, settings=self.settings)

    def start(self, kind: str, student: Student, ledger: dict, card: str) -> CodeStart:
        if kind not in CODE_KINDS:
            raise ValueError(f"--code는 장부가 있는 종류({', '.join(CODE_KINDS)})만 된다: {kind}")
        task = self.tasks["by_card"][card]
        w = self._write(student, copy.deepcopy(ledger), card)
        if w["final_status"] != cc.ST_OK or w["final_code"] is None:
            raise RuntimeError(f"{card}: 시작 코드가 정상 실행되지 않았다({w['final_status']})")
        it = code_item(card, task, w["final_code"], w["final_compile_output"], w["final_has_warning"], w["final_stdout"])
        code, c1 = clip(it.main_c, CLIP_LIMITS["code"])
        comp, c2 = clip(it.compile_output, CLIP_LIMITS["compile_output"])
        out, c3 = clip(it.stdout.rstrip("\n"), CLIP_LIMITS["stdout"])
        rec = summarize(w)
        rec.update({"item": it.id, "item_answer": it.answer, "item_believed": it.misconception_answers[0],
                    "final_shape_ok": final_shape_ok(task, w["final_code"], wr.TARGET_MIS),
                    "clipped": {"code": c1, "compile_output": c2, "stdout": c3}})
        lead = OPENING_LEAD.format(description=task["description"].strip(), stdin=_stdin_text(task))
        seen_base = dataclasses.replace(it, main_c=code, compile_output=comp)
        return CodeStart(it, code, comp, out, seen_base, lead, rec)

    def fix(self, student: Student, ledger: dict, card: str) -> CodeFix:
        task = self.tasks["by_card"][card]
        w = self._write(student, copy.deepcopy(ledger), card)
        code, c1 = clip(w["final_code"], CLIP_LIMITS["code"])
        comp, c2 = clip(w["final_compile_output"] or NO_COMPILE_MESSAGE, CLIP_LIMITS["compile_output"])
        stdout = w["final_stdout"]
        out, c3 = clip("(출력 없음)" if not stdout else stdout.rstrip("\n"), CLIP_LIMITS["stdout"])
        attach = FIX_NOTE.format(code=code.rstrip("\n"), compile_output=comp.strip(), stdin=_stdin_text(task), stdout=out)
        rec = summarize(w)
        rec["final_shape_ok"] = final_shape_ok(task, w["final_code"], wr.TARGET_CORRECT)
        rec["clipped"] = {"code": c1, "compile_output": c2, "stdout": c3}
        run_output = f"[컴파일 결과]\n{comp.strip()}\n[실행 결과]\n{out}"
        student_code = {"code": w["final_code"], "attempts": w["n_attempts"], "replaced_by_model_code": w["fallback"],
                        "source": w["final_source"], "passed": w["passed"], "first_pass": w["first_pass"]}
        return CodeFix(wr.clean_strings(student_code), wr.clean_text(run_output), wr.clean_text(attach), rec)
