// SPDX-License-Identifier: AGPL-3.0-or-later
// 사무 도구 화면: 날짜와 기한 · 금액 표기 · 문자표 · 산출내역서 · 출장 증빙. 셈은 office.js, 화면 도구(h, copy, create 등)는 app.js 의 것을 쓴다.
'use strict';

const OFFICE = { tab: 'dates', start: '', n: '14', unit: 'day', dir: 'after', from: '', to: '', money: '', sign: '', signs: [] };
const OFFICE_TABS = {
  dates: { title: '날짜·기한', find: '날짜·기한 계산', intro: '주말과 공휴일을 빼고 기한과 근무일을 셉니다.', panel: datesPanel },
  money: { title: '금액', find: '금액 한글 표기', intro: '숫자와 한글 금액을 서로 바꾸고, 둘을 함께 적은 금액이 맞는지 봅니다.', panel: moneyPanel },
  signs: { title: '문자표', find: '문자표 (특수 기호)', intro: '기호를 누르면 복사됩니다. 한글이나 워드에서 Ctrl+V 로 붙여 넣으세요.', panel: signsPanel },
  cost: { title: '산출내역서', find: '용역 산출내역서 만들기', intro: '용역 원가를 셈하고 산출내역서를 만듭니다.', panel: (p) => costPanel(p) },
  ...(typeof window.LOCAL_API === 'function' ? {} : { receipt: { title: '출장 증빙', find: '출장 증빙 정리', intro: '영수증을 붙이면 날짜와 금액을 읽어 출장별로 정리합니다.', panel: (p) => receiptPanel(p) } }),
};

function officePage() {
  const { tab } = OFFICE, keys = Object.keys(OFFICE_TABS);
  const pick = (key) => { OFFICE.tab = key; officePage(); };
  const tabs = h('div', { class: 'tool-tabs', role: 'tablist', 'aria-label': '사무 도구' }, keys.map((key, i) => h('button', {
    class: 'tool-tab', type: 'button', role: 'tab', id: `office-${key}`, 'aria-selected': String(key === tab), 'aria-controls': 'office-panel', tabindex: key === tab ? '0' : '-1',
    onclick: () => { pick(key); $(`#office-${key}`).focus(); },
    onkeydown: (e) => {
      if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
      const next = keys[(i + (e.key === 'ArrowRight' ? 1 : keys.length - 1)) % keys.length];
      pick(next); $(`#office-${next}`).focus();
    } }, OFFICE_TABS[key].title)));
  const panel = h('div', { id: 'office-panel', role: 'tabpanel', 'aria-labelledby': `office-${tab}` });
  fill(main, h('div', { class: 'page office' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '사무 도구')), h('p', { class: 'sub', style: 'margin:6px 0 0' }, OFFICE_TABS[tab].intro))),
    tabs, panel));
  if (tabs.scrollWidth > tabs.clientWidth) $(`#office-${tab}`).scrollIntoView({ block: 'nearest', inline: 'center' });      // 좁은 창에서 뒤쪽 탭을 골랐을 때
  if (!window.Office) panel.append(h('p', { class: 'office-warn' }, '이 기기의 브라우저가 오래되어 사무 도구를 쓸 수 없습니다. 기기나 브라우저를 업데이트해 주세요.'));
  else OFFICE_TABS[tab].panel(panel);
}
function openOffice(tab) { OFFICE.tab = tab; go('office'); }

// ---------------------------------------------------------------- 날짜·기한
function holidayGap(dates) {                     // 공휴일 자료에 없는 때의 날짜를 셈하면 알린다
  const gap = Office.holGap(Office.HOLIDAYS, dates);
  return gap ? h('p', { class: 'office-warn' }, `공휴일 자료가 ${gap.first.slice(0, 4)}년부터 ${gap.last.slice(0, 4)}년까지만 있어 그 밖의 공휴일은 빼지 못했습니다. 달력에서 확인하세요.`) : '';
}
function datesPanel(panel) {
  const today = ymd(new Date()), hol = Office.HOLIDAYS;
  for (const key of ['start', 'from', 'to']) OFFICE[key] ||= today;
  const due = h('div', { class: 'office-out', 'aria-live': 'polite' }), gap = h('div', { class: 'office-out', 'aria-live': 'polite' });
  const drawDue = () => {
    const n = Math.min(3650, parseInt(OFFICE.n.replace(/\D/g, ''), 10));      // 근무일은 하루씩 세므로 10년까지만
    const back = OFFICE.dir === 'before';
    const r = Number.isFinite(n) ? Office.addDays(OFFICE.start, back ? -n : n, OFFICE.unit, hol, back) : null;
    if (!r) { fill(due, h('p', { class: 'sub' }, '기준일과 날수를 넣으세요.')); return; }
    const last = r.prev || r.next || r.date;
    const task = h('input', { class: 'input', type: 'text', placeholder: '무엇을 해야 하나요', 'aria-label': '할 일' });
    const add = async (e) => {
      e.preventDefault();
      if (!task.value.trim()) { task.focus(); return; }
      await create('actions', { meeting_id: 0, task: task.value.trim(), due: last });
      task.value = '';
      toast('할 일에 넣었습니다', '홈에서 보기', () => go('home'));
    };
    fill(due, 
      h('div', { class: 'office-big' }, Office.dotDate(r.date), h('span', { class: 'sub' }, Office.dueTag(r, today, hol))),
      h('p', { class: 'office-why' }, `${Office.dotDate(OFFICE.start)}${back ? '에서 거꾸로' : '부터'} ${n}${OFFICE.unit === 'work' ? '근무일' : '일'} ${back ? '전' : '뒤'}입니다. 기준일은 세지 않았습니다.`),
      r.off ? h('p', { class: 'office-warn' }, r.prev ? `그날은 ‘${r.why}’입니다. 앞 근무일인 ${Office.dotDate(r.prev)}까지 마치는 것이 안전합니다.` : `그날은 ‘${r.why}’입니다. 기한이면 다음 근무일인 ${Office.dotDate(r.next)}까지입니다. (민법 제161조)`) : '',
      holidayGap([OFFICE.start, r.date, r.next, r.prev]),
      h('form', { class: 'office-task', onsubmit: add }, task, h('button', { class: 'btn', type: 'submit' }, `${when(last)} 기한으로 할 일에 넣기`)));
  };
  const drawGap = () => {
    const far = Math.abs(new Date(OFFICE.from) - new Date(OFFICE.to)) > 3.2e12;      // 연도를 적는 중(0002년)에 수십만 날을 세지 않게 (약 100년)
    const r = far ? null : Office.between(OFFICE.from, OFFICE.to, hol);
    fill(gap, ...(r ? [
      h('div', { class: 'office-big' }, `${r.days}일 차이`, h('span', { class: 'sub' }, `양 끝을 넣으면 ${r.inclusive}일, 그중 근무일 ${r.work}일`)),
      holidayGap([OFFICE.from, OFFICE.to])] : [h('p', { class: 'sub' }, '두 날짜를 넣으세요.')]));
  };
  const date = (key, label, draw) => h('input', { class: 'input', type: 'date', value: OFFICE[key], 'aria-label': label, oninput: (e) => { OFFICE[key] = e.target.value; draw(); } });
  const choose = (key, label, options) => h('span', { class: 'chips', role: 'group', 'aria-label': label }, options.map(([value, name]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(OFFICE[key] === value),
    onclick: (e) => { OFFICE[key] = value; for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); drawDue(); } }, name)));
  fill(panel, h('div', { class: 'office-two' },
    h('section', null, h('h2', null, '기한 구하기'),
      h('div', { class: 'office-line' }, date('start', '기준일', drawDue),
        h('input', { class: 'input office-n', type: 'text', inputmode: 'numeric', value: OFFICE.n, 'aria-label': '날수', oninput: (e) => { OFFICE.n = e.target.value; drawDue(); } }),
        choose('unit', '세는 방법', [['day', '일'], ['work', '근무일']]), choose('dir', '방향', [['after', '뒤'], ['before', '전']])),
      due),
    h('section', null, h('h2', null, '두 날짜 사이'),
      h('div', { class: 'office-line' }, date('from', '시작일', drawGap), h('span', { class: 'sub' }, '~'), date('to', '끝날', drawGap)), gap)));
  drawDue(); drawGap();
}

// ---------------------------------------------------------------- 금액
function moneyPanel(panel) {
  const out = h('div', { class: 'office-out', 'aria-live': 'polite' });
  const row = ([label, text]) => h('div', { class: 'office-money' }, h('span', { class: 'sub' }, label), h('span', { class: 'v' }, text),
    h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${label} 복사`, onclick: () => copy(text) }, '복사'));
  const draw = () => {
    if (!OFFICE.money.trim()) { fill(out, h('p', { class: 'sub' }, '예: 1,234,000원, 일금 일백이십삼만사천원정, 2.5억, 금30,000원(금삼만원)')); return; }
    const r = Office.readMoney(OFFICE.money);
    if (!r) { fill(out, h('p', { class: 'office-warn' }, '금액으로 읽지 못했습니다. 숫자나 한글 금액만 적어 보세요.')); return; }
    const won = (v) => `${v.toLocaleString('ko-KR')}원`;
    if (!r.pair) { fill(out, ...Office.moneyForms(r.v).map(row)); return; }
    const [a, b] = r.pair, names = a.kind === b.kind ? ['앞', '괄호'] : [a.kind, b.kind];
    fill(out, 
      h('p', { class: r.same ? 'office-found' : 'office-warn' }, `${names[0]} ${won(a.v)}, ${names[1]} ${won(b.v)}. ${r.same ? '두 금액이 같습니다.' : '두 금액이 다릅니다. 어느 쪽이 맞는지 확인하세요.'}`),
      ...(r.same ? Office.moneyForms(r.v) : [a, b].flatMap((x, i) => Office.moneyForms(x.v).slice(0, 2).map(([label, text]) => [`${label}, ${names[i]} 기준`, text]))).map(row));
  };
  const input = h('input', { class: 'input office-amount', type: 'text', value: OFFICE.money, 'aria-label': '금액', placeholder: '숫자나 한글로 금액 적기', oninput: () => { OFFICE.money = input.value; draw(); } });
  fill(panel, input, out);
  draw();
}

// ---------------------------------------------------------------- 문자표
function signsPanel(panel) {
  const recent = h('section', { class: 'sign-group' }), out = h('div', { class: 'office-out' });
  const button = ([sign, name]) => h('button', { class: 'sign', type: 'button', title: name, 'aria-label': `${name} 복사`, onclick: async () => {
    OFFICE.signs = [[sign, name], ...OFFICE.signs.filter(([s]) => s !== sign)].slice(0, 16);
    await copy(sign, `‘${sign}’`);
    drawRecent();
  } }, sign);
  const drawRecent = () => {
    const at = [...recent.querySelectorAll('.sign')].indexOf(document.activeElement);
    fill(recent, h('h2', null, '최근에 쓴 기호'), h('div', { class: 'signs' }, OFFICE.signs.length ? OFFICE.signs.map(button) : h('span', { class: 'sub' }, '누른 기호가 여기에 모입니다.')));
    if (at >= 0) recent.querySelector('.sign')?.focus();
  };
  const draw = () => {
    const found = Office.findSigns(OFFICE.sign);
    fill(out, ...(found.length ? found.map(({ title, signs }) => h('section', { class: 'sign-group' }, h('h2', null, title), h('div', { class: 'signs' }, signs.map(button)))) : [h('p', { class: 'sub' }, '맞는 기호가 없습니다. ‘화살표’, ‘동그라미’, ‘제곱미터’처럼 이름으로 찾아보세요.')]));
  };
  const input = h('input', { class: 'input office-amount', type: 'search', value: OFFICE.sign, 'aria-label': '기호 찾기', placeholder: '이름으로 찾기 (예: 화살표, 제곱미터)', oninput: () => { OFFICE.sign = input.value; draw(); } });
  fill(panel, input, recent, out);
  drawRecent(); draw();
}
