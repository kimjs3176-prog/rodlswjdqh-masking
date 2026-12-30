// SPDX-License-Identifier: AGPL-3.0-or-later
// 엑셀: 따로 개발하는 ‘엑셀 로컬’의 화면(excel.html)을 서무비서 안에 띄운다. 그 파일은 고치지 않는다 (tools/update_excel.py 로 새 판을 가져온다).
// 처음 누를 때 불러오고, 다른 메뉴로 가도 숨기기만 해서 열어 둔 표가 그대로 남는다.
'use strict';

const EXCEL_KEY = 'excel-local:';                // 엑셀 로컬이 브라우저 저장소에 쓰는 이름의 앞머리 (화면 설정, 내 계산식, 지난 설정의 열 이름)

// 서무비서는 켤 때마다 주소가 달라 브라우저 저장소가 이어지지 않는다. 설정을 서무비서 자료에 두고 오간다
function excelSettings() {
  let kept = {};
  try { kept = JSON.parse(S.settings.excel || '{}') || {}; } catch { /* 망가진 설정은 버린다 */ }
  try { for (const [key, value] of Object.entries(kept)) localStorage.setItem(EXCEL_KEY + key, value); } catch { return; }
  let wait;
  window.addEventListener('storage', (e) => {
    if (!e.key?.startsWith(EXCEL_KEY)) return;
    if (e.newValue == null) delete kept[e.key.slice(EXCEL_KEY.length)]; else kept[e.key.slice(EXCEL_KEY.length)] = e.newValue;
    clearTimeout(wait);
    wait = setTimeout(() => setting('excel', JSON.stringify(kept)).catch(() => {}), 300);
  });
}

function excelPage() {
  let box = $('#excel');
  if (!box) {
    excelSettings();
    const wait = h('p', { class: 'sub', role: 'status' }, '엑셀을 여는 중…');
    const frame = h('iframe', { title: '엑셀', src: 'excel.html', onload: () => { wait.remove(); if (!box.hidden) frame.focus(); } });
    box = h('section', { id: 'excel', class: 'excel', 'aria-label': '엑셀' }, wait, frame);
    main.after(box);
  }
  fill(main);
  main.hidden = true; box.hidden = false;
  box.querySelector('iframe').focus();
}

function leaveExcel() {
  const box = $('#excel');
  if (box) box.hidden = true;
  main.hidden = false;
}
