// V0.5 Service 화면 검사 (2026-12-14)
// 같은 필터에서: 기준일 유지관리 대수 KPI = 업체 막대 합 = 표 업체 합(Top + 기타 + 미상), 검산 문구 불일치 없음,
// 제조사 선택 전후 분모(KPI) 동일, 세그먼트 100% 막대 각 행 합 100%, 지역 히트맵, 콘솔 오류 0
// 실행: NODE_PATH=... node tests/ui_service.js  (SHOT_DIR 지정 시 스크린샷 저장)
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  await pg.goto('file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html') + '#service'); await pg.waitForSelector('#tSv');
  const D = await pg.evaluate(() => window.EMI_DATA.metadata.dims);
  const idx = (arr, v) => arr.indexOf(v);
  const filters = [
    {},
    { region: idx(D.region, '서울') },
    { region: idx(D.region, '제주') },
    { bseg: idx(D.bseg, 'STO') },
    { bseg: idx(D.bseg, 'APT') },
    { btype: idx(D.btype, '공동주택') },
    { maker: 0 },
    { maker: 1, region: idx(D.region, '부산') },
  ];
  let bad = 0, prevNoMaker = {};
  for (const f of filters) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI;
      E.setState(Object.assign({ page: 'service', region: null, btype: null, bseg: null, etype: null, speed: null, floors: null, load: null, age: null, maker: null }, f));
      const kpi = +document.querySelector('.kpi .value').innerText.replace(/[^0-9]/g, '');
      const bar = echarts.getInstanceByDom(document.getElementById('svBar')).getOption().series[0].data.reduce((a, d) => a + d.value, 0);
      const trs = [...document.querySelectorAll('#tSv tbody tr')];
      const tbl = trs.filter((tr) => tr.children[0].innerText.trim() !== '전체').reduce((a, tr) => a + (+tr.children[1].innerText.replace(/[^0-9]/g, '') || 0), 0);
      const check = document.getElementById('svCheck').innerText;
      const segCheck = (document.getElementById('svSegCheck') || { innerText: '' }).innerText;
      const so = echarts.getInstanceByDom(document.getElementById('svSeg')).getOption();
      const segPct = so.yAxis[0].data.map((_, i) => so.series.reduce((a, s) => a + (s.data[i].value || 0), 0));
      const rows = so.yAxis[0].data.join('/');
      const heat = echarts.getInstanceByDom(document.getElementById('svRegion')).getOption().series[0].data.length;
      return { f, kpi, bar, tbl, check, segCheck, segPct, rows, heat };
    }, f);
    const pctOk = r.segPct.every((p) => Math.abs(p - 100) < 0.01);
    const key = JSON.stringify(Object.assign({}, r.f, { maker: undefined }));
    const denomOk = r.f.maker === undefined ? true : prevNoMaker[key] === undefined || prevNoMaker[key] === r.kpi;
    if (r.f.maker === undefined) prevNoMaker[key] = r.kpi;
    const ok = r.kpi > 0 && r.kpi === r.bar && r.kpi === r.tbl && !r.check.includes('불일치') && !r.segCheck.includes('불일치') && pctOk && r.heat > 0 && denomOk;
    if (!ok) bad++;
    console.log((ok ? 'PASS ' : 'FAIL ') + JSON.stringify({ f: r.f, kpi: r.kpi, bar: r.bar, tbl: r.tbl, rows: r.rows, pctOk, denomOk }));
    console.log('   ' + r.check + '\n   ' + r.segCheck);
  }
  // 제조사 선택 전후 분모 동일 (지역 부산)
  const d = await pg.evaluate((rb) => {
    const E = window.__EMI; const read = () => +document.querySelector('.kpi .value').innerText.replace(/[^0-9]/g, '');
    E.setState({ page: 'service', region: rb, bseg: null, btype: null, maker: null }); const a = read();
    E.setState({ maker: 1 }); const c = read(); return [a, c];
  }, idx(D.region, '부산'));
  const dok = d[0] === d[1];
  if (!dok) bad++;
  console.log((dok ? 'PASS ' : 'FAIL ') + '제조사 선택 전후 분모 동일 ' + JSON.stringify(d));
  if (process.env.SHOT_DIR) {
    await pg.evaluate(() => window.__EMI.setState({ page: 'service', region: null, bseg: null, btype: null, maker: null }));
    await pg.waitForTimeout(500);
    await pg.screenshot({ path: require('path').join(process.env.SHOT_DIR, 'service.png'), fullPage: true });
  }
  const eok = errors.length === 0;
  if (!eok) bad++;
  console.log((eok ? 'PASS ' : 'FAIL ') + '콘솔 오류 ' + errors.length + (errors.length ? ' · ' + errors.slice(0, 3).join(' | ') : ''));
  console.log(bad ? `${bad} FAIL` : 'ALL MATCH');
  await b.close();
  process.exit(bad ? 1 : 0);
})();
