// SPDX-License-Identifier: AGPL-3.0-or-later
// 시트의 한 구역을 '머리글 + 자료 행'으로 읽는다. 제목 줄·여러 줄 머리글·병합 셀·합계 행을 다룬다.
import { colName } from './refs.js';
import { plain } from './value.js';

export function detectHeader(sheet) {
  let best = 0, score = -1;
  const n = Math.min(sheet.rows.length, 20);
  for (let r = 0; r < n; r++) {
    const row = sheet.rows[r] || [], cells = row.filter(x => x?.v != null && x.v !== '');
    if (!cells.length) continue;
    const text = cells.filter(x => typeof x.v === 'string').length, uniq = new Set(cells.map(x => String(x.v))).size;
    const s = text * 2 + uniq - (cells.length - text) * 2 - r * 0.3;
    if (s > score + 0.5) { score = s; best = r; }
  }
  return best;
}
const TOTAL = /^(합계|소계|총계|총합계|누계|계|total|subtotal|grandtotal)$/i;

export function readTable(sheet, { header = null, count = 1, fill = true, skipTotal = true } = {}) {
  if (header == null) header = detectHeader(sheet);
  const { rows: R, cols: C } = sheet.used();
  const master = new Map();
  for (const m of sheet.merges) for (let r = m.r1; r <= Math.min(m.r2, R - 1); r++) for (let c = m.c1; c <= Math.min(m.c2, C - 1); c++) if (r !== m.r1 || c !== m.c1) master.set(r + ':' + c, m);
  const cell = (r, c) => { const x = sheet.get(r, c); if (x?.v != null || !fill || !master.size) return x; const m = master.get(r + ':' + c); return m ? sheet.get(m.r1, m.c1) : x; };
  const headers = [], seen = new Map();
  for (let c = 0; c < C; c++) {
    const parts = [];
    for (let r = header; r < header + count; r++) { const m = master.get(r + ':' + c), t = plain(m ? sheet.get(m.r1, m.c1) : sheet.get(r, c)).replace(/\s+/g, ' ').trim(); if (t && parts[parts.length - 1] !== t) parts.push(t); }
    let name = parts.join(' ');
    const blank = !name;
    if (blank) name = `(${colName(c)}열)`;
    const k = (seen.get(name) || 0) + 1; seen.set(name, k);
    headers.push({ c, name: k > 1 ? `${name} (${k})` : name, blank });
  }
  const rows = []; let totals = 0;
  for (let r = header + count; r < R; r++) {
    const row = sheet.rows[r];
    if (!row || !row.some(x => x && x.v != null && x.v !== '')) continue;
    const first = row.find(x => x?.v != null && x.v !== '');
    if (typeof first.v === 'string' && TOTAL.test(first.v.replace(/\s/g, ''))) { totals++; if (skipTotal) continue; }
    rows.push(r);
  }
  // 비어 있는 열은 선택 목록에서 뺀다
  const cols = headers.filter(h => !h.blank || rows.some(r => cell(r, h.c)?.v != null));
  return { sheet, header, count, headers: cols, rows, totals, cell };
}
const hk = s => s.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
/** 이름이 같은(또는 가장 비슷한) 머리글 찾기 */
export function findHeader(headers, name) {
  const k = hk(name);
  return headers.find(h => h.name === name) || headers.find(h => hk(h.name) === k) || null;
}
export const headerKey = hk;
