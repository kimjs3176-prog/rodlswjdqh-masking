// SPDX-License-Identifier: AGPL-3.0-or-later
// PDF 도구의 'PDF 합치기·나누기' 화면 (PC 전용). 묶고 나누는 일은 PC 프로그램(worknote/bindpdf.py)이 한다.
'use strict';

const BIND_MODES = [
  ['join', '하나로 합치기', '목록의 차례대로 PDF 하나가 됩니다. 줄을 끌거나 화살표로 차례를 바꿉니다'],
  ['split', '여러 파일로 나누기', '파일마다 ‘이름_나눔’ 폴더를 만들어 그 안에 둡니다'],
];

function bindPanel(panel) {
  const view = V.tools.bind;
  let moving = null;
  const touched = () => {                        // 차례나 쪽을 바꾸면 앞서 처리한 표시는 지운다
    for (const f of view.files) if (f.status !== '대기') Object.assign(f, { status: '대기', result: null, error: '', locked: false });
    view.made = null;
  };
  const modes = h('div', { class: 'chips', role: 'radiogroup', 'aria-label': '할 일' }), more = h('div', { class: 'checks' }), made = h('div');
  const drawModes = () => {
    fill(modes, ...BIND_MODES.map(([key, label, hint]) => h('button', { class: 'chip', type: 'button', role: 'radio', title: hint, 'aria-checked': String(view.mode === key), 'aria-pressed': String(view.mode === key),
      disabled: !!view.running, onclick: () => { view.mode = key; touched(); view.redraw(); } }, label)), h('span', { class: 'mode-hint' }, BIND_MODES.find(([k]) => k === view.mode)[2]));
    const was = document.activeElement?.closest?.('.checks') === more ? document.activeElement.className : '';
    if (!was) {
      fill(more, view.mode === 'join'
        ? h('input', { class: 'input bind-name', type: 'text', value: view.name, disabled: !!view.running, placeholder: '비워 두면 첫 파일 이름을 씁니다', 'aria-label': '새 파일 이름', oninput: (e) => { view.name = e.target.value; } })
        : [h('input', { class: 'input mb', type: 'number', min: 1, step: 1, value: view.every, disabled: !!view.running, 'aria-label': '몇 쪽씩 나눌지', oninput: (e) => { view.every = e.target.value; } }), h('span', null, '쪽씩')]);
      more.previousSibling.textContent = view.mode === 'join' ? '새 이름' : '나누기';
    }
    const r = view.made;
    fill(made, r ? h('div', { class: 'bind-made', role: 'status' }, h('div', null, h('strong', null, r.name), h('p', { class: 'sub' }, r.folder ? '이 폴더에 나눠 두었습니다' : `${r.pages}쪽 · ${size(r.size)}`), r.notes.map((n) => h('p', { class: 'office-warn' }, n))),
      openBtn(r.output, r.folder ? '폴더 열기' : '결과 열기'), r.folder ? null : folderBtn(r.output), r.folder ? null : h('button', { class: 'btn ghost', type: 'button', onclick: () => sendToTool('shrink', r.output) }, '용량 줄이기')) : null);
  };
  const options = { el: h('div', { class: 'options' }, h('div', { class: 'line' }, h('span', null, '할 일'), modes), h('div', { class: 'line' }, h('span', null, '새 이름'), more), made), draw: drawModes };

  const runBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => (view.running ? api('doc_stop').catch(() => {}) : run()) });
  const buttons = { el: [runBtn], draw: () => { runBtn.textContent = view.running ? '멈추기' : view.mode === 'split' ? '나누기' : view.files.length === 1 ? '새 PDF 만들기' : '합치기'; runBtn.disabled = !view.running && !view.files.length; } };

  function run() {
    const every = Math.floor(Number(view.every));
    if (view.mode === 'split' && !(every > 0)) { toast('몇 쪽씩 나눌지 적어 주세요'); more.querySelector('input').focus(); return; }
    const f = view.files[0];
    if (view.mode === 'join' && view.files.length === 1 && /\.pdf$/i.test(f.name) && !f.pages?.trim() && !f.turn) { toast('합칠 파일을 더 넣거나, 뽑을 쪽을 적어 주세요'); return; }
    view.made = null;
    runDocJob(view, 'bind', view.mode === 'split' ? { every } : { name: view.name }, (r) => {
      const bad = r.items.filter((i) => i.status === '오류').length, ok = r.items.filter((i) => i.status === '완료').length;
      view.made = view.mode === 'join' || ok === 1 ? r.result : null;
      if (r.stopped) toast('멈췄습니다. 원본은 그대로입니다');
      else if (view.mode === 'join') toast(r.result ? `‘${r.result.name}’ 으로 만들었습니다` : '만들지 못했습니다. 붉게 표시한 파일을 고치거나 빼 주세요', null, null, r.result ? 0 : 7000);
      else toast(`파일 ${ok}개를 나눴습니다${bad ? `, ${bad}개는 오류` : ''}`);
    });
  }
  const move = (f, to) => {
    const from = view.files.indexOf(f);
    if (from < 0 || to < 0 || to >= view.files.length || from === to) return;
    view.files.splice(to, 0, ...view.files.splice(from, 1));
    touched(); view.redraw();
  };
  async function count(f) {                      // 쪽 수를 알아 둔다. 암호가 걸린 것은 미리 알린다
    f.count = 0;
    try { const r = await api('preview', { path: f.path }); f.count = r.pages || (r.kind === 'image' ? 1 : 0); f.why = r.kind === 'pdf' || r.kind === 'image' ? '' : r.note; } catch { /* 처리할 때 까닭이 나온다 */ }
    const el = panel.querySelector(`[data-count="${CSS.escape(f.path)}"]`);
    if (el) el.textContent = pagesText(f);
  }
  const pagesText = (f) => [f.count ? `${f.count}쪽` : '', size(f.size)].filter(Boolean).join(' · ');

  const row = (f, draw) => {
    if (f.count === undefined) count(f);
    const i = view.files.indexOf(f), r = f.result, busy = !!view.running, turn = f.turn || 0;
    const pages = h('input', { class: 'input bind-pages', type: 'text', value: f.pages || '', disabled: busy, placeholder: '모든 쪽', title: '쓸 쪽을 1-3, 5 처럼 적습니다. 비우면 모두 씁니다', 'aria-label': `${f.name} 쓸 쪽`,
      oninput: (e) => { f.pages = e.target.value; }, onchange: () => { if (f.status !== '대기' || view.made) { touched(); draw(); } } });
    const el = docRow(f, {
      badge: extOf(f.name).slice(0, 4).toUpperCase(),
      status: f.status === '처리 중' ? f.message : f.status === '오류' ? f.error : f.status === '완료' && r?.folder ? `${r.files}개로 나눔` : f.status === '대기' ? f.password ? '암호를 넣었습니다' : '' : f.status,
      meta: [h('span', { 'data-count': f.path }, pagesText(f))],
      actions: [
        f.locked ? h('button', { class: 'btn', type: 'button', disabled: busy, onclick: () => askPassword(f, () => { touched(); view.redraw(); }, '넣기', '암호는 저장하지 않습니다. 새로 만든 파일에는 암호가 걸리지 않습니다.') }, '암호 넣기') : null,
        r?.folder ? openBtn(r.output, '폴더 열기') : null, pages,
        h('button', { class: 'btn ghost bind-turn', type: 'button', disabled: busy, title: '오른쪽으로 90°씩 돌립니다', 'aria-label': `${f.name} 돌리기 (지금 ${turn}도)`, onclick: () => { f.turn = (turn + 90) % 360; touched(); draw(); } }, turn ? `↻ ${turn}°` : '↻'),
        view.mode === 'join' && view.files.length > 1 ? [
          h('button', { class: 'btn ghost', type: 'button', disabled: busy || !i, 'aria-label': `${f.name} 위로`, onclick: () => { move(f, i - 1); refocus(f, '위로'); } }, '↑'),
          h('button', { class: 'btn ghost', type: 'button', disabled: busy || i === view.files.length - 1, 'aria-label': `${f.name} 아래로`, onclick: () => { move(f, i + 1); refocus(f, '아래로'); } }, '↓')] : null,
        removeBtn(view, f, () => { touched(); draw(); })],
      details: null,
    });
    if (view.mode === 'join' && view.files.length > 1 && !busy) {      // 줄을 끌어 차례 바꾸기. 쪽을 적는 칸에서는 글을 고를 수 있어야 하므로 끌지 않는다
      el.draggable = true;
      el.classList.add('bind-move');
      pages.addEventListener('pointerenter', () => { el.draggable = false; });
      pages.addEventListener('pointerleave', () => { el.draggable = true; });
      el.addEventListener('dragstart', (e) => { moving = f; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', f.name); el.classList.add('moving'); });
      el.addEventListener('dragend', () => { moving = null; el.classList.remove('moving'); });
      const after = (e) => { const b = el.getBoundingClientRect(); return e.clientY > b.top + b.height / 2; };
      el.addEventListener('dragover', (e) => { if (!moving) return; e.preventDefault(); el.classList.toggle('to-after', after(e)); el.classList.toggle('to-before', !after(e)); });
      el.addEventListener('dragleave', () => el.classList.remove('to-after', 'to-before'));
      el.addEventListener('drop', (e) => {
        if (!moving) return;
        e.preventDefault(); e.stopPropagation(); el.classList.remove('to-after', 'to-before');
        const from = view.files.indexOf(moving), to = i + (after(e) ? 1 : 0);
        move(moving, to > from ? to - 1 : to);
      });
    }
    return el;
  };
  function refocus(f, word) {
    const all = [...panel.querySelectorAll('.file.doc')], at = all[view.files.indexOf(f)];
    const same = at?.querySelector(`[aria-label$="${word}"]`);
    (same?.disabled ? at.querySelector('[aria-label$="위로"]:not(:disabled), [aria-label$="아래로"]:not(:disabled)') : same)?.focus();
  }
  const summary = () => (view.files.length ? view.running ? '처리 중' : `파일 ${view.files.length}개${view.files.length > 1 && view.mode === 'join' ? ' · 위에서부터 차례대로 묶습니다' : ''}` : '');
  docFrame('bind', panel, { options, buttons, row, summary,
    empty: [h('strong', null, '묶거나 나눌 PDF·사진을 넣어 주세요'), '사진은 A4 한 쪽에 하나씩 앉힙니다. 한 파일에서 몇 쪽만 뽑을 때도 씁니다. 원본은 그대로 두고 같은 폴더에 새로 만듭니다.'] });
}
