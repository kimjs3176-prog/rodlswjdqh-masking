// SPDX-License-Identifier: AGPL-3.0-or-later
// 이미지 편집의 '사진을 스캔본으로' 화면 (PC 전용). 보정은 PC 프로그램(worknote/photoscan.py)이 한다.
'use strict';

const PHOTO_MODES = [
  ['color', '컬러', '도장과 색을 살리고 바탕만 희게 합니다'],
  ['gray', '흑백', '회색조로 만듭니다. 사진이 섞인 문서에 좋습니다'],
  ['bw', '글자만 또렷하게', '검정과 하양으로만 나눕니다. 용량이 가장 작습니다'],
];
const PHOTO_OUTPUTS = [
  ['pdf', 'PDF 하나로', '목록의 차례대로 묶습니다'],
  ['each', '사진마다 PDF', '사진마다 PDF 를 만듭니다'],
  ['image', '그림 파일', '사진마다 JPG 로 저장합니다 (‘글자만 또렷하게’는 PNG)'],
];

function photoPanel(panel) {
  const view = V.tools.photo;
  const touched = () => {                        // 고른 것을 바꾸면 앞서 처리한 표시는 지운다
    for (const f of view.files) if (f.status !== '대기') Object.assign(f, { status: '대기', result: null, error: '' });
    view.made = null;
  };
  const choice = (key, label, items) => {
    const el = h('div', { class: 'chips', role: 'radiogroup', 'aria-label': label });
    return { el, draw: () => {
      const at = [...el.children].indexOf(document.activeElement);
      fill(el, ...items.map(([value, name, hint]) => h('button', { class: 'chip', type: 'button', role: 'radio', title: hint, 'aria-checked': String(view[key] === value), 'aria-pressed': String(view[key] === value),
        disabled: !!view.running, onclick: () => { view[key] = value; touched(); view.redraw(); } }, name)), h('span', { class: 'mode-hint' }, items.find(([v]) => v === view[key])[2]));
      if (at >= 0) el.children[at]?.focus();
    } };
  };
  const mode = choice('mode', '모양', PHOTO_MODES), output = choice('output', '저장', PHOTO_OUTPUTS);
  const crop = h('input', { type: 'checkbox', checked: view.crop, onchange: (e) => { view.crop = e.target.checked; touched(); view.redraw(); } });
  const name = h('input', { class: 'input bind-name', type: 'text', value: view.name, placeholder: '비워 두면 첫 사진 이름을 씁니다', 'aria-label': '새 파일 이름', oninput: (e) => { view.name = e.target.value; } });
  const nameLine = h('div', { class: 'line' }, h('span', null, '새 이름'), name), made = h('div');
  const options = {
    el: h('div', { class: 'options' }, h('div', { class: 'line' }, h('span', null, '모양'), mode.el), h('div', { class: 'line' }, h('span', null, '저장'), output.el), nameLine,
      h('div', { class: 'line' }, h('span', null, '테두리'), h('label', { class: 'check-line' }, crop, '종이 모서리를 찾아 반듯하게 펴기')), made),
    draw: () => {
      mode.draw(); output.draw();
      crop.disabled = name.disabled = !!view.running;
      nameLine.hidden = view.output !== 'pdf';
      const r = view.made;
      fill(made, r ? h('div', { class: 'bind-made', role: 'status' }, h('div', null, h('strong', null, r.name), h('p', { class: 'sub' }, `${r.pages}쪽 · ${size(r.size)}`)),
        openBtn(r.output, '결과 열기'), folderBtn(r.output), h('button', { class: 'btn ghost', type: 'button', onclick: () => sendToTool('mask', r.output) }, '개인정보 가리기')) : null);
    } };
  const runBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => (view.running ? api('doc_stop').catch(() => {}) : run()) });
  const buttons = { el: [runBtn], draw: () => { runBtn.textContent = view.running ? '멈추기' : '스캔본 만들기'; runBtn.disabled = !view.running && !view.files.length; } };

  function run() {
    view.made = null;
    runDocJob(view, 'photo', { mode: view.mode, output: view.output, crop: view.crop, name: view.name }, (r) => {
      const ok = r.items.filter((i) => i.status === '완료').length, bad = r.items.filter((i) => i.status === '오류').length;
      view.made = r.result;
      if (r.stopped) toast(ok ? `멈췄습니다. ${ok}장은 만들었고, 원본은 그대로입니다` : '멈췄습니다. 원본은 그대로입니다');
      else if (view.output === 'pdf') toast(r.result ? `‘${r.result.name}’ 으로 만들었습니다` : '만들지 못했습니다. 붉게 표시한 사진을 빼고 다시 해 주세요', null, null, r.result ? 0 : 7000);
      else toast(`사진 ${ok}장을 만들었습니다${bad ? `, ${bad}장은 오류` : ''}`);
    });
  }

  const row = (f, draw) => {
    const r = f.result, busy = !!view.running, turn = f.turn || 0, whole = isWhole(f.corners);
    const status = f.status === '처리 중' ? f.message : f.status === '오류' ? f.error
      : f.status === '완료' ? (r.cropped ? '종이에 맞춰 폈습니다' : view.crop && !whole ? '종이 모서리를 찾지 못해 사진 전체를 썼습니다. ‘모서리 고르기’에서 맞출 수 있습니다' : '사진 전체를 썼습니다')
        : f.status === '대기' ? (whole ? '사진 전체를 씁니다' : f.corners ? '모서리를 직접 골랐습니다' : '') : f.status;
    return docRow(f, {
      badge: extOf(f.name).slice(0, 4).toUpperCase(), status, warn: f.status === '완료' && !r.cropped && view.crop && !whole,
      meta: [r?.size ? `${size(f.size)} → ${size(r.size)}` : size(f.size)],
      actions: [
        r?.output ? openBtn(r.output, '결과 열기') : null, r?.output ? folderBtn(r.output) : null,
        h('button', { class: 'btn', type: 'button', disabled: busy, 'aria-label': `${f.name} 모서리 고르기`, onclick: () => pickCorners(f, view, () => { touched(); view.redraw(); }) }, '모서리 고르기'),
        h('button', { class: 'btn ghost bind-turn', type: 'button', disabled: busy, title: '결과를 오른쪽으로 90°씩 돌립니다', 'aria-label': `${f.name} 돌리기 (지금 ${turn}도)`, onclick: () => { f.turn = (turn + 90) % 360; touched(); view.redraw(); } }, turn ? `↻ ${turn}°` : '↻'),
        removeBtn(view, f, () => { touched(); draw(); })],
      details: null,
    });
  };
  const summary = () => {
    if (!view.files.length) return '';
    const over = view.files.filter((f) => ['완료', '오류', '취소됨'].includes(f.status) || f.message === '다른 사진을 기다리는 중').length;
    return view.running ? `처리 중 · ${over}/${view.files.length}` : `사진 ${view.files.length}장${view.output === 'pdf' && view.files.length > 1 ? ' · 위에서부터 차례대로 묶습니다' : ''}`;
  };
  docFrame('photo', panel, { options, buttons, row, summary,
    empty: [h('strong', null, '스캔본으로 만들 사진을 넣어 주세요'), '종이가 네 모서리까지 다 나오게, 종이와 색이 다른 책상 위에서 찍으면 가장 잘 됩니다. 원본은 그대로 두고 같은 폴더에 ‘이름_스캔’ 으로 새로 만듭니다.'] });
}

const PHOTO_WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]];
const isWhole = (q) => !!q && q.every((p, i) => p.every((v, k) => Math.abs(v - PHOTO_WHOLE[i][k]) < 0.004));

// 원본에서 네 모서리를 끌어 맞추고, 보정한 모습을 옆에서 본다
function pickCorners(f, view, done) {
  const names = ['왼쪽 위', '오른쪽 위', '오른쪽 아래', '왼쪽 아래'];
  let q = null, seq = 0, timer = 0, auto = !f.corners;
  const svgEl = (tag, attrs) => { const el = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); return el; };
  const poly = svgEl('polygon', {}), svg = svgEl('svg', { viewBox: '0 0 1 1', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  svg.append(poly);
  const before = h('img', { alt: '원본 사진', draggable: 'false' }), after = h('img', { alt: '보정한 모습' });
  const info = h('p', { class: 'sub pick-info', 'aria-live': 'polite' }, '불러오는 중…');
  const move = (i, x, y) => {
    q[i] = [x, y].map((v) => Math.max(0, Math.min(1, v)));
    auto = false; place();
    clearTimeout(timer); timer = setTimeout(() => load(q), 250);
  };
  const handles = names.map((label, i) => h('button', { class: 'corner', type: 'button', hidden: true, 'aria-label': `${label} 모서리 (화살표로 옮기기)`,
    onpointerdown: (e) => { if (e.button) return; e.preventDefault(); e.currentTarget.focus(); e.currentTarget.setPointerCapture(e.pointerId); },
    onpointermove: (e) => {
      if (!e.currentTarget.hasPointerCapture(e.pointerId)) return;
      const b = stage.getBoundingClientRect();
      move(i, (e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height);
    },
    onkeydown: (e) => {
      const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (!d) return;
      e.preventDefault();
      const step = e.shiftKey ? 0.02 : 0.003;
      move(i, q[i][0] + d[0] * step, q[i][1] + d[1] * step);
    } }));
  const stage = h('div', { class: 'corner-stage' }, before, svg, handles);
  const apply = h('button', { class: 'btn primary', type: 'button', disabled: true, onclick: () => { clearTimeout(timer); f.corners = auto ? null : q; closeScrim(); done(); } }, '이대로 쓰기');
  const again = h('button', { class: 'btn ghost', type: 'button', onclick: () => { auto = true; load(null, true); } }, '자동으로 찾기');
  const all = h('button', { class: 'btn ghost', type: 'button', onclick: () => { auto = false; q = PHOTO_WHOLE.map((p) => [...p]); place(); clearTimeout(timer); load(q); } }, '사진 전체 쓰기');
  const box = h('div', { class: 'dialog pick-dialog corner-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': `${f.name} 모서리 고르기`, 'data-keep': '1' },
    h('h2', null, f.name), h('p', { class: 'sub' }, '네 점을 종이의 모서리로 끌어 맞추세요. 점을 고르고 화살표로 조금씩 옮길 수도 있습니다.'),
    h('div', { class: 'corner-two' }, h('figure', null, h('figcaption', null, '원본'), stage), h('figure', null, h('figcaption', null, '보정한 모습'), after)), info,
    h('div', { class: 'dialog-foot' }, again, all, h('span', { class: 'grow' }), h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), apply));
  function place() {
    poly.setAttribute('points', q.map((p) => p.join(',')).join(' '));
    handles.forEach((el, i) => { el.hidden = false; el.style.left = `${q[i][0] * 100}%`; el.style.top = `${q[i][1] * 100}%`; });
  }
  async function load(corners, find) {
    const mine = ++seq;
    clearTimeout(timer);
    apply.disabled = true;
    let r;
    try { r = await api('photo_look', { path: f.path, corners, crop: find || view.crop, mode: view.mode, turn: f.turn || 0 }); } catch (e) {
      if (mine !== seq || !box.isConnected) return;
      if (!q) { closeScrim(); toast(e.message); } else info.textContent = e.message;
      return;
    }
    if (mine !== seq || !box.isConnected) return;
    if (!before.src) before.src = r.before;
    after.src = r.after;
    if (!corners) { q = r.corners; if (find && r.found && !view.crop) auto = false; place(); }      // 펴기를 꺼 두었어도 여기서 찾은 것은 쓴다
    info.textContent = corners ? (isWhole(q) ? '사진 전체를 씁니다.' : '고른 모서리에 맞춰 폈습니다.') : r.found ? '종이의 모서리를 찾았습니다.' : '종이의 모서리를 찾지 못했습니다. 네 점을 직접 끌어 맞춰 주세요.';
    apply.disabled = false;
  }
  openScrim(box);
  load(f.corners || null);
}
