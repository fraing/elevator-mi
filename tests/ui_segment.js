// 건물용도별 물량 세그먼트 화면 검사 (V0.6·V0.7, 2026-12-14)
// NI / RM·MOD / Competitor 탭: 같은 필터에서 전체 = APT + APT外 + STO + 확인 필요, 세그먼트 막대 합 = 전체 KPI, 콘솔 오류 0
// 실행: NODE_PATH=... node tests/ui_segment.js  (SHOT_DIR 지정 시 스크린샷 저장)
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  await pg.goto('file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html') + '#ni'); await pg.waitForSelector('#tNi');
  const D = await pg.evaluate(() => ({ bseg: window.EMI_DATA.metadata.dims.bseg, btype: window.EMI_DATA.metadata.dims.btype, region: window.EMI_DATA.metadata.dims.region }));
  const idx = (arr, v) => arr.indexOf(v);
  const filters = [
    {},
    { region: idx(D.region, '서울') },
    { btype: idx(D.btype, '공동주택') },
    { btype: idx(D.btype, '단독주택') },
    { bseg: idx(D.bseg, 'STO') },
    { maker: 0 },
    { year: 2026, month: 7, mode: 'M' },   // V0.7 API 월
    { year: 2025, month: 12, mode: 'Y' },
  ];
  let bad = 0;
  for (const f of filters) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI;
      const base = { region: null, btype: null, bseg: null, speed: null, floors: null, maker: null, year: 2026, month: 7, mode: 'YTD' };
      const sumBar = (id) => { const o = echarts.getInstanceByDom(document.getElementById(id)).getOption(); const s = o.series[o.series.length - 1];
        return s.data.reduce((a, d) => a + ((d && d.value) || 0), 0); };
      const txt = (id) => (document.getElementById(id) || { innerText: '' }).innerText;
      const out = { f };
      E.setState(Object.assign({}, base, f, { page: 'ni' }));
      out.niKpi = +document.querySelector('.kpi .value').innerText.replace(/[^0-9]/g, '');
      out.niSeg = sumBar('niBtype'); out.niCheck = txt('niSegCheck');
      E.setState({ page: 'mod' });
      out.rmKpi = +document.querySelectorAll('.kpi .value')[0].innerText.replace(/[^0-9]/g, '');
      out.rmSeg = sumBar('modSegRm'); out.rmCheck = txt('modSegRmCheck'); out.potCheck = txt('modSegPotCheck') || (txt('modPotNICheck') + '\n' + txt('modPotRMCheck'));
      // 2026-12-15 MOD 개편: 잠재 도표가 NI 기반·RM 기반 두 개(modPotNI·modPotRM), 공통 잠재 KPI = 'MOD 잠재 (기준일)'
      const pk = [...document.querySelectorAll('.kpi')].find((k) => k.innerText.includes('잠재 RM·MOD') || k.innerText.includes('MOD 잠재 (기준일)'));
      out.potKpi = pk ? +pk.querySelector('.value').innerText.replace(/[^0-9]/g, '') : null;
      const ids = document.getElementById('modPotNI') ? ['modPotNI', 'modPotRM'] : ['modBtype'];
      const mbs = ids.map((id) => echarts.getInstanceByDom(document.getElementById(id)).getOption());
      out.potChart = mbs.reduce((t, mb) => t + mb.series.slice(0, 3).reduce((a, s) => a + s.data.reduce((x, y) => x + (y || 0), 0), 0), 0);
      out.potRows = mbs[0].yAxis[0].data.slice().reverse().join('/');
      E.setState({ page: 'competitor' });
      out.cpCheck = txt('cpSegCheck'); out.cpPotCheck = txt('cpSegPotCheck');
      const cp = echarts.getInstanceByDom(document.getElementById('cpSegPot')).getOption();
      out.cpPot = cp.series.reduce((a, s) => a + s.data.reduce((x, y) => x + (y || 0), 0), 0);
      out.cpRows = cp.yAxis[0].data.slice().reverse().join('/');
      return out;
    }, f);
    const checks = [r.niCheck, r.rmCheck, r.potCheck, r.cpCheck, r.cpPotCheck];
    const ok = checks.every((t) => t && !t.includes('불일치')) && r.niSeg === r.niKpi && r.rmSeg === r.rmKpi
      && r.potChart === r.potKpi && r.cpPot === r.potKpi && r.potRows === 'APT/APT外/STO/확인 필요' && r.cpRows === 'APT/APT外/STO/확인 필요';
    if (!ok) bad++;
    console.log((ok ? 'PASS ' : 'FAIL ') + JSON.stringify({ f: r.f, ni: [r.niKpi, r.niSeg], rm: [r.rmKpi, r.rmSeg], pot: [r.potKpi, r.potChart, r.cpPot] }));
    console.log('   ' + [r.niCheck, r.rmCheck, r.potCheck.split('\n')[0], r.cpCheck, r.cpPotCheck].join('\n   '));
  }
  // 세그먼트/상세 용도 전환과 선택 상세(건물용도 라벨 유지)
  const v = await pg.evaluate(() => {
    const E = window.__EMI; E.setState({ page: 'ni', region: null, btype: null, bseg: null, maker: null, year: 2026, month: 6, mode: 'YTD' });
    document.querySelector('[data-btview="btype"]').click();
    const o = echarts.getInstanceByDom(document.getElementById('niBtype')).getOption();
    const detailCats = o.xAxis[0].data.length;
    document.querySelector('[data-nidrill="btype"]').click();
    const drillRows = [...document.querySelectorAll('#tNiDrill tbody tr')].map((tr) => tr.children[0].innerText.trim());
    document.querySelector('[data-btview="seg"]').click();
    return { detailCats, drillHasBtype: drillRows.includes('공동주택') && drillRows.includes('제2종근린생활시설'), drillHasSeg: drillRows.includes('APT') };
  });
  const vok = v.detailCats > 4 && v.drillHasBtype && !v.drillHasSeg;
  if (!vok) bad++;
  console.log((vok ? 'PASS ' : 'FAIL ') + '상세 용도 전환·선택 상세 건물용도 라벨 유지 ' + JSON.stringify(v));
  // 필터 불변: 같은 호기의 세그먼트는 필터와 무관 → 지역별(빠짐없는 분할) 세그먼트 막대 합 = 필터 없음 막대
  const inv = await pg.evaluate(() => {
    const E = window.__EMI, R = window.EMI_DATA.metadata.dims.region;
    const read = (id, last) => { const o = echarts.getInstanceByDom(document.getElementById(id)).getOption();
      return last ? o.series[o.series.length - 1].data.map((d) => (d && d.value) || 0) : null; };
    const pot = () => { const out = {};
      (document.getElementById('modPotNI') ? ['modPotNI', 'modPotRM'] : ['modBtype']).forEach((id) => { const o = echarts.getInstanceByDom(document.getElementById(id)).getOption();
        o.yAxis[0].data.forEach((n, i) => { out[n] = (out[n] || 0) + o.series.slice(0, 4).reduce((a, s) => a + (s.data[i] || 0), 0); }); });
      return out; };
    const base = { btype: null, bseg: null, speed: null, floors: null, maker: null, year: 2026, month: 7, mode: 'YTD' };
    E.setState(Object.assign({}, base, { page: 'ni', region: null })); const ni0 = read('niBtype', true);
    E.setState({ page: 'mod' }); const rm0 = read('modSegRm', true); const p0 = pot();
    const niS = [0, 0, 0, 0], rmS = [0, 0, 0, 0], pS = {};
    R.forEach((_, r) => {
      E.setState({ page: 'ni', region: r }); read('niBtype', true).forEach((v, i) => (niS[i] += v));
      E.setState({ page: 'mod' }); read('modSegRm', true).forEach((v, i) => (rmS[i] += v));
      Object.entries(pot()).forEach(([k, v]) => (pS[k] = (pS[k] || 0) + v));
    });
    E.setState({ region: null });
    return { ni0, niS, rm0, rmS, p0, pS };
  });
  const iok = JSON.stringify(inv.ni0) === JSON.stringify(inv.niS) && JSON.stringify(inv.rm0) === JSON.stringify(inv.rmS)
    && Object.keys(inv.p0).every((k) => inv.p0[k] === inv.pS[k]);
  if (!iok) bad++;
  console.log((iok ? 'PASS ' : 'FAIL ') + '필터 불변(지역 분할 합 = 전체, 세그먼트별) ' + JSON.stringify(inv));
  if (process.env.SHOT_DIR) {
    for (const page of ['ni', 'mod', 'competitor']) {
      await pg.evaluate((page) => window.__EMI.setState({ page, region: null, btype: null, bseg: null, maker: null, year: 2026, month: 7, mode: 'YTD' }), page);
      await pg.waitForTimeout(400); await pg.screenshot({ path: `${process.env.SHOT_DIR}/seg_${page}.png`, fullPage: true });
    }
  }
  console.log(errors.length ? 'FAIL 콘솔 오류 ' + errors.join(' | ') : 'PASS 콘솔 오류 0');
  console.log(bad || errors.length ? 'FAIL' : 'ALL MATCH');
  await b.close();
  process.exit(bad || errors.length ? 1 : 0);
})();
