// SPDX-License-Identifier: AGPL-3.0-or-later
// PDF 도구의 'PDF 편집' 화면 (PC 전용). 쪽 그림을 그리고 저장하는 일은 PC 프로그램(worknote/editpdf.py)이 한다.
// 항목의 자리는 그것을 넣을 때 보이던 쪽에 대한 비율(0~1)이고, t 는 그때 쪽을 더 돌려 둔 각도다.
'use strict';

const EDIT_TOOLS = [
  ['pick', '고르기', '넣은 것을 눌러 고르고, 끌어 옮깁니다. Delete 로 뺍니다'],
  ['text', '글 넣기', '쪽을 누르면 그 자리에 글을 적습니다'],
  ['fix', '글 고치기', '있던 글줄을 누르면 고칠 수 있습니다. 다 지우면 그 글이 없어집니다. 글꼴은 맑은 고딕으로 바뀝니다'],
  ['mark', '형광펜', '끌어서 칠합니다'],
  ['pen', '펜', '끌어서 그립니다. 서명이나 체크 표시에 씁니다'],
  ['frame', '네모', '끌어서 테두리를 그립니다'],
  ['erase', '지우기', '끈 곳의 글과 그림을 희게 지웁니다. 저장한 파일에는 지운 글이 남지 않습니다'],
];
const EDIT_COLORS = [['#000000', '검정'], ['#d3212d', '빨강'], ['#1d4ed8', '파랑'], ['#178a5b', '초록'], ['#ffe14a', '노랑']];
const EDIT_PENS = [['1', '가늘게'], ['2.5', '보통'], ['5', '굵게']];

const editTouched = (f) => !!f.edit && JSON.stringify(f.edit.pages) !== f.edit.first;

function editPanel(panel) {
  const view = V.tools.edit;
  const options = { el: h('p', { class: 'sub', style: 'margin:14px 0 0' }, '스캔한 PDF 의 글은 그림이라 고칠 수 없습니다. 지우고 새로 적어 주세요. 개인정보를 빠짐없이 가리려면 ‘개인정보 가리기’를 쓰세요.') };
  const row = (f, draw) => {
    const r = f.result, busy = !!view.running;
    return docRow(f, {
      badge: 'PDF',
      status: f.status === '처리 중' ? f.message : f.status === '오류' ? f.error : f.status === '완료' ? [`‘${r.name}’ 으로 저장했습니다`, ...r.notes].join(' · ') : editTouched(f) ? '고친 것이 있습니다. 아직 저장하지 않았습니다' : f.status === '대기' ? '' : f.status,
      meta: [r ? `${r.pages}쪽 · ${size(r.size)}` : size(f.size)],
      actions: [
        f.locked ? h('button', { class: 'btn primary', type: 'button', disabled: busy, onclick: () => askPassword(f, () => { f.locked = false; openEditor(f, view); }, '열기', '암호는 저장하지 않습니다. 새로 만든 파일에는 암호가 걸리지 않습니다.') }, '암호 넣기')
          : h('button', { class: r ? 'btn' : 'btn primary', type: 'button', disabled: busy, onclick: () => openEditor(f, view) }, r || editTouched(f) ? '이어서 편집' : '편집하기'),
        r ? openBtn(r.output, '결과 열기') : null, r ? folderBtn(r.output) : null, removeBtn(view, f, draw)],
      details: null,
    });
  };
  docFrame('edit', panel, { options, buttons: { el: [], draw: () => {} }, row, summary: () => (view.files.length ? view.running ? '저장하는 중' : `파일 ${view.files.length}개` : ''),
    empty: [h('strong', null, '편집할 PDF 를 넣어 주세요'), '쪽의 차례를 바꾸고 돌리거나 빼고, 글·표시·도장을 넣습니다. 원본은 그대로 두고 같은 폴더에 ‘이름_편집’ 으로 저장합니다.'] });
}

async function openEditor(f, view) {
  if (!f.edit) {
    let r;
    try { r = await api('edit_open', { path: f.path, password: f.password || '' }); } catch (e) { toast(e.message); return; }
    if (r.locked) { Object.assign(f, { locked: true, status: '오류', error: r.locked }); view.redraw(); return; }
    const pages = r.pages.map(([w, ht], i) => ({ id: i + 1, from: i, w, h: ht, turn: 0, items: [] }));
    f.edit = { stamp: r.stamp, pages, images: {}, undo: [], first: JSON.stringify(pages), next: pages.length + 1, at: 0 };
    if (f.status === '오류') Object.assign(f, { status: '대기', error: '' });
    if (r.signed) toast('전자서명이 있는 PDF 입니다. 고쳐서 저장한 파일에서는 서명이 효력을 잃습니다', null, null, 7000);
  }
  if ($('.scrim')) return;                       // 기다리는 사이 다른 창이 열렸다
  const E = f.edit;
  let tool = 'pick', color = '#000000', textSize = '12', penWidth = '2.5', at = Math.min(E.at, E.pages.length - 1), picked = new Set([E.pages[at].id]), chosen = null, seq = 0;
  const pictures = new Map(), lineCache = new Map();
  const page = () => E.pages[at];
  const sized = (p) => (p.turn % 180 ? [p.h, p.w] : [p.w, p.h]);
  const remember = () => { E.undo.push(JSON.stringify(E.pages)); if (E.undo.length > 60) E.undo.shift(); };
  const ask = (name, p, extra) => api(name, { path: f.path, password: f.password || '', page: p.from, turn: p.turn, ...extra });
  const picture = (p, width) => {                // 같은 그림을 다시 그리지 않는다
    const key = `${p.from}|${p.turn}|${width}`;
    if (!pictures.has(key)) {
      if (pictures.size > 400) pictures.delete(pictures.keys().next().value);
      pictures.set(key, ask('edit_page', p, { width }).then((r) => r.image).catch((e) => { pictures.delete(key); throw e; }));
    }
    return pictures.get(key);
  };

  // ------------------------------------------------ 왼쪽: 쪽 목록
  const thumbs = h('div', { class: 'edit-thumbs', role: 'listbox', 'aria-label': '쪽 목록', 'aria-multiselectable': 'true' });
  const seen = new IntersectionObserver((all) => all.forEach((x) => {
    if (!x.isIntersecting) return;
    seen.unobserve(x.target);
    const p = E.pages.find((q) => String(q.id) === x.target.dataset.id), img = x.target.querySelector('img');
    if (p && img) picture(p, 180).then((src) => { img.src = src; }).catch(() => {});
  }), { root: thumbs, rootMargin: '300px' });
  let dragging = null;
  function drawThumbs() {
    const top = thumbs.scrollTop;
    seen.disconnect();
    fill(thumbs, ...E.pages.map((p, i) => {
      const [w, ht] = sized(p);
      const el = h('button', { class: 'edit-thumb', type: 'button', role: 'option', draggable: 'true', 'data-id': p.id, 'aria-selected': String(picked.has(p.id)), 'aria-current': i === at ? 'page' : null,
        'aria-label': `${i + 1}쪽${p.from == null ? ' (빈 쪽)' : ''}`,
        onclick: (e) => {
          if (e.shiftKey) { const [a, b] = [Math.min(at, i), Math.max(at, i)]; picked = new Set(E.pages.slice(a, b + 1).map((q) => q.id)); syncThumbs(); return; }
          if (e.ctrlKey || e.metaKey) { picked.has(p.id) && picked.size > 1 ? picked.delete(p.id) : picked.add(p.id); syncThumbs(); return; }
          show(i);
        },
        ondragstart: (e) => { if (!picked.has(p.id)) { picked = new Set([p.id]); syncThumbs(); } dragging = true; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', String(i + 1)); },
        ondragend: () => { dragging = null; },
        ondragover: (e) => { if (!dragging) return; e.preventDefault(); const b = el.getBoundingClientRect(), after = e.clientY > b.top + b.height / 2; el.classList.toggle('to-after', after); el.classList.toggle('to-before', !after); },
        ondragleave: () => el.classList.remove('to-after', 'to-before'),
        ondrop: (e) => { if (!dragging) return; e.preventDefault(); e.stopPropagation(); movePages(i + (el.classList.contains('to-after') ? 1 : 0)); } },
      h('span', { class: 'edit-paper', style: `aspect-ratio:${w}/${ht}` }, p.from == null ? null : h('img', { alt: '', draggable: 'false' })), h('small', null, `${i + 1}${p.items.length ? ' ·고침' : ''}`));
      if (p.from != null) seen.observe(el);
      return el;
    }));
    thumbs.scrollTop = top;
  }
  const syncThumbs = () => {
    [...thumbs.children].forEach((el, i) => { el.setAttribute('aria-selected', String(picked.has(E.pages[i].id))); if (i === at) el.setAttribute('aria-current', 'page'); else el.removeAttribute('aria-current'); });
    pageInfo.textContent = picked.size > 1 ? `${picked.size}쪽 고름` : `${at + 1} / ${E.pages.length}쪽`;
  };
  const pageInfo = h('span', { class: 'sub', 'aria-live': 'polite' });
  function movePages(to) {
    const mine = E.pages.filter((p) => picked.has(p.id)), ids = E.pages.map((p) => p.id).join();
    const rest = E.pages.filter((p) => !picked.has(p.id)), before = E.pages.slice(0, to).filter((p) => !picked.has(p.id)).length;
    const now = [...rest.slice(0, before), ...mine, ...rest.slice(before)];
    if (now.map((p) => p.id).join() === ids) { drawThumbs(); syncThumbs(); return; }
    const here = page().id;
    remember(); E.pages = now; at = now.findIndex((p) => p.id === here);
    drawThumbs(); syncThumbs(); drawUndo();
  }
  const shift = (d) => {
    const spots = E.pages.flatMap((p, i) => (picked.has(p.id) ? [i] : []));
    if (d < 0 ? spots[0] > 0 : spots.at(-1) < E.pages.length - 1) movePages(d < 0 ? spots[0] - 1 : spots.at(-1) + 2);
    thumbs.children[at]?.scrollIntoView({ block: 'nearest' });
  };
  const turn = () => { remember(); for (const p of E.pages) if (picked.has(p.id)) p.turn = (p.turn + 90) % 360; redraw(); };
  const drop = () => {
    if (picked.size >= E.pages.length) { toast('한 쪽은 남겨 주세요'); return; }
    remember();
    const next = E.pages.slice(at).find((p) => !picked.has(p.id)) || E.pages.findLast((p) => !picked.has(p.id));
    E.pages = E.pages.filter((p) => !picked.has(p.id));
    at = E.pages.indexOf(next); picked = new Set([next.id]); redraw();
  };
  const blank = () => {
    remember();
    const [w, ht] = sized(page());
    const p = { id: E.next++, from: null, w, h: ht, turn: 0, items: [] };
    E.pages.splice(at + 1, 0, p); at++; picked = new Set([p.id]); redraw();
    thumbs.children[at]?.scrollIntoView({ block: 'nearest' });
  };
  const small = (label, title, onclick) => h('button', { class: 'btn ghost', type: 'button', title, 'aria-label': title, onclick }, label);
  const side = h('div', { class: 'edit-side' }, h('div', { class: 'edit-side-bar' }, small('↑', '고른 쪽을 앞으로', () => shift(-1)), small('↓', '고른 쪽을 뒤로', () => shift(1)), small('↻', '고른 쪽을 오른쪽으로 90° 돌리기', turn), small('빼기', '고른 쪽 빼기', drop), small('빈 쪽', '이 쪽 다음에 빈 쪽 넣기', blank)), thumbs, pageInfo);

  // ------------------------------------------------ 가운데: 지금 쪽
  const paper = h('img', { class: 'edit-page', alt: '', draggable: 'false' });
  const layers = h('div', { class: 'edit-layers' }), found = h('div', { class: 'edit-layers' });
  const stage = h('div', { class: 'edit-stage' }, paper, layers, found);
  const desk = h('div', { class: 'edit-desk', onpointerdown: (e) => { if (e.target === desk) { choose(null); } } }, stage);
  const point = (e, t) => {                      // 화면의 자리를, t 만큼 돌렸을 때의 쪽에 대한 비율로
    const b = stage.getBoundingClientRect(), x = (e.clientX - b.left) / b.width, y = (e.clientY - b.top) / b.height;
    return { 0: [x, y], 90: [y, 1 - x], 180: [1 - x, 1 - y], 270: [1 - y, x] }[(page().turn - t + 360) % 360];
  };
  const inside = ([x, y]) => [Math.max(0, Math.min(1, x)), Math.max(0, Math.min(1, y))];
  const spanBox = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
  const place = (b) => `left:${b[0] * 100}%;top:${b[1] * 100}%;width:${(b[2] - b[0]) * 100}%;height:${(b[3] - b[1]) * 100}%`;
  const boundsOf = (i) => (i.type === 'pen' ? [Math.min(...i.points.map((p) => p[0])), Math.min(...i.points.map((p) => p[1])), Math.max(...i.points.map((p) => p[0])), Math.max(...i.points.map((p) => p[1]))] : i.box);
  const at_ = (t) => { const p = page(), side_ = (t - p.turn + 360) % 180; const [w, ht] = sized(p); return side_ ? [ht, w] : [w, ht]; };      // t 방향일 때의 쪽 크기 (pt)

  function fit() {                               // 쪽을 창에 맞춘다. 글자 크기는 --pt(1pt 의 화면 크기)로 따라간다
    const [w, ht] = sized(page()), k = Math.min(Math.max(280, desk.clientWidth - 40) / w, Math.max(1.05, 900 / w));
    stage.style.width = `${w * k}px`; stage.style.height = `${ht * k}px`;
    stage.style.setProperty('--pt', `${k}px`);
  }
  function layerOf(t) {
    let el = layers.querySelector(`[data-t="${t}"]`);
    if (!el) {
      const d = (page().turn - t + 360) % 360, [w, ht] = at_(t);
      el = h('div', { class: 'edit-layer', 'data-t': t, style: `width:calc(${w} * var(--pt));height:calc(${ht} * var(--pt));transform:translate(-50%,-50%) rotate(${d}deg)` });
      layers.append(el);
    }
    return el;
  }
  function drawItems() {
    fill(layers);
    page().items.forEach((i) => layerOf(i.t).append(...itemEl(i)));
    drawBar();
  }
  function itemEl(i) {
    const on = chosen === i.id, out = [], keys = { tabindex: '0', 'data-item': i.id, 'aria-label': i.type === 'text' ? `넣은 글: ${i.text.slice(0, 30)}` : `넣은 ${({ mark: '형광펜', frame: '네모', pen: '그림', erase: '지운 곳', image: '그림 파일' })[i.type]}` };
    if (i.type === 'text') {
      if (i.over) out.push(h('div', { class: 'edit-over', style: place(i.over) }));
      const el = h('div', { ...keys, class: `edit-item edit-text ${on ? 'on' : ''}`, spellcheck: 'false', style: `left:${i.x * 100}%;top:${i.y * 100}%;font-size:calc(${i.size} * var(--pt));color:${i.color}` });
      el.textContent = i.text;
      out.push(el);
    } else if (i.type === 'pen') {
      const NS = 'http://www.w3.org/2000/svg', svg = document.createElementNS(NS, 'svg'), line = document.createElementNS(NS, 'polyline'), [w, ht] = at_(i.t);
      svg.setAttribute('class', 'edit-ink'); svg.setAttribute('viewBox', `0 0 ${w} ${ht}`);
      for (const [k, v] of Object.entries({ points: i.points.map(([x, y]) => `${x * w},${y * ht}`).join(' '), fill: 'none', stroke: i.color, 'stroke-width': i.width, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' })) line.setAttribute(k, v);
      svg.append(line); out.push(svg, h('div', { ...keys, class: `edit-item edit-hit ${on ? 'on' : ''}`, style: place(boundsOf(i)) }));
    } else {
      const style = i.type === 'mark' ? `background:${i.color};opacity:.4` : i.type === 'frame' ? `border:calc(${i.width} * var(--pt)) solid ${i.color}` : '';
      out.push(h('div', { ...keys, class: `edit-item edit-${i.type} ${on ? 'on' : ''}`, style: place(i.box) }, i.type === 'image' ? h('img', { src: E.images[i.image], alt: '', draggable: 'false' }) : h('i', { style }), on ? h('span', { class: 'edit-grip', 'data-grip': '1' }) : null));
    }
    return out;
  }
  const itemOf = (id) => page().items.find((i) => String(i.id) === String(id));
  function choose(id) { if (chosen === id) return; chosen = id; drawItems(); }
  function redraw() {                            // 쪽이 바뀌었다
    drawThumbs(); show(at, true); drawUndo();
  }
  async function show(i, keep) {
    stopTyping();
    at = Math.max(0, Math.min(i, E.pages.length - 1)); E.at = at;
    if (!keep) picked = new Set([page().id]);
    if (!keep || !itemOf(chosen)) chosen = null;
    const p = page(), mine = ++seq;
    syncThumbs(); fit(); drawItems(); fill(found);
    paper.removeAttribute('src'); paper.hidden = p.from == null;
    if (tool === 'fix') showLines();
    if (p.from == null) return;
    try { const src = await picture(p, Math.round(Math.min(2000, stage.clientWidth * Math.min(2, devicePixelRatio || 1)) / 100) * 100); if (mine === seq) paper.src = src; } catch (e) { if (mine === seq) toast(e.message); }
  }
  async function showLines() {                   // 고칠 수 있는 글줄에 테두리를 두른다
    fill(found);
    const p = page(), mine = seq, key = `${p.from}|${p.turn}`;
    if (p.from == null) { help.textContent = '빈 쪽에는 고칠 글이 없습니다.'; return; }
    try { if (!lineCache.has(key)) lineCache.set(key, (await ask('edit_lines', p)).lines); } catch (e) { toast(e.message); return; }
    if (mine !== seq || tool !== 'fix' || page() !== p) return;
    const used = new Set(p.items.filter((i) => i.over && i.t === p.turn).map((i) => i.over.join()));
    const lines = lineCache.get(key).filter((l) => !used.has(l.over.join()));
    help.textContent = lines.length || used.size ? EDIT_TOOLS.find(([k]) => k === 'fix')[2] : '이 쪽에서 고칠 글을 찾지 못했습니다. 스캔한 쪽이면 지우고 새로 적어 주세요.';
    fill(found, ...lines.map((l) => h('button', { class: 'edit-line', type: 'button', style: place(l.over), 'aria-label': `고치기: ${l.text.slice(0, 40)}`, onclick: () => {
      remember();
      const i = add({ type: 'text', ...l });
      showLines(); typing(i, true);
    } })));
  }
  const add = (i) => { i = { id: E.next++, t: page().turn, ...i }; page().items.push(i); chosen = i.id; drawItems(); drawUndo(); return i; };

  // ------------------------------------------------ 글 적기
  let writing = null;
  function typing(i, saved) {                    // saved: 되돌리기에 쓸 앞 모습을 이미 적어 두었다
    stopTyping();
    if (!saved) remember();
    chosen = i.id; drawItems();
    const el = layers.querySelector(`[data-item="${i.id}"]`);
    writing = { i, el, was: i.text };
    el.contentEditable = 'plaintext-only';
    el.classList.add('typing');
    el.addEventListener('input', () => { i.text = el.innerText.replace(/\u00a0/g, ' ').replace(/\n$/, ''); });
    el.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape') { e.preventDefault(); stopTyping(); } });
    el.addEventListener('blur', () => { if (writing?.el === el) stopTyping(); });
    el.focus();
    getSelection().selectAllChildren(el); if (!i.over) getSelection().collapseToEnd();
  }
  function stopTyping() {
    if (!writing) return;
    const { i } = writing; writing = null;
    if (!i.text.trim() && !i.over) for (const p of E.pages) p.items = p.items.filter((x) => x !== i);      // 아무것도 적지 않았다. 고친 글이면 지운 것으로 둔다
    drawItems(); drawUndo(); markThumb();
  }
  const markThumb = () => { const el = thumbs.children[at]?.querySelector('small'); if (el) el.textContent = `${at + 1}${page().items.length ? ' ·고침' : ''}`; };

  // ------------------------------------------------ 그리기·옮기기
  let act = null;
  stage.addEventListener('pointerdown', (e) => {
    if (e.button || e.target.closest('.edit-line') || e.target.closest('.typing')) return;
    if (writing) { stopTyping(); if (tool === 'text') return; }
    const el = e.target.closest('.edit-item'), i = el && itemOf(el.dataset.item);
    e.preventDefault();
    if (i && (tool === 'pick' || tool === 'fix' || (tool === 'text' && i.type === 'text'))) {
      act = { kind: e.target.dataset.grip ? 'size' : 'move', i, from: point(e, i.t), was: JSON.stringify(i), before: JSON.stringify(E.pages), twice: chosen === i.id };
      if (chosen !== i.id) choose(i.id);
      layers.querySelector(`[data-item="${i.id}"]`)?.focus();
    } else if (tool === 'pick' || tool === 'fix') { choose(null); return; } else if (tool === 'text') {
      const [x, y] = inside(point(e, page().turn));
      remember();
      typing(add({ type: 'text', x, y: Math.max(0, y - Number(textSize) * 0.65 / at_(page().turn)[1]), size: Number(textSize), color, text: '' }), true);
      return;
    } else {
      const p = inside(point(e, page().turn));
      remember();
      const i2 = add(tool === 'pen' ? { type: 'pen', points: [p], color, width: Number(penWidth) } : { type: tool, box: [...p, ...p], color, width: Number(penWidth) });
      act = { kind: 'draw', i: i2, from: p };
    }
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener('pointermove', (e) => {
    if (!act) return;
    const { i } = act, raw = point(e, i.t);
    if (act.kind === 'draw') {
      const p = inside(raw);
      if (i.type === 'pen') { const l = i.points.at(-1); if (Math.hypot(p[0] - l[0], p[1] - l[1]) > 0.0015) i.points.push(p); } else i.box = spanBox(act.from, p);
    } else {
      const dx = raw[0] - act.from[0], dy = raw[1] - act.from[1], o = JSON.parse(act.was);
      if (!act.moved && Math.hypot(dx, dy) < 0.004) return;
      act.moved = true;
      if (act.kind === 'size') {
        const w = Math.max(0.01, o.box[2] - o.box[0] + dx), ht = i.type === 'image' ? w * (o.box[3] - o.box[1]) / (o.box[2] - o.box[0]) : Math.max(0.005, o.box[3] - o.box[1] + dy);
        i.box = [o.box[0], o.box[1], o.box[0] + w, o.box[1] + ht];
      } else nudge(i, o, dx, dy);
    }
    drawItems();
  });
  const nudge = (i, o, dx, dy) => { if (i.type === 'text') { i.x = o.x + dx; i.y = o.y + dy; } else if (i.type === 'pen') i.points = o.points.map(([x, y]) => [x + dx, y + dy]); else i.box = [o.box[0] + dx, o.box[1] + dy, o.box[2] + dx, o.box[3] + dy]; };
  const finish = () => {
    if (!act) return;
    const a = act; act = null;
    if (a.kind === 'draw') {
      const [w, ht] = at_(a.i.t), b = boundsOf(a.i);
      if (a.i.type !== 'pen' && ((b[2] - b[0]) * w < 3 || (b[3] - b[1]) * ht < 3)) { page().items = page().items.filter((x) => x !== a.i); E.undo.pop(); }      // 끌지 않고 누르기만 했다
      chosen = null; drawItems();
    } else if (a.moved) E.undo.push(a.before); else if (a.i.type === 'text' && (a.twice || tool !== 'pick')) typing(a.i);
    drawUndo(); markThumb();
  };
  stage.addEventListener('pointerup', finish);
  stage.addEventListener('pointercancel', finish);

  // ------------------------------------------------ 위: 도구
  const bar = h('div', { class: 'chips', role: 'radiogroup', 'aria-label': '도구' }), extra = h('div', { class: 'chips edit-extra' }), help = h('p', { class: 'sub edit-help', 'aria-live': 'polite' });
  const setTool = (key) => {
    stopTyping(); tool = key; chosen = null;
    if (key === 'mark') color = '#ffe14a'; else if (color === '#ffe14a') color = '#000000';
    help.textContent = EDIT_TOOLS.find(([k]) => k === key)[2];
    stage.dataset.tool = key; drawTools(); drawItems(); fill(found);
    if (key === 'fix') showLines();
  };
  const drawTools = () => {
    const had = bar.contains(document.activeElement);
    fill(bar, ...EDIT_TOOLS.map(([key, label, hint]) => h('button', { class: 'chip', type: 'button', role: 'radio', title: hint, 'aria-checked': String(tool === key), 'aria-pressed': String(tool === key), onclick: () => setTool(key) }, label)),
      h('button', { class: 'chip', type: 'button', title: '도장·서명 같은 그림 파일을 이 쪽에 넣습니다', onclick: () => file.click() }, '도장·그림 넣기'));
    if (had) bar.querySelector('[aria-checked="true"]')?.focus();
  };
  const change = (key, value) => { const i = itemOf(chosen); if (!i || i[key] === value) return; remember(); i[key] = value; drawItems(); drawUndo(); };
  let barKey = null;
  function drawBar() {                           // 고른 것이나 도구에 맞는 색·크기
    const i = itemOf(chosen), kind = i?.type || tool, now = i?.color || color, width = String(i?.width || penWidth), big = String(i?.size || textSize);
    const key = [i?.id, kind, now, width, i ? '' : big].join();
    if (key === barKey) return;
    barKey = key;
    fill(extra,
      ['text', 'mark', 'pen', 'frame'].includes(kind) ? EDIT_COLORS.map(([c, name]) => h('button', { class: 'edit-color', type: 'button', style: `background:${c}`, title: name, 'aria-label': `색: ${name}`, 'aria-pressed': String(now === c), onclick: () => { if (i) change('color', c); else { color = c; drawBar(); } } })) : null,
      kind === 'text' ? h('label', { class: 'mb-box' }, h('input', { class: 'input mb', type: 'number', min: 4, max: 200, step: 0.5, value: big, 'aria-label': '글자 크기', onchange: (e) => { const v = Math.max(4, Math.min(200, Number(e.target.value) || 12)); e.target.value = v; if (i) change('size', v); textSize = String(v); } }), 'pt') : null,
      ['pen', 'frame'].includes(kind) ? EDIT_PENS.map(([w, name]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(width === w), onclick: () => { if (i) change('width', Number(w)); else { penWidth = w; drawBar(); } } }, name)) : null,
      i?.type === 'image' ? h('button', { class: 'chip', type: 'button', title: '도장의 흰 종이 바탕을 비치게 합니다', onclick: () => clearPaper(i) }, '흰 바탕 빼기') : null,
      i?.type === 'text' ? h('button', { class: 'chip', type: 'button', onclick: () => typing(i) }, '글 고치기') : null,
      i ? h('button', { class: 'chip', type: 'button', onclick: remove }, i.over ? '원래대로' : '빼기') : null);
  }
  function remove() {
    if (!itemOf(chosen)) return;
    remember(); page().items = page().items.filter((i) => i.id !== chosen); chosen = null;
    drawItems(); drawUndo(); markThumb(); if (tool === 'fix') showLines();
    box.focus();
  }
  const undoBtn = h('button', { class: 'btn ghost', type: 'button', title: 'Ctrl+Z', onclick: () => undo() }, '되돌리기');
  const drawUndo = () => { undoBtn.disabled = !E.undo.length; };
  function undo() {
    stopTyping();
    if (!E.undo.length) return;
    const here = page().id;
    E.pages = JSON.parse(E.undo.pop());
    const i = E.pages.findIndex((p) => p.id === here);
    at = i < 0 ? Math.min(at, E.pages.length - 1) : i;
    picked = new Set([page().id]); chosen = null; redraw();
  }

  // ------------------------------------------------ 도장·그림
  const canvasOf = (img, max) => { const k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement('canvas'); c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k)); c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); return c; };
  const load = (src) => new Promise((ok, no) => { const img = new Image(); img.onload = () => ok(img); img.onerror = () => no(new Error('그림을 읽을 수 없습니다. JPG 나 PNG 로 넣어 주세요')); img.src = src; });
  const file = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/bmp,image/webp,image/gif', hidden: true, onchange: async () => {
    const picked_ = file.files[0]; file.value = '';
    if (!picked_) return;
    try {
      const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error('그림을 읽을 수 없습니다')); r.readAsDataURL(picked_); });      // 창의 보안 설정(CSP)이 blob: 그림을 막는다
      const c = canvasOf(await load(url), 1600), key = `i${E.next++}`, [w, ht] = at_(page().turn);
      E.images[key] = /jpe?g$/i.test(picked_.type) ? c.toDataURL('image/jpeg', 0.9) : c.toDataURL('image/png');
      const k = Math.min(0.25, 0.4 * ht * c.width / c.height / w), tall = k * w * c.height / c.width / ht;
      setTool('pick'); remember();
      add({ type: 'image', image: key, box: [0.5 - k / 2, 0.5 - tall / 2, 0.5 + k / 2, 0.5 + tall / 2] }); markThumb();
      help.textContent = '끌어서 옮기고, 오른쪽 아래 점을 끌어 크기를 바꿉니다. 종이에 찍은 도장이면 ‘흰 바탕 빼기’를 누르세요.';
    } catch (e) { toast(e.message); }
  } });
  async function clearPaper(i) {
    const c = canvasOf(await load(E.images[i.image]), 1600), g = c.getContext('2d'), d = g.getImageData(0, 0, c.width, c.height), a = d.data;
    for (let n = 0; n < a.length; n += 4) {      // 가장 어두운 색이 종이처럼 밝을수록 비치게. 색 도장은 한 색이 어두우므로 남는다
      const low = Math.min(a[n], a[n + 1], a[n + 2]);
      if (low > 150) a[n + 3] = Math.min(a[n + 3], Math.max(0, Math.round((225 - low) * 255 / 75)));
    }
    g.putImageData(d, 0, 0);
    const key = `i${E.next++}`;
    E.images[key] = c.toDataURL('image/png'); change('image', key);
  }

  // ------------------------------------------------ 저장·닫기
  function save() {
    stopTyping();
    if (!editTouched(f)) { toast('아직 고친 것이 없습니다'); return; }
    if (docRunning()) { toast('다른 문서를 처리하고 있습니다. 끝난 뒤 저장해 주세요'); return; }
    const used = new Set(E.pages.flatMap((p) => p.items.map((i) => i.image).filter(Boolean)));
    const pages = E.pages.map((p) => ({ from: p.from, turn: p.turn, w: p.w, h: p.h, items: p.items }));
    closeScrim();
    runDocJob(view, 'edit', { stamp: E.stamp, pages, images: Object.fromEntries(Object.entries(E.images).filter(([k]) => used.has(k))) }, (r) => {
      const i = r.items[0];
      toast(i.status === '완료' ? `‘${i.result.name}’ 으로 저장했습니다` : i.status === '취소됨' ? '멈췄습니다. 원본은 그대로입니다' : '저장하지 못했습니다. 고친 것은 그대로 있습니다', null, null, i.status === '오류' ? 7000 : 0);
    }, [f]);
  }
  const close = () => { stopTyping(); closeScrim(); if (editTouched(f)) toast('고친 것은 목록에서 빼거나 프로그램을 끄기 전까지 남아 있습니다'); };
  const box = h('div', { class: 'dialog edit-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': `${f.name} 편집`, 'data-keep': '1', tabindex: '-1', onkeydown: (e) => {
    if (e.target.closest('input')) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); undo(); return; }
    const i = itemOf(chosen), d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (e.key === 'Escape' && (i || act)) { e.stopPropagation(); choose(null); return; }
    if (e.key === 'Escape') { e.stopPropagation(); close(); return; }
    if (e.key === 'Delete' || e.key === 'Backspace') { if (i) { e.preventDefault(); remove(); } else if (e.key === 'Delete' && thumbs.contains(e.target)) { e.preventDefault(); drop(); thumbs.children[at]?.focus(); } return; }
    if (i && d && !thumbs.contains(e.target)) {
      e.preventDefault(); remember();
      const k = e.shiftKey ? 0.02 : 0.002, r = (page().turn - i.t + 360) % 360, [x, y] = { 0: d, 90: [d[1], -d[0]], 180: [-d[0], -d[1]], 270: [-d[1], d[0]] }[r];
      nudge(i, JSON.parse(JSON.stringify(i)), x * k, y * k); drawItems(); drawUndo();
      layers.querySelector(`[data-item="${i.id}"]`)?.focus();
    } else if (i?.type === 'text' && e.key === 'Enter' && e.target.closest('.edit-item')) { e.preventDefault(); typing(i); } else if (d && d[1] && thumbs.contains(e.target)) { e.preventDefault(); show(at + d[1]); thumbs.children[at]?.focus(); }
  } },
  h('div', { class: 'edit-top' }, h('h2', { title: f.path }, f.name), h('span', { class: 'grow' }), undoBtn, h('button', { class: 'btn', type: 'button', onclick: close }, '닫기'), h('button', { class: 'btn primary', type: 'button', onclick: save }, '새 파일로 저장')),
  h('div', { class: 'edit-bar' }, bar, extra, file), help, h('div', { class: 'edit-body' }, side, desk));
  openScrim(box);
  setTool('pick'); redraw();
  thumbs.children[at]?.scrollIntoView({ block: 'center' });
  box.focus();
  const wide = new ResizeObserver(() => { if (!box.isConnected) { wide.disconnect(); seen.disconnect(); return; } fit(); });
  wide.observe(desk);
}
