// SPDX-License-Identifier: AGPL-3.0-or-later
// 업무 도구 대화상자
import { h, fill, dialog, toast, confirmBox, fmt } from './dom.js';
import { readTable, detectHeader, findHeader } from '../core/table.js';
import { suggestKey, match, pickValue, compare, mergeTables, duplicates, aggregate, cleanCells, splitTable, CLEANERS, AGG_NAME, Cancelled, keyText, fmtOnly } from '../core/tools.js';
import { KEY_OPTS } from '../core/text.js';
import { colName, addr, parseRange } from '../core/refs.js';
import { display, plain } from '../core/value.js';
import { RECIPES, buildFormula, preview, applyBatch, resultFormat } from '../core/batch.js';
import { variants, unify, runs, mergeSame, blankSame, fillSame, applyFill, gatherOrder, gather, combine, suggestHow, HOWS } from '../core/same.js';
import { tokens, suggestTargets, fillForm, addForm, copyLook, fileNames, nameFor } from '../core/form.js';
import { OPS, filterRows, pickRows } from '../core/extract.js';
import { unpivot, pivot, transpose, splitCells, guessSep } from '../core/reshape.js';
import { inspect, KINDS } from '../core/inspect.js';
import { FUNCTIONS } from '../core/formula.js';
import { PII, HOW, scan, hide, findIn } from '../core/privacy.js';
import { understand, explain, execute, scratch, examples } from '../core/say.js';
import { readLine, keepLine, runRoutine, personal } from '../core/routine.js';
import { summarize } from '../core/summary.js';
import { store, recall, remember } from './store.js';
import { Book } from '../core/model.js';
import { saveXlsx, zipFiles } from '../core/io.js';

const YELLOW = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFFF2B3' } }, HEAD = { font: { bold: true }, fill: { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFDCE9E4' } } };
const STAT = { same: '일치', auto: '유사 확정', review: '확인 필요', manual: '직접 확정', none: '없음', empty: '기준값 빈칸' };
const opts = (list, val) => list.map(([v, t]) => h('option', { value: v, selected: String(v) === String(val) }, t));
const select = (list, val, on, label) => h('select', { 'aria-label': label, onchange: e => on(e.target.value) }, opts(list, val));
const check = (label, val, on, tip) => h('label.check', { title: tip }, h('input', { type: 'checkbox', checked: val, onchange: e => on(e.target.checked) }), label);
const headed = rows => { rows[0] = rows[0].map(c => ({ ...c, s: HEAD })); return rows; };
/** 처음에는 접어 두는 세부 설정. 전체 화면 모드에서는 펼쳐 보인다 */
const more = (title, ...kids) => h('details.more', { open: !store.get('simple', true) }, h('summary', title), kids);
const section = (title, ...kids) => h('section', h('h3', title), kids);

const oldNote = reset => h('p.note2', '지난번에 같은 양식에서 쓴 설정을 불러왔습니다.', h('button.link', { onclick: reset }, '처음부터 다시 설정'));
const nameOf = (t, c) => t.headers.find(x => x.c === c)?.name;

export class Tools {
  constructor(app) { this.app = app; }
  sheets() { return this.app.books.flatMap(b => b.sheets.map(s => ({ b, s }))); }
  /** 표 하나 고르기. get()은 readTable 결과 */
  picker(title, init, onchange) {
    const st = { sheet: init, header: detectHeader(init), count: 1, fill: true, skipTotal: true }, el = h('div.picker');
    const read = () => { st.table = readTable(st.sheet, st); };
    const paint = () => {
      const t = st.table;
      fill(el, 
        h('label.field', h('span', title), h('select', { onchange: e => { st.sheet = this.sheets().find(x => x.s.id === +e.target.value).s; st.header = detectHeader(st.sheet); st.count = 1; up(); } },
          this.app.books.map(b => h('optgroup', { label: b.name }, b.sheets.map(s => h('option', { value: s.id, selected: s === st.sheet }, s.name + (this.app.books.length > 1 ? ` — ${b.name}` : ''))))))),
        h('div.inline', h('b', `자료 ${fmt(t.rows.length)}행`), h('span.hint', `머리글은 ${st.header + 1}행${st.count > 1 ? `부터 ${st.count}줄` : ''}${st.skipTotal && t.totals ? ` · 합계 ${t.totals}행 제외` : ''}`)),
        h('details.more', { open: st.open, ontoggle: e => { st.open = e.target.open; } }, h('summary', '머리글 위치가 다른가요?'), h('div.inline', '머리글', h('input.num', { type: 'number', min: 1, value: st.header + 1, 'aria-label': title + ' 머리글 행', onchange: e => { st.header = Math.max(0, (+e.target.value || 1) - 1); up(); } }), '행부터',
          h('input.num', { type: 'number', min: 1, max: 5, value: st.count, 'aria-label': title + ' 머리글 줄 수', onchange: e => { st.count = Math.min(5, Math.max(1, +e.target.value || 1)); up(); } }), '줄',
          st.sheet.merges.length ? check('병합된 칸을 같은 값으로 채워 읽기', st.fill, v => { st.fill = v; up(); }) : null,
          t.totals ? check(`합계·소계로 보이는 ${t.totals}행 제외`, st.skipTotal, v => { st.skipTotal = v; up(); }) : null)),
        h('div.chips', t.headers.slice(0, 14).map(x => h('span', x.name)), t.headers.length > 14 ? h('span', `외 ${t.headers.length - 14}개`) : null));
    };
    const up = () => { read(); paint(); onchange(); };
    read(); paint();
    return { el, st, get table() { return st.table; }, get label() { const x = st.sheet; return `${x.book.name} / ${x.name}`; } };
  }
  second(not) { const l = this.sheets().map(x => x.s); return l.find(s => s.book !== not.book) || l.find(s => s !== not) || not; }
  keyOptions(o, zero = true) {
    return h('div.checks', check('띄어쓰기 무시', o.space, v => o.space = v), check('하이픈·기호 무시', o.symbol, v => o.symbol = v, '123-45-67890과 1234567890을 같게 봅니다'), check('영문 대소문자 무시', o.case, v => o.case = v),
      check('법인 표기 무시', o.corp, v => o.corp = v, '㈜, 주식회사, 농업회사법인 등을 빼고 비교합니다'), zero ? check('앞자리 0 무시', o.zero, v => o.zero = v, '00123과 123을 같게 봅니다') : null);
  }
  /** 긴 작업 실행: 진행률과 취소 버튼 */
  async run(d, actions, fn) {
    const bar = h('progress', { max: 1, value: 0 }), t = h('span', '처리 중…'); let stop = false;
    d.setActions([['취소', () => { stop = true; }]]);
    d.el.querySelector('footer').prepend(h('div.prog', bar, t));
    const inputs = d.body; inputs.inert = true;
    const tick = p => { bar.value = p; t.textContent = `처리 중… ${Math.round(p * 100)}%`; return new Promise(r => setTimeout(() => r(!stop && d.el.isConnected))); };
    try { await tick(0); return await fn(tick); } catch (e) { if (e instanceof Cancelled) toast('작업을 취소했습니다'); else { console.error(e); toast('처리하지 못했습니다: ' + e.message, 'error'); } return null; } finally { inputs.inert = false; d.setActions(actions); }
  }
  result(name, sheets) { const b = new Book(name + '.xlsx'); for (const [n, rows, w] of sheets) { const s = b.addSheet(n, rows); s.freeze = { r: 1, c: 0 }; s.colW = w || []; } b.dirty = true; this.app.protect(b); this.app.addBook(b); this.app.grid.autofit(b.sheets[0].colW.length ? [] : b.sheets[0].rows[0].map((_, i) => i)); for (const s of b.sheets.slice(1)) if (!s.colW.length) s.colW = (s.rows[0] || []).map(() => 130); return b; }

  /* ===== 값 가져오기 ===== */
  lookup() {
    const cur = this.app.sheet, st = { pairs: [], cols: [], key: { ...KEY_OPTS }, auto: 90, review: 70, how: 'first', info: true };
    const body = h('div'), A = this.picker('값을 채울 표', cur, () => reset()), B = this.picker('값을 찾아올 표', this.second(cur), () => reset()), map = h('div');
    const reset = () => {
      const k = suggestKey(A.table, B.table);
      st.pairs = [{ a: k?.a, b: k?.b, mode: k?.exact ? 'exact' : 'fuzzy' }];
      st.cols = []; st.old = false;
      const m = recall('lookup', A.table, B.table), id = (t, n) => t.headers.find(x => x.name === n)?.c;
      if (m) { st.old = true; st.pairs = m.pairs.map(p => ({ a: id(A.table, p.a), b: id(B.table, p.b), mode: p.mode })); st.cols = m.cols.map(c => ({ b: id(B.table, c.b), to: c.to == null ? 'new' : id(A.table, c.to) })); Object.assign(st, { key: { ...m.key }, auto: m.auto, review: m.review, how: m.how, info: m.info }); }
      paint();
    };
    const paint = () => {
      const a = A.table.headers.map(x => [x.c, x.name]), b = B.table.headers.map(x => [x.c, x.name]);
      fill(map, st.old ? oldNote(() => { st.old = false; const k = suggestKey(A.table, B.table); st.pairs = [{ a: k?.a, b: k?.b, mode: k?.exact ? 'exact' : 'fuzzy' }]; st.cols = []; paint(); }) : null,
        section('1. 무엇이 같으면 같은 자료인가요?',
          st.pairs.map((p, i) => h('div.pair', select(a, p.a, v => p.a = +v, '대상 열'), h('span', '='), select(b, p.b, v => p.b = +v, '참조 열'), select([['exact', '똑같아야 함'], ['fuzzy', '비슷해도 됨']], p.mode, v => { p.mode = v; paint(); }, '비교 방식'), st.pairs.length > 1 ? h('button.x', { 'aria-label': '조건 삭제', onclick: () => { st.pairs.splice(i, 1); paint(); } }, '×') : null)),
          h('button.link', { onclick: () => { if (!a.length || !b.length) return; st.pairs.push({ a: a[Math.min(1, a.length - 1)][0], b: b[Math.min(1, b.length - 1)][0], mode: 'exact' }); paint(); } }, '+ 조건 추가 (동명이인은 지역·생년월일 등을 함께 지정)'),
          more('세부 설정', this.keyOptions(st.key),
          st.pairs.some(p => p.mode === 'fuzzy') ? h('div.inline', '유사도', h('input.num', { type: 'number', min: 50, max: 100, value: st.auto, 'aria-label': '자동 확정 기준', onchange: e => st.auto = +e.target.value }), '% 이상은 자동 확정,', h('input.num', { type: 'number', min: 30, max: 100, value: st.review, 'aria-label': '확인 기준', onchange: e => st.review = +e.target.value }), '% 이상은 직접 확인') : null)),
        section('2. 어떤 값을 가져올까요?',
          h('div.cols', B.table.headers.map(x => { const c = st.cols.find(y => y.b === x.c); return h('div.colpick' + (c ? '.on' : ''), check(x.name, !!c, v => { v ? st.cols.push({ b: x.c, to: 'new' }) : st.cols.splice(st.cols.indexOf(c), 1); paint(); }), c ? select([['new', '→ 새 열로 추가'], ...a.map(([v, t]) => [v, `→ '${t}' 열의 빈칸 채우기`])], c.to, v => c.to = v === 'new' ? v : +v, '넣을 위치') : null); })),
          more('세부 설정', h('div.inline', '같은 자료가 여러 행이면', select([['first', '첫 번째 값'], ['sum', '숫자 합계'], ['join', '모두 쉼표로 연결']], st.how, v => st.how = v, '중복 처리')),
          h('div.checks', check("'매칭 결과'·'유사도'·'찾은 이름' 열도 추가", st.info, v => st.info = v)))));
    };
    reset(); body.append(h('div.two', A.el, B.el), map);
    const go = async () => {
      if (!A.table.headers.length || !B.table.headers.length) return toast('자료가 있는 표를 선택하세요', 'error');
      if (!st.cols.length) return toast('가져올 열을 하나 이상 선택하세요', 'error');
      if (A.st.sheet === B.st.sheet) return toast('서로 다른 시트를 선택하세요', 'error');
      if (st.review > st.auto) return toast('직접 확인 기준은 자동 확정 기준보다 낮아야 합니다', 'error');
      const m = await this.run(d, acts, t => match(A.table, B.table, st.pairs, { key: st.key, auto: st.auto / 100, review: st.review / 100 }, t));
      if (m) { remember('lookup', { pairs: st.pairs.map(p => ({ a: nameOf(A.table, p.a), b: nameOf(B.table, p.b), mode: p.mode })), cols: st.cols.map(c => ({ b: nameOf(B.table, c.b), to: c.to === 'new' ? null : nameOf(A.table, c.to) })), key: st.key, auto: st.auto, review: st.review, how: st.how, info: st.info }, A.table, B.table); d.close(); this.lookupReview(A, B, st, m); }
    };
    const acts = [['취소', c => c()], ['매칭 시작', go, 'primary']];
    const d = dialog('값 가져오기 — 다른 표에서 같은 자료를 찾아 채우기', body, acts, { wide: true });
  }
  lookupReview(A, B, st, m) {
    const ta = A.table, tb = B.table, ca = st.pairs.map(p => p.a), cb = st.pairs.map(p => p.b);
    const count = k => m.rows.filter(r => r.status === k).length;
    let tab = count('review') ? 'review' : 'all', page = 0; const body = h('div');
    const paint = () => {
      const dup = m.rows.filter(r => r.pick != null && r.dup > 1).length, list = tab === 'all' ? m.rows : tab === 'dup' ? m.rows.filter(r => r.pick != null && r.dup > 1) : m.rows.filter(r => r.status === tab), N = 100, pages = Math.max(1, Math.ceil(list.length / N)); page = Math.min(page, pages - 1);
      const tb1 = (k, t, n) => n || k === 'all' ? h('button' + (tab === k ? '.on' : ''), { onclick: () => { tab = k; page = 0; paint(); } }, `${t} ${fmt(n)}`) : null;
      fill(body, h('div.tabs', tb1('all', '전체', m.rows.length), ['same', 'auto', 'review', 'manual', 'none', 'empty'].map(k => tb1(k, STAT[k], count(k))), tb1('dup', '참조 중복', dup)),
        tab === 'review' ? h('p.hint', '비슷한 후보가 있지만 확신할 수 없는 자료입니다. 맞는 후보를 고르면 확정되고, 그대로 두면 값을 넣지 않습니다.', h('button.link', { onclick: () => { for (const r of m.rows) if (r.status === 'review') { r.pick = r.cands[0].i; r.status = 'manual'; r.dup = m.rowsOf(r.pick).length; } tab = 'manual'; paint(); } }, '모두 1순위로 확정')) : tab === 'dup' ? h('p.hint', "참조 표에 같은 자료가 여러 행 있습니다. '" + { first: '첫 번째 값', sum: '숫자 합계', join: '모두 연결' }[st.how] + "' 방식으로 가져옵니다.") : null,
        h('div.tablewrap', h('table', h('thead', h('tr', ['행', '채울 표의 자료', '결과', '유사도', '찾은 자료', ...st.cols.map(c => tb.headers.find(x => x.c === c.b).name)].map(x => h('th', x)))),
          h('tbody', list.slice(page * N, page * N + N).map(r => h('tr', h('td.n', r.r + 1), h('td', keyText(ta, r.r, ca)), h('td', h('span.tag.' + r.status, STAT[r.status])), h('td.n', r.pick != null || r.cands.length ? Math.round((r.cands.find(c => c.i === r.pick) || r.cands[0])?.score * 100) + '%' : ''),
            h('td', r.status === 'same' || !r.cands.length ? (r.pick != null ? keyText(tb, tb.rows[r.pick], cb) + (r.dup > 1 ? ` (${r.dup}행)` : '') : '—') :
              select([['', '선택 안 함'], ...r.cands.map(c => [c.i, `${keyText(tb, tb.rows[c.i], cb)} · ${Math.round(c.score * 100)}%`])], r.pick ?? '', v => { r.pick = v === '' ? null : +v; r.status = v === '' ? 'review' : 'manual'; r.dup = r.pick == null ? 0 : m.rowsOf(r.pick).length; paint(); }, '후보 선택')),
            st.cols.map(c => h('td', r.pick != null ? display(pickValue(tb, m.rowsOf(r.pick), c.b, st.how)) : ''))))))),
        pages > 1 ? h('div.pager', h('button', { disabled: !page, onclick: () => { page--; paint(); } }, '이전'), `${page + 1} / ${pages}`, h('button', { disabled: page + 1 >= pages, onclick: () => { page++; paint(); } }, '다음')) : null);
    };
    paint();
    dialog('매칭 결과 확인', body, [['닫기', c => c()], ['표에 적용', c => {
      const s = A.st.sheet, b = s.book, ch = [], end = s.used().cols; let col = end, skipped = 0;
      const put = (r, k, cell) => ch.push({ s, r, c: k, cell }), hr = ta.header + ta.count - 1, hs = s.get(ta.header, ta.headers[ta.headers.length - 1].c)?.s;
      for (const x of st.cols) {
        const to = x.to === 'new' ? col++ : x.to;
        if (x.to === 'new') put(hr, to, { v: tb.headers.find(y => y.c === x.b).name, s: hs });
        for (const r of m.rows) if (r.pick != null) { const old = s.get(r.r, to); if (x.to !== 'new' && old && (old.v != null && old.v !== '' || old.f != null)) { skipped++; continue; } const v = pickValue(tb, m.rowsOf(r.pick), x.b, st.how); if (v) put(r.r, to, old?.s ? { v: v.v, s: { ...old.s, ...(v.s || {}) } } : v); }
      }
      if (st.info) { ['매칭 결과', '유사도', '찾은 이름'].forEach((t, i) => put(hr, col + i, { v: t, s: hs })); for (const r of m.rows) { put(r.r, col, { v: STAT[r.status] }); if (r.pick != null) { put(r.r, col + 1, { v: r.cands.find(q => q.i === r.pick)?.score ?? 1, s: { numFmt: '0%' } }); put(r.r, col + 2, { v: keyText(tb, tb.rows[r.pick], cb) }); } } }
      b.edit('값 가져오기', ch); c(); this.app.show(b, s); this.app.grid.autofit(Array.from({ length: s.used().cols - end }, (_, i) => end + i)); this.app.grid.reveal(ta.header, end); this.app.grid.draw();
      toast(`${fmt(m.rows.filter(r => r.pick != null).length)}행에 값을 가져왔습니다${skipped ? ` (이미 값이 있는 ${fmt(skipped)}칸은 그대로 둠)` : ''}. Ctrl+Z로 되돌릴 수 있습니다`);
    }, 'primary']], { wide: true });
  }

  /* ===== 교차 검증 ===== */
  compare() {
    const cur = this.app.sheet, st = { others: [], key: { ...KEY_OPTS }, tol: 0, zeroBlank: false, sumDup: false, mark: true };
    const A = this.picker('기준 표', cur, () => { st.others.forEach(init); paint(); }), list = h('div');
    const init = o => {
      const common = A.table.headers.map(x => [x, findHeader(o.p.table.headers, x.name)]).filter(x => x[1]);
      const k = suggestKey(A.table, o.p.table);
      o.keys = [{ a: k?.a, b: k?.b }];
      o.vals = common.filter(([x, y]) => x.c !== k?.a && y.c !== k?.b).map(([x, y]) => ({ a: x.c, b: y.c }));
      const m = !o.fresh && recall('compare', A.table, o.p.table), ix = l => l.map(p => ({ a: A.table.headers.find(x => x.name === p.a)?.c, b: o.p.table.headers.find(x => x.name === p.b)?.c }));
      o.old = !!m; if (m) { o.keys = ix(m.keys); o.vals = ix(m.vals); }
    };
    const add = sheet => { const o = {}; o.p = this.picker('비교할 표', sheet, () => { init(o); paint(); }); init(o); st.others.push(o); paint(); };
    const paint = () => {
      const a = A.table.headers.map(x => [x.c, x.name]);
      fill(list, ...st.others.map((o, i) => {
        const b = o.p.table.headers.map(x => [x.c, x.name]);
        const rows = (arr, min) => arr.map((p, j) => h('div.pair', select(a, p.a, v => p.a = +v, '기준 열'), h('span', '='), select(b, p.b, v => p.b = +v, '비교 열'), arr.length > min ? h('button.x', { 'aria-label': '삭제', onclick: () => { arr.splice(j, 1); paint(); } }, '×') : null));
        return h('div.card', st.others.length > 1 ? h('button.x.rm', { 'aria-label': '비교 표 삭제', onclick: () => { st.others.splice(i, 1); paint(); } }, '×') : null, o.p.el, o.old ? oldNote(() => { o.fresh = true; init(o); paint(); }) : null,
          h('div.two', h('div', h('h4', '같은 자료를 찾는 열'), rows(o.keys, 1), h('button.link', { onclick: () => { if (!a.length || !b.length) return; o.keys.push({ a: a[0][0], b: b[0][0] }); paint(); } }, '+ 열 추가')),
            h('div', h('h4', '값이 같은지 확인할 열'), o.vals.length ? rows(o.vals, 0) : h('p.hint', '선택한 열이 없으면 있고 없음만 확인합니다.'), h('button.link', { onclick: () => { if (!a.length || !b.length) return; o.vals.push({ a: a[Math.min(1, a.length - 1)][0], b: b[Math.min(1, b.length - 1)][0] }); paint(); } }, '+ 열 추가'))));
      }), h('button.link', { onclick: () => add(this.second(A.st.sheet)) }, '+ 비교할 표 추가 (여러 파일을 한 번에 대조)'));
    };
    const others = this.sheets().map(x => x.s).filter(s => s.book !== cur.book); add(others[0] || this.second(cur));
    const used = new Set([others[0]?.book]); for (const s of others) if (!used.has(s.book)) { used.add(s.book); add(s); }
    const body = h('div', A.el, list, more('세부 설정 (띄어쓰기·법인 표기·허용 오차 등)', this.keyOptions(st.key), h('div.inline', '숫자 차이', h('input.num', { type: 'number', min: 0, step: 'any', value: 0, 'aria-label': '허용 오차', onchange: e => st.tol = Math.abs(+e.target.value) || 0 }), '까지는 같은 값으로 봄'),
      h('div.checks', check('빈칸과 0을 같게', false, v => st.zeroBlank = v), check('같은 자료가 여러 행이면 숫자를 합산해 비교', false, v => st.sumDup = v), check('다른 칸을 원본 표에 노란색으로 표시', true, v => st.mark = v))));
    const go = async () => {
      if (!A.table.headers.length || st.others.some(o => !o.p.table.headers.length)) return toast('자료가 있는 표를 선택하세요', 'error');
      if (st.others.some(o => o.p.st.sheet === A.st.sheet)) return toast('기준 표와 다른 시트를 선택하세요', 'error');
      const r = await this.run(d, acts, t => compare(A.table, st.others.map(o => ({ t: o.p.table, label: o.p.label, keys: o.keys, vals: o.vals })), { key: st.key, tol: st.tol, zeroBlank: st.zeroBlank, sumDup: st.sumDup }, t));
      if (r) { for (const o of st.others) { const n = l => l.map(p => ({ a: nameOf(A.table, p.a), b: nameOf(o.p.table, p.b) })); remember('compare', { keys: n(o.keys), vals: n(o.vals) }, A.table, o.p.table); } d.close(); this.compareResult(A, st, r); }
    };
    const acts = [['취소', c => c()], ['검증 시작', go, 'primary']], d = dialog('교차 검증 — 여러 표의 자료가 서로 맞는지 대조하기', body, acts, { wide: true });
  }
  compareResult(A, st, { recs, stats }) {
    const name = (t, c) => t.headers.find(x => x.c === c)?.name ?? colName(c), T = { diff: '값 다름', onlyA: '기준에만 있음', onlyB: '비교에만 있음', dup: '중복', empty: '기준값 빈칸' };
    const sum = [['비교한 표', '양쪽에 있음', '모두 일치', '값 다른 자료', '값 다른 칸', '기준에만 있음', '비교에만 있음', '중복 자료', '기준값 빈칸 행'], ...stats.map(s => [s.label, s.both, s.same, s.diff, s.cells, s.onlyA, s.onlyB, s.dup, s.empty])];
    const desc = r => r.type === 'dup' ? `기준 ${r.na}행 · 비교 ${r.nb}행` : r.type === 'empty' ? (r.side === 'a' ? '기준 표' : '비교 표') : r.near ? `표기만 다를 수 있음: ${r.near.text} (${Math.round(r.near.score * 100)}%)` : '';
    const rows = recs.map(r => { const o = st.others[r.src]; return [r.label, T[r.type], r.key, r.type === 'diff' ? name(A.table, r.ca) + (name(A.table, r.ca) !== name(o.p.table, r.cb) ? ` ↔ ${name(o.p.table, r.cb)}` : '') : '', r.va, r.vb, r.delta, r.a != null ? r.a + 1 : null, r.b != null ? r.b + 1 : null, desc(r)]; });
    const cols = ['비교한 표', '구분', '자료', '항목', '기준 값', '비교 값', '차이', '기준 행', '비교 행', '참고'];
    const goto = r => { const s = r.a != null ? A.st.sheet : st.others[r.src].p.st.sheet; d.close(); this.app.show(s.book, s); this.app.grid.select(r.a ?? r.b, (r.a != null ? r.ca : r.cb) ?? 0); };
    let tab = 'all'; const box = h('div');
    const paint = () => {
      const ix = recs.map((r, i) => i).filter(i => tab === 'all' || recs[i].type === tab);
      fill(box, h('div.tabs', ['all', ...Object.keys(T)].map(k => { const n = k === 'all' ? recs.length : recs.filter(r => r.type === k).length; return n || k === 'all' ? h('button' + (k === tab ? '.on' : ''), { onclick: () => { tab = k; paint(); } }, `${T[k] || '전체'} ${fmt(n)}`) : null; })),
        ix.length ? h('div.tablewrap', h('table.click', h('thead', h('tr', cols.slice(stats.length > 1 ? 0 : 1).map(c => h('th', c)))), h('tbody', ix.slice(0, 500).map(i => h('tr', { tabIndex: 0, onclick: () => goto(recs[i]), onkeydown: e => e.key === 'Enter' && goto(recs[i]) }, rows[i].slice(stats.length > 1 ? 0 : 1).map((c, j) => h('td' + (typeof c === 'number' ? '.n' : ''), c?.v !== undefined ? display(c) : typeof c === 'number' ? fmt(c) : c ?? ''))))))) : h('p.ok', '다른 점이 없습니다. 모든 자료가 일치합니다.'),
        ix.length > 500 ? h('p.hint', `처음 500건만 보여 줍니다. 전체 ${fmt(ix.length)}건은 결과 파일로 확인하세요.`) : null);
    };
    paint();
    if (st.mark) {
      const by = new Map(), mk = (s, r, c) => { if (r == null || c == null) return; if (!by.has(s)) by.set(s, new Map()); by.get(s).set(r + ':' + c, [r, c]); };
      for (const r of recs) if (r.type === 'diff') { mk(A.st.sheet, r.a, r.ca); mk(st.others[r.src].p.st.sheet, r.b, r.cb); }
      const books = new Map(); for (const [s, m] of by) { if (!books.has(s.book)) books.set(s.book, []); for (const [r, c] of m.values()) { const x = s.get(r, c) || { v: null }; books.get(s.book).push({ s, r, c, cell: { ...x, s: { ...x.s, fill: YELLOW } } }); } }
      for (const [b, l] of books) b.edit('차이 표시', l);
      this.app.refresh();
    }
    const d = dialog('교차 검증 결과', h('div', h('div.tablewrap.sum', h('table', h('thead', h('tr', sum[0].map(x => h('th', x)))), h('tbody', stats.map((s, i) => h('tr', sum[i + 1].map((x, j) => h('td' + (j ? '.n' : ''), j ? fmt(x) : x))))))), recs.length ? h('p.hint', '행을 누르면 원본의 해당 칸으로 이동합니다.') : null, box), [['닫기', c => c()], ['결과를 새 파일로 만들기', c => {
      const cell = x => x == null || x === '' ? undefined : x?.v !== undefined ? { v: x.v, s: fmtOnly(x) } : { v: x };
      this.result('교차검증 결과', [['요약', headed(sum.map(r => r.map(cell)))], ['상세', headed([cols, ...rows].map(r => r.map(cell)))]]); c();
    }, 'primary']], { wide: true });
  }

  /* ===== 시트 합치기 ===== */
  merge() {
    const all = this.sheets().map(x => ({ ...x, on: x.s.used().rows > 0, header: detectHeader(x.s) })); let source = true;
    const body = h('div', h('p.hint', '머리글 이름이 같은 열끼리 맞춰 한 시트로 모읍니다. 열 순서가 달라도 됩니다.'), h('div.tablewrap', h('table', h('thead', h('tr', ['', '파일', '시트', '머리글 행', '행 수'].map(x => h('th', x)))), h('tbody', all.map(x => h('tr', h('td', h('input', { type: 'checkbox', checked: x.on, 'aria-label': x.s.name + ' 포함', onchange: e => x.on = e.target.checked })), h('td', x.b.name), h('td', x.s.name), h('td', h('input.num', { type: 'number', min: 1, value: x.header + 1, 'aria-label': '머리글 행', onchange: e => x.header = Math.max(0, e.target.value - 1) })), h('td.n', fmt(x.s.used().rows))))))), h('div.checks', check('원본 파일·시트 이름 열 추가', true, v => source = v)));
    dialog('시트 합치기', body, [['취소', c => c()], ['합치기', c => {
      const l = all.filter(x => x.on); if (l.length < 2) return toast('시트를 두 개 이상 선택하세요', 'error');
      const list = l.map(x => ({ t: readTable(x.s, { header: x.header }), book: x.b.name, sheet: x.s.name })), rows = mergeTables(list, { source }), tot = list.reduce((a, x) => a + x.t.totals, 0);
      c(); this.result('합친 자료', [['합친 자료', headed(rows)]]); toast(`${l.length}개 시트, ${fmt(rows.length - 1)}행을 합쳤습니다${tot ? ` (합계·소계로 보이는 ${tot}행 제외)` : ''}`);
    }, 'primary']], { wide: true });
  }

  /* ===== 중복 찾기 ===== */
  dedupe() {
    const st = { cols: new Set(), key: { ...KEY_OPTS }, fuzzy: false, min: 85 }, box = h('div');
    const paint = () => fill(box, section('같은지 비교할 열', h('div.checks', P.table.headers.map(x => check(x.name, st.cols.has(x.c), v => v ? st.cols.add(x.c) : st.cols.delete(x.c))))), section('비교 방법', more('세부 설정', this.keyOptions(st.key)), h('div.checks', check('비슷한 것도 찾기 (오타·표기 차이)', st.fuzzy, v => { st.fuzzy = v; paint(); })), st.fuzzy ? h('div.inline', '유사도', h('input.num', { type: 'number', min: 50, max: 100, value: st.min, 'aria-label': '유사도', onchange: e => st.min = +e.target.value }), '% 이상') : null));
    const P = this.picker('검사할 표', this.app.sheet, () => { st.cols.clear(); paint(); }); paint();
    const go = async () => {
      if (!st.cols.size) return toast('비교할 열을 선택하세요', 'error');
      const cols = [...st.cols], g = await this.run(d, acts, t => duplicates(P.table, cols, { key: st.key, fuzzy: st.fuzzy, min: st.min / 100 }, t));
      if (!g) return;
      d.close(); if (!g.length) return toast('중복된 자료가 없습니다');
      const t = P.table, s = P.st.sheet, extra = g.reduce((a, x) => a + x.rows.length - 1, 0), drop = new Set(); g.forEach(x => x.rows.slice(1).forEach(r => { if (!st.fuzzy || r.score === 1) drop.add(r.r); }));
      const heads = t.headers, cnt = h('b', fmt(drop.size));
      dialog('중복 결과', h('div', h('p.msg', `${fmt(g.length)}개 묶음에서 중복 ${fmt(extra)}행을 찾았습니다. 삭제할 행으로 `, cnt, '행이 선택되어 있습니다.', st.fuzzy ? ' 표기가 다른 행은 직접 확인하고 선택하세요.' : ''), h('div.tablewrap', h('table', h('thead', h('tr', ['삭제', '묶음', '행', '유사도', ...heads.map(x => x.name)].map(x => h('th', x)))), h('tbody', g.slice(0, 300).flatMap((x, i) => x.rows.map((r, j) => h('tr' + (j ? '' : '.first'), h('td', h('input', { type: 'checkbox', checked: drop.has(r.r), 'aria-label': `${r.r + 1}행 삭제`, onchange: e => { e.target.checked ? drop.add(r.r) : drop.delete(r.r); cnt.textContent = fmt(drop.size); } })), h('td.n', i + 1), h('td.n', r.r + 1), h('td.n', Math.round(r.score * 100) + '%'), heads.map(y => h('td', display(t.cell(r.r, y.c)))))))))), g.length > 300 ? h('p.hint', `처음 300개 묶음만 보여 줍니다. 나머지도 삭제 대상에 포함됩니다.`) : null),
        [['닫기', c => c()], ['노란색으로 표시', c => { s.book.edit('중복 표시', g.flatMap(x => x.rows.flatMap(r => cols.map(k => { const y = s.get(r.r, k) || { v: null }; return { s, r: r.r, c: k, cell: { ...y, s: { ...y.s, fill: YELLOW } } }; })))); c(); this.app.show(s.book, s); }],
          ['목록을 새 파일로', c => { c(); this.result('중복 목록', [['중복 목록', headed([['묶음', '행', '유사도', ...heads.map(x => x.name)].map(v => ({ v })), ...g.flatMap((x, i) => x.rows.map(r => [{ v: i + 1 }, { v: r.r + 1 }, { v: r.score, s: { numFmt: '0%' } }, ...heads.map(y => { const q = t.cell(r.r, y.c); return q?.v != null ? { v: q.v, s: fmtOnly(q) } : undefined; })]))])]]); }],
          ['선택한 행 삭제', c => { if (!drop.size) return toast('삭제할 행을 선택하세요', 'error'); s.book.remove(s, 'r', [...drop]); c(); this.app.show(s.book, s); toast(`${fmt(drop.size)}행을 삭제했습니다. Ctrl+Z로 되돌릴 수 있습니다`); }, 'primary']], { wide: true });
    };
    const acts = [['취소', c => c()], ['중복 찾기', go, 'primary']], d = dialog('중복 찾기', h('div', P.el, box), acts, { wide: true });
  }

  /* ===== 집계 ===== */
  aggregate() {
    let by = [], vals = []; const box = h('div');
    const reset = () => { const t = P.table, num = t.headers.filter(x => t.rows.slice(0, 50).some(r => typeof t.cell(r, x.c)?.v === 'number') && !/번호|코드|일자|날짜|연도/.test(x.name)); by = t.headers.length ? [(t.headers.find(x => !num.includes(x)) || t.headers[0]).c] : []; vals = num.slice(0, 1).map(x => ({ c: x.c, fn: 'sum' })); paint(); };
    const paint = () => { const l = P.table.headers.map(x => [x.c, x.name]); fill(box, section('묶을 기준', by.map((c, i) => h('div.pair', select(l, c, v => by[i] = +v, '기준 열'), by.length > 1 ? h('button.x', { 'aria-label': '삭제', onclick: () => { by.splice(i, 1); paint(); } }, '×') : null)), h('button.link', { onclick: () => { if (!l.length) return; by.push(l[0][0]); paint(); } }, '+ 기준 추가')),
      section('계산할 값', vals.map((x, i) => h('div.pair', select(l, x.c, v => x.c = +v, '값 열'), select(Object.entries(AGG_NAME), x.fn, v => x.fn = v, '계산 방법'), h('button.x', { 'aria-label': '삭제', onclick: () => { vals.splice(i, 1); paint(); } }, '×'))), h('button.link', { onclick: () => { if (!l.length) return; vals.push({ c: l[l.length - 1][0], fn: 'sum' }); paint(); } }, '+ 값 추가'))); };
    const P = this.picker('집계할 표', this.app.sheet, () => reset()); reset();
    dialog('집계표 만들기', h('div', P.el, box), [['취소', c => c()], ['집계', c => { if (!by.length || !P.table.headers.length) return toast('집계할 자료가 없습니다', 'error'); const r = aggregate(P.table, by, vals); c(); this.result('집계표', [['집계', headed(r.rows)]]); toast(`${fmt(r.groups)}개 항목으로 집계했습니다${r.bad ? `. 숫자가 아닌 값 ${fmt(r.bad)}개는 계산에서 빠졌습니다` : ''}`, r.bad ? 'error' : ''); }, 'primary']], { wide: true });
  }

  /* ===== 데이터 정리 ===== */
  clean() {
    const g = this.app.grid, s = this.app.sheet, ops = new Set(['trim']), u = s.used(), c2 = Math.min(g.sel.c2, u.cols - 1), coords = []; const single = g.sel.r1 === g.sel.r2 && g.sel.c1 === c2;
    const rs = single ? readTable(s).rows.filter(r => !s.rowHidden(r)) : g.rows(); for (const r of rs) if (r < u.rows) for (let c = g.sel.c1; c <= c2; c++) coords.push([r, c]);
    const pv = h('div'); let ch = [];
    const paint = () => { ch = cleanCells(s, coords, Object.keys(CLEANERS).filter(k => ops.has(k))); fill(pv, h('p.msg', h('b', fmt(ch.length)), '칸이 바뀝니다'), ch.length ? h('div.tablewrap', h('table', h('thead', h('tr', ['위치', '지금', '바뀐 뒤'].map(x => h('th', x)))), h('tbody', ch.slice(0, 50).map(x => h('tr', h('td', addr(x.r, x.c)), h('td', h('code', plain(s.get(x.r, x.c)))), h('td', h('code', display(x.cell)))))))) : ''); };
    paint();
    dialog('데이터 정리', h('div', h('p.hint', single ? `${colName(g.sel.c1)}열의 자료 ${fmt(coords.length)}칸이 대상입니다. 일부만 정리하려면 먼저 범위를 선택하세요.` : `선택한 ${fmt(coords.length)}칸이 대상입니다.`), h('div.checks.col', Object.entries(CLEANERS).map(([k, [t]]) => check(t, ops.has(k), v => { v ? ops.add(k) : ops.delete(k); paint(); }))), pv), [['취소', c => c()], ['적용', c => { if (!ch.length) return toast('바뀌는 칸이 없습니다', 'error'); g.apply('데이터 정리', ch); c(); toast(`${fmt(ch.length)}칸을 정리했습니다`); }, 'primary']], { wide: true });
  }

  /* ===== 시트 나누기 ===== */
  split() {
    let col, how = 'sheets'; const box = h('div');
    const paint = () => { const l = P.table.headers.map(x => [x.c, x.name]); if (!l.some(x => x[0] === col)) col = l[0]?.[0]; const n = splitTable(P.table, col).length; fill(box, section('나누는 기준', h('div.pair', select(l, col, v => { col = +v; paint(); }, '기준 열'), h('b', `${fmt(n)}개로 나뉩니다`))), section('결과', h('div.pair', select([['sheets', '한 파일 안에 시트로'], ['files', '각각 엑셀 파일로 (ZIP 저장)']], how, v => how = v, '결과 형태')))); };
    const P = this.picker('나눌 표', this.app.sheet, () => paint()); paint();
    dialog('시트 나누기', h('div', P.el, box), [['취소', c => c()], ['나누기', async c => {
      const parts = splitTable(P.table, col); if (parts.length > 300) return toast(`${fmt(parts.length)}개는 너무 많습니다. 300개 이하로 나뉘는 열을 고르세요`, 'error');
      c(); const w = P.table.headers.map(x => P.st.sheet.colW[x.c] || 110);
      if (how === 'sheets') { this.result('나눈 자료', parts.map(p => [p.name, headed(p.rows), w])); return; }
      const files = [], seen = new Set(); for (const p of parts) { const b = this.app.protect(new Book('x'), false), s = b.addSheet(p.name, headed(p.rows)); s.colW = w; let n = p.name.replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/[. ]+$/, '').slice(0, 80) || '_', k = 2; const n0 = n; while (seen.has(n.toLowerCase())) n = `${n0} (${k++})`; seen.add(n.toLowerCase()); files.push([n + '.xlsx', await saveXlsx(b)]); }
      if (await this.app.saveBlob('나눈 자료.zip', await zipFiles(files), 'application/zip') && this.app.books.some(b => b.password)) toast('ZIP 안의 엑셀 파일에는 원본과 같은 암호를 걸었습니다');
    }, 'primary']], { wide: true });
  }

  /* ===== 일괄 계산 ===== */
  batch() {
    const cats = ['숫자', '글자', '날짜', '조건', '내 계산식'], st = { cat: '숫자', id: null, v: {}, blank: true, to: '', name: null, asValue: false, custom: '', also: new Set() };
    const list = h('div'), form = h('div'), pv = h('div'), saved = () => store.get('formulas', []);
    const T = () => P.table, find = () => RECIPES.find(r => r.id === st.id), names = () => T().headers.map(x => [x.name, x.name]);
    const src = () => st.id === 'custom' ? st.custom : find() ? buildFormula(find(), st.v, st.blank) : '';
    const autoName = () => st.id === 'custom' ? (st.label || '계산 결과') : find()?.name(st.v) || '계산 결과', nf = () => find()?.nf || null;
    const guess = r => { // 열 종류에 맞는 첫 열을 미리 골라 둔다
      const t = T(), rows = t.rows.slice(0, 40), kind = x => { const v = rows.map(q => t.cell(q, x.c)).filter(c => c?.v != null); return !v.length ? '' : v.every(c => typeof c.v === 'number') ? (/[ymd]/i.test(v[0].s?.numFmt || '') ? '날짜' : '숫자') : v.every(c => typeof c.v === 'string' && /^(19|20)\d\d[-./]/.test(c.v)) ? '날짜' : '글자'; };
      const fit = t.headers.filter(x => !/번호|코드|연번|순번/.test(x.name) || r.cat === '글자').filter(x => kind(x) === (r.cat === '조건' ? (r.id === 'gsum' ? '글자' : '숫자') : r.cat)), nums = t.headers.filter(x => kind(x) === '숫자'), pool = fit.length ? fit : t.headers; let i = 0; st.v = {};
      for (const a of r.a) st.v[a.k] = a.type === 'cols' ? (r.cat === '숫자' ? pool.map(x => x.name) : []) : a.type === 'col' ? (r.id === 'gsum' && a.k === 'b' ? nums[0] || pool[0] : pool[i++ % pool.length])?.name : a.def;
    };
    const choose = (id, f) => { st.id = id; st.name = null; st.label = null; if (id === 'custom') { st.custom = f?.f ?? st.custom; st.label = f?.name; } else guess(find()); paint(); setTimeout(() => form.scrollIntoView({ block: 'nearest' })); };
    const paintList = () => {
      const mine = saved(), tile = (t, d, on, fn, del) => h('div.tile' + (on ? '.on' : ''), h('button', { type: 'button', 'aria-pressed': String(on), onclick: fn }, h('b', t), h('small', d)), del && h('button.x', { 'aria-label': t + ' 삭제', onclick: del }, '×'));
      fill(list, h('div.tabs', cats.map(k => h('button' + (st.cat === k ? '.on' : ''), { onclick: () => { st.cat = k; paintList(); } }, k))),
        h('div.tiles', st.cat === '내 계산식' ? [tile('직접 만들기', '열 이름으로 식 쓰기', st.id === 'custom' && !st.label, () => choose('custom', { f: '' })), mine.map((m, i) => tile(m.name, m.f, st.id === 'custom' && st.label === m.name, () => choose('custom', m), () => { mine.splice(i, 1); store.set('formulas', mine); paintList(); }))] : RECIPES.filter(r => r.cat === st.cat).map(r => tile(r.t, r.d, st.id === r.id, () => choose(r.id)))));
    };
    const input = a => {
      const set = v => { st.v[a.k] = v; paintOut(); };
      if (a.type === 'cols') return h('div.field', h('span', a.label), h('div.checks', T().headers.map(x => check(x.name, st.v[a.k].includes(x.name), v => set(T().headers.map(y => y.name).filter(n => n === x.name ? v : st.v[a.k].includes(n)))))));
      return h('label.field', h('span', a.label), a.type === 'col' ? select(names(), st.v[a.k], set, a.label) : a.type === 'select' ? select(a.list, st.v[a.k], set, a.label) : h('input', { type: a.type === 'num' ? 'number' : 'text', step: 'any', value: st.v[a.k], 'aria-label': a.label, oninput: e => set(e.target.value) }));
    };
    const same = () => this.sheets().map(x => x.s).filter(s => s !== P.st.sheet && s.used().rows > 1);
    const paintForm = () => {
      if (!st.id) { fill(form, h('p.hint', '위에서 할 계산을 고르세요. 고르면 결과를 미리 보여 줍니다.')); return; }
      const custom = st.id === 'custom'; let area;
      if (custom) {
        area = h('textarea.formula', { value: st.custom, rows: 2, spellcheck: false, placeholder: '예: [수량]*[단가]   또는   IF([점수]>=60,"합격","불합격")', 'aria-label': '계산식', oninput: e => { st.custom = e.target.value; paintOut(); } });
        const put = t => { area.setRangeText(t, area.selectionStart, area.selectionEnd, 'end'); st.custom = area.value; area.focus(); paintOut(); };
        fill(form, section('2. 계산식', area, h('div.chips.click', T().headers.map(x => h('button', { type: 'button', onclick: () => put(`[${x.name}]`) }, x.name))), more('쓰는 방법과 함수', h('p.hint', '[열이름]은 그 행의 값, [열이름:전체]는 열 전체입니다. 예: [금액]/SUM([금액:전체])'), h('p.hint', FUNCTIONS.join(', '))),
          h('button.link', { onclick: () => { const i = h('input', { type: 'text', value: st.label || '' }); const q = dialog('내 계산식으로 저장', h('label.field', h('span', '이름'), i), [['취소', c => c()], ['저장', c => { const n = i.value.trim(); if (!n || !st.custom.trim()) return toast('이름과 계산식을 입력하세요', 'error'); store.set('formulas', [{ name: n, f: st.custom }, ...saved().filter(x => x.name !== n)]); st.label = n; c(); paintList(); toast(`'${n}'을(를) 저장했습니다`); }, 'primary']]); i.focus(); return q; } }, '다음에도 쓰게 저장')), pv, out);
      } else fill(form, section(`2. ${find().t}`, h('div.args', find().a.map(input))), pv, out);
    };
    const out = h('div');
    const paintOut = () => {
      const cols = T().headers.map(x => [x.c, `'${x.name}' 열에 덮어쓰기`]), others = same();
      fill(out, section('3. 결과를 넣을 곳', h('div.pair', select([['', '새 열 추가'], ...cols], st.to, v => { st.to = v; paintOut(); }, '결과 위치'), st.to === '' ? h('input', { type: 'text', value: st.name ?? autoName(), 'aria-label': '새 열 이름', oninput: e => st.name = e.target.value }) : null),
        more('세부 설정', h('div.checks', check('수식 대신 계산된 값만 넣기', st.asValue, v => { st.asValue = v; }, '나중에 원본 열을 지우거나 바꿔도 결과가 그대로 남습니다'), st.id !== 'custom' && find().blank ? check('빈칸인 행은 결과도 비워 두기', st.blank, v => { st.blank = v; paintPv(); }) : null)),
        others.length ? more(`다른 시트·파일에도 똑같이 적용 (${others.length}개 중 선택)`, h('p.hint', '계산에 쓰는 열 이름이 같은 시트에만 적용됩니다.'), h('div.checks.col', others.map(s => check(`${s.name} — ${s.book.name}`, st.also.has(s), v => v ? st.also.add(s) : st.also.delete(s))))) : null));
      paintPv();
    };
    const paintPv = () => {
      if (!st.id) { fill(pv); return; }
      try {
        if (!src().trim()) { fill(pv); return; }
        const ops = find(); if (ops?.a.some(a => a.type === 'cols' && !st.v[a.k].length)) throw new Error('열을 하나 이상 고르세요');
        const r = preview(T(), src(), T().rows.slice(0, 3)), f = resultFormat(T(), r.refs, nf()), used = T().headers.filter(x => r.refs.has(x.c)).slice(0, 5);
        fill(pv, section('미리 보기', h('div.tablewrap', h('table', h('thead', h('tr', h('th', '행'), used.map(x => h('th', x.name)), h('th', '계산 결과'))), h('tbody', r.list.map(x => h('tr', h('td.n', x.r + 1), used.map(y => h('td', display(T().cell(x.r, y.c)))), h('td', { title: '=' + x.f }, h('b', x.v === undefined ? '엑셀에서 계산' : display({ v: x.v, s: f && typeof x.v === 'number' ? { numFmt: f } : undefined }))))))) ), r.why ? h('p.hint', `${r.why}: 이 프로그램이 계산하지 못하는 함수입니다. 수식은 들어가며 엑셀에서 열면 계산됩니다.`) : null));
      } catch (e) { fill(pv, h('p.warn', e.message)); }
    };
    const paint = () => { paintList(); paintForm(); if (st.id) paintOut(); else fill(pv); };
    const P = this.picker('계산할 표', this.app.sheet, () => { st.to = ''; st.also.clear(); if (st.id && st.id !== 'custom') guess(find()); paint(); });
    const go = c => {
      if (!st.id) return toast('할 계산을 고르세요', 'error');
      const f = src(), done = [], skip = []; let rows = 0, errors = 0, forced = false, first = null;
      try {
        if (find()?.a.some(a => a.type === 'cols' && !st.v[a.k].length)) throw new Error('열을 하나 이상 고르세요');
        const to = st.to === '' ? null : +st.to, toName = to == null ? null : nameOf(T(), to);
        for (const t of [T(), ...[...st.also].map(s => readTable(s))]) {
          const main = t === T(); let k = to;
          if (!main && to != null) { k = t.headers.find(x => x.name === toName)?.c; if (k == null) { skip.push(t.sheet.name); continue; } }
          try { const r = applyBatch(t, f, { to: k, name: (st.name ?? autoName()) || '계산 결과', nf: nf(), asValue: st.asValue }); done.push({ s: t.sheet, r }); rows += r.rows; errors += r.errors; forced ||= r.forced; if (main) first = r; } catch (e) { if (main) throw e; skip.push(t.sheet.name); }
        }
      } catch (e) { return toast(e.message, 'error'); }
      const by = new Map(); for (const { s, r } of done) by.set(s.book, [...(by.get(s.book) || []), ...r.changes]);
      for (const [b, l] of by) b.edit('일괄 계산', l);
      for (const { s, r } of done) if (st.to === '') s.colW[r.target] = Math.max(s.colW[r.target] || 0, 110);
      c(); const s = P.st.sheet; this.app.show(s.book, s); this.app.grid.reveal(T().header, first.target); this.app.grid.draw(); this.app.changed();
      toast(`${done.length > 1 ? `${done.length}개 시트, ` : ''}${fmt(rows)}행을 계산했습니다${forced ? ' (같은 열에 덮어써서 값으로 넣음)' : ''}${errors ? `. 오류가 난 ${fmt(errors)}칸을 확인하세요` : ''}${skip.length ? `. 열 이름이 달라 건너뜀: ${skip.slice(0, 3).join(', ')}${skip.length > 3 ? ` 외 ${skip.length - 3}개` : ''}` : ''}`, errors || skip.length ? 'error' : '');
    };
    dialog('일괄 계산 — 모든 행에 같은 계산 적용하기', h('div', P.el, section('1. 어떤 계산을 할까요?', list), form), [['취소', c => c()], ['모든 행에 적용', go, 'primary']], { wide: true });
    paint();
  }

  /* ===== 동일값 정리 ===== */
  same() {
    const MODES = [['unify', '표기 통일', '㈜가온, 가온 → 한 가지로'], ['combine', '한 행으로 합치기', '금액은 더하고 나머지는 이어 쓰기'], ['gather', '같은 값끼리 모으기', '흩어진 행을 나란히'], ['merge', '같은 값 병합', '이어진 같은 칸을 하나로'], ['blank', '반복 값 비우기', '첫 칸만 남기기'], ['fill', '빈칸을 위 값으로 채우기', '병합도 풀고 채우기']];
    const st = { mode: 'unify', cols: new Set(), how: {}, order: 'first', fuzzy: false, loose: false, groups: null }, list = h('div'), form = h('div'), T = () => P.table, cols = () => T().headers.map(x => x.c).filter(c => st.cols.has(c)), sheet = () => P.st.sheet;
    let turn = 0;
    const guess = () => { // 지금 선택한 열, 없으면 값이 되풀이되는 첫 글자 열
      const t = T(), v = this.app.grid.sel, here = sheet() === this.app.sheet && v.c1 === v.c2 && v.ac > 0 && t.headers.find(x => x.c === v.ac), rep = t.headers.find(x => { const l = t.rows.slice(0, 500).map(r => t.cell(r, x.c)?.v).filter(y => typeof y === 'string'); return l.length > 1 && new Set(l).size < l.length; });
      st.cols = new Set([(here || rep || t.headers[0])?.c].filter(x => x != null)); st.how = Object.fromEntries(t.headers.map(x => [x.c, suggestHow(t, x.c, x.name)]));
    };
    const table = (heads, rows) => h('div.tablewrap', h('table', h('thead', h('tr', heads.map(x => h('th', x)))), h('tbody', rows)));
    const paintList = () => fill(list, h('div.tiles', MODES.map(([k, t, d]) => h('div.tile' + (st.mode === k ? '.on' : ''), h('button', { type: 'button', 'aria-pressed': String(st.mode === k), onclick: () => { st.mode = k; if (k === 'unify') st.cols = new Set(cols().slice(0, 1)); paint(); } }, h('b', t), h('small', d))))));
    const paint = async () => {
      const me = ++turn, t = T(), m = st.mode, one = m === 'unify'; paintList(); d?.setActions(acts());
      if (!t.rows.length) return fill(form, h('p.warn', '자료가 없습니다'));
      const pick = section(m === 'combine' ? '2. 무엇이 같으면 합칠까요?' : '2. 어느 열을 정리할까요?', one ? select(t.headers.map(x => [x.c, x.name]), cols()[0], v => { st.cols = new Set([+v]); paint(); }, '정리할 열') : h('div.checks', t.headers.map(x => check(x.name, st.cols.has(x.c), v => { v ? st.cols.add(x.c) : st.cols.delete(x.c); paint(); }))));
      if (!st.cols.size) return fill(form, pick, h('p.hint', '열을 하나 이상 고르세요.'));
      const show = n => t.headers.filter(x => st.cols.has(x.c)).concat(t.headers.filter(x => !st.cols.has(x.c))).slice(0, n), cell = (r, c) => display(t.cell(r, c));
      if (one) {
        const fz = h('div.checks', check('오타처럼 비슷한 값도 찾기', st.fuzzy, v => { st.fuzzy = v; paint(); }, '비슷할 뿐 다른 자료일 수 있어 기본으로 선택되지 않습니다'));
        fill(form, pick, fz, h('p.hint', '찾는 중…')); let g;
        try { g = await variants(t, cols()[0], { fuzzy: st.fuzzy }, () => { if (me !== turn) throw new Cancelled(); }); } catch (e) { if (e instanceof Cancelled) return; throw e; }
        if (me !== turn) return;
        st.groups = g.map(x => ({ ...x, on: x.list.map(y => y.score === 1) }));
        fill(form, pick, fz, section('3. 바꿀 값 확인', g.length ? [h('p.hint', `${fmt(g.length)}가지 값이 여러 표기로 적혀 있습니다. 가장 많이 쓴 표기로 맞추며, 바꿀 값은 직접 고칠 수 있습니다.`), table(['바꾸기', '지금 표기', '칸 수', '맞출 값'], st.groups.slice(0, 300).flatMap(x => x.list.map((y, i) => h('tr' + (i ? '' : '.top'), h('td', h('input', { type: 'checkbox', checked: x.on[i], 'aria-label': y.text + ' 바꾸기', onchange: e => { x.on[i] = e.target.checked; } })), h('td', h('code', y.text)), h('td.n', fmt(y.n)), h('td', i ? '' : h('input', { type: 'text', value: x.to, 'aria-label': y.text + ' 맞출 값', oninput: e => { x.to = e.target.value; } })))))), g.length > 300 ? h('p.hint', '많아서 300가지까지만 보여 줍니다. 나머지도 함께 바뀝니다.') : null] : h('p.ok', '표기가 다른 같은 값이 없습니다.')));
        return;
      }
      const err = e => fill(form, pick, h('p.warn', e.message));
      try {
        if (m === 'combine') {
          const rest = t.headers.filter(x => !st.cols.has(x.c)), r = combine(t, cols(), st.how, { loose: st.loose });
          fill(form, pick, more('세부 설정', h('div.checks', check('띄어쓰기·기호 차이는 같은 값으로 보기', st.loose, v => { st.loose = v; paint(); }))), rest.length ? section('3. 나머지 열은 어떻게 할까요?', h('div.args', rest.map(x => h('label.field', h('span', x.name), select(Object.entries(HOWS), st.how[x.c], v => { st.how[x.c] = v; paint(); }, x.name + ' 합치는 방법'))))) : null,
            section('미리 보기', h('p.msg', h('b', `${fmt(r.before)}행 → ${fmt(r.after)}행`), '. 원본은 그대로 두고 새 파일로 만듭니다.'), r.bad ? h('p.warn', `숫자가 아닌 값 ${fmt(r.bad)}개는 계산에서 빠집니다.`) : null, table(r.rows[0].map(x => x.v), r.rows.slice(1, 6).map(x => h('tr', x.map(y => h('td', display(y)))))))); return;
        }
        if (m === 'gather') {
          const o = gatherOrder(t, cols(), st.order), hs = show(6), n = o.filter((r, i) => r !== t.rows[i]).length;
          fill(form, pick, section('3. 순서', h('div.pair', select([['first', '처음 나온 순서대로'], ['asc', '가나다·숫자 순서대로']], st.order, v => { st.order = v; paint(); }, '묶음 순서'))), section('미리 보기', h('p.msg', n ? `${fmt(n)}행의 자리가 바뀝니다.` : '이미 모여 있습니다.'), table(['지금 행', ...hs.map(x => x.name)], o.slice(0, 8).map(r => h('tr', h('td.n', r + 1), hs.map(x => h('td', cell(r, x.c)))))))); return;
        }
        const l = m === 'fill' ? fillSame(t, cols()) : runs(t, cols()), hs = t.headers.filter(x => st.cols.has(x.c)), mark = new Map(), n = m === 'fill' ? l.length : l.reduce((a, x) => a + x.r2 - x.r1, 0);
        if (m === 'fill') for (const x of l) mark.set(x.r + ':' + x.c, display(x.cell)); else for (const x of l) for (let r = x.r1 + 1; r <= x.r2; r++) mark.set(r + ':' + x.c, m === 'merge' ? '〃 병합' : '(비움)');
        const from = m === 'fill' ? l[0]?.r - 1 : l[0]?.r1, k = Math.max(0, t.rows.findIndex(r => r >= from)), scattered = m !== 'fill' && gatherOrder(t, cols()).some((r, i) => r !== t.rows[i]);
        fill(form, pick, section('미리 보기', h('p.msg', !n ? (m === 'fill' ? '채울 빈칸이 없습니다.' : '위아래로 이어진 같은 값이 없습니다.') : m === 'merge' ? `${fmt(l.length)}묶음으로 병합합니다.` : `${fmt(n)}칸을 ${m === 'fill' ? '채웁니다' : '비웁니다'}.`),
          scattered ? h('p.hint', '떨어져 있는 같은 값은 따로 처리됩니다. 한데 모으려면 먼저 같은 값끼리 모으기를 하세요.') : null, m !== 'fill' ? h('p.hint', '병합하거나 비운 열은 정렬·필터·집계가 잘 되지 않습니다. 보고용 표에 쓰고, 되돌릴 때는 빈칸을 위 값으로 채우기를 쓰세요.') : null,
          n ? table(['행', ...hs.map(x => x.name)], t.rows.slice(k, k + 8).map(r => h('tr', h('td.n', r + 1), hs.map(x => { const y = mark.get(r + ':' + x.c); return h('td' + (y ? '.chg' : ''), y ?? cell(r, x.c)); })))) : null));
      } catch (e) { err(e); }
    };
    const go = c => {
      const t = T(), s = sheet(), b = s.book, l = cols(), m = st.mode; if (!l.length) return toast('열을 하나 이상 고르세요', 'error'); let msg;
      try {
        if (m === 'unify') {
          if (!st.groups?.length) return toast('바꿀 값이 없습니다', 'error');
          const picks = st.groups.flatMap(g => g.list.flatMap((x, i) => g.on[i] ? [{ rows: x.rows, to: g.to.trim(), like: g.list.find(y => plain(y.cell) === g.to.trim())?.cell }] : [])); if (picks.some(x => !x.to)) return toast('맞출 값이 빈 묶음이 있습니다', 'error');
          const r = unify(t, l[0], picks); if (!r.changes.length) return toast('바꿀 값이 없습니다', 'error'); b.edit('표기 통일', r.changes); msg = `${fmt(r.changes.length)}칸의 표기를 맞췄습니다${r.formulas ? ` (수식 ${fmt(r.formulas)}칸은 제외)` : ''}`;
        } else if (m === 'combine') { const r = combine(t, l, st.how, { loose: st.loose }); c(); this.result('동일값 합치기', [['합친 자료', headed(r.rows)]]); return toast(`${fmt(r.before)}행을 ${fmt(r.after)}행으로 합쳤습니다`); }
        else { const n = m === 'gather' ? gather(t, l, st.order) : m === 'merge' ? runs(t, l).length && mergeSame(t, l) : m === 'fill' ? applyFill(t, l) : (() => { const x = blankSame(t, l); b.edit('반복 값 비우기', x); return x.length; })(); if (!n) return toast('바뀌는 칸이 없습니다', 'error'); msg = { gather: `${fmt(n)}행의 자리를 옮겨 같은 값끼리 모았습니다`, merge: `${fmt(n)}묶음을 병합했습니다`, fill: `${fmt(n)}칸을 채웠습니다`, blank: `${fmt(n)}칸을 비웠습니다` }[m]; }
      } catch (e) { return toast(e.message, 'error'); }
      if (s.filter) this.app.applyFilter(s); c(); this.app.show(b, s); this.app.changed(); toast(msg + '. Ctrl+Z로 되돌릴 수 있습니다');
    };
    const acts = () => [['취소', c => c()], [st.mode === 'combine' ? '새 파일로 만들기' : '적용', go, 'primary']];
    let d = null; const P = this.picker('정리할 표', this.app.sheet, () => { guess(); paint(); }); guess();
    d = dialog('동일값 정리', h('div', P.el, section('1. 무엇을 할까요?', list), form), acts(), { wide: true, onclose: () => { turn++; } }); paint();
  }

  /* ===== 여러 기준 정렬 ===== */
  sortBy() {
    let keys = []; const box = h('div'), P = this.picker('정렬할 표', this.app.sheet, () => { keys = []; paint(); });
    const paint = () => { const l = P.table.headers.map(x => [x.c, x.name]); if (!keys.length && l.length) keys = [{ c: l[0][0], desc: false }];
      fill(box, section('정렬 기준 (위에 있을수록 먼저)', keys.map((k, i) => h('div.pair', select(l, k.c, v => { k.c = +v; }, `${i + 1}번째 기준`), select([['', '오름차순 (가→하, 작은 수부터)'], ['1', '내림차순 (하→가, 큰 수부터)']], k.desc ? '1' : '', v => { k.desc = !!v; }, `${i + 1}번째 순서`), keys.length > 1 ? h('button.x', { 'aria-label': '삭제', onclick: () => { keys.splice(i, 1); paint(); } }, '×') : null)), h('button.link', { onclick: () => { const c = l.find(x => !keys.some(k => k.c === x[0])); if (c) { keys.push({ c: c[0], desc: false }); paint(); } } }, '+ 기준 추가'))); };
    paint(); dialog('여러 기준으로 정렬', h('div', P.el, box), [['취소', c => c()], ['정렬', c => {
      const t = P.table, s = P.st.sheet; if (t.rows.length < 2) return toast('정렬할 자료가 없습니다', 'error');
      try { s.book.sort(s, t.rows, null, 0, Math.max(0, s.maxC - 1), keys); } catch (e) { return toast(e.message, 'error'); }
      if (s.filter) this.app.applyFilter(s); c(); this.app.show(s.book, s); this.app.changed(); toast(`${fmt(t.rows.length)}행을 정렬했습니다`);
    }, 'primary']]);
  }

  /* ===== 양식에 채우기 ===== */
  form() {
    const all = this.sheets().map(x => x.s), cur = this.app.sheet; if (all.length < 2) return toast('양식 시트와 자료 시트가 필요합니다. 두 파일을 모두 열어 주세요', 'error');
    // 자료는 행이 많은 쪽, 양식은 {{표시}}가 있거나 지금 보는 시트
    const size = s => readTable(s).rows.length, marked = all.find(s => tokens(s).length); let form = marked || (size(cur) <= size(this.second(cur)) ? cur : this.second(cur)), g = [], name = null, how = 'sheets', at = 0;
    const box = h('div'), T = () => D.table;
    const pickForm = h('label.field', h('span', '양식 시트'), h('select', { 'aria-label': '양식 시트', onchange: e => { form = all.find(s => s.id === +e.target.value); reset(); } }, all.map(s => h('option', { value: s.id, selected: s === form }, s.name + (this.app.books.length > 1 ? ` — ${s.book.name}` : '')))));
    const reset = () => { const t = T(); g = suggestTargets(form, t); at = 0; name = (t.headers.find(x => /성명|이름|업체명|기관명|상호|제목/.test(x.name)) || t.headers.find(x => g.some(y => y.c === x.c && (y.at || y.token))) || t.headers[0])?.c ?? null; paint(); };
    const paint = () => {
      const t = T(), n = t.rows.length; if (form === D.st.sheet) return fill(box, h('p.warn', '양식과 자료에 서로 다른 시트를 고르세요.')); if (!n) return fill(box, h('p.warn', '채울 자료가 없습니다.'));
      const unknown = [...new Set(tokens(form).flatMap(x => x.names).filter(x => !findHeader(t.headers, x)))], done = g.filter(x => x.at || x.token).length, pv = h('div');
      const show = () => { at = Math.min(Math.max(0, at), n - 1); const r = t.rows[at], rows = fillForm(form, t, r, g), list = [...tokens(form).map(x => ({ r: x.r, c: x.c })), ...g.filter(x => x.at).map(x => x.at)].sort((a, b) => a.r - b.r || a.c - b.c); fill(pv, h('div.inline', h('button', { disabled: !at, onclick: () => { at--; show(); } }, '이전'), h('b', `${fmt(at + 1)} / ${fmt(n)}: ${nameFor(t, r, name, at)}`), h('button', { disabled: at === n - 1, onclick: () => { at++; show(); } }, '다음')), list.length ? h('div.tablewrap', h('table', h('thead', h('tr', h('th', '양식 칸'), h('th', '들어갈 내용'))), h('tbody', list.slice(0, 60).map(p => h('tr', h('td', addr(p.r, p.c)), h('td', display(rows[p.r]?.[p.c]))))))) : null); };
      fill(box, section('어느 칸에 넣을까요?', h('p.hint', done ? `자료의 ${t.headers.length}개 열 중 ${done}개는 자리를 찾았습니다. 칸 주소를 고치거나 지울 수 있습니다.` : "자리를 찾지 못했습니다. 열마다 칸 주소(예: B3)를 적거나, 양식에 {{성명}}처럼 열 이름을 적어 두세요."),
        unknown.length ? h('p.warn', `자료에 없는 이름이라 그대로 남습니다: ${unknown.slice(0, 5).map(x => `{{${x}}}`).join(', ')}`) : null,
        h('div.args', g.map(x => { const nm = nameOf(t, x.c); return h('label.field', h('span', nm), x.token && !x.at ? h('input', { type: 'text', disabled: true, value: `양식의 {{${nm}}} 자리`, 'aria-label': nm + ' 넣을 칸' }) : h('input', { type: 'text', value: x.at ? addr(x.at.r, x.at.c) : '', placeholder: '넣지 않음', 'aria-label': nm + ' 넣을 칸', onchange: e => { const v = e.target.value.trim(), q = v && parseRange(v); if (v && (!q || q.r2 > 9999 || q.c2 > 999)) { toast('칸 주소를 확인하세요 (예: B3)', 'error'); e.target.value = x.at ? addr(x.at.r, x.at.c) : ''; return; } const m = q && form.mergeAt(q.r1, q.c1); x.at = q ? { r: m ? m.r1 : q.r1, c: m ? m.c1 : q.c1 } : null; paint(); } })); }))),
        section('결과', h('div.pair', select([['sheets', '한 파일 안에 시트로'], ['files', '각각 엑셀 파일로 (ZIP 저장)']], how, v => { how = v; }, '결과 형태'), h('span', '이름은'), select([['', '번호'], ...t.headers.map(x => [x.c, x.name])], name ?? '', v => { name = v === '' ? null : +v; show(); }, '이름으로 쓸 열'))), section('미리 보기', pv)); show();
    };
    const D = this.picker('채울 자료 (한 행에 한 장)', form === cur ? this.second(cur) : all.find(s => s !== form && s === cur) || this.second(form), () => reset());
    const acts = [['취소', c => c()], ['만들기', async c => {
      const t = T(), n = t.rows.length; if (form === D.st.sheet || !n) return toast('양식과 자료를 확인하세요', 'error'); if (!g.some(x => x.at || x.token)) return toast('넣을 칸을 하나 이상 정하세요', 'error');
      if (n > (how === 'files' ? 1000 : 300)) return toast(`${fmt(n)}장은 너무 많습니다. ${how === 'files' ? '1,000' : '300'}장 이하로 나눠 주세요${how === 'files' ? '' : '. 각각 파일로 만들면 1,000장까지 됩니다'}`, 'error');
      const marks = tokens(form), names = t.rows.map((r, i) => nameFor(t, r, name, i));
      const out = await this.run(d, acts, async tick => {
        const files = [], fn = fileNames(names), one = new Book(form.name + '_채움.xlsx');
        for (let i = 0; i < n; i++) { if (i % 10 === 0 && !(await tick(i / n))) throw new Cancelled(); const rows = fillForm(form, t, t.rows[i], g, marks); if (how === 'sheets') addForm(one, form, names[i], rows); else { const b = this.app.protect(new Book('x'), false); addForm(b, form, form.name, rows); b.recalc(null); files.push([fn[i] + '.xlsx', await saveXlsx(b)]); } }
        if (how === 'sheets') { one.recalc(null); return one; } return zipFiles(files);
      });
      if (!out) return; c(); if (how === 'sheets') { out.dirty = true; this.app.protect(out); this.app.addBook(out); toast(`${fmt(n)}장을 만들었습니다`); } else if (await this.app.saveBlob(form.name + '_채움.zip', out, 'application/zip') && this.app.books.some(b => b.password)) toast('ZIP 안의 엑셀 파일에는 원본과 같은 암호를 걸었습니다');
    }, 'primary']];
    const d = dialog('양식에 채우기', h('div', h('div.two', pickForm, D.el), box), acts, { wide: true }); reset();
  }

  /* ===== 조건으로 골라내기 ===== */
  extract() {
    let conds = [], any = false, loose = false, how = 'new', rows = null; const box = h('div'), pv = h('div'), T = () => P.table;
    const isDate = c => T().rows.slice(0, 50).some(r => /[ymd]/i.test(T().cell(r, c)?.s?.numFmt || '')), fresh = c => ({ c, op: T().rows.slice(0, 50).some(r => typeof T().cell(r, c)?.v === 'number') ? 'ge' : 'has', a: '', b: '' });
    const reset = () => { const t = T(), v = this.app.grid.sel, h0 = P.st.sheet === this.app.sheet && t.headers.find(x => x.c === v.ac) || t.headers[0]; conds = h0 ? [fresh(h0.c)] : []; paint(); };
    const show = () => {
      const t = T(); rows = null; if (!conds.length) return fill(pv);
      if (conds.some(x => OPS[x.op][1] && !String(x.a).trim() || OPS[x.op][1] === 2 && !String(x.b).trim())) return fill(pv, h('p.hint', '찾을 값을 넣으면 결과가 여기에 보입니다.'));
      try { rows = filterRows(t, conds, { any, loose }); } catch (e) { return fill(pv, h('p.warn', e.message)); }
      const hs = [...new Set([...conds.map(x => x.c), ...t.headers.map(x => x.c)])].slice(0, 6); fill(pv, h('p.msg', h('b', `${fmt(rows.length)}행`), ` / 전체 ${fmt(t.rows.length)}행`), rows.length ? h('div.tablewrap', h('table', h('thead', h('tr', h('th', '행'), hs.map(c => h('th', nameOf(t, c))))), h('tbody', rows.slice(0, 8).map(r => h('tr', h('td.n', r + 1), hs.map(c => h('td', display(t.cell(r, c))))))))) : null);
    };
    const paint = () => {
      const t = T(), l = t.headers.map(x => [x.c, x.name]); if (!conds.length) return fill(box, h('p.warn', '자료가 없습니다'));
      const val = (x, k, lab) => h('input', { type: 'text', value: x[k], placeholder: isDate(x.c) ? '예: 2024-03-05' : '값', 'aria-label': lab, oninput: e => { x[k] = e.target.value; show(); } });
      fill(box, section('조건', conds.map((x, i) => h('div.cond', h('div.pair', select(l, x.c, v => { conds[i] = fresh(+v); paint(); }, `${i + 1}번째 조건 열`), select(Object.entries(OPS).map(([k, v]) => [k, v[0]]), x.op, v => { x.op = v; paint(); }, `${i + 1}번째 조건`), OPS[x.op][1] === 1 || OPS[x.op][1] === 2 ? val(x, 'a', `${i + 1}번째 값`) : null, OPS[x.op][1] === 2 ? ['~', val(x, 'b', `${i + 1}번째 끝 값`)] : null, conds.length > 1 ? h('button.x', { 'aria-label': '삭제', onclick: () => { conds.splice(i, 1); paint(); } }, '×') : null),
        OPS[x.op][1] === 'list' ? h('textarea', { rows: 4, value: x.a, placeholder: '엑셀에서 복사해 붙여넣거나 한 줄에 하나씩 적으세요', 'aria-label': `${i + 1}번째 명단`, oninput: e => { x.a = e.target.value; show(); } }) : null)), h('button.link', { onclick: () => { conds.push(fresh(l.find(x => !conds.some(k => k.c === x[0]))?.[0] ?? l[0][0])); paint(); } }, '+ 조건 추가'),
        conds.length > 1 ? h('div.pair', select([['', '모든 조건에 맞는 행'], ['1', '하나라도 맞는 행']], any ? '1' : '', v => { any = !!v; show(); }, '조건 묶기')) : null, h('div.checks', check('띄어쓰기·㈜ 같은 표기 차이 무시', loose, v => { loose = v; show(); }))),
        section('맞는 행을', h('div.pair', select([['new', '새 파일로 뽑기 (원본은 그대로)'], ['mark', '원본에 노란색으로 표시'], ['remove', '원본에서 삭제']], how, v => { how = v; }, '처리 방법'))), section('미리 보기', pv)); show();
    };
    const P = this.picker('골라낼 표', this.app.sheet, () => reset()); reset();
    dialog('조건으로 골라내기', h('div', P.el, box), [['취소', c => c()], ['실행', c => {
      const t = T(), s = P.st.sheet; if (!rows) return toast('조건을 확인하세요', 'error'); if (!rows.length) return toast('조건에 맞는 행이 없습니다', 'error'); const n = rows.length;
      if (how === 'new') { c(); this.result('골라낸 자료', [['골라낸 자료', headed(pickRows(t, rows)), t.headers.map(x => s.colW[x.c] || 110)]]); return toast(`${fmt(n)}행을 뽑았습니다`); }
      if (how === 'mark') s.book.edit('조건 표시', rows.flatMap(r => t.headers.map(x => { const k = s.get(r, x.c) || { v: null }; return { s, r, c: x.c, cell: { ...k, s: { ...k.s, fill: YELLOW } } }; }))); else try { s.book.remove(s, 'r', rows); } catch (e) { return toast(e.message, 'error'); }
      if (s.filter) this.app.applyFilter(s); c(); this.app.show(s.book, s); this.app.changed(); toast(`${fmt(n)}행을 ${how === 'mark' ? '표시' : '삭제'}했습니다. Ctrl+Z로 되돌릴 수 있습니다`);
    }, 'primary']], { wide: true });
  }

  /* ===== 표 모양 바꾸기 ===== */
  reshape() {
    const MODES = [['unpivot', '가로를 세로로', '1월, 2월 열을 아래로 쌓기'], ['pivot', '세로를 가로로', '월별 행을 옆으로 펼치기'], ['transpose', '행과 열 바꾸기', '표를 옆으로 눕히기'], ['rows', '한 칸을 여러 행으로', '가, 나, 다 → 세 행'], ['cols', '한 칸을 여러 열로', '전북-전주 → 두 열']];
    const st = { mode: 'unpivot', keep: new Set(), by: new Set(), how: 'sum', name: '항목', value: '값', blanks: false }, list = h('div'), box = h('div'), pv = h('div'), T = () => P.table; let out = null;
    const isNum = (t, c) => { const l = t.rows.slice(0, 100).map(r => t.cell(r, c)).filter(x => x?.v != null); return l.length > 0 && l.every(x => typeof x.v === 'number' && !/[ymd]/i.test(x.s?.numFmt || '')); };
    const reset = () => {
      const t = T(), num = t.headers.filter(x => isNum(t, x.c) && !/번호|코드|연번|순번|연도/.test(x.name)), txt = t.headers.filter(x => !num.includes(x));
      const span = t.headers.filter(x => /^\D{0,4}\d+\D{0,3}$/.test(x.name)); st.keep = new Set((span.length > 1 ? t.headers.filter(x => !span.includes(x)) : txt.length ? txt : t.headers.slice(0, 1)).map(x => x.c)); if (span.length > 1 && span.every(x => /월$/.test(x.name))) st.name = '월'; else st.name = '항목';
      st.val = (num[num.length - 1] || t.headers[t.headers.length - 1])?.c; const rest = t.headers.filter(x => x.c !== st.val); st.across = (rest.find(x => /월|분기|연도|년|구분|항목/.test(x.name)) || rest[rest.length - 1])?.c; st.by = new Set(rest.filter(x => x.c !== st.across).slice(0, 1).map(x => x.c)); st.how = num.length ? 'sum' : 'first';
      const best = t.headers.map(x => [x.c, ...guessSep(t, x.c)]).sort((a, b) => b[2] - a[2])[0]; st.col = best?.[0]; st.sep = best?.[2] ? best[1] : ','; paint();
    };
    const build = () => { const t = T(); return st.mode === 'unpivot' ? unpivot(t, [...st.keep], { name: st.name.trim() || '항목', value: st.value.trim() || '값', blanks: st.blanks }) : st.mode === 'pivot' ? pivot(t, t.headers.map(x => x.c).filter(c => st.by.has(c)), st.across, st.val, st.how) : st.mode === 'transpose' ? transpose(t) : splitCells(t, st.col, st.sep, st.mode); };
    const show = () => {
      out = null; try { if (st.mode === 'pivot') { if (!st.by.size) throw new Error('행으로 둘 열을 하나 이상 고르세요'); if (st.by.has(st.across) || st.by.has(st.val) || st.across === st.val) throw new Error('행, 옆으로 펼칠 열, 값에는 서로 다른 열을 고르세요'); } out = build(); } catch (e) { return fill(pv, h('p.warn', e.message)); }
      const w = out.rows[0].length; fill(pv, h('p.msg', `${fmt(T().rows.length)}행 × ${fmt(T().headers.length)}열 → `, h('b', `${fmt(out.rows.length - 1)}행 × ${fmt(w)}열`)), out.bad ? h('p.warn', `숫자가 아닌 값 ${fmt(out.bad)}개는 계산에서 빠집니다.`) : null, h('div.tablewrap', h('table', h('thead', h('tr', out.rows[0].slice(0, 8).map(x => h('th', display(x))), w > 8 ? h('th', '…') : null)), h('tbody', out.rows.slice(1, 9).map(r => h('tr', Array.from({ length: Math.min(8, w) }, (_, i) => h('td', display(r[i]))), w > 8 ? h('td', '…') : null))))));
    };
    const paint = () => {
      const t = T(), l = t.headers.map(x => [x.c, x.name]), m = st.mode, pick = set => h('div.checks', t.headers.map(x => check(x.name, set.has(x.c), v => { v ? set.add(x.c) : set.delete(x.c); show(); }))), word = (k, lab) => h('label.field', h('span', lab), h('input', { type: 'text', value: st[k], 'aria-label': lab, oninput: e => { st[k] = e.target.value; show(); } }));
      fill(list, h('div.tiles', MODES.map(([k, a, b]) => h('div.tile' + (m === k ? '.on' : ''), h('button', { type: 'button', 'aria-pressed': String(m === k), onclick: () => { st.mode = k; paint(); } }, h('b', a), h('small', b))))));
      if (!t.rows.length) { out = null; fill(pv); return fill(box, h('p.warn', '자료가 없습니다')); }
      fill(box, m === 'unpivot' ? [section('그대로 둘 열', h('p.hint', '고르지 않은 열이 아래로 쌓입니다.'), pick(st.keep)), section('새 열 이름', h('div.args', word('name', '열 이름이 들어갈 열'), word('value', '값이 들어갈 열')), h('div.checks', check('빈칸도 행으로 만들기', st.blanks, v => { st.blanks = v; show(); })))]
        : m === 'pivot' ? [section('행으로 둘 열', pick(st.by)), section('펼치기', h('div.args', h('label.field', h('span', '옆으로 펼칠 열'), select(l, st.across, v => { st.across = +v; show(); }, '옆으로 펼칠 열')), h('label.field', h('span', '칸에 넣을 값'), select(l, st.val, v => { st.val = +v; show(); }, '칸에 넣을 값')), h('label.field', h('span', '같은 칸에 여러 값이 있으면'), select([['sum', '합계'], ['first', '첫 번째 값'], ['join', '이어 쓰기'], ['count', '건수']], st.how, v => { st.how = v; show(); }, '겹치는 값 처리'))))]
        : m === 'transpose' ? null : section('나눌 열', h('div.pair', select(l, st.col, v => { st.col = +v; st.sep = guessSep(t, st.col)[1] ? guessSep(t, st.col)[0] : ','; paint(); }, '나눌 열'), h('span', '구분 기호'), select([[',', '쉼표 ,'], ['\n', '줄바꿈'], [';', '쌍반점 ;'], ['/', '빗금 /'], ['·', '가운뎃점 ·'], ['|', '세로줄 |'], ['-', '하이픈 -'], [' ', '띄어쓰기']], st.sep, v => { st.sep = v; show(); }, '구분 기호')))); show();
    };
    const P = this.picker('바꿀 표', this.app.sheet, () => reset()); reset();
    dialog('표 모양 바꾸기', h('div', P.el, section('어떻게 바꿀까요?', list), box, section('미리 보기', pv)), [['취소', c => c()], ['새 파일로 만들기', c => { if (!out || out.rows.length < 2) return toast('만들 결과가 없습니다. 설정을 확인하세요', 'error'); const r = out; c(); this.result('모양 바꾼 표', [['바꾼 표', headed(r.rows)]]); toast(`${fmt(r.rows.length - 1)}행으로 바꿨습니다`); }, 'primary']], { wide: true });
  }

  /* ===== 자료 점검 ===== */
  inspect() {
    const box = h('div'); let found = [];
    const paint = () => {
      found = inspect(P.table);
      const go = x => { d.close(); this.app.show(P.st.sheet.book, P.st.sheet); this.app.grid.select(x.rows[0], x.c); };
      fill(box, found.length ? [h('p.msg', '확인이 필요한 항목입니다. 누르면 첫 번째 칸으로 이동합니다. 자료를 고치지는 않습니다.'), h('div.tablewrap', h('table.click', h('thead', h('tr', ['점검 내용', '열', '칸 수', '예', '위치'].map(x => h('th', x)))), h('tbody', found.map(x => h('tr', { tabIndex: 0, onclick: () => go(x), onkeydown: e => e.key === 'Enter' && go(x) }, h('td', h('span.tag.' + (['error', 'biz', 'mixed', 'date', 'email'].includes(x.kind) ? 'none' : 'review'), KINDS[x.kind])), h('td', x.name), h('td.n', fmt(x.rows.length)), h('td', plain(P.table.cell(x.rows[0], x.c)) || '(빈칸)'), h('td', x.rows.slice(0, 6).map(r => addr(r, x.c)).join(', ') + (x.rows.length > 6 ? ' …' : '')))))))] : h('p.ok', '이상한 곳을 찾지 못했습니다.'));
    };
    const P = this.picker('점검할 표', this.app.sheet, () => paint());
    const d = dialog('자료 점검', h('div', P.el, box), [['닫기', c => c()], ['노란색으로 표시', c => {
      if (!found.length) return toast('표시할 칸이 없습니다', 'error');
      const s = P.st.sheet, m = new Map(); for (const x of found) for (const r of x.rows) m.set(r + ':' + x.c, [r, x.c]);
      s.book.edit('점검 표시', [...m.values()].map(([r, k]) => { const y = s.get(r, k) || { v: null }; return { s, r, c: k, cell: { ...y, s: { ...y.s, fill: YELLOW } } }; })); c(); this.app.show(s.book, s); toast(`${fmt(m.size)}칸을 표시했습니다`);
    }, 'primary']], { wide: true });
    paint();
  }

  /* ===== 개인정보 가리기 ===== */
  privacy() {
    const book = this.app.book, how = {}, st = { all: true, out: 'copy', map: false }, box = h('div'); let R = null;
    const masked = v => v && v.length > 40 ? v.slice(0, 40) + '…' : v;
    const paint = () => {
      R = scan(st.all ? book.sheets : [this.app.sheet]); const kinds = [...new Set(R.groups.map(g => g.kind))]; for (const k of kinds) how[k] ||= 'mask';
      const where = l => l.slice(0, 4).map(g => `${book.sheets.length > 1 ? g.s.name + ' ' : ''}${g.name && !findIn({ v: g.name }).length ? g.name : colName(g.c) + '열'}${g.mixed ? '(글 속)' : ''} ${fmt(g.n)}`).join(', ') + (l.length > 4 ? ` 외 ${l.length - 4}곳` : '');
      fill(box, kinds.length ? [h('div.tablewrap', h('table', h('thead', h('tr', ['종류', '개수', '있는 곳', '예', '처리'].map(x => h('th', x)))), h('tbody', kinds.map(k => { const l = R.groups.filter(g => g.kind === k); return h('tr', h('td', h('b', PII[k].t)), h('td.n', fmt(l.reduce((a, g) => a + g.n, 0))), h('td', where(l)), h('td', l[0].sample.length > 40 ? masked(l[0].sample) : `${l[0].sample} → ${how[k] === 'mask' ? PII[k].mask(l[0].sample) : how[k] === 'alias' ? PII[k].name + '001' : how[k] === 'erase' ? '(지움)' : '그대로'}`), h('td', select(Object.entries(HOW).map(([v, t]) => [v, v === 'alias' ? `가명으로 바꾸기 (${PII[k].name}001)` : v === 'mask' ? '일부 가리기' : t]), how[k], v => { how[k] = v; paint(); }, PII[k].t + ' 처리'))); })))),
        section('결과', h('div.pair', select([['copy', '가린 사본을 새로 만들기 (원본은 그대로)'], ['edit', '이 파일을 직접 고치기']], st.out, v => { st.out = v; paint(); }, '결과 형태')),
          st.out === 'copy' ? h('p.hint', '사본에는 수식 대신 값만 담고, 메모·그림·선택 목록·머리말처럼 개인정보가 숨어 있을 수 있는 부분은 옮기지 않습니다. 보내기 쉽도록 사본에는 암호를 걸지 않습니다.') : h('p.warn', `저장하면 원래 값을 되살릴 수 없습니다.${R.notes ? ` 메모 ${fmt(R.notes)}개는 검사하지 않으니 직접 확인하세요.` : ''}${R.groups.some(g => g.formulas) ? ' 수식으로 만든 칸은 가린 값으로 바뀝니다.' : ''}${window.native ? ' 저장하기 전 원본은 백업 폴더에 남습니다.' : ''}`),
          Object.keys(how).some(k => kinds.includes(k) && how[k] === 'alias') ? check('누가 어떤 가명인지 적은 대응표도 만들기 (따로 보관하세요)', st.map, v => { st.map = v; }) : null),
        h('p.hint', '번호는 모양으로, 이름과 계좌는 열 이름으로 찾습니다. 열 이름이 없거나 띄어 쓴 이름, 그림 속 글자는 놓칠 수 있으니 결과를 확인하세요.')] : h('p.ok', '개인정보로 보이는 값을 찾지 못했습니다. 열 이름이 없는 이름이나 그림 속 글자는 찾지 못할 수 있습니다.'));
    };
    const scope = book.sheets.length > 1 ? h('div.pair', select([['1', `파일 전체 (시트 ${book.sheets.length}개, 숨긴 시트 포함)`], ['', `지금 시트만 (${this.app.sheet.name})`]], '1', v => { st.all = !!v; paint(); }, '찾을 범위')) : null;
    dialog('개인정보 가리기', h('div', h('p.msg', h('b', book.name), '에서 찾은 개인정보입니다.'), scope, box), [['취소', c => c()], ['실행', c => {
      if (!R.cells.length) return toast('가릴 개인정보가 없습니다', 'error'); const l = [...new Set(R.groups.map(g => g.kind))]; if (l.every(k => how[k] === 'keep')) return toast('가릴 종류를 하나 이상 고르세요', 'error');
      const { changes, table, text } = hide(R.cells, how, R.names); c();
      if (st.out === 'edit') { try { book.edit('개인정보 가리기', changes); } catch (e) { return toast(e.message, 'error'); } this.app.show(book, this.app.sheet); this.app.changed(); }
      else {
        const b = new Book(text(book.name.replace(/\.[^.]+$/, '')) + '_가림.xlsx'), at = new Map(); for (const x of changes) { let m = at.get(x.s); if (!m) at.set(x.s, m = new Map()); m.set(x.r * 20000 + x.c, x); }
        for (const s of st.all ? book.sheets : [this.app.sheet]) { const m = at.get(s), n = b.addSheet(text(s.name), s.rows.map((row, r) => row && row.map((x, k) => { const y = m?.get(r * 20000 + k); return y ? y.cell : x && (x.f != null || x.x ? { v: x.v, ...(x.s && { s: x.s }) } : x); }))); copyLook(n, s); n.like = null; n.meta = { cf: null, dv: null, tables: null }; n.hidden = s.hidden; }
        b.dirty = true; this.app.addBook(b);
      }
      if (st.map && table.length) { const act = this.app.book, sh = this.app.sheet; this.result('가명 대응표', [['대응표', headed([[{ v: '종류' }, { v: '원래 값' }, { v: '가명' }], ...table.map(r => r.map(v => ({ v })))]), [140, 220, 120]]]); this.app.show(act, sh); }
      toast(`${fmt(changes.length)}칸을 가렸습니다${st.out === 'edit' ? '. Ctrl+Z로 되돌릴 수 있습니다' : ''}`);
    }, 'primary']], { wide: true }); paint();
  }

  /* ===== 말로 시키기 ===== */
  say(text = '') {
    const sheet = this.app.sheet, picks = {}, OPEN = { lookup: '값 가져오기', compare: '교차 검증', merge: '시트 합치기', form: '양식 채우기', reshape: '표 모양 바꾸기', inspect: '자료 점검', summary: '자료 요약', split: '시트 나누기', privacy: '개인정보 가리기' }, TOOL = { filter: 'extract', agg: 'aggregate', dedupe: 'dedupe', calc: 'batch', clean: 'clean', unify: 'same', fill: 'same', merge: 'same', gather: 'same', split: 'split', hide: 'privacy', sort: 'sortBy' };
    let plan = null, out = null, timer = 0, turn = 0; const box = h('div'), t = readTable(sheet);
    const ask = h('input.ask', { type: 'text', value: text, 'aria-label': '시킬 일', autocomplete: 'off', spellcheck: false, placeholder: '예: 전주 업체만 뽑아서 품목별 금액 합계 내줘', oninput: () => { clearTimeout(timer); out = null; acts(); timer = setTimeout(work, t.rows.length > 20000 ? 900 : 350); }, onkeydown: e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); clearTimeout(timer); work(); } } });
    const samples = () => h('div.chips.click', examples(sheet).map(x => h('button', { type: 'button', onclick: () => { ask.value = x; work(); } }, x)));
    const table = rows => h('div.tablewrap', h('table', h('thead', h('tr', rows[0].slice(0, 9).map(x => h('th', display(x))))), h('tbody', rows.slice(1, 9).map(r => h('tr', Array.from({ length: Math.min(9, rows[0].length) }, (_, i) => h('td' + (typeof r[i]?.v === 'number' ? '.n' : ''), display(r[i]))))))));
    const acts = () => { const tool = plan && !plan.open && TOOL[plan.steps[0]?.k]; d?.setActions([['취소', c => c()], tool && ['도구에서 직접 정하기', c => { c(); this[tool](); }], plan?.open ? [`${OPEN[plan.open]} 열기`, c => { c(); this[plan.open](); }, 'primary'] : [plan?.unknown.length && out ? '이해한 것만 실행' : '실행', go, 'primary', !out || !!out.answers]]); };
    const work = async () => {
      const my = ++turn; out = null; plan = understand(ask.value, sheet, { picks, table: t });
      if (!ask.value.trim()) { plan = null; fill(box, h('p.msg', '하고 싶은 일을 평소 말하듯 적으세요. 예를 눌러 볼 수도 있습니다.'), samples()); return acts(); }
      if (plan.open) { fill(box, h('p.msg', `이 일은 '${OPEN[plan.open]}'에서 합니다. ${['lookup', 'compare', 'merge', 'form'].includes(plan.open) ? '필요한 파일을 모두 연 다음 아래 단추를 누르세요.' : plan.open === 'summary' ? '조건 없이 표 전체를 요약합니다. 일부만 보려면 먼저 뽑은 뒤 요약하세요.' : '아래 단추를 누르면 바로 열립니다.'}`)); return acts(); }
      const head = [plan.steps.length ? h('ol.plan', explain(plan).map(x => h('li', x))) : null, plan.unknown.length ? h('p.warn', `이해하지 못한 말: ${plan.unknown.slice(0, 6).join(', ')}${plan.steps.length ? '. 이 부분은 빼고 해석했습니다.' : ''}`) : null, plan.notes.map(x => h('p.hint', x)),
        plan.choices.map(c => h('div.pair', h('span', c.guess ? `${c.word} 열은` : `'${c.word}'은(는)`), select(c.options.map(o => [o.c, o.name]), c.c, v => { picks[c.word] = +v; work(); }, c.word + ' 뜻')))];
      if (plan.risky) { fill(box, head, h('p.msg', '삭제하는 작업이라 모르는 말이 섞인 채로는 실행하지 않습니다. 다르게 적어 보세요.')); return acts(); }
      if (!plan.steps.length) { fill(box, h('p.msg', '아직 할 수 없는 말입니다. 이런 식으로 적어 보세요.'), head.slice(1), samples()); return acts(); }
      fill(box, head, h('p.hint', '미리 해 보는 중…')); acts(); await new Promise(r => setTimeout(r)); let r, err, s2 = scratch(sheet);
      try { r = await execute(plan, s2, { header: t.header }); } catch (e) { err = e; }
      if (my !== turn) return; if (err) { fill(box, head, h('p.warn', err.message)); return acts(); }
      out = r; const none = r.tables && r.tables[0][1].length < 2;
      const view = r.answers ? h('div.answer', r.answers.map(([k, v]) => h('div', h('span', k), h('b', v)))) : r.tables ? [h('p.msg', plan.steps.some(x => x.k === 'split') ? `시트 ${fmt(r.tables.length)}개를 새 파일로 만듭니다. 첫 시트입니다.` : none ? '조건에 맞는 자료가 없습니다.' : h('span', '새 파일로 만들 결과 ', h('b', `${fmt(r.tables[0][1].length - 1)}행`), ' (원본은 그대로 둡니다)')), none ? null : table(r.tables[0][1])] : [h('p.msg', '지금 시트를 고칩니다. ', h('b', r.log.join(', ')), '. 고친 뒤 모습입니다.'), table((x => [x.headers.map(y => ({ v: y.name })), ...x.rows.slice(0, 8).map(q => x.headers.map(y => x.cell(q, y.c)))])(readTable(s2, { header: t.header })))];
      fill(box, head, section('미리 보기', view)); if (none) out = null; acts();
    };
    const note = () => { if (plan.unknown.length) return; this.done = [...(this.done || []), keepLine(plan)].slice(-20); };
    const go = async c => {
      if (!out || !this.app.books.includes(sheet.book)) return;
      if (out.tables) { const w = sheet.colW; note(); c(); this.result(plan.steps.some(x => x.k === 'agg') ? '집계 결과' : plan.steps.some(x => x.k === 'split') ? '나눈 자료' : '뽑은 자료', out.tables.map(([n, rows]) => [n, headed(rows), rows[0].map(x => w[t.headers.find(y => y.name === x?.v)?.c] || 110)])); return toast('새 파일로 만들었습니다'); }
      try { const r = await execute(plan, sheet, { header: t.header }); note(); if (sheet.filter) this.app.applyFilter(sheet); c(); this.app.show(sheet.book, sheet); this.app.changed(); toast(`${r.log.join(', ')}. Ctrl+Z로 한 번에 되돌릴 수 있습니다`); } catch (e) { toast(e.message, 'error'); }
    };
    let d = null; d = dialog('말로 시키기', h('div', ask, h('p.hint', `대상: ${sheet.book.name} / ${sheet.name} (자료 ${fmt(t.rows.length)}행)`), box), [], { wide: true }); ask.focus(); work();
  }

  /* ===== 작업 순서 ===== */
  routine() {
    const saved = () => store.get('routines', []), box = h('div'); let d = null;
    const list = () => {
      const l = saved(); fill(box, h('p.msg', '자주 하는 일을 순서대로 저장해 두고 새 파일에 한 번에 적용합니다.'), l.length ? h('div.routines', l.map((x, i) => h('div.routine', h('div', h('b', x.name), h('small', x.lines.map(y => y.text).join(' → '))), h('button.primary', { onclick: () => run(x) }, '적용'), h('button', { onclick: () => edit(x, i) }, '고치기'), h('button.x', { 'aria-label': x.name + ' 삭제', onclick: async () => { if (await confirmBox('작업 순서 삭제', `'${x.name}'을(를) 삭제할까요?`, '삭제')) { store.set('routines', saved().filter((_, k) => k !== i)); list(); } } }, '×')))) : h('p.hint', '아직 저장한 순서가 없습니다.'),
        this.done?.length ? h('p', h('button.link', { onclick: () => edit({ name: '', lines: this.done }) }, `방금 말로 시킨 일 ${this.done.length}개로 만들기`)) : null);
      d?.setActions([['닫기', c => c()], ['새로 만들기', () => edit({ name: '', lines: [] }), l.length ? '' : 'primary']]);
    };
    const edit = (x, at = -1) => {
      const sheet = this.app.sheet, name = h('input', { type: 'text', value: x.name, 'aria-label': '이름', placeholder: '예: 월말 정리' }), text = h('textarea', { rows: 6, value: x.lines.map(y => y.text).join('\n'), 'aria-label': '할 일', spellcheck: false, placeholder: '중복 제거해줘\n보류 제외하고 뽑아줘\n지역별 신청금액 합계 큰 순으로' }), view = h('div'), old = new Map(x.lines.map(y => [y.text, y])); let good = null, timer = 0, turn = 0;
      const read = () => text.value.split('\n').map(v => v.trim()).filter(Boolean).map(v => old.get(v) || { text: v });
      const work = async () => {
        const my = ++turn, lines = read(); good = null; if (!lines.length) return fill(view, h('p.hint', '한 줄에 하나씩, 말로 시키기와 같은 방식으로 적으세요.')), acts();
        let done = [], err = null; try { done = (await runRoutine(lines, sheet)).lines; } catch (e) { err = e; done = e.done || []; } if (my !== turn) return;
        fill(view, h('p.hint', `지금 시트 '${sheet.name}'에 해 본 결과입니다. 아직 아무것도 바꾸지 않았습니다.`), h('ol.plan', done.map((r, i) => h('li', r.explain.join(' → '), h('small', ` (${fmt(r.rows)}행)`), r.plan.choices.map(c => h('div.pair', h('span', c.guess ? `${c.word} 열은` : `'${c.word}'은(는)`), select(c.options.map(o => [o.c, o.name]), c.c, v => { const k = lines[i].text; old.set(k, { ...keepLine(r.plan), picks: { ...keepLine(r.plan).picks, [c.word]: c.options.find(o => o.c === +v).name }, known: r.plan.used.filter(u => u.text !== c.word).map(u => ({ text: u.text, col: r.plan.names[u.c] })) }); work(); }, `${i + 1}번째 줄 ${c.word}`)))))),
          err ? h('p.warn', err.message) : null, lines.some(l => personal(l.text)) ? h('p.warn', '개인정보로 보이는 번호가 들어 있습니다. 적은 내용은 이 PC에 저장되니 번호 대신 열 이름이나 조건으로 바꿔 보세요.') : null);
        if (!err) good = done.map(r => keepLine(r.plan)); acts();
      };
      const save = () => { const n = name.value.trim(); if (!n) { toast('이름을 적으세요', 'error'); return null; } const l = saved(), k = l.findIndex((y, i) => y.name === n && i !== at); if (k >= 0) { toast('같은 이름이 있습니다. 다른 이름을 적으세요', 'error'); return null; } const v = { name: n, lines: good }; if (at >= 0) l[at] = v; else { l.push(v); at = l.length - 1; } store.set('routines', l); return v; };
      const acts = () => d.setActions([['목록으로', list], ['저장', () => { if (save()) { toast('저장했습니다'); list(); } }, '', !good], ['저장하고 적용', () => { const v = save(); if (v) run(v); }, 'primary', !good]]);
      text.addEventListener('input', () => { clearTimeout(timer); good = null; acts(); timer = setTimeout(work, readTable(sheet).rows.length > 20000 ? 1200 : 450); });
      fill(box, h('label.field', h('span', '이름'), name), h('label.field', h('span', '할 일 (한 줄에 하나)'), text), h('p.hint', '적은 문장은 이 PC에 저장됩니다. 사람 이름이나 번호는 적지 않는 것이 좋습니다.'), view); acts(); work();
    };
    const run = x => {
      const on = new Set([this.app.sheet]); let how = 'one'; const pv = h('div'), all = this.sheets().filter(y => y.s.used().rows > 1);
      const paint = () => fill(box, h('p.msg', h('b', x.name), '을(를) 적용할 시트를 고르세요. 원본은 고치지 않고 결과를 새 파일로 만듭니다.'), h('ol.plan', x.lines.map(l => h('li', l.text))), h('div.checks.col', all.map(({ b, s }) => check(`${b.name} / ${s.name}`, on.has(s), v => { v ? on.add(s) : on.delete(s); paint(); }))), h('button.link', { onclick: () => this.app.pick() }, '파일 더 열기'),
        on.size > 1 ? h('div.pair', '결과는', select([['one', '한 파일 안에 시트로'], ['files', '각각 엑셀 파일로 (ZIP 저장)']], how, v => { how = v; }, '결과 형태')) : null, pv);
      const acts = [['목록으로', list], ['적용', async c => {
        const l = all.filter(y => on.has(y.s)); if (!l.length) return toast('시트를 하나 이상 고르세요', 'error'); fill(pv);
        const out = await this.run(d, acts, async tick => { const good = [], bad = []; for (const [i, { b, s }] of l.entries()) { if (!(await tick(i / l.length))) throw new Cancelled(); try { good.push({ b, s, r: await runRoutine(x.lines, s) }); } catch (e) { bad.push(`${b.name} / ${s.name} — ${e.message}`); } } return { good, bad }; });
        if (!out) return; if (out.bad.length) { fill(pv, h('p.warn', `적용하지 못한 시트 ${out.bad.length}개`), h('ul', out.bad.map(t => h('li', t))), out.good.length ? h('p.hint', '나머지 시트의 결과만 만들려면 그 시트의 선택을 빼고 다시 적용하세요.') : null); return; }
        const base = b => b.name.replace(/\.[^.]+$/, ''), sheets = ({ b, s, r }) => r.tables ? r.tables.map(([n, rows]) => [r.tables.length > 1 ? n : l.length > 1 ? base(b) : n, headed(rows), rows[0].map(() => 120)]) : [[l.length > 1 ? base(b) : s.name, r.sheet.rows, s.colW.slice(), r.sheet]];
        const fillBook = (k, list) => { for (const [n, rows, w, look] of list) { const q = k.addSheet(n, rows); q.colW = w; q.freeze = { r: look ? look.freeze?.r || 0 : 1, c: 0 }; if (look) q.merges = look.merges.slice(); } k.recalc(null); return k; };
        if (how === 'files' && l.length > 1) { const names = fileNames(out.good.map(g => `${base(g.b)}_${x.name}`)), files = []; for (const [i, g] of out.good.entries()) files.push([names[i] + '.xlsx', await saveXlsx(fillBook(this.app.protect(new Book('x'), false), sheets(g)))]); c(); if (await this.app.saveBlob(x.name + '.zip', await zipFiles(files), 'application/zip') && this.app.books.some(b => b.password)) toast('ZIP 안의 엑셀 파일에는 원본과 같은 암호를 걸었습니다'); return; }
        c(); const k = this.app.protect(fillBook(new Book(`${l.length > 1 ? '' : base(l[0].b) + '_'}${x.name}.xlsx`), out.good.flatMap(sheets))); k.dirty = true; this.app.addBook(k); toast(`시트 ${fmt(l.length)}개에 '${x.name}'을(를) 적용했습니다`);
      }, 'primary']];
      this.app.onbooks = () => { all.splice(0, all.length, ...this.sheets().filter(y => y.s.used().rows > 1)); if (box.isConnected) paint(); }; paint(); d.setActions(acts);
    };
    d = dialog('작업 순서', box, [], { wide: true, onclose: () => { this.app.onbooks = null; } }); list();
  }

  /* ===== 자료 요약 ===== */
  summary() {
    const box = h('div'); let R = null;
    const paint = () => {
      R = summarize(P.table); const s = P.st.sheet;
      fill(box, h('div.answer', [['자료', `${fmt(R.rows)}행`], ['열', `${fmt(R.cols.length)}개`], ['똑같은 행', `${fmt(R.dup)}행`], ['개인정보 열', `${fmt(R.cols.filter(c => c.pii).length)}개`]].map(([k, v]) => h('div', h('span', k), h('b', v)))),
        h('div.tablewrap', h('table.click', h('thead', h('tr', ['열', '종류', '빈칸', '서로 다른 값', '내용'].map(x => h('th', x)))), h('tbody', R.cols.map(c => h('tr', { tabIndex: 0, onclick: () => { d.close(); this.app.show(s.book, s); this.app.grid.select(P.st.header, c.c); } }, h('td', h('b', c.name)), h('td', h('span.tag' + (c.pii ? '.review' : ''), c.type)), h('td.n', c.blank ? fmt(c.blank) : ''), h('td.n', fmt(c.uniq)), h('td', c.detail)))))),
        R.issues.length ? [h('p.warn', `확인이 필요해 보이는 곳: ${R.issues.slice(0, 4).map(x => `${x.name} ${x.text} ${fmt(x.n)}칸`).join(', ')}${R.issues.length > 4 ? ' 등' : ''}`), h('button.link', { onclick: () => { d.close(); this.inspect(); } }, '자료 점검에서 보기')] : null,
        h('p.hint', '개인정보로 보이는 열은 값을 보이지 않습니다. 이 요약에는 원본의 분류 이름과 합계가 들어 있으니 밖으로 보낼 때는 한 번 확인하세요.'));
    };
    const P = this.picker('요약할 표', this.app.sheet, () => paint());
    const d = dialog('자료 요약', h('div', P.el, box), [['닫기', c => c()], ['새 파일로 만들기', c => { c(); this.result('자료 요약', [['요약', headed([['열', '종류', '채워진 칸', '빈칸', '서로 다른 값', '내용'].map(v => ({ v })), ...R.cols.map(x => [x.name, x.type, x.filled, x.blank, x.uniq, x.detail].map(v => ({ v })))]), [150, 80, 90, 70, 100, 420]]]); }, 'primary']], { wide: true }); paint();
  }

  /* ===== 시작 안내 ===== */
  guide(kind) {
    const G = { routine: ['저장한 작업 순서 적용하기', 1, ['정리할 파일을 엽니다. 여러 개여도 됩니다.', '매달 되풀이하는 일을 한 줄에 하나씩 적어 저장합니다.', '다음부터는 새 파일을 열고 적용만 누르면 됩니다. 원본은 고치지 않습니다.']], summary: ['자료 한눈에 보기', 1, ['살펴볼 파일을 엽니다.', '열마다 종류, 빈칸, 합계·평균, 많은 값, 기간을 보여 줍니다.', '개인정보로 보이는 열은 값을 보이지 않습니다.']], privacy: ['개인정보 찾아 가리기', 1, ['가릴 파일을 엽니다.', '주민등록번호, 전화번호, 이름, 주소 등을 파일 전체에서 찾습니다.', '종류마다 일부 가리기, 가명, 지우기를 고르면 원본은 두고 사본을 만듭니다.']], lookup: ['다른 파일에서 값 찾아 채우기', 2, ['값을 채울 파일과 값이 들어 있는 파일을 엽니다.', '같은 자료인지 비교할 열은 자동으로 골라 드립니다.', '애매한 것만 직접 확인하면 끝납니다.']], compare: ['두 파일이 맞는지 비교하기', 2, ['비교할 파일을 두 개 이상 엽니다.', '다른 칸, 한쪽에만 있는 자료, 중복을 찾아 줍니다.']], merge: ['여러 파일을 하나로 합치기', 2, ['합칠 파일을 모두 엽니다.', '열 순서가 달라도 이름이 같은 열끼리 맞춥니다.']], batch: ['모든 행에 한 번에 계산하기', 1, ['계산할 파일을 엽니다.', '할 계산을 고르면 미리 보고 적용할 수 있습니다.']], form: ['양식에 자료 채우기', 2, ['채울 양식(신청서, 확인서 등)과 명단 파일을 엽니다.', '성명, 금액 같은 이름표 옆의 빈칸을 자동으로 찾습니다. 양식에 {{성명}}처럼 적어 두어도 됩니다.', '명단의 한 행마다 한 장씩 만들어집니다.']], extract: ['조건에 맞는 자료 뽑기', 1, ['자료가 든 파일을 엽니다.', '기간, 금액, 포함된 글자, 명단으로 조건을 정합니다.', '맞는 행을 미리 보고 새 파일로 뽑습니다.']], same: ['같은 값 정리하기', 1, ['정리할 파일을 엽니다.', '제각각인 표기를 맞추거나, 같은 값인 행을 한 행으로 합칩니다.', '바뀌는 내용을 미리 보고 적용합니다.']], inspect: ['잘못된 자료 찾기', 1, ['점검할 파일을 엽니다.', '오류, 빈칸, 중복, 형식이 다른 값을 찾아 줍니다.']] }[kind];
    const [title, need, steps] = G, box = h('div');
    const ready = () => this.sheets().filter(x => x.s.used().rows > (kind === 'form' ? 0 : 1)).length >= need;
    const next = c => { c(); this.app.show(this.app.books[0], this.app.books[0].sheets[0]); this[kind](); };
    const paint = () => { fill(box, h('ol.steps', steps.map(x => h('li', x))), h('div.filebox', this.app.books.length ? this.app.books.map((b, i) => h('p', h('b', b.name), h('span.hint', kind === 'lookup' ? [' 값을 채울 파일', ' 값을 찾아올 파일'][i] || '' : ''))) : h('p.hint', '아직 연 파일이 없습니다. 끌어다 놓아도 됩니다.'), h('button', { onclick: () => this.app.pick() }, this.app.books.length ? '파일 더 열기' : '파일 열기'))); d?.setActions([['취소', c => c()], [ready() ? '다음' : `파일을 ${need > 1 ? `${need}개 이상 ` : ''}열어 주세요`, next, 'primary', !ready()]]); };
    let d = null; this.app.onbooks = paint;
    d = dialog(title, box, [], { onclose: () => { this.app.onbooks = null; } }); paint();
  }
}
