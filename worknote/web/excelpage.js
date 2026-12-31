// SPDX-License-Identifier: AGPL-3.0-or-later
// 엑셀: 따로 개발하는 ‘엑셀 로컬’의 화면(excel.html)을 서무비서 안에 띄운다. 그 파일은 고치지 않는다 (tools/update_excel.py 로 새 판을 가져온다).
// 처음 누를 때 불러오고, 다른 메뉴로 가도 숨기기만 해서 열어 둔 표가 그대로 남는다.
// 엑셀 로컬은 EXE 본체에 부탁하던 파일 일을 window.native 로 한다. 여기서 같은 약속으로 만들어 준다 (excelNative → worknote/excelfiles.py).
'use strict';

const EXCEL_FILE = /\.(xlsx|xlsm|xls|xlsb|ods|csv|tsv)$/i;
const excelFrame = () => $('#excel iframe')?.contentWindow;
const excelBooks = () => { try { return excelFrame()?.app?.books || []; } catch { return []; } };
const excelUnsaved = () => excelBooks().some((b) => b.dirty);

async function excelBytes(query) {               // 파일 내용. 엑셀 화면의 배열로 옮겨 담아야 그쪽에서 배열로 알아본다
  const r = await fetch(`/excel-file?${new URLSearchParams({ ...query, t: TOKEN })}`);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || '파일을 읽지 못했습니다.');
  const from = new Uint8Array(await r.arrayBuffer()), data = new (excelFrame().Uint8Array)(from.length);
  data.set(from);
  return { data, mtime: Number(r.headers.get('X-Mtime')) };
}
const excelPut = (name, query, data) => api(`${name}?${new URLSearchParams(query)}`, null, new Blob([data]));

const excelGuess = new Set();                    // 끌어온 파일의 자리를 이름·크기·시각으로 짐작한 것. 똑같은 사본이 다른 곳에 있을 수 있어 처음 저장할 때 묻는다
const excelSure = (path) => new Promise((done) => {
  askSure('이 파일에 저장할까요?', ['끌어다 놓은 파일은 이 자리에 있는 것으로 보입니다.', path], '저장', () => done(true));
  const scrim = $('.scrim'), gone = new MutationObserver(() => { if (!scrim.isConnected) { gone.disconnect(); done(false); } });
  gone.observe($('#layer'), { childList: true });
});
let excelPrefs = null, excelReady = null, excelQueue = [];
window.excelNative = {
  prefs() {                                      // 화면 설정과 내 계산식. 1.34.0 은 excel 에 글로 적어 두었다
    if (excelPrefs) return excelPrefs;
    const read = (key) => { try { return JSON.parse(S.settings[key] || '') || {}; } catch { return {}; } };
    excelPrefs = S.settings.excel_prefs ? read('excel_prefs') : Object.fromEntries(Object.entries(read('excel')).flatMap(([k, v]) => { try { return [[k, JSON.parse(v)]]; } catch { return []; } }));
    return excelPrefs;
  },
  savePrefs: async (v) => { excelPrefs = JSON.parse(JSON.stringify(v)); await setting('excel_prefs', JSON.stringify(v)); },
  open: async () => { const got = await excelDialog(); return got ? [got] : []; },
  pick: (name, from) => excelDialog(name, from),
  pathOf: () => null,                            // 브라우저는 끌어온 파일의 자리를 알려 주지 않는다. excelDrop 이 찾는다
  read: async (path) => ({ path, name: path.split(/[\\/]/).pop(), ...await excelBytes({ path }) }),
  save: async (path, data, mtime, force) => {
    if (excelGuess.has(path)) { if (!await excelSure(path)) throw new Error('저장하지 않았습니다. 다른 곳에 두려면 ‘다른 이름으로 저장’을 쓰세요'); excelGuess.delete(path); }
    return excelPut('excel_save', { path, mtime: mtime || 0, force: force ? 1 : 0 }, data);
  },
  write: (path, data) => excelPut('excel_save', { path, force: 1 }, data),
  recents: async () => (await api('excel_recents')).list,
  forget: () => api('excel_forget'),
  backups: () => api('excel_backups'),
  settings: (change) => api('excel_settings', { change }),
  keep: (id, name, data) => excelPut('excel_keep', { id, name }, data),
  drop: (id) => api('excel_drop', { id }),
  recovery: async () => { const out = []; for (const x of (await api('excel_recovery')).list) out.push({ ...x, data: (await excelBytes({ kept: x.id })).data }); return out; },
  traces: () => api('excel_traces'),
  purge: () => api('excel_purge'),
  oldCopies: async (path, remove) => (await api('excel_old_copies', { path, remove: !!remove })).count,
  about: async () => ({ version: `엑셀 로컬 ${excelFrame().document.lastChild?.nodeValue?.match(/\d+\.\d+\.\d+/)?.[0] || ''}`, kind: null, state: null }),      // 새 판은 서무비서와 함께 온다
  checkUpdate: async () => {}, applyUpdate: async () => {}, onUpdate: () => {},
  onFiles: (fn) => { excelReady = (list) => fn(list.map(excelInside)); if (excelQueue.length) excelReady(excelQueue.splice(0)); },
};

// 열 파일이나 저장할 자리 고르기. save 는 저장할 파일 이름. 그만두면 null
function excelDialog(save = '', from = '') {
  return new Promise((done) => {
    const ext = save.match(/\.[^.]+$/)?.[0].toLowerCase(), exts = save ? [ext] : ['.xlsx', '.xlsm', '.xls', '.xlsb', '.ods', '.csv', '.tsv'];
    const title = save ? '저장할 곳 고르기' : '엑셀 파일 열기', body = h('div', { class: 'dialog wide', role: 'dialog', 'aria-modal': 'true', 'aria-label': title });
    const name = h('input', { class: 'input', type: 'text', value: save.replace(/\.[^.]+$/, ''), 'aria-label': '파일 이름', oninput: () => { over = ''; note.textContent = ''; ok.textContent = '저장'; }, onkeydown: (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); ok.click(); } } });
    const note = h('p', { class: 'office-warn', role: 'alert' });
    let seq = 0, folder = '', over = '';
    const finish = (path) => { if (folder) setting('excel_folder', folder).catch(() => {}); done(path); closeScrim(); };
    const ok = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
      if (!name.value.trim()) { name.focus(); return; }
      const typed = name.value.trim(), want = typed.toLowerCase().endsWith(ext) ? typed : typed + ext;
      try {
        const r = await api('excel_exists', { folder, name: want });
        if (r.exists && over !== r.path) { over = r.path; note.textContent = `‘${r.name}’이(가) 이미 있습니다. 덮어쓰려면 한 번 더 누르세요.`; ok.textContent = '덮어쓰기'; return; }
        finish(r.path);
      } catch (e) { note.textContent = e.message; }
    } }, '저장');
    const show = async (path) => {
      const mine = ++seq;
      let r, files = [];
      try { r = await api('dirs', { path }); if (r.path) files = (await api('doc_folder', { path: r.path, exts })).files; } catch (e) { if (mine === seq) { if (body.childElementCount) toast(e.message); else show(''); } return; }
      if (mine !== seq) return;
      folder = r.path; ok.disabled = !r.path; over = ''; note.textContent = ''; ok.textContent = '저장';
      fill(body, h('h2', null, title), h('div', { class: 'path' }, r.path || '자주 쓰는 폴더와 드라이브'),
        h('div', { class: 'dirs' }, r.parent != null ? h('button', { type: 'button', onclick: () => show(r.parent) }, '‹ 위 폴더로') : null,
          r.dirs.map((d) => h('button', { class: 'dir', type: 'button', onclick: () => show(d.path) }, d.name)),
          files.map((f) => h('button', { type: 'button', onclick: () => { if (!save) { finish(f.path); return; } name.value = f.name.replace(/\.[^.]+$/, ''); name.focus(); } }, f.name, h('small', { class: 'sub', style: 'float:right' }, size(f.size)))),
          r.path && !r.dirs.length && !files.length ? h('p', { class: 'sub', style: 'margin:8px 10px' }, '하위 폴더도 엑셀 파일도 없습니다.') : null),
        save ? h('label', { class: 'field' }, h('span', null, `파일 이름 (${ext})`), name) : null, save ? note : null,
        h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), save ? ok : null));
      if (save && r.path) { name.focus(); name.select(); } else body.querySelector('button')?.focus();
    };
    const scrim = openScrim(body), gone = new MutationObserver(() => { if (!scrim.isConnected) { gone.disconnect(); done(null); } });      // 바깥을 누르거나 Esc 로 닫아도 기다리지 않게
    gone.observe($('#layer'), { childList: true });
    show(from ? from.replace(/[\\/][^\\/]*$/, '') : S.settings.excel_folder || '');
  });
}

// 끌어다 놓은 파일의 자리를 이름·크기·시각으로 찾는다. 찾으면 원본에 저장할 수 있고, 못 찾으면 내용만 연다
async function excelDrop(e) {
  const files = [...e.dataTransfer?.files || []];
  if (!files.length) return;
  e.preventDefault(); e.stopImmediatePropagation();
  const view = excelFrame();
  view.document.body.classList.remove('drop');
  let found = [];
  try { found = (await api('doc_locate', { folders: folders(), files: files.map((f) => ({ name: f.name, size: f.size, mtime: f.lastModified })) })).files; } catch { /* 내용만 연다 */ }
  for (const f of found) if (f) excelGuess.add(f.path);
  view.app.open(files.map((f, i) => found[i]?.path || f));
}

// 자리를 모르는 파일은 내용을 엑셀 화면의 배열로 옮겨 담아 넘긴다
const excelInside = (f) => (typeof f === 'string' ? f : { name: f.name, arrayBuffer: async () => { const from = new Uint8Array(await f.arrayBuffer()), to = new (excelFrame().Uint8Array)(from.length); to.set(from); return to.buffer; } });
function openInExcel(paths) {                    // 파일 찾기에서, 또는 창에 놓은 파일
  if (excelReady) excelReady(paths); else excelQueue.push(...paths);
  location.hash = '#/excel';
}

// ---------------------------------------------------------------- 엑셀과 다른 메뉴 잇기
// 엑셀 화면의 ‘복사’가 만드는 글을 그대로 받는다. 보이는 모양(쉼표, 날짜)대로 나오고 숨기거나 거른 줄은 빠진다. 클립보드는 건드리지 않는다
const EXCEL_JOBS = { lookup: ['엑셀 값 가져오기 (다른 표에서 찾아 채우기)', '브이룩업 vlookup xlookup 매칭'], compare: ['엑셀 교차 검증 (두 표 비교)', '대조 차이 맞는지'], merge: ['엑셀 시트 합치기', '취합 여러 파일 하나로 병합'],
  batch: ['엑셀 일괄 계산', '모든 행 함수 비율'], same: ['엑셀 동일값 정리', '중복 표기 통일'], extract: ['엑셀 골라내기 (조건에 맞는 자료 뽑기)', '필터 추출'], form: ['엑셀 양식에 자료 채우기', '확인서 여러 장'] };

// 커서가 있는 칸과 이어진 표의 범위. 위에 얹힌 제목 줄(한 칸만 찬 줄)은 뺀다
function excelRegion(sheet, r, c) {
  const { rows, cols } = sheet.used(), has = (y, x) => { const v = sheet.get(y, x)?.v; return v != null && v !== ''; };
  if (!rows) return null;
  const line = (y, a, b) => { for (let x = Math.max(0, a); x <= Math.min(cols - 1, b); x++) if (has(y, x)) return true; return false; };
  const column = (x, a, b) => { for (let y = Math.max(0, a); y <= Math.min(rows - 1, b); y++) if (has(y, x)) return true; return false; };
  let r1 = Math.min(r, rows - 1), r2 = r1, c1 = Math.min(c, cols - 1), c2 = c1;
  for (let more = true; more;) {
    more = false;
    while (r1 > 0 && line(r1 - 1, c1 - 1, c2 + 1)) { r1--; more = true; }
    while (r2 < rows - 1 && line(r2 + 1, c1 - 1, c2 + 1)) { r2++; more = true; }
    while (c1 > 0 && column(c1 - 1, r1 - 1, r2 + 1)) { c1--; more = true; }
    while (c2 < cols - 1 && column(c2 + 1, r1 - 1, r2 + 1)) { c2++; more = true; }
  }
  if (r1 === r2 && c1 === c2) { r1 = 0; c1 = 0; r2 = rows - 1; c2 = cols - 1; }      // 표 밖의 빈 칸이면 시트 전체
  const count = (y) => { let n = 0; for (let x = c1; x <= c2 && n < 2; x++) n += has(y, x); return n; };
  while (r1 < r2 && c2 > c1 && count(r1) < 2) r1++;
  return { r1, r2, c1, c2 };
}

function excelText() {                           // 고른 칸, 한 칸만 골랐으면 그 표 전체. { text, rows } 또는 알리고 null
  const view = excelFrame(), app = view?.app, sheet = app?.sheet;
  if (!sheet) { toast('엑셀 메뉴에서 표를 먼저 여세요'); return null; }
  const { grid } = app;
  if (grid.editing && grid.commit() === false) return null;
  const old = grid.view.sel, clip = grid.clip, said = app.msg.textContent, cell = sheet.mergeAt(old.r1, old.c1);
  const one = (old.r1 === old.r2 && old.c1 === old.c2) || (cell && cell.r1 === old.r1 && cell.r2 === old.r2 && cell.c1 === old.c1 && cell.c2 === old.c2);
  const area = one ? excelRegion(sheet, old.r1, old.c1) : null, got = new view.DataTransfer();
  try {
    if (area) grid.view.sel = { ar: area.r1, ac: area.c1, er: area.r2, ec: area.c2, ...area };
    grid.ta.dispatchEvent(new view.ClipboardEvent('copy', { clipboardData: got, cancelable: true }));
  } finally { grid.view.sel = old; grid.clip = clip; app.msg.textContent = said; }
  const raw = got.getData('text/plain'), table = Writing.tableOf(raw && !raw.includes('\t') ? `${raw}\t` : raw);      // 한 줄짜리 열의 쉼표에서 칸이 나뉘지 않게
  const wide = Math.max(0, ...table.map((row) => row.reduce((n, c, i) => (c ? i + 1 : n), 0))), rows = table.map((row) => row.slice(0, wide));
  if (!rows.length) { toast('고른 칸이 비어 있습니다'); return null; }
  return { rows, text: rows.map((row) => row.join('\t')).join('\n') };
}

const EXCEL_SEND = [
  ['한글 표로', '한글 작성의 ‘표’에 넣습니다. 합계·쉼표를 다듬어 한글에 붙입니다', ({ text }) => excelToWrite('table', text)],
  ['여러 부 명단으로', '한글 양식의 {{이름}} 자리를 채울 명단으로 넣습니다. 첫 줄은 칸 이름이어야 합니다', ({ text }) => excelToWrite('merge', text)],
  ['연락처로', '이름·소속·전화번호로 나눠 보여 주고, 확인한 뒤 넣습니다', ({ text }) => { pasted = text; goThen('contacts', () => pasteContacts()); }],
  ['기업조회로', '사업자등록번호를 모아 조회 칸에 넣습니다', ({ text }) => {
    const all = [...new Set([...text.matchAll(/(?<![\d-])\d{3}-?\d{2}-?\d{5}(?![\d-])/g)].map((m) => m[0]))], list = all.slice(0, 100);
    if (!list.length) { toast('사업자등록번호를 찾지 못했습니다. 번호가 있는 칸을 골라 주세요'); return; }
    if (V.company.running) { toast('조회가 끝난 뒤 넣어 주세요'); return; }
    Object.assign(V.company, { text: list.join('\n'), result: null, error: '' });
    go('company');
    toast(`사업자등록번호 ${list.length}개를 넣었습니다${all.length > 100 ? `. 한 번에 100개까지라 ${all.length - 100}개는 뺐습니다` : ''}. ‘조회’를 누르세요`, null, null, 7000);
  }],
];
function excelToWrite(tab, text) {
  const put = (value) => { if (tab === 'table') WRITE.table = value; else WRITE.merge.list = value; }, old = tab === 'table' ? WRITE.table : WRITE.merge.list;
  put(text); WRITE.tab = tab; go('write');
  if (old.trim() && old !== text) toast('전에 있던 내용을 바꿔 넣었습니다', '되돌리기', () => { put(old); if ($('.write')) writePage(); });
}
function excelToMask() {                         // 가리기는 저장된 파일로 한다
  const book = excelFrame()?.app?.book;
  if (!book) toast('엑셀 메뉴에서 파일을 먼저 여세요');
  else if (!book.path || book.dirty) toast('저장한 뒤 눌러 주세요. 가리기는 저장된 파일로 합니다');
  else if (!fits('mask', book.path)) toast(oldFormat([book.path]) || '이 형식은 가릴 수 없습니다. xlsx 로 저장한 뒤 눌러 주세요');
  else sendToTool('mask', book.path);
}
// 다른 메뉴에서: 지금 엑셀 메뉴에 열어 둔 표를 가져온다. 열어 둔 것이 없으면 단추도 없다
const excelTake = (put) => (excelBooks().length ? h('button', { class: 'btn', type: 'button', title: '엑셀 메뉴에서 고른 칸, 한 칸만 골랐으면 그 표 전체를 가져옵니다', onclick: () => { const got = excelText(); if (got) put(got.text); } }, '엑셀 메뉴의 표 가져오기') : null);

async function contactsToExcel() {
  const r = await fetch(`/download/contacts.csv?t=${TOKEN}`);
  if (!r.ok) throw new Error('연락처를 읽지 못했습니다.');
  const data = await r.arrayBuffer();
  openInExcel([{ name: '연락처.csv', arrayBuffer: async () => data }]);
}
async function excelJob(job) {                   // 통합 검색에서 업무 도구를 바로 연다
  location.hash = '#/excel';
  for (let i = 0; i < 100 && !excelFrame()?.app?.settings; i++) await new Promise((ok) => setTimeout(ok, 100));
  excelFrame()?.app?.tools.guide(job);
}

function excelPage() {
  let box = $('#excel');
  if (!box) {
    const wait = h('p', { class: 'sub', role: 'status' }, '엑셀을 여는 중…');
    const frame = h('iframe', { title: '엑셀', src: 'excel.html', onload: () => { wait.remove(); frame.contentWindow.addEventListener('drop', excelDrop, true); if (!box.hidden) frame.focus(); } });
    box = h('section', { id: 'excel', class: 'excel', 'aria-label': '엑셀' },
      h('div', { class: 'excel-send', role: 'toolbar', 'aria-label': '다른 메뉴로 보내기' }, h('span', { class: 'sub', title: '한 칸만 골랐으면 그 칸이 있는 표 전체를 보냅니다' }, '고른 칸을'), EXCEL_SEND.map(([label, title, run]) => h('button', { class: 'chip', type: 'button', title, onclick: () => { const got = excelText(); if (got) run(got); } }, label)),
        h('button', { class: 'chip', type: 'button', title: '지금 보는 파일을 개인정보 가리기에 넣습니다', onclick: excelToMask }, '이 파일을 개인정보 가리기로')),
      h('div', { class: 'excel-view' }, wait, frame));
    main.after(box);
    // ‘저장하지 않고 닫기’를 고르고 닫으면 보관한 작업도 지운다. 갑자기 꺼지면 이 신호가 없어 다음에 되살릴 수 있다
    let asked = false;
    window.addEventListener('beforeunload', () => { asked = true; setTimeout(() => { asked = false; }, 3000); });
    window.addEventListener('pagehide', () => { if (asked) for (const b of excelBooks()) if (b.rid) navigator.sendBeacon(`/api/excel_drop?t=${TOKEN}`, JSON.stringify({ id: b.rid })); });
  }
  fill(main);
  main.hidden = true; box.hidden = false;
  box.querySelector('iframe').focus();
}

function leaveExcel() {
  const box = $('#excel');
  if (box) box.hidden = true;
  main.hidden = false;
}
