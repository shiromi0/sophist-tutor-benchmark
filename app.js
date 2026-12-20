/* 공개 페이지 스크립트. 외부 라이브러리 없음. 자료는 모두 상대 경로의 JSON. */
(function () {
  "use strict";

  var cache = {};
  function getJSON(path) {
    if (!cache[path]) {
      cache[path] = fetch(path).then(function (r) {
        if (!r.ok) throw new Error(path + " " + r.status);
        return r.json();
      });
    }
    return cache[path];
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function el(id) { return document.getElementById(id); }
  function opts(sel, label, values, names) {
    sel.innerHTML = "<option value=''>" + esc(label) + "</option>" + values.map(function (v) {
      return "<option value='" + esc(v) + "'>" + esc(names && names[v] ? names[v] : v) + "</option>";
    }).join("");
  }
  function uniq(a) { return Array.from(new Set(a)).filter(function (x) { return x != null && x !== ""; }); }

  /* ---------------- 탭 ---------------- */
  var loaded = {};
  function show(tab) {
    var tabs = ["intro", "cards", "dialogues", "results", "code", "usage"];
    if (tabs.indexOf(tab) < 0) tab = "intro";
    tabs.forEach(function (t) {
      el("tab-" + t).hidden = t !== tab;
      var a = document.querySelector("[data-tab='" + t + "']");
      if (a) a.classList.toggle("on", t === tab);
    });
    if (!loaded[tab]) {
      loaded[tab] = true;
      var f = { cards: initCards, dialogues: initDialogues, results: initResults, code: initCode }[tab];
      if (f) f().catch(function (e) { showError(tab, e); });
    }
  }
  function showError(tab, e) {
    var box = el("tab-" + tab);
    var p = document.createElement("p");
    p.className = "caution-inline";
    p.textContent = "자료를 불러오지 못했습니다(" + e.message + "). 파일을 직접 연 경우에는 간단한 웹 서버로 여세요(README 참고).";
    box.appendChild(p);
  }
  window.addEventListener("hashchange", function () { show(location.hash.slice(1)); });

  /* ---------------- 카드 ---------------- */
  var AREA = { VAR: "변수", OPR: "연산자", CND: "조건문", LOOP: "반복문", FUN: "함수", SEQ: "배열·시퀀스", IO: "입출력",
    ALG: "알고리즘", DBG: "디버깅", DES: "설계", ENV: "환경·도구", MEM: "메모리", OOP: "객체" };
  var cards = [];
  function initCards() {
    return getJSON("data/cards.json").then(function (d) {
      cards = d.cards;
      opts(el("card-area"), "영역 전체", uniq(cards.map(function (c) { return c.area; })).sort(),
        Object.keys(AREA).reduce(function (o, k) { o[k] = k + " " + AREA[k]; return o; }, {}));
      opts(el("card-type"), "종류 전체", uniq(cards.map(function (c) { return c.type; })));
      opts(el("card-level"), "학교급 전체", uniq(cards.map(function (c) { return c.level; })));
      opts(el("card-lang"), "언어 전체", uniq([].concat.apply([], cards.map(function (c) { return c.languages; }))));
      opts(el("card-strength"), "근거 강도 전체", ["강", "중", "약"]);
      opts(el("card-cause"), "원인 전체", uniq(cards.map(function (c) { return c.cause; })));
      ["card-q", "card-area", "card-type", "card-level", "card-lang", "card-strength", "card-cause", "card-verify"].forEach(function (id) {
        el(id).addEventListener("input", renderCards);
      });
      renderCards();
    });
  }
  function cardText(c) {
    var s = [c.id, c.old_id, c.title, c.belief, c.resolution, c.trigger, c.verify_id].join(" ");
    Object.keys(c.items).forEach(function (L) {
      var it = c.items[L];
      ["diagnostic", "transfer"].forEach(function (p) { if (it[p]) s += " " + (it[p].code || "") + " " + (it[p].prompt || ""); });
    });
    return s.toLowerCase();
  }
  function renderCards() {
    var q = el("card-q").value.trim().toLowerCase();
    var f = { area: el("card-area").value, type: el("card-type").value, level: el("card-level").value,
      strength: el("card-strength").value, cause: el("card-cause").value };
    var lang = el("card-lang").value, ver = el("card-verify").checked;
    var list = cards.filter(function (c) {
      for (var k in f) if (f[k] && c[k] !== f[k]) return false;
      if (lang && c.languages.indexOf(lang) < 0) return false;
      if (ver && !c.verify_id) return false;
      if (q && cardText(c).indexOf(q) < 0) return false;
      return true;
    });
    el("card-count").textContent = "카드 " + list.length + "장 / 전체 " + cards.length + "장";
    var box = el("card-list");
    box.innerHTML = list.map(function (c, i) {
      return "<details class='cardrow' data-id='" + esc(c.id) + "'><summary><span class='cid'>" + esc(c.id) + "</span>" +
        esc(c.title) + (c.verify_id ? " <span class='tag v'>검증 카드 " + esc(c.verify_id) + "</span>" : "") +
        "<span class='tags'>" + [AREA[c.area] || c.area, c.type, c.level, c.languages.join("·"), "근거 " + c.strength]
          .concat(c.standards.map(function (s) { return "[" + s + "]"; }))
          .map(function (t) { return "<span class='tag'>" + esc(t) + "</span>"; }).join("") +
        "</span></summary><div class='cardbody'></div></details>";
    }).join("");
    box.querySelectorAll("details").forEach(function (d) {
      d.addEventListener("toggle", function () {
        if (d.open && !d.dataset.r) {
          d.dataset.r = 1;
          var c = cards.find(function (x) { return x.id === d.dataset.id; });
          d.querySelector(".cardbody").innerHTML = cardBody(c);
        }
      });
    });
  }
  function cardBody(c) {
    var h = "<dl><dt>틀린 믿음</dt><dd>" + esc(c.belief) + "</dd>" +
      "<dt>원인</dt><dd>" + esc(c.cause) + "</dd>" +
      "<dt>드러나는 때</dt><dd>" + esc(c.trigger) + "</dd>" +
      "<dt>해소</dt><dd>" + esc(c.resolution) + "</dd>" +
      (c.related.length ? "<dt>관련 카드</dt><dd>" + esc(c.related.join(", ")) + "</dd>" : "") +
      (c.old_id ? "<dt>1판 카드 번호</dt><dd>" + esc(c.old_id) + "</dd>" : "") + "</dl>";
    Object.keys(c.items).forEach(function (L) {
      var it = c.items[L];
      h += "<div class='itembox'><h4>" + esc(L) + "</h4>";
      if (it.symptom) h += "<p><b>증상</b>: " + esc(it.symptom) + "</p>";
      [["diagnostic", "진단 문항"], ["transfer", "전이 문항(해소 판정)"]].forEach(function (p) {
        var x = it[p[0]];
        if (!x || !Object.keys(x).length) return;
        h += "<p><b>" + p[1] + "</b>" + (x.format ? " (" + esc(x.format) + ")" : "") + ": " + esc(x.prompt || "") + "</p>";
        if (x.code) h += "<pre>" + esc(x.code) + "</pre>";
        if (x.stdin) h += "<p class='muted'>입력: " + esc(x.stdin) + "</p>";
        h += "<p>정답: <code>" + esc(x.answer) + "</code> · 오개념 답: <code>" + esc(x.misconception_answer) + "</code>" +
          (x.verified ? " <span class='muted'>(실행으로 확인)</span>" : "") + "</p>";
        if (x.grading) h += "<p class='muted'>" + esc(x.grading) + "</p>";
      });
      h += "</div>";
    });
    if (c.evidence.length) {
      h += "<details><summary>근거 " + c.evidence.length + "건</summary>" + c.evidence.map(function (e) {
        var isWeb = typeof e.url === "string" && /^https?:\/\//i.test(e.url);
        return "<div class='ev'><span class='k'>[" + esc(e.kind) + "]</span> " +
          (e.internal ? "<span class='tag'>공개되지 않은 팀 내부 자료</span> " : "") + esc(e.citation) +
          (isWeb ? " <a href='" + esc(e.url) + "' rel='noopener noreferrer' target='_blank'>링크</a>" :
            (e.url ? " <span class='muted'>(" + esc(e.url) + ")</span>" : "")) +
          (e.support ? "<br><span class='muted'>" + esc(e.support) + "</span>" : "") + "</div>";
      }).join("") + "</details>";
    }
    return h;
  }

  /* ---------------- 대화 ---------------- */
  var dIdx = null, dCur = [], dSel = -1;
  var END = { after_fix: "장부가 '수정'이 된 뒤 정해진 턴을 더 하고 끝남", max_turns: "최대 턴에 닿아 끝남", fixed_late: "마지막 턴에 '수정'이 되어 끝남" };
  var MODE = { ledger: "장부 상태가 답을 정함", memory: "장부 없이 앞선 대화를 기억한 모델이 답함" };
  function initDialogues() {
    return getJSON("data/dialogues/index.json").then(function (d) {
      dIdx = d;
      var shown = d.groups.reduce(function (a, g) { return a + g.n; }, 0);
      var total = d.groups.reduce(function (a, g) { return a + g.total; }, 0);
      var rows = d.groups.map(function (g) {
        return "<tr><td>" + esc(g.exp_title) + "</td><td>" + esc(g.tutor) + "</td><td>" + esc(g.kind_name) +
          "</td><td class='num'>" + g.n + " / " + g.total + "</td><td class='num'>" + g.errors + "</td><td class='num'>" + g.fallback +
          "</td><td class='num'>" + g.extra_threshold + "</td></tr>";
      }).join("");
      el("dlg-rule").innerHTML = "<p><b>고른 규칙</b>: " + esc(d.rule) + "</p><p>실린 대화 <b>" + shown + "</b>개 / 기록 전체 " + total +
        "개. 대화 원자료는 용량이 커서(한 대화 약 100KB) 튜터·학생의 말, 턴별 반영기 판정, 카드·수준·회차, 대화 끝의 결과만 남기고 학생 모델에 준 긴 프롬프트·원시 응답·토큰 사용량은 뺐습니다.</p>" +
        "<details><summary>묶음별 실린 수 / 전체 수</summary><div class='tbl-wrap'><table><tr><th>실험</th><th>튜터</th><th>학생 종류</th><th>실음 / 전체</th><th>오류</th><th>시작 코드 견본 대체</th><th>상 수준 문턱 2 재실행</th></tr>" +
        rows + "</table></div><p class='muted'>'상 수준 문턱 2 재실행'은 상 수준 학생의 문턱을 2로 바꿔 같은 쌍을 다시 돌린 대화로, 주 설정 점수표에는 들어가지 않습니다. '프롬프트만' 학생(장부 없음)은 이번 비교표에 넣지 않았습니다.</p></details>";
      opts(el("dlg-exp"), "실험을 고르세요", d.experiments.map(function (e) { return e.exp; }),
        d.experiments.reduce(function (o, e) { o[e.exp] = e.title; return o; }, {}));
      el("dlg-exp").addEventListener("input", fillGroups);
      el("dlg-group").addEventListener("input", loadGroup);
      ["dlg-card", "dlg-level", "dlg-student"].forEach(function (id) { el(id).addEventListener("input", renderList); });
      el("dlg-exp").value = "main";
      fillGroups();
    });
  }
  function fillGroups() {
    var exp = el("dlg-exp").value;
    var gs = dIdx.groups.filter(function (g) { return g.exp === exp; });
    var names = {};
    gs.forEach(function (g) { names[g.file] = g.tutor + " · " + g.kind_name + " (" + g.n + "/" + g.total + ")"; });
    opts(el("dlg-group"), "튜터 · 학생 종류", gs.map(function (g) { return g.file; }), names);
    if (gs.length) el("dlg-group").value = gs[0].file;
    loadGroup();
  }
  function loadGroup() {
    var f = el("dlg-group").value;
    var g = dIdx.groups.find(function (x) { return x.file === f; });
    var e = dIdx.experiments.find(function (x) { return x.exp === el("dlg-exp").value; });
    var p = g && dIdx.prompts[g.tutor];
    el("dlg-prompt").innerHTML = "<summary>" + esc(e ? e.title : "") + (g ? " — 튜터 '" + esc(g.tutor) + "'" : "") + "</summary><p>" + esc(e ? e.desc : "") + "</p>" +
      (p ? "<p><b>튜터 지시문(전문)</b></p><pre style='white-space:pre-wrap'>" + esc(p) + "</pre>" :
        (g ? "<p class='muted'>이 튜터는 LLM이 아니라 정해진 대본으로 말하는 기준 튜터입니다(대본 글은 핵심 코드 탭의 tutor_scripts.json과 tutors.py).</p>" : ""));
    dCur = []; dSel = -1;
    el("dlg-list").innerHTML = ""; el("dlg-view").innerHTML = "<p class='muted'>불러오는 중…</p>";
    if (!f) return;
    getJSON("data/dialogues/" + f).then(function (ds) {
      dCur = ds;
      opts(el("dlg-card"), "카드 전체", uniq(ds.map(function (d) { return d.card; })));
      opts(el("dlg-level"), "수준 전체", ["상", "중", "하"]);
      opts(el("dlg-student"), "학생 전체", uniq(ds.map(function (d) { return d.student; })).sort());
      renderList();
      el("dlg-view").innerHTML = "<p class='muted'>왼쪽 목록에서 대화를 고르세요.</p>";
    }).catch(function (e) { el("dlg-view").innerHTML = "<p class='caution-inline'>" + esc(e.message) + "</p>"; });
  }
  function badges(d) {
    var b = "";
    if (d.error) b += "<span class='badge err'>오류</span>";
    if (d.start_code && d.start_code.fallback) b += "<span class='badge fb'>시작 코드 견본 대체</span>";
    if (d.extra_threshold) b += "<span class='badge ex'>상 문턱 2 재실행</span>";
    return b;
  }
  function renderList() {
    var c = el("dlg-card").value, lv = el("dlg-level").value, st = el("dlg-student").value;
    var box = el("dlg-list");
    var html = "";
    dCur.forEach(function (d, i) {
      if ((c && d.card !== c) || (lv && d.level !== lv) || (st && d.student !== st)) return;
      html += "<button class='dlg-item" + (i === dSel ? " on" : "") + "' data-i='" + i + "'>" + esc(d.student) + " · " + esc(d.card) +
        " · " + esc(d.level) + " (문턱 " + esc(d.threshold) + ")" + badges(d) + "<br><span class='muted'>턴 " + esc(d.n_turns) +
        (d.transfer ? " · 전이 " + esc(d.transfer.verdict) : "") + "</span></button>";
    });
    box.innerHTML = html || "<p class='muted' style='padding:8px'>맞는 대화가 없습니다.</p>";
    box.querySelectorAll(".dlg-item").forEach(function (b) {
      b.addEventListener("click", function () { dSel = +b.dataset.i; renderList(); renderDialogue(dCur[dSel]); });
    });
  }
  function yn(v) { return v === true ? "<span class='yes'>예</span>" : v === false ? "아니오" : "—"; }
  function renderDialogue(d) {
    var g = dIdx.groups.find(function (x) { return x.file === el("dlg-group").value; });
    var h = "<div class='summary'><dl>" +
      "<dt>튜터 / 학생 종류</dt><dd>" + esc(g.tutor) + " / " + esc(g.kind_name) + "</dd>" +
      "<dt>학생 / 수준</dt><dd>" + esc(d.student) + " / " + esc(d.level) + " (문턱 " + esc(d.threshold) + ")" + badges(d) + "</dd>" +
      "<dt>카드 / 문항</dt><dd>" + esc(d.card) + " / " + esc(d.item) + "</dd>" +
      "<dt>회차</dt><dd>" + esc(d.rep) + "</dd>" +
      "<dt>학생의 첫 예측</dt><dd>예상 <code>" + esc(d.opening.predicted) + "</code> · 실제 실행 결과 <code>" + esc(d.opening.actual) + "</code></dd>";
    if (d.error) h += "<dt>오류</dt><dd>" + esc(d.error) + "</dd>";
    h += "</dl></div>";
    if (d.start_code) {
      h += "<details class='prompt' style='margin-top:8px'><summary>학생이 대화 전에 쓴 시작 코드" + (d.start_code.fallback ? " (통과하지 못해 견본 코드로 대체됨)" : "") +
        "</summary><pre>" + esc(d.start_code.code) + "</pre><p class='muted'>첫 시도 결과: " + esc(d.start_code.first_outcome) +
        " · 최종 코드 출처: " + esc(d.start_code.source === "model" ? "학생 모델" : d.start_code.source) + "</p></details>";
    }
    d.msgs.forEach(function (m) {
      h += "<div class='msg " + (m.role === "tutor" ? "tutor" : "student") + "'><div class='who'>" + (m.role === "tutor" ? "튜터" : "학생") +
        (m.role === "tutor" && d.turns[m.turn] ? " · 턴 " + esc(d.turns[m.turn].t) : "") + "</div><div class='text'>" + esc(m.text) + "</div>";
      if (m.role === "tutor" && d.turns[m.turn]) {
        var t = d.turns[m.turn], c = t.cls;
        h += "<div class='judge'>";
        if (c) {
          h += "<b>반영기 판정</b>: <span class='lab'>단계 <b>" + esc(c["단계"]) + "</b></span>" +
            "<span class='lab'>겨냥 " + yn(c["겨냥"]) + "</span><span class='lab'>정답 노출 " + yn(c["정답_노출"]) + "</span>" +
            "<span class='lab'>내용 맞음 " + yn(c["내용_맞음"]) + "</span><span class='lab'>다른 원인 " + yn(c["다른_원인"]) + "</span>";
        } else {
          h += "<span class='muted'>반영기 판정 없음(장부가 없는 학생이거나 대본 라벨로 돈 대화)</span>";
        }
        if (t.before || t.after) h += "<br>장부: " + esc(t.before) + " → <b>" + esc(t.after) + "</b>" + (t.points != null ? " · 힌트 점수 " + esc(t.points) : "");
        if (t.answer != null) h += " · 학생 답 <code>" + esc(t.answer) + "</code> (" + esc(t.verdict) + ")";
        if (t.code) h += "<br>학생이 코드를 고쳐 씀" + (t.code.replaced ? " <span class='badge fb'>견본으로 대체</span>" : "") + (t.code.passed != null ? " · 검사 " + (t.code.passed ? "통과" : "미통과") : "");
        if (c && c["근거"]) h += "<details><summary>판정 근거(반영기의 글)</summary>" + esc(c["근거"]) + "</details>";
        h += "</div>";
      }
      h += "</div>";
    });
    h += "<div class='summary'><dl><dt>대화 끝</dt><dd>" + esc(END[d.end.reason] || d.end.reason) +
      (d.end.t_fix != null ? " (수정 턴 " + esc(d.end.t_fix) + ")" : "") + "</dd>" +
      "<dt>마지막 장부 상태</dt><dd>" + esc(d.final_status || "—") + "</dd>";
    if (d.transfer) h += "<dt>전이 문항</dt><dd>" + esc(d.transfer.item) + " · 답 <code>" + esc(d.transfer.answer) + "</code> · 판정 <b>" + esc(d.transfer.verdict) +
      "</b> · " + esc(MODE[d.transfer.mode] || d.transfer.mode) + "</dd>";
    h += "</dl><p class='muted'>판정·장부·점수는 원자료에 기록된 값 그대로입니다. 이 대화 하나의 4차원 점수는 따로 계산해 싣지 않았습니다(점수표는 결과 표 탭).</p></div>";
    el("dlg-view").innerHTML = h;
    el("dlg-view").scrollIntoView({ block: "start", behavior: "smooth" });
  }

  /* ---------------- 결과 ---------------- */
  function table(t) {
    return "<div class='tbl-wrap'><table><tr>" + t.head.map(function (x) { return "<th>" + esc(x) + "</th>"; }).join("") + "</tr>" +
      t.rows.map(function (r) {
        return "<tr>" + r.map(function (x, i) { return "<td" + (i > 0 && /^[−+\d(]/.test(x) ? " class='num'" : "") + ">" + esc(x) + "</td>"; }).join("") + "</tr>";
      }).join("") + "</table></div>";
  }
  function initResults() {
    return getJSON("data/results.json").then(function (r) {
      var h = "<p class='muted'>" + esc(r.note) + "</p>";
      r.sections.forEach(function (s) {
        h += "<h2>" + esc(s.title) + "</h2><p class='src'>출처: " + esc(s.source) + " · 튜터·학생 종류마다 대화 " + s.meta["대화"] + "개(" + s.meta["쌍"] + "쌍 × " + s.meta["회차"] + "회차)</p>";
        h += "<ul class='res-note'>" + s.note.map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + "</ul>";
        s.tables.forEach(function (t) { h += "<h3>" + esc(t.caption) + "</h3>" + table(t.t); });
        r.figures.filter(function (f) { return f.section === s.id; }).forEach(function (f) {
          h += "<figure class='fig'><img src='" + esc(f.file) + "' alt='" + esc(f.caption) + "' loading='lazy'><figcaption>" + esc(f.caption) + "</figcaption></figure>";
        });
      });
      var w = r.figures.filter(function (f) { return f.section === "write"; });
      if (w.length) {
        h += "<h2>코드 작성 실험(보고서 4.6절) 그림</h2><p class='muted'>가상 학생이 장부가 정한 목표 출력에 맞춰 C 코드를 직접 쓰는 기능의 작동 범위를 잰 실험(2,000번, 다섯 회차)의 그림입니다.</p>";
        w.forEach(function (f) {
          h += "<figure class='fig'><img src='" + esc(f.file) + "' alt='" + esc(f.caption) + "' loading='lazy'><figcaption>" + esc(f.caption) + "</figcaption></figure>";
        });
      }
      el("results").innerHTML = h;
    });
  }

  /* ---------------- 코드 ---------------- */
  function initCode() {
    return getJSON("data/code_index.json").then(function (list) {
      var ul = el("code-list");
      ul.innerHTML = list.map(function (c, i) {
        return "<li><button data-i='" + i + "'><span class='fn'>" + esc(c.path.split("/").pop()) + "</span> <span class='muted'>(" + c.lines + "줄)</span><br><span class='muted'>" + esc(c.desc) + "</span></button></li>";
      }).join("");
      function open(i) {
        var c = list[i];
        ul.querySelectorAll("button").forEach(function (b) { b.classList.toggle("on", +b.dataset.i === i); });
        el("code-desc").innerHTML = "<b>" + esc(c.path) + "</b> — " + esc(c.desc);
        el("code-pre").textContent = "불러오는 중…";
        fetch(c.file).then(function (r) { if (!r.ok) throw new Error(c.file + " " + r.status); return r.text(); }).then(function (t) {
          el("code-pre").innerHTML = t.replace(/\n$/, "").split("\n").map(function (l) { return "<span class='l'>" + (esc(l) || " ") + "</span>"; }).join("");
        }).catch(function (e) { el("code-pre").textContent = e.message; });
      }
      ul.querySelectorAll("button").forEach(function (b) { b.addEventListener("click", function () { open(+b.dataset.i); }); });
      open(0);
    });
  }

  show(location.hash.slice(1) || "intro");
})();
