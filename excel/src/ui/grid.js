// SPDX-License-Identifier: AGPL-3.0-or-later
// 가상 스크롤 그리드. 보이는 셀만 그리고, 입력은 항상 초점을 가진 textarea 하나로 받아 한글 조합이 첫 글자부터 이어진다.
import { h } from './dom.js';
import { colName, moveFormula, MAX_R, MAX_C } from '../core/refs.js';
import { display, editText, parseInput, isDateFmt, Err } from '../core/value.js';
import { series } from '../core/series.js';
import { cssColor, parseCSV } from '../core/io.js';

const HW = 52, HH = 25, RH = 25, CW = 88;
export class Grid {
  constructor(root, hooks) {
    this.hooks = hooks; this.sheet = null; this.views = new WeakMap();
    this.ta = h('textarea.cell-input', { 'aria-label': '셀 입력', spellcheck: false, rows: 1 });
    this.panes = [0, 1, 2, 3].map(() => h('div.pane'));
    this.hr = [0, 1].map(() => h('div.pane.ch')); this.hc = [0, 1].map(() => h('div.pane.rh'));
    this.stage = h('div.stage', this.panes, this.hr, this.hc, h('div.corner', { onmousedown: e => { e.preventDefault(); e.stopPropagation(); this.selectAll(); } }), this.fillBox = h('div.fillbox', { hidden: true }), this.fh = h('div.fillh', { title: '끌어서 이어 채우기, 두 번 눌러 끝까지 채우기', hidden: true }), this.ta);
    this.space = h('div.space', this.stage);
    this.sc = h('div.scroller', { tabIndex: -1 }, this.space);
    root.append(this.sc);
    this.sc.addEventListener('scroll', () => this.draw());
    new ResizeObserver(() => this.sheet && this.layout()).observe(this.sc);
    this._mouse(); this._keys(); this._clip();
  }
  get sel() { return this.view.sel; }
  setSheet(book, sheet) {
    this.commit();
    this.book = book; this.sheet = sheet;
    this.sc.hidden = !sheet;
    if (!sheet) return;
    this.view = this.views.get(sheet) || { sel: { ar: sheet.freeze.r && sheet.freeze.r < 50 ? sheet.freeze.r : 0, ac: 0, r1: 0, c1: 0, r2: 0, c2: 0 }, top: 0, left: 0 };
    if (!this.views.has(sheet)) { const s = this.view.sel; s.r1 = s.r2 = s.ar; this.views.set(sheet, this.view); }
    const { top, left } = this.view;
    this.layout();
    this.sc.scrollTop = top; this.sc.scrollLeft = left;
    this.draw(); this.focus(); this.hooks.select();
  }
  focus() { this.ta.focus({ preventScroll: true }); }
  /** 행 높이·열 너비 누적 좌표 */
  layout() {
    const s = this.sheet;
    const nr = Math.min(MAX_R, Math.max(s.maxR + 100, this.sel.r2 + 20, 200)), nc = Math.min(MAX_C, Math.max(s.maxC + 10, Math.min(this.sel.c2 + 3, MAX_C), 26));
    this.nr = nr; this.nc = nc;
    const Y = this.Y = new Float64Array(nr + 1), X = this.X = new Float64Array(nc + 1);
    const plainRows = !s.rowH.size && !s.hiddenRows.size && !s.filterHidden.size;
    for (let r = 0; r < nr; r++) Y[r + 1] = Y[r] + (plainRows ? RH : s.rowHidden(r) ? 0 : s.rowH.get(r) || RH);
    for (let c = 0; c < nc; c++) X[c + 1] = X[c] + (s.hiddenCols.has(c) ? 0 : s.colW[c] || CW);
    this.fr = Math.min(s.freeze.r, 30); this.fc = Math.min(s.freeze.c, 20);
    this.space.style.width = X[nc] + HW + 'px'; this.space.style.height = Y[nr] + HH + 'px';
    this.stage.style.width = this.sc.clientWidth + 'px'; this.stage.style.height = this.sc.clientHeight + 'px';
    this.draw();
  }
  _find(a, v) { let lo = 0, hi = a.length - 2; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (a[m] <= v) lo = m; else hi = m - 1; } return lo; }
  draw() {
    const { sheet: s, X, Y, sc } = this;
    if (!s) return;
    const st = sc.scrollTop, sl = sc.scrollLeft, W = sc.clientWidth - HW, H = sc.clientHeight - HH;
    this.view.top = st; this.view.left = sl;
    const fh = Math.min(Y[this.fr], H), fw = Math.min(X[this.fc], W);
    const r0 = Math.max(this.fr, this._find(Y, st + fh)), r1 = Math.min(this.nr - 1, this._find(Y, st + H)), c0 = Math.max(this.fc, this._find(X, sl + fw)), c1 = Math.min(this.nc - 1, this._find(X, sl + W));
    this.vis = { r0, r1, c0, c1 };
    const R = [[0, this.fr - 1, 0, 0, fh], [r0, r1, st + fh, fh, H - fh]], C = [[0, this.fc - 1, 0, 0, fw], [c0, c1, sl + fw, fw, W - fw]];
    const place = (el, x, y, w, hh) => { el.style.left = x + 'px'; el.style.top = y + 'px'; el.style.width = Math.max(0, w) + 'px'; el.style.height = Math.max(0, hh) + 'px'; };
    R.forEach((a, i) => C.forEach((b, j) => {
      const p = this.panes[i * 2 + j];
      place(p, HW + b[3], HH + a[3], b[4], a[4]);
      p.replaceChildren(a[1] >= a[0] && b[1] >= b[0] ? this._cells(a, b) : '');
      p.classList.toggle('fr', i === 0 && this.fr > 0); p.classList.toggle('fc', j === 0 && this.fc > 0);
    }));
    const sel = this.sel;
    C.forEach((b, j) => { const p = this.hr[j], f = document.createDocumentFragment(); place(p, HW + b[3], 0, b[4], HH);
      for (let c = b[0]; c <= b[1]; c++) { const w = X[c + 1] - X[c]; if (w) f.append(h('div.hd' + (c >= sel.c1 && c <= sel.c2 ? '.on' : ''), { style: { left: X[c] - b[2] + 'px', width: w + 'px', height: HH + 'px' } }, colName(c))); } p.replaceChildren(f); });
    R.forEach((a, i) => { const p = this.hc[i], f = document.createDocumentFragment(); place(p, 0, HH + a[3], HW, a[4]);
      for (let r = a[0]; r <= a[1]; r++) { const q = Y[r + 1] - Y[r]; if (q) f.append(h('div.hd' + (r >= sel.r1 && r <= sel.r2 ? '.on' : ''), { style: { top: Y[r] - a[2] + 'px', width: HW + 'px', height: q + 'px' } }, r + 1)); } p.replaceChildren(f); });
    this._placeInput(); this._placeFill();
  }
  /* ----- 채우기 핸들 ----- */
  _placeFill() {
    const { sel: v, sc, X, Y } = this, W = sc.clientWidth, H = sc.clientHeight, px = c => X[c] - (c > this.fc ? sc.scrollLeft : 0) + HW, py = r => Y[r] - (r > this.fr ? sc.scrollTop : 0) + HH;
    const x = v.c2 + 1 < X.length ? px(v.c2 + 1) : -1, y = v.r2 + 1 < Y.length ? py(v.r2 + 1) : -1, ok = !this.editing && v.r2 < MAX_R - 1 && v.c2 < MAX_C - 1 && x > HW + (v.c2 >= this.fc ? X[this.fc] : 0) && y > HH + (v.r2 >= this.fr ? Y[this.fr] : 0) && x < W && y < H;
    this.fh.hidden = !ok; if (ok) { this.fh.style.left = x - 4 + 'px'; this.fh.style.top = y - 4 + 'px'; }
    const f = this.filling; this.fillBox.hidden = !f; if (!f) return;
    const l = Math.max(HW, px(f.c1)), t = Math.max(HH, py(f.r1)); Object.assign(this.fillBox.style, { left: l + 'px', top: t + 'px', width: Math.max(0, px(f.c2 + 1) - l) + 'px', height: Math.max(0, py(f.r2 + 1) - t) + 'px' });
  }
  /** 선택 영역(원본)을 to 영역까지 이어 채운다 */
  fillTo(to) {
    const v = this.sel, s = this.sheet, down = to.r1 !== v.r1 || to.r2 !== v.r2, out = [], hid = i => down ? s.rowHidden(i) : s.hiddenCols.has(i), at = (i, j) => down ? [i, j] : [j, i];
    const span = (a, z) => { const o = []; for (let i = a; i <= z; i++) if (!hid(i)) o.push(i); return o; };
    const [a, z, p, q, j0, j1] = down ? [v.r1, v.r2, to.r1, to.r2, v.c1, v.c2] : [v.c1, v.c2, to.c1, to.c2, v.r1, v.r2], src = span(a, z), next = span(z + 1, q), prev = span(p, a - 1).reverse(); if (!src.length) return;
    if (this.sheet.merges.some(m => m.r2 >= to.r1 && m.r1 <= to.r2 && m.c2 >= to.c1 && m.c1 <= to.c2)) return this.hooks.warn('병합된 칸이 있어 이어서 채울 수 없습니다');
    for (let j = j0; j <= j1; j++) {
      const cells = src.map(i => s.get(...at(i, j))), f = series(cells), n = src.length;
      const put = (i, k) => { const x = f(k), o = src[((k % n) + n) % n]; out.push({ s, r: at(i, j)[0], c: at(i, j)[1], cell: x?.f != null ? (down ? this._moved(x, i - o, 0) : this._moved(x, 0, i - o)) : x }); };
      next.forEach((i, k) => put(i, n + k)); prev.forEach((i, k) => put(i, -1 - k));
    }
    this.apply('이어서 채우기', out); this.selectRange(to.r1, to.c1, to.r2, to.c2);
  }
  /** 핸들을 두 번 누르면 옆 열에 자료가 있는 곳까지 */
  fillEnd() {
    const v = this.sel, s = this.sheet, full = (r, c) => c >= 0 && s.get(r, c)?.v != null && s.get(r, c).v !== ''; const c = [v.c1 - 1, v.c2 + 1].find(k => full(v.r2 + 1, k)); if (c == null) return this.hooks.warn('옆 열에 자료가 없어 어디까지 채울지 알 수 없습니다. 네모를 끌어서 채우세요');
    let r = v.r2; while (full(r + 1, c)) r++; this.fillTo({ ...v, r1: v.r1, r2: r, c1: v.c1, c2: v.c2 });
  }
  _cells([ra, rb, oy], [ca, cb, ox]) {
    const { sheet: s, X, Y, sel, book } = this, f = document.createDocumentFragment(), done = new Set(), pal = book.palette;
    const mg = s.merges.filter(m => m.r2 >= ra && m.r1 <= rb && m.c2 >= ca && m.c1 <= cb), hasFilter = s.filter;
    const box = (r, c, r2, c2) => {
      const x = s.get(r, c), w = X[c2 + 1] - X[c], q = Y[r2 + 1] - Y[r];
      if (!w || !q) return;
      const d = document.createElement('div'), t = display(x), st = x?.s, e = d.style;
      let cls = 'c';
      if (r2 >= sel.r1 && r <= sel.r2 && c2 >= sel.c1 && c <= sel.c2) cls += ' sel';
      if (sel.ar >= r && sel.ar <= r2 && sel.ac >= c && sel.ac <= c2) cls += ' act';
      if (x?.v instanceof Err) cls += ' err'; if (x?.u) { cls += ' stale'; d.title = '이 수식은 프로그램이 계산하지 못해 이전 값을 보여 줍니다. 저장한 파일을 엑셀에서 열면 다시 계산됩니다.'; }
      e.left = X[c] - ox + 'px'; e.top = Y[r] - oy + 'px'; e.width = w + 'px'; e.height = q + 'px';
      const al = st?.alignment?.horizontal || (typeof x?.v === 'number' ? 'right' : typeof x?.v === 'boolean' || x?.v instanceof Err ? 'center' : 'left');
      if (st) {
        const g = st.fill?.type === 'pattern' && st.fill.pattern === 'solid' ? cssColor(st.fill.fgColor, pal) : null, fc = cssColor(st.font?.color, pal);
        if (g) e.backgroundColor = g;
        if (fc) e.color = fc;
        if (st.font?.bold) e.fontWeight = '700'; if (st.font?.italic) e.fontStyle = 'italic';
        if (st.font?.underline || st.font?.strike) e.textDecoration = (st.font.underline ? 'underline ' : '') + (st.font.strike ? 'line-through' : '');
        if (st.font?.size && st.font.size !== 11) e.fontSize = Math.min(st.font.size * 1.18, 40) + 'px';
        for (const k of ['Top', 'Left', 'Bottom', 'Right']) { const b = st.border?.[k.toLowerCase()]; if (b?.style) e['border' + k] = `${/medium|thick|double/.test(b.style) ? 2 : 1}px ${/dash|dot/i.test(b.style) ? 'dashed' : 'solid'} ${cssColor(b.color, pal) || '#444'}`; }
        if (st.alignment?.wrapText) cls += ' wrap';
        const va = st.alignment?.vertical; if (va === 'top') cls += ' vt'; else if (va === 'middle' || va === 'center') cls += ' vm';
      }
      if (al !== 'left') cls += al === 'right' ? ' r' : al.startsWith('center') ? ' m' : '';
      d.className = cls;
      if (t) {
        const sp = document.createElement('span'); d.append(sp);
        if (typeof x.v === 'number' && t.length * 6.2 > w + 4) { sp.textContent = '#'.repeat(Math.max(1, Math.floor(w / 9))); d.title = t; }
        else {
          sp.textContent = t.length > 1000 ? t.slice(0, 1000) + '…' : t;
          // 옆 칸이 비어 있으면 긴 글자가 넘쳐 보이게 한다
          if (typeof x.v === 'string' && al === 'left' && c === c2 && !st?.alignment?.wrapText && t.length * 7 > w) { let k = c + 1; while (k <= cb && k - c < 12 && !s.get(r, k)?.v && s.get(r, k)?.f == null && !s.mergeAt(r, k)) k++; if (k > c + 1) { sp.style.width = X[k] - X[c] - 8 + 'px'; d.classList.add('over'); } }
        }
      }
      if (hasFilter && r === hasFilter.r1 && c >= hasFilter.c1 && c <= hasFilter.c2) d.append(h('button.fb' + (hasFilter.sel[c] ? '.on' : ''), { tabIndex: -1, title: '필터', onmousedown: ev => ev.stopPropagation(), onclick: ev => { ev.stopPropagation(); this.commit(); this.hooks.filterMenu(c, ev.target.getBoundingClientRect()); } }, '▾'));
      f.append(d);
    };
    for (const m of mg) { box(m.r1, m.c1, Math.min(m.r2, this.nr - 1), Math.min(m.c2, this.nc - 1)); for (let r = Math.max(m.r1, ra); r <= Math.min(m.r2, rb); r++) for (let c = Math.max(m.c1, ca); c <= Math.min(m.c2, cb); c++) done.add(r * MAX_C + c); }
    for (let r = ra; r <= rb; r++) if (Y[r + 1] > Y[r]) for (let c = ca; c <= cb; c++) if (!done.size || !done.has(r * MAX_C + c)) box(r, c, r, c);
    return f;
  }

  /* ----- 선택 ----- */
  select(r, c, extend, scroll = true) {
    const s = this.sheet, v = this.sel;
    r = Math.max(0, Math.min(r, MAX_R - 1)); c = Math.max(0, Math.min(c, MAX_C - 1));
    let n;
    if (extend) n = { ...v, er: r, ec: c, r1: Math.min(v.ar, r), r2: Math.max(v.ar, r), c1: Math.min(v.ac, c), c2: Math.max(v.ac, c) };
    else { const m = s.mergeAt(r, c); if (m) { r = m.r1; c = m.c1; } n = { ar: r, ac: c, er: r, ec: c, r1: r, r2: r, c1: c, c2: c }; }
    for (let go = true; go;) { go = false; for (const m of s.merges) if (m.r2 >= n.r1 && m.r1 <= n.r2 && m.c2 >= n.c1 && m.c1 <= n.c2 && (m.r1 < n.r1 || m.r2 > n.r2 || m.c1 < n.c1 || m.c2 > n.c2)) { n.r1 = Math.min(n.r1, m.r1); n.r2 = Math.max(n.r2, m.r2); n.c1 = Math.min(n.c1, m.c1); n.c2 = Math.max(n.c2, m.c2); go = true; } }
    this.view.sel = n;
    if (r >= this.nr - 2 || c >= this.nc - 2) this.layout();
    if (scroll) this.reveal(r, c);
    this.draw(); this.hooks.select();
  }
  selectRange(r1, c1, r2, c2) { this.view.sel = { ar: r1, ac: c1, er: r2, ec: c2, r1, c1, r2, c2 }; this.reveal(r1, c1); this.draw(); this.hooks.select(); }
  selectAll() { this.commit(); const u = this.sheet.used(); this.view.sel = { ar: 0, ac: 0, er: 0, ec: 0, r1: 0, c1: 0, r2: Math.max(0, u.rows - 1), c2: Math.max(0, u.cols - 1) }; this.draw(); this.hooks.select(); this.focus(); }
  reveal(r, c) {
    const { X, Y, sc } = this, fh = Y[this.fr], fw = X[this.fc], H = sc.clientHeight - HH, W = sc.clientWidth - HW;
    if (r >= this.nr || c >= this.nc) return;
    if (r >= this.fr) { if (Y[r] < sc.scrollTop + fh) sc.scrollTop = Y[r] - fh; else if (Y[r + 1] > sc.scrollTop + H) sc.scrollTop = Y[r + 1] - H; }
    if (c >= this.fc) { if (X[c] < sc.scrollLeft + fw) sc.scrollLeft = X[c] - fw; else if (X[c + 1] > sc.scrollLeft + W) sc.scrollLeft = Math.min(X[c], X[c + 1] - W); }
  }
  /** 선택 영역 중 보이는(필터·숨김 제외) 행 번호 */
  rows(limit = true) { const o = [], s = this.sheet, end = limit ? Math.min(this.sel.r2, Math.max(s.maxR - 1, this.sel.r1)) : this.sel.r2; for (let r = this.sel.r1; r <= end; r++) if (!s.rowHidden(r)) o.push(r); return o; }
  _hit(e) {
    const b = this.sc.getBoundingClientRect(), x = e.clientX - b.left - HW, y = e.clientY - b.top - HH, { X, Y, sc } = this;
    const px = x < X[this.fc] ? Math.max(0, x) : x + sc.scrollLeft, py = y < Y[this.fr] ? Math.max(0, y) : y + sc.scrollTop;
    return { r: this._find(Y, py), c: this._find(X, px), px, py, rh: x < 0, ch: y < 0 };
  }
  _mouse() {
    let drag = null, timer;
    const move = e => {
      if (!drag) return;
      if (drag.resize != null) { const p = this._hit(e); this.sheet.colW[drag.resize] = Math.max(16, Math.round(p.px - this.X[drag.resize])); this.layout(); return; }
      const p = this._hit(e), v = this.sel;
      if (drag.kind === 'fill') {
        const r = Math.min(p.r, this.nr - 1), c = Math.min(p.c, this.nc - 1), dr = r > v.r2 ? r - v.r2 : r < v.r1 ? r - v.r1 : 0, dc = c > v.c2 ? c - v.c2 : c < v.c1 ? c - v.c1 : 0;
        const down = dr && (!dc || Math.abs(dr) * RH >= Math.abs(dc) * CW); // 더 멀리 끈 방향으로만 채운다
        this.filling = !dr && !dc ? null : down ? { r1: Math.min(r, v.r1), r2: Math.max(r, v.r2), c1: v.c1, c2: v.c2 } : { r1: v.r1, r2: v.r2, c1: Math.min(c, v.c1), c2: Math.max(c, v.c2) }; this._placeFill();
      } else if (drag.kind === 'row') { v.r1 = Math.min(v.ar, p.r); v.r2 = Math.max(v.ar, p.r); this.draw(); this.hooks.select(); }
      else if (drag.kind === 'col') { v.c1 = Math.min(v.ac, p.c); v.c2 = Math.max(v.ac, p.c); this.draw(); this.hooks.select(); }
      else if (p.r !== v.er || p.c !== v.ec) this.select(p.r, p.c, true, false);
      const b = this.sc.getBoundingClientRect(), dx = e.clientX > b.right - 20 ? 30 : e.clientX < b.left + HW ? -30 : 0, dy = e.clientY > b.bottom - 20 ? 40 : e.clientY < b.top + HH ? -40 : 0;
      clearInterval(timer); if (dx || dy) timer = setInterval(() => { this.sc.scrollLeft += dx; this.sc.scrollTop += dy; move(e); }, 60);
    };
    this.sc.addEventListener('mousedown', e => {
      const b = this.sc.getBoundingClientRect();
      if (e.clientX - b.left > this.sc.clientWidth || e.clientY - b.top > this.sc.clientHeight) return; // 스크롤바
      if (e.target === this.ta && this.editing) return;
      e.preventDefault();
      if (e.target === this.fh) { if (e.button === 0) { drag = { kind: 'fill' }; this.focus(); } return; }
      const p = this._hit(e);
      if (this.editing) { if (!this.commit()) return; }
      this.focus();
      if (p.rh && p.ch) return;
      if (p.ch) {
        const edge = [p.c, p.c - 1].find(c => c >= 0 && Math.abs(this.X[c + 1] - p.px) < 5);
        if (edge != null && e.button === 0) { drag = { resize: edge }; return; }
        if (e.button === 2 && p.c >= this.sel.c1 && p.c <= this.sel.c2) return;
        const a = e.shiftKey ? this.sel.ac : p.c; this.view.sel = { ar: 0, ac: a, er: 0, ec: p.c, r1: 0, r2: MAX_R - 1, c1: Math.min(a, p.c), c2: Math.max(a, p.c) }; drag = { kind: 'col' }; this.draw(); this.hooks.select(); return;
      }
      if (p.rh) {
        if (e.button === 2 && p.r >= this.sel.r1 && p.r <= this.sel.r2) return;
        const a = e.shiftKey ? this.sel.ar : p.r; this.view.sel = { ar: a, ac: 0, er: p.r, ec: 0, r1: Math.min(a, p.r), r2: Math.max(a, p.r), c1: 0, c2: MAX_C - 1 }; drag = { kind: 'row' }; this.draw(); this.hooks.select(); return;
      }
      const v = this.sel;
      if (e.button === 2 && p.r >= v.r1 && p.r <= v.r2 && p.c >= v.c1 && p.c <= v.c2) return;
      this.select(p.r, p.c, e.shiftKey, false);
      if (e.button === 0) drag = { kind: 'cell' };
    });
    addEventListener('mousemove', move);
    addEventListener('mouseup', () => { if (drag?.resize != null) { this.book.dirty = true; this.hooks.change(); } const f = this.filling; drag = this.filling = null; clearInterval(timer); if (f) this.fillTo(f); });
    this.sc.addEventListener('mousemove', e => { const p = this._hit(e); this.sc.style.cursor = p.ch && !p.rh && [p.c, p.c - 1].some(c => c >= 0 && Math.abs(this.X[c + 1] - p.px) < 5) ? 'col-resize' : ''; });
    this.sc.addEventListener('dblclick', e => {
      if (e.target === this.fh) { this.fillEnd(); return; }
      const p = this._hit(e);
      if (p.ch && !p.rh) { const c = [p.c, p.c - 1].find(k => k >= 0 && Math.abs(this.X[k + 1] - p.px) < 5); if (c != null) this.autofit([c]); }
      else if (!p.rh && !p.ch && !this.editing) this.edit(null);
    });
    this.sc.addEventListener('contextmenu', e => { e.preventDefault(); const p = this._hit(e); this.hooks.context(e.clientX, e.clientY, p.rh ? 'r' : p.ch ? 'c' : null); });
  }
  autofit(cols) {
    const s = this.sheet, n = Math.min(s.rows.length, 2000);
    for (const c of cols) { let w = 5; for (let r = 0; r < n; r++) { const m = s.mergeAt(r, c); if (m && m.c2 > m.c1) continue; const t = display(s.get(r, c)); if (t) { let k = 0; for (const ch of t.slice(0, 80)) k += ch > '\u1100' ? 1.75 : 1; if (k > w) w = k; } } s.colW[c] = Math.min(420, Math.round(w * 7.4 + 16)); }
    this.book.dirty = true; this.layout();
  }

  /* ----- 편집 ----- */
  edit(text) { // text가 null이면 기존 내용을 편집
    const { ar, ac } = this.sel;
    this.editing = { r: ar, c: ac, sheet: this.sheet, book: this.book, keep: text == null };
    this.reveal(ar, ac);
    if (text != null) this.ta.value = text; else { this.ta.value = editText(this.sheet.get(ar, ac)); this.ta.setSelectionRange(this.ta.value.length, this.ta.value.length); }
    this.draw(); this.hooks.editing(this.ta.value);
  }
  _placeInput() {
    const { sel, X, Y, sc, ta } = this, r = this.editing ? this.editing.r : sel.ar, c = this.editing ? this.editing.c : sel.ac;
    if (r >= this.nr || c >= this.nc) return;
    const y = Y[r] - (r >= this.fr ? sc.scrollTop : 0) + HH, x = X[c] - (c >= this.fc ? sc.scrollLeft : 0) + HW;
    ta.style.left = Math.max(HW, Math.min(x, sc.clientWidth - 40)) + 'px'; ta.style.top = Math.max(HH, Math.min(y, sc.clientHeight - 30)) + 'px';
    ta.classList.toggle('on', !!this.editing);
    if (this.editing) { let k = 0; for (const ch of ta.value) k += ch > '\u1100' ? 14 : 8; const lines = ta.value.split('\n').length; ta.style.width = Math.max(X[c + 1] - X[c] + 1, Math.min(k / lines + 24, 420)) + 'px'; ta.style.height = Math.max(Y[r + 1] - Y[r] + 1, lines * 19 + 7) + 'px'; }
    else { ta.style.width = '10px'; ta.style.height = '20px'; }
  }
  commit(text = this.ta.value, fill = false) {
    const e = this.editing;
    if (!e) return true;
    this.editing = null; this.ta.value = '';
    const old = e.sheet.get(e.r, e.c);
    if (fill || text !== editText(old)) {
      const list = fill ? this.rows(false).slice(0, 1e5).flatMap(r => { const o = []; for (let c = this.sel.c1; c <= Math.min(this.sel.c2, this.sel.c1 + 500); c++) o.push([r, c]); return o; }) : [[e.r, e.c]];
      const changes = list.map(([r, c]) => { const cell = parseInput(text, e.sheet.get(r, c)); return { s: e.sheet, r, c, cell: cell?.f != null ? { ...cell, f: moveFormula(cell.f, r - e.r, c - e.c) } : cell }; });
      e.book.edit('입력', changes);
      this.hooks.change();
    }
    this.layout(); this.hooks.select();
    return true;
  }
  cancel() { this.editing = null; this.ta.value = ''; this.draw(); this.hooks.select(); }
  step(dr, dc) {
    const s = this.sheet, m = s.mergeAt(this.sel.ar, this.sel.ac); let { ar: r, ac: c } = this.sel;
    if (m) { if (dr > 0) r = m.r2; if (dc > 0) c = m.c2; }
    do { r += dr; c += dc; } while (r >= 0 && c >= 0 && r < this.nr && c < this.nc && (s.rowHidden(r) || s.hiddenCols.has(c)));
    if (r < 0 || c < 0 || s.rowHidden(r) || s.hiddenCols.has(c)) return this.draw();
    this.select(r, c);
  }
  _jump(r, c, dr, dc) { // Ctrl+방향키: 자료 덩어리의 끝으로
    const s = this.sheet, R = Math.max(s.maxR, 1), C = Math.max(s.maxC, 1), full = (a, b) => { const v = s.get(a, b)?.v; return v != null && v !== ''; }, inb = (a, b) => a >= 0 && b >= 0 && a < R && b < C;
    let a = r + dr, b = c + dc;
    if (!inb(a, b)) return [r, c];
    if (full(r, c) && full(a, b)) { while (inb(a + dr, b + dc) && full(a + dr, b + dc)) { a += dr; b += dc; } } else while (inb(a, b) && !full(a, b)) { if (!inb(a + dr, b + dc)) break; a += dr; b += dc; }
    return [a, b];
  }
  _keys() {
    const { ta } = this; let after = null, swallow = 0;
    ta.addEventListener('compositionstart', () => { if (!this.editing) this.edit(''); });
    ta.addEventListener('compositionend', () => { if (after) { const f = after; after = null; swallow = Date.now() + 60; setTimeout(f); } });
    ta.addEventListener('input', () => { if (!this.editing) { const v = ta.value; this.edit(v); } this._placeInput(); this.hooks.editing(ta.value); });
    ta.addEventListener('keydown', e => {
      const k = e.key, ctrl = e.ctrlKey || e.metaKey, code = e.code;
      const go = { Enter: e.shiftKey ? [-1, 0] : [1, 0], NumpadEnter: [1, 0], Tab: e.shiftKey ? [0, -1] : [0, 1] }[code];
      if (e.isComposing || e.keyCode === 229) { if (go) after = () => { this.commit(); this.step(...go); }; return; } // 한글 조합 중 Enter
      if (go) {
        e.preventDefault();
        if (Date.now() < swallow) return;
        if (e.altKey && this.editing) { ta.setRangeText('\n', ta.selectionStart, ta.selectionEnd, 'end'); this._placeInput(); return; }
        if (ctrl && this.editing) { this.commit(ta.value, true); return; }
        if (this.commit()) this.step(...go);
        return;
      }
      if (this.editing) {
        if (k === 'Escape') { e.preventDefault(); this.cancel(); }
        else if (/^Arrow/.test(k) && !this.editing.keep && !ctrl && !e.shiftKey && ta.value[0] !== '=') { e.preventDefault(); this.commit(); this.step(...{ ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[k]); }
        return;
      }
      const d = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] }[k], v = this.sel;
      if (d) {
        e.preventDefault();
        if (ctrl) { const [r, c] = this._jump(e.shiftKey ? v.er : v.ar, e.shiftKey ? v.ec : v.ac, ...d); this.select(r, c, e.shiftKey); }
        else if (e.shiftKey) { let r = v.er + d[0]; while (d[0] && r > 0 && this.sheet.rowHidden(r)) r += d[0]; this.select(r, v.ec + d[1], true); }
        else this.step(...d);
        return;
      }
      const page = Math.max(1, this.vis.r1 - this.vis.r0 - 1);
      const act = { F2: () => this.edit(null), Delete: () => this.clear(), Backspace: () => this.clear(), Escape: () => this.hooks.copied(null),
        Home: () => this.select(ctrl ? 0 : v.ar, 0, e.shiftKey), End: () => { const u = this.sheet.used(); this.select(ctrl ? Math.max(0, u.rows - 1) : v.ar, Math.max(0, u.cols - 1), e.shiftKey); },
        PageDown: () => this.select((e.shiftKey ? v.er : v.ar) + page, e.shiftKey ? v.ec : v.ac, e.shiftKey), PageUp: () => this.select((e.shiftKey ? v.er : v.ar) - page, e.shiftKey ? v.ec : v.ac, e.shiftKey) }[k];
      if (act) { e.preventDefault(); act(); return; }
      if (ctrl && e.shiftKey && code === 'KeyV') { this.asValues = Date.now(); return; }
      if (ctrl) { const f = { KeyD: () => this.fillDown(), KeyA: () => this.selectAll() }[code]; if (f) { e.preventDefault(); f(); } }
    });
  }
  _sel2(fn) { // 선택 셀 변경. 전체 열 선택이면 자료가 있는 범위로 좁힌다
    const s = this.sheet, out = [], c2 = Math.min(this.sel.c2, Math.max(s.maxC - 1, this.sel.c1));
    for (const r of this.rows()) for (let c = this.sel.c1; c <= c2; c++) { const x = fn(s.get(r, c), r, c); if (x !== undefined) out.push({ s, r, c, cell: x || undefined }); }
    return out;
  }
  apply(label, changes) { if (changes.length) { this.book.edit(label, changes); this.layout(); this.hooks.change(); this.hooks.select(); } }
  clear() { this.apply('지우기', this._sel2(x => x && (x.v != null || x.f != null) ? (x.s ? { v: null, s: x.s } : null) : undefined)); }
  style(label, fn) { this.apply(label, this._sel2(x => { const { s, ...o } = x || { v: null }; return { ...o, s: fn(s || {}) }; })); }
  fillDown() {
    const rs = this.rows(), { c1, c2 } = this.sel, s = this.sheet, out = [];
    if (this.sel.r1 === this.sel.r2) { if (!this.sel.r1) return; rs.unshift(this.sel.r1 - 1); }
    for (const r of rs.slice(1)) for (let c = c1; c <= Math.min(c2, s.maxC); c++) out.push({ s, r, c, cell: this._moved(s.get(rs[0], c), r - rs[0], 0) });
    this.apply('아래로 채우기', out);
  }
  _moved(x, dr, dc) { return x?.f != null ? { v: null, f: moveFormula(x.f, dr, dc), ...(x.s && { s: x.s }) } : x; }
  _clip() {
    const { ta } = this;
    const copy = cut => e => {
      if (this.editing) return;
      e.preventDefault();
      const s = this.sheet, rs = this.rows(), { c1 } = this.sel, c2 = Math.min(this.sel.c2, Math.max(s.maxC - 1, c1)), cols = [];
      for (let c = c1; c <= c2; c++) if (!s.hiddenCols.has(c)) cols.push(c);
      const text = rs.map(r => cols.map(c => { const t = display(s.get(r, c)); return /[\t\n"]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; }).join('\t')).join('\r\n');
      e.clipboardData.setData('text/plain', text);
      this.clip = { cut, text, book: this.book, sheet: s, rs, cols, cells: rs.map(r => cols.map(c => s.get(r, c))) };
      if (cut) this.clear();
      this.hooks.copied(`${rs.length}행 × ${cols.length}열을 ${cut ? '잘라냈' : '복사했'}습니다`);
    };
    ta.addEventListener('copy', copy(false)); ta.addEventListener('cut', copy(true));
    ta.addEventListener('paste', e => {
      if (this.editing) return;
      e.preventDefault();
      const text = e.clipboardData.getData('text/plain'), norm = t => t.replace(/\r/g, '').replace(/\n$/, '');
      if (!text) return;
      const own = this.clip && norm(this.clip.text) === norm(text) ? this.clip : null, values = Date.now() - (this.asValues || 0) < 1000; this.asValues = 0;
      this._paste(own, own ? own.cells : parseCSV(norm(text), '\t'), values);
    });
  }
  /** 이 프로그램 안에서 복사한 칸의 값만 붙여넣기. 붙여넣을 칸의 서식은 그대로 둔다 */
  pasteValues() { if (this.clip && !this.editing) this._paste(this.clip, this.clip.cells, true); }
  _paste(own, src, values) {
      const s = this.sheet, v = this.sel, h0 = src.length, w0 = Math.max(...src.map(r => r.length));
      const one = h0 === 1 && w0 === 1, hh = one ? Math.min(v.r2, Math.max(s.maxR - 1, v.r1)) - v.r1 + 1 : h0, out = [];
      const targets = []; for (let r = v.r1; targets.length < hh && r < MAX_R; r++) { if (one && r > v.r2) break; if (!s.rowHidden(r)) targets.push(r); }
      const w = one ? Math.min(v.c2, Math.max(s.maxC - 1, v.c1)) - v.c1 + 1 : w0;
      targets.forEach((r, i) => { for (let j = 0; j < w; j++) {
        const c = v.c1 + j; if (c >= MAX_C) break;
        const x = src[one ? 0 : i][one ? 0 : j];
        const old = values && s.get(r, c), date = x?.v != null && isDateFmt(x.s?.numFmt) && !old?.s?.numFmt;
        const cell = own && values ? (x?.v == null ? (old?.s && { v: null, s: old.s }) || undefined : { v: x.v, ...((old?.s || date) && { s: { ...old?.s, ...(date && { numFmt: x.s.numFmt }) } }) }) : own ? (x?.f != null && own.book !== this.book ? { v: x.v, ...(x.s && { s: x.s }) } : own.cut ? x : this._moved(x, r - own.rs[one ? 0 : i], c - own.cols[one ? 0 : j])) : parseInput(x ?? '', s.get(r, c));
        out.push({ s, r, c, cell });
      } });
      this.apply('붙여넣기', out);
      if (targets.length) this.selectRange(v.r1, v.c1, targets[targets.length - 1], v.c1 + w - 1);
  }
}
