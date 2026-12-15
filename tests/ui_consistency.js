const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  await pg.goto('file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html') + '#ni'); await pg.waitForSelector('#tNi');
  for (const f of [{}, {region: 8}, {btype: 0, speed: 2}, {maker: 2, floors: 1}]) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI; E.setState(Object.assign({ region: null, btype: null, speed: null, floors: null, maker: null }, f));
      const c = echarts.getInstanceByDom(document.getElementById('niMonthly')).getOption();
      const nm = E.state.month; let chartSum = 0;
      c.series.filter(s => s.type === 'bar').forEach(s => s.data.slice(0, nm).forEach(v => chartSum += (v || 0)));
      const tableTotal = E.csv.rows.find(r => r.maker === '전체 시장').cur;
      const shareSum = E.csv.rows.filter(r => r.maker !== '전체 시장').reduce((a, r) => a + r.share, 0);
      const so = echarts.getInstanceByDom(document.getElementById('niSpec')).getOption().series;
      const spec = so[so.length - 1].data.reduce((a, d) => a + (d.value || 0), 0);  // V0.3: 마지막 계열 = 당기 (앞은 비교 기간)
      const kpi = document.querySelector('.kpi .value').innerText;
      // V0.3: 연도별 막대(선택 연도) · 선택 상세 표 합계 · M/S 추이 합
      E.setState({}); document.querySelector('[data-niyear="YTD"]').click();
      const yo = echarts.getInstanceByDom(document.getElementById('niYearly')).getOption();
      const yi = yo.xAxis[0].data.findIndex(x => x.startsWith(String(E.state.year)));
      const yearSum = yo.series.filter(s => s.type === 'bar').reduce((a, s) => a + ((s.data[yi] && s.data[yi].value) || 0), 0);
      const drillTotal = +[...document.querySelectorAll('#tNiDrill tr.total td')][1].innerText.replace(/,/g, '');
      const to = echarts.getInstanceByDom(document.getElementById('niShareTrend')).getOption();
      const trendShareSum = to.series.reduce((a, s) => a + (s.data[yi] || 0), 0);
      document.querySelector('[data-niyear="Y"]').click();
      return { f, chartSum, tableTotal, specSum: spec, yearSum, drillTotal, shareSum: +shareSum.toFixed(6), trendShareSum: +trendShareSum.toFixed(6), kpi };
    }, f);
    console.log(JSON.stringify(r));
  }
  // 회귀: M kit 월별 2018~ (2026-12-15), T kit 월별 미포함, 제조사 선택 전후 분모 유지
  const cov = await pg.evaluate(() => {
    const E = window.__EMI, out = {};
    E.setState({ page: 'overview', year: 2025, month: 12, mode: 'Y', maker: null, region: null, btype: null, speed: null, floors: null });
    const k = [...document.querySelectorAll('.kpi')].map((x) => x.innerText);
    out.mkit2025 = k.find((t) => t.startsWith('MOD M kit')).split('\n')[1];
    const tr = echarts.getInstanceByDom(document.getElementById('ovTrend')).getOption();
    const mk = tr.series.find((s) => s.name === 'M kit'); const xs = tr.xAxis[0].data;
    out.trendMkitAllNumbers = xs.map((x, i) => [x, mk.data[i]]).every(([, v]) => typeof v === 'number');  // 최근 24개월(2019-03 이후)
    E.setState({ page: 'mod' });
    const mm = echarts.getInstanceByDom(document.getElementById('modMonthly')).getOption();
    out.modSeries = mm.series.map((s) => s.name);
    out.modMkit2025AllNumbers = mm.series.find((s) => s.name.startsWith('MOD M kit')).data.every((v) => typeof v === 'number' || (v && typeof v.value === 'number'));
    const my = echarts.getInstanceByDom(document.getElementById('modYearly')).getOption();
    const yi = my.xAxis[0].data.findIndex((x) => x.startsWith('2025'));
    const mks = my.series.find((s) => s.name.startsWith('M kit')); out.modYearly2025 = mks.data[yi] && mks.data[yi].value;
    out.modYearlyMatchesKpi = String(out.modYearly2025.toLocaleString('ko-KR')) + '대' === out.mkit2025;
    out.modYearly2018 = mks.data[my.xAxis[0].data.findIndex((x) => x.startsWith('2018'))];  // 2026-12-15: M kit 2019-03부터 → 2018 없음(null)
    out.modYearly2019 = mks.data[my.xAxis[0].data.findIndex((x) => x.startsWith('2019'))].value;
    E.setState({ page: 'ni', year: 2026, month: 6, mode: 'YTD' });
    const tot0 = E.csv.rows.find((r) => r.maker === '전체 시장').cur;
    E.setState({ maker: 1 });
    const tot1 = E.csv.rows.find((r) => r.maker === '전체 시장').cur;
    const kpiDen = document.querySelectorAll('.kpi')[3].innerText;
    out.denominator = { before: tot0, after: tot1, kpiMentions: kpiDen.includes(tot0.toLocaleString('ko-KR')) };
    out.makerRows = E.csv.rows.length - 1;  // 운행 기반 Top 8 + 기타 + 미상 = 10 (NI Top 10 전환은 미적용)
    E.setState({ maker: null });
    return out;
  });
  console.log(JSON.stringify(cov));
  await pg.evaluate(() => window.__EMI.setState({ region: null, btype: null, speed: null, floors: null, maker: null, page: 'mod' }));
  await pg.waitForTimeout(300); await pg.screenshot({ path: '' + (process.env.SHOT_DIR || '/tmp') + '/mod.png', fullPage: true });
  await pg.evaluate(() => window.__EMI.setState({ page: 'service', maker: 0 })); await pg.waitForTimeout(300);
  await pg.screenshot({ path: '' + (process.env.SHOT_DIR || '/tmp') + '/service.png', fullPage: true });
  await pg.evaluate(() => window.__EMI.setState({ page: 'explorer', maker: null })); await pg.waitForTimeout(300);
  await pg.screenshot({ path: '' + (process.env.SHOT_DIR || '/tmp') + '/explorer.png', fullPage: true });
  await b.close();
})();
