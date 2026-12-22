// SPDX-License-Identifier: AGPL-3.0-or-later
// 사무 도구 화면: 공문 표기 점검 · 글 가리기 · 날짜와 기한 · 금액 표기. 셈은 office.js, 화면 도구(h, copy, create 등)는 app.js 의 것을 쓴다.
// 붙여 넣은 글은 이 창에만 두고 저장하지 않는다('메모로 저장'을 누른 것만 남는다).
'use strict';

const OFFICE = { tab: 'proof', proof: '', mask: '', maskOff: {}, start: '', n: '14', unit: 'day', dir: 'after', from: '', to: '', money: '' };
const OFFICE_TABS = {
  proof: { title: '공문 표기', find: '공문 표기 점검', intro: '붙여 넣은 글에서 날짜·시각·금액·쌍점·요일·항목 기호·끝 표시를 살펴봅니다.', panel: proofPanel },
  hide: { title: '글 가리기', find: '글 속 개인정보 가리기', intro: '메일이나 게시판에 올리기 전에 글 속 개인정보를 가립니다.', panel: hidePanel },
  dates: { title: '날짜·기한', find: '날짜·기한 계산', intro: '주말과 공휴일을 빼고 기한과 근무일을 셉니다.', panel: datesPanel },
  money: { title: '금액', find: '금액 한글 표기', intro: '숫자와 한글 금액을 서로 바꾸고, 둘을 함께 적은 금액이 맞는지 봅니다.', panel: moneyPanel },
  cost: { title: '산출내역서', find: '용역 산출내역서 만들기', intro: '용역 원가를 셈하고 산출내역서를 만듭니다.', panel: (p) => costPanel(p) },
  ...(typeof window.LOCAL_API === 'function' ? {} : { receipt: { title: '출장 증빙', find: '출장 증빙 정리', intro: '영수증을 붙이면 날짜와 금액을 읽어 출장별로 정리합니다.', panel: (p) => receiptPanel(p) } }),
};
const PROOF_SAMPLE = '2026-11-4(화) 오후 2시에 회의를 개최하오니 필히 참석 바랍니다.\n참가비: 30000원\n붙임 : 회의자료 1부';
const PROOF_NOTES = ['금액 불일치', '없는 날짜'];       // 고친 글에 넣지 않고 알리기만 하는 것

function officePage() {
  const tab = OFFICE.tab, keys = Object.keys(OFFICE_TABS);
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
  main.replaceChildren(h('div', { class: 'page office' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '사무 도구')), h('p', { class: 'sub', style: 'margin:6px 0 0' }, OFFICE_TABS[tab].intro))),
    tabs, panel));
  if (!window.Office) panel.append(h('p', { class: 'office-warn' }, '이 기기의 브라우저가 오래되어 사무 도구를 쓸 수 없습니다. 기기나 브라우저를 업데이트해 주세요.'));
  else OFFICE_TABS[tab].panel(panel);
}
function openOffice(tab) { OFFICE.tab = tab; go('office'); }

// 적는 동안 결과를 조금 늦게 그린다 (긴 글에서 글자가 밀리지 않게)
function officeLater(fn) { let timer; return () => { clearTimeout(timer); timer = setTimeout(fn, 150); }; }
function officeResult(title, text, note) {
  return [h('div', { class: 'office-head' }, h('h2', null, title), h('span', { class: 'grow' }),
    h('button', { class: 'btn', type: 'button', onclick: () => copy(text) }, '복사'),
    h('button', { class: 'btn ghost', type: 'button', onclick: async () => {
      const saved = await create('notes', { title: '', body: text });
      toast('메모로 저장했습니다', '메모 보기', () => go('notes', saved.id));
    } }, '메모로 저장')),
  h('pre', { class: 'office-text' }, text), note ? h('p', { class: 'office-why' }, note) : null];
}

// ---------------------------------------------------------------- 공문 표기 점검
function proofPanel(panel) {
  const out = h('div', { class: 'office-out', 'aria-live': 'polite' });
  const easy = () => S.settings.office_easy === '1';
  const draw = () => {
    if (!OFFICE.proof.trim()) {
      out.replaceChildren(h('p', { class: 'sub' }, '글을 붙여 넣으면 고칠 곳과 고친 글이 여기에 나옵니다. ',
        h('button', { class: 'linkish', type: 'button', onclick: () => { input.value = OFFICE.proof = PROOF_SAMPLE; draw(); input.focus(); } }, '예시로 보기')));
      return;
    }
    const { fixed, issues } = Office.proofread(OFFICE.proof, { pure: easy() });
    const row = (x) => h('li', null,
      h('div', null, h('span', { class: 'office-kind' }, x.kind === '쉬운 말' ? '쉬운 말 (권장)' : x.kind),
        PROOF_NOTES.includes(x.kind) || x.note ? `${x.from}: ${x.to}` : [h('del', null, x.from), ' → ', h('strong', null, x.to)]),
      x.ctx ? h('div', { class: 'office-why' }, `${x.line}줄  ${x.ctx[0]}`, h('mark', null, x.from), x.ctx[1]) : null,
      h('div', { class: 'office-why' }, x.why));
    const rows = issues.map(row);
    out.replaceChildren(
      h('h2', null, issues.length ? `고칠 곳 ${issues.length}곳` : '표기 기준에 어긋난 곳을 찾지 못했습니다'),
      rows.length ? h('ul', { class: 'office-issues' }, rows.slice(0, 30)) : '',
      rows.length > 30 ? h('details', { class: 'office-more' }, h('summary', null, `${rows.length - 30}곳 더 보기`), h('ul', { class: 'office-issues' }, rows.slice(30))) : '',
      ...officeResult('고친 글', fixed, easy() ? '쉬운 말까지 바꾼 글입니다. 고유한 이름이나 인용한 글은 되돌려 주세요.' : null).filter(Boolean));
  };
  const input = h('textarea', { class: 'input', rows: 14, 'aria-label': '점검할 글', placeholder: '공문이나 보고서 본문을 붙여 넣으세요', value: OFFICE.proof });
  const later = officeLater(draw);
  input.addEventListener('input', () => { OFFICE.proof = input.value; later(); });
  panel.replaceChildren(h('div', { class: 'office-two' },
    h('div', { class: 'office-in' }, input,
      h('label', { class: 'check-line' }, h('input', { type: 'checkbox', class: 'check', checked: easy(), onchange: (e) => { setting('office_easy', e.target.checked ? '1' : '0').catch(() => {}); draw(); } }), '고친 글에 쉬운 말도 반영'),
      h('p', { class: 'office-why' }, '여기에 적은 글은 저장하지 않습니다.')),
    out));
  draw();
}

// ---------------------------------------------------------------- 글 가리기
function hidePanel(panel) {
  const out = h('div', { class: 'office-out', 'aria-live': 'polite' });
  const names = Object.fromEntries(Office.MASKS.map(([key, label]) => [key, label]));
  const draw = () => {
    if (!OFFICE.mask.trim()) { out.replaceChildren(h('p', { class: 'sub' }, '글을 붙여 넣으면 가린 글이 여기에 나옵니다.')); return; }
    const on = Object.fromEntries(Office.MASKS.map(([key]) => [key, !OFFICE.maskOff[key]]));
    const { text, counts } = Office.maskText(OFFICE.mask, on);
    const found = Object.entries(counts);
    const total = found.reduce((sum, [, n]) => sum + n, 0);
    out.replaceChildren(
      h('p', { class: 'office-found' }, total ? `${total}곳을 가렸습니다: ${found.map(([key, n]) => `${names[key]} ${n}`).join(', ')}` : '가릴 것을 찾지 못했습니다.'),
      ...officeResult('가린 글', text, '이름은 ‘성명’, ‘참석자’, ‘담당’ 같은 말 뒤에 있을 때만 찾습니다. 주소처럼 모양으로 찾을 수 없는 정보는 직접 확인하세요.'),
      counts.num ? h('p', { class: 'office-why' }, `구분 기호 없는 긴 숫자는 카드·계좌번호로 보고 가렸습니다. 문서 번호라면 ‘${names.num}’을 끄세요.`) : '');
  };
  const input = h('textarea', { class: 'input', rows: 12, 'aria-label': '가릴 글', placeholder: '성명: 홍길동, 연락처 010-1234-5678', value: OFFICE.mask });
  const later = officeLater(draw);
  input.addEventListener('input', () => { OFFICE.mask = input.value; later(); });
  panel.replaceChildren(h('div', { class: 'office-two' },
    h('div', { class: 'office-in' }, input,
      h('div', { class: 'chips', role: 'group', 'aria-label': '가릴 항목' }, Office.MASKS.map(([key, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(!OFFICE.maskOff[key]),
        onclick: (e) => { OFFICE.maskOff[key] = !OFFICE.maskOff[key]; e.currentTarget.setAttribute('aria-pressed', String(!OFFICE.maskOff[key])); draw(); } }, label))),
      h('p', { class: 'office-why' }, '여기에 적은 글은 저장하지 않습니다. ', MOBILE ? '파일은 PC 의 서무비서에서 가립니다.'
        : ['PDF·한글·엑셀 같은 파일은 ', h('button', { class: 'linkish', type: 'button', onclick: () => { V.tools.tab = 'mask'; go('tools'); } }, '문서 도구'), '에서 가립니다.'])),
    out));
  draw();
}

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
    if (!r) { due.replaceChildren(h('p', { class: 'sub' }, '기준일과 날수를 넣으세요.')); return; }
    const last = r.prev || r.next || r.date;
    const task = h('input', { class: 'input', type: 'text', placeholder: '무엇을 해야 하나요', 'aria-label': '할 일' });
    const add = async (e) => {
      e.preventDefault();
      if (!task.value.trim()) { task.focus(); return; }
      await create('actions', { meeting_id: 0, task: task.value.trim(), due: last });
      task.value = '';
      toast('할 일에 넣었습니다', '홈에서 보기', () => go('home'));
    };
    due.replaceChildren(
      h('div', { class: 'office-big' }, Office.dotDate(r.date), h('span', { class: 'sub' }, Office.dueTag(r, today, hol))),
      h('p', { class: 'office-why' }, `${Office.dotDate(OFFICE.start)}${back ? '에서 거꾸로' : '부터'} ${n}${OFFICE.unit === 'work' ? '근무일' : '일'} ${back ? '전' : '뒤'}입니다. 기준일은 세지 않았습니다.`),
      r.off ? h('p', { class: 'office-warn' }, r.prev ? `그날은 ‘${r.why}’입니다. 앞 근무일인 ${Office.dotDate(r.prev)}까지 마치는 것이 안전합니다.` : `그날은 ‘${r.why}’입니다. 기한이면 다음 근무일인 ${Office.dotDate(r.next)}까지입니다. (민법 제161조)`) : '',
      holidayGap([OFFICE.start, r.date, r.next, r.prev]),
      h('form', { class: 'office-task', onsubmit: add }, task, h('button', { class: 'btn', type: 'submit' }, `${when(last)} 기한으로 할 일에 넣기`)));
  };
  const drawGap = () => {
    const far = Math.abs(new Date(OFFICE.from) - new Date(OFFICE.to)) > 3.2e12;      // 연도를 적는 중(0002년)에 수십만 날을 세지 않게 (약 100년)
    const r = far ? null : Office.between(OFFICE.from, OFFICE.to, hol);
    gap.replaceChildren(...(r ? [
      h('div', { class: 'office-big' }, `${r.days}일 차이`, h('span', { class: 'sub' }, `양 끝을 넣으면 ${r.inclusive}일, 그중 근무일 ${r.work}일`)),
      holidayGap([OFFICE.from, OFFICE.to])] : [h('p', { class: 'sub' }, '두 날짜를 넣으세요.')]));
  };
  const date = (key, label, draw) => h('input', { class: 'input', type: 'date', value: OFFICE[key], 'aria-label': label, oninput: (e) => { OFFICE[key] = e.target.value; draw(); } });
  const choose = (key, label, options) => h('span', { class: 'chips', role: 'group', 'aria-label': label }, options.map(([value, name]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(OFFICE[key] === value),
    onclick: (e) => { OFFICE[key] = value; for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); drawDue(); } }, name)));
  panel.replaceChildren(h('div', { class: 'office-two' },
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
    if (!OFFICE.money.trim()) { out.replaceChildren(h('p', { class: 'sub' }, '예: 1,234,000원, 일금 일백이십삼만사천원정, 2.5억, 금30,000원(금삼만원)')); return; }
    const r = Office.readMoney(OFFICE.money);
    if (!r) { out.replaceChildren(h('p', { class: 'office-warn' }, '금액으로 읽지 못했습니다. 숫자나 한글 금액만 적어 보세요.')); return; }
    const won = (v) => `${v.toLocaleString('ko-KR')}원`;
    if (!r.pair) { out.replaceChildren(...Office.moneyForms(r.v).map(row)); return; }
    const [a, b] = r.pair, names = a.kind === b.kind ? ['앞', '괄호'] : [a.kind, b.kind];
    out.replaceChildren(
      h('p', { class: r.same ? 'office-found' : 'office-warn' }, `${names[0]} ${won(a.v)}, ${names[1]} ${won(b.v)}. ${r.same ? '두 금액이 같습니다.' : '두 금액이 다릅니다. 어느 쪽이 맞는지 확인하세요.'}`),
      ...(r.same ? Office.moneyForms(r.v) : [a, b].flatMap((x, i) => Office.moneyForms(x.v).slice(0, 2).map(([label, text]) => [`${label}, ${names[i]} 기준`, text]))).map(row));
  };
  const input = h('input', { class: 'input office-amount', type: 'text', value: OFFICE.money, 'aria-label': '금액', placeholder: '숫자나 한글로 금액 적기', oninput: () => { OFFICE.money = input.value; draw(); } });
  panel.replaceChildren(input, out);
  draw();
}
