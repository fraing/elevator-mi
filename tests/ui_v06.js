// V0.6 Segment(STO)·Competitor 화면 검사 (2026-12-15)
// - 세그먼트 요약표: 세그먼트 합 = 합계 행 = 같은 필터 전체, 검산 문구에 '불일치' 없음
// - STO 조건표: 칸 합계 = 전체, STO 규칙 칸 합계 = STO 운행 대수, 사용자 조건 기본값(2대·105) = STO 규칙
// - 세그먼트 × 제조사: 각 세그먼트 점유율 합 100%
// - Competitor: Top 8 + 기타 + 미상 = 전체(지표 5종), 제조사 선택 전후 분모·합계 동일, 지표 전환 검산
// - 콘솔 오류 0
// 실행: node tests/ui_v06.js  (CHROME_PATH 지정 가능, file:// 차단 환경은 DASH_URL=http://localhost:8000/dist/market_dashboard.html)
const { chromium } = require('playwright-core');
(async () => {
  const b = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, args: ['--no-sandbox'] });
  const pg = await (await b.newContext({ viewport: { width: 1440, height: 1000 } })).newPage();
  const errors = [];
  pg.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  pg.on('pageerror', (e) => errors.push(String(e)));
  await pg.goto((process.env.DASH_URL || 'file://' + require('path').resolve(__dirname, '../dist/market_dashboard.html')) + '#segment'); await pg.waitForSelector('#tSeg');
  const D = await pg.evaluate(() => window.EMI_DATA.metadata.dims);
  const idx = (k, v) => D[k].indexOf(v);
  let bad = 0;
  const ok = (name, cond, detail) => { if (!cond) bad++; console.log((cond ? 'PASS ' : 'FAIL ') + name + (detail !== undefined ? ' ' + JSON.stringify(detail) : '')); };
  const filters = [{}, { region: idx('region', '서울') }, { maker: 0 }, { bseg: idx('bseg', 'APT') }, { speed: idx('speed', '60 이하') },
    { bunits: idx('bunits', '2대') }, { year: 2026, month: 7, mode: 'M' }, { year: 2025, month: 12, mode: 'Y' }, { year: 2018, month: 6, mode: 'Q' }];
  for (const f of filters) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI;
      const base = { region: null, btype: null, bseg: null, bunits: null, speed: null, floors: null, maker: null, year: 2026, month: 7, mode: 'YTD', page: 'segment' };
      E.setState(Object.assign({}, base, f));
      const num = (t) => (t === '—' || t === '' ? null : +t.replace(/[^0-9-]/g, ''));
      const tb = document.getElementById('tSeg');
      const head = [...tb.querySelectorAll('thead th')].map((x) => x.innerText.trim());
      const body = [...tb.querySelectorAll('tbody tr')].map((tr) => [...tr.children].map((td) => td.innerText.trim()));
      const cols = ['운행(대)', 'NI(대)', 'RM(대)', 'M kit(대)', '공통 잠재(대)'];
      const sums = cols.map((c) => { const j = head.indexOf(c); const segs = body.slice(0, -1).map((x) => num(x[j]));
        const tot = num(body[body.length - 1][j]); return { c, seg: segs.some((v) => v === null) ? null : segs.reduce((a, v) => a + v, 0), tot }; });
      const out = { f, sums, check: document.getElementById('sgCheck').innerText };
      const m = echarts.getInstanceByDom(document.getElementById('sgMatrix'));
      if (m) { const d = m.getOption().series[0].data; out.matrix = d.reduce((a, x) => a + (x.value[2] === '-' ? 0 : x.value[2]), 0);
        out.stoCells = d.filter((x) => x.itemStyle && x.itemStyle.borderWidth).reduce((a, x) => a + (x.value[2] === '-' ? 0 : x.value[2]), 0);
        out.matrixCheck = document.getElementById('sgMatrixCheck').innerText; }
      const sim = [...document.querySelectorAll('#tSim tbody tr')].map((tr) => [...tr.children].map((td) => td.innerText.trim()));
      // 2026-12-22: STO에는 규칙 칸 밖 개별 지정(속도 미상)이 있어 기본 조건이어도 차이가 0 ~ −개별 지정 대수
      const ovr = (window.EMI_DATA.metadata.building_segment.overrides || {}).running || 0;
      const n = (t) => (t === '—' || t === '' ? null : Number(t.replace(/[^0-9-]/g, '')));
      out.simEq = sim.every((x) => { const a = n(x[1]), b = n(x[3]); return a === b || (a !== null && b !== null && b - a >= 0 && b - a <= ovr); });
      const mk = echarts.getInstanceByDom(document.getElementById('sgMaker'));
      if (mk) { const o = mk.getOption(); out.makerPct = o.yAxis[0].data.map((_, i) => o.series.reduce((a, s) => a + (s.data[i].value || 0), 0));
        out.makerCheck = document.getElementById('sgMakerCheck').innerText; }
      return out;
    }, f);
    const sumOk = r.sums.every((s) => s.seg === null || s.seg === s.tot);
    const pctOk = !r.makerPct || r.makerPct.every((v) => v === 0 || Math.abs(v - 100) < 1e-6);
    const chkOk = !/불일치/.test(r.check + (r.matrixCheck || '') + (r.makerCheck || ''));
    const total = (c) => r.sums.find((s) => s.c === c).tot;
    // 조건표 기본 지표 = 운행 대수: 칸 합계 = 운행 합계(세그먼트 필터 적용 전후 모두 같은 필터 전체)
    const mOk = r.matrix === undefined || /= 같은 필터 전체/.test(r.matrixCheck);
    ok('segment ' + JSON.stringify(f), sumOk && pctOk && chkOk && mOk && r.simEq, { sums: r.sums.map((s) => [s.c, s.seg, s.tot]), matrix: r.matrix, sto: r.stoCells, simEq: r.simEq });
    if (!Object.keys(f).length) ok('STO 규칙 칸 = STO 운행 대수 (필터 없음)', r.stoCells === 350274 && total('운행(대)') === 836876, [r.stoCells, total('운행(대)')]);
  }
  // 사용자 조건 변경 → STO 규칙과 차이, 호기수 제한 없음 + 속도 제한 없음 = 속도·주소 확인된 운행 전체
  const sim = await pg.evaluate(() => {
    const E = window.__EMI; E.setState({ region: null, bseg: null, bunits: null, speed: null, maker: null, year: 2026, month: 7, mode: 'YTD', page: 'segment' });
    const set = (k, v) => { const s = document.querySelector(`select[data-sim="${k}"]`); s.value = v; s.dispatchEvent(new Event('change', { bubbles: true })); };
    set('u', 'all'); set('s', 'all'); set('f', 'all');
    const row = [...document.querySelectorAll('#tSim tbody tr')][0];
    const v = +row.children[1].innerText.replace(/[^0-9]/g, '');
    // 층수 상한 선택 시 층수 미상도 제외 → 25층 상한 대수 < 제한 없음 대수 (GPT V0.6 검수 추가 인수 조건)
    set('f', '25');
    const v25 = +[...document.querySelectorAll('#tSim tbody tr')][0].children[1].innerText.replace(/[^0-9]/g, '');
    set('u', '2'); set('s', '105'); set('f', 'all');
    return { all: v, f25: v25 };
  });
  const meta = await pg.evaluate(() => window.EMI_DATA.metadata.building_segment.running_bunits_speed);
  const known = Object.entries(meta).filter(([u]) => u !== '주소 없음').reduce((a, [, sp]) => a + Object.entries(sp).filter(([s]) => s !== '미상').reduce((x, [, v]) => x + v, 0), 0);
  ok('사용자 조건 제한 없음 = 속도·주소 확인된 운행 전체', sim.all === known, [sim.all, known]);
  const fl = await pg.evaluate(() => { const E = window.__EMI; const B = E.BASE.d; const D = window.EMI_DATA.metadata.dims; let n = 0;
    const run = D.status.indexOf('운행중'), ok = new Set([0, 1, 2]);
    for (let i = 0; i < E.BASE.length; i++) if (B.status[i] === run && ok.has(B.floors[i]) && B.bunits[i] < D.bunits.length - 1 && B.speed[i] < 5) n += B.n[i];
    return n; });
  ok('층수 ≤25층 선택 시 층수 미상·초과 제외', sim.f25 === fl && sim.f25 < sim.all, [sim.f25, fl, sim.all]);
  // Competitor 라벨: 공통 잠재 구성비, 화면·CSV 라벨 일치
  const lab = await pg.evaluate(() => { window.__EMI.setState({ page: 'competitor', maker: null, bseg: null, region: null });
    const th = [...document.querySelectorAll('#tCp thead th')].map((x) => x.innerText.trim()); const csv = window.__EMI.csv.cols.map((c) => c.label);
    return { th: th.includes('공통 잠재 구성비') && !th.includes('잠재 M/S'), csv: csv.some((l) => l.startsWith('공통 잠재 구성비')) }; });
  ok('Competitor 공통 잠재 구성비 라벨(화면·CSV)', lab.th && lab.csv, lab);

  // Competitor
  for (const f of [{}, { maker: 1 }, { bseg: idx('bseg', 'STO') }, { region: idx('region', '부산'), maker: 0 }, { year: 2026, month: 7, mode: 'M' }]) {
    const r = await pg.evaluate((f) => {
      const E = window.__EMI;
      const out = { f };
      for (const cm of ['NI', 'run', 'POT', 'MOD_M']) {
        E.setState(Object.assign({ region: null, bseg: null, bunits: null, speed: null, maker: null, year: 2026, month: 7, mode: 'YTD', page: 'competitor' }, f));
        const btn = document.querySelector(`button[data-local="cpMetric|${cm}"]`); if (btn) btn.click();
        out[cm] = document.getElementById('cpSegCheck') ? document.getElementById('cpSegCheck').innerText : '';
      }
      out.tot = document.getElementById('cpTotCheck').innerText;
      const tr = [...document.querySelectorAll('#tCp tbody tr.total td')].map((x) => x.innerText.trim());
      out.totalRow = tr;
      return out;
    }, f);
    const good = !/불일치|≠/.test(r.tot + r.NI + r.run + r.POT + r.MOD_M) && /일치/.test(r.tot);
    ok('competitor ' + JSON.stringify(f), good, { tot: r.tot });
  }
  // 제조사 선택 전후 합계 행 동일 (분모 유지)
  const den = await pg.evaluate(() => {
    const E = window.__EMI; const get = () => [...document.querySelectorAll('#tCp tbody tr.total td')].map((x) => x.innerText.trim()).join('|');
    E.setState({ maker: null, bseg: null, region: null, page: 'competitor' }); const a = get();
    E.setState({ maker: 2 }); const b2 = get();
    return [a, b2];
  });
  ok('Competitor 제조사 선택 전후 합계 행 동일', den[0] === den[1], den);
  ok('콘솔 오류 0', errors.length === 0, errors.slice(0, 3));
  console.log(bad ? `${bad} FAIL` : 'ALL MATCH');
  await b.close();
  process.exit(bad ? 1 : 0);
})();
