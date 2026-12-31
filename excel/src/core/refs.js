// SPDX-License-Identifier: AGPL-3.0-or-later
// 셀 주소와 수식 토큰 처리. 좌표는 모두 0부터 시작한다.
export const MAX_R = 1048576, MAX_C = 16384;

const names = [];
export function colName(c) {
  if (names[c]) return names[c];
  let s = '', n = c + 1;
  while (n > 0) { const m = (n - 1) % 26; s = String.fromCharCode(65 + m) + s; n = (n - 1 - m) / 26; }
  return (names[c] = s);
}
export function colIndex(s) {
  let n = 0;
  for (const ch of s.toUpperCase()) n = n * 26 + ch.charCodeAt(0) - 64;
  return n - 1;
}
export const addr = (r, c) => colName(c) + (r + 1);
export const rangeAddr = m => (m.r1 === m.r2 && m.c1 === m.c2) ? addr(m.r1, m.c1) : `${addr(m.r1, m.c1)}:${addr(m.r2, m.c2)}`;
export function parseRange(s) {
  const m = /^\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?$/i.exec(String(s).trim());
  if (!m) return null;
  const r1 = +m[2] - 1, c1 = colIndex(m[1]);
  const r2 = m[4] ? +m[4] - 1 : r1, c2 = m[3] ? colIndex(m[3]) : c1;
  return { r1: Math.min(r1, r2), c1: Math.min(c1, c2), r2: Math.max(r1, r2), c2: Math.max(c1, c2) };
}

const END = '(?![\\p{L}\\p{N}_(.!])';
const SHEET = "(?<sheet>(?:'(?:[^']|'')+'|[\\p{L}_][\\p{L}\\p{N}_.]*|\\[\\d+\\][^!'()+*/,;:\\s-]*)!)?";
const RE_REF = new RegExp(`${SHEET}(?:(?<c1>\\$?[A-Z]{1,3})(?<r1>\\$?\\d{1,7})(?::(?<c2>\\$?[A-Z]{1,3})(?<r2>\\$?\\d{1,7}))?|(?<cc1>\\$?[A-Z]{1,3}):(?<cc2>\\$?[A-Z]{1,3})|(?<rr1>\\$?\\d{1,7}):(?<rr2>\\$?\\d{1,7}))${END}`, 'iuy');
const RE_STR = /"(?:[^"]|"")*"/y;
const RE_ERR = /#(?:N\/A|REF!|VALUE!|DIV\/0!|NUM!|NAME\?|NULL!)/iy;
const RE_NUM = /(?:\d+\.?\d*|\.\d+)(?:E[+-]?\d+)?/iy;
const RE_NAME = /[\p{L}_\\][\p{L}\p{N}_.]*/uy;
const RE_WS = /\s+/y;
const RE_OP = /<>|<=|>=|[-+*/^&=<>%(),:;{}[\]!@#'.?|~$\\]/y;

function at(re, s, i) { re.lastIndex = i; return re.exec(s); }
const point = (r, c) => ({
  r: r == null ? null : +r.replace('$', '') - 1, absR: !!r && r[0] === '$',
  c: c == null ? null : colIndex(c.replace('$', '')), absC: !!c && c[0] === '$'
});

/** 수식 문자열(= 제외)을 토큰으로 나눈다. */
export function tokenize(src) {
  const out = [];
  let i = 0, m;
  while (i < src.length) {
    if ((m = at(RE_WS, src, i))) out.push({ t: 'ws', x: m[0] });
    else if ((m = at(RE_STR, src, i))) out.push({ t: 'str', x: m[0] });
    else if ((m = at(RE_ERR, src, i))) out.push({ t: 'err', x: m[0] });
    else if ((m = at(RE_REF, src, i))) {
      const g = m.groups;
      let a, b = null, kind;
      if (g.c1) { a = point(g.r1, g.c1); kind = 'cell'; if (g.c2) { b = point(g.r2, g.c2); kind = 'range'; } }
      else if (g.cc1) { a = point(null, g.cc1); b = point(null, g.cc2); kind = 'col'; }
      else { a = point(g.rr1, null); b = point(g.rr2, null); kind = 'row'; }
      const raw = g.sheet || '';
      let sheet = null;
      if (raw) { sheet = raw.slice(0, -1); if (sheet[0] === "'") sheet = sheet.slice(1, -1).replace(/''/g, "'"); }
      const valid = [a, b].every(p => !p || ((p.r == null || (p.r >= 0 && p.r < MAX_R)) && (p.c == null || p.c < MAX_C)));
      out.push(valid ? { t: 'ref', x: m[0], raw, sheet, ext: raw.includes('['), a, b, kind } : { t: 'name', x: m[0] });
    }
    else if ((m = at(RE_NUM, src, i))) out.push({ t: 'num', x: m[0] });
    else if ((m = at(RE_NAME, src, i))) out.push({ t: 'name', x: m[0] });
    else if ((m = at(RE_OP, src, i))) out.push({ t: 'op', x: m[0] });
    else { out.push({ t: 'bad', x: src[i] }); i++; continue; }
    i += m[0].length;
  }
  return out;
}

const pt = p => (p.c == null ? '' : (p.absC ? '$' : '') + colName(p.c)) + (p.r == null ? '' : (p.absR ? '$' : '') + (p.r + 1));
const refText = t => t.raw + pt(t.a) + (t.b ? ':' + pt(t.b) : '');
function mapRefs(f, fn) {
  let changed = false;
  const s = tokenize(f).map(t => {
    if (t.t !== 'ref' || t.ext) return t.x;
    const n = fn(t);
    if (n === t) return t.x;
    changed = true;
    return n ? refText(n) : t.raw + '#REF!';
  }).join('');
  return changed ? s : f;
}

/** 복사/정렬처럼 수식 셀이 이동할 때 상대참조를 옮긴다. */
export function moveFormula(f, dr, dc) {
  if (!dr && !dc) return f;
  const mv = p => ({ ...p, r: p.r == null || p.absR ? p.r : p.r + dr, c: p.c == null || p.absC ? p.c : p.c + dc });
  const ok = p => !p || ((p.r == null || (p.r >= 0 && p.r < MAX_R)) && (p.c == null || (p.c >= 0 && p.c < MAX_C)));
  return mapRefs(f, t => { const n = { ...t, a: mv(t.a), b: t.b && mv(t.b) }; return ok(n.a) && ok(n.b) ? n : null; });
}

/** 구간 [lo,hi]가 at 위치의 n줄 삽입(n>0)/삭제(n<0)로 어떻게 변하는지. 완전히 지워지면 null */
export function shiftSpan(lo, hi, at, n) {
  if (n > 0) return [lo >= at ? lo + n : lo, hi >= at ? hi + n : hi];
  const end = at - n;
  const a = lo < at ? lo : lo < end ? at : lo + n;
  const b = hi < at ? hi : hi < end ? at - 1 : hi + n;
  return b < a ? null : [a, b];
}
export function shiftRange(m, axis, at, n) {
  const row = axis === 'r', s = shiftSpan(row ? m.r1 : m.c1, row ? m.r2 : m.c2, at, n);
  return s && (row ? { ...m, r1: s[0], r2: s[1] } : { ...m, c1: s[0], c2: s[1] });
}
/** 행/열 삽입·삭제에 맞춰 수식 참조를 고친다. */
export function shiftFormula(f, hostSheet, targetSheet, axis, at, n) {
  const tgt = targetSheet.toLowerCase();
  return mapRefs(f, t => {
    if ((t.sheet ?? hostSheet).toLowerCase() !== tgt || t.a[axis] == null) return t;
    const b = t.b || t.a, lo = Math.min(t.a[axis], b[axis]), hi = Math.max(t.a[axis], b[axis]);
    const s = shiftSpan(lo, hi, at, n);
    if (!s) return null;
    if (s[0] === lo && s[1] === hi) return t;
    return { ...t, a: { ...t.a, [axis]: s[0] }, b: t.b && { ...t.b, [axis]: s[1] } };
  });
}
const quote = n => /^[\p{L}_][\p{L}\p{N}_]*$/u.test(n) && !/^[A-Z]{1,3}\d+$/i.test(n) ? n : `'${n.replace(/'/g, "''")}'`;
export const renameSheetIn = (f, from, to) => mapRefs(f, t => t.sheet != null && t.sheet.toLowerCase() === from.toLowerCase() ? { ...t, sheet: to, raw: quote(to) + '!' } : t);

// 2010년 이후 추가된 함수는 파일 안에서 _xlfn. 접두어가 있어야 엑셀이 알아본다
const XLFN = new Set('IFNA IFS SWITCH CONCAT TEXTJOIN MAXIFS MINIFS XLOOKUP XMATCH DAYS STDEV.S STDEV.P VAR.S VAR.P RANK.EQ RANK.AVG PERCENTILE.INC PERCENTILE.EXC QUARTILE.INC MODE.SNGL NUMBERVALUE ISFORMULA FORMULATEXT ISOWEEKNUM LET UNIQUE SEQUENCE SORTBY TEXTBEFORE TEXTAFTER TEXTSPLIT VSTACK HSTACK TOCOL TOROW TAKE DROP CEILING.MATH FLOOR.MATH'.split(' '));
const XLWS = new Set(['FILTER', 'SORT']);
export const toFile = f => !/\p{L}\s*\(/u.test(f) ? f : (() => { const t = tokenize(f); return t.map((x, i) => { if (x.t !== 'name' || t[i + 1]?.x !== '(') return x.x; const u = x.x.toUpperCase(); return XLFN.has(u) ? '_xlfn.' + u : XLWS.has(u) ? '_xlfn._xlws.' + u : x.x; }).join(''); })();
export const fromFile = f => f.includes('_xl') ? tokenize(f).map(x => x.t === 'name' ? x.x.replace(/^_xlfn\.(_xlws\.)?/i, '') : x.x).join('') : f;
