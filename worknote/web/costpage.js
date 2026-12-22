// SPDX-License-Identifier: AGPL-3.0-or-later
// 사무 도구의 '산출내역서' 화면. 셈은 costs.js, 엑셀은 PC 프로그램(worknote/sheets.py), 화면 도구(h, copy, setting 등)는 app.js 의 것을 쓴다.
'use strict';

const COST = { model: null, goal: '', keep: false, said: '' };
let costTimer = null;
const comma = (v) => (/^\d[\d,]*$/.test(String(v)) ? Number(String(v).replace(/,/g, '')).toLocaleString('ko-KR') : String(v));
const wonText = (n) => `${n.toLocaleString('ko-KR')}원`;

// 한글·엑셀에 표로 붙게 HTML 표와 탭으로 나눈 글을 함께 복사한다. right: 오른쪽으로 맞출 칸
async function copyTable(rows, right) {
  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  const html = `<table style="border-collapse:collapse">${rows.map((r, i) => `<tr>${r.map((v, c) => `<td style="border:1px solid #000;padding:3px 6px;text-align:${i && right.includes(c) ? 'right' : i ? 'left' : 'center'}${!i || i === rows.length - 1 ? ';font-weight:bold' : ''}">${esc(v)}</td>`).join('')}</tr>`).join('')}</table>`;
  const text = rows.map((r) => r.map((v) => String(v).replace(/[\t\r\n]+/g, ' ')).join('\t')).join('\n');
  try {
    await navigator.clipboard.write([new ClipboardItem({ 'text/html': new Blob([html], { type: 'text/html' }), 'text/plain': new Blob([text], { type: 'text/plain' }) })]);
    toast('표를 복사했습니다. 한글이나 엑셀에 붙여 넣으세요');
  } catch { copy(text); }
}
async function makeSheet(name, body, button) {
  button.disabled = true;
  try {
    const r = await api(name, body), file = r.path.split(/[\\/]/).pop();
    toast(r.opened ? `‘${file}’ 을 만들어 엽니다` : `‘${file}’ 을 저장했지만 열지 못했습니다. 엑셀이 있는지 확인해 주세요`, '폴더 열기', () => api('reveal', { path: r.path }).catch((e) => toast(e.message)));
  } catch (e) { toast(e.message); } finally { button.disabled = false; }
}
function saveCost() { clearTimeout(costTimer); costTimer = setTimeout(() => setting('cost_draft', JSON.stringify(COST.model)).catch(() => {}), 500); }
function loadCost() {
  try {
    const m = JSON.parse(S.settings.cost_draft || ''), base = Costs.blank(m.type);
    if (Costs.TYPES[m.type].groups.every((g) => Array.isArray(m.rows[g.key]))) return { ...base, ...m };
  } catch { /* 적던 것이 없다 */ }
  return Costs.blank('research');
}

function costPanel(panel) {
  COST.model ||= loadCost();
  const m = COST.model, T = Costs.TYPES[m.type], shown = {};
  const again = () => costPanel(panel);
  const changed = () => { saveCost(); paint(); };
  const text = (key, label, hint) => h('label', { class: 'field' }, h('span', null, label), h('input', { type: 'text', value: m[key], placeholder: hint || '', oninput: (e) => { m[key] = e.target.value; saveCost(); } }));
  const cell = (r, key, label, cls = 'num') => h('label', { class: 'cost-cell' }, h('span', { 'aria-hidden': 'true' }, label), h('input', { class: `input ${cls}`, type: 'text', inputmode: cls === 'num' ? 'decimal' : null, value: key === 'unit' ? comma(r[key]) : r[key], 'aria-label': label,
    oninput: (e) => { r[key] = e.target.value; changed(); }, onblur: (e) => { if (key === 'unit') e.target.value = comma(r[key]); } }));
  const group = (g) => h('section', { class: 'cost-group' },
    h('div', { class: 'office-head' }, h('h2', null, g.name), h('span', { class: 'grow' }), shown[g.key] = h('strong', { class: 'cost-sum' })),
    h('div', { class: 'cost-row cost-heads', 'aria-hidden': 'true' }, ['세목', ...g.heads, '금액(원)', '비고', ''].map((t) => h('span', null, t))),
    m.rows[g.key].map((r, i) => h('div', { class: 'cost-row' }, cell(r, 'name', '세목', ''), cell(r, 'unit', g.heads[0]), cell(r, 'qty', g.heads[1]), cell(r, 'dur', g.heads[2]), cell(r, 'pct', g.heads[3]),
      shown[`${g.key}${i}`] = h('span', { class: 'cost-amount' }), cell(r, 'note', '비고', ''),
      h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${r.name || g.name} 줄 빼기`, onclick: () => { m.rows[g.key].splice(i, 1); saveCost(); again(); } }, '✕'))),
    h('button', { class: 'linkish', type: 'button', onclick: () => { m.rows[g.key].push(Costs.blankRow()); saveCost(); again(); panel.querySelectorAll('.cost-group')[T.groups.indexOf(g)].querySelector('.cost-row:last-of-type .input').focus(); } }, `+ ${g.name} 줄`));
  const adds = T.adds.map((a) => h('div', { class: 'cost-line' }, h('label', { class: 'cost-rate' }, h('span', null, a.name),
    h('input', { class: 'input num', type: 'text', inputmode: 'decimal', value: m.rates[a.key] ?? '', placeholder: String(Costs.calc({ ...m, rates: {} }).adds.find((x) => x.key === a.key).rate), 'aria-label': `${a.name} 비율(%)`, oninput: (e) => { m.rates[a.key] = e.target.value; changed(); } }), '%'),
  h('span', { class: 'sub grow' }, a.why), shown[`${a.key}!`] = h('span', { class: 'cost-warn' }), shown[a.key] = h('strong')));
  const totals = h('div', { class: 'cost-totals', 'aria-live': 'polite' });

  function paint() {
    const c = Costs.calc(m), money = (n) => n.toLocaleString('ko-KR');
    for (const g of c.groups) { shown[g.key].textContent = wonText(g.sum); g.amounts.forEach((v, i) => { shown[`${g.key}${i}`].textContent = money(v); }); }
    for (const a of c.adds) { shown[a.key].textContent = wonText(a.amount); shown[`${a.key}!`].textContent = a.warn; }
    const line = (name, v, note) => h('div', { class: 'cost-line' }, h('span', null, name), h('span', { class: 'sub grow' }, note || ''), h('strong', null, v));
    totals.replaceChildren(line('합계', wonText(c.total)), c.trimmed ? line('단수 정리', `-${wonText(c.trimmed)}`, `${money(c.cut)}원 미만 버림`) : '',
      m.vat ? line('부가가치세', wonText(c.vat), `공급가액 ${wonText(c.supply)}의 10%`) : '',
      h('div', { class: 'cost-line cost-grand' }, h('span', null, '총액'), h('span', { class: 'sub grow' }, window.Office && c.grand ? `일금 ${Office.hanAmount(c.grand)}원정` : ''), h('strong', null, wonText(c.grand))));
  }
  const pick = (label, value, options, set) => h('label', { class: 'cost-pick' }, h('span', { class: 'sub' }, label), h('select', { class: 'input', onchange: (e) => { set(e.target.value); saveCost(); again(); } }, options.map(([v, name]) => h('option', { value: v, selected: String(v) === String(value) }, name))));
  const goal = h('input', { class: 'input', type: 'text', value: COST.goal, placeholder: '예: 5천만, 33,000,000', 'aria-label': '맞출 총액', oninput: (e) => { COST.goal = e.target.value; }, onkeydown: (e) => { if (e.key === 'Enter') fit(); } });
  const fit = () => {
    const r = Costs.fit(m, COST.goal, COST.keep), before = JSON.stringify(m);
    if (r.error) { COST.said = r.error; again(); return; }
    COST.model = r.model;
    COST.said = `총액 ${wonText(r.result.grand)}으로 채웠습니다.${r.left ? ` 단수 정리 때문에 ${wonText(r.left)}이 남습니다.` : ''} 단가를 확인하고 필요하면 고치세요.`;
    saveCost(); again();
    toast('단가를 채웠습니다', '되돌리기', () => { COST.model = JSON.parse(before); COST.said = ''; saveCost(); if (panel.isConnected) again(); });
  };
  const excel = h('button', { class: 'btn primary', type: 'button', onclick: () => {
    const c = Costs.calc(m);
    makeSheet('cost_xlsx', { title: m.title, name: T.name, period: m.period, dept: m.dept, basis: `근거: ${T.basis}`, cut: c.cut, vat: m.vat,
      groups: T.groups.map((g) => ({ key: g.key, name: g.name, heads: g.heads, rows: m.rows[g.key].map((r) => ({ name: r.name, note: r.note, ...Object.fromEntries(['unit', 'qty', 'dur', 'pct'].map((k) => [k, Costs.number(r[k])])) })) })),
      adds: c.adds.map((a) => ({ key: a.key, name: a.name, rate: a.rate, base: a.base, why: a.why })) }, excel);
  } }, '엑셀로 만들기');

  panel.replaceChildren(h('div', { class: 'cost' },
    h('div', { class: 'cost-top' },
      pick('용역 종류', m.type, Object.entries(Costs.TYPES).map(([k, t]) => [k, t.name]), (v) => { COST.model = { ...Costs.blank(v), title: m.title, period: m.period, dept: m.dept, vat: m.vat, cut: m.cut }; COST.said = ''; }),
      m.type === 'service' ? pick('일반관리비 상한', m.service, Costs.SERVICES.map(([name, max], i) => [i, `${name} ${max}%`]), (v) => { m.service = +v; delete m.rates.admin; }) : null,
      pick('단수 정리', m.cut, Costs.CUTS.map((c) => [c, c === 1 ? '안 함' : `${c.toLocaleString('ko-KR')}원 미만 버림`]), (v) => { m.cut = +v; }),
      h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: m.vat, onchange: (e) => { m.vat = e.target.checked; changed(); } }), '부가가치세 10%'),
      h('span', { class: 'grow' }),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => { const old = m; COST.model = Costs.blank(m.type); COST.said = ''; saveCost(); again(); toast('새로 시작합니다', '되돌리기', () => { COST.model = old; saveCost(); if (panel.isConnected) again(); }); } }, '새로 쓰기')),
    h('div', { class: 'cost-info' }, text('title', '용역명'), text('period', '용역 기간', '예: 계약일부터 6개월'), text('dept', '요청 부서')),
    h('div', { class: 'cost-fit' }, h('strong', null, '총액에 맞춰 단가 채우기'), goal, h('button', { class: 'btn', type: 'button', onclick: fit }, '채우기'),
      h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: COST.keep, onchange: (e) => { COST.keep = e.target.checked; } }), '적어 둔 인건비 단가는 그대로'),
      COST.said ? h('p', { class: 'office-why', role: 'status' }, COST.said) : null),
    T.groups.map(group), h('section', { class: 'cost-group' }, h('h2', null, '덧붙는 비용'), adds), totals,
    h('p', { class: 'office-why' }, `${T.basis}. 비율 칸을 비우면 흐린 글씨의 값으로 셈합니다. 인건비 단가는 그해 공표된 기준단가를 넣고, 기관 내규의 한도가 더 낮으면 그 값을 쓰세요.`),
    h('div', { class: 'tool-bar' }, h('span', { class: 'sub' }, '적은 내용은 자동으로 남습니다.'), h('span', { class: 'grow' }), h('button', { class: 'btn', type: 'button', onclick: () => copyTable(Costs.table(m), [3]) }, '표 복사'), MOBILE ? null : excel)));
  paint();
}
