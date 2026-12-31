// SPDX-License-Identifier: AGPL-3.0-or-later
// 업무 도구: 값 가져오기, 교차 검증, 합치기, 중복, 집계, 정리, 나누기
import { normKey, prep, GramIndex, similarity, KEY_OPTS } from './text.js';
import { parseNumber, parseDate, isDateFmt, plain, Err } from './value.js';
import { headerKey } from './table.js';

const SEP = '\u0001';
export class Cancelled extends Error {}
/** 긴 작업 중 화면이 멈추지 않도록 주기적으로 양보한다. tick(비율) → false면 취소 */
async function eachRow(n, tick, fn) {
  let t = Date.now();
  for (let i = 0; i < n; i++) {
    fn(i);
    if (tick && (i & 15) === 0 && Date.now() - t > 40) { if ((await tick(i / n)) === false) throw new Cancelled(); t = Date.now(); }
  }
}
const cellKey = (t, r, cols, o) => { const k = cols.map(c => normKey(t.cell(r, c), o)); return k.every(x => x === '') ? '' : k.join(SEP); };
export const keyText = (t, r, cols) => cols.map(c => plain(t.cell(r, c))).join(' / ');
function group(t, cols, o) { const m = new Map(); t.rows.forEach((r, i) => { const k = cellKey(t, r, cols, o); if (k) { const l = m.get(k); l ? l.push(i) : m.set(k, [i]); } }); return m; }

/** 두 표에서 '같은 자료'를 가리키는 열을 실제 값이 겹치는 정도로 추천한다. */
export function suggestKey(A, B) {
  const o = { ...KEY_OPTS, corp: true }, keys = (t, c, n) => t.rows.slice(0, n).map(r => normKey(t.cell(r, c), o)).filter(Boolean);
  const pack = (t, n) => t.headers.slice(0, 40).map(x => { const l = keys(t, x.c, n), s = new Set(l); return { x, s, uniq: l.length ? s.size / l.length : 0 }; });
  const a = pack(A, 300), b = pack(B, 5000);
  let best = null;
  for (const p of a) for (const q of b) {
    let hit = 0; for (const k of p.s) if (q.s.has(k)) hit++;
    const both = p.x.name + ' ' + q.x.name, over = p.s.size ? hit / p.s.size : 0, same = headerKey(p.x.name) === headerKey(q.x.name);
    const id = /번호|코드|아이디|\bid\b|사번|학번/i.test(both), name = /명|이름|상호|업체|기관|거래처/.test(both), weak = /지역|구분|금액|단가|수량|일자|날짜|비고|유형|상태|연번|순번|합계/.test(both);
    const score = (over * p.uniq * q.uniq + (same ? 0.15 : 0)) * (weak ? 0.5 : 1) * (id ? 1.3 : name ? 1.2 : 1);
    if (!best || score > best.score) best = { a: p.x.c, b: q.x.c, score, exact: over >= 0.98 || id };
  }
  // 법인 표기를 빼야만 같아지는 자료가 있으면 '똑같아야 함'으로는 놓치므로 유사 비교를 권한다
  if (best?.exact) { const raw = (t, c, n) => t.rows.slice(0, n).map(r => normKey(t.cell(r, c), KEY_OPTS)).filter(Boolean), q = new Set(raw(B, best.b, 5000)), l = [...new Set(raw(A, best.a, 300))], loose = new Set(keys(B, best.b, 5000)); if (l.some(k => !q.has(k)) && keys(A, best.a, 300).filter(k => loose.has(k)).length > raw(A, best.a, 300).filter(k => q.has(k)).length) best.exact = false; }
  return best;
}

/* ---------- 값 가져오기 ---------- */
/**
 * pairs: [{a, b, mode:'exact'|'fuzzy'}] — a는 대상 표, b는 참조 표의 열 번호
 * 결과 행: { r, status, cands:[{i,score}], pick } / i는 참조 표 rows의 순번
 * status: same 일치 · auto 유사 확정 · review 확인 필요 · none 없음 · empty 기준값 빈칸
 */
export async function match(A, B, pairs, { key = KEY_OPTS, auto = 0.9, review = 0.7, top = 5 } = {}, tick) {
  const ex = pairs.filter(p => p.mode !== 'fuzzy'), fz = pairs.filter(p => p.mode === 'fuzzy'), fo = { ...key, corp: true, space: true, symbol: true, case: true };
  const all = pairs.map(p => p.b), full = group(B, all, key), block = ex.length && fz.length ? group(B, ex.map(p => p.b), key) : null;
  const complete = (t, r, cols) => cols.every(c => normKey(t.cell(r, c), key) !== '');
  const idx = [];
  if (fz.length) for (const p of fz) {
    const cache = new Map();
    const items = B.rows.map(r => { const c = B.cell(r, p.b), raw = plain(c), k = normKey(c, fo); let q = cache.get(raw); if (!q) cache.set(raw, q = prep(raw, k)); return q; });
    idx.push(new GramIndex(items));
  }
  const memo = new Map(), out = [];
  await eachRow(A.rows.length, tick, n => {
    const r = A.rows[n], res = { r, status: 'none', cands: [], pick: null, dup: 0 };
    out.push(res);
    const ka = pairs.map(p => normKey(A.cell(r, p.a), key));
    if (ka.every(k => k === '')) { res.status = 'empty'; return; }
    if (ex.some(p => normKey(A.cell(r, p.a), key) === '')) { res.status = 'empty'; return; }
    const id = fz.map(p => plain(A.cell(r, p.a))).join(SEP) + SEP + ka.join(SEP), hit = memo.get(id);
    if (hit) { Object.assign(res, hit, { r }); return; }
    const same = full.get(ka.join(SEP));
    if (same && ka.every(k => k !== '')) Object.assign(res, { status: 'same', cands: same.slice(0, 20).map(i => ({ i, score: 1 })), pick: same[0], dup: same.length, rows: same });
    else if (fz.length) {
      let allow = null, pool = null;
      if (block) { const l = block.get(ex.map(p => normKey(A.cell(r, p.a), key)).join(SEP)); if (!l) { memo.set(id, res); return; } pool = l; const s = new Set(l); allow = i => s.has(i); }
      const qs = fz.map(p => { const c = A.cell(r, p.a); return prep(plain(c), normKey(c, fo)); });
      const lead = qs.findIndex(q => q.key);
      if (lead >= 0) {
        const min = fz.length > 1 ? review * 0.6 : review;
        const c0 = pool && pool.length <= 200 ? pool.map(i => ({ i, score: similarity(qs[lead], idx[lead].items[i]) })) : idx[lead].search(qs[lead], fz.length > 1 ? 40 : 20, min, allow);
        const cands = c0.map(({ i }) => {
          let s = 0, w = 0, blank = false;
          qs.forEach((q, k) => { const b = idx[k].items[i]; if (!q.key || !b.key) { blank = true; return; } s += similarity(q, b); w++; });
          const score = w ? s / w : 0;
          return { i, score: blank ? Math.min(score, auto - 0.01) : score };
        }).filter(c => c.score >= review).sort((x, y) => y.score - x.score || x.i - y.i);
        if (cands.length) {
          const sameKey = i => all.map(c => normKey(B.cell(B.rows[i], c), key)).join(SEP), k0 = sameKey(cands[0].i);
          const other = cands.find(c => sameKey(c.i) !== k0), rows = full.get(k0) || [cands[0].i];
          // 1·2순위가 비슷하면 점수가 높아도 사람이 확인하게 한다
          const clear = !other || cands[0].score - other.score >= 0.03;
          const seen = new Set();
          Object.assign(res, { status: cands[0].score >= auto && clear ? 'auto' : 'review', cands: cands.filter(c => { const k = sameKey(c.i); if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, top), dup: rows.length, rows });
          res.pick = res.status === 'auto' ? cands[0].i : null;
        }
      }
    }
    memo.set(id, res);
  });
  // 후보 선택을 바꿀 때도 같은 기준값을 가진 참조 행 묶음을 쓸 수 있도록 한다
  const rowsOf = i => complete(B, B.rows[i], all) ? full.get(cellKey(B, B.rows[i], all, key)) || [i] : [i];
  return { rows: out, rowsOf };
}
/** 참조 행 묶음에서 가져올 값. how: first|sum|join */
export function pickValue(B, idxs, c, how) {
  const cells = idxs.map(i => B.cell(B.rows[i], c));
  if (how === 'sum') { const n = cells.map(numOf).filter(x => x != null); return n.length ? { v: clean15(n.reduce((a, b) => a + b, 0)), s: fmtOnly(cells[0]) } : undefined; }
  if (how === 'join') { const t = [...new Set(cells.map(plain).filter(Boolean))]; return t.length > 1 ? { v: t.join(', ') } : valueCell(cells.find(x => x?.v != null)); }
  return valueCell(cells[0]);
}
export const clean15 = n => +n.toPrecision(15);
export const fmtOnly = c => c?.s?.numFmt && c.s.numFmt !== 'General' ? { numFmt: c.s.numFmt } : undefined;
/** 수식 대신 계산된 값과 숫자 형식만 옮긴다 */
export const valueCell = c => { if (c?.v == null) return undefined; const s = fmtOnly(c); return s ? { v: c.v, s } : { v: c.v }; };
export const numOf = c => typeof c?.v === 'number' ? c.v : typeof c?.v === 'string' ? parseNumber(c.v.replace(/원$/, '')) : null;

/* ---------- 교차 검증 ---------- */
export const VAL_OPTS = { tol: 0, space: true, zeroBlank: false, sumDup: false };
export function sameValue(a, b, o = VAL_OPTS) {
  const blank = c => c?.v == null || (typeof c.v === 'string' && !c.v.trim());
  const x = blank(a), y = blank(b);
  if (x && y) return { ok: true };
  if (x || y) return { ok: o.zeroBlank && numOf(x ? b : a) === 0 };
  if (a.v instanceof Err || b.v instanceof Err) return { ok: String(a.v) === String(b.v) };
  const day = c => typeof c.v === 'number' ? (isDateFmt(c.s?.numFmt) ? c.v : null) : typeof c.v === 'string' ? parseDate(c.v) : null, p = day(a), q = day(b);
  if (p != null && q != null) return { ok: Math.abs(p - q) < 1e-6 };
  const m = numOf(a), n = numOf(b);
  if (m != null && n != null) return { ok: Math.abs(m - n) <= o.tol + 1e-9 * Math.max(1, Math.abs(m)), delta: clean15(n - m) };
  const t = c => { const s = plain(c).normalize('NFKC'); return o.space ? s.replace(/\s+/g, '') : s.trim(); };
  return { ok: t(a) === t(b) };
}
/**
 * 기준 표와 비교 표들을 대조한다. others: [{t, label, keys:[{a,b}], vals:[{a,b}]}]
 * type: diff 값 다름 · onlyA 기준에만 · onlyB 비교에만 · dup 기준값 중복 · empty 기준값 빈칸
 */
export async function compare(A, others, { key = KEY_OPTS, ...val } = {}, tick) {
  const o = { ...VAL_OPTS, ...val }, recs = [], stats = [];
  for (let n = 0; n < others.length; n++) {
    const { t: B, label, keys, vals } = others[n], ca = keys.map(k => k.a), cb = keys.map(k => k.b);
    const ga = group(A, ca, key), gb = group(B, cb, key), st = { label, both: 0, same: 0, diff: 0, cells: 0, onlyA: 0, onlyB: 0, dup: 0, empty: 0 }, left = [], right = [];
    const add = x => recs.push({ src: n, label, ...x });
    const A1 = i => A.rows[i], B1 = i => B.rows[i];
    for (const [t, c, side] of [[A, ca, 'a'], [B, cb, 'b']]) for (const r of t.rows) if (!cellKey(t, r, c, key)) { st.empty++; add({ type: 'empty', side, [side]: r, key: '(빈칸)' }); }
    const entries = [...ga];
    await eachRow(entries.length, tick && (p => tick((n + p) / others.length)), i => {
      const [k, la] = entries[i], lb = gb.get(k), kt = keyText(A, A1(la[0]), ca);
      if (!lb) { st.onlyA++; left.push({ k, i: la[0], kt }); return; }
      st.both++;
      const dup = la.length > 1 || lb.length > 1;
      if (dup) { st.dup++; add({ type: 'dup', key: kt, a: A1(la[0]), b: B1(lb[0]), na: la.length, nb: lb.length }); }
      let bad = false;
      const test = (x, y, v, ra, rb) => { const q = sameValue(x, y, o); if (!q.ok) { bad = true; st.cells++; add({ type: 'diff', key: kt, a: ra, b: rb, ca: v.a, cb: v.b, va: valueCell(x), vb: valueCell(y), delta: q.delta }); } };
      for (const v of vals) {
        if (dup && o.sumDup) {
          const tot = (T, l, c) => { const q = l.map(z => numOf(T.cell(T.rows[z], c))).filter(z => z != null); return q.length ? { v: clean15(q.reduce((x, y) => x + y, 0)) } : null; };
          const x = tot(A, la, v.a), y = tot(B, lb, v.b);
          if (x && y) { test(x, y, v, A1(la[0]), B1(lb[0])); continue; }
        }
        for (let j = 0; j < Math.min(la.length, lb.length); j++) test(A.cell(A1(la[j]), v.a), B.cell(B1(lb[j]), v.b), v, A1(la[j]), B1(lb[j]));
      }
      if (bad) st.diff++; else st.same++;
    });
    for (const [k, lb] of gb) if (!ga.has(k)) { st.onlyB++; right.push({ k, i: lb[0], kt: keyText(B, B1(lb[0]), cb) }); }
    // 한쪽에만 있는 자료끼리 표기만 다른 짝이 있는지 제안
    const nk = x => prep(x.kt, x.k.split(SEP).join('')), pl = left.map(nk), pr = right.map(nk);
    const near = async (from, items, to) => { const ix = new GramIndex(items); const res = []; await eachRow(from.length, tick && (() => tick((n + 0.99) / others.length)), i => { const h = ix.search(from[i], 1, 0.75)[0]; res.push(h && { text: to[h.i].kt, score: h.score }); }); return res; };
    const sl = await near(pl, pr, right), sr = await near(pr, pl, left);
    left.forEach((x, i) => add({ type: 'onlyA', key: x.kt, a: A1(x.i), near: sl[i] }));
    right.forEach((x, i) => add({ type: 'onlyB', key: x.kt, b: B1(x.i), near: sr[i] }));
    stats.push(st);
  }
  return { recs, stats };
}

/* ---------- 합치기 ---------- */
export function mergeTables(list, { source = true } = {}) {
  const heads = [], ix = new Map();
  for (const { t } of list) for (const h of t.headers) { const k = h.blank ? '\0' + h.name : headerKey(h.name); if (!ix.has(k)) { ix.set(k, heads.length); heads.push(h.name); } }
  const off = source ? 2 : 0, rows = [[...(source ? ['원본 파일', '원본 시트'] : []), ...heads].map(v => ({ v }))];
  for (const { t, book, sheet } of list) for (const r of t.rows) {
    const o = source ? [{ v: book }, { v: sheet }] : [];
    for (const h of t.headers) { const c = valueCell(t.cell(r, h.c)); if (c) o[off + ix.get(h.blank ? '\0' + h.name : headerKey(h.name))] = c; }
    rows.push(o);
  }
  return rows;
}

/* ---------- 중복 ---------- */
export async function duplicates(t, cols, { key = KEY_OPTS, fuzzy = false, min = 0.85 } = {}, tick) {
  const groups = [];
  const g = [...group(t, cols, fuzzy ? { ...key, corp: true } : key)];
  if (!fuzzy) { for (const [, l] of g) if (l.length > 1) groups.push({ rows: l.map(i => ({ r: t.rows[i], score: 1 })) }); return groups; }
  const items = g.map(([k, l]) => prep(keyText(t, t.rows[l[0]], cols), k.split(SEP).join(''))), ix = new GramIndex(items), used = new Set();
  // 대표 행과 직접 비슷한 것만 묶는다(A≈B≈C로 이어 붙이면 엉뚱한 묶음이 커진다)
  await eachRow(g.length, tick, i => {
    if (used.has(i)) return;
    used.add(i);
    const rows = g[i][1].map(j => ({ r: t.rows[j], score: 1 }));
    for (const h of ix.search(items[i], 30, min, j => !used.has(j))) { used.add(h.i); for (const j of g[h.i][1]) rows.push({ r: t.rows[j], score: h.score }); }
    if (rows.length > 1) groups.push({ rows });
  });
  return groups;
}

/* ---------- 집계 ---------- */
const AGG = { sum: a => a.reduce((x, y) => x + y, 0), avg: a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : null, min: a => a.length ? a.reduce((x, y) => Math.min(x, y)) : null, max: a => a.length ? a.reduce((x, y) => Math.max(x, y)) : null };
export const AGG_NAME = { sum: '합계', avg: '평균', min: '최소', max: '최대', count: '건수', uniq: '고유 개수' };
export function aggregate(t, by, vals, { total = true } = {}) {
  const m = new Map(), name = c => t.headers.find(h => h.c === c).name;
  let bad = 0;
  for (const r of t.rows) { const k = by.map(c => plain(t.cell(r, c)).trim()).join(SEP); let g = m.get(k); if (!g) m.set(k, g = []); g.push(r); }
  for (const v of vals) if (v.fn in AGG) for (const r of t.rows) { const c = t.cell(r, v.c); if (c?.v != null && c.v !== '' && numOf(c) == null) bad++; }
  const calc = (rs, v) => {
    if (v.fn === 'count') return { v: rs.filter(r => { const x = t.cell(r, v.c)?.v; return x != null && x !== ''; }).length };
    if (v.fn === 'uniq') return { v: new Set(rs.map(r => normKey(t.cell(r, v.c))).filter(Boolean)).size };
    const x = AGG[v.fn](rs.map(r => numOf(t.cell(r, v.c))).filter(n => n != null));
    const f = fmtOnly(rs.map(r => t.cell(r, v.c)).find(c => c?.v != null));
    return x == null ? undefined : { v: clean15(x), s: f || { numFmt: v.fn === 'avg' ? '#,##0.00' : '#,##0' } };
  };
  const rows = [[...by.map(name), '건수', ...vals.map(v => `${name(v.c)} ${AGG_NAME[v.fn]}`)].map(v => ({ v }))];
  const col = new Intl.Collator('ko', { numeric: true });
  for (const [, rs] of [...m].sort((a, b) => col.compare(a[0], b[0]))) rows.push([...by.map(c => valueCell(t.cell(rs[0], c)) || { v: '(빈칸)' }), { v: rs.length }, ...vals.map(v => calc(rs, v))]);
  if (total && m.size) rows.push([{ v: '합계' }, ...by.slice(1).map(() => undefined), { v: t.rows.length }, ...vals.map(v => calc(t.rows, v))]);
  return { rows, bad, groups: m.size };
}

/* ---------- 정리 ---------- */
const digits = s => s.replace(/[\s().-]/g, '');
export const CLEANERS = {
  trim: ['앞뒤·중복 공백 제거', s => s.replace(/[\u00a0\u3000]/g, ' ').replace(/[^\S\r\n]+/g, ' ').trim()],
  nospace: ['모든 공백 제거', s => s.replace(/\s+/g, '')],
  newline: ['줄바꿈을 공백으로', s => s.replace(/\s*[\r\n]+\s*/g, ' ')],
  nfkc: ['전각 문자·㈜ 등을 일반 글자로', s => s.normalize('NFKC')],
  corp: ['법인 표기 통일: 주식회사·㈜ → (주)', s => s.replace(/주식회사|㈜|\(\s*주\s*\)/g, '(주)').replace(/\s*\(주\)\s*/g, '(주)')],
  number: ['글자로 된 숫자를 숫자로', s => { const n = parseNumber(s.replace(/\s|원$/g, '')); return n == null ? s : { v: n, f: '#,##0.######'.slice(0, Number.isInteger(n) ? 5 : 12) }; }],
  date: ['날짜 형식을 yyyy-mm-dd로', s => { const m = /^((?:19|20)\d\d)(\d\d)(\d\d)$/.exec(s.trim()), n = parseDate(m ? m.slice(1).join('-') : s); return n == null ? s : { v: n, f: 'yyyy-mm-dd' }; }, true],
  biz: ['사업자등록번호 000-00-00000', s => { const d = digits(s); return /^\d{10}$/.test(d) ? d.replace(/(...)(..)(.....)/, '$1-$2-$3') : s; }, true],
  phone: ['전화번호 하이픈 넣기', s => { let d = digits(s); if (/^1[016789]\d{7,8}$/.test(d)) d = '0' + d; const m = /^(02|0\d\d)(\d{3,4})(\d{4})$/.exec(d); return m ? m.slice(1).join('-') : /^1\d{7}$/.test(d) ? d.replace(/(....)(....)/, '$1-$2') : s; }, true],
  upper: ['영문 대문자로', s => s.toUpperCase()]
};
/** 바뀌는 셀만 반환. 수식 셀은 건드리지 않는다. */
export function cleanCells(sheet, coords, ops) {
  const out = [];
  for (const [r, c] of coords) {
    const x = sheet.get(r, c);
    if (x?.v == null || x.f != null || x.v instanceof Err || typeof x.v === 'boolean') continue;
    let v = x.v, nf = null;
    for (const k of ops) {
      const [, fn, num] = CLEANERS[k];
      if (typeof v === 'number') { if (!num || isDateFmt(nf || x.s?.numFmt)) continue; const y = fn(String(v)); if (y === String(v)) continue; if (typeof y === 'object') { v = y.v; nf = y.f; } else v = y; }
      else { const y = fn(v); if (typeof y === 'object') { v = y.v; nf = y.f; } else v = y; }
    }
    if (v === x.v && !nf) continue;
    const s = nf || (typeof v === 'string' && typeof x.v === 'number' && x.s?.numFmt) ? { ...x.s, numFmt: nf || '@' } : x.s;
    out.push({ s: sheet, r, c, cell: v === '' ? (s ? { v: null, s } : undefined) : { v, ...(s && { s }) } });
  }
  return out;
}

/* ---------- 나누기 ---------- */
export function splitTable(t, c) {
  const m = new Map();
  for (const r of t.rows) { const k = plain(t.cell(r, c)).trim() || '(빈칸)'; const l = m.get(k); l ? l.push(r) : m.set(k, [r]); }
  const head = t.headers.map(h => ({ v: h.name }));
  return [...m].map(([name, rs]) => ({ name, rows: [head.slice(), ...rs.map(r => t.headers.map(h => valueCell(t.cell(r, h.c))))] }));
}
