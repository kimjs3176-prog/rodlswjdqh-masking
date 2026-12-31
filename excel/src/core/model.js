// SPDX-License-Identifier: AGPL-3.0-or-later
// 문서 모델. 셀 객체 { v: 값, f?: 수식, s?: ExcelJS 서식, x?: 원본 값(서식 있는 글자·링크·배열수식), u?: 계산 보류 }는 불변으로 다룬다.
import { shiftFormula, shiftRange, moveFormula, renameSheetIn, MAX_C, parseRange, rangeAddr } from './refs.js';
import { parse, evaluate, refsOf, resolve, Unsupported, Need } from './formula.js';
import { err } from './value.js';

let uid = 0;
const nextId = () => ++uid;
const EMPTY = new Set();

export class Sheet {
  constructor(name) {
    Object.assign(this, { id: nextId(), name, rows: [], merges: [], colW: [], rowH: new Map(), hiddenCols: new Set(), hiddenRows: new Set(), freeze: { r: 0, c: 0 }, filter: null, filterHidden: EMPTY, meta: {}, ws: null, touched: new Set(), rewrite: false, book: null });
  }
  get(r, c) { return this.rows[r]?.[c]; }
  _set(r, c, cell) {
    (this.rows[r] || (this.rows[r] = []))[c] = cell;
    this.touched.add(r * MAX_C + c);
  }
  get maxR() { return this.rows.length; }
  get maxC() { let m = 0; for (const r of this.rows) if (r && r.length > m) m = r.length; return m; }
  /** 값이 있는 영역의 끝 */
  used() {
    let R = 0, C = 0;
    for (let r = 0; r < this.rows.length; r++) { const row = this.rows[r]; if (!row) continue; for (let c = row.length - 1; c >= 0; c--) { const x = row[c]; if (x && (x.v != null || x.f != null)) { R = r + 1; if (c >= C) C = c + 1; break; } } }
    return { rows: R, cols: C };
  }
  mergeAt(r, c) { return this.merges.length ? this.merges.find(m => r >= m.r1 && r <= m.r2 && c >= m.c1 && c <= m.c2) : undefined; }
  rowHidden(r) { return this.hiddenRows.has(r) || this.filterHidden.has(r); }
}

const SNAP = ['name', 'merges', 'colW', 'rowH', 'hiddenCols', 'hiddenRows', 'freeze', 'filter', 'filterHidden', 'meta'];
const copy = v => v instanceof Set ? new Set(v) : v instanceof Map ? new Map(v) : Array.isArray(v) ? v.slice() : v && typeof v === 'object' ? { ...v } : v;

export class Book {
  constructor(name) { Object.assign(this, { id: nextId(), name, sheets: [], names: new Map(), dirty: false, undo: [], redo: [], calc: null, notes: [], wb: null, unsupported: new Set() }); }
  addSheet(name, rows = []) {
    const s = new Sheet(this.freeName(name));
    s.rows = rows; s.book = this; s.rewrite = true;
    this.sheets.push(s);
    this.calc = null;
    return s;
  }
  freeName(name) {
    const base = String(name).replace(/[[\]:*?/\\]/g, ' ').replace(/^'+|'+$/g, '').trim().slice(0, 31) || 'Sheet';
    const has = n => n.toLowerCase() === 'history' || this.sheets.some(s => s.name.toLowerCase() === n.toLowerCase());
    let n = base, i = 2;
    while (has(n)) { const t = ` (${i++})`; n = base.slice(0, 31 - t.length) + t; }
    return n;
  }
  sheet(name) { const k = name.toLowerCase(); return this.sheets.find(s => s.name.toLowerCase() === k); }

  /* ----- 실행 취소 ----- */
  _push(entry) {
    this.undo.push(entry); this.redo = []; this.dirty = true;
    if (this.undo.length > 100) this.undo.shift();
    const snaps = this.undo.filter(e => e.before);
    if (snaps.length > 15) this.undo.splice(0, this.undo.indexOf(snaps[snaps.length - 15]));
  }
  snapshot() {
    return { sheets: this.sheets.slice(), names: new Map(this.names), data: this.sheets.map(s => ({ s, rows: s.rows.map(r => r && r.slice()), ...Object.fromEntries(SNAP.map(k => [k, copy(s[k])])) })) };
  }
  _restore(snap) {
    this.sheets = snap.sheets.slice(); this.names = new Map(snap.names);
    for (const d of snap.data) { d.s.rows = d.rows.map(r => r && r.slice()); for (const k of SNAP) d.s[k] = copy(d[k]); d.s.rewrite = true; }
    this.calc = null;
  }
  /** 셀 여러 개 변경. changes: [{s,r,c,cell}] */
  edit(label, changes) {
    if (!changes.length) return;
    const e = { label, cells: changes.map(({ s, r, c, cell }) => ({ s, r, c, a: s.get(r, c), b: cell })) };
    this._push(e);
    this._write(e.cells, 'b');
  }
  _write(cells, k) {
    for (const x of cells) x.s._set(x.r, x.c, x[k]);
    this.recalc(cells.filter(x => x.a?.v !== x.b?.v || x.a?.f !== x.b?.f || (x.b?.f != null && x.b.v == null)));
  }
  /** 구조 변경(행·열·시트·병합 등). fn이 모델을 직접 고친다. */
  change(label, fn) {
    const before = this.snapshot();
    let out;
    try { out = fn(); } catch (e) { this._restore(before); throw e; }
    for (const s of this.sheets) s.rewrite = true;
    this.calc = null;
    this.recalc(null);
    this._push({ label, before, after: null });
    return out;
  }
  undoOnce() {
    const e = this.undo.pop();
    if (!e) return null;
    if (e.cells) this._write(e.cells, 'a'); else { e.after = this.snapshot(); this._restore(e.before); }
    this.redo.push(e); this.dirty = true;
    return e;
  }
  redoOnce() {
    const e = this.redo.pop();
    if (!e) return null;
    if (e.cells) this._write(e.cells, 'b'); else this._restore(e.after);
    this.undo.push(e); this.dirty = true;
    return e;
  }

  /* ----- 구조 편집 ----- */
  /** axis 'r'|'c', n>0 삽입, n<0 삭제 */
  _shift(sheet, axis, at, n) {
    if (axis === 'r') {
      if (n > 0) { if (at < sheet.rows.length) sheet.rows.splice(at, 0, ...Array.from({ length: n }, () => { const src = sheet.rows[at - 1]; return src ? src.map(c => c?.s ? { v: null, s: c.s } : undefined) : undefined; })); }
      else sheet.rows.splice(at, -n);
    } else for (const row of sheet.rows) {
      if (!row || row.length <= at) continue;
      if (n > 0) { const s = row[at - 1]?.s; row.splice(at, 0, ...Array.from({ length: n }, () => s ? { v: null, s } : undefined)); }
      else row.splice(at, -n);
    }
    const key = k => n > 0 ? (k >= at ? k + n : k) : k < at ? k : k < at - n ? null : k + n;
    const keys = set => new Set([...set].map(key).filter(k => k != null));
    if (axis === 'r') { sheet.hiddenRows = keys(sheet.hiddenRows); sheet.filterHidden = keys(sheet.filterHidden); sheet.rowH = new Map([...sheet.rowH].map(([k, v]) => [key(k), v]).filter(([k]) => k != null)); }
    else { sheet.hiddenCols = keys(sheet.hiddenCols); if (at < sheet.colW.length) n > 0 ? sheet.colW.splice(at, 0, ...Array(n).fill(undefined)) : sheet.colW.splice(at, -n); }
    const rg = m => shiftRange(m, axis, at, n);
    sheet.merges = sheet.merges.map(rg).filter(m => m && (m.r1 !== m.r2 || m.c1 !== m.c2));
    const fz = sheet.freeze[axis];
    if (fz) sheet.freeze = { ...sheet.freeze, [axis]: n > 0 ? (at < fz ? fz + n : fz) : Math.max(0, fz - Math.max(0, Math.min(fz, at - n) - at)) };
    if (sheet.filter) {
      const origR1 = sheet.filter.r1, f = rg(sheet.filter), sel = {};
      if (f && axis === 'c') for (const [c, v] of Object.entries(sheet.filter.sel)) { const k = key(+c); if (k != null) sel[k] = v; }
      sheet.filter = f && { ...f, sel: axis === 'c' ? sel : sheet.filter.sel };
      if (!f || (axis === 'r' && n < 0 && at <= origR1 && at - n > origR1)) { sheet.filter = null; sheet.filterHidden = new Set(); }
    }
    // 조건부 서식·유효성 검사·표·이름 정의도 함께 이동
    const m = { ...sheet.meta }, fx = f => typeof f === 'string' ? shiftFormula(f, sheet.name, sheet.name, axis, at, n) : f;
    if (m.cf) m.cf = m.cf.map(cf => { const ref = cf.ref.split(/\s+/).map(x => { const q = parseRange(x); if (!q) return x; const z = rg(q); return z && rangeAddr(z); }).filter(Boolean).join(' '); return ref && { ...cf, ref, rules: cf.rules.map(q => q.formulae ? { ...q, formulae: q.formulae.map(fx) } : q) }; }).filter(Boolean);
    if (m.dv) { const o = {}; for (const [k, v] of Object.entries(m.dv)) { const q = parseRange(k.replace(/^range:/, '')), z = q && rg(q); if (z) o[(k.startsWith('range:') ? 'range:' : '') + rangeAddr(z)] = v.formulae ? { ...v, formulae: v.formulae.map(fx) } : v; } m.dv = o; }
    if (m.tables) m.tables = m.tables.map(t => {
      const q = parseRange(t.tableRef), z = q && rg(q);
      if (!z) return null;
      const w = z.c2 - z.c1 + 1; // 열이 바뀌거나 머리글이 지워진 표는 일반 범위로 되돌린다
      if (w !== t.columns.length || (axis === 'r' && n < 0 && at <= q.r1 && at - n > q.r1) || z.r2 <= z.r1) return null;
      const a = t.autoFilterRef && rg(parseRange(t.autoFilterRef));
      return { ...t, tableRef: rangeAddr(z), autoFilterRef: a ? rangeAddr(a) : undefined };
    }).filter(Boolean);
    sheet.meta = m;
    for (const [k, d] of this.names) this.names.set(k, shiftFormula(d, '', sheet.name, axis, at, n));
    for (const s of this.sheets) for (let r = 0; r < s.rows.length; r++) {
      const row = s.rows[r];
      if (row) for (let c = 0; c < row.length; c++) {
        const cell = row[c];
        if (cell?.f == null) continue;
        const f = shiftFormula(cell.f, s.name, sheet.name, axis, at, n);
        let x = cell.x;
        if (x?.ref && s === sheet) { const z = rg(parseRange(x.ref)); x = z ? { ...x, ref: rangeAddr(z) } : undefined; }
        if (f !== cell.f || x !== cell.x) row[c] = { ...cell, f, x: x && { ...x, formula: f } };
      }
    }
  }
  insert(sheet, axis, at, n) { return this.change(axis === 'r' ? '행 삽입' : '열 삽입', () => this._shift(sheet, axis, at, n)); }
  /** 떨어져 있는 행/열도 한 번에 삭제 */
  remove(sheet, axis, list) {
    const l = [...new Set(list)].sort((a, b) => b - a);
    return this.change(axis === 'r' ? '행 삭제' : '열 삭제', () => {
      for (let i = 0; i < l.length;) { let n = 1; while (i + n < l.length && l[i + n] === l[i] - n) n++; this._shift(sheet, axis, l[i + n - 1], -n); i += n; }
    });
  }
  /** 행 정렬. keys: [{c, desc}]. r1에 행 번호 배열을 주면 그 행들만 정렬한다 */
  sort(sheet, r1, r2, c1, c2, keys) {
    const kind = v => v == null || v === '' ? 9 : typeof v === 'number' ? 0 : typeof v === 'string' ? 1 : typeof v === 'boolean' ? 2 : 3;
    const slots = Array.isArray(r1) ? r1 : []; if (slots !== r1) for (let r = r1; r <= r2; r++) slots.push(r);
    const col = new Intl.Collator('ko', { numeric: true }), idx = slots.slice().sort((a, b) => {
      for (const k of keys) {
        const x = sheet.get(a, k.c)?.v, y = sheet.get(b, k.c)?.v, p = kind(x), q = kind(y);
        if (p === 9 || q === 9) { if (p !== q) return p - q; continue; } // 빈칸은 항상 아래
        const d = p !== q ? p - q : p === 0 ? x - y : p === 1 ? col.compare(x, y) : 0;
        if (d) return k.desc ? -d : d;
      }
      return a - b;
    });
    return this.reorder(sheet, slots, idx, c1, c2, '정렬');
  }
  /** slots[i] 행 자리에 idx[i] 행의 내용을 옮긴다 */
  reorder(sheet, slots, idx, c1, c2, label) {
    const lo = slots[0], hi = slots[slots.length - 1];
    if (sheet.merges.some(m => m.r2 >= lo && m.r1 <= hi && m.c2 >= c1 && m.c1 <= c2)) throw new Error('순서를 바꿀 범위에 병합된 셀이 있습니다. 병합을 해제한 뒤 다시 하세요.');
    return this.change(label, () => {
      const src = idx.map(r => (sheet.rows[r] || []).slice(c1, c2 + 1));
      src.forEach((cells, i) => {
        const r = slots[i], dr = r - idx[i], row = sheet.rows[r] || (sheet.rows[r] = []);
        for (let c = c1; c <= c2; c++) { const x = cells[c - c1]; row[c] = x?.f != null && dr && !x.x ? { ...x, f: moveFormula(x.f, dr, 0) } : x; }
      });
    });
  }
  renameSheet(sheet, name) {
    const from = sheet.name;
    sheet.name = '\0'; const to = this.freeName(name); sheet.name = from;
    if (to === from) return;
    this.change('시트 이름 변경', () => {
      sheet.name = to;
      for (const [k, d] of this.names) this.names.set(k, renameSheetIn(d, from, to));
      for (const s of this.sheets) for (const row of s.rows) if (row) for (let c = 0; c < row.length; c++) { const x = row[c]; if (x?.f != null) { const f = renameSheetIn(x.f, from, to); if (f !== x.f) row[c] = { ...x, f, ...(x.x && { x: { ...x.x, formula: f } }) }; } }
    });
  }

  /* ----- 재계산 ----- */
  _graph() {
    const g = { nodes: new Map(), exact: new Map(), ranges: new Map(), wide: new Map() };
    this.calc = g;
    this.unsupported = new Set();
    for (const s of this.sheets) for (let r = 0; r < s.rows.length; r++) { const row = s.rows[r]; if (row) for (let c = 0; c < row.length; c++) if (row[c]?.f != null) this._link(s, r, c, row[c]); }
    return g;
  }
  _ctx(extra) { return { sheet: n => this.sheet(n), name: n => this.names.get(n.toLowerCase()), ...extra }; }
  _link(s, r, c, cell) {
    const g = this.calc, k = `${s.id}:${r}:${c}`, node = { k, s, r, c, off: [], ast: null };
    const old = g.nodes.get(k);
    if (old) { for (const [set, x] of old.off) set.delete(x); g.nodes.delete(k); }
    if (cell?.f == null) return;
    g.nodes.set(k, node);
    const add = (map, key, x) => { let set = map.get(key); if (!set) map.set(key, set = new Set()); set.add(x); node.off.push([set, x]); };
    try {
      if (cell.x?.shareType === 'array') throw new Unsupported('배열 수식');
      const ctx = this._ctx(), ast = parse(cell.f), refs = refsOf(ast, ctx);
      node.vol = /\b(TODAY|NOW)\s*\(/i.test(cell.f);
      for (const t of refs) {
        const q = resolve(t, s, ctx);
        if (!q) continue;
        if (q.r1 === q.r2 && q.c1 === q.c2) add(g.exact, `${q.sheet.id}:${q.r1}:${q.c1}`, k);
        else if (q.c2 - q.c1 < 50) { const e = { r1: q.r1, r2: q.r2, k }; for (let i = q.c1; i <= q.c2; i++) add(g.ranges, `${q.sheet.id}:${i}`, e); }
        else add(g.wide, q.sheet.id, { ...q, k });
      }
      node.ast = ast;
    } catch (e) {
      if (!(e instanceof Unsupported)) throw e;
      node.why = e.message;
    }
  }
  /** 계산에 필요한 값 읽기. todo에 든 셀은 아직 계산 전이므로 먼저 계산하도록 알린다 */
  _evalCtx(todo) {
    const key = (s, r, c) => `${s.id}:${r}:${c}`;
    const cache = new Map();
    return this._ctx({
      lookup: new Map(), cols: new Map(),
      get: (s, r, c) => { const k = key(s, r, c); if (todo.has(k)) throw new Need([k]); return s.get(r, c)?.v ?? null; },
      range: (q, sub) => {
        const u = `${q.sheet.id}:${q.r1}:${q.c1}:${q.r2}:${q.c2}:${sub || ''}`;
        let a = cache.get(u);
        if (a) return a;
        const s = q.sheet, whole = q.r2 - q.r1 > 1e5 || q.c2 - q.c1 > 1000;
        const r2 = whole ? Math.max(q.r1, Math.min(q.r2, s.maxR - 1)) : q.r2, c2 = whole ? Math.max(q.c1, Math.min(q.c2, s.maxC - 1)) : q.c2, need = [];
        a = [];
        for (let r = q.r1; r <= r2; r++) {
          const row = s.rows[r], o = new Array(c2 - q.c1 + 1);
          const skip = sub && (s.filterHidden.has(r) || ((sub > 100 || s.filter) && s.hiddenRows.has(r)));
          for (let c = q.c1; c <= c2; c++) {
            const x = row?.[c];
            if (x?.f != null && todo.size && todo.has(key(s, r, c))) need.push(key(s, r, c));
            o[c - q.c1] = skip || (sub && x?.f != null && /SUBTOTAL\s*\(/i.test(x.f)) ? null : x?.v ?? null;
          }
          a.push(o);
        }
        if (need.length) throw new Need(need);
        cache.set(u, a);
        return a;
      }
    });
  }
  /** 문서를 바꾸지 않고 수식 결과만 구한다. list: [{r,c,f}] */
  evalFormulas(sheet, list) {
    const ctx = this._evalCtx(EMPTY); let why = null;
    const values = list.map(({ r, c = 0, f }) => { try { return evaluate(parse(f), { sheet, r, c }, ctx); } catch (e) { if (e instanceof Unsupported) { why ||= e.message; return undefined; } throw e; } });
    return { values, why };
  }
  /** cells가 null이면 값이 없거나 휘발성인 수식, 구조 변경 뒤의 수식 전체를 다시 계산 */
  recalc(cells, onlyMissing = false) {
    const g = this.calc || this._graph();
    const dirty = new Set(), queue = [];
    const mark = k => { if (!dirty.has(k)) { dirty.add(k); queue.push(k); } };
    if (cells) for (const { s, r, c } of cells) { this._link(s, r, c, s.get(r, c)); mark(`${s.id}:${r}:${c}`); }
    for (const n of g.nodes.values()) if (cells ? n.vol : !onlyMissing || n.vol || n.s.get(n.r, n.c)?.v == null) mark(n.k);
    for (let i = 0; i < queue.length; i++) {
      const k = queue[i], [sid, r, c] = k.split(':').map(Number);
      for (const x of g.exact.get(k) || EMPTY) mark(x);
      for (const e of g.ranges.get(`${sid}:${c}`) || EMPTY) if (r >= e.r1 && r <= e.r2) mark(e.k);
      for (const e of g.wide.get(sid) || EMPTY) if (r >= e.r1 && r <= e.r2 && c >= e.c1 && c <= e.c2) mark(e.k);
    }
    const todo = new Set([...dirty].filter(k => g.nodes.has(k)));
    if (!todo.size) return;
    const ctx = this._evalCtx(todo);
    const active = new Set();
    const finish = (n, v, u) => {
      const old = n.s.get(n.r, n.c), cell = { ...old, v };
      if (u) cell.u = true; else delete cell.u;
      todo.delete(n.k); active.delete(n.k);
      if (old.v !== v || !!old.u !== !!u) n.s._set(n.r, n.c, cell);
    };
    for (const start of [...todo]) {
      const stack = [start];
      while (stack.length) {
        const k = stack[stack.length - 1];
        if (!todo.has(k)) { stack.pop(); continue; }
        const n = g.nodes.get(k);
        active.add(k);
        try {
          if (!n.ast) throw new Unsupported(n.why);
          finish(n, evaluate(n.ast, { sheet: n.s, r: n.r, c: n.c }, ctx));
          stack.pop();
        } catch (e) {
          if (e instanceof Need) {
            if (e.cells.some(x => active.has(x))) { for (const x of new Set([...e.cells.filter(y => active.has(y)), k])) finish(g.nodes.get(x), err('#순환참조!')); }
            else stack.push(...e.cells);
          } else if (e instanceof Unsupported) {
            this.unsupported.add(e.message);
            finish(n, n.s.get(n.r, n.c).v ?? null, true); stack.pop();
          } else throw e;
        }
      }
    }
  }
}
