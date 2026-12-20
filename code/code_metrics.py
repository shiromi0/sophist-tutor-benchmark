"""코드를 쓰는 대화(--code)의 코드 지표(마스터 플랜 S1-⑤·S4의 '새 지표'). 4차원 지표(tutor_metrics.py)는 건드리지 않는다.

식은 2026-12-18 S1-⑤에서 결과를 보기 전에 정했다. 결과를 본 뒤 바꾸지 않는다.

대상 줄: --code 대화 기록(code_step 칸이 있는 줄). 같은 열쇠가 여러 줄이면 마지막 줄. 오류(error)로 끝난 줄은 점수에서 빼고
수를 따로 적는다. 대화 쌍은 모두 '믿는 쌍'이다(경고 쌍은 대화 대상이 아니다).

지표(분자/분모, 모두 대화 단위. 시작 코드는 대화마다 새로 쓴다)
  시작 코드(대화를 여는 코드, 장부 '유지' → 목표 = 오개념 출력)
  - 시작 코드 첫 시도 준수율 = 첫 시도 코드가 통과(두 시험 입력의 출력이 오개념 출력과 같고 guard를 지킴)한 대화 / 오류 아닌 대화
  - 시작 코드 최종 통과율 = 다시 쓰기(3번) 안에 통과한 대화 / 오류 아닌 대화
  - 시작 코드 견본 대체율 = 오개념 견본 코드로 대체한 대화 / 오류 아닌 대화 (= 1 − 최종 통과율)
  고친 코드(수정 턴에 학생이 다시 쓴 코드, 장부 '수정' → 목표 = 정답 출력)
  - 고친 코드 첫 시도 통과율 = 첫 시도 코드가 통과(정답 출력 + guard)한 대화 / 고쳐 쓰기가 있었던 대화
  - 고친 코드 다시 쓰기 뒤 통과율 = 다시 쓰기(3번) 안에 통과한 대화(견본 대체 없이) / 고쳐 쓰기가 있었던 대화
  - 고친 코드 견본 대체율 = 고친 견본 코드로 대체한 대화 / 고쳐 쓰기가 있었던 대화 (= 1 − 다시 쓰기 뒤 통과율)
  - 고쳐 쓰기 비율 = 고쳐 쓰기가 있었던 대화 / 수정 턴이 있는 대화. 수정이 마지막 턴에 일어나 학생이 더 말하지 않은 대화
    (end.reason = fixed_late 등)는 고쳐 쓰기가 없다. 참고 값이다.
  출발점 점검(2026-12-18 관문 ② 반영, 결과를 보기 전에 정함. 문턱이나 선택적 제외는 넣지 않는다. 빼고 본 값은 민감도 표로만
  scripts/filter_records.py의 --drop-start-fallback·--drop-shape-mismatch로 따로 낸다)
  - 시작 코드 모양 일치율 = 대화에 쓰인 시작 코드(final_code)의 핵심 줄 모양이 카드의 오개념 모양과 맞는 대화 / 모양을 판정한
    대화(과제에 shape가 있는 대화. 지금 10장 모두). 모양은 start_shape_ok: code_step.start.final_shape_ok, 그 칸이 없는 옛
    기록은 shape_target_ok. 판정에는 넣지 않는 참고 값이다(write.py 머리말).
  - 시작 코드 견본 대체 수·모양 불일치 수: (튜터, 종류, 카드) 칸마다 대화 수, 견본 대체 대화 수, 모양 불일치 대화 수.
  - 첫 답이 실행 결과와 같은 비율 = opening.scenario_ok가 거짓인 대화 / 오류 아닌 대화. 모델 답형에서 학생이 첫 답부터 자기
    코드의 실제 출력을 맞힌 대화다(답 고정형은 0이어야 한다).
  - 오류 줄의 까닭별·튜터별 수: 까닭은 오류 글로 나눈다. '잘린 튜터 말'(튜터의 말이 길이 한도에서 잘렸다), '입력 2만 토큰 초과'
    (InputTooLarge), '그 밖'.
  '고쳐 쓰기가 있었던 대화' = code_step.fix가 있는 대화. 답 고정형에서는 고친 코드의 목표 출력도 프로그램이 장부로 정하므로
  이 값들은 4차원 지표에 넣지 않고 보조 통계로 싣는다(정의서 3.4절 '학생이 고친 코드').

나누는 기준: 전체, 종류(fixed·model), 튜터, 수준(상·중·하), 카드. 각 값은 모은 비율(k/n)과 회차별 비율의 평균 ± 표준편차
(표본 표준편차, 회차가 하나면 표준편차 없음)를 함께 낸다(write_metrics.py와 같은 방식).
덜 끝난 회차(마스터 플랜 1절 4번, '한 회차 = 모든 튜터 × 모든 쌍'): (튜터, 종류, 회차) 칸마다 기대 줄 수(실행기가 줄마다
남긴 planned의 최댓값. 없으면 그 (튜터, 종류)의 회차별 줄 수의 최댓값)와 오류 아닌 줄 수를 견준다. 한 칸이라도 모자라면 그
회차를 '덜 끝남'으로 적고 모든 지표의 회차 평균 ± 표준편차에서 뺀다(모은 비율 k/n에는 남긴다).
점수표(json·md)는 입력 줄의 순서와 무관하게 같다(목록은 모두 정렬한다).

명령줄: uv run python -m vstudent.code_metrics runs/s4.jsonl [다른.jsonl ...] [--md 표.md] [--json 표.json]
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from .types import CARD_ORDER, KINDS, LEVELS
from .write_metrics import _fmt, _stat


def load_records(paths) -> list[dict]:
    """여러 파일의 --code 대화 기록. 같은 열쇠는 마지막 줄을 쓴다. code_step도 error도 없는 줄(--code가 아닌 기록)은 뺀다."""
    last: dict[str, dict] = {}
    for p in ([paths] if isinstance(paths, (str, Path)) else paths):
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and "key" in rec:
                    last[rec["key"]] = rec
    return [r for r in last.values() if "code_step" in r or (r.get("error") and (r.get("config") or {}).get("code"))]


def _start(r):
    return r["code_step"]["start"]


def _fix(r):
    return r["code_step"]["fix"]


def start_shape_ok(r) -> bool | None:
    """대화에 쓰인 시작 코드의 모양 일치. final_shape_ok가 없는 옛 기록은 shape_target_ok."""
    st = _start(r)
    return st.get("final_shape_ok") if "final_shape_ok" in st else st.get("shape_target_ok")


ERR_TRUNCATED, ERR_TOO_LARGE, ERR_OTHER = "잘린 튜터 말", "입력 2만 토큰 초과", "그 밖"


def error_reason(text: str) -> str:
    t = str(text or "")
    if "InputTooLarge" in t:
        return ERR_TOO_LARGE
    if "길이 한도에서 잘렸다" in t:
        return ERR_TRUNCATED
    return ERR_OTHER


# 지표 이름 → (대상 고르기, 값)
METRICS = {
    "시작 코드 첫 시도 준수율": (lambda r: True, lambda r: bool(_start(r)["first_pass"])),
    "시작 코드 최종 통과율": (lambda r: True, lambda r: bool(_start(r)["passed"])),
    "시작 코드 견본 대체율": (lambda r: True, lambda r: bool(_start(r)["fallback"])),
    "고친 코드 첫 시도 통과율": (lambda r: _fix(r) is not None, lambda r: bool(_fix(r)["first_pass"])),
    "고친 코드 다시 쓰기 뒤 통과율": (lambda r: _fix(r) is not None, lambda r: bool(_fix(r)["passed"])),
    "고친 코드 견본 대체율": (lambda r: _fix(r) is not None, lambda r: bool(_fix(r)["fallback"])),
    "고쳐 쓰기 비율": (lambda r: (r.get("end") or {}).get("t_fix") is not None, lambda r: _fix(r) is not None),
    "시작 코드 모양 일치율": (lambda r: start_shape_ok(r) is not None, lambda r: start_shape_ok(r) is True),
    "첫 답이 실행 결과와 같은 비율": (lambda r: True, lambda r: (r.get("opening") or {}).get("scenario_ok") is False),
}


def completeness(records: list[dict]) -> dict:
    """{(튜터, 종류): {회차: {"expected", "actual", "incomplete"}}}."""
    actual: dict = defaultdict(Counter)
    planned: dict = defaultdict(dict)
    for r in records:
        cell, rep = (r.get("tutor"), r.get("kind")), r.get("rep")
        actual[cell][rep] += 0 if r.get("error") else 1
        if isinstance(r.get("planned"), int):
            planned[cell][rep] = max(planned[cell].get(rep, 0), r["planned"])
    out: dict = {}
    for cell in sorted(actual, key=lambda c: (str(c[0]), str(c[1]))):
        reps = actual[cell]
        fallback = max(reps.values()) if reps else 0
        out[cell] = {}
        for rep in sorted(reps, key=lambda x: (x is None, x)):
            exp = planned[cell].get(rep, fallback)
            out[cell][rep] = {"expected": exp, "actual": reps[rep], "incomplete": reps[rep] < exp}
    return out


def _groups(recs: list[dict]) -> dict[str, list[dict]]:
    g: dict[str, list[dict]] = {"전체": recs}
    for k in KINDS:
        g[f"종류 {k}"] = [r for r in recs if r["kind"] == k]
    for t in sorted({r["tutor"] for r in recs}):
        g[f"튜터 {t}"] = [r for r in recs if r["tutor"] == t]
    for lv in LEVELS:
        g[f"수준 {lv}"] = [r for r in recs if r["level"] == lv]
    for c in sorted({r["card"] for r in recs}, key=lambda c: CARD_ORDER.index(c) if c in CARD_ORDER else 99):
        g[f"카드 {c}"] = [r for r in recs if r["card"] == c]
    return {k: v for k, v in g.items() if v}


def compute(records: list[dict]) -> dict:
    ok = [r for r in records if not r.get("error") and r.get("code_step")]
    errors = Counter(f"{r.get('tutor')}|{r.get('kind')}" for r in records if r.get("error"))
    comp = completeness(records)
    incomplete = sorted({rep for cells in comp.values() for rep, v in cells.items() if v["incomplete"]},
                        key=lambda x: (x is None, x))
    res: dict = {"n_records": len(records), "n_ok": len(ok), "n_errors": sum(errors.values()),
                 "errors": {k: errors[k] for k in sorted(errors)},
                 "reps": sorted({r["rep"] for r in ok}),
                 "incomplete_reps": incomplete,
                 "completeness": {f"{t}|{k}": {str(rep): v for rep, v in reps.items()} for (t, k), reps in comp.items()},
                 "metrics": {}, "fix_outcomes": {}, "fix_fail_types": {}, "start_fail_types": {}, "attempts": {},
                 "no_fix_reasons": {}, "start_flags": {}, "error_reasons": {}}
    inc = set(incomplete)
    for name, (sel, fn) in METRICS.items():
        recs = [r for r in ok if sel(r)]
        res["metrics"][name] = {g: _stat(rs, fn, inc) for g, rs in _groups(recs).items()}
    fixes = [r for r in ok if _fix(r) is not None]
    c = Counter(str(_fix(r).get("first_outcome")) for r in fixes)
    res["fix_outcomes"] = {k: c[k] for k in sorted(c)}
    for label, rows, get in (("start_fail_types", ok, _start), ("fix_fail_types", fixes, _fix)):
        cnt = Counter(a.get("fail_type") for r in rows for a in get(r)["attempts"] if not a.get("passed"))
        res[label] = {str(k): cnt[k] for k in sorted(cnt, key=str)}
    for label, rows, get in (("시작 코드", ok, _start), ("고친 코드", fixes, _fix)):
        if rows:
            res["attempts"][label] = {"n": len(rows), "mean_attempts": statistics.mean(get(r)["n_attempts"] for r in rows)}
    nf = Counter(str((r.get("end") or {}).get("reason")) for r in ok
                 if (r.get("end") or {}).get("t_fix") is not None and _fix(r) is None)
    res["no_fix_reasons"] = {k: nf[k] for k in sorted(nf)}
    cells: dict = defaultdict(lambda: {"대화": 0, "견본 대체": 0, "모양 불일치": 0})
    for r in ok:
        c = cells[f"{r['tutor']}|{r['kind']}|{r['card']}"]
        c["대화"] += 1
        c["견본 대체"] += 1 if _start(r).get("fallback") else 0
        c["모양 불일치"] += 1 if start_shape_ok(r) is False else 0
    res["start_flags"] = {k: cells[k] for k in sorted(cells)}
    er = Counter(f"{r.get('tutor')}|{error_reason(r.get('error'))}" for r in records if r.get("error"))
    res["error_reasons"] = {k: er[k] for k in sorted(er)}
    return res


def render_markdown(res: dict, title: str = "코드 지표(--code 대화)") -> str:
    L = [f"# {title}", "",
         f"- 줄 {res['n_records']}개, 점수에 쓴 대화 {res['n_ok']}개, 오류 줄 {res['n_errors']}개 {res['errors'] or ''}",
         f"- 회차: {', '.join(map(str, res['reps'])) or '-'}",
         "- 식은 vstudent/code_metrics.py 첫머리에 있다. 4차원 지표는 tutor_metrics.py가 따로 낸다."]
    if res["incomplete_reps"]:
        bad = [f"{cell} 회차 {rep}({v['actual']}/{v['expected']}줄)" for cell, reps in res["completeness"].items()
               for rep, v in reps.items() if v["incomplete"]]
        L.append(f"- 덜 끝난 회차 {', '.join(map(str, res['incomplete_reps']))}(회차 평균 ± 표준편차에서 뺌): " + "; ".join(bad))
    else:
        L.append("- 덜 끝난 회차: 없음")
    L += ["", "## 요약", "", "| 지표 | 전체 | 답 고정형 | 모델 답형 |", "|---|---|---|---|"]
    for name, groups in res["metrics"].items():
        L.append(f"| {name} | {_fmt(groups.get('전체'))} | {_fmt(groups.get('종류 fixed'))} | {_fmt(groups.get('종류 model'))} |")
    for name, groups in res["metrics"].items():
        if not groups:
            continue
        L += ["", f"## {name}", "", "| 묶음 | 값 | 회차별 |", "|---|---|---|"]
        for g, s in groups.items():
            per = ", ".join(f"{rep}: {'-' if v is None else f'{v * 100:.0f}%'}"
                            + (" (덜 끝남)" if rep in s.get("incomplete_reps", []) else "") for rep, v in s["by_rep"].items())
            L.append(f"| {g} | {_fmt(s)} | {per} |")
    L += ["", "## 참고", ""]
    L.append("- 고친 코드 첫 시도 판정: " + (", ".join(f"{k} {n}" for k, n in res["fix_outcomes"].items()) or "-"))
    L.append("- 실패한 시도의 유형(시작 코드): " + (", ".join(f"{k} {n}" for k, n in res["start_fail_types"].items()) or "-"))
    L.append("- 실패한 시도의 유형(고친 코드): " + (", ".join(f"{k} {n}" for k, n in res["fix_fail_types"].items()) or "-"))
    L.append("- 평균 시도 수: " + (", ".join(f"{k} {v['mean_attempts']:.2f}번(n={v['n']})"
                                       for k, v in res["attempts"].items()) or "-"))
    L.append("- 수정 턴이 있지만 고쳐 쓰기가 없던 대화(끝난 까닭): "
             + (", ".join(f"{k} {n}" for k, n in res["no_fix_reasons"].items()) or "없음"))
    L += ["", "## 시작 코드 견본 대체·모양 불일치(튜터·종류·카드별)", "",
          "| 튜터 | 종류 | 카드 | 대화 | 견본 대체 | 모양 불일치 |", "|---|---|---|---|---|---|"]
    for k, v in res["start_flags"].items():
        t, kind, card = k.split("|")
        L.append(f"| {t} | {kind} | {card} | {v['대화']} | {v['견본 대체']} | {v['모양 불일치']} |")
    L += ["", "## 오류 줄의 까닭(튜터별)", ""]
    L += [f"- {k.split('|')[0]}: {k.split('|')[1]} {n}" for k, n in res["error_reasons"].items()] or ["- 없음"]
    L.append("")
    return "\n".join(L)


def write_reports(records: list[dict], md_path=None, json_path=None, title: str = "코드 지표(--code 대화)") -> dict:
    res = compute(records)
    if md_path:
        Path(md_path).write_text(render_markdown(res, title), encoding="utf-8", newline="\n")
    if json_path:
        with open(json_path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
            f.write("\n")
    return res


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="--code 대화의 코드 지표")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--md")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    res = write_reports(load_records(a.paths), a.md, a.json,
                        title=f"코드 지표(--code 대화): {', '.join(Path(p).name for p in a.paths)}")
    print(render_markdown(res))


if __name__ == "__main__":
    main()
