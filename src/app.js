/* Elevator Market Intelligence · V0.9 (LIVE: NI·RM·M kit 2018~ 월별 + 규칙 기반 Market Signals + Regional 시도 지도 / DEMO 겸용)
 * 모든 KPI·차트·표·CSV는 아래 agg()가 같은 필터 상태(S)로 계산한 결과만 사용한다.
 * 데이터 형식은 docs/DATA_CONTRACT.md 참조.
 */
(function () {
  "use strict";

  // ---------- 데이터 준비 ----------
  const RAW = window.EMI_DATA;
  const META = RAW.metadata;
  const DIMS = META.dims;
  const MONTHS = META.months; // ["2022-01", ...]
  const IS_DEMO = META.mode === "DEMO";

  function prepCube(c) {
    const d = {};
    for (const col of c.columns) {
      const src = c.data[col];
      d[col] = col === "n" ? Int32Array.from(src) : (DIMS[col] && DIMS[col].length > 255 ? Uint16Array.from(src) : Uint8Array.from(src));
    }
    return { length: c.length, d };
  }
  const EV = prepCube(RAW.events);
  const BASE = prepCube(RAW.base);

  const KIND = Object.fromEntries(DIMS.kind.map((k, i) => [k, i]));
  const STATUS_RUN = DIMS.status.indexOf("운행중");
  const MK_HD = META.focus_maker !== undefined ? META.focus_maker : DIMS.maker.indexOf("현대엘리베이터");
  const MAKER_COLORS = {
    "현대엘리베이터": "#007D75", "오티스": "#4978AD", "TK엘리베이터": "#9A7DBA",
    "미쓰비시": "#D08C3C", "쉰들러": "#5FA35A", "기타": "#B4BEC8", "미상": "#D9DEE3",
    "독립 유지보수사": "#7C8B96",
  };
  const mkColor = (name) => (META.colors && META.colors[name]) || MAKER_COLORS[name] || "#B4BEC8";
  const SERIES = ["#007D75", "#4978AD", "#9A7DBA", "#D08C3C", "#5FA35A", "#C76B8B", "#B4BEC8", "#6CB4C9", "#8C7B5E"];

  // ---------- 상태 ----------
  // 건물용도별 물량 세그먼트 (V0.6·V0.7, 2026-12-14): APT / APT外 / STO 순서 + 확인 필요. 데이터에 bseg 차원이 없으면(DEMO·예전 JSON) 기존 건물용도 화면
  const HAS_SEG = !!(DIMS.bseg && DIMS.bseg.length);
  // V0.6 (2026-12-15): 건물당 호기수 구간 차원 (STO 조건 분석). 없으면(예전 JSON) 필터·STO 조건 표를 숨긴다
  const HAS_BU = !!(DIMS.bunits && DIMS.bunits.length);
  const FILTER_DIMS = [
    ["region", "지역(시도)"], ["btype", "건물용도"]].concat(HAS_SEG ? [["bseg", "건물용도 세그먼트"]] : []).concat(HAS_BU ? [["bunits", "건물당 호기수"]] : []).concat([["etype", "승강기 종류"],
    ["speed", "정격속도(m/min)"], ["floors", "운행층수"], ["load", "적재하중"], ["age", "설치 경과연수"],
  ]);
  const lastYm = MONTHS[MONTHS.length - 1];
  const DEFAULT = {
    page: "overview", year: +lastYm.slice(0, 4), month: +lastYm.slice(5), mode: "YTD", compare: "yoy",
    maker: null, region: null, btype: null, bseg: null, bunits: null, etype: null, speed: null, floors: null, load: null, age: null,
  };
  let S = Object.assign({}, DEFAULT);
  const local = { niSpec: "speed", niYear: "Y", niDrill: "btype", modSeg: "MOD", potOrigin: "ALL", btView: HAS_SEG ? "seg" : "btype", sort: {} };

  // ---------- 기간 ----------
  const ymIndex = Object.fromEntries(MONTHS.map((m, i) => [m, i]));
  const ymKey = (y, m) => `${y}-${String(m).padStart(2, "0")}`;
  function periodMonthNums(mode, m) {
    if (mode === "M") return [m];
    if (mode === "Q") { const q = Math.ceil(m / 3); return [q * 3 - 2, q * 3 - 1, q * 3]; }
    if (mode === "YTD") return Array.from({ length: m }, (_, i) => i + 1);
    return Array.from({ length: 12 }, (_, i) => i + 1);
  }
  const MODE_LABEL = { M: "월간", Q: "분기", YTD: "YTD", Y: "연간" };
  function period() {
    const nums = periodMonthNums(S.mode, S.month);
    const cur = nums.map((m) => ymIndex[ymKey(S.year, m)]).filter((v) => v !== undefined);
    const curNums = nums.filter((m) => ymIndex[ymKey(S.year, m)] !== undefined);
    let cmp = null, cmpLabel;
    if (S.compare === "yoy") {
      cmpLabel = "전년 동기";
      const idx = curNums.map((m) => ymIndex[ymKey(S.year - 1, m)]);
      cmp = curNums.length && idx.every((v) => v !== undefined) ? idx : null;
    } else {
      cmpLabel = "직전 기간";
      const len = nums.length;
      const first = nums[0];
      const idx = curNums.map((m) => {
        const t = S.year * 12 + (m - 1) - len; return ymIndex[ymKey(Math.floor(t / 12), (t % 12) + 1)];
      });
      void first;
      cmp = curNums.length && idx.every((v) => v !== undefined) ? idx : null;
    }
    let label;
    const q = Math.ceil(S.month / 3);
    if (S.mode === "M") label = `${S.year}년 ${S.month}월`;
    else if (S.mode === "Q") label = `${S.year}년 ${q}분기`;
    else if (S.mode === "YTD") label = `${S.year}년 1~${S.month}월 누적`;
    else label = `${S.year}년 연간`;
    if (cur.length && cur.length < nums.length) label += ` (자료 있는 ${curNums[0]}~${curNums[curNums.length - 1]}월)`;
    const endIdx = cur.length ? cur[cur.length - 1] : null;
    return { cur, cmp, label, cmpLabel, endIdx, curNums };
  }

  // ---------- 집계 ----------
  // flt: {col: index}  (null이면 미적용). ym/kind: 배열(허용값). group: 열 이름 배열.
  function agg(cube, { flt = {}, ym = null, kind = null, group = [] } = {}) {
    const D = cube.d, L = cube.length, N = D.n;
    const checks = [];
    for (const k in flt) if (flt[k] !== null && flt[k] !== undefined && D[k]) checks.push([D[k], flt[k]]);
    const mask = (col, vals) => { if (!vals) return null; const m = new Uint8Array(256); vals.forEach((v) => (m[v] = 1)); return [D[col], m]; };
    const masks = [mask("ym", ym), mask("kind", kind)].filter(Boolean);
    const G = group.map((g) => D[g]);
    const res = group.length ? new Map() : null;
    let total = 0;
    outer: for (let i = 0; i < L; i++) {
      for (let j = 0; j < checks.length; j++) if (checks[j][0][i] !== checks[j][1]) continue outer;
      for (let j = 0; j < masks.length; j++) if (!masks[j][1][masks[j][0][i]]) continue outer;
      const n = N[i];
      if (res) {
        const key = G.length === 1 ? G[0][i] : G.map((a) => a[i]).join("|");
        res.set(key, (res.get(key) || 0) + n);
      } else total += n;
    }
    return res || total;
  }
  // 이벤트 큐브 공통 필터(경과연수 제외), 설치 기반 큐브 필터(경과연수 포함)
  function evFlt(withMaker) {
    const f = { region: S.region, btype: S.btype, bseg: S.bseg, bunits: S.bunits, etype: S.etype, speed: S.speed, floors: S.floors, load: S.load };
    if (withMaker) f.maker = withMaker;
    return f;
  }
  function baseFlt(extra) {
    return Object.assign({ status: STATUS_RUN, region: S.region, btype: S.btype, bseg: S.bseg, bunits: S.bunits, etype: S.etype, speed: S.speed,
      floors: S.floors, load: S.load, age: S.age }, extra || {});
  }
  // 세그먼트 정의 (2026-12-11 확정): NI / RM / MOD(M kit, T kit)
  const MOD_ALL = [KIND.MOD_M, KIND.MOD_T];
  // 잠재 RM·MOD: 최초설치일=설치일(NI) 승강기 중 15~24년차, 3단계 주홍색
  const POT_BANDS = [DIMS.age.indexOf("15~17년"), DIMS.age.indexOf("18~20년"), DIMS.age.indexOf("21~24년")];
  const POT_LABELS = ["15~17년차", "18~20년차", "21~24년차"];
  const POT_COLORS = ["#FFC4A3", "#FF8A4C", "#E8590C"];
  const ORIGIN_NI = DIMS.origin.indexOf("최초설치일=설치일");
  const ORIGIN_RM = DIMS.origin.indexOf("최초설치일≠설치일");
  // 잠재 RM·MOD 대상 (2026-12-11 확정): NI는 최초설치일, RM은 교체 설치일 기준 만 경과연수(cycle_age)
  const HAS_CYCLE = !!DIMS.cycle_age;
  const POT_AGE = HAS_CYCLE ? "cycle_age" : "age";
  const POT_SCOPE = HAS_CYCLE ? "NI(최초설치일 기준) + RM(교체 설치일 기준)" : "NI 승강기";
  function potFlt(extra) {
    if (!HAS_CYCLE) return baseFlt(Object.assign({ origin: ORIGIN_NI }, extra || {}));
    const po = S.page === "mod" ? local.potOrigin : "ALL"; // NI·RM 구분 조회는 RM·MOD 화면에서만
    const f = baseFlt(Object.assign(po === "NI" ? { origin: ORIGIN_NI } : po === "RM" ? { origin: ORIGIN_RM } : {}, extra || {})); f.cycle_age = f.age; delete f.age; return f; // 판정 불가 origin은 cycle_age "미상"이라 자동 제외
  }
  // 25년 이상: 법정 조치 기한(25년)이 지나 실질 잠재 시장이 아님 → 그래프에는 회색으로 표시, 잠재 합계에서 제외
  const OVER_BAND = DIMS.age.indexOf("25년 이상");
  const CHART_BANDS = POT_BANDS.concat([OVER_BAND]);
  const CHART_LABELS = POT_LABELS.concat(["25년 이상"]);
  const CHART_COLORS = POT_COLORS.concat(["#C3CAD1"]);
  // MOD 이력이 있는 승강기는 잠재 시장 화면에서 집계·표시하지 않음 (2026-12-11 사용자 확정)
  const NO_MOD = DIMS.mod_hist.indexOf("MOD 이력 없음");
  // 지표별 가용성 (V0.2 계약 변경안): "확인 필요" 지표는 0으로 그리지 않는다
  const AV = META.availability || {};
  // 기준일 시장 분류 (2026-12-14 NI·RM 공통): mclass 차원이 있으면 M kit·잠재 추정·확인 필요·T kit 추정을 이 값으로 집계
  const MC = DIMS.mclass ? { M: DIMS.mclass.indexOf("M kit"), POT: DIMS.mclass.indexOf("잠재 추정"), CHK: DIMS.mclass.indexOf("확인 필요"),
    K: DIMS.mclass.findIndex((x) => x.startsWith("T kit")), OBS24: Math.max(DIMS.mclass.indexOf("25년 이상 수시 관측"), DIMS.mclass.indexOf("25년 이상 M kit")) } : null;
  // 2026-12-15 MOD 판정·잠재 개편: 만 25년 이상(M kit·T kit 적용 추정)은 RM 전용 잠재, 15~24년 미관측은 RM·MOD 공통 잠재. metadata.mclass_meta가 있으면 이 모드
  const POT_V2 = !!(MC && META.mclass_meta);
  const MKIT_FROM = META.mkit_from || "2019-03-28";
  const K_MODE = !!(MC && AV.MOD_T && AV.MOD_T.status === "추정");  // T kit = 기준일 추정 물량 (2026-12-14)
  const K_LABEL = "T kit 추정 · 공개 이력 미관측";
  const T_UNVERIFIED = K_MODE || !!(AV.MOD_T && AV.MOD_T.status === "확인 필요");  // T kit 월별 실적은 없음
  const POT_UNVERIFIED = !!(AV.potential && AV.potential.status === "확인 필요");
  const M_OBSERVED = !!(AV.MOD_M && AV.MOD_M.status === "최초 관측월");
  const UNVER = DIMS.mod_hist.indexOf("확인 필요");
  const CHECK = (why) => `<span class="calc-na" title="${esc(why || "근거 자료 확보 전")}">확인 필요</span>`;
  // T kit 미확인 기간에는 통합 MOD 대신 관측 M kit만 보여 준다
  const MOD_KINDS = T_UNVERIFIED ? [KIND.MOD_M] : MOD_ALL;
  const MOD_NAME = T_UNVERIFIED ? "M kit" : "MOD";
  const MK_NOTE = M_OBSERVED ? " (최초 관측월)" : "";
  const MY_FIRST = META.event_coverage && META.event_coverage.MOD_M ? META.event_coverage.MOD_M[0].slice(0, 4) : "—";
  // 잠재 막대: 15~24년 = 잠재 추정(공개 이력 수시 미관측), 25년 이상(회색) = T kit 추정. mclass가 없으면 예전 mod_hist 기준
  function potAgeMap(extra, group) {
    const g = group || [POT_AGE];
    if (!MC) return agg(BASE, { flt: potFlt(Object.assign({ mod_hist: NO_MOD }, extra || {})), group: g });
    const a = agg(BASE, { flt: potFlt(Object.assign({ mclass: MC.POT }, extra || {})), group: g });
    agg(BASE, { flt: potFlt(Object.assign({ mclass: MC.K }, extra || {})), group: g }).forEach((v, k) => a.set(k, (a.get(k) || 0) + v));
    if (POT_V2) agg(BASE, { flt: potFlt(Object.assign({ mclass: MC.OBS24 }, extra || {})), group: g }).forEach((v, k) => a.set(k, (a.get(k) || 0) + v));
    return a;
  }
  const mcSum = (cls) => (MC ? agg(BASE, { flt: potFlt({ mclass: cls }) }) : null);
  // 유형별 월별 실적 기간 (V0.3): metadata.event_coverage 밖의 월은 0이 아니라 "데이터 없음"
  const EVCOV = {};
  Object.entries(META.event_coverage || {}).forEach(([k, [a, b]]) => { if (KIND[k] !== undefined) EVCOV[KIND[k]] = [ymIndex[a] ?? 0, ymIndex[b] ?? MONTHS.length - 1]; });
  // LIVE(event_coverage 있음)에서 키가 없는 유형(MOD_T 등)은 월별 미제공 → "—". 예전 JSON·DEMO만 전 기간 가용으로 본다 (V0.3 계약 검토 후속)
  const HAS_EVCOV = !!META.event_coverage;
  const API_SRC = (META.sources || []).find((x) => x.id === "install_api" && String(x.status || "").startsWith("연동")) || null;
  const API_FROM = API_SRC && META.data_as_of ? MONTHS.findIndex((m) => m > META.data_as_of.slice(0, 7)) : -1;
  const API_ON = API_FROM >= 0;
  const API_RANGE = API_ON ? (API_FROM === MONTHS.length - 1 ? MONTHS[API_FROM] : `${MONTHS[API_FROM]}~${MONTHS[MONTHS.length - 1]}`) : "";
  const IAPI_ON = API_ON && (META.sources || []).some((x) => x.id === "inspect_api" && String(x.status || "").startsWith("연동"));
  const IAPI_NOTE = IAPI_ON ? `M kit ${API_RANGE}은 안전검사이력 API 수집분(이후 승인될 검사가 더해질 수 있음)` : "";
  // 기준일 추정·잠재 영역 배지 (V0.4 MOD 화면 명세, GPT 검수 채택)
  const ASOF_BADGE = IS_DEMO || !META.data_as_of ? "" : `<span class="asof-badge">기준일 ${META.data_as_of} · 월별 기간 선택 미적용</span>`;
  const API_NOTE = API_ON ? `${API_RANGE}은 설치정보 API 수집분, 이전 월(전년 동월 포함)은 ${META.data_as_of} 설치 스냅샷` : "";
  // RM 연도 구간별 검사 근거 (V0.4 RM 검수 후속, GPT 확정 문구 2026-12-14). 수치는 바꾸지 않고 각주·툴팁에만 표시
  const RM_BASIS = [
    [2018, 2019, "설치 스냅샷의 날짜 차이로 집계. 일부는 설치일 당일 수시검사로 관측되며, 당시 교체 검사 분류 기준은 확인 필요."],
    [2020, 2022, "설치 스냅샷의 날짜 차이로 집계. 설치검사 합격일 일치로 설치일을 대조했으며, 원본에서 교체설치 표기를 확인할 수 없는 기간."],
    [2023, 9999, "설치 스냅샷의 날짜 차이로 집계. 연결 가능한 설치검사 기록에서 합격일과 교체설치 표기를 대조."],
  ];
  const rmBasis = (ymIdx) => {
    if (IS_DEMO || ymIdx === undefined || ymIdx === null) return "";
    if (API_ON && ymIdx >= API_FROM) return "설치정보 API 수집분 · 추후 변경 가능";
    const y = +MONTHS[ymIdx].slice(0, 4); const b = RM_BASIS.find(([a, z]) => y >= a && y <= z);
    return b ? b[2] : "";
  };
  const covered = (kind, i) => { const c = EVCOV[kind]; return c ? i >= c[0] && i <= c[1] : !HAS_EVCOV; };
  const allCovered = (kinds, months) => kinds.every((k) => months.every((i) => covered(k, i)));
  function evSum(kinds, months, extraFlt) {
    if (!months || !months.length || !allCovered(kinds, months)) return null;
    return agg(EV, { flt: Object.assign(evFlt(), extraFlt || {}), ym: months, kind: kinds });
  }
  function evBy(kinds, months, group, extraFlt) {
    if (!months || !months.length || !allCovered(kinds, months)) return null;
    return agg(EV, { flt: Object.assign(evFlt(), extraFlt || {}), ym: months, kind: kinds, group });
  }

  // ---------- 건물용도 세그먼트 공통 ----------
  const SEG_COLORS = { APT: "#123C3A", "APT外": "#4978AD", STO: "#D08C3C", "확인 필요": "#C3CAD1" };
  const SEG_CHK = HAS_SEG ? DIMS.bseg.indexOf("확인 필요") : -1;
  const SEG_ORDER = HAS_SEG ? DIMS.bseg.map((_, i) => i) : [];
  const SEG_INFO = META.building_segment || {};
  const SEG_OVR = (SEG_INFO.overrides && SEG_INFO.overrides.running) || 0;  // 세그먼트 개별 지정 대수 (2026-12-22, config/segment_overrides.csv)
  // 전체 = APT + APT外 + STO + 확인 필요 검산 문구 (같은 필터의 전체 값을 따로 집계해 비교)
  function segCheck(map, total, unit) {
    if (!HAS_SEG || map === null || total === null) return "";
    const parts = SEG_ORDER.map((i) => map.get(i) || 0);
    const sum = parts.reduce((a, b) => a + b, 0);
    const ok = sum === total;
    return `<span class="${ok ? "" : "calc-na"}">전체 ${fmtNU(total, unit || "대")} = ${DIMS.bseg.map((n, i) => `${esc(n)} ${fmtN(parts[i])}`).join(" + ")}${ok ? "" : ` (합계 ${fmtN(sum)} 불일치)`}</span>`;
  }
  const SEG_NOTE = HAS_SEG ? `세그먼트: STO = 건물당 호기수 ${SEG_INFO.sto_max_units || 2}대 이하 그리고 정격속도 ${SEG_INFO.sto_max_speed_mmin || 105}m/min 이하(용도 무관) · APT = 나머지 중 공동주택 · APT外 = 나머지 중 그 밖에 용도가 확인된 건물 · 확인 필요 = 속도·건물 주소가 없어 STO 여부를 모르거나 용도가 없는 승강기 · 호기수는 기준일 설치 스냅샷의 같은 건물 주소 대수(설치 API 월은 신규 호기 포함)` : "";
  // 오버뷰 NI·RM·M kit 다중 선택 필터 (2026-12-22 Frank): 기본 3개 모두, 최소 1개는 남김
  const OV_KINDS = () => [["NI", "NI", [KIND.NI], "#007D75"], ["RM", "RM", [KIND.RM], "#4978AD"], ["MK", MOD_NAME, MOD_KINDS, "#E8590C"]];
  const kindSel = (key) => (local[key] || "NI,RM,MK").split(",").filter(Boolean);
  const kindBtn = (key) => { const on = kindSel(key); return `<div class="kindseg" role="group" aria-label="표시할 세그먼트">${OV_KINDS().map(([k, l, , c]) => { const o = on.includes(k); return `<button data-kindtog="${key}|${k}" class="${o ? "on" : ""}" aria-pressed="${o}" style="--kc:${c}" title="${o ? "누르면 숨김" : "누르면 표시"}"><span class="kbox">${o ? "✓" : ""}</span>${l}</button>`; }).join("")}</div>`; };
  // 잠재시장 기준 (2026-12-22 Frank): 만 15 / 18 / 21 / 25년 경계와 근거
  const potCriteria = (compact) => `<div class="pot-criteria${compact ? " compact" : ""}">
    <div class="pc-item pc-common"><div class="pc-age">${POT_LABELS.map((l, i) => `<span class="pc-chip" style="background:${POT_COLORS[i]}">${l.replace("년차", "년")}</span>`).join("")}</div>
      <div class="pc-txt"><b>RM·MOD 공통 잠재 (만 15~24년)</b> · 만 15년부터 정밀안전검사 실시 → 교체(RM)·부분교체(M kit) 수요 시작</div></div>
    <div class="pc-item pc-rm"><div class="pc-age"><span class="pc-chip" style="background:#C3CAD1;color:#18232D">25년 이상</span></div>
      <div class="pc-txt"><b>RM 전용 잠재 (만 25년 이상)</b> · 정기검사 주기 6개월로 단축 · 정상 운행 중이면 T kit 적용으로 보아 M kit 필요 없음 → MOD 잠재에서 뺌</div></div></div>`;
  const segBtn = () => (HAS_SEG ? `<div class="seg">${[["seg", "세그먼트"], ["btype", "상세 용도"]].map(([k, l]) => `<button data-btview="${k}" class="${local.btView === k ? "on" : ""}">${l}</button>`).join("")}</div>` : "");
  const SEG_VIEW = () => HAS_SEG && local.btView === "seg";
  // 세그먼트별 당기 vs 비교 기간 막대 (이벤트 큐브). 반환: 당기 Map(세그먼트 → 대수)
  function segCmpChart(id, kinds, p, unitName) {
    const cur = evBy(kinds, p.cur, ["bseg"]) || new Map();
    const prv = evBy(kinds, p.cmp, ["bseg"]);
    const rows = SEG_ORDER.map((i) => ({ n: DIMS.bseg[i], i, v: cur.get(i) || 0, pv: prv ? prv.get(i) || 0 : null }));
    const tot = rows.reduce((a, r) => a + r.v, 0);
    chart(id, {
      tooltip: { trigger: "axis", formatter: (arr) => { const r = rows[arr[0].dataIndex];
        return `<b>${esc(r.n)}</b> · ${unitName}<br>${p.label} ${tipN(r.v)} · ${tot ? ((r.v / tot) * 100).toFixed(1) + "%" : "—"}<br>${p.cmpLabel} ${tipN(r.pv)}<br>증감률 ${r.pv === null ? "비교 데이터 없음" : r.pv === 0 ? "계산 불가" : ((r.v / r.pv - 1) * 100).toFixed(1) + "%"}`; } },
      grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: rows.map((r) => r.n), axisLabel: { ...axisLabel, interval: 0, fontSize: 12 } },
      yAxis: { type: "value", axisLabel, splitLine },
      series: [{ name: p.cmpLabel, type: "bar", barMaxWidth: 40, itemStyle: { color: "#D5DCE2" }, data: rows.map((r) => r.pv) },
        { name: p.label, type: "bar", barMaxWidth: 40, data: rows.map((r) => ({ value: r.v, itemStyle: { color: SEG_COLORS[r.n] || "#007D75",
          borderColor: S.bseg === r.i ? "#18232D" : undefined, borderWidth: S.bseg === r.i ? 2 : 0 } })),
          label: { show: true, position: "top", fontSize: 11, formatter: (x) => x.value.toLocaleString("ko-KR") } }],
    }, (e) => setState({ bseg: rows[e.dataIndex].i }));
    return evBy(kinds, p.cur, ["bseg"]);
  }

  // ---------- 표시 형식 ----------
  const NA = '<span class="na" title="데이터 없음">—</span>';
  const CALC_NA = (why) => `<span class="calc-na" title="${why || "분모가 0이거나 비교 데이터 없음"}">계산 불가</span>`;
  const fmtN = (v) => (v === null || v === undefined ? NA : v.toLocaleString("ko-KR"));
  const fmtNU = (v, u) => (v === null || v === undefined ? NA : v.toLocaleString("ko-KR") + u);
  const share = (num, den) => (num === null || den === null || den === undefined ? null : den === 0 ? NaN : num / den);
  const growth = (cur, prev) => (cur === null || prev === null || prev === undefined ? null : prev === 0 ? NaN : cur / prev - 1);
  const fmtPct = (v, digits = 1) => (v === null ? NA : Number.isNaN(v) ? CALC_NA() : (v * 100).toFixed(digits) + "%");
  const fmtSigned = (v, unit, digits = 1) => {
    if (v === null) return '<span class="na" title="데이터 없음 또는 비교 데이터 없음">—</span>';
    if (Number.isNaN(v)) return CALC_NA("분모가 0");
    const x = v * 100; const cls = x > 0 ? "up" : x < 0 ? "down" : "";
    return `<span class="${cls}">${x > 0 ? "+" : ""}${x.toFixed(digits)}${unit}</span>`;
  };
  const fmtYoY = (v) => fmtSigned(v, "%");
  const fmtPp = (v) => fmtSigned(v, "%p");
  const ppDiff = (a, b) => (a === null || b === null ? null : Number.isNaN(a) || Number.isNaN(b) ? NaN : a - b);
  const csvNum = (v) => (v === null || v === undefined ? "" : v);
  const csvPct = (v) => (v === null || v === undefined ? "" : Number.isNaN(v) ? "계산 불가" : (v * 100).toFixed(2));
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const demoTag = IS_DEMO ? '<span class="badge-demo">DEMO</span>' : "";

  // ---------- 차트 ----------
  const charts = [];
  function chart(id, option, onClick) {
    const el = document.getElementById(id);
    if (!el) return null;
    const c = echarts.init(el, null, { renderer: "canvas" });
    const base = {
      textStyle: { fontFamily: getComputedStyle(document.body).fontFamily, color: "#18232D" },
      grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
      animation: false,
    };
    c.setOption(Object.assign(base, option));
    if (onClick) c.on("click", onClick);
    charts.push(c);
    return c;
  }
  window.addEventListener("resize", () => charts.forEach((c) => c.resize()));
  const axisLabel = { color: "#84909C", fontSize: 11 };
  const splitLine = { lineStyle: { color: "#EEF1F3" } };
  const tipN = (v) => (v === null || v === undefined || v === "-" ? "데이터 없음" : Number(v).toLocaleString("ko-KR") + "대");
  const fmtPctTxt = (v) => (v === null || v === undefined ? "—" : Number.isNaN(v) ? "계산 불가" : (v * 100).toFixed(1) + "%");

  // ---------- 공통 UI ----------
  const PAGES = [
    ["overview", "Market Overview", "NI·RM·MOD·서비스 시장 요약"],
    ["signals", "Market Signals", "규칙 기반 자동 인사이트 (증감률·M/S 변화·데이터 품질)"],
    ["ni", "NI Market", "신규 설치 시장"],
    ["mod", "RM·MOD Market", "RM 실적, MOD(M kit) 실적, T kit 추정과 잠재 시장"],
    ["service", "Service Market", "유지관리 시장 (기준일 스냅샷)"],
    ["competitor", "Competitor Analysis", "제조사별 점유율과 세그먼트 강점"],
    ["segment", "Segment Analysis", "APT · APT外 · STO 세그먼트와 STO 조건 분석"].concat(HAS_SEG ? [] : ["soon"]),
    ["regional", "Regional Analysis", "시도 지도·순위표 · 세그먼트별 제조사 구성"].concat(META.region_standard && window.EMI_GEO ? [] : ["soon"]),
    ["explorer", "Data Explorer", "원천·정제 데이터 조회"],
    ["datamgmt", "Data Management", "출처·기준일·품질 상태"],
  ];
  function renderNav() {
    document.getElementById("nav").innerHTML = PAGES.map(([id, name, , flag], i) =>
      `<a href="#${id}" data-page="${id}" class="${S.page === id ? "active" : ""}">
        <span class="num">${String(i + 1).padStart(2, "0")}</span>${name}${flag === "soon" ? '<span class="tag">준비 중</span>' : ""}</a>`).join("");
  }

  function renderFreshness() {
    const asOf = META.data_as_of;
    const ok = META.last_success_at;
    document.getElementById("freshness").innerHTML = `
      <div class="fresh-item"><span class="k">${API_ON ? "설치 스냅샷 기준일" : "자료 기준일"}</span><span class="v ${asOf ? "" : "none"}">${asOf || "미연동"}</span></div>
      ${API_ON ? `<div class="fresh-item"><span class="k">API 반영</span><span class="v">${API_RANGE}${META.api_through ? ` · ~${esc(META.api_through)}` : ""} (NI·RM${IAPI_ON ? "·M kit" : ""})</span></div>` : ""}
      ${!IS_DEMO && META.coverage && META.coverage.inspection ? `<div class="fresh-item"><span class="k">검사 이력</span><span class="v">~${esc(String(META.coverage.inspection[META.coverage.inspection.length - 1]))}</span></div>` : ""}
      <div class="fresh-item"><span class="k">${API_ON ? "설치 API 수집 성공" : "마지막 수집 성공"}</span><span class="v ${ok ? "" : "none"}">${ok || "수집 이력 없음"}</span></div>
      ${IS_DEMO ? `<div class="fresh-item"><span class="k">DEMO 생성</span><span class="v">${META.generated_at.slice(0, 10)}</span></div>` : ""}`;
    document.getElementById("demoBanner").innerHTML = IS_DEMO
      ? `<b>DEMO</b> · 화면의 수치는 모두 가상 값입니다. 실제 시장 실적이나 공단 공식 통계가 아니며, 실제 데이터는 아직 연결되지 않았습니다. (DEMO 기준월 ${META.reference_month})`
      : "";
    document.getElementById("demoBanner").style.display = IS_DEMO ? "" : "none";
    const sub = document.querySelector(".brand-sub"); if (sub) sub.textContent = IS_DEMO ? "V0.1 프로토타입 (DEMO)" : (API_ON ? `V0.9 실데이터 · 지역 지도 · 설치 API ${MONTHS[API_FROM]}~` : "V0.9 실데이터 · 지역 지도");
    const src = document.getElementById("dataSrc"); if (src) src.textContent = IS_DEMO ? "데이터: 가상 DEMO" : `데이터: 공공데이터포털 · 기준일 ${META.data_as_of}`;
    document.title = `Elevator Market Intelligence · ${IS_DEMO ? "V0.1 DEMO" : "V0.9"}`;
  }

  function opt(v, label, cur) { return `<option value="${v}" ${String(cur) === String(v) ? "selected" : ""}>${esc(label)}</option>`; }
  function renderFilters() {
    const years = [...new Set(MONTHS.map((m) => +m.slice(0, 4)))];
    const sel = (key, label, options, hint) => `<label>${label}${hint ? ` <span class="hint">${hint}</span>` : ""}
      <select data-key="${key}" class="${S[key] !== null && S[key] !== DEFAULT[key] ? "set" : ""}">${options}</select></label>`;
    const dimOpts = (key, all) => opt("", all || "전체", S[key] === null ? "" : S[key]) + DIMS[key].map((n, i) => opt(i, n, S[key])).join("");
    document.getElementById("filters").innerHTML =
      sel("year", "연도", years.map((y) => opt(y, y + "년", S.year)).join("")) +
      sel("month", "기준 월", Array.from({ length: 12 }, (_, i) => opt(i + 1, i + 1 + "월", S.month)).join("")) +
      sel("mode", "집계 단위", ["YTD", "M", "Q", "Y"].map((m) => opt(m, MODE_LABEL[m], S.mode)).join("")) +
      sel("compare", "비교 기준", opt("yoy", "전년 동기", S.compare) + opt("prev", "직전 기간 (전월·전분기)", S.compare)) +
      sel("maker", "제조사·업체", opt("", "전체", S.maker === null ? "" : S.maker) + DIMS.maker.map((n, i) => opt(i, n, S.maker)).join(""), "분모 유지") +
      FILTER_DIMS.map(([k, l]) => (k === "age" && HAS_CYCLE && S.page === "mod"
        ? sel(k, "최근 설치·교체 후 경과연수", dimOpts(k), "잠재시장")
        : sel(k, l, dimOpts(k), k === "age" ? "운행 대수 지표만" : ""))).join("") +
      `<div class="filter-actions"><button class="btn" id="btnReset">필터 초기화</button><button class="btn primary" id="btnCsv">CSV 다운로드</button></div>`;
  }

  function renderChips() {
    const chips = [];
    if (S.maker !== null) chips.push(["maker", "제조사: " + DIMS.maker[S.maker]]);
    FILTER_DIMS.forEach(([k, l]) => { if (S[k] !== null) chips.push([k, `${k === "age" && HAS_CYCLE && S.page === "mod" ? "최근 설치·교체 후 경과연수" : l}: ${DIMS[k][S[k]]}`]); });
    document.getElementById("chips").innerHTML = chips.map(([k, t]) =>
      `<span class="chip">${esc(t)}<button data-clear="${k}" title="이 조건 해제">×</button></span>`).join("");
  }

  function conditionText() {
    const p = period();
    const parts = [`기간: ${p.label}`, `비교: ${p.cmpLabel}`, `제조사: ${S.maker === null ? "전체" : DIMS.maker[S.maker]}`];
    FILTER_DIMS.forEach(([k, l]) => parts.push(`${l}: ${S[k] === null ? "전체" : DIMS[k][S[k]]}`));
    return parts.join(" / ");
  }

  // ---------- 표 ----------
  // cols: [{key,label,fmt?,csv?}], rows: [{..., _focus, _click}]
  function tableHtml(id, cols, rows, opts = {}) {
    const sort = local.sort[id];
    let sorted = rows.slice();
    if (sort) {
      sorted.sort((a, b) => {
        const x = a[sort.key], y = b[sort.key];
        const nx = x === null || Number.isNaN(x) ? -Infinity : x, ny = y === null || Number.isNaN(y) ? -Infinity : y;
        const r = typeof nx === "string" ? String(nx).localeCompare(String(ny), "ko") : nx - ny;
        return sort.asc ? r : -r;
      });
    }
    const head = cols.map((c) => `<th data-sort="${id}|${c.key}" class="${c.left ? "l " : ""}${sort && sort.key === c.key ? "sorted" + (sort.asc ? " asc" : "") : ""}">${c.label}</th>`).join("");
    const body = sorted.map((r) => `<tr class="${r._focus ? "focus" : ""} ${r._click ? "clickable" : ""}" ${r._click ? `data-click='${JSON.stringify(r._click)}'` : ""}>` +
      cols.map((c) => `<td class="${c.left ? "l" : ""}">${c.fmt ? c.fmt(r[c.key], r) : esc(r[c.key])}</td>`).join("") + "</tr>").join("");
    const total = opts.total ? `<tr class="total">${cols.map((c) => `<td class="${c.left ? "l" : ""}">${c.fmt ? c.fmt(opts.total[c.key], opts.total) : esc(opts.total[c.key] ?? "")}</td>`).join("")}</tr>` : "";
    return `<div class="table-wrap"><table class="data" id="${id}"><thead><tr>${head}</tr></thead><tbody>${body}${total}</tbody></table></div>`;
  }

  // 페이지가 CSV로 내보낼 표를 등록
  let CSV = null; // {name, cols:[{label, csv(row)}], rows}
  const CSV_CUR = () => CSV;

  function downloadCsv(which) {
    const CSV = which || CSV_CUR();
    if (!CSV) { alertInline("이 화면에는 내보낼 데이터가 없습니다."); return; }
    const lines = [];
    lines.push(`# ${CSV.title}`);
    lines.push(`# 조건: ${conditionText()}`);
    if (IS_DEMO) lines.push("# DEMO 가상 수치 · 실제 실적 아님");
    lines.push(CSV.cols.map((c) => c.label).join(","));
    CSV.rows.forEach((r) => lines.push(CSV.cols.map((c) => {
      const v = c.csv ? c.csv(r) : r[c.key];
      const s = v === null || v === undefined ? "" : String(v);
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    }).join(",")));
    const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    const p = period();
    a.download = `${CSV.name}_${S.year}${String(S.month).padStart(2, "0")}_${S.mode}${IS_DEMO ? "_DEMO" : ""}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    void p;
  }
  function alertInline(msg) {
    const b = document.getElementById("demoBanner");
    const prev = b.innerHTML; b.style.display = ""; b.innerHTML = esc(msg);
    setTimeout(() => { b.innerHTML = prev; renderFreshness(); }, 2500);
  }

  // V0.7 관리자 PC 로컬 서버(scripts/serve.py)로 열었을 때만 [업데이트] 버튼. 더블클릭(file://)·배포 페이지에서는 숨김
  function initUpdater() {
    const box = document.getElementById("updater");
    const L = window.__EMI_LOCAL__;
    if (!box || !L || !/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) return;
    let since = 0, timer = null;
    const driveOn = () => { try { return localStorage.getItem("emiDrive") !== "0"; } catch (e) { return true; } };
    const view = (s, msg, cls) => {
      const busy = s && s.running;
      const label = !s || busy ? "" : s.up_to_date ? `최신 · ${s.target_end}까지` : `업데이트 필요 · 목표 ${s.target_end} (반영 ${s.api_through || "없음"})`;
      box.hidden = false;
      box.innerHTML = `<button class="btn primary" id="updBtn" ${busy || (s && !s.has_key) ? "disabled" : ""}>${busy ? "업데이트 중…" : "업데이트"}</button>
        ${s && !busy ? `<label class="upd-drive" title="${s.drive_ready ? "끄면 PC 작업 폴더에만 저장" : "drive_sync.py auth를 한 뒤 사용 가능"}"><input type="checkbox" id="updDrive" ${s.drive_ready ? "" : "disabled"} ${s.drive_ready && driveOn() ? "checked" : ""}> Drive 업로드</label>` : ""}
        ${label ? `<span class="upd-state ${s.up_to_date ? "ok" : "due"}">${esc(label)}</span>` : ""}
        ${s && !busy && s.last_run && s.last_run.ok && s.last_run.drive_error ? '<span class="upd-msg err">지난 실행 Drive 업로드 실패 · PC에는 반영됨</span>' : ""}
        ${s && !s.has_key ? '<span class="upd-msg err">인증키 없이 열림 · 창을 닫고 키를 넣어 다시 여세요</span>' : ""}
        ${msg ? `<span class="upd-msg ${cls || ""}">${esc(msg)}</span>` : ""}`;
      const b = document.getElementById("updBtn"); if (b) b.onclick = start;
      const d = document.getElementById("updDrive"); if (d) d.onchange = () => { try { localStorage.setItem("emiDrive", d.checked ? "1" : "0"); } catch (e) { /* 저장 불가 무시 */ } };
    };
    const status = () => fetch("/api/status", { cache: "no-store" }).then((r) => r.json());
    const poll = () => fetch(`/api/progress?since=${since}`, { cache: "no-store" }).then((r) => r.json()).then((p) => {
      since = p.next;
      const last = p.lines.filter((x) => x.trim()).pop();
      if (p.running) { if (last) view({ running: true, has_key: true, up_to_date: false, target_end: "", api_through: "" }, last.trim()); return; }
      clearInterval(timer); timer = null;
      if (p.result && p.result.ok) { view(null, "완료 · 새 자료로 다시 엽니다", "ok"); setTimeout(() => location.reload(), 800); }
      else status().then((s) => view(s, `중단: ${(p.result && p.result.error) || "알 수 없는 오류"} · 공개 자료는 그대로입니다`, "err"));
    }).catch(() => {});
    function start() {
      const d = document.getElementById("updDrive");
      const drive = !!(d && d.checked);
      fetch("/api/update", { method: "POST", headers: { "X-EMI-Token": L.token, "Content-Type": "application/json" }, body: JSON.stringify({ drive }) })
        .then((r) => r.json().then((j) => ({ ok: r.ok, j })))
        .then(({ ok, j }) => {
          if (!ok) return status().then((s) => view(s, j.error || "시작 실패", "err"));
          since = 0; view({ running: true, has_key: true, target_end: "", api_through: "" }, "수집 시작");
          timer = setInterval(poll, 1500);
        }).catch(() => view(null, "로컬 서버에 연결할 수 없습니다", "err"));
    }
    status().then((s) => { view(s); if (s.running) { timer = setInterval(poll, 1500); } }).catch(() => { box.hidden = true; });
  }

  function kpi(label, value, unit, sub, demo = true) {
    return `<div class="kpi"><div class="label">${label}${demo ? demoTag : ""}</div>
      <div class="value">${value}${unit && !/class="(na|calc-na)"/.test(value) ? `<span class="unit">${unit}</span>` : ""}</div>
      <div class="sub">${sub || "&nbsp;"}</div></div>`;
  }

  // 제조사별 당기/비교 실적과 점유율 행 생성 (분모 = 같은 조건 전체 시장)
  function makerRows(kinds, p) {
    const cur = evBy(kinds, p.cur, ["maker"]);
    const prv = evBy(kinds, p.cmp, ["maker"]);
    const curT = cur ? [...cur.values()].reduce((a, b) => a + b, 0) : null;
    const prvT = prv ? [...prv.values()].reduce((a, b) => a + b, 0) : null;
    const rows = DIMS.maker.map((name, i) => {
      const c = cur ? cur.get(i) || 0 : null;
      const v = prv ? prv.get(i) || 0 : null;
      const sh = share(c, curT), shp = share(v, prvT);
      return { maker: name, idx: i, cur: c, prev: v, yoy: growth(c, v), share: sh, prevShare: shp, dpp: ppDiff(sh, shp),
        _focus: S.maker === i, _click: { maker: i } };
    });
    return { rows, curT, prvT };
  }
  const focusMaker = () => (S.maker === null ? MK_HD : S.maker);

  // ---------- 페이지: Overview ----------
  function pageOverview(el) {
    const p = period();
    const ni = evSum([KIND.NI], p.cur), niP = evSum([KIND.NI], p.cmp);
    const rm = evSum([KIND.RM], p.cur), rmP = evSum([KIND.RM], p.cmp);
    const mod = evSum(MOD_ALL, p.cur), modP = evSum(MOD_ALL, p.cmp);
    const modM = evSum([KIND.MOD_M], p.cur), modT = evSum([KIND.MOD_T], p.cur);
    const unc = evSum([KIND.UNCLASSIFIED], p.cur);
    const fm = focusMaker();
    const fmNi = evSum([KIND.NI], p.cur, { maker: fm }), fmNiP = evSum([KIND.NI], p.cmp, { maker: fm });
    const fmSh = share(fmNi, ni), fmShP = share(fmNiP, niP);
    const run = agg(BASE, { flt: baseFlt() });
    const potMap = potAgeMap();
    const pot = POT_BANDS.reduce((a, k) => a + (potMap.get(k) || 0), 0);
    const kTot = K_MODE ? mcSum(MC.K) : null, chkTot = K_MODE ? mcSum(MC.CHK) : null;
    const unvMap = UNVER >= 0 ? agg(BASE, { flt: potFlt({ mod_hist: UNVER }), group: [POT_AGE] }) : new Map();
    const unv = POT_BANDS.reduce((a, k) => a + (unvMap.get(k) || 0), 0);
    const maint = agg(BASE, { flt: baseFlt(), group: ["maint"] });
    const fmMaintIdx = DIMS.maint.indexOf(DIMS.maker[fm]);
    const fmMaint = fmMaintIdx >= 0 ? maint.get(fmMaintIdx) || 0 : null;

    el.innerHTML = `
      <div class="kpis">
        ${kpi(`NI 시장 · ${MODE_LABEL[S.mode]}`, fmtN(ni), "대", `${p.cmpLabel} ${fmtYoY(growth(ni, niP))}`)}
        ${kpi(`RM 시장 · ${MODE_LABEL[S.mode]}`, fmtN(rm), "대", `${p.cmpLabel} ${fmtYoY(growth(rm, rmP))}`)}
        ${K_MODE
          ? kpi(`MOD M kit · ${MODE_LABEL[S.mode]}`, fmtN(modM), "대", `최초 관측월 · ${p.cmpLabel} ${fmtYoY(growth(modM, evSum([KIND.MOD_M], p.cmp)))} · T kit 추정 ${fmtNU(kTot, "대")}는 기준일 물량`)
          : T_UNVERIFIED
          ? kpi(`MOD 시장 · ${MODE_LABEL[S.mode]}`, CHECK(AV.MOD_T.basis), "", `M kit${MK_NOTE} ${fmtNU(modM, "대")} · T kit 확인 필요`)
          : kpi(`MOD 시장 · ${MODE_LABEL[S.mode]}`, fmtN(mod), "대", `${p.cmpLabel} ${fmtYoY(growth(mod, modP))} · M kit ${fmtNU(modM, "")} / T kit ${fmtNU(modT, "")}`)}
        ${kpi("Service 관리 대수 (운행중)", fmtN(run), "대", `${DIMS.maker[fm]} 관리 ${fmtNU(fmMaint, "대")} · 점유율 ${fmtPct(share(fmMaint, run))}`)}
        ${kpi(`${DIMS.maker[fm]} NI M/S`, fmtPct(fmSh), "", `${p.cmpLabel} 대비 ${fmtPp(ppDiff(fmSh, fmShP))}`)}
        ${POT_UNVERIFIED
          ? kpi("잠재 RM·MOD (15~24년차)", CHECK(AV.potential.basis), "", `이력 없음 확인 ${fmtNU(pot, "대")} · 이력 미확인 ${fmtNU(unv, "대")}`)
          : POT_V2 ? kpi("MOD 잠재 · 공통 (15~24년)", fmtN(pot), "대", `RM 잠재 ${fmtNU(pot + (potMap.get(OVER_BAND) || 0), "대")} (25년 이상 RM 전용 포함) · 운행 대수의 ${fmtPct(share(pot, run))}`)
          : K_MODE ? kpi("잠재 RM·MOD 추정 (15~24년차)", fmtN(pot), "대", `공개 이력 수시 미관측 · 확인 필요 ${fmtNU(chkTot, "대")} 별도 · 운행 대수의 ${fmtPct(share(pot, run))}`)
          : kpi("잠재 RM·MOD (15~24년차)", fmtN(pot), "대", `${POT_SCOPE} · MOD 이력 없음 확인 기준 · 운행 대수의 ${fmtPct(share(pot, run))}`)}
      </div>
      ${signalsCard(computeSignals(), 6)}
      <div class="card span-8"><div class="card-head"><div><h2>월별 NI·RM·${MOD_NAME} 추이 ${demoTag}</h2>
        <div class="desc">최근 24개월 · 기준월 ${p.endIdx !== null ? MONTHS[p.endIdx] : "—"}까지 · ${META.event_coverage && META.event_coverage.MOD_M ? `M kit 월별 실적은 ${META.event_coverage.MOD_M[0]}부터 · ` : ""}${K_MODE ? `M kit${MK_NOTE} · T kit 추정은 기준일 물량이라 추이에 없음` : T_UNVERIFIED ? `M kit${MK_NOTE}만 표시, T kit 확인 필요` : "MOD = M kit + T kit"}</div></div><div class="tools">${kindBtn("ovTrendK")}</div></div>
        <div class="chart" id="ovTrend"></div></div>
      <div class="card span-4"><h2>제조사별 NI 점유율 ${demoTag}</h2><div class="desc">${p.label} · 막대를 누르면 제조사 선택</div>
        <div class="chart" id="ovShare"></div></div>
      <div class="card span-6"><div class="card-head"><div><h2>건물용도별 규모 · Top 10 ${demoTag}</h2><div class="desc">${p.label} · 선택한 세그먼트 합계 상위 10개 상세 용도 · 막대를 누르면 해당 용도로 좁혀 봅니다</div></div>
        <div class="tools">${kindBtn("ovBtK")}</div></div>
        <div class="chart" id="ovBtype"></div><div class="note" id="ovBtNote"></div></div>
      <div class="card span-6"><h2>요약 지표 ${demoTag}</h2><div class="desc">${p.label} vs ${p.cmpLabel}</div><div id="ovTable"></div></div>`;

    // 추이
    const end = p.endIdx;
    if (end === null) {
      document.getElementById("ovTrend").outerHTML = `<div class="empty"><div class="big">선택한 기간에 데이터가 없습니다</div>기준 월을 바꿔 보세요.</div>`;
    } else {
      const idx = []; for (let i = Math.max(0, end - 23); i <= end; i++) idx.push(i);
      const trK = kindSel("ovTrendK");
      const niM = agg(EV, { flt: evFlt(), ym: idx, kind: [KIND.NI], group: ["ym"] });
      const rmMo = agg(EV, { flt: evFlt(), ym: idx, kind: [KIND.RM], group: ["ym"] });
      const modMo = agg(EV, { flt: evFlt(), ym: idx, kind: MOD_KINDS, group: ["ym"] });
      chart("ovTrend", {
        tooltip: { trigger: "axis", valueFormatter: tipN },
        legend: { top: 0, right: 0, data: trK.map((k) => (k === "MK" ? MOD_NAME : k)), selectedMode: false },
        xAxis: { type: "category", data: idx.map((i) => MONTHS[i].replace("-", ".")), axisLabel },
        yAxis: { type: "value", axisLabel, splitLine },
        series: [
          { k: "NI", name: "NI", type: "bar", data: idx.map((i) => niM.get(i) || 0), itemStyle: { color: "#007D75" }, barMaxWidth: 18 },
          { k: "RM", name: "RM", type: "line", data: idx.map((i) => rmMo.get(i) || 0), itemStyle: { color: "#4978AD" }, symbolSize: 5 },
          { k: "MK", name: MOD_NAME, type: "line", data: idx.map((i) => (allCovered(MOD_KINDS, [i]) ? modMo.get(i) || 0 : null)), itemStyle: { color: "#E8590C" }, symbolSize: 5 },
        ].filter((x) => trK.includes(x.k)).map(({ k, ...x }) => x),
      });
    }
    // 제조사 점유율
    const mr = makerRows([KIND.NI], p);
    const shRows = mr.rows.filter((r) => r.cur !== null).sort((a, b) => a.cur - b.cur);
    chart("ovShare", {
      tooltip: { trigger: "item", formatter: (x) => `${x.name}<br>${tipN(shRows[x.dataIndex].cur)} · ${(x.value * 100).toFixed(1)}%` },
      grid: { left: 8, right: 44, top: 8, bottom: 8, containLabel: true },
      xAxis: { type: "value", axisLabel: { ...axisLabel, formatter: (v) => Math.round(v * 100) + "%" }, splitLine },
      yAxis: { type: "category", data: shRows.map((r) => r.maker), axisLabel: { color: "#18232D" } },
      series: [{ type: "bar", data: shRows.map((r) => ({ value: Number.isNaN(r.share) || r.share === null ? 0 : r.share,
        itemStyle: { color: mkColor(r.maker), opacity: S.maker === null || S.maker === r.idx ? 1 : 0.35 } })),
        label: { show: true, position: "right", formatter: (x) => (x.value * 100).toFixed(1) + "%", fontSize: 11 }, barMaxWidth: 16 }],
    }, (e) => setState({ maker: shRows[e.dataIndex].idx }));
    // 건물용도: 선택 세그먼트(NI·RM·M kit) 합계 상위 10개 상세 용도, 세그먼트별 묶음 막대 (2026-12-22)
    const btK = kindSel("ovBtK");
    const btDefs = OV_KINDS().filter(([k]) => btK.includes(k));
    const btMaps = btDefs.map(([, , kinds]) => evBy(kinds, p.cur, ["btype"]));
    const btAll = DIMS.btype.map((n, i) => ({ n, i, vs: btMaps.map((m) => (m ? m.get(i) || 0 : null)) }));
    btAll.forEach((r) => (r.t = r.vs.reduce((a, v) => a + (v || 0), 0)));
    const btRows = btAll.filter((r) => r.t > 0).sort((a, b) => b.t - a.t || a.i - b.i).slice(0, 10);
    const btRest = btAll.filter((r) => !btRows.includes(r));
    const naK = btDefs.filter((d, j) => !btMaps[j]).map(([, l]) => l);
    document.getElementById("ovBtNote").innerHTML = `Top 10 밖 ${fmtN(btRest.filter((r) => r.t > 0).length)}개 용도 ${btDefs.map(([, l], j) => `${l} ${btMaps[j] ? fmtN(btRest.reduce((a, r) => a + (r.vs[j] || 0), 0)) : "—"}`).join(" · ")}`
      + (naK.length ? ` · ${naK.join("·")}는 선택 기간에 월별 실적이 없어 표시하지 않음` : "");
    chart("ovBtype", {
      tooltip: { trigger: "axis", formatter: (a) => `<b>${esc(btRows[a[0].dataIndex].n)}</b><br>` + a.map((x) => `${x.marker}${x.seriesName} ${tipN(x.value)}`).join("<br>") + (a.length > 1 ? `<br>합계 ${tipN(btRows[a[0].dataIndex].t)}` : "") },
      legend: { top: 0, right: 0, data: btDefs.map(([, l]) => l), selectedMode: false },
      grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: btRows.map((r) => r.n), axisLabel: { ...axisLabel, interval: 0, rotate: 30 } },
      yAxis: { type: "value", axisLabel, splitLine },
      series: btDefs.map(([, l, , c], j) => ({ name: l, type: "bar", barMaxWidth: 16, itemStyle: { color: c },
        data: btRows.map((r) => ({ value: r.vs[j], itemStyle: { color: c, opacity: S.btype === null || S.btype === r.i ? 1 : 0.35 } })) })),
    }, (e) => setState({ btype: btRows[e.dataIndex].i }));

    const rows = [
      { m: "NI 시장 (대)", cur: ni, prev: niP, chg: growth(ni, niP), kind: "n" },
      { m: "RM 시장 (대)", cur: rm, prev: rmP, chg: growth(rm, rmP), kind: "n" },
      { m: "MOD 시장 (대)", cur: mod, prev: modP, chg: growth(mod, modP), kind: "n", chk: T_UNVERIFIED },
      { m: `· MOD M kit (대${MK_NOTE ? ", 최초 관측월" : ""})`, cur: modM, prev: evSum([KIND.MOD_M], p.cmp), chg: growth(modM, evSum([KIND.MOD_M], p.cmp)), kind: "n" },
      { m: "· MOD T kit (대)", cur: modT, prev: evSum([KIND.MOD_T], p.cmp), chg: growth(modT, evSum([KIND.MOD_T], p.cmp)), kind: "n", chk: T_UNVERIFIED },
      { m: "분류 불가 (날짜·ID 무효, 대)", cur: unc, prev: evSum([KIND.UNCLASSIFIED], p.cmp), chg: null, kind: "n", nochg: true },
      { m: `${DIMS.maker[fm]} NI M/S`, cur: fmSh, prev: fmShP, chg: ppDiff(fmSh, fmShP), kind: "pct" },
      { m: "운행 대수 (기준일 스냅샷)", cur: run, prev: null, chg: null, kind: "n", snap: true },
    ];
    const cols = [
      { key: "m", label: "지표" },
      { key: "cur", label: "당기", fmt: (v, r) => (r.chk ? CHECK() : r.kind === "pct" ? fmtPct(v) : fmtN(v)) },
      { key: "prev", label: p.cmpLabel, fmt: (v, r) => (r.chk ? CHECK() : r.snap ? '<span class="na" title="스냅샷 1개">스냅샷 1개</span>' : r.kind === "pct" ? fmtPct(v) : fmtN(v)) },
      { key: "chg", label: "증감", fmt: (v, r) => (r.snap || r.nochg || r.chk ? NA : r.kind === "pct" ? fmtPp(v) : fmtYoY(v)) },
    ];
    document.getElementById("ovTable").innerHTML = tableHtml("tOverview", cols, rows);
    CSV = { name: "overview_summary", title: "Market Overview 요약 지표", rows,
      cols: [{ label: "지표", key: "m" },
        { label: "당기", csv: (r) => (r.chk ? "확인 필요" : r.kind === "pct" ? csvPct(r.cur) : csvNum(r.cur)) },
        { label: p.cmpLabel, csv: (r) => (r.chk ? "확인 필요" : r.kind === "pct" ? csvPct(r.prev) : csvNum(r.prev)) },
        { label: "증감(% 또는 %p)", csv: (r) => (r.snap || r.nochg || r.chk ? "" : csvPct(r.chg)) }] };
  }

  // ---------- 페이지: NI ----------
  const SPEC_TABS = [["speed", "정격속도"], ["floors", "운행층수"], ["load", "적재하중"], ["etype", "종류"]];
  const DRILL_TABS = [["region", "지역"], ["btype", "건물용도"], ["etype", "종류"], ["speed", "정격속도"], ["floors", "운행층수"], ["load", "적재하중"], ["maker", "제조사"]];
  const EXTRA_CSV = {};
  function makerTableCols(p) {
    return [
      { key: "maker", label: "제조사", fmt: (v) => `<span class="swatch" style="background:${mkColor(v)}"></span>${esc(v)}` },
      { key: "cur", label: "당기(대)", fmt: fmtN },
      { key: "prev", label: `${p.cmpLabel}(대)`, fmt: fmtN },
      { key: "yoy", label: "증감률", fmt: fmtYoY },
      { key: "share", label: "M/S", fmt: (v) => fmtPct(v) },
      { key: "dpp", label: "M/S 증감", fmt: fmtPp },
    ];
  }
  function makerCsv(name, title, mr, p) {
    CSV = { name, title, rows: mr.rows.concat([{ maker: "전체 시장", cur: mr.curT, prev: mr.prvT, yoy: growth(mr.curT, mr.prvT), share: mr.curT === null ? null : mr.curT ? 1 : NaN, dpp: null }]),
      cols: [{ label: "제조사", key: "maker" }, { label: "당기(대)", csv: (r) => csvNum(r.cur) }, { label: `${p.cmpLabel}(대)`, csv: (r) => csvNum(r.prev) },
        { label: "증감률(%)", csv: (r) => csvPct(r.yoy) }, { label: "M/S(%)", csv: (r) => csvPct(r.share) }, { label: "M/S 증감(%p)", csv: (r) => csvPct(r.dpp) }] };
  }
  function pageNi(el) {
    const p = period();
    const mr = makerRows([KIND.NI], p);
    const fm = focusMaker();
    const fr = mr.rows[fm];
    const years = [...new Set(MONTHS.map((m) => +m.slice(0, 4)))];
    const lastY = +lastYm.slice(0, 4), lastM = +lastYm.slice(5);
    const ys = local.niYear; // "Y" 연간 · "YTD" 1~기준월 동기간
    const upTo = ys === "YTD" ? S.month : 12;
    const yIdx = years.map((y) => Array.from({ length: upTo }, (_, i) => ymIndex[ymKey(y, i + 1)]).filter((v) => v !== undefined && covered(KIND.NI, v)));
    const yPartial = years.map((y, j) => yIdx[j].length < upTo);
    const yLab = years.map((y, j) => `${y}${yPartial[j] ? `*` : ""}`);
    const V = local.niV || {};
    el.innerHTML = `
      <div class="kpis">
        ${kpi(`NI 시장 · ${p.label}`, fmtN(mr.curT), "대", `${p.cmpLabel} ${fmtNU(mr.prvT, "대")}`)}
        ${kpi(`증감률 (${p.cmpLabel})`, fmtYoY(growth(mr.curT, mr.prvT)), "", "같은 기간끼리 비교")}
        ${kpi(`${fr.maker} NI`, fmtN(fr.cur), "대", `${p.cmpLabel} ${fmtYoY(fr.yoy)}`)}
        ${kpi(`${fr.maker} M/S`, fmtPct(fr.share), "", `${fmtPp(fr.dpp)} · 분모: 전체 NI ${fmtNU(mr.curT, "대")}`)}
      </div>
      <div class="card span-12"><div class="card-head"><div><h2>연도별 NI 설치 (제조사 누적) ${demoTag}</h2>
        <div class="desc">${years[0]}~${lastY} · ${ys === "YTD" ? `각 연도 1~${S.month}월 동기간` : "연간"} · 선 = ${esc(DIMS.maker[fm])} M/S(오른쪽 축) · *는 자료가 ${lastY}년 ${lastM}월까지라 일부 월만 있는 해 · 막대를 누르면 그 연도·제조사를 선택${API_ON ? ` · ${API_RANGE}은 설치 API 수집분이라 전년 동기간(스냅샷)과 원천이 다름` : ""}</div></div>
        <div class="tools"><div class="seg">${[["Y", "연간"], ["YTD", `1~${S.month}월 동기간`]].map(([k, l]) => `<button data-niyear="${k}" class="${ys === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart tall" id="niYearly"></div></div>
      <div class="card span-12"><h2>${S.year}년 월별 NI 설치 (제조사 누적) ${demoTag}</h2>
        <div class="desc">막대는 제조사별 누적, 선은 전년 같은 달 전체 · 범례를 눌러 제조사를 끄고 켤 수 있고, 막대를 누르면 제조사를 선택합니다${API_ON ? ` · <b>${API_NOTE}</b>` : ""}</div>
        <div class="chart tall" id="niMonthly"></div></div>
      <div class="card span-7"><h2>제조사별 실적과 점유율 ${demoTag}</h2><div class="desc">${p.label} vs ${p.cmpLabel} · 행을 누르면 제조사 선택 · 열 제목을 누르면 정렬</div>
        <div id="niTable"></div></div>
      <div class="card span-5"><h2>제조사 M/S 추이 ${demoTag}</h2><div class="desc">${ys === "YTD" ? `각 연도 1~${S.month}월` : "연간"} · 분모 = 같은 조건 전체 NI · 선을 누르면 제조사 선택</div>
        <div class="chart tall" id="niShareTrend"></div></div>
      <div class="card span-6"><div class="card-head"><div><h2>사양별 NI ${demoTag}</h2><div class="desc">${p.label} · 옅은 막대 ${p.cmpLabel} · 누르면 필터</div></div>
        <div class="tools"><div class="seg" id="specSeg">${SPEC_TABS.map(([k, l]) => `<button data-spec="${k}" class="${local.niSpec === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart" id="niSpec"></div></div>
      <div class="card span-6"><h2>지역별 NI ${demoTag}</h2><div class="desc">${p.label} · 옅은 막대 ${p.cmpLabel} · 지도는 V0.6</div><div class="chart" id="niRegion"></div></div>
      <div class="card span-12"><div class="card-head"><div><h2>건물용도별 NI ${demoTag}</h2><div class="desc">${SEG_VIEW() ? `${p.label} · APT / APT外 / STO / 확인 필요 · 옅은 막대 ${p.cmpLabel} · 누르면 세그먼트 필터 · 상세 용도는 '상세 용도' 탭과 아래 선택 상세 표` : `${p.label} 상위 20개 용도 · 옅은 막대 ${p.cmpLabel} · 누르면 필터 · 전체 용도는 아래 선택 상세 표`}</div></div>
        <div class="tools">${segBtn()}</div></div><div class="chart" id="niBtype"></div>
        ${SEG_VIEW() ? `<div class="note" id="niSegCheck"></div><div class="note">${SEG_NOTE}</div>` : ""}</div>
      <div class="card span-12"><div class="card-head"><div><h2>선택 상세 (Drill-down) ${demoTag}</h2><div class="desc" id="niCrumb"></div></div>
        <div class="tools"><div class="seg">${DRILL_TABS.map(([k, l]) => `<button data-nidrill="${k}" class="${local.niDrill === k ? "on" : ""}">${l}</button>`).join("")}</div>
        <button class="btn" data-dl="niDrill">이 표 CSV</button></div></div>
        <div id="niDrill"></div></div>
      ${META.ni_validation ? `<div class="card span-12"><h2>NI 신규 설치 검증 · 설치 스냅샷 ↔ 설치검사 원본</h2>
        <div class="desc">필터와 무관한 전국·프로젝트 범위 전체 값 · 검사 원본 ${esc(META.ni_validation.period.join("~"))}</div><div id="niVal"></div>
        <div class="note" id="niValNote"></div></div>` : ""}`;

    document.getElementById("niTable").innerHTML = tableHtml("tNi", makerTableCols(p), mr.rows,
      { total: { maker: "전체 시장", cur: mr.curT, prev: mr.prvT, yoy: growth(mr.curT, mr.prvT), share: mr.curT === null ? null : mr.curT ? 1 : NaN, dpp: null } });
    makerCsv("ni_by_maker", "NI 제조사별 실적과 점유율", mr, p);

    // 연도별 (제조사 누적 + 선택 제조사 M/S)
    const yMk = yIdx.map((ix) => (ix.length ? agg(EV, { flt: evFlt(), ym: ix, kind: [KIND.NI], group: ["maker"] }) : null));
    const yTot = yMk.map((g) => (g ? [...g.values()].reduce((a, b) => a + b, 0) : null));
    const yShare = (mk) => yMk.map((g, j) => (g && yTot[j] ? (g.get(mk) || 0) / yTot[j] : null));
    const fmS = yShare(fm);
    chart("niYearly", {
      tooltip: { trigger: "axis", formatter: (arr) => {
        const j = arr[0].dataIndex; const t = yTot[j], pv = j > 0 ? yTot[j - 1] : null;
        const comparable = j > 0 && !yPartial[j] && !yPartial[j - 1];
        let s = `<b>${years[j]}년 ${ys === "YTD" ? `1~${S.month}월` : "연간"}${yPartial[j] ? ` (자료 ${yIdx[j].length}개월)` : ""}</b> · 전체 ${tipN(t)}`;
        s += ` · 전년 대비 ${!comparable ? "비교 불가(기간 다름)" : !pv ? "계산 불가" : ((t / pv - 1) * 100).toFixed(1) + "%"}<br>`;
        arr.filter((a) => a.seriesType === "bar" && a.value).forEach((a) => { s += `${a.marker}${a.seriesName} ${tipN(a.value)} · ${t ? ((a.value / t) * 100).toFixed(1) + "%" : "—"}<br>`; });
        return s; } },
      legend: { top: 0, type: "scroll" },
      grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: yLab, axisLabel },
      yAxis: [{ type: "value", axisLabel, splitLine }, { type: "value", axisLabel: { ...axisLabel, formatter: (v) => Math.round(v * 100) + "%" }, splitLine: { show: false }, min: 0 }],
      series: DIMS.maker.map((name, mk) => ({ name, type: "bar", stack: "ni", barMaxWidth: 46,
        itemStyle: { color: mkColor(name), opacity: S.maker === null || S.maker === mk ? 1 : 0.35 },
        data: yMk.map((g, j) => (g ? { value: g.get(mk) || 0, itemStyle: years[j] === S.year ? { borderColor: "#123C3A", borderWidth: 1.5 } : undefined } : null)) }))
        .concat([{ name: `${DIMS.maker[fm]} M/S`, type: "line", yAxisIndex: 1, symbolSize: 6, itemStyle: { color: "#18232D" }, lineStyle: { width: 2 },
          label: { show: true, position: "top", fontSize: 10.5, formatter: (x) => (x.value === null ? "" : (x.value * 100).toFixed(1) + "%") },
          data: fmS }]),
    }, (e) => { if (e.seriesType === "bar") setState({ year: years[e.dataIndex], maker: e.seriesIndex, month: years[e.dataIndex] === lastY ? Math.min(S.month, lastM) : S.month }); });

    // 제조사 M/S 추이
    const trendMk = DIMS.maker.map((_, i) => i).filter((i) => DIMS.maker[i] !== "미상");
    chart("niShareTrend", {
      tooltip: { trigger: "axis", order: "valueDesc", valueFormatter: (v) => (v === null || v === undefined ? "데이터 없음" : (v * 100).toFixed(1) + "%") },
      legend: { top: 0, type: "scroll" },
      grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: yLab, axisLabel },
      yAxis: { type: "value", axisLabel: { ...axisLabel, formatter: (v) => Math.round(v * 100) + "%" }, splitLine },
      series: trendMk.map((mk) => ({ name: DIMS.maker[mk], type: "line", symbolSize: 5, itemStyle: { color: mkColor(DIMS.maker[mk]) },
        lineStyle: { width: S.maker === mk || (S.maker === null && mk === fm) ? 3.2 : 1.5, opacity: S.maker === null || S.maker === mk ? 1 : 0.4 }, data: yShare(mk) })),
    }, (e) => setState({ maker: trendMk[e.seriesIndex] }));

    // 월별
    const months = Array.from({ length: 12 }, (_, i) => ymIndex[ymKey(S.year, i + 1)]);
    const avail = months.filter((v) => v !== undefined);
    const byMk = agg(EV, { flt: evFlt(), ym: avail, kind: [KIND.NI], group: ["ym", "maker"] });
    const prevMonths = Array.from({ length: 12 }, (_, i) => ymIndex[ymKey(S.year - 1, i + 1)]);
    const prevTot = agg(EV, { flt: evFlt(), ym: prevMonths.filter((v) => v !== undefined), kind: [KIND.NI], group: ["ym"] });
    const curTot = agg(EV, { flt: evFlt(), ym: avail, kind: [KIND.NI], group: ["ym"] });
    chart("niMonthly", {
      tooltip: { trigger: "axis", formatter: (arr) => {
        const m = arr[0].dataIndex; const tot = months[m] === undefined ? null : curTot.get(months[m]) || 0;
        const pv = prevMonths[m] === undefined ? null : prevTot.get(prevMonths[m]) || 0;
        let s = `<b>${S.year}년 ${m + 1}월</b> · 전체 ${tipN(tot)} (전년 동월 ${tot === null || pv === null ? "비교 불가" : pv === 0 ? "계산 불가" : ((tot / pv - 1) * 100).toFixed(1) + "%"})<br>`;
        if (API_ON && months[m] !== undefined && months[m] >= API_FROM) s += "※ 설치정보 API 수집분 · 전년 동월은 설치 스냅샷(원천 다름)<br>";
        arr.filter((a) => a.seriesType === "bar" && a.value !== null && a.value !== undefined && a.value !== "-").forEach((a) => {
          s += `${a.marker}${a.seriesName} ${tipN(a.value)} · ${tot ? ((a.value / tot) * 100).toFixed(1) + "%" : "—"}<br>`; });
        return s; } },
      legend: { top: 0, type: "scroll" },
      grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: Array.from({ length: 12 }, (_, i) => i + 1 + "월"), axisLabel },
      yAxis: { type: "value", axisLabel, splitLine },
      series: DIMS.maker.map((name, mk) => ({ name, type: "bar", stack: "ni", barMaxWidth: 34,
        itemStyle: { color: mkColor(name), opacity: S.maker === null || S.maker === mk ? 1 : 0.35 },
        data: months.map((ym) => (ym === undefined ? null : byMk.get(`${ym}|${mk}`) || 0)) }))
        .concat([{ name: `${S.year - 1}년 전체`, type: "line", symbolSize: 5, itemStyle: { color: "#18232D" }, lineStyle: { type: "dashed", width: 1.5 },
          data: prevMonths.map((ym) => (ym === undefined ? null : prevTot.get(ym) || 0)) }]),
    }, (e) => { if (e.seriesType === "bar") setState({ maker: e.seriesIndex, month: e.dataIndex + 1, mode: "M" }); });

    // 사양·건물용도·지역: 당기 vs 비교 기간
    const cmpBars = (id, dim, color, opts = {}) => {
      const cur = evBy([KIND.NI], p.cur, [dim]) || new Map();
      const prv = evBy([KIND.NI], p.cmp, [dim]);
      let rows = DIMS[dim].map((n, i) => ({ n, i, v: cur.get(i) || 0, pv: prv ? prv.get(i) || 0 : null }));
      if (opts.sort) rows = rows.sort((a, b) => b.v - a.v || (b.pv || 0) - (a.pv || 0));
      if (opts.top) rows = rows.filter((r, j) => j < opts.top || S[dim] === r.i);
      chart(id, {
        tooltip: { trigger: "axis", formatter: (arr) => { const r = rows[arr[0].dataIndex];
          return `<b>${esc(r.n)}</b><br>${p.label} ${tipN(r.v)}<br>${p.cmpLabel} ${tipN(r.pv)}<br>증감률 ${r.pv === null ? "비교 데이터 없음" : r.pv === 0 ? "계산 불가" : ((r.v / r.pv - 1) * 100).toFixed(1) + "%"}`; } },
        grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
        xAxis: { type: "category", data: rows.map((r) => r.n), axisLabel: { ...axisLabel, interval: 0, rotate: opts.rotate || 0 } },
        yAxis: { type: "value", axisLabel, splitLine },
        series: [{ name: p.cmpLabel, type: "bar", barMaxWidth: 14, itemStyle: { color: "#D5DCE2" }, data: rows.map((r) => r.pv) },
          { name: p.label, type: "bar", barMaxWidth: opts.barW || 14, data: rows.map((r) => ({ value: r.v, itemStyle: { color: opts.colorOf ? opts.colorOf(r.n) : S[dim] === r.i ? "#123C3A" : color,
            borderColor: opts.colorOf && S[dim] === r.i ? "#18232D" : undefined, borderWidth: opts.colorOf && S[dim] === r.i ? 2 : 0 } })),
            label: opts.labels ? { show: true, position: "top", fontSize: 11, formatter: (x) => x.value.toLocaleString("ko-KR") } : undefined }],
      }, (e) => setState({ [dim]: rows[e.dataIndex].i }));
      return cur;
    };
    cmpBars("niSpec", local.niSpec, "#007D75", { rotate: 20 });
    if (SEG_VIEW()) {
      const sc = cmpBars("niBtype", "bseg", "#007D75", { colorOf: (n) => SEG_COLORS[n], barW: 40, labels: true });
      document.getElementById("niSegCheck").innerHTML = `검산 (${p.label}): ${segCheck(sc, evSum([KIND.NI], p.cur))}`;
    } else cmpBars("niBtype", "btype", "#007D75", { sort: true, top: 20, rotate: 30 });
    cmpBars("niRegion", "region", "#4978AD", { sort: true, rotate: 45 });

    // 선택 상세: Level 1 전체 → 2 제조사 → 3 건물용도 → 4 상세 분해 (현재 필터 그대로)
    const all = evSum([KIND.NI], p.cur, {});
    const crumbs = [`Level 1 · 전체 NI ${fmtNU(agg(EV, { flt: {}, ym: p.cur, kind: [KIND.NI] }), "대")}`];
    const anyF = FILTER_DIMS.some(([k]) => k !== "age" && S[k] !== null);
    if (anyF) crumbs.push(`필터 적용 ${fmtNU(all, "대")}`);
    crumbs.push(S.maker === null ? `Level 2 · 제조사 <i>(막대·표를 눌러 선택)</i>` : `Level 2 · ${esc(DIMS.maker[S.maker])} ${fmtNU(evSum([KIND.NI], p.cur, { maker: S.maker }), "대")}`);
    crumbs.push(S.btype === null ? `Level 3 · 건물용도 <i>(선택 전)</i>` : `Level 3 · ${esc(DIMS.btype[S.btype])}`);
    crumbs.push(`Level 4 · ${DRILL_TABS.find((x) => x[0] === local.niDrill)[1]}별 분해`);
    document.getElementById("niCrumb").innerHTML = `${p.label} · ${crumbs.join(" → ")}`;
    const dd = local.niDrill;
    const dCur = evBy([KIND.NI], p.cur, [dd]) || new Map();
    const dPrv = evBy([KIND.NI], p.cmp, [dd]);
    const dFm = evBy([KIND.NI], p.cur, [dd], { maker: fm }) || new Map();
    const dFmP = evBy([KIND.NI], p.cmp, [dd], { maker: fm });
    const tot = [...dCur.values()].reduce((a, b) => a + b, 0);
    const dRows = DIMS[dd].map((n, i) => {
      const c = dCur.get(i) || 0, v = dPrv ? dPrv.get(i) || 0 : null, f = dFm.get(i) || 0, fp = dFmP ? dFmP.get(i) || 0 : null;
      const sh = share(f, c), shp = v === null ? null : share(fp, v);
      return { n, cur: c, prev: v, yoy: growth(c, v), mix: share(c, tot), fm: f, fmShare: sh, fmDpp: ppDiff(sh, shp), _focus: S[dd] === i, _click: { [dd]: S[dd] === i ? null : i } };
    }).filter((r) => r.cur || r.prev);
    const dCols = [
      { key: "n", label: DRILL_TABS.find((x) => x[0] === dd)[1], left: true },
      { key: "cur", label: "당기(대)", fmt: fmtN }, { key: "prev", label: `${p.cmpLabel}(대)`, fmt: fmtN }, { key: "yoy", label: "증감률", fmt: fmtYoY },
      { key: "mix", label: "구성비", fmt: (v) => fmtPct(v) },
      { key: "fm", label: `${DIMS.maker[fm]}(대)`, fmt: fmtN }, { key: "fmShare", label: `${DIMS.maker[fm]} M/S`, fmt: (v) => fmtPct(v) }, { key: "fmDpp", label: "M/S 증감", fmt: fmtPp },
    ];
    document.getElementById("niDrill").innerHTML = tableHtml("tNiDrill", dCols, dRows,
      { total: { n: "합계", cur: tot, prev: dPrv ? [...dPrv.values()].reduce((a, b) => a + b, 0) : null, yoy: null, mix: tot ? 1 : NaN,
        fm: [...dFm.values()].reduce((a, b) => a + b, 0), fmShare: null, fmDpp: null } });
    EXTRA_CSV.niDrill = { name: `ni_detail_${dd}`, title: `NI 선택 상세 · ${DRILL_TABS.find((x) => x[0] === dd)[1]}별 (선택 제조사: ${DIMS.maker[fm]})`, rows: dRows,
      cols: dCols.map((c) => ({ label: c.label.replace("당기", p.label), csv: (r) => (["yoy", "mix", "fmShare", "fmDpp"].includes(c.key) ? csvPct(r[c.key]) : csvNum(r[c.key])) }))
        .map((c, j) => (j === 0 ? { label: dCols[0].label, key: "n" } : c)) };

    // 검증표
    const NV = META.ni_validation;
    if (NV) {
      const sy = {}; NV.snapshot_by_year.forEach((r) => (sy[r.year] = sy[r.year] || {}, sy[r.year][r.origin] = r));
      const su = {}; NV.setup_by_year.forEach((r) => (su[r.year] = su[r.year] || {}, su[r.year][r.subtype] = r));
      const vRows = Object.keys(sy).sort().map((y) => {
        const n = sy[y].NI || {}, s = (su[y] || {})["신규설치"];
        return { y: +y === lastY ? `${y} (1~${lastM}월)` : y, ni: n.units, eq: n.pass_on_install_date, eqr: share(n.pass_on_install_date, n.units), none: n.no_setup_row,
          rm: (sy[y].RM || {}).units, sc: s ? s.codes : null, sni: s ? s.NI : null, srm: s ? s.RM : null, sex: s ? s.excluded : null, sun: s ? s.unlinked : null };
      });
      const A = NV.origin_agreement || {};
      const agNi = share(A["신규설치|NI"] || 0, (A["신규설치|NI"] || 0) + (A["신규설치|RM"] || 0));
      const agRm = share(A["교체설치|RM"] || 0, (A["교체설치|RM"] || 0) + (A["교체설치|NI"] || 0));
      const subNA = '<span class="na" title="설치수시구분 열이 없는 파일 기간">—</span>';
      document.getElementById("niVal").innerHTML = tableHtml("tNiVal", [
        { key: "y", label: "설치 연도", left: true }, { key: "ni", label: "스냅샷 NI(대)", fmt: fmtN },
        { key: "eq", label: "설치일자 = 설치검사 합격일", fmt: fmtN }, { key: "eqr", label: "일치율", fmt: (v) => fmtPct(v, 2) }, { key: "none", label: "설치검사 없음", fmt: fmtN },
        { key: "rm", label: "참고: 스냅샷 RM(대)", fmt: fmtN },
        { key: "sc", label: "검사 '신규설치' 합격 코드", fmt: (v) => (v === null ? subNA : fmtN(v)) }, { key: "sni", label: "→ NI", fmt: (v) => (v === null ? subNA : fmtN(v)) },
        { key: "srm", label: "→ RM", fmt: (v) => (v === null ? subNA : fmtN(v)) }, { key: "sex", label: "→ 제외 제품", fmt: (v) => (v === null ? subNA : fmtN(v)) },
        { key: "sun", label: "→ 스냅샷에 없음", fmt: (v) => (v === null ? subNA : fmtN(v)) }], vRows);
      document.getElementById("niValNote").innerHTML = `설치일자 = 설치검사(합격·보완후합격 등) 합격일인 NI 비율로 NI 월 귀속을 검증합니다. 설치수시구분은 ${esc(NV.subtype_from || "—")} 이후 파일에만 있어 그 전 연도는 "—"입니다.
        합격일이 설치일자와 같은 코드 기준 판정 일치: 신규설치 → NI ${fmtPct(agNi, 2)}, 교체설치 → RM ${fmtPct(agRm, 2)}.
        월별 NI·RM·M kit는 유형별로 각자 셉니다. 같은 승강기가 같은 달에 설치와 첫 적격 수시를 모두 가지면 NI(또는 RM)와 M kit에 각각 1대로 잡힙니다.
        "스냅샷에 없음"은 지금 설치 현황에 없는 코드(철거·삭제 또는 코드 변경)로, 스냅샷 기준 과거 NI가 덜 잡히는 정도의 상한입니다. 제외 제품 = 에스컬레이터·무빙워크.`;
    }
  }

  // ---------- 페이지: RM·MOD ----------
  function pageMod(el) {
    const p = period();
    const rm = evSum([KIND.RM], p.cur), rmP = evSum([KIND.RM], p.cmp);
    const mk = evSum([KIND.MOD_M], p.cur), mkP = evSum([KIND.MOD_M], p.cmp);
    const tk = evSum([KIND.MOD_T], p.cur), tkP = evSum([KIND.MOD_T], p.cmp);
    const potMap = potAgeMap();
    const potV = POT_BANDS.map((k) => potMap.get(k) || 0);
    const pot = potV.reduce((a, b) => a + b, 0);
    const over = potMap.get(OVER_BAND) || 0;
    const chartV = potV.concat([over]);
    const seg = local.modSeg;
    // 이력 범위 표: 기준일 운행중 NI, 만 경과연수 구간별 확인된 MOD / 이력 없음 확인 / 이력 미확인
    const cvMap = agg(BASE, { flt: potFlt(), group: [POT_AGE, "mod_hist"] });
    const cvRm = HAS_CYCLE && local.potOrigin !== "NI" ? agg(BASE, { flt: potFlt({ origin: ORIGIN_RM }), group: [POT_AGE] }) : new Map();
    const MH_M = Math.max(DIMS.mod_hist.indexOf("M kit 이력"), DIMS.mod_hist.indexOf("수시검사 이력 관측")), MH_T = DIMS.mod_hist.indexOf("T kit 이력");
    const cvRows = CHART_BANDS.map((k, i) => {
      const g = (h) => (h >= 0 ? cvMap.get(`${k}|${h}`) || 0 : 0);
      const conf = g(MH_M) + g(MH_T), abs = g(NO_MOD), un = g(UNVER);
      return { age: CHART_LABELS[i], target: conf + abs + un, rm: cvRm.get(k) || 0, conf, abs, un, pot: i < 3 ? (POT_UNVERIFIED && abs === 0 ? null : abs) : null, gray: i === 3 };
    });
    // 기준일 분류표 (mclass): 대상 / 그중 RM / M kit / 잠재 추정 / 확인 필요 / T kit 추정 / 25년+ 수시 관측
    const mcMap = MC ? agg(BASE, { flt: potFlt(), group: [POT_AGE, "mclass"] }) : null;
    const mcRows = MC ? CHART_BANDS.map((k, i) => {
      const g = (c) => mcMap.get(`${k}|${c}`) || 0;
      const r = { age: CHART_LABELS[i], gray: i === 3, m: g(MC.M), pot: g(MC.POT), chk: g(MC.CHK), k: g(MC.K), o24: g(MC.OBS24), rm: cvRm.get(k) || 0 };
      r.target = r.m + r.pot + r.chk + r.k + r.o24; r.rmPot = r.pot + (POT_V2 ? r.k + r.o24 : 0); r.modPot = r.pot; return r;
    }) : [];
    const mcTotal = { age: "합계" };
    ["target", "rm", "m", "pot", "chk", "k", "o24", "rmPot", "modPot"].forEach((f) => (mcTotal[f] = mcRows.reduce((a, r) => a + r[f], 0)));
    const cvTotal = { age: "합계", target: cvRows.reduce((a, r) => a + r.target, 0), rm: cvRows.reduce((a, r) => a + r.rm, 0), conf: cvRows.reduce((a, r) => a + r.conf, 0),
      abs: cvRows.reduce((a, r) => a + r.abs, 0), un: cvRows.reduce((a, r) => a + r.un, 0) };
    el.innerHTML = `
      <div class="kpis">
        ${kpi(`RM · ${MODE_LABEL[S.mode]}`, fmtN(rm), "대", `${p.cmpLabel} ${fmtYoY(growth(rm, rmP))} · 최초설치일≠설치일`)}
        ${kpi(`MOD M kit · ${MODE_LABEL[S.mode]}`, fmtN(mk), "대", `${p.cmpLabel} ${fmtYoY(growth(mk, mkP))}${MK_NOTE ? ` · 최초 관측월 (${(META.event_coverage && META.event_coverage.MOD_M || []).join("~")})` : ""}`)}
        ${POT_V2 ? kpi("RM 잠재 (기준일)", fmtN(pot + over), "대", `공통 15~24년 ${fmtNU(pot, "")} + 25년 이상 RM 전용 ${fmtNU(over, "")} · NI·RM 합산`)
          + kpi("MOD 잠재 (기준일)", fmtN(pot), "대", `15~24년 공통 · ${POT_LABELS.map((l, i) => `${l.replace("년차", "")} ${fmtNU(potV[i], "")}`).join(" · ")} · 25년 이상 적용 추정 M kit ${fmtNU(mcRows[3] ? mcRows[3].o24 : null, "")} / T kit ${fmtNU(mcRows[3] ? mcRows[3].k : null, "")}`)
          : K_MODE ? kpi("T kit 추정 (기준일)", fmtN(over), "대", `만 25년 이상 · 공개 이력 미관측 · 잠재 제외 · 25년+ 수시 관측 ${fmtNU(mcRows[3] ? mcRows[3].o24 : null, "대")} 별도`)
          : T_UNVERIFIED ? kpi(`MOD T kit · ${MODE_LABEL[S.mode]}`, CHECK(AV.MOD_T.basis), "", "정밀검사 누적 4차 통과 근거 확보 전") : kpi(`MOD T kit · ${MODE_LABEL[S.mode]}`, fmtN(tk), "대", `${p.cmpLabel} ${fmtYoY(growth(tk, tkP))}`)}
        ${POT_V2 ? "" : POT_UNVERIFIED ? kpi("잠재 RM·MOD (15~24년차)", CHECK(AV.potential.basis), "", `이력 없음 확인 ${fmtNU(cvRows.slice(0, 3).reduce((a, r) => a + r.abs, 0), "대")} · 이력 미확인 ${fmtNU(cvRows.slice(0, 3).reduce((a, r) => a + r.un, 0), "대")} (합계에 넣지 않음)`) : kpi(K_MODE ? "잠재 RM·MOD 추정 (15~24년차)" : "잠재 RM·MOD (15~24년차)", fmtN(pot), "대", POT_LABELS.map((l, i) => `${l.replace("년차", "")} ${fmtNU(potV[i], "")}`).join(" · ") + (K_MODE ? ` · 추정 · 확인 필요 ${fmtNU(mcTotal.chk, "대")} 별도` : ` · 25년+ 4차 미통과 ${fmtNU(over, "대")}는 제외`))}
      </div>
      ${IS_DEMO ? "" : (() => { const ys = local.niYear; return `<div class="card span-12"><div class="card-head"><div><h2>연도별 RM · M kit 실적 ${demoTag}</h2>
        <div class="desc">${ys === "YTD" ? `각 연도 1~${S.month}월 동기간` : "연간"} · 막대 위 숫자 = 전년 대비 증감률 · M kit = NI·RM 현 설치주기 첫 적격 수시검사월(${esc(MKIT_FROM)} 이후, 사유 구분 없음, 승강기당 1회) · *는 일부 월만 있는 해 · ${MY_FIRST}년은 ${esc(MKIT_FROM.slice(5).replace("-", "/"))}부터의 부분 연도이고 그 전 수시가 있던 승강기도 첫 관측으로 잡혀 과대될 수 있음 · 막대를 누르면 그 연도 선택</div></div>
        <div class="tools"><div class="seg">${[["Y", "연간"], ["YTD", `1~${S.month}월 동기간`]].map(([k, l]) => `<button data-niyear="${k}" class="${ys === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart" id="modYearly"></div></div>`; })()}
      <div class="card ${POT_V2 ? "span-12" : "span-7"}"><h2>월별 RM·MOD 실적 ${demoTag}</h2><div class="desc">${S.year}년 · 왼쪽 막대 RM, 오른쪽 막대 ${K_MODE ? `M kit${MK_NOTE} (T kit 추정은 기준일 물량)` : T_UNVERIFIED ? `M kit${MK_NOTE} · T kit 확인 필요` : "MOD(M kit + T kit 누적)"}${API_ON ? ` · RM ${API_NOTE}` : ""}${IAPI_ON ? ` · ${IAPI_NOTE}` : ""}</div>
        <div class="chart" id="modMonthly"></div>
        ${IS_DEMO ? "" : `<div class="note" id="modRmNote">${(() => { const ix = Array.from({ length: 12 }, (_, i) => ymIndex[ymKey(S.year, i + 1)]).filter((v) => v !== undefined); const notes = [...new Set(ix.map(rmBasis).filter(Boolean))];
          return `RM 근거 (${S.year}년): ${notes.map(esc).join(" / ") || "—"}<br>M kit 월별 실적 기간 ${(META.event_coverage && META.event_coverage.MOD_M || []).join("~")} · M kit = NI·RM 현 설치주기 첫 적격 수시검사월(${esc(MKIT_FROM)} 이후, NI 설치 당일·RM 교체 다음 날부터, 용도변경·민원요청·부분교체 등 사유 구분 없음, 승강기당 1회, 실제 8대 안전부품 교체 여부는 확인 필요) · 기간 밖은 '—'. T kit·잠재 추정은 기준일 물량이라 월별 실적에 넣지 않습니다.`; })()}</div>`}</div>
      ${POT_V2 ? `<div class="card span-12 pot-criteria-card"><h2>RM·MOD 잠재시장 기준</h2><div class="desc">기준일 운행중 NI·RM · NI는 최초설치일, RM은 최근 교체 설치일 기준 만 경과연수 · 경계 만 15 / 18 / 21 / 25년 · ${esc(MKIT_FROM)} 이후 적격 수시가 관측되면 M kit(잠재에서 뺌)</div>${potCriteria(false)}</div>` : ""}
      ${POT_V2 ? [["NI", "NI 기반 잠재시장", "최초설치일 기준 만 경과연수"], ["RM", "RM 기반 잠재시장", "최근 교체 설치일 기준 만 경과연수"]].map(([o, t, d]) => `<div class="card span-6"><div class="card-head"><div><h2>${t} ${demoTag} ${ASOF_BADGE}</h2></div><div class="tools">${segBtn()}</div></div>
        <div class="desc">기준일 운행중 ${o} · ${d} · 주홍 15~17 / 18~20 / 21~24년 = RM·MOD 공통 잠재(${esc(MKIT_FROM)} 이후 적격 수시 미관측) · 회색 25년 이상 = RM 전용 잠재(M kit·T kit 적용 추정) · 막대를 누르면 ${SEG_VIEW() ? "세그먼트" : "건물용도"} 필터</div>
        <div class="chart tall" id="modPot${o}"></div><div class="note" id="modPot${o}Check"></div></div>`).join("") : `<div class="card span-5"><div class="card-head"><div><h2>경과연수별 잠재 RM·MOD ${demoTag} ${ASOF_BADGE}</h2></div>
        ${HAS_CYCLE ? `<div class="tools"><div class="seg">${[["ALL", "NI+RM"], ["NI", "NI"], ["RM", "RM"]].map(([k, l]) => `<button data-potorigin="${k}" class="${local.potOrigin === k ? "on" : ""}">${l}</button>`).join("")}</div></div>` : ""}</div>
        <div class="desc">${K_MODE ? `기준일 운행중 · ${POT_SCOPE} · 만 경과연수 · 2018년 이후 공개 검사 이력에서 현 설치주기 수시검사 미관측분(추정) · 회색 = ${K_LABEL}(잠재 제외) · 막대를 누르면 경과연수 필터` : `기준일 운행중 · ${POT_SCOPE} · 만 경과연수 · MOD 이력(M kit·T kit) 승강기는 집계하지 않음 · 회색(25년 이상 4차 정밀검사 미통과)은 잠재 합계에서 제외 · 막대를 누르면 경과연수 필터`}</div>
        ${POT_UNVERIFIED ? `<div class="chart" id="modAge" style="display:none"></div><div id="modCov"></div>
          <div class="note">대상 = 기준일 운행중·유효 ID · ${POT_SCOPE}. RM의 MOD 이력은 교체 후 수시검사. 검사 이력 ${esc((META.coverage && META.coverage.inspection || []).join("~"))}만 반영. 이력 미확인은 잠재 합계와 회색 막대에 넣지 않습니다.</div>` : `<div class="chart" id="modAge"></div>`}</div>`}
      <div class="card ${POT_V2 ? "span-12" : "span-7"}"><div class="card-head"><div><h2>제조사별 ${seg === "RM" ? "RM" : MOD_NAME} 실적과 점유율 ${demoTag}</h2>
        <div class="desc">${p.label} · ${seg === "RM" ? "RM 전체" : K_MODE ? `M kit${MK_NOTE} 기준 (T kit은 기준일 추정 물량이라 기간 실적에 없음)` : T_UNVERIFIED ? `M kit${MK_NOTE} 기준 (통합 MOD 점유율은 T kit 확인 전까지 확인 필요)` : "MOD = M kit + T kit"} 기준 · 제조사는 설치 제조사</div></div>
        <div class="tools"><div class="seg">${["RM", "MOD"].map((k) => `<button data-modseg="${k}" class="${seg === k ? "on" : ""}">${k === "MOD" ? MOD_NAME : k}</button>`).join("")}</div></div></div>
        <div id="modTable"></div></div>
      ${POT_V2 ? "" : `<div class="card span-5"><div class="card-head"><div><h2>건물용도별 잠재 RM·MOD ${demoTag} ${ASOF_BADGE}</h2></div><div class="tools">${segBtn()}</div></div><div class="desc">기준일 운행중 · ${POT_SCOPE}${K_MODE ? " · 잠재 추정 15~24년차 3단계 + T kit 추정(회색, 잠재 제외)" : "(MOD 이력 제외) · 15~24년차 3단계 + 25년 이상(회색, 잠재 제외)"}${SEG_VIEW() ? " · APT / APT外 / STO / 확인 필요" : ""}</div>
        ${POT_UNVERIFIED ? `<div class="chart tall" id="modBtype" style="display:none"></div><div class="empty"><div class="big">확인 필요</div>이력 없음이 확인된 15~24년차 승강기가 ${fmtNU(cvRows.slice(0, 3).reduce((a, r) => a + r.abs, 0), "대")}입니다.<br>과거 수시검사 이력을 붙이기 전에는 건물용도별 잠재 물량을 그리지 않습니다.</div>` : `<div class="chart tall" id="modBtype"></div>${SEG_VIEW() ? `<div class="note" id="modSegPotCheck"></div>` : ""}`}</div>`}
      ${HAS_SEG ? `<div class="card span-12"><h2>건물용도 세그먼트별 RM 실적 ${demoTag}</h2><div class="desc">${p.label} · 옅은 막대 ${p.cmpLabel} · APT / APT外 / STO / 확인 필요 · 누르면 세그먼트 필터${API_ON ? ` · RM ${API_NOTE}` : ""}</div>
        <div class="chart" id="modSegRm"></div><div class="note" id="modSegRmCheck"></div><div class="note">${SEG_NOTE}</div></div>` : ""}
      ${MC && !POT_UNVERIFIED ? `<div class="card span-12"><div class="card-head"><div><h2>기준일 분류표 · ${POT_V2 ? "적용 추정 · RM 잠재 · MOD 잠재" : "M kit / 잠재 추정 / 확인 필요 / T kit 추정"} ${ASOF_BADGE}</h2>
        <div class="desc">기준일 운행중 · ${POT_SCOPE} · 같은 승강기는 한 분류에만 집계 · 필터를 따릅니다</div></div>
        ${POT_V2 && HAS_CYCLE ? `<div class="tools"><div class="seg">${[["ALL", "NI+RM"], ["NI", "NI"], ["RM", "RM"]].map(([k, l]) => `<button data-potorigin="${k}" class="${local.potOrigin === k ? "on" : ""}">${l}</button>`).join("")}</div></div>` : ""}</div><div id="modCls"></div>
        <div class="note">${POT_V2 ? `적격 수시 = 검사종류 수시 · 검사일 ${esc(MKIT_FROM)} 이후 기준일까지(그 전 수시는 원본 보존, 판정 미사용) · NI는 최초설치일 당일부터, RM은 교체 설치일 다음 날부터 · RM 교체 전 검사는 이월하지 않음. 만 15~24년 관측 = M kit(잠재 제외), 미관측 = RM·MOD 공통 잠재. 만 25년 이상 관측 = M kit, 미관측 = T kit 추정, 둘 다 RM 전용 잠재(MOD 잠재 제외). RM 잠재 = 공통 + 25년 이상(공통 물량 1회). 실제 8대 안전부품 교체 여부와 법령·부칙 개별 적용 범위는 확인 필요. 공개 이력 미관측은 설치주기 전체 부재 입증이 아닙니다.` : `관측창 = max(설치일자, 2018-01-01) ~ 기준일, 검사종류 = 수시. RM은 설치일 당일 수시(교체 검사)를 빼고 그 뒤 다른 날의 수시만 MOD로 봄. RM 교체 전 검사는 이월하지 않음. 확인 필요 = 2017년에 만 15년이 된 미관측분(공개 파일 이전 공백). 공개 이력 미관측은 설치주기 전체 부재 입증이 아닙니다(입증 0대).`}</div></div>` : ""}`;

    const months = Array.from({ length: 12 }, (_, i) => ymIndex[ymKey(S.year, i + 1)]);
    const avail = months.filter((v) => v !== undefined);
    const byKind = agg(EV, { flt: evFlt(), ym: avail, kind: [KIND.RM, KIND.MOD_M, KIND.MOD_T], group: ["ym", "kind"] });
    const ser = [["RM", KIND.RM, "#4978AD", "rm"], [`MOD M kit${MK_NOTE}`, KIND.MOD_M, "#123C3A", "mod"]].concat(T_UNVERIFIED ? [] : [["MOD T kit", KIND.MOD_T, "#4FA7A0", "mod"]]);
    if (!IS_DEMO) {
      const years = [...new Set(MONTHS.map((m) => +m.slice(0, 4)))];
      const upTo = local.niYear === "YTD" ? S.month : 12;
      const ser = [["RM", KIND.RM, "#4978AD"], [`M kit${MK_NOTE}`, KIND.MOD_M, "#123C3A"]].map(([name, kd, color]) => {
        const ix = years.map((y) => Array.from({ length: upTo }, (_, i) => ymIndex[ymKey(y, i + 1)]).filter((v) => v !== undefined && covered(kd, v)));
        const part = ix.map((a) => a.length < upTo);
        const v = ix.map((a) => (a.length ? evSum([kd], a) : null));
        const yoy = v.map((x, j) => (j === 0 || x === null || v[j - 1] === null || part[j] || part[j - 1] ? null : v[j - 1] === 0 ? NaN : x / v[j - 1] - 1));
        return { name, color, v, yoy, part, ix };
      });
      const lab = years.map((y, j) => `${y}${ser.some((r) => r.part[j] && r.ix[j].length) ? "*" : ""}`);
      chart("modYearly", {
        tooltip: { trigger: "axis", formatter: (arr) => { const j = arr[0].dataIndex;
          return `<b>${years[j]}년 ${local.niYear === "YTD" ? `1~${S.month}월` : "연간"}</b><br>` + ser.map((r) => `${r.name} ${tipN(r.v[j])}${r.part[j] && r.ix[j].length ? ` (자료 ${r.ix[j].length}개월)` : ""} · 전년 대비 ${r.v[j] === null ? "—" : r.yoy[j] === null ? "비교 불가(기간 다름·첫해)" : fmtPctTxt(r.yoy[j])}`).join("<br>"); } },
        legend: { top: 0 }, grid: { left: 8, right: 16, top: 40, bottom: 8, containLabel: true },
        xAxis: { type: "category", data: lab, axisLabel }, yAxis: { type: "value", axisLabel, splitLine },
        series: ser.map((r) => ({ name: r.name, type: "bar", barMaxWidth: 26, itemStyle: { color: r.color },
          data: r.v.map((x, j) => (x === null ? null : { value: x, itemStyle: years[j] === S.year ? { borderColor: "#18232D", borderWidth: 1.5 } : undefined })),
          label: { show: true, position: "top", fontSize: 10, color: "#5B6770", formatter: (x) => { const y = r.yoy[x.dataIndex]; return y === null || Number.isNaN(y) ? "" : `${y > 0 ? "+" : ""}${(y * 100).toFixed(0)}%`; } } })),
      }, (e) => setState({ year: years[e.dataIndex] }));
    }
    chart("modMonthly", {
      tooltip: { trigger: "axis", formatter: (arr) => {
        const m = arr[0].dataIndex; let t = `<b>${S.year}년 ${m + 1}월</b><br>`;
        arr.forEach((a) => { t += `${a.marker}${a.seriesName} ${a.value === null || a.value === undefined ? "— (제공 기간 밖)" : tipN(a.value)}<br>`; });
        const rb = rmBasis(months[m]);
        if (rb) t += `<span style="color:#84909C;white-space:normal;display:inline-block;max-width:320px">RM 근거: ${esc(rb)}</span>`;
        return t; } }, legend: { top: 0 },
      xAxis: { type: "category", data: Array.from({ length: 12 }, (_, i) => i + 1 + "월"), axisLabel },
      yAxis: { type: "value", axisLabel, splitLine },
      series: ser.map(([n, k, c, st]) => ({ name: n, type: "bar", stack: st, barMaxWidth: 18, itemStyle: { color: c },
        data: months.map((ym) => (ym === undefined || !covered(k, ym) ? null : byKind.get(`${ym}|${k}`) || 0)) })),
    });
    if (POT_UNVERIFIED) {
      const cell = (v) => (v === null ? CHECK() : fmtN(v));
      document.getElementById("modCov").innerHTML = tableHtml("tCov", [
        { key: "age", label: "만 경과연수", left: true, fmt: (v, r) => `<span class="swatch" style="background:${r.gray ? "#C3CAD1" : CHART_COLORS[CHART_LABELS.indexOf(v)] || "transparent"}"></span>${esc(v)}` },
        { key: "target", label: "대상", fmt: fmtN }].concat(HAS_CYCLE ? [{ key: "rm", label: "그중 RM", fmt: fmtN }] : []).concat([{ key: "conf", label: HAS_CYCLE ? "수시검사 관측" : "확인된 MOD", fmt: fmtN },
        { key: "abs", label: "이력 없음 확인", fmt: fmtN }, { key: "un", label: "이력 미확인", fmt: fmtN },
      ]), cvRows, { total: cvTotal });
    } else {
    if (MC && document.getElementById("modCls")) document.getElementById("modCls").innerHTML = tableHtml("tCls", [
      { key: "age", label: "만 경과연수", left: true, fmt: (v, r) => `<span class="swatch" style="background:${r.gray ? "#C3CAD1" : CHART_COLORS[CHART_LABELS.indexOf(v)] || "transparent"}"></span>${esc(v)}` },
      { key: "target", label: "대상", fmt: fmtN }, { key: "rm", label: "그중 RM", fmt: fmtN }, { key: "m", label: "M kit", fmt: fmtN },
      { key: "pot", label: POT_V2 ? "공통 잠재(미관측)" : "잠재 추정", fmt: fmtN }, { key: "chk", label: "확인 필요", fmt: fmtN }, { key: "k", label: "T kit 추정", fmt: fmtN },
      { key: "o24", label: POT_V2 ? "25년+ M kit" : "25년+ 수시 관측", fmt: fmtN }].concat(POT_V2 ? [{ key: "rmPot", label: "RM 잠재", fmt: fmtN }, { key: "modPot", label: "MOD 잠재", fmt: fmtN }] : []), mcRows, { total: mcTotal });
    if (document.getElementById("modAge")) chart("modAge", {
      tooltip: { trigger: "axis", formatter: (a) => {
        const i = a[0].dataIndex, v = chartV[i];
        const head = i === 3 ? (K_MODE ? `${K_LABEL} ${tipN(v)} · 잠재 제외` : `4차 정밀검사 미통과 ${tipN(v)} · 법정 조치 기한(25년) 경과, 잠재 제외`)
          : `잠재 ${tipN(v)} · 잠재 대상의 ${pot ? ((v / pot) * 100).toFixed(1) + "%" : "계산 불가"}`;
        return `<b>${CHART_LABELS[i]}</b><br>${head}`; } },
      xAxis: { type: "category", data: CHART_LABELS, axisLabel: { ...axisLabel, interval: 0, fontSize: 12 } },
      yAxis: { type: "value", axisLabel, splitLine },
      series: [{ name: "MOD 이력 없음", type: "bar", stack: "age", barCategoryGap: "25%", itemStyle: { color: "#FF8A4C" }, data: chartV.map((v, i) => ({ value: v,
        itemStyle: { color: CHART_COLORS[i], borderColor: S.age === CHART_BANDS[i] ? "#123C3A" : undefined, borderWidth: S.age === CHART_BANDS[i] ? 2 : 0 } })),
        label: { show: true, position: "top", fontSize: 11, formatter: (x) => x.value.toLocaleString("ko-KR") } }],
    }, (e) => setState({ age: CHART_BANDS[e.dataIndex] }));
    }
    const kinds = seg === "RM" ? [KIND.RM] : MOD_KINDS;
    const mr = makerRows(kinds, p);
    document.getElementById("modTable").innerHTML = tableHtml("tMod", makerTableCols(p), mr.rows,
      { total: { maker: `전체 ${seg === "RM" ? "RM" : MOD_NAME}`, cur: mr.curT, prev: mr.prvT, yoy: growth(mr.curT, mr.prvT), share: mr.curT === null ? null : mr.curT ? 1 : NaN, dpp: null } });
    makerCsv(seg === "RM" ? "rm_by_maker" : "mod_by_maker", `${seg === "RM" ? "RM" : K_MODE ? "M kit(최초 관측월)" : T_UNVERIFIED ? "M kit(관측, T kit 확인 필요)" : "MOD(M kit+T kit)"} 제조사별 실적과 점유율`, mr, p);
    if (HAS_SEG) {
      const sr = segCmpChart("modSegRm", [KIND.RM], p, "RM");
      document.getElementById("modSegRmCheck").innerHTML = `검산 (${p.label}): ${segCheck(sr, rm)}`;
    }
    if (POT_UNVERIFIED) return;
    if (POT_V2) {
      const segV2 = SEG_VIEW(), dim = segV2 ? "bseg" : "btype";
      [["NI", ORIGIN_NI], ["RM", ORIGIN_RM]].forEach(([o, oi]) => {
        const m2 = potAgeMap({ origin: oi }, [dim, POT_AGE]);
        let rows = DIMS[dim].map((n, i) => ({ n, i, v: CHART_BANDS.map((k) => m2.get(`${i}|${k}`) || 0) }));
        rows = segV2 ? SEG_ORDER.map((i) => rows[i]).reverse() : rows.filter((r) => r.v.some((x) => x)).sort((a, b) => a.v.reduce((x, y) => x + y, 0) - b.v.reduce((x, y) => x + y, 0)).slice(-12);
        const tot = potAgeMap({ origin: oi });
        const common = POT_BANDS.reduce((a, k) => a + (tot.get(k) || 0), 0), only = tot.get(OVER_BAND) || 0;
        const sumC = rows.reduce((a, r) => a + r.v.slice(0, 3).reduce((x, y) => x + y, 0), 0), sumO = rows.reduce((a, r) => a + r.v[3], 0);
        const okC = !segV2 || sumC === common, okO = !segV2 || sumO === only;
        document.getElementById(`modPot${o}Check`).innerHTML = `공통 잠재 ${fmtNU(common, "대")} (${POT_LABELS.map((l, j) => `${l.replace("년차", "")} ${fmtN(tot.get(POT_BANDS[j]) || 0)}`).join(" · ")}) · RM 전용(25년 이상) ${fmtNU(only, "대")} · RM 잠재 ${fmtNU(common + only, "대")} · MOD 잠재 ${fmtNU(common, "대")}`
          + (segV2 ? `<br><span class="${okC && okO ? "" : "calc-na"}">검산: 세그먼트 합 공통 ${fmtN(sumC)} · RM 전용 ${fmtN(sumO)}${okC && okO ? " 일치" : " 불일치"}</span>` : " · 상세 용도는 상위 12개만 표시");
        chart(`modPot${o}`, {
          tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (arr) => { const r = rows[arr[0].dataIndex]; const c = r.v.slice(0, 3).reduce((x, y) => x + y, 0);
            return `<b>${esc(r.n)}</b> · ${o} 기반<br>공통 잠재 ${tipN(c)} · RM 전용 ${tipN(r.v[3])} · RM 잠재 ${tipN(c + r.v[3])}<br>` + arr.map((a) => `${a.marker}${a.seriesName} ${tipN(a.value)}`).join("<br>"); } },
          legend: { top: 0, itemGap: 8, textStyle: { fontSize: 11 } },
          grid: { left: 8, right: 20, top: 40, bottom: 8, containLabel: true },
          xAxis: { type: "value", axisLabel, splitLine }, yAxis: { type: "category", data: rows.map((r) => r.n), axisLabel: { color: "#18232D" } },
          series: CHART_LABELS.map((l, j) => ({ name: j === 3 ? "25년 이상 · RM 전용 잠재" : `${l.replace("년차", "년")} · 공통`, type: "bar", stack: "pot", barMaxWidth: 22, itemStyle: { color: CHART_COLORS[j] },
            data: rows.map((r) => r.v[j]) })),
        }, (e) => setState({ [dim]: rows[e.dataIndex].i }));
      });
      return;
    }
    const segV = SEG_VIEW();
    const bdim = segV ? "bseg" : "btype";
    const bt = potAgeMap(null, [bdim, POT_AGE]);
    let btv = DIMS[bdim].map((n, i) => ({ n, i, v: CHART_BANDS.map((k) => bt.get(`${i}|${k}`) || 0) }));
    if (segV) btv = SEG_ORDER.map((i) => btv[i]).reverse(); // 가로 막대: 위에서부터 APT / APT外 / STO / 확인 필요
    else btv = btv.sort((a, b) => a.v.slice(0, 3).reduce((x, y) => x + y, 0) - b.v.slice(0, 3).reduce((x, y) => x + y, 0));
    if (segV) {
      const potSeg = new Map(btv.map((r) => [r.i, r.v.slice(0, 3).reduce((x, y) => x + y, 0)]));
      const overSeg = new Map(btv.map((r) => [r.i, r.v[3]]));
      document.getElementById("modSegPotCheck").innerHTML = `검산 · 잠재 15~24년차: ${segCheck(potSeg, pot)}<br>${K_MODE ? "T kit 추정" : "25년 이상"}(잠재 제외): ${segCheck(overSeg, over)}<br>${SEG_NOTE}`;
    }
    chart("modBtype", {
      tooltip: { trigger: "axis", formatter: (arr) => { const r = btv[arr[0].dataIndex]; const t = r.v.slice(0, 3).reduce((x, y) => x + y, 0);
        return `<b>${r.n}</b> · 잠재 합계 ${tipN(t)} (25년 이상 제외)<br>` + arr.map((a) => `${a.marker}${a.seriesName} ${tipN(a.value)}`).join("<br>"); } },
      legend: { top: 0, itemGap: 8, textStyle: { fontSize: 11 } },
      grid: { left: 8, right: 20, top: 56, bottom: 8, containLabel: true },
      xAxis: { type: "value", axisLabel, splitLine }, yAxis: { type: "category", data: btv.map((r) => r.n), axisLabel: { color: "#18232D" } },
      series: CHART_LABELS.map((l, j) => ({ name: j === 3 ? (K_MODE ? "T kit 추정 (잠재 제외)" : "25년 이상 4차 미통과 (잠재 제외)") : l, type: "bar", stack: "pot", barMaxWidth: 18, itemStyle: { color: CHART_COLORS[j] },
        data: btv.map((r) => r.v[j]) })),
    }, (e) => setState({ [bdim]: btv[e.dataIndex].i }));
  }

  // ---------- 페이지: Service ----------
  // V0.5 (2026-12-14): 기준일 유지관리 대수 = 기준일 운행중 승강기를 고유번호로 한 번씩, 표준 업체명 Top N + 기타 + 미상.
  // 점유율 분모 = 같은 기준일·필터의 전체 운행 대수(기타·미상 포함). 제조사 선택은 강조만 하고 분모를 바꾸지 않음.
  const SVC = META.service || null;
  function pageService(el) {
    const run = agg(BASE, { flt: baseFlt() });
    const byMaint = agg(BASE, { flt: baseFlt(), group: ["maint"] });
    const byMaker = agg(BASE, { flt: baseFlt(), group: ["maker"] });
    const own = agg(BASE, { flt: baseFlt(), group: ["maker", "maint"] });
    const segMt = HAS_SEG ? agg(BASE, { flt: baseFlt(), group: ["bseg", "maint"] }) : null;
    const iUnk = DIMS.maint.indexOf("미상"), iOth = DIMS.maint.indexOf("기타");
    const unknown = byMaint.get(iUnk) || 0;
    const fm = focusMaker();
    const rows = DIMS.maint.map((name, i) => {
      const mkIdx = DIMS.maker.indexOf(name);
      const units = byMaint.get(i) || 0;
      // "기타"·"미상"은 여러 업체를 묶은 표시용 그룹이라 자사 관리 비교에서 제외
      const comparable = mkIdx >= 0 && name !== "미상" && name !== "기타";
      const baseUnits = comparable ? byMaker.get(mkIdx) || 0 : null;
      const ownUnits = comparable ? own.get(`${mkIdx}|${i}`) || 0 : null;
      const r = { name, i, units, share: share(units, run), base: baseUnits, own: ownUnits, ownRate: baseUnits === null ? null : share(ownUnits, baseUnits),
        _focus: DIMS.maker[fm] === name && S.maker !== null, _click: comparable ? { maker: mkIdx } : null };
      if (HAS_SEG) SEG_ORDER.forEach((b) => (r["seg" + b] = segMt.get(`${b}|${i}`) || 0));
      return r;
    });
    const known = rows.filter((r) => r.name !== "미상" && r.name !== "기타" && r.name !== "독립 유지보수사").sort((a, b) => b.units - a.units);
    const top = known[0];
    const topSum = known.reduce((a, r) => a + r.units, 0);
    const sumAll = rows.reduce((a, r) => a + r.units, 0);
    const otherInfo = SVC && SVC.other ? `기타 = Top ${SVC.top.length} 밖 표준 업체 ${fmtN(SVC.other.companies)}곳(전체 기준)` : "기타 = Top N 밖 업체 묶음";
    const hint = SVC && SVC.non_company_hints && SVC.non_company_hints.units
      ? ` · 기타에는 업체명이 아닌 표기 ${Object.entries(SVC.non_company_hints.values).map(([k, v]) => `${esc(k)} ${fmtN(v)}`).join("·")}대(전체 기준)가 포함됨, 별도 분류 여부 확인 필요` : "";
    const unav = SVC && SVC.unavailable ? SVC.unavailable : [];
    el.innerHTML = `
      <div class="kpis">
        ${kpi("기준일 유지관리 대수", fmtN(run), "대", `기준일 ${META.data_as_of || "—"} 운행중 · 고유번호 1회 · 기타·미상 포함`)}
        ${kpi(`${top ? top.name : "—"} 관리 점유율`, fmtPct(top ? top.share : null), "", `관리 ${fmtNU(top ? top.units : null, "대")} · 개별 업체 1위 (기타 묶음 제외)`)}
        ${kpi(`Top ${known.length} 합계 점유율`, fmtPct(share(topSum, run)), "", `기타 ${fmtNU(byMaint.get(iOth) || 0, "대")} · ${fmtPct(share(byMaint.get(iOth) || 0, run))}`)}
        ${kpi("관리업체 미상", fmtN(unknown), "대", `비중 ${fmtPct(share(unknown, run))} · 점유율 분모에는 포함`)}
        ${kpi("업체 변경 · 계약 · 매출", '<span class="calc-na">확인 필요</span>', "", "단일 스냅샷 · 공개 원천에 변경 이력·계약·금액 없음", false)}
      </div>
      <div class="card span-6"><h2>업체별 유지관리 대수 ${demoTag} ${ASOF_BADGE}</h2><div class="desc">기준일 운행중 · 분모 = 같은 필터의 전체 운행 대수(기타·미상 포함)</div>
        <div class="chart" id="svBar"></div><div class="note" id="svCheck"></div></div>
      <div class="card span-6"><h2>제조사 설치 기반 대비 자사 관리 ${demoTag} ${ASOF_BADGE}</h2><div class="desc">같은 제조사 설치 대수 중 같은 법인명 업체가 관리하는 비율 · 계열 법인(예: 오티스서비스엑스퍼트)은 합치지 않음</div>
        <div class="chart" id="svOwn"></div></div>
      ${HAS_SEG ? `<div class="card span-12"><h2>건물용도 세그먼트별 업체 점유율 ${demoTag} ${ASOF_BADGE}</h2><div class="desc">세그먼트 안 비중(100%) · 누르면 세그먼트 필터 · APT / APT外 / STO / 확인 필요</div>
        <div class="chart" id="svSeg"></div><div class="note" id="svSegCheck"></div></div>` : ""}
      <div class="card span-12"><h2>지역별 업체 점유율 ${demoTag} ${ASOF_BADGE}</h2><div class="desc">지역(시도) 안 비중 · 칸을 누르면 지역 필터</div>
        <div class="chart" id="svRegion" style="height:520px"></div></div>
      <div class="card span-12"><h2>업체별 관리 현황 ${demoTag} ${ASOF_BADGE}</h2><div class="desc">행을 누르면 같은 이름의 제조사 선택(강조만, 분모 불변) · 기타·미상은 제조사 설치 기반이 없어 비교하지 않음</div>
        <div id="svTable"></div>
        <div class="note">${otherInfo}${hint}. 미상 = 원본 관리업체 공란. 지사·영업소 표기는 같은 법인명일 때만 표준명으로 합침(config/maintainer_mapping.csv).</div>
        ${unav.length ? `<div class="note">${unav.map((u) => `${esc(u.item)}: <span class="calc-na">${esc(u.status)}</span> (${esc(u.why)})`).join("<br>")}</div>` : ""}</div>`;
    document.getElementById("svCheck").innerHTML = `<span class="${sumAll === run ? "" : "calc-na"}">검산: 전체 ${fmtNU(run, "대")} = Top ${known.length} ${fmtN(topSum)} + 기타 ${fmtN(byMaint.get(iOth) || 0)} + 미상 ${fmtN(unknown)}${sumAll === run ? "" : ` (합계 ${fmtN(sumAll)} 불일치)`}</span>`;
    const sorted = rows.slice().sort((a, b) => a.units - b.units);
    chart("svBar", {
      tooltip: { trigger: "item", formatter: (x) => `${esc(x.name)}<br>${tipN(x.value)} · ${fmtPctTxt(sorted[x.dataIndex].share)}` },
      grid: { left: 8, right: 50, top: 8, bottom: 8, containLabel: true },
      xAxis: { type: "value", axisLabel, splitLine }, yAxis: { type: "category", data: sorted.map((r) => r.name), axisLabel: { color: "#18232D" } },
      series: [{ type: "bar", barMaxWidth: 16, data: sorted.map((r) => ({ value: r.units, itemStyle: { color: mkColor(r.name), opacity: S.maker === null || DIMS.maker[fm] === r.name ? 1 : 0.35 } })),
        label: { show: true, position: "right", fontSize: 11, formatter: (x) => fmtPctTxt(sorted[x.dataIndex].share) } }],
    }, (e) => { const r = sorted[e.dataIndex]; if (r._click) setState(r._click); });
    const ownRows = rows.filter((r) => r.base !== null);
    chart("svOwn", {
      tooltip: { trigger: "axis", formatter: (arr) => { const r = ownRows[arr[0].dataIndex]; return `<b>${esc(r.name)}</b><br>설치 기반 ${tipN(r.base)}<br>자사 관리 ${tipN(r.own)} · ${r.base ? ((r.own / r.base) * 100).toFixed(1) + "%" : "계산 불가"}`; } },
      legend: { top: 0, data: ["설치 기반", "자사 관리"] },
      xAxis: { type: "category", data: ownRows.map((r) => r.name), axisLabel: { ...axisLabel, interval: 0, rotate: 20 } },
      yAxis: { type: "value", axisLabel, splitLine },
      series: [{ name: "설치 기반", type: "bar", barMaxWidth: 22, itemStyle: { color: "#C9D3DB" }, data: ownRows.map((r) => r.base) },
        { name: "자사 관리", type: "bar", barMaxWidth: 22, itemStyle: { color: "#007D75" }, data: ownRows.map((r) => r.own) }],
    });
    if (HAS_SEG) {
      const segTot = agg(BASE, { flt: baseFlt(), group: ["bseg"] });
      const segRows = SEG_ORDER.filter((b) => (segTot.get(b) || 0) > 0);
      chart("svSeg", {
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (arr) => { const b = segRows[arr[0].dataIndex]; const t = segTot.get(b) || 0;
          return `<b>${esc(DIMS.bseg[b])}</b> · ${tipN(t)}<br>` + arr.filter((a) => a.data && a.data.n).map((a) => `${a.marker}${esc(a.seriesName)} ${tipN(a.data.n)} · ${a.value.toFixed(1)}%`).join("<br>"); } },
        legend: { type: "scroll", bottom: 0, textStyle: { fontSize: 11 } },
        grid: { left: 8, right: 16, top: 8, bottom: 36, containLabel: true },
        xAxis: { type: "value", max: 100, axisLabel: { ...axisLabel, formatter: "{value}%" }, splitLine },
        yAxis: { type: "category", data: segRows.map((b) => DIMS.bseg[b]), inverse: true, axisLabel: { color: "#18232D", fontSize: 12 } },
        series: DIMS.maint.map((m, i) => ({ name: m, type: "bar", stack: "s", barMaxWidth: 26, itemStyle: { color: mkColor(m) },
          data: segRows.map((b) => { const t = segTot.get(b) || 0; const n = segMt.get(`${b}|${i}`) || 0; return { value: t ? (n / t) * 100 : 0, n }; }) })),
      }, (e) => setState({ bseg: segRows[e.dataIndex] }));
      document.getElementById("svSegCheck").innerHTML = `검산: ${segCheck(segTot, run)}`;
    }
    const rgMt = agg(BASE, { flt: baseFlt(), group: ["region", "maint"] });
    const rgTot = agg(BASE, { flt: baseFlt(), group: ["region"] });
    const rgRows = DIMS.region.map((_, r) => r).filter((r) => (rgTot.get(r) || 0) > 0);
    const heat = [];
    rgRows.forEach((r, y) => DIMS.maint.forEach((_, m) => { const t = rgTot.get(r) || 0; const v = rgMt.get(`${r}|${m}`) || 0; heat.push([m, y, t ? +((v / t) * 100).toFixed(1) : "-"]); }));
    chart("svRegion", {
      tooltip: { formatter: (x) => { const r = rgRows[x.value[1]]; return `${esc(DIMS.region[r])} · ${esc(DIMS.maint[x.value[0]])}<br>${x.value[2] === "-" ? "계산 불가" : x.value[2] + "% · " + tipN(rgMt.get(`${r}|${x.value[0]}`) || 0) + " / " + tipN(rgTot.get(r) || 0)}`; } },
      grid: { left: 8, right: 16, top: 8, bottom: 50, containLabel: true },
      xAxis: { type: "category", data: DIMS.maint, axisLabel: { ...axisLabel, interval: 0, rotate: 20, fontSize: 11 }, splitArea: { show: true } },
      yAxis: { type: "category", data: rgRows.map((r) => DIMS.region[r]), inverse: true, axisLabel: { color: "#18232D", interval: 0 } },
      visualMap: { min: 0, max: 40, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140,
        inRange: { color: ["#F4F6F8", "#9FD3CE", "#007D75", "#123C3A"] }, textStyle: { color: "#84909C", fontSize: 11 }, formatter: (v) => Math.round(v) + "%" },
      series: [{ type: "heatmap", data: heat, label: { show: true, fontSize: 11, formatter: (x) => (x.value[2] === "-" ? "—" : x.value[2]) } }],
    }, (e) => setState({ region: rgRows[e.value[1]] }));
    const segCols = HAS_SEG ? SEG_ORDER.map((b) => ({ key: "seg" + b, label: `${DIMS.bseg[b]} 대수`, fmt: fmtN })) : [];
    const cols = [
      { key: "name", label: "관리업체", fmt: (v) => `<span class="swatch" style="background:${mkColor(v)}"></span>${esc(v)}` },
      { key: "units", label: "관리 대수", fmt: fmtN }, { key: "share", label: "점유율", fmt: (v) => fmtPct(v) },
      ...segCols,
      { key: "base", label: "제조사 설치 기반", fmt: (v) => (v === null ? '<span class="na" title="해당 없음">해당 없음</span>' : fmtN(v)) },
      { key: "own", label: "자사 관리 대수", fmt: (v) => (v === null ? '<span class="na">해당 없음</span>' : fmtN(v)) },
      { key: "ownRate", label: "자사 관리율", fmt: (v) => (v === null ? '<span class="na">해당 없음</span>' : fmtPct(v)) },
    ];
    const total = { name: "전체", units: run, share: run ? 1 : NaN, base: null, own: null, ownRate: null };
    if (HAS_SEG) SEG_ORDER.forEach((b) => (total["seg" + b] = rows.reduce((a, r) => a + r["seg" + b], 0)));
    document.getElementById("svTable").innerHTML = tableHtml("tSv", cols, rows, { total });
    CSV = { name: "service_snapshot", title: `Service 기준일 유지관리 대수 (기준일 ${META.data_as_of || "—"})`, rows,
      cols: [{ label: "관리업체", key: "name" }, { label: "관리 대수", csv: (r) => r.units }, { label: "점유율(%)", csv: (r) => csvPct(r.share) },
        ...segCols.map((c) => ({ label: c.label, csv: (r) => r[c.key] })),
        { label: "제조사 설치 기반", csv: (r) => csvNum(r.base) }, { label: "자사 관리 대수", csv: (r) => csvNum(r.own) }, { label: "자사 관리율(%)", csv: (r) => csvPct(r.ownRate) }] };
  }

  // ---------- 페이지: Segment (V0.6 · APT / APT外 / STO와 STO 조건 분석) ----------
  // 지표: 운행 대수(기준일 스냅샷) · NI · RM · M kit(월별 이벤트, 기간 필터) · RM·MOD 공통 잠재(기준일, 15~24년)
  const SEG_METRICS = [["run", "운행 대수"], ["NI", "NI"], ["RM", "RM"], ["MOD_M", "M kit"], ["POT", "공통 잠재 15~24년"]];
  const METRIC_BASIS = {
    run: () => `기준일 ${META.data_as_of || ""} 운행중 · 기간 필터 미적용`,
    NI: (p) => `${p.label} · 설치월`, RM: (p) => `${p.label} · 교체 설치월`,
    MOD_M: (p) => `${p.label} · 첫 적격 수시검사월 · 제조사 = 설치 제조사`,
    POT: () => `기준일 ${META.data_as_of || ""} · ${POT_SCOPE} · 적격 수시 미관측 15~24년 · 기간 필터 미적용`,
  };
  // metric 값을 group 열별 Map으로 (group = [] 이면 숫자). 기간 자료가 없으면 null
  function metricAgg(metric, group, extra, months) {
    if (metric === "run") return agg(BASE, { flt: baseFlt(extra), group });
    if (metric === "POT") {
      if (!MC) return null;
      const g = agg(BASE, { flt: potFlt(Object.assign({ mclass: MC.POT }, extra || {})), group: group.concat([POT_AGE]) });
      if (!group.length) return POT_BANDS.reduce((a, k) => a + (g.get(k) || 0), 0);
      const out = new Map();
      g.forEach((v, key) => { const ps = String(key).split("|"); if (!POT_BANDS.includes(+ps[ps.length - 1])) return;
        const k = ps.length === 2 ? +ps[0] : ps.slice(0, -1).join("|"); out.set(k, (out.get(k) || 0) + v); });
      return out;
    }
    return group.length ? evBy([KIND[metric]], months, group, extra) : evSum([KIND[metric]], months, extra);
  }
  const STO_IDX = HAS_SEG ? DIMS.bseg.indexOf("STO") : -1;
  // STO 확정 규칙 칸: 호기수 1대·2대 × 속도 60 이하·60 초과~105 이하
  const BU_STO = HAS_BU ? [0, 1] : [];
  const SP_STO = [DIMS.speed.indexOf("60 이하"), DIMS.speed.indexOf("60 초과~105 이하")];
  // 사용자 조건(가정) 선택지: 구간 경계와 같은 값만 고를 수 있다
  const SIM_UNITS = [["1", "1대", 1], ["2", "2대 (STO 규칙)", 2], ["4", "4대", 4], ["9", "9대", 9], ["all", "제한 없음", 99]];
  const SIM_SPEEDS = [["60", "60 m/min", 1], ["105", "105 m/min (STO 규칙)", 2], ["150", "150 m/min", 3], ["240", "240 m/min", 4], ["all", "제한 없음", 5]];
  const SIM_FLOORS = [["6", "6층", 1], ["15", "15층", 2], ["25", "25층", 3], ["all", "제한 없음", 6]];
  function pageSegment(el) {
    if (!HAS_SEG) { pageSoon(el, "segment"); return; }
    const p = period();
    const all = { bseg: null };
    const focusSeg = S.bseg !== null ? S.bseg : STO_IDX;
    const fsName = DIMS.bseg[focusSeg];
    const cur = {}, prv = {}, tot = {}, totP = {};
    SEG_METRICS.forEach(([m]) => {
      cur[m] = metricAgg(m, ["bseg"], all, p.cur); tot[m] = metricAgg(m, [], all, p.cur);
      if (["NI", "RM", "MOD_M"].includes(m)) { prv[m] = metricAgg(m, ["bseg"], all, p.cmp); totP[m] = metricAgg(m, [], all, p.cmp); }
    });
    const g = (m, b, src) => (src[m] === null || src[m] === undefined ? null : src[m].get(b) || 0);
    const fm = focusMaker();
    const fmNi = metricAgg("NI", [], { bseg: focusSeg, maker: fm }, p.cur), fmNiP = metricAgg("NI", [], { bseg: focusSeg, maker: fm }, p.cmp);
    const fsNi = g("NI", focusSeg, cur), fsNiP = g("NI", focusSeg, prv);
    const fmSh = share(fmNi, fsNi), fmShP = share(fmNiP, fsNiP);
    const fsTag = S.bseg === null ? "STO" : `${fsName} (선택)`;
    const sm = local.segMetric || "NI";
    el.innerHTML = `
      <div class="kpis">
        ${kpi(`${fsTag} 운행 대수`, fmtN(g("run", focusSeg, cur)), "대", `운행 전체의 ${fmtPct(share(g("run", focusSeg, cur), tot.run))} · 기준일`)}
        ${kpi(`${fsTag} NI · ${MODE_LABEL[S.mode]}`, fmtN(fsNi), "대", `NI 전체의 ${fmtPct(share(fsNi, tot.NI))} · ${p.cmpLabel} ${fmtYoY(growth(fsNi, fsNiP))}`)}
        ${kpi(`${fsTag} RM · ${MODE_LABEL[S.mode]}`, fmtN(g("RM", focusSeg, cur)), "대", `RM 전체의 ${fmtPct(share(g("RM", focusSeg, cur), tot.RM))} · ${p.cmpLabel} ${fmtYoY(growth(g("RM", focusSeg, cur), g("RM", focusSeg, prv)))}`)}
        ${kpi(`${fsTag} M kit · ${MODE_LABEL[S.mode]}`, fmtN(g("MOD_M", focusSeg, cur)), "대", `M kit 전체의 ${fmtPct(share(g("MOD_M", focusSeg, cur), tot.MOD_M))} · ${p.cmpLabel} ${fmtYoY(growth(g("MOD_M", focusSeg, cur), g("MOD_M", focusSeg, prv)))}`)}
        ${kpi(`${fsTag} 공통 잠재 (15~24년)`, fmtN(g("POT", focusSeg, cur)), "대", `잠재 전체의 ${fmtPct(share(g("POT", focusSeg, cur), tot.POT))} · 기준일`)}
        ${kpi(`${DIMS.maker[fm]} ${fsTag} NI M/S`, fmtPct(fmSh), "", `분모 = ${fsName} NI 전체 · ${p.cmpLabel} 대비 ${fmtPp(ppDiff(fmSh, fmShP))}`)}
      </div>
      <div class="card span-12"><h2>세그먼트별 시장 규모 ${demoTag}</h2>
        <div class="desc">${p.label} vs ${p.cmpLabel} · 운행·잠재는 기준일 값 · 비중 분모 = 같은 필터의 지표 전체 · 세그먼트 필터는 이 표에 적용하지 않고 선택 행만 강조 · 행을 누르면 세그먼트 선택</div>
        <div id="sgTable"></div><div class="note" id="sgCheck"></div><div class="note">${SEG_NOTE}</div></div>
      ${HAS_BU ? `<div class="card span-6"><div class="card-head"><div><h2>STO 조건표 · 건물당 호기수 × 정격속도 ${demoTag}</h2>
        <div class="desc">${METRIC_BASIS[local.stoMetric || "run"](p)} · 굵은 테두리 = STO 확정 규칙 칸(호기수 2대 이하 그리고 105 m/min 이하) · 칸을 누르면 그 조건으로 필터</div></div>
        <div class="tools"><div class="seg">${SEG_METRICS.map(([k, l]) => `<button data-local="stoMetric|${k}" class="${(local.stoMetric || "run") === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart tall" id="sgMatrix"></div><div class="note" id="sgMatrixCheck"></div>
        <div class="note">호기수 = 같은 건물 주소(괄호 제외)의 제품 범위 내·폐지 아닌 스냅샷 대수. 과거 이벤트에도 기준일 스냅샷의 건물당 호기수를 적용합니다. API 월은 스냅샷에 없는 신규 ID를 더해 판정합니다. 같은 도로명 주소의 여러 동은 한 건물로 묶일 수 있습니다. · 속도 = 원천 m/s × 60 (단위 m/s 가정, 확인 필요) · 속도 미상·주소 없음은 STO 판정 불가(확인 필요 또는 용도 기준 APT/APT外)</div></div>
      <div class="card span-6"><h2>사용자 조건 비교 (가정) ${demoTag}</h2>
        <div class="card-head"><div><div class="desc">세그먼트 선택을 제외한 같은 필터에서 선택한 상한을 만족하는 대수와 STO 대수를 비교합니다. 경계값을 포함합니다. 사용자 조건 대수에서 주소 또는 속도 미상을 제외하고, 층수 상한을 선택하면 층수 미상도 제외합니다. 비중 분모는 같은 필터의 지표 전체입니다. STO 분류는 고정됩니다.</div></div>
        <div class="tools"><button class="btn" data-dl="sgSim">CSV</button></div></div>
        <div class="sim-form">
          <label>건물당 호기수 ≤ <select data-sim="u">${SIM_UNITS.map(([k, l]) => `<option value="${k}" ${(local.simU || "2") === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          <label>정격속도 ≤ <select data-sim="s">${SIM_SPEEDS.map(([k, l]) => `<option value="${k}" ${(local.simS || "105") === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          <label>운행층수 ≤ <select data-sim="f">${SIM_FLOORS.map(([k, l]) => `<option value="${k}" ${(local.simF || "all") === k ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        </div><div id="sgSim"></div></div>` : ""}
      <div class="card span-7"><div class="card-head"><div><h2>세그먼트별 제조사 점유율 ${demoTag}</h2>
        <div class="desc">${METRIC_BASIS[sm](p)} · 각 행의 합계 = 100% (기타·미상 포함, 분모 = 그 세그먼트 전체) · 오른쪽 수치 = 세그먼트 합계 · 누르면 세그먼트·제조사 선택</div></div>
        <div class="tools"><div class="seg">${SEG_METRICS.map(([k, l]) => `<button data-local="segMetric|${k}" class="${sm === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart" id="sgMaker"></div><div class="tools" style="justify-content:flex-end"><button class="btn" data-dl="sgMaker">세그먼트 × 제조사 CSV</button></div><div class="note" id="sgMakerCheck"></div></div>
      <div class="card span-5"><div class="card-head"><div><h2>연도별 세그먼트 추이 ${demoTag}</h2>
        <div class="desc">막대 = 세그먼트 누적 대수, 선 = ${fsName} 비중 · *는 자료가 일부 월만 있는 연도(같은 해 안 비교만 의미) · 세그먼트 필터 미적용</div></div>
        <div class="tools"><div class="seg">${SEG_METRICS.filter(([k]) => ["NI", "RM", "MOD_M"].includes(k)).map(([k, l]) => `<button data-local="segTrend|${k}" class="${(local.segTrend || "NI") === k ? "on" : ""}">${l}</button>`).join("")}</div></div></div>
        <div class="chart" id="sgTrend"></div><div class="note">과거 이벤트에도 기준일 스냅샷의 건물당 호기수를 적용합니다. API 월은 스냅샷에 없는 신규 ID를 더해 판정합니다. 같은 도로명 주소의 여러 동은 한 건물로 묶일 수 있습니다.</div></div>
      <div class="card span-12"><h2>지역별 ${fsName} 비중 · 운행 대수 ${demoTag}</h2><div class="desc">기준일 운행중 · 막대 = 시도별 ${fsName} 대수, 선 = 그 시도 운행 대수 중 ${fsName} 비중 · 세그먼트 필터 미적용 · 막대를 누르면 지역 선택</div>
        <div class="chart" id="sgRegion"></div></div>`;

    // 1) 세그먼트 요약표
    const rows = SEG_ORDER.map((b) => {
      const r = { seg: DIMS.bseg[b], idx: b, _focus: S.bseg === b, _click: { bseg: b } };
      SEG_METRICS.forEach(([m]) => { r[m] = g(m, b, cur); r[m + "Sh"] = share(r[m], tot[m]); });
      ["NI", "RM", "MOD_M"].forEach((m) => (r[m + "Yoy"] = growth(r[m], g(m, b, prv))));
      r.potRate = share(r.POT, r.run);
      return r;
    });
    const total = { seg: "합계" };
    SEG_METRICS.forEach(([m]) => { total[m] = tot[m]; total[m + "Sh"] = tot[m] === null ? null : tot[m] ? 1 : NaN; });
    ["NI", "RM", "MOD_M"].forEach((m) => (total[m + "Yoy"] = growth(tot[m], totP[m])));
    total.potRate = share(tot.POT, tot.run);
    const cols = [
      { key: "seg", label: "세그먼트", left: true, fmt: (v) => `<span class="swatch" style="background:${SEG_COLORS[v] || "#18232D"}"></span>${esc(v)}` },
      { key: "run", label: "운행(대)", fmt: fmtN }, { key: "runSh", label: "운행 비중", fmt: (v) => fmtPct(v) },
      { key: "NI", label: "NI(대)", fmt: fmtN }, { key: "NISh", label: "NI 비중", fmt: (v) => fmtPct(v) }, { key: "NIYoy", label: "NI 증감률", fmt: fmtYoY },
      { key: "RM", label: "RM(대)", fmt: fmtN }, { key: "RMSh", label: "RM 비중", fmt: (v) => fmtPct(v) }, { key: "RMYoy", label: "RM 증감률", fmt: fmtYoY },
      { key: "MOD_M", label: "M kit(대)", fmt: fmtN }, { key: "MOD_MSh", label: "M kit 비중", fmt: (v) => fmtPct(v) }, { key: "MOD_MYoy", label: "M kit 증감률", fmt: fmtYoY },
      { key: "POT", label: "공통 잠재(대)", fmt: fmtN }, { key: "potRate", label: "잠재 / 운행", fmt: (v) => fmtPct(v) },
    ];
    document.getElementById("sgTable").innerHTML = tableHtml("tSeg", cols, rows, { total });
    document.getElementById("sgCheck").innerHTML = "검산 · " + SEG_METRICS.map(([m, l]) => `${l}: ${cur[m] === null ? "기간 자료 없음 —" : segCheck(cur[m], tot[m])}`).join("<br>");
    CSV = { name: "segment_summary", title: "세그먼트별 시장 규모 (APT / APT外 / STO / 확인 필요)", rows: rows.concat([total]),
      cols: [{ label: "세그먼트", key: "seg" }].concat(cols.slice(1).map((c) => ({ label: c.label.replace("(대)", "(대)"),
        csv: (r) => (/Sh$|Yoy$|Rate$/.test(c.key) ? csvPct(r[c.key]) : csvNum(r[c.key])) }))) };

    // 2) STO 조건표 (호기수 × 속도)
    if (HAS_BU) {
      const mm = local.stoMetric || "run";
      const mx = metricAgg(mm, ["bunits", "speed"], {}, p.cur);
      const mTot = metricAgg(mm, [], {}, p.cur);
      const data = []; let sum = 0;
      DIMS.bunits.forEach((_, u) => DIMS.speed.forEach((_, s) => {
        const v = mx ? mx.get(`${u}|${s}`) || 0 : null; if (v) sum += v;
        const sto = BU_STO.includes(u) && SP_STO.includes(s);
        data.push({ value: [s, u, v === null ? "-" : v], itemStyle: sto ? { borderColor: "#D08C3C", borderWidth: 3 } : undefined });
      }));
      const maxV = Math.max(1, ...data.map((d) => (d.value[2] === "-" ? 0 : d.value[2])));
      document.getElementById("sgMatrixCheck").innerHTML = mx === null ? "선택 기간에 이 지표 자료가 없습니다 —" :
        `검산 · 칸 합계 ${fmtN(sum)} ${sum === mTot ? "=" : "≠"} 같은 필터 전체 ${fmtN(mTot)}${sum === mTot ? "" : ' <span class="calc-na">불일치</span>'} · STO 규칙 칸 합계 ${fmtN(BU_STO.reduce((a, u) => a + SP_STO.reduce((x, s) => x + ((mx.get(`${u}|${s}`)) || 0), 0), 0))}대${SEG_OVR ? ` · STO에는 속도 미상 개별 지정 ${fmtN(SEG_OVR)}대(운행 기준)가 따로 포함됨(규칙 칸 밖)` : ""}`;
      chart("sgMatrix", {
        tooltip: { formatter: (x) => `건물당 호기수 ${esc(DIMS.bunits[x.value[1]])} · 정격속도 ${esc(DIMS.speed[x.value[0]])}<br>${x.value[2] === "-" ? "데이터 없음" : tipN(x.value[2]) + " · 전체의 " + (mTot ? ((x.value[2] / mTot) * 100).toFixed(1) + "%" : "—")}` },
        grid: { left: 8, right: 16, top: 8, bottom: 50, containLabel: true },
        xAxis: { type: "category", data: DIMS.speed.map((x) => x.replace(" 초과~", "~").replace(" 이하", "↓").replace(" 초과", "↑")), name: "정격속도(m/min)", nameLocation: "middle", nameGap: 30, axisLabel: { ...axisLabel, interval: 0 }, splitArea: { show: true } },
        yAxis: { type: "category", data: DIMS.bunits, inverse: true, axisLabel: { color: "#18232D" } },
        visualMap: { show: false, min: 0, max: maxV, inRange: { color: ["#F4F6F8", "#9FD3CE", "#007D75", "#123C3A"] } },
        series: [{ type: "heatmap", data, label: { show: true, fontSize: 10.5, formatter: (x) => (x.value[2] === "-" ? "—" : x.value[2].toLocaleString("ko-KR")) } }],
      }, (e) => setState({ bunits: e.value[1], speed: e.value[0] }));

      // 3) 사용자 조건 비교
      const su = SIM_UNITS.find((x) => x[0] === (local.simU || "2"))[2];
      const ss = SIM_SPEEDS.find((x) => x[0] === (local.simS || "105"))[2];
      const sf = SIM_FLOORS.find((x) => x[0] === (local.simF || "all"))[2];
      const BU_MAX = [1, 2, 4, 9, 99];
      const okU = (u) => u < DIMS.bunits.length - 1 && BU_MAX[u] <= su;
      const okS = (s) => s < 5 && s < ss;
      const okF = (f) => sf === 6 || (f < 5 && f < sf);
      const simRows = SEG_METRICS.map(([m, l]) => {
        const gm = metricAgg(m, ["bunits", "speed", "floors"], all, p.cur);
        let v = null;
        if (gm) { v = 0; gm.forEach((n, key) => { const [u, s, f] = key.split("|").map(Number); if (okU(u) && okS(s) && okF(f)) v += n; }); }
        const sto = metricAgg(m, [], { bseg: STO_IDX }, p.cur);
        const t = metricAgg(m, [], all, p.cur);
        return { m: l, sim: v, simSh: share(v, t), sto, stoSh: share(sto, t), diff: v === null || sto === null ? null : v - sto, tot: t };
      });
      document.getElementById("sgSim").innerHTML = tableHtml("tSim", [
        { key: "m", label: "지표", left: true }, { key: "sim", label: "사용자 조건(대)", fmt: fmtN }, { key: "simSh", label: "비중", fmt: (v) => fmtPct(v) },
        { key: "sto", label: "STO 규칙(대)", fmt: fmtN }, { key: "stoSh", label: "비중", fmt: (v) => fmtPct(v) },
        { key: "diff", label: "차이(대)", fmt: (v) => (v === null ? NA : (v > 0 ? "+" : "") + v.toLocaleString("ko-KR")) },
      ], simRows) + `<div class="note">비중 분모 = 같은 필터의 지표 전체 · 사용자 조건 = 호기수 ≤ ${SIM_UNITS.find((x) => x[2] === su)[1].replace(" (STO 규칙)", "")}, 속도 ≤ ${SIM_SPEEDS.find((x) => x[2] === ss)[1].replace(" (STO 규칙)", "")}, 층수 ≤ ${SIM_FLOORS.find((x) => x[2] === sf)[1]} · 운행·잠재는 기준일, NI·RM·M kit는 ${esc(p.label)}${SEG_OVR ? ` · STO 세그먼트에는 정격속도 미상이라 규칙 칸 밖인 개별 지정 ${fmtN(SEG_OVR)}대가 포함되어, 같은 조건이어도 차이가 생길 수 있음` : ""}</div>`;
      EXTRA_CSV.sgSim = { name: "sto_condition_compare", title: "사용자 조건(가정) vs STO 규칙", rows: simRows,
        cols: [{ label: "지표", key: "m" }, { label: "사용자 조건(대)", csv: (r) => csvNum(r.sim) }, { label: "사용자 조건 비중(%)", csv: (r) => csvPct(r.simSh) },
          { label: "STO 규칙(대)", csv: (r) => csvNum(r.sto) }, { label: "STO 비중(%)", csv: (r) => csvPct(r.stoSh) }, { label: "전체(대)", csv: (r) => csvNum(r.tot) }] };
    }

    // 4) 세그먼트별 제조사 점유율 (100% 막대)
    const mk = metricAgg(sm, ["bseg", "maker"], all, p.cur);
    const segRows = SEG_ORDER.slice();
    if (!mk) { document.getElementById("sgMaker").innerHTML = `<div class="empty">선택한 기간에 이 지표 자료가 없습니다</div>`; }
    else {
      const sTot = new Map(segRows.map((b) => [b, DIMS.maker.reduce((a, _, m) => a + (mk.get(`${b}|${m}`) || 0), 0)]));
      document.getElementById("sgMakerCheck").innerHTML = `검산 · ${segCheck(sTot, metricAgg(sm, [], all, p.cur))} · 각 세그먼트 = Top ${DIMS.maker.length - 2} + 기타 + 미상`;
      chart("sgMaker", {
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (arr) => { const b = segRows[arr[0].dataIndex]; const t = sTot.get(b) || 0;
          return `<b>${esc(DIMS.bseg[b])}</b> · ${tipN(t)}<br>` + arr.filter((a) => a.data && a.data.n).map((a) => `${a.marker}${esc(a.seriesName)} ${tipN(a.data.n)} · ${a.value.toFixed(1)}%`).join("<br>"); } },
        legend: { top: 0, type: "scroll" },
        grid: { left: 8, right: 80, top: 36, bottom: 8, containLabel: true },
        xAxis: { type: "value", max: 100, axisLabel: { ...axisLabel, formatter: "{value}%" }, splitLine },
        yAxis: { type: "category", data: segRows.map((b) => DIMS.bseg[b]), inverse: true, axisLabel: { color: "#18232D", fontSize: 12 } },
        series: DIMS.maker.map((name, m) => ({ name, type: "bar", stack: "s", barMaxWidth: 28,
          itemStyle: { color: mkColor(name), opacity: S.maker === null || S.maker === m ? 1 : 0.35 },
          data: segRows.map((b) => { const n = mk.get(`${b}|${m}`) || 0; const t = sTot.get(b) || 0; return { value: t ? (n / t) * 100 : 0, n }; }),
          label: m === DIMS.maker.length - 1 ? { show: true, position: "right", color: "#18232D", fontSize: 11, formatter: (x) => (sTot.get(segRows[x.dataIndex]) || 0).toLocaleString("ko-KR") + "대" } : undefined })),
      }, (e) => setState({ bseg: segRows[e.dataIndex], maker: e.seriesIndex }));
      EXTRA_CSV.sgMaker = { name: `segment_maker_${sm}`, title: `세그먼트별 제조사 점유율 · ${SEG_METRICS.find((x) => x[0] === sm)[1]}`,
        rows: segRows.flatMap((b) => DIMS.maker.map((name, m) => ({ seg: DIMS.bseg[b], maker: name, n: mk.get(`${b}|${m}`) || 0, sh: share(mk.get(`${b}|${m}`) || 0, sTot.get(b) || 0) }))),
        cols: [{ label: "세그먼트", key: "seg" }, { label: "제조사", key: "maker" }, { label: "대수", csv: (r) => r.n }, { label: "세그먼트 내 점유율(%)", csv: (r) => csvPct(r.sh) }] };
    }

    // 5) 연도별 추이
    const tk = local.segTrend || "NI";
    const years = [...new Set(MONTHS.map((m) => m.slice(0, 4)))];
    const yr = years.map((y) => {
      const idx = MONTHS.map((m, i) => (m.startsWith(y) && covered(KIND[tk], i) ? i : -1)).filter((i) => i >= 0);
      return { y, idx, partial: idx.length > 0 && idx.length < 12, m: idx.length ? agg(EV, { flt: Object.assign(evFlt(), all), ym: idx, kind: [KIND[tk]], group: ["bseg"] }) : null };
    }).filter((r) => r.idx.length);
    chart("sgTrend", {
      tooltip: { trigger: "axis", formatter: (arr) => { const r = yr[arr[0].dataIndex]; const t = SEG_ORDER.reduce((a, b) => a + (r.m.get(b) || 0), 0);
        return `<b>${r.y}${r.partial ? ` (${MONTHS[r.idx[0]].slice(5)}~${MONTHS[r.idx[r.idx.length - 1]].slice(5)}월)` : ""}</b> · 합계 ${tipN(t)}<br>` + SEG_ORDER.map((b) => `${esc(DIMS.bseg[b])} ${tipN(r.m.get(b) || 0)} · ${t ? (((r.m.get(b) || 0) / t) * 100).toFixed(1) + "%" : "—"}`).join("<br>"); } },
      legend: { top: 0 },
      grid: { left: 8, right: 8, top: 36, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: yr.map((r) => r.y.slice(2) + (r.partial ? "*" : "")), axisLabel },
      yAxis: [{ type: "value", axisLabel, splitLine }, { type: "value", axisLabel: { ...axisLabel, formatter: "{value}%" }, splitLine: { show: false } }],
      series: SEG_ORDER.map((b) => ({ name: DIMS.bseg[b], type: "bar", stack: "y", barMaxWidth: 26, itemStyle: { color: SEG_COLORS[DIMS.bseg[b]] },
        data: yr.map((r) => r.m.get(b) || 0) })).concat([{ name: `${fsName} 비중`, type: "line", yAxisIndex: 1, symbolSize: 5, itemStyle: { color: "#E8590C" },
        data: yr.map((r) => { const t = SEG_ORDER.reduce((a, b) => a + (r.m.get(b) || 0), 0); return t ? +(((r.m.get(focusSeg) || 0) / t) * 100).toFixed(1) : null; }) }]),
    });

    // 6) 지역별 선택 세그먼트 비중 (운행 기준)
    const rg = agg(BASE, { flt: baseFlt(all), group: ["region", "bseg"] });
    const rRows = DIMS.region.map((n, r) => { const t = SEG_ORDER.reduce((a, b) => a + (rg.get(`${r}|${b}`) || 0), 0); const v = rg.get(`${r}|${focusSeg}`) || 0;
      return { n, r, v, t, sh: t ? (v / t) * 100 : null }; }).filter((x) => x.t > 0).sort((a, b) => b.v - a.v);
    chart("sgRegion", {
      tooltip: { trigger: "axis", formatter: (arr) => { const x = rRows[arr[0].dataIndex]; return `<b>${esc(x.n)}</b><br>${esc(fsName)} ${tipN(x.v)} / 운행 ${tipN(x.t)} · ${x.sh === null ? "계산 불가" : x.sh.toFixed(1) + "%"}`; } },
      legend: { top: 0 },
      grid: { left: 8, right: 8, top: 36, bottom: 8, containLabel: true },
      xAxis: { type: "category", data: rRows.map((x) => x.n), axisLabel: { ...axisLabel, interval: 0 } },
      yAxis: [{ type: "value", axisLabel, splitLine }, { type: "value", axisLabel: { ...axisLabel, formatter: "{value}%" }, splitLine: { show: false } }],
      series: [{ name: `${fsName} 운행 대수`, type: "bar", barMaxWidth: 26, itemStyle: { color: SEG_COLORS[fsName] || "#007D75" }, data: rRows.map((x) => ({ value: x.v, itemStyle: { color: SEG_COLORS[fsName] || "#007D75", opacity: S.region === null || S.region === x.r ? 1 : 0.4 } })) },
        { name: `${fsName} 비중`, type: "line", yAxisIndex: 1, symbolSize: 5, itemStyle: { color: "#123C3A" }, data: rRows.map((x) => (x.sh === null ? null : +x.sh.toFixed(1))) }],
    }, (e) => setState({ region: rRows[e.dataIndex].r }));
  }

  // ---------- 페이지: Competitor ----------
  function pageCompetitor(el) {
    const p = period();
    const cpm = local.cpMetric || "NI";
    const ni = makerRows([KIND.NI], p);
    const rmR = makerRows([KIND.RM], p);
    const mod = makerRows(MOD_KINDS, p);
    const baseMk = agg(BASE, { flt: baseFlt(), group: ["maker"] });
    const run = agg(BASE, { flt: baseFlt() });
    const btMk = evBy([KIND.NI], p.cur, ["btype", "maker"]) || new Map();
    const potMk = metricAgg("POT", ["maker"], {}, p.cur), potT = metricAgg("POT", [], {}, p.cur);
    const rows = DIMS.maker.map((name, i) => {
      let bestBt = null, bestV = -1;
      DIMS.btype.forEach((_, b) => { const v = btMk.get(`${b}|${i}`) || 0; if (v > bestV) { bestV = v; bestBt = b; } });
      return { maker: name, idx: i, ni: ni.rows[i].cur, niShare: ni.rows[i].share, niDpp: ni.rows[i].dpp, niYoy: ni.rows[i].yoy,
        rm: rmR.rows[i].cur, rmShare: rmR.rows[i].share, mod: mod.rows[i].cur, modShare: mod.rows[i].share, baseShare: share(baseMk.get(i) || 0, run), base: baseMk.get(i) || 0,
        pot: potMk ? potMk.get(i) || 0 : null, potShare: potMk ? share(potMk.get(i) || 0, potT) : null,
        main: bestV > 0 ? DIMS.btype[bestBt] : "—", _focus: S.maker === i, _click: { maker: i } };
    }).sort((a, b) => (b.ni || 0) - (a.ni || 0));
    rows.forEach((r, k) => (r.rank = k + 1));
    // V0.6 정의 초안: 합계 = Top 8 + 기타 + 미상 = 같은 필터의 시장 전체 (제조사 선택과 무관)
    const cpSum = (k) => (rows.some((r) => r[k] === null) ? null : rows.reduce((a, r) => a + (r[k] || 0), 0));
    const cpTotal = { rank: "", maker: "합계", ni: ni.curT, niShare: ni.curT === null ? null : ni.curT ? 1 : NaN, niYoy: growth(ni.curT, ni.prvT), niDpp: null,
      rm: rmR.curT, rmShare: rmR.curT === null ? null : rmR.curT ? 1 : NaN, mod: mod.curT, modShare: mod.curT === null ? null : mod.curT ? 1 : NaN,
      base: run, baseShare: run ? 1 : NaN, pot: potT, potShare: potT === null ? null : potT ? 1 : NaN, main: "" };
    const cpChk = [["NI", "ni", ni.curT], ["RM", "rm", rmR.curT], [MOD_NAME, "mod", mod.curT], ["운행", "base", run], ["공통 잠재", "pot", potT]].map(([l, k, t]) => {
      const sm = cpSum(k); return sm === null || t === null ? `${l} —` : sm === t ? `${l} ${fmtN(t)} 일치` : `<span class="calc-na">${l} 합계 ${fmtN(sm)} ≠ 전체 ${fmtN(t)}</span>`; }).join(" · ");
    el.innerHTML = `
      <div class="card span-12"><h2>제조사 순위 ${demoTag}</h2><div class="desc">${p.label} · NI 실적 순 · 점유율 분모 = 각 지표의 같은 필터 시장 전체(제조사 선택과 무관, 기타·미상 포함) · 행을 누르면 제조사 선택 · "미상"은 제조사명 미확인 건 · 익명 제조사 표기는 원천 그대로</div>
        <div id="cpTable"></div>
        <div class="note">지표 기준 · NI·RM은 설치월 기준${API_ON ? `이며 ${API_RANGE}은 설치정보 API 수집분입니다` : "입니다"}. M kit는 현 설치 주기의 첫 적격 수시검사 관측월 기준${IAPI_ON ? `이며 ${API_RANGE}은 안전검사이력 API 수집분입니다` : "입니다"}. 운행과 만 15~24년 공통 잠재는 설치 스냅샷 기준일(${META.data_as_of || ""}) 현재 대수입니다. 월별 제공 범위 밖은 ‘—’로 표시합니다.<br>M kit의 제조사 집계는 승강기 설치 제조사 기준입니다. 키트 공급사는 확인 필요입니다. · 공통 잠재 구성비 = 같은 기준일·필터의 공통 잠재 전체에서 해당 설치 제조사가 차지하는 비율</div>
        <div class="note" id="cpTotCheck">검산 (Top ${DIMS.maker.length - 2} + 기타 + 미상 = 전체): ${cpChk}</div></div>
      <div class="card span-12"><div class="card-head"><div><h2>건물용도 × 제조사 ${SEG_METRICS.find((x) => x[0] === cpm)[1]} 점유율 ${demoTag}</h2><div class="desc">${METRIC_BASIS[cpm](p)} · 각 행(${SEG_VIEW() ? "세그먼트" : "건물용도"})의 합계 = 100%${SEG_VIEW() ? " · APT / APT外 / STO / 확인 필요" : ""}</div></div>
        <div class="tools"><div class="seg">${SEG_METRICS.map(([k, l]) => `<button data-local="cpMetric|${k}" class="${cpm === k ? "on" : ""}">${l}</button>`).join("")}</div> ${segBtn()}</div></div>
        <div class="chart ${SEG_VIEW() ? "" : "tall"}" id="cpHeat"></div>${SEG_VIEW() ? `<div class="note" id="cpSegCheck"></div>` : ""}</div>
      <div class="card span-12"><h2>분기별 NI 점유율 추이 ${demoTag}</h2><div class="desc">최근 8개 분기 · 주요 4개사 · *는 자료가 일부 월만 있는 분기</div>
        <div class="chart tall" id="cpTrend"></div></div>
      ${HAS_SEG && MC ? `<div class="card span-12"><h2>건물용도 세그먼트별 잠재 RM·MOD × 설치 제조사 ${demoTag}</h2>
        <div class="desc">기준일 운행중 · ${POT_SCOPE} · ${POT_V2 ? "RM·MOD 공통 잠재 15~24년(적격 수시 미관측)" : "잠재 추정 15~24년차(공개 이력 수시 미관측)"} · 막대 = 설치 제조사 누적, 오른쪽 수치 = 세그먼트 잠재 합계 · ${POT_V2 ? "25년 이상 RM 전용 잠재는 넣지 않음" : "T kit 추정(25년 이상)은 잠재 제외라 넣지 않음"} · 누르면 세그먼트·제조사 필터</div>
        <div class="chart" id="cpSegPot"></div><div class="note" id="cpSegPotCheck"></div><div class="note">${SEG_NOTE}</div></div>` : ""}`;
    const cols = [
      { key: "rank", label: "순위" },
      { key: "maker", label: "제조사", left: true, fmt: (v) => `<span class="swatch" style="background:${mkColor(v)}"></span>${esc(v)}` },
      { key: "ni", label: "NI(대)", fmt: fmtN }, { key: "niShare", label: "NI M/S", fmt: (v) => fmtPct(v) },
      { key: "niDpp", label: "M/S 증감", fmt: fmtPp }, { key: "niYoy", label: "NI 증감률", fmt: fmtYoY },
      { key: "rm", label: "RM(대)", fmt: fmtN }, { key: "rmShare", label: "RM M/S", fmt: (v) => fmtPct(v) },
      { key: "mod", label: `${MOD_NAME}(대)`, fmt: fmtN }, { key: "modShare", label: `${MOD_NAME} M/S`, fmt: (v) => fmtPct(v) },
      { key: "baseShare", label: "운행 기반 M/S", fmt: (v) => fmtPct(v) },
      { key: "pot", label: "공통 잠재(대)", fmt: fmtN }, { key: "potShare", label: "공통 잠재 구성비", fmt: (v) => fmtPct(v) },
      { key: "main", label: "주력 건물용도", left: true },
    ];
    // 순위 열은 좌측 정렬 대신 숫자
    document.getElementById("cpTable").innerHTML = tableHtml("tCp", cols, rows, { total: cpTotal });
    CSV = { name: "competitor_ranking", title: "제조사 순위", rows: rows.concat([cpTotal]),
      cols: [{ label: "순위", key: "rank" }, { label: "제조사", key: "maker" }, { label: "NI(대)", csv: (r) => csvNum(r.ni) },
        { label: "NI M/S(%)", csv: (r) => csvPct(r.niShare) }, { label: "NI M/S 증감(%p)", csv: (r) => csvPct(r.niDpp) },
        { label: "NI 증감률(%)", csv: (r) => csvPct(r.niYoy) }, { label: "RM(대)", csv: (r) => csvNum(r.rm) }, { label: "RM M/S(%)", csv: (r) => csvPct(r.rmShare) }, { label: `${MOD_NAME}(대)`, csv: (r) => csvNum(r.mod) },
        { label: `${MOD_NAME} M/S(%)`, csv: (r) => csvPct(r.modShare) }, { label: "운행 기반 M/S(%)", csv: (r) => csvPct(r.baseShare) },
        { label: "운행(대)", csv: (r) => csvNum(r.base) }, { label: "공통 잠재(대)", csv: (r) => csvNum(r.pot) }, { label: "공통 잠재 구성비(%) · 같은 기준일·필터의 공통 잠재 전체에서 해당 설치 제조사가 차지하는 비율", csv: (r) => csvPct(r.potShare) }, { label: "주력 건물용도", key: "main" }] };

    const hdim = SEG_VIEW() ? "bseg" : "btype";
    const hMk = metricAgg(cpm, [hdim, "maker"], {}, p.cur) || new Map();
    const hTot = metricAgg(cpm, [hdim], {}, p.cur) || new Map();
    const heat = [];
    DIMS[hdim].forEach((_, b) => DIMS.maker.forEach((_, m) => {
      const t = hTot.get(b) || 0; const v = hMk.get(`${b}|${m}`) || 0;
      heat.push([m, b, t ? +(v / t * 100).toFixed(1) : "-"]);
    }));
    if (hdim === "bseg") document.getElementById("cpSegCheck").innerHTML = `검산 (${METRIC_BASIS[cpm](p)}): ${segCheck(metricAgg(cpm, ["bseg"], {}, p.cur), metricAgg(cpm, [], {}, p.cur))}`;
    chart("cpHeat", {
      tooltip: { formatter: (x) => `${DIMS[hdim][x.value[1]]} · ${DIMS.maker[x.value[0]]}<br>${x.value[2] === "-" ? "계산 불가 (해당 용도 0대 또는 기간 자료 없음)" : x.value[2] + "% · " + tipN(hMk.get(`${x.value[1]}|${x.value[0]}`) || 0) + " / " + tipN(hTot.get(x.value[1]) || 0)}` },
      grid: { left: 8, right: 16, top: 8, bottom: 50, containLabel: true },
      xAxis: { type: "category", data: DIMS.maker, axisLabel: { ...axisLabel, interval: 0, rotate: 30 }, splitArea: { show: true } },
      yAxis: { type: "category", data: DIMS[hdim], axisLabel: { color: "#18232D" }, inverse: true },
      visualMap: { min: 0, max: 50, calculable: false, orient: "horizontal", left: "center", bottom: 0, itemHeight: 140,
        inRange: { color: ["#F4F6F8", "#9FD3CE", "#007D75", "#123C3A"] }, textStyle: { color: "#84909C", fontSize: 11 }, formatter: (v) => Math.round(v) + "%" },
      series: [{ type: "heatmap", data: heat, label: { show: true, fontSize: 10.5, formatter: (x) => (x.value[2] === "-" ? "—" : x.value[2]) } }],
    }, (e) => setState({ [hdim]: e.value[1], maker: e.value[0] }));
    // 세그먼트별 잠재 RM·MOD × 설치 제조사 (잠재 추정 15~24년차만)
    if (HAS_SEG && MC) {
      const pm = new Map();
      agg(BASE, { flt: potFlt({ mclass: MC.POT }), group: ["bseg", "maker", POT_AGE] }).forEach((v, key) => {
        const [b, m, a] = key.split("|").map(Number); if (POT_BANDS.includes(a)) pm.set(`${b}|${m}`, (pm.get(`${b}|${m}`) || 0) + v); });
      const segRows = SEG_ORDER.slice().reverse();
      const segTot = new Map(SEG_ORDER.map((b) => [b, DIMS.maker.reduce((a, _, m) => a + (pm.get(`${b}|${m}`) || 0), 0)]));
      const potAgeAll = agg(BASE, { flt: potFlt({ mclass: MC.POT }), group: [POT_AGE] });
      const potAll = POT_BANDS.reduce((a, k) => a + (potAgeAll.get(k) || 0), 0);
      document.getElementById("cpSegPotCheck").innerHTML = `검산 · 잠재 15~24년차: ${segCheck(segTot, potAll)}`;
      chart("cpSegPot", {
        tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (arr) => { const b = segRows[arr[0].dataIndex]; const t = segTot.get(b) || 0;
          return `<b>${esc(DIMS.bseg[b])}</b> · 잠재 ${tipN(t)}<br>` + arr.filter((a) => a.value).map((a) => `${a.marker}${a.seriesName} ${tipN(a.value)} · ${t ? ((a.value / t) * 100).toFixed(1) + "%" : "—"}`).join("<br>"); } },
        legend: { top: 0, type: "scroll" },
        grid: { left: 8, right: 70, top: 36, bottom: 8, containLabel: true },
        xAxis: { type: "value", axisLabel, splitLine },
        yAxis: { type: "category", data: segRows.map((b) => DIMS.bseg[b]), axisLabel: { color: "#18232D", fontSize: 12 } },
        series: DIMS.maker.map((name, m) => ({ name, type: "bar", stack: "pot", barMaxWidth: 26,
          itemStyle: { color: mkColor(name), opacity: S.maker === null || S.maker === m ? 1 : 0.35 },
          data: segRows.map((b) => pm.get(`${b}|${m}`) || 0),
          label: m === DIMS.maker.length - 1 ? { show: true, position: "right", color: "#18232D", fontSize: 11, formatter: (x) => (segTot.get(segRows[x.dataIndex]) || 0).toLocaleString("ko-KR") } : undefined })),
      }, (e) => setState({ bseg: segRows[e.dataIndex], maker: e.seriesIndex }));
    }
    // 분기 추이
    const end = p.endIdx;
    if (end === null) { document.getElementById("cpTrend").innerHTML = `<div class="empty">선택한 기간에 데이터가 없습니다</div>`; return; }
    const endY = +MONTHS[end].slice(0, 4), endQ = Math.ceil(+MONTHS[end].slice(5) / 3);
    const qs = [];
    for (let k = 7; k >= 0; k--) {
      let t = endY * 4 + (endQ - 1) - k; const y = Math.floor(t / 4), q = (t % 4) + 1;
      const idx = [1, 2, 3].map((j) => ymIndex[ymKey(y, q * 3 - 3 + j)]).filter((v) => v !== undefined && v <= end);
      qs.push({ label: `${String(y).slice(2)}.${q}Q${idx.length && idx.length < 3 ? "*" : ""}`, idx });
    }
    const top4 = [0, 1, 2, 3];
    const qData = qs.map((q) => {
      const g = q.idx.length ? agg(EV, { flt: evFlt(), ym: q.idx, kind: [KIND.NI], group: ["maker"] }) : null;
      const t = g ? [...g.values()].reduce((a, b) => a + b, 0) : 0;
      return top4.map((m) => (g && t ? +((g.get(m) || 0) / t * 100).toFixed(2) : null));
    });
    chart("cpTrend", {
      tooltip: { trigger: "axis", valueFormatter: (v) => (v === null || v === undefined ? "데이터 없음" : v.toFixed(1) + "%") },
      legend: { top: 0 },
      xAxis: { type: "category", data: qs.map((q) => q.label), axisLabel },
      yAxis: { type: "value", axisLabel: { ...axisLabel, formatter: "{value}%" }, splitLine },
      series: top4.map((m, j) => ({ name: DIMS.maker[m], type: "line", symbolSize: 5, itemStyle: { color: mkColor(DIMS.maker[m]) },
        lineStyle: { width: S.maker === m ? 3 : 1.8 }, data: qData.map((r) => r[j]) })),
    });
  }

  // ---------- V0.8 자동 인사이트 (Market Signals) ----------
  // 숫자는 모두 이 화면과 같은 필터(S)·같은 agg()로 계산하고, 문장·임계값 판정은 src/insights.js(규칙 엔진)가 한다.
  // 시장 신호는 제조사 선택과 무관(분모 유지). 선택 제조사의 M/S 신호는 기준 밖이어도 고정 표시.
  const INS = window.EMI_INSIGHTS || null;
  const SIG_METRICS = [["NI", "NI", () => [KIND.NI], "ni"], ["RM", "RM", () => [KIND.RM], "mod"], ["MOD_M", "M kit", () => [KIND.MOD_M], "mod"]];
  const SIG_CAT = { market: "시장 증감", segment: "세그먼트 증감", region: "지역 증감", share: "제조사 M/S", share_segment: "세그먼트 내 M/S", quality: "데이터 품질", info: "참고" };
  const SIG_ICON = { up: "▲", down: "▼", flat: "■", warn: "!", info: "i" };
  function signalFacts() {
    const p = period();
    const nums = periodMonthNums(S.mode, S.month);
    const inApi = (months) => !!months && API_ON && months.some((i) => i >= API_FROM);
    const segIdx = HAS_SEG && S.bseg === null ? SEG_ORDER.filter((i) => i !== SEG_CHK) : [];
    const regIdx = S.region === null ? DIMS.region.map((_, i) => i) : [];
    const cautions = [];
    // 근거 보기: 해당 화면 + 같은 기간·비교 기준·필터(현재 상태)를 그대로 복원하고 신호의 차원만 덧붙인다
    const keep = { year: S.year, month: S.month, mode: S.mode, compare: S.compare };
    const lk = (page, patch) => ({ page, patch: Object.assign({}, keep, patch) });
    const metrics = SIG_METRICS.map(([key, name, kindsF, page]) => {
      const kinds = kindsF();
      if (kinds.some((k) => k === undefined)) return null;
      const cur = evSum(kinds, p.cur);
      const cov = META.event_coverage && META.event_coverage[key];
      if (cur === null) {  // 이 기간에 월별 자료 없음 (예: M kit 2019-03 이전) → 유형별 안내
        if (p.cur.length) cautions.push({ title: `${name} 자료 없는 기간`, text: `${name} 월별 실적은 ${cov ? `${cov[0]}~${cov[1]}` : "제공 범위"}만 있어 ${p.label}에는 ${name} 신호를 만들지 않았습니다.` });
        return null;
      }
      const apiCur = key === "MOD_M" ? IAPI_ON && inApi(p.cur) : inApi(p.cur);
      const apiCmp = key === "MOD_M" ? IAPI_ON && inApi(p.cmp) : inApi(p.cmp);
      const provisional = apiCur || apiCmp;  // 당기 또는 비교 기간에 API 수집분 → 잠정 (GPT V0.8 검토)
      const caution = provisional ? (key === "MOD_M" ? `M kit ${API_RANGE}은 안전검사이력 API 수집분이라 이후 승인될 검사가 더해질 수 있습니다(현재 수집분 기준).` : `${API_RANGE}은 설치정보 API 수집분으로 하반기 스냅샷 대조 후 바뀔 수 있습니다.`) : "";
      // M kit 첫 달(2019-03)은 28~31일 부분 월 → 당기·비교 어느 쪽에 들어가도 M kit 증감·점유율 신호 보류(일수 환산 안 함)
      let held = null;
      if (key === "MOD_M" && cov) {
        const first = ymIndex[cov[0]];
        const where = p.cur.includes(first) ? "당기" : (p.cmp || []).includes(first) ? "비교 기간" : null;
        if (where) held = `M kit ${cov[0]}은 ${MKIT_FROM}부터의 부분 월이고 ${where}에 들어 있어 M kit 증감·점유율 변화 신호를 보류했습니다. 월 수치는 RM·MOD Market에서 그대로 볼 수 있습니다(일수 환산 안 함).`;
      }
      const partialCmp = !!held;
      const cmpM = partialCmp ? null : p.cmp;
      const prev = evSum(kinds, cmpM);
      const c2 = (g) => (g ? evBy(kinds, p.cur, g) : null), p2 = (g) => (cmpM ? evBy(kinds, cmpM, g) : null);
      const sc = segIdx.length ? c2(["bseg"]) : null, sp = segIdx.length ? p2(["bseg"]) : null;
      const rc = regIdx.length ? c2(["region"]) : null, rp = regIdx.length ? p2(["region"]) : null;
      const mr = makerRows(kinds, Object.assign({}, p, { cmp: cmpM }));
      const msc = segIdx.length ? c2(["bseg", "maker"]) : null, msp = segIdx.length ? p2(["bseg", "maker"]) : null;
      const makerSeg = [];
      if (msc) segIdx.forEach((b) => DIMS.maker.forEach((mn, m) => makerSeg.push({ seg: b, segName: DIMS.bseg[b], i: m, name: mn,
        cur: msc.get(`${b}|${m}`) || 0, prev: msp ? msp.get(`${b}|${m}`) || 0 : null, segCur: sc ? sc.get(b) || 0 : null, segPrev: sp ? sp.get(b) || 0 : null,
        link: lk("competitor", { bseg: b, maker: m }) })));
      return { key, name, cur, prev, provisional, held, caution, link: lk(page, {}),
        segments: segIdx.map((i) => ({ i, name: DIMS.bseg[i], cur: sc.get(i) || 0, prev: sp ? sp.get(i) || 0 : null, link: lk(page, { bseg: i }) })),
        regions: regIdx.map((i) => ({ i, name: DIMS.region[i], cur: rc.get(i) || 0, prev: rp ? rp.get(i) || 0 : null, link: lk(page, { region: i }) })),
        makers: mr.rows.map((r) => ({ i: r.idx, name: r.maker, cur: r.cur, prev: r.prev, link: lk("competitor", { maker: r.idx }) })),
        makerSeg };
    }).filter(Boolean);
    // 데이터 품질: NI·RM 설치 기록 중 제조사 미상·세그먼트 확인 필요, 분류 불가 이벤트
    const quality = [];
    const IR = [KIND.NI, KIND.RM];
    const nr = evSum(IR, p.cur), nrP = evSum(IR, p.cmp);
    const unk = DIMS.maker.indexOf("미상");
    if (nr !== null && unk >= 0 && S.maker === null) quality.push({ key: "maker_unknown", name: "제조사 미상 NI·RM", denName: "같은 기간 NI·RM", num: evSum(IR, p.cur, { maker: unk }), den: nr,
      prevNum: evSum(IR, p.cmp, { maker: unk }), prevDen: nrP, hint: "제조사 매핑표(config/manufacturer_mapping.csv) 확인 대상입니다.", link: lk("competitor", { maker: unk }) });
    if (nr !== null && HAS_SEG && S.bseg === null && SEG_CHK >= 0) quality.push({ key: "segment_check", name: "세그먼트 확인 필요 NI·RM", denName: "같은 기간 NI·RM", num: evSum(IR, p.cur, { bseg: SEG_CHK }), den: nr,
      prevNum: evSum(IR, p.cmp, { bseg: SEG_CHK }), prevDen: nrP, hint: "정격속도·건물 주소·용도 결측 건입니다.", link: lk("segment", { bseg: SEG_CHK }) });
    const bUnk = DIMS.btype.indexOf("미상");
    if (nr !== null && bUnk >= 0 && S.btype === null) quality.push({ key: "btype_unknown", name: "건물용도 미상 NI·RM", denName: "같은 기간 NI·RM", num: evSum(IR, p.cur, { btype: bUnk }), den: nr,
      prevNum: evSum(IR, p.cmp, { btype: bUnk }), prevDen: nrP, hint: "건물용도 매핑표 확인 대상입니다.", link: lk("ni", { btype: bUnk }) });
    if (KIND.UNCLASSIFIED !== undefined && nr !== null) {
      const u = evSum([KIND.UNCLASSIFIED], p.cur), uP = evSum([KIND.UNCLASSIFIED], p.cmp);
      if (u !== null) quality.push({ key: "unclassified", name: "시장 분류 불가 설치 기록", denName: "같은 기간 NI·RM·분류 불가", num: u, den: nr + u,
        prevNum: uP, prevDen: uP === null || nrP === null ? null : nrP + uP, hint: "날짜·ID가 무효인 설치 기록으로 NI·RM 어디에도 넣지 않았습니다.", link: lk("datamgmt", {}) });
    }
    if (p.cur.length && p.cur.length < nums.length) cautions.push({ title: "일부 월만 있는 기간", text: `${p.label}: 자료가 있는 ${MONTHS[p.cur[0]]}~${MONTHS[p.cur[p.cur.length - 1]]}만 비교했습니다${p.cmp ? `(${p.cmpLabel} ${MONTHS[p.cmp[0]]}~${MONTHS[p.cmp[p.cmp.length - 1]]})` : ""}.` });
    if (inApi(p.cur) || inApi(p.cmp)) cautions.push({ title: "API 수집분 포함 (잠정)", text: `${inApi(p.cur) ? "당기" : ""}${inApi(p.cur) && inApi(p.cmp) ? "·" : ""}${inApi(p.cmp) ? "비교 기간" : ""}에 API 수집 월이 있습니다. ${API_NOTE}. ${IAPI_ON ? IAPI_NOTE + "." : ""} 이 지표들의 신호는 잠정으로 따로 셉니다.`, link: lk("datamgmt", {}) });
    if (S.maker !== null) cautions.push({ title: "제조사 선택", text: `제조사 선택(${DIMS.maker[S.maker]})은 시장 신호의 분모를 바꾸지 않습니다. 선택한 제조사의 점유율 신호는 '선택 제조사' 카드에 따로 고정하며, 기준 초과 건수와 상한에는 영향을 주지 않습니다.` });
    if (!MC || !HAS_SEG) cautions.push({ title: "세그먼트 자료 없음", text: "이 데이터에는 건물용도 세그먼트 차원이 없어 세그먼트 신호를 만들지 않았습니다." });
    return { period: { label: p.label, cmpLabel: p.cmpLabel, comparable: !!p.cmp, partial: p.cur.length < nums.length, cautions },
      metrics, quality, focusMaker: focusMaker(), selectedMaker: S.maker };
  }
  function computeSignals() {
    if (!INS) return null;
    return INS.buildSignals(signalFacts(), META.insight_rules || null);
  }
  const sigGo = (link) => (link ? ` data-go='${esc(JSON.stringify(link)).replace(/'/g, "&#39;")}'` : "");
  // 점유율 신호는 분자/분모 두 기간, 품질은 진단 수치/분모를 카드 아래에 같이 적는다 (CSV와 같은 값)
  const sigBasis = (s) => (s.den !== undefined && s.den !== null
    ? `분자/분모 · 당기 ${fmtN(s.num)}/${fmtN(s.den)}대${s.prevDen !== undefined && s.prevDen !== null ? ` · 비교 ${fmtN(s.prevNum)}/${fmtN(s.prevDen)}대` : ""}` : "");
  function signalItem(s, compact) {
    const basis = compact ? "" : sigBasis(s);
    return `<li class="sig sig-${s.dir}${s.flagged ? "" : " muted"}" data-sig="${esc(s.id)}">
      <span class="sig-ico" aria-hidden="true">${SIG_ICON[s.dir] || "·"}</span>
      <div class="sig-body"><div class="sig-title"><span class="sig-cat">${esc(SIG_CAT[s.cat] || s.cat)}</span>${esc(s.title)}${s.pinned ? ' <span class="sig-pin">선택 제조사</span>' : ""}${s.pinned && !s.flagged && s.exceeded ? ' <span class="sig-pin">기준 충족 · 상한 밖</span>' : ""}${s.provisional ? ` <span class="sig-prov" title="${esc(s.caution || "API 수집분이 포함된 기간 · 추후 변경 가능")}">잠정</span>` : ""}${s.held ? ' <span class="sig-prov">보류</span>' : ""}</div>
        <div class="sig-text">${esc(s.text)}</div>${basis ? `<div class="sig-basis">${basis}</div>` : ""}${s.caution && !s.provisional && !compact ? `<div class="sig-caution">${esc(s.caution)}</div>` : ""}</div>
      ${s.link ? `<button class="btn sig-go"${sigGo(s.link)}>근거 보기</button>` : ""}</li>`;
  }
  const isPct = (s) => s.unit === "%p" || s.cat === "quality";
  const sigVal = (s) => (s.cur === null || s.cur === undefined ? "" : isPct(s) ? (s.cur * 100).toFixed(2) : s.cur);
  const sigPrev = (s) => (s.prev === null || s.prev === undefined ? "" : isPct(s) ? (s.prev * 100).toFixed(2) : s.prev);
  const sigCountLine = (res) => `기준 충족 후보 ${res.summary.candidates}건 · 표시 ${res.summary.shown}건 · 지표별 상한으로 제외 ${res.summary.capped}건 · 확정 증가 ${res.summary.up} · 확정 감소 ${res.summary.down} · 잠정 ${res.summary.provisional} · 품질 경고 ${res.summary.warn}`;
  function signalsCard(res, limit) {
    if (!res) return `<div class="card span-12"><h2>Market Signals</h2><div class="empty">규칙 엔진(insights.js)이 없습니다.</div></div>`;
    const top = INS.pickTop(res.signals, limit);
    return `<div class="card span-12" id="ovSignals"><div class="card-head"><div><h2>Market Signals · 자동 인사이트 ${demoTag}</h2>
      <div class="desc">${esc(period().label)} vs ${esc(period().cmpLabel)} · 규칙 기반(유료 AI 미사용) · 표시 신호 ${res.summary.shown}건 중 ${top.length}건(확정 시장 신호 → 구분별 대표 → 잠정 순) · ${sigCountLine(res)}</div></div>
      <div class="tools"><button class="btn"${sigGo({ page: "signals", patch: {} })}>전체 보기</button></div></div>
      ${top.length ? `<ul class="sig-list two">${top.map((s) => signalItem(s, true)).join("")}</ul>` : `<div class="note">기준을 넘은 변화가 없습니다. 전체 보기에서 보합·참고 항목을 볼 수 있습니다.</div>`}</div>`;
  }
  function pageSignals(el) {
    const res = computeSignals();
    if (!res) { el.innerHTML = signalsCard(null); return; }
    const p = period(); const R = res.rules;
    const flagged = res.signals.filter((s) => s.flagged), pinned = res.signals.filter((s) => s.pinned), rest = res.signals.filter((s) => !s.flagged && !s.pinned);
    const groups = ["market", "segment", "region", "share", "share_segment", "quality"].map((c) => [c, flagged.filter((s) => s.cat === c)]).filter(([, a]) => a.length);
    const RULE_ROWS = [
      { k: "시장 전체 (NI·RM·M kit)", v: `|증감률| ≥ ${R.market.growth_pct}% · 비교 기간 ${fmtN(R.market.min_base)}대 이상 · 상한 없음` },
      { k: "세그먼트 (APT·APT外·STO)", v: `|증감률| ≥ ${R.segment.growth_pct}% · 비교 기간 ${fmtN(R.segment.min_base)}대 이상 · 절대 증감 대수 순 지표당 ${R.segment.top}건` },
      { k: "지역 (시도)", v: `|증감률| ≥ ${R.region.growth_pct}% · 비교 기간 ${fmtN(R.region.min_base)}대 이상 · 절대 증감 대수 순 지표당 ${R.region.top}건` },
      { k: "제조사 점유율 (시장 전체)", v: `|점유율 변화| ≥ ${R.share.pp}%p · 양쪽 시장 각 ${fmtN(R.share.min_market)}대 이상 · 절대 %p 순 지표당 ${R.share.top}건 · ${R.exclude_makers.join("·")} 제외(분모에는 포함)` },
      { k: "제조사 점유율 (세그먼트 안)", v: `|점유율 변화| ≥ ${R.share_segment.pp}%p · 양쪽 세그먼트 시장 각 ${fmtN(R.share_segment.min_market)}대 이상 · 절대 %p 순 지표당 ${R.share_segment.top}건` },
      { k: "데이터 품질", v: `미상·확인 필요 비중 ≥ ${R.quality.share_pct}%, 분류 불가 ≥ ${R.quality.unclassified_pct}%(분모 = 분류 불가 포함 전체 설치 기록), 또는 비교 기간 대비 ${R.quality.rise_pp}%p 이상 상승` },
    ];
    el.innerHTML = `
      <div class="kpis">
        ${kpi("표시 신호", fmtN(res.summary.shown), "건", `후보 ${fmtN(res.summary.candidates)} · 상한 제외 ${fmtN(res.summary.capped)}`)}
        ${kpi("확정 증가·상승", `<span class="up">${fmtN(res.summary.up)}</span>`, "건", "잠정 제외")}
        ${kpi("확정 감소·하락", `<span class="down">${fmtN(res.summary.down)}</span>`, "건", "잠정 제외")}
        ${kpi("잠정 신호", fmtN(res.summary.provisional), "건", "당기·비교에 API 수집 월")}
        ${kpi("데이터 품질 경고", fmtN(res.summary.warn), "건", "미상·확인 필요·분류 불가")}
        ${kpi("표본 부족·보류", fmtN(res.suppressed.small_base + res.suppressed.held), "건", "비교 표본 기준 미만·부분 월")}
      </div>
      <div class="card span-12"><div class="desc" style="margin:0">${esc(p.label)} vs ${esc(p.cmpLabel)} · ${esc(sigCountLine(res))} · 정렬: 구분 → 절대 증감 대수(점유율은 절대 %p) → 고정 키. 보합·참고·선택 제조사 고정은 건수에 넣지 않음</div></div>
      ${pinned.length ? `<div class="card span-12"><h2>선택 제조사 · ${esc(DIMS.maker[S.maker])}</h2><div class="desc">기준 충족 건수·상한·정렬과 무관하게 따로 고정</div><ul class="sig-list two" id="sig-pinned">${pinned.map((s) => signalItem(s)).join("")}</ul></div>` : ""}
      ${groups.length ? groups.map(([c, a]) => `<div class="card span-${c === "quality" ? 12 : 6}"><h2>${esc(SIG_CAT[c])} ${demoTag}</h2><ul class="sig-list" id="sig-${c}">${a.map((s) => signalItem(s)).join("")}</ul></div>`).join("")
        : `<div class="card span-12"><div class="empty"><div class="big">기준을 넘은 변화가 없습니다</div>기간·비교 기준이나 필터를 바꿔 보세요.</div></div>`}
      <div class="card span-7"><h2>보합 · 참고</h2><div class="desc">기준 안의 변화, 표본 부족, 보류, 비교 주의 사항</div>
        ${rest.length ? `<ul class="sig-list" id="sig-rest">${rest.map((s) => signalItem(s)).join("")}</ul>` : `<div class="note">없음</div>`}</div>
      <div class="card span-5"><h2>판정 규칙</h2><div class="desc">규칙 ${esc(R.version)} · ${META.insight_rules ? "config/market_rules.json insight_rules" : "기본값(설정 없음)"}${R._rejected && R._rejected.length ? ` · <span class="calc-na">무시된 설정 ${esc(R._rejected.join(", "))}</span>` : ""}</div>
        ${tableHtml("tSigRules", [{ key: "k", label: "신호", left: true }, { key: "v", label: "기준", left: true, fmt: (v) => `<span style="white-space:normal;display:inline-block;max-width:320px">${esc(v)}</span>` }], RULE_ROWS)}
        <div class="note">경계값 포함 · 증감률 = 당기 ÷ ${esc(p.cmpLabel)} − 1 · 점유율 분모 = 같은 필터의 시장 전체(제조사 선택과 무관, 기타·미상 포함) · M kit 제조사 = 설치 제조사(키트 공급사·시공 사실은 확인 필요) · 당기 또는 비교에 API 수집 월이 있으면 잠정 · M kit 2019-03(부분 월)이 들어가면 M kit 신호 보류 · 운행·잠재·T kit·Service는 기준일 스냅샷이라 변화 신호 없음</div></div>`;
    CSV = { name: "market_signals", title: `Market Signals (규칙 ${R.version}) · 전체 후보 중 표시 신호 + 보합·참고·선택 제조사 고정 (상한 제외 ${res.summary.capped}건은 포함 안 함)`, rows: res.signals,
      cols: [{ label: "구분", csv: (s) => SIG_CAT[s.cat] || s.cat }, { label: "방향", csv: (s) => ({ up: "증가·상승", down: "감소·하락", flat: "보합", warn: "경고", info: "참고" }[s.dir]) },
        { label: "표시(기준 초과)", csv: (s) => (s.flagged ? "Y" : "N") }, { label: "잠정", csv: (s) => (s.provisional ? "Y" : "N") }, { label: "선택 제조사 고정", csv: (s) => (s.pinned ? "Y" : "N") },
        { label: "당기 기간", csv: () => p.label }, { label: "비교 기간", csv: () => p.cmpLabel },
        { label: "제목", key: "title" }, { label: "문장", key: "text" },
        { label: "당기(대 또는 %)", csv: sigVal }, { label: "비교(대 또는 %)", csv: sigPrev },
        { label: "절대 변화(대)", csv: (s) => (s.diff === null || s.diff === undefined ? "" : s.diff) },
        { label: "변화율(%) 또는 %p", csv: (s) => (s.delta === null || s.delta === undefined || Number.isNaN(s.delta) ? "" : (s.delta * 100).toFixed(2)) },
        { label: "당기 분자", csv: (s) => csvNum(s.num) }, { label: "당기 분모", csv: (s) => csvNum(s.den) },
        { label: "비교 분자", csv: (s) => csvNum(s.prevNum) }, { label: "비교 분모", csv: (s) => csvNum(s.prevDen) },
        { label: "잠정·보류 사유", csv: (s) => (s.held ? s.text : s.caution || "") }] };
  }

  // ---------- 페이지: Regional Analysis (V0.9 · 시도 단계구분도 + 순위표 + 호버 세그먼트 제조사 구성 + 클릭 상세 팝업) ----------
  // 정의서 docs/V0.9_REGIONAL_SPEC.md. 숫자는 다른 화면과 같은 metricAgg·baseFlt·potFlt·evSum·evBy로 계산하고, 시도만 표준 교차표(metadata.region_standard)로 묶는다.
  // 지도·순위표는 전역 시도 선택과 무관하게 모든 시도를 보여 준다(선택 시도는 강조). 다른 필터(세그먼트 포함)는 그대로 적용.
  const RSTD = META.region_standard || null;
  const GEO = window.EMI_GEO || null;
  const HAS_MAP = !!(RSTD && GEO && typeof echarts !== "undefined" && echarts.registerMap);
  if (HAS_MAP) echarts.registerMap("KR_SIDO", GEO);
  const RG = HAS_MAP ? RSTD.regions.map((r, k) => Object.assign({}, r, { ord: k })) : [];
  const RG_OF_IDX = {};
  RG.forEach((r, k) => r.src_idx.forEach((i) => (RG_OF_IDX[i] = k)));
  const RG_KEY = Object.fromEntries(RG.map((r, k) => [r.key, k]));
  const RG_UNMAPPED = HAS_MAP ? RSTD.unmapped_label : "시도 확인 필요";
  const RG_MIN = 300;  // 시도·세그먼트별 제조사/Service 비율 표시 최소 분모 (정의서 3절)
  const ALLRG = { region: null };
  const RG_METRICS = [["run", "운행 대수"], ["NI", "NI"], ["RM", "RM"], ["MOD_M", "M kit"], ["OLD", "노후 비중 15년+"], ["POT", "공통 잠재 15~24년"], ["MS", "선택 제조사 점유율"]];
  const RG_BASIS = [["run", "운행"], ["NI", "NI"], ["RM", "RM"], ["MOD_M", "M kit"]];
  const RG_PAL = ["#E1F1EF", "#B3DBD5", "#6FBCB1", "#007D75", "#123C3A"];
  const RG_ZERO = "#F7F9FA", RG_GRAY = "#D5DCE2";
  // 경기 무게중심이 서울 위에 떨어져 이름이 겹친다 → 경기 이름만 남동쪽으로 옮긴다 (픽셀)
  const RG_LABEL_OFFSET = { "경기": [22, 38], "인천": [-14, 0] };
  // 고정 구간 (아래 경계 포함·위 경계 제외). 실적은 대/제공월(월평균), 비율은 0 초과부터
  const RG_BINS = {
    run: { th: [1, 10000, 30000, 60000, 120000], lab: ["1~9,999", "10,000~29,999", "30,000~59,999", "60,000~119,999", "120,000 이상"], unit: "대" },
    POT: { th: [1, 1000, 5000, 10000, 20000], lab: ["1~999", "1,000~4,999", "5,000~9,999", "10,000~19,999", "20,000 이상"], unit: "대" },
    ev: { th: [0, 100, 250, 500, 1000], lab: ["0 초과~100 미만", "100~249", "250~499", "500~999", "1,000 이상"], unit: "대/제공월" },
    pct: { th: [0, 0.10, 0.20, 0.35, 0.50], lab: ["10% 미만", "10~20% 미만", "20~35% 미만", "35~50% 미만", "50% 이상"], unit: "" },
  };
  const rgBinsOf = (m) => (m === "run" ? RG_BINS.run : m === "POT" ? RG_BINS.POT : ["NI", "RM", "MOD_M"].includes(m) ? RG_BINS.ev : RG_BINS.pct);
  function rgColor(m, v) {
    if (v === null || v === undefined || Number.isNaN(v)) return RG_GRAY;
    if (v === 0) return RG_ZERO;
    const th = rgBinsOf(m).th; let k = -1;
    th.forEach((t, i) => { if (i === 0 ? v > 0 && v >= t : v >= t) k = i; });
    return k < 0 ? RG_PAL[0] : RG_PAL[k];
  }
  const rgDark = (c) => c === RG_PAL[3] || c === RG_PAL[4];
  function rgShade(hex) {  // 호버: 밝은 칸은 어둡게, 어두운 칸은 밝게 (명도 변화)
    const n = parseInt(hex.slice(1), 16); const rgb = [n >> 16, (n >> 8) & 255, n & 255];
    const lum = (rgb[0] * 299 + rgb[1] * 587 + rgb[2] * 114) / 1000;
    const f = lum > 140 ? (x) => Math.round(x * 0.78) : (x) => Math.round(x + (255 - x) * 0.3);
    return "#" + rgb.map((x) => f(x).toString(16).padStart(2, "0")).join("");
  }
  const mkShort = (n) => String(n).replace(/\(주\)|\(유\)|주식회사/g, "").replace(/엘리베이터코리아|엘리베이터/g, "").trim() || n;
  // 원본 region 인덱스별 Map → 표준 시도 배열 + 시도 확인 필요
  function rgFold(m) {
    if (m === null || m === undefined) return null;
    const arr = RG.map(() => 0); let unk = 0;
    m.forEach((v, i) => { const k = RG_OF_IDX[+i]; if (k === undefined) unk += v; else arr[k] += v; });
    return { arr, unk, total: arr.reduce((a, b) => a + b, 0) + unk };
  }
  // 한 표준 시도에 원본 인덱스가 여럿이면 값을 합친다 (숫자 또는 Map). 하나라도 null(기간 자료 없음)이면 null
  function rgSum(k, f) {
    let out = 0, isMap = false, isNull = false;
    RG[k].src_idx.forEach((i) => {
      const v = f({ region: i });
      if (v === null || v === undefined) { isNull = true; return; }
      if (v instanceof Map) { if (!isMap) { out = new Map(); isMap = true; } v.forEach((n, key) => out.set(key, (out.get(key) || 0) + n)); }
      else out += v;
    });
    return isNull ? null : out;
  }
  const AGE_DIM = HAS_CYCLE ? "cycle_age" : "age";
  const OLD_IDX = ["15~17년", "18~20년", "21~24년", "25년 이상"].map((x) => DIMS[AGE_DIM].indexOf(x));
  const AGE_UNK = DIMS[AGE_DIM].indexOf("미상");
  const inApiM = (kind, months) => !!months && (kind === "MOD_M" ? IAPI_ON : API_ON) && months.some((i) => i >= API_FROM);
  const MK_FIRST = META.event_coverage && META.event_coverage.MOD_M ? ymIndex[META.event_coverage.MOD_M[0]] : undefined;

  function rgCompute(p) {
    const fm = focusMaker();
    const ev = (m) => rgFold(metricAgg(m, ["region"], ALLRG, p.cur));
    const d = { run: rgFold(metricAgg("run", ["region"], ALLRG)), NI: ev("NI"), RM: ev("RM"), MOD_M: ev("MOD_M"),
      POT: MC ? rgFold(metricAgg("POT", ["region"], ALLRG)) : null, fm };
    // 노후 비중 = 현 설치 주기 만 15년+ ÷ 연차 확인 가능한 운행 (연차 미상은 따로)
    const old = { num: RG.map(() => 0), den: RG.map(() => 0), unk: RG.map(() => 0), xNum: 0, xDen: 0, xUnk: 0 };
    agg(BASE, { flt: baseFlt(ALLRG), group: ["region", AGE_DIM] }).forEach((v, key) => {
      const [r, a] = key.split("|").map(Number); const k = RG_OF_IDX[r];
      if (a === AGE_UNK) { if (k === undefined) old.xUnk += v; else old.unk[k] += v; return; }
      const o = OLD_IDX.includes(a) ? v : 0;
      if (k === undefined) { old.xDen += v; old.xNum += o; } else { old.den[k] += v; old.num[k] += o; }
    });
    d.OLD = old;
    // 선택 제조사 점유율: 분자 = 선택 제조사, 분모 = 같은 시도·지표·기간·필터 전체(기타·미상 포함)
    const b = local.rgBasis || "run";
    const tot = d[b];
    const num = rgFold(metricAgg(b, ["region"], { region: null, maker: fm }, p.cur));
    d.MS = tot && num ? { num: num.arr, den: tot.arr, xNum: num.unk, xDen: tot.unk, basis: b } : null;
    // 툴팁 구성 기준: 지도 지표가 운행·NI·RM·M kit면 그 지표, 선택 제조사 점유율이면 그 기준, 노후·잠재는 운행
    const m = local.rgMetric || "run";
    d.tipBasis = ["run", "NI", "RM", "MOD_M"].includes(m) ? m : m === "MS" ? b : "run";
    const tm = metricAgg(d.tipBasis, ["region", "bseg", "maker"], { region: null, bseg: null }, p.cur);
    d.tip = RG.map(() => new Map());
    if (tm) tm.forEach((v, key) => { const [r, s, mk] = key.split("|"); const k = RG_OF_IDX[+r]; if (k === undefined) return;
      const t = d.tip[k]; t.set(`${s}|${mk}`, (t.get(`${s}|${mk}`) || 0) + v); t.set(`${s}|T`, (t.get(`${s}|T`) || 0) + v); });
    d.tipNull = tm === null;
    return d;
  }
  // 지도 지표의 시도 값: {v: 색칠 값, n: 표시 수(대수 또는 비율), num, den, st: ok|zero|na|held}
  function rgVal(d, m, k, p) {
    if (["run", "POT"].includes(m)) {
      if (!d[m]) return { v: null, n: null, st: "na" };
      const n = k === null ? d[m].unk : d[m].arr[k]; return { v: n, n, st: n ? "ok" : "zero" };
    }
    if (["NI", "RM", "MOD_M"].includes(m)) {
      if (!d[m]) return { v: null, n: null, st: "na" };
      const n = k === null ? d[m].unk : d[m].arr[k]; return { v: n / p.cur.length, n, st: n ? "ok" : "zero" };
    }
    if (m === "OLD") {
      const num = k === null ? d.OLD.xNum : d.OLD.num[k], den = k === null ? d.OLD.xDen : d.OLD.den[k], unk = k === null ? d.OLD.xUnk : d.OLD.unk[k];
      if (!den) return { v: null, n: null, num, den, unk, st: "calc" };
      return { v: num / den, n: num / den, num, den, unk, st: num ? "ok" : "zero" };
    }
    if (!d.MS) return { v: null, n: null, st: "na" };
    const num = k === null ? d.MS.xNum : d.MS.num[k], den = k === null ? d.MS.xDen : d.MS.den[k];
    if (!den) return { v: null, n: null, num, den, st: "calc" };
    if (den < RG_MIN) return { v: null, n: null, num, den, st: "held" };
    return { v: num / den, n: num / den, num, den, st: num ? "ok" : "zero" };
  }
  const RG_ST = { na: "자료 미제공", calc: "계산 불가 (분모 0)", held: `표본 ${RG_MIN}대 미만 · 비율 보류` };
  function rgFmt(m, x) {
    if (x.st === "na") return NA;
    if (x.st === "calc") return CALC_NA("분모가 0");
    if (x.st === "held") return `<span class="calc-na" title="${RG_ST.held}">보류</span>`;
    return ["OLD", "MS"].includes(m) ? fmtPct(x.n) : fmtNU(x.n, "대");
  }
  const rgFmtTxt = (m, x) => (x.st in RG_ST ? RG_ST[x.st] : ["OLD", "MS"].includes(m) ? fmtPctTxt(x.n) : Number(x.n).toLocaleString("ko-KR") + "대");
  const rgMetricLabel = (m, d) => (m === "MS" ? `${DIMS.maker[d.fm]} 점유율 · ${RG_BASIS.find((x) => x[0] === (local.rgBasis || "run"))[1]} 기준` : RG_METRICS.find((x) => x[0] === m)[1]);
  function rgBasisText(m, p) {
    if (m === "run") return `기준일 ${META.data_as_of || ""} 운행중`;
    if (m === "POT") return `기준일 ${META.data_as_of || ""} · ${POT_SCOPE} · 적격 수시 미관측 15~24년`;
    if (m === "OLD") return `기준일 운행중 · ${HAS_CYCLE ? "현 설치 주기(NI 최초설치일·RM 교체 설치일)" : "설치"} 기준 만 15년 이상 ÷ 연차 확인 가능 대수`;
    const b = m === "MS" ? local.rgBasis || "run" : m;
    if (b === "run") return `기준일 ${META.data_as_of || ""} 운행중 · 분모 = 시도 운행 전체`;
    return `${p.label} · 제공 ${p.cur.length}개월${m === "MS" ? " · 분모 = 시도 전체" : ""}`;
  }
  const rgProv = (m, p) => { const b = m === "MS" ? local.rgBasis || "run" : m; return ["NI", "RM", "MOD_M"].includes(b) && inApiM(b, p.cur); };

  // 툴팁: 세그먼트(APT·APT外·STO) 각 행 = 그 세그먼트 안 제조사 구성(Top 8 + 기타 + 미상). 세그먼트 선택은 강조만
  function rgSegMix(k, d) {
    const t = d.tip[k];
    const segs = SEG_ORDER.filter((b) => b !== SEG_CHK);
    const rows = segs.map((b) => {
      const tot = t.get(`${b}|T`) || 0;
      const mk = DIMS.maker.map((n, i) => ({ n, i, v: t.get(`${b}|${i}`) || 0 }));
      let body;
      if (d.tipNull) body = '<span class="na">자료 미제공</span>';
      else if (!tot) body = '<span class="na">0대</span>';
      else if (tot < RG_MIN) body = `<span class="calc-na">표본 ${RG_MIN}대 미만 · 비율 보류</span>`;
      else {
        const top = mk.filter((x) => x.v).sort((a, b2) => b2.v - a.v);
        const sel = S.maker !== null ? mk[S.maker] : null;
        const names = top.slice(0, 3); if (sel && !names.includes(sel)) names.push(sel);
        body = `<div class="rg-bar">${mk.filter((x) => x.v).map((x) => `<span style="width:${(x.v / tot) * 100}%;background:${mkColor(x.n)};${S.maker !== null && S.maker !== x.i ? "opacity:.35" : ""}"></span>`).join("")}</div>` +
          `<div class="rg-mk">${names.map((x) => `<span class="${S.maker === x.i ? "sel" : ""}"><i style="background:${mkColor(x.n)}"></i>${esc(mkShort(x.n))} ${((x.v / tot) * 100).toFixed(1)}%</span>`).join("")}</div>`;
      }
      return `<div class="rg-seg ${S.bseg === b ? "focus" : ""}"><div class="rg-seg-h"><b>${esc(DIMS.bseg[b])}</b><span>${d.tipNull ? "—" : fmtNU(tot, "대")}</span></div>${body}</div>`;
    }).join("");
    const chk = SEG_CHK >= 0 ? t.get(`${SEG_CHK}|T`) || 0 : 0;
    return rows + (SEG_CHK >= 0 && !d.tipNull ? `<div class="rg-tip-foot">세그먼트 확인 필요 ${fmtN(chk)}대 (시도 합계에는 포함)</div>` : "");
  }
  function rgTip(k, d, m, p) {
    const r = RG[k], x = rgVal(d, m, k, p);
    const basisName = RG_BASIS.find((z) => z[0] === d.tipBasis)[1];
    const extra = m === "OLD" && x.den !== undefined ? ` · ${fmtN(x.num)}/${fmtN(x.den)}대 · 연차 미상 ${fmtN(x.unk)}` :
      m === "MS" && x.den !== undefined ? ` · ${fmtN(x.num)}/${fmtN(x.den)}대` : ["NI", "RM", "MOD_M"].includes(m) && x.st !== "na" ? ` · 월평균 ${(x.v).toFixed(1)}대` : "";
    return `<div class="rg-tip"><div class="rg-tip-h"><b>${esc(r.name)}</b>${rgProv(m, p) ? ' <span class="sig-prov">잠정</span>' : ""}</div>
      <div class="rg-tip-v">${esc(rgMetricLabel(m, d))} <b>${rgFmtTxt(m, x)}</b>${extra}</div>
      <div class="rg-tip-b">${esc(rgBasisText(m, p))}</div>
      <div class="rg-tip-s">세그먼트별 ${basisName} 제조사 구성${["OLD", "POT"].includes(m) ? " (운행 제조사 구성)" : ""} · 분모 = 그 세그먼트 전체(기타·미상 포함)</div>
      ${rgSegMix(k, d)}<div class="rg-tip-foot">클릭하면 ${esc(r.key)} 상세</div></div>`;
  }

  function pageRegional(el) {
    if (!HAS_MAP) { pageSoon(el, "regional"); return; }
    const p = period();
    const m = local.rgMetric || "run";
    const d = rgCompute(p);
    const vals = RG.map((_, k) => rgVal(d, m, k, p));
    const unk = rgVal(d, m, null, p);
    const bins = rgBinsOf(m);
    const order = RG.map((_, k) => k).sort((a, b) => {
      const x = vals[a].v, y = vals[b].v; const nx = x === null || x === undefined || Number.isNaN(x), ny = y === null || y === undefined || Number.isNaN(y);
      if (nx !== ny) return nx ? 1 : -1; if (!nx && y !== x) return y - x; return a - b; });
    const rank = {}; order.forEach((k, i) => (rank[k] = vals[k].v === null || vals[k].v === undefined ? null : i + 1));
    const isCount = ["run", "NI", "RM", "MOD_M", "POT"].includes(m);
    const natCount = isCount && d[m] ? d[m].total : null;
    const natDirect = isCount ? metricAgg(m, [], ALLRG, p.cur) : null;
    const selK = S.region !== null ? RG_OF_IDX[S.region] : undefined;
    const prov = rgProv(m, p);
    const held = vals.filter((x) => x.st === "held").length;
    const topK = order[0];
    const unkCounts = [["운행", d.run], ["NI", d.NI], ["RM", d.RM], ["M kit", d.MOD_M], ["공통 잠재", d.POT]].map(([l, x]) => `${l} ${x ? fmtN(x.unk) : "—"}`).join(" · ");
    el.innerHTML = `
      <div class="kpis">
        ${kpi("지도 지표", `<span style="font-size:${m === "MS" ? 16 : 20}px">${esc(rgMetricLabel(m, d))}</span>`, "", esc(rgBasisText(m, p)))}
        ${kpi(isCount ? "전국 합계" : "전국 값", isCount ? fmtN(natCount) : rgFmt(m, rgValNat(d, m)), isCount ? "대" : "", `${RG.length}개 시도 + ${esc(RG_UNMAPPED)}${["NI", "RM", "MOD_M"].includes(m) ? ` · 제공 ${p.cur.length}개월` : ""}`)}
        ${kpi("1위 시도", topK !== undefined && rank[topK] ? esc(RG[topK].key) : NA, "", topK !== undefined && rank[topK] ? rgFmt(m, vals[topK]) : "")}
        ${kpi(esc(RG_UNMAPPED), fmtN(isCount ? (d[m] ? d[m].unk : null) : unk.den ?? null), "대", `지도 밖 · 전국 분모에 포함 · ${esc((RSTD.unmapped_labels || []).join(", ") || "원본 라벨 없음")}`)}
        ${m === "MS" ? kpi("비율 보류 시도", fmtN(held), "곳", `분모 ${RG_MIN}대 미만`) : ""}
      </div>
      <div class="card span-7"><div class="card-head"><div><h2>시도별 ${esc(rgMetricLabel(m, d))} ${demoTag}${prov ? ' <span class="sig-prov" title="당기에 API 수집 월 포함 · 추후 변경 가능">잠정</span>' : ""}</h2>
        <div class="desc">${esc(rgBasisText(m, p))} · 마우스를 올리면 세그먼트별 제조사 구성, 누르면 시도 상세 · ${HAS_SEG && S.bseg !== null ? `세그먼트 필터(${esc(DIMS.bseg[S.bseg])}) 적용` : "세그먼트 전체"}${S.region !== null ? ` · 전역 시도 선택(${esc(DIMS.region[S.region])})은 강조만` : ""}</div></div>
        <div class="tools">${S.region !== null && selK !== undefined ? `<button class="btn" data-rg="${selK}">선택 시도 상세</button>` : ""}</div></div>
        <div class="seg rg-metrics">${RG_METRICS.map(([k, l]) => `<button data-local="rgMetric|${k}" class="${m === k ? "on" : ""}">${l}</button>`).join("")}</div>
        ${m === "MS" ? `<div class="seg rg-metrics">${RG_BASIS.map(([k, l]) => `<button data-local="rgBasis|${k}" class="${(local.rgBasis || "run") === k ? "on" : ""}">${l} 기준</button>`).join("")}</div>
          <div class="note" style="margin-top:4px">${S.maker === null ? `제조사 필터가 비어 있어 기본 강조 제조사(${esc(DIMS.maker[d.fm])})를 보여 줍니다. 다른 제조사는 상단 '제조사·업체'에서 고르세요.` : `선택 제조사 ${esc(DIMS.maker[d.fm])}`}</div>` : ""}
        <div class="chart rg-map" id="rgMap" role="img" aria-label="시도별 ${esc(rgMetricLabel(m, d))} 지도"></div>
        <div class="rg-legend">${bins.lab.map((l, i) => `<span><i style="background:${RG_PAL[i]}"></i>${l}${i === 0 && bins.unit ? "" : ""}</span>`).join("")}
          <span><i style="background:${RG_ZERO};border:1px solid #D5DCE2"></i>0</span><span><i style="background:${RG_GRAY}"></i>${m === "MS" ? `미제공·계산 불가·${RG_MIN}대 미만 보류` : m === "OLD" ? "계산 불가" : "자료 미제공"}</span>
          ${bins.unit ? `<span class="u">단위 ${bins.unit}</span>` : ""}</div>
        <div class="note" id="rgCheck"></div>
        <div class="note">경계: Natural Earth 1:10m Admin 1 (Public Domain, <a href="https://www.naturalearthdata.com/about/terms-of-use/" target="_blank" rel="noopener">이용 조건</a>) · 2026-12 고정 사본 · 좌표 약 100m 단순화 · 전남광주는 광주·전남 경계를 합친 통합특별시(2026-07-01 출범) · 시도명은 현행 명칭으로 매핑 · 통계 시각화용이며 최신 고시 경계와 차이가 있을 수 있음</div></div>
      <div class="card span-5"><div class="card-head"><div><h2>시도 순위</h2><div class="desc">지도와 같은 값 · 내림차순, 동률은 시도 코드 순, 미제공은 마지막 · 행을 누르거나 Enter로 상세</div></div>
        <div class="tools"><button class="btn" id="rgCsvBtn" data-dl="rgAll">전 지표 CSV</button></div></div>
        <div class="table-wrap"><table class="data rg-rank" id="tRg"><thead><tr><th>순위</th><th class="l">시도</th><th>${esc(RG_METRICS.find((x) => x[0] === m)[1])}</th><th>${isCount ? "전국 비중" : "분자 / 분모"}</th></tr></thead><tbody>
        ${order.map((k) => `<tr class="clickable ${selK === k ? "focus" : ""}" data-rg="${k}" tabindex="0" aria-label="${esc(RG[k].name)} 상세 열기"><td>${rank[k] || "—"}</td><td class="l"><span class="swatch" style="background:${rgColor(m, vals[k].v)};border:1px solid #D5DCE2"></span>${esc(RG[k].key)}</td><td>${rgFmt(m, vals[k])}</td>
          <td>${isCount ? fmtPct(share(vals[k].n, natCount)) : vals[k].den !== undefined ? `${fmtN(vals[k].num)} / ${fmtN(vals[k].den)}` : NA}</td></tr>`).join("")}
        <tr class="total"><td></td><td class="l">${esc(RG_UNMAPPED)}</td><td>${isCount ? fmtN(unk.n) : unk.den !== undefined ? fmtN(unk.den) + "대" : NA}</td><td>${isCount ? fmtPct(share(unk.n, natCount)) : ""}</td></tr>
        </tbody></table></div>
        ${["NI", "RM", "MOD_M"].includes(m) ? `<div class="note">색 구간은 월평균(대/제공월), 표 값은 ${esc(p.label)} 합계 · 같은 지표의 시도별 제공월은 같음${m === "MOD_M" ? " · M kit 제조사 = 설치 제조사(키트 공급사는 확인 필요)" : ""}</div>` : ""}
        ${m === "OLD" ? `<div class="note">연차 미상(판정 불가 등)은 분모에서 빼고 상세 팝업에 따로 표시</div>` : ""}</div>
      <div class="card span-12"><h2>시도 표준 교차표 · ${esc(RG_UNMAPPED)} 진단</h2>
        <div class="desc">원본 시도 라벨(큐브 region 인덱스) → 표준 시도·코드·경계 키 · 정확 일치만 사용(부분 문자열 검색 안 함) · ${esc(RG_UNMAPPED)} = 매핑되지 않은 라벨, 지도 밖에서 집계하고 전국 분모에 포함 · 현재 ${esc(RG_UNMAPPED)}: ${unkCounts}</div>
        ${tableHtml("tRgStd", [{ key: "code", label: "코드", fmt: (v) => (v ? esc(v) : CHECK("공표 코드 확인 필요")) }, { key: "name", label: "표준 시도", left: true }, { key: "key", label: "약칭", left: true },
          { key: "src", label: "원본 라벨", left: true }, { key: "bk", label: "경계 키", left: true }, { key: "run", label: "운행(대)", fmt: fmtN },
          { key: "note", label: "비고", left: true, fmt: (v) => `<span style="color:#4A5763;white-space:normal;display:inline-block;max-width:420px">${esc(v)}</span>` }],
          RG.map((r, k) => ({ code: r.code, name: r.name, key: r.key, src: r.src_labels.join(", ") || "—", bk: r.boundary_keys.join(" + "), run: d.run ? d.run.arr[k] : null, note: r.note })))}
        <div class="note">경계 원천 ${esc(RSTD.boundary.name || "")} · ${esc(RSTD.boundary.repo || "")} @ ${esc(String(RSTD.boundary.commit || "").slice(0, 7))} · 원본 sha256 ${esc(String(RSTD.boundary.sha256_full_file || "").slice(0, 12))}… · 내장 파일 sha256 ${esc(String(RSTD.boundary.sha256_vendor_file || "").slice(0, 12))}… · ${esc(RSTD.boundary.processing || "")} · 라이선스 ${esc(RSTD.boundary.license || "")}</div></div>`;
    // 검산: 시도 합 + 시도 확인 필요 = 전국 (같은 조건으로 따로 집계한 값과 비교)
    const chk = [["운행", d.run, metricAgg("run", [], ALLRG)], ["NI", d.NI, metricAgg("NI", [], ALLRG, p.cur)], ["RM", d.RM, metricAgg("RM", [], ALLRG, p.cur)],
      ["M kit", d.MOD_M, metricAgg("MOD_M", [], ALLRG, p.cur)], ["공통 잠재", d.POT, MC ? metricAgg("POT", [], ALLRG) : null]].map(([l, x, t]) => {
      if (!x || t === null) return `${l} —`;
      const s = x.arr.reduce((a, b) => a + b, 0);
      return x.total === t ? `${l} ${fmtN(s)} + ${fmtN(x.unk)} = ${fmtN(t)} 일치` : `<span class="calc-na">${l} ${fmtN(s)} + ${fmtN(x.unk)} ≠ ${fmtN(t)}</span>`; });
    document.getElementById("rgCheck").innerHTML = `검산 (${RG.length}개 시도 + ${esc(RG_UNMAPPED)} = 전국): ${chk.join(" · ")}${isCount && natDirect !== null && natCount !== natDirect ? ' <span class="calc-na">지도 지표 불일치</span>' : ""}`;
    chart("rgMap", {
      tooltip: { trigger: "item", confine: true, enterable: false, backgroundColor: "#fff", borderColor: "#D5DCE2", padding: 10,
        extraCssText: "max-width:340px;white-space:normal;box-shadow:0 4px 14px rgba(0,0,0,.12)",
        formatter: (x) => (RG_KEY[x.name] === undefined ? "" : rgTip(RG_KEY[x.name], d, m, p)) },
      series: [{ type: "map", map: "KR_SIDO", roam: false, aspectScale: 0.82, layoutCenter: ["50%", "50%"], layoutSize: "96%", selectedMode: false,
        label: { show: true, fontSize: 10.5 },
        itemStyle: { borderColor: "#FFFFFF", borderWidth: 1 },
        emphasis: { label: { show: true, fontWeight: "bold" }, itemStyle: { borderColor: "#18232D", borderWidth: 2 } },
        data: RG.map((r, k) => { const c = rgColor(m, vals[k].v); return { name: r.key, value: vals[k].v,
          itemStyle: { areaColor: c, borderColor: selK === k ? "#D08C3C" : "#FFFFFF", borderWidth: selK === k ? 3 : 1 },
          label: Object.assign({ color: rgDark(c) ? "#FFFFFF" : "#18232D" }, RG_LABEL_OFFSET[r.key] ? { offset: RG_LABEL_OFFSET[r.key] } : {}),
          emphasis: { itemStyle: { areaColor: rgShade(c) }, label: { color: rgDark(rgShade(c)) || rgDark(c) ? "#FFFFFF" : "#18232D" } } }; }) }],
    }, (e) => { const k = RG_KEY[e.name]; if (k !== undefined) rgOpen(k, document.getElementById("rgMap")); });
    // CSV: 시도 × 전 지표 (지도 지표와 무관하게 같은 조건)
    const all = RG.map((r, k) => rgRow(d, k, p)).concat([rgRow(d, null, p)]);
    EXTRA_CSV.rgAll = { name: "regional_all_metrics", title: `Regional Analysis 시도별 지표 (${p.label} · 운행·노후·잠재는 기준일 ${META.data_as_of || ""})`, rows: all,
      cols: [{ label: "코드", key: "code" }, { label: "시도", key: "name" }, { label: "운행(대)", csv: (r) => csvNum(r.run) }, { label: "운행 전국 비중(%)", csv: (r) => csvPct(r.runSh) },
        { label: `NI(대) ${p.label}`, csv: (r) => csvNum(r.NI) }, { label: "RM(대)", csv: (r) => csvNum(r.RM) }, { label: "M kit(대)", csv: (r) => csvNum(r.MOD_M) },
        { label: "제공 월 수", csv: () => p.cur.length }, { label: "잠정(API 월 포함)", csv: () => (inApiM("NI", p.cur) ? "Y" : "N") },
        { label: "노후 15년+(대)", csv: (r) => csvNum(r.oldN) }, { label: "연차 확인 운행(대)", csv: (r) => csvNum(r.oldD) }, { label: "노후 비중(%)", csv: (r) => csvPct(r.old) }, { label: "연차 미상(대)", csv: (r) => csvNum(r.oldU) },
        { label: "공통 잠재 15~24년(대)", csv: (r) => csvNum(r.POT) },
        { label: `${DIMS.maker[d.fm]} 점유율 분자(${RG_BASIS.find((x) => x[0] === (local.rgBasis || "run"))[1]})`, csv: (r) => csvNum(r.msN) }, { label: "점유율 분모", csv: (r) => csvNum(r.msD) },
        { label: "점유율(%)", csv: (r) => (r.msSt === "held" ? `보류(${RG_MIN}대 미만)` : csvPct(r.ms)) }] };
    CSV = { name: "regional_rank", title: `시도 순위 · ${rgMetricLabel(m, d)} (${rgBasisText(m, p)})`, rows: order.map((k) => ({ k, rank: rank[k], x: vals[k] })).concat([{ k: null, rank: null, x: unk }]),
      cols: [{ label: "순위", csv: (r) => csvNum(r.rank) }, { label: "코드", csv: (r) => (r.k === null ? "" : RG[r.k].code || "확인 필요") }, { label: "시도", csv: (r) => (r.k === null ? RG_UNMAPPED : RG[r.k].name) },
        { label: isCount ? "대수" : "비율(%)", csv: (r) => (r.x.st in RG_ST ? RG_ST[r.x.st] : isCount ? r.x.n : csvPct(r.x.n)) },
        { label: isCount ? "전국 비중(%)" : "분자", csv: (r) => (isCount ? csvPct(share(r.x.n, natCount)) : csvNum(r.x.num)) },
        { label: isCount ? "제공 월 수" : "분모", csv: (r) => (isCount ? (["NI", "RM", "MOD_M"].includes(m) ? p.cur.length : "") : csvNum(r.x.den)) }] };
  }
  function rgValNat(d, m) {
    if (m === "OLD") { const n = d.OLD.num.reduce((a, b) => a + b, 0) + d.OLD.xNum, den = d.OLD.den.reduce((a, b) => a + b, 0) + d.OLD.xDen; return den ? { st: "ok", n: n / den } : { st: "calc" }; }
    if (!d.MS) return { st: "na" };
    const n = d.MS.num.reduce((a, b) => a + b, 0) + d.MS.xNum, den = d.MS.den.reduce((a, b) => a + b, 0) + d.MS.xDen; return den ? { st: "ok", n: n / den } : { st: "calc" };
  }
  function rgRow(d, k, p) {
    const pick = (x) => (x ? (k === null ? x.unk : x.arr[k]) : null);
    const ms = rgVal(d, "MS", k, p), od = rgVal(d, "OLD", k, p);
    return { code: k === null ? "" : RG[k].code || "확인 필요", name: k === null ? RG_UNMAPPED : RG[k].name, run: pick(d.run), runSh: share(pick(d.run), d.run ? d.run.total : null),
      NI: pick(d.NI), RM: pick(d.RM), MOD_M: pick(d.MOD_M), POT: pick(d.POT), oldN: od.num, oldD: od.den, oldU: od.unk, old: od.st === "calc" ? NaN : od.n,
      msN: ms.num ?? null, msD: ms.den ?? null, ms: ms.st === "calc" ? NaN : ms.n, msSt: ms.st };
  }

  // ---------- 시도 상세 팝업 ----------
  let rgOpener = null;
  function rgClose(restore) {
    const box = document.getElementById("rgModal"); if (!box) return;
    box.remove(); document.body.classList.remove("modal-open");
    if (restore && rgOpener && document.body.contains(rgOpener)) rgOpener.focus();
    rgOpener = null;
  }
  function rgOpen(k, opener) {
    rgClose(false);
    rgOpener = opener || document.activeElement;
    charts.forEach((c) => c.dispatchAction({ type: "hideTip" }));  // 터치로 연 경우 지도 툴팁이 팝업 위에 남지 않게
    const box = document.createElement("div");
    box.id = "rgModal"; box.className = "rg-modal";
    box.innerHTML = `<div class="rg-dialog" role="dialog" aria-modal="true" aria-labelledby="rgModalTitle" tabindex="-1">${rgDetail(k)}</div>`;
    document.body.appendChild(box); document.body.classList.add("modal-open");
    box.querySelector(".rg-close").focus();
  }
  function rgDetail(k) {
    const r = RG[k], p = period();
    const one = (f) => rgSum(k, f);
    // 2) 기준일 운행·전국 비중·노후·세그먼트
    const run = one((x) => agg(BASE, { flt: baseFlt(x) }));
    const runNat = agg(BASE, { flt: baseFlt(ALLRG) });
    const ages = one((x) => agg(BASE, { flt: baseFlt(x), group: [AGE_DIM] }));
    let oldN = 0, oldD = 0, oldU = 0; ages.forEach((v, a) => { if (+a === AGE_UNK) oldU += v; else { oldD += v; if (OLD_IDX.includes(+a)) oldN += v; } });
    const segs = HAS_SEG ? one((x) => agg(BASE, { flt: baseFlt(x), group: ["bseg"] })) : null;
    // 3) 연도별 실적 + 선택 기간 비교
    const KS = [["NI", "NI"], ["RM", "RM"], ["MOD_M", "M kit"]];
    const years = [...new Set(MONTHS.map((x) => +x.slice(0, 4)))];
    const yr = {};
    KS.forEach(([kk]) => {
      const byYm = one((x) => agg(EV, { flt: Object.assign(evFlt(), x), kind: [KIND[kk]], group: ["ym"] }));
      yr[kk] = years.map((y) => {
        const ms = MONTHS.map((mm, i) => [mm, i]).filter(([mm, i]) => +mm.slice(0, 4) === y && covered(KIND[kk], i)).map(([, i]) => i);
        if (!ms.length) return null;
        return { v: ms.reduce((a, i) => a + (byYm.get(i) || 0), 0), n: ms.length, part: ms.length < 12 || (kk === "MOD_M" && ms.includes(MK_FIRST)) };
      });
    });
    const cmpRows = rgCmpRows(k, p);
    // 4) 공통 잠재 15~24년 (NI 기반 / RM 기반) + 25년 이상 RM 전용
    let pot = null, over = null;
    if (MC) {
      pot = one((x) => agg(BASE, { flt: potFlt(Object.assign({ mclass: MC.POT }, x)), group: ["origin", POT_AGE] }));
      // 25년 이상 RM 전용 (potFlt는 경과연수 필터를 덮어쓰므로 구간별로 묶은 뒤 25년 이상만 꺼낸다)
      if (POT_V2) { over = 0; [MC.K, MC.OBS24].forEach((c) => { over += one((x) => agg(BASE, { flt: potFlt(Object.assign({ mclass: c }, x)), group: [POT_AGE] })).get(OVER_BAND) || 0; }); }
    }
    const potCell = (o, b) => (pot ? pot.get(`${o}|${b}`) || 0 : null);
    // 5) Service 업체 점유율 (분모 = 시도 운행 전체)
    const mt = one((x) => agg(BASE, { flt: baseFlt(x), group: ["maint"] }));
    const svc = DIMS.maint.map((n, i) => ({ n, i, v: mt.get(i) || 0 })).sort((a, b) => (["기타", "미상"].includes(a.n) - ["기타", "미상"].includes(b.n)) || b.v - a.v);
    const svcSum = svc.reduce((a, x) => a + x.v, 0);
    // 툴팁과 같은 세그먼트별 제조사 구성 (운행 기준)
    const dTip = { tip: [new Map()], tipNull: false };
    one((x) => agg(BASE, { flt: baseFlt(Object.assign({ bseg: null }, x)), group: ["bseg", "maker"] })).forEach((v, key) => {
      const [s] = key.split("|"); dTip.tip[0].set(key, v); dTip.tip[0].set(`${s}|T`, (dTip.tip[0].get(`${s}|T`) || 0) + v); });
    const mixHtml = rgSegMixWith(dTip);
    const filt = conditionText().split(" / ").filter((x) => !/^지역|^기간|^비교/.test(x)).filter((x) => !/: 전체$/.test(x));
    const anyProv = cmpRows.some((x) => x.prov);
    const link = (page, l) => `<button class="btn"${sigGo({ page, patch: { year: S.year, month: S.month, mode: S.mode, compare: S.compare, region: r.src_idx[0] } })}>${l}</button>`;
    const pctOr = (n, den) => (den === 0 ? CALC_NA("분모 0") : den < RG_MIN ? `<span class="calc-na" title="표본 ${RG_MIN}대 미만">보류</span>` : fmtPct(n / den));
    return `
      <div class="rg-dh"><div><h2 id="rgModalTitle">${esc(r.name)} <span class="rg-code">${r.code ? "코드 " + esc(r.code) : "코드 확인 필요"}</span></h2>
        <div class="desc">기준일 ${esc(META.data_as_of || "—")} · 실적 기간 ${esc(p.label)} vs ${esc(p.cmpLabel)} · 필터 ${filt.length ? esc(filt.join(" / ")) : "없음"}${r.src_labels.length > 1 ? ` · 원본 라벨 ${esc(r.src_labels.join("+"))} 합산` : ""}
          ${anyProv ? ` · <span class="sig-prov">잠정</span> ${esc(API_NOTE)}` : ""}</div></div>
        <button class="icon-btn rg-close" data-rgclose="1" aria-label="닫기">✕</button></div>
      <div class="rg-sec"><h3>기준일 운행 ${ASOF_BADGE}</h3>
        <div class="rg-kv"><div><span>운행 대수</span><b>${fmtNU(run, "대")}</b></div><div><span>전국 대비</span><b>${fmtPct(share(run, runNat))}</b><em>전국 ${fmtN(runNat)}대(${esc(RG_UNMAPPED)} 포함)</em></div>
          <div><span>노후 비중 15년+</span><b>${fmtPct(share(oldN, oldD))}</b><em>${fmtN(oldN)} / ${fmtN(oldD)}대 · 연차 미상 ${fmtN(oldU)}대</em></div>
          ${HAS_SEG ? SEG_ORDER.map((b) => `<div><span><i class="swatch" style="background:${SEG_COLORS[DIMS.bseg[b]] || "#999"}"></i>${esc(DIMS.bseg[b])}</span><b>${fmtNU(segs.get(b) || 0, "대")}</b><em>${fmtPct(share(segs.get(b) || 0, run))}</em></div>`).join("") : ""}</div>
        ${HAS_SEG ? `<div class="rg-mixwrap"><div class="rg-tip-s">세그먼트별 운행 제조사 구성 · 분모 = 그 세그먼트 전체(기타·미상 포함)</div>${mixHtml}</div>` : ""}</div>
      <div class="rg-sec"><h3>NI · RM · M kit 실적</h3>
        ${tableHtml("tRgCmp", [{ key: "l", label: "지표", left: true }, { key: "cur", label: esc(p.label), fmt: fmtN }, { key: "prv", label: esc(p.cmpLabel), fmt: (v, x) => (x.hold ? '<span class="sig-prov">보류</span>' : fmtN(v)) },
          { key: "diff", label: "차이(대)", fmt: (v) => (v === null ? NA : `<span class="${v > 0 ? "up" : v < 0 ? "down" : ""}">${v > 0 ? "+" : ""}${v.toLocaleString("ko-KR")}</span>`) },
          { key: "g", label: "변화율", fmt: fmtYoY }, { key: "prov", label: "상태", fmt: (v, x) => (x.hold ? "M kit 2019-03 부분 월 · 비교 보류" : v ? '<span class="sig-prov">잠정</span>' : "확정") }], cmpRows)}
        <div class="table-wrap"><table class="data rg-years"><thead><tr><th class="l">연도</th>${years.map((y) => `<th>${y}</th>`).join("")}</tr></thead><tbody>
          ${KS.map(([kk, l]) => `<tr><td class="l">${l}</td>${yr[kk].map((c) => `<td>${c === null ? NA : `${fmtN(c.v)}${c.part ? `<sup title="제공 ${c.n}개월${kk === "MOD_M" && c.part && c.n === 12 ? " · 첫 달 부분 월" : ""}">*</sup>` : ""}`}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
        <div class="note">*는 일부 월만 있는 연도(같은 연도 안 비교만 의미) · 0은 실적 0, —는 자료 미제공 · NI·RM은 설치월, M kit는 첫 적격 수시검사 관측월 · M kit 제조사 = 설치 제조사이며 키트 공급사는 확인 필요${API_ON ? ` · ${esc(API_NOTE)}` : ""}</div></div>
      <div class="rg-sec"><h3>RM·MOD 공통 잠재 15~24년 ${ASOF_BADGE}</h3>
        ${pot ? tableHtml("tRgPot", [{ key: "o", label: "기반", left: true }].concat(POT_BANDS.map((b, j) => ({ key: "b" + j, label: POT_LABELS[j], fmt: fmtN }))).concat([{ key: "t", label: "합계", fmt: fmtN }]),
          [["NI 기반 (최초설치일)", ORIGIN_NI], ["RM 기반 (교체 설치일)", ORIGIN_RM]].map(([l, o]) => { const row = { o: l }; let t = 0; POT_BANDS.forEach((b, j) => { row["b" + j] = potCell(o, b); t += row["b" + j]; }); row.t = t; return row; }),
          { total: (() => { const row = { o: "공통 잠재 합계" }; let t = 0; POT_BANDS.forEach((b, j) => { row["b" + j] = potCell(ORIGIN_NI, b) + potCell(ORIGIN_RM, b); t += row["b" + j]; }); row.t = t; return row; })() })
          + (over !== null ? `<div class="note">25년 이상 RM 전용 잠재(M kit·T kit 적용 추정) ${fmtNU(over, "대")} · 공통 잠재 합계에 넣지 않음</div>` : "")
          : `<div class="note">${CHECK("잠재 분류 자료 없음")}</div>`}</div>
      <div class="rg-sec"><h3>Service 유지관리 업체 ${ASOF_BADGE}</h3>
        ${run < RG_MIN ? `<div class="note"><span class="calc-na">운행 ${fmtN(run)}대 · 표본 ${RG_MIN}대 미만 · 비율 보류</span></div>` : ""}
        ${tableHtml("tRgSvc", [{ key: "n", label: "업체", left: true, fmt: (v) => `<span class="swatch" style="background:${mkColor(v)}"></span>${esc(v)}` }, { key: "v", label: "관리 대수", fmt: fmtN }, { key: "sh", label: "점유율", fmt: (v, x) => pctOr(x.v, run) }],
          svc.map((x) => ({ n: x.n, v: x.v, sh: null })), { total: { n: "합계", v: svcSum, sh: null } })}
        <div class="note">전국 Top ${DIMS.maint.length - 2} + 기타 + 미상 차원 재사용 · 분모 = 시도 운행 전체 · 검산 ${svcSum === run ? `합계 ${fmtN(svcSum)} = 운행 ${fmtN(run)} 일치` : `<span class="calc-na">합계 ${fmtN(svcSum)} ≠ 운행 ${fmtN(run)}</span>`} · 지역 업체 순위는 별도 정제 집계 필요</div></div>
      <div class="rg-sec"><h3>같은 시도·필터로 열기</h3><div class="rg-links">${link("ni", "NI Market")}${link("mod", "RM·MOD Market")}${link("segment", "Segment")}${link("competitor", "Competitor")}${link("service", "Service")}</div>
        <div class="note">링크는 이 시도를 전역 지역 필터로 걸고 해당 화면을 엽니다.</div></div>`;
  }
  function rgSegMixWith(dTip) { return rgSegMix(0, dTip); }
  // 선택 기간 vs 비교 기간 (Market Signals 지역 신호와 같은 evSum·잠정·M kit 2019-03 보류 규칙)
  function rgCmpRows(k, p) {
    return [["NI", "NI"], ["RM", "RM"], ["MOD_M", "M kit"]].map(([kk, l]) => {
      const cur = rgSum(k, (x) => evSum([KIND[kk]], p.cur, x));
      const hold = kk === "MOD_M" && MK_FIRST !== undefined && (p.cur.includes(MK_FIRST) || (p.cmp || []).includes(MK_FIRST));
      const prv = hold ? null : rgSum(k, (x) => evSum([KIND[kk]], p.cmp, x));
      const prov = inApiM(kk, p.cur) || inApiM(kk, p.cmp);
      return { key: kk, l, cur, prv, diff: cur === null || prv === null ? null : cur - prv, g: growth(cur, prv), prov, hold };
    });
  }

  // ---------- 페이지: Data Explorer (미연동) ----------
  const PLANNED_COLUMNS = [
    ["승강기고유번호", "문자형, 선행 0 보존 (0으로 시작 159,654행)"], ["승강기상태", "운행중·휴지·폐지"],
    ["제조업체", "표준화 매핑 후 표시"], ["유지관리업체", "미상 별도 표시"], ["시도 · 시군구", ""], ["건물용도(대) · 건물용도(소)", ""],
    ["승강기 종류 · 정격속도 · 운행층수 · 적재하중", "속도 단위는 원천 정의 확인 후 적용"], ["최초 설치일 · 설치일", "별도 필드로 관리"],
    ["검사결과이력조회코드", "설치·검사 결합 키 (검사 591행 미매칭)"], ["원천 기준일 · 수집 시각", ""],
  ];
  function pageExplorer(el) {
    el.innerHTML = `
      <div class="card span-12"><div class="empty">
        <div class="big">미연동 · 상세 레코드 탐색은 아직 연결되지 않았습니다</div>
        상세 레코드를 임의로 만들지 않습니다. ${IS_DEMO ? "V0.2에서 설치 현황 CSV(2026-06-30, 893,715행)를 정제해 연결합니다." : "V0.2는 집계 큐브만 연결했고, 정제 원본(data/processed)은 HTML에 넣지 않았습니다."}<br>
        연결 후 고유번호·건물명·제조사 검색, 열 정렬·필터, 페이지 이동, 선택 데이터 CSV 다운로드를 제공합니다.
      </div></div>
      <div class="card span-7"><h2>연결 예정 컬럼</h2><div class="desc">GPT 원본 검토 결과 기준 · 최종 매핑은 데이터 사전 확정 후</div>
        ${tableHtml("tPlan", [{ key: "c", label: "컬럼" }, { key: "d", label: "비고", fmt: (v) => `<span style="color:#4A5763">${esc(v)}</span>` }],
          PLANNED_COLUMNS.map(([c, d]) => ({ c, d })))}</div>
      <div class="card span-5"><h2>연결 조건</h2>
        <ul class="plain">
          <li>대용량 원천을 HTML에 통째로 넣지 않고, 필터된 부분 집합만 불러옵니다.</li>
          <li>개인정보·내부 자료 포함 여부를 확인한 뒤 표시 컬럼을 확정합니다.</li>
          <li>검사 이력은 설치 1대에 여러 행이 붙으므로 대수 집계와 분리합니다.</li>
        </ul></div>`;
    CSV = null;
  }

  // ---------- 페이지: Data Management ----------
  function pageDataMgmt(el) {
    const rows = META.sources.map((s) => ({ name: s.name, date: s.source_date, status: s.status, rows: s.rows, note: s.note }));
    const Qy = META.quality || null;
    const QL = [
      ["install_rows", "설치 CSV 행 수"], ["id_missing_rows", "승강기고유번호 결측 (대수 집계 제외)"], ["id_leading_zero_rows", "선행 0 고유번호 (문자열 보존)"],
      ["id_duplicate_rows", "고유번호 중복 행"], ["first_date_invalid", "최초설치일자 무효"], ["install_date_invalid", "설치일자 무효"],
      ["first_after_install", "최초설치일 > 설치일"], ["install_after_snapshot", "설치일 > 기준일"],
      ["base_units", "설치 기반 대수 (유효 ID, 프로젝트 범위)"], ["base_units_running", "운행중 대수 (프로젝트 범위)"],
      ["inspect_rows", "검사 CSV 행 수"], ["inspect_full_row_duplicates", "검사 전 컬럼 중복 행"], ["inspect_key_conflicts", "검사 키(조회코드·일자·종류·차수) 충돌 행"],
      ["inspect_linked_rows", "조회코드 결합 행"], ["inspect_unlinked_rows", "조회코드 미결합 행"], ["inspect_unlinked_codes", "미결합 조회코드 수 (대수로 환산 안 함)"],
      ["occasional_before_first_install_rows", "최초설치일 이전 수시검사 (이력 제외)"], ["occasional_after_as_of_rows", "기준일 이후 수시검사 (이력 제외)"],
      ["event_dedup_removed", "같은 승강기·같은 월·같은 유형 중복 제거"],
      ["scope_excluded_install_rows", "제품 범위 제외 설치 행 (에스컬레이터·무빙워크)"], ["scope_excluded_inspect_rows", "제외 제품에 연결된 검사 행"],
      ["running_units_all_products", "운행중 대수 · 전제품 (과거 대조값)"],
      ["inspect_blank_rows", "검사 CSV 전 열 공란 행 (제외)"], ["scope_excluded_inspect_rows_all_files", "제외 제품에 연결된 검사 행 · 전체 파일"],
      ["inspect_unlinked_rows_event_period", "조회코드 미결합 행 · 월별 실적 기간"], ["occasional_before_cycle_rows", "현 설치주기 이전 수시검사 (RM 교체 전 등, 이월 안 함)"],
      ["full_cycle_absence_proven_units", "설치주기 전체 수시 부재 입증 대수"],
      ["rm_install_day_occasional_rows_excluded", "RM 설치일 당일 수시검사 (교체 검사로 보고 MOD 흔적에서 제외)"],
      ["maker_unmapped_names", "제조사 매핑 없는 이름"], ["maint_unmapped_names", "유지관리업체 매핑 없는 이름"], ["btype_unmapped_rows", "건물용도 매핑 없는 행"],
      ["speed_missing_rows", "정격속도 결측 (미상)"], ["floors_non_integer_rows", "운행층수 비정수 행"],
    ].filter(([k]) => Qy && Qy[k] !== undefined).map(([k, l]) => ({ k: l, v: Qy[k] }));
    const AVL = Object.entries(META.availability || {}).map(([k, v]) => ({ k: { NI: "NI", RM: "RM", MOD_M: "MOD M kit", MOD_T: "MOD T kit", potential: "잠재 RM·MOD" }[k] || k, s: v.status, b: v.basis }));
    const H = META.history || null;
    const HF = H ? H.files.map((f) => ({ d: f.base_date, enc: f.encoding === "utf-8-sig" ? "UTF-8 BOM" : f.encoding.toUpperCase(), cols: f.columns,
      range: `${f.date_min} ~ ${f.date_max}`, rows: f.rows, blank: f.blank_rows, lr: f.linked_rows, ur: f.unlinked_rows, uc: f.unlinked_codes,
      bd: (f.boundary_days_without_rows || []).join(", ") })) : [];
    const MY = H ? Object.entries(H.mkit_first_observed.by_year).filter(([y]) => y < H.event_period[0].slice(0, 4))
      .map(([y, v]) => ({ y, nm: v.NI_moved, rmv: v.RM_moved, nn: v.NI_new, rn: v.RM_new })) : [];
    const DG = H ? [] : (META.diagnostics || []).map((d) => ({ ym: d.ym, units: d.units, codes: d.unlinked_codes, rows: d.rows }));
    el.innerHTML = `
      <div class="card span-12"><h2>데이터 출처와 상태</h2><div class="desc">${IS_DEMO ? "원본 검토 결과(참고) · 대시보드 수치는 아직 DEMO이며 아래 원천과 연결되지 않았습니다" : `${API_ON ? "설치 스냅샷 기준일" : "자료 기준일"} ${esc(META.data_as_of)}${API_ON ? ` · 설치 API 수집 성공 ${esc(META.last_success_at || "—")} (${esc(API_NOTE)})` : ""} · 검사 이력 ${esc((META.coverage && META.coverage.inspection || []).join("~"))} · 행 수는 원본 실측`}</div>
        ${tableHtml("tSrc", [
          { key: "name", label: "데이터" }, { key: "date", label: "원천 기준일", fmt: (v) => (v ? esc(v) : NA) },
          { key: "status", label: "상태", fmt: (v) => `<span class="status-pill ${/미연동/.test(v) ? "warn" : "ok"}">${esc(v)}</span>` },
          { key: "rows", label: "행 수(실측)", fmt: fmtN }, { key: "note", label: "비고", fmt: (v) => `<span style="color:#4A5763">${esc(v || "")}</span>` },
        ], rows)}</div>
      ${AVL.length ? `<div class="card span-6"><h2>지표별 가용 상태</h2><div class="desc">"확인 필요" 지표는 0으로 표시하지 않습니다</div>
        ${tableHtml("tAvail", [{ key: "k", label: "지표", left: true }, { key: "s", label: "상태", fmt: (v) => `<span class="status-pill ${v === "확정" ? "ok" : "warn"}">${esc(v)}</span>` },
          { key: "b", label: "근거", left: true, fmt: (v) => `<span style="color:#4A5763;white-space:normal;display:inline-block;max-width:340px">${esc(v || "")}</span>` }], AVL)}</div>` : ""}
      ${DG.length ? `<div class="card span-6"><h2>판정 불가 진단 (T kit 후보)</h2><div class="desc">NI 중 검사일 당시 만 25년 이상 · 그날까지 수시검사 미관측 · 정밀 누적 회차 미확인인 월별 고유 대수. 시장 실적에 더하지 않음</div>
        ${tableHtml("tDiag", [{ key: "ym", label: "월", left: true }, { key: "units", label: "진단 대수", fmt: fmtN }, { key: "codes", label: "미결합 조회코드", fmt: fmtN }, { key: "rows", label: "대응 검사 행", fmt: fmtN }], DG)}</div>` : ""}
      ${H ? `<div class="card span-6"><h2>M kit 최초 관측월 검증 계열</h2><div class="desc">운행중 만 15~24년 코호트 · 2026 상반기 첫 관측 기준(12-14까지의 월별 규칙)과 2018년 이후 첫 관측의 차이 · 이동 = 과거 파일로 앞당겨진 대수, 신규 = 과거 파일에서만 관측 · 2026-12-15부터 월별 실적은 2018년 이후 첫 관측 기준</div>
        ${tableHtml("tMkY", [{ key: "y", label: "최초 관측 연도", left: true }, { key: "nm", label: "NI 이동", fmt: fmtN }, { key: "rmv", label: "RM 이동", fmt: fmtN },
          { key: "nn", label: "NI 신규", fmt: fmtN }, { key: "rn", label: "RM 신규", fmt: fmtN }], MY,
          { total: { y: "합계", nm: MY.reduce((a, r) => a + r.nm, 0), rmv: MY.reduce((a, r) => a + r.rmv, 0), nn: MY.reduce((a, r) => a + r.nn, 0), rn: MY.reduce((a, r) => a + r.rn, 0) } })}</div>
      <div class="card span-12"><h2>검사 원본 파일별 검증</h2><div class="desc">공란 행 제외 · 결합 상대 = 제품 범위 적용 전 전국 설치 스냅샷 · 경계 무관측일은 품질 정보이며 파일 누락이나 검사 부재로 단정하지 않음</div>
        ${tableHtml("tHist", [{ key: "d", label: "기준일", left: true }, { key: "enc", label: "인코딩" }, { key: "cols", label: "열", fmt: fmtN }, { key: "range", label: "실제 검사일" },
          { key: "rows", label: "실제 행", fmt: fmtN }, { key: "blank", label: "공란 제외", fmt: fmtN }, { key: "lr", label: "결합 행", fmt: fmtN },
          { key: "ur", label: "미결합 행", fmt: fmtN }, { key: "uc", label: "미결합 코드", fmt: fmtN }, { key: "bd", label: "경계 무관측일", left: true }], HF,
          { total: { d: "합계", rows: HF.reduce((a, r) => a + r.rows, 0), blank: HF.reduce((a, r) => a + r.blank, 0), lr: HF.reduce((a, r) => a + r.lr, 0), ur: HF.reduce((a, r) => a + r.ur, 0) } })}</div>` : ""}
      ${QL.length ? `<div class="card span-12"><h2>품질 확인 항목 (파이프라인 실측)</h2>
        ${tableHtml("tQual", [{ key: "k", label: "항목", left: true }, { key: "v", label: "값", fmt: fmtN }], QL)}</div>` : `
      <div class="card span-6"><h2>수집 이력</h2>
        <div class="empty"><div class="big">수집 이력 없음</div>자동 수집은 V0.7에서 연결합니다. 마지막 시도 시각과 성공 시각을 따로 기록합니다.</div></div>`}`;
    CSV = { name: "data_sources", title: "데이터 출처와 상태", rows,
      cols: [{ label: "데이터", key: "name" }, { label: "원천 기준일", key: "date" }, { label: "상태", key: "status" }, { label: "행 수", key: "rows" }, { label: "비고", key: "note" }] };
  }

  function pageSoon(el, id) {
    const info = {
      segment: ["Segment Analysis는 V0.6에서 구현합니다", ["건물용도·주택/비주택·정격속도·운행층수·적재하중별 시장", "STO 잠재시장 사용자 지정 조건 (예: 6층 이하, 60m/min 이하, 근린생활·업무·판매)", "조건별 시장 규모와 제조사별 점유율"]],
      regional: ["Regional Analysis는 V0.6에서 구현합니다", ["시도·시군구별 설치 대수, 시장 규모, 제조사 점유율, 노후 대수", "무료 재배포 가능한 행정구역 GeoJSON + ECharts 지도 (유료 지도 API 미사용)", "지도와 순위 표 전환"]],
    }[id];
    el.innerHTML = `<div class="card span-12"><div class="empty"><div class="big">준비 중 · ${info[0]}</div>V0.1 범위는 Overview·NI·MOD·Service·Competitor·Data Explorer입니다.</div>
      <ul class="plain" style="max-width:640px;margin:0 auto 20px">${info[1].map((t) => `<li>${esc(t)}</li>`).join("")}</ul>
      <div class="note" style="text-align:center">지금 적용된 필터는 다른 화면으로 이동해도 유지됩니다.</div></div>`;
    CSV = null;
  }

  // ---------- 렌더링 ----------
  const RENDER = { overview: pageOverview, ni: pageNi, mod: pageMod, service: pageService, competitor: pageCompetitor,
    explorer: pageExplorer, datamgmt: pageDataMgmt, segment: pageSegment, regional: pageRegional, signals: pageSignals };

  function render() {
    rgClose(false);
    charts.splice(0).forEach((c) => c.dispose());
    const pg = PAGES.find((x) => x[0] === S.page) || PAGES[0];
    document.getElementById("pageTitle").textContent = pg[1];
    const snapOnly = pg[0] === "service";
    document.getElementById("pageSub").textContent = `${pg[2]} · ${snapOnly ? "기간 필터 미적용 (기준일 스냅샷)" : period().label}`;
    renderNav(); renderFilters(); renderChips();
    const el = document.getElementById("page");
    CSV = null;
    RENDER[pg[0]](el);
    document.getElementById("btnCsv").disabled = !CSV;
    document.getElementById("btnCsv").title = CSV ? "현재 화면의 표를 현재 필터 조건으로 내려받습니다" : "이 화면에는 내려받을 데이터가 없습니다";
  }

  function setState(patch) {
    Object.assign(S, patch);
    render();
  }

  // ---------- 이벤트 ----------
  document.addEventListener("change", (e) => {
    if (e.target.dataset && e.target.dataset.sim) { local["sim" + e.target.dataset.sim.toUpperCase()] = e.target.value; render(); return; }
    const k = e.target.dataset && e.target.dataset.key;
    if (!k) return;
    const v = e.target.value;
    let val;
    if (["year", "month"].includes(k)) val = +v;
    else if (["mode", "compare"].includes(k)) val = v;
    else val = v === "" ? null : +v;
    setState({ [k]: val });
  });
  document.addEventListener("click", (e) => {
    if (e.target.classList && e.target.classList.contains("rg-modal")) { rgClose(true); return; }
    const t = e.target.closest("[data-rgclose],[data-rg],[data-go],[data-clear],[data-sort],[data-spec],[data-niyear],[data-nidrill],[data-dl],[data-modseg],[data-potorigin],[data-btview],[data-local],[data-kindtog],tr[data-click],#btnReset,#btnCsv,nav a,#menuToggle");
    if (!t) return;
    if (t.dataset.rgclose) { rgClose(true); return; }
    if (t.dataset.rg !== undefined) { rgOpen(+t.dataset.rg, t); return; }
    if (t.matches("nav a")) { e.preventDefault(); location.hash = t.dataset.page; document.getElementById("sidebar").classList.remove("open"); return; }
    if (t.id === "menuToggle") { document.getElementById("sidebar").classList.toggle("open"); return; }
    if (t.id === "btnReset") { const page = S.page; S = Object.assign({}, DEFAULT, { page }); local.sort = {}; render(); return; }
    if (t.id === "btnCsv") { downloadCsv(null); return; }
    if (t.dataset.go) { const g = JSON.parse(t.dataset.go); setState(Object.assign({ page: g.page }, g.patch || {})); if (location.hash.slice(1) !== g.page) location.hash = g.page; window.scrollTo(0, 0); return; }
    if (t.dataset.clear) { setState({ [t.dataset.clear]: null }); return; }
    if (t.dataset.spec) { local.niSpec = t.dataset.spec; render(); return; }
    if (t.dataset.niyear) { local.niYear = t.dataset.niyear; render(); return; }
    if (t.dataset.nidrill) { local.niDrill = t.dataset.nidrill; render(); return; }
    if (t.dataset.dl) { downloadCsv(EXTRA_CSV[t.dataset.dl]); return; }
    if (t.dataset.modseg) { local.modSeg = t.dataset.modseg; render(); return; }
    if (t.dataset.potorigin) { local.potOrigin = t.dataset.potorigin; render(); return; }
    if (t.dataset.btview) { local.btView = t.dataset.btview; render(); return; }
    if (t.dataset.local) { const [k, v] = t.dataset.local.split("|"); local[k] = v; render(); return; }
    if (t.dataset.kindtog) { const [k, v] = t.dataset.kindtog.split("|"); const on = kindSel(k); const nx = on.includes(v) ? on.filter((x) => x !== v) : on.concat([v]);
      if (nx.length) { local[k] = ["NI", "RM", "MK"].filter((x) => nx.includes(x)).join(","); render(); } return; }
    if (t.dataset.sort) {
      const [id, key] = t.dataset.sort.split("|"); const cur = local.sort[id];
      local.sort[id] = cur && cur.key === key ? { key, asc: !cur.asc } : { key, asc: false }; render(); return;
    }
    if (t.dataset.click) { const patch = JSON.parse(t.dataset.click); if (patch.maker !== undefined && patch.maker === S.maker) patch.maker = null; setState(patch); }
  });
  // V0.9 지역 팝업: Escape로 닫고 포커스 복귀, 순위표 행은 Enter·Space로 열기, 팝업 안 Tab 순환
  document.addEventListener("keydown", (e) => {
    const box = document.getElementById("rgModal");
    if (box && e.key === "Escape") { e.preventDefault(); rgClose(true); return; }
    if (box && e.key === "Tab") {
      const f = [...box.querySelectorAll("button,[href],[tabindex]:not([tabindex='-1'])")].filter((x) => !x.disabled);
      if (f.length) { const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); } }
      return;
    }
    const t = e.target.closest && e.target.closest("tr[data-rg]");
    if (t && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); rgOpen(+t.dataset.rg, t); }
  });
  window.addEventListener("hashchange", () => {
    const id = location.hash.slice(1);
    if (RENDER[id] && id !== S.page) setState({ page: id });
  });

  renderFreshness();
  initUpdater();
  const initial = location.hash.slice(1);
  if (RENDER[initial]) S.page = initial;
  render();
  // 검수용 노출 (화면 동작에는 사용하지 않음)
  window.__EMI = { get state() { return S; }, agg, EV, BASE, period, setState, get csv() { return CSV; }, signals: computeSignals, signalFacts, regional: { RG, MIN: RG_MIN, PAL: RG_PAL, ZERO: RG_ZERO, GRAY: RG_GRAY, compute: rgCompute, val: rgVal, color: rgColor, cmpRows: rgCmpRows, detail: rgDetail, open: rgOpen, close: rgClose } };
})();
