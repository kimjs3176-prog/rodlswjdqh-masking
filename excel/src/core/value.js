// SPDX-License-Identifier: AGPL-3.0-or-later
// 셀 값, 날짜, 표시 형식. 셀 값은 number | string | boolean | null | Err 이며 날짜는 엑셀 일련번호로 보관한다.
import { SSF } from 'xlsx/xlsx.mjs';

export class Err { constructor(e) { this.e = e; } toString() { return this.e; } }
const errs = {};
export const err = e => errs[e] || (errs[e] = new Err(e));

const EPOCH = Date.UTC(1899, 11, 30);
export const toSerial = d => { const n = (d.getTime() - EPOCH) / 864e5; return Math.round((n < 61 ? n - 1 : n) * 864e5) / 864e5; };
export const fromSerial = n => new Date(Math.round(EPOCH + (n < 60 ? n + 1 : n) * 864e5));
export const ymd = (y, m, d) => toSerial(new Date(Date.UTC(y, m - 1, d)));

const dateCache = new Map();
export function isDateFmt(f) {
  if (!f || f === 'General' || f === '@') return false;
  let v = dateCache.get(f);
  if (v === undefined) {
    const s = f.split(';')[0].replace(/"[^"]*"|\\.|\[(?!h|m|s)[^\]]*\]|_./gi, '');
    v = /[ymdhs]/i.test(s) && !/[#0?]\s*[ymd]|E[+-]/i.test(s.replace(/s\.0+/i, 's'));
    dateCache.set(f, v);
  }
  return v;
}
const FMT_ALIAS = { 'mm-dd-yy': 'yyyy-mm-dd', 'm/d/yy': 'yyyy-mm-dd', 'm/d/yy h:mm': 'yyyy-mm-dd h:mm' };

function general(v) {
  if (Number.isInteger(v) && Math.abs(v) < 1e15) return String(v);
  try { return SSF.format('General', v); } catch { return String(v); }
}
/** 화면에 보이는 문자열 */
export function display(cell) {
  const v = cell?.v;
  if (v == null) return cell?.f && cell.u ? '(엑셀에서 계산)' : '';
  if (v instanceof Err) return v.e;
  if (typeof v === 'boolean') return v ? 'TRUE' : 'FALSE';
  const f = cell.s?.numFmt;
  if (!f || f === 'General' || f === '@') return typeof v === 'number' ? general(v) : v;
  return formatValue(v, f);
}
export function formatValue(v, f) {
  try { return SSF.format(FMT_ALIAS[f] || f, v); } catch { return typeof v === 'number' ? general(v) : String(v); }
}
/** 편집창·비교용 문자열. 날짜는 yyyy-mm-dd */
export function plain(cell) {
  const v = cell?.v;
  if (v == null) return '';
  if (typeof v === 'number' && isDateFmt(cell.s?.numFmt) && v >= 0 && v < 2958466) {
    return SSF.format(v % 1 ? (v < 1 ? 'hh:mm:ss' : 'yyyy-mm-dd hh:mm:ss') : 'yyyy-mm-dd', v);
  }
  return v instanceof Err ? v.e : typeof v === 'boolean' ? (v ? 'TRUE' : 'FALSE') : typeof v === 'number' ? String(+v.toPrecision(15)) : v;
}
export const editText = cell => cell?.f != null ? '=' + cell.f : cell?.s?.numFmt?.endsWith('%') && typeof cell.v === 'number' ? +(cell.v * 100).toPrecision(12) + '%' : plain(cell);

const RE_DATE = /^((?:19|20)\d\d)\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*[일.]?$/;
/** '2024-1-5', '2024.01.05.', '2024년 1월 5일' → 일련번호 */
export function parseDate(s) {
  const m = RE_DATE.exec(s.trim());
  if (!m) return null;
  const [, y, mo, d] = m.map(Number), t = new Date(Date.UTC(y, mo - 1, d));
  return t.getUTCMonth() === mo - 1 && t.getUTCDate() === d ? toSerial(t) : null;
}
const RE_NUM = /^[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$|^[-+]?\.\d+$/;
/** 숫자로 읽을 수 있는 글자만 숫자로. 앞자리 0(010)이나 16자리 이상 번호는 글자로 둔다. */
export function parseNumber(s) {
  s = s.trim();
  if (!RE_NUM.test(s)) return null;
  const d = s.replace(/[,+-]/g, '');
  if (/^0\d/.test(d) || d.replace('.', '').length > 15) return null;
  return +s.replace(/,/g, '');
}
/** 사용자가 입력한 글자를 셀로 바꾼다. */
export function parseInput(text, old) {
  const s = old?.s, fmt = s?.numFmt;
  const mk = (v, nf) => { const c = { v }; const st = nf && (!fmt || fmt === 'General') ? { ...s, numFmt: nf } : s; if (st) c.s = st; return c; };
  if (text === '') return s ? { v: null, s } : undefined;
  if (text[0] === "'") return mk(text.slice(1));
  if (fmt === '@') return mk(text);
  if (text[0] === '=' && text.length > 1) return { v: null, f: text.slice(1), ...(s && { s }) };
  const n = parseNumber(text);
  if (n != null) return mk(n, text.includes(',') ? (Number.isInteger(n) ? '#,##0' : '#,##0.00') : null);
  if (/%$/.test(text)) { const p = parseNumber(text.slice(0, -1)); if (p != null) return mk(p / 100, Number.isInteger(p) ? '0%' : '0.00%'); }
  const d = parseDate(text);
  if (d != null) return mk(d, 'yyyy-mm-dd');
  if (/^(true|false)$/i.test(text)) return mk(/^t/i.test(text));
  return mk(text);
}
