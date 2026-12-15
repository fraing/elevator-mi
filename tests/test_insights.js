// V0.8 규칙 엔진(src/insights.js) 단위 검사 — 브라우저 없이 node로 실행
// 실행: node tests/test_insights.js
const I = require("../src/insights.js");
let bad = 0;
const ok = (name, cond, detail) => { if (!cond) bad++; console.log((cond ? "PASS " : "FAIL ") + name + (detail !== undefined && !cond ? " " + JSON.stringify(detail) : "")); };
const P = { label: "2026년 1~6월 누적", cmpLabel: "전년 동기", comparable: true, cautions: [] };
const mk = (o) => Object.assign({ key: "NI", name: "NI", cur: 1050, prev: 1000, segments: [], regions: [], makers: [], makerSeg: [] }, o);
const run = (metrics, extra, rules) => I.buildSignals(Object.assign({ period: P, metrics, quality: [], selectedMaker: null }, extra || {}), rules);
const find = (r, id) => r.signals.find((s) => s.id === id);

// 1) 시장 전체: 경계값 5% 정확히 = 신호, 4.9% = 보합, 비교 기간 99대 = 표본 부족, 0대 = 계산 불가(신호 없음)
ok("market +5.0% flagged up", (() => { const s = find(run([mk({ cur: 1050 })]), "market:NI"); return s.flagged && s.dir === "up"; })());
ok("market +4.9% flat", (() => { const s = find(run([mk({ cur: 1049 })]), "market:NI"); return !s.flagged && s.dir === "flat"; })());
ok("market -5.0% flagged down", (() => { const s = find(run([mk({ cur: 950 })]), "market:NI"); return s.flagged && s.dir === "down" && /5\.0% 감소/.test(s.text); })());
ok("market prev 99 suppressed", (() => { const r = run([mk({ cur: 500, prev: 99 })]); const s = find(r, "market:NI"); return !s.flagged && r.suppressed.small_base === 1; })());
ok("market prev 100 allowed", find(run([mk({ cur: 200, prev: 100 })]), "market:NI").flagged);
ok("market prev 0 no NaN signal", (() => { const s = find(run([mk({ cur: 500, prev: 0 })]), "market:NI"); return !s.flagged && !/NaN/.test(s.text); })());
ok("no compare period → info only", (() => { const r = run([mk({ prev: null })], { period: Object.assign({}, P, { comparable: false }) });
  return r.summary.total === 0 && r.signals.some((s) => s.id === "info:no-compare"); })());
ok("market text format", find(run([mk({ cur: 12324 * 0.815 | 0, prev: 12324 })]), "market:NI").text.startsWith("전년 동기 대비 NI 실적이 18."));

// 2) 세그먼트: 10% 이상·100대 이상만, 증감 대수 큰 순 top 3
const segs = [{ i: 0, name: "APT", cur: 900, prev: 1000 }, { i: 1, name: "APT外", cur: 130, prev: 100 }, { i: 2, name: "STO", cur: 95, prev: 99 },
  { i: 3, name: "X", cur: 1500, prev: 1400 }, { i: 4, name: "Y", cur: 300, prev: 500 }, { i: 5, name: "Z", cur: 400, prev: 300 }];
const rs = run([mk({ segments: segs })]).signals.filter((s) => s.cat === "segment");
ok("segment threshold & top3 by abs change", JSON.stringify(rs.map((s) => s.id)) === JSON.stringify(["segment:NI:4", "segment:NI:0", "segment:NI:5"]), rs.map((s) => s.id));
ok("segment X (+7.1%) not flagged", !rs.some((s) => s.id === "segment:NI:3"));

// 3) 제조사 M/S: 기타·미상 제외, 1.0%p 경계, 시장 300대 미만이면 없음, 선택 제조사 고정
const makers = [{ i: 0, name: "A", cur: 400, prev: 380 }, { i: 1, name: "B", cur: 300, prev: 300 }, { i: 2, name: "기타", cur: 250, prev: 200 }, { i: 3, name: "미상", cur: 50, prev: 120 }];
// 당기 1000, 비교 1000: A 40.0 vs 38.0 (+2.0), B 30 vs 30 (0), 기타 +5.0 (제외), 미상 -7.0 (제외)
const rm = run([mk({ cur: 1000, prev: 1000, makers })]);
const sh = rm.signals.filter((s) => s.cat === "share");
ok("share excludes 기타·미상", sh.length === 1 && sh[0].maker === 0 && Math.abs(sh[0].delta - 0.02) < 1e-12, sh);
ok("share text", /A의 NI 시장점유율이 2\.0%p 증가/.test(sh[0].text), sh[0].text);
ok("share pinned selected maker within threshold", (() => { const r = run([mk({ cur: 1000, prev: 1000, makers })], { selectedMaker: 1 });
  const b = r.signals.find((s) => s.cat === "share" && s.maker === 1); return b && b.pinned && !b.flagged && r.signals[0].id === "market:NI" ? true : b && b.pinned && !b.flagged; })());
ok("share pp boundary 1.0 flagged", (() => { const r = run([mk({ cur: 1000, prev: 1000, makers: [{ i: 0, name: "A", cur: 110, prev: 100 }] })]); return r.signals.some((s) => s.cat === "share" && s.flagged); })());
ok("share pp 0.9 not flagged", (() => { const r = run([mk({ cur: 1000, prev: 1000, makers: [{ i: 0, name: "A", cur: 109, prev: 100 }] })]); return !r.signals.some((s) => s.cat === "share"); })());
ok("share market < 300 → none", !run([mk({ cur: 299, prev: 1000, makers })]).signals.some((s) => s.cat === "share"));

// 4) 세그먼트 내 M/S: 2.0%p, 세그먼트 시장 300대 이상, 지표별 top 3
const ms = []; ["S1", "S2"].forEach((sn, b) => [0, 1, 2, 3, 4].forEach((m) => ms.push({ seg: b, segName: sn, i: m, name: "M" + m,
  cur: 100 + (b ? 0 : m * 10), prev: 100, segCur: b ? 500 : 600, segPrev: 500 })));
const rms = run([mk({ makerSeg: ms })]).signals.filter((s) => s.cat === "share_segment");
// S1 점유율 16.7·18.3·20.0·21.7·23.3% vs 20% → ±3.3%p 2건만 기준 초과, S2는 변화 0
ok("share_segment ±2.0pp only seg S1", rms.length === 2 && rms.every((s) => s.id.startsWith("share_segment:NI:0:")), rms.map((s) => s.id + " " + s.delta));

// 5) 품질: 비중 1% 이상 또는 0.5%p 이상 상승, 분류 불가는 0.5%
const q = (o) => run([], { quality: [Object.assign({ key: "maker_unknown", name: "제조사 미상 NI·RM", num: 5, den: 1000, prevNum: 5, prevDen: 1000 }, o)] }).signals.filter((s) => s.cat === "quality");
ok("quality 0.5% stable → none", q({}).length === 0);
ok("quality 1.0% → warn", q({ num: 10 }).length === 1);
ok("quality +0.5pp rise → warn", q({ num: 9, prevNum: 4 }).length === 1);
ok("unclassified 0.5% → warn", q({ key: "unclassified", name: "시장 분류 불가 설치 기록", num: 5 }).length === 1);

// 6) 규칙 덮어쓰기(metadata.insight_rules) · 잠정 표시 · 요약 상위 선택 · 조사
ok("rules override", !find(run([mk({ cur: 1050 })], null, { market: { growth_pct: 6 } }), "market:NI").flagged);
ok("rules override keeps other keys", I.mergeRules({ market: { growth_pct: 6 } }).market.min_base === 100);
ok("provisional propagated", find(run([mk({ cur: 1100, provisional: true, caution: "c" })]), "market:NI").provisional === true);
const many = run([mk({ cur: 1100, segments: segs, makers }), mk({ key: "RM", name: "RM", cur: 800, segments: segs })]);
const top = I.pickTop(many.signals, 4);
ok("pickTop market first then share/segment", top[0].cat === "market" && top[1].cat === "market" && top[2].cat === "share" && top[3].cat === "segment", top.map((s) => s.id));
ok("sorted flagged first", many.signals.every((s, k) => s.flagged || many.signals.slice(k).every((x) => !x.flagged)));
ok("josa", I.josa("NI 실적", "이", "가") === "NI 실적이" && I.josa("NI", "이", "가") === "NI가" && I.josa("RM", "이", "가") === "RM이" && I.josa("현대엘리베이터(주)", "은", "는") === "현대엘리베이터(주)는");
console.log(bad ? `FAILED ${bad}` : "ALL PASS");
process.exit(bad ? 1 : 0);
