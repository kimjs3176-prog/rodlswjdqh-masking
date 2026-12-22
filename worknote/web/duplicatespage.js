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
function trashFile(f, done) {
  askSure('파일을 휴지통으로 옮길까요?', [f.name, f.folder, ...(/onedrive/i.test(f.folder) ? ['원드라이브 폴더의 파일이라 다른 기기와 원드라이브에서도 지워집니다.'] : []), '잘못 지웠으면 Windows 휴지통에서 되살릴 수 있습니다.'], '휴지통으로', async () => {
    try { await api('trash', { path: f.path }); } catch (e) { toast(e.message, null, null, 7000); return; }
    for (const key of ['file_pins', 'file_opened']) { const list = jsonSetting(key); if (list.includes(f.path)) await setting(key, JSON.stringify(list.filter((p) => p !== f.path))).catch(() => {}); }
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
