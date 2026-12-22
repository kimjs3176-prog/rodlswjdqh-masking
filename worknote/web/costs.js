// SPDX-License-Identifier: AGPL-3.0-or-later
// 용역 산출내역서의 셈법. 화면(costpage.js)과 떨어진 순수 함수만 둔다. 엑셀로 만들 때의 수식(worknote/sheets.py)과 같은 규칙이다.
// 근거: 국가계약법 시행규칙 제8조(일반관리비율·이윤율의 상한, 2026. 12. 10. 시행본), 엔지니어링사업대가의 기준 제9조·제10조(2026. 11. 20. 고시)
(function () {
'use strict';
const LAW = '국가계약법 시행규칙 제8조';
const ANNEX = '계약예규 「예정가격작성기준」 별표5';
// 2026년 학술연구용역 인건비 기준단가(월). 한 달 22일, 참여율 50% 기준이라 참여율이 다르면 그만큼 늘리거나 줄인다. 새해에 고쳐 적는다
const WAGES = { year: 2026, rows: [['연구보조원', 1939429], ['책임', 3783728], ['보조원', 1454621], ['연구원', 2901312]] };
const wageOf = (name) => (WAGES.rows.find(([k]) => String(name).includes(k)) || [0, 0])[1];
const LABOR = { key: 'labor', name: '인건비', heads: ['월 단가(원)', '인원', '개월', '참여율(%)'], units: ['명', '개월'], measure: '명' };
const COST = { key: 'cost', name: '경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], measure: '식' };
const ADMIN = { key: 'admin', name: '일반관리비', base: ['labor', 'cost'], rate: 6, max: 6, why: '(인건비 + 경비) × 비율' };
const PROFIT = { key: 'profit', name: '이윤', base: ['labor', 'cost', 'admin'], rate: 10, max: 10, why: '(인건비 + 경비 + 일반관리비) × 비율' };
const TYPES = {
  research: { name: '학술연구용역', basis: `${LAW}: 일반관리비 6% 이내, 이윤 10% 이내`, wages: true,
    groups: [{ ...LABOR, share: 0.7 }, { ...COST, share: 0.3 }], adds: [ADMIN, PROFIT],
    rows: { labor: [['책임연구원', 1, 6, 50], ['연구원', 1, 6, 100], ['연구보조원', 1, 6, 100]], cost: [['여비'], ['유인물비'], ['회의비'], ['전산처리비']] } },
  event: { name: '행사 운영 용역', basis: `인건비는 학술연구용역 기준 준용. ${LAW}: 일반관리비 8% 이내(행사 관리), 이윤 10% 이내`, wages: true, last: true,
    groups: [{ ...LABOR, share: 0.16 }, { ...COST, name: '직접사업비', share: 0.84 }],
    adds: [{ ...ADMIN, rate: 8, max: 8, why: '(인건비 + 직접사업비) × 비율' }, { ...PROFIT, why: '(인건비 + 직접사업비 + 일반관리비) × 비율' }],
    rows: { labor: [['책임연구원', 1, 6, 10], ['연구원', 1, 6, 12]], cost: [['디자인(현수막, 배너, 포디움 등)'], ['연출물 제작·설치'], ['영상물 제작'], ['자료집 및 기념품'], ['운영인력(사회자, 보조인력)']] } },
  film: { name: '영상 제작 용역', basis: `인건비는 학술연구용역 기준 준용. ${LAW}: 일반관리비 6% 이내, 이윤 10% 이내`, wages: true, last: true,
    groups: [{ ...LABOR, share: 0.48 }, { ...COST, share: 0.52 }], adds: [ADMIN, PROFIT],
    rows: { labor: [['책임연구원(기획·연출 총괄)', 1, 1, 50], ['연구원(촬영)', 1, 1, 50]], cost: [['후반작업-디자인(모션그래픽)'], ['후반작업-가편집'], ['후반작업-종합편집'], ['음원(배경음악·효과음)'], ['성우 내레이션']] } },
  service: { name: '일반용역', basis: `${LAW}: 일반관리비는 용역 종류별 상한, 이윤 10% 이내(재료비 제외)`,
    groups: [{ key: 'material', name: '재료비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], measure: '식', share: 0.2 },
      { key: 'labor', name: '노무비', heads: ['노임 단가(원)', '인원', '일·개월', '투입률(%)'], units: ['명', ''], measure: '명', share: 0.55 },
      { key: 'cost', name: '경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], measure: '식', share: 0.25 }],
    adds: [{ key: 'admin', name: '일반관리비', base: ['material', 'labor', 'cost'], rate: 6, max: 6, why: '(재료비 + 노무비 + 경비) × 비율' },
      { key: 'profit', name: '이윤', base: ['labor', 'cost', 'admin'], rate: 10, max: 10, why: '(노무비 + 경비 + 일반관리비) × 비율' }],
    rows: { material: [['소모품']], labor: [['보통인부', 1, 20, 100]], cost: [['보험료'], ['여비']] } },
  engineering: { name: '엔지니어링(실비정액가산)', basis: '엔지니어링사업대가의 기준 제9조·제10조: 제경비 110~120%, 기술료 20~40%',
    groups: [{ key: 'labor', name: '직접인건비', heads: ['노임 단가(원/일)', '인원', '일수', '투입률(%)'], units: ['명', '일'], measure: '명', share: 0.85 },
      { key: 'cost', name: '직접경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], measure: '식', share: 0.15 }],
    adds: [{ key: 'overhead', name: '제경비', base: ['labor'], rate: 110, min: 110, max: 120, why: '직접인건비 × 비율' },
      { key: 'fee', name: '기술료', base: ['labor', 'overhead'], rate: 20, min: 20, max: 40, why: '(직접인건비 + 제경비) × 비율' }],
    rows: { labor: [['특급기술자', 1, 10, 100], ['고급기술자', 1, 10, 100]], cost: [['여비'], ['인쇄비']] } },
};
// 일반용역의 종류마다 다른 일반관리비 상한 (제8조제1항제12호~제17호)
const SERVICES = [['기타 용역', 6], ['시설물 관리·경비·청소', 9], ['행사 관리·사업 지원', 8], ['장비 유지·보수', 10], ['여행·숙박·운송·보험', 5], ['폐기물 처리·재활용', 10]];
const CUTS = [1, 10, 100, 1000, 10000, 100000];

const number = (v) => { const n = parseFloat(String(v ?? '').replace(/[,\s]/g, '')); return Number.isFinite(n) && n >= 0 ? n : 0; };
const blankRow = (name = '', qty = 1, dur = 1, pct = 100) => ({ name, unit: '', qty: String(qty), dur: String(dur), pct: String(pct), note: '', measure: '' });
const blank = (type) => ({ type, title: '', period: '', dept: '', service: 0, vat: true, half: !!TYPES[type].wages, last: !!TYPES[type].last, cut: TYPES[type].last ? 10000 : 1000, rates: {},
  rows: Object.fromEntries(TYPES[type].groups.map((g) => [g.key, TYPES[type].rows[g.key].map((r) => blankRow(...r))])) });
// 원 미만은 버린다. 소수 곱셈의 찌꺼기(6,992,999.9999)는 먼저 다듬는다 (엑셀의 ROUNDDOWN(ROUND(x, 4), 0) 과 같다)
const won = (x) => Math.floor(Math.round(x * 1e4) / 1e4);
// half: 단가가 참여율 50% 기준 (참여율 50%면 단가 그대로)
const perOf = (r, half) => number(r.qty) * number(r.dur) * number(r.pct) / (half ? 50 : 100);
const amount = (r, half) => won(number(r.unit) * number(r.qty) * number(r.dur) * number(r.pct) / (half ? 50 : 100));
const halfIn = (m, key) => !!(m.half && TYPES[m.type].wages && key === 'labor');
const limitOf = (m, a) => (m.type === 'service' && a.key === 'admin' ? (SERVICES[m.service] || SERVICES[0])[1] : a.max);

function calc(m) {
  const T = TYPES[m.type], sum = {};
  const groups = T.groups.map((g) => { const amounts = (m.rows[g.key] || []).map((r) => amount(r, halfIn(m, g.key))); sum[g.key] = amounts.reduce((a, b) => a + b, 0); return { ...g, amounts, sum: sum[g.key] }; });
  const adds = T.adds.map((a) => {
    const max = limitOf(m, a), given = m.rates[a.key], rate = given == null || String(given).trim() === '' ? (a.key === 'admin' ? max : a.rate) : number(given);
    sum[a.key] = won(a.base.reduce((s, k) => s + sum[k], 0) * rate / 100);
    return { ...a, rate, max, amount: sum[a.key], warn: rate > max ? `상한 ${max}%를 넘었습니다` : a.min && rate < a.min ? `하한 ${a.min}%보다 낮습니다` : '' };
  });
  const total = Object.values(sum).reduce((a, b) => a + b, 0), cut = CUTS.includes(+m.cut) ? +m.cut : 1;
  if (m.last) {                                  // 부가세까지 더한 뒤 마지막에 버린다
    const vat = m.vat ? Math.floor(total / 10) : 0, full = total + vat, grand = Math.floor(full / cut) * cut;
    return { groups, adds, total, cut, trimmed: full - grand, supply: total, vat, full, grand };
  }
  const supply = Math.floor(total / cut) * cut, vat = m.vat ? Math.floor(supply / 10) : 0;
  return { groups, adds, total, cut, trimmed: total - supply, supply, vat, full: supply + vat, grand: supply + vat };
}

// '5천만', '1억 2천만', '3.5억', '50,000,000원' → 원
function parseWon(text) {
  let t = String(text ?? '').replace(/[,\s원₩]/g, '');
  if (/^\d+(\.\d+)?$/.test(t)) return Math.floor(+t);
  if (!/^[\d.천백십만억조]+$/.test(t) || !/\d/.test(t)) return 0;
  let all = 0;
  for (const [unit, size] of [['조', 1e12], ['억', 1e8], ['만', 1e4], ['', 1]]) {
    let part = t;
    if (unit) { const at = t.indexOf(unit); if (at < 0) continue; part = t.slice(0, at); t = t.slice(at + 1); }
    let n = 0;
    part = part.replace(/(\d+(?:\.\d+)?)?([천백십])/g, (_, d, u) => { n += (d ? +d : 1) * { 천: 1000, 백: 100, 십: 10 }[u]; return ''; });
    if (part && !Number.isFinite(+part)) return 0;
    all += Math.round((n + (part ? +part : 0)) * size);
  }
  return all;
}

// 경비 세목이 보통 차지하는 몫. 이름에 든 말로 찾고 없으면 12
const WEIGHTS = [[/설문|조사/, 30], [/위탁|외주/, 30], [/종합\s?편집|종편/, 25], [/영상/, 22], [/여비|출장/, 24], [/가편집/, 20], [/디자인|모션/, 18], [/기념품|자료집/, 17], [/인력|사회자|진행|강사|출연/, 17], [/연출|무대|설치|현수막|시스템/, 15],
  [/자문|전문가|활용/, 18], [/임차|대관|장소/, 16], [/유인물|인쇄|보고서/, 14], [/재료|시약|부품/, 20], [/회의|간담/, 9], [/전산|분석|소프트웨어/, 11], [/음원|음악/, 7], [/성우|내레이션|나레이션|녹음/, 5], [/교통|통신|우편/, 5], [/보험/, 4], [/소모품|사무용품|도서|자료/, 6]];
const weightOf = (name) => (WEIGHTS.find(([re]) => re.test(name)) || [0, 12])[1];
const RANKS = [[/책임|기술사|특급|수석|총괄/, 10], [/고급|선임/, 8], [/중급/, 7], [/초급/, 5.5], [/보조|보통|단순/, 4.5]];
const rankOf = (name) => (RANKS.find(([re]) => re.test(name)) || [0, 7])[1];
// 사람이 적을 법한 단가: 앞 두 자리만 남긴다 (1,929,739 → 1,900,000). 천 원보다 잘게는 나누지 않는다
const tidy = (n) => { if (n < 1000) return Math.floor(n); const step = Math.max(1000, 10 ** (Math.floor(Math.log10(n)) - 1)); return Math.floor(n / step) * step; };

// 총액에 맞춰 채운다. 총액을 넘지 않는 가장 가까운 값이다.
//  인건비: 기준단가(또는 적어 둔 단가)를 그대로 쓰고 참여율로 맞춘다. 단가를 모르는 줄만 등급에 따라 단가를 매긴다.
//  경비: 세목마다 보통 차지하는 몫대로 나눠 딱 떨어지는 금액으로 적고, 남는 차이는 가장 큰 세목 하나에서 맞춘다. 적어 둔 경비는 그대로 둔다.
function fit(m, target, keepLabor) {
  const goal = parseWon(target);
  if (!goal) return { error: '총액을 적어 주세요. 예: 50,000,000 또는 5천만' };
  const T = TYPES[m.type], cut = CUTS.includes(+m.cut) ? +m.cut : 1, full = (s) => s + (m.vat ? Math.floor(s / 10) : 0);
  const largestSum = (limit) => { let s = Math.floor(m.vat ? limit * 10 / 11 : limit); while (full(s + 1) <= limit) s++; while (s > 0 && full(s) > limit) s--; return s; };
  let low, top;                                  // 비용의 합이 이 사이면 총액이 맞는다
  if (m.last) {
    const want = Math.floor(goal / cut) * cut;
    top = largestSum(want + cut - 1); low = want ? largestSum(want - 1) + 1 : 0;
  } else { low = Math.floor(largestSum(goal) / cut) * cut; top = low + cut - 1; }
  if (low <= 0) return { error: '총액이 단수 정리 단위보다 작습니다.' };
  const out = { ...m, rows: Object.fromEntries(Object.entries(m.rows).map(([k, rows]) => [k, rows.map((r) => ({ ...r }))])) };
  const total = () => calc(out).total, notes = [];
  const all = T.groups.flatMap((g) => out.rows[g.key].map((r) => ({ r, g, labor: g.key === 'labor', half: halfIn(m, g.key) }))).filter((c) => perOf(c.r, c.half) > 0);
  if (!all.length) return { error: '단가를 채울 줄이 없습니다. 인원과 기간을 적은 줄을 만들어 주세요.' };
  // 앞서 자동으로 채운 값과, 줄마다 똑같이 나눈 값(예전 방식)은 사람이 적은 것으로 치지 않는다
  for (const g of T.groups) {
    const mine = all.filter((c) => c.g === g), sums = mine.map((c) => amount(c.r, c.half));
    const even = mine.length > 1 && sums[0] > 0 && Math.max(...sums) - Math.min(...sums) < 100;
    for (const c of mine) c.typed = number(c.r.unit) > 0 && c.r.unit !== c.r.auto && !even;
  }
  const labor = all.filter((c) => c.labor), costs = all.filter((c) => !c.labor);
  const fixedLabor = keepLabor && labor.some((c) => number(c.r.unit)), blank = costs.filter((c) => !c.typed);
  let live = blank.length ? blank : costs;       // 모두 적혀 있으면 적힌 몫대로 고친다
  for (const c of live) c.weight = c.typed ? amount(c.r, c.half) : weightOf(c.r.name);
  for (const c of live) c.r.unit = '0';
  if (!fixedLabor) {
    for (const c of labor) { const known = c.half ? wageOf(c.r.name) : 0; c.price = c.typed ? number(c.r.unit) : known; c.r.unit = String(c.price); c.pct = number(c.r.pct); }
    // 덧붙는 비용까지 셈한 뒤 인건비에 돌아갈 몫
    const probe = { ...out, rows: Object.fromEntries(T.groups.map((g) => [g.key, out.rows[g.key].length ? [{ ...blankRow('x'), pct: halfIn(m, g.key) ? '50' : '100', unit: String(g.share * 1e9) }] : []])) };
    const got = calc(probe), base = T.groups.reduce((s, g) => s + (out.rows[g.key].length ? g.share * 1e9 : 0), 0);
    const share = T.groups.find((g) => g.key === 'labor').share * 1e9 / base, pool = low * base / got.total * (costs.length ? share : 1);
    const known = labor.filter((c) => c.price), unknown = labor.filter((c) => !c.price);
    const units = unknown.reduce((s, c) => s + rankOf(c.r.name) * perOf(c.r, c.half), 0), wages = known.reduce((s, c) => s + c.price * perOf(c.r, c.half), 0);
    const part = !known.length ? 1 : !unknown.length ? 0 : 0.5;
    for (const c of unknown) { c.r.unit = String(tidy(pool * part / units * rankOf(c.r.name))); c.r.auto = c.r.unit; }
    if (known.length) {
      const k = pool * (1 - part) / wages;
      for (const c of known) { c.r.pct = String(Math.min(100, Math.max(1, Math.round(c.pct * k)))); if (!c.typed) c.r.auto = c.r.unit; }
      if (known.every((c) => c.r.pct === '100') && k > 1.05) notes.push('인건비가 참여율 100%에 닿아 나머지가 경비로 갔습니다. 인원이나 개월을 늘리면 인건비 몫이 커집니다.');
      if (known.every((c) => c.r.pct === '1')) notes.push('총액에 견줘 인원이 많아 참여율이 1%까지 내려갔습니다. 인원이나 개월을 줄여 보세요.');
    }
  }
  const over = () => (total() > top ? { error: fixedLabor || !labor.length ? '적어 둔 금액만으로 총액을 넘습니다. ‘적어 둔 인건비는 그대로’를 끄거나 인원·기간·적어 둔 경비를 줄여 주세요.' : '적어 둔 인원과 기간, 경비가 총액에 견줘 많습니다. 줄여서 다시 채워 주세요.' } : null);
  if (over()) return over();
  if (live.length) {
    const spread = (k, round) => { for (const c of live) c.r.unit = String(round(c.weight * k / perOf(c.r, c.half))); };
    const climb = (round) => { let k = 0, step = goal; for (let i = 0; i < 100; i++) { spread(k + step, round); if (total() <= top) k += step; else step /= 2; } spread(k, round); };
    climb(Math.floor);
    for (const c of live) c.r.unit = String(tidy(number(c.r.unit)));
  } else live = labor;
  // 남은 차이: 큰 세목부터, 되도록 큰 단위로
  const order = [...live].sort((a, b) => amount(b.r, b.half) - amount(a.r, a.half) || b.weight - a.weight);
  for (const step of [10000, 1000, 100, 10, 1]) {
    for (const c of step > 1 ? order.slice(0, 1) : order) {
      if (total() >= low) break;
      const from = number(c.r.unit);
      let a = 0, b = Math.ceil((top - total()) / (perOf(c.r, c.half) * step)) + 1;
      while (a < b) { const mid = Math.floor((a + b + 1) / 2); c.r.unit = String(from + mid * step); if (total() <= top) a = mid; else b = mid - 1; }
      c.r.unit = String(from + a * step);
    }
  }
  for (const c of live) c.r.auto = c.r.unit;
  const result = calc(out);
  return { model: out, result, goal, left: goal - result.grand, notes };
}
// 복사해 한글·엑셀에 붙일 표
function table(m) {
  const T = TYPES[m.type], c = calc(m), f = (n) => n.toLocaleString('ko-KR'), rows = [['구분', '세목', '산출 근거', '금액(원)']];
  T.groups.forEach((g, i) => {
    m.rows[g.key].forEach((r, n) => {
      if (!r.name.trim() && !c.groups[i].amounts[n]) return;
      const why = [`${f(number(r.unit))}원`, ...[r.qty, r.dur].map((v, k) => (number(v) !== 1 || g.units[k] === '명' ? `${number(v)}${g.units[k]}` : '')), halfIn(m, g.key) ? (number(r.pct) !== 50 ? `(참여율 ${number(r.pct)}% ÷ 50%)` : '참여율 50%') : number(r.pct) !== 100 ? `${number(r.pct)}%` : ''].filter(Boolean).join(' × ');
      rows.push([g.name, r.name.trim(), c.groups[i].amounts[n] ? why : '', f(c.groups[i].amounts[n])]);
    });
    rows.push([`${g.name} 소계`, '', '', f(c.groups[i].sum)]);
  });
  for (const a of c.adds) rows.push([a.name, '', a.why.replace('비율', `${a.rate}%`), f(a.amount)]);
  rows.push(['합계', '', '', f(c.total)]);
  const trim = c.trimmed ? [['단수 정리', '', `${f(c.cut)}원 미만 버림`, `-${f(c.trimmed)}`]] : [];
  if (m.last) { if (m.vat) rows.push(['부가가치세', '', '합계 × 10%', f(c.vat)]); rows.push(...trim); }
  else { rows.push(...trim); if (m.vat) rows.push(['공급가액', '', '', f(c.supply)], ['부가가치세', '', '공급가액 × 10%', f(c.vat)]); }
  rows.push(['총액', '', '', f(c.grand)]);
  return rows;
}
const api = { WAGES, ANNEX, wageOf, TYPES, SERVICES, CUTS, blank, blankRow, number, amount, calc, parseWon, fit, table };
if (typeof window !== 'undefined') window.Costs = api;
if (typeof module !== 'undefined') module.exports = api;
})();
