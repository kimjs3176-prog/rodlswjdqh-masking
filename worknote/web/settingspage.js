// SPDX-License-Identifier: AGPL-3.0-or-later
// 설정: 여기저기 흩어진 설정을 한 화면에서 보고 바꾼다. 자세한 것은 있던 창을 그대로 연다. (화면 도우미는 app.js 의 것을 쓴다)
'use strict';

function settingsPage() {
  const redraws = [];                            // 창을 닫고 돌아왔을 때 바뀐 말만 다시 적는다
  const live = (el, say) => { const draw = () => { const text = say(); if (el.textContent !== text) el.textContent = text; }; redraws.push(draw); draw(); return el; };
  const row = (title, desc, ...controls) => h('div', { class: 'set-row' }, h('div', null, h('strong', null, title), typeof desc === 'function' ? live(h('p', { class: 'sub' }), desc) : desc ? h('p', { class: 'sub' }, desc) : null), h('div', { class: 'set-do' }, controls));
  const group = (title, ...rows) => h('section', { class: 'set-group' }, h('h2', null, title), rows);
  const button = (label, run) => h('button', { class: 'btn', type: 'button', onclick: () => Promise.resolve(run()).catch((e) => toast(e.message)) }, label);
  const picks = (label, list, now, choose) => {
    const box = h('div', { class: 'chips', role: 'group', 'aria-label': label });
    fill(box, list.map(([key, name]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(now() === key), onclick: (e) => { choose(key); for (const b of box.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); } }, name)));
    return box;
  };
  const toggle = (label, on, change, disabled = false) => {
    const box = h('input', { type: 'checkbox', class: 'check', role: 'switch', 'aria-label': label, checked: on, disabled, onchange: async () => {
      const want = box.checked;
      box.disabled = true;
      try { await change(want); } catch (e) { box.checked = !want; toast(e.message, null, null, 7000); } finally { box.disabled = false; }
    } });
    return box;
  };
  const keep = (key, value) => setting(key, value).catch((e) => toast(e.message));

  const groups = [];
  if (!MOBILE) {
    const auto = toggle('윈도우 시작 시 자동 실행', false, async (on) => { await api('autostart', { on }); toast(on ? '다음부터 윈도우를 시작하면 서무비서가 켜집니다' : '자동 실행을 껐습니다'); }, true);
    if (S.autostart_ok) api('autostart').then((r) => { auto.checked = r.on; auto.disabled = false; }).catch((e) => toast(e.message));
    groups.push(group('시작과 창',
      row('윈도우 시작 시 자동 실행', S.autostart_ok ? '컴퓨터를 켜고 로그인하면 서무비서가 함께 켜집니다.' : 'Windows 용 서무비서(WorkNote.exe)로 켰을 때만 쓸 수 있습니다.', auto),
      S.remind_ok ? row('기한 알림', () => (S.settings.remind ? `컴퓨터를 켤 때와 ${S.settings.remind} 에 확인해 하루 한 번 알립니다.` : '꺼져 있습니다. 켜면 기한이 된 할 일을 하루 한 번 알려 줍니다.'), button('바꾸기', openRemind)) : null,
      S.dock_ok ? row('화면에 붙이기 · 투명도', () => { const d = savedDock(); return `${{ left: '화면 왼쪽에 붙어 있습니다.', right: '화면 오른쪽에 붙어 있습니다.' }[d.side] || '붙이지 않았습니다.'}${d.opacity < 100 ? ` 투명도 ${100 - d.opacity}%.` : ''}`; }, button('바꾸기', openDock)) : null));
  }
  groups.push(group('화면',
    row('밝기', '‘기기 설정대로’는 윈도우나 휴대폰의 밝은·어두운 화면을 따릅니다.', picks('밝기', [['', '기기 설정대로'], ['light', '밝게'], ['dark', '어둡게']], () => S.settings.theme || '', (v) => { keep('theme', v); applyTheme(); })),
    row('메모 글씨', '', picks('메모 글씨', [['hand', '손글씨체'], ['plain', '바른 글씨']], () => (handFont() ? 'hand' : 'plain'), (v) => keep('note_font', v))),
    row('메모 보기', '', picks('메모 보기', [['board', '포스트잇'], ['list', '목록']], () => (noteView() === 'board' ? 'board' : 'list'), (v) => keep('note_view', v)))));

  if (!MOBILE) {
    const list = h('div', { class: 'chips' });
    const drawFolders = () => fill(list, folders().map((f) => h('span', { class: 'chip', title: f }, f.split(/[\\/]/).filter(Boolean).pop() || f,
      h('button', { class: 'x quiet', type: 'button', style: 'padding:0 2px', 'aria-label': `${f} 빼기`, onclick: async () => { await keep('file_folders', folders().filter((x) => x !== f).join('\n')); drawFolders(); } }, '✕'))),
      h('button', { class: 'chip', type: 'button', onclick: () => pickFolder(async (path) => { await keep('file_folders', [...new Set([...folders(), path])].join('\n')); drawFolders(); }) }, '+ 폴더 추가'));
    drawFolders();
    groups.push(group('폴더',
      row('파일을 찾을 곳', '파일 찾기와 중복 파일 정리가 이 폴더들을 봅니다. 끌어다 놓은 파일의 자리도 여기서 찾습니다.', list),
      row('한글 서식의 사본을 둘 곳', () => S.forms.folder, button('바꾸기', () => pickFolder(async (path) => { await keep('form_folder', path); S.forms.folder = path; for (const d of redraws) d(); }, '사본을 둘 폴더 고르기', '이 폴더에 두기')))));

    // 엑셀 화면이 이미 떠 있으면 그쪽이 기억하는 값도 함께 바꾼다
    const excel = h('div', { class: 'set-rows' });
    const change = async (c) => { const now = await api('excel_settings', { change: c }), app = excelFrame()?.app; if (app) app.settings = now; drawExcel(now); };
    const drawExcel = (now) => {
      const days = h('select', { class: 'input', 'aria-label': '엑셀 백업을 둘 기간', disabled: now.quiet, onchange: () => change({ keepDays: Number(days.value) }).catch((e) => toast(e.message)) }, [[0, '최근 40개까지'], [7, '7일'], [30, '30일'], [90, '90일']].map(([v, t]) => h('option', { value: v }, t)));
      days.value = now.keepDays;
      fill(excel, row('갑자기 꺼질 때를 대비해 보관', now.quiet ? '엑셀 도움말의 ‘흔적 남기지 않기’가 켜져 있어 보관하지 않습니다.' : '저장하지 않은 표를 1분마다 이 PC 에 두었다가 다음에 되살릴지 묻습니다.', toggle('엑셀 작업 보관', now.recovery && !now.quiet, (on) => change({ recovery: on }), now.quiet)),
        row('덮어쓰기 전 백업', now.quiet ? '‘흔적 남기지 않기’가 켜져 있어 백업하지 않습니다.' : '연 파일에 저장할 때 원본을 남깁니다. 기간을 골라도 40개가 넘으면 오래된 것부터 지웁니다.', days, button('백업 폴더 열기', () => api('excel_backups'))));
    };
    api('excel_settings').then(drawExcel).catch((e) => fill(excel, h('p', { class: 'sub' }, e.message)));
    groups.push(group('엑셀', excel));

    groups.push(group('인증키',
      row('기업조회 (공공데이터포털)', '무료 인증키가 있어야 조회됩니다. 키는 이 PC 에만 따로 저장합니다.', button('설정', () => companySetup())),
      S.meetings.length ? row('AI 정리 (지난 회의록)', '넣어 둔 때에만 쓰며, 누를 때마다 보낼지 묻습니다.', button('설정', () => openAiSettings())) : null));
  }

  groups.push(group('자료', MOBILE ? null : [
    row('자료 백업', () => { const s = S.settings; return `날마다 자동으로 남깁니다(최근 7일). ${s.backup_to ? (s.backup_to_error ? `다른 곳에는 남기지 못했습니다: ${s.backup_to}` : `다른 곳에도 남기는 중: ${s.backup_to}`) : '이 PC 가 고장 나면 함께 사라지니 다른 곳에도 남겨 두세요.'}`; }, button('백업', openBackup), button('되살리기', restoreBackup))],
    row(MOBILE ? 'PC 와 주고받기' : '휴대폰과 주고받기', '옮기기 파일로 메모·연락처·할 일을 주고받아 합칩니다. 설정과 인증키는 옮기지 않습니다.', button('주고받기', openTransfer)),
    row('지운 항목', '지운 것을 30일 안에 되살립니다.', button('열기', openTrash)),
    MOBILE || !S.data_path ? null : row('자료 파일이 있는 곳', S.data_path, button('폴더 열기', () => api('data_folder')))));

  groups.push(group('서무비서', MOBILE ? row(`버전 ${S.version}`, '자료는 이 기기에만 저장됩니다. 새 버전은 인터넷에 이어졌을 때 저절로 받습니다.')
    : [row('버전', () => (UPD.result?.state === 'new' ? `지금 ${S.version}. 새 버전 ${UPD.result.release.version} 이 나왔습니다.` : `지금 ${S.version}`), button('새 버전 확인', async () => { openUpdate(); })),
      row('켤 때 새 버전 확인', '버전 번호만 묻고, 문서나 자료는 보내지 않습니다.', toggle('켤 때 새 버전 확인', autoUpdate(), (on) => setting('update_auto', on ? '1' : '0')))]));

  const page = h('div', { class: 'page settings' }, h('div', { class: 'page-head' }, h('h1', null, h('span', { class: 'hl' }, '설정'))), groups);
  fill(main, page);
  const closed = new MutationObserver(() => { if (!page.isConnected) closed.disconnect(); else if (!$('.scrim')) for (const d of redraws) d(); });
  closed.observe($('#layer'), { childList: true });
}
