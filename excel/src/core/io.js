// SPDX-License-Identifier: AGPL-3.0-or-later
// 파일 읽기/쓰기. xlsx/xlsm은 서식 보존을 위해 ExcelJS로, 그 밖의 형식은 SheetJS로 읽는다.
import ExcelJS from 'exceljs';
import * as XLSX from 'xlsx/xlsx.mjs';
import * as cptable from 'xlsx/dist/cpexcel.full.mjs';
import JSZip from 'jszip';
import { Book } from './model.js';
import { decrypt, encrypt, makeLock } from './crypt.js';
import { MAX_C, toFile, fromFile, addr, parseRange, rangeAddr } from './refs.js';
import { Err, err, parseInput, display } from './value.js';

XLSX.set_cptable?.(cptable);
export const ACCEPT = '.xlsx,.xlsm,.xls,.xlsb,.ods,.csv,.tsv,.txt';

function decodeText(u8) {
  if (u8[0] === 0xff && u8[1] === 0xfe) return new TextDecoder('utf-16le').decode(u8);
  if (u8[0] === 0xfe && u8[1] === 0xff) return new TextDecoder('utf-16be').decode(u8);
  try { return new TextDecoder('utf-8', { fatal: true }).decode(u8); } catch { return new TextDecoder('euc-kr').decode(u8); }
}
export function parseCSV(text, sep) {
  text = text.replace(/^\ufeff/, '');
  if (!sep) { const l = text.slice(0, text.search(/\r?\n|$/)); sep = [',', '\t', ';'].map(s => [l.split(s).length, s]).sort((a, b) => b[0] - a[0])[0][1]; }
  const rows = []; let row = [], cur = '', q = false, start = true;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (q) { if (ch === '"') { if (text[i + 1] === '"') { cur += '"'; i++; } else q = false; } else cur += ch; }
    else if (ch === '"' && start) { q = true; start = false; }
    else if (ch === sep) { row.push(cur); cur = ''; start = true; }
    else if (ch === '\n' || ch === '\r') { if (ch === '\r' && text[i + 1] === '\n') i++; row.push(cur); rows.push(row); row = []; cur = ''; start = true; }
    else { cur += ch; start = false; }
  }
  if (cur !== '' || row.length) { row.push(cur); rows.push(row); }
  return rows;
}
// 불러온 글자는 수식으로 해석하지 않는다.
const importText = t => t === '' ? undefined : /^[='+]/.test(t) || /%$/.test(t) ? { v: t } : parseInput(t);

/** 암호가 걸린 파일이면 NeedPassword 오류(needPassword: true)를 던진다. 암호를 넣어 다시 부른다 */
export async function openFile(name, buf, password) {
  const u8 = new Uint8Array(buf), old = e => { if (/password|encrypt/i.test(e.message)) throw new Error('암호가 걸린 옛 형식(.xls) 파일은 열 수 없습니다. 엑셀에서 연 뒤 .xlsx로 저장해 주세요.'); throw e; }, open = u8[0] === 0xd0 && u8[1] === 0xcf ? await decrypt(u8, password) : null;
  if (!open) return readFile(name, u8).catch(old);
  const b = await readFile(name.replace(/\.xls$/i, '.xlsx'), open); b.name = name; b.password = password; return b;
}
async function readFile(name, u8) {
  const ext = (/\.([^.]+)$/.exec(name)?.[1] || '').toLowerCase();
  if (!u8.length) throw new Error('빈 파일입니다.');
  const zip = u8[0] === 0x50 && u8[1] === 0x4b, cfb = u8[0] === 0xd0 && u8[1] === 0xcf;
  const book = new Book(name);
  if (zip && ext !== 'xlsb' && ext !== 'ods') {
    let z;
    try { z = await JSZip.loadAsync(u8); } catch { throw new Error('파일이 손상되어 열 수 없습니다.'); }
    const files = Object.keys(z.files);
    if (z.file('xl/workbook.xml')) {
      try { await loadExcelJS(book, u8); } catch (e) {
        console.warn('ExcelJS 읽기 실패, 값 위주로 다시 읽음', e);
        book.sheets = []; book.names.clear();
        loadSheetJS(book, u8);
        book.notes.push('이 파일은 구조가 특이해 값·수식 위주로 열었습니다. 글꼴·색 등 일부 서식이 빠져 있습니다.'); book.lossy = true;
      }
      const lost = [[/^xl\/charts\//, '차트'], [/^xl\/pivotTables\//, '피벗 테이블'], [/^xl\/vbaProject/, '매크로'], [/^xl\/(slicers|timelines)\//, '슬라이서'], [/^xl\/(ctrlProps|activeX)\//, '양식 컨트롤'], [/^xl\/externalLinks\//, '외부 파일 연결']]
        .filter(([re]) => files.some(f => re.test(f))).map(x => x[1]);
      const defs = [...(await z.file('xl/workbook.xml').async('string')).matchAll(/<definedName [^>]*?name="([^"]+)"/g)].map(m => m[1].toLowerCase());
      if (book.wb && defs.some(n => !n.startsWith('_xlnm') && !book.names.has(n))) lost.push('일부 이름 정의');
      // 그림만 있는 도면은 보존되지만 도형·글상자·스파크라인은 저장 과정에서 사라진다
      const has = async (re, t) => { for (const f of files) if (re.test(f) && t.test(await z.file(f).async('string'))) return true; return false; };
      if (await has(/^xl\/drawings\/drawing\d+\.xml$/, /<xdr:(sp|cxnSp|grpSp)[ >]/)) lost.push('도형');
      if (await has(/^xl\/worksheets\/sheet\d+\.xml$/, /sparklineGroup/)) lost.push('스파크라인');
      if (files.some(f => /^xl\/threadedComments\//.test(f))) lost.push('메모 대화');
      if (lost.length) book.lossy = true;
      if (lost.length) book.notes.push(`이 파일의 ${lost.join(', ')}은(는) 저장본에 포함되지 않습니다. 원본을 덮어쓰지 말고 새 이름으로 저장하세요.`);
    } else if (z.file('xl/workbook.bin') || z.file('content.xml')) loadSheetJS(book, u8);
    else throw new Error('엑셀 파일이 아닙니다.');
  } else if (zip || cfb) {
    if (cfb) {
      let dir; try { dir = XLSX.CFB.read(u8, { type: 'array' }).FullPaths.join('\n'); } catch { throw new Error('파일이 손상되어 열 수 없습니다.'); }
      if (!/(Workbook|Book)$/im.test(dir)) throw new Error('엑셀 파일이 아닙니다.');
    }
    loadSheetJS(book, u8);
    book.notes.push(`.${ext || 'xls'} 형식은 값·수식·숫자 형식 위주로 읽으며, 저장은 .xlsx로 합니다.`);
  } else {
    const head = decodeText(u8.slice(0, 400)).replace(/^\ufeff/, '').trimStart();
    if (/^</.test(head) && ['xls', 'xlsx', 'htm', 'html', 'xml'].includes(ext)) {
      // 업무 시스템이 .xls 이름으로 내려주는 HTML 표
      loadSheetJS(book, decodeText(u8), { type: 'string', raw: true }, true);
      book.notes.push('확장자는 엑셀이지만 실제 내용은 웹 표(HTML)인 파일입니다. 저장은 .xlsx로 합니다.');
    } else if (['csv', 'tsv', 'txt'].includes(ext) || (ext === 'xls' && !/[\x00-\x08\x0e-\x1f]/.test(head))) {
      const rows = parseCSV(decodeText(u8), ext === 'tsv' ? '\t' : null);
      book.addSheet(name.replace(/\.[^.]+$/, ''), rows.map(r => r.map(importText)));
    } else throw new Error('읽을 수 없는 파일입니다. 문서보안(DRM)이 걸려 있다면 해제한 뒤 다시 열어 주세요.');
  }
  if (!book.sheets.length) throw new Error('시트를 찾을 수 없습니다.');
  book.recalc(null, true);
  book.dirty = false;
  return book;
}

/* ---------- ExcelJS ---------- */
const richText = v => v.richText.map(t => t.text).join('');
// ExcelJS가 만든 Date를 원래 일련번호로 정확히 되돌린다
const exSerial = d => +(d.getTime() / 864e5 + 25569).toFixed(9);
function fromEx(cell) {
  const s = cell.style && Object.keys(cell.style).length ? cell.style : undefined, raw = cell.value;
  const conv = v => {
    if (v == null) return null;
    if (v instanceof Date) return exSerial(v);
    if (typeof v === 'object') return v.error ? err(v.error) : v.richText ? richText(v) : 'text' in v ? conv(v.text) : null;
    return v;
  };
  const o = {};
  if (raw != null && typeof raw === 'object' && !(raw instanceof Date)) {
    if (raw.formula || raw.sharedFormula) {
      const f = cell.formula;
      if (f) o.f = fromFile(f);
      o.v = conv(raw.result);
      if (raw.shareType === 'array') o.x = { formula: raw.formula, shareType: 'array', ref: raw.ref };
    } else { o.v = conv(raw); if (raw.richText || raw.hyperlink) o.x = raw; }
  } else o.v = conv(raw);
  if (s) o.s = s;
  return o.v == null && o.f == null && !s ? undefined : o;
}
async function loadExcelJS(book, u8) {
  const wb = new ExcelJS.Workbook();
  await wb.xlsx.load(u8);
  book.wb = wb;
  book.palette = themeColors(wb);
  if (wb.properties) wb.properties.date1904 = false; // 값은 1900 체계로 환산해 보관한다
  for (const d of wb.definedNames.model) if (d.ranges.length === 1) book.names.set(d.name.toLowerCase(), d.ranges[0]);
  for (const ws of wb.worksheets) {
    const s = book.addSheet(ws.name);
    s.rewrite = false; s.name = ws.name;
    readSheet(s, ws);
  }
}
function readSheet(s, ws) {
  s.ws = ws;
  // eachCell은 값 없는 칸을 건너뛰므로 직접 돈다. 양식의 빈칸 테두리·표시 형식을 지키기 위해서다
  ws._rows.forEach((row, r) => {
    const o = [];
    row?._cells.forEach((cell, c) => { if (!cell) return; const x = cell.type !== ExcelJS.ValueType.Merge ? fromEx(cell) : cell.style ? { v: null, s: cell.style } : undefined; if (x) o[c] = x; });
    if (o.length) s.rows[r] = o;
  });
  // ExcelJS의 공유 수식은 기준 셀을 고치면 저장할 수 없으므로 개별 수식으로 푼다
  ws.eachRow(row => row.eachCell(cell => { const v = cell.value; if (v && (v.sharedFormula || (v.formula && v.shareType === 'shared'))) s.touched.add((cell.row - 1) * MAX_C + cell.col - 1); }));
  s.merges = Object.values(ws._merges).map(m => parseRange(m.range)).filter(Boolean);
  (ws.columns || []).forEach((c, i) => { if (c.width) s.colW[i] = Math.round(c.width * 7 + 5); if (c.hidden) s.hiddenCols.add(i); });
  ws._rows.forEach((r, i) => { if (!r) return; if (r.height) s.rowH.set(i, Math.round(r.height * 4 / 3)); if (r.hidden) s.hiddenRows.add(i); });
  const v = ws.views?.[0];
  if (v?.state === 'frozen') s.freeze = { r: v.ySplit || 0, c: v.xSplit || 0 };
  const tables = Object.values(ws.tables || {}).map(t => t.model || t.table).filter(t => t?.tableRef).map(t => {
    const q = parseRange(t.tableRef);
    // ExcelJS는 headerRowCount 속성이 없으면(기본값 1) 머리글이 없다고 잘못 읽는다
    const header = t.headerRow || !!t.autoFilterRef || t.columns.every((c, i) => String(s.get(q.r1, q.c1 + i)?.v ?? '') === c.name);
    return { ...t, headerRow: header };
  });
  const af = ws.autoFilter && parseRange(typeof ws.autoFilter === 'string' ? ws.autoFilter : rangeAddr({ r1: (ws.autoFilter.from.row ?? parseRange(ws.autoFilter.from).r1 + 1) - 1, c1: (ws.autoFilter.from.column ?? parseRange(ws.autoFilter.from).c1 + 1) - 1, r2: (ws.autoFilter.to.row ?? parseRange(ws.autoFilter.to).r1 + 1) - 1, c2: (ws.autoFilter.to.column ?? parseRange(ws.autoFilter.to).c1 + 1) - 1 }));
  if (af) s.filter = { ...af, sel: {} };
  s.meta = { cf: ws.conditionalFormattings?.length ? ws.conditionalFormattings : null, dv: Object.keys(ws.dataValidations?.model || {}).length ? ws.dataValidations.model : null, tables: tables.length ? tables : null };
}
function toEx(cell) {
  const res = cell.v instanceof Err ? (/^#(N\/A|REF!|VALUE!|DIV\/0!|NUM!|NAME\?|NULL!)$/.test(cell.v.e) ? { error: cell.v.e } : undefined) : cell.v ?? undefined;
  if (cell.f != null) return cell.x ? { ...cell.x, result: res } : { formula: toFile(cell.f), result: res };
  return cell.x ?? res ?? null;
}
/** 다른 시트의 인쇄 설정·머리말·그림을 가져온다 */
function copyPage(ws, { ws: from, wb: src }, wb) {
  if (!from) return;
  ws.pageSetup = structuredClone(from.pageSetup || {}); ws.headerFooter = structuredClone(from.headerFooter || {});
  const v = from.views?.[0]; if (v) ws.views = [{ showGridLines: v.showGridLines, zoomScale: v.zoomScale }];
  const seen = (wb.copied ||= new Map());
  for (const { imageId, range } of src ? from.getImages() : []) {
    const im = src.getImage(imageId); if (!im?.buffer) continue;
    if (!seen.has(im)) seen.set(im, wb.addImage({ buffer: im.buffer, extension: im.extension }));
    const at = a => a && { nativeCol: a.nativeCol, nativeColOff: a.nativeColOff, nativeRow: a.nativeRow, nativeRowOff: a.nativeRowOff };
    ws.addImage(seen.get(im), { tl: at(range.tl), ...(range.br ? { br: at(range.br) } : {}), ...(range.ext && { ext: range.ext }), editAs: range.editAs });
  }
}
function writeSheet(book, s) {
  const { wb } = book;
  const ws = s.ws || (s.ws = wb.addWorksheet(s.name));
  if (ws.name !== s.name) ws.name = s.name;
  if (s.like) { copyPage(ws, s.like, wb); s.like = null; }
  const put = (r, c, cell) => { const x = ws.getCell(r + 1, c + 1); if (x.type !== ExcelJS.ValueType.Merge) x.value = cell ? toEx(cell) : null; x.style = cell?.s ? { ...cell.s } : {}; };
  if (s.rewrite) {
    ws._rows = []; ws._merges = {};
    s.rows.forEach((row, r) => row?.forEach((cell, c) => { if (cell) put(r, c, cell); }));
    for (const m of s.merges) { ws.mergeCellsWithoutStyle(m.r1 + 1, m.c1 + 1, m.r2 + 1, m.c2 + 1); }
  } else for (const k of s.touched) put(Math.floor(k / MAX_C), k % MAX_C, s.rows[Math.floor(k / MAX_C)]?.[k % MAX_C]);
  const nc = Math.max(s.colW.length, ws.columnCount, ...[...s.hiddenCols].map(c => c + 1), 0);
  for (let c = 0; c < nc; c++) if (s.colW[c] || s.hiddenCols.has(c) || ws._columns?.[c]) { const col = ws.getColumn(c + 1); col.width = s.colW[c] ? (s.colW[c] - 5) / 7 : undefined; col.hidden = s.hiddenCols.has(c); }
  for (const [r, h] of s.rowH) ws.getRow(r + 1).height = h * 3 / 4;
  ws._rows.forEach((row, r) => { if (row && !!row.hidden !== s.rowHidden(r)) row.hidden = s.rowHidden(r); });
  const v = { ...(ws.views?.[0] || {}) };
  if (s.freeze.r || s.freeze.c) { if (v.state !== 'frozen' || (v.xSplit || 0) !== s.freeze.c || (v.ySplit || 0) !== s.freeze.r) ws.views = [{ ...v, state: 'frozen', xSplit: s.freeze.c, ySplit: s.freeze.r, topLeftCell: addr(s.freeze.r, s.freeze.c), activeCell: undefined }]; }
  else if (v.state === 'frozen') ws.views = [{ showGridLines: v.showGridLines, zoomScale: v.zoomScale }];
  ws.autoFilter = s.filter ? rangeAddr(s.filter) : null;
  ws.conditionalFormattings = s.meta.cf || [];
  ws.dataValidations.model = s.meta.dv || {};
  // 표 머리글과 표 정의의 열 이름이 다르면 엑셀이 '복구'를 요구하므로 맞춘다
  ws.tables = {};
  for (const t of s.meta.tables || []) {
    const q = parseRange(t.tableRef), seen = new Set();
    const columns = t.columns.map((c, i) => {
      if (!t.headerRow) return c;
      const cell = s.get(q.r1, q.c1 + i), base = display(cell) || `열${i + 1}`; let n = base, k = 2;
      while (seen.has(n.toLowerCase())) n = base + k++;
      seen.add(n.toLowerCase());
      if (cell?.v !== n) ws.getCell(q.r1 + 1, q.c1 + i + 1).value = n;
      return { ...c, name: n };
    });
    const model = { ...t, columns };
    ws.tables[t.name] = { name: t.name, model, table: model };
  }
  s.touched.clear(); s.rewrite = false;
}
export async function saveXlsx(book) {
  if (!book.wb) { book.wb = new ExcelJS.Workbook(); if (book.look?._themes) book.wb._themes = book.look._themes; }
  const wb = book.wb, keep = new Set(book.sheets.map(s => s.ws).filter(Boolean));
  for (const ws of wb.worksheets) if (!keep.has(ws)) wb.removeWorksheet(ws.id);
  // 이름을 맞바꾼 경우에도 충돌하지 않도록 임시 이름을 거친다
  book.sheets.forEach((s, i) => { if (s.ws && s.ws.name !== s.name) s.ws.name = `__tmp${i}_${s.id}`; });
  book.sheets.forEach((s, i) => { writeSheet(book, s); s.ws.orderNo = i + 1; });
  if (wb.views?.[0]) wb.views[0].activeTab = Math.min(wb.views[0].activeTab || 0, book.sheets.length - 1);
  wb.definedNames.model = wb.definedNames.model.map(d => { const k = d.name.toLowerCase(); return book.names.has(k) ? { ...d, ranges: [book.names.get(k)] } : d; }).filter(d => !d.ranges.some(r => /#REF!/.test(r)));
  wb.calcProperties = { ...wb.calcProperties, fullCalcOnLoad: true };
  const out = await wb.xlsx.writeBuffer(); if (!book.password) return out;
  if (book.lock?.password !== book.password) book.lock = await makeLock(book.password);
  return encrypt(new Uint8Array(out), book.lock);
}
export function toCSV(sheet) {
  const { rows, cols } = sheet.used(), out = [];
  for (let r = 0; r < rows; r++) { const o = []; for (let c = 0; c < cols; c++) { const t = display(sheet.get(r, c)); o.push(/[",\r\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t); } out.push(o.join(',')); }
  return '\ufeff' + out.join('\r\n');
}
export async function zipFiles(files) {
  const z = new JSZip();
  for (const [n, b] of files) z.file(n, b);
  return z.generateAsync({ type: 'uint8array', compression: 'DEFLATE' });
}

/* ---------- SheetJS ---------- */
function loadSheetJS(book, data, opt = {}, textMode = false) {
  const wb = XLSX.read(data, { type: 'array', cellNF: true, cellDates: false, cellStyles: true, ...opt });
  const base = wb.Workbook?.WBProps?.date1904 ? 1462 : 0; // 1904 체계는 1900 체계로 맞춘다
  wb.SheetNames.forEach((n, i) => {
    const ws = wb.Sheets[n];
    if (!ws['!ref']) { book.addSheet(n); return; }
    const s = book.addSheet(n), g = XLSX.utils.decode_range(ws['!ref']);
    for (let r = g.s.r; r <= g.e.r; r++) for (let c = g.s.c; c <= g.e.c; c++) {
      const x = ws[XLSX.utils.encode_cell({ r, c })];
      if (!x || (x.t === 'z' && !x.f)) continue;
      let cell;
      if (textMode && typeof x.v === 'string') cell = importText(x.v.replace(/\u00a0/g, ' ').trim());
      else {
        cell = { v: x.t === 'e' ? err(XLSX.SSF ? ({ 0: '#NULL!', 7: '#DIV/0!', 15: '#VALUE!', 23: '#REF!', 29: '#NAME?', 36: '#NUM!', 42: '#N/A' })[x.v] || '#N/A' : '#N/A') : x.v ?? null };
        if (x.f) cell.f = fromFile(x.f);
        if (x.z && x.z !== 'General') { cell.s = { numFmt: x.z }; if (base && typeof cell.v === 'number' && XLSX.SSF.is_date(x.z)) cell.v += base; }
      }
      if (cell) (s.rows[r] || (s.rows[r] = []))[c] = cell;
    }
    s.merges = (ws['!merges'] || []).map(m => ({ r1: m.s.r, c1: m.s.c, r2: m.e.r, c2: m.e.c }));
    (ws['!cols'] || []).forEach((c, k) => { if (c?.wpx) s.colW[k] = c.wpx; if (c?.hidden) s.hiddenCols.add(k); });
    (ws['!rows'] || []).forEach((q, k) => { if (q?.hidden) s.hiddenRows.add(k); });
  });
}

/* ---------- 색상 ---------- */
const OFFICE = ['FFFFFF', '000000', 'E7E6E6', '44546A', '4472C4', 'ED7D31', 'A5A5A5', 'FFC000', '5B9BD5', '70AD47', '0563C1', '954F72'];
function themeColors(wb) {
  const xml = wb._themes?.theme1, out = [];
  if (!xml) return OFFICE;
  const block = /<a:clrScheme[^]*?<\/a:clrScheme>/.exec(xml)?.[0] || '';
  for (const k of ['lt1', 'dk1', 'lt2', 'dk2', 'accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6', 'hlink', 'folHlink']) {
    const m = new RegExp(`<a:${k}>\\s*<a:(?:srgbClr val|sysClr [^>]*lastClr)="([0-9A-Fa-f]{6})"`).exec(block);
    out.push(m ? m[1] : OFFICE[out.length]);
  }
  return out;
}
const INDEXED = '000000FFFFFFFF000000FF000000FFFFFF00FF00FF00FFFF000000FFFFFFFF000000FF000000FFFFFF00FF00FF00FFFF800000008000000080808000800080008080C0C0C08080809999FF993366FFFFCCCCFFFF660066FF80800066CCCCCCFF000080FF00FFFFFF0000FFFF8000808000000080800000FF00CCFFCCFFFFCCFFCCFFFF9999CCFFFF99CCCC99FFFFCC993366FF33CCCC99CC00FFCC00FF9900FF6600666699969696003366339966003300333300993300993366333399333333';
export function cssColor(c, palette = OFFICE) {
  if (!c) return null;
  let h = c.argb ? c.argb.slice(-6) : c.theme != null ? palette[c.theme] : c.indexed != null && c.indexed < 64 ? INDEXED.substr(c.indexed * 6, 6) : null;
  if (!h) return null;
  if (c.tint) h = [0, 2, 4].map(i => { const v = parseInt(h.substr(i, 2), 16); return Math.round(c.tint < 0 ? v * (1 + c.tint) : v + (255 - v) * c.tint).toString(16).padStart(2, '0'); }).join('');
  return '#' + h;
}
