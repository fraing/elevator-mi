/* Elevator Market Intelligence · V0.8 자동 인사이트 (Market Signals)
 * 유료 AI API 없이 규칙(기준 기간·임계값)만으로 시장 변화를 문장으로 만든다.
 * 입력(facts)은 app.js가 화면과 같은 필터·같은 agg()로 계산한 숫자만 받는다. 이 파일은 숫자를 새로 집계하지 않는다.
 * 브라우저: window.EMI_INSIGHTS / Node 테스트: require("../src/insights.js")
 * 정의·임계값: docs/CONTRACT_PROPOSAL_V0.8_INSIGHTS.md (GPT 합의 전 초안)
 */
(function (root) {
  "use strict";

  // 기본 임계값 (합의 전 초안). metadata.insight_rules가 있으면 키 단위로 덮어쓴다
  const DEFAULT_RULES = {
    version: "v0.8-draft-2026-12-15",
    market: { min_base: 100, growth_pct: 5 },               // NI·RM·M kit 시장 전체 증감
    segment: { min_base: 100, growth_pct: 10, top: 3 },     // APT / APT外 / STO 세그먼트별 증감
    region: { min_base: 100, growth_pct: 15, top: 3 },      // 시도별 증감
    share: { min_market: 300, pp: 1.0, top: 3 },            // 제조사 M/S 변화 (시장 전체)
    share_segment: { min_market: 300, pp: 2.0, top: 3 },    // 제조사 M/S 변화 (세그먼트 안)
    quality: { share_pct: 1.0, rise_pp: 0.5, unclassified_pct: 0.5 },
    exclude_makers: ["기타", "미상"],                         // M/S 신호 대상에서 뺄 묶음 (분모에는 포함)
  };

  function mergeRules(over) {
    const r = JSON.parse(JSON.stringify(DEFAULT_RULES));
    if (!over || typeof over !== "object") return r;
    for (const k of Object.keys(over)) {
      if (r[k] && typeof r[k] === "object" && !Array.isArray(r[k]) && over[k] && typeof over[k] === "object") Object.assign(r[k], over[k]);
      else r[k] = over[k];
    }
    return r;
  }

  const isNum = (v) => typeof v === "number" && Number.isFinite(v);
  // 임계값 비교는 부동소수 오차(예: 900/1000-1 = -0.09999…)를 없애고 한다: 경계값과 같으면 기준 충족
  const atLeast = (x, lim) => x + 1e-9 >= lim;
  const fmtN = (v) => (isNum(v) ? v.toLocaleString("ko-KR") : "—");
  const pct1 = (v) => (Math.abs(v) * 100).toFixed(1);
  // 증감률: 비교값이 없으면 null, 0이면 NaN(계산 불가)
  const growth = (c, p) => (!isNum(c) || !isNum(p) ? null : p === 0 ? NaN : c / p - 1);
  const shareOf = (n, d) => (!isNum(n) || !isNum(d) ? null : d === 0 ? NaN : n / d);
  // 한국어 조사 (받침 유무). 영문·숫자로 끝나면 읽는 소리 기준으로 대략 판정
  function josa(word, withB, withoutB) {
    const s = String(word).trim();
    const core = s.replace(/[\s)）\]"'·.]+$/, "");  // "현대엘리베이터(주)" → 마지막 소리 "주"
    const ch = core.charCodeAt(core.length - 1);
    if (ch >= 0xac00 && ch <= 0xd7a3) return s + (((ch - 0xac00) % 28) ? withB : withoutB);
    const hasB = /[0136789lmnr]/i.test(core.slice(-1));  // 영·일·삼·육·칠·팔·엘·엠·엔·알
    return s + (hasB ? withB : withoutB);
  }
  const iga = (w) => josa(w, "이", "가");
  const eunneun = (w) => josa(w, "은", "는");

  /**
   * facts = {
   *   period: { label, cmpLabel, comparable, partial, apiMetrics: ["NI","RM","MOD_M"], cautions: [문구] },
   *   metrics: [{ key, name, unit, cur, prev, provisional, segments: [{i,name,cur,prev}], regions: [...],
   *               makers: [{i,name,cur,prev}], makerSeg: [{seg,segName,i,name,cur,prev,segCur,segPrev}] }],
   *   quality: [{ key, name, num, den, prevNum, prevDen, link }],
   *   focusMaker: index, selectedMaker: index|null,
   * }
   * 반환: { rules, signals: [...], suppressed: {small_base, no_compare}, summary }
   */
  function buildSignals(facts, rulesOver) {
    const R = mergeRules(rulesOver);
    const P = facts.period || {};
    const out = [];
    const suppressed = { small_base: 0, no_compare: 0 };
    const cmp = P.cmpLabel || "비교 기간";

    if (!P.comparable) {
      out.push({ id: "info:no-compare", cat: "info", dir: "info", flagged: false, title: "비교 기간 자료 없음",
        text: `${P.label || "선택 기간"}의 ${cmp} 자료가 없어 증감 신호를 만들지 않았습니다. 기준 월이나 비교 기준을 바꿔 보세요.`, score: 0 });
    }

    (facts.metrics || []).forEach((m) => {
      const prov = "";  // 잠정 여부는 provisional 필드로 화면 배지 표시
      // 1) 시장 전체 증감: 임계값 밖이면 성장/감소 신호, 안이면 보합(요약용, 신호 아님)
      if (P.comparable) {
        const g = growth(m.cur, m.prev);
        if (g === null) suppressed.no_compare++;
        else if (!isNum(m.prev) || m.prev < R.market.min_base || Number.isNaN(g)) {
          suppressed.small_base++;
          out.push({ id: `market:${m.key}`, cat: "market", dir: "info", flagged: false, metric: m.key, cur: m.cur, prev: m.prev, delta: g,
            title: `${m.name} 시장`, text: `${m.name} ${cmp} 실적 ${fmtN(m.prev)}대가 기준(${fmtN(R.market.min_base)}대) 미만이라 증감 신호를 만들지 않았습니다.`, score: 0, link: m.link });
        } else {
          const big = atLeast(Math.abs(g) * 100, R.market.growth_pct);
          const dir = !big ? "flat" : g > 0 ? "up" : "down";
          out.push({ id: `market:${m.key}`, cat: "market", dir, flagged: big, metric: m.key, cur: m.cur, prev: m.prev, delta: g, unit: "%",
            title: `${m.name} 시장 ${dir === "up" ? "성장" : dir === "down" ? "감소" : "보합"}${prov}`,
            text: big ? `${cmp} 대비 ${iga(m.name + " 실적")} ${pct1(g)}% ${g > 0 ? "증가" : "감소"}했습니다 (${fmtN(m.prev)} → ${fmtN(m.cur)}대).`
              : `${cmp} 대비 ${m.name} 실적 변화가 ${g >= 0 ? "+" : "-"}${pct1(g)}%로 기준(±${R.market.growth_pct}%) 안입니다 (${fmtN(m.prev)} → ${fmtN(m.cur)}대).`,
            score: big ? 100 + Math.abs(g) * 100 : 0, link: m.link, caution: m.caution });
        }
      }

      // 2) 세그먼트·지역별 증감: 기준 이상만, 절대 증감 대수 큰 순 top N
      [["segment", m.segments, R.segment], ["region", m.regions, R.region]].forEach(([cat, rows, rr]) => {
        if (!P.comparable || !rows) return;
        const cand = [];
        rows.forEach((r) => {
          const g = growth(r.cur, r.prev);
          if (g === null) return;
          if (!isNum(r.prev) || r.prev < rr.min_base || Number.isNaN(g)) { if (isNum(r.cur) && r.cur >= rr.min_base) suppressed.small_base++; return; }
          if (!atLeast(Math.abs(g) * 100, rr.growth_pct)) return;
          cand.push({ r, g, abs: Math.abs(r.cur - r.prev) });
        });
        cand.sort((a, b) => b.abs - a.abs).slice(0, rr.top).forEach(({ r, g, abs }) => {
          out.push({ id: `${cat}:${m.key}:${r.i}`, cat, dir: g > 0 ? "up" : "down", flagged: true, metric: m.key, cur: r.cur, prev: r.prev, delta: g, unit: "%",
            title: `${r.name} ${m.name} ${g > 0 ? "증가" : "감소"}${prov}`,
            text: `${r.name} ${iga(m.name + " 실적")} ${cmp} 대비 ${pct1(g)}% ${g > 0 ? "증가" : "감소"}했습니다 (${fmtN(r.prev)} → ${fmtN(r.cur)}대, ${g > 0 ? "+" : "-"}${fmtN(abs)}대).`,
            score: 50 + Math.min(40, abs / Math.max(1, m.cur || 1) * 100), link: r.link, caution: m.caution });
        });
      });

      // 3) 제조사 M/S 변화 (분모 = 같은 필터의 시장 전체, 기타·미상 포함). 선택 제조사는 기준 밖이어도 고정 표시
      const shareRule = (rows, totC, totP, rr, cat, segName, segI) => {
        if (!P.comparable || !rows || !isNum(totC) || !isNum(totP)) return;
        if (totC < rr.min_market || totP < rr.min_market) { if (rows.length) suppressed.small_base++; return; }
        const cand = [];
        rows.forEach((r) => {
          if ((R.exclude_makers || []).includes(r.name)) return;
          const s = shareOf(r.cur, totC), sp = shareOf(r.prev, totP);
          if (!isNum(s) || !isNum(sp)) return;
          const dpp = (s - sp) * 100;
          const pinned = facts.selectedMaker === r.i;
          if (!atLeast(Math.abs(dpp), rr.pp) && !pinned) return;
          cand.push({ r, s, sp, dpp, pinned, big: atLeast(Math.abs(dpp), rr.pp) });
        });
        cand.sort((a, b) => (b.pinned - a.pinned) || Math.abs(b.dpp) - Math.abs(a.dpp)).slice(0, rr.top + (cand.some((c) => c.pinned && !c.big) ? 1 : 0)).forEach((c) => {
          const where = segName ? `${segName} ` : "";
          out.push({ id: `${cat}:${m.key}:${segI === undefined ? "" : segI + ":"}${c.r.i}`, cat, dir: !c.big ? "flat" : c.dpp > 0 ? "up" : "down", flagged: c.big, pinned: c.pinned,
            metric: m.key, maker: c.r.i, cur: c.s, prev: c.sp, delta: c.dpp / 100, unit: "%p",
            title: `${c.r.name} ${where}${m.name} M/S ${!c.big ? "변화 작음" : c.dpp > 0 ? "상승" : "하락"}${prov}`,
            text: c.big ? `${c.r.name}의 ${where}${m.name} 시장점유율이 ${Math.abs(c.dpp).toFixed(1)}%p ${c.dpp > 0 ? "증가" : "감소"}했습니다 (${(c.sp * 100).toFixed(1)}% → ${(c.s * 100).toFixed(1)}%, ${fmtN(c.r.prev)} → ${fmtN(c.r.cur)}대).`
              : `선택한 ${c.r.name}의 ${where}${m.name} 시장점유율 변화는 ${c.dpp >= 0 ? "+" : "-"}${Math.abs(c.dpp).toFixed(1)}%p로 기준(±${rr.pp}%p) 안입니다 (${(c.sp * 100).toFixed(1)}% → ${(c.s * 100).toFixed(1)}%).`,
            score: c.big ? 60 + Math.abs(c.dpp) * 5 : 1, link: c.r.link, caution: m.caution });
        });
      };
      shareRule(m.makers, m.cur, m.prev, R.share, "share");
      if (m.makerSeg) {
        const bySeg = new Map();
        m.makerSeg.forEach((x) => { if (!bySeg.has(x.seg)) bySeg.set(x.seg, { name: x.segName, cur: x.segCur, prev: x.segPrev, rows: [] }); bySeg.get(x.seg).rows.push(x); });
        const segOut = [];
        const before = out.length;
        bySeg.forEach((s, segI) => shareRule(s.rows, s.cur, s.prev, R.share_segment, "share_segment", s.name, segI));
        // 세그먼트 M/S 신호는 지표별로 모아 다시 top N (선택 제조사 고정 유지)
        segOut.push(...out.splice(before));
        segOut.sort((a, b) => ((b.pinned ? 1 : 0) - (a.pinned ? 1 : 0)) || Math.abs(b.delta) - Math.abs(a.delta));
        const pinnedExtra = segOut.filter((x) => x.pinned && !x.flagged).length;
        out.push(...segOut.slice(0, R.share_segment.top + pinnedExtra));
      }
    });

    // 4) 데이터 품질: 비중이 기준 이상이거나 비교 기간보다 기준 이상 높아지면 경고
    const provKeys = new Set((facts.metrics || []).filter((m) => m.provisional).map((m) => m.key));
    out.forEach((x) => { if (x.metric && provKeys.has(x.metric)) x.provisional = true; });

    (facts.quality || []).forEach((q) => {
      const s = shareOf(q.num, q.den), sp = shareOf(q.prevNum, q.prevDen);
      if (!isNum(s)) return;
      const lim = q.key === "unclassified" ? R.quality.unclassified_pct : R.quality.share_pct;
      const rise = isNum(sp) ? (s - sp) * 100 : null;
      const high = atLeast(s * 100, lim), rising = rise !== null && atLeast(rise, R.quality.rise_pp);
      if (!high && !rising) return;
      out.push({ id: `quality:${q.key}`, cat: "quality", dir: "warn", flagged: true, cur: s, prev: isNum(sp) ? sp : null, delta: rise === null ? null : rise / 100, unit: "%p",
        title: `데이터 품질 · ${q.name}`,
        text: `${eunneun(q.name)} ${fmtN(q.num)}대로 ${q.denName || "같은 조건 전체"}의 ${(s * 100).toFixed(1)}%입니다${rising ? ` (${cmp} ${(sp * 100).toFixed(1)}%보다 ${rise.toFixed(1)}%p 높음)` : ""}. ${q.hint || ""}`.trim(),
        score: 40 + s * 100, link: q.link });
    });

    (P.cautions || []).forEach((c, k) => out.push({ id: `info:caution:${k}`, cat: "info", dir: "info", flagged: false, title: c.title, text: c.text, score: 0, link: c.link }));

    // 정렬: 기준 초과 → 선택 제조사 고정 → 구분 우선순위 → 크기
    out.sort((a, b) => (b.flagged - a.flagged) || ((b.pinned ? 1 : 0) - (a.pinned ? 1 : 0)) || CAT_ORDER[a.cat] - CAT_ORDER[b.cat] || b.score - a.score);
    const flagged = out.filter((s) => s.flagged);
    return {
      rules: R, signals: out, suppressed,
      summary: { total: flagged.length, up: flagged.filter((s) => s.dir === "up").length, down: flagged.filter((s) => s.dir === "down").length,
        warn: flagged.filter((s) => s.dir === "warn").length },
    };
  }

  const CAT_ORDER = { market: 0, share: 1, segment: 2, region: 3, share_segment: 4, quality: 5, info: 6 };
  /** 요약 카드용 상위 n건: 기준을 넘은 시장 전체 신호를 먼저, 나머지는 구분별로 번갈아(M/S → 세그먼트 → 품질 → 지역 → 세그먼트 내 M/S) 크기 순 */
  function pickTop(signals, n) {
    const f = signals.filter((s) => s.flagged);
    const picked = f.filter((s) => s.cat === "market" || s.pinned);
    const queues = ["share", "segment", "quality", "region", "share_segment"].map((c) => f.filter((s) => s.cat === c && !s.pinned).sort((a, b) => b.score - a.score));
    while (picked.length < n && queues.some((q) => q.length)) queues.forEach((q) => { if (picked.length < n && q.length) picked.push(q.shift()); });
    return picked.slice(0, n);
  }

  const API = { DEFAULT_RULES, CAT_ORDER, mergeRules, buildSignals, pickTop, josa };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else root.EMI_INSIGHTS = API;
})(typeof window !== "undefined" ? window : this);
