// SPDX-License-Identifier: AGPL-3.0-or-later
// 사무 도구의 '출장 증빙' 화면 (PC 전용). 읽기 규칙은 receipts.js, 글자 인식과 엑셀은 PC 프로그램(worknote/receipts.py, sheets.py)이 한다.
'use strict';

const RECEIPT = { doc: null, files: [], seen: new Set(), poll: null, pick: '', list: null, merge: true };
const RECEIPT_MAX = 14 * 1024 * 1024;            // 한 번에 보낼 수 있는 크기
const receiptRow = (more = {}) => ({ date: '', content: '', kind: '교통비', amount: 0, end: '', file: '', check: false, others: [], ...more });
function saveReceipts() { settingSoon('receipt_draft', () => JSON.stringify(RECEIPT.doc), 500); }
function loadReceipts() {
  const doc = { user: '', dept: '', region: '', purpose: '', rows: [], links: {}, handled: [] };       // handled: 줄에 넣은 적이 있는 사진. 줄을 뺐어도 다시 켰을 때 또 넣지 않는다
  try {
    const old = JSON.parse(S.settings.receipt_draft || '');
    if (Array.isArray(old.rows)) return { ...doc, ...old, rows: old.rows.map((r) => receiptRow(r)) };
  } catch { /* 적던 것이 없다 */ }
  return doc;
}
const receiptBase64 = (file) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(',')[1] || ''); r.onerror = () => no(new Error('파일을 읽지 못했습니다.')); r.readAsDataURL(file); });

function receiptPanel(panel) {
  RECEIPT.doc ||= loadReceipts();
  const doc = RECEIPT.doc, today = ymd(new Date());
  RECEIPT.panel = panel;
  const again = () => { if (panel.isConnected) receiptPanel(panel); };
  RECEIPT.again = again;
  const changed = () => { saveReceipts(); drawTrips(); };

  // ------------------------------------------------ 영수증 붙이기
  async function addFiles(files) {
    for (const f of files) {
      if (f.size > RECEIPT_MAX) { toast(`‘${f.name}’ 이 너무 큽니다 (14MB 까지)`); continue; }
      try { await api('receipt_add', { name: f.name || '붙여 넣은 사진.png', data: await receiptBase64(f) }); } catch (e) { toast(`${f.name || '사진'}: ${e.message}`, null, null, 7000); }
    }
    watch();
  }
  async function watch() {
    if (RECEIPT.poll) return;
    RECEIPT.poll = true;
    try {
      for (;;) {
        const { files } = await api('receipt_poll');
        RECEIPT.files = files;
        for (const f of files) if (f.state === 'done' && !RECEIPT.seen.has(f.id)) { RECEIPT.seen.add(f.id); take(f); }
        const state = files.map((f) => f.id + f.state).join();       // 달라진 것이 있을 때만 다시 그린다. 적던 것이 끊기지 않게
        if (RECEIPT.panel.isConnected && state !== RECEIPT.drawn) RECEIPT.again();
        RECEIPT.drawn = state;
        if (files.every((f) => f.state === 'done')) break;
        await new Promise((ok) => setTimeout(ok, 700));
      }
    } catch (e) { toast(e.message); } finally { RECEIPT.poll = null; }
  }
  function take(f) {                             // 읽은 글에서 금액·날짜를 골라 줄에 넣는다
    if (doc.rows.some((r) => r.file === f.id)) return;
    doc.handled = [...doc.handled.filter((id) => RECEIPT.files.some((x) => x.id === id)), f.id];
    for (const got of Receipts.parseAll(f.text, today)) {
      const at = Receipts.sameRow(doc.rows, got);
      if (got.region && !doc.region) doc.region = got.region;
      if (at >= 0) {
        const r = doc.rows[at];
        Object.assign(r, { file: f.id, end: r.end || got.end });
        if (!r.amount) Object.assign(r, { amount: got.amount, others: got.others, check: true });
        continue;
      }
      if (got.date && got.amount && doc.rows.some((r) => r.file && r.file !== f.id && r.date === got.date && r.amount === got.amount && r.content === got.content)) toast(`날짜와 금액이 같은 내역이 이미 있습니다. 같은 영수증이면 하나를 빼 주세요 (${got.content}, ${wonText(got.amount)})`, null, null, 8000);
      doc.rows.push(receiptRow({ date: got.date, content: got.content, kind: got.kind, amount: got.amount, end: got.end, others: got.others, file: f.id, check: true }));
    }
    saveReceipts();
  }
  const picker = h('input', { type: 'file', multiple: true, hidden: true, accept: 'image/*,.pdf', onchange: (e) => { const list = [...e.target.files]; e.target.value = ''; addFiles(list); } });
  const drop = h('div', { class: 'dropzone receipt-drop',
    ondragover: (e) => { e.preventDefault(); drop.classList.add('over'); }, ondragleave: () => drop.classList.remove('over'),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove('over'); addFiles([...e.dataTransfer.files]); } },
  h('strong', null, '영수증 사진이나 PDF 를 끌어다 놓으세요'), h('span', null, '화면을 찍은 그림은 Ctrl+V 로 붙여 넣으세요. 하이패스 영수증은 여러 건이 한 그림에 있어도 건마다 읽습니다. 글자는 이 PC 안에서 읽고 밖으로 보내지 않습니다.'),
  h('div', { class: 'chips', style: 'justify-content:center' }, h('button', { class: 'btn', type: 'button', onclick: () => picker.click() }, '파일 고르기'),
    h('button', { class: 'btn ghost', type: 'button', onclick: () => { RECEIPT.list = RECEIPT.list == null ? '' : null; again(); } }, RECEIPT.list == null ? '이용내역 표에서 넣기' : '이용내역 표 닫기')), picker);
  const thumbs = RECEIPT.files.length ? h('div', { class: 'receipt-files' }, RECEIPT.files.map((f) => h('figure', { class: 'receipt-file' },
    h('button', { type: 'button', 'aria-label': `${f.name} 크게 보기`, onclick: () => zoom(f) }, h('img', { src: `/receipt?t=${TOKEN}&id=${f.id}`, alt: '', loading: 'lazy' })),
    h('figcaption', { title: f.name }, f.state === 'done' ? f.error || f.name : f.state === 'reading' ? '읽는 중…' : '차례를 기다리는 중'),
    h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${f.name} 빼기`, onclick: async () => { await api('receipt_drop', { id: f.id }); RECEIPT.files = RECEIPT.files.filter((x) => x !== f); for (const r of doc.rows) if (r.file === f.id) r.file = ''; changed(); again(); } }, '✕')))) : null;
  function zoom(f) {
    openScrim(h('div', { class: 'dialog receipt-zoom', role: 'dialog', 'aria-modal': 'true', 'aria-label': f.name }, h('img', { src: `/receipt?t=${TOKEN}&id=${f.id}`, alt: f.name }),
      f.text ? h('details', null, h('summary', null, '읽은 글자'), h('pre', { class: 'office-text' }, f.text.replace(/\f/g, '\n\n'))) : null, h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기'))));
    $('.receipt-zoom .btn').focus();
  }

  // ------------------------------------------------ 이용내역 표 (하이패스·코레일·카드)
  function listBox() {
    const out = h('div', { class: 'office-out' });
    const area = h('textarea', { class: 'input', rows: 6, 'aria-label': '이용내역 표', placeholder: '하이패스·코레일·카드사 누리집의 이용내역 표를 복사해 붙여 넣으세요. 엑셀(xlsx)·CSV 파일을 골라도 됩니다.', oninput: () => { RECEIPT.list = area.value; draw(); } });
    area.value = RECEIPT.list;
    const file = h('input', { type: 'file', hidden: true, accept: '.xlsx,.csv,.txt,.xls,.html', onchange: async (e) => {
      const f = e.target.files[0]; e.target.value = '';
      if (!f) return;
      try { RECEIPT.list = area.value = (await api('receipt_table', { name: f.name, data: await receiptBase64(f) })).text; draw(); } catch (err) { toast(err.message, null, null, 7000); }
    } });
    const draw = () => {
      if (!RECEIPT.list.trim()) { out.replaceChildren(); return; }
      const { rows, skipped } = Receipts.readTable(RECEIPT.list, today), all = RECEIPT.merge ? Receipts.mergeTolls(rows) : rows;
      if (!all.length) { fill(out, h('p', { class: 'office-warn' }, '날짜와 금액이 있는 줄을 찾지 못했습니다. 머리줄(날짜·금액)까지 함께 붙여 넣어 보세요.')); return; }
      const key = `${RECEIPT.merge}${RECEIPT.list}`;
      if (RECEIPT.picks?.key !== key) RECEIPT.picks = { key, list: all.map((r) => !doc.rows.some((x) => x.date === r.date && x.amount === r.amount)) };
      const picks = RECEIPT.picks.list;            // 사진을 읽는 동안 다시 그려도 고른 것이 그대로 있게
      const put = h('button', { class: 'btn primary', type: 'button', onclick: () => {
        doc.rows.push(...all.filter((_, i) => picks[i]).map((r) => receiptRow({ date: r.date, content: r.content, kind: r.kind, amount: r.amount })));
        RECEIPT.list = RECEIPT.picks = null; changed(); again();
      } });
      const count = () => { const n = picks.filter(Boolean).length; put.textContent = `고른 ${n}줄 넣기`; put.disabled = !n; };
      fill(out, h('p', { class: 'office-why' }, `${all.length}줄을 읽었습니다.${skipped ? ` 취소·합계처럼 내역이 아닌 ${skipped}줄은 뺐습니다.` : ''} 이미 적은 내역은 고르지 않았습니다.`),
        h('div', { class: 'receipt-list' }, all.map((r, i) => h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: picks[i], onchange: (e) => { picks[i] = e.target.checked; count(); } }), h('span', null, r.date), h('span', { class: 'grow' }, r.content), h('span', { class: 'sub' }, r.kind), h('strong', null, wonText(r.amount))))), put);
      count();
    };
    draw();
    return h('div', { class: 'receipt-import' }, area, h('div', { class: 'office-line' }, h('button', { class: 'btn', type: 'button', onclick: () => file.click() }, '파일에서 읽기'), file,
      h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: RECEIPT.merge, onchange: (e) => { RECEIPT.merge = e.target.checked; draw(); } }), '같은 날 통행료는 한 줄로')), out);
  }

  // ------------------------------------------------ 내역
  const line = (r) => {
    const mark = () => { box.classList.toggle('unsure', r.check); ok.hidden = !r.check; };
    const touch = (key, v) => { r[key] = v; changed(); };
    const amount = h('input', { class: 'input num', type: 'text', inputmode: 'numeric', value: r.amount ? comma(r.amount) : '', 'aria-label': '금액', placeholder: '금액', oninput: (e) => touch('amount', Math.floor(Costs.number(e.target.value))), onblur: (e) => { e.target.value = r.amount ? comma(r.amount) : ''; } });
    const ok = h('button', { class: 'btn', type: 'button', title: '영수증과 견줘 보고 맞으면 누르세요', onclick: () => { r.check = false; r.others = []; mark(); changed(); others.replaceChildren(); } }, '확인');
    const others = h('div', { class: 'receipt-others' }, r.check && r.others.length ? [h('span', { class: 'sub' }, '다른 금액'), r.others.map((v) => h('button', { class: 'chip', type: 'button', onclick: () => { r.others = [r.amount, ...r.others.filter((x) => x !== v)].filter(Boolean); r.amount = v; changed(); again(); } }, wonText(v)))] : null);
    const f = RECEIPT.files.find((x) => x.id === r.file);
    const box = h('div', { class: 'receipt-row' },
      h('input', { class: 'input', type: 'date', value: r.date, 'aria-label': '날짜', oninput: (e) => touch('date', e.target.value) }),
      h('select', { class: 'input', 'aria-label': '구분', onchange: (e) => touch('kind', e.target.value) }, Receipts.KINDS.map((k) => h('option', { value: k, selected: k === r.kind }, k))),
      h('input', { class: 'input', type: 'text', value: r.content, 'aria-label': '내용', placeholder: '내용', oninput: (e) => touch('content', e.target.value) }), amount,
      h('div', { class: 'receipt-acts' }, f ? h('button', { class: 'btn ghost', type: 'button', onclick: () => zoom(f) }, '사진') : null, ok,
        h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${r.content || '내역'} 빼기`, onclick: () => { const at = doc.rows.indexOf(r); doc.rows.splice(at, 1); changed(); again(); toast('내역을 뺐습니다', '되돌리기', () => { doc.rows.splice(at, 0, r); saveReceipts(); RECEIPT.again(); }); } }, '✕')), others);
    mark();
    return box;
  };

  // ------------------------------------------------ 출장별 합계와 엑셀
  const tripBox = h('div', { class: 'office-out' });
  const label = (t) => (t.start ? (t.start === t.end ? when(t.start) : `${when(t.start)} ~ ${when(t.end)}`) : '날짜 없는 내역');
  function drawTrips() {
    const all = Receipts.trips(doc.rows, doc.links);
    if (!all.length) { tripBox.replaceChildren(); return; }
    const chosen = all.find((t) => t.key === RECEIPT.pick) || all.filter((t) => t.start).at(-1) || all[0];
    const excel = h('button', { class: 'btn primary', type: 'button', onclick: () => {
      const rows = chosen.rows;
      makeSheet('receipt_xlsx', { user: doc.user, dept: doc.dept, region: doc.region, purpose: doc.purpose, label: chosen.start && chosen.end !== chosen.start ? `${chosen.start}_${chosen.end}` : chosen.start,
        rows: rows.map((r) => ({ date: r.date, content: r.content, kind: r.kind, amount: r.amount, check: r.check })), files: [...new Set(rows.map((r) => r.file).filter(Boolean))] }, excel);
    } }, all.length > 1 ? `${label(chosen)} 출장을 엑셀로` : '출장증빙서식 엑셀로 만들기');
    const link = (day, v) => { doc.links[day] = v; changed(); };
    fill(tripBox, h('div', { class: 'office-head' }, h('h2', null, all.length > 1 ? `출장 ${all.filter((t) => t.start).length}건` : '합계'), h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', onclick: () => copyTable([['출장일', '내역', ...Receipts.KINDS, '합계'], ...all.map((t) => [label(t), t.rows.map((r) => r.content).filter(Boolean).join(', '), ...t.sums.map((v) => v.toLocaleString('ko-KR')), t.total.toLocaleString('ko-KR')])], [2, 3, 4, 5, 6]) }, '표 복사'), excel),
    ...all.map((t, i) => h('div', { class: 'receipt-trip', 'aria-current': all.length > 1 && t === chosen ? 'true' : null },
      all.length > 1 ? h('input', { type: 'radio', name: 'trip', checked: t === chosen, 'aria-label': `${label(t)} 고르기`, onchange: () => { RECEIPT.pick = t.key; drawTrips(); } }) : null,
      h('div', { class: 'grow' }, h('strong', null, label(t)), h('span', { class: 'sub' }, `  ${Receipts.KINDS.map((k, n) => (t.sums[n] ? `${k} ${wonText(t.sums[n])}` : '')).filter(Boolean).join(', ')}`)),
      t.start && i && all[i - 1].start ? h('button', { class: 'linkish', type: 'button', onclick: () => link(t.start, true) }, '앞 출장과 합치기') : null,
      t.joined.map((d) => h('button', { class: 'linkish', type: 'button', onclick: () => link(d, false) }, `${when(d)}부터 나누기`)), h('strong', null, wonText(t.total)))),
    h('p', { class: 'office-why' }, `숙박비가 있으면 다음 날까지 한 출장으로 묶습니다.${doc.rows.some((r) => r.check) ? ' 확인하지 않은 금액과 날짜는 엑셀에서 노란 칸으로 나옵니다.' : ''}`));
  }

  const info = (key, name, hint) => h('label', { class: 'field' }, h('span', null, name), h('input', { type: 'text', value: doc[key], placeholder: hint || '', oninput: (e) => { doc[key] = e.target.value; saveReceipts(); } }));
  const unsure = doc.rows.filter((r) => r.check).length;
  // 다시 그려도 적던 칸을 잃지 않게: 사진을 읽는 동안에도 손으로 적을 수 있다
  const old = panel.contains(document.activeElement) ? document.activeElement : null, spots = () => [...panel.querySelectorAll('input:not([type=file]), textarea, select')];
  const at = old ? spots().indexOf(old) : -1, tail = old && old.type === 'text' ? old.value.length - old.selectionStart : null;       // 금액에 쉼표가 붙어도 맞게 끝에서부터 센다
  fill(panel, h('div', { class: 'receipt' }, drop, RECEIPT.list == null ? null : listBox(), thumbs,
    h('div', { class: 'cost-info' }, info('user', '사용자'), info('dept', '부서명'), info('region', '사용 지역', '예: 대전'), info('purpose', '적요', '예: 업무 협의')),
    h('div', { class: 'office-head' }, h('h2', null, '사용 내역'), unsure ? h('span', { class: 'sub' }, `사진에서 읽은 ${unsure}줄을 확인해 주세요`) : null, h('span', { class: 'grow' }),
      doc.rows.length ? h('button', { class: 'btn ghost', type: 'button', onclick: async () => {
        const back = JSON.stringify(doc);
        await api('receipt_drop', {}); RECEIPT.files = []; Object.assign(doc, { rows: [], links: {}, region: '', purpose: '' }); changed(); again();
        toast('새로 시작합니다', '되돌리기', () => { Object.assign(doc, JSON.parse(back)); for (const r of doc.rows) r.file = ''; changed(); again(); });
      } }, '새로 쓰기') : null, h('button', { class: 'btn', type: 'button', onclick: () => { doc.rows.push(receiptRow()); saveReceipts(); again(); panel.querySelector('.receipt-row:last-of-type .input')?.focus(); } }, '+ 내역')),
    doc.rows.length ? h('div', { class: 'receipt-rows' }, doc.rows.map(line)) : h('p', { class: 'sub' }, '영수증을 붙이면 날짜와 금액을 읽어 여기에 채웁니다. 직접 적어도 됩니다.'), tripBox));
  drawTrips();
  if (at >= 0) { const next = spots()[at]; next?.focus(); if (tail != null && next?.type === 'text') { const spot = Math.max(0, next.value.length - tail); next.setSelectionRange(spot, spot); } }
  if (!RECEIPT.asked) {                          // 창을 새로 열었을 때: 프로그램이 아직 갖고 있는 사진을 이어서 보여 준다
    RECEIPT.asked = true;
    api('receipt_poll').then(({ files }) => {
      const have = new Set(files.map((f) => f.id));
      for (const r of doc.rows) if (r.file && !have.has(r.file)) r.file = '';
      for (const f of files) if (doc.handled.includes(f.id) || doc.rows.some((r) => r.file === f.id)) RECEIPT.seen.add(f.id);
      if (files.length) watch();
    }).catch(() => {});
  }
  RECEIPT.paste = addFiles;
  if (RECEIPT.incoming) { const files = RECEIPT.incoming; RECEIPT.incoming = null; addFiles(files); }      // 창에 놓은 영수증 (drophub.js)
}
window.addEventListener('paste', (e) => {
  if (!RECEIPT.panel?.isConnected) return;
  const files = [...(e.clipboardData?.files || [])];
  if (files.length) { e.preventDefault(); RECEIPT.paste(files); }
});
