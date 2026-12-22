// V0.9 Regional Analysis 검사 (docs/V0.9_CLAUDE_CHECKLIST.md)
// 1) 오프라인: 네트워크를 끊은 브라우저에서 file:// 로 열어 지도·팝업 동작, 외부 요청 0건
// 2) 시도 합 + 시도 확인 필요 = 전국 (운행·NI·RM·M kit·공통 잠재·노후·Service), 여러 필터·기간
// 3) 기존 화면 대조: Segment 지역 막대, Competitor Top 8 + 기타 + 미상 = 전체, 제조사 선택 전후 분모 불변, Market Signals 지역 당기·비교
// 4) 경계값: 색 구간, 299/300 보류, 0, 미제공, M kit 2019-03 부분 월 보류, 기준일 지표 기간 불변
// 5) 키보드(Enter·Escape·포커스 복귀), 모바일 터치
// 실행: node tests/ui_regional.js   (SHOT_DIR 지정 시 스크린샷 저장, CHROME_PATH로 브라우저 지정 가능)
let pw; try { pw = require('playwright'); } catch (e) { pw = require('playwright-core'); }
const path = require('path');
const FILE = 'file://' + path.resolve(__dirname, '../dist/market_dashboard.html');
const SHOT = process.env.SHOT_DIR;
let fails = 0;
const ok = (cond, msg) => { if (!cond) { fails++; console.log('  FAIL', msg); } else console.log('  ok  ', msg); };

(async () => {
  const b = await pw.chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const ctx = await b.newContext({ viewport: { width: 1440, height: 1100 }, offline: true });
  const ext = [];
  await ctx.route('**/*', (r) => { const u = r.request().url(); if (/^(file|data|blob):/.test(u)) return r.continue(); ext.push(u); return r.abort(); });
  const pg = await ctx.newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  await pg.goto(FILE + '#regional');
  await pg.waitForSelector('#rgMap canvas');

  console.log('[1] 오프라인 동작');
  const geo = await pg.evaluate(() => ({ feats: window.EMI_GEO.features.length, regions: window.__EMI.regional.RG.length,
    names: window.EMI_GEO.features.map((f) => f.properties.name), std: window.EMI_DATA.metadata.region_standard }));
  ok(geo.feats === geo.regions && geo.regions === 16, `지도 도형 ${geo.feats}개 = 표준 시도 ${geo.regions}개 (전남광주 통합)`);
  ok(geo.std.boundary.features === 17, `경계 원본 피처 ${geo.std.boundary.features}개 모두 연결 (세종 KR-50·제주 KR-49 포함)`);
  const codes = Object.fromEntries(geo.std.regions.map((r) => [r.key, [r.code, r.boundary_keys.join('+')]]));
  ok(codes['세종'][0] === '36' && codes['제주'][0] === '50' && codes['강원'][0] === '51' && codes['전북'][0] === '52', '코드: 세종 36 · 제주 50 · 강원 51 · 전북 52');
  ok(codes['세종'][1] === 'KR-50' && codes['제주'][1] === 'KR-49' && codes['강원'][1] === 'KR-42' && codes['전북'][1] === 'KR-45' && codes['전남광주'][1] === 'KR-29+KR-46', '경계 ISO 교차: 세종 KR-50 · 제주 KR-49 · 강원 KR-42 · 전북 KR-45 · 전남광주 KR-29+KR-46');
  ok(codes['전남광주'][0] === '12', '전남광주통합특별시 코드 12 (행정표준코드관리시스템 법정동코드 1200000000)');

  console.log('[2] 시도 합 + 시도 확인 필요 = 전국');
  const filters = [
    {}, { mode: 'M', month: 7 }, { year: 2025, month: 12, mode: 'Y' }, { year: 2019, month: 3, mode: 'M' },
    { bseg: 2 }, { bseg: 0, mode: 'Q', month: 6 }, { speed: 0 }, { floors: 0 }, { btype: 0 }, { maker: 0 }, { maker: 9 }, { age: 7 }, { load: 4 },
  ];
  for (const f of filters) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI, R = E.regional;
      E.setState(Object.assign({ page: 'regional', year: 2026, month: 7, mode: 'YTD', compare: 'yoy', maker: null, region: null, bseg: null, speed: null, floors: null, btype: null, age: null, load: null }, f));
      const chk = document.getElementById('rgCheck').innerText;
      const p = E.period(); const d = R.compute(p);
      // 노후·Service 합 검산
      const S = (a) => a.reduce((x, y) => x + y, 0);
      const oldOk = S(d.OLD.den) + d.OLD.xDen + S(d.OLD.unk) + d.OLD.xUnk === d.run.total;
      let svcOk = true;
      for (let k = 0; k < R.RG.length; k++) { const h = R.detail(k); if (/합계 [\d,]+ ≠ 운행/.test(h) || !/일치/.test(h)) svcOk = false; }
      return { chk, bad: /≠|불일치/.test(chk), oldOk, svcOk };
    }, f);
    ok(!r.bad && r.oldOk && r.svcOk, `${JSON.stringify(f)} · ${r.chk.replace(/\s+/g, ' ').slice(0, 150)}… · 노후 분모+미상=운행 ${r.oldOk} · 팝업 Service 합=운행 ${r.svcOk}`);
  }

  console.log('[3] 기존 화면 대조');
  const cmp = await pg.evaluate(() => {
    const E = window.__EMI, R = E.regional, D = window.EMI_DATA.metadata.dims;
    const out = {};
    const base = { year: 2026, month: 7, mode: 'YTD', compare: 'yoy', maker: null, region: null, bseg: null, speed: null, floors: null, btype: null, age: null, load: null };
    // Segment 화면 '지역별 STO 비중' 막대 = 지도 운행 대수(세그먼트 STO)
    E.setState(Object.assign({}, base, { page: 'segment', bseg: D.bseg.indexOf('STO') }));
    const so = echarts.getInstanceByDom(document.getElementById('sgRegion')).getOption();
    const cats = so.xAxis[0].data || so.yAxis[0].data; const bar = so.series.find((s) => s.type === 'bar');
    const segMap = Object.fromEntries(cats.map((c, i) => [c, typeof bar.data[i] === 'object' ? bar.data[i].value : bar.data[i]]));
    E.setState({ page: 'regional' });
    const d = R.compute(E.period());
    out.segDiff = R.RG.filter((r, k) => r.src_labels.length === 1 && segMap[r.src_labels[0]] !== undefined && segMap[r.src_labels[0]] !== d.run.arr[k]).map((r) => r.key);
    out.segN = Object.keys(segMap).length;
    // Competitor: 시도·세그먼트별 Top 8 + 기타 + 미상 = 세그먼트 전체 (툴팁 구성), 세그먼트 합 = 시도 운행
    E.setState(Object.assign({}, base, { page: 'regional' }));
    const d0 = R.compute(E.period());
    let mixBad = 0, segBad = 0;
    d0.tip.forEach((t, k) => { let segSum = 0; D.bseg.forEach((_, s) => { const T = t.get(`${s}|T`) || 0; segSum += T; let m = 0; D.maker.forEach((_, i) => (m += t.get(`${s}|${i}`) || 0)); if (m !== T) mixBad++; }); if (segSum !== d0.run.arr[k]) segBad++; });
    out.mixBad = mixBad; out.segBad = segBad;
    // Competitor 화면 운행 합계 = 지도 전국 합계
    E.setState({ page: 'competitor' });
    out.cpTot = document.getElementById('cpTotCheck').innerText;
    out.runNat = d0.run.total;
    // 제조사 선택 전후 분모 동일 (지도 대수·점유율 분모)
    E.setState({ page: 'regional', maker: null }); const a = R.compute(E.period());
    E.setState({ maker: 2 }); const c = R.compute(E.period());
    out.denSame = JSON.stringify(a.run.arr) === JSON.stringify(c.run.arr) && JSON.stringify(a.MS.den) === JSON.stringify(c.MS.den) && JSON.stringify(a.NI.arr) === JSON.stringify(c.NI.arr);
    // Market Signals 지역 당기·비교 = 팝업 비교표 (여러 기간)
    const sig = [];
    for (const f of [{ year: 2026, month: 7, mode: 'YTD' }, { year: 2025, month: 12, mode: 'Y' }, { year: 2024, month: 6, mode: 'Q' }, { year: 2026, month: 6, mode: 'M', compare: 'prev' }]) {
      E.setState(Object.assign({}, base, f, { page: 'regional' }));
      const p = E.period(); const facts = E.signalFacts();
      facts.metrics.forEach((mt) => mt.regions.forEach((rg) => {
        const k = R.RG.findIndex((r) => r.src_idx.includes(rg.i));
        const row = R.cmpRows(k, p).find((x) => x.key === mt.key);
        const prv = row.hold ? null : row.prv;
        if (row.cur !== rg.cur || (mt.held ? false : prv !== rg.prev)) sig.push(`${JSON.stringify(f)} ${mt.key} ${rg.name} ${row.cur}/${prv} vs ${rg.cur}/${rg.prev}`);
        if (row.prov !== mt.provisional) sig.push(`잠정 불일치 ${mt.key} ${rg.name}`);
      }));
    }
    out.sig = sig;
    // 신호 엔진 기준(비교 100대·15%)과 지도 300대 보류 기준이 섞이지 않음
    out.rules = window.EMI_DATA.metadata.insight_rules ? window.EMI_DATA.metadata.insight_rules.region : null;
    return out;
  });
  ok(cmp.segN >= 16 && cmp.segDiff.length === 0, `Segment '지역별 STO 비중' 막대 ${cmp.segN}개 = 지도 STO 운행 (불일치 ${cmp.segDiff.join(',') || '없음'})`);
  ok(cmp.mixBad === 0 && cmp.segBad === 0, `툴팁 Top 8 + 기타 + 미상 = 세그먼트 전체 (불일치 ${cmp.mixBad}), 세그먼트 합 = 시도 운행 (불일치 ${cmp.segBad})`);
  ok(new RegExp(`운행 ${cmp.runNat.toLocaleString('ko-KR')} 일치`).test(cmp.cpTot), `Competitor 운행 합계 = 지도 전국 ${cmp.runNat.toLocaleString('ko-KR')}`);
  ok(cmp.denSame, '제조사 선택 전후 지도 대수·점유율 분모 동일');
  ok(cmp.sig.length === 0, `Market Signals 지역 당기·비교·잠정 = 팝업 (불일치 ${cmp.sig.length}${cmp.sig.length ? ': ' + cmp.sig.slice(0, 3).join(' | ') : ''})`);
  ok(cmp.rules && cmp.rules.min_base === 100 && cmp.rules.growth_pct === 15, `Signals 지역 기준 유지(비교 ${cmp.rules && cmp.rules.min_base}대·${cmp.rules && cmp.rules.growth_pct}%), 지도 비율 보류 300대와 별개`);

  console.log('[4] 경계값');
  const edge = await pg.evaluate(() => {
    const E = window.__EMI, R = E.regional; const P = R.PAL;
    const c = R.color;
    const col = [c('run', 9999) === P[0], c('run', 10000) === P[1], c('run', 119999) === P[3], c('run', 120000) === P[4], c('run', 0) === R.ZERO, c('run', null) === R.GRAY,
      c('POT', 999) === P[0], c('POT', 1000) === P[1], c('POT', 20000) === P[4], c('NI', 0.5) === P[0], c('NI', 99.99) === P[0], c('NI', 100) === P[1], c('NI', 1000) === P[4],
      c('OLD', 0.0999) === P[0], c('OLD', 0.1) === P[1], c('OLD', 0.35) === P[3], c('OLD', 0.5) === P[4], c('MS', NaN) === R.GRAY];
    // 299 / 300 / 0 / 미제공
    const fake = { MS: { num: [10, 10, 0], den: [299, 300, 0], xNum: 0, xDen: 0 } };
    const p = E.period();
    const v = [0, 1, 2].map((k) => R.val(fake, 'MS', k, p).st);
    const na = R.val({ NI: null }, 'NI', 0, p).st;
    // M kit 2019-03: 당기(2019-03 월간)와 비교(2020-03 전년 동월) 모두 보류
    E.setState({ page: 'regional', year: 2019, month: 3, mode: 'M', compare: 'yoy', maker: null, region: null, bseg: null });
    const h1 = R.cmpRows(0, E.period()).find((x) => x.key === 'MOD_M');
    E.setState({ year: 2020, month: 3, mode: 'M' });
    const h2 = R.cmpRows(0, E.period()).find((x) => x.key === 'MOD_M');
    E.setState({ year: 2020, month: 4, mode: 'M' });
    const h3 = R.cmpRows(0, E.period()).find((x) => x.key === 'MOD_M');
    // 2018: M kit 자료 없음 → 미제공
    E.setState({ year: 2018, month: 6, mode: 'M' });
    const pre = R.compute(E.period()).MOD_M;
    // 기준일 지표(운행·잠재·노후)는 기간 선택과 무관
    const snap = []; for (const f of [{ year: 2026, month: 7, mode: 'YTD' }, { year: 2019, month: 1, mode: 'M' }, { year: 2022, month: 12, mode: 'Y' }]) {
      E.setState(f); const d = R.compute(E.period()); snap.push(JSON.stringify([d.run.arr, d.POT.arr, d.OLD.num, d.OLD.den])); }
    // 잠정: 2026-07 포함 기간
    E.setState({ year: 2026, month: 7, mode: 'M' }); const pv = R.cmpRows(0, E.period()).every((x) => x.prov);
    E.setState({ year: 2025, month: 6, mode: 'M' }); const nv = R.cmpRows(0, E.period()).every((x) => !x.prov);
    return { col, v, na, h1: h1.hold && h1.cur !== null, h2: h2.hold && h2.prv === null, h3: !h3.hold && h3.prv !== null, pre: pre === null, snap: new Set(snap).size === 1, pv, nv };
  });
  ok(edge.col.every(Boolean), `색 구간 경계(아래 포함·위 제외, 0·미제공 별도) ${edge.col.filter(Boolean).length}/${edge.col.length}`);
  ok(edge.v.join() === 'held,ok,calc' && edge.na === 'na', `분모 299 → ${edge.v[0]}, 300 → ${edge.v[1]}, 0 → ${edge.v[2]}, 미제공 → ${edge.na}`);
  ok(edge.h1 && edge.h2 && edge.h3, 'M kit 2019-03 부분 월: 당기·비교 어느 쪽이든 증감 보류, 관측월 수치는 표시, 2020-04는 정상 비교');
  ok(edge.pre, 'M kit 2018 기간은 미제공(—)');
  ok(edge.snap, '운행·공통 잠재·노후 비중은 기간 선택과 무관');
  ok(edge.pv && edge.nv, 'API 월(2026-07) 포함 기간은 잠정, 2025-06은 확정');

  console.log('[5] 화면 상호작용');
  await pg.evaluate(() => window.__EMI.setState({ page: 'regional', year: 2026, month: 7, mode: 'YTD', compare: 'yoy', maker: null, region: null, bseg: null }));
  for (const m of ['run', 'NI', 'RM', 'MOD_M', 'OLD', 'POT', 'MS']) {
    await pg.click(`[data-local="rgMetric|${m}"]`);
    const n = await pg.evaluate(() => echarts.getInstanceByDom(document.getElementById('rgMap')).getOption().series[0].data.length);
    const rows = await pg.locator('#tRg tbody tr[data-rg]').count();
    ok(n === 16 && rows === 16, `지표 ${m}: 지도 ${n}개 시도 · 순위표 ${rows}행`);
    if (SHOT && ['OLD', 'MS'].includes(m)) await pg.screenshot({ path: path.join(SHOT, `regional_${m}.png`) });
  }
  await pg.click('[data-local="rgMetric|run"]');
  // 지도·순위표 값 일치
  const same = await pg.evaluate(() => {
    const o = echarts.getInstanceByDom(document.getElementById('rgMap')).getOption().series[0].data;
    return [...document.querySelectorAll('#tRg tbody tr[data-rg]')].every((tr) => { const k = +tr.dataset.rg; const name = window.__EMI.regional.RG[k].key;
      const v = o.find((x) => x.name === name).value; return +tr.children[2].innerText.replace(/[^0-9]/g, '') === v; });
  });
  ok(same, '지도 값 = 순위표 값 (운행)');
  // 호버 툴팁
  const box = await pg.locator('#rgMap').boundingBox();
  await pg.mouse.move(box.x + box.width * 0.47, box.y + box.height * 0.33);
  await pg.waitForTimeout(300);
  const tip = await pg.evaluate(() => { const t = [...document.querySelectorAll('.rg-tip')].pop(); return t ? t.innerText : ''; });
  ok(/APT[\s\S]*APT外[\s\S]*STO/.test(tip), `호버 툴팁에 APT·APT外·STO 제조사 구성 (${tip.split('\n')[0]})`);
  if (SHOT) await pg.screenshot({ path: path.join(SHOT, 'regional_hover.png') });
  // 지도 클릭 → 팝업, Escape → 닫힘
  await pg.mouse.click(box.x + box.width * 0.47, box.y + box.height * 0.33);
  ok(await pg.locator('#rgModal').count() === 1, '지도 클릭 → 시도 상세 팝업');
  const secs = await pg.locator('#rgModal .rg-sec h3').allInnerTexts();
  ok(secs.length === 5, `팝업 구성 ${secs.map((s) => s.split(' ')[0]).join(' / ')}`);
  if (SHOT) await pg.screenshot({ path: path.join(SHOT, 'regional_popup.png') });
  await pg.keyboard.press('Escape');
  ok(await pg.locator('#rgModal').count() === 0, 'Escape로 닫힘');
  // 키보드: 순위표 행 Enter → 팝업, Escape → 그 행으로 포커스 복귀
  const row = pg.locator('#tRg tbody tr[data-rg]').nth(15);
  await row.focus(); await pg.keyboard.press('Enter');
  const title = await pg.locator('#rgModalTitle').innerText();
  await pg.keyboard.press('Escape');
  const back = await pg.evaluate(() => document.activeElement && document.activeElement.dataset ? document.activeElement.dataset.rg : null);
  ok(!!title && back === await row.getAttribute('data-rg'), `순위표 Enter → ${title.split(' ')[0]} 팝업, Escape 뒤 포커스 복귀`);
  // 근거 링크: 같은 시도 필터로 다른 화면
  await row.focus(); await pg.keyboard.press('Enter');
  await pg.locator('#rgModal .rg-links button').nth(2).click();
  const st = await pg.evaluate(() => ({ page: window.__EMI.state.page, region: window.__EMI.state.region, modal: !!document.getElementById('rgModal') }));
  ok(st.page === 'segment' && st.region !== null && !st.modal, `근거 링크 → ${st.page} · 지역 필터 ${st.region} · 팝업 닫힘`);
  // 전역 시도 선택: 지도는 16개 유지, 선택 시도 강조
  await pg.evaluate(() => window.__EMI.setState({ page: 'regional' }));
  const keep = await pg.evaluate(() => { const o = echarts.getInstanceByDom(document.getElementById('rgMap')).getOption().series[0].data;
    return { n: o.length, sel: o.filter((x) => x.itemStyle.borderWidth === 3).length, btn: !!document.querySelector('.card-head [data-rg]') }; });
  ok(keep.n === 16 && keep.sel === 1 && keep.btn, '전역 시도 선택 시 지도 16개 유지 · 선택 시도 테두리 · 상세 버튼');

  ok(errors.length === 0, `콘솔 오류 ${errors.length}건${errors.length ? ': ' + errors.slice(0, 2).join(' | ') : ''}`);
  ok(ext.length === 0, `오프라인 컨텍스트 외부 요청 ${ext.length}건`);

  console.log('[6] 모바일 터치');
  const mctx = await b.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, offline: true });
  const mp = await mctx.newPage();
  await mp.goto(FILE + '#regional'); await mp.waitForSelector('#rgMap canvas');
  const mb = await mp.locator('#rgMap').boundingBox();
  await mp.locator('#rgMap').scrollIntoViewIfNeeded();
  const mb2 = await mp.locator('#rgMap').boundingBox();
  await mp.touchscreen.tap(mb2.x + mb2.width * 0.47, mb2.y + mb2.height * 0.33);
  await mp.waitForTimeout(300);
  ok(await mp.locator('#rgModal').count() === 1, `모바일 탭 → 팝업 (지도 ${Math.round(mb.width)}×${Math.round(mb.height)})`);
  if (SHOT) await mp.screenshot({ path: path.join(SHOT, 'regional_mobile.png') });
  await b.close();
  console.log(fails ? `\n실패 ${fails}건` : '\n모두 통과');
  process.exit(fails ? 1 : 0);
})();
