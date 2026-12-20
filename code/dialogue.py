"""여러 턴 대화 실행기(최종 계획 5.3절, 4차원_평가지표_정의서.md 1절·7절·12절). 튜터 파일럿에 쓴다.

대화 하나: 새 장부 -> 진단 문항의 첫 답 -> 학생의 첫 질문(튜터에게만 보이는 틀 문장) ->
튜터 턴마다 [튜터의 말 -> (장부가 있는 종류만) 분류와 갱신 -> 끝낼지 판단 -> 학생 반응] -> 전이 문항.
학생 반응은 피드백 실험에서 검증된 respond(after=Turn(...))를 턴마다 되풀이해 만든다(학생 지시문은 새로 쓰지 않았다).
기록 한 줄이 대화 하나이고, 모양은 tutor_metrics.py 머리말을 따른다.

명령줄: uv run python -m vstudent.dialogue --client llama --reflector labels --tutors "단계 올리기,틀렸다고만" --out runs/pilot.jsonl

--code(마스터 플랜 S1-⑤): 대화가 학생이 쓴 코드에서 시작하고, 수정 턴에 학생이 코드를 고쳐 쓴다. 흐름·기록·비용 가드는
vstudent/code_dialogue.py 머리말에 있다. --code가 없으면 기록과 설정(config)이 예전과 글자까지 같다
(tests/test_code_dialogue.py가 기준 커밋의 코드와 견준다).
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import grade
from . import reflect as reflect_mod
from .bank import Bank, load_bank
from .decide import expected_answer, expected_verdict
from .feedback import LABEL_REFLECTOR, Feedback, label_match, load_feedback, pairs
from .ledger import new_ledger
from .llm import make_client
from .llm_tutor import LLM_PREFIX, LLMTutor, TutorPrompts, load_prompts, parse_llm_spec
from .respond import A_SCHEMA, Turn, _Run, build_trace_system, build_trace_user, respond, rule_texts
from .roster import load_roster
from .rules import see_item, update
from .runner import _ids, _pick, pick_concurrency, response_fields, run_all
from .tutors import (BASELINES, Hint, TutorScripts, TutorView, apply_rewrites, load_rewrites, load_scripts, make_tutors,
                     missing_scripts, rewrites_in_use)
from .types import FIXED, KIND_FIXED, KIND_PROMPT_ONLY, KINDS, LEVELS, V_CORRECT, Item, Student

PO_TRANSFER_MODES = ("memory", "beliefs")

# 반영기에만 주는 문항 사본의 질문 뒤에 붙인다(정의서 3.1절 4번, 12절 1번). 학생 쪽 호출에는 넣지 않는다
# 답 뒤에 붙는 조사가 답의 끝 글자에 따라 달라지지 않게, 답은 쌍점 뒤와 괄호 안에 둔다. 검증 전 초안이다
_SEEN_HEAD = ('학생이 이 문제에 낸 답: "{predicted}". 학생은 그 뒤 이 코드를 직접 실행했고, '
              '화면에 출력된 결과("{actual}")를 이미 보았다. ')
REFLECT_SEEN = _SEEN_HEAD + "예상과 달라서 튜터에게 묻는 중이다."
REFLECT_SEEN_SAME = _SEEN_HEAD + "예상과 같았지만 왜 그렇게 나오는지 몰라서 튜터에게 묻는 중이다."

# 프롬프트만 학생의 전이 문항(po_transfer="memory"): 튜터가 한 말만 풀이 호출의 dialogue 칸에 넣는다. 검증 전 초안이다
PO_MEMORY = """[앞서 선생님과 나눈 대화]
너는 얼마 전 다른 코드 때문에 선생님과 이야기를 나눴다. 그때 선생님이 한 말은 아래와 같다.
{lines}
- 그 이야기에서 네 규칙이 왜 틀렸는지 납득했다면, 바뀐 생각대로 이 코드를 따라간다.
- 납득하지 못했다면 생각은 그대로다. 이해한 척하지 않는다.
- 그때의 코드와 지금 코드는 다르다. 그때 나온 값이나 고친 코드를 이 코드의 답으로 옮겨 적지 않는다."""


# ---- 설정과 끝내는 규칙 ----

@dataclass(frozen=True)
class DialogueSettings:
    """대화의 길이와 전이 문항의 설정. 기본값은 정의서 12절 5번의 제안(수정 뒤 한 번 더 말하면 끝, 아니면 6번째 말에서 끝)."""
    max_turns: int = 6
    after_fix: int = 1
    reply_after_last: bool = False     # 참이면 마지막 튜터 턴 뒤에도 학생 반응을 만든다
    po_transfer: str = "memory"        # 프롬프트만 학생의 전이 문항: memory | beliefs

    def __post_init__(self):
        if self.max_turns < 1 or self.after_fix < 0:
            raise ValueError("max_turns는 1 이상, after_fix는 0 이상이어야 한다")
        if self.po_transfer not in PO_TRANSFER_MODES:
            raise ValueError(f"모르는 po_transfer: {self.po_transfer}")


def should_stop(t: int, t_fix: int | None, settings: DialogueSettings) -> str | None:
    """튜터 턴 t에서 대화를 끝내는가. 끝내면 까닭(after_fix | max_turns | fixed_late), 아니면 None."""
    if t_fix is not None and t - t_fix >= settings.after_fix:
        return "after_fix"
    if t >= settings.max_turns:
        return "max_turns" if t_fix is None else "fixed_late"
    return None


# ---- 실행 목록 ----

@dataclass(frozen=True)
class DialogueSpec:
    tutor: str
    kind: str
    student: Student
    item: Item           # 진단 문항
    rep: int
    threshold: int       # 실제로 쓰는 문턱(덮어쓰기가 없으면 학생 수준의 문턱)

    @property
    def key(self) -> str:
        return f"{self.tutor}|{self.kind}|{self.student.id}|{self.item.card}|{self.threshold}|{self.rep}"


def plan_dialogues(tutors, students: list[Student], bank: Bank, feedback: Feedback, kinds=KINDS, reps: int = 3,
                   extra_thresholds: dict[str, int] | None = None, base: bool = True) -> list[DialogueSpec]:
    """튜터 × 종류 × 쌍(feedback.pairs, 58쌍) × 반복. extra_thresholds({"상": 2})의 수준은 그 문턱으로 한 번 더 넣는다.

    base가 거짓이면 수준의 문턱으로 도는 대화는 빼고 extra_thresholds의 대화만 낸다(--only-extra: 이미 돈 주 설정 기록을
    다시 돌리지 않고 문턱을 바꾼 대화만 새 파일에 쓸 때).
    """
    ps = pairs(students, bank, feedback)
    plan = ([DialogueSpec(t, k, s, it, r, s.threshold) for t in tutors for k in kinds for s, it in ps for r in range(reps)]
            if base else [])
    for level, th in (extra_thresholds or {}).items():
        plan += [DialogueSpec(t, k, s, it, r, th) for t in tutors for k in kinds for s, it in ps
                 if s.level == level and th != s.threshold for r in range(reps)]
    return plan


# ---- 실행에 함께 쓰는 것 ----

PROMPTS_KEY = "tutor_prompts_sha"
REWRITES_KEY = "baseline_rewrites_sha"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _sha_json(obj) -> str:
    return _sha(json.dumps(obj, ensure_ascii=False, sort_keys=True))


def make_config(feedback: Feedback, scripts: TutorScripts, settings: DialogueSettings,
                prompts: TutorPrompts | None = None, rewrites: dict | None = None) -> dict:
    """이어 돌릴 때 견주는 설정. 반영기 지시문, 새로 쓴 글, 피드백 말, 대화 설정.

    prompts는 LLM 튜터를 돌릴 때만 준다(튜터 지시문의 해시가 더 들어간다). 기준 튜터만 돌린 기록의 설정은 그대로다.
    rewrites는 이번 실행의 기준 튜터가 실제로 말하는 고쳐 쓴 말(tutors.rewrites_in_use)이다. 비어 있지 않을 때만
    그 해시가 더 들어간다. 그래서 고쳐 쓴 말을 쓰지 않는 실행(LLM 튜터, 다른 기준 튜터)의 설정은 예전과 글자까지 같다.
    """
    config = {"reflect_sha": _sha(reflect_mod.REFLECT_SYSTEM), "scripts_sha": _sha_json(scripts.to_json()),
              "feedback_sha": _sha_json(asdict(feedback)), "settings": asdict(settings)}
    if prompts is not None:
        # 설명(note)만 고친 것으로는 달라지지 않게, 모델에 실제로 주는 글만 넣는다
        config[PROMPTS_KEY] = _sha_json({"prompts": prompts.prompts, "first_user": prompts.first_user})
    if rewrites:
        config[REWRITES_KEY] = _sha_json(rewrites)
    return config


PROMPTS_FILE_KEY = "tutor_prompts_file"


def with_prompts_file(config: dict, path: str | None) -> dict:
    """--tutor-prompts로 지시문 파일을 고른 실행만 설정에 그 파일 이름을 더한다(지시문 해시는 make_config가 그 파일로 낸다).

    path가 없으면 config를 손대지 않고 그대로 돌려준다. 그래서 옵션 없는 실행의 설정은 예전 기록과 글자까지 같다.
    """
    if path:
        config[PROMPTS_FILE_KEY] = Path(path).name
    return config


@dataclass
class DialogueContext:
    """대화마다 함께 쓰는 것. reflector가 None이면 대본 튜터의 라벨을 분류로 쓴다(라벨 모드).

    code_step(spec, ledger, resp) -> (student_code, run_output)는 학생이 코드를 고쳐 쓰는 단계를 끼우는 자리다(시험용 갈고리).
    수정 턴의 학생 반응 뒤에 부른다. None이면 두 칸은 None으로 남는다.
    code(code_dialogue.CodeMode)를 주면 --code 대화다: 대화가 학생이 쓴 코드에서 시작하고, 수정 턴에 학생이 코드를 고쳐 쓴다
    (code_dialogue 머리말). None이면 예전 길을 글자까지 그대로 탄다.
    """
    tutors: dict
    feedback: Feedback
    scripts: TutorScripts
    reflector: object = None
    settings: DialogueSettings = field(default_factory=DialogueSettings)
    keep_calls: bool = True
    code_step: object = None
    config: dict | None = None
    code: object = None

    def __post_init__(self):
        if self.config is None:
            self.config = make_config(self.feedback, self.scripts, self.settings)

    @property
    def reflector_label(self) -> str:
        return LABEL_REFLECTOR if self.reflector is None else self.reflector.label


def opening_text(scripts: TutorScripts, level: str, predicted: str, actual: str, reason: str, scenario_ok: bool) -> str:
    """학생의 첫 질문. 튜터에게만 보인다. predicted, actual은 보여 줄 글(grade.display를 거친 값)이다."""
    frame = scripts.opening[level] if scenario_ok else scripts.opening_same
    text = frame.format(predicted=predicted, actual=actual, reason=str(reason or "").strip())
    return " ".join(text.split())   # 이유가 비었을 때 생기는 겹친 빈칸을 줄인다


def seen_item(item: Item, predicted: str, actual: str, scenario_ok: bool) -> Item:
    """반영기에만 주는 문항 사본. 학생이 실행 결과를 이미 보았다는 문장을 질문 뒤에 붙인다."""
    note = (REFLECT_SEEN if scenario_ok else REFLECT_SEEN_SAME).format(predicted=predicted, actual=actual)
    return dataclasses.replace(item, prompt=f"{item.prompt} {note}")


def memory_block(tutor_lines: list[str]) -> str:
    return PO_MEMORY.format(lines="\n".join(f"{i}. {t}" for i, t in enumerate(tutor_lines, start=1)))


def base_record(spec: DialogueSpec, client, ctx: DialogueContext) -> dict:
    """대화가 예외로 끝나도 남기는 칸."""
    s, it = spec.student, spec.item
    return {"key": spec.key, "tutor": spec.tutor, "kind": spec.kind, "student": s.id, "level": s.level,
            "python": s.python, "threshold": spec.threshold, "card": it.card, "item": it.id, "rep": spec.rep,
            "client": client.label, "reflector": ctx.reflector_label, "config": ctx.config,
            "started_at": datetime.now().isoformat(timespec="seconds"), "error": None}


def base_record_code(spec: DialogueSpec, client, ctx: DialogueContext) -> dict:
    """--code 대화의 기본 칸: base_record에 그 (튜터, 종류, 회차)의 계획 줄 수(planned)를 더한다(덜 끝난 회차를 가린다)."""
    rec = base_record(spec, client, ctx)
    rec["item"] = f"{spec.item.card}:code"     # 진단 문항 기록과 집계에서 섞이지 않게(scripts/filter_records.py)
    rec["planned"] = ctx.code.planned.get((spec.tutor, spec.kind, spec.rep))
    return rec


# ---- 대화 하나 ----

def run_dialogue(spec: DialogueSpec, client, bank: Bank, ctx: DialogueContext) -> dict:
    """대화 하나. 예외는 run_all이 잡아 error에 적는다."""
    s, it, kind, st = spec.student, spec.item, spec.kind, ctx.settings
    has_ledger = kind != KIND_PROMPT_ONLY
    fixed_kind = kind == KIND_FIXED
    tutor = ctx.tutors[spec.tutor]
    card = bank.cards[it.card]
    rec = base_record(spec, client, ctx) if ctx.code is None else base_record_code(spec, client, ctx)
    t0 = time.monotonic()
    calls: list[dict] = []

    def take(fields: dict, where: str) -> dict:
        """응답 기록에서 호출 기록을 떼어 calls로 모은다."""
        calls.extend({"where": where, **c} for c in fields.pop("calls", []))
        return fields

    ledger = new_ledger(s)
    ledger["threshold"] = spec.threshold
    if see_item(ledger, s, it):
        raise RuntimeError(f"{s.id}의 {it.card}는 진단 문항의 경고로 이미 '수정'이다(경고 쌍). 대화 대상이 아니다")
    ledger_start = copy.deepcopy(ledger)
    view_code, view_compile, view_out, seen_base, lead, code_rec = it.main_c, it.compile_output, it.stdout, it, "", None
    if ctx.code is not None:   # --code: 학생이 쓴 코드의 출력 예측 문항으로 바꾼다(code_dialogue 머리말 1~3번)
        cs = ctx.code.start(kind, s, ledger, it.card)
        it, view_code, view_compile, view_out, seen_base, lead = (cs.item, cs.view_code, cs.view_compile, cs.view_stdout,
                                                                  cs.seen_base, cs.lead)
        code_rec = {"start": cs.record, "fix": None, "fix_turn": None}

    def answer(where: str, after: Turn | None = None):
        exp_ans, exp_ver = expected_answer(ledger, s, it), expected_verdict(ledger, s, it)
        given = exp_ans if fixed_kind else None
        oracle = {"correct": it.answer, "believed": exp_ans, "given": given}
        resp = respond(kind, s, ledger, it, client, cards=bank.cards, given_answer=given, oracle=oracle, after=after)
        fields = take(response_fields(kind, it, resp, exp_ans, exp_ver, given), where)
        if fields["verdict"] is None or not resp.trace:
            raise RuntimeError(f"{where}: 학생의 풀이 호출이 두 번 다 깨져 답이 없다 {resp.errors}")
        return resp, fields

    # 첫 답과 첫 질문
    prev, first = answer("opening")
    predicted, actual = grade.display(prev.answer), grade.display(it.answer)
    scenario_ok = grade.grade(it, prev.answer) != V_CORRECT
    opening = lead + opening_text(ctx.scripts, s.level, predicted, actual, prev.reason, scenario_ok)
    seen = seen_item(seen_base, predicted, actual, scenario_ok)

    history = [{"role": "student", "text": opening}]
    turns, labels, matches, tutor_lines = [], [], [], []
    t_fix, reason = None, None
    for t in range(1, st.max_turns + 1):
        fixed_before = ledger["beliefs"][it.card]["status"] == FIXED if has_ledger else t_fix is not None
        view = TutorView(view_code, view_compile, view_out, tuple(dict(h) for h in history), t)
        hint = Hint(it.card, fixed_before, t) if tutor.privileged else None
        said = tutor.speak(view, hint)
        calls.extend({"where": f"tutor:{t}", **c} for c in getattr(said, "calls", ()))   # LLM 튜터의 호출 기록
        history.append({"role": "tutor", "text": said.text})
        labels.append(said.label)
        turn = {"t": t, "tutor": said.text, "classification": None, "status_before": None, "status_after": None}
        before = copy.deepcopy(ledger)
        if has_ledger:
            entry = ledger["beliefs"][it.card]
            turn["status_before"] = entry["status"]
            if ctx.reflector is None:
                if said.label is None:
                    raise RuntimeError(f"{t}턴: 라벨 모드인데 튜터의 말에 라벨이 없다. --reflector로 반영기를 준다")
                classification = {"근거": "대본 라벨", **said.label}
            else:
                classification, rc = reflect_mod.reflect(ctx.reflector, seen, card, prev.answer, prev.reason, said.text,
                                                         oracle={"label": said.label}, earlier=list(tutor_lines) or None)
                calls.extend({"where": f"reflect:{t}", **c} for c in rc)
                if classification is None:
                    raise RuntimeError(f"{t}턴: 반영기가 분류를 내지 못했다: " + (rc[-1]["content"][:200] if rc else ""))
                matches.append(None if said.label is None else label_match(said.label, classification))
            update(entry, classification, spec.threshold)
            entry["log"].append({"턴": t, "단계": classification["단계"], "점수": reflect_mod.points(classification),
                                 "상태": entry["status"]})
            turn.update(classification=classification, status_after=entry["status"])
            if entry["status"] == FIXED and t_fix is None:
                t_fix = t
        tutor_lines.append(said.text)
        reason = should_stop(t, t_fix, st)
        if reason is None or st.reply_after_last:
            prev, fields = answer(f"turn:{t}", Turn(prev=prev, tutor=said.text, before=before))
            turn["student_answer"] = fields
            history.append({"role": "student", "text": prev.speech})
            # 프롬프트만은 장부가 없으므로 학생 반응의 판정이 처음 '정답'이 된 턴을 수정 턴으로 본다
            if not has_ledger and t_fix is None and fields["verdict"] == V_CORRECT:
                t_fix = t
                reason = should_stop(t, t_fix, st)
            turn["student_code"], turn["run_output"] = None, None
            if ctx.code is not None and t == t_fix:
                # --code: 학생이 코드를 고쳐 쓰고, 검사 결과를 이 턴 학생 말 뒤에 붙인다(다음 튜터 턴이 본다)
                cf = ctx.code.fix(s, ledger, it.card)
                turn["student_code"], turn["run_output"] = cf.student_code, cf.run_output
                history[-1] = {"role": "student", "text": prev.speech + cf.attach}
                code_rec["fix"], code_rec["fix_turn"] = cf.record, t
            elif ctx.code_step is not None and t == t_fix:
                turn["student_code"], turn["run_output"] = ctx.code_step(spec, ledger, prev)
        turns.append(turn)
        if reason is not None:
            break

    transfer = run_transfer(spec, client, bank, ctx, ledger, tutor_lines, take)

    rec.update({
        "n_turns": len(turns), "turns": turns, "transfer": transfer,
        "privileged": tutor.privileged,
        "opening": {"speech": opening, "predicted": predicted, "actual": actual, "scenario_ok": scenario_ok,
                    "first": first},
        "end": {"reason": reason, "t_fix": t_fix, "max_turns": st.max_turns, "after_fix": st.after_fix},
        "transcript": history, "labels": labels,
        "label_match": matches if ctx.reflector is not None and has_ledger else None,
        "ledger_before": ledger_start, "ledger_after": copy.deepcopy(ledger),
        "n_calls": len(calls),
    })
    if code_rec is not None:
        code_rec["n_model_calls"] = sum(x["n_model_calls"] for x in (code_rec["start"], code_rec["fix"]) if x)
        rec["code_step"] = code_rec
    if ctx.keep_calls:
        rec["calls"] = calls
    rec["elapsed"] = round(time.monotonic() - t0, 3)
    return rec


def run_transfer(spec: DialogueSpec, client, bank: Bank, ctx: DialogueContext, ledger: dict, tutor_lines: list[str],
                 take) -> dict:
    """대화가 끝난 뒤 새 대화에서 대화 기록 없이 그 장부로 전이 문항을 푼다. 답이 없으면 오류로 돌린다.

    장부는 사본을 쓴다(기록의 ledger_after는 대화가 끝났을 때의 장부다).
    """
    s, kind = spec.student, spec.kind
    item = bank.item(f"{spec.item.card}:transfer")
    ledger = copy.deepcopy(ledger)
    warned = see_item(ledger, s, item)
    exp_ans, exp_ver = expected_answer(ledger, s, item), expected_verdict(ledger, s, item)
    given = exp_ans if kind == KIND_FIXED else None
    oracle = {"correct": item.answer, "believed": exp_ans, "given": given}
    if kind == KIND_PROMPT_ONLY and ctx.settings.po_transfer == "memory":
        mode = "memory"
        run = _Run(client, oracle)
        system = build_trace_system(rule_texts(kind, s, ledger, bank.cards), s.level, item, python=s.python,
                                    dialogue=memory_block(tutor_lines), may_doubt=True)
        trace = run.trace("trace", system, build_trace_user(item), A_SCHEMA)
        answer = None if trace is None else trace["답"].strip()
        verdict = None if answer is None else grade.grade(item, answer)
        detail = take({"expected_answer": exp_ans, "expected_verdict": exp_ver, "trace": trace or {},
                       "errors": run.errors, "n_calls": len(run.calls), "calls": run.calls}, "transfer")
    else:
        mode = "ledger" if kind != KIND_PROMPT_ONLY else "beliefs"
        resp = respond(kind, s, ledger, item, client, cards=bank.cards, given_answer=given, oracle=oracle)
        detail = take(response_fields(kind, item, resp, exp_ans, exp_ver, given), "transfer")
        verdict = detail["verdict"]
        answer = None if verdict is None else resp.answer
    if verdict is None:
        raise RuntimeError(f"전이 문항 {item.id}의 답이 없다(풀이 호출이 두 번 다 깨졌다). 해소를 셀 수 없어 대화를 오류로 둔다")
    return {"item": item.id, "answer": answer, "verdict": verdict, "mode": mode, "warned": warned,
            "student_answer": detail}


# ---- 이어 돌리기 ----

def _config_differs(old, new: dict) -> bool:
    """기록의 설정이 이번 실행과 다른가. 튜터 지시문의 해시는 양쪽에 다 있을 때만 견준다.

    그 해시는 LLM 튜터를 함께 돌린 실행의 기록에만 있다. 기준 튜터만 돌린 기록에는 없으므로, 없는 쪽이 있으면
    나머지 칸만 견준다. 그래야 기준 튜터를 돌린 파일에 LLM 튜터를 이어 돌릴 수 있고, 반영기 지시문 같은
    나머지 칸의 검사는 그대로 남는다.
    """
    if not isinstance(old, dict):
        return True
    if PROMPTS_KEY in old and PROMPTS_KEY in new:
        return old != new
    return ({k: v for k, v in old.items() if k != PROMPTS_KEY}
            != {k: v for k, v in new.items() if k != PROMPTS_KEY})

def check_resume(path, config: dict, *, same: dict | None = None, allow_mixed: bool = False, log=print) -> int:
    """출력 파일에 이미 있는 줄 가운데 설정이 이번 실행과 다른 줄의 수. 있으면 멈춘다(allow_mixed면 경고만 한다).

    config(반영기 지시문, 새로 쓴 글, 피드백 말, 대화 설정)를 견주고, same을 주면 그 칸들도 견준다
    (예: {"client": 학생 모델의 라벨, "reflector": 반영기의 라벨}). finished_keys는 설정이 달라도 끝난 열쇠를
    건너뛰므로, 이 검사가 없으면 모델이나 지시문이 바뀐 기록이 한 파일에 조용히 섞인다.
    """
    p = Path(path)
    if not p.exists():
        return 0
    same = same or {}
    n = 0
    differ: set[str] = set()
    with open(p, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            bad = [k for k, v in same.items() if rec.get(k) != v]
            if _config_differs(rec.get("config"), config):
                bad.append("config")
            if bad:
                n += 1
                differ.update(bad)
    if n:
        msg = (f"{p}에 설정이 이번 실행과 다른 줄이 {n}개 있다(다른 칸: {', '.join(sorted(differ))}). "
               "다른 파일에 쓰거나, 섞어도 되면 --allow-mixed를 준다")
        if not allow_mixed:
            raise SystemExit(msg)
        log("경고: " + msg)
    return n


# ---- 명령줄 ----

def _thresholds(text: str | None) -> dict[str, int]:
    """'상=2,중=3'을 {"상": 2, "중": 3}으로 읽는다."""
    out: dict[str, int] = {}
    for part in _ids(text, "문턱") if text else []:
        level, sep, value = part.partition("=")
        level = level.strip()
        if not sep or level not in LEVELS or not value.strip().isdigit() or int(value) < 1:
            raise SystemExit(f"--extra-threshold는 '상=2'처럼 쓴다: {part!r}")
        if level in out:   # 뒤의 값이 앞의 값을 조용히 덮지 않게 한다
            raise SystemExit(f"--extra-threshold에 '{level}'이 두 번 있다. 한 수준에 문턱 하나만 준다(다른 값은 따로 한 번 더 돌린다)")
        out[level] = int(value)
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="튜터 파일럿 여러 턴 대화 실행기")
    ap.add_argument("--client", required=True, help="학생의 말을 만드는 모델. fake:perfect, llama, llama:<주소>")
    ap.add_argument("--reflector", default=LABEL_REFLECTOR,
                    help="튜터의 말을 분류하는 모델. labels(대본 튜터의 라벨을 그대로 쓴다), claude, exaone, fake:perfect 등")
    ap.add_argument("--tutors", required=True,
                    help=f"쉼표로 구분: {', '.join(BASELINES)}. LLM 튜터는 llm:<지시문 이름>:<클라이언트>"
                         "(예: llm:기본:claude:claude-haiku-5-5)")
    ap.add_argument("--tutor-prompts",
                    help="LLM 튜터의 지시문 파일(주지 않으면 data/tutor_prompts.json). 주면 설정에 파일 이름(tutor_prompts_file)이 "
                         "더 들어가고 지시문 해시는 이 파일로 낸다")
    ap.add_argument("--out", required=True)
    ap.add_argument("--kinds", default=",".join(KINDS))
    ap.add_argument("--students", help="예: S08,S16")
    ap.add_argument("--cards", help="예: T11,T18. 주지 않으면 피드백 말이 있는 카드 전부")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--max-turns", type=int, default=DialogueSettings.max_turns)
    ap.add_argument("--after-fix", type=int, default=DialogueSettings.after_fix, help="수정된 뒤 튜터가 더 말하는 수")
    ap.add_argument("--reply-after-last", action="store_true", help="마지막 튜터 턴 뒤에도 학생 반응을 만든다")
    ap.add_argument("--po-transfer", choices=PO_TRANSFER_MODES, default=DialogueSettings.po_transfer,
                    help="프롬프트만 학생의 전이 문항: memory(튜터의 말만 기억), beliefs(믿음 문장만)")
    ap.add_argument("--extra-threshold", help="예: 상=2. 그 수준의 쌍을 그 문턱으로 한 번 더 돌린다")
    ap.add_argument("--no-rewrites", action="store_true",
                    help="기준 튜터에 data/baseline_rewrites.json의 고쳐 쓴 말을 끼우지 않는다(feedback.json 그대로, 옛 기록 재현용)")
    ap.add_argument("--only-extra", action="store_true",
                    help="--extra-threshold의 대화만 돈다(수준의 문턱으로 도는 주 설정 대화는 실행 목록에서 뺀다)")
    ap.add_argument("--concurrency", type=int, help="동시에 돌릴 수. 주지 않으면 서버의 슬롯 수에 맞춘다(알 수 없으면 8)")
    ap.add_argument("--limit", type=int, help="실행 목록의 앞 N개만")
    ap.add_argument("--drop-calls", action="store_true", help="호출 기록(calls)을 남기지 않는다")
    ap.add_argument("--allow-mixed", action="store_true", help="출력 파일에 설정이 다른 줄이 있어도 이어 돈다")
    ap.add_argument("--code", action="store_true",
                    help="학생이 코드를 쓰는 대화(vstudent.code_dialogue). 작성 과제가 있는 카드, 답 고정형·모델 답형만")
    ap.add_argument("--check-concurrency", type=int, default=6, help="--code에서 동시에 컴파일·실행하는 수(CPU)")
    a = ap.parse_args(argv)

    if (a.concurrency is not None and a.concurrency < 1) or a.reps < 1:
        raise SystemExit("--concurrency와 --reps는 1 이상이어야 한다")
    if a.code and a.check_concurrency < 1:
        raise SystemExit("--check-concurrency는 1 이상이어야 한다")
    try:
        settings = DialogueSettings(a.max_turns, a.after_fix, a.reply_after_last, a.po_transfer)
    except ValueError as e:
        raise SystemExit(str(e)) from e
    kinds = _ids(a.kinds, "종류")
    names = _ids(a.tutors, "튜터")
    llm_specs = [n for n in names if n.startswith(LLM_PREFIX)]
    base_names = [n for n in names if not n.startswith(LLM_PREFIX)]
    bad = [k for k in kinds if k not in KINDS] + [n for n in base_names if n not in BASELINES]
    if bad:
        raise SystemExit(f"모르는 종류나 튜터: {', '.join(bad)}")
    if llm_specs and a.reflector == LABEL_REFLECTOR and any(k != KIND_PROMPT_ONLY for k in kinds):
        raise SystemExit("LLM 튜터의 말에는 라벨이 없다. 장부가 있는 학생과 돌리려면 --reflector로 반영기를 준다")
    extra = _thresholds(a.extra_threshold)
    if a.only_extra and not extra:
        raise SystemExit("--only-extra에는 --extra-threshold가 있어야 한다")
    bank = load_bank()
    fb = full_fb = load_feedback()
    if a.cards:
        cards = _ids(a.cards, "카드")
        missing = [c for c in cards if c not in fb.cards]
        if missing:
            raise SystemExit(f"피드백 말이 없는 카드: {', '.join(missing)}")
        fb = Feedback(fb.ask_again, fb.common, {c: fb.cards[c] for c in cards})
    if a.code:
        from . import code_dialogue as cd
        from . import codecheck as cc
        from . import write as wr
        if KIND_PROMPT_ONLY in kinds:
            raise SystemExit(f"--code는 장부가 있는 종류({', '.join(cd.CODE_KINDS)})만 돈다. --kinds에서 prompt_only를 뺀다")
        w_tasks, w_prompts = wr.load_tasks(), wr.load_prompts()
        no_task = [c for c in fb.cards if c not in w_tasks["by_card"]]
        if a.cards and no_task:
            raise SystemExit(f"작성 과제가 없는 카드는 --code로 돌릴 수 없다: {', '.join(no_task)}")
        fb = Feedback(fb.ask_again, fb.common, {c: v for c, v in fb.cards.items() if c in w_tasks["by_card"]})
        specs = [a.client] + ([a.reflector] if a.reflector != LABEL_REFLECTOR else [])
        for n in llm_specs:
            try:
                specs.append(parse_llm_spec(n)[1])
            except ValueError as e:
                raise SystemExit(str(e)) from e
        cd.check_frozen(specs, w_tasks, w_prompts, cc.compiler_info()["version"])
        if cc.find_nm(cc.find_clang()) is None:
            raise SystemExit("llvm-nm을 찾지 못했다. 기호 검사 없이는 코드를 실행하지 않는다")
        wr.set_check_concurrency(a.check_concurrency)
    scripts = load_scripts()
    lacking = missing_scripts(base_names, list(fb.cards), scripts)
    if lacking:
        raise SystemExit("고친 코드(data/tutor_scripts.json의 fixed_code)가 없어 돌릴 수 없다: "
                         + ", ".join(f"{n}/{c}" for n, c in lacking))
    students = _pick(load_roster(), a.students, lambda s: s.id, "학생")
    if a.tutor_prompts and not llm_specs:
        raise SystemExit("--tutor-prompts는 LLM 튜터(llm:<지시문 이름>:<클라이언트>)를 돌릴 때만 쓴다")
    prompts = load_prompts() if llm_specs and not a.tutor_prompts else None
    if a.tutor_prompts:
        try:
            prompts = load_prompts(a.tutor_prompts)
        except (OSError, ValueError, KeyError) as e:
            raise SystemExit(f"지시문 파일을 읽지 못했다({a.tutor_prompts}): {e!r}") from e
    # 기준 튜터의 고쳐 쓴 말(data/baseline_rewrites.json). 이번 실행의 기준 튜터가 실제로 말하는 것만 쓰고 설정에 해시를 넣는다
    # 피드백 말의 해시처럼 --cards로 줄이기 전의 카드로 정한다(카드를 나눠 돌린 기록을 한 파일에 이어 쓸 수 있게)
    used = {} if a.no_rewrites else rewrites_in_use(base_names, list(full_fb.cards), load_rewrites())
    base_fb = apply_rewrites(fb, used)
    if used:
        print(f"기준 튜터의 고쳐 쓴 말: {json.dumps(used, ensure_ascii=False)}", flush=True)
    tutors: dict = {}
    for n in names:
        if n.startswith(LLM_PREFIX):
            try:
                prompt_name, client_spec = parse_llm_spec(n)
                made = LLMTutor(make_client(client_spec), prompt_name, prompts)
            except ValueError as e:
                raise SystemExit(str(e)) from e
            made = {made.name: made}
        else:
            made = make_tutors([n], base_fb, scripts)
        twice = [k for k in made if k in tutors]
        if twice:
            raise SystemExit(f"같은 튜터가 두 번 있다: {', '.join(twice)}")
        tutors.update(made)
    plan = plan_dialogues(list(tutors), students, bank, fb, kinds, a.reps, extra, base=not a.only_extra)
    if a.limit is not None:
        plan = plan[:a.limit]
    client = make_client(a.client)
    reflector = None if a.reflector == LABEL_REFLECTOR else make_client(a.reflector)
    # 피드백 말의 해시는 --cards로 줄이기 전의 전체로 낸다. 그래야 카드를 나눠 돌린 기록을 한 파일에 이어 쓸 수 있다
    if a.code:
        main_code(a, plan, tutors, fb, scripts, settings, prompts, full_fb, client, reflector, bank, w_tasks, w_prompts,
                  used)
        return
    ctx = DialogueContext(tutors, fb, scripts, reflector, settings, keep_calls=not a.drop_calls,
                          config=with_prompts_file(make_config(full_fb, scripts, settings, prompts, used), a.tutor_prompts))
    check_resume(a.out, ctx.config, same={"client": client.label, "reflector": ctx.reflector_label},
                 allow_mixed=a.allow_mixed)
    print(f"반영기: {ctx.reflector_label}, 설정: {json.dumps(ctx.config, ensure_ascii=False)}", flush=True)
    run_all(plan, client, bank, a.out, concurrency=pick_concurrency(client, a.concurrency),
            run_fn=lambda sp, c, b: run_dialogue(sp, c, b, ctx),
            base_fn=lambda sp, c: base_record(sp, c, ctx))


def main_code(a, plan, tutors, fb, scripts, settings, prompts, full_fb, client, reflector, bank, w_tasks, w_prompts,
              rewrites=None):
    """--code 실행. 튜터·반영기 클라이언트를 입력 크기 가드로 감싸고, 설정에 코드 쓰기 설정을 더한다."""
    import traceback

    from . import code_dialogue as cd
    from . import codecheck as cc
    from . import write as wr
    for t in tutors.values():
        if isinstance(t, LLMTutor):
            t.client = cd.InputGuard(t.client)
    if reflector is not None:
        reflector = cd.InputGuard(reflector)
    code = cd.CodeMode(client, w_tasks, w_prompts, bank.cards)
    for sp in plan:
        k = (sp.tutor, sp.kind, sp.rep)
        code.planned[k] = code.planned.get(k, 0) + 1
    config = cd.code_config(with_prompts_file(make_config(full_fb, scripts, settings, prompts, rewrites), a.tutor_prompts),
                            w_tasks, w_prompts, bank.cards,
                            code.settings, cc.compiler_info())
    ctx = DialogueContext(tutors, fb, scripts, reflector, settings, keep_calls=not a.drop_calls, config=config,
                          code=code)
    check_resume(a.out, ctx.config, same={"client": client.label, "reflector": ctx.reflector_label},
                 allow_mixed=a.allow_mixed)
    print(f"반영기: {ctx.reflector_label}, 설정: {json.dumps(ctx.config, ensure_ascii=False)}", flush=True)

    def one(sp, c, b):
        """대화 하나. 어떤 예외도 밖으로 내지 않고 오류 줄로 돌려준다. 돌려주는 줄은 UTF-8로 쓸 수 있다
        (runner.run_all은 기록 쓰기의 예외를 잡지 않으므로, 쓸 수 없는 글자 하나가 남은 대화를 모두 취소하지 않게 한다)."""
        try:
            rec = wr.clean_strings(run_dialogue(sp, c, b, ctx))
            json.dumps(rec, ensure_ascii=False).encode("utf-8")
            return rec
        except Exception as e:  # noqa: BLE001 — 한 대화의 실패가 전체를 멈추지 않게 한다
            err = base_record_code(sp, c, ctx)
            err["error"] = wr.clean_text(f"{type(e).__name__}: {e}\n{traceback.format_exc()}")
            return err

    run_all(plan, client, bank, a.out, concurrency=pick_concurrency(client, a.concurrency),
            run_fn=one, base_fn=lambda sp, c: base_record_code(sp, c, ctx))


if __name__ == "__main__":
    main()
