// SPDX-License-Identifier: AGPL-3.0-or-later
// 서무비서 — 회의록 손글씨 (펜·손가락으로 적는 쪽)와 회의록 정리. app.js 의 h()·api()·S·V·toast() 를 쓴다.
'use strict';

const INK_W = 1000, INK_H = 1414;               // 쪽의 크기 (A4 비율). 획의 좌표는 이 크기 기준으로 저장한다
const INK = new Map();                           // 회의 id → { pages: [[획]] }. 획 = { c: 색, w: 굵기, h: 형광펜이면 1, p: [x, y, 필압, ...] }
const PEN_COLORS = [['#17202E', '검정'], ['#2545E8', '파랑'], ['#D92D3A', '빨강']];
const PEN_SIZES = [[2, '가늘게'], [3.4, '보통'], [5.5, '굵게']];
const MARKER = '#FFD60A';
let closeInkPad = () => false;                   // 열려 있으면 닫고 true

const inkPagesOf = (id) => Number(S.ink_pages?.[id] || 0);

async function loadInk(id) {
  if (INK.has(id)) return INK.get(id);
  let ink = { pages: [] };
  if (inkPagesOf(id)) {
    const r = await api('ink_get', { id });
    try { if (r.data) ink = JSON.parse(r.data); } catch { toast('손글씨를 읽지 못했습니다'); }
  }
  if (!Array.isArray(ink.pages)) ink.pages = [];
  INK.set(id, ink);
  return ink;
}

let inkTimer = null, inkDirty = null, inkSaving = Promise.resolve();
const flushInk = () => (inkDirty != null ? saveInk(inkDirty) : inkSaving).catch(() => {});      // flushAll() 이 부른다 (실패는 saveInk 가 알린다)
function saveInkSoon(id) { inkDirty = id; clearTimeout(inkTimer); inkTimer = setTimeout(() => saveInk(id), 1200); }
function saveInk(id) {                           // 차례대로 보낸다 (옛 내용이 새 내용을 덮지 않게)
  clearTimeout(inkTimer);
  if (inkDirty === id) inkDirty = null;
  const ink = INK.get(id);
  if (!ink) return inkSaving;
  const data = ink.pages.some((p) => p.length) ? JSON.stringify({ v: 1, pages: ink.pages }) : '';
  inkSaving = inkSaving.catch(() => {}).then(async () => {
    const r = await api('ink_set', { id, data });
    S.ink_pages = S.ink_pages || {};
    if (r.pages) S.ink_pages[id] = r.pages; else delete S.ink_pages[id];
  });
  inkSaving.catch((e) => { inkDirty ??= id; toast(`손글씨를 저장하지 못했습니다. ${e.message}`); });      // 다음 저장 때 다시 보낸다
  return inkSaving;
}

// ---------------------------------------------------------------- 그리기

function drawStroke(ctx, s, k) {
  const p = s.p, n = p.length / 3;
  if (!n) return;
  ctx.save();
  ctx.lineCap = 'round'; ctx.lineJoin = 'round';
  if (s.h) {                                     // 형광펜: 굵기가 같은 한 줄, 글자 뒤에 깔리도록 곱하기로 칠한다
    ctx.globalCompositeOperation = 'multiply';
    ctx.globalAlpha = 0.55;
    ctx.strokeStyle = MARKER;
    ctx.lineWidth = s.w * k;
    ctx.beginPath();
    ctx.moveTo(p[0] * k, p[1] * k);
    for (let i = 1; i < n; i++) ctx.lineTo(p[i * 3] * k, p[i * 3 + 1] * k);
    if (n === 1) ctx.lineTo(p[0] * k + 0.1, p[1] * k);
    ctx.stroke();
    ctx.restore();
    return;
  }
  ctx.strokeStyle = s.c; ctx.fillStyle = s.c;
  const width = (pr) => Math.max(0.6, s.w * k * (0.45 + 0.9 * (pr || 0.5)));
  if (n === 1) {
    ctx.beginPath(); ctx.arc(p[0] * k, p[1] * k, width(p[2]) / 2, 0, Math.PI * 2); ctx.fill();
    ctx.restore();
    return;
  }
  // 점 사이 가운데를 이어 부드럽게, 필압에 따라 굵기를 바꾼다
  let mx = p[0] * k, my = p[1] * k;
  for (let i = 1; i < n; i++) {
    const x = p[i * 3] * k, y = p[i * 3 + 1] * k;
    const nx = i + 1 < n ? (x + p[(i + 1) * 3] * k) / 2 : x;
    const ny = i + 1 < n ? (y + p[(i + 1) * 3 + 1] * k) / 2 : y;
    ctx.lineWidth = width((p[(i - 1) * 3 + 2] + p[i * 3 + 2]) / 2);
    ctx.beginPath(); ctx.moveTo(mx, my); ctx.quadraticCurveTo(x, y, nx, ny); ctx.stroke();
    mx = nx; my = ny;
  }
  ctx.restore();
}

function paintPage(canvas, page, { ruled = true, dark = false } = {}) {
  const ctx = canvas.getContext('2d');
  const k = canvas.width / INK_W;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.fillStyle = dark ? '#1C2027' : '#FFFFFF';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  if (ruled) {                                   // 줄 노트처럼 옅은 가로줄
    ctx.strokeStyle = dark ? '#2B313B' : '#E7EAF0';
    ctx.lineWidth = Math.max(1, k);
    for (let y = 120; y < INK_H - 40; y += 56) { ctx.beginPath(); ctx.moveTo(60 * k, y * k); ctx.lineTo((INK_W - 60) * k, y * k); ctx.stroke(); }
  }
  for (const s of page) drawStroke(ctx, dark && s.c === PEN_COLORS[0][0] && !s.h ? { ...s, c: '#ECEEF2' } : s, k);
}

function pageCanvas(page, width, opts) {
  const c = document.createElement('canvas');
  c.width = Math.round(width); c.height = Math.round(width * INK_H / INK_W);
  paintPage(c, page, opts);
  return c;
}
// 손글씨 쪽을 그림(PNG)으로. 글자만 잘 보이게 가로줄 없이 흰 바탕에 그린다
const pageImage = (page, width = 1000) => pageCanvas(page, width, { ruled: false }).toDataURL('image/png');

// ---------------------------------------------------------------- 손글씨 창

function openInkPad(m, start, onClose) {
  closeInkPad();
  const ink = INK.get(m.id);
  if (!ink.pages.length) ink.pages.push([]);
  let at = Math.max(0, Math.min(start ?? ink.pages.length - 1, ink.pages.length - 1));
  const tool = V.inkTool ||= { color: PEN_COLORS[0][0], size: PEN_SIZES[1][0], mode: 'pen' };
  const undo = [], redo = [];
  const dark = () => document.documentElement.dataset.theme === 'dark';
  const sheet = h('canvas', { class: 'ink-canvas', role: 'img', 'aria-label': '손글씨 쪽' });
  const live = h('canvas', { class: 'ink-live', 'aria-hidden': 'true' });
  const paper = h('div', { class: 'ink-paper' }, sheet, live);
  const stage = h('div', { class: 'ink-stage' }, paper);
  const pageLabel = h('span', { class: 'ink-page', 'aria-live': 'polite' });
  const btn = (label, title, onclick, extra = {}) => h('button', { class: 'btn ghost', type: 'button', title, onclick, ...extra }, label);
  const prevBtn = btn('◀', '앞 쪽', () => go(at - 1), { 'aria-label': '앞 쪽' });
  const nextBtn = btn('▶', '다음 쪽', () => go(at + 1), { 'aria-label': '다음 쪽' });
  const undoBtn = btn('되돌리기', 'Ctrl+Z', () => step(undo, redo));
  const redoBtn = btn('다시', 'Ctrl+Y', () => step(redo, undo));
  const toolBtns = [];
  const pick = (b, set) => { b.onclick = () => { set(); syncTools(); }; toolBtns.push([b, set]); return b; };
  const colorBtns = PEN_COLORS.map(([c, name]) => pick(h('button', { class: 'ink-color', type: 'button', title: `${name} 펜`, 'aria-label': `${name} 펜`, style: `--c:${c}` }), () => { tool.mode = 'pen'; tool.color = c; }));
  const sizeBtns = PEN_SIZES.map(([w, name]) => pick(h('button', { class: 'btn ghost ink-size', type: 'button', title: `${name} 쓰기`, style: `--w:${w * 2}px` }, h('i'), h('span', null, name)), () => { tool.size = w; if (tool.mode !== 'pen') tool.mode = 'pen'; }));
  const markerBtn = pick(btn('형광펜', '밑줄·강조', null), () => { tool.mode = 'marker'; });
  const eraserBtn = pick(btn('지우개', '닿은 획을 통째로 지웁니다 (펜 뒤쪽 지우개도 됩니다)', null), () => { tool.mode = 'eraser'; });
  function syncTools() {
    colorBtns.forEach((b, i) => b.setAttribute('aria-pressed', String(tool.mode === 'pen' && tool.color === PEN_COLORS[i][0])));
    sizeBtns.forEach((b, i) => b.setAttribute('aria-pressed', String(tool.mode === 'pen' && tool.size === PEN_SIZES[i][0])));
    markerBtn.setAttribute('aria-pressed', String(tool.mode === 'marker'));
    eraserBtn.setAttribute('aria-pressed', String(tool.mode === 'eraser'));
    sheet.style.cursor = tool.mode === 'eraser' ? 'cell' : 'crosshair';
  }
  const bar = h('div', { class: 'ink-bar' },
    h('button', { class: 'btn primary', type: 'button', onclick: () => closeInkPad() }, '다 적었어요'),
    h('div', { class: 'ink-group', role: 'group', 'aria-label': '쪽' }, prevBtn, pageLabel, nextBtn,
      btn('+ 새 쪽', '빈 쪽을 하나 더 붙입니다', () => { ink.pages.splice(at + 1, 0, []); undo.push({ page: at + 1, newPage: true }); redo.length = 0; go(at + 1); })),
    h('div', { class: 'ink-group', role: 'group', 'aria-label': '펜' }, ...colorBtns, ...sizeBtns, markerBtn, eraserBtn),
    h('div', { class: 'ink-group', role: 'group', 'aria-label': '고치기' }, undoBtn, redoBtn,
      btn('쪽 비우기', '이 쪽의 손글씨를 모두 지웁니다 (되돌릴 수 있습니다)', () => {
        const page = ink.pages[at];
        if (!page.length) return;
        undo.push({ page: at, removed: page.map((s, i) => ({ s, i })) }); redo.length = 0;
        ink.pages[at] = []; changed();
      })),
    h('span', { class: 'ink-hint' }, m.title || '제목 없는 회의'));
  const pad = h('div', { class: 'ink-pad', role: 'dialog', 'aria-modal': 'true', 'aria-label': '손글씨 메모' }, bar, stage);
  let k = 1;
  function layout() {                            // 쪽 전체가 화면에 들어오게 맞춘다
    const box = stage.getBoundingClientRect();
    const scale = Math.max(0.2, Math.min((box.width - 24) / INK_W, (box.height - 24) / INK_H));
    const w = Math.round(INK_W * scale), hgt = Math.round(INK_H * scale);
    const dpr = window.devicePixelRatio || 1;
    paper.style.width = `${w}px`; paper.style.height = `${hgt}px`;
    for (const c of [sheet, live]) { c.width = Math.round(w * dpr); c.height = Math.round(hgt * dpr); }
    k = sheet.width / INK_W;
    repaint();
  }
  function repaint() {
    paintPage(sheet, ink.pages[at], { dark: dark() });
    live.getContext('2d').clearRect(0, 0, live.width, live.height);
    pageLabel.textContent = `${at + 1} / ${ink.pages.length}쪽`;
    prevBtn.disabled = at === 0; nextBtn.disabled = at === ink.pages.length - 1;
    undoBtn.disabled = !undo.length; redoBtn.disabled = !redo.length;
  }
  function go(i) { if (i >= 0 && i < ink.pages.length) { at = i; repaint(); } }
  function changed() { repaint(); saveInkSoon(m.id); }
  function step(from, to) {                      // 되돌리기·다시
    const e = from.pop();
    if (!e) return;
    const page = ink.pages[e.page];
    if (e.newPage) {
      if (from === undo) { if (page?.length) { from.push(e); return toast('적은 쪽은 되돌려 없앨 수 없습니다'); } ink.pages.splice(e.page, 1); at = Math.min(at, ink.pages.length - 1); }
      else { ink.pages.splice(e.page, 0, []); at = e.page; }
    } else if (e.added) {
      if (from === undo) page.splice(page.indexOf(e.added), 1); else page.push(e.added);
      at = e.page;
    } else if (e.removed) {
      if (from === undo) for (const { s, i } of e.removed) page.splice(Math.min(i, page.length), 0, s);
      else for (const { s } of e.removed) page.splice(page.indexOf(s), 1);
      at = e.page;
    }
    to.push(e);
    changed();
  }

  // 펜·마우스·손가락. 펜을 한 번이라도 쓰면 손가락(손바닥) 닿음은 그리지 않는다
  let penSeen = false, cur = null, erasing = null, last = null, active = null;      // active: 지금 그리는 포인터. 다른 손가락·손바닥의 움직임은 섞지 않는다
  const coalesced = (e) => { const list = e.getCoalescedEvents?.(); return list?.length ? list : [e]; };
  const pt = (e) => {
    const r = sheet.getBoundingClientRect();
    return [Math.round((e.clientX - r.left) / r.width * INK_W * 10) / 10, Math.round((e.clientY - r.top) / r.height * INK_H * 10) / 10,
      Math.round((e.pointerType === 'mouse' ? 0.5 : e.pressure || 0.5) * 100) / 100];
  };
  function eraseAt([x, y]) {
    const page = ink.pages[at];
    const r = 14;
    for (let i = page.length - 1; i >= 0; i--) {
      const p = page[i].p;
      for (let j = 0; j < p.length; j += 3) {
        if (Math.abs(p[j] - x) < r + page[i].w / 2 && Math.abs(p[j + 1] - y) < r + page[i].w / 2) {
          erasing.push({ s: page[i], i });
          page.splice(i, 1);
          break;
        }
      }
    }
  }
  function drawLive() {
    const ctx = live.getContext('2d');
    ctx.clearRect(0, 0, live.width, live.height);
    if (cur) drawStroke(ctx, dark() && cur.c === PEN_COLORS[0][0] && !cur.h ? { ...cur, c: '#ECEEF2' } : cur, k);
  }
  sheet.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'pen') penSeen = true;
    if (e.pointerType === 'touch' && penSeen) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    if (active) {
      if (e.pointerType !== 'pen' || active.type === 'pen') return;
      if (erasing) end(); else cur = null;       // 펜보다 먼저 닿은 손바닥이 그리던 획은 버린다
    }
    active = { id: e.pointerId, type: e.pointerType };
    e.preventDefault();
    try { sheet.setPointerCapture(e.pointerId); } catch { /* 이미 끝난 포인터 */ }
    const p = pt(e);
    if (tool.mode === 'eraser' || e.button === 5 || (e.buttons & 32)) {      // 펜 뒤쪽 지우개
      erasing = [];
      eraseAt(p);
      if (erasing.length) repaint();
      return;
    }
    cur = { c: tool.color, w: tool.mode === 'marker' ? 24 : tool.size, p: [...p] };
    if (tool.mode === 'marker') cur.h = 1;
    last = p;
    drawLive();
  });
  sheet.addEventListener('pointermove', (e) => {
    if (e.pointerId !== active?.id) return;
    if (erasing) {
      const before = erasing.length;
      for (const ev of coalesced(e)) eraseAt(pt(ev));
      if (erasing.length !== before) repaint();
      return;
    }
    if (!cur) return;
    for (const ev of coalesced(e)) {
      const p = pt(ev);
      if (Math.hypot(p[0] - last[0], p[1] - last[1]) < 1.2) continue;
      cur.p.push(...p);
      last = p;
    }
    drawLive();
  });
  const end = (e) => {
    if (e && e.pointerId !== active?.id) return;
    active = null;
    if (erasing) {
      if (erasing.length) { undo.push({ page: at, removed: erasing.reverse() }); redo.length = 0; changed(); }
      erasing = null;
      return;
    }
    if (!cur) return;
    ink.pages[at].push(cur);
    undo.push({ page: at, added: cur }); redo.length = 0;
    cur = null;
    changed();
  };
  sheet.addEventListener('pointerup', end);
  sheet.addEventListener('pointercancel', end);
  pad.addEventListener('keydown', (e) => {
    const key = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && key === 'z') { e.preventDefault(); step(...(e.shiftKey ? [redo, undo] : [undo, redo])); }
    else if ((e.ctrlKey || e.metaKey) && key === 'y') { e.preventDefault(); step(redo, undo); }
    else if (e.key === 'PageDown' || (e.key === 'ArrowRight' && e.target === pad)) go(at + 1);
    else if (e.key === 'PageUp' || (e.key === 'ArrowLeft' && e.target === pad)) go(at - 1);
  });
  const onResize = () => layout();
  window.addEventListener('resize', onResize);
  const opener = document.activeElement;
  closeInkPad = () => {
    if (!pad.isConnected) return false;
    window.removeEventListener('resize', onResize);
    while (ink.pages.length > 1 && !ink.pages.at(-1).length) ink.pages.pop();     // 끝에 남은 빈 쪽은 버린다
    pad.remove();
    document.body.classList.remove('inking');
    closeInkPad = () => false;
    saveInk(m.id).then(() => onClose?.(), () => onClose?.());
    if (opener?.isConnected) opener.focus();
    return true;
  };
  document.body.append(pad);
  document.body.classList.add('inking');
  pad.tabIndex = -1;
  syncTools();
  layout();
  pad.focus();
}

// ---------------------------------------------------------------- 회의록 화면의 손글씨 칸

function inkStrip(m) {
  const box = h('div', { class: 'ink-strip' });
  const fill = async () => {
    const pages = inkPagesOf(m.id) ? (await loadInk(m.id)).pages.map((pg, i) => [pg, i]).filter(([pg]) => pg.length) : [];
    if (!box.isConnected && pages.length) return;
    const open = async (i) => { await loadInk(m.id); openInkPad(m, i, render); };
    box.replaceChildren(
      ...pages.map(([pg, i]) => h('button', { class: 'ink-thumb', type: 'button', title: `${i + 1}쪽 고치기`, onclick: () => open(i) },
        pageCanvas(pg, 132, { dark: document.documentElement.dataset.theme === 'dark' }), h('span', null, `${i + 1}쪽`))),
      h('button', { class: 'ink-add', type: 'button', onclick: async () => {
        const ink = await loadInk(m.id);
        if (ink.pages.length && ink.pages.at(-1).length) ink.pages.push([]);
        openInkPad(m, ink.pages.length - 1, render);
      } }, h('b', null, '✎'), pages.length ? '쪽 더 적기' : '손글씨로 적기', h('small', null, pages.length ? '' : '펜이나 마우스로')));
  };
  fill();
  return box;
}

// ---------------------------------------------------------------- 회의록 정리 (규칙 / AI)

async function openOrganize(m) {
  await flushAll();
  const ink = inkPagesOf(m.id) ? await loadInk(m.id) : { pages: [] };
  const pages = ink.pages.filter((p) => p.length);
  const box = h('div', { class: 'dialog organize', role: 'dialog', 'aria-modal': 'true', 'aria-label': '회의록 정리' });
  const foot = (...kids) => h('div', { class: 'dialog-foot' }, ...kids);
  const show = (...kids) => box.replaceChildren(...kids.filter((k) => k != null && k !== false));     // replaceChildren 은 null 을 글자로 넣는다
  const cancel = () => h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기');
  const busy = (text) => show(h('h2', null, '회의록 정리'), h('p', { class: 'organize-busy' }, h('span', { class: 'busy-dot' }), text));

  async function choose() {
    let ai = null;
    try { ai = await api('ai_status'); } catch { /* AI 상태를 몰라도 규칙 정리는 된다 */ }
    const option = (title, text, label, run, primary) => h('div', { class: 'organize-option' },
      h('div', null, h('strong', null, title), h('p', { class: 'sub' }, text)),
      h('button', { class: `btn ${primary ? 'primary' : ''}`, type: 'button', onclick: run }, label));
    const aiText = ai?.mobile ? 'AI 정리는 PC 의 서무비서에서 씁니다. ‘PC 와 자료 주고받기’로 이 회의록을 PC 에 보낸 뒤 정리하세요.'
      : !ai?.sdk ? 'AI 정리 구성 요소가 없는 실행 환경입니다. WorkNote.exe 에서 쓸 수 있습니다.'
      : ai.has_key ? `${pages.length ? `손글씨 ${pages.length}쪽 그림과 ` : ''}적은 글(회의 이름·참석자·안건·내용·결정)을 Anthropic 의 Claude 로 보내 ${pages.length ? '글자로 옮기고 ' : ''}나눕니다. 이 회의 내용이 회사 밖으로 나가니, 기관의 보안 규정을 확인하고 쓰세요.`
        : 'Anthropic API 키를 넣으면 손글씨를 글자로 옮겨 정리할 수 있습니다. 넣기 전에는 아무것도 보내지 않습니다.';
    show(h('h2', null, '회의록 정리'),
      h('p', { class: 'sub', style: 'margin:0' }, '적은 글을 안건·결정 사항·할 일로 나눕니다. 결과를 보고 고른 것만 회의록에 넣습니다.'),
      option('규칙으로 정리', `회의 내용에 적은 ‘결정:’ ‘→’ ‘할 일:’ ‘□’ ‘@이름’ ‘12/24까지’ 같은 표시를 읽습니다. 인터넷을 쓰지 않습니다.${pages.length ? ' 손글씨는 글자로 바꾸지 않습니다.' : ''}`, '규칙으로 정리', rules, !pages.length),
      option(`AI로 정리${pages.length ? ` (손글씨 ${pages.length}쪽 포함)` : ''}`, aiText,
        ai?.has_key ? '보내고 정리' : ai?.mobile ? 'PC 와 주고받기' : 'AI 정리 설정…', ai?.has_key ? runAi : ai?.mobile ? () => { closeScrim(); openTransfer(); } : () => openAiSettings(choose), pages.length && ai?.has_key),
      foot(ai?.has_key ? h('button', { class: 'btn ghost', type: 'button', onclick: () => openAiSettings(choose) }, 'AI 정리 설정') : null, h('span', { class: 'grow' }), cancel()));
    box.querySelector('.organize-option .btn')?.focus();
  }
  async function rules() {
    const r = await api('organize', { text: m.content });
    if (!r.agenda.length && !r.decisions.length && !r.actions.length) {
      show(h('h2', null, '회의록 정리'),
        h('p', null, '나눌 표시를 찾지 못했습니다.'),
        h('p', { class: 'sub organize-tip' }, '회의 내용에 이렇게 적으면 나눠 줍니다:\n안건: 내년 예산\n결정: 상반기에 60% 집행\n할 일: 초안 작성 @김민수 12/24까지\n□ 장소 섭외 (이영희)'),
        foot(h('button', { class: 'btn', type: 'button', onclick: choose }, '돌아가기'), cancel()));
      return;
    }
    result(r);
  }
  async function runAi() {
    busy(pages.length ? `손글씨 ${pages.length}쪽을 읽고 정리하는 중… (30초쯤 걸릴 수 있습니다)` : '정리하는 중…');
    try {
      const images = pages.map((pg) => pageImage(pg, 1000));
      const fields = Object.fromEntries(['title', 'attendees', 'agenda', 'content', 'decisions'].map((k) => [k, m[k] || '']));
      result(await api('ai_organize', { id: m.id, images, fields }));
    } catch (e) {
      show(h('h2', null, '회의록 정리'), h('p', { class: 'warn' }, e.message),
        foot(h('button', { class: 'btn', type: 'button', onclick: choose }, '돌아가기'), cancel()));
    }
  }
  function result(r) {
    const pickList = (label, items, line) => (items.length ? h('fieldset', { class: 'organize-group' }, h('legend', null, `${label} ${items.length}`),
      items.map((it, i) => h('label', { class: 'organize-item' }, h('input', { type: 'checkbox', checked: true, 'data-group': label, 'data-i': i }), h('span', null, line(it))))) : null);
    const aiContent = r.source === 'ai' && r.content ? h('textarea', { class: 'organize-content', rows: 6, value: r.content, 'aria-label': '정리한 회의 내용' }) : null;
    const removeLines = r.source === 'rules' ? h('input', { type: 'checkbox', checked: true }) : null;
    const contentMode = aiContent ? h('select', { 'aria-label': '회의 내용 넣는 방법' },
      h('option', { value: m.content.trim() ? 'append' : 'replace' }, m.content.trim() ? '지금 내용 뒤에 덧붙이기' : '회의 내용에 넣기'),
      m.content.trim() ? h('option', { value: 'replace' }, '지금 내용을 이것으로 바꾸기') : null, h('option', { value: 'skip' }, '넣지 않기')) : null;
    const taskLine = (a) => [a.task, a.owner && `담당 ${a.owner}`, a.due && `${a.due}까지`].filter(Boolean).join(' · ');
    show(h('h2', null, r.source === 'ai' ? 'AI 정리 결과' : '정리 결과'),
      h('p', { class: 'sub', style: 'margin:0' }, '넣을 것만 남기고 ‘회의록에 넣기’를 누르세요. 넣은 뒤에도 되돌릴 수 있습니다.'),
      r.unclear?.length ? h('div', { class: 'warn' }, h('strong', null, '확인이 필요한 곳'), h('ul', null, r.unclear.map((u) => h('li', null, u)))) : null,
      h('div', { class: 'organize-result' },
        pickList('안건', r.agenda, (x) => x), pickList('결정 사항', r.decisions, (x) => x), pickList('할 일', r.actions, taskLine),
        aiContent ? h('fieldset', { class: 'organize-group' }, h('legend', null, '회의 내용'), contentMode, aiContent) : null),
      removeLines ? h('label', { class: 'check-line' }, removeLines, '옮긴 줄은 회의 내용에서 빼기') : null,
      foot(h('button', { class: 'btn', type: 'button', onclick: choose }, '돌아가기'), h('span', { class: 'grow' }),
        h('button', { class: 'btn primary', type: 'button', onclick: (e) => { e.currentTarget.disabled = true; apply(); } }, '회의록에 넣기')));
    box.querySelector('.btn.primary').focus();

    async function apply() {
      const kept = (label, items) => items.filter((_, i) => box.querySelector(`input[data-group="${label}"][data-i="${i}"]`)?.checked);
      const before = { agenda: m.agenda, content: m.content, decisions: m.decisions };
      const join = (old, lines) => [old.trim(), ...lines.filter((l) => !old.split('\n').some((o) => o.trim() === l.trim()))].filter(Boolean).join('\n');
      const values = {};
      const agenda = kept('안건', r.agenda), decisions = kept('결정 사항', r.decisions), actions = kept('할 일', r.actions);
      if (agenda.length) values.agenda = join(m.agenda, agenda);
      if (decisions.length) values.decisions = join(m.decisions, decisions.map((d) => (/^[-•·]/.test(d) ? d : `- ${d}`)));
      if (removeLines?.checked) {                // 고른 것이 있던 줄만 뺀다
        const gone = new Set(['agenda', 'decisions', 'actions'].flatMap((g, k) => r.lines[g].filter((_, i) => box.querySelector(`input[data-group="${['안건', '결정 사항', '할 일'][k]}"][data-i="${i}"]`)?.checked)));
        if (gone.size) values.content = m.content.replace(/\r\n/g, '\n').split('\n').filter((_, n) => !gone.has(n)).join('\n').replace(/\n{3,}/g, '\n\n').trim();
      }
      if (aiContent && contentMode.value !== 'skip' && aiContent.value.trim()) {
        values.content = contentMode.value === 'replace' ? aiContent.value.trim() : `${m.content.trim()}\n\n[정리한 내용]\n${aiContent.value.trim()}`;
      }
      const made = [];
      try {
        if (Object.keys(values).length) { edit('meetings', m, values); await flushAll(); }
        for (const a of actions) made.push(await create('actions', { meeting_id: m.id, task: a.task, owner: a.owner, due: a.due }));
      } catch (e) { toast(e.message); }
      closeScrim();
      render();
      const n = agenda.length + decisions.length + actions.length;
      toast(n ? `정리해 넣었습니다 (안건 ${agenda.length} · 결정 ${decisions.length} · 할 일 ${actions.length})` : '회의 내용을 고쳤습니다', '되돌리기', async () => {
        edit('meetings', m, before);
        for (const a of made) { await api('delete', { table: 'actions', id: a.id, keep: false }); S.actions = S.actions.filter((x) => x !== a); }
        await flushAll();
        render();
      });
    }
  }
  openScrim(box);
  await choose();
}

function openAiSettings(back) {
  const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'AI 정리 설정' });
  const key = h('input', { class: 'input', type: 'password', placeholder: 'sk-ant-…', autocomplete: 'off', 'aria-label': 'Anthropic API 키' });
  const save = async (value) => {
    try {
      const r = await api('ai_key', { key: value });
      toast(r.has_key ? 'API 키를 저장했습니다' : 'API 키를 지웠습니다');
      if (back) back(); else closeScrim();
    } catch (e) { toast(e.message); }
  };
  const content = h('div', { style: 'display:grid;gap:12px' },
    h('h2', null, 'AI 정리 설정'),
    h('p', { class: 'sub', style: 'margin:0' }, '‘AI로 정리’는 Anthropic 의 Claude 로 회의 메모를 보내 손글씨를 글자로 옮기고 안건·결정·할 일로 나눕니다. 키는 Anthropic 콘솔(console.anthropic.com)에서 만들며, 쓴 만큼 요금이 듭니다.'),
    h('label', { class: 'field' }, h('span', null, 'API 키'), key),
    h('p', { class: 'fine', style: 'margin:0' }, '키는 이 PC 의 서무비서 자료 폴더에 따로 저장하며, 자료 백업 파일에는 들어가지 않습니다. 정리를 누를 때만 보내고, 그 밖에는 아무것도 보내지 않습니다.'),
    h('div', { class: 'dialog-foot' },
      h('button', { class: 'btn ghost danger', type: 'button', onclick: () => save('') }, '키 지우기'), h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', onclick: () => (back ? back() : closeScrim()) }, back ? '돌아가기' : '닫기'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => (key.value.trim() ? save(key.value) : key.focus()) }, '저장')));
  const host = $('.scrim .dialog.organize');
  if (host) host.replaceChildren(content);      // 정리 창 안에서 바꿔 보여 준다
  else { box.append(content); openScrim(box); }
  key.focus();
}
