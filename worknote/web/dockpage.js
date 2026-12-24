// SPDX-License-Identifier: AGPL-3.0-or-later
// 화면에 붙이기: 창을 화면 왼쪽·오른쪽에 패널로 붙이고 비치게 한다. 실제 일은 프로그램(dock.py)이 하고, 여기서는 고르기만 한다. (화면 도우미는 app.js 의 것을 쓴다)
'use strict';

const DOCK = { side: '', width: 420, reserve: true, opacity: 100, clear: true, hide: false, key: '', snap: true };
const savedDock = () => { try { return { ...DOCK, ...JSON.parse(S.settings.dock || '{}') }; } catch { return { ...DOCK }; } };
let docking = Promise.resolve(), dockHere = false;                 // 하나씩 차례로 보낸다. dockHere: 프로그램이 이 창을 맡았는지

function setDock(options, boot = false) {
  const run = async () => {
    const mark = ` #${Math.random().toString(36).slice(2, 10)}`, title = document.title;
    document.title = title + mark;               // 이 창을 프로그램이 찾을 수 있게 잠깐 표시한다
    try {
      const { dock } = await api('dock', { options, mark, boot });
      S.settings.dock = JSON.stringify(dock);
      dockHere = !dock.other;
      return dock;
    } finally { if (document.title.endsWith(mark)) document.title = document.title.slice(0, -mark.length); }
  };
  const job = docking.then(run);
  docking = job.catch(() => {});
  return job;
}

function startDock() {                           // 켤 때 지난번에 붙여 둔 대로
  if (!S.dock_ok) return;
  for (const id of ['#dock', '#dock-mini']) if ($(id)) $(id).hidden = false;
  const saved = savedDock();
  const wanted = saved.side || saved.opacity < 100;
  if (wanted || saved.snap) setDock(saved, true).catch((e) => { if (wanted) toast(e.message, null, null, 7000); });      // 끌어다 붙이기만 켜져 있으면 못 해도 조용히
  let wait;
  window.addEventListener('resize', () => { clearTimeout(wait); wait = setTimeout(() => noticeDock().catch(() => {}), 700); });
}
async function noticeDock() {                    // 창을 끌어 붙이거나 떼면 크기가 바뀐다: 바뀐 것을 알아채고 알린다
  if (!dockHere) return;
  await docking;
  const { dock, live } = await api('dock_state'), before = savedDock().side;
  if (!live) return;
  S.settings.dock = JSON.stringify(dock);
  if (dock.side === before || $('.dock-dialog')) return;
  if (dock.side && !before) toast('패널로 붙였습니다. 제목 줄을 잡고 끌어내면 떨어집니다', '떼기', () => setDock({ ...savedDock(), side: '' }).catch((e) => toast(e.message)), 7000);
  else if (!dock.side) toast('패널에서 떼었습니다');
}

async function openDock() {
  let now = savedDock();
  try { const { dock, live } = await api('dock_state'); if (live && dockHere) now = { ...now, ...dock }; } catch { /* 저장된 것으로 */ }      // 창 가장자리를 끌어 바꾼 너비·자리
  const box = h('div', { class: 'dialog dock-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '화면에 붙이기 · 투명도', tabindex: '-1' });
  const send = async (change) => {
    const before = now;
    now = { ...now, ...change };
    draw();
    try { now = { ...now, ...await setDock(now) }; } catch (e) { now = before; toast(e.message, null, null, 7000); }
    draw();
  };
  const sides = h('div', { class: 'dock-sides', role: 'group', 'aria-label': '붙일 자리' }), widths = h('div', { class: 'chips', role: 'group', 'aria-label': '너비' });
  const reserve = h('input', { type: 'checkbox', onchange: () => send({ reserve: reserve.checked }) });
  const hide = h('input', { type: 'checkbox', onchange: () => send({ hide: hide.checked }) }), reserveText = h('span');
  const key = h('select', { class: 'input', 'aria-label': '패널을 부르는 단축키', onchange: () => send({ key: key.value }) }, ['', 'S', 'W', 'Q'].map((k) => h('option', { value: k }, k ? `Ctrl + Alt + ${k}` : '쓰지 않기')));
  const keyNote = h('p', { class: 'fine', style: 'margin:0' }, '다른 프로그램을 쓰다가 누르면 패널이 나오고, 다시 누르면 들어갑니다.');
  const snap = h('input', { type: 'checkbox', onchange: () => send({ snap: snap.checked }) });
  const clear = h('input', { type: 'checkbox', onchange: () => send({ clear: clear.checked }) });
  const shown = h('output', { class: 'dock-value' });
  let wait;
  const range = h('input', { type: 'range', min: 0, max: 60, step: 5, 'aria-label': '투명도', oninput: () => {
    shown.textContent = `${range.value}%`;
    clearTimeout(wait); wait = setTimeout(() => send({ opacity: 100 - Number(range.value) }), 120);
  } });
  const hideNote = h('p', { class: 'fine', style: 'margin:0' }, '다른 창을 누르면 숨고, 화면 끝에 남은 노란 줄에 마우스를 대면 나옵니다.');
  const onlyDocked = h('div', { class: 'dock-more' }, h('div', { class: 'dock-line' }, h('span', null, '너비'), widths),
    h('label', { class: 'check-line' }, reserve, reserveText),
    h('label', { class: 'check-line' }, hide, '안 쓸 때는 숨기기'), hideNote,
    h('div', { class: 'dock-line' }, h('span', null, '단축키'), key), keyNote);
  const moveNote = h('p', { class: 'fine', style: 'margin:0' });
  const draw = () => {
    fill(sides, ...[['left', '왼쪽'], ['', '붙이지 않기'], ['right', '오른쪽']].map(([side, label]) =>
      h('button', { type: 'button', class: `dock-side ${side || 'free'}`, 'aria-pressed': String(now.side === side), onclick: () => { if (now.side !== side) send({ side }); } }, h('i', { 'aria-hidden': 'true' }), label)));
    fill(widths, ...[[360, '좁게'], [420, '보통'], [560, '넓게']].map(([width, label]) =>
      h('button', { type: 'button', class: 'chip', 'aria-pressed': String(now.width === width), onclick: () => send({ width }) }, label)));
    onlyDocked.hidden = !now.side;
    key.value = now.key; keyNote.hidden = !now.key;
    hide.checked = now.hide; hideNote.hidden = !now.hide;
    reserveText.textContent = now.hide ? '노란 줄만큼 자리 비워 두기' : '다른 창이 겹치지 않게 자리 비워 두기';
    snap.checked = now.snap; moveNote.textContent = now.snap ? '붙이면 항상 다른 창 위에 보입니다. 안쪽 가장자리를 끌면 너비가 바뀌고, 제목 줄을 잡고 끌어내면 떨어집니다.'
      : '붙이면 항상 다른 창 위에 보입니다. 안쪽 가장자리를 끌면 너비가, 제목 줄을 끌어 반대쪽이나 다른 모니터에 놓으면 자리가 바뀝니다.';
    reserve.checked = now.reserve; clear.checked = now.clear; clear.disabled = now.opacity === 100;
    if (document.activeElement !== range || range.value === String(100 - now.opacity)) range.value = 100 - now.opacity;
    shown.textContent = `${range.value}%`;
  };
  draw();
  fill(box, h('h2', null, '화면에 붙이기 · 투명도'), sides, onlyDocked,
    h('label', { class: 'check-line' }, snap, '창을 화면 왼쪽·오른쪽 끝으로 끌면 자동으로 붙이기'), moveNote,
    h('div', { class: 'dock-line' }, h('span', null, '투명도'), range, shown),
    h('label', { class: 'check-line' }, clear, '마우스를 올리거나 쓰는 동안은 또렷하게'),
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기')));
  openScrim(box);
  box.focus();
}
