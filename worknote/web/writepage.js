// SPDX-License-Identifier: AGPL-3.0-or-later
// 한글 작성 도우미: 손이 자주 가는 한글 기능을 한 번에 실행하고, 공문과 표를 만들고, 글을 공문서 표기에 맞게 다듬어 한글에 넣는다.
// 셈은 writing.js 와 office.js, 한글 창에 넣는 일은 프로그램(hangul.py, hangulcom.py)이 하고, 화면 도우미(h, copy, api 등)는 app.js 의 것을 쓴다.
'use strict';

const WRITE = { tab: '', q: '', group: '', kind: 0, official: null, table: '', merge: { file: null, list: '', name: '' }, tableSet: { head: true, comma: true }, doc: null, date: '', money: '', head: '', skip: new Set(), draft: null };
const WRITE_TABS = { quick: '빠른 실행', official: '공문', table: '표', merge: '여러 부', text: '글 다듬기', phrases: '문구', marks: '날짜·금액' };
const writeWide = window.matchMedia('(min-width: 1080px)');
writeWide.addEventListener('change', () => { if ($('.write')) writePage(); });

const myPhrases = () => { try { const got = JSON.parse(S.settings.my_phrases || '[]'); return Array.isArray(got) ? got.filter((x) => typeof x === 'string') : []; } catch { return []; } };
const saveMine = (list) => setting('my_phrases', JSON.stringify(list)).catch((e) => toast(e.message));
const writeMode = () => { const mode = S.settings.write_mode; return ['pad', 'copy'].includes(mode) || (mode === 'hangul' && S.hangul_ok) ? mode : S.hangul_ok ? 'hangul' : 'pad'; };
const draftText = () => (WRITE.draft ??= S.settings.write_draft || '');
function setDraft(text) {
  WRITE.draft = text;
  settingSoon('write_draft', () => text, 800);
}

let putting = false;
async function toHangul(text, ready = false) {   // 복사해 두고 한글의 커서 자리에 붙여 넣는다. 못 넣어도 복사는 되어 있다. ready: 이미 복사해 두었다
  if (putting) return;
  putting = true;
  try {
    if (!ready) await toClipboard(text);
    const { name } = await api('hangul_paste', { text });
    for (const old of document.querySelectorAll('#toasts .write-said')) old.remove();      // 잇달아 넣을 때 알림이 쌓이지 않게
    toast(`‘${name}’에 넣었습니다`);
    $('#toasts').lastChild.classList.add('write-said');
  } catch (e) { toast(e.message, null, null, 7000); } finally { putting = false; }
}
function putText(text, line = false) {            // 고른 것을 정해 둔 곳에 넣는다. line: 글판에서는 새 줄에 넣을 문구
  const mode = writeMode();
  if (mode === 'hangul') return toHangul(text);
  if (mode === 'copy') return copy(text);
  const pad = $('#write-pad'), old = draftText();
  const from = pad ? pad.selectionStart : old.length, to = pad ? pad.selectionEnd : old.length;
  if (line && from && old[from - 1] !== '\n') text = `\n${text}`;
  setDraft(old.slice(0, from) + text + old.slice(to));
  if (pad) { pad.value = WRITE.draft; pad.focus(); pad.setSelectionRange(from + text.length, from + text.length); pad.dispatchEvent(new Event('input')); }
  else toast('글판에 넣었습니다', '글판 보기', () => { WRITE.tab = 'text'; writePage(); });
  return null;
}

function writePage() {
  const wide = writeWide.matches, tabs = Object.keys(WRITE_TABS).filter((key) => (!wide || key !== 'text') && (S.hangul_ok || key !== 'quick'));
  const now = tabs.includes(WRITE.tab) ? WRITE.tab : tabs[0];
  const pick = (key) => { WRITE.tab = key; writePage(); $(`#write-${key}`)?.focus(); };
  const bar = h('div', { class: 'tool-tabs', role: 'tablist', 'aria-label': '한글 작성 도우미' }, tabs.map((key, i) => h('button', {
    class: 'tool-tab', type: 'button', role: 'tab', id: `write-${key}`, 'aria-selected': String(key === now), 'aria-controls': 'write-panel', tabindex: key === now ? '0' : '-1', onclick: () => pick(key),
    onkeydown: (e) => { if (['ArrowLeft', 'ArrowRight'].includes(e.key)) pick(tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length]); } }, WRITE_TABS[key])));
  const panel = h('div', { id: 'write-panel', role: 'tabpanel', 'aria-labelledby': `write-${now}` });
  const tools = h('section', { class: 'write-tools' }, bar, ['phrases', 'marks'].includes(now) ? putBar() : null, panel);
  const left = wide ? h('section', { class: 'write-left', 'aria-label': '글판' }) : null;
  fill(main, h('div', { class: 'page write' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '한글 작성 도우미')),
      h('p', { class: 'sub', style: 'margin:6px 0 0' }, '손이 자주 가는 한글 작업을 한 번에 하고, 공문과 표를 만들어 문서에 넣습니다. 글은 이 컴퓨터 밖으로 나가지 않습니다.')),
    S.dock_ok && !savedDock().side ? h('button', { class: 'btn', type: 'button', title: '한글 옆에 좁은 패널로 붙여 두고 씁니다', onclick: openDock }, '화면 옆에 붙이기') : null),
    h('div', { class: wide ? 'write-two' : null }, left, tools)));
  if (!window.Office || !window.Writing) { fill(panel, h('p', { class: 'office-warn' }, '브라우저가 오래되어 작성 도우미를 쓸 수 없습니다. Edge 나 Chrome 을 업데이트해 주세요.')); return; }
  if (left) padPanel(left);
  ({ quick: quickPanel, official: officialPanel, table: tablePanel, merge: mergePanel, text: padPanel, phrases: phrasesPanel, marks: marksPanel })[now](panel);
}

// 글이 들어갈 한글 문서의 이름을 화면이 떠 있는 동안 살핀다
function watchTarget(el, say, on = () => true) {
  el.look = async () => {
    let name;
    try { ({ name } = await api('hangul_where')); } catch { return; }
    if (on() && el.textContent !== say(name)) el.textContent = say(name);
  };
  const timer = setInterval(() => { if (!el.isConnected) clearInterval(timer); else if (!document.hidden && on()) el.look(); }, 3000);
  if (on()) el.look();
}

// 누른 것이 어디로 갈지
function putBar() {
  const target = h('p', { class: 'write-target', 'aria-live': 'polite' });
  const modes = [...(S.hangul_ok ? [['hangul', '한글 문서']] : []), ['pad', '글판'], ['copy', '복사만']];
  const box = h('span', { class: 'chips', role: 'group', 'aria-label': '누르면 넣을 곳' });
  const draw = () => {
    fill(box, modes.map(([key, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(writeMode() === key), onclick: () => { setting('write_mode', key).catch(() => {}); draw(); box.querySelector('[aria-pressed="true"]')?.focus(); } }, label)));
    if (writeMode() === 'hangul') target.look?.(); else target.textContent = writeMode() === 'pad' ? '누르면 글판의 커서 자리에 들어갑니다.' : '누르면 복사됩니다. 한글에서 Ctrl+V 로 붙여 넣으세요.';
  };
  watchTarget(target, (name) => (name ? `누르면 ‘${name}’의 커서 자리에 들어갑니다.` : '열려 있는 한글 문서가 없습니다. 한글에서 문서를 열어 주세요.'), () => writeMode() === 'hangul');
  draw();
  return h('div', { class: 'write-put' }, h('div', { class: 'office-line' }, h('span', { class: 'sub' }, '넣을 곳'), box), target);
}

// ---------------------------------------------------------------- 글판: 쓰고 다듬기
function padPanel(panel) {
  const found = h('div', { class: 'write-found', 'aria-live': 'polite' }), count = h('span', { class: 'sub' });
  let list = [], wait;
  const id = (f) => `${f.from}→${f.to}`;
  const change = (text) => { pad.value = text; setDraft(text); draw(); };
  const lead = (f) => (f.from.trim().length < 2 ? pad.value.slice(0, f.at).match(/[^\s]{0,8}$/)[0] : '');      // 쌍점처럼 한 글자만 바뀌면 앞말도 보여 준다
  const row = (f) => h('div', { class: 'write-fix' },
    h('button', { class: 'write-spot', type: 'button', title: '글에서 보기', onclick: () => { pad.focus(); pad.setSelectionRange(f.at, f.at + f.len); } },
      f.to == null ? h('b', null, f.from) : [h('s', null, lead(f) + f.from), ' → ', h('b', null, lead(f) + f.to)], h('span', { class: 'sub' }, f.why)),
    f.to == null ? null : h('button', { class: 'btn', type: 'button', onclick: () => change(Writing.apply(pad.value, [f])) }, '고치기'),
    h('button', { class: 'btn ghost', type: 'button', onclick: () => { WRITE.skip.add(id(f)); draw(); } }, '두기'));
  const draw = () => {
    clearTimeout(wait);
    const text = pad.value;
    list = Writing.check(text).filter((f) => !WRITE.skip.has(id(f)));
    const fixes = list.filter((f) => f.to != null).length;
    count.textContent = `${text.length.toLocaleString('ko-KR')}자`;
    for (const b of needText) b.disabled = !text.trim();
    fill(found, !text.trim() ? null : !list.length ? h('p', { class: 'sub' }, '규칙으로 찾은 고칠 곳이 없습니다. 문맥에 따라 달라지는 맞춤법은 한글의 맞춤법 검사로 한 번 더 확인하세요.')
      : [h('div', { class: 'office-line' }, h('h2', null, `다듬을 곳 ${list.length}`), fixes > 1 ? h('button', { class: 'btn', type: 'button', onclick: () => { const old = pad.value; change(Writing.apply(old, list)); toast(`${fixes}곳을 고쳤습니다`, '되돌리기', () => { setDraft(old); if ($('.write')) writePage(); }); } }, `모두 고치기`) : null), list.slice(0, 100).map(row)]);
  };
  const pad = h('textarea', { id: 'write-pad', class: 'input write-pad', value: draftText(), 'aria-label': '글판', spellcheck: 'false',
    placeholder: '여기에 글을 쓰거나 붙여 넣으세요. 날짜·시각·금액 표기와 자주 틀리는 말을 찾아 줍니다.',
    oninput: () => { setDraft(pad.value); clearTimeout(wait); wait = setTimeout(draw, 250); } });
  const heads = h('select', { class: 'input', 'aria-label': '항목 정리', title: '고른 줄(없으면 전체)의 항목 기호와 들여쓰기를 맞춥니다', onchange: () => {
    if (!heads.value) return;
    const a = pad.selectionStart, b = pad.selectionEnd, text = pad.value, all = a === b;       // 고른 줄만, 고른 것이 없으면 전체
    const from = all ? 0 : text.lastIndexOf('\n', a - 1) + 1, end = all ? -1 : text.indexOf('\n', Math.max(from, b - 1)), to = end < 0 ? text.length : end;
    const some = text.slice(from, to), part = heads.value === 'official' || heads.value === 'report' ? Writing.outline(some, heads.value) : Writing.heads(some, heads.value);
    heads.value = '';
    change(text.slice(0, from) + part + text.slice(to));
    pad.focus(); if (!all) pad.setSelectionRange(from, from + part.length);
  } }, h('option', { value: '' }, '항목 정리'), h('option', { value: 'official' }, '공문 항목으로 (1. 가. 1) 가))'), h('option', { value: 'report' }, '보고서 항목으로 (□ ○ - ㆍ)'), Writing.HEADS.map((k) => h('option', { value: k }, k === '없음' ? '기호 떼기' : `줄마다 ${k} 붙이기`)));
  const send = h('button', { class: 'btn primary', type: 'button', title: '한글의 커서 자리에 넣습니다. 한글에서 고른 글이 있으면 그 글이 바뀝니다', onclick: () => toHangul(pad.value) }, '한글에 넣기');
  const keep = h('button', { class: 'btn ghost', type: 'button', title: '고른 글(없으면 전체)을 내 문구에 넣습니다', onclick: () => {
    const text = (pad.value.slice(pad.selectionStart, pad.selectionEnd) || pad.value).trim();
    if (myPhrases().includes(text)) { toast('이미 있는 문구입니다'); return; }
    saveMine([text, ...myPhrases()]); toast('내 문구에 넣었습니다');
    if (WRITE.tab === 'phrases' && writeWide.matches) writePage();
  } }, '내 문구로');
  const clear = h('button', { class: 'btn ghost', type: 'button', onclick: () => { const old = pad.value; change(''); pad.focus(); toast('글판을 비웠습니다', '되돌리기', () => { setDraft(old); if ($('.write')) writePage(); }); } }, '비우기');
  const copyBtn = h('button', { class: S.hangul_ok ? 'btn' : 'btn primary', type: 'button', onclick: () => copy(pad.value) }, '복사');
  const needText = [send, keep, clear, copyBtn, heads];
  const bring = async () => {
    let text;
    try { ({ text } = await api('hangul_take')); } catch (e) { toast(e.message, null, null, 7000); return; }
    const old = pad.value;
    change(text);
    if (old.trim() && old !== text) toast('한글에서 고른 글을 가져왔습니다', '되돌리기', () => { setDraft(old); if ($('.write')) writePage(); });
  };
  fill(panel, h('div', { class: 'office-line' }, S.hangul_ok ? h('button', { class: 'btn', type: 'button', title: '한글에서 마우스로 끌어 고른 글을 여기로 가져옵니다', onclick: bring }, '한글에서 고른 글 가져오기') : null, heads, count),
    pad, h('div', { class: 'office-line' }, S.hangul_ok ? send : null, copyBtn, keep, clear),
    S.hangul_ok ? h('p', { class: 'sub write-note' }, '가져온 글을 다듬어 바로 넣으면 한글에서 고른 자리가 바뀝니다. 글만 오가므로 굵게·색 같은 글자 모양은 한글에서 다시 정하세요.') : null, found);
  draw();
}

// ---------------------------------------------------------------- 문구
function phrasesPanel(panel) {
  const out = h('div', { class: 'write-list' }), chips = h('div', { class: 'chips' });
  const MINE = '내 문구';
  const remove = (text) => { const old = myPhrases(); saveMine(old.filter((x) => x !== text)); draw(); toast('문구를 지웠습니다', '되돌리기', () => { saveMine(old); if (out.isConnected) draw(); }); };
  const item = (text, mine) => h('div', { class: 'write-item' }, h('button', { class: 'write-phrase', type: 'button', onclick: () => putText(text, true) }, text),
    mine ? h('button', { class: 'btn ghost', type: 'button', 'aria-label': '이 문구 지우기', title: '지우기', onclick: () => remove(text) }, '✕') : null);
  const draw = () => {
    const all = [{ title: MINE, items: myPhrases() }, ...Writing.PHRASES];
    if (!all.some((g) => g.title === WRITE.group)) WRITE.group = '';
    fill(chips, ['', ...all.map((g) => g.title)].map((g) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(WRITE.group === g), onclick: () => { WRITE.group = g; draw(); chips.querySelector('[aria-pressed="true"]')?.focus(); } }, g || '전체')));
    const found = Writing.findPhrases(WRITE.q, all.filter((g) => !WRITE.group || g.title === WRITE.group)).filter((g) => g.items.length);
    fill(out, WRITE.group === MINE ? adder : null, found.length ? found.map((g) => h('section', { class: 'sign-group' }, h('h2', null, g.title), g.items.map((t) => item(t, g.title === MINE))))
      : h('p', { class: 'sub' }, WRITE.group === MINE && !WRITE.q ? '자주 쓰는 문구를 넣어 두면 여기에 모입니다.' : '맞는 문구가 없습니다. 다른 말로 찾거나 ‘전체’로 바꿔 보세요.'));
  };
  const fresh = h('textarea', { class: 'input', rows: 3, 'aria-label': '새 문구', placeholder: '자주 쓰는 문구 적기 (여러 줄도 됩니다)' });
  const adder = h('form', { class: 'write-add', onsubmit: (e) => {
    e.preventDefault();
    const text = fresh.value.trim();
    if (!text) { fresh.focus(); return; }
    if (myPhrases().includes(text)) { toast('이미 있는 문구입니다'); return; }
    fresh.value = ''; saveMine([text, ...myPhrases()]); draw(); fresh.focus();
  } }, fresh, h('button', { class: 'btn', type: 'submit' }, '내 문구에 넣기'));
  const input = h('input', { class: 'input', type: 'search', value: WRITE.q, placeholder: '문구 찾기 (예: 회신, 붙임, 일시)', 'aria-label': '문구 찾기', oninput: () => { WRITE.q = input.value; draw(); } });
  fill(panel, input, chips, out);
  draw();
}

// ---------------------------------------------------------------- 날짜·금액 표기
function marksPanel(panel) {
  WRITE.date ||= ymd(new Date());
  const row = ([label, text]) => h('div', { class: 'write-item' }, h('button', { class: 'write-phrase write-mark', type: 'button', onclick: () => putText(text) }, h('span', { class: 'sub' }, label), text));
  const days = h('div', { class: 'write-list' }), sums = h('div', { class: 'write-list', 'aria-live': 'polite' });
  const drawDays = () => { const got = Writing.dateForms(WRITE.date); fill(days, got.length ? got.map(row) : h('p', { class: 'sub' }, '날짜를 고르세요.')); };
  const drawSums = () => {
    const r = WRITE.money.trim() ? Office.readMoney(WRITE.money) : null;
    fill(sums, r ? [r.pair && !r.same ? h('p', { class: 'office-warn' }, '숫자와 한글 금액이 다릅니다. 숫자 금액으로 보여 드립니다.') : null, Office.moneyForms(r.v).map(row)]
      : h('p', { class: WRITE.money.trim() ? 'office-warn' : 'sub' }, WRITE.money.trim() ? '금액으로 읽지 못했습니다. 숫자나 한글 금액만 적어 보세요.' : '예: 1234000, 2.5억, 일백이십만원'));
  };
  const day = h('input', { class: 'input', type: 'date', value: WRITE.date, 'aria-label': '날짜', oninput: () => { WRITE.date = day.value; drawDays(); } });
  const move = (n) => { const d = Office.addDays(WRITE.date || ymd(new Date()), n, 'day'); if (d) { day.value = WRITE.date = d.date; drawDays(); } };
  const money = h('input', { class: 'input', type: 'text', value: WRITE.money, placeholder: '숫자나 한글로 금액 적기', 'aria-label': '금액', oninput: () => { WRITE.money = money.value; drawSums(); } });
  fill(panel, h('section', { class: 'sign-group' }, h('h2', null, '날짜'),
    h('div', { class: 'office-line' }, day, [['오늘', null], ['+1일', 1], ['+7일', 7]].map(([label, n]) => h('button', { class: 'btn', type: 'button', onclick: () => { if (n == null) WRITE.date = ''; move(n || 0); } }, label))), days),
  h('section', { class: 'sign-group' }, h('h2', null, '금액'), money, sums));
  drawDays(); drawSums();
}

// ---------------------------------------------------------------- 빠른 실행: 메뉴 깊이 있거나 되풀이하는 한글 기능
const QUICK = [
  ['표 셈', '합칠 숫자와 결과가 들어갈 빈 셀을 함께 끌어 고른 뒤 누르세요. 가로·세로 합계는 결과가 들어갈 셀에 커서를 둡니다.', [
    ['sum', '고른 셀 합계', 'Ctrl+Shift+S'], ['sum_across', '가로 합계', 'Ctrl+Shift+H'], ['sum_down', '세로 합계', 'Ctrl+Shift+V'], ['average', '고른 셀 평균', 'Ctrl+Shift+A'], ['numbers', '쉼표 넣고 오른쪽 맞춤'], ['comma', '쉼표 넣기'], ['uncomma', '쉼표 빼기'], ['fill', '이어서 채우기']]],
  ['표 모양', '바꿀 셀을 끌어 고른 뒤 누르세요.', [
    ['even', '너비·높이 고르게'], ['even_width', '너비 같게', 'W'], ['even_height', '높이 같게', 'H'], ['head', '제목 줄로 (굵게·가운데)'], ['center', '셀 가운데로'], ['merge', '셀 합치기', 'M'], ['row', '아래에 줄 추가', 'Ctrl+Enter'], ['split_table', '여기서 표 나누기'], ['join_table', '아래 표와 붙이기']]],
  ['문단', '글을 고르거나 문단에 커서를 두고 누르세요.', [
    ['hang', '둘째 줄을 커서에 맞춤', 'Shift+Tab'], ['one_line', '한 줄로 맞추기'], ['tight', '자간 좁게', 'Shift+Alt+N'], ['loose', '자간 넓게', 'Shift+Alt+W'], ['narrow', '장평 좁게', 'Shift+Alt+J'], ['wide', '장평 넓게', 'Shift+Alt+K'], ['line_less', '줄 간격 좁게', 'Shift+Alt+A'], ['line_more', '줄 간격 넓게', 'Shift+Alt+Z'], ['with_next', '다음 문단과 붙여 두기']]],
  ['쪽', '', [['pages', '현재 쪽/전체 쪽 넣기'], ['section', '구역 나누기 (가로 쪽 섞기)', 'Alt+Shift+Enter']]],
];
const saved = (key, empty) => { try { const got = JSON.parse(S.settings[key] || ''); return got && Array.isArray(got) === Array.isArray(empty) ? got : empty; } catch { return empty; } };
const keepSaved = (key, value) => setting(key, JSON.stringify(value)).catch((e) => toast(e.message));
function quickPanel(panel) {
  const often = h('section', { class: 'sign-group' }), doc = h('section', { class: 'sign-group write-doc' }), sets = h('section', { class: 'sign-group' }), linked = h('p', { class: 'write-target', 'aria-live': 'polite' });
  const all = QUICK.flatMap(([, , items]) => items), label = (name) => all.find(([n]) => n === name)?.[1] || name;
  let making = null;                             // 묶음을 만드는 중이면 고른 기능의 차례
  const run = async (names, button) => {
    button.disabled = true;
    try {
      await api('hangul_run', { names });
      if (names.length === 1) { const used = saved('quick_used', {}); used[names[0]] = (used[names[0]] || 0) + 1; keepSaved('quick_used', used); }
    } catch (e) { toast(e.message, null, null, 7000); } finally { button.disabled = false; }
  };
  const key = ([name, text, keys]) => h('button', { class: 'btn', type: 'button', title: keys ? `한글 단축키 ${keys}` : null, onclick: (e) => { if (making) { if (making.length < 20) { making.push(name); drawSets(); } } else run([name], e.currentTarget); } }, text);
  const used = saved('quick_used', {}), top = all.filter(([n]) => used[n] > 1).sort((a, b) => used[b[0]] - used[a[0]]).slice(0, 6);
  often.hidden = top.length < 3;
  fill(often, h('h2', null, '자주 쓴 기능'), h('div', { class: 'write-keys' }, top.map(key)));

  // 내 묶음: 늘 함께 하는 기능을 단추 하나로
  const drawSets = (focus) => {
    const mine = saved('quick_sets', []).filter((m) => m && Array.isArray(m.steps));
    const name = h('input', { class: 'input', type: 'text', maxlength: 20, placeholder: '묶음 이름 (예: 표 마무리)', 'aria-label': '묶음 이름', value: sets.querySelector('.input')?.value || '' });
    const save = () => {
      if (!making.length) { toast('아래에서 묶을 기능을 차례로 누르세요'); return; }
      const title = name.value.trim() || making.map(label).join(' + ').slice(0, 20);
      keepSaved('quick_sets', [...mine.filter((m) => m.name !== title), { name: title, steps: making }]); making = null; drawSets('new'); toast(`‘${title}’ 묶음을 만들었습니다`);
    };
    fill(sets, h('h2', null, '내 묶음'), making ? h('div', { class: 'write-making' },
      h('p', { class: 'write-target' }, '아래 기능을 할 차례대로 누르세요. 지금은 한글에서 실행되지 않습니다.'),
      making.length ? h('ol', null, making.map((n, i) => h('li', null, label(n), h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${label(n)} 빼기`, onclick: () => { making.splice(i, 1); drawSets(); } }, '✕')))) : null,
      name, h('div', { class: 'office-line' }, h('button', { class: 'btn primary', type: 'button', onclick: save }, '묶음 저장'), h('button', { class: 'btn ghost', type: 'button', onclick: () => { making = null; drawSets('new'); } }, '그만두기')))
      : [mine.map((m) => h('div', { class: 'write-item' }, h('button', { class: 'write-phrase', type: 'button', onclick: (e) => run(m.steps, e.currentTarget) }, m.name, h('span', { class: 'sub write-steps' }, m.steps.map(label).join(' → '))),
          h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${m.name} 묶음 지우기`, onclick: () => { const old = saved('quick_sets', []); keepSaved('quick_sets', old.filter((x) => x.name !== m.name)); drawSets('new'); toast('묶음을 지웠습니다', '되돌리기', () => { keepSaved('quick_sets', old); if (sets.isConnected) drawSets(); }); } }, '✕'))),
        h('button', { class: 'btn write-new', type: 'button', onclick: () => { making = []; drawSets(); sets.querySelector('.input')?.focus(); } }, '묶음 만들기')]);
    if (focus) sets.querySelector('.write-new')?.focus();
  };

  // 문서 살피기: 고칠 곳(답이 있는 것)과 확인할 곳(사람이 정할 것)
  const scan = async () => { const r = await api('hangul_text'); WRITE.doc = r.text; WRITE.docName = r.name; };
  const drawDoc = () => {
    const text = WRITE.doc, groups = new Map();
    for (const f of text == null ? [] : [...Writing.check(text).filter((x) => !x.tail), ...Writing.audit(text)]) { const id = `${Writing.fixId(f)}${f.to == null ? f.why : ''}`; if (WRITE.skip.has(id)) continue; const g = groups.get(id); if (g) g.times++; else groups.set(id, { ...f, id, times: 1 }); }
    const kinds = [...groups.values()], can = kinds.filter((f) => f.to != null), look = kinds.filter((f) => f.to == null);
    const mend = async (which, e) => {
      e.currentTarget.disabled = true;
      try {
        const name = WRITE.docName;
        await scan();                            // 살핀 뒤에 고쳐 쓴 글이 있을 수 있어 지금 글로 다시 셈한다
        if (WRITE.docName !== name) { toast(`지금 앞에 있는 문서는 ‘${WRITE.docName}’입니다. 고치지 않고 이 문서를 살폈습니다`, null, null, 7000); if (doc.isConnected) drawDoc(); return; }
        const { pairs, missed } = Writing.plan(WRITE.doc, new Set(which.map(Writing.fixId)));
        if (pairs.length) await api('hangul_replace', { pairs, document: name });
        await scan();
        const left = new Set(Writing.check(WRITE.doc).map(Writing.fixId)), fixed = which.filter((f) => !left.has(Writing.fixId(f))).length;
        toast(fixed === which.length ? `${fixed}가지를 고쳤습니다. 되돌리려면 한글에서 Ctrl+Z 를 누르세요` : `${fixed}가지를 고쳤고 ${which.length - fixed}가지는 남았습니다${missed.length ? '. 남은 것은 ‘보기’를 눌러 직접 고쳐 주세요' : ''}`, null, null, 7000);
      } catch (err) { toast(err.message, null, null, 7000); }
      if (doc.isConnected) drawDoc();
    };
    const show = (f) => h('button', { class: 'btn ghost', type: 'button', title: '한글에서 이 자리를 찾아 보여 줍니다. 여러 곳이면 누를 때마다 다음으로 갑니다', onclick: () => api('hangul_find', { text: f.times > 1 ? f.from.trim() : Writing.locate(text, f), document: WRITE.docName }).catch((e) => toast(e.message, null, null, 7000)) }, '보기');
    const line = (f) => h('div', { class: 'write-fix' }, h('div', { class: 'write-spot' }, f.to == null ? h('b', null, f.from) : [h('s', null, f.from), ' → ', h('b', null, f.to)], h('span', { class: 'sub' }, `${f.times > 1 ? `${f.times}곳. ` : ''}${f.why}`)),
      show(f), f.to == null ? null : h('button', { class: 'btn', type: 'button', onclick: (e) => mend([f], e) }, '고치기'), h('button', { class: 'btn ghost', type: 'button', onclick: () => { WRITE.skip.add(f.id); drawDoc(); } }, '두기'));
    fill(doc, h('h2', null, '문서 살피기'), h('p', { class: 'sub write-note' }, '열린 문서 전체에서 공문서 표기와 맞춤법을 고치고, 빠진 번호·남은 빈칸·거꾸로 된 기간·닫지 않은 괄호를 찾아 줍니다. 글자 모양은 바뀌지 않습니다.'),
      h('div', { class: 'office-line' }, h('button', { class: text == null ? 'btn primary' : 'btn', type: 'button', onclick: async (e) => { const b = e.currentTarget; b.disabled = true; try { await scan(); drawDoc(); } catch (err) { toast(err.message, null, null, 7000); b.disabled = false; } } }, text == null ? '문서 살피기' : '다시 살피기'),
        can.length > 1 ? h('button', { class: 'btn primary', type: 'button', onclick: (e) => mend(can, e) }, `${can.length}가지 모두 고치기`) : null),
      text == null ? null : [h('p', { class: 'write-target' }, `살핀 문서: ${WRITE.docName}`), kinds.length ? null : h('p', { class: 'sub' }, '규칙으로 찾은 곳이 없습니다.'),
        can.length ? [h('h3', null, `고칠 곳 ${can.length}가지`), can.slice(0, 100).map(line)] : null, look.length ? [h('h3', null, `확인할 곳 ${look.length}가지`), look.slice(0, 100).map(line)] : null]);
  };
  const check = h('button', { class: 'btn ghost', type: 'button', onclick: async () => { check.disabled = true; try { const r = await api('hangul_link'); toast(`연결되었습니다. ${r.version}, ‘${r.name}’`, null, null, 7000); } catch (e) { toast(e.message, null, null, 9000); } finally { check.disabled = false; } } }, '연결 확인');
  watchTarget(linked, (name) => (name ? `‘${name}’에 실행합니다. 되돌리려면 한글에서 Ctrl+Z 를 누르세요.` : '열려 있는 한글 문서가 없습니다. 한글에서 문서를 열어 주세요.'));
  fill(panel, h('div', { class: 'write-put write-link' }, linked, check), doc, sets, often,
    QUICK.map(([title, hint, items]) => h('section', { class: 'sign-group' }, h('h2', null, title), hint ? h('p', { class: 'sub write-note' }, hint) : null, h('div', { class: 'write-keys' }, items.map(key)))));
  drawDoc(); drawSets();
}

// ---------------------------------------------------------------- 공문: 편람의 짜임(관련·본문·항목·붙임·끝)대로
function officialPanel(panel) {
  const FIELDS = ['to', 'title', 'refs', 'text', 'items', 'files'], from = (k) => Object.fromEntries(FIELDS.map((f) => [f, String(k[f] || '')]));
  const mine = saved('my_official', []).filter((m) => m && typeof m.name === 'string'), kinds = [...Writing.KINDS, ...mine], first = Writing.KINDS.length;
  if (!WRITE.official) { const old = saved('official_draft', {}); WRITE.kind = 0; WRITE.official = from(old.v ? old.v : kinds[0]); }
  if (!kinds[WRITE.kind]) WRITE.kind = 0;
  const remember = () => settingSoon('official_draft', () => JSON.stringify({ v: WRITE.official }), 800);
  const v = WRITE.official, out = h('pre', { class: 'write-sheet', tabindex: '0', 'aria-label': '만든 공문' }), notes = h('div', { class: 'write-found', 'aria-live': 'polite' });
  let made;
  const draw = () => {
    remember();
    made = Writing.compose(v);
    out.textContent = `${made.head}\n${made.body}`;
    const found = Writing.check(made.body).concat(Writing.check(v.title)), can = found.some((f) => f.to != null);
    fill(notes, found.length ? [h('div', { class: 'office-line' }, h('h2', null, `다듬을 곳 ${found.length}`), can ? h('button', { class: 'btn', type: 'button', onclick: () => { for (const k of ['title', 'refs', 'text', 'items', 'files']) v[k] = Writing.apply(v[k], Writing.check(v[k]).filter((f) => !f.tail)); officialPanel(panel); } }, '모두 고치기') : null),
      found.map((f) => h('p', { class: 'sub' }, f.to == null ? f.from : `${f.from} → ${f.to}`, ` · ${f.why}`))] : null);
  };
  const field = (key, label, hint, rows) => { const box = h(rows ? 'textarea' : 'input', { class: 'input', id: `official-${key}`, rows: rows || null, type: rows ? null : 'text', value: v[key], placeholder: hint, oninput: () => { v[key] = box.value; draw(); } }); return h('div', { class: 'field' }, h('label', { for: `official-${key}` }, label), box); };
  const again = () => { officialPanel(panel); panel.querySelector('.write-kind select')?.focus(); };
  const undo = (say, old, kind) => toast(say, '되돌리기', () => { WRITE.official = old; WRITE.kind = kind; if ($('.write')) writePage(); });
  const pick = h('select', { class: 'input', 'aria-label': '공문 종류', onchange: () => {
    const kind = WRITE.kind, next = Number(pick.value), base = from(kinds[kind]), fresh = from(kinds[next]), old = { ...v };
    if (next >= first) { WRITE.official = fresh; undo('내 틀을 불러왔습니다', old, kind); }
    else for (const key of FIELDS) if (v[key] === base[key] || !v[key].trim()) v[key] = fresh[key];       // 이미 고쳐 쓴 칸은 그대로 둔다
    WRITE.kind = next; again();
  } }, kinds.map((k, i) => h('option', { value: i, selected: i === WRITE.kind }, i < first ? k.name : `내 틀: ${k.name}`)));
  const keep = () => {
    const name = (v.title.trim() || kinds[WRITE.kind].name).slice(0, 40);
    keepSaved('my_official', [...mine.filter((m) => m.name !== name), { name, ...v }]); WRITE.kind = first + mine.filter((m) => m.name !== name).length; again(); toast(`‘${name}’을(를) 내 틀로 저장했습니다`);
  };
  fill(panel, h('div', { class: 'office-line write-kind' }, pick, h('button', { class: 'btn ghost', type: 'button', onclick: () => { const old = { ...v }; WRITE.official = from(kinds[WRITE.kind]); again(); undo('처음 글로 바꿨습니다', old, WRITE.kind); } }, '처음부터'),
    h('button', { class: 'btn ghost', type: 'button', title: '지금 적은 것을 다음에 다시 쓰도록 제목 이름으로 저장합니다', onclick: keep }, '내 틀로 저장'),
    WRITE.kind >= first ? h('button', { class: 'btn ghost', type: 'button', onclick: () => { keepSaved('my_official', mine.filter((m) => m !== kinds[WRITE.kind])); WRITE.kind = 0; again(); toast('내 틀을 지웠습니다', '되돌리기', () => { keepSaved('my_official', mine); if ($('.write')) writePage(); }); } }, '틀 지우기') : null),
    field('to', '수신', '○○○장관(○○○과장). 여럿이면 수신자 참조'), field('title', '제목'), field('refs', '관련 문서 (한 줄에 하나)', '○○부 ○○과-123(2026. 1. 5., “○○ 협조 요청”)호', 1), field('text', '본문 (한 줄이 한 문단)', '', 3), field('items', '세부 항목 (한 줄에 하나)', '일시: 2026. 1. 5.(월) 14:00', 4), field('files', '붙임 (한 줄에 하나)', '○○ 계획 1부', 2),
    out, notes, h('div', { class: 'office-line' }, S.hangul_ok ? h('button', { class: 'btn primary', type: 'button', onclick: () => toHangul(made.body) }, '본문을 한글에 넣기') : null,
      h('button', { class: S.hangul_ok ? 'btn' : 'btn primary', type: 'button', onclick: () => copy(made.body) }, '본문 복사'), h('button', { class: 'btn', type: 'button', onclick: () => copy(v.title) }, '제목 복사'),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => copy(`${made.head}\n${made.body}`) }, '전체 복사')),
    h('p', { class: 'sub write-note' }, '「행정업무의 운영 및 혁신에 관한 규정 시행규칙」 제2조·제4조와 행정안전부 「2025 행정업무운영 편람」의 작성 기준을 따릅니다. 기관에 따로 정한 기준이 있으면 그것이 먼저입니다.'));
  draw();
}

// ---------------------------------------------------------------- 표
function tablePanel(panel) {
  const set = WRITE.tableSet, view = h('div', { class: 'write-table' }), notes = h('div', { 'aria-live': 'polite' }), chips = h('div', { class: 'chips', role: 'group', 'aria-label': '표 정리' });
  let made = { rows: [], right: [], notes: [] };
  const draw = () => {
    made = Writing.tidy(Writing.tableOf(WRITE.table), set);
    fill(chips, [['head', '첫 줄이 제목'], ['comma', '천 단위 쉼표'], ['sum', '합계 줄'], ['across', '합계 칸'], ['order', '연번'], ['flip', '줄·칸 바꾸기']].map(([key, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(!!set[key]), onclick: () => { set[key] = !set[key]; draw(); [...chips.children].find((b) => b.textContent === label)?.focus(); } }, label)));
    fill(view, made.rows.length ? h('table', null, made.rows.slice(0, 60).map((r, i) => h('tr', null, r.map((c, k) => h(set.head && !i ? 'th' : 'td', { class: made.right.includes(k) && (i || !set.head) ? 'num' : null }, c))))) : h('p', { class: 'sub' }, '붙여 넣으면 여기에 표로 보입니다.'));
    fill(notes, made.notes.map((n) => h('p', { class: 'office-warn' }, n)), made.rows.length > 60 ? h('p', { class: 'sub' }, `모두 ${made.rows.length}줄 가운데 60줄만 보여 드립니다.`) : null);
    for (const b of buttons) b.disabled = !made.rows.length;
  };
  const put = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
    put.disabled = true;
    try { await api('hangul_table', { rows: made.rows, right: made.right, head: !!set.head }); toast('표를 넣었습니다. 되돌리려면 한글에서 Ctrl+Z 를 누르세요'); } catch (e) { toast(e.message, '표 복사', () => copyTable(made.rows, made.right), 9000); } finally { put.disabled = false; }
  } }, '한글에 표로 넣기');
  const copyIt = h('button', { class: S.hangul_ok ? 'btn' : 'btn primary', type: 'button', onclick: () => copyTable(made.rows, made.right) }, '표 복사');
  const buttons = [put, copyIt];
  const box = h('textarea', { class: 'input', rows: 6, value: WRITE.table, 'aria-label': '표로 만들 내용', spellcheck: 'false', placeholder: '엑셀에서 복사한 셀을 붙여 넣으세요.\n직접 쓸 때는 쉼표나 | 로 칸을 나눕니다.\n구분, 인원, 금액\n1분기, 12, 1200000',
    oninput: () => { WRITE.table = box.value; draw(); } });
  const take = h('button', { class: 'btn', type: 'button', title: '한글에서 끌어 고른 글을 표로 만듭니다', onclick: async () => { try { box.value = WRITE.table = (await api('hangul_take')).text; draw(); } catch (e) { toast(e.message, null, null, 7000); } } }, '한글에서 고른 글을 표로');
  const fromExcel = excelTake((text) => { box.value = WRITE.table = text; draw(); });
  fill(panel, S.hangul_ok || fromExcel ? h('div', { class: 'office-line' }, S.hangul_ok ? take : null, fromExcel) : null, box, chips, view, notes, h('div', { class: 'office-line' }, S.hangul_ok ? put : null, copyIt),
    h('p', { class: 'sub write-note' }, '합계 줄이 이미 있으면 맞는지 셈해 봅니다. ‘표 복사’로 한글에 붙일 때 창이 뜨면 ‘원본 형식 유지’를 고르세요.'));
  draw();
}

// ---------------------------------------------------------------- 여러 부 만들기: 양식의 {{이름}} 자리에 명단의 줄마다 한 부씩
function mergePanel(panel) {
  const m = WRITE.merge, out = h('div', { class: 'write-found', 'aria-live': 'polite' }), today = Writing.dateForms(ymd(new Date()))[0][1];
  let made = null;
  const choose = () => pickDocs(async (files) => {
    const f = files.find((x) => /\.hwpx$/i.test(x.path));
    if (!f) { toast('hwpx 양식을 골라 주세요. hwp 는 한글에서 hwpx 로 저장하면 됩니다'); return; }
    try { const r = await api('merge_fields', { path: f.path }); m.file = { path: f.path, name: r.name, fields: r.fields }; } catch (e) { toast(e.message, null, null, 7000); return; }
    if ($('.write')) writePage();
  }, false, 'hwp', '양식 고르기');
  const names = () => [...new Set(m.file.fields.map((f) => f.split(/[:：]/)[0].trim()))].filter((n) => !['연번', '오늘'].includes(n));
  const draw = () => {
    const table = Writing.tableOf(m.list);
    made = m.file?.fields.length && table.length > 1 ? Writing.mergeRows(m.file.fields, table, { file: m.name.trim(), today }) : null;
    go.disabled = !made;
    go.textContent = made ? `${made.copies.length}부 만들기` : '만들기';
    fill(out, !m.file || !m.list.trim() ? null : !m.file.fields.length ? null : !made ? h('p', { class: 'office-warn' }, '첫 줄은 칸 이름, 둘째 줄부터 명단이어야 합니다.') : [
      made.missing.length ? h('p', { class: 'office-warn' }, `명단에 없는 칸은 그대로 남습니다: ${made.missing.join(', ')}`) : null,
      made.blanks ? h('p', { class: 'office-warn' }, `빈 값이 ${made.blanks}곳 있습니다. 그 자리는 비워집니다.`) : null,
      made.wrong.length ? h('p', { class: 'office-warn' }, `표기를 바꾸지 못해 적힌 대로 넣습니다: ${made.wrong.slice(0, 5).join(', ')}${made.wrong.length > 5 ? ` 외 ${made.wrong.length - 5}곳` : ''}`) : null,
      h('p', { class: 'sub' }, `파일 이름: ${made.copies.slice(0, 3).map((c) => `${c.name || '이름없음'}.hwpx`).join(', ')}${made.copies.length > 3 ? ' …' : ''}`)]);
  };
  const go = h('button', { class: 'btn primary', type: 'button', onclick: async () => {
    go.disabled = true;
    try { const r = await api('merge_make', { path: m.file.path, copies: made.copies }); toast(`${r.count}부를 만들었습니다`, '폴더 열기', () => api('open', { path: r.folder }).catch((e) => toast(e.message)), 9000); } catch (e) { toast(e.message, null, null, 7000); } finally { go.disabled = !made; }
  } }, '만들기');
  const list = h('textarea', { class: 'input', rows: 6, id: 'merge-list', spellcheck: 'false', value: m.list, placeholder: '이름\t소속\t금액\n홍길동\t○○과\t1200000', oninput: () => { m.list = list.value; draw(); } });
  const file = h('input', { class: 'input', type: 'text', id: 'merge-name', value: m.name, placeholder: '비워 두면 연번과 첫 칸. 예: 위촉장_{{이름}}', oninput: () => { m.name = file.value; draw(); } });
  fill(panel, h('p', { class: 'sub write-note' }, '위촉장·수료증·안내문처럼 이름만 바뀌는 문서를 명단대로 한꺼번에 만듭니다. 한글 양식(hwpx)에서 바뀔 자리에 {{이름}}, {{소속}} 처럼 적어 저장해 두세요.'),
    h('div', { class: 'office-line' }, h('button', { class: m.file ? 'btn' : 'btn primary', type: 'button', onclick: choose }, m.file ? '다른 양식 고르기' : '양식 고르기'), m.file ? h('b', { class: 'write-file' }, m.file.name) : null),
    m.file ? m.file.fields.length ? [h('p', { class: 'write-target' }, `찾은 칸: ${m.file.fields.join(', ')}`), h('div', { class: 'office-line' }, h('button', { class: 'btn', type: 'button', title: '엑셀 첫 줄에 붙여 넣으세요', onclick: () => copy(names().join('\t'), '칸 이름') }, '칸 이름 복사 (엑셀 첫 줄용)'))]
      : h('p', { class: 'office-warn' }, '이 양식에는 {{이름}} 처럼 적은 칸이 없습니다. 한글에서 바뀔 자리에 적어 저장한 뒤 다시 골라 주세요.') : null,
    h('div', { class: 'field' }, h('label', { for: 'merge-list' }, '명단 (엑셀에서 첫 줄의 칸 이름까지 복사해 붙여 넣기)'), list, excelTake((text) => { list.value = m.list = text; draw(); })), h('div', { class: 'field' }, h('label', { for: 'merge-name' }, '파일 이름'), file), out, h('div', { class: 'office-line' }, go),
    h('p', { class: 'sub write-note' }, '명단에 없어도 되는 칸: {{연번}}, {{오늘}}. 표기를 바꾸려면 {{금액:쉼표}}, {{금액:한글}}, {{금액:공문}}, {{날짜:날짜}}, {{날짜:요일}}, {{날짜:한글날짜}} 처럼 적습니다. 양식은 그대로 두고 옆에 새 폴더를 만들어 저장합니다.'));
  draw();
}
