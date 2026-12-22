// SPDX-License-Identifier: AGPL-3.0-or-later
// 파일 찾기의 '중복 파일 정리' 화면 (PC 전용)과 파일 지우기. 찾고 휴지통으로 옮기는 일은 PC 프로그램(worknote/duplicates.py)이 한다.
'use strict';

const DUPES = { job: null, phase: '', result: null, picks: new Set(), type: '모든 파일', min: 1, limit: 50, note: '' };
const DUPE_SIZES = [[1, '전체'], [102400, '100KB 이상'], [1048576, '1MB 이상'], [10485760, '10MB 이상']];

// 정말 할지 묻는 창
function askSure(title, lines, action, done) {
  const go = h('button', { class: 'btn primary danger', type: 'button', onclick: () => { closeScrim(); done(); } }, action);
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, h('h2', null, title), lines.map((t) => h('p', { style: 'margin:0 0 8px;overflow-wrap:anywhere' }, t)),
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), go)));
  go.focus();
}
// 고정한 파일·최근에 연 파일에 적힌 경로를 고친다 (to 가 없으면 뺀다)
async function repath(from, to) {
  for (const key of ['file_pins', 'file_opened']) {
    const list = jsonSetting(key);
    if (list.includes(from)) await setting(key, JSON.stringify(to ? [...new Set(list.map((p) => (p === from ? to : p)))] : list.filter((p) => p !== from))).catch(() => {});
  }
}
// 파일 옮기기: 최근에 옮긴 폴더, 다른 폴더 고르기, 또는 잘라내어 탐색기에 붙여 넣기
let cutFile = null;
async function moveTo(f, folder, done, number) {
  let r;
  try { r = await api('move', { path: f.path, folder, number }); } catch (e) { toast(e.message, null, null, 7000); return; }
  if (r.taken) { askSure('같은 이름의 파일이 있습니다', [f.name, folder, '있던 파일은 그대로 두고, 이름 뒤에 번호를 붙여 옮길까요?'], '번호 붙여 옮기기', () => moveTo(f, folder, done, true)); return; }
  await repath(f.path, r.path);
  await setting('move_folders', JSON.stringify([folder, ...jsonSetting('move_folders').filter((p) => p !== folder)].slice(0, 6))).catch(() => {});
  done();
  toast(`‘${f.name}’ 을 ‘${folder.split(/[\\/]/).filter(Boolean).pop() || folder}’ 폴더로 옮겼습니다`, '되돌리기', async () => {
    try {
      const back = await api('move', { path: r.path, folder: f.folder });
      if (back.taken) { toast('원래 폴더에 같은 이름의 파일이 생겨 되돌리지 못했습니다'); return; }
      await repath(r.path, back.path);
      if (back.path !== f.path) toast(`‘${back.path.split(/[\\/]/).pop()}’ 이름으로 되돌렸습니다`);
      done();
    } catch (e) { toast(e.message, null, null, 7000); }
  });
}
function moveFile(f, done, only) {
  const recent = only || jsonSetting('move_folders').filter((p) => p !== f.folder);
  const cut = async () => {
    closeScrim();
    try { await api('cut', { path: f.path }); } catch (e) { toast(e.message, null, null, 7000); return; }
    cutFile = { path: f.path, done };
    toast('잘라냈습니다. 탐색기에서 옮길 폴더를 열고 Ctrl+V 를 누르세요', null, null, 7000);
  };
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '파일 옮기기' }, h('h2', null, '어디로 옮길까요?'),
    h('div', { style: 'overflow-wrap:anywhere' }, h('strong', null, f.name), h('div', { class: 'path' }, `지금 있는 곳: ${f.folder}`)),
    /onedrive/i.test(f.folder) ? h('p', { class: 'sub', style: 'margin:0' }, '원드라이브 밖으로 옮기면 다른 기기의 원드라이브에서는 사라집니다.') : null,
    recent.length ? h('div', { class: 'dirs', role: 'group', 'aria-label': only ? '놓은 창에 열린 폴더' : '최근에 옮긴 폴더' }, recent.map((p) => h('button', { type: 'button', title: p, onclick: () => { closeScrim(); moveTo(f, p, done); } }, p))) : null,
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn ghost', type: 'button', onclick: closeScrim }, '취소'),
      h('button', { class: 'btn', type: 'button', title: '탐색기의 잘라내기와 같습니다. 열어 둔 폴더에서 Ctrl+V 를 누르면 옮겨집니다', onclick: cut }, '잘라내기 (탐색기에 붙여넣기)'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => { closeScrim(); pickFolder((p) => moveTo(f, p, done), '옮길 폴더 고르기', '이 폴더로 옮기기'); } }, '폴더 고르기'))));
  $('.dialog .btn.primary').focus();
}
// 끌어서 옮기기: 끄는 동안 아래에 폴더 칸이 나온다. 창 밖의 탐색기에 놓으면 그 창의 폴더로 옮길지 묻는다
let openDirs = [], dragged = null;
const lookOpenDirs = () => api('open_folders').then((r) => { openDirs = r.folders; return openDirs; }).catch(() => openDirs);
function dragFile(row, f, done) {
  row.draggable = true;
  row.addEventListener('dragstart', (e) => {
    dragged = { f, landed: false };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('application/x-worknote-file', f.path);
    const label = h('div', { class: 'drag-label' }, f.name);
    document.body.append(label); e.dataTransfer.setDragImage(label, 12, 12); setTimeout(() => label.remove());
    setTimeout(() => dropTray(f, done));       // 끌기가 시작된 뒤에 그려야 끌기가 끊기지 않는다
  });
  row.addEventListener('dragend', async (e) => {
    const was = dragged; dragged = null;
    $('.drop-tray')?.remove();
    const out = e.clientX < 0 || e.clientY < 0 || e.clientX > innerWidth || e.clientY > innerHeight;
    if (!was || was.landed) return;
    const { folders } = await api('drop_target').catch(() => ({ folders: [] })), there = folders.filter((p) => p !== f.folder);
    if (folders.length && !there.length) { toast('이미 그 폴더에 있는 파일입니다'); return; }
    if (!there.length) { if (out) toast('옮길 폴더를 알 수 없습니다. 탐색기의 폴더 창 위에 놓거나, 끌 때 아래에 나오는 폴더 칸에 놓으세요', null, null, 7000); return; }
    if (there.length === 1) askSure('이 폴더로 옮길까요?', [f.name, there[0]], '옮기기', () => moveTo(f, there[0], done));
    else moveFile(f, done, there);
  });
}
function dropTray(f, done) {
  if (!dragged) return;
  const tray = h('div', { class: 'drop-tray' });
  const spot = (label, title, fn) => {
    const box = h('div', { class: 'drop-spot', title,
      ondragover: (e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; box.classList.add('over'); }, ondragleave: () => box.classList.remove('over'),
      ondrop: (e) => { e.preventDefault(); if (dragged) dragged.landed = true; tray.remove(); fn(); } }, label);
    return box;
  };
  const nameOf = (p) => p.split(/[\\/]/).filter(Boolean).pop() || p;
  const draw = () => {
    const recent = jsonSetting('move_folders').filter((p) => !openDirs.includes(p));
    tray.replaceChildren(h('strong', null, '여기에 놓으면 옮깁니다'), h('span', { class: 'sub' }, '열려 있는 탐색기 창 위에 바로 놓아도 됩니다 (금지 표시가 보여도 놓으면 옮길지 묻습니다)'),
      h('div', { class: 'drop-spots' }, [...openDirs.map((p) => [p, '열려 있는 폴더']), ...recent.map((p) => [p, '최근에 옮긴 폴더'])].filter(([p]) => p !== f.folder).slice(0, 8)
        .map(([p, why]) => spot([h('span', { class: 'sub' }, why), h('b', null, nameOf(p)), h('span', { class: 'path' }, p)], p, () => moveTo(f, p, done))),
      spot([h('span', { class: 'sub' }, '목록에 없으면'), h('b', null, '폴더 고르기')], '', () => pickFolder((p) => moveTo(f, p, done), '옮길 폴더 고르기', '이 폴더로 옮기기'))));
  };
  draw();
  document.body.append(tray);
  const had = openDirs.join('\n');
  lookOpenDirs().then(() => { if (tray.isConnected && openDirs.join('\n') !== had) draw(); });
}
window.addEventListener('focus', async () => {   // 탐색기에 붙여 넣고 돌아오면 옮겨진 파일을 목록에서 뺀다
  const was = cutFile;
  if (!was) return;
  const { gone } = await api('gone', { path: was.path }).catch(() => ({}));
  if (!gone || cutFile !== was) return;
  cutFile = null;
  await repath(was.path);
  was.done();
});
function trashFile(f, done) {
  askSure('파일을 휴지통으로 옮길까요?', [f.name, f.folder, ...(/onedrive/i.test(f.folder) ? ['원드라이브 폴더의 파일이라 다른 기기와 원드라이브에서도 지워집니다.'] : []), '잘못 지웠으면 Windows 휴지통에서 되살릴 수 있습니다.'], '휴지통으로', async () => {
    try { await api('trash', { path: f.path }); } catch (e) { toast(e.message, null, null, 7000); return; }
    await repath(f.path);
    toast(`‘${f.name}’ 을 휴지통으로 옮겼습니다`);
    done();
  });
}

function duplicatesPage() {
  const view = DUPES, status = h('p', { class: 'status', 'aria-live': 'polite' }), bar = h('progress', { 'aria-label': '진행' }), list = h('div'), foot = h('div', { class: 'dupe-foot' });
  view.redraw = () => { if (list.isConnected) draw(); };
  const start = async () => {
    if (view.job) { api('dupes_stop').catch(() => {}); return; }
    view.result = null; view.picks.clear(); view.note = ''; view.limit = 50;
    try { view.job = (await api('dupes_start', { folders: folders(), exts: S.file_types[view.type], min_size: view.min })).job; } catch (e) { toast(e.message); return; }
    follow((r) => {
      if (r.stopped || r.error) { view.note = r.error || '멈췄습니다.'; return; }
      view.result = r.result;
      view.note = r.cloud ? `클라우드에만 있는 파일 ${r.cloud.toLocaleString()}개는 견주지 않았습니다.` : '';
    });
  };
  async function follow(done) {
    const job = view.job;
    view.redraw();
    for (;;) {
      let r;
      try { r = await api('dupes_poll', { job }); } catch (e) { r = { done: true, error: e.message }; }
      view.state = r;
      if (r.done) { view.job = null; if (r.stale) view.note = '다른 창에서 새로 찾았습니다. 다시 찾아 주세요.'; else done(r); view.redraw(); return; }
      view.redraw();
      await new Promise((ok) => setTimeout(ok, 300));
    }
  }
  const chosen = () => view.result.groups.flatMap((g) => g.filter((f) => view.picks.has(f.path)));
  function clean() {
    const files = chosen(), cloud = files.some((f) => /onedrive/i.test(f.folder));
    askSure(`파일 ${files.length.toLocaleString()}개를 휴지통으로 옮길까요?`, [`묶음마다 고르지 않은 파일은 남습니다. ${size(files.reduce((s, f) => s + f.size, 0))}를 차지하던 파일입니다. 휴지통을 비워야 디스크에 빈 자리가 생깁니다.`, ...(cloud ? ['원드라이브 폴더의 파일은 다른 기기와 원드라이브에서도 지워집니다.'] : [])], '휴지통으로', async () => {
      try { view.job = (await api('dupes_clean', { paths: files.map((f) => f.path) })).job; } catch (e) { toast(e.message, null, null, 7000); return; }
      follow((r) => {
        if (!r.result) { view.note = r.error; return; }
        const gone = new Set(r.result.moved);
        view.picks.clear();
        view.result.groups = view.result.groups.map((g) => g.filter((f) => !gone.has(f.path))).filter((g) => g.length > 1);
        view.result.total = view.result.groups.length + (view.result.more || 0);
        view.failed = new Map(r.result.failed.map((f) => [f.path, f.why]));
        view.note = [`${gone.size.toLocaleString()}개(${size(r.result.bytes)})를 휴지통으로 옮겼습니다.`, r.result.failed.length ? `${r.result.failed.length}개는 그대로 두었습니다. 까닭은 파일 아래에 적었습니다.` : '', r.error].filter(Boolean).join(' ');
      });
    });
  }
  const row = (g, f, i) => {
    const box = h('input', { type: 'checkbox', checked: view.picks.has(f.path), 'aria-label': `${f.name} 지우기로 고르기`, onchange: () => {
      if (box.checked) { view.picks.add(f.path); if (g.every((x) => view.picks.has(x.path))) { view.picks.delete(f.path); box.checked = false; toast('한 개는 남겨야 합니다'); } } else view.picks.delete(f.path);
      box.closest('.dupe-file').classList.toggle('picked', box.checked); drawFoot();
    } });
    const why = view.failed?.get(f.path);
    return h('div', { class: `dupe-file ${view.picks.has(f.path) ? 'picked' : ''}` }, h('label', null, box, h('span', { style: 'min-width:0' }, h('span', { class: 'n' }, f.name, i ? null : h('span', { class: 'badge' }, '남기기 추천')), h('span', { class: 'p' }, `${f.folder}  ${when(stampOf(f.mtime))}`), why ? h('span', { class: 'p cost-warn' }, why) : null)),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => api('open', { path: f.path }).catch((e) => toast(e.message)) }, '열기'), h('button', { class: 'btn ghost', type: 'button', onclick: () => api('reveal', { path: f.path }).catch((e) => toast(e.message)) }, '폴더'));
  };
  function drawFoot() {
    const files = view.result && !view.job ? chosen() : [];
    foot.hidden = !view.result?.groups.length || !!view.job;
    foot.replaceChildren(h('span', { class: 'grow' }, files.length ? `${files.length.toLocaleString()}개 고름, ${size(files.reduce((s, f) => s + f.size, 0))}` : '지울 파일을 고르세요'),
      h('button', { class: 'btn', type: 'button', onclick: () => { view.picks = new Set(view.result.groups.flatMap((g) => g.slice(1).map((f) => f.path))); draw(); } }, '추천한 것만 남기고 고르기'),
      files.length ? h('button', { class: 'btn ghost', type: 'button', onclick: () => { view.picks.clear(); draw(); } }, '고르기 풀기') : null,
      h('button', { class: 'btn primary', type: 'button', disabled: !files.length, onclick: clean }, '휴지통으로 옮기기'));
  }
  function draw() {
    const r = view.state, on = !!view.job;
    startBtn.textContent = on ? '멈추기' : view.result ? '다시 찾기' : '중복 파일 찾기';
    bar.hidden = !on;
    if (on && r?.of) { bar.max = r.of; bar.value = r.at; } else bar.removeAttribute('value');
    status.textContent = on ? `${r?.phase || '준비하는 중'}${r?.of ? ` (${r.at.toLocaleString()}/${r.of.toLocaleString()})` : r?.scanned ? ` (파일 ${r.scanned.toLocaleString()}개)` : ''}`
      : [view.result ? (view.result.groups.length ? `내용이 똑같은 파일 ${view.result.total.toLocaleString()}묶음을 찾았습니다.` : view.note.includes('옮겼') ? '' : '중복 파일이 없습니다.') : '', view.note].filter(Boolean).join(' ');
    const groups = view.result && !on ? view.result.groups : [];
    list.replaceChildren(...groups.slice(0, view.limit).map((g) => h('section', { class: 'dupe-group' }, h('h2', null, `${g.length}개가 같습니다`, h('small', null, `하나에 ${size(g[0].size)}, 하나만 남기면 ${size(g[0].size * (g.length - 1))} 줄어듦`)), g.map((f, i) => row(g, f, i)))),
      ...(groups.length > view.limit ? [h('button', { class: 'btn', type: 'button', style: 'margin:14px auto;display:block', onclick: () => { view.limit += 100; draw(); } }, `더 보기 (${groups.length - view.limit}묶음 남음)`)] : []),
      ...(!view.result && !on ? [h('div', { class: 'empty' }, h('strong', null, '이름이 달라도 내용이 같으면 찾아냅니다'), '프로그램이 쓰는 파일(exe·dll 등)과 클라우드에만 있는 파일은 건드리지 않습니다. 고른 파일은 바로 지우지 않고 Windows 휴지통으로 옮깁니다.')] : []));
    drawFoot();
  }
  const startBtn = h('button', { class: 'btn primary', type: 'button', onclick: start });
  const choice = (key, v, name) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view[key] === v), onclick: (e) => { view[key] = v; for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); } }, name);
  main.replaceChildren(h('div', { class: 'page' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '중복 파일 정리')), h('p', { class: 'sub', style: 'margin:6px 0 0' }, `찾을 곳: ${folders().join(', ') || '폴더를 먼저 추가하세요'}`)),
      h('button', { class: 'btn', type: 'button', onclick: () => { V.files.dupes = false; filesPage(); } }, '파일 찾기로')),
    h('div', { class: 'options' }, h('div', { class: 'line' }, h('span', null, '종류'), h('div', { class: 'chips' }, Object.keys(S.file_types).map((t) => choice('type', t, t.replace(/ \(.*/, ''))))), h('div', { class: 'line' }, h('span', null, '크기'), h('div', { class: 'chips' }, DUPE_SIZES.map(([v, l]) => choice('min', v, l))))),
    h('div', { class: 'tool-bar' }, startBtn, bar, status), list, foot));
  document.body.classList.remove('previewing');
  draw();
}
