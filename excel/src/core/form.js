// SPDX-License-Identifier: AGPL-3.0-or-later
// 양식에 채우기: 자료의 한 행마다 양식 시트를 한 장씩 만든다.
// 채울 자리는 {{열 이름}} 표시이거나, '성명' 같은 이름표 옆의 빈칸이다.
import { display, plain, isDateFmt } from './value.js';
import { headerKey, findHeader } from './table.js';

const TOKEN = /\{\{\s*([^{}]+?)\s*\}\}/g;
const empty = x => (x?.v == null || x.v === '') && x?.f == null;

/** 양식 안의 {{이름}} 목록: [{r, c, names}] */
export function tokens(sheet) {
  const out = [];
  sheet.rows.forEach((row, r) => row?.forEach((x, c) => { if (typeof x?.v !== 'string' || x.f != null || !x.v.includes('{{')) return; const names = [...x.v.matchAll(TOKEN)].map(m => m[1]); if (names.length) out.push({ r, c, names }); }));
  return out;
}
/** 이름표 옆(없으면 아래)의 빈칸을 찾아 열을 짝짓는다: [{ c: 자료 열, at: {r, c} | null }] */
export function suggestTargets(sheet, table) {
  const used = new Set(tokens(sheet).flatMap(t => t.names).map(n => findHeader(table.headers, n)?.c)), labels = new Map(), taken = new Set();
  const short = s => headerKey(String(s).replace(/\([^)]*\)/g, ''));
  sheet.rows.forEach((row, r) => row?.forEach((x, c) => { if (typeof x?.v !== 'string' || x.f != null || x.v.length > 40) return; for (const k of [headerKey(x.v), short(x.v)]) if (k) { const l = labels.get(k); l ? l.push({ r, c }) : labels.set(k, [{ r, c }]); } }));
  const { rows: R, cols: C } = sheet.used(), wide = Math.max(C, ...sheet.merges.map(m => m.c2 + 1)), high = Math.max(R, ...sheet.merges.map(m => m.r2 + 1));
  const free = (r, c) => { if (r >= high || c > wide) return null; const m = sheet.mergeAt(r, c), p = m ? { r: m.r1, c: m.c1 } : { r, c }; return empty(sheet.get(p.r, p.c)) && !taken.has(p.r + ':' + p.c) ? p : null; };
  return table.headers.map(h => {
    if (used.has(h.c)) return { c: h.c, at: null, token: true };
    for (const p of labels.get(headerKey(h.name)) || labels.get(short(h.name)) || []) {
      const m = sheet.mergeAt(p.r, p.c) || { r2: p.r, c2: p.c }, at = free(p.r, m.c2 + 1) || free(m.r2 + 1, p.c);
      if (at) { taken.add(at.r + ':' + at.c); return { c: h.c, at }; }
    }
    return { c: h.c, at: null };
  });
}
/** 자료 한 행을 넣은 양식의 rows. targets: [{c, at}] */
export function fillForm(sheet, table, row, targets, marks = tokens(sheet)) {
  const rows = sheet.rows.map(r => r && r.slice()), names = sheet.book.names;
  // 다른 시트나 이름 정의를 쓰는 수식은 옮기면 깨지므로 지금 값으로 둔다
  for (const r of rows) if (r) for (let c = 0; c < r.length; c++) { const x = r[c]; if (x?.f != null && (x.x || x.f.includes('!') || (names.size && [...names.keys()].some(n => x.f.toLowerCase().includes(n))))) r[c] = { v: x.v, ...(x.s && { s: x.s }) }; else if (x?.f != null) r[c] = { ...x, v: null }; }
  const put = (r, c, src) => {
    const s = sheet.get(r, c)?.s, own = s?.numFmt && s.numFmt !== 'General', nf = src?.s?.numFmt; let v = src?.v ?? null;
    if (s?.numFmt === '@' && typeof v === 'number') v = display(src);
    // 날짜는 양식의 표시 형식이 날짜일 때만 양식을 따른다
    const use = nf && typeof v === 'number' && (!own || (isDateFmt(nf) && !isDateFmt(s.numFmt)));
    (rows[r] || (rows[r] = []))[c] = { v, ...((s || use) && { s: { ...s, ...(use && { numFmt: nf }) } }) };
  };
  for (const { r, c, names: l } of marks) {
    const text = sheet.get(r, c).v, at = n => { const h = findHeader(table.headers, n); return h && table.cell(row, h.c); };
    if (l.length === 1 && /^\s*\{\{[^{}]+\}\}\s*$/.test(text)) { if (findHeader(table.headers, l[0])) put(r, c, at(l[0])); continue; }
    const v = text.replace(TOKEN, (m, n) => findHeader(table.headers, n) ? display(at(n)) : m); (rows[r])[c] = { v, ...(sheet.get(r, c).s && { s: sheet.get(r, c).s }) };
  }
  for (const { c, at } of targets) if (at) put(at.r, at.c, table.cell(row, c));
  return rows;
}
/** 양식을 book에 새 시트로 넣는다. 인쇄 설정과 그림은 저장할 때 like에서 가져온다 */
export function addForm(book, sheet, name, rows) {
  const s = book.addSheet(name, rows); copyLook(s, sheet); book.palette = sheet.book.palette; book.look = sheet.book.wb || sheet.book.look; return s;
}
export function copyLook(to, from) {
  Object.assign(to, { merges: from.merges.slice(), colW: from.colW.slice(), rowH: new Map(from.rowH), hiddenCols: new Set(from.hiddenCols), hiddenRows: new Set(from.hiddenRows), freeze: { ...from.freeze }, meta: { cf: from.meta.cf, dv: from.meta.dv, tables: null }, like: from.ws || from.like ? { ws: from.ws || from.like.ws, wb: from.book.wb || from.like?.wb } : null });
}
/** 겹치지 않는 파일 이름 */
export function fileNames(list) {
  const seen = new Set();
  return list.map(x => { const n0 = String(x).replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/[. ]+$/, '').trim().slice(0, 80) || '_'; let n = n0, k = 2; while (seen.has(n.toLowerCase())) n = `${n0} (${k++})`; seen.add(n.toLowerCase()); return n; });
}
export const nameFor = (table, row, c, i) => (c == null ? '' : plain(table.cell(row, c)).trim()) || String(i + 1);
