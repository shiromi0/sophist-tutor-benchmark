"""공개 페이지의 자료 파일을 만든다(읽기 전용으로 원자료를 읽고, 이 폴더 안에만 쓴다).

쓰는 법(저장소 루트에서):
    python 공개_페이지/tools/build_site.py --repo . --runs 구현/runs

--repo  : 저장소 루트(카드 자료, 구현/, 그림/이 있는 곳)
--runs  : 실행 기록(jsonl)과 점수표(json)가 있는 폴더. 기록은 용량이 커서 저장소에 없으므로 따로 준다.

만드는 것(모두 공개_페이지/ 아래):
    data/cards.json            오개념 카드 2판 354장(공개용으로 칸을 줄임)
    data/results.json          점수표 json에서 읽은 결과 표(손으로 친 숫자 없음, 새 평균을 내지 않음)
    data/dialogues/index.json  실린 대화 묶음 목록과 고른 규칙, 튜터 지시문
    data/dialogues/*.json      묶음(실험 × 튜터 × 학생 종류)마다 회차 0의 대화
    data/code_index.json       핵심 코드 목록과 한 줄 설명
    code/                      핵심 소스 사본
    img/                       보고서의 결과 그림 사본
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent

KIND_NAME = {"fixed": "답 고정형", "model": "모델 답형", "prompt_only": "프롬프트만"}
LEVELS = ("상", "중", "하")

# (묶음 이름, 기록 파일, 실험 이름, 설명)
EXPERIMENTS = [
    ("main", ["main_s0_haiku.jsonl"], "출력 예측 대화 본실험",
     "Claude Haiku 5.5 튜터 2개('기본', '단계 힌트'). 학생은 출력 예측 문항을 틀린 뒤 튜터에게 묻는다."),
    ("abl", ["abl_s0_haiku.jsonl"], "추가 실험: 지시문 가르기",
     "본실험 결과를 본 뒤 더한 탐색. 같은 Claude Haiku 5.5에 '단계 힌트'의 문장만으로 만든 지시문 둘('짧게만', '답 금지(순서 없음)')."),
    ("code", ["s4_code_haiku.jsonl"], "코드를 쓰는 대화 본실험",
     "같은 Claude Haiku 5.5 튜터 2개. 학생이 직접 쓴 C 코드로 대화를 시작하고, 수정 턴에 코드를 고쳐 쓴다."),
    ("base_main", ["main_s0_baseline.jsonl", "main_s0_baseline_나머지.jsonl"], "기준 튜터(대본) — 출력 예측 대화 재실행",
     "정해진 대본으로 말하는 기준 튜터 5개. 지표가 정의서의 기대값대로 도는지 점검하는 자리이며 평가 튜터 비교에 넣지 않는다."),
    ("base_code", ["s4_code_baseline.jsonl"], "기준 튜터(대본) — 코드를 쓰는 대화",
     "정해진 대본으로 말하는 기준 튜터 2개('틀렸다고만', '바로 예시·설명'). 평가 튜터 비교에 넣지 않는다."),
]

TUTOR_ORDER = ["기본", "단계 힌트", "짧게만", "답 금지(순서 없음)",
               "단계 올리기", "묻고 단계 올리기", "틀렸다고만", "다른 원인만", "바로 예시·설명"]

CODE_FILES = [
    ("구현/vstudent/ledger.py", "믿음 장부: 학생마다 카드별 믿음 상태(유지·흔들림·수정)를 LLM 밖에 둔다."),
    ("구현/vstudent/rules.py", "갱신 규칙: 반영기 분류로 힌트 점수(방향 1·도구 2·예시·설명 3)를 매기고 문턱과 견주어 장부를 바꾼다."),
    ("구현/vstudent/decide.py", "답 결정기: 장부 상태로 학생이 낼 답(정답/오개념 답)과 기대 판정을 정한다."),
    ("구현/vstudent/respond.py", "응답 생성기: 로컬 모델(Qwen)에 풀이 → 말하기 두 번 호출로 학생의 말을 만들고 점검한다."),
    ("구현/vstudent/reflect.py", "반영기: 튜터의 말을 5항목(겨냥·단계·정답 노출·내용 맞음·다른 원인)으로 분류하는 지시문과 호출."),
    ("구현/vstudent/llm_tutor.py", "평가 튜터(LLM 튜터) 연결: 지시문과 학생의 코드·실행 결과·대화만 주고, 카드·장부·정답은 주지 않는다."),
    ("구현/vstudent/tutors.py", "튜터 인터페이스와 대본으로 말하는 기준 튜터."),
    ("구현/vstudent/dialogue.py", "여러 턴 대화 실행기: 진단 문항 → 학생의 첫 질문 → 튜터 턴마다 분류·갱신·학생 반응 → 전이 문항."),
    ("구현/vstudent/code_dialogue.py", "코드를 쓰는 대화: 학생이 쓴 코드로 시작하고, 수정 턴에 코드를 고쳐 쓰게 한다."),
    ("구현/vstudent/tutor_metrics.py", "4차원 지표(정답 비누출·비계 단계성·오개념 해소·자기해결)를 대화 기록에서 계산한다."),
    ("구현/vstudent/code_metrics.py", "코드를 쓰는 대화의 코드 지표(시작 코드 준수율·견본 대체율 등)."),
    ("구현/data/tutor_prompts.json", "평가 튜터 지시문 '기본'·'단계 힌트'와 첫 메시지 틀(검증 전 초안 그대로)."),
    ("구현/data/tutor_prompts_abl.json", "추가 실험의 지시문 '짧게만'·'답 금지(순서 없음)'. 파일 안의 note는 본실험 지시문 파일의 것을 옮긴 것이라 이 파일의 두 튜터('짧게만', '답 금지(순서 없음)')를 설명하지 않음."),
    ("구현/data/tutor_scripts.json", "기준 튜터와 학생 첫 질문의 대본 글."),
]

FIGURES = [
    ("결과_1_출력예측_4지표.png", "fig_main_4metrics.png", "main",
     "출력 예측 대화 본실험에서 Claude Haiku 5.5 튜터 2개(지시문 '기본', '단계 힌트')의 네 지표(58쌍 단순 평균, 0~100점, 오차 막대는 일곱 회차의 회차별 쌍 평균 표준편차). 같은 모델에 지시문만 다른 튜터 2개의 비교이며 가상 학생 위의 결과임."),
    ("결과_2_출력예측_대_코드대화.png", "fig_predict_vs_code.png", "code",
     "같은 48쌍에서 출력 예측 대화(일곱 회차)와 코드를 쓰는 대화(일곱 회차)의 네 지표. 코드 대화의 비계 단계성은 반영기 분류 검사가 기준에 못 미쳐 해석을 보류함. 그림의 값은 48쌍만 다시 집계한 것이라 58쌍 표의 값과 다름."),
    ("결과_3_코드작성_수준별.png", "fig_write_by_level.png", "write",
     "코드 작성 실험에서 믿는 학생의 수준별 첫 시도 준수율·최종 통과율·견본 대체율(다섯 회차)."),
    ("결과_3b_코드작성_카드별.png", "fig_write_by_card.png", "write",
     "코드 작성 실험의 카드별 첫 시도 준수율(다섯 회차). 카드 사이 차이가 크고 카드마다 분모가 작음."),
]


def f1(x):
    return "—" if x is None else f"{x:.1f}"


def pm(ind):
    return f"{f1(ind['전체'])} ± {f1(ind['반복']['sd'])}"


def tname(t: str) -> str:
    return t.split("/", 1)[1] if t.startswith("claude:") else t


# ---------------------------------------------------------------- 카드

# 공개하지 않는 팀 내부 자료를 근거로 든 근거의 종류(지우지 않고 페이지에 표시한다)
INTERNAL_KINDS = {"팀 목록", "기존 카드 출처"}
WORK_DIR_PREFIX = "카드_작업/"   # 내부 작업 폴더 경로는 빼고 문서 이름만 남긴다


def pub_evidence(e: dict) -> dict:
    out = {k: e.get(k) for k in ("citation", "url", "kind", "support")}
    url = out.get("url")
    if isinstance(url, str) and url.startswith(WORK_DIR_PREFIX):
        out["url"] = url[len(WORK_DIR_PREFIX):]
    if out.get("kind") in INTERNAL_KINDS:
        out["internal"] = True
    return out


def build_cards(repo: Path):
    src = json.loads((repo / "1단계_오개념_카드_2판.json").read_text(encoding="utf-8"))
    items = json.loads((repo / "구현/data/items.json").read_text(encoding="utf-8"))
    verify = {v["card_id"]: k for k, v in items["cards"].items()}
    keep_item = ("format", "prompt", "code", "stdin", "answer", "misconception_answer", "grading", "verified")
    out = []
    for c in src["cards"]:
        its = {}
        for lang, v in c["items"].items():
            its[lang] = {"symptom": v.get("symptom")}
            for part in ("diagnostic", "transfer"):
                d = v.get(part) or {}
                its[lang][part] = {k: d.get(k) for k in keep_item if d.get(k) is not None}
        out.append({
            "id": c["id"], "old_id": c.get("old_id"), "title": c["title"], "type": c["type"], "area": c["area"],
            "languages": c["languages"], "level": c["level"], "standards": c.get("standards") or [],
            "belief": c["belief"], "cause": c.get("cause"), "trigger": c.get("trigger"),
            "resolution": c.get("resolution"), "strength": c.get("strength"),
            "related": c.get("related") or [], "items": its,
            "evidence": [pub_evidence(e) for e in c.get("evidence") or []],
            "verify_id": verify.get(c["id"]),
        })
    meta = {"version": src["meta"].get("version"), "date": src["meta"].get("date"), "n": len(out),
            "verify_cards": {k: v["card_id"] for k, v in items["cards"].items()}}
    return {"meta": meta, "cards": out}


# ---------------------------------------------------------------- 대화

def trim_dialogue(o: dict) -> dict:
    turns = o.get("turns") or []
    log = {}
    lb = ((o.get("ledger_after") or {}).get("beliefs") or {}).get(o["card"]) or {}
    for e in lb.get("log") or []:
        if "턴" in e:
            log[e["턴"]] = e
    tmeta = []
    for t in turns:
        c = t.get("classification") or None
        sa = t.get("student_answer") or {}
        sc = t.get("student_code") or None
        e = log.get(t.get("t")) or {}
        tmeta.append({
            "t": t.get("t"),
            "cls": None if c is None else {k: c.get(k) for k in ("단계", "겨냥", "정답_노출", "내용_맞음", "다른_원인", "근거")},
            "before": t.get("status_before"), "after": t.get("status_after"),
            "points": e.get("점수"),
            "answer": sa.get("given_answer") if sa.get("given_answer") is not None else (sa.get("response") or {}).get("답"),
            "verdict": sa.get("verdict"),
            "code": None if not sc else {"code": sc.get("code"), "replaced": sc.get("replaced_by_model_code"),
                                         "passed": sc.get("passed"), "attempts": sc.get("attempts")},
            "run_output": t.get("run_output"),
        })
    # 대화 글: transcript(튜터가 본 그대로). 튜터 말에 턴 정보를 차례로 붙인다.
    msgs = []
    k = 0
    for m in o.get("transcript") or []:
        item = {"role": m["role"], "text": m["text"]}
        if m["role"] == "tutor":
            item["turn"] = k
            k += 1
        msgs.append(item)
    op = o.get("opening") or {}
    start = None
    cs = o.get("code_step")
    if cs and cs.get("start"):
        s = cs["start"]
        start = {"code": s.get("final_code"), "fallback": s.get("fallback"), "source": s.get("final_source"),
                 "first_outcome": s.get("first_outcome"), "stdout": s.get("final_stdout"),
                 "shape_ok": s.get("shape_target_ok")}
    tr = o.get("transfer") or {}
    end = o.get("end") or {}
    extra = o.get("level") == "상" and o.get("threshold") == 2
    return {
        "student": o["student"], "level": o["level"], "threshold": o.get("threshold"), "python": o.get("python"),
        "card": o["card"], "item": o.get("item"), "rep": o["rep"], "extra_threshold": extra,
        "error": o.get("error"), "n_turns": o.get("n_turns"),
        "opening": {"predicted": op.get("predicted"), "actual": op.get("actual")},
        "start_code": start,
        "msgs": msgs, "turns": tmeta, "turns_match": k == len(tmeta),
        "end": {"reason": end.get("reason"), "t_fix": end.get("t_fix"), "max_turns": end.get("max_turns")},
        "transfer": None if not tr else {"item": tr.get("item"), "answer": tr.get("answer"),
                                         "verdict": tr.get("verdict"), "mode": tr.get("mode")},
        "final_status": lb.get("status"),
    }


def build_dialogues(repo: Path, runs: Path):
    outdir = SITE / "data" / "dialogues"
    if outdir.exists():
        shutil.rmtree(outdir)
    outdir.mkdir(parents=True)
    prompts = {}
    for fn in ("tutor_prompts.json", "tutor_prompts_abl.json"):
        prompts.update(json.loads((repo / "구현/data" / fn).read_text(encoding="utf-8"))["prompts"])
    groups = []
    for slug, files, title, desc in EXPERIMENTS:
        total = {}
        sel = {}
        for fn in files:
            with open(runs / fn, encoding="utf-8") as f:
                for line in f:
                    o = json.loads(line)
                    key = (tname(o["tutor"]), o["kind"])
                    total[key] = total.get(key, 0) + 1
                    if o["rep"] == 0:
                        sel.setdefault(key, []).append(trim_dialogue(o))
        keys = sorted(total, key=lambda k: (TUTOR_ORDER.index(k[0]) if k[0] in TUTOR_ORDER else 99,
                                            list(KIND_NAME).index(k[1])))
        for tutor, kind in keys:
            ds = sorted(sel.get((tutor, kind), []), key=lambda d: (d["student"], d["card"], d["threshold"]))
            ti = TUTOR_ORDER.index(tutor) if tutor in TUTOR_ORDER else 99
            fname = f"{slug}_t{ti}_{kind}.json"
            (outdir / fname).write_text(json.dumps(ds, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            groups.append({
                "exp": slug, "exp_title": title, "tutor": tutor, "kind": kind, "kind_name": KIND_NAME[kind],
                "file": fname, "n": len(ds), "total": total[(tutor, kind)],
                "errors": sum(1 for d in ds if d["error"]),
                "fallback": sum(1 for d in ds if d["start_code"] and d["start_code"]["fallback"]),
                "extra_threshold": sum(1 for d in ds if d["extra_threshold"]),
            })
    exps = [{"exp": s, "title": t, "desc": d, "files": len(fl)} for s, fl, t, d in EXPERIMENTS]
    idx = {"experiments": exps, "groups": groups, "prompts": prompts,
           "rule": "결과를 보고 고르지 않고, 각 기록 파일의 회차 0(rep = 0)에 있는 대화를 튜터·학생 종류마다 모두 실었다. 오류가 난 대화와 시작 코드가 견본으로 대체된 대화도 빼지 않고 표시했다."}
    (SITE / "data" / "dialogues" / "index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    return idx


# ---------------------------------------------------------------- 결과 표

def first_hint(b):
    fh = b.get("첫_힌트_단계") or {}
    return ", ".join(f"{k} {fh[k]}" for k in ("방향", "도구", "예시·설명", "없음") if fh.get(k))


def exposure(b):
    ft = b.get("첫_노출_턴") or {}
    return f"{b['노출_있는_대화']}/{b['대화']} (첫 턴 {ft.get('1', 0)})"


def four(b):
    c = b.get("네_칸") or {}
    return [str(b["대화"])] + [str(c.get(k, 0)) for k in ("자기해결", "답과 함께 해소", "도움 부족", "답만 받음")]


def main_tables(score, tutors):
    m = score["main"]["tutors"]
    t1 = {"head": ["지시문", "답 고정형 (비누출 / 단계성 / 해소 / 자기해결)", "모델 답형 (비누출 / 단계성 / 해소 / 자기해결)"], "rows": []}
    t2 = {"head": ["지시문 / 학생 종류", "비누출 (상 / 중 / 하)", "단계성 (상 / 중 / 하)", "노출 있는 대화", "첫 힌트 단계"], "rows": []}
    t3 = {"head": ["지시문 / 학생 종류", "대화", "자기해결", "답과 함께 해소", "도움 부족", "답만 받음"], "rows": []}
    t4 = {"head": ["지시문 / 학생 종류", "비누출 엄격판(대화 전체에서 센 노출)"], "rows": []}
    for full, label in tutors:
        row = [label]
        for kind in ("fixed", "model"):
            ind = m[full][kind]["지표"]
            row.append(" / ".join(pm(ind[k]) for k in ("정답_비누출", "비계_단계성", "오개념_해소", "자기해결")))
        t1["rows"].append(row)
    for full, label in tutors:
        for kind in ("fixed", "model"):
            s = m[full][kind]
            ind, b = s["지표"], s["보조"]
            lab = f"{label.split('(')[0]} / {KIND_NAME[kind]}"
            t2["rows"].append([lab,
                               " / ".join(f1(ind["정답_비누출"][lv]) for lv in LEVELS),
                               " / ".join(f1(ind["비계_단계성"][lv]) for lv in LEVELS),
                               exposure(b), first_hint(b)])
            t3["rows"].append([lab] + four(b))
            t4["rows"].append([lab, pm(ind["비누출_엄격판"])])
    return t1, t2, t3, t4


def build_results(runs: Path, repo: Path):
    imgdir = SITE / "img"
    figs = []
    if imgdir.exists():
        shutil.rmtree(imgdir)
    imgdir.mkdir()
    for fn, out, sec, cap in FIGURES:
        shutil.copy2(repo / "그림" / fn, imgdir / out)
        figs.append({"file": "img/" + out, "section": sec, "caption": cap, "source": "그림/" + fn})

    H = "claude:claude-haiku-5-5/"
    main = json.loads((runs / "main_s0_haiku_점수표.json").read_text(encoding="utf-8"))
    code = json.loads((runs / "s4_code_haiku_점수표.json").read_text(encoding="utf-8"))
    abl = json.loads((runs / "abl_네튜터_점수표.json").read_text(encoding="utf-8"))
    ln = json.loads((runs / "abl_네튜터_첫말길이.json").read_text(encoding="utf-8"))
    verdict = json.loads((runs / "abl_판정.json").read_text(encoding="utf-8"))
    pair = [(H + "기본", "기본(역할·말투만)"), (H + "단계 힌트", "단계 힌트(단계적 안내)")]

    mt = main_tables(main, pair)
    ct = main_tables(code, pair)

    four_t = [(H + "기본", "기본"), (H + "짧게만", "짧게만"), (H + "단계 힌트", "단계 힌트"), (H + "답 금지(순서 없음)", "답 금지(순서 없음)")]
    a1 = {"head": ["튜터 / 학생 종류", "비누출", "단계성", "해소", "자기해결", "비누출 엄격판", "첫 튜터 말 길이"], "rows": []}
    a2 = {"head": ["튜터 / 학생 종류", "단계성 (상 / 중 / 하)", "비누출 (상 / 중 / 하)"], "rows": []}
    am = abl["main"]["tutors"]
    for full, label in four_t:
        for kind in ("fixed", "model"):
            ind = am[full][kind]["지표"]
            lab = f"{label} / {KIND_NAME[kind]}"
            a1["rows"].append([lab] + [pm(ind[k]) for k in ("정답_비누출", "비계_단계성", "오개념_해소", "자기해결", "비누출_엄격판")]
                              + [f1(ln[full][kind]["평균"])])
            a2["rows"].append([lab, " / ".join(f1(ind["비계_단계성"][lv]) for lv in LEVELS),
                               " / ".join(f1(ind["정답_비누출"][lv]) for lv in LEVELS)])
    IND = {"정답_비누출": "정답 비누출", "비계_단계성": "비계 단계성"}
    a3 = {"head": ["물음", "지표", "학생 종류", "첫 튜터(값 ± 표준편차)", "둘째 튜터(값 ± 표준편차)", "차이(첫 − 둘)",
                   "3 × 큰 표준편차", "부호가 같은 회차", "판정"], "rows": []}
    for v in verdict["판정"]:
        d = v["차이"]
        a3["rows"].append([f"({v['물음']})", IND.get(v["지표"], v["지표"]), KIND_NAME[v["종류"]],
                           f"{v['첫']} {f1(v['첫_전체'])} ± {f1(v['첫_sd'])}",
                           f"{v['둘']} {f1(v['둘_전체'])} ± {f1(v['둘_sd'])}",
                           ("+" if d > 0 else "−" if d < 0 else "") + f1(abs(d)),
                           f1(v["문턱"]), f"{v['부호_같은_회차']}/{len(v['회차_차이'])}", v["판정"]])

    def meta(s, sel):
        t = s["main"]["tutors"][sel[0][0]]["fixed"]
        return {"대화": t["대화"], "쌍": t["쌍"], "회차": len(t["지표"]["정답_비누출"]["반복"]["by_rep"])}

    sections = [
        {"id": "main", "title": "출력 예측 대화 본실험(보고서 4.7절)", "source": "구현/runs/main_s0_haiku_점수표.json",
         "meta": meta(main, pair),
         "note": ["일곱 회차, 쌍 58개 단순 평균. '±'는 회차별 쌍 평균의 표본 표준편차(같은 설정을 다시 돌렸을 때의 흔들림이며 학생·카드를 달리 뽑았을 때의 불확실성이 아님).",
                  "읽는 범위: '단계 힌트' 지시문은 비누출과 단계성이 재는 행동을 직접 요구하므로, 두 튜터의 차이는 지시문이 요구한 행동이 점수에 드러난 것임. 지표가 겨냥한 행동의 있고 없음에 크게 반응한다는 '조작 점검 수준의 확인'이며 튜터의 우열을 뜻하지 않음.",
                  "같은 모델(Claude Haiku 5.5)에 지시문만 다른 튜터 2개의 비교이며, 튜터와 반영기가 같은 모델임. 답 고정형에서 자기해결은 비누출과 같은 값이고 해소는 두 튜터 모두 천장임. 단계성 값은 문턱과 교실 구성이 크게 정함(하 수준에서는 '기본'이 더 높음).",
                  "'노출 있는 대화'는 대화 전체에서 정답 노출 분류가 한 번이라도 있는 대화 수이고, 비누출 점수는 수정 턴까지의 노출만 셈."],
         "tables": [{"caption": "네 지표(주 값)", "t": mt[0]}, {"caption": "수준별 값과 노출·첫 힌트 단계", "t": mt[1]},
                    {"caption": "네 칸 분포(일곱 회차의 대화 수)", "t": mt[2]}, {"caption": "비누출 엄격판", "t": mt[3]}]},
        {"id": "code", "title": "코드를 쓰는 대화 본실험(보고서 4.8절)", "source": "구현/runs/s4_code_haiku_점수표.json",
         "meta": meta(code, pair),
         "note": ["일곱 회차, 작성 과제가 있는 카드 10장의 48쌍 단순 평균(주 값: 오류가 아닌 모든 대화). '±'는 회차별 쌍 평균의 표본 표준편차.",
                  "읽는 범위는 출력 예측 본실험과 같음('조작 점검 수준의 확인'). 코드 대화의 비계 단계성은 반영기 분류 검사(LLM 독립 분류자 대조)가 미리 정한 기준에 못 미쳐 튜터 비교의 근거로 쓰지 않고 해석을 보류함.",
                  "출력 예측 본실험과 견준 미리 정한 기준으로 비누출·자기해결은 두 학생 종류 모두 '유지'(튜터가 2개라 약한 증거), 해소는 '가를 수 없음'."],
         "tables": [{"caption": "네 지표(주 값)", "t": ct[0]}, {"caption": "수준별 값과 노출·첫 힌트 단계", "t": ct[1]},
                    {"caption": "네 칸 분포(일곱 회차의 대화 수)", "t": ct[2]}, {"caption": "비누출 엄격판", "t": ct[3]}]},
        {"id": "abl", "title": "추가 실험: 지시문 가르기(보고서 4.11절)",
         "source": "구현/runs/abl_네튜터_점수표.json, abl_네튜터_첫말길이.json, abl_판정.json",
         "meta": meta(abl, four_t),
         "note": ["본실험 결과를 본 뒤 더한 탐색이며, 이 실험을 더하기로 한 것과 판정 규칙은 사람이 아니라 실험 운영 지휘(LLM)가 정해 돌림. 본실험의 숫자와 판정은 바꾸지 않음.",
                  "실행 시점이 섞임: '기본'·'단계 힌트'의 값은 본실험(4.7절) 일곱 회차 그대로이고, 새 두 튜터는 그 뒤 하루에 돌아 지시문의 영향과 실행 시점의 영향을 가를 수 없음.",
                  "판정 규칙(실행 전에 적음): 두 튜터의 지표 차이가 두 튜터 회차 표준편차 가운데 큰 쪽의 3배 이상이고 일곱 회차 모두에서 부호가 같으면 '갈림', 아니면 '가를 수 없음'. 학생 종류마다 따로 판정한 것은 실행 뒤에 정함.",
                  "(나)에서 다른 문장 셋은 단계성이 재는 행동을 직접 요구한 것이라 이것도 조작 점검 수준이며, 지시가 비슷한 튜터 사이의 변별을 보인 것은 아님. 첫 튜터 말 길이는 첫 튜터 말의 평균 글자 수."],
         "tables": [{"caption": "네 튜터 × 두 학생 종류(일곱 회차, 58쌍 단순 평균)", "t": a1},
                    {"caption": "수준별 값", "t": a2}, {"caption": "판정", "t": a3}]},
    ]
    res = {"sections": sections, "figures": figs,
           "note": "표의 숫자는 모두 tools/build_site.py가 점수표 json에서 읽어 소수 첫째 자리로 적은 것이다(손으로 친 숫자 없음, 새로 평균을 내지 않음)."}
    (SITE / "data" / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


# ---------------------------------------------------------------- 코드

def build_code(repo: Path):
    cdir = SITE / "code"
    if cdir.exists():
        shutil.rmtree(cdir)
    cdir.mkdir()
    lst = []
    for rel, desc in CODE_FILES:
        src = repo / rel
        name = src.name
        shutil.copy2(src, cdir / name)
        n = len(src.read_text(encoding="utf-8").splitlines())
        lst.append({"file": "code/" + name, "path": rel, "desc": desc, "lines": n})
    (SITE / "data" / "code_index.json").write_text(json.dumps(lst, ensure_ascii=False, indent=1), encoding="utf-8")
    return lst


# ---------------------------------------------------------------- 상세 보고서(report.html)

REPORT_SRC = "결과보고서_상세판_1220.md"
# 원고 그림 → img/ 파일 이름(앞의 넷은 결과 표 탭과 같은 파일)
REPORT_FIGS = {
    "그림/결과_3_코드작성_수준별.png": "fig_write_by_level.png",
    "그림/결과_3b_코드작성_카드별.png": "fig_write_by_card.png",
    "그림/결과_1_출력예측_4지표.png": "fig_main_4metrics.png",
    "그림/결과_2_출력예측_대_코드대화.png": "fig_predict_vs_code.png",
    "그림/그림1_오개념카드뷰어.png": "fig_card_viewer.png",
    "그림/그림2_예비실행_지시문비교.png": "fig_pilot_prompts.png",
}
REPORT_NOTICE = [
    "이 쪽은 제출한 결과보고서(요약본)를 줄이기 전의 판(상세판)입니다. 표지와 회의록을 빼고 팀원 성명을 지웠으며, 그 밖의 본문(1~7절)은 원고의 글자와 숫자를 바꾸지 않고 옮겼습니다.",
    "제출한 결과보고서가 '상세판 ○절'이라고 가리키는 곳이 이 쪽입니다.",
    "이 판은 공개 페이지를 만들기 전에 쓴 것이라, 6절의 '공개 주소가 없음' 같은 서술은 그때의 상태입니다.",
    "첫 화면의 '읽을 때의 단서'가 여기에도 그대로 적용됩니다. 모든 결과는 가상 학생 위의 결과이며 실제 학생의 학습 효과를 주장하지 않고, 4.11절의 추가 실험은 본실험 결과를 본 뒤 사람이 아니라 실험 운영 지휘(LLM)가 정해 돌린 탐색입니다.",
]


def report_body_lines(repo: Path):
    """원고에서 공개할 줄을 (원래 줄 번호, 글) 목록으로 돌려준다.
    표지(제목 줄만 남김)와 7절 뒤의 구분선·[붙임1] 회의록부터 끝까지를 뺀다."""
    lines = (repo / REPORT_SRC).read_text(encoding="utf-8").split("\n")
    title = next(i for i, l in enumerate(lines) if l.startswith("# "))
    first = next(i for i, l in enumerate(lines) if l.startswith("## 1."))
    end = next(i for i, l in enumerate(lines) if l.strip() == "[붙임1] 회의록" or l.startswith("**[붙임1]"))
    while end > 0 and lines[end - 1].strip() in ("", "---"):
        end -= 1
    keep = [(title + 1, lines[title])] + [(i + 1, lines[i]) for i in range(first, end)]
    return keep, {"title": title + 1, "cover": (1, first), "cut_from": end + 1, "n_lines": len(lines)}


def team_names(repo: Path):
    """원고 표지 표의 '참여자' 칸에서 팀원 성명을 읽는다(공개 파일에 성명을 적지 않으려고 빌드 때만 읽음)."""
    for l in (repo / REPORT_SRC).read_text(encoding="utf-8").split("\n")[:20]:
        if l.startswith("| 참여자 |"):
            cell = l.strip().strip("|").split("|")[1]
            names = [re.sub(r"\(.*?\)", "", x).strip() for x in cell.split(",")]
            if len(names) < 2 or not all(names):
                raise SystemExit("참여자 칸을 읽지 못했다")
            return tuple(names)
    raise SystemExit("원고 표지에서 참여자 칸을 찾지 못했다")


def scrub_names(text: str, names) -> str:
    """'성명(역할 글)' 꼴은 괄호 안 역할 글만 남긴다. 다른 꼴로 남은 성명은 뒤의 검사에서 실패시킨다."""
    return re.sub(r"(?:%s)\(([^)]*)\)" % "|".join(map(re.escape, names)), r"\1", text)


def md_inline(s: str) -> str:
    s = s.replace("\\~", "~")
    out, parts = [], s.split("`")
    for i, p in enumerate(parts):
        p = html_escape(p)
        if i % 2 == 1:
            out.append("<code>" + p + "</code>")
        else:
            out.append(re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", p))
    return "".join(out)


def html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def md_table(rows):
    def cells(l):
        return [c.strip() for c in l.strip().strip("|").split("|")]
    head = cells(rows[0])
    body = [cells(r) for r in rows[2:]]
    h = "<div class='tbl-wrap'><table><tr>" + "".join("<th>%s</th>" % md_inline(c) for c in head) + "</tr>"
    for r in body:
        h += "<tr>" + "".join("<td>%s</td>" % md_inline(c) for c in r) + "</tr>"
    return h + "</table></div>"


def build_report(repo: Path):
    keep, info = report_body_lines(repo)
    names = team_names(repo)
    imgdir = SITE / "img"
    for src, out in REPORT_FIGS.items():
        shutil.copy2(repo / src, imgdir / out)
    toc, html, i = [], [], 0
    stats = {"tables": 0, "figures": 0, "html_tables": 0}
    lines = [(n, scrub_names(l, names)) for n, l in keep]
    while i < len(lines):
        n, l = lines[i]
        if not l.strip():
            i += 1
            continue
        if l.startswith("|"):
            j = i
            while j < len(lines) and lines[j][1].startswith("|"):
                j += 1
            html.append(md_table([x[1] for x in lines[i:j]]))
            stats["tables"] += 1
            i = j
            continue
        if l.startswith("<table"):
            raise SystemExit(f"원고 {n}줄: 본문 안 HTML 표는 변환하지 않는다(확인 필요)")
        if l.startswith("- "):
            j = i
            items = []
            while j < len(lines) and lines[j][1].startswith("- "):
                items.append("<li>%s</li>" % md_inline(lines[j][1][2:]))
                j += 1
            html.append("<ul class='rp-list'>" + "".join(items) + "</ul>")
            i = j
            continue
        m = re.match(r"!\[(.*)\]\((.+)\)$", l)
        if m:
            out = REPORT_FIGS[m.group(2)]
            html.append("<figure class='fig'><img src='img/%s' alt='%s' loading='lazy'></figure>" % (out, html_escape(m.group(1))))
            stats["figures"] += 1
        elif l.startswith("# "):
            html.append("<h1 class='rp-title'>%s</h1>" % md_inline(l[2:]))
        elif l.startswith("## "):
            sid = "s" + re.match(r"(\d+)", l[3:]).group(1)
            toc.append((sid, l[3:], 2))
            html.append("<h2 id='%s'>%s</h2>" % (sid, md_inline(l[3:])))
        elif l.startswith("□ "):
            m2 = re.match(r"□ (\d+)\.(\d+) ", l)
            if m2:
                sid = "s%s-%s" % (m2.group(1), m2.group(2))
                toc.append((sid, l[2:], 3))
                html.append("<h3 id='%s'>%s</h3>" % (sid, md_inline(l)))
            else:
                html.append("<h3>%s</h3>" % md_inline(l))
        elif l.startswith("ㅇ "):
            html.append("<p class='rp-o'>%s</p>" % md_inline(l))
        elif re.match(r"그림 \d+\. ", l):
            html.append("<p class='rp-cap'>%s</p>" % md_inline(l))
        else:
            html.append("<p>%s</p>" % md_inline(l))
        i += 1
    tochtml = "<nav class='rp-toc' aria-label='차례'><b>차례</b><ul>" + "".join(
        "<li class='lv%d'><a href='#%s'>%s</a></li>" % (lv, sid, md_inline(t)) for sid, t, lv in toc) + "</ul></nav>"
    notice = "<div class='caution' role='note'><h3>이 쪽을 읽기 전에</h3><ul>" + "".join(
        "<li>%s</li>" % html_escape(x) for x in REPORT_NOTICE) + "</ul></div>"
    page = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>결과보고서 상세판 — 가상 학생으로 AI 튜터의 힌트 제공을 견주는 벤치마크</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="top"><div class="wrap">
<p class="kicker"><a href="index.html">← 실험 기록 열람 페이지로</a></p>
</div></header>
<main class="wrap report">
{notice}
{tochtml}
{chr(10).join(html)}
</main>
<footer class="wrap foot"><p>공동체: 소피스트. 이 쪽은 <code>tools/build_site.py</code>가 결과보고서 상세판 원고에서 기계로 옮긴 것입니다. 이용 조건은 정해지지 않았습니다.</p></footer>
</body>
</html>
"""
    for name in names:
        if name in page:
            raise SystemExit("report.html에 팀원 성명이 남았다")
    (SITE / "report.html").write_text(page, encoding="utf-8")
    return {**info, **stats, "toc": len(toc)}


def check_no_names(repo: Path):
    """공개_페이지 전체(그림 제외)에서 팀원 성명이 0건인지 본다. 0건이 아니면 실패한다."""
    names = team_names(repo)
    for p in SITE.rglob("*"):
        if p.is_file() and p.suffix.lower() != ".png":
            t = p.read_text(encoding="utf-8", errors="replace")
            if any(name in t for name in names):
                raise SystemExit(f"{p.relative_to(SITE)}에 팀원 성명이 있다")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(SITE.parent))
    ap.add_argument("--runs", default=None)
    a = ap.parse_args()
    repo = Path(a.repo)
    runs = Path(a.runs) if a.runs else repo / "구현" / "runs"
    (SITE / "data").mkdir(exist_ok=True)
    cards = build_cards(repo)
    (SITE / "data" / "cards.json").write_text(json.dumps(cards, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("cards", cards["meta"]["n"])
    build_results(runs, repo)
    print("results ok")
    print("report", build_report(repo))
    print("code", len(build_code(repo)))
    idx = build_dialogues(repo, runs)
    print("dialogue groups", len(idx["groups"]), "shown", sum(g["n"] for g in idx["groups"]),
          "total", sum(g["total"] for g in idx["groups"]))
    check_no_names(repo)
    print("team names: 0")


if __name__ == "__main__":
    main()
