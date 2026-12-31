// SPDX-License-Identifier: AGPL-3.0-or-later
// 조건으로 골라내기
import { plain, display, parseDate, parseNumber, fromSerial } from './value.js';
import { KEY_OPTS, normKey } from './text.js';
import { valueCell } from './tools.js';

/** [표시 이름, 입력 칸 수] */
export const OPS = { has: ['포함', 1], not: ['포함하지 않음', 1], start: ['(으)로 시작', 1], end: ['(으)로 끝남', 1], eq: ['같음', 1], ne: ['같지 않음', 1], ge: ['이상(부터)', 1], le: ['이하(까지)', 1], gt: ['초과(뒤)', 1], lt: ['미만(앞)', 1], between: ['사이', 2], in: ['명단에 있음', 'list'], nin: ['명단에 없음', 'list'], blank: ['빈칸', 0], filled: ['빈칸 아님', 0] };
const num = v => { if (typeof v === 'number') return v; if (typeof v !== 'string') return null; const t = v.trim(); return parseDate(t) ?? parseNumber(t.replace(/원$/, '')); };
const low = s => String(s ?? '').trim().toLowerCase();
export const toList = s => String(s ?? '').split(/[\n\t]|,(?!\d{3}(?!\d))/).map(x => x.trim()).filter(Boolean);

/** 조건 하나를 셀 → 참/거짓 함수로. 잘못된 조건은 오류를 던진다 */
export function condition({ op, a, b }, loose = false) {
  const need = x => { const n = typeof x === 'number' ? x : num(String(x ?? '')); if (n == null) throw new Error('크기를 비교할 값에는 숫자나 날짜(예: 2024-03-05)를 넣으세요'); return n; };
  const none = x => x?.v == null || (typeof x.v === 'string' && !x.v.trim()), key = v => normKey({ v }, { ...KEY_OPTS, corp: true }), text = x => loose ? key(plain(x)) : low(plain(x));
  if (op === 'blank') return none; if (op === 'filled') return x => !none(x);
  if (['has', 'not', 'eq', 'ne', 'start', 'end'].includes(op) && !low(a)) throw new Error('찾을 값을 넣으세요');
  if (op === 'has' || op === 'not') { const k = loose ? key(a) : low(a), f = x => !none(x) && (text(x).includes(k) || (!loose && low(display(x)).includes(k))); return op === 'has' ? f : x => !f(x); }
  if (op === 'start' || op === 'end') { const k = loose ? key(a) : low(a), m = op === 'start' ? 'startsWith' : 'endsWith'; return x => !none(x) && (text(x)[m](k) || (!loose && low(display(x))[m](k))); }
  if (op === 'eq' || op === 'ne') { const n = num(String(a)), k = loose ? key(a) : low(a), f = x => !none(x) && ((n != null && typeof x.v === 'number' && Math.abs(x.v - n) < 1e-9 * Math.max(1, Math.abs(n))) || text(x) === k || low(display(x)) === low(a)); return op === 'eq' ? f : x => !f(x); }
  if (op === 'in' || op === 'nin') { const l = toList(a); if (!l.length) throw new Error('명단을 넣으세요'); const set = new Set(l.map(x => loose ? key(x) : low(x))), f = x => !none(x) && (set.has(text(x)) || (!loose && set.has(low(display(x))))); return op === 'in' ? f : x => !none(x) && !f(x); }
  if (op === 'month') return x => { const n = num(x?.v); return n != null && n > 366 && fromSerial(n).getUTCMonth() + 1 === +a; };
  const cmp = f => x => { const n = num(x?.v); return n != null && f(n); };
  if (op === 'between') { let p = need(a), q = need(b); if (p > q) [p, q] = [q, p]; return cmp(n => n >= p && n <= q); }
  const k = need(a); return cmp({ ge: n => n >= k, le: n => n <= k, gt: n => n > k, lt: n => n < k }[op]);
}
/** 조건에 맞는 행 번호 */
export function filterRows(t, conds, { any = false, loose = false } = {}) {
  const l = conds.map(x => ({ c: x.c, f: condition(x, loose) })); if (!l.length) return [];
  return t.rows.filter(r => any ? l.some(x => x.f(t.cell(r, x.c))) : l.every(x => x.f(t.cell(r, x.c))));
}
export const pickRows = (t, rows) => [t.headers.map(h => ({ v: h.name })), ...rows.map(r => t.headers.map(h => valueCell(t.cell(r, h.c))))];
