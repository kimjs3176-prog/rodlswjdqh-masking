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

function excelPage() {
  let box = $('#excel');
  if (!box) {
    const wait = h('p', { class: 'sub', role: 'status' }, '엑셀을 여는 중…');
    const frame = h('iframe', { title: '엑셀', src: 'excel.html', onload: () => { wait.remove(); frame.contentWindow.addEventListener('drop', excelDrop, true); if (!box.hidden) frame.focus(); } });
    box = h('section', { id: 'excel', class: 'excel', 'aria-label': '엑셀' }, wait, frame);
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
