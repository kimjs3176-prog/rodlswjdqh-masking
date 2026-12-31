// SPDX-License-Identifier: AGPL-3.0-or-later
// 동일값 정리: 같은 값의 표기를 맞추고, 모으고, 병합하고, 비우고, 채우고, 한 행으로 합친다.
import { plain } from './value.js';
import { KEY_OPTS, normKey } from './text.js';
import { duplicates, numOf, clean15, fmtOnly, valueCell } from './tools.js';

const SEP = '\u0001', full = x => x?.v != null && x.v !== '';
const same = c => plain(c).trim();
const withStyle = (v, s) => s ? { v, s } : v == null ? undefined : { v };

/** 같은 값의 여러 표기. 반환: [{ list: [{text, n, cell, rows, score}], to }] — to는 가장 많이 쓴 표기 */
export async function variants(t, c, { key = { ...KEY_OPTS, corp: true }, fuzzy = false, min = 0.85 } = {}, tick) {
  const out = [];
  for (const g of await duplicates(t, [c], { key, fuzzy, min }, tick)) {
    const m = new Map();
    for (const { r, score } of g.rows) { const x = t.cell(r, c), k = plain(x); let e = m.get(k); if (!e) m.set(k, e = { text: k, n: 0, cell: x, rows: [], score }); e.n++; e.rows.push(r); e.score = Math.max(e.score, score); }
    if (m.size < 2) continue;
    const list = [...m.values()].sort((a, b) => b.n - a.n || b.text.trim().length - a.text.trim().length);
    out.push({ list, to: list[0].text.trim() || list[0].text });
  }
  return out;
}
/** picks: [{ rows, to(글자), like(그 표기를 쓰던 셀) }]. 수식 칸과 병합으로 가려진 칸은 건드리지 않는다 */
export function unify(t, c, picks) {
  const s = t.sheet, changes = []; let formulas = 0;
  for (const p of picks) for (const r of p.rows) {
    const x = s.get(r, c); if (!full(x)) continue;
    if (x.f != null) { formulas++; continue; }
    const asIs = p.like && plain(p.like) === p.to, v = asIs ? p.like.v : p.to; if (x.v === v) continue;
    const nf = asIs && typeof v === 'number' ? fmtOnly(p.like) : typeof v === 'string' && typeof x.v === 'number' ? { numFmt: '@' } : null;
    changes.push({ s, r, c, cell: withStyle(v, nf ? { ...x.s, ...nf } : x.s) });
  }
  return { changes, formulas };
}

/** 위아래로 이어진 같은 값 묶음. 여러 열이면 왼쪽 열이 바뀌는 곳에서 오른쪽 열도 끊는다 */
export function runs(t, cols) {
  const out = [], l = [...cols].sort((a, b) => a - b);
  l.forEach((c, i) => {
    let cur = null, prev = null;
    for (const r of t.rows) {
      const v = same(t.cell(r, c)), k = v ? l.slice(0, i + 1).map(x => same(t.cell(r, x))).join(SEP) : null;
      if (cur && k != null && k === prev && cur.r2 === r - 1) cur.r2 = r; else { if (cur && cur.r2 > cur.r1) out.push(cur); cur = { c, r1: r, r2: r }; }
      prev = k;
    }
    if (cur && cur.r2 > cur.r1) out.push(cur);
  });
  return out;
}
const touching = (t, cols) => { const lo = t.rows[0], hi = t.rows[t.rows.length - 1]; return t.sheet.merges.filter(m => m.r2 >= lo && m.r1 <= hi && cols.some(c => c >= m.c1 && c <= m.c2)); };
const noWide = l => { if (l.some(m => m.c1 !== m.c2)) throw new Error('여러 열에 걸쳐 병합된 칸이 있습니다. 병합을 해제한 뒤 다시 하세요.'); };

export function mergeSame(t, cols) {
  const s = t.sheet, l = runs(t, cols), old = touching(t, cols); noWide(old);
  s.book.change('같은 값 병합', () => {
    // 기존 병합은 풀어 값을 채운 뒤 새 묶음대로 다시 병합한다(어긋나게 겹치지 않게)
    const drop = new Set(old); s.merges = s.merges.filter(m => !drop.has(m));
    for (const m of old) { const x = s.get(m.r1, m.c1); for (let r = m.r1 + 1; r <= m.r2; r++) s._set(r, m.c1, withStyle(x?.v ?? null, s.get(r, m.c1)?.s)); }
    for (const { c, r1, r2 } of l) {
      const top = s.get(r1, c); s._set(r1, c, { ...top, s: { ...top?.s, alignment: { ...top?.s?.alignment, vertical: 'middle' } } });
      for (let r = r1 + 1; r <= r2; r++) s._set(r, c, withStyle(null, s.get(r, c)?.s));
      s.merges.push({ r1, r2, c1: c, c2: c });
    }
  });
  return l.length;
}
/** 묶음의 첫 칸만 남기고 비우는 변경 */
export const blankSame = (t, cols) => runs(t, cols).flatMap(({ c, r1, r2 }) => { const o = []; for (let r = r1 + 1; r <= r2; r++) { const x = t.sheet.get(r, c); if (full(x) || x?.f != null) o.push({ s: t.sheet, r, c, cell: withStyle(null, x.s) }); } return o; });
/** 빈칸(병합으로 가려진 칸 포함)을 바로 위 값으로 채우는 변경 */
export function fillSame(t, cols) {
  const s = t.sheet, out = [];
  for (const c of cols) { let up = null; for (const r of t.rows) { const x = s.get(r, c); if (full(x) || x?.f != null) up = x; else if (full(up)) { const nf = fmtOnly(up); out.push({ s, r, c, cell: withStyle(up.v, nf ? { ...x?.s, ...nf } : x?.s) }); } } }
  return out;
}
export function applyFill(t, cols) {
  const s = t.sheet, old = touching(t, cols); noWide(old); const ch = fillSame(t, cols);
  if (ch.length || old.length) s.book.change('빈칸을 위 값으로 채우기', () => { const d = new Set(old); s.merges = s.merges.filter(m => !d.has(m)); for (const x of ch) s._set(x.r, x.c, x.cell); });
  return ch.length;
}

/** 같은 값끼리 모은 행 순서. how: first 처음 나온 순서 · asc 가나다·숫자 순. 빈 값은 맨 아래 */
export function gatherOrder(t, cols, how = 'first') {
  const m = new Map(), none = [];
  for (const r of t.rows) { const p = cols.map(c => same(t.cell(r, c))); if (!p.some(Boolean)) { none.push(r); continue; } const k = p.join(SEP), g = m.get(k); g ? g.rows.push(r) : m.set(k, { p, rows: [r] }); }
  const l = [...m.values()];
  if (how === 'asc') { const col = new Intl.Collator('ko', { numeric: true }); l.sort((a, b) => { for (let i = 0; i < cols.length; i++) { const d = col.compare(a.p[i], b.p[i]); if (d) return d; } return 0; }); }
  return [...l.flatMap(g => g.rows), ...none];
}
export function gather(t, cols, how) {
  const s = t.sheet, idx = gatherOrder(t, cols, how), lo = t.rows[0], hi = t.rows[t.rows.length - 1], inTable = new Set(t.rows);
  for (let r = lo; r <= hi; r++) if (!inTable.has(r) && s.rows[r]?.some(full)) throw new Error('자료 사이에 소계·합계 행이 있어 순서를 바꿀 수 없습니다. 그 행을 지운 뒤 다시 하세요.');
  if (idx.every((r, i) => r === t.rows[i])) return 0;
  s.book.reorder(s, t.rows, idx, 0, Math.max(0, s.maxC - 1), '같은 값끼리 모으기');
  return idx.filter((r, i) => r !== t.rows[i]).length;
}

export const HOWS = { sum: '합계', join: '서로 다른 값 이어 쓰기', first: '첫 번째 값', last: '마지막 값', min: '가장 작은 값', max: '가장 큰 값', count: '건수', skip: '넣지 않음' };
/** 같은 값인 행을 한 행으로. how: {열번호: HOWS 열쇠}. 기준 값이 모두 빈 행은 합치지 않는다 */
export function combine(t, cols, how, { loose = false, sep = ', ' } = {}) {
  const m = new Map(); let bad = 0, solo = 0;
  for (const r of t.rows) { const p = cols.map(c => loose ? normKey(t.cell(r, c), KEY_OPTS) : same(t.cell(r, c))), k = p.some(Boolean) ? p.join(SEP) : SEP + 'r' + solo++, g = m.get(k); g ? g.push(r) : m.set(k, [r]); }
  const heads = t.headers.filter(x => cols.includes(x.c) || (how[x.c] || 'first') !== 'skip');
  const one = (rs, c, h) => {
    const l = rs.map(r => t.cell(r, c)).filter(full); if (h === 'count') return { v: l.length }; if (!l.length) return undefined;
    if (h === 'join') { const u = [...new Set(l.map(same))]; return u.length > 1 ? { v: u.join(sep) } : valueCell(l[0]); }
    if (h === 'last') return valueCell(l[l.length - 1]);
    if (h === 'sum' || h === 'min' || h === 'max') { const n = l.map(numOf).filter(x => x != null); bad += l.length - n.length; if (!n.length) return rs.length > 1 ? undefined : valueCell(l[0]); const v = h === 'sum' ? clean15(n.reduce((a, b) => a + b, 0)) : n.reduce((a, b) => h === 'min' ? Math.min(a, b) : Math.max(a, b)); return withStyle(v, fmtOnly(l.find(x => numOf(x) != null))); }
    return valueCell(l[0]);
  };
  const rows = [...m.values()].map(rs => [...heads.map(x => cols.includes(x.c) ? valueCell(t.cell(rs[0], x.c)) : one(rs, x.c, how[x.c] || 'first')), { v: rs.length }]);
  return { rows: [[...heads.map(x => ({ v: x.name })), { v: '합친 행 수' }], ...rows], before: t.rows.length, after: m.size, bad };
}
/** 열마다 알맞은 합치기 방법: 금액·수량은 합계, 나머지는 서로 다른 값 이어 쓰기 */
export const suggestHow = (t, c, name) => { const l = t.rows.slice(0, 200).map(r => t.cell(r, c)).filter(full), num = l.length && l.every(x => typeof x.v === 'number' && !/[ymd]/i.test(x.s?.numFmt || '')); return num && !/번호|코드|연번|순번|연도|단가|율|%/.test(name) ? 'sum' : 'join'; };
