// SPDX-License-Identifier: AGPL-3.0-or-later
// 파일을 창 아무 데나 놓으면 그 파일로 할 수 있는 일을 골라 이어 준다 (PC 에서만). 도구의 점선 칸에 놓은 것은 그 도구가 받는다.
'use strict';

const RECEIPT_FILE = /\.(jpe?g|png|bmp|webp|pdf)$/i;
// [이름, 풀이, 모든 파일이 맞아야 하는지 보는 함수, 할 일]
const DROP_JOBS = [
  ['개인정보 가리기', '주민등록번호·전화번호 등을 찾아 지웁니다', (f) => fits('mask', f.name), (files) => dropToTool('mask', files)],
  ['엑셀에서 열기', '값 가져오기, 교차 검증, 합치기, 고치기', (f) => EXCEL_FILE.test(f.name), (files) => dropToExcel(files)],
  ['용량 줄이기', '메일로 보내기 쉽게 그림을 줄입니다', (f, all) => shrinkerOf(f.name) && shrinkerOf(f.name) === shrinkerOf(all[0].name), (files) => dropToTool(shrinkerOf(files[0].name), files)],
  ['PDF로 합치기·나누기', '하나로 묶거나 필요한 쪽만 뽑습니다', (f) => fits('bind', f.name), (files) => dropToTool('bind', files)],
  ['PDF 편집', '쪽 옮기기, 글·도장 넣기, 글 고치기', (f) => fits('edit', f.name), (files) => dropToTool('edit', files)],
  ['스캔본으로 보정', '찍은 문서를 펴고 그늘을 걷어 냅니다', (f) => fits('photo', f.name), (files) => dropToTool('photo', files)],
  ['이미지 편집', '자르기, 모자이크, 글·도장 넣기', (f) => fits('image', f.name), (files) => dropToTool('image', files)],
  ['출장 증빙에 넣기', '영수증의 날짜와 금액을 읽습니다', (f) => RECEIPT_FILE.test(f.name), (files) => { RECEIPT.incoming = files; openOffice('receipt'); }],
];
const dropJobs = (files) => (files.length ? DROP_JOBS.filter(([, , ok]) => files.every((f) => ok(f, files))) : []);

const fileInfos = (files) => files.map((f) => ({ name: f.name, size: f.size, mtime: f.lastModified }));
const locateFiles = async (files) => (await api('doc_locate', { folders: folders(), files: fileInfos(files) })).files;

// 놓은 파일을 도구에 넣는다. 자리를 모르면 내용을 받아 사본으로 넣고 그렇게 했다고 알린다
async function takeDropped(tool, files) {
  if (V.tools[tool].running) { toast('처리가 끝난 뒤 넣어 주세요'); return; }
  const cfg = DOC_TOOLS[tool], good = files.filter((f) => fits(tool, f.name));
  if (!good.length) { toast(oldFormat(files.map((f) => f.name)) || (files.length ? `${cfg.word} 파일만 넣을 수 있습니다` : '파일을 받지 못했습니다. 바탕 화면 같은 폴더에 저장한 뒤 넣어 주세요')); return; }
  toast('파일을 넣는 중…');
  let found = [];
  try { found = await locateFiles(good); } catch (err) { if (err.offline) { toast(err.message); return; } }
  let copies = 0, folder = '', trouble = '';
  for (const [i, f] of good.entries()) {
    if (found[i]) continue;
    try { const r = await api(`doc_receive?name=${encodeURIComponent(f.name)}&mtime=${f.lastModified}`, null, f); found[i] = r.file; folder = r.folder; copies++; } catch (err) { trouble = `‘${f.name}’: ${err.message}`; }
  }
  const added = addDocs(tool, found.filter(Boolean), true), skipped = files.length - good.length;
  toast([added ? `파일 ${added}개를 넣었습니다` : trouble ? '' : '새로 넣은 파일이 없습니다', added && copies ? `${copies === added ? '' : `그중 ${copies}개는 `}원래 폴더를 알 수 없어 ‘서무비서 받은 파일’ 폴더에 사본을 두었습니다. 결과도 그 폴더에 저장합니다` : '', trouble,
    skipped ? `다룰 수 없는 파일 ${skipped}개는 뺐습니다` : ''].filter(Boolean).join(' · '), added && copies ? '폴더 열기' : null, added && copies ? () => api('open', { path: folder }).catch((err) => toast(err.message)) : null, copies || skipped || trouble ? 9000 : 0);
  V.tools[tool].redraw?.();
}
async function dropToTool(tool, files) { openTool(tool); await takeDropped(tool, files); }
async function dropToExcel(files) {
  const found = await locateFiles(files).catch(() => []);
  for (const f of found) if (f) excelGuess.add(f.path);
  openInExcel(files.map((f, i) => found[i]?.path || f));
}

function openDropHub(files) {
  const jobs = dropJobs(files), names = files.map((f) => f.name);
  if (!jobs.length) {
    const each = files.some((f) => dropJobs([f]).length);
    toast(oldFormat(names) || (!files.length ? '파일을 받지 못했습니다. 폴더라면 도구의 ‘폴더째 넣기’로 넣어 주세요' : each ? '종류가 다른 파일이 섞여 함께 다룰 수 있는 일이 없습니다. 같은 종류끼리 놓아 주세요' : '이 파일로 할 수 있는 일이 없습니다'), null, null, 7000);
    return;
  }
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '놓은 파일로 할 일 고르기' }, h('h2', null, '이 파일로 무엇을 할까요?'),
    h('p', { class: 'path' }, names.length > 1 ? `${names[0]} 외 ${names.length - 1}개` : names[0]),
    h('div', { class: 'drop-jobs' }, jobs.map(([title, desc, , run]) => h('button', { type: 'button', onclick: () => { closeScrim(); Promise.resolve(run(files)).catch((e) => toast(e.message)); } }, h('strong', null, title), h('span', { class: 'sub' }, desc)))),
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'))));
  $('.drop-jobs button').focus();
}

if (MOBILE) window.addEventListener('drop', (e) => e.preventDefault());
else {
  const file = (e) => !dragged && [...e.dataTransfer?.types || []].includes('Files');
  const mark = (on) => document.body.classList.toggle('dropping', on);
  window.addEventListener('dragover', (e) => mark(file(e) && !e.target.closest?.('.dropzone') && !$('.scrim')));
  window.addEventListener('dragleave', (e) => { if (!e.relatedTarget) mark(false); });
  window.addEventListener('drop', (e) => {
    mark(false);
    const taken = e.defaultPrevented;            // 도구의 칸이 이미 받았다
    e.preventDefault();                          // 브라우저가 그 파일로 넘어가지 않게
    if (taken || !file(e) || $('.scrim')) return;
    openDropHub([...e.dataTransfer.files]);
  });
}
