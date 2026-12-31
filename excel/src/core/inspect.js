// SPDX-License-Identifier: AGPL-3.0-or-later
// 자료 점검: 표에서 실수로 보이는 칸을 찾는다. 고치지는 않고 위치만 알려 준다.
import { Err, isDateFmt, parseDate, parseNumber, plain } from './value.js';
import { normKey } from './text.js';

export const KINDS = { error: '계산 오류', biz: '사업자번호 확인 필요', mixed: '형식이 다른 값', date: '날짜로 읽을 수 없음', textnum: '글자로 저장된 숫자', dup: '번호 중복', blank: '빈칸', space: '앞뒤·중복 공백', email: '이메일 형식 오류' };
/** 사업자등록번호 검증 숫자 확인 */
export function validBiz(s) {
  const d = String(s).replace(/[\s-]/g, ''); if (!/^\d{10}$/.test(d)) return false;
  const w = [1, 3, 7, 1, 3, 7, 1, 3, 5]; let t = 0; w.forEach((x, i) => { t += x * d[i]; }); t += Math.floor(d[8] * 5 / 10);
  return (10 - t % 10) % 10 === +d[9];
}
export function inspect(t) {
  const out = [];
  for (const h of t.headers) {
    const cells = t.rows.map(r => [r, t.cell(r, h.c)]), full = cells.filter(([, x]) => x?.v != null && x.v !== ''), hit = {}, add = (k, r) => (hit[k] ||= []).push(r);
    if (!full.length) continue;
    const isNum = x => typeof x.v === 'number' && !isDateFmt(x.s?.numFmt), isDay = x => typeof x.v === 'number' && isDateFmt(x.s?.numFmt), txt = x => typeof x.v === 'string';
    const share = f => full.filter(([, x]) => f(x)).length / full.length;
    const numeric = share(x => isNum(x) || (txt(x) && parseNumber(x.v) != null)), dated = share(x => isDay(x) || (txt(x) && parseDate(x.v) != null)), biz = /사업자.*번호/.test(h.name), id = biz || /번호|코드|사번|학번|\bid\b/i.test(h.name);
    if (full.length < cells.length && full.length / cells.length >= 0.5) for (const [r, x] of cells) if (x?.v == null || x.v === '') add('blank', r);
    for (const [r, x] of full) {
      if (x.v instanceof Err) { add('error', r); continue; }
      if (txt(x) && x.v !== x.v.trim().replace(/ {2,}/g, ' ')) add('space', r);
      if (biz) { if (!validBiz(plain(x))) add('biz', r); }
      else if (dated >= 0.7) { if (!isDay(x) && !(txt(x) && parseDate(x.v) != null)) add('date', r); }
      else if (!id && numeric >= 0.7 && txt(x)) add(parseNumber(x.v) != null ? 'textnum' : 'mixed', r);
      if (/이메일|e-?mail/i.test(h.name) && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(plain(x).trim())) add('email', r);
    }
    if (id) { const m = new Map(); for (const [r, x] of full) { const k = normKey(x); if (k) (m.get(k) || m.set(k, []).get(k)).push(r); } const dup = [...m.values()].filter(l => l.length > 1).flat(); if (dup.length && dup.length <= full.length * 0.5) hit.dup = dup.sort((a, b) => a - b); }
    for (const k of Object.keys(hit)) out.push({ kind: k, c: h.c, name: h.name, rows: hit[k] });
  }
  const order = Object.keys(KINDS);
  return out.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind) || a.c - b.c);
}
