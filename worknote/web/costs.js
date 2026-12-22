// SPDX-License-Identifier: AGPL-3.0-or-later
// 용역 산출내역서의 셈법. 화면(costpage.js)과 떨어진 순수 함수만 둔다. 엑셀로 만들 때의 수식(worknote/sheets.py)과 같은 규칙이다.
// 근거: 국가계약법 시행규칙 제8조(일반관리비율·이윤율의 상한, 2026. 12. 10. 시행본), 엔지니어링사업대가의 기준 제9조·제10조(2026. 11. 20. 고시)
(function () {
'use strict';
const LAW = '국가계약법 시행규칙 제8조';
const TYPES = {
  research: { name: '학술연구용역', basis: `${LAW}: 일반관리비 6% 이내, 이윤 10% 이내`, tax: '',
    groups: [{ key: 'labor', name: '인건비', heads: ['월 단가(원)', '인원', '개월', '참여율(%)'], units: ['명', '개월'], share: 0.7 },
      { key: 'cost', name: '경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], share: 0.3 }],
    adds: [{ key: 'admin', name: '일반관리비', base: ['labor', 'cost'], rate: 6, max: 6, why: '(인건비 + 경비) × 비율' },
      { key: 'profit', name: '이윤', base: ['labor', 'cost', 'admin'], rate: 10, max: 10, why: '(인건비 + 경비 + 일반관리비) × 비율' }],
    rows: { labor: [['책임연구원', 1, 6, 50], ['연구원', 1, 6, 100], ['연구보조원', 1, 6, 100]], cost: [['여비'], ['유인물비'], ['회의비'], ['전산처리비']] } },
  service: { name: '일반용역', basis: `${LAW}: 일반관리비는 용역 종류별 상한, 이윤 10% 이내(재료비 제외)`,
    groups: [{ key: 'material', name: '재료비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], share: 0.2 },
      { key: 'labor', name: '노무비', heads: ['노임 단가(원)', '인원', '일·개월', '투입률(%)'], units: ['명', ''], share: 0.55 },
      { key: 'cost', name: '경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], share: 0.25 }],
    adds: [{ key: 'admin', name: '일반관리비', base: ['material', 'labor', 'cost'], rate: 6, max: 6, why: '(재료비 + 노무비 + 경비) × 비율' },
      { key: 'profit', name: '이윤', base: ['labor', 'cost', 'admin'], rate: 10, max: 10, why: '(노무비 + 경비 + 일반관리비) × 비율' }],
    rows: { material: [['소모품']], labor: [['보통인부', 1, 20, 100]], cost: [['보험료'], ['여비']] } },
  engineering: { name: '엔지니어링(실비정액가산)', basis: '엔지니어링사업대가의 기준 제9조·제10조: 제경비 110~120%, 기술료 20~40%',
    groups: [{ key: 'labor', name: '직접인건비', heads: ['노임 단가(원/일)', '인원', '일수', '투입률(%)'], units: ['명', '일'], share: 0.85 },
      { key: 'cost', name: '직접경비', heads: ['단가(원)', '수량', '횟수', '비율(%)'], units: ['', '회'], share: 0.15 }],
    adds: [{ key: 'overhead', name: '제경비', base: ['labor'], rate: 110, min: 110, max: 120, why: '직접인건비 × 비율' },
      { key: 'fee', name: '기술료', base: ['labor', 'overhead'], rate: 20, min: 20, max: 40, why: '(직접인건비 + 제경비) × 비율' }],
    rows: { labor: [['특급기술자', 1, 10, 100], ['고급기술자', 1, 10, 100]], cost: [['여비'], ['인쇄비']] } },
};
// 일반용역의 종류마다 다른 일반관리비 상한 (제8조제1항제12호~제17호)
const SERVICES = [['기타 용역', 6], ['시설물 관리·경비·청소', 9], ['행사 관리·사업 지원', 8], ['장비 유지·보수', 10], ['여행·숙박·운송·보험', 5], ['폐기물 처리·재활용', 10]];
const CUTS = [1, 10, 100, 1000, 10000];

const number = (v) => { const n = parseFloat(String(v ?? '').replace(/[,\s]/g, '')); return Number.isFinite(n) && n >= 0 ? n : 0; };
const blankRow = (name = '', qty = 1, dur = 1, pct = 100) => ({ name, unit: '', qty: String(qty), dur: String(dur), pct: String(pct), note: '' });
const blank = (type) => ({ type, title: '', period: '', dept: '', service: 0, vat: true, cut: 1000, rates: {},
  rows: Object.fromEntries(TYPES[type].groups.map((g) => [g.key, TYPES[type].rows[g.key].map((r) => blankRow(...r))])) });
// 원 미만은 버린다. 소수 곱셈의 찌꺼기(6,992,999.9999)는 먼저 다듬는다 (엑셀의 ROUNDDOWN(ROUND(x, 4), 0) 과 같다)
const won = (x) => Math.floor(Math.round(x * 1e4) / 1e4);
const amount = (r) => won(number(r.unit) * number(r.qty) * number(r.dur) * number(r.pct) / 100);
const limitOf = (m, a) => (m.type === 'service' && a.key === 'admin' ? (SERVICES[m.service] || SERVICES[0])[1] : a.max);

function calc(m) {
  const T = TYPES[m.type], sum = {};
  const groups = T.groups.map((g) => { const amounts = (m.rows[g.key] || []).map(amount); sum[g.key] = amounts.reduce((a, b) => a + b, 0); return { ...g, amounts, sum: sum[g.key] }; });
  const adds = T.adds.map((a) => {
    const max = limitOf(m, a), given = m.rates[a.key], rate = given == null || String(given).trim() === '' ? (a.key === 'admin' ? max : a.rate) : number(given);
    sum[a.key] = won(a.base.reduce((s, k) => s + sum[k], 0) * rate / 100);
    return { ...a, rate, max, amount: sum[a.key], warn: rate > max ? `상한 ${max}%를 넘었습니다` : a.min && rate < a.min ? `하한 ${a.min}%보다 낮습니다` : '' };
  });
  const total = Object.values(sum).reduce((a, b) => a + b, 0), cut = CUTS.includes(+m.cut) ? +m.cut : 1;
  const supply = Math.floor(total / cut) * cut, vat = m.vat ? Math.floor(supply / 10) : 0;
  return { groups, adds, total, cut, trimmed: total - supply, supply, vat, grand: supply + vat };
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

// 총액에 맞춰 단가를 채운다. 인원·기간·비율은 그대로 두고, 지금 적힌 금액의 비율(없으면 흔한 비율)대로 나눈다. 총액을 넘지 않는 가장 가까운 값
function fit(m, target, keepLabor) {
  const goal = parseWon(target);
  if (!goal) return { error: '총액을 적어 주세요. 예: 50,000,000 또는 5천만' };
  const T = TYPES[m.type], cut = CUTS.includes(+m.cut) ? +m.cut : 1;
  let supply = Math.floor((m.vat ? goal * 10 / 11 : goal) / cut) * cut;
  const full = (s) => s + (m.vat ? Math.floor(s / 10) : 0);
  while (full(supply + cut) <= goal) supply += cut;
  while (supply > 0 && full(supply) > goal) supply -= cut;
  if (supply <= 0) return { error: '총액이 단수 정리 단위보다 작습니다.' };
  const top = supply + cut - 1;
  const out = { ...m, rows: Object.fromEntries(Object.entries(m.rows).map(([k, rows]) => [k, rows.map((r) => ({ ...r }))])) };
  const cells = T.groups.flatMap((g) => out.rows[g.key].map((r) => ({ r, group: g, labor: g.key === 'labor', per: number(r.qty) * number(r.dur) * number(r.pct) / 100, now: amount(r) })))
    .filter((c) => c.per > 0 && !(keepLabor && c.labor && c.now));
  if (!cells.length) return { error: '단가를 채울 줄이 없습니다. 인원과 기간을 적은 줄을 만들어 주세요.' };
  const filled = cells.some((c) => c.now);
  for (const c of cells) c.weight = filled ? c.now : c.group.share / cells.filter((x) => x.group === c.group).length;
  const live = cells.filter((c) => c.weight), total = () => calc(out).total;
  const scale = (k) => { for (const c of live) c.r.unit = String(Math.floor(c.weight * k / c.per)); };
  const largest = (low, high, ok) => { while (low < high) { const mid = Math.floor((low + high + 1) / 2); if (ok(mid)) low = mid; else high = mid - 1; } return low; };
  scale(0);
  if (total() > top) return { error: '적어 둔 인건비만으로 총액을 넘습니다. ‘적어 둔 인건비 단가는 그대로’를 끄거나 인원·기간을 줄여 주세요.' };
  let k = 0, step = goal / Math.min(...live.map((c) => c.weight));
  for (let i = 0; i < 90; i++) { scale(k + step); if (total() <= top) k += step; else step /= 2; }
  scale(k);
  // 남은 차이는 조금씩 움직이는 줄부터 1원 단위로 메운다
  for (const c of [...live].sort((a, b) => a.labor - b.labor || a.per - b.per)) {
    if (total() >= supply) break;
    const from = number(c.r.unit), room = Math.ceil((top - total()) / c.per) + 1;
    const best = largest(0, room, (n) => { c.r.unit = String(from + n); return total() <= top; });
    c.r.unit = String(from + best);
  }
  const result = calc(out);
  return { model: out, result, goal, left: goal - result.grand };
}
// 복사해 한글·엑셀에 붙일 표
function table(m) {
  const T = TYPES[m.type], c = calc(m), f = (n) => n.toLocaleString('ko-KR'), rows = [['구분', '세목', '산출 근거', '금액(원)']];
  T.groups.forEach((g, i) => {
    m.rows[g.key].forEach((r, n) => {
      if (!r.name.trim() && !c.groups[i].amounts[n]) return;
      const why = [`${f(number(r.unit))}원`, ...[r.qty, r.dur].map((v, k) => (number(v) !== 1 || g.units[k] === '명' ? `${number(v)}${g.units[k]}` : '')), number(r.pct) !== 100 ? `${number(r.pct)}%` : ''].filter(Boolean).join(' × ');
      rows.push([g.name, r.name.trim(), c.groups[i].amounts[n] ? why : '', f(c.groups[i].amounts[n])]);
    });
    rows.push([`${g.name} 소계`, '', '', f(c.groups[i].sum)]);
  });
  for (const a of c.adds) rows.push([a.name, '', a.why.replace('비율', `${a.rate}%`), f(a.amount)]);
  rows.push(['합계', '', '', f(c.total)]);
  if (c.trimmed) rows.push(['단수 정리', '', `${f(c.cut)}원 미만 버림`, `-${f(c.trimmed)}`]);
  if (m.vat) rows.push(['공급가액', '', '', f(c.supply)], ['부가가치세', '', '공급가액 × 10%', f(c.vat)]);
  rows.push(['총액', '', '', f(c.grand)]);
  return rows;
}
const api = { TYPES, SERVICES, CUTS, blank, blankRow, number, amount, calc, parseWon, fit, table };
if (typeof window !== 'undefined') window.Costs = api;
if (typeof module !== 'undefined') module.exports = api;
})();
