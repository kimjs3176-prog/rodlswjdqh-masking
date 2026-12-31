// SPDX-License-Identifier: AGPL-3.0-or-later
import { h, fill, toast, menu, dialog, confirmBox, promptBox, passwordBox, closeMenus, fmt } from './dom.js';
import { Grid } from './grid.js';
import { Tools } from './tools.js';
import { Book } from '../core/model.js';
import { openFile, saveXlsx, toCSV, ACCEPT } from '../core/io.js';
import { copyLook } from '../core/form.js';
import { addr, rangeAddr, colName, MAX_R, MAX_C, parseRange } from '../core/refs.js';
import { display, editText, plain, parseInput } from '../core/value.js';
import { detectHeader } from '../core/table.js';
import { FUNCTIONS } from '../core/formula.js';
import { store } from './store.js';
import { samples } from './samples.js';

/** EXE로 실행할 때만 존재한다(electron/preload.cjs). 웹 버전에서는 undefined */
const native = window.native;                   // 서무비서 안에서만 있다 (worknote/web/excelpage.js 의 excelNative)
const XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const TOOLS = [['동일값 정리', '표기 통일·합치기', 'same'], ['골라내기', '조건에 맞는 행만', 'extract'], ['개인정보 가리기', '번호·이름·주소 찾기', 'privacy'], ['양식 채우기', '명단으로 여러 장', 'form'], ['표 모양 바꾸기', '가로·세로 전환', 'reshape'], ['자료 요약', '열마다 어떤 값인지', 'summary'], ['자료 점검', '오류·빈칸·중복 확인', 'inspect'], ['중복 찾기', '같거나 비슷한 자료', 'dedupe'], ['집계표', '항목별 합계·건수', 'aggregate'], ['데이터 정리', '공백·날짜·번호 형식', 'clean'], ['시트 나누기', '값별로 시트·파일', 'split']];
const STARTS = [['lookup', '다른 파일에서 값 찾아 채우기', '이름이 조금 달라도 찾습니다'], ['compare', '두 파일이 맞는지 비교하기', '다른 칸과 빠진 자료를 찾습니다'], ['merge', '여러 파일을 하나로 합치기', '열 순서가 달라도 됩니다'], ['batch', '모든 행에 한 번에 계산하기', '더하기, 비율, 날짜, 등급 등'], ['same', '같은 값 정리하기', '표기 통일, 한 행으로 합치기'], ['privacy', '개인정보 찾아 가리기', '번호, 이름, 주소를 한 번에'], ['extract', '조건에 맞는 자료 뽑기', '기간, 금액, 명단으로'], ['form', '양식에 자료 채우기', '명단으로 확인서 여러 장']];
class App {
  constructor() {
    this.books = []; this.book = null; this.tools = new Tools(this);
    this.file = h('input', { type: 'file', multiple: true, accept: ACCEPT, hidden: true, onchange: e => { this.open([...e.target.files]); e.target.value = ''; } });
    const b = (t, tip, fn, cls = '') => h('button' + cls, { type: 'button', title: tip, onclick: e => { this.grid.commit(); fn(e); } }, t);
    const need = fn => e => this.sheet ? fn(e) : toast('먼저 파일을 여세요', 'error');
    const T = this.tools, tool = (t, d, k) => h('button', { type: 'button', title: d, onclick: () => { this.grid.commit(); need(() => T[k]())(); } }, h('b', t), h('small', d));
    this.undoB = b('↶', '실행 취소 (Ctrl+Z)', () => this.undo()); this.redoB = b('↷', '다시 실행 (Ctrl+Y)', () => this.redo());
    this.undoB.setAttribute('aria-label', '실행 취소'); this.redoB.setAttribute('aria-label', '다시 실행');
    const color = (t, label, fn, colors) => b(t, label, need(e => { const r = e.currentTarget.getBoundingClientRect(); menu(r.left, r.bottom + 4, [h('div.swatches', colors.map(c => h('button', { title: c ? '#' + c : '없음', 'aria-label': c || '없음', style: { background: c ? '#' + c : '#fff' }, onclick: () => { closeMenus(); fn(c); this.grid.focus(); } }, c ? '' : '×')))]); }));
    const adv = fn => (...a) => { const el = fn(...a); el.classList.add('adv'); return el; };
    this.modeB = b('', '', () => this.setSimple(!store.get('simple', true)));
    this.name = h('input.addr', { 'aria-label': '셀 주소', title: '주소를 입력하고 Enter를 누르면 이동합니다', onkeydown: e => { if (e.key === 'Enter') { e.preventDefault(); const q = parseRange(e.target.value); if (q && this.sheet && q.r2 < MAX_R && q.c2 < MAX_C) this.grid.selectRange(q.r1, q.c1, q.r2, q.c2); else toast('셀 주소를 확인하세요 (예: B12)', 'error'); this.grid.focus(); } } });
    this.fx = h('input.fx', { 'aria-label': '수식 입력줄', spellcheck: false, onfocus: () => { if (this.sheet && !this.grid.editing) { const { ar, ac } = this.grid.sel; this.grid.editing = { r: ar, c: ac, sheet: this.sheet, book: this.book, keep: true }; this.grid.ta.value = this.fx.value; this.grid.draw(); } }, oninput: () => { this.grid.ta.value = this.fx.value; this.grid._placeInput(); }, onkeydown: e => { if (e.isComposing) return; if (e.key === 'Enter') { e.preventDefault(); this.grid.commit(); this.grid.focus(); this.grid.step(1, 0); } else if (e.key === 'Escape') { this.grid.cancel(); this.grid.focus(); } } });
    this.fmtSel = h('select', { 'aria-label': '표시 형식', title: '표시 형식', onchange: e => { const f = e.target.value; e.target.selectedIndex = 0; need(() => this.grid.style('표시 형식', s => { const { numFmt, ...o } = s; return f === 'General' ? o : { ...o, numFmt: f }; }))(); this.grid.focus(); } }, [['', '표시 형식'], ['General', '일반'], ['#,##0', '1,234'], ['#,##0.00', '1,234.00'], ['0%', '12%'], ['0.0%', '12.3%'], ['yyyy-mm-dd', '2024-01-05'], ['yyyy"년" m"월" d"일"', '2024년 1월 5일'], ['@', '텍스트']].map(([v, t]) => h('option', { value: v }, t)));
    this.fmtSel.classList.add('adv');
    this.side = h('nav.side', { 'aria-label': '열린 파일' }); this.main = h('div.gridbox'); this.tabs = h('div.sheettabs'); this.status = h('div.status'); this.msg = h('span'); this.note = h('div.note', { hidden: true });
    document.body.append(h('header.top', h('div.bar',
      h('strong.brand', '엑셀'), b('열기', '엑셀·CSV 파일 열기 (Ctrl+O)', () => this.pick(), '.primary'), adv(b)('새 문서', '빈 문서', () => { const k = new Book('새 문서.xlsx'); k.addSheet('Sheet1'); this.addBook(k); }), b('저장', '엑셀 파일로 저장 (Ctrl+S)', need(() => this.save())), native && adv(b)('다른 이름으로', '다른 이름으로 저장 (Ctrl+Shift+S)', need(() => this.save(true))), adv(b)('CSV', '현재 시트를 CSV로 저장', need(async () => { if (this.book.password && !(await confirmBox('CSV로 저장', 'CSV 파일에는 암호를 걸 수 없습니다. 누구나 열 수 있는 파일로 저장됩니다.', '그래도 저장'))) return; await this.saveBlob(this.sheet.name + '.csv', toCSV(this.sheet), 'text/csv'); })), h('i'),
      this.undoB, this.redoB, h('i.adv'), adv(b)(h('b', '가'), '굵게 (Ctrl+B)', need(() => this.bold())), adv(color)('채우기', '배경색', c => this.grid.style('배경색', ({ fill, ...s }) => c ? { ...s, fill: { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FF' + c } } } : s), ['', 'FFF2B3', 'FAD7D0', 'D5EBD8', 'D3E4F5', 'E5DDF3', 'E3E6E8', 'F2A65A', 'E4675A', '58A87A', '4B8ECB']), adv(color)('글자색', '글자색', c => this.grid.style('글자색', s => { const { color, ...f } = s.font || {}; return { ...s, font: c ? { ...f, color: { argb: 'FF' + c } } : f }; }), ['', '000000', 'C0392B', '1F6FB2', '1E7B4B', '7A4FB0', '7F8C8D']), this.fmtSel, adv(b)('병합', '선택한 칸 병합/해제', need(() => this.mergeCells())), h('i'),
      b('오름차순', '선택한 열 기준 오름차순 정렬', need(() => this.sort(false))), b('내림차순', '선택한 열 기준 내림차순 정렬', need(() => this.sort(true))), adv(b)('여러 열 정렬', '두 개 이상의 열로 정렬', need(() => T.sortBy())), b('합계', '위쪽 또는 왼쪽 숫자의 합계 넣기 (Alt+=)', need(() => this.autoSum())), b('필터', '머리글에 필터 켜기/끄기', need(() => this.toggleFilter())), adv(b)('틀 고정', '선택한 칸의 위·왼쪽 고정', need(() => this.freeze())), b('찾기', '찾기·바꾸기 (Ctrl+F)', need(() => this.find())), this.lockB = b('암호', '이 파일에 암호 걸기·바꾸기·풀기', need(() => this.lock())), h('span.sp'), this.modeB, b('도움말', '사용법', () => this.help())),
      h('div.tools', { role: 'toolbar', 'aria-label': '업무 도구' }, tool('값 가져오기', '다른 표에서 찾아 채우기', 'lookup'), tool('교차 검증', '여러 표의 차이 찾기', 'compare'), tool('시트 합치기', '여러 파일을 한 표로', 'merge'), tool('일괄 계산', '모든 행에 함수 적용', 'batch'),
        TOOLS.slice(0, 5).map(([t, d, k]) => adv(tool)(t, d, k)), h('button.morebtn', { type: 'button', title: '다른 업무 도구', onclick: e => { this.grid.commit(); const r = e.currentTarget.getBoundingClientRect(); menu(r.left, r.bottom + 4, TOOLS.map(([t, d, k]) => [`${t} — ${d}`, need(() => T[k]())])); } }, h('b', '더 보기'), h('small', '골라내기·양식 등'))),
      h('form.say', { onsubmit: e => { e.preventDefault(); this.grid.commit(); need(() => T.say(this.ask.value))(); } }, h('label', { htmlFor: 'say' }, '말로 시키기'), this.ask = h('input', { id: 'say', type: 'text', autocomplete: 'off', spellcheck: false, placeholder: '예: 전주 업체만 뽑아서 품목별 금액 합계 내줘', title: '하고 싶은 일을 적고 Enter (Ctrl+K)' }), h('button', { type: 'submit' }, '해 보기'), h('button', { type: 'button', title: '자주 하는 일을 순서대로 저장해 두고 새 파일에 한 번에 적용합니다', onclick: () => { this.grid.commit(); need(() => T.routine())(); } }, '작업 순서')),
      h('div.fbar', this.name, h('span', '='), this.fx)), h('main', this.side, h('div.work', this.note, this.main, this.tabs)), h('footer.foot', this.msg, h('span.sp'), this.status), this.file);
    this.welcome = h('div.welcome', h('h1', '무엇을 하시겠어요?'), h('div.starts', STARTS.map(([k, t, d]) => h('button', { onclick: () => T.guide(k) }, h('b', t), h('small', d))), h('button', { onclick: () => this.pick() }, h('b', '그냥 파일 열기'), h('small', '보고 고치기'))),
      h('p', '파일을 여기에 끌어다 놓아도 됩니다. 이 컴퓨터 안에서만 처리되며 어디로도 전송되지 않습니다.'), h('button.link', { onclick: () => samples().forEach((k, i) => this.addBook(k, i === 0)) }, '예제로 둘러보기'));
    this.main.append(this.welcome);
    this.grid = new Grid(this.main, { select: () => this.onSelect(), warn: t => toast(t, 'error'), change: () => this.changed(), editing: v => { if (document.activeElement !== this.fx) this.fx.value = v; }, copied: t => { this.msg.textContent = t || ''; }, context: (x, y, k) => this.context(x, y, k), filterMenu: (c, r) => this.filterMenu(c, r) });
    this.grid.sc.hidden = true; this.setSimple(store.get('simple', true)); this.paint();
    addEventListener('keydown', e => this.key(e));
    addEventListener('beforeunload', e => { this.grid.commit(); if (this.books.some(k => k.dirty)) e.preventDefault(); });
    addEventListener('dragover', e => { e.preventDefault(); if (e.dataTransfer.types.includes('Files')) document.body.classList.add('drop'); });
    addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('drop'); });
    addEventListener('drop', e => { e.preventDefault(); document.body.classList.remove('drop'); if (e.dataTransfer.files.length) this.open([...e.dataTransfer.files].map(f => native?.pathOf(f) || f)); });
    if (native) this.desktop();
  }
  get sheet() { return this.grid.sheet; }

  /** 간편 화면: 자주 쓰는 기능만 보이기. 선택은 다음 실행에도 유지된다 */
  setSimple(on) { store.set('simple', on); document.body.classList.toggle('simple', on); this.modeB.textContent = on ? '전체 기능 보기' : '간편하게 보기'; this.modeB.title = on ? '서식·병합 등 모든 편집 기능을 표시합니다' : '자주 쓰는 기능만 표시합니다'; if (this.sheet) this.grid.layout(); }

  /* ----- 파일 ----- */
  async open(files) {
    let first = true;
    for (let f of files) {
      const path = typeof f === 'string' ? f : null;
      if (path) {
        const old = this.books.find(b => b.path && b.path.toLowerCase() === path.toLowerCase());
        if (old) { this.show(old, old.last || old.sheets[0]); first = false; continue; }
        f = { name: path.split(/[\\/]/).pop() };
      }
      this.msg.textContent = `${f.name} 여는 중…`; document.body.classList.add('busy');
      await new Promise(r => setTimeout(r, 20));
      try { const src = path ? await native.read(path) : null, b = await this.load(f.name, src ? src.data : await f.arrayBuffer()); if (!b) continue; if (src) { b.path = src.path; b.mtime = src.mtime; } this.addBook(b, first); first = false; } catch (e) { console.error(e); toast(`${f.name}: ${e.message || '열 수 없습니다'}`, 'error'); }
    }
    document.body.classList.remove('busy'); this.msg.textContent = '';
    if (native) this.recents();
  }
  /** 파일 읽기. 암호가 걸려 있으면 맞을 때까지 묻고, 그만두면 null. 암호는 파일을 닫을 때까지 메모리에만 둔다 */
  async load(name, data) {
    let pw, warn = '';
    for (;;) try { return await openFile(name, data, pw); } catch (e) {
      if (!e.needPassword) throw e; if (e.wrong) warn = e.message;
      document.body.classList.remove('busy'); pw = await passwordBox('암호가 걸린 파일', `'${name}'의 암호를 입력하세요. 암호는 이 컴퓨터 안에서 파일을 여는 데만 쓰고 저장하지 않습니다.`, { warn, ok: '열기' }); if (pw == null) return null; document.body.classList.add('busy'); await new Promise(r => setTimeout(r, 20));
    }
  }
  async lock() {
    const b = this.book, had = b.password, set = async () => {
      const pw = await passwordBox(had ? '암호 바꾸기' : '암호 걸기', '저장할 때 파일 전체를 암호화합니다. 엑셀에서도 같은 암호로 열립니다. 암호를 잊으면 누구도 되살릴 수 없으니 따로 적어 두세요.', { again: true, ok: had ? '바꾸기' : '걸기' }); if (pw == null) return;
      if (!had) b.wasOpen = true; b.password = pw; b.lock = null; b.dirty = true; b.kept = undefined; if (native && b.rid) await this.release(b); this.paint(); toast('암호를 정했습니다. 저장하면 적용됩니다');
    };
    if (!had) return set();
    dialog('암호가 걸린 파일입니다', h('p.msg', `'${b.name}'은(는) 저장할 때 지금 암호로 암호화됩니다.`), [['취소', c => c()], ['암호 풀기', async c => { c(); if (!(await confirmBox('암호 풀기', '저장하면 누구나 열 수 있는 파일이 됩니다.', '암호 풀기'))) return; b.password = b.lock = null; b.dirty = true; b.kept = undefined; this.paint(); toast('암호를 풀었습니다. 저장하면 적용됩니다'); }], ['암호 바꾸기', c => { c(); set(); }, 'primary']]);
  }
  /** 암호 파일이 열려 있을 때 새로 만든 결과는 같은 암호로 보호한다 */
  protect(b, note = true) { const k = [this.book, ...this.books].find(x => x?.password); if (!k) return b; b.password = k.password; b.lock = k.lock; if (note) b.notes = [...(b.notes || []), `암호가 걸린 '${k.name}'이 열려 있어 이 파일에도 같은 암호를 걸었습니다. 바꾸거나 풀려면 위쪽 암호 단추를 누르세요.`]; return b; }
  async pick() { if (!native) return this.file.click(); try { const l = await native.open(); if (l.length) await this.open(l); } catch (e) { toast(e.message, 'error'); } }

  /* ----- 서무비서 안에서 ----- */
  async desktop() {
    this.recentBox = h('div.recent'); this.welcome.append(this.recentBox); await this.recents();
    const saved = await native.recovery().catch(() => []);
    if (saved.length) await new Promise(done => dialog('저장하지 못한 작업이 있습니다', h('div', h('p.msg', '지난번에 프로그램이 비정상적으로 종료되었습니다. 자동 보관된 작업을 복구할 수 있습니다.'), h('ul', saved.map(x => h('li', `${x.name} — ${new Date(x.at).toLocaleString('ko-KR')}`)))), [
      ['버리기', async c => { if (await confirmBox('복구 자료 버리기', '보관된 작업을 지우면 되돌릴 수 없습니다.', '버리기')) { for (const x of saved) await native.drop(x.id).catch(() => {}); c(); } }],
      ['복구하기', async c => { let skip = false; for (const x of saved) try { const b = await this.load(x.name.replace(/\.[^.]+$/, '') + '.xlsx', x.data); if (!b) { skip = true; continue; } b.name = b.name.replace(/\.xlsx$/, '_복구.xlsx'); b.dirty = true; b.rid = x.id; this.addBook(b); } catch (e) { toast(`${x.name}: ${e.message}`, 'error'); } if (skip) toast('열지 않은 작업은 그대로 보관합니다. 다음에 실행할 때 다시 묻습니다'); c(); }, 'primary']], { onclose: done }));
    this.settings = await native.settings().catch(() => ({ recovery: false }));
    native.onFiles(l => this.open(l));
    setInterval(() => this.keepAll(), 60000);
  }
  async recents() {
    const l = await native.recents().catch(() => []);
    fill(this.recentBox, l.length ? [h('h2', '최근 파일'), l.map(x => h('button', { title: x.path, onclick: () => this.open([x.path]) }, h('b', x.name), h('small', x.dir))), h('button.link', { onclick: async () => { await native.forget(); this.recents(); } }, '목록 지우기')] : null);
  }
  /** 바뀐 문서를 복구용으로 보관한다. 입력 중이거나 저장 중이면 건너뛴다. */
  async keepAll(now = false) {
    if (!this.settings?.recovery || this.settings.quiet || this.saving || this.grid.editing) return;
    this.saving = true;
    try {
      for (const b of this.books) {
        const mark = b.undo[b.undo.length - 1];
        if (!b.dirty || (!now && b.kept === mark && b.rid)) continue;
        b.rid ||= `${Date.now().toString(36)}-${b.id}`;
        await native.keep(b.rid, b.name, await saveXlsx(b)); b.kept = mark;
        if (!b.dirty || !this.books.includes(b)) await native.drop(b.rid);
      }
    } catch (e) { console.warn('자동 보관 실패', e); } finally { this.saving = false; }
  }
  async release(b) { if (native && b.rid) { const id = b.rid; b.rid = null; b.kept = undefined; await native.drop(id).catch(() => {}); } }
  async saveNative(b, as) {
    const mark = b.undo[b.undo.length - 1]; let p = !as && b.path && !b.lossy && /\.xlsx$/i.test(b.path) ? b.path : null, r;
    const picked = !p;
    if (!p) { p = await native.pick(b.name.replace(/\.[^.]+$/, '') + (b.lossy && b.path ? '_수정' : '') + '.xlsx', b.path); if (!p) return; }
    const data = await saveXlsx(b);
    if (picked) r = await native.write(p, data);
    else {
      r = await native.save(p, data, b.mtime, false);
      if (r.changed) { if (!(await confirmBox('파일이 바뀌었습니다', `'${b.name}'을(를) 연 뒤에 다른 곳에서 이 파일을 수정했습니다. 지금 내용으로 덮어쓸까요? (기존 파일은 백업됩니다)`, '덮어쓰기'))) return; r = await native.save(p, data, null, true); }
    }
    Object.assign(b, { path: r.path, name: r.name, mtime: r.mtime, lossy: false, saved: true });
    if (b.undo[b.undo.length - 1] === mark) { b.dirty = false; await this.release(b); }
    this.paint(); this.recents(); toast(`저장했습니다: ${r.path}`);
    if (b.password && b.wasOpen) { b.wasOpen = false; const n = await native.oldCopies(r.path); if (n && await confirmBox('암호를 걸기 전 사본', `암호가 없던 때의 '${b.name}' 사본 ${n}개가 이 PC의 백업 폴더에 남아 있습니다. 지울까요?`, '사본 지우기')) { await native.oldCopies(r.path, true); toast('암호 없는 사본을 지웠습니다'); } }
  }
  addBook(b, show = true) { let n = b.name, i = 2; while (this.books.some(x => x.name === n)) n = b.name.replace(/(\.[^.]+)?$/, ` (${i++})$1`); b.name = n; this.books.push(b); if (show || !this.book) this.show(b, b.sheets[0]); else this.paint(); this.onbooks?.(); }
  show(b, s) { this.book = b; b.last = s; this.welcome.hidden = true; this.grid.setSheet(b, s); this.paint(); }
  async close(b) {
    if (b.dirty && !(await confirmBox('파일 닫기', `'${b.name}'에 저장하지 않은 변경이 있습니다. 저장하지 않고 닫을까요?`, '저장 안 하고 닫기'))) return;
    const i = this.books.indexOf(b); if (i < 0) return;
    this.books.splice(i, 1); this.release(b);
    if (this.book === b) { const n = this.books[0]; if (n) this.show(n, n.last || n.sheets[0]); else { this.book = null; this.grid.setSheet(null, null); this.welcome.hidden = false; } }
    this.paint();
  }
  /** 저장 위치 선택 창을 지원하면 사용하고, 아니면 다운로드 폴더에 저장. data는 함수일 수 있다 */
  async saveBlob(name, data, type) {
    const make = async () => new Blob([typeof data === 'function' ? await data() : data], { type }), ext = /\.[^.]+$/.exec(name)[0];
    if (native) { const p = await native.pick(name, this.book?.path); if (!p) return false; const r = await native.write(p, new Uint8Array(await (await make()).arrayBuffer())); toast(`저장했습니다: ${r.path}`); return r.name; }
    if (window.showSaveFilePicker && navigator.userActivation?.isActive !== false) {
      let hnd;
      try { hnd = await showSaveFilePicker({ suggestedName: name, types: [{ accept: { [type]: [ext] } }] }); } catch (e) { if (e.name === 'AbortError') return false; }
      if (hnd) { const blob = await make(), w = await hnd.createWritable(); await w.write(blob); await w.close(); toast(`'${hnd.name}'(으)로 저장했습니다`); return hnd.name; }
    }
    const url = URL.createObjectURL(await make()), a = h('a', { href: url, download: name }); document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 60000);
    toast(`'${name}'을(를) 다운로드 폴더에 저장했습니다`); return name;
  }
  async save(as = false) {
    if (native) {
      while (this.saving) await new Promise(r => setTimeout(r, 50));
      this.saving = true;
      try { await this.saveNative(this.book, as); } catch (e) { console.error(e); toast('저장하지 못했습니다: ' + e.message, 'error'); } finally { this.saving = false; }
      return;
    }
    const b = this.book, name = b.name.replace(/\.[^.]+$/, '') + (b.saved || !b.wb ? '' : '_수정') + '.xlsx', v = b.undo.length; let top = b.undo[v - 1];
    try { const r = await this.saveBlob(name, () => { top = b.undo[b.undo.length - 1]; return saveXlsx(b); }, XLSX_MIME); if (r) { b.name = r; b.saved = true; if (b.undo[b.undo.length - 1] === top) b.dirty = false; this.paint(); } } catch (e) { console.error(e); toast('저장하지 못했습니다: ' + e.message, 'error'); }
  }

  /* ----- 화면 ----- */
  paint() {
    this.side.replaceChildren(h('h2', '열린 파일'), ...(this.books.length ? this.books.map(b => h('div.fileitem' + (b === this.book ? '.on' : ''), h('button.fname', { title: b.name, onclick: () => this.show(b, b.last || b.sheets[0]) }, (b.dirty ? '● ' : '') + b.name), h('button.x', { 'aria-label': b.name + ' 닫기', onclick: () => this.close(b) }, '×'), h('small', `시트 ${b.sheets.length}개${b.password ? ' · 암호 있음' : ''}`))) : [h('p.hint', '아직 없습니다')]));
    const b = this.book;
    this.tabs.replaceChildren(...(b ? [...b.sheets.map(s => h('button' + (s === this.sheet ? '.on' : ''), { onclick: () => this.show(b, s), ondblclick: () => this.rename(s), oncontextmenu: e => { e.preventDefault(); this.sheetMenu(e, s); } }, s.name)), h('button.add', { title: '시트 추가', 'aria-label': '시트 추가', onclick: () => { this.grid.commit(); const s = b.change('시트 추가', () => b.addSheet('Sheet' + (b.sheets.length + 1))); this.show(b, s); } }, '+')] : []));
    this.lockB.classList.toggle('on', !!b?.password); this.lockB.textContent = b?.password ? '암호 있음' : '암호';
    this.undoB.disabled = !b?.undo.length; this.redoB.disabled = !b?.redo.length;
    this.note.hidden = !b?.notes.length; if (b?.notes.length) this.note.replaceChildren(h('span', b.notes.join(' ')), h('button.x', { 'aria-label': '알림 닫기', onclick: () => { b.notes = []; this.paint(); this.grid.layout(); } }, '×'));
    document.title = (b ? b.name + ' — ' : '') + '엑셀';
  }
  changed() { this.paint(); if (this.book?.unsupported.size) { toast(`계산할 수 없는 수식이 있어 이전 값을 그대로 두었습니다(점선 표시): ${[...this.book.unsupported].slice(0, 3).join(', ')}. 저장한 파일을 엑셀에서 열면 다시 계산됩니다.`, 'error'); this.book.unsupported.clear(); } }
  refresh() { if (this.sheet) { this.grid.layout(); this.onSelect(); } this.paint(); }
  onSelect() {
    if (!this.sheet) { this.name.value = this.fx.value = this.status.textContent = ''; return; }
    const v = this.grid.sel, s = this.sheet;
    this.name.value = v.r2 === MAX_R - 1 ? `${colName(v.c1)}:${colName(v.c2)}` : v.c2 === MAX_C - 1 ? `${v.r1 + 1}:${v.r2 + 1}` : rangeAddr(v);
    if (!this.grid.editing) this.fx.value = editText(s.get(v.ar, v.ac));
    clearTimeout(this.st); this.st = setTimeout(() => {
      let n = 0, k = 0, t = 0, lo = Infinity, hi = -Infinity; const c2 = Math.min(v.c2, s.maxC - 1);
      for (const r of this.grid.rows()) for (let c = v.c1; c <= c2; c++) { const x = s.get(r, c)?.v; if (x == null || x === '') continue; k++; if (typeof x === 'number') { n++; t += x; if (x < lo) lo = x; if (x > hi) hi = x; } }
      const f = x => (+x.toPrecision(12)).toLocaleString('ko-KR', { maximumFractionDigits: 4 }), shown = s.filter && s.filterHidden.size ? `필터: ${fmt(s.filter.r2 - s.filter.r1 - s.filterHidden.size)}행 표시 · ` : '';
      this.status.textContent = shown + (k > 1 ? `개수 ${fmt(k)}` + (n ? ` · 합계 ${f(t)} · 평균 ${f(t / n)} · 최소 ${f(lo)} · 최대 ${f(hi)}` : '') : '');
    }, 60);
  }
  async rename(s) { const n = await promptBox('시트 이름 바꾸기', '이름', s.name); if (n?.trim()) { this.book.renameSheet(s, n); this.refresh(); } }
  sheetMenu(e, s) {
    const b = this.book, i = b.sheets.indexOf(s), mv = d => { b.change('시트 이동', () => { b.sheets.splice(i, 1); b.sheets.splice(i + d, 0, s); }); this.paint(); };
    menu(e.clientX, e.clientY - 150, [['이름 바꾸기', () => this.rename(s)], ['왼쪽으로', () => mv(-1), i > 0], ['오른쪽으로', () => mv(1), i < b.sheets.length - 1], ['복제', () => { const n = b.change('시트 복제', () => { const k = b.addSheet(s.name, s.rows.map(r => r && r.map(x => x?.x ? { v: x.v, s: x.s } : x))); k.merges = s.merges.slice(); k.colW = s.colW.slice(); k.rowH = new Map(s.rowH); k.freeze = s.freeze; copyLook(k, s); return k; }); this.show(b, n); }], '-', ['삭제', async () => { if (await confirmBox('시트 삭제', `'${s.name}' 시트를 삭제할까요? 실행 취소로 되돌릴 수 있습니다.`, '삭제')) { b.change('시트 삭제', () => { b.sheets.splice(i, 1); }); this.show(b, b.sheets[Math.max(0, i - 1)]); } }, b.sheets.length > 1]]);
  }
  undo(redo) { const b = this.book, e = redo ? b?.redoOnce() : b?.undoOnce(); if (!e) return; const s = e.cells?.[0]?.s || this.sheet; this.show(b, b.sheets.includes(s) ? s : b.sheets[0]); this.msg.textContent = `${e.label} ${redo ? '다시 실행' : '취소'}`; }
  redo() { this.undo(true); }
  tryDo(fn) { try { fn(); this.refresh(); this.changed(); this.grid.focus(); } catch (e) { toast(e.message, 'error'); } }

  /* ----- 편집 명령 ----- */
  bold() { const { ar, ac } = this.grid.sel, on = !this.sheet.get(ar, ac)?.s?.font?.bold; this.grid.style('굵게', s => ({ ...s, font: { ...s.font, bold: on } })); }
  context(x, y, k) {
    const g = this.grid, s = this.sheet, v = g.sel, b = this.book, span = (a, z) => { const o = []; for (let i = a; i <= z; i++) o.push(i); return o; }, nr = v.r2 === MAX_R - 1 ? 0 : v.r2 - v.r1 + 1, nc = v.c2 === MAX_C - 1 ? 0 : v.c2 - v.c1 + 1;
    const hide = (set, l, on) => this.tryDo(() => b.change(on ? '숨기기' : '숨김 해제', () => l.forEach(i => on ? set.add(i) : set.delete(i))));
    const row = nr ? [[`위에 ${nr}행 삽입`, () => this.tryDo(() => b.insert(s, 'r', v.r1, nr))], [`아래에 ${nr}행 삽입`, () => this.tryDo(() => b.insert(s, 'r', v.r2 + 1, nr))], ['행 삭제', () => this.tryDo(() => b.remove(s, 'r', g.rows(false)))], ['행 숨기기', () => hide(s.hiddenRows, span(v.r1, v.r2), true)], ['행 숨김 해제', () => hide(s.hiddenRows, span(Math.max(0, v.r1 - 1), v.r2 + 1), false)]] : [];
    const col = nc ? [[`왼쪽에 ${nc}열 삽입`, () => this.tryDo(() => b.insert(s, 'c', v.c1, nc))], [`오른쪽에 ${nc}열 삽입`, () => this.tryDo(() => b.insert(s, 'c', v.c2 + 1, nc))], ['열 삭제', () => this.tryDo(() => b.remove(s, 'c', span(v.c1, v.c2)))], ['열 숨기기', () => hide(s.hiddenCols, span(v.c1, v.c2), true)], ['열 숨김 해제', () => hide(s.hiddenCols, span(Math.max(0, v.c1 - 1), v.c2 + 1), false)], ['열 너비 맞춤', () => g.autofit(span(v.c1, v.c2))]] : [];
    menu(x, y, [['복사', () => { g.focus(); document.execCommand('copy'); }], ['값만 붙여넣기 (Ctrl+Shift+V)', () => { g.pasteValues(); g.focus(); }, !!g.clip && !g.clip.cut], ['내용 지우기', () => g.clear()], ['수식을 값으로 바꾸기', () => this.freezeValues()], ['아래로 채우기 (Ctrl+D)', () => g.fillDown()], '-', ...(k === 'c' ? col : k === 'r' ? row : [...row.slice(0, 3), '-', ...col.slice(0, 3)])]);
  }
  mergeCells() { const v = this.grid.sel, s = this.sheet, hit = m => m.r2 >= v.r1 && m.r1 <= v.r2 && m.c2 >= v.c1 && m.c1 <= v.c2; if (v.r2 === MAX_R - 1 || v.c2 === MAX_C - 1) return toast('행·열 전체는 병합할 수 없습니다', 'error');
    const un = s.merges.some(hit); if (!un && v.r1 === v.r2 && v.c1 === v.c2) return toast('두 칸 이상 선택하세요', 'error');
    const go = () => this.tryDo(() => this.book.change(un ? '병합 해제' : '병합', () => { s.merges = s.merges.filter(m => !hit(m)); if (!un) { s.merges.push({ r1: v.r1, c1: v.c1, r2: v.r2, c2: v.c2 }); for (let r = v.r1; r <= v.r2; r++) for (let c = v.c1; c <= v.c2; c++) if ((r !== v.r1 || c !== v.c1) && s.get(r, c)) s._set(r, c, s.get(r, c).s ? { v: null, s: s.get(r, c).s } : undefined); } }));
    let lose = 0; if (!un) for (let r = v.r1; r <= v.r2; r++) for (let c = v.c1; c <= v.c2; c++) if ((r !== v.r1 || c !== v.c1) && s.get(r, c)?.v != null) lose++;
    if (lose) confirmBox('셀 병합', `왼쪽 위 칸의 값만 남고 ${lose}칸의 값이 지워집니다.`, '병합').then(y => y && go()); else go(); }
  sort(desc) {
    const g = this.grid, s = this.sheet, v = g.sel, u = s.used(); let r1, r2, c1 = 0, c2 = u.cols - 1;
    if (v.r2 > v.r1 && v.r2 !== MAX_R - 1 && v.c2 !== MAX_C - 1 && v.c2 > v.c1) { r1 = v.r1; r2 = Math.min(v.r2, u.rows - 1); c1 = v.c1; c2 = v.c2; }
    else { r1 = (s.filter ? s.filter.r1 : detectHeader(s)) + 1; r2 = u.rows - 1; while (r2 > r1 && s.rows[r2]?.some(x => typeof x?.v === 'string' && /^(합계|총계|총합계|계)$/.test(x.v.replace(/\s/g, '')))) r2--; }
    if (r2 <= r1) return toast('정렬할 자료가 없습니다', 'error');
    this.tryDo(() => { this.book.sort(s, r1, r2, c1, c2, [{ c: v.ac, desc }]); if (s.filter) this.applyFilter(); toast(`${r1 + 1}~${r2 + 1}행을 ${colName(v.ac)}열 기준 ${desc ? '내림차순' : '오름차순'}으로 정렬했습니다`); });
  }
  /** 선택한 칸(들)에 위쪽, 없으면 왼쪽으로 이어진 숫자의 합계 수식을 넣는다 */
  autoSum() {
    const g = this.grid, s = this.sheet, v = g.sel, u = s.used(), num = (r, c) => typeof s.get(r, c)?.v === 'number'; let { r1, r2, c1, c2 } = v; r2 = Math.min(r2, Math.max(u.rows - 1, r1)); c2 = Math.min(c2, Math.max(u.cols - 1, c1)); const out = [];
    const put = (r, c, a, z) => { const x = s.get(r, c), nf = s.get(...(a[1] === z[1] ? [z[0], c] : [r, z[1]]))?.s?.numFmt; out.push({ s, r, c, cell: { v: null, f: `SUM(${addr(...a)}:${addr(...z)})`, ...((x?.s || nf) && { s: { ...x?.s, ...(nf && { numFmt: nf }) } }) } }); };
    if (r2 > r1 && c1 <= c2) { const full = Array.from({ length: c2 - c1 + 1 }, (_, i) => s.get(r2, c1 + i)?.v != null).some(Boolean), at = full ? r2 + 1 : r2, end = full ? r2 : r2 - 1; for (let c = c1; c <= c2; c++) { let any = false; for (let r = r1; r <= end; r++) any ||= num(r, c); if (any && s.get(at, c)?.v == null) put(at, c, [r1, c], [end, c]); } }
    else for (let c = c1; c <= c2; c++) {
      let a = r1 - 1; while (a >= 0 && num(a, c)) a--; if (a < r1 - 1) { put(r1, c, [a + 1, c], [r1 - 1, c]); continue; }
      let k = c - 1; while (k >= 0 && num(r1, k)) k--; if (k < c - 1) put(r1, c, [r1, k + 1], [r1, c - 1]);
    }
    if (!out.length) return toast('합계를 넣을 빈칸(숫자 아래나 오른쪽)을 선택하세요', 'error');
    if (out.length === 1 && s.get(out[0].r, out[0].c)?.v != null) return toast('이미 값이 있는 칸입니다. 빈칸을 선택하세요', 'error');
    g.apply('합계', out); g.select(out[0].r, out[0].c); toast(`${out.map(x => addr(x.r, x.c)).slice(0, 3).join(', ')}${out.length > 3 ? ' 등' : ''}에 합계를 넣었습니다`);
  }
  /** 수식을 지금 계산된 값으로 굳힌다 */
  freezeValues() { const l = this.grid._sel2(x => x?.f != null ? (x.v == null && !x.s ? null : { v: x.v, ...(x.s && { s: x.s }) }) : undefined); if (!l.length) return toast('선택한 칸에 수식이 없습니다', 'error'); this.grid.apply('수식을 값으로', l); toast(`수식 ${fmt(l.length)}칸을 값으로 바꿨습니다`); }
  freeze() { const s = this.sheet, v = this.grid.sel; this.book.change('틀 고정', () => { s.freeze = s.freeze.r || s.freeze.c ? { r: 0, c: 0 } : v.ar || v.ac ? { r: Math.min(v.ar, 30), c: Math.min(v.ac, 20) } : { r: 1, c: 0 }; }); this.refresh(); toast(s.freeze.r || s.freeze.c ? `위 ${s.freeze.r}행, 왼쪽 ${s.freeze.c}열을 고정했습니다` : '틀 고정을 해제했습니다'); }
  toggleFilter() {
    const s = this.sheet, u = s.used(); if (!u.rows) return toast('자료가 없습니다', 'error');
    this.book.change('필터', () => { if (s.filter) { s.filter = null; s.filterHidden = new Set(); } else { const r = this.grid.sel.ar && s.rows[this.grid.sel.ar]?.filter(x => typeof x?.v === 'string').length > 1 && this.grid.sel.ar < 20 ? this.grid.sel.ar : detectHeader(s); s.filter = { r1: r, c1: 0, r2: u.rows - 1, c2: u.cols - 1, sel: {} }; } }); this.refresh();
  }
  applyFilter(s = this.sheet) { const f = s.filter, o = new Set(), l = Object.entries(f.sel); f.r2 = Math.max(f.r2, s.used().rows - 1); if (l.length) for (let r = f.r1 + 1; r <= f.r2; r++) if (l.some(([c, set]) => !set.has(display(s.get(r, +c))))) o.add(r); s.filterHidden = o; }
  filterMenu(c, rect) {
    const s = this.sheet, f = s.filter, m = new Map(), other = Object.entries(f.sel).filter(([k]) => +k !== c);
    for (let r = f.r1 + 1; r <= Math.max(f.r2, s.used().rows - 1); r++) if (other.every(([k, set]) => set.has(display(s.get(r, +k))))) { const t = display(s.get(r, c)); m.set(t, (m.get(t) || 0) + 1); }
    const all = [...m].sort((a, b) => a[0].localeCompare(b[0], 'ko', { numeric: true })), on = new Set(all.map(x => x[0]).filter(t => !f.sel[c] || f.sel[c].has(t))), q = h('input', { type: 'search', placeholder: '검색', 'aria-label': '필터 검색' }), list = h('div.flist');
    const vis = () => all.filter(([t]) => t.toLowerCase().includes(q.value.toLowerCase()));
    const paint = () => { const l = vis(); list.replaceChildren(h('label.check', h('input', { type: 'checkbox', checked: l.every(([t]) => on.has(t)), onchange: e => { l.forEach(([t]) => e.target.checked ? on.add(t) : on.delete(t)); paint(); } }), h('b', '모두 선택')), ...l.slice(0, 500).map(([t, n]) => h('label.check', h('input', { type: 'checkbox', checked: on.has(t), onchange: e => { e.target.checked ? on.add(t) : on.delete(t); } }), h('span', t || '(빈칸)'), h('small', fmt(n)))), l.length > 500 ? h('small', '항목이 많습니다. 검색으로 좁혀 보세요') : ''); };
    q.addEventListener('input', () => { on.clear(); vis().forEach(([t]) => on.add(t)); paint(); }); paint();
    const set = v => { closeMenus(); this.tryDo(() => this.book.change('필터', () => { if (s.hiddenRows.size) for (const r of [...s.hiddenRows]) if (r > f.r1 && r <= f.r2) s.hiddenRows.delete(r); const sel = { ...f.sel }; if (v) sel[c] = v; else delete sel[c]; s.filter = { ...s.filter, sel }; this.applyFilter(); })); };
    menu(rect.left, rect.bottom + 2, [h('div.fmenu', q, list, h('div.row', h('button', { onclick: () => set(null) }, '해제'), h('button.primary', { onclick: () => on.size ? set(on.size === all.length ? null : new Set(on)) : toast('하나 이상 선택하세요', 'error') }, '적용')))]); q.focus();
    q.addEventListener('keydown', e => { if (e.key === 'Escape') { closeMenus(); this.grid.focus(); } else if (e.key === 'Enter' && !e.isComposing && on.size) set(new Set(on)); });
  }
  find() {
    const q = h('input', { type: 'text', 'aria-label': '찾을 내용' }), r = h('input', { type: 'text', 'aria-label': '바꿀 내용' }), list = h('div'), sc = { all: false, cs: false, whole: false }; let hits = [];
    const run = () => {
      hits = []; const n = x => sc.cs ? x : x.toLowerCase(), t = n(q.value); if (!t) { list.replaceChildren(); return; }
      for (const { b, s } of sc.all ? this.tools.sheets() : [{ b: this.book, s: this.sheet }]) s.rows.forEach((row, i) => row?.forEach((x, c) => { if (!x || (x.v == null && x.f == null)) return; const a = n(display(x)), p = n(plain(x)); if (sc.whole ? a === t || p === t : a.includes(t) || p.includes(t)) hits.push({ b, s, r: i, c, x }); }));
      list.replaceChildren(h('p.msg', `${fmt(hits.length)}칸을 찾았습니다`), hits.length ? h('div.tablewrap', h('table.click', h('tbody', hits.slice(0, 200).map(k => h('tr', { tabIndex: 0, onclick: () => { d.close(); this.show(k.b, k.s); this.grid.select(k.r, k.c); } }, h('td', sc.all ? `${k.b.name} / ${k.s.name}` : k.s.name), h('td', addr(k.r, k.c)), h('td', display(k.x))))))) : '');
    };
    const ck = (t, k) => h('label.check', h('input', { type: 'checkbox', onchange: e => { sc[k] = e.target.checked; run(); } }), t);
    q.addEventListener('input', run);
    const d = dialog('찾기·바꾸기', h('div', h('label.field', h('span', '찾을 내용'), q), h('label.field', h('span', '바꿀 내용'), r), h('div.checks', ck('열린 모든 파일에서', 'all'), ck('대소문자 구분', 'cs'), ck('칸 전체 일치', 'whole')), list), [['닫기', c => c()], ['모두 바꾸기', () => {
      run(); const re = new RegExp(q.value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), sc.cs ? 'g' : 'gi'), by = new Map(); let n = 0, f = 0;
      for (const k of hits) { if (k.x.f != null) { f++; continue; } const o = plain(k.x), v = o.replace(re, () => r.value); if (v === o) continue; if (!by.has(k.b)) by.set(k.b, []); by.get(k.b).push({ s: k.s, r: k.r, c: k.c, cell: typeof k.x.v === 'number' ? parseInput(v, k.x) : v === '' ? (k.x.s && { v: null, s: k.x.s }) : { v, ...(k.x.s && { s: k.x.s }) } }); n++; }
      for (const [b, l] of by) b.edit('바꾸기', l); this.refresh(); run(); toast(`${fmt(n)}칸을 바꿨습니다${f ? ` (수식 ${f}칸은 제외)` : ''}`);
    }, 'primary']]);
    q.focus();
  }
  key(e) {
    if (e.altKey && !e.ctrlKey && e.code === 'Equal' && this.sheet && !this.grid.editing && !document.querySelector('dialog[open]')) { e.preventDefault(); this.autoSum(); return; }
    if (!(e.ctrlKey || e.metaKey) || e.isComposing) return; const ed = this.grid.editing || (document.activeElement !== this.grid.ta && /INPUT|TEXTAREA/.test(document.activeElement?.tagName));
    const f = { KeyK: () => { this.grid.commit(); this.ask.focus(); this.ask.select(); }, KeyO: () => this.pick(), KeyS: () => { this.grid.commit(); if (this.sheet) this.save(e.shiftKey); }, KeyF: () => { this.grid.commit(); if (this.sheet) this.find(); }, ...(ed ? {} : { KeyZ: () => e.shiftKey ? this.redo() : this.undo(), KeyY: () => this.redo(), KeyB: () => this.sheet && this.bold() }) }[e.code];
    if (f) { e.preventDefault(); f(); }
  }
  /** 백업·복구 자료·최근 목록 관리 (EXE) */
  traceBox() {
    const box = h('div'), set = async v => { try { this.settings = await native.settings(v); if ('quiet' in v) { store.set('quiet', v.quiet); if (v.quiet) store.set('last', []); for (const b of this.books) { b.rid = null; b.kept = undefined; } this.recents(); } paint(); } catch (e) { toast(e.message, 'error'); } };
    const paint = async () => {
      const t = await native.traces().catch(() => null), S = this.settings || {}; if (!t) return;
      fill(box, h('p', `지금 백업 ${fmt(t.backup)}개(${fmt(Math.ceil(t.bytes / 1048576))}MB), 임시 보관 ${fmt(t.recovery)}개, 최근 파일 목록 ${fmt(t.recent)}개가 이 PC의 프로그램 폴더에 있습니다.`),
        h('div.checks', h('label.check', h('input', { type: 'checkbox', checked: !!S.quiet, onchange: e => set({ quiet: e.target.checked }) }), '흔적 남기지 않기 (백업·임시 보관·최근 목록·지난 설정을 만들지 않음)')), S.quiet ? h('p.warn', '덮어쓴 파일과 비정상 종료된 작업을 되살릴 수 없습니다.') : null,
        h('div.pair', '백업은', h('select', { 'aria-label': '백업 보관 기간', disabled: !!S.quiet, onchange: e => set({ keepDays: +e.target.value }) }, [[0, '최근 40개까지 보관'], [7, '7일 지나면 지우기'], [30, '30일 지나면 지우기'], [90, '90일 지나면 지우기']].map(([v, l]) => h('option', { value: v, selected: v === (S.keepDays || 0) }, l))),
          h('button', { onclick: async () => { if (!(await confirmBox('사본 모두 지우기', '백업, 임시 보관, 최근 파일 목록, 지난 설정을 모두 지웁니다. 되돌릴 수 없습니다. 원래 위치의 엑셀 파일은 그대로 있습니다.', '모두 지우기'))) return; try { await native.purge(); store.set('last', []); for (const b of this.books) { b.rid = null; b.kept = undefined; } this.recents(); await paint(); toast('이 PC에 남은 사본을 모두 지웠습니다'); } catch (e) { toast(e.message, 'error'); } } }, '지금 모두 지우기')),
        h('p.hint', 'Windows가 따로 기록하는 최근 문서 목록과, 직접 저장한 파일은 지우지 않습니다.'));
    };
    paint(); return box;
  }
  help() {
    dialog('사용법', h('div.help', h('h3', '이 프로그램은'), h('p', '파일을 이 컴퓨터 안에서만 처리합니다. 서버가 없고, 화면의 외부 통신은 보안 정책으로 차단되어 있어 인터넷이 끊긴 PC에서도 똑같이 동작합니다.' + (native ? '' : ' 창을 닫으면 저장하지 않은 내용은 남지 않습니다.')),
      h('h3', '값 가져오기'), h('p', "VLOOKUP처럼 다른 표에서 값을 찾아 채웁니다. '비슷해도 됨'을 고르면 오타, 띄어쓰기, ㈜·주식회사 차이가 있어도 찾고, 애매한 것은 후보를 보여 주어 직접 고르게 합니다."), h('h3', '일괄 계산'), h('p', '모든 행에 같은 함수를 한 번에 적용합니다. 준비된 계산을 고르거나 [수량]*[단가]처럼 열 이름으로 식을 직접 쓸 수 있고, 여러 시트·파일에도 똑같이 적용합니다. 자주 쓰는 식은 이름을 붙여 저장해 두세요.'), h('h3', '동일값 정리'), h('p', '㈜가온과 가온처럼 제각각인 표기를 맞추고, 같은 값인 행을 한 행으로 합칩니다. 같은 값끼리 모으기, 병합, 반복 값 비우기, 빈칸을 위 값으로 채우기도 여기서 합니다.'), h('h3', '양식 채우기'), h('p', '명단의 한 행마다 신청서나 확인서를 한 장씩 만듭니다. 이름표 옆 빈칸을 자동으로 찾고, 양식에 {{성명}}처럼 열 이름을 적어 자리를 정할 수도 있습니다. 양식의 서식, 병합, 인쇄 설정, 그림은 그대로 유지됩니다.'), h('h3', '골라내기와 표 모양 바꾸기'), h('p', '골라내기는 기간, 금액, 명단 같은 조건에 맞는 행만 새 파일로 뽑거나 표시합니다. 표 모양 바꾸기는 월별로 옆으로 펼친 표를 세로로 바꾸거나 그 반대로 바꿉니다.'), h('h3', '이어서 채우기'), h('p', '선택한 칸의 오른쪽 아래 작은 네모를 끌면 번호, 날짜, 요일, 1차·2차 같은 값을 이어서 채웁니다. 두 번 누르면 옆 열의 자료 끝까지 채웁니다.'), h('h3', '교차 검증'), h('p', '기준 표와 여러 파일을 대조해 값이 다른 칸, 한쪽에만 있는 자료, 중복을 찾아 냅니다. 원본 칸은 노란색으로 표시됩니다.'),
      h('h3', '말로 시키기'), h('p', "위쪽 칸에 하고 싶은 일을 적으면 어떤 작업인지 풀어서 보여 주고, 미리 본 뒤 실행합니다. 정해진 업무 표현을 규칙으로 읽는 기능이라 같은 말에는 늘 같은 결과가 나오고, 모르는 말은 짐작하지 않고 알려 드립니다."), h('ul', ['전주, 익산 업체만 뽑아줘 / 비고가 비어 있는 행 삭제해줘', '품목별 신청금액 합계 큰 순으로 / 월별 건수', '3월부터 5월까지 신청금액 천만원 이상 / 신청금액 상위 10개', '수량 곱하기 단가를 금액 열로 만들어줘 / 신청금액 대비 지원금액 비율', '업체명 중복 제거하고 신청일 최신순으로 정렬', '전주시를 전주로 바꿔줘 / 개인정보 가려줘'].map(x => h('li', x))),
      h('h3', '작업 순서'), h('p', '매달 되풀이하는 일을 한 줄에 하나씩 적어 이름을 붙여 두면, 다음 달 파일에 한 번에 적용합니다. 말로 시키기로 방금 한 일을 그대로 불러와 저장할 수도 있습니다. 여러 파일에 함께 적용할 수 있고 원본은 고치지 않습니다. 파일에 필요한 열이 없거나 모르는 말이 있으면 그 줄에서 멈추고 알려 드립니다.'),
      h('h3', '개인정보 가리기와 암호'), h('p', '개인정보 가리기는 파일 전체에서 주민등록번호, 전화번호, 이메일, 계좌, 카드, 주소, 이름 등을 찾아 일부를 가리거나 가명으로 바꾼 사본을 만듭니다. 모양과 열 이름으로 찾으므로 내보내기 전에 결과를 한 번 확인하세요. 암호를 걸면 파일 전체가 암호화되며, 암호 파일에서 만든 결과에도 같은 암호가 걸립니다.'),
      native && [h('h3', '이 PC에 남는 사본'), this.traceBox(),
        h('h3', '저장과 보관'), h('p', '저장을 누르면 연 파일에 바로 저장합니다. 덮어쓰기 전 원본은 백업 폴더에 최근 40개까지 남습니다. 차트·매크로처럼 저장본에서 빠지는 내용이 있는 파일은 항상 새 이름으로 저장합니다.'),
        h('div.checks', h('label.check', h('input', { type: 'checkbox', checked: this.settings?.recovery, onchange: async e => { try { this.settings = await native.settings({ recovery: e.target.checked }); for (const b of this.books) b.rid = null; } catch (x) { toast(x.message, 'error'); } } }), '비정상 종료에 대비해 1분마다 이 PC에 임시 보관'), h('button', { onclick: () => native.backups().catch(e => toast(e.message, 'error')) }, '백업 폴더 열기'))],
      h('h3', '단축키'), h('dl', [['Enter / Tab', '아래 / 오른쪽 칸'], ['F2', '칸 내용 고치기'], ['Ctrl+Enter', '선택한 모든 칸에 입력'], ['Alt+Enter', '칸 안에서 줄바꿈'], ['Ctrl+방향키', '자료 끝으로'], ['Ctrl+D', '아래로 채우기'], ['Alt+=', '합계 넣기'], ['Ctrl+Shift+V', '값만 붙여넣기'], ['Ctrl+Z / Y', '실행 취소 / 다시 실행'], ['Ctrl+F', '찾기·바꾸기'], ['Ctrl+K', '말로 시키기']].map(([a, b]) => [h('dt', a), h('dd', b)])),
      h('h3', '알아 두세요'), h('ul', ['암호가 걸린 옛 형식(.xls) 파일은 열 수 없습니다. 엑셀에서 .xlsx로 저장한 뒤 여세요.', '차트·피벗·매크로가 있는 파일은 그 부분이 저장본에서 빠집니다. 열 때 알려 드립니다.', '010, 00123처럼 0으로 시작하거나 16자리가 넘는 번호는 숫자로 바꾸지 않고 글자로 둡니다.', '서식, 병합, 틀 고정 같은 기능은 오른쪽 위 전체 기능 보기를 누르면 나옵니다.', '같은 양식의 파일에는 지난번 설정이 자동으로 채워집니다. 열 이름만 기억하고 자료는 저장하지 않습니다.', '행·열 삽입 등 구조 변경은 최근 15번까지 되돌릴 수 있습니다.'].map(x => h('li', x))), h('details', h('summary', `계산할 수 있는 함수 ${FUNCTIONS.length}개`), h('p', FUNCTIONS.join(', ')))), [['닫기', c => c(), 'primary']], { wide: true });
  }
}
window.app = new App();
