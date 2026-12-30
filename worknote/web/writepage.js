// SPDX-License-Identifier: AGPL-3.0-or-later
// 한글 작성 도우미: 손이 자주 가는 한글 기능을 한 번에 실행하고, 공문과 표를 만들고, 글을 공문서 표기에 맞게 다듬어 한글에 넣는다.
// 셈은 writing.js 와 office.js, 한글 창에 넣는 일은 프로그램(hangul.py, hangulcom.py)이 하고, 화면 도우미(h, copy, api 등)는 app.js 의 것을 쓴다.
'use strict';

const WRITE = { tab: '', q: '', group: '', kind: 0, official: null, table: '', tableSet: { head: true, comma: true }, doc: null, date: '', money: '', head: '', skip: new Set(), draft: null };
const WRITE_TABS = { quick: '빠른 실행', official: '공문', table: '표', text: '글 다듬기', phrases: '문구', marks: '날짜·금액' };
const writeWide = window.matchMedia('(min-width: 1080px)');
writeWide.addEventListener('change', () => { if ($('.write')) writePage(); });
let writeSaving;

const myPhrases = () => { try { const got = JSON.parse(S.settings.my_phrases || '[]'); return Array.isArray(got) ? got.filter((x) => typeof x === 'string') : []; } catch { return []; } };
const saveMine = (list) => setting('my_phrases', JSON.stringify(list)).catch((e) => toast(e.message));
const writeMode = () => { const mode = S.settings.write_mode; return ['pad', 'copy'].includes(mode) || (mode === 'hangul' && S.hangul_ok) ? mode : S.hangul_ok ? 'hangul' : 'pad'; };
const draftText = () => (WRITE.draft ??= S.settings.write_draft || '');
function setDraft(text) {
  WRITE.draft = text;
  clearTimeout(writeSaving);
  writeSaving = setTimeout(() => setting('write_draft', text).catch(() => {}), 800);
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
  ({ quick: quickPanel, official: officialPanel, table: tablePanel, text: padPanel, phrases: phrasesPanel, marks: marksPanel })[now](panel);
}

// 누른 것이 어디로 갈지
function putBar() {
  const target = h('p', { class: 'write-target', 'aria-live': 'polite' });
  const modes = [...(S.hangul_ok ? [['hangul', '한글 문서']] : []), ['pad', '글판'], ['copy', '복사만']];
  const box = h('span', { class: 'chips', role: 'group', 'aria-label': '누르면 넣을 곳' });
  const draw = () => {
    fill(box, modes.map(([key, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(writeMode() === key), onclick: () => { setting('write_mode', key).catch(() => {}); draw(); box.querySelector('[aria-pressed="true"]')?.focus(); } }, label)));
    if (writeMode() === 'hangul') look(); else target.textContent = writeMode() === 'pad' ? '누르면 글판의 커서 자리에 들어갑니다.' : '누르면 복사됩니다. 한글에서 Ctrl+V 로 붙여 넣으세요.';
  };
  const look = async () => {
    let name;
    try { ({ name } = await api('hangul_where')); } catch { return; }
    if (writeMode() !== 'hangul') return;
    const said = name ? `누르면 ‘${name}’의 커서 자리에 들어갑니다.` : '열려 있는 한글 문서가 없습니다. 한글에서 문서를 열어 주세요.';
    if (target.textContent !== said) target.textContent = said;
  };
  const timer = setInterval(() => { if (!target.isConnected) clearInterval(timer); else if (!document.hidden && writeMode() === 'hangul') look(); }, 3000);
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
const quickUsed = () => { try { return JSON.parse(S.settings.quick_used || '{}') || {}; } catch { return {}; } };
function quickPanel(panel) {
  const often = h('section', { class: 'sign-group' }), doc = h('section', { class: 'sign-group write-doc' });
  const all = QUICK.flatMap(([, , items]) => items);
  const run = async (name, button) => {
    button.disabled = true;
    try {
      await api('hangul_run', { name });
      const used = quickUsed(); used[name] = (used[name] || 0) + 1;
      setting('quick_used', JSON.stringify(used)).catch(() => {});
    } catch (e) { toast(e.message, null, null, 7000); } finally { button.disabled = false; }
  };
  const key = ([name, label, keys]) => h('button', { class: 'btn', type: 'button', title: keys ? `한글 단축키 ${keys}` : null, onclick: (e) => run(name, e.currentTarget) }, label);
  const used = quickUsed(), top = all.filter(([n]) => used[n] > 1).sort((a, b) => used[b[0]] - used[a[0]]).slice(0, 6);
  often.hidden = top.length < 3;
  fill(often, h('h2', null, '자주 쓴 기능'), h('div', { class: 'write-keys' }, top.map(key)));
  const drawDoc = () => {
    const text = WRITE.doc, list = text == null ? [] : Writing.check(text).filter((f) => !f.tail);
    const kinds = [...new Map(list.map((f) => [Writing.fixId(f), f])).values()].filter((f) => !WRITE.skip.has(Writing.fixId(f)));
    const times = (f) => list.filter((g) => Writing.fixId(g) === Writing.fixId(f)).length;
    const mend = async (which, e) => {
      e.currentTarget.disabled = true;
      const { pairs, missed } = Writing.plan(text, new Set(which.map(Writing.fixId)));
      try {
        if (pairs.length) await api('hangul_replace', { pairs });
        WRITE.doc = (await api('hangul_text')).text;
        const left = new Set(Writing.check(WRITE.doc).map(Writing.fixId)), fixed = which.filter((f) => !left.has(Writing.fixId(f))).length;
        toast(fixed === which.length ? `${fixed}가지를 고쳤습니다. 되돌리려면 한글에서 Ctrl+Z 를 누르세요` : `${fixed}가지를 고쳤고 ${which.length - fixed}가지는 남았습니다${missed.length ? '. 남은 것은 한글에서 직접 고쳐 주세요' : ''}`, null, null, 7000);
      } catch (err) { toast(err.message, null, null, 7000); }
      if (doc.isConnected) drawDoc();
    };
    const can = kinds.filter((f) => f.to != null);
    fill(doc, h('h2', null, '문서 전체 다듬기'), h('p', { class: 'sub write-note' }, '열린 문서에서 날짜·시각·금액 표기, 요일, 맞춤법, 어려운 말을 찾아 글자 모양은 그대로 두고 고칩니다.'),
      h('div', { class: 'office-line' }, h('button', { class: text == null ? 'btn primary' : 'btn', type: 'button', onclick: async (e) => {
        const b = e.currentTarget; b.disabled = true;
        try { WRITE.doc = (await api('hangul_text')).text; drawDoc(); } catch (err) { toast(err.message, null, null, 7000); b.disabled = false; }
      } }, text == null ? '문서 살피기' : '다시 살피기'), can.length > 1 ? h('button', { class: 'btn primary', type: 'button', onclick: (e) => mend(can, e) }, `${can.length}가지 모두 고치기`) : null),
      text == null ? null : !kinds.length ? h('p', { class: 'sub' }, '규칙으로 찾은 고칠 곳이 없습니다.') : kinds.slice(0, 100).map((f) => h('div', { class: 'write-fix' },
        h('div', { class: 'write-spot' }, f.to == null ? h('b', null, f.from) : [h('s', null, f.from), ' → ', h('b', null, f.to)], h('span', { class: 'sub' }, `${times(f) > 1 ? `${times(f)}곳. ` : ''}${f.why}`)),
        f.to == null ? null : h('button', { class: 'btn', type: 'button', onclick: (e) => mend([f], e) }, '고치기'),
        h('button', { class: 'btn ghost', type: 'button', onclick: () => { WRITE.skip.add(Writing.fixId(f)); drawDoc(); } }, '두기'))));
  };
  fill(panel, h('p', { class: 'sub write-note' }, '누르면 한글의 커서나 고른 자리에 바로 실행합니다. 되돌리려면 한글에서 Ctrl+Z 를 누르세요.'), doc, often,
    QUICK.map(([title, hint, items]) => h('section', { class: 'sign-group' }, h('h2', null, title), hint ? h('p', { class: 'sub write-note' }, hint) : null, h('div', { class: 'write-keys' }, items.map(key)))));
  drawDoc();
}

// ---------------------------------------------------------------- 공문: 편람의 짜임(관련·본문·항목·붙임·끝)대로
function officialPanel(panel) {
  const kinds = Writing.KINDS, from = (k) => ({ to: k.to || '', title: k.title, refs: '', text: k.text, items: k.items, files: k.files });
  WRITE.official ||= from(kinds[WRITE.kind]);
  const v = WRITE.official, out = h('pre', { class: 'write-sheet', tabindex: '0', 'aria-label': '만든 공문' }), notes = h('div', { class: 'write-found', 'aria-live': 'polite' });
  let made;
  const draw = () => {
    made = Writing.compose(v);
    out.textContent = `${made.head}\n${made.body}`;
    const found = Writing.check(made.body).concat(Writing.check(v.title)), can = found.some((f) => f.to != null);
    fill(notes, found.length ? [h('div', { class: 'office-line' }, h('h2', null, `다듬을 곳 ${found.length}`), can ? h('button', { class: 'btn', type: 'button', onclick: () => { for (const k of ['title', 'refs', 'text', 'items', 'files']) v[k] = Writing.apply(v[k], Writing.check(v[k]).filter((f) => !f.tail)); officialPanel(panel); } }, '모두 고치기') : null),
      found.map((f) => h('p', { class: 'sub' }, f.to == null ? f.from : `${f.from} → ${f.to}`, ` · ${f.why}`))] : null);
  };
  const field = (key, label, hint, rows) => { const box = h(rows ? 'textarea' : 'input', { class: 'input', id: `official-${key}`, rows: rows || null, type: rows ? null : 'text', value: v[key], placeholder: hint, oninput: () => { v[key] = box.value; draw(); } }); return h('div', { class: 'field' }, h('label', { for: `official-${key}` }, label), box); };
  const pick = h('select', { class: 'input', 'aria-label': '공문 종류', onchange: () => {
    const old = kinds[WRITE.kind], next = kinds[pick.value], base = from(old), fresh = from(next);
    for (const key of Object.keys(base)) if (v[key] === base[key] || !v[key].trim()) v[key] = fresh[key];       // 이미 고쳐 쓴 칸은 그대로 둔다
    WRITE.kind = Number(pick.value); officialPanel(panel); $('.write .write-kind select')?.focus();
  } }, kinds.map((k, i) => h('option', { value: i, selected: i === WRITE.kind }, k.name)));
  fill(panel, h('div', { class: 'office-line write-kind' }, pick, h('button', { class: 'btn ghost', type: 'button', onclick: () => { const old = v; WRITE.official = null; officialPanel(panel); toast('처음 글로 되돌렸습니다', '취소', () => { WRITE.official = old; if ($('.write')) writePage(); }); } }, '처음부터')),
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
  fill(panel, S.hangul_ok ? h('div', { class: 'office-line' }, take) : null, box, chips, view, notes, h('div', { class: 'office-line' }, S.hangul_ok ? put : null, copyIt),
    h('p', { class: 'sub write-note' }, '합계 줄이 이미 있으면 맞는지 셈해 봅니다. ‘표 복사’로 한글에 붙일 때 창이 뜨면 ‘원본 형식 유지’를 고르세요.'));
  draw();
}
