// 오버뷰 세그먼트 필터·건물용도 Top 10·잠재시장 기준 카드 검사 (2026-12-22)
// - 월별 추이·건물용도별 카드: 기본 NI·RM·M kit 3개, 버튼으로 끄고 켬, 마지막 1개는 끌 수 없음
// - 건물용도 Top 10 = 선택 세그먼트 합계 상위 10개, 막대 값 = 원본 큐브 독립 재계산, Top 10 밖 합 각주
// - 잠재시장 기준 카드(오버뷰·RM·MOD): 만 15~17 / 18~20 / 21~24 / 25년 이상, 근거 문구
// 실행: node tests/ui_overview.js  (CHROME_PATH 지정 가능, file:// 차단 환경은 DASH_URL=http://…/dist/market_dashboard.html)
let pw; try { pw = require('playwright-core'); } catch (e) { pw = require('playwright'); }
(async () => {
  const b = await pw.chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  const url = process.env.DASH_URL || 'file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html');
  await pg.goto(url + '#overview'); await pg.waitForSelector('#ovBtype canvas');
  let bad = 0;
  const ok = (name, cond, detail) => { if (!cond) bad++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (detail !== undefined && !cond ? ' ' + JSON.stringify(detail).slice(0, 600) : '')); };
  const read = () => pg.evaluate(() => {
    const opt = (id) => window.echarts.getInstanceByDom(document.getElementById(id)).getOption();
    const t = opt('ovTrend'), bt = opt('ovBtype');
    const on = (k) => [...document.querySelectorAll(`[data-kindtog^="${k}|"]`)].filter((x) => x.classList.contains('on')).map((x) => x.dataset.kindtog.split('|')[1]);
    return { trend: t.series.map((s) => s.name), bt: bt.series.map((s) => ({ name: s.name, data: s.data.map((d) => (d && typeof d === 'object' ? d.value : d)) })),
      cats: bt.xAxis[0].data, onTrend: on('ovTrendK'), onBt: on('ovBtK'), note: document.getElementById('ovBtNote').textContent };
  });
  // 독립 재계산: 선택 기간·필터에서 btype별 유형 합 (app.js agg 미사용)
  const recompute = (kinds) => pg.evaluate((kinds) => {
    const E = window.__EMI, p = E.period(), ev = window.EMI_DATA.events, d = ev.data, K = window.EMI_DATA.metadata.dims.kind, B = window.EMI_DATA.metadata.dims.btype;
    const map = { NI: ['NI'], RM: ['RM'], MK: ['MOD_M'] }; const ms = new Set(p.cur); const st = E.state;
    const fk = ['region', 'btype', 'bseg', 'bunits', 'etype', 'speed', 'floors', 'load'].filter((k) => st[k] !== null && ev.columns.includes(k));
    const out = {}; kinds.forEach((k) => { const ks = new Set(map[k].map((x) => K.indexOf(x))); const r = new Array(B.length).fill(0);
      for (let i = 0; i < ev.length; i++) { if (!ms.has(d.ym[i]) || !ks.has(d.kind[i]) || fk.some((f) => d[f][i] !== st[f])) continue; r[d.btype[i]] += d.n[i]; } out[k] = r; });
    return { out, B };
  }, kinds);
  const checkBt = async (label, kinds) => {
    const r = await read(); const { out, B } = await recompute(kinds);
    const tot = B.map((_, i) => kinds.reduce((a, k) => a + out[k][i], 0));
    const order = B.map((n, i) => ({ n, i, t: tot[i] })).filter((x) => x.t > 0).sort((a, b) => b.t - a.t || a.i - b.i).slice(0, 10);
    ok(`${label}: 카테고리 = 선택 합계 상위 10 (${order.length}개)`, JSON.stringify(r.cats) === JSON.stringify(order.map((x) => x.n)), { got: r.cats, want: order.map((x) => x.n) });
    ok(`${label}: 막대 계열 = ${kinds.join('·')}`, r.bt.length === kinds.length, r.bt.map((s) => s.name));
    const vals = kinds.every((k, j) => order.every((o, c) => r.bt[j].data[c] === out[k][o.i]));
    ok(`${label}: 막대 값 = 원본 재계산`, vals);
    const restOk = kinds.every((k) => { const rest = B.reduce((a, _, i) => a + (order.some((o) => o.i === i) ? 0 : out[k][i]), 0); return r.note.includes(rest.toLocaleString('ko-KR')); });
    ok(`${label}: Top 10 밖 합 각주`, restOk, r.note);
    return r;
  };
  let r = await read();
  ok('기본: 추이 3개 계열', r.trend.length === 3 && r.onTrend.join() === 'NI,RM,MK', r);
  ok('기본: 건물용도 버튼 3개 켜짐', r.onBt.join() === 'NI,RM,MK', r.onBt);
  await checkBt('기본 3개', ['NI', 'RM', 'MK']);
  await pg.click('[data-kindtog="ovTrendK|RM"]'); r = await read();
  ok('추이 RM 끄기 → NI·M kit', r.trend.length === 2 && !r.trend.includes('RM') && r.onTrend.join() === 'NI,MK', r.trend);
  ok('추이 필터는 건물용도 필터와 별개', r.onBt.join() === 'NI,RM,MK', r.onBt);
  await pg.click('[data-kindtog="ovTrendK|NI"]'); await pg.click('[data-kindtog="ovTrendK|MK"]'); r = await read();
  ok('마지막 1개는 끌 수 없음', r.trend.length === 1 && r.onTrend.length === 1, r.onTrend);
  await pg.click('[data-kindtog="ovBtK|NI"]'); await pg.click('[data-kindtog="ovBtK|MK"]');
  await checkBt('건물용도 RM만', ['RM']);
  await pg.click('[data-kindtog="ovBtK|MK"]');
  await checkBt('건물용도 RM·M kit', ['RM', 'MK']);
  // 다른 기간·필터
  await pg.evaluate(() => window.__EMI.setState({ year: 2025, month: 12, mode: 'Y', region: window.EMI_DATA.metadata.dims.region.indexOf('부산') }));
  await checkBt('2025 연간 · 부산 · RM·M kit', ['RM', 'MK']);
  await pg.evaluate(() => window.__EMI.setState({ region: null, year: 2026, month: 7, mode: 'YTD' }));
  // 막대 클릭 → 용도 필터
  const before = (await read()).cats[0];
  await pg.evaluate(() => { const c = window.echarts.getInstanceByDom(document.getElementById('ovBtype')); c.trigger('click', { dataIndex: 0, componentType: 'series' }); });
  const st = await pg.evaluate(() => window.__EMI.state.btype); const B = await pg.evaluate(() => window.EMI_DATA.metadata.dims.btype);
  ok('막대 클릭 → 그 용도로 좁힘', B[st] === before, { st, before });
  await pg.evaluate(() => window.__EMI.setState({ btype: null }));
  // 잠재 기준 카드: 오버뷰에는 없음 (2026-12-22 Frank), RM·MOD 화면에만
  ok('오버뷰에는 잠재 기준 카드 없음', await pg.evaluate(() => !document.querySelector('.pot-criteria-card')));
  const look = await pg.evaluate(() => { const bs = [...document.querySelectorAll('[data-kindtog^="ovBtK|"]')]; return bs.map((x) => ({ on: x.classList.contains('on'), bg: getComputedStyle(x).backgroundColor, chk: x.querySelector('.kbox').textContent })); });
  ok('켜짐 = 색 채움 + 체크, 꺼짐 = 흰 바탕 + 빈 상자', look.every((x) => (x.on ? x.bg !== 'rgb(255, 255, 255)' && x.chk === '✓' : x.bg === 'rgb(255, 255, 255)' && x.chk === '')) && look.some((x) => !x.on), look);
  const kpi = await pg.evaluate(() => [...document.querySelectorAll('.kpi')].map((k) => k.textContent).find((t) => t.includes('MOD 잠재')) || '');
  ok('오버뷰 KPI: MOD 잠재 공통 (15~24년)', kpi.includes('15~24년') && kpi.includes('25년 이상'), kpi);
  await pg.goto(url + '#mod'); await pg.waitForSelector('.pot-criteria-card');
  const mcrit = await pg.evaluate(() => document.querySelector('.pot-criteria-card').textContent);
  ok('RM·MOD 화면 잠재 기준 카드', mcrit.includes('만 15 / 18 / 21 / 25년') && mcrit.includes('RM 전용 잠재 (만 25년 이상)'), mcrit);
  const leftover = await pg.evaluate(() => /21~23|24년 이상|15~23/.test(document.body.textContent));
  ok('화면에 예전 구간 문구 없음 (RM·MOD)', !leftover);
  await pg.goto(url + '#overview'); await pg.waitForSelector('#ovBtype canvas');
  ok('화면에 예전 구간 문구 없음 (오버뷰)', !(await pg.evaluate(() => /21~23|24년 이상|15~23/.test(document.body.textContent))));
  ok('콘솔 오류 0건', errors.length === 0, errors);
  console.log(bad ? `${bad} FAIL` : 'ALL MATCH');
  await b.close(); process.exit(bad ? 1 : 0);
})();
