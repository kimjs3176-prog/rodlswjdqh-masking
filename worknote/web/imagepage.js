// SPDX-License-Identifier: AGPL-3.0-or-later
// 이미지 편집 화면 (PC 전용). 자르기·보정·저장은 PC 프로그램(worknote/imageedit.py)이 하고, 글·선·도장은 여기서 그린다.
// 고친 차례를 steps 로 쌓는다. 아직 옮길 수 있는 글·선은 items 에 두었다가, 그림의 모양이 바뀌거나 저장할 때 한 장으로 그려 steps 에 얹는다.
'use strict';

const IMAGE_TOOLS = [
  ['pick', '고르기', '넣은 것을 눌러 고르고 끌어 옮깁니다. Delete 로 뺍니다'],
  ['crop', '자르기', '남길 곳을 끌어서 고르고 ‘적용’을 누릅니다'],
  ['flat', '반듯하게 펴기', '네 점을 종이나 간판의 모서리로 끌어 맞추고 ‘적용’을 누릅니다. 접었던 종이면 접은 모양을 고르세요'],
  ['text', '글 넣기', '그림을 누르면 그 자리에 글을 적습니다'],
  ['mark', '형광펜', '끌어서 칠합니다'],
  ['pen', '펜', '끌어서 그립니다'],
  ['arrow', '화살표', '가리킬 곳까지 끕니다'],
  ['frame', '네모', '끌어서 테두리를 그립니다'],
  ['fill', '가리기', '끈 곳을 고른 색으로 덮습니다. 저장한 파일에서는 되살릴 수 없습니다'],
  ['mosaic', '모자이크', '끈 곳을 흐립니다. 번호처럼 짧은 글은 짐작할 수 있으니 ‘가리기’로 덮으세요'],
];
const IMAGE_COLORS = [['#000000', '검정'], ['#ffffff', '하양'], ['#d3212d', '빨강'], ['#1d4ed8', '파랑'], ['#178a5b', '초록'], ['#ffe14a', '노랑']];
const IMAGE_RATIOS = [[0, '자유'], [1, '1:1'], [4 / 3, '4:3'], [3 / 4, '3:4'], [16 / 9, '16:9'], [210 / 297, 'A4'], [35 / 45, '증명사진']];
const IMAGE_FOLDS = [[1, 1, '안 접힘'], [2, 1, '반 접기'], [3, 1, '3단'], [4, 1, '4단'], [2, 2, '십자'], [4, 2, '8면']];      // [줄, 칸]
const IMAGE_TONES = [['light', '밝기'], ['contrast', '대비'], ['color', '색'], ['sharp', '선명']];
const IMAGE_FONT = '"Malgun Gothic", "Pretendard", sans-serif';
const imageTouched = (f) => !!f.image && !f.image.saved && !!(f.image.steps.length || f.image.items.length);

function imagePanel(panel) {
  const view = V.tools.image;
  const row = (f, draw) => {
    const r = f.result;
    return docRow(f, {
      badge: extOf(f.name).slice(0, 4).toUpperCase(),
      status: f.status === '오류' ? f.error : imageTouched(f) ? '고친 것이 있습니다. 아직 저장하지 않았습니다' : r ? `‘${r.name}’ 으로 저장했습니다` : '',
      meta: [r ? `${r.width}×${r.height} · ${size(r.size)}` : size(f.size)],
      actions: [h('button', { class: r ? 'btn' : 'btn primary', type: 'button', onclick: () => openImage(f, view) }, r || imageTouched(f) ? '이어서 편집' : '편집하기'),
        r ? openBtn(r.output, '결과 열기') : null, r ? folderBtn(r.output) : null, removeBtn(view, f, draw)],
      details: null,
    });
  };
  docFrame('image', panel, { options: { el: [] }, buttons: { el: [], draw: () => {} }, row, summary: () => (view.files.length ? `그림 ${view.files.length}개` : ''),
    empty: [h('strong', null, '편집할 사진이나 그림을 넣어 주세요'), '원본은 그대로 두고 같은 폴더에 ‘이름_편집’ 으로 저장합니다. 문서를 찍은 사진 여러 장을 한꺼번에 보정하려면 ‘사진을 스캔본으로’를 쓰세요.'] });
}

// 넣은 것들을 그린다. 화면과 저장이 같은 함수를 쓴다. 굵기와 글자 크기는 긴 변을 1000 으로 본 값이다
function paintItems(g, w, ht, items, pictures, skip) {
  const L = Math.max(w, ht) / 1000;
  for (const i of items) {
    if (i === skip) continue;
    g.save();
    g.lineJoin = g.lineCap = 'round'; g.strokeStyle = g.fillStyle = i.color || '#000'; g.lineWidth = (i.width || 1) * L;
    if (i.type === 'text') {
      g.font = `${i.size * L}px ${IMAGE_FONT}`; g.textBaseline = 'alphabetic';
      const m = g.measureText('가'), up = m.fontBoundingBoxAscent, line = i.size * L * 1.3, top = (line - up - m.fontBoundingBoxDescent) / 2 + up;
      i.text.split('\n').forEach((t, n) => g.fillText(t, i.x * w, i.y * ht + n * line + top));
    } else if (i.type === 'pen' || i.type === 'arrow') {
      const p = i.points.map(([x, y]) => [x * w, y * ht]);
      g.beginPath(); p.forEach(([x, y], n) => (n ? g.lineTo(x, y) : g.moveTo(x, y))); if (p.length === 1) g.lineTo(p[0][0] + 0.1, p[0][1]);
      if (i.type === 'arrow') {
        const [a, b] = [p[0], p.at(-1)], t = Math.atan2(b[1] - a[1], b[0] - a[0]), head = Math.min(Math.hypot(b[0] - a[0], b[1] - a[1]) * 0.6, (10 + i.width * 3) * L);
        for (const d of [-0.5, 0.5]) { g.moveTo(...b); g.lineTo(b[0] - head * Math.cos(t + d), b[1] - head * Math.sin(t + d)); }
      }
      g.stroke();
    } else {
      const [x, y, r, s] = [i.box[0] * w, i.box[1] * ht, (i.box[2] - i.box[0]) * w, (i.box[3] - i.box[1]) * ht];
      if (i.type === 'mark') g.globalAlpha = 0.4;
      if (i.type === 'frame') { g.lineJoin = 'miter'; g.strokeRect(x, y, r, s); } else if (i.type === 'image') { const pic = pictures.get(i.image); if (pic) g.drawImage(pic, x, y, r, s); } else g.fillRect(x, y, r, s);
    }
    g.restore();
  }
}

async function openImage(f, view) {
  let first;
  if (!f.image) {
    try { first = await api('image_open', { path: f.path }); } catch (e) { Object.assign(f, { status: '오류', error: e.message }); view.redraw(); toast(e.message); return; }
    f.image = { stamp: first.stamp, steps: [], items: [], images: {}, undo: [], next: 1, saved: false, shot: first };
    Object.assign(f, { status: '대기', error: '' });
  }
  if ($('.scrim')) return;                       // 기다리는 사이 다른 창이 열렸다
  const E = f.image, pictures = new Map();
  let tool = 'pick', color = '#d3212d', textSize = 32, width = 5, ratio = 0, chosen = null, zoom = 1, seq = 0, timer = 0, act = null, typing = null, area = null, corners = null, held = '', saving = false, touchedCorners = false, foldKind = 0, across = false, even = true, crease = true, loose = new Set();

  // ------------------------------------------------ 고친 것 쌓기
  const remember = (key = '') => {               // 같은 막대를 끄는 동안은 한 번만 적어 둔다
    if (key && key === held) return;
    held = key; E.saved = false;
    E.undo.push(JSON.stringify([E.steps, E.items])); if (E.undo.length > 80) E.undo.shift();
  };
  const itemOf = (id) => E.items.find((i) => i.id === id);
  const sheet = () => {                          // 넣은 것들을 비치는 그림 한 장으로
    const k = Math.min(1, 4000 / Math.max(E.shot.width, E.shot.height)), c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(E.shot.width * k)); c.height = Math.max(1, Math.round(E.shot.height * k));
    paintItems(c.getContext('2d'), c.width, c.height, E.items, pictures);
    return c.toDataURL('image/png');
  };
  const bake = () => {                           // 그림의 모양이 바뀌기 전에 넣은 것들을 그림에 얹는다
    if (!E.items.length) return;
    const key = `o${E.next++}`;
    E.images[key] = sheet(); E.steps.push({ op: 'overlay', image: key }); E.items = []; chosen = null;
  };
  const step = (s, shape = true) => { stopTyping(); remember(); if (shape) bake(); E.steps.push(s); refresh(); };
  const turn = (angle) => {
    stopTyping(); remember(); bake();
    const last = E.steps.at(-1);
    if (last?.op === 'turn') { E.steps.pop(); angle = (last.angle + angle) % 360; }
    if (angle) E.steps.push({ op: 'turn', angle });
    refresh();
  };
  const set = (op, value, key, late) => {        // 막대와 보정: 있던 단계를 고치고, 처음 값으로 돌아오면 뺀다
    stopTyping(); remember(key);
    let at = op === 'tilt' ? (E.steps.at(-1)?.op === op ? E.steps.length - 1 : -1) : E.steps.findIndex((s) => s.op === op);
    if (at < 0) { if (op === 'tilt') bake(); at = E.steps.length; }
    E.steps.splice(at, 1, ...(value ? [{ op, ...value }] : []));
    refresh(late);
  };
  const toneNow = () => E.steps.find((s) => s.op === 'tone') || {}, tiltNow = () => (E.steps.at(-1)?.op === 'tilt' ? E.steps.at(-1).angle : 0), scanNow = () => E.steps.find((s) => s.op === 'scan')?.mode || '';
  const used = (steps) => Object.fromEntries(steps.filter((s) => s.op === 'overlay').map((s) => [s.image, E.images[s.image]]));
  function refresh(late) {
    drawSide(); draw(); undoBtn.disabled = !E.undo.length;
    const mine = ++seq;
    clearTimeout(timer);
    stage.setAttribute('aria-busy', 'true');
    timer = setTimeout(async () => {
      try {
        const r = await api('image_look', { path: f.path, steps: E.steps, images: used(E.steps) });
        if (mine !== seq || !box.isConnected) return;
        E.shot = r; shown();
      } catch (e) { if (mine === seq && box.isConnected) toast(e.message); }
      if (mine === seq) stage.removeAttribute('aria-busy');
    }, late ? 120 : 0);
  }

  // ------------------------------------------------ 그림
  const photo = h('img', { alt: '', draggable: 'false' }), canvas = h('canvas', { 'aria-hidden': 'true' });
  const stage = h('div', { class: 'image-stage', tabindex: '0', role: 'application', 'aria-label': '그림. 고른 것은 화살표로 옮기고 Delete 로 뺍니다' }, photo, canvas);
  const desk = h('div', { class: 'image-desk', onwheel: (e) => { if (!e.ctrlKey) return; e.preventDefault(); setZoom(zoom * (e.deltaY < 0 ? 1.2 : 1 / 1.2)); } }, stage);
  const info = h('span', { class: 'sub' });
  function shown() { photo.src = E.shot.image; fit(); }
  function fit() {
    const w = Math.max(120, desk.clientWidth - 36), ht = Math.max(120, desk.clientHeight - 36), k = Math.min(w, ht / E.shot.ratio, Math.max(E.shot.width, 240)) * zoom;
    stage.style.width = `${k}px`; stage.style.height = `${k * E.shot.ratio}px`;
    const dense = Math.min(2, devicePixelRatio || 1, 6000 / Math.max(k, k * E.shot.ratio));
    canvas.width = Math.round(k * dense); canvas.height = Math.round(k * E.shot.ratio * dense);
    info.textContent = `${E.shot.width}×${E.shot.height} · ${Math.round(k / E.shot.width * 100)}%`;
    placeType(); draw();
  }
  const setZoom = (z) => { zoom = Math.max(0.25, Math.min(8, z)); fit(); };
  const boundsOf = (i) => {
    const w = canvas.width, ht = canvas.height, L = Math.max(w, ht) / 1000;
    if (i.type === 'text') { const g = canvas.getContext('2d'); g.save(); g.font = `${i.size * L}px ${IMAGE_FONT}`; const rows = i.text.split('\n'), wide = Math.max(...rows.map((t) => g.measureText(t).width)); g.restore(); return [i.x, i.y, i.x + wide / w, i.y + rows.length * i.size * L * 1.3 / ht]; }
    if (i.points) { const xs = i.points.map((p) => p[0]), ys = i.points.map((p) => p[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; }
    return i.box;
  };
  const px = (n) => n * canvas.width / Math.max(1, stage.clientWidth);
  function draw() {
    const g = canvas.getContext('2d'), w = canvas.width, ht = canvas.height;
    g.clearRect(0, 0, w, ht);
    paintItems(g, w, ht, E.items, pictures, typing?.i);
    const dot = (x, y) => { g.beginPath(); g.arc(x * w, y * ht, px(7), 0, 7); g.fillStyle = '#fff'; g.fill(); g.lineWidth = px(2); g.strokeStyle = '#1d4ed8'; g.stroke(); };
    const i = itemOf(chosen);
    if (i && i !== typing?.i) {
      const b = boundsOf(i), pad = px(4);
      g.setLineDash([px(5), px(4)]); g.lineWidth = px(1.5); g.strokeStyle = '#1d4ed8'; g.strokeRect(b[0] * w - pad, b[1] * ht - pad, (b[2] - b[0]) * w + pad * 2, (b[3] - b[1]) * ht + pad * 2); g.setLineDash([]);
      if (i.box) dot(b[2], b[3]);
    }
    if (tool === 'crop' && area) {
      const [x, y, r, s] = [area[0] * w, area[1] * ht, (area[2] - area[0]) * w, (area[3] - area[1]) * ht];
      g.fillStyle = 'rgb(0 0 0 / .5)'; g.beginPath(); g.rect(0, 0, w, ht); g.rect(x, y, r, s); g.fill('evenodd');
      g.lineWidth = px(1); g.strokeStyle = 'rgb(255 255 255 / .6)'; g.beginPath();
      for (const n of [1, 2]) { g.moveTo(x + r * n / 3, y); g.lineTo(x + r * n / 3, y + s); g.moveTo(x, y + s * n / 3); g.lineTo(x + r, y + s * n / 3); }
      g.stroke(); g.lineWidth = px(2); g.strokeStyle = '#fff'; g.strokeRect(x, y, r, s);
      for (const [a, b] of [[0, 1], [2, 1], [2, 3], [0, 3]]) dot(area[a], area[b]);
    }
    if (tool === 'flat' && corners) {
      const [rows, cols] = fold(), n = cols + 1, rim = [];
      for (let c = 0; c < cols; c++) rim.push(c);
      for (let r = 0; r < rows; r++) rim.push(r * n + cols);
      for (let c = cols; c > 0; c--) rim.push(rows * n + c);
      for (let r = rows; r > 0; r--) rim.push(r * n);
      const path = (list) => list.forEach((k, m) => { const [x, y] = corners[k]; if (m) g.lineTo(x * w, y * ht); else g.moveTo(x * w, y * ht); });
      g.beginPath(); path(rim); g.closePath();
      g.fillStyle = 'rgb(37 99 235 / .14)'; g.fill(); g.lineWidth = px(2); g.strokeStyle = '#1d4ed8'; g.stroke();
      if (corners.length > 4) {                  // 접힌 선
        g.beginPath(); g.setLineDash([px(6), px(4)]);
        for (let r = 1; r < rows; r++) path([...Array(n).keys()].map((c) => r * n + c));
        for (let c = 1; c < cols; c++) path([...Array(rows + 1).keys()].map((r) => r * n + c));
        g.stroke(); g.setLineDash([]);
      }
      corners.forEach(([x, y]) => dot(x, y));
    }
  }

  // ------------------------------------------------ 끌기
  const point = (e) => { const b = stage.getBoundingClientRect(); return [(e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height]; };
  const inside = (p) => p.map((v) => Math.max(0, Math.min(1, v)));
  const near = (p, q, d = 14) => Math.hypot((p[0] - q[0]) * stage.clientWidth, (p[1] - q[1]) * stage.clientHeight) < d;
  const hit = (p) => E.items.findLast((i) => { const b = boundsOf(i), x = 7 / stage.clientWidth, y = 7 / stage.clientHeight; return p[0] > b[0] - x && p[0] < b[2] + x && p[1] > b[1] - y && p[1] < b[3] + y; });
  const add = (i) => { i = { id: E.next++, ...i }; E.items.push(i); chosen = i.id; undoBtn.disabled = false; drawBar(); draw(); return i; };
  const spanBox = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
  const ruled = (a, b) => {                      // 고른 비율에 맞춘 네모. a 는 붙박이 귀퉁이
    if (!ratio) return spanBox(a, b);
    const k = ratio * E.shot.ratio, sx = b[0] < a[0] ? -1 : 1, sy = b[1] < a[1] ? -1 : 1;      // 가로 비율 = 세로 비율 × k
    const w = Math.min(Math.max(Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]) * k), sx > 0 ? 1 - a[0] : a[0], (sy > 0 ? 1 - a[1] : a[1]) * k);
    return spanBox(a, [a[0] + sx * w, a[1] + sy * w / k]);
  };
  const wholeArea = () => { if (!ratio) return [0, 0, 1, 1]; const k = ratio * E.shot.ratio, w = Math.min(1, k), t = w / k; return [(1 - w) / 2, (1 - t) / 2, (1 + w) / 2, (1 + t) / 2]; };
  stage.addEventListener('pointerdown', (e) => {
    if (e.button || e.target.closest('.image-type')) return;
    e.preventDefault();
    if (typing) { stopTyping(); if (tool === 'text') return; }
    stage.focus({ preventScroll: true });
    const p = inside(point(e));
    if (tool === 'crop') {
      const spots = [[0, 1], [2, 1], [2, 3], [0, 3]], n = spots.findIndex(([a, b]) => near(p, [area[a], area[b]], 18));
      if (n >= 0) act = { kind: 'area', from: [area[spots[(n + 2) % 4][0]], area[spots[(n + 2) % 4][1]]] };
      else if (area[2] - area[0] < 0.999 || area[3] - area[1] < 0.999 ? p[0] > area[0] && p[0] < area[2] && p[1] > area[1] && p[1] < area[3] : false) act = { kind: 'slide', from: p, was: [...area] };
      else act = { kind: 'area', from: p, was: [...area] };
    } else if (tool === 'flat') {
      const n = corners.reduce((best, q, i) => (Math.hypot(q[0] - p[0], q[1] - p[1]) < Math.hypot(corners[best][0] - p[0], corners[best][1] - p[1]) ? i : best), 0);
      act = { kind: 'corner', n, off: near(p, corners[n], 24) ? [corners[n][0] - p[0], corners[n][1] - p[1]] : [0, 0] };
    } else {
      const now = itemOf(chosen), grip = now?.box && near(p, [now.box[2], now.box[3]]), i = grip ? now : hit(p);
      if (i && (tool === 'pick' || (tool === 'text' && i.type === 'text'))) {
        act = { kind: grip ? 'size' : 'move', i, from: p, was: JSON.parse(JSON.stringify(i)), before: JSON.stringify([E.steps, E.items]), again: chosen === i.id };
        chosen = i.id; drawBar(); draw();
      } else if (tool === 'pick') { chosen = null; drawBar(); draw(); return; } else if (tool === 'text') {
        remember();
        type(add({ type: 'text', x: p[0], y: Math.max(0, p[1] - textSize * 0.65 * Math.max(1, 1 / E.shot.ratio) / 1000), size: textSize, color, text: '' }));
        return;
      } else {
        remember();
        const i2 = add(tool === 'pen' || tool === 'arrow' ? { type: tool, points: [p], color, width } : { type: tool === 'mosaic' ? 'fill' : tool, box: [...p, ...p], color: tool === 'mosaic' ? 'rgb(120 120 120 / .55)' : color, width });
        act = { kind: 'draw', i: i2, from: p };
      }
    }
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener('pointermove', (e) => {
    if (!act) return;
    const raw = point(e), p = inside(raw), { i } = act;
    if (act.kind === 'area') { if (act.moved || !near(p, act.from, 4)) { act.moved = true; area = ruled(act.from, p); } } else if (act.kind === 'slide') {
      const [w, ht] = [act.was[2] - act.was[0], act.was[3] - act.was[1]], x = Math.max(0, Math.min(1 - w, act.was[0] + p[0] - act.from[0])), y = Math.max(0, Math.min(1 - ht, act.was[1] + p[1] - act.from[1]));
      area = [x, y, x + w, y + ht];
    } else if (act.kind === 'corner') { corners[act.n] = inside([raw[0] + act.off[0], raw[1] + act.off[1]]); touchedCorners = true; loose.delete(act.n); follow(); } else if (act.kind === 'draw') {
      if (i.type === 'pen') { if (!near(p, i.points.at(-1), 1.5)) i.points.push(p); } else if (i.type === 'arrow') i.points = [act.from, p]; else i.box = spanBox(act.from, p);
    } else {
      if (!act.moved && near(p, act.from, 3)) return;
      act.moved = true;
      const [dx, dy] = [raw[0] - act.from[0], raw[1] - act.from[1]], o = act.was;
      if (act.kind === 'size') {
        const w = Math.max(0.01, o.box[2] - o.box[0] + dx), ht = i.type === 'image' ? w * (o.box[3] - o.box[1]) / (o.box[2] - o.box[0]) : Math.max(0.005, o.box[3] - o.box[1] + dy);
        i.box = [o.box[0], o.box[1], o.box[0] + w, o.box[1] + ht];
      } else nudge(i, o, dx, dy);
    }
    draw();
  });
  const nudge = (i, o, dx, dy) => { if (i.type === 'text') { i.x = o.x + dx; i.y = o.y + dy; } else if (i.points) i.points = o.points.map(([x, y]) => [x + dx, y + dy]); else i.box = [o.box[0] + dx, o.box[1] + dy, o.box[2] + dx, o.box[3] + dy]; };
  const finish = () => {
    if (!act) return;
    const a = act; act = null;
    if (a.kind === 'area') { if ((area[2] - area[0]) * stage.clientWidth < 6 || (area[3] - area[1]) * stage.clientHeight < 6) area = a.was || wholeArea(); drawBar(); } else if (a.kind === 'draw') {
      const b = boundsOf(a.i), tiny = a.i.box ? (b[2] - b[0]) * stage.clientWidth < 4 || (b[3] - b[1]) * stage.clientHeight < 4 : a.i.type === 'arrow' && near(a.i.points[0], a.i.points.at(-1), 6);
      chosen = null;
      if (tiny || tool === 'mosaic') E.items = E.items.filter((x) => x !== a.i);
      if (tiny) E.undo.pop();                    // 끌지 않고 누르기만 했다
      else if (tool === 'mosaic') { E.steps.push({ op: 'mosaic', box: a.i.box }); refresh(); }
      undoBtn.disabled = !E.undo.length; drawBar();
    } else if (a.moved) { E.undo.push(a.before); E.saved = false; held = ''; undoBtn.disabled = false; } else if (a.i?.type === 'text' && (a.again || tool === 'text')) { remember(); type(a.i); }
    draw();
  };
  stage.addEventListener('pointerup', finish); stage.addEventListener('pointercancel', finish);
  stage.addEventListener('dblclick', (e) => { if (tool === 'crop' && area) { e.preventDefault(); apply(); } });

  // ------------------------------------------------ 글 적기
  function type(i) {
    stopTyping(); chosen = i.id;
    const el = h('textarea', { class: 'image-type', wrap: 'off', spellcheck: 'false', 'aria-label': '넣을 글', style: `color:${i.color}` });
    el.value = i.text; typing = { i, el };
    el.addEventListener('input', () => { i.text = el.value; placeType(); });
    el.addEventListener('keydown', (e) => { e.stopPropagation(); if (e.key === 'Escape') { e.preventDefault(); stopTyping(); stage.focus(); } });
    el.addEventListener('blur', () => { if (typing?.el === el) stopTyping(); });
    stage.append(el); placeType(); draw(); el.focus(); el.setSelectionRange(el.value.length, el.value.length); drawBar();
  }
  function placeType() {
    if (!typing) return;
    const { i, el } = typing, L = Math.max(stage.clientWidth, stage.clientHeight) / 1000, b = boundsOf({ ...i, text: i.text || '가' });
    Object.assign(el.style, { left: `${i.x * 100}%`, top: `${i.y * 100}%`, fontSize: `${i.size * L}px`, color: i.color, width: `${(b[2] - b[0]) * stage.clientWidth + i.size * L}px`, height: `${(b[3] - b[1]) * stage.clientHeight + 2}px` });
  }
  function stopTyping() {
    if (!typing) return;
    const { i, el } = typing; typing = null; el.remove();
    if (!i.text.trim()) { E.items = E.items.filter((x) => x !== i); chosen = null; }
    drawBar(); draw();
  }

  // ------------------------------------------------ 위: 도구와 고른 것의 색·크기
  const bar = h('div', { class: 'chips', role: 'radiogroup', 'aria-label': '도구' }), extra = h('div', { class: 'chips edit-extra' }), help = h('p', { class: 'sub edit-help', 'aria-live': 'polite' });
  const chip = (label, on, onclick, title) => h('button', { class: 'chip', type: 'button', 'aria-pressed': on == null ? null : String(on), title, onclick }, label);
  async function setTool(key) {
    stopTyping(); tool = key; chosen = null; area = corners = null; touchedCorners = false;
    if (key === 'mark') color = '#ffe14a'; else if (key === 'fill') color = '#000000'; else if (color === '#ffe14a') color = '#d3212d';
    if (key === 'crop') area = wholeArea();
    if (key === 'flat') { foldKind = 0; across = false; placeFold([[0.06, 0.06], [0.94, 0.06], [0.94, 0.94], [0.06, 0.94]]); findPaper(true); }
    help.textContent = IMAGE_TOOLS.find(([k]) => k === key)[2]; stage.dataset.tool = key;
    drawTools(); drawBar(); draw();
  }
  const fold = () => { const [r, c] = IMAGE_FOLDS[foldKind]; return across ? [c, r] : [r, c]; };
  function spread(four) {                        // 네 모서리 사이에 접힌 선의 점을 고르게 놓는다. 손대기 전까지는 모서리를 따라 움직인다
    const [rows, cols] = fold(), [a, b, c, d] = four, mix = (p, q, t) => [p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t], out = [];
    for (let r = 0; r <= rows; r++) for (let k = 0; k <= cols; k++) out.push(mix(mix(a, b, k / cols), mix(d, c, k / cols), r / rows));
    return out;
  }
  const fourOf = () => { const [rows, cols] = fold(), n = cols + 1; return [corners[0], corners[cols], corners[rows * n + cols], corners[rows * n]]; };
  function follow() { if (loose.size) { const made = spread(fourOf()); for (const k of loose) corners[k] = made[k]; } }
  function placeFold(four) {
    const [rows, cols] = fold(), n = cols + 1;
    corners = spread(four); loose = new Set(corners.keys());
    for (const k of [0, cols, rows * n + cols, rows * n]) loose.delete(k);
  }
  function setFold(change) {
    const four = fourOf(); change(); touchedCorners = false;
    placeFold(four); drawBar(); draw(); findPaper(true);
  }
  let finding = 0;
  async function findPaper(quiet) {
    const mine = ++finding, shape = fold(), folded = shape[0] * shape[1] > 1;
    let r;
    try { r = await api('image_corners', { path: f.path, steps: E.steps, images: used(E.steps), fold: shape }); } catch (e) { toast(e.message); return; }
    if (mine !== finding || tool !== 'flat' || !box.isConnected || (quiet && touchedCorners)) return;
    if (r.corners) { corners = folded ? r.corners : [r.corners[0], r.corners[1], r.corners[3], r.corners[2]]; loose = new Set(); }
    help.textContent = folded ? (r.corners ? '점선이 접힌 선에 오게 점을 끌어 맞추고 ‘적용’을 누르세요. 어림한 자리라 어긋날 수 있습니다' : '접힌 선을 찾지 못했습니다. 접힌 선과 종이 끝이 만나는 곳으로 점을 끌어 맞추세요')
      : r.corners ? '종이의 모서리를 찾았습니다. 맞으면 ‘적용’을 누르고, 어긋났으면 점을 끌어 맞추세요' : '종이의 모서리를 찾지 못했습니다. 네 점을 모서리로 끌어 맞추고 ‘적용’을 누르세요';
    draw();
  }
  function apply() {
    if (tool === 'crop') { const b = area; if (b[0] < 0.001 && b[1] < 0.001 && b[2] > 0.999 && b[3] > 0.999) { toast('남길 곳을 끌어서 골라 주세요'); return; } step({ op: 'crop', box: b }); } else step(corners.length > 4 ? { op: 'unfold', fold: fold(), points: corners, even, crease } : { op: 'flat', corners: fourOf() });
    zoom = 1; setTool('pick');
  }
  function drawTools() {
    const had = bar.contains(document.activeElement);
    fill(bar, ...IMAGE_TOOLS.map(([key, label, hint]) => h('button', { class: 'chip', type: 'button', role: 'radio', title: hint, 'aria-checked': String(tool === key), 'aria-pressed': String(tool === key), onclick: () => setTool(key) }, label)),
      chip('도장·그림 넣기', null, () => file.click(), '도장·로고 같은 그림 파일을 넣습니다. Ctrl+V 로 붙여도 됩니다'));
    if (had) bar.querySelector('[aria-checked="true"]')?.focus();
  }
  const change = (key, value) => { const i = itemOf(chosen); if (i) { remember(`${key}${i.id}`); i[key] = value; undoBtn.disabled = false; placeType(); draw(); } };
  function drawBar() {
    const i = itemOf(chosen), kind = i?.type || tool, now = i?.color || color, wide = i?.width || width;
    fill(extra,
      kind === 'crop' ? IMAGE_RATIOS.map(([r, name]) => chip(name, ratio === r, () => { ratio = r; area = wholeArea(); drawBar(); draw(); })) : null,
      kind === 'flat' ? [h('span', { class: 'sub' }, '접은 모양'), ...IMAGE_FOLDS.map(([, , name], n) => chip(name, foldKind === n, () => setFold(() => { foldKind = n; }))),
        foldKind && foldKind !== 4 ? chip('옆으로 접음', across, () => setFold(() => { across = !across; }), '접힌 선이 세로로 난 종이') : null,
        foldKind ? chip('같은 간격', even, () => { even = !even; drawBar(); }, '접은 면의 크기를 모두 같게 폅니다. 크기가 다르게 접었으면 끄세요') : null,
        foldKind ? chip('자국 지우기', crease, () => { crease = !crease; drawBar(); }, '접힌 선에 남은 그늘을 옅게 합니다') : null,
        chip('다시 찾기', null, () => findPaper())] : null,
      kind === 'crop' || kind === 'flat' ? [h('button', { class: 'btn primary', type: 'button', onclick: apply }, '적용'), h('button', { class: 'btn ghost', type: 'button', onclick: () => setTool('pick') }, '취소')] : null,
      ['text', 'mark', 'pen', 'frame', 'arrow', 'fill'].includes(kind) ? IMAGE_COLORS.map(([c, name]) => h('button', { class: 'edit-color', type: 'button', style: `background:${c}`, title: name, 'aria-label': `색: ${name}`, 'aria-pressed': String(now === c), onpointerdown: (e) => e.preventDefault(), onclick: () => { color = c; change('color', c); drawBar(); } })) : null,
      kind === 'text' ? h('label', { class: 'mb-box' }, '크기', h('input', { class: 'input mb', type: 'number', min: 8, max: 300, step: 2, value: i?.size || textSize, 'aria-label': '글자 크기', onchange: (e) => { textSize = Math.max(8, Math.min(300, Number(e.target.value) || 32)); change('size', textSize); drawBar(); } })) : null,
      ['pen', 'frame', 'arrow'].includes(kind) ? [[2, '가늘게'], [5, '보통'], [10, '굵게']].map(([w, name]) => chip(name, wide === w, () => { width = w; change('width', w); drawBar(); })) : null,
      i?.type === 'image' ? chip('흰 바탕 빼기', null, () => clearPaper(i), '도장의 흰 종이 바탕을 비치게 합니다') : null,
      i && i !== typing?.i ? chip('빼기', null, remove) : null);
  }
  function remove() { if (!itemOf(chosen)) return; remember(); E.items = E.items.filter((i) => i.id !== chosen); chosen = null; undoBtn.disabled = false; drawBar(); draw(); stage.focus(); }
  function undo() {
    stopTyping();
    if (!E.undo.length) return;
    if (side.contains(document.activeElement)) box.focus();      // 만지던 막대도 앞 값으로 다시 그리게
    [E.steps, E.items] = JSON.parse(E.undo.pop()); chosen = null; held = ''; E.saved = false;
    if (tool === 'crop' || tool === 'flat') setTool('pick'); else drawBar();
    refresh();
  }
  const undoBtn = h('button', { class: 'btn ghost', type: 'button', title: 'Ctrl+Z', onclick: undo }, '되돌리기');

  // ------------------------------------------------ 오른쪽: 돌리기와 보정
  const side = h('div', { class: 'image-side' });
  const slider = (label, value, low, high, stepBy, put) => { const out = h('output', null, String(value)); return h('label', null, label, h('input', { type: 'range', min: low, max: high, step: stepBy, 'aria-label': label, value, oninput: (e) => { out.textContent = e.target.value; put(Number(e.target.value)); }, onchange: () => { held = ''; } }), out); };
  const format = h('select', { class: 'input', 'aria-label': '저장 형식' }, [['jpg', 'JPG'], ['png', 'PNG'], ['pdf', 'PDF']].map(([v, name]) => h('option', { value: v }, name)));
  format.value = E.format || (/^(png|bmp)$/.test(extOf(f.name)) || E.shot.clear ? 'png' : 'jpg');
  format.addEventListener('change', () => { E.format = format.value; E.saved = false; });
  const longest = h('select', { class: 'input', 'aria-label': '저장 크기' }, [[0, '그대로'], [3000, '긴 변 3000'], [2000, '긴 변 2000'], [1600, '긴 변 1600'], [1200, '긴 변 1200'], [800, '긴 변 800']].map(([v, name]) => h('option', { value: v }, name)));
  longest.value = String(E.side || 0);
  longest.addEventListener('change', () => { E.side = Number(longest.value); E.saved = false; });
  function drawSide() {
    if (side.contains(document.activeElement) && document.activeElement.type === 'range') return;      // 끄는 중인 막대를 갈아 끼우지 않는다
    const at = [...side.querySelectorAll('button, input, select')].indexOf(document.activeElement), tone = toneNow();
    fill(side,
      h('section', null, h('h3', null, '돌리기'), h('div', { class: 'chips' }, chip('↺', null, () => turn(270), '왼쪽으로 90° 돌리기'), chip('↻', null, () => turn(90), '오른쪽으로 90° 돌리기'), chip('좌우', null, () => step({ op: 'flip', way: 'h' }), '좌우 뒤집기'), chip('상하', null, () => step({ op: 'flip', way: 'v' }), '상하 뒤집기')),
        slider('기울기', tiltNow(), -15, 15, 0.5, (v) => set('tilt', v ? { angle: v } : null, 'tilt', true))),
      h('section', null, h('h3', null, '보정'), h('div', { class: 'chips' }, chip('자동 보정', E.steps.some((s) => s.op === 'auto'), () => set('auto', E.steps.some((s) => s.op === 'auto') ? null : {}, ''), '어두운 곳과 밝은 곳을 고르게 폅니다')),
        IMAGE_TONES.map(([key, label]) => slider(label, tone[key] || 0, -100, 100, 5, (v) => { const next = { ...toneNow(), [key]: v }; delete next.op; set('tone', Object.values(next).some(Boolean) ? next : null, `tone${key}`, true); }))),
      h('section', null, h('h3', null, '스캔한 것처럼'), h('div', { class: 'chips' }, [['', '끔'], ...PHOTO_MODES.map(([k, name]) => [k, name === '글자만 또렷하게' ? '글자만' : name])].map(([k, name]) => chip(name, scanNow() === k, () => { if (scanNow() !== k) set('scan', k ? { mode: k } : null, ''); }, k ? '그늘을 걷어 내고 종이 바탕을 희게 합니다' : '')))),
      h('section', null, h('h3', null, '저장'), h('label', { class: 'image-pick' }, '형식', format), h('label', { class: 'image-pick' }, '크기', longest)));
    if (at >= 0) side.querySelectorAll('button, input, select')[at]?.focus();
  }

  // ------------------------------------------------ 도장·그림
  const load = (src) => new Promise((ok, no) => { const img = new Image(); img.onload = () => ok(img); img.onerror = () => no(new Error('그림을 읽을 수 없습니다. JPG 나 PNG 로 넣어 주세요')); img.src = src; });
  const canvasOf = (img, max) => { const w = img.naturalWidth || img.width, t = img.naturalHeight || img.height, k = Math.min(1, max / Math.max(w, t)), c = document.createElement('canvas'); c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(t * k)); c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); return c; };
  async function insert(blob) {
    try {
      const url = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => no(new Error('그림을 읽을 수 없습니다')); r.readAsDataURL(blob); });
      const c = canvasOf(await load(url), 2000), key = `p${E.next++}`, k = Math.min(0.3, 0.4 * E.shot.ratio * c.width / c.height), tall = k * c.height / c.width / E.shot.ratio;
      E.images[key] = c.toDataURL('image/png'); pictures.set(key, c);
      await setTool('pick'); remember();
      add({ type: 'image', image: key, box: [0.5 - k / 2, 0.5 - tall / 2, 0.5 + k / 2, 0.5 + tall / 2] });
      help.textContent = '끌어서 옮기고, 오른쪽 아래 점을 끌어 크기를 바꿉니다. 종이에 찍은 도장이면 ‘흰 바탕 빼기’를 누르세요';
    } catch (e) { toast(e.message); }
  }
  const file = h('input', { type: 'file', accept: 'image/png,image/jpeg,image/bmp,image/webp,image/gif', hidden: true, onchange: () => { const one = file.files[0]; file.value = ''; if (one) insert(one); } });
  function clearPaper(i) {
    const c = canvasOf(pictures.get(i.image), 2000), g = c.getContext('2d'), d = g.getImageData(0, 0, c.width, c.height), a = d.data;
    for (let n = 0; n < a.length; n += 4) { const low = Math.min(a[n], a[n + 1], a[n + 2]); if (low > 150) a[n + 3] = Math.min(a[n + 3], Math.max(0, Math.round((225 - low) * 255 / 75))); }
    g.putImageData(d, 0, 0);
    const key = `p${E.next++}`;
    E.images[key] = c.toDataURL('image/png'); pictures.set(key, c); change('image', key);
  }

  // ------------------------------------------------ 저장·닫기
  const saveBtn = h('button', { class: 'btn primary', type: 'button', onclick: save }, '새 파일로 저장');
  async function save() {
    stopTyping();
    if (saving) return;
    if (tool === 'crop' || tool === 'flat') { toast('먼저 ‘적용’이나 ‘취소’를 눌러 주세요'); return; }
    saving = true; saveBtn.disabled = true; saveBtn.textContent = '저장하는 중…';
    const steps = [...E.steps], images = used(steps), now = JSON.stringify([E.steps, E.items]);
    if (E.items.length) { steps.push({ op: 'overlay', image: 'last' }); images.last = sheet(); }
    try {
      const r = await api('image_save', { path: f.path, stamp: E.stamp, steps, images, format: format.value, side: Number(longest.value) });
      f.result = r; E.saved = now === JSON.stringify([E.steps, E.items]);
      if (box.isConnected && E.saved) closeScrim();
      toast(`‘${r.name}’ 으로 저장했습니다`, '열기', () => api('open', { path: r.output }).catch((e) => toast(e.message)));
      view.redraw?.();
    } catch (e) { toast(e.message, null, null, 7000); }
    saving = false; saveBtn.disabled = false; saveBtn.textContent = '새 파일로 저장';
  }
  const close = () => { stopTyping(); closeScrim(); view.redraw?.(); if (imageTouched(f)) toast('고친 것은 목록에서 빼거나 프로그램을 끄기 전까지 남아 있습니다'); };
  const box = h('div', { class: 'dialog edit-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': `${f.name} 편집`, 'data-keep': '1', tabindex: '-1',
    onpaste: (e) => { const one = [...e.clipboardData?.files || []].find((x) => x.type.startsWith('image/')); if (one && !typing) { e.preventDefault(); insert(one); } },
    onkeydown: (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z' && e.target.type !== 'number') { e.preventDefault(); undo(); return; }
      if (e.key === 'Escape') { e.stopPropagation(); if (tool === 'crop' || tool === 'flat') setTool('pick'); else if (chosen) { chosen = null; drawBar(); draw(); } else close(); return; }
      if (e.target.closest('input, select, button')) return;
      const i = itemOf(chosen), d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
      if (e.key === 'Enter' && (tool === 'crop' || tool === 'flat')) { e.preventDefault(); apply(); } else if (i && (e.key === 'Delete' || e.key === 'Backspace')) { e.preventDefault(); remove(); } else if (i && d) {
        e.preventDefault(); remember(`move${i.id}`); const k = e.shiftKey ? 0.02 : 0.002; nudge(i, JSON.parse(JSON.stringify(i)), d[0] * k, d[1] * k); undoBtn.disabled = false; draw();
      } else if (i?.type === 'text' && e.key === 'Enter') { e.preventDefault(); remember(); type(i); }
    } },
  h('div', { class: 'edit-top' }, h('h2', { title: f.path }, f.name), info, h('button', { class: 'btn ghost', type: 'button', 'aria-label': '작게 보기', onclick: () => setZoom(zoom / 1.25) }, '−'), h('button', { class: 'btn ghost', type: 'button', title: 'Ctrl+휠로도 됩니다', 'aria-label': '크게 보기', onclick: () => setZoom(zoom * 1.25) }, '+'), h('button', { class: 'btn ghost', type: 'button', onclick: () => setZoom(1) }, '맞춤'),
    h('span', { class: 'grow' }), undoBtn, h('button', { class: 'btn', type: 'button', onclick: close }, '닫기'), saveBtn),
  h('div', { class: 'edit-bar' }, bar, extra, file), help, h('div', { class: 'image-body' }, desk, side));
  openScrim(box);
  for (const i of E.items) if (i.image && !pictures.has(i.image)) load(E.images[i.image]).then((img) => { pictures.set(i.image, img); draw(); }).catch(() => {});
  for (const s of E.undo) for (const i of JSON.parse(s)[1]) if (i.image && !pictures.has(i.image)) load(E.images[i.image]).then((img) => pictures.set(i.image, img)).catch(() => {});
  setTool('pick'); drawSide(); shown(); undoBtn.disabled = !E.undo.length;
  box.focus();
  if (!first && E.steps.length) refresh();
  const watch = new ResizeObserver(() => { if (!box.isConnected) { watch.disconnect(); return; } fit(); });
  watch.observe(desk);
}
