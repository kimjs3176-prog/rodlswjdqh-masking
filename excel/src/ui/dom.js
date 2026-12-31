// SPDX-License-Identifier: AGPL-3.0-or-later
/** h('div.cls', {속성}, 자식...) — 글자는 항상 텍스트 노드로 넣어 파일 내용이 HTML로 해석되지 않게 한다 */
export function h(tag, props, ...kids) {
  const [t, ...cls] = tag.split('.'), el = document.createElement(t || 'div');
  if (cls.length) el.className = cls.join(' ');
  if (props && (props instanceof Node || typeof props !== 'object' || Array.isArray(props))) { kids.unshift(props); props = null; }
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'style') Object.assign(el.style, v);
    else if (k in el && k !== 'list') el[k] = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  const add = x => { if (Array.isArray(x)) x.forEach(add); else if (x != null && x !== false) el.append(x); };
  kids.forEach(add);
  return el;
}
/** 내용 교체. 조건부로 빠진 자식(null·false)은 건너뛴다 */
export const fill = (el, ...kids) => el.replaceChildren(...kids.flat(Infinity).filter(x => x != null && x !== false));
export const fmt = n => n.toLocaleString('ko-KR');
let toastTimer;
export function toast(msg, kind = '') {
  document.querySelector('.toast')?.remove();
  const el = h('div.toast' + (kind && '.' + kind), { role: 'status' }, msg);
  ([...document.querySelectorAll('dialog[open]')].pop() || document.body).append(el); // 모달은 최상위 레이어라 그 안에 넣어야 보인다
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.remove(), kind === 'error' ? 8000 : 4000);
}
export function closeMenus() { document.querySelectorAll('.menu').forEach(m => m.remove()); }
export function menu(x, y, items) {
  closeMenus();
  const el = h('div.menu', { role: 'menu' }, items.map(i => i === '-' ? h('hr') : i instanceof Node ? i : h('button', { role: 'menuitem', disabled: i[2] === false, onclick: () => { closeMenus(); i[1](); } }, i[0])));
  document.body.append(el);
  el.style.left = Math.max(4, Math.min(x, innerWidth - el.offsetWidth - 8)) + 'px';
  el.style.top = Math.max(4, Math.min(y, innerHeight - el.offsetHeight - 8)) + 'px';
  return el;
}
addEventListener('mousedown', e => { if (!e.target.closest?.('.menu')) closeMenus(); }, true);
/** 모달. body 아래에 actions 버튼 줄. 반환값의 close()로 닫는다 */
export function dialog(title, body, actions = [], { wide = false, onclose } = {}) {
  const back = document.activeElement, d = h('dialog' + (wide ? '.wide' : ''), { 'aria-label': title });
  const close = () => { if (d.isConnected) { d.close(); d.remove(); onclose?.(); back?.focus?.(); } };
  const foot = h('footer');
  const setActions = l => foot.replaceChildren(...l.filter(Boolean).map(([t, fn, k, dis]) => h('button' + (k ? '.' + k : ''), { type: 'button', disabled: dis, onclick: () => fn(close) }, t)));
  d.append(h('header', h('h2', title), h('button.x', { type: 'button', 'aria-label': '닫기', onclick: close }, '×')), h('div.body', body), foot);
  d.addEventListener('cancel', e => { e.preventDefault(); close(); });
  d.addEventListener('keydown', e => e.stopPropagation());
  setActions(actions);
  document.body.append(d);
  d.showModal();
  return { el: d, close, setActions, body: d.querySelector('.body') };
}
export const confirmBox = (title, msg, ok = '확인') => new Promise(res => { let r = false; dialog(title, h('p.msg', msg), [['취소', c => c()], [ok, c => { r = true; c(); }, 'primary']], { onclose: () => res(r) }); });
export const promptBox = (title, label, value) => new Promise(res => {
  let r = null; const i = h('input', { value, type: 'text' });
  const d = dialog(title, h('label.field', h('span', label), i), [['취소', c => c()], ['확인', c => { r = i.value; c(); }, 'primary']], { onclose: () => res(r) });
  i.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { r = i.value; d.close(); } }); i.select();
});
/** 암호 입력. again이면 확인 칸을 두고 두 값이 같아야 한다. 취소하면 null */
export const passwordBox = (title, msg, { again = false, warn = '', ok = '확인' } = {}) => new Promise(res => {
  let r = null; const mk = l => h('input', { type: 'password', autocomplete: 'off', 'aria-label': l }), a = mk('암호'), b = again ? mk('암호 다시 입력') : null, w = h('p.warn', { role: 'alert' }, warn);
  const go = c => { if (!a.value) { w.textContent = '암호를 입력하세요'; return a.focus(); } if (b && a.value !== b.value) { w.textContent = '두 암호가 서로 다릅니다'; return b.focus(); } r = a.value; c(); };
  const show = h('label.check', h('input', { type: 'checkbox', onchange: e => { for (const x of [a, b]) if (x) x.type = e.target.checked ? 'text' : 'password'; } }), '입력한 암호 보기');
  const d = dialog(title, h('div', h('p.msg', msg), h('label.field', h('span', '암호'), a), b && h('label.field', h('span', '암호 다시 입력'), b), show, w), [['취소', c => c()], [ok, go, 'primary']], { onclose: () => res(r) });
  for (const x of [a, b]) x?.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); go(d.close); } }); a.focus();
});
