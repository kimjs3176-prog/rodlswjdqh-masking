/* 파일 찾기 목록을 탐색기처럼: 고르기, 끌기, 이름 바꾸기, 오른쪽 단추 메뉴, 옮기기, 휴지통 */
'use strict';

const baseName = (p) => p.split(/[\\/]/).filter(Boolean).pop() || p;
const manyNames = (fs) => (fs.length === 1 ? `‘${fs[0].name}’` : `파일 ${fs.length}개`);
async function repath(from, to) {                // 고정·최근 목록에 적힌 경로를 고친다 (to 가 없으면 뺀다)
  for (const key of ['file_pins', 'file_opened']) {
    const list = jsonSetting(key);
    if (list.includes(from)) await setting(key, JSON.stringify(to ? [...new Set(list.map((p) => (p === from ? to : p)))] : list.filter((p) => p !== from))).catch(() => {});
  }
}
async function repathAll(pairs) {               // 여러 파일이 한꺼번에 바뀌었을 때. 서로 이름을 바꾼 것도 있어 하나씩 고치면 엉뚱한 파일을 가리킨다
  const to = new Map(pairs);
  for (const key of ['file_pins', 'file_opened']) {
    const list = jsonSetting(key);
    if (list.some((p) => to.has(p))) await setting(key, JSON.stringify([...new Set(list.map((p) => to.get(p) || p))])).catch(() => {});
  }
}

// ---------------------------------------------------------------- 옮기기와 휴지통 (한 개든 여러 개든 배열로)
let cutFile = null;
async function moveTo(fs, folder, done, number) {
  const moved = [], taken = [], failed = [];
  await eachWithCount(fs.filter((f) => f.folder !== folder), '옮기는 중', async (f) => {
    try { const r = await api('move', { path: f.path, folder, number }); if (r.taken) taken.push(f); else { moved.push([f, r.path]); await repath(f.path, r.path); } } catch (e) { failed.push(`${f.name}: ${e.message}`); }
  });
  if (moved.length) {
    await setting('move_folders', JSON.stringify([folder, ...jsonSetting('move_folders').filter((p) => p !== folder)].slice(0, 6))).catch(() => {});
    done(moved.map(([f]) => f));
    toast(`${manyNames(moved.map(([f]) => f))}${moved.length > 1 ? '를' : ' 을'} ‘${baseName(folder)}’ 폴더로 옮겼습니다`, '되돌리기', async () => {
      let stuck = '';
      await eachWithCount(moved, '되돌리는 중', async ([f, now]) => {
        try {
          const back = await api('move', { path: now, folder: f.folder });
          if (back.taken) { stuck = '원래 폴더에 같은 이름의 파일이 생겨 되돌리지 못한 것이 있습니다'; return; }
          await repath(now, back.path);
          if (back.path !== f.path) toast(`‘${baseName(back.path)}’ 이름으로 되돌렸습니다`);
        } catch (e) { stuck = e.message; }
      });
      if (stuck) toast(stuck, null, null, 7000);
      done(moved.map(([f]) => f));
    });
  }
  if (failed.length) toast(failed.length === 1 ? failed[0] : `${failed.length}개는 옮기지 못했습니다. ${failed[0]}`, null, null, 7000);
  if (taken.length) askSure('같은 이름의 파일이 있습니다', [...taken.slice(0, 5).map((f) => f.name), taken.length > 5 ? `외 ${taken.length - 5}개` : '', folder, '있던 파일은 그대로 두고, 이름 뒤에 번호를 붙여 옮길까요?'].filter(Boolean), '번호 붙여 옮기기', () => moveTo(taken, folder, done, true));
}
async function toClipboard(fs, done, copied) {
  try { await api('cut', { paths: fs.map((f) => f.path), copy: !!copied }); } catch (e) { toast(e.message, null, null, 7000); return; }
  cutFile = copied ? null : { fs, done };
  toast(`${copied ? '복사했습니다' : '잘라냈습니다'}. 탐색기에서 폴더를 열고 Ctrl+V 를 누르세요`, null, null, 7000);
}
function moveFile(fs, done, only) {
  const recent = only || jsonSetting('move_folders').filter((p) => fs.some((f) => f.folder !== p));
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '파일 옮기기' }, h('h2', null, '어디로 옮길까요?'),
    h('div', { style: 'overflow-wrap:anywhere' }, h('strong', null, fs.length > 1 ? `${fs[0].name} 외 ${fs.length - 1}개` : fs[0].name), h('div', { class: 'path' }, `지금 있는 곳: ${fs[0].folder}`)),
    fs.some((f) => /onedrive/i.test(f.folder)) ? h('p', { class: 'sub', style: 'margin:0' }, '원드라이브 밖으로 옮기면 다른 기기의 원드라이브에서는 사라집니다.') : null,
    recent.length ? h('div', { class: 'dirs', role: 'group', 'aria-label': only ? '놓은 창에 열린 폴더' : '최근에 옮긴 폴더' }, recent.map((p) => h('button', { type: 'button', title: p, onclick: () => { closeScrim(); moveTo(fs, p, done); } }, p))) : null,
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn ghost', type: 'button', onclick: closeScrim }, '취소'),
      h('button', { class: 'btn', type: 'button', title: '탐색기의 잘라내기와 같습니다. 열어 둔 폴더에서 Ctrl+V 를 누르면 옮겨집니다', onclick: () => { closeScrim(); toClipboard(fs, done); } }, '잘라내기 (탐색기에 붙여넣기)'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => { closeScrim(); pickFolder((p) => moveTo(fs, p, done), '옮길 폴더 고르기', '이 폴더로 옮기기'); } }, '폴더 고르기'))));
  $('.dialog .btn.primary').focus();
}
function trashFile(fs, done) {
  askSure(fs.length > 1 ? `파일 ${fs.length}개를 휴지통으로 옮길까요?` : '파일을 휴지통으로 옮길까요?', [...fs.slice(0, 5).map((f) => f.name), fs.length > 5 ? `외 ${fs.length - 5}개` : '', fs.length === 1 ? fs[0].folder : '',
    fs.some((f) => /onedrive/i.test(f.folder)) ? '원드라이브 폴더의 파일이라 다른 기기와 원드라이브에서도 지워집니다.' : '', '잘못 지웠으면 Windows 휴지통에서 되살릴 수 있습니다.'].filter(Boolean), '휴지통으로', async () => {
    const gone = [], failed = [];
    await eachWithCount(fs, '휴지통으로 옮기는 중', async (f) => { try { await api('trash', { path: f.path }); gone.push(f); await repath(f.path); } catch (e) { failed.push(`${f.name}: ${e.message}`); } });
    if (gone.length) { toast(`${manyNames(gone)}${gone.length > 1 ? '를' : ' 을'} 휴지통으로 옮겼습니다`); done(gone); }
    if (failed.length) toast(failed.length === 1 ? failed[0] : `${failed.length}개는 지우지 못했습니다. ${failed[0]}`, null, null, 7000);
  });
}
async function takeGone(fs, done) {              // 탐색기가 옮겨 간 파일을 목록에서 뺀다
  const { gone } = await api('gone', { paths: fs.map((f) => f.path) }).catch(() => ({ gone: [] }));
  if (!gone.length) return [];
  for (const p of gone) await repath(p);
  const left = fs.filter((f) => gone.includes(f.path));
  done(left);
  return left;
}
window.addEventListener('focus', async () => {   // 잘라낸 파일을 탐색기에 붙여 넣고 돌아왔을 때
  const was = cutFile;
  if (was && (await takeGone(was.fs, was.done)).length && cutFile === was) cutFile = null;
});

// ---------------------------------------------------------------- 이름 바꾸기 (그 자리에서)
function renameFile(row, f, done) {
  const at = row.querySelector('.n');
  if (!at || row.querySelector('.rename')) return;
  const was = [...at.childNodes], ext = f.name.lastIndexOf('.') > 0 ? f.name.slice(f.name.lastIndexOf('.')) : '';
  const input = h('input', { class: 'rename', value: f.name, 'aria-label': '새 이름', spellcheck: 'false', autocomplete: 'off' });
  const drag = row.draggable, old = { ...f };         // f 는 이름이 바뀌면 화면이 고쳐 쓴다
  let over = false;
  const back = (focus) => { over = true; fill(at, ...was); row.draggable = drag; if (focus) row.focus(); };
  const save = async (focus) => {
    if (over) return;
    const name = input.value.trim();
    back(focus);
    if (!name || name === f.name) return;
    const go = async () => {
      let r;
      try { r = await api('rename', { path: f.path, name }); } catch (e) { toast(e.message, null, null, 7000); return; }
      if (r.taken) { toast(`‘${name}’ 은 이 폴더에 이미 있는 이름입니다`, null, null, 7000); return; }
      await repath(f.path, r.path);
      done(f, r.path);
      toast(`‘${baseName(r.path)}’ 로 바꿨습니다`, '되돌리기', async () => {
        try { const b = await api('rename', { path: r.path, name: old.name }); if (b.taken) { toast('원래 이름의 파일이 생겨 되돌리지 못했습니다'); return; } await repath(r.path, b.path); done({ ...old, path: r.path }, b.path); } catch (e) { toast(e.message, null, null, 7000); }
      });
    };
    const now = name.lastIndexOf('.') > 0 ? name.slice(name.lastIndexOf('.')) : '';
    if (ext && now.toLowerCase() !== ext.toLowerCase()) askSure('확장자를 바꿀까요?', [`${f.name} → ${name}`, '확장자가 달라지면 파일이 열리지 않을 수 있습니다.'], '바꾸기', go); else go();
  };
  for (const kind of ['click', 'dblclick', 'mousedown']) input.addEventListener(kind, (e) => e.stopPropagation());
  input.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.isComposing) return;
    if (e.key === 'Enter') { e.preventDefault(); save(true); } else if (e.key === 'Escape') { e.preventDefault(); back(true); }
  });
  input.addEventListener('blur', () => save(false));
  row.draggable = false;
  fill(at, input);
  input.focus();
  input.setSelectionRange(0, f.name.length - ext.length);      // 확장자는 빼고 골라 둔다
}

// 여러 파일의 이름을 한꺼번에
function renameMany(fs, done) {
  const how = { base: '', find: '', to: '', before: '', after: '', number: '', start: '1' };
  const list = h('div', { class: 'rename-list', tabindex: '0', 'aria-label': '바뀔 이름' }), note = h('p', { class: 'sub', 'aria-live': 'polite' });
  const go = h('button', { class: 'btn primary', type: 'submit' }, '바꾸기');
  let plan = [];
  const draw = () => {
    plan = Renames.plan(fs, how);
    const will = plan.filter((x) => !x.same && !x.why).length, bad = plan.filter((x) => x.why).length;
    fill(list, ...plan.slice(0, 200).map((x) => h('div', { class: `rename-row ${x.why ? 'bad' : x.same ? 'same' : ''}` }, h('span', { title: x.file.name }, x.file.name), h('span', { 'aria-hidden': 'true' }, '→'), h('span', { title: x.name }, x.name, x.why ? h('small', null, x.why) : null))));
    note.textContent = [bad ? `${bad}개는 쓸 수 없는 이름이라 바꿀 수 없습니다. 고쳐 주세요` : will ? `${will}개의 이름이 바뀝니다. 확장자는 그대로입니다` : '위 칸을 채우면 바뀔 이름을 여기서 보여 줍니다', plan.length > 200 ? '앞의 200개만 보입니다' : ''].filter(Boolean).join(' · ');
    go.disabled = !will || !!bad;
    go.textContent = will ? `${will}개 바꾸기` : '바꾸기';
  };
  const text = (k, label, placeholder = '') => h('label', { class: 'rename-field' }, h('span', null, label), h('input', { class: 'input', type: 'text', placeholder, spellcheck: 'false', autocomplete: 'off', oninput: (e) => { how[k] = e.target.value; draw(); } }));
  const start = h('input', { class: 'input mb', type: 'number', min: 0, step: 1, value: how.start, 'aria-label': '시작 번호', oninput: (e) => { how.start = e.target.value; draw(); } });
  const number = h('select', { class: 'input', 'aria-label': '번호 붙이기', onchange: (e) => { how.number = e.target.value; draw(); } }, [['', '붙이지 않음'], ['before', '앞에'], ['after', '뒤에']].map(([v, t]) => h('option', { value: v }, t)));
  openScrim(h('form', { class: 'dialog wide rename-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '이름 한꺼번에 바꾸기', onsubmit: async (e) => {
    e.preventDefault();
    if (go.disabled) return;
    const todo = Renames.steps(plan);
    closeScrim();
    const now = new Map(fs.map((f) => [f.path, f.path]));
    const rename = async (path, name) => { const r = await api('rename', { path, name }); if (r.taken) throw new Error(`‘${name}’ 은 이미 있는 이름입니다`); return r.path; };
    const run = async (list, doing) => {           // 바뀐 [[전 경로, 새 경로]] 와 결과
      const was = new Map(now); let r;
      let n = 0;
      const el = h('div', { class: 'toast', role: 'status' }), since = Date.now();
      try { r = await Renames.walk(list, now, (path, name) => { if (Date.now() - since > 400) { el.textContent = `${doing} ${Math.min(++n, list.length)} / ${list.length}`; if (!el.isConnected) $('#toasts').append(el); } else n++; return rename(path, name); }); } finally { el.remove(); }
      const pairs = [...now].map(([k, p]) => [was.get(k), p]).filter(([a, b]) => a !== b);
      if (pairs.length) { await repathAll(pairs); done(pairs); }
      return { ...r, pairs };
    };
    const why = ({ stuck, backed }) => `${baseName(stuck[0][0])}: ${stuck[0][1]}${!backed ? '' : [...now.values()].some((p) => /~바꾸는중/.test(p)) ? '. 이름을 되돌리지 못한 파일도 있습니다. 파일을 닫고 다시 눌러 주세요' : '. 이름이 섞이지 않게 나머지도 그대로 두었습니다'}`;
    const moved = () => [...now].filter(([k, p]) => k !== p);
    const restore = async () => {                // 처음 이름으로. 막힌 것이 있으면 파일을 닫은 뒤 다시 할 수 있게
      const back = Renames.steps(moved().map(([k, p]) => ({ file: { ...asFile(p), first: k }, name: baseName(k) })));
      const b = await run(back.map((s) => [s.file.first, s.name]), '되돌리는 중');
      if (moved().length) toast(`되돌리지 못한 것이 있습니다. ${b.stuck.length ? why(b) : ''}`, '다시 되돌리기', restore, 20000); else toast(`파일 ${b.pairs.length}개의 이름을 되돌렸습니다`);
    };
    const r = await run(todo.map((s) => [s.file.path, s.name]), '이름을 바꾸는 중');
    if (r.made.length) toast(`파일 ${r.pairs.length}개의 이름을 바꿨습니다`, '되돌리기', restore, 10000);
    if (r.stuck.length) toast(`${r.stuck.length > 1 && !r.backed ? `${r.stuck.length}개는 바꾸지 못했습니다. ` : ''}${why(r)}`, r.backed && moved().length ? '원래 이름으로' : null, restore, r.backed && moved().length ? 20000 : 8000);
  } }, h('h2', null, `파일 ${fs.length}개의 이름 바꾸기`),
  h('div', { class: 'rename-fields' }, text('find', '찾을 글자', '예: (초안)'), text('to', '바꿀 글자', '비우면 지웁니다'), text('before', '앞에 붙이기'), text('after', '뒤에 붙이기'), text('base', '통째로 새 이름', '예: 붙임 → 붙임_01, 붙임_02'),
    h('div', { class: 'rename-field' }, h('span', null, '번호'), h('div', { class: 'checks' }, number, start, '부터'))),
  list, note, h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), go)));
  draw();
  $('.rename-dialog input').focus();
}

// ---------------------------------------------------------------- 오른쪽 단추 메뉴
function fileMenu(x, y, items, home) {
  $('.file-menu')?.close();
  const menu = h('div', { class: 'menu file-menu', role: 'menu' }, items.map((it) => (it ? h('button', { type: 'button', role: 'menuitem', class: it.danger ? 'danger' : '', onclick: () => { menu.close(); it.run(); } }, it.label, it.key ? h('kbd', null, it.key) : null) : h('hr'))));
  const away = (e) => { if (!menu.contains(e.target)) menu.close(); };
  menu.close = () => { menu.remove(); for (const k of ['pointerdown', 'wheel', 'contextmenu']) document.removeEventListener(k, away, true); window.removeEventListener('blur', menu.close); };
  menu.addEventListener('keydown', (e) => {
    const all = [...menu.querySelectorAll('button')], at = all.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); all[(at + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length].focus(); } else if (e.key === 'Escape' || e.key === 'Tab') { e.preventDefault(); e.stopPropagation(); menu.close(); home?.focus(); }
  });
  menu.addEventListener('contextmenu', (e) => e.preventDefault());
  document.body.append(menu);
  const box = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(6, Math.min(x, innerWidth - box.width - 6))}px`; menu.style.top = `${Math.max(6, Math.min(y, innerHeight - box.height - 6))}px`;
  for (const k of ['pointerdown', 'wheel', 'contextmenu']) document.addEventListener(k, away, true);
  window.addEventListener('blur', menu.close);
  menu.querySelector('button').focus();
}

// ---------------------------------------------------------------- 끌기
// 윈도우에서는 끌기를 프로그램이 이어받아 탐색기에서 끈 것과 똑같이 움직인다(dragout.py). 안 되면 브라우저의 끌기로 하고, 놓은 자리의 폴더를 찾아 묻는다
let openDirs = [], dragged = null;
const lookOpenDirs = () => api('open_folders').then((r) => { openDirs = r.folders; return openDirs; }).catch(() => openDirs);
const rest = (ms) => new Promise((ok) => setTimeout(ok, ms));
async function nativeDrag(fs, done) {
  const mine = dragged = { fs, landed: false };
  dropTray(fs, done);
  const { state } = await api('drag', { paths: fs.map((f) => f.path) }).catch((e) => { toast(e.message, null, null, 7000); return { state: 'cancel' }; });
  await rest(150);                               // 아래 칸에 놓았으면 그 소식이 먼저 닿게
  if (dragged === mine) { dragged = null; $('.drop-tray')?.remove(); }
  if (state === 'fail') { S.native_drag = false; toast('끌기를 시작하지 못했습니다. 한 번 더 끌어 주세요', null, null, 7000); }
  if (state !== 'drop' || mine.landed) return;
  let left = fs;
  for (const ms of [100, 500, 1500, 4000, 10000]) {      // 탐색기는 놓은 뒤에 옮긴다 (다른 드라이브면 오래 걸린다)
    await rest(ms);
    if (mine.landed) return;                     // 아래 칸에 놓았다는 소식이 늦게 온 것
    const gone = await takeGone(left, done);
    left = left.filter((f) => !gone.includes(f));
    if (gone.length) toast(`${manyNames(gone)}${gone.length > 1 ? '를' : ' 을'} 옮겼습니다. 되돌리려면 탐색기에서 Ctrl+Z 를 누르세요`, null, null, 6000);
    if (!left.length) return;
  }
}
function dragFile(row, take, done) {
  row.draggable = true;
  row.addEventListener('dragstart', (e) => {
    const fs = take();
    if (S.native_drag) { e.preventDefault(); if (!dragged) nativeDrag(fs, done); return; }
    dragged = { fs, landed: false };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('application/x-worknote-file', fs[0].path);
    const label = h('div', { class: 'drag-label' }, fs.length > 1 ? `${fs[0].name} 외 ${fs.length - 1}개` : fs[0].name);
    document.body.append(label); e.dataTransfer.setDragImage(label, 12, 12); setTimeout(() => label.remove());
    setTimeout(() => dropTray(fs, done));       // 끌기가 시작된 뒤에 그려야 끌기가 끊기지 않는다
  });
  row.addEventListener('dragend', async (e) => {
    const was = dragged; dragged = null;
    $('.drop-tray')?.remove();
    if (!was || was.landed) return;
    const { fs } = was, out = e.clientX < 0 || e.clientY < 0 || e.clientX > innerWidth || e.clientY > innerHeight;
    const { folders: found } = await api('drop_target').catch(() => ({ folders: [] })), there = found.filter((p) => fs.some((f) => f.folder !== p));
    if (found.length && !there.length) { toast('이미 그 폴더에 있는 파일입니다'); return; }
    if (!there.length) { if (out) toast('옮길 폴더를 알 수 없습니다. 탐색기의 폴더 창 위에 놓거나, 끌 때 아래에 나오는 폴더 칸에 놓으세요', null, null, 7000); return; }
    if (there.length === 1) askSure('이 폴더로 옮길까요?', [manyNames(fs), there[0]], '옮기기', () => moveTo(fs, there[0], done));
    else moveFile(fs, done, there);
  });
}
function dropTray(fs, done) {
  if (!dragged) return;
  $('.drop-tray')?.remove();
  const tray = h('div', { class: 'drop-tray' });
  const spot = (label, title, fn) => {
    const box = h('div', { class: 'drop-spot', title,
      ondragover: (e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; box.classList.add('over'); }, ondragleave: () => box.classList.remove('over'),
      ondrop: (e) => { e.preventDefault(); if (dragged) dragged.landed = true; tray.remove(); fn(); } }, label);
    return box;
  };
  const draw = () => {
    const recent = jsonSetting('move_folders').filter((p) => !openDirs.includes(p));
    fill(tray, h('strong', null, '여기에 놓으면 옮깁니다'), h('span', { class: 'sub' }, S.native_drag ? '탐색기 창이나 바탕 화면, 메일에 바로 놓아도 됩니다' : '열려 있는 탐색기 창 위에 바로 놓아도 됩니다 (금지 표시가 보여도 놓으면 옮길지 묻습니다)'),
      h('div', { class: 'drop-spots' }, [...openDirs.map((p) => [p, '열려 있는 폴더']), ...recent.map((p) => [p, '최근에 옮긴 폴더'])].filter(([p]) => fs.some((f) => f.folder !== p)).slice(0, 8)
        .map(([p, why]) => spot([h('span', { class: 'sub' }, why), h('b', null, baseName(p)), h('span', { class: 'path' }, p)], p, () => moveTo(fs, p, done))),
      spot([h('span', { class: 'sub' }, '목록에 없으면'), h('b', null, '폴더 고르기')], '', () => pickFolder((p) => moveTo(fs, p, done), '옮길 폴더 고르기', '이 폴더로 옮기기'))));
  };
  draw();
  document.body.append(tray);
  const had = openDirs.join('\n');
  lookOpenDirs().then(() => { if (tray.isConnected && openDirs.join('\n') !== had) draw(); });
}
// 끄는 동안 폴더 칸이 아닌 곳에서는 놓을 수 없다고 보여 준다
for (const kind of ['dragenter', 'dragover']) window.addEventListener(kind, (e) => { if (dragged && !e.target.closest?.('.drop-spot')) { e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'none'; } }, true);
