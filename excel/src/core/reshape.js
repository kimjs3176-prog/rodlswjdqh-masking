// SPDX-License-Identifier: AGPL-3.0-or-later
// 표 모양 바꾸기. 모두 새 표(rows)를 돌려주고 원본은 그대로 둔다.
import { plain } from './value.js';
import { numOf, clean15, fmtOnly, valueCell } from './tools.js';

const LIMIT_R = 1048576, LIMIT_C = 16384, full = x => x?.v != null && x.v !== '';
const text = x => plain(x).trim(), head = v => ({ v });
const fit = rows => { if (rows.length > LIMIT_R || rows.some(r => r.length > LIMIT_C)) throw new Error('결과가 엑셀 한 시트에 들어가지 않습니다'); return rows; };

/** 가로로 펼친 열(1월, 2월, …)을 세로로 */
export function unpivot(t, keep, { name = '항목', value = '값', blanks = false } = {}) {
  const k = t.headers.filter(h => keep.includes(h.c)), rest = t.headers.filter(h => !keep.includes(h.c)), out = [[...k.map(h => head(h.name)), head(name), head(value)]];
  if (!rest.length) throw new Error('세로로 내릴 열이 없습니다. 그대로 둘 열을 줄이세요');
  for (const r of t.rows) for (const h of rest) { const x = t.cell(r, h.c); if (blanks || full(x)) out.push([...k.map(q => valueCell(t.cell(r, q.c))), head(h.name), valueCell(x)]); }
  return { rows: fit(out), bad: 0 };
}
/** 세로 자료를 가로로. how: sum 합계 · first 첫 값 · join 이어 쓰기 · count 건수 */
export function pivot(t, by, across, val, how = 'sum') {
  const cols = new Map(), m = new Map(); let bad = 0;
  for (const r of t.rows) {
    const p = by.map(c => t.cell(r, c)), k = p.map(text).join('\u0001'), a = text(t.cell(r, across)) || '(빈칸)', x = t.cell(r, val);
    if (!cols.has(a)) cols.set(a, cols.size); let g = m.get(k); if (!g) m.set(k, g = { p, v: new Map() }); if (full(x)) { const l = g.v.get(a); l ? l.push(x) : g.v.set(a, [x]); }
  }
  let names = [...cols.keys()]; const lead = names.map(n => /^\D*(\d+)/.exec(n)); if (lead.every(Boolean)) names.sort(new Intl.Collator('ko', { numeric: true }).compare);
  const one = l => { if (!l) return undefined; if (how === 'count') return { v: l.length }; if (how === 'first') return valueCell(l[0]); if (how === 'join') { const u = [...new Set(l.map(text))]; return u.length > 1 ? { v: u.join(', ') } : valueCell(l[0]); } const n = l.map(numOf).filter(x => x != null); bad += l.length - n.length; if (!n.length) return undefined; const s = fmtOnly(l.find(x => numOf(x) != null)); return { v: clean15(n.reduce((a, b) => a + b, 0)), ...(s && { s }) }; };
  return { rows: fit([[...by.map(c => head(t.headers.find(h => h.c === c).name)), ...names.map(head)], ...[...m.values()].map(g => [...g.p.map(valueCell), ...names.map(n => one(g.v.get(n)))])]), bad };
}
/** 행과 열 바꾸기. 첫 열이 새 머리글이 된다 */
export function transpose(t) {
  if (t.rows.length + 1 > LIMIT_C) throw new Error(`행이 너무 많아 열로 바꿀 수 없습니다(최대 ${LIMIT_C - 1}행)`);
  return { rows: t.headers.map((h, i) => [head(h.name), ...t.rows.map(r => { const x = valueCell(t.cell(r, h.c)); return i ? x : head(text(x) || ''); })]), bad: 0 };
}
/** 한 칸의 여러 값 나누기. to: rows 행으로 · cols 열로 */
export function splitCells(t, c, sep, to = 'rows') {
  if (!sep) throw new Error('구분 기호를 넣으세요');
  const at = t.headers.findIndex(h => h.c === c), parts = r => { const x = t.cell(r, c); if (typeof x?.v !== 'string') return [valueCell(x)]; const l = (sep === ' ' ? x.v.trim().split(/\s+/) : x.v.split(sep)).map(s => s.trim()); return to === 'rows' ? (l.filter(Boolean).length ? l.filter(Boolean) : ['']).map(head) : l.map(head); };
  const names = t.headers.map(h => head(h.name)), row = r => t.headers.map(h => valueCell(t.cell(r, h.c)));
  if (to === 'rows') return { rows: fit([names, ...t.rows.flatMap(r => { const o = row(r); return parts(r).map(p => { const n = o.slice(); n[at] = p; return n; }); })]), bad: 0 };
  const l = t.rows.map(parts), n = l.reduce((a, x) => Math.max(a, x.length), 1);
  return { rows: fit([[...names.slice(0, at), ...Array.from({ length: n }, (_, i) => head(`${t.headers[at].name} ${i + 1}`)), ...names.slice(at + 1)], ...t.rows.map((r, i) => { const o = row(r); return [...o.slice(0, at), ...Array.from({ length: n }, (_, k) => l[i][k]), ...o.slice(at + 1)]; })]), bad: 0 };
}
/** 가장 자주 나오는 구분 기호 */
export const guessSep = (t, c) => { const l = t.rows.slice(0, 300).map(r => t.cell(r, c)?.v).filter(v => typeof v === 'string'); return [',', '\n', ';', '/', '·', '|', '-'].map(s => [s, l.filter(v => v.includes(s)).length]).sort((a, b) => b[1] - a[1])[0]; };
