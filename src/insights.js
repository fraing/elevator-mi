/* Elevator Market Intelligence · V0.8 자동 인사이트 (Market Signals)
 * 유료 AI API 없이 규칙(기준 기간·임계값)만으로 시장 변화를 문장으로 만든다.
 * 입력(facts)은 app.js가 화면과 같은 필터·같은 agg()로 계산한 숫자만 받는다. 이 파일은 숫자를 새로 집계하지 않는다.
 * 브라우저: window.EMI_INSIGHTS / Node 테스트: require("../src/insights.js")
 * 정의: docs/DATA_CONTRACT.md 'V0.8 자동 인사이트 · Market Signals' (GPT V0.8 검토 채택, 2026-12-15)
 * 임계값 단일 원천: config/market_rules.json insight_rules → 빌드 시 metadata.insight_rules (없으면 아래 기본값)
 */
(function (root) {
  "use strict";

  const DEFAULT_RULES = {
    version: "v0.8-2026-12-15",
    market: { min_base: 100, growth_pct: 5 },               // NI·RM·M kit 시장 전체 증감 (상한 없음)
    segment: { min_base: 100, growth_pct: 10, top: 3 },     // APT / APT外 / STO 세그먼트별 증감
    region: { min_base: 100, growth_pct: 15, top: 3 },      // 시도별 증감
    share: { min_market: 300, pp: 1.0, top: 3 },            // 제조사 점유율 변화 (시장 전체)
    share_segment: { min_market: 300, pp: 2.0, top: 3 },    // 제조사 점유율 변화 (세그먼트 안)
    quality: { share_pct: 1.0, rise_pp: 0.5, unclassified_pct: 0.5 },
    exclude_makers: ["기타", "미상"],                         // 점유율 신호 대상에서 뺄 묶음 (분모에는 포함)
  };

  // 덮어쓰기: 알려진 키만, 숫자는 숫자·범위 안일 때만, 배열은 통째로 교체. 틀린 값은 기본값 유지
  const RANGES = { min_base: [0, 1e7], min_market: [0, 1e7], growth_pct: [0, 1000], pp: [0, 100], top: [1, 50], share_pct: [0, 100], rise_pp: [0, 100], unclassified_pct: [0, 100] };
  function mergeRules(over) {
    const r = JSON.parse(JSON.stringify(DEFAULT_RULES));
    const rejected = [];
    if (!over || typeof over !== "object") return Object.assign(r, { _rejected: rejected });
    for (const k of Object.keys(over)) {
      if (!(k in r)) { rejected.push(k); continue; }
      if (k === "version") { if (typeof over[k] === "string") r[k] = over[k]; else rejected.push(k); continue; }
      if (Array.isArray(r[k])) { if (Array.isArray(over[k]) && over[k].every((x) => typeof x === "string")) r[k] = over[k].slice(); else rejected.push(k); continue; }
      if (!over[k] || typeof over[k] !== "object") { rejected.push(k); continue; }
      for (const kk of Object.keys(over[k])) {
        const v = over[k][kk], rg = RANGES[kk];
        if (!(kk in r[k]) || typeof v !== "number" || !Number.isFinite(v) || (rg && (v < rg[0] || v > rg[1])) || (kk === "top" && !Number.isInteger(v))) rejected.push(`${k}.${kk}`);
        else r[k][kk] = v;
      }
    }
    return Object.assign(r, { _rejected: rejected });
  }

  const isNum = (v) => typeof v === "number" && Number.isFinite(v);
  // 임계값 비교는 부동소수 오차(예: 900/1000-1 = -0.09999…)를 없애고 한다: 경계값과 같으면 기준 충족
  const atLeast = (x, lim) => x + 1e-9 >= lim;
  const fmtN = (v) => (isNum(v) ? v.toLocaleString("ko-KR") : "—");
  const pct1 = (v) => (Math.abs(v) * 100).toFixed(1);
  const sgn = (v) => (v > 0 ? "+" : v < 0 ? "−" : "±");
  const growth = (c, p) => (!isNum(c) || !isNum(p) ? null : p === 0 ? NaN : c / p - 1);
  const shareOf = (n, d) => (!isNum(n) || !isNum(d) ? null : d === 0 ? NaN : n / d);
  // 한국어 조사 (받침 유무). 영문·숫자로 끝나면 읽는 소리 기준으로 판정
  function josa(word, withB, withoutB) {
    const s = String(word).trim();
    const core = s.replace(/[\s)）\]"'·.]+$/, "");  // "현대엘리베이터(주)" → 마지막 소리 "주"
    const ch = core.charCodeAt(core.length - 1);
    if (ch >= 0xac00 && ch <= 0xd7a3) return s + (((ch - 0xac00) % 28) ? withB : withoutB);
    const hasB = /[0136789lmnrtkp]/i.test(core.slice(-1));  // 영·일·삼·육·칠·팔·엘·엠·엔·알·(킷)·(크)·(프)
    return s + (hasB ? withB : withoutB);
  }
  const iga = (w) => josa(w, "이", "가");
  const eunneun = (w) => josa(w, "은", "는");
  const byRankThenId = (a, b) => b.rank - a.rank || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

  /**
   * facts = {
   *   period: { label, cmpLabel, comparable, cautions: [{title,text,link}] },
   *   metrics: [{ key, name, cur, prev, provisional, held: 사유|null, caution, link,
   *               segments: [{i,name,cur,prev,link}], regions: [...], makers: [{i,name,cur,prev,link}],
   *               makerSeg: [{seg,segName,i,name,cur,prev,segCur,segPrev,link}] }],
   *   quality: [{ key, name, num, den, prevNum, prevDen, denName, hint, link }],
   *   selectedMaker: index|null,
   * }
   * 반환: { rules, signals, suppressed, summary }
   *  - flagged = 임계값을 넘고 상한 안에서 표시되는 신호 (기준 초과 건수). 보합·참고·선택 제조사 별도 고정은 flagged 아님
   *  - summary.candidates/shown/capped = 임계값 충족 후보 / 표시 / 상한으로 빠진 수
   */
  function buildSignals(facts, rulesOver) {
    const R = mergeRules(rulesOver);
    const P = facts.period || {};
    const out = [];
    const suppressed = { small_base: 0, no_compare: 0, held: 0 };
    let candidates = 0, capped = 0;
    const cmp = P.cmpLabel || "비교 기간";
    const sel = facts.selectedMaker === undefined ? null : facts.selectedMaker;

    if (!P.comparable) {
      out.push({ id: "info:no-compare", cat: "info", dir: "info", flagged: false, rank: 0, title: "비교 기간 자료 없음",
        text: `${P.label || "선택 기간"}의 ${cmp} 자료가 없어 증감 신호를 만들지 않았습니다. 기준 월이나 비교 기준을 바꿔 보세요.` });
    }

    (facts.metrics || []).forEach((m) => {
      const base = { metric: m.key, provisional: !!m.provisional, caution: m.caution || "" };
      const provTail = m.provisional ? " API 수집분이 포함돼 잠정입니다." : "";
      if (m.held) {  // 부분 월 등으로 이 지표의 증감·점유율 신호 보류
        suppressed.held++;
        out.push(Object.assign({ id: `held:${m.key}`, cat: "info", dir: "info", flagged: false, held: true, rank: 0, title: `${m.name} 신호 보류`, text: m.held, link: m.link }, base));
        return;
      }
      if (!P.comparable) return;

      // 1) 시장 전체 증감 (상한 없음). 기준 안이면 보합(참고)
      {
        const g = growth(m.cur, m.prev);
        if (g === null) suppressed.no_compare++;
        else if (!isNum(m.prev) || m.prev < R.market.min_base || Number.isNaN(g)) {
          suppressed.small_base++;
          out.push(Object.assign({ id: `market:${m.key}`, cat: "market", dir: "info", flagged: false, rank: 0, cur: m.cur, prev: m.prev, delta: g, diff: isNum(m.prev) ? m.cur - m.prev : null,
            title: `${m.name} 시장 · 표본 부족`, text: `${m.name} ${cmp} 실적 ${fmtN(m.prev)}대가 기준(${fmtN(R.market.min_base)}대) 미만이라 증감 신호를 만들지 않았습니다.`, link: m.link }, base));
        } else {
          const big = atLeast(Math.abs(g) * 100, R.market.growth_pct);
          const diff = m.cur - m.prev;
          const dir = !big ? "flat" : g > 0 ? "up" : "down";
          if (big) candidates++;
          let text;
          if (!big) text = `${m.name} ${fmtN(m.prev)} → ${fmtN(m.cur)}대(${sgn(g)}${pct1(g)}%). 시장 증감 신호 기준인 ±${R.market.growth_pct}% 이내입니다.`;
          else if (m.key === "MOD_M" && m.provisional) text = `${P.label} 현재 수집분에서 M kit(최초 적격 수시검사 관측)는 ${fmtN(m.cur)}대로 ${cmp} ${fmtN(m.prev)}대보다 ${fmtN(Math.abs(diff))}대(${pct1(g)}%) ${g > 0 ? "많습니다" : "적습니다"}. API 수집분은 이후 승인분에 따라 달라질 수 있습니다.`;
          else text = `${eunneun(m.name)} ${cmp} ${fmtN(m.prev)}대에서 ${fmtN(m.cur)}대로 ${fmtN(Math.abs(diff))}대 ${g > 0 ? "늘었습니다" : "줄었습니다"}(${sgn(g)}${pct1(g)}%).${provTail}`;
          out.push(Object.assign({ id: `market:${m.key}`, cat: "market", dir, flagged: big, rank: Math.abs(diff), cur: m.cur, prev: m.prev, delta: g, diff, unit: "%",
            title: `${m.name} 시장 ${dir === "up" ? "증가" : dir === "down" ? "감소" : "보합"}`, text, link: m.link }, base));
        }
      }

      // 2) 세그먼트·지역별 증감: 기준 충족 후보를 절대 증감 대수 순(동률은 id), 지표별 상한
      [["segment", m.segments, R.segment], ["region", m.regions, R.region]].forEach(([cat, rows, rr]) => {
        if (!rows) return;
        const cand = [];
        rows.forEach((r) => {
          const g = growth(r.cur, r.prev);
          if (g === null) return;
          if (!isNum(r.prev) || r.prev < rr.min_base || Number.isNaN(g)) { if (isNum(r.cur) && r.cur >= rr.min_base) suppressed.small_base++; return; }
          if (!atLeast(Math.abs(g) * 100, rr.growth_pct)) return;
          const diff = r.cur - r.prev;
          cand.push(Object.assign({ id: `${cat}:${m.key}:${r.i}`, cat, dir: g > 0 ? "up" : "down", flagged: true, rank: Math.abs(diff), cur: r.cur, prev: r.prev, delta: g, diff, unit: "%",
            title: `${r.name} ${m.name} ${g > 0 ? "증가" : "감소"}`,
            text: `${r.name} ${eunneun(m.name)} ${cmp} ${fmtN(r.prev)}대에서 ${fmtN(r.cur)}대로 ${fmtN(Math.abs(diff))}대 ${g > 0 ? "늘었습니다" : "줄었습니다"}(${sgn(g)}${pct1(g)}%).${provTail}`,
            link: r.link }, base));
        });
        cand.sort(byRankThenId);
        candidates += cand.length; capped += Math.max(0, cand.length - rr.top);
        out.push(...cand.slice(0, rr.top));
      });

      // 3) 제조사 점유율 변화: 분모 = 같은 필터 시장 전체(기타·미상 포함), 기타·미상은 대상 제외. 절대 %p 순·상한.
      //    선택 제조사는 상한·건수와 무관하게 별도 고정(pinned, flagged 아님)으로 덧붙인다
      const shareCands = (rows, totC, totP, rr, cat, segName, segI) => {
        const res = { cand: [], pin: null };
        if (!rows || !isNum(totC) || !isNum(totP)) return res;
        if (totC < rr.min_market || totP < rr.min_market) { if (rows.length) suppressed.small_base++; return res; }
        rows.forEach((r) => {
          if ((R.exclude_makers || []).includes(r.name)) return;
          const s = shareOf(r.cur, totC), sp = shareOf(r.prev, totP);
          if (!isNum(s) || !isNum(sp)) return;
          const dpp = (s - sp) * 100;
          const big = atLeast(Math.abs(dpp), rr.pp);
          const where = segName ? `${segName} ` : "";
          const obs = m.key === "MOD_M" ? `${where}M kit 관측 중 ${r.name} 설치 제조사 비중` : `${where}${m.name} 중 ${r.name} 점유율`;
          const sig = Object.assign({ id: `${cat}:${m.key}:${segI === undefined ? "" : segI + ":"}${r.i}`, cat, dir: !big ? "flat" : dpp > 0 ? "up" : "down", flagged: big, rank: Math.abs(dpp),
            maker: r.i, seg: segI, cur: s, prev: sp, delta: dpp / 100, unit: "%p", num: r.cur, den: totC, prevNum: r.prev, prevDen: totP, diff: r.cur - r.prev,
            title: `${r.name} ${where}${m.name} 점유율 ${!big ? "변화 작음" : dpp > 0 ? "상승" : "하락"}`,
            text: big ? `${iga(obs)} ${(sp * 100).toFixed(1)}%에서 ${(s * 100).toFixed(1)}%로 ${Math.abs(dpp).toFixed(1)}%p ${dpp > 0 ? "상승" : "하락"}했습니다(${fmtN(r.prev)} → ${fmtN(r.cur)}대).${provTail}`
              : `${iga(obs)} ${(sp * 100).toFixed(1)}%에서 ${(s * 100).toFixed(1)}%로 ${sgn(dpp)}${Math.abs(dpp).toFixed(1)}%p 변해 기준(±${rr.pp}%p) 이내입니다(${fmtN(r.prev)} → ${fmtN(r.cur)}대).`,
            link: r.link }, base);
          if (big) res.cand.push(sig);
          if (r.i === sel) res.pin = sig;
        });
        return res;
      };
      const pinAdd = (pins, shownIds) => pins.forEach((pn) => {
        if (shownIds.has(pn.id)) { out.find((x) => x.id === pn.id).pinned = true; return; }
        out.push(Object.assign({}, pn, { flagged: false, pinned: true, exceeded: pn.flagged }));
      });
      {
        const r = shareCands(m.makers, m.cur, m.prev, R.share, "share");
        r.cand.sort(byRankThenId);
        candidates += r.cand.length; capped += Math.max(0, r.cand.length - R.share.top);
        const shown = r.cand.slice(0, R.share.top); out.push(...shown);
        pinAdd(r.pin ? [r.pin] : [], new Set(shown.map((x) => x.id)));
      }
      if (m.makerSeg && m.makerSeg.length) {
        const bySeg = new Map();
        m.makerSeg.forEach((x) => { if (!bySeg.has(x.seg)) bySeg.set(x.seg, { name: x.segName, cur: x.segCur, prev: x.segPrev, rows: [] }); bySeg.get(x.seg).rows.push(x); });
        const all = [], pins = [];
        bySeg.forEach((s, segI) => { const r = shareCands(s.rows, s.cur, s.prev, R.share_segment, "share_segment", s.name, segI); all.push(...r.cand); if (r.pin) pins.push(r.pin); });
        all.sort(byRankThenId);
        candidates += all.length; capped += Math.max(0, all.length - R.share_segment.top);
        const shown = all.slice(0, R.share_segment.top); out.push(...shown);
        pinAdd(pins, new Set(shown.map((x) => x.id)));
      }
    });

    // 4) 데이터 품질: 비중형(비중 ≥ 기준)과 상승형(비교 기간보다 rise_pp 이상 상승)을 따로 판정
    (facts.quality || []).forEach((q) => {
      const s = shareOf(q.num, q.den);
      if (!isNum(s)) return;
      const sp = isNum(q.prevDen) && q.prevDen > 0 ? shareOf(q.prevNum, q.prevDen) : null;
      const lim = q.key === "unclassified" ? R.quality.unclassified_pct : R.quality.share_pct;
      const rise = isNum(sp) ? (s - sp) * 100 : null;
      const high = atLeast(s * 100, lim), rising = rise !== null && atLeast(rise, R.quality.rise_pp);
      if (!high && !rising) return;
      candidates++;
      const trig = [high ? "비중" : null, rising ? "상승" : null].filter(Boolean);
      out.push({ id: `quality:${q.key}`, cat: "quality", dir: "warn", flagged: true, trigger: trig, rank: s, cur: s, prev: isNum(sp) ? sp : null, delta: rise === null ? null : rise / 100, unit: "%p",
        num: q.num, den: q.den, prevNum: q.prevNum, prevDen: q.prevDen,
        title: `데이터 품질 · ${q.name} (${trig.join("·")} 기준)`,
        text: `${q.name} ${fmtN(q.num)}/${fmtN(q.den)}대(${(s * 100).toFixed(1)}%, 분모 = ${q.denName || "같은 조건 전체"})${rise !== null ? `, ${cmp} ${(sp * 100).toFixed(1)}% 대비 ${sgn(rise)}${Math.abs(rise).toFixed(1)}%p` : ""}. ${q.hint || ""}`.trim(),
        link: q.link });
    });

    (P.cautions || []).forEach((c, k) => out.push({ id: `info:caution:${k}`, cat: "info", dir: "info", flagged: false, rank: 0, title: c.title, text: c.text, link: c.link }));

    // 정렬: 기준 초과(표시) → 구분 → 절대 크기 → id. 선택 제조사 고정은 flagged가 아니라 이 순서에 영향 없음
    out.sort((a, b) => (b.flagged - a.flagged) || CAT_ORDER[a.cat] - CAT_ORDER[b.cat] || byRankThenId(a, b));
    const flagged = out.filter((s) => s.flagged);
    const conf = flagged.filter((s) => !s.provisional);
    return {
      rules: R, signals: out, suppressed,
      summary: { total: flagged.length, candidates, shown: flagged.length, capped,
        up: conf.filter((s) => s.dir === "up").length, down: conf.filter((s) => s.dir === "down").length,
        provisional: flagged.filter((s) => s.provisional && s.cat !== "quality").length, warn: flagged.filter((s) => s.dir === "warn").length,
        pinned: out.filter((s) => s.pinned).length },
    };
  }

  const CAT_ORDER = { market: 0, share: 1, segment: 2, region: 3, share_segment: 4, quality: 5, info: 6 };
  /** 요약 카드용 n건 (표시 신호 중에서): 확정 시장 신호 → 확정 나머지를 구분별로 번갈아(점유율 → 세그먼트 → 품질 → 지역 → 세그먼트 내 점유율) → 같은 순서로 잠정 */
  function pickTop(signals, n) {
    const f = signals.filter((s) => s.flagged);
    const picked = [];
    [false, true].forEach((prov) => {
      const g = f.filter((s) => !!s.provisional === prov);
      g.filter((s) => s.cat === "market").forEach((s) => { if (picked.length < n) picked.push(s); });
      const queues = ["share", "segment", "quality", "region", "share_segment"].map((c) => g.filter((s) => s.cat === c).sort(byRankThenId));
      while (picked.length < n && queues.some((q) => q.length)) queues.forEach((q) => { if (picked.length < n && q.length) picked.push(q.shift()); });
    });
    return picked;
  }

  const API = { DEFAULT_RULES, CAT_ORDER, mergeRules, buildSignals, pickTop, josa };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else root.EMI_INSIGHTS = API;
})(typeof window !== "undefined" ? window : this);
