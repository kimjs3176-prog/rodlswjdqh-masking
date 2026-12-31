// SPDX-License-Identifier: AGPL-3.0-or-later
// 수식 해석기. 지원하지 않는 함수는 Unsupported를 던져 기존 계산값을 보존하게 한다.
import { tokenize, MAX_R, MAX_C } from './refs.js';
import { Err, err, toSerial, fromSerial, ymd, parseDate, parseNumber, formatValue } from './value.js';

export class Unsupported extends Error {}
export class Need extends Error { constructor(cells) { super(); this.cells = cells; } }

const NA = err('#N/A'), VAL = err('#VALUE!'), DIV = err('#DIV/0!'), REF = err('#REF!'), NUM = err('#NUM!');

/* ---------- 구문 분석 ---------- */
const PREC = { '=': 1, '<>': 1, '<': 1, '>': 1, '<=': 1, '>=': 1, '&': 2, '+': 3, '-': 3, '*': 4, '/': 4, '^': 5 };
export function parse(src) {
  const tk = tokenize(src).filter(t => t.t !== 'ws');
  let i = 0;
  const peek = () => tk[i]?.t === 'op' ? tk[i].x : null;
  const eat = x => { if (peek() !== x) throw new Unsupported('구문'); i++; };
  function expr(p) {
    let l = unary();
    for (;;) {
      const o = peek(), q = PREC[o];
      if (!q || q <= p) return l;
      i++; l = { k: 'bin', o, l, r: expr(q) };
    }
  }
  function unary() {
    const o = peek();
    if (o === '-' || o === '+') { i++; return { k: 'un', o, x: unary() }; }
    let x = prim();
    while (peek() === '%') { i++; x = { k: 'pct', x }; }
    return x;
  }
  function prim() {
    const t = tk[i++];
    if (!t) throw new Unsupported('구문');
    if (t.t === 'num') return { k: 'v', v: +t.x };
    if (t.t === 'str') return { k: 'v', v: t.x.slice(1, -1).replace(/""/g, '"') };
    if (t.t === 'err') return { k: 'v', v: err(t.x.toUpperCase()) };
    if (t.t === 'ref') { if (t.ext) throw new Unsupported('외부 파일 참조'); return { k: 'ref', t }; }
    if (t.t === 'op' && t.x === '(') { const e = expr(0); eat(')'); return e; }
    if (t.t === 'name') {
      if (peek() === '(') {
        i++;
        const args = [];
        if (peek() === ')') i++;
        else for (;;) {
          args.push(peek() === ',' || peek() === ')' ? { k: 'v', v: null } : expr(0));
          if (peek() === ',') { i++; continue; }
          eat(')'); break;
        }
        return { k: 'fn', n: t.x.toUpperCase().replace(/^_XLFN\.(_XLWS\.)?/, ''), args };
      }
      if (/^(true|false)$/i.test(t.x)) return { k: 'v', v: /^t/i.test(t.x) };
      return { k: 'name', n: t.x };
    }
    throw new Unsupported('구문');
  }
  const e = expr(0);
  if (i < tk.length) throw new Unsupported('구문');
  return e;
}

/* ---------- 값 도우미 ---------- */
class Bail extends Error { constructor(v) { super(); this.v = v; } }
const bad = v => { throw new Bail(v); };
const isArr = Array.isArray;
export function num(v) {
  if (typeof v === 'number') return v;
  if (v == null) return 0;
  if (typeof v === 'boolean') return +v;
  if (v instanceof Err) bad(v);
  const s = v.trim(), n = parseNumber(s) ?? (s !== '' && !isNaN(+s) ? +s : null) ?? parseDate(s);
  return n ?? bad(VAL);
}
const str = v => v == null ? '' : v instanceof Err ? bad(v) : typeof v === 'boolean' ? (v ? 'TRUE' : 'FALSE') : typeof v === 'number' ? String(+v.toPrecision(15)) : v;
const bool = v => v instanceof Err ? bad(v) : typeof v === 'string' ? (/^true$/i.test(v) ? true : /^false$/i.test(v) ? false : bad(VAL)) : !!v;
const rank = v => typeof v === 'number' ? 0 : typeof v === 'string' ? 1 : 2;
function cmp(a, b) {
  if (a instanceof Err) bad(a);
  if (b instanceof Err) bad(b);
  if (a == null) a = b == null ? 0 : typeof b === 'string' ? '' : typeof b === 'boolean' ? false : 0;
  if (b == null) b = typeof a === 'string' ? '' : typeof a === 'boolean' ? false : 0;
  if (rank(a) !== rank(b)) return rank(a) - rank(b);
  if (typeof a === 'string') { a = a.toLowerCase(); b = b.toLowerCase(); }
  return a < b ? -1 : a > b ? 1 : 0;
}
const wildcard = s => new RegExp('^' + s.replace(/~([*?~])|([*?])|([.+^${}()|[\]\\])/g, (_, e, w, x) => e ? '\\' + e : w ? (w === '*' ? '[^]*' : '[^]') : '\\' + x) + '$', 'i');
export function criterion(c) {
  if (typeof c === 'number') return v => v === c || (typeof v === 'string' && parseNumber(v) === c);
  if (typeof c === 'boolean') return v => v === c;
  if (c == null) return v => v === 0;
  if (c instanceof Err) return v => v === c;
  const [, op, rest] = /^(<>|<=|>=|=|<|>)?([^]*)$/.exec(c);
  const n = parseNumber(rest) ?? parseDate(rest);
  if (op && op !== '=' && op !== '<>') {
    const t = { '<': x => x < 0, '>': x => x > 0, '<=': x => x <= 0, '>=': x => x >= 0 }[op];
    return n != null ? v => typeof v === 'number' && t(v - n) : v => typeof v === 'string' && t(cmp(v, rest));
  }
  let eq;
  if (n != null) eq = v => v === n || (typeof v === 'string' && parseNumber(v) === n);
  else if (rest === '') eq = op ? v => v == null : v => v == null || v === '';
  else { const re = wildcard(rest); eq = v => typeof v === 'string' && re.test(v); }
  return op === '<>' ? v => !eq(v) : eq;
}
const round = (x, d, f = Math.round) => {
  const s = Math.sign(x), a = Math.abs(x), y = +(a + 'e' + d);
  if (Number.isNaN(y)) { const m = 10 ** d; return s * f(+(a * m).toPrecision(15)) / m; }
  return s * +(f(+y.toPrecision(15)) + 'e' + -d);
};

/* ---------- 함수 ---------- */
// 인자는 스칼라 또는 2차원 배열(범위)로 넘어온다. 범위 배열에는 .range가 붙는다.
const flat = args => { const o = []; for (const a of args) if (isArr(a)) for (const r of a) for (const v of r) o.push(v); else o.push(a); return o; };
const nums = args => {
  const o = [];
  for (const a of args) {
    if (isArr(a)) { for (const r of a) for (const v of r) if (typeof v === 'number') o.push(v); else if (v instanceof Err) bad(v); }
    else o.push(num(a));
  }
  return o;
};
const one = a => isArr(a) ? (a.length === 1 && a[0].length === 1 ? a[0][0] : (() => { throw new Unsupported('배열'); })()) : a;
const arr = a => isArr(a) ? a : [[a]];
const sum = a => { let s = 0; for (const x of a) s += x; return s; };
const N = a => num(one(a)), S = a => str(one(a));
const ifs = (pairs, shape) => {
  const tests = [];
  for (let i = 0; i < pairs.length; i += 2) {
    const rg = arr(pairs[i]);
    if (rg.length !== shape.length || rg[0].length !== shape[0].length) bad(VAL);
    tests.push([rg, criterion(one(pairs[i + 1]))]);
  }
  const hit = [];
  for (let r = 0; r < shape.length; r++) for (let c = 0; c < shape[0].length; c++) if (tests.every(([g, t]) => t(g[r][c]))) hit.push([r, c]);
  return hit;
};
// 같은 범위를 행마다 다시 훑지 않도록, 단순 일치 조건은 색인으로 찾는다
function hits(g, crit, ctx) {
  const a = arr(g), c = one(crit);
  const plainText = typeof c === 'string' && c !== '' && !/^[<>=]|[*?~]/.test(c) && parseNumber(c) == null && parseDate(c) == null;
  if (!ctx || (!plainText && typeof c !== 'number')) return ifs([a, c], a);
  const m = ctx.crit || (ctx.crit = new Map()); let ix = m.get(a);
  if (!ix) {
    m.set(a, ix = new Map());
    const put = (k, v) => { const l = ix.get(k); l ? l.push(v) : ix.set(k, [v]); };
    a.forEach((row, r) => row.forEach((v, k) => { if (typeof v === 'number') put('n' + v, [r, k]); else if (typeof v === 'string') { put('s' + v.toLowerCase(), [r, k]); const n = parseNumber(v); if (n != null) put('n' + n, [r, k]); } }));
  }
  return ix.get(plainText ? 's' + c.toLowerCase() : 'n' + c) || [];
}
const pickNums = (hit, rg) => { const o = []; for (const [r, c] of hit) { const v = rg[r]?.[c]; if (typeof v === 'number') o.push(v); else if (v instanceof Err) bad(v); } return o; };
const avg = a => a.length ? sum(a) / a.length : bad(DIV);
const lookKey = v => typeof v === 'string' ? 's' + v.toLowerCase() : typeof v + v;
function findExact(list, x, ctx) {
  if (x instanceof Err) bad(x);
  if (x == null) x = 0;
  if (typeof x === 'string' && /[*?~]/.test(x)) { const re = wildcard(x); return list.findIndex(v => typeof v === 'string' && re.test(v)); }
  let ix = ctx.lookup.get(list);
  if (!ix) { ix = new Map(); list.forEach((v, i) => { if (v != null) { const k = lookKey(v); if (!ix.has(k)) ix.set(k, i); } }); ctx.lookup.set(list, ix); }
  return ix.get(lookKey(x)) ?? -1;
}
function findApprox(list, x) { // 오름차순 정렬 가정: x 이하의 마지막 값
  let at = -1;
  for (let i = 0; i < list.length; i++) { const v = list[i]; if (v == null || v instanceof Err || rank(v) !== rank(x ?? 0)) continue; if (cmp(v, x) <= 0) at = i; else break; }
  return at;
}
const column = (a, c, ctx) => { let m = ctx.cols.get(a); if (!m) ctx.cols.set(a, m = {}); return m[c] || (m[c] = a.map(r => r[c])); };
const addMonths = (n, m) => { const d = fromSerial(Math.floor(n)), y = d.getUTCFullYear(), k = d.getUTCMonth() + m; const last = new Date(Date.UTC(y, k + 1, 0)).getUTCDate(); return toSerial(new Date(Date.UTC(y, k, Math.min(d.getUTCDate(), last)))); };
const datePart = f => a => { const n = N(a); if (n < 0) bad(NUM); return f(fromSerial(n)); };
const localNow = () => { const d = new Date(); return toSerial(new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()))); };
const stdev = (a, k) => { if (a.length <= k) bad(DIV); const m = avg(a); return Math.sqrt(sum(a.map(x => (x - m) ** 2)) / (a.length - k)); };
const SUBT = { 1: a => avg(nums([a])), 2: a => nums([a]).length, 3: a => flat([a]).filter(v => v != null).length, 4: a => F.MAX([a]), 5: a => F.MIN([a]), 9: a => sum(nums([a])) };

const F = {
  SUM: a => sum(nums(a)), AVERAGE: a => avg(nums(a)),
  COUNT: a => flat(a).filter(v => typeof v === 'number').length, COUNTA: a => flat(a).filter(v => v != null).length,
  COUNTBLANK: a => flat(a).filter(v => v == null || v === '').length,
  MIN: a => { const n = nums(a); return n.length ? n.reduce((x, y) => x < y ? x : y) : 0; },
  MAX: a => { const n = nums(a); return n.length ? n.reduce((x, y) => x > y ? x : y) : 0; },
  MEDIAN: a => { const n = nums(a).sort((x, y) => x - y), h = n.length >> 1; return n.length ? (n.length % 2 ? n[h] : (n[h - 1] + n[h]) / 2) : bad(NUM); },
  PRODUCT: a => { const n = nums(a); return n.length ? n.reduce((x, y) => x * y, 1) : 0; },
  STDEV: a => stdev(nums(a), 1), 'STDEV.S': a => stdev(nums(a), 1), STDEVP: a => stdev(nums(a), 0), 'STDEV.P': a => stdev(nums(a), 0),
  LARGE: ([a, k]) => { const n = nums([a]).sort((x, y) => y - x); return n[Math.ceil(N(k)) - 1] ?? bad(NUM); },
  SMALL: ([a, k]) => { const n = nums([a]).sort((x, y) => x - y); return n[Math.ceil(N(k)) - 1] ?? bad(NUM); },
  RANK: ([x, a, o]) => { const v = N(x), n = nums([a]); if (!n.includes(v)) bad(NA); return 1 + n.filter(y => o !== undefined && N(o) ? y < v : y > v).length; },
  SUMPRODUCT: a => {
    const m = a.map(arr), h = m[0].length, w = m[0][0].length;
    if (m.some(x => x.length !== h || x[0].length !== w)) bad(VAL);
    let s = 0;
    for (let r = 0; r < h; r++) for (let c = 0; c < w; c++) { let p = 1; for (const x of m) { const v = x[r][c]; if (v instanceof Err) bad(v); p *= typeof v === 'number' ? v : 0; } s += p; }
    return s;
  },
  ROUND: ([x, d]) => round(N(x), Math.trunc(N(d))), ROUNDUP: ([x, d]) => round(N(x), Math.trunc(N(d)), Math.ceil),
  ROUNDDOWN: ([x, d]) => round(N(x), Math.trunc(N(d)), Math.floor), TRUNC: ([x, d]) => round(N(x), d === undefined ? 0 : N(d), Math.floor),
  INT: ([x]) => Math.floor(N(x)), ABS: ([x]) => Math.abs(N(x)), SIGN: ([x]) => Math.sign(N(x)),
  MOD: ([x, y]) => { const b = N(y), a = N(x); return b ? a - b * Math.floor(a / b) : bad(DIV); },
  SQRT: ([x]) => { const n = N(x); return n < 0 ? bad(NUM) : Math.sqrt(n); }, POWER: ([x, y]) => N(x) ** N(y),
  SUMIF: ([g, c, s], ctx) => { const a = arr(g); if (s && isArr(s) && (s.length !== a.length || s[0].length !== a[0].length)) throw new Unsupported('SUMIF 범위 크기'); return sum(pickNums(hits(a, c, ctx), s === undefined ? a : arr(s))); },
  AVERAGEIF: ([g, c, s]) => { const a = arr(g); return avg(pickNums(ifs([a, c], a), s === undefined ? a : arr(s))); },
  COUNTIF: ([g, c], ctx) => hits(g, c, ctx).length, COUNTIFS: a => ifs(a, arr(a[0])).length,
  SUMIFS: ([s, ...p]) => sum(pickNums(ifs(p, arr(s)), arr(s))), AVERAGEIFS: ([s, ...p]) => avg(pickNums(ifs(p, arr(s)), arr(s))),
  MAXIFS: ([s, ...p]) => pickNums(ifs(p, arr(s)), arr(s)).sort((x, y) => y - x)[0] ?? 0,
  MINIFS: ([s, ...p]) => pickNums(ifs(p, arr(s)), arr(s)).sort((x, y) => x - y)[0] ?? 0,
  AND: a => { const o = []; for (const x of a) if (isArr(x)) { for (const r of x) for (const v of r) if (v instanceof Err) bad(v); else if (typeof v === 'boolean' || typeof v === 'number') o.push(bool(v)); } else if (x != null) o.push(bool(x)); return o.length ? o.every(Boolean) : bad(VAL); },
  OR: a => { const o = []; for (const x of a) if (isArr(x)) { for (const r of x) for (const v of r) if (v instanceof Err) bad(v); else if (typeof v === 'boolean' || typeof v === 'number') o.push(bool(v)); } else if (x != null) o.push(bool(x)); return o.length ? o.some(Boolean) : bad(VAL); },
  NOT: ([x]) => !bool(one(x)),
  VLOOKUP: ([x, t, k, m], ctx) => {
    const a = arr(t), c = Math.trunc(N(k)) - 1;
    if (c < 0) bad(VAL); if (c >= a[0].length) bad(REF);
    const key = one(x), list = column(a, 0, ctx), i = m === undefined || bool(one(m)) ? findApprox(list, key) : findExact(list, key, ctx);
    return i < 0 ? NA : a[i][c] ?? 0;
  },
  HLOOKUP: ([x, t, k, m], ctx) => {
    const a = arr(t), r = Math.trunc(N(k)) - 1;
    if (r < 0) bad(VAL); if (r >= a.length) bad(REF);
    const i = m === undefined || bool(one(m)) ? findApprox(a[0], one(x)) : findExact(a[0], one(x), ctx);
    return i < 0 ? NA : a[r][i] ?? 0;
  },
  XLOOKUP: ([x, l, t, nf, mode, dir], ctx) => {
    if ((mode !== undefined && one(mode) != null && N(mode) !== 0) || (dir !== undefined && one(dir) != null && N(dir) !== 1)) throw new Unsupported('XLOOKUP 옵션');
    const L = arr(l), T = arr(t), v = L[0].length === 1, i = findExact(v ? column(L, 0, ctx) : L[0], one(x), ctx);
    if (i < 0) return nf === undefined ? NA : one(nf);
    return v ? (T[i].length === 1 ? T[i][0] ?? 0 : [T[i]]) : T.length === 1 ? T[0][i] ?? 0 : T.map(r => [r[i]]);
  },
  MATCH: ([x, l, m], ctx) => {
    const L = arr(l), list = L[0].length === 1 ? column(L, 0, ctx) : L[0], t = m === undefined ? 1 : N(m);
    if (t < 0) throw new Unsupported('MATCH -1');
    const i = t ? findApprox(list, one(x)) : findExact(list, one(x), ctx);
    return i < 0 ? NA : i + 1;
  },
  INDEX: ([t, r, c]) => {
    const a = arr(t); let i = N(r), j = c === undefined ? 0 : N(c);
    if (c === undefined && a.length === 1) { j = i; i = 1; }
    if (i < 0 || j < 0) bad(VAL); if (i > a.length || j > a[0].length) bad(REF);
    if (!j && a[0].length === 1) j = 1; if (!i && a.length === 1) i = 1;
    return i && j ? a[i - 1][j - 1] ?? 0 : i ? [a[i - 1]] : j ? a.map(x => [x[j - 1]]) : a;
  },
  CONCATENATE: a => a.map(S).join(''), CONCAT: a => flat(a).map(str).join(''),
  TEXTJOIN: ([d, skip, ...r]) => { const s = bool(one(skip)); return flat(r).map(str).filter(x => !s || x !== '').join(S(d)); },
  LEFT: ([s, n]) => { const k = n === undefined ? 1 : Math.trunc(N(n)); if (k < 0) bad(VAL); return S(s).slice(0, k); }, RIGHT: ([s, n]) => { const t = S(s), k = n === undefined ? 1 : Math.trunc(N(n)); if (k < 0) bad(VAL); return k ? t.slice(-k) : ''; },
  MID: ([s, i, n]) => { const a = N(i), k = N(n); if (a < 1 || k < 0) bad(VAL); return S(s).slice(a - 1, a - 1 + k); },
  LEN: ([s]) => S(s).length, TRIM: ([s]) => S(s).replace(/ +/g, ' ').trim(), UPPER: ([s]) => S(s).toUpperCase(), LOWER: ([s]) => S(s).toLowerCase(),
  CLEAN: ([s]) => S(s).replace(/[\x00-\x1f]/g, ''),
  SUBSTITUTE: ([s, a, b, n]) => { const t = S(s), x = S(a), y = S(b); if (n !== undefined && Math.trunc(N(n)) < 1) bad(VAL); if (!x) return t; if (n === undefined) return t.split(x).join(y); let i = -1, k = Math.trunc(N(n)); while (k-- > 0) { i = t.indexOf(x, i + 1); if (i < 0) return t; } return t.slice(0, i) + y + t.slice(i + x.length); },
  REPLACE: ([s, i, n, t]) => { const x = S(s), a = N(i) - 1; return x.slice(0, a) + S(t) + x.slice(a + N(n)); },
  FIND: ([a, s, i]) => { const st = i === undefined ? 0 : Math.trunc(N(i)) - 1; if (st < 0) bad(VAL); const k = S(s).indexOf(S(a), st); return k < 0 ? VAL : k + 1; },
  SEARCH: ([a, s, i]) => { const st = i === undefined ? 0 : Math.trunc(N(i)) - 1; if (st < 0) bad(VAL); const src = wildcard(S(a)).source.slice(1, -1), k = S(s).slice(st).search(new RegExp(src, 'i')); return k < 0 ? VAL : k + st + 1; },
  TEXT: ([v, f]) => { const x = one(v), n = typeof x === 'string' ? parseNumber(x) ?? parseDate(x) ?? x : x ?? 0; if (n instanceof Err) bad(n); return formatValue(n, S(f)); },
  VALUE: ([s]) => N(s), EXACT: ([a, b]) => S(a) === S(b), REPT: ([s, n]) => S(s).repeat(Math.max(0, N(n))),
  DATE: ([y, m, d]) => { const Y = N(y); return ymd(Y < 1900 ? Y + 1900 : Y, N(m), N(d)); }, DATEVALUE: ([s]) => parseDate(S(s)) ?? VAL,
  YEAR: ([a]) => datePart(d => d.getUTCFullYear())(a), MONTH: ([a]) => datePart(d => d.getUTCMonth() + 1)(a), DAY: ([a]) => datePart(d => d.getUTCDate())(a),
  HOUR: ([a]) => datePart(d => d.getUTCHours())(a), MINUTE: ([a]) => datePart(d => d.getUTCMinutes())(a),
  TODAY: () => Math.floor(localNow()), NOW: localNow,
  WEEKDAY: ([a, t]) => { const w = datePart(d => d.getUTCDay())(a), k = t === undefined ? 1 : N(t); return k === 1 ? w + 1 : k === 2 ? (w + 6) % 7 + 1 : k === 3 ? (w + 6) % 7 : bad(NUM); },
  EDATE: ([a, m]) => addMonths(N(a), Math.trunc(N(m))),
  EOMONTH: ([a, m]) => { const d = fromSerial(N(a)); return toSerial(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + Math.trunc(N(m)) + 1, 0))); },
  DAYS: ([a, b]) => Math.floor(N(a)) - Math.floor(N(b)),
  DATEDIF: ([a, b, u]) => {
    const x = Math.floor(N(a)), y = Math.floor(N(b)); if (x > y) bad(NUM);
    const p = fromSerial(x), q = fromSerial(y), m = (q.getUTCFullYear() - p.getUTCFullYear()) * 12 + q.getUTCMonth() - p.getUTCMonth() - (q.getUTCDate() < p.getUTCDate() ? 1 : 0);
    const k = S(u).toUpperCase(); if (k === 'D') return y - x; if (k === 'M') return m; if (k === 'Y') return Math.floor(m / 12); if (k === 'YM') return m % 12;
    throw new Unsupported('DATEDIF');
  },
  ISBLANK: ([a]) => one(a) == null, ISNUMBER: ([a]) => typeof one(a) === 'number', ISTEXT: ([a]) => typeof one(a) === 'string',
  ISERROR: ([a]) => one(a) instanceof Err, ISERR: ([a]) => { const v = one(a); return v instanceof Err && v !== NA; }, ISNA: ([a]) => one(a) === NA,
  NA: () => NA, ROWS: ([a]) => arr(a).length, COLUMNS: ([a]) => arr(a)[0].length
};
F['RANK.EQ'] = F.RANK;
const TAKES_ERR = new Set(['ISERROR', 'ISERR', 'ISNA', 'ISBLANK', 'ISNUMBER', 'ISTEXT', 'COUNT', 'COUNTA', 'COUNTIF', 'COUNTIFS', 'COUNTBLANK', 'SUMIF', 'SUMIFS', 'AVERAGEIF', 'AVERAGEIFS', 'INDEX', 'VLOOKUP', 'HLOOKUP', 'MATCH', 'XLOOKUP', 'MAXIFS', 'MINIFS']);
const SKIPS = new Set(['SUM', 'AVERAGE', 'COUNT', 'MIN', 'MAX', 'MEDIAN', 'PRODUCT', 'STDEV', 'STDEV.S', 'STDEVP', 'STDEV.P', 'LARGE', 'SMALL']);
export const FUNCTIONS = [...Object.keys(F), 'IF', 'IFS', 'IFERROR', 'IFNA', 'SWITCH', 'CHOOSE', 'ROW', 'COLUMN', 'SUBTOTAL'].sort();

/* ---------- 계산 ---------- */
const lift = (f, a, b) => {
  if (!isArr(a) && !isArr(b)) return f(a, b);
  const A = arr(a), B = arr(b), h = Math.max(A.length, B.length), w = Math.max(A[0].length, B[0].length), o = [];
  for (let r = 0; r < h; r++) { const q = []; for (let c = 0; c < w; c++) {
    const x = A[A.length === 1 ? 0 : r]?.[A[0].length === 1 ? 0 : c], y = B[B.length === 1 ? 0 : r]?.[B[0].length === 1 ? 0 : c];
    try { q.push(f(x, y)); } catch (e) { if (e instanceof Bail) q.push(e.v); else throw e; }
  } o.push(q); }
  return o;
};
const OPS = {
  '+': (a, b) => num(a) + num(b), '-': (a, b) => num(a) - num(b), '*': (a, b) => num(a) * num(b),
  '/': (a, b) => { const y = num(b), x = num(a); return y ? x / y : bad(DIV); }, '^': (a, b) => { const v = num(a) ** num(b); return isFinite(v) ? v : bad(NUM); },
  '&': (a, b) => str(a) + str(b), '=': (a, b) => cmp(a, b) === 0, '<>': (a, b) => cmp(a, b) !== 0,
  '<': (a, b) => cmp(a, b) < 0, '>': (a, b) => cmp(a, b) > 0, '<=': (a, b) => cmp(a, b) <= 0, '>=': (a, b) => cmp(a, b) >= 0
};
/** 토큰 참조를 실제 시트 구간으로. ctx.sheet(name) → 시트 */
export function resolve(t, host, ctx) {
  const sheet = t.sheet == null ? host : ctx.sheet(t.sheet);
  if (!sheet) return null;
  const b = t.b || t.a;
  return { sheet, r1: Math.min(t.a.r ?? 0, b.r ?? 0), r2: t.a.r == null ? MAX_R - 1 : Math.max(t.a.r, b.r), c1: Math.min(t.a.c ?? 0, b.c ?? 0), c2: t.a.c == null ? MAX_C - 1 : Math.max(t.a.c, b.c) };
}
export function nameNode(n, ctx) {
  const d = ctx.name(n);
  if (d == null) throw new Unsupported('이름 ' + n);
  const e = parse(d);
  if (e.k !== 'ref') throw new Unsupported('이름');
  return e;
}
function ev(n, h, ctx) {
  switch (n.k) {
    case 'v': return n.v;
    case 'ref': { const g = resolve(n.t, h.sheet, ctx); return !g ? bad(REF) : n.t.kind === 'cell' ? ctx.get(g.sheet, g.r1, g.c1) : ctx.range(g); }
    case 'name': { const e = nameNode(n.n, ctx); return ev(e, h, ctx); }
    case 'un': { const v = ev(n.x, h, ctx); return n.o === '-' ? lift(a => -num(a), v) : v; }
    case 'pct': return lift(a => num(a) / 100, ev(n.x, h, ctx));
    case 'bin': return lift(OPS[n.o], ev(n.l, h, ctx), ev(n.r, h, ctx));
    case 'fn': return call(n, h, ctx);
  }
}
const safe = (n, h, ctx) => { try { return ev(n, h, ctx); } catch (e) { if (e instanceof Bail) return e.v; throw e; } };
function call(n, h, ctx) {
  const a = n.args, val = i => ev(a[i], h, ctx);
  switch (n.n) {
    case 'IF': return bool(one(val(0))) ? val(1) ?? 0 : a[2] ? val(2) ?? 0 : false;
    case 'IFS': for (let i = 0; i + 1 < a.length; i += 2) if (bool(one(val(i)))) return val(i + 1); return NA;
    case 'IFERROR': { const v = safe(a[0], h, ctx); return one(v) instanceof Err ? val(1) : v; }
    case 'IFNA': { const v = safe(a[0], h, ctx); return one(v) === NA ? val(1) : v; }
    case 'SWITCH': { const v = one(val(0)); let i = 1; for (; i + 1 < a.length; i += 2) if (cmp(v, one(val(i))) === 0) return val(i + 1); return i < a.length ? val(i) : NA; }
    case 'CHOOSE': { const i = Math.trunc(num(one(val(0)))); return a[i] && i > 0 ? val(i) : bad(VAL); }
    case 'ROW': case 'COLUMN': {
      const ax = n.n === 'ROW' ? 'r' : 'c';
      if (!a.length) return h[ax] + 1;
      if (a[0].k !== 'ref' || a[0].t.a[ax] == null) throw new Unsupported(n.n);
      return a[0].t.a[ax] + 1;
    }
    case 'SUBTOTAL': {
      const mode = num(one(val(0))), f = SUBT[mode % 100];
      if (!f || a.length !== 2 || a[1].k !== 'ref') throw new Unsupported('SUBTOTAL');
      return f(ctx.range(resolve(a[1].t, h.sheet, ctx) || bad(REF), mode));
    }
  }
  const f = Object.hasOwn(F, n.n) ? F[n.n] : null;
  if (!f) throw new Unsupported(n.n);
  // 셀 하나짜리 참조도 범위처럼 다뤄 빈칸·글자를 건너뛴다(엑셀과 동일)
  const args = a.map((_, i) => SKIPS.has(n.n) && a[i].k === 'ref' && a[i].t.kind === 'cell' ? [[val(i)]] : TAKES_ERR.has(n.n) ? safe(a[i], h, ctx) : val(i));
  if (!TAKES_ERR.has(n.n)) for (const v of args) if (v instanceof Err) bad(v);
  return f(args, ctx);
}
/** 최종 값. h = {sheet,r,c} */
export function evaluate(ast, h, ctx) {
  let v = safe(ast, h, ctx);
  if (isArr(v)) v = one(v);
  if (typeof v === 'number' && !isFinite(v)) return NUM;
  return v ?? 0;
}
export function refsOf(ast, ctx, out = []) {
  if (ast.k === 'ref') out.push(ast.t);
  else if (ast.k === 'name') out.push(nameNode(ast.n, ctx).t);
  else for (const x of [ast.l, ast.r, ast.x, ...(ast.args || [])]) if (x) refsOf(x, ctx, out);
  return out;
}
