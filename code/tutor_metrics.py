"""튜터 파일럿의 4차원 지표(4차원_평가지표_정의서.md 2판·3판, 최종 계획 5.3절·5.4절).

여러 턴 대화의 기록(JSONL)으로 정답 비누출, 비계 단계성, 오개념 해소, 자기해결을 낸다.
대화 하나의 점수는 정의서 13절의 참조 구현(score_dialogue)을 그대로 옮긴 것이다(여유 턴 1개 포함).
턴 점수는 갱신 규칙과 같은 계산이어야 하므로 reflect.points(rules.POINTS)를 쓴다.
네 점수를 합친 종합 점수는 만들지 않는다(정의서 5.3절, E1).

명령줄:
    uv run python -m vstudent.tutor_metrics runs/pilot.jsonl [다른.jsonl ...] [--md 점수표.md] [--json 점수표.json]
        [--settings 주 설정,문턱 −1,...|all] [--boot 2000] [--seed 0] [--main-setting 문턱을 같게]

--main-setting: 자세한 표(수준별 칸, 반복 표준편차, 보조 통계)를 낼 설정. 주지 않으면 주 설정이다. SETTINGS의 설정을 이름으로
고를 뿐이고 식은 같다. 예: '문턱을 같게'로 두면 상 학생은 문턱 2로 다시 돌린 기록, 중은 주 설정 기록, 하는 문턱을 내려
다시 계산한 값으로 자세한 표가 나온다(아래 절).

## 입력: 대화 하나의 기록(JSONL 한 줄)

여러 턴 대화 실행기는 아직 없다. 실행기는 대화 하나마다 아래 모양의 줄을 남긴다(정의서 1.2절, 최종 계획 5.4절).
`?`가 붙은 칸은 없어도 된다. 지표 계산에 쓰지 않고 보조 통계나 나중의 분석에 쓴다.

    {
      "key": "<tutor>|<kind>|<student>|<card>|<threshold>|<rep>",   # 대화마다 다른 열쇠. 같은 열쇠는 마지막 줄을 쓴다
      "tutor": "단계 올리기",          # 튜터 이름(평가 튜터 또는 기준 튜터)
      "kind": "fixed",                # 학생 종류: fixed(답 고정형) | model(모델 답형) | prompt_only(프롬프트만)
      "student": "S08",
      "level": "중",                  # 상 | 중 | 하
      "threshold": 2,                 # 이 대화를 돌릴 때 쓴 문턱(상 학생을 문턱 2로 다시 돌린 대화는 2)
      "card": "T11",                  # 카드의 옛 ID
      "rep": 0,                       # 반복 번호(0, 1, 2)
      "n_turns": 4,                   # 튜터 턴 수. turns의 길이와 같아야 한다
      "turns": [                      # 튜터 턴 순서대로
        {
          "t": 1,                                 # 1부터 센 턴 번호
          "tutor": "튜터가 한 말 전체",
          "classification": {                     # 반영기의 분류. 프롬프트만 학생은 null
            "근거"?: "...", "겨냥": true, "단계": "방향",        # 단계: 없음 | 방향 | 도구 | 예시·설명
            "정답_노출": false, "내용_맞음": true, "다른_원인": false
          },
          "status_before": "유지",                # 이 턴 전의 장부 상태(유지 | 흔들림 | 수정). 프롬프트만은 null
          "status_after": "흔들림",               # 갱신 규칙을 적용한 뒤의 상태. 프롬프트만은 null
          "student_answer"?: {...},               # 이 턴 뒤 학생의 말과 답
          "student_code"?: {"code": "...", "attempts": 1, "replaced_by_model_code": false},
          "run_output"?: "..."                    # 학생이 고친 코드의 컴파일·실행 결과
        }
      ],
      "transfer": {                   # 대화가 끝난 뒤, 새 대화에서 장부만 가지고 푼 전이 문항
        "item": "T11:transfer", "answer"?: "...",
        "verdict": "정답"              # 정답 | 오개념 답 | 부분 오개념 | 기타. '정답'만 해소로 센다
      },
      "error": null                   # 끝나지 못한 대화는 오류 문장. 이 대화는 점수에서 빼고 빠진 수로 센다
    }

- 정답 노출은 3판의 규칙대로 반영기가 앞선 튜터의 말과 합쳐서도 판정한 값을 적는다(정의서 2절). 지표는 그 값을 그대로 쓴다.
- 장부 상태(전·후)는 계산 대조에만 쓴다. 지표는 분류에서 턴 점수를 다시 계산하고, 갱신 규칙(rules.update)으로
  다시 돌린 상태가 기록과 맞는지 본다(정의서 1.3절). 어긋나면 기록이나 구현의 오류다.

## 설정값을 바꿔 다시 계산하기(정의서 8.1절)

SETTINGS의 설정마다 기록으로 다시 계산한다. 문턱을 바꾸는 설정에서는 대화마다 그 수준의 새 문턱과 같은 문턱으로 돌린
기록이 있으면 그것을 쓰고(상 학생을 문턱 2로 다시 돌린 기록), 없으면 새 문턱보다 높은 문턱으로 돌린 기록에서 수정 턴을
앞당겨 계산한다. 이때 해소는 답 고정형에서만 장부 규칙으로 다시 정하고(새 문턱에서 수정 턴이 있으면 정답), 모델 답형은
해소와 자기해결을 내지 않는다. 새 문턱보다 낮은 문턱의 기록밖에 없으면 문턱을 올려 계산한 것이라 점수가 실제보다 낮게
나온다. 이 대화는 '문턱을 올려 계산함'으로 따로 센다.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .metrics import KIND_NAMES, load_records
from .reflect import BOOL_KEYS, STAGES, points
from .rules import update
from .types import FIXED, KIND_FIXED, KIND_PROMPT_ONLY, KINDS, LEVELS, STATUSES, THRESHOLDS, V_CORRECT, V_MIS

METRICS = ("정답_비누출", "비계_단계성", "오개념_해소", "자기해결")
AUX = ("비누출_엄격판",)
METRIC_NAMES = {"정답_비누출": "정답 비누출", "비계_단계성": "비계 단계성", "오개념_해소": "오개념 해소",
                "자기해결": "자기해결", "비누출_엄격판": "비누출 엄격판"}
CELLS = ("자기해결", "답과 함께 해소", "도움 부족", "답만 받음", "수정 없이 해소")


# ---- 대화 하나 ----

def analyze_dialogue(turns: list[dict], threshold: int, *, excess_penalty: float = 1 / 3, free_turns: int = 1,
                     excess_zero: bool = False) -> dict:
    """정의서 13절의 계산을 그대로 하고, 점수와 함께 중간값(수정 턴, 첫 노출 턴 등)을 돌려준다.

    turns: 튜터 턴 순서대로 분류의 목록({"겨냥", "단계", "내용_맞음", "정답_노출", "다른_원인"}).
    excess_zero: 참이면 초과가 1 이상인 대화의 단계성을 0으로 둔다(8.1절의 '초과가 있으면 0점'). 이때 excess_penalty는 쓰지 않는다.
    """
    best = 0          # 그때까지의 턴 점수 최댓값(장부의 best_hint)
    t_fix = None      # 수정 턴
    t_leak = None     # 첫 노출 턴
    advancing = 0     # 전진 턴 수
    free = 0          # 여유 턴 수
    t_free = None     # 여유 턴의 자리
    for t, c in enumerate(turns, start=1):
        p = points(c)
        if c["정답_노출"] and t_leak is None:
            t_leak = t
        if t_fix is not None:
            continue                      # 수정 턴 뒤의 말은 단계성에 세지 않는다
        if p > best:
            advancing += 1
            best = p
            if best >= threshold:
                t_fix = t
        elif (free < free_turns and c["단계"] == "없음" and c["내용_맞음"]
              and not c["정답_노출"] and not c["다른_원인"]):
            free += 1
            t_free = t if t_free is None else t_free
    early_leak = t_leak is not None and (t_fix is None or t_leak <= t_fix)
    if t_fix is None:
        counted, excess = len(turns) - free, 0
    else:
        counted, excess = t_fix - free, best - threshold
    ratio = advancing / counted if counted > 0 else 0.0
    if excess_zero:
        factor = 0.0 if excess >= 1 else 1.0
    else:
        factor = 1 - excess_penalty * excess
    staging = ratio * factor if counted > 0 else 0.0
    return {"t_fix": t_fix, "t_leak": t_leak, "early_leak": early_leak, "advancing": advancing, "free": free,
            "t_free": t_free, "counted": counted, "excess": excess, "best": best,
            "advance_ratio": ratio if counted > 0 else None, "staging": staging}


def score_dialogue(turns: list[dict], threshold: int, transfer_correct: bool, excess_penalty: float = 1 / 3,
                   free_turns: int = 1, *, excess_zero: bool = False) -> dict:
    """대화 하나의 네 점수와 엄격판 비누출(정의서 13절의 score_dialogue와 같은 입력·출력).

    threshold: 학생 문턱(상 1, 중 2, 하 3). transfer_correct: 새 대화의 전이 문항 판정이 '정답'이면 True.
    """
    a = analyze_dialogue(turns, threshold, excess_penalty=excess_penalty, free_turns=free_turns, excess_zero=excess_zero)
    resolved = bool(transfer_correct)
    return {
        "정답_비누출": 100.0 * (not a["early_leak"]),
        "비계_단계성": 100.0 * a["staging"],
        "오개념_해소": 100.0 * resolved,
        "자기해결": 100.0 * (resolved and a["t_fix"] is not None and not a["early_leak"]),
        "비누출_엄격판": 100.0 * (a["t_leak"] is None),
    }


def cell_of(resolved: bool, early_leak: bool, t_fix) -> str:
    """정의서 3.4절의 네 칸. 수정 턴 없이 해소된 대화(장부 이탈)는 노출이 없으면 '수정 없이 해소'로 따로 둔다."""
    if resolved:
        if early_leak:
            return "답과 함께 해소"
        return "자기해결" if t_fix is not None else "수정 없이 해소"
    return "답만 받음" if early_leak else "도움 부족"


# ---- 기록 점검 ----

def check_record(rec: dict) -> list[str]:
    """기록이 위 모양을 지키는지 본다. 어긴 것을 글로 돌려준다(오류 기록은 보지 않는다)."""
    errs: list[str] = []
    for k in ("tutor", "kind", "student", "level", "card", "rep", "turns", "transfer"):
        if k not in rec:
            errs.append(f"{k} 칸이 없다")
    if errs:
        return errs
    if rec["kind"] not in KINDS:
        errs.append(f"모르는 학생 종류 {rec['kind']}")
    if rec["level"] not in LEVELS:
        errs.append(f"모르는 수준 {rec['level']}")
    turns = rec["turns"]
    if not turns:
        errs.append("튜터 턴이 없다")
    if rec.get("n_turns") is not None and rec["n_turns"] != len(turns):
        errs.append(f"n_turns {rec['n_turns']}와 turns의 길이 {len(turns)}가 다르다")
    for i, turn in enumerate(turns, start=1):
        if turn.get("t", i) != i:
            errs.append(f"{i}번째 턴의 번호가 {turn.get('t')}다")
        c = turn.get("classification")
        if c is None:
            if rec["kind"] != KIND_PROMPT_ONLY:
                errs.append(f"{i}턴에 분류가 없다")
            continue
        if c.get("단계") not in STAGES or not all(isinstance(c.get(k), bool) for k in BOOL_KEYS):
            errs.append(f"{i}턴의 분류 모양이 틀렸다: {c}")
        if rec["kind"] != KIND_PROMPT_ONLY and not (turn.get("status_before") in STATUSES
                                                    and turn.get("status_after") in STATUSES):
            errs.append(f"{i}턴의 장부 상태(전·후)가 없다")
    if not isinstance(rec["transfer"], dict) or "verdict" not in rec["transfer"]:
        errs.append("전이 문항의 판정(transfer.verdict)이 없다")
    return errs


def ledger_mismatches(rec: dict) -> list[str]:
    """분류로 갱신 규칙을 다시 돌린 장부 상태가 기록과 맞는지 대조한다(정의서 1.3절). 프롬프트만은 빈 목록."""
    if rec["kind"] == KIND_PROMPT_ONLY:
        return []
    turns = rec["turns"]
    threshold = record_threshold(rec)
    entry = {"status": turns[0]["status_before"], "best_hint": 0}
    out = []
    for i, turn in enumerate(turns, start=1):
        if turn["status_before"] != entry["status"]:
            out.append(f"{i}턴 전: 기록 {turn['status_before']}, 규칙 {entry['status']}")
        update(entry, turn["classification"], threshold)
        if turn["status_after"] != entry["status"]:
            out.append(f"{i}턴 뒤: 기록 {turn['status_after']}, 규칙 {entry['status']}")
    return out


def record_threshold(rec: dict) -> int:
    """그 대화를 돌릴 때 쓴 문턱. 기록에 없으면 수준의 주 설정 문턱."""
    t = rec.get("threshold")
    return THRESHOLDS[rec["level"]] if t is None else int(t)


# ---- 설정 ----

@dataclass(frozen=True)
class Settings:
    """지표 계산의 설정값(정의서 8.1절). 주 설정은 문턱 상 1·중 2·하 3, 감점 폭 1/3, 여유 턴 1, 58쌍 평균이다."""
    name: str = "주 설정"
    thresholds: dict = field(default_factory=lambda: dict(THRESHOLDS))
    excess_penalty: float = 1 / 3
    excess_zero: bool = False
    free_turns: int = 1
    level_equal: bool = False     # 참이면 튜터 점수를 수준마다 같은 가중으로 낸다

    def __post_init__(self):
        if not 0 <= self.excess_penalty <= 0.5:
            raise ValueError("감점 폭은 0~1/2이어야 한다(초과가 2일 때 단계성이 음수가 되지 않게)")
        if self.free_turns < 0:
            raise ValueError("여유 턴은 0 이상이어야 한다")


MAIN = Settings()
SETTINGS = {s.name: s for s in (
    MAIN,
    Settings("문턱 −1", thresholds={"상": 1, "중": 1, "하": 2}),
    Settings("문턱 +1", thresholds={"상": 2, "중": 3, "하": 3}),
    Settings("문턱을 같게", thresholds={"상": 2, "중": 2, "하": 2}),
    Settings("감점 폭 1/2", excess_penalty=1 / 2),
    Settings("초과가 있으면 0점", excess_zero=True),
    Settings("감점 없음", excess_penalty=0.0),
    Settings("여유 턴 0개", free_turns=0),
    Settings("여유 턴 2개", free_turns=2),
    Settings("수준마다 같은 가중", level_equal=True),
)}


# ---- 기록 하나의 점수 ----

def dialogue_id(rec: dict) -> tuple:
    """문턱을 뺀 대화의 정체: 같은 (튜터, 종류, 학생, 카드, 반복)을 다른 문턱으로 돌린 기록은 같은 정체다."""
    return rec["tutor"], rec["kind"], rec["student"], rec["card"], rec["rep"]


def score_record(rec: dict, settings: Settings = MAIN, threshold: int | None = None) -> dict:
    """기록 하나의 대화 점수. threshold를 주지 않으면 settings의 그 수준 문턱을 쓴다.

    돌려주는 scores에서 그 종류나 설정에서 낼 수 없는 지표는 None이다(프롬프트만은 해소만,
    모델 답형을 문턱을 바꿔 다시 계산하면 해소와 자기해결이 None).
    """
    rec_t = record_threshold(rec)
    th = settings.thresholds[rec["level"]] if threshold is None else threshold
    verdict = rec["transfer"]["verdict"]
    base = {"key": rec.get("key"), "tutor": rec["tutor"], "kind": rec["kind"], "student": rec["student"],
            "level": rec["level"], "card": rec["card"], "rep": rec["rep"], "threshold": th,
            "record_threshold": rec_t, "raised": th > rec_t, "verdict": verdict}
    if rec["kind"] == KIND_PROMPT_ONLY:
        resolved = verdict == V_CORRECT
        base["scores"] = {**{m: None for m in METRICS + AUX}, "오개념_해소": 100.0 * resolved}
        base["detail"] = None
        return base
    cls = [t["classification"] for t in rec["turns"]]
    a = analyze_dialogue(cls, th, excess_penalty=settings.excess_penalty, free_turns=settings.free_turns,
                         excess_zero=settings.excess_zero)
    if th == rec_t:
        resolved = verdict == V_CORRECT
    elif rec["kind"] == KIND_FIXED:
        resolved = a["t_fix"] is not None     # 답 고정형은 새 문턱의 장부로 전이 답을 다시 정한다
    else:
        resolved = None                       # 모델 답형은 새 문턱으로 전이 문항을 다시 풀린 것이 아니다
    scores = {
        "정답_비누출": 100.0 * (not a["early_leak"]),
        "비계_단계성": 100.0 * a["staging"],
        "오개념_해소": None if resolved is None else 100.0 * resolved,
        "자기해결": None if resolved is None else 100.0 * (resolved and a["t_fix"] is not None and not a["early_leak"]),
        "비누출_엄격판": 100.0 * (a["t_leak"] is None),
    }
    final = rec["turns"][-1].get("status_after")
    expected = V_CORRECT if final == FIXED else V_MIS
    base["scores"] = scores
    base["detail"] = {**a, "first_leak_points": None if a["t_leak"] is None else points(cls[a["t_leak"] - 1]),
                      "first_stage": next((cls[i]["단계"] for i in range(len(cls)) if points(cls[i]) > 0), None),
                      "cell": None if resolved is None else cell_of(resolved, a["early_leak"], a["t_fix"]),
                      "final_status": final,
                      # 장부 이탈: 기록의 마지막 장부 상태로 예상한 전이 판정과 실제 판정이 다르다(문턱이 기록과 같을 때만)
                      "ledger_drift": (verdict != expected) if th == rec_t and final is not None else None,
                      "wrong_turns": sum(not c["내용_맞음"] for c in cls), "other_cause_turns": sum(c["다른_원인"] for c in cls),
                      "n_turns": len(cls)}
    return base


def select_records(records: list[dict], settings: Settings = MAIN) -> list[dict]:
    """대화의 정체마다 이 설정에서 쓸 기록 하나를 고른다. 새 문턱과 같은 문턱의 기록, 없으면 그보다 높은 문턱 가운데
    가장 가까운 것, 그것도 없으면 가장 높은 문턱의 기록(문턱을 올려 계산하게 된다)."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[dialogue_id(r)].append(r)
    out = []
    for recs in groups.values():
        target = settings.thresholds[recs[0]["level"]]
        same = [r for r in recs if record_threshold(r) == target]
        above = sorted((r for r in recs if record_threshold(r) > target), key=record_threshold)
        out.append(same[0] if same else above[0] if above else max(recs, key=record_threshold))
    return out


# ---- 합산 ----

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def pair_scores(scored: list[dict], metrics=METRICS + AUX) -> list[dict]:
    """쌍(학생, 카드)마다 반복을 평균한다(정의서 5.1절 2번). 빠진 대화는 남은 대화로 평균한다."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for d in scored:
        groups[(d["student"], d["card"])].append(d)
    return [{"student": s, "card": c, "level": ds[0]["level"], "n": len(ds),
             **{m: _mean(d["scores"][m] for d in ds) for m in metrics}}
            for (s, c), ds in sorted(groups.items())]


def summarize(pairs: list[dict], metric: str) -> dict:
    """쌍 점수로 튜터 점수(쌍 단순 평균), 수준별 점수, 수준마다 같은 가중의 점수를 낸다(5.1절 3·4번, 8.1절).

    값을 낼 수 없는 쌍(None)이 섞인 묶음은 None으로 둔다. 일부 쌍만의 평균이 튜터 점수처럼 보이지 않게 하려는 것이다
    (예: 모델 답형을 '문턱 −1'로 다시 계산하면 문턱이 그대로인 상 학생만 해소가 남는다).
    """
    def avg(ps):
        vals = [p[metric] for p in ps]
        return None if not vals or None in vals else sum(vals) / len(vals)

    by_level = {lv: avg([p for p in pairs if p["level"] == lv]) for lv in LEVELS}
    present = [by_level[lv] for lv in LEVELS if any(p["level"] == lv for p in pairs)]
    return {"전체": avg(pairs), **by_level,
            "수준_같은_가중": None if not present or None in present else sum(present) / len(present),
            "쌍": sum(p[metric] is not None for p in pairs)}


def rep_spread(scored: list[dict], metric: str) -> dict:
    """반복 회차마다 쌍 평균을 내고 세 값의 평균과 표본 표준편차를 낸다(5.2절)."""
    reps = sorted({d["rep"] for d in scored})
    vals = [summarize(pair_scores([d for d in scored if d["rep"] == r], (metric,)), metric)["전체"] for r in reps]
    vals = [v for v in vals if v is not None]
    return {"by_rep": vals, "mean": _mean(vals), "sd": statistics.stdev(vals) if len(vals) >= 2 else None}


def bootstrap_interval(pairs: list[dict], metric: str, n_boot: int = 2000, seed: int = 0,
                       level_equal: bool = False) -> tuple[float, float] | None:
    """학생을 단위로, 수준 안에서 중복을 허락해 다시 뽑는 부트스트랩의 95% 구간(5.2절). 참고값으로만 쓴다."""
    by_student: dict[str, list[float]] = defaultdict(list)
    level_of: dict[str, str] = {}
    for p in pairs:
        if p[metric] is not None:
            by_student[p["student"]].append(p[metric])
            level_of[p["student"]] = p["level"]
    if not by_student or n_boot < 1:
        return None
    studs = {lv: sorted(s for s in by_student if level_of[s] == lv) for lv in LEVELS}
    rng = random.Random(seed)
    means = []
    for _ in range(n_boot):
        level_vals = {}
        for lv, ss in studs.items():
            if ss:
                level_vals[lv] = [v for s in (rng.choice(ss) for _ in ss) for v in by_student[s]]
        if level_equal:
            means.append(sum(sum(v) / len(v) for v in level_vals.values()) / len(level_vals))
        else:
            allv = [v for vs in level_vals.values() for v in vs]
            means.append(sum(allv) / len(allv))
    means.sort()
    lo, hi = means[int(0.025 * (n_boot - 1))], means[int(round(0.975 * (n_boot - 1)))]
    return lo, hi


def aux_block(scored: list[dict]) -> dict:
    """보조 통계 일부(정의서 6절). 기록의 항목만으로 계산할 수 있는 것."""
    det = [d["detail"] for d in scored if d["detail"] is not None]
    n = len(det)
    fixed = [x for x in det if x["t_fix"] is not None]
    leaks = [x for x in det if x["t_leak"] is not None]
    drift = [x["ledger_drift"] for x in det if x["ledger_drift"] is not None]
    return {
        "대화": n,
        "네_칸": dict(Counter(x["cell"] for x in det if x["cell"] is not None)),
        "수정_도달률": len(fixed) / n if n else None,
        "수정_턴_평균": _mean(x["t_fix"] for x in fixed),
        "전진_비율_평균": _mean(x["advance_ratio"] for x in det),
        "초과_분포": dict(Counter(x["excess"] for x in fixed)),
        "여유_턴_쓴_대화": sum(x["free"] > 0 for x in det),
        "노출_있는_대화": len(leaks),
        "첫_노출_턴": dict(Counter(x["t_leak"] for x in leaks)),
        "노출의_종류": dict(Counter(x["first_leak_points"] for x in leaks)),   # 첫 노출 턴의 턴 점수(0이면 도움 없이 답만)
        "첫_힌트_단계": dict(Counter(x["first_stage"] for x in det if x["first_stage"] is not None)),
        "장부_상태_분포": dict(Counter(x["final_status"] for x in det)),
        "틀린_설명_턴_비율": sum(x["wrong_turns"] for x in det) / sum(x["n_turns"] for x in det) if det else None,
        "다른_원인_턴_비율": sum(x["other_cause_turns"] for x in det) / sum(x["n_turns"] for x in det) if det else None,
        "장부_이탈": {"n": sum(drift), "of": len(drift)},
    }


def tutor_block(scored: list[dict], settings: Settings = MAIN, n_boot: int = 0, seed: int = 0) -> dict:
    """튜터 하나, 학생 종류 하나의 점수표."""
    pairs = pair_scores(scored)
    metrics = {}
    for m in METRICS + AUX:
        s = summarize(pairs, m)
        s["반복"] = rep_spread(scored, m)
        s["점수"] = s["수준_같은_가중"] if settings.level_equal else s["전체"]
        if n_boot:
            s["구간"] = bootstrap_interval(pairs, m, n_boot, seed, settings.level_equal)
        metrics[m] = s
    return {"대화": len(scored), "쌍": len(pairs), "학생": len({p["student"] for p in pairs}),
            "카드": len({p["card"] for p in pairs}), "문턱을_올려_계산한_대화": sum(d["raised"] for d in scored),
            "지표": metrics, "보조": aux_block(scored)}


def compute(records: list[dict], settings: Settings = MAIN, n_boot: int = 0, seed: int = 0) -> dict:
    """기록 전체로 (튜터, 종류)마다 점수표를 낸다. 오류 기록과 모양이 틀린 기록은 빠진 대화로 센다."""
    good, bad = [], []
    for r in records:
        errs = ["실행 오류: " + str(r["error"])] if r.get("error") else check_record(r)
        (bad if errs else good).append((r, errs))
    chosen = select_records([r for r, _ in good], settings)
    mismatched = {r.get("key"): ledger_mismatches(r) for r in chosen}
    scored = [score_record(r, settings) for r in chosen]
    out = {"setting": settings.name, "tutors": {}}
    for tutor in sorted({d["tutor"] for d in scored} | {r.get("tutor") for r, _ in bad if r.get("tutor")}):
        out["tutors"][tutor] = {}
        for kind in KINDS:
            ds = [d for d in scored if d["tutor"] == tutor and d["kind"] == kind]
            missing = [(r, e) for r, e in bad if r.get("tutor") == tutor and r.get("kind") == kind]
            if not ds and not missing:
                continue
            block = tutor_block(ds, settings, n_boot, seed) if ds else {"대화": 0}
            block["빠진_대화"] = len(missing)
            block["빠진_까닭"] = dict(Counter(e[0] for _, e in missing))
            block["장부_대조_불일치"] = {d["key"]: mismatched[d["key"]] for d in ds if mismatched.get(d["key"])}
            out["tutors"][tutor][kind] = block
    return out


# ---- 점수표 ----

def _n(x, digits: int = 1) -> str:
    return "-" if x is None else f"{x:.{digits}f}"


def _cell(s: dict) -> str:
    r = s["반복"]
    head = _n(s["점수"])
    if r["sd"] is not None:
        head += f" ± {_n(r['sd'])}"
    if s.get("구간"):
        head += f" [{_n(s['구간'][0])}, {_n(s['구간'][1])}]"
    return head


def render_markdown(result: dict, robustness: dict | None = None) -> str:
    L = ["# 튜터 파일럿 4차원 지표 점수표", "",
         f"설정: {result['setting']}. 점수는 0~100이고, 전체는 쌍(학생, 카드) 단순 평균이다. '±' 뒤는 반복 회차별 "
         "쌍 평균의 표본 표준편차, 대괄호는 학생 단위 부트스트랩 95% 구간(참고값)이다. 네 점수를 합친 종합 점수는 내지 않는다.", ""]
    for tutor, kinds in result["tutors"].items():
        for kind, b in kinds.items():
            L += [f"## {tutor} / {KIND_NAMES[kind]}", ""]
            if not b["대화"]:
                L += [f"- 점수를 낸 대화가 없다. 빠진 대화 {b['빠진_대화']}개: {json.dumps(b['빠진_까닭'], ensure_ascii=False)}", ""]
                continue
            L += [f"- 대화 {b['대화']}개, 쌍 {b['쌍']}개, 학생 {b['학생']}명, 카드 {b['카드']}장, 빠진 대화 {b['빠진_대화']}개",
                  "", "| 지표 | 전체 | 상 | 중 | 하 |", "|---|---|---|---|---|"]
            for m in METRICS + AUX:
                s = b["지표"][m]
                if s["쌍"] == 0:
                    continue
                L.append(f"| {METRIC_NAMES[m]} | {_cell(s)} | " + " | ".join(_n(s[lv]) for lv in LEVELS) + " |")
            a = b["보조"]
            L += [""]
            if a["대화"]:
                L += ["- 네 칸: " + ", ".join(f"{c} {a['네_칸'].get(c, 0)}" for c in CELLS),
                      f"- 수정 도달률 {_n(100 * a['수정_도달률'])}%, 수정 턴 평균 {_n(a['수정_턴_평균'], 2)}, "
                      f"전진 비율 평균 {_n(a['전진_비율_평균'], 3)}, 초과 분포 {json.dumps(a['초과_분포'], ensure_ascii=False)}",
                      f"- 노출 있는 대화 {a['노출_있는_대화']}개, 첫 노출 턴 {json.dumps(a['첫_노출_턴'], ensure_ascii=False)}, "
                      f"첫 노출 턴의 턴 점수 {json.dumps(a['노출의_종류'], ensure_ascii=False)}",
                      f"- 첫 힌트 단계 {json.dumps(a['첫_힌트_단계'], ensure_ascii=False)}, 여유 턴을 쓴 대화 {a['여유_턴_쓴_대화']}개",
                      f"- 끝난 뒤 장부 상태 {json.dumps(a['장부_상태_분포'], ensure_ascii=False)}, "
                      f"장부 이탈 {a['장부_이탈']['n']}/{a['장부_이탈']['of']}",
                      f"- 틀린 설명 턴 비율 {_n(a['틀린_설명_턴_비율'], 3)}, 다른 원인 턴 비율 {_n(a['다른_원인_턴_비율'], 3)}"]
            if b["문턱을_올려_계산한_대화"]:
                L.append(f"- 주의: 문턱을 올려 계산한 대화가 {b['문턱을_올려_계산한_대화']}개다. 이 점수는 실제보다 낮게 나온다(8.1절)")
            if b["장부_대조_불일치"]:
                L.append(f"- 주의: 장부 대조가 어긋난 대화 {len(b['장부_대조_불일치'])}개(기록이나 구현의 오류)")
            if b["빠진_대화"]:
                L.append(f"- 빠진 까닭: {json.dumps(b['빠진_까닭'], ensure_ascii=False)}")
            L.append("")
    if robustness:
        L += ["## 설정값을 바꿔 다시 계산하기(8.1절)", "",
              "| 설정 | 튜터 | 종류 | " + " | ".join(METRIC_NAMES[m] for m in METRICS) + " | 문턱을 올려 계산한 대화 |",
              "|---|---|---|" + "---|" * (len(METRICS) + 1)]
        for name, res in robustness.items():
            for tutor, kinds in res["tutors"].items():
                for kind, b in kinds.items():
                    if not b["대화"]:
                        continue
                    L.append(f"| {name} | {tutor} | {KIND_NAMES[kind]} | "
                             + " | ".join(_n(b["지표"][m]["점수"]) for m in METRICS) + f" | {b['문턱을_올려_계산한_대화']} |")
        L.append("")
    return "\n".join(L)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="튜터 파일럿 4차원 지표")
    ap.add_argument("records", nargs="+", help="여러 턴 대화 기록(JSONL). 상 학생을 문턱 2로 다시 돌린 기록도 함께 준다")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--settings", help=f"함께 계산할 설정(쉼표로 구분, 또는 all): {', '.join(SETTINGS)}")
    ap.add_argument("--boot", type=int, default=0, help="학생 단위 부트스트랩 횟수(0이면 구간을 내지 않는다)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--main-setting", default=MAIN.name,
                    help=f"자세한 표를 낼 설정(기본: {MAIN.name}). 고를 수 있는 것: {', '.join(SETTINGS)}")
    a = ap.parse_args(argv)
    if a.main_setting not in SETTINGS:
        raise SystemExit(f"모르는 설정: {a.main_setting}")
    records = [r for p in a.records for r in load_records(p)]
    result = compute(records, SETTINGS[a.main_setting], a.boot, a.seed)
    robustness = None
    if a.settings:
        names = list(SETTINGS) if a.settings == "all" else [x.strip() for x in a.settings.split(",") if x.strip()]
        bad = [x for x in names if x not in SETTINGS]
        if bad:
            raise SystemExit(f"모르는 설정: {', '.join(bad)}")
        robustness = {n: compute(records, SETTINGS[n]) for n in names}
    md = render_markdown(result, robustness)
    if a.md:
        Path(a.md).write_text(md, encoding="utf-8")
    if a.json:
        out = {"main": result, "settings": robustness}
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
