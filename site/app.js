// 약돋보기 화면
// - 데이터는 같은 폴더의 data.json만 읽는다. 사용자 입력을 어디에도 보내지 않는다.
// - 선택값을 URL 쿼리나 localStorage에 넣지 않는다.
"use strict";

const PAGE_SIZE = 30;
const SUGGEST_MAX = 30;

// ---- 화면 문구 (CLAUDE.md 규칙) ----
const MSG = {
  white: "설명서에 언급이 없어요. 안전하다는 뜻은 아니에요. 의사·약사에게 확인하세요.",
  none: "이 약은 공공데이터에 주의사항 정보가 없어요. 제품 설명서나 약사에게 확인하세요.",
  severity: {
    forbid: "설명서에 쓰지 말라는 내용이 있어요. 해당 조건을 원문에서 확인하세요",
    // 사람이 '위험'으로 분류: 금지 표현은 없지만 심각한 위험(출혈, 혈전, 기형 등)을 설명하는 문장
    risk: "심각한 위험이 적혀 있어요. 복용 전에 꼭 의사·약사와 상의하세요",
    consult: "복용 전에 의사·약사와 상의하세요",
    // 사람 분류 전 (docs/manual_labels.csv 분류 칸이 빈 문장)
    unknown: "설명서에 언급이 있어요. 원문을 확인하세요",
    // 사람이 '무관'으로 분류한 문장
    unrelated: "설명서에 언급이 있어요. 원문을 확인하세요",
    forbid_or_consult: "원문이 잘려 있어요. 먹지 말라는 내용일 수도 있어요. 아래 링크에서 전체 설명서를 확인하세요.",
  },
  tag: { forbid: "금지", risk: "위험", consult: "상의", unknown: "확인 필요", unrelated: "참고", forbid_or_consult: "원문 잘림" },
  match: {
    contains: "관련 표현이 있어요",
    treatment: "이 질환 치료제와 관련된 주의예요",
    excluded: "설명서에 언급이 있어요. 원문을 확인하세요",
  },
  auto: "자동 요약 · 원문을 꼭 확인하세요",
};
const SV_RANK = { forbid_or_consult: 0, forbid: 0, risk: 1, consult: 2, unknown: 3, unrelated: 4 };
const LV_RANK = { red: 0, orange: 1, white: 2, none: 3 };

// ---- 상태 ----
let DATA = null;
let diseaseById = new Map();
let condById = new Map();
const selDiseases = new Map(); // id → disease
const selConds = new Set();
let current = []; // 지금 보여 줄 결과 (평가 끝난 약 목록)
let shown = 0;

const $ = (id) => document.getElementById(id);
// 화면용 질환명: 끝의 상병코드 괄호 "(J99.1*)", "(N08.5*, N16.4*)"를 뺀다 (data.json에는 그대로 둠)
const shortName = (name) => name.replace(/\s*\([A-Z][0-9][^)]*\)\s*$/, "");
const norm = (s) => s.replace(/\s+/g, "").toLowerCase();

function el(tag, attrs = {}, ...children) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else e.setAttribute(k, v);
  }
  for (const c of children) if (c != null) e.append(c);
  return e;
}

// ---- 시작 ----
fetch("data.json")
  .then((r) => {
    if (!r.ok) throw new Error(r.status);
    return r.json();
  })
  .then(init)
  .catch(() => {
    $("status").textContent = "데이터(data.json)를 불러오지 못했어요. 파일을 직접 열지 말고 로컬 서버로 열어 주세요.";
  });

function init(data) {
  DATA = data;
  for (const d of data.diseases) {
    d._key = norm(d.name);
    d.label = shortName(d.name);
    diseaseById.set(d.id, d);
  }
  for (const c of data.conditions) condById.set(c.id, c);
  for (const d of data.drugs) d._key = norm(d.name);

  $("source-label").textContent = data.source_label;
  const box = $("cond-box");
  for (const c of data.conditions) {
    const id = "cond-" + c.id;
    const cb = el("input", { type: "checkbox", id, value: c.id });
    cb.addEventListener("change", () => {
      cb.checked ? selConds.add(c.id) : selConds.delete(c.id);
    });
    box.append(el("label", { for: id, class: "cond" }, cb, el("span", { text: c.label })));
  }
  for (const id of ["disease-input", "drug-input", "btn-search", "btn-all"]) $(id).disabled = false;
  $("status").textContent = "질환이나 몸 상태를 고른 뒤 약을 찾아보세요.";
  setupDiseaseCombo();
  $("btn-search").addEventListener("click", () => runSearch(false));
  $("btn-all").addEventListener("click", () => runSearch(true));
  $("drug-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") runSearch(false);
  });
  $("btn-more").addEventListener("click", renderMore);
}

// ---- 1. 질환 자동완성 ----
function findDiseases(q) {
  const k = norm(q);
  if (!k) return [];
  const up = k.toUpperCase();
  const scored = [];
  for (const d of DATA.diseases) {
    if (selDiseases.has(d.id)) continue;
    let s = -1;
    if (d.v.some((v) => v === up)) s = 0;
    else if (d._key.startsWith(k)) s = 1;
    else if (d.kcd.some((c) => c.toUpperCase().startsWith(up))) s = 2;
    else if (d.v.some((v) => v.startsWith(up))) s = 3;
    else if (d._key.includes(k)) s = 4;
    if (s >= 0) scored.push([s, d]);
  }
  scored.sort((a, b) => a[0] - b[0] || a[1].name.length - b[1].name.length);
  return scored.map((x) => x[1]);
}

function setupDiseaseCombo() {
  const input = $("disease-input");
  const list = $("disease-list");
  let items = [];
  let active = -1;

  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
    $("disease-more").hidden = true;
    active = -1;
  };
  const setActive = (i) => {
    const lis = list.querySelectorAll("li");
    lis.forEach((li, j) => li.setAttribute("aria-selected", j === i ? "true" : "false"));
    active = i;
    if (lis[i]) {
      input.setAttribute("aria-activedescendant", lis[i].id);
      lis[i].scrollIntoView({ block: "nearest" });
    }
  };
  const pick = (d) => {
    selDiseases.set(d.id, d);
    renderChips();
    input.value = "";
    close();
    input.focus();
  };
  const update = () => {
    const all = findDiseases(input.value);
    items = all.slice(0, SUGGEST_MAX);
    list.replaceChildren();
    if (!items.length) {
      close();
      return;
    }
    items.forEach((d, i) => {
      const meta = [d.v.join(", "), d.kcd.join(", ") || "상병코드 없음", d.type].join(" · ");
      const li = el("li", { id: "dopt-" + i, role: "option", "aria-selected": "false" },
        el("span", { class: "opt-name", text: d.label }), el("span", { class: "opt-meta", text: meta }));
      li.addEventListener("mousedown", (e) => {
        e.preventDefault();
        pick(d);
      });
      list.append(li);
    });
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    const more = $("disease-more");
    more.hidden = all.length <= SUGGEST_MAX;
    more.textContent = `${all.length}개 중 ${SUGGEST_MAX}개만 보여요. 더 입력하면 좁혀져요.`;
    setActive(-1);
  };

  input.addEventListener("input", update);
  input.addEventListener("focus", update);
  input.addEventListener("blur", () => setTimeout(close, 100));
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive(Math.min(active + 1, items.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive(Math.max(active - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (items[active >= 0 ? active : 0]) pick(items[active >= 0 ? active : 0]);
    } else if (e.key === "Escape") {
      close();
    }
  });
}

function renderChips() {
  const ul = $("disease-chips");
  ul.replaceChildren();
  for (const d of selDiseases.values()) {
    const btn = el("button", { type: "button", class: "chip-x", "aria-label": d.label + " 빼기", text: "×" });
    btn.addEventListener("click", () => {
      selDiseases.delete(d.id);
      renderChips();
    });
    ul.append(el("li", { class: "chip" }, el("span", { text: `${d.label} (${d.v.join(", ")})` }), btn));
  }
}

// ---- 3. 검색과 평가 ----
function evaluate(drug) {
  if (!drug.info) return { drug, level: "none", sents: [], top: 9, topSv: null };
  const sents = [];
  for (const s of drug.s) {
    const dh = s.d.filter((h) => selDiseases.has(h[0]));
    const ch = s.c.filter((h) => selConds.has(h[0]));
    if (!dh.length && !ch.length) continue;
    const red = dh.some((h) => h[1] === "exact");
    const excludedOnly = !ch.length && dh.every((h) => h[1] === "excluded");
    const sv = excludedOnly ? "unknown" : s.sv;
    sents.push({ s, dh, ch, sv, level: red ? "red" : "orange", rank: SV_RANK[sv] });
  }
  if (!sents.length) return { drug, level: "white", sents, top: 9, topSv: null };
  sents.sort((a, b) => LV_RANK[a.level] - LV_RANK[b.level] || a.rank - b.rank);
  const level = sents.some((x) => x.level === "red") ? "red" : "orange";
  const top = Math.min(...sents.map((x) => x.rank));
  // 요약 줄 개수용: 이 약에서 가장 강한 분류 (금지와 원문 잘림이 같이 있으면 금지)
  const svs = new Set(sents.map((x) => x.sv));
  const topSv = ["forbid", "forbid_or_consult", "risk", "consult", "unknown", "unrelated"].find((v) => svs.has(v));
  return { drug, level, sents, top, topSv };
}

function runSearch(allMode) {
  const status = $("status");
  if (!selDiseases.size && !selConds.size) {
    status.textContent = "질환이나 몸 상태를 먼저 하나 이상 골라 주세요.";
    $("results").replaceChildren();
    $("btn-more").hidden = true;
    $("legend").hidden = true;
    return;
  }
  let pool;
  if (allMode) {
    pool = DATA.drugs.map(evaluate).filter((r) => r.level === "red" || r.level === "orange");
  } else {
    const q = norm($("drug-input").value);
    if (!q) {
      status.textContent = "약 이름을 입력하거나 '주의할 약 전체 보기'를 눌러 주세요.";
      return;
    }
    pool = DATA.drugs.filter((d) => d._key.includes(q)).map(evaluate);
  }
  pool.sort((a, b) => LV_RANK[a.level] - LV_RANK[b.level] || a.top - b.top || a.drug.name.localeCompare(b.drug.name, "ko"));
  current = pool;
  shown = 0;
  $("results").replaceChildren();
  $("legend").hidden = false;
  const cnt = { red: 0, orange: 0, white: 0, none: 0 };
  pool.forEach((r) => cnt[r.level]++);
  const sv = {};
  pool.forEach((r) => { if (r.topSv) sv[r.topSv] = (sv[r.topSv] || 0) + 1; });
  // 약마다 가장 강한 문장 하나로 센다 (금지 > 원문 잘림 > 위험 > 상의)
  const bySv = [`금지 ${sv.forbid || 0}`]
    .concat(sv.forbid_or_consult ? [`원문 잘림 ${sv.forbid_or_consult}`] : [])
    .concat([`위험 ${sv.risk || 0}`, `상의 ${sv.consult || 0}`]);
  status.textContent = pool.length
    ? `${pool.length}개 약 · 🔴 ${cnt.red} · 🟠 ${cnt.orange}` + (allMode ? "" : ` · ⚪ ${cnt.white} · ❔ ${cnt.none}`)
      + (cnt.red + cnt.orange ? ` | 가장 강한 문장 기준: ${bySv.join(" · ")}` : "")
    : allMode ? "고른 질환·상태가 설명서에 나오는 약을 찾지 못했어요." : "그 이름의 약을 찾지 못했어요.";
  renderMore();
}

function renderMore() {
  const box = $("results");
  for (const r of current.slice(shown, shown + PAGE_SIZE)) box.append(drugCard(r));
  shown = Math.min(shown + PAGE_SIZE, current.length);
  const btn = $("btn-more");
  btn.hidden = shown >= current.length;
  btn.textContent = `더 보기 (${shown} / ${current.length})`;
}

// ---- 결과 카드 ----
function detailUrl(seq) {
  return DATA.detail_url.replace("{itemSeq}", encodeURIComponent(seq));
}

function highlighted(text, ranges) {
  // 겹치는 강조 범위를 합쳐서 <mark>로 감싼다 (textContent로만 넣어 HTML 해석 없음)
  const rs = ranges.map((r) => [r[0], r[1]]).sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const r of rs) {
    const last = merged[merged.length - 1];
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1]);
    else merged.push(r);
  }
  const frag = document.createDocumentFragment();
  let pos = 0;
  for (const [s, e] of merged) {
    if (s > pos) frag.append(text.slice(pos, s));
    frag.append(el("mark", { text: text.slice(s, e) }));
    pos = e;
  }
  frag.append(text.slice(pos));
  return frag;
}

function sentenceBlock(x) {
  const { s, dh, ch, level } = x;
  const text = DATA.texts[s.t];
  // 이름: 🔴(질환명 그대로) 먼저, 그다음 관련 질환·상태
  const names = [];
  const add = (n) => { if (!names.includes(n)) names.push(n); };
  dh.filter((h) => h[1] === "exact").forEach((h) => add(diseaseById.get(h[0]).label));
  dh.filter((h) => h[1] !== "exact").forEach((h) => add(diseaseById.get(h[0]).label));
  ch.forEach((h) => add(condById.get(h[0]).label));

  const icon = level === "red" ? "🔴" : "🟠";
  // "(베체트병 제외)"처럼 고른 질환이 제외 문맥으로만 걸린 문장은 금지/상의 문구가 거꾸로 읽히므로
  // 문장 분류 대신 "설명서에 언급이 있어요. 원문을 확인하세요"로 보여 준다
  const excludedOnly = !ch.length && dh.every((h) => h[1] === "excluded");
  const sv = excludedOnly ? "unknown" : s.sv;
  const block = el("div", { class: `sent sv-${sv}` });
  block.append(el("div", { class: "sent-head" },
    el("span", { class: `tag tag-${sv}`, text: MSG.tag[sv] }),
    el("span", { class: "sec", text: s.sec })));
  const phrase = excludedOnly ? MSG.match.excluded : MSG.severity[sv];
  block.append(el("p", { class: "summary", text: `${icon} ${names.join(", ")} → ${phrase}` }));

  const notes = [];
  for (const h of dh) {
    if (h[1] === "exact" || excludedOnly) continue; // 제외 문맥만이면 요약에 이미 같은 문구
    const n = `${diseaseById.get(h[0]).label}: ${h[4] || MSG.match[h[1]]}`;
    if (!notes.includes(n)) notes.push(n);
  }
  if (notes.length) block.append(el("ul", { class: "notes" }, ...notes.map((n) => el("li", { text: n }))));

  const ranges = [...dh.map((h) => [h[2], h[3]]), ...ch.map((h) => [h[1], h[2]])];
  block.append(el("blockquote", { class: "orig" }, highlighted(text, ranges)));
  block.append(el("p", { class: "auto", text: MSG.auto }));
  return block;
}

function questionCard(drug) {
  const ds = [...selDiseases.values()];
  const cs = [...selConds].map((id) => condById.get(id).label);
  let who;
  if (ds.length) {
    who = `저는 ${ds.map((d) => `${d.label} (산정특례 ${d.v.join(", ")})`).join(", ")} 환자입니다.`;
    if (cs.length) who += ` ${cs.join(", ")}도 있습니다.`;
  } else {
    who = `저는 ${cs.join(", ")}이(가) 있습니다.`;
  }
  const q = `${who} ${drug.name}을(를) 복용하려고 하는데, 제 질환이나 복용 중인 약과 문제가 없을까요?`;
  return el("details", { class: "qcard" },
    el("summary", { text: "약사에게 보여 줄 질문 카드" }),
    el("p", { class: "qtext", text: q }));
}

function drugCard(r) {
  const { drug, level, sents } = r;
  const truncated = sents.some((x) => x.s.sv === "forbid_or_consult");
  const card = el("article", { class: `drug lv-${level}` + (truncated ? " has-trunc" : "") });
  const icon = { red: "🔴", orange: "🟠", white: "⚪", none: "❔" }[level];
  card.append(el("header", { class: "drug-head" },
    el("span", { class: "lv-icon", "aria-hidden": "true", text: icon }),
    el("div", {},
      el("h3", { text: drug.name }),
      el("p", { class: "entp", text: drug.entp }))));

  if (level === "white") card.append(el("p", { class: "plain", text: MSG.white }));
  else if (level === "none") card.append(el("p", { class: "plain", text: MSG.none }));
  else for (const x of sents) card.append(sentenceBlock(x));

  const link = el("a", { href: detailUrl(drug.seq), target: "_blank", rel: "noopener noreferrer",
    class: "detail" + (truncated ? " strong" : ""), text: "이지드럭에서 전체 설명서 보기 ↗" });
  card.append(el("p", { class: "links" }, link));
  card.append(questionCard(drug));
  return card;
}
