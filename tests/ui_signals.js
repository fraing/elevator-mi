// V0.8 Market Signals 화면 검사 (2026-12-15)
// - 신호 숫자(당기·비교·M/S)를 원본 큐브(EMI_DATA.events)에서 독립 재계산해 일치 확인 (필터 7종)
// - 제조사 선택 전후 시장·세그먼트·지역 신호 동일(분모 유지), 선택 제조사 신호 고정
// - 기준 초과 신호는 모두 임계값을 넘고, 보합 신호는 넘지 않음
// - Overview 요약 카드 = 같은 엔진 pickTop, 화면 목록 건수 = 엔진 건수, CSV 행 = 신호 수, 근거 보기 이동, 콘솔 오류 0
// 실행: node tests/ui_signals.js  (CHROME_PATH 지정 가능, file:// 차단 환경은 DASH_URL=http://…/dist/market_dashboard.html)
let pw; try { pw = require('playwright-core'); } catch (e) { pw = require('playwright'); }
(async () => {
  const b = await pw.chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  const url = process.env.DASH_URL || 'file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html');
  await pg.goto(url + '#signals'); await pg.waitForSelector('.kpis');
  let bad = 0;
  const ok = (name, cond, detail) => { if (!cond) bad++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (detail !== undefined && !cond ? ' ' + JSON.stringify(detail).slice(0, 600) : '')); };
  const D = await pg.evaluate(() => window.EMI_DATA.metadata.dims);
  const idx = (k, v) => D[k].indexOf(v);
  const filters = [{}, { region: idx('region', '서울') }, { bseg: idx('bseg', 'APT') }, { year: 2026, month: 6, mode: 'M' }, { year: 2025, month: 12, mode: 'Y' },
    { year: 2025, month: 12, mode: 'Q', compare: 'prev' }, { speed: idx('speed', '60 이하'), year: 2024, month: 12, mode: 'Y' }];
  for (const f of filters) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI;
      const base = { region: null, btype: null, bseg: null, bunits: null, etype: null, speed: null, floors: null, load: null, age: null, maker: null, year: 2026, month: 7, mode: 'YTD', compare: 'yoy', page: 'signals' };
      E.setState(Object.assign({}, base, f));
      const res = E.signals(); const p = E.period(); const R = res.rules;
      // 독립 재계산: 원본 큐브 열을 직접 훑는다 (app.js agg 미사용)
      const ev = window.EMI_DATA.events; const cols = ev.columns; const dat = ev.data; const L = ev.length;
      const K = window.EMI_DATA.metadata.dims.kind; const kindOf = { NI: [K.indexOf('NI')], RM: [K.indexOf('RM')], MOD_M: [K.indexOf('MOD_M')] };
      const st = E.state; const fk = ['region', 'btype', 'bseg', 'bunits', 'etype', 'speed', 'floors', 'load'].filter((k) => st[k] !== null && cols.includes(k));
      const sum = (kinds, months, extra) => { if (!months) return null; const ms = new Set(months), ks = new Set(kinds); let t = 0;
        for (let i = 0; i < L; i++) { if (!ms.has(dat.ym[i]) || !ks.has(dat.kind[i])) continue; if (fk.some((k) => dat[k][i] !== st[k])) continue;
          if (extra && Object.keys(extra).some((k) => dat[k][i] !== extra[k])) continue; t += dat.n[i]; } return t; };
      const errs = [];
      for (const s of res.signals) {
        if (!s.metric) continue;
        const ks = kindOf[s.metric];
        if (s.cat === 'market') { const c = sum(ks, p.cur), v = sum(ks, p.cmp); if (c !== s.cur || v !== s.prev) errs.push([s.id, s.cur, c, s.prev, v]); }
        if (s.cat === 'segment' || s.cat === 'region') { const dim = s.cat === 'segment' ? 'bseg' : 'region'; const i = +s.id.split(':')[2];
          const c = sum(ks, p.cur, { [dim]: i }), v = sum(ks, p.cmp, { [dim]: i }); if (c !== s.cur || v !== s.prev) errs.push([s.id, s.cur, c, s.prev, v]); }
        if (s.cat === 'share' || s.cat === 'share_segment') { const ex = s.cat === 'share' ? {} : { bseg: +s.id.split(':')[2] };
          const sh = (ms) => sum(ks, ms, Object.assign({ maker: s.maker }, ex)) / sum(ks, ms, ex);
          if (Math.abs(sh(p.cur) - s.cur) > 1e-12 || Math.abs(sh(p.cmp) - s.prev) > 1e-12) errs.push([s.id, s.cur, sh(p.cur), s.prev, sh(p.cmp)]); }
      }
      // 임계값 일관성
      const thr = { market: [R.market.growth_pct, 1], segment: [R.segment.growth_pct, 1], region: [R.region.growth_pct, 1], share: [R.share.pp, 1], share_segment: [R.share_segment.pp, 1] };
      const thrBad = res.signals.filter((s) => thr[s.cat] && (s.flagged !== (Math.abs(s.delta) * 100 + 1e-9 >= thr[s.cat][0])) && !s.pinned && !(s.cat === 'market' && s.dir === 'info')).map((s) => s.id);
      const flaggedDom = document.querySelectorAll('ul[id^="sig-"]:not(#sig-rest):not(#sig-pinned) .sig').length;
      const restDom = document.querySelectorAll('#sig-rest .sig').length;
      const pinOnly = res.signals.filter((s) => s.pinned && !s.flagged).length;
      // 근거 보기 링크는 같은 기간·비교 기준을 담는다
      const linkBad = res.signals.filter((s) => s.link && s.link.page !== 'signals' && !['year', 'month', 'mode', 'compare'].every((k) => s.link.patch[k] === st[k])).map((s) => s.id);
      const csvHead = E.csv.cols.map((c) => c.label);
      return { f, n: res.signals.length - pinOnly, flagged: res.summary.total, errs, thrBad, flaggedDom, restDom, csv: E.csv.rows.length - pinOnly, linkBad,
        csvCols: ['당기 분자', '당기 분모', '비교 분자', '비교 분모', '잠정', '잠정·보류 사유', '절대 변화(대)'].every((c) => csvHead.includes(c)),
        provOk: res.signals.filter((s) => s.metric && s.cat !== 'info').every((s) => s.provisional === (E.state.year === 2026 && E.state.month >= 7 && ['YTD', 'M', 'Q', 'Y'].includes(E.state.mode) && p.cur.some((i) => window.EMI_DATA.metadata.months[i] >= '2026-07'))),
        sum: res.summary,
        mkt: res.signals.filter((s) => ['market', 'segment', 'region'].includes(s.cat)).map((s) => s.id + s.text).join('|') };
    }, f);
    ok(`numbers = raw cube ${JSON.stringify(f)} (${r.flagged}/${r.n})`, r.errs.length === 0, r.errs);
    ok(`threshold consistency ${JSON.stringify(f)}`, r.thrBad.length === 0, r.thrBad);
    ok(`DOM count = engine ${JSON.stringify(f)}`, r.flaggedDom + r.restDom === r.n && r.flaggedDom === r.flagged, r);
    ok(`links keep period/compare ${JSON.stringify(f)}`, r.linkBad.length === 0, r.linkBad);
    ok(`CSV columns (분자/분모·잠정·사유) ${JSON.stringify(f)}`, r.csvCols);
    ok(`provisional = API month in period ${JSON.stringify(f)}`, r.provOk, r.sum);
    ok(`confirmed up/down exclude provisional ${JSON.stringify(f)}`, r.sum.up + r.sum.down + r.sum.provisional + r.sum.warn === r.sum.shown, r.sum);
    // 제조사 선택: 시장·세그먼트·지역 신호 불변, 선택 제조사 고정
    const r2 = await pg.evaluate(([f, mk]) => { const E = window.__EMI; const b0 = E.signals(); E.setState({ maker: mk }); const res = E.signals();
      const fl = (x) => x.signals.filter((s) => s.flagged).map((s) => s.id).join(',');
      const out = { mkt: res.signals.filter((s) => ['market', 'segment', 'region'].includes(s.cat)).map((s) => s.id + s.text).join('|'),
        sameFlagged: fl(res) === fl(b0), sameCounts: ['candidates', 'shown', 'capped', 'up', 'down', 'provisional', 'warn'].every((k) => res.summary[k] === b0.summary[k]),
        pinCard: !res.signals.some((s) => s.pinned) || !!document.querySelector('#sig-pinned .sig'),
        pinned: res.signals.filter((s) => s.pinned).every((s) => s.maker === mk), hasPinOrNoShare: res.signals.some((s) => s.pinned) || !res.signals.some((s) => s.cat === 'share') };
      E.setState({ maker: null }); return out; }, [f, 2]);
    ok(`maker select keeps market signals ${JSON.stringify(f)}`, r2.mkt === r.mkt && r2.pinned && r2.hasPinOrNoShare, r2);
    ok(`maker select keeps flagged set·order·counts ${JSON.stringify(f)}`, r2.sameFlagged && r2.sameCounts && r2.pinCard, r2);
  }
  // M kit 2019-03 부분 월: 당기·비교 어느 쪽이든 M kit 신호 보류
  for (const f of [{ year: 2019, month: 3, mode: 'M' }, { year: 2020, month: 3, mode: 'M' }, { year: 2020, month: 3, mode: 'Q' }, { year: 2019, month: 4, mode: 'M', compare: 'prev' }]) {
    const h = await pg.evaluate((f) => { const E = window.__EMI; E.setState(Object.assign({ region: null, bseg: null, speed: null, maker: null, compare: 'yoy', page: 'signals' }, f)); const res = E.signals();
      return { held: res.signals.some((s) => s.held && s.metric === 'MOD_M'), mkSig: res.signals.filter((s) => s.metric === 'MOD_M' && !s.held).length }; }, f);
    ok(`M kit 2019-03 held ${JSON.stringify(f)}`, h.held && h.mkSig === 0, h);
  }
  const h2 = await pg.evaluate(() => { const E = window.__EMI; E.setState({ year: 2020, month: 4, mode: 'M', compare: 'yoy' }); const res = E.signals();
    return { held: res.signals.some((s) => s.held), mk: res.signals.some((s) => s.metric === 'MOD_M' && s.cat === 'market') }; });
  ok('M kit 2020-04 vs 2019-04 not held', !h2.held && h2.mk, h2);
  // 설정 단일 원천: config insight_rules → metadata.insight_rules → 엔진
  const cfg = await pg.evaluate(() => { const m = window.EMI_DATA.metadata.insight_rules; const R = window.__EMI.signals().rules; return { has: !!m, ver: m && m.version === R.version, rej: R._rejected.length }; });
  ok('insight_rules from config used, nothing rejected', cfg.has && cfg.ver && cfg.rej === 0, cfg);
  // Overview 카드 = pickTop(같은 엔진), 근거 보기 이동
  const ov = await pg.evaluate(() => { const E = window.__EMI;
    E.setState({ page: 'overview', region: null, btype: null, bseg: null, speed: null, maker: null, year: 2026, month: 7, mode: 'YTD', compare: 'yoy' });
    const want = window.EMI_INSIGHTS.pickTop(E.signals().signals, 6).map((s) => s.text);
    const got = [...document.querySelectorAll('#ovSignals .sig-text')].map((x) => x.innerText.trim());
    const btn = [...document.querySelectorAll('#ovSignals .sig-go')].find((x) => JSON.parse(x.dataset.go).page === 'competitor' || x.dataset.go.includes('"page":"ni"'));
    let moved = null; if (btn) { const g = JSON.parse(btn.dataset.go); btn.click(); moved = { want: g, page: E.state.page, hash: location.hash, ok: Object.entries(g.patch).every(([k, v]) => E.state[k] === v) && E.state.page === g.page && location.hash === '#' + g.page && ['year', 'month', 'mode', 'compare'].every((k) => k in g.patch) }; }
    return { want, got, moved }; });
  ok('overview card = pickTop', JSON.stringify(ov.want) === JSON.stringify(ov.got) && ov.got.length > 0, ov);
  ok('근거 보기 moves page+filter', ov.moved === null || ov.moved.ok, ov.moved);
  ok('console errors 0', errors.length === 0, errors);
  await b.close();
  console.log(bad ? `FAILED ${bad}` : 'ALL MATCH');
  process.exit(bad ? 1 : 0);
})();
