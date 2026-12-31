// SPDX-License-Identifier: AGPL-3.0-or-later
// 빌드된 worknote/web/excel.html 을 file://로 열어 실제 조작을 검증한다. (playwright 필요)
import { createRequire } from 'node:module';
import { mkdtemp, readFile, mkdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import ExcelJS from 'exceljs';
let pw; try { pw = await import('playwright'); } catch { pw = createRequire('/')('playwright'); }
const { chromium } = pw.default || pw;
const url = 'file://' + path.resolve('../worknote/web/excel.html'), shots = process.env.SHOTS; if (shots) await mkdir(shots, { recursive: true });
const br = await chromium.launch({ env: { ...process.env, LC_ALL: 'C.UTF-8' } }), dir = await mkdtemp(path.join(tmpdir(), 'el-'));
const errors = [], requests = [];
const start = async () => { const p = await br.newPage({ viewport: { width: 1360, height: 820 } }); p.on('pageerror', e => errors.push(e.message)); p.on('console', m => m.type() === 'error' && errors.push(m.text())); p.on('request', r => { if (!/^(file|blob|data):/.test(r.url())) requests.push(r.url()); }); await p.addInitScript(() => { delete window.showSaveFilePicker; }); await p.goto(url); return p; };
const shot = async (p, n) => { const bad = await p.evaluate(() => [...document.querySelectorAll('dialog *')].some(e => [...e.childNodes].some(t => t.nodeType === 3 && /^(null|undefined|NaN|false)$/.test(t.data)))); if (bad) errors.push('빈 값이 글자로 표시됨: ' + n); return shots && p.screenshot({ path: path.join(shots, n + '.png') }); };
const cell = (p, a) => p.evaluate(a => { const m = /([A-Z]+)(\d+)/.exec(a), c = [...m[1]].reduce((n, x) => n * 26 + x.charCodeAt(0) - 64, 0) - 1; return app.sheet.get(m[2] - 1, c)?.v ?? null; }, a);
const go = async (p, a) => { await p.fill('.addr', a); await p.press('.addr', 'Enter'); };
const tool = async (p, t) => { const b = p.locator(`.tools button:visible:has(b:has-text("${t}"))`); if (await b.count()) return b.first().click(); await p.click('.morebtn'); await p.click(`.menu button:has-text("${t}")`); };
const full = p => p.click('text=전체 기능 보기');
const save = async p => { const [d] = await Promise.all([p.waitForEvent('download'), p.click('.bar button:text-is("저장")')]); const f = path.join(dir, Date.now() + '.xlsx'); await d.saveAs(f); const w = new ExcelJS.Workbook(); await w.xlsx.load(await readFile(f)); return { w, f, name: d.suggestedFilename() }; };
const cases = {
  async '작업 순서와 자료 요약'(p) {
    const mk = async (n, rows) => { const w = new ExcelJS.Workbook(); w.addWorksheet('신청').addRows(rows); const f = path.join(dir, n); await w.xlsx.writeFile(f); return f; }, H = ['업체명', '지역', '신청금액', '지원금액', '비고'];
    const a = await mk('4월 신청.xlsx', [H, ['가온', '전주', 10, 1, null], ['누리', '익산', 20, 2, '보류'], ['다솜', '전주', 30, 3, null]]), b = await mk('5월 신청.xlsx', [H, ['라온', '김제', 5, 1, null], ['라온', '김제', 5, 1, null]]);
    await p.setInputFiles('input[type=file]', a); await p.waitForFunction(() => app.books.length === 1); await p.fill('#say', '보류 제외하고 뽑아줘'); await p.press('#say', 'Enter'); await p.click('dialog footer .primary:enabled'); await p.waitForFunction(() => app.books.length === 2); await p.evaluate(() => app.show(app.books[0], app.books[0].sheets[0]));
    await p.click('.say >> text=작업 순서'); await p.click('dialog >> text=방금 말로 시킨 일 1개로 만들기'); await p.fill('dialog [aria-label="이름"]', '월말 정리'); await p.fill('dialog textarea', '중복 제거해줘\n보류 제외하고 뽑아줘\n지역별 금액 합계\n이상한 말'); await p.waitForSelector('dialog .warn:has-text("4번째 줄")'); await shot(p, 'routine-warn');
    await p.fill('dialog textarea', '중복 제거해줘\n보류 제외하고 뽑아줘\n지역별 금액 합계'); await p.waitForSelector('dialog footer .primary:enabled'); await p.selectOption('dialog [aria-label="3번째 줄 금액"]', { label: '지원금액' }); await p.waitForSelector('dialog .plan li:has-text("지원금액 합계")'); await shot(p, 'routine-edit'); await p.click('dialog footer >> text=저장하고 적용');
    await p.setInputFiles('input[type=file]', b); await p.check('dialog label:has-text("5월 신청.xlsx")'); await shot(p, 'routine-run'); const n = await p.evaluate(() => app.books.length); await p.click('dialog footer >> text=적용'); await p.waitForFunction(n => app.books.length === n + 1, n);
    assert.deepEqual(await p.evaluate(() => app.book.sheets.map(s => [s.name, s.rows.slice(1).map(r => r.map(x => x?.v))])), [['4월 신청', [['전주', 2, 4], ['합계', 2, 4]]], ['5월 신청', [['김제', 1, 1], ['합계', 1, 1]]]]);
    await p.reload(); await p.waitForFunction(() => window.app); await p.setInputFiles('input[type=file]', b); await p.waitForFunction(() => app.books.length === 1); await p.click('.say >> text=작업 순서'); await p.waitForSelector('.routine:has-text("월말 정리")'); await shot(p, 'routine-list'); await p.click('dialog footer >> text=닫기');
    await tool(p, '자료 요약'); await p.waitForSelector('dialog table'); assert.ok((await p.textContent('dialog table')).includes('합계 10')); await shot(p, 'summary'); await p.click('dialog footer >> text=새 파일로 만들기'); await p.waitForFunction(() => app.books.length === 2); assert.equal(await cell(p, 'A2'), '업체명');
  },
  async '말로 시키기'(p) {
    await p.click('text=예제로 둘러보기'); await p.keyboard.press('Control+k'); assert.equal(await p.evaluate(() => document.activeElement.id), 'say');
    const heads = await p.evaluate(() => app.sheet.rows[0].map(x => x?.v)); console.log('   ', heads.join());
    await p.keyboard.press('Enter'); await p.waitForSelector('dialog .chips button'); await shot(p, 'say-empty'); await p.click('dialog .chips button >> nth=0'); await p.waitForSelector('dialog .plan'); await p.waitForSelector('dialog footer .primary:enabled'); await shot(p, 'say-agg');
    const n = await p.evaluate(() => app.books.length); await p.click('dialog footer .primary'); await p.waitForFunction(n => app.books.length === n + 1, n); assert.equal(await p.locator('dialog').count(), 0);
    await p.evaluate(() => { const b = app.books[0]; app.show(b, b.sheets[0]); }); await p.fill('#say', '우주여행 예약해줘'); await p.press('#say', 'Enter'); await p.waitForSelector('dialog .warn'); assert.ok((await p.textContent('dialog .warn')).includes('우주여행')); assert.ok(await p.isDisabled('dialog footer .primary')); await shot(p, 'say-unknown');
    await p.fill('dialog .ask', '두 파일 비교해줘'); await p.press('dialog .ask', 'Enter'); await p.click('dialog footer >> text=교차 검증 열기'); await p.waitForSelector('dialog h2:has-text("교차 검증")'); await p.keyboard.press('Escape');
    const before = await p.evaluate(() => app.sheet.rows.length); await p.fill('#say', `${heads[1]} 가나다순으로 정렬하고 개인정보 가려줘`); await p.press('#say', 'Enter'); await p.waitForSelector('dialog footer .primary:enabled'); await shot(p, 'say-edit'); await p.click('dialog footer .primary'); await p.waitForSelector('.toast'); assert.equal(await p.evaluate(() => app.book.undo.length), 1); await p.keyboard.press('Control+z'); assert.equal(await p.evaluate(() => app.book.undo.length), 0); assert.equal(await p.evaluate(() => app.sheet.rows.length), before);
    assert.ok(!(await p.evaluate(() => JSON.stringify({ ...localStorage }))).includes('우주여행'));
  },
  async '개인정보 가리기'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('명단'); s.addRows([['성명', '주민등록번호', '연락처', '비고'], ['홍길동', '900101-1234567', '010-1234-5678', '이두리 대신'], ['이두리', '851212-2345678', '010-9999-8888', null]]); s.getCell('A2').note = '메모 속 홍길동'; const s2 = w.addWorksheet('홍길동'); s2.addRow(['010-5555-6666']); s2.state = 'hidden';
    const f = path.join(dir, '개인정보 명단.xlsx'); await w.xlsx.writeFile(f); await p.setInputFiles('input[type=file]', f); await p.waitForFunction(() => app.books.length === 1);
    await tool(p, '개인정보 가리기'); await p.waitForSelector('dialog table'); await shot(p, 'privacy'); await p.selectOption('dialog [aria-label="이름 처리"]', 'alias'); await p.click('dialog footer >> text=실행'); await p.waitForFunction(() => app.books.length === 2);
    assert.equal(await cell(p, 'A2'), '사람001'); assert.equal(await cell(p, 'B2'), '900101-1******'); assert.equal(await cell(p, 'C3'), '010-****-8888'); assert.equal(await cell(p, 'D2'), '사람002 대신'); assert.equal(await p.evaluate(() => app.books[0].sheets[0].get(1, 0).v), '홍길동');
    const [d] = await Promise.all([p.waitForEvent('download'), p.click('.bar button:text-is("저장")')]); const o = path.join(dir, 'masked.xlsx'); await d.saveAs(o); const JSZip = (await import('jszip')).default, z = await JSZip.loadAsync(await readFile(o)); for (const k of Object.keys(z.files)) if (!z.files[k].dir) { const t = await z.file(k).async('string'); assert.ok(!/홍길동|이두리|1234567|5555/.test(t), k); }
  },
  async '암호'(p) {
    await p.click('text=예제로 둘러보기'); await p.click('.bar button:text-is("암호")'); await p.fill('dialog [aria-label="암호"]', '비밀1!'); await p.fill('dialog [aria-label="암호 다시 입력"]', '다름'); await p.click('dialog footer .primary'); assert.ok((await p.textContent('dialog .warn')).includes('서로 다릅니다')); await shot(p, 'lock'); await p.fill('dialog [aria-label="암호 다시 입력"]', '비밀1!'); await p.press('dialog [aria-label="암호 다시 입력"]', 'Enter'); await p.waitForSelector('.bar button:text-is("암호 있음")');
    const [d] = await Promise.all([p.waitForEvent('download'), p.click('.bar button:text-is("저장")')]), f = path.join(dir, '잠김.xlsx'); await d.saveAs(f); assert.equal((await readFile(f))[0], 0xd0);
    const q = await start(); await q.setInputFiles('input[type=file]', f); await q.waitForSelector('dialog [aria-label="암호"]'); await q.fill('dialog [aria-label="암호"]', 'x'); await q.press('dialog [aria-label="암호"]', 'Enter'); await q.waitForSelector('dialog .warn:has-text("맞지 않습니다")'); await shot(q, 'unlock'); await q.fill('dialog [aria-label="암호"]', '비밀1!'); await q.press('dialog [aria-label="암호"]', 'Enter'); await q.waitForFunction(() => app.books.length === 1);
    await q.fill('#say', '중복 제거하고 뽑아줘'); await q.press('#say', 'Enter'); await q.keyboard.press('Escape'); await q.evaluate(() => app.tools.result('시험', [['시트', [[{ v: '가' }], [{ v: 1 }]]]])); assert.equal(await q.evaluate(() => app.book.password), '비밀1!'); assert.ok((await q.textContent('.note')).includes('같은 암호'));
    await q.setInputFiles('input[type=file]', f); await q.waitForSelector('dialog [aria-label="암호"]'); await q.click('dialog footer >> text=취소'); assert.equal(await q.evaluate(() => app.books.length), 2); assert.ok(!(await q.evaluate(() => JSON.stringify({ ...localStorage }))).includes('비밀1')); await q.close();
  },
  async '편집'(p) {
    await full(p); await p.click('text=새 문서'); await p.keyboard.type('10'); await p.keyboard.press('Enter'); await p.keyboard.type('20'); await p.keyboard.press('Enter'); await p.keyboard.type('=SUM(A1:A2)'); await p.keyboard.press('Enter');
    assert.equal(await cell(p, 'A3'), 30);
    await go(p, 'A1'); await p.keyboard.type('15'); await p.keyboard.press('Tab'); assert.equal(await cell(p, 'A3'), 35);
    await p.keyboard.press('Control+z'); assert.equal(await cell(p, 'A3'), 30); await p.keyboard.press('Control+y'); assert.equal(await cell(p, 'A3'), 35);
    // 한글 조합 입력
    await go(p, 'B1'); const cdp = await p.context().newCDPSession(p); await cdp.send('Input.imeSetComposition', { text: '하', selectionStart: 1, selectionEnd: 1 }); await cdp.send('Input.imeSetComposition', { text: '한', selectionStart: 1, selectionEnd: 1 }); await cdp.send('Input.insertText', { text: '한' }); await p.keyboard.press('Enter'); assert.equal(await cell(p, 'B1'), '한');
    await go(p, 'A1:A3'); await p.keyboard.press('Control+c'); await go(p, 'C1'); await p.keyboard.press('Control+v'); assert.equal(await p.evaluate(() => app.sheet.get(2, 2).f), 'SUM(C1:C2)'); assert.equal(await cell(p, 'C3'), 35);
    await go(p, 'A1:B2'); await p.keyboard.press('Control+b'); await go(p, 'A2'); await p.click('.scroller', { button: 'right', position: { x: 80, y: 60 } }); await p.click('.menu >> text=위에 1행 삽입'); assert.equal(await p.evaluate(() => app.sheet.get(3, 0).f), 'SUM(A1:A3)');
    await p.fill('.fx', '=A1*2'); await p.press('.fx', 'Enter'); assert.equal(await cell(p, 'A2'), 30);
    const { w } = await save(p); assert.equal(w.worksheets[0].getCell('A4').value.result, 65); assert.equal(w.worksheets[0].getCell('A1').font.bold, true);
  },
  async '값 가져오기'(p) {
    await p.click('text=예제로 둘러보기'); await shot(p, '1-grid'); await tool(p, '값 가져오기');
    await p.click('.colpick:has-text("사업자등록번호") input'); await p.click('.colpick:has-text("대표자") input'); await shot(p, '2-lookup'); await p.click('text=매칭 시작');
    await p.waitForSelector('dialog[aria-label="매칭 결과 확인"]'); await p.click('.tabs >> text=전체'); await shot(p, '3-review'); await p.click('text=표에 적용');
    assert.equal(await cell(p, 'E1'), '사업자등록번호'); assert.equal(await cell(p, 'E2'), '000-00-00001'); assert.equal(await cell(p, 'E5'), null); assert.equal(await cell(p, 'F4'), '박다솜'); assert.equal(await cell(p, 'G5'), '없음'); await shot(p, '4-applied');
    const { f } = await save(p); const q = await start(); await q.setInputFiles('input[type=file]', f); await q.waitForSelector('.fileitem'); assert.equal(await cell(q, 'E2'), '000-00-00001'); await q.close();
  },
  async '교차 검증'(p) {
    await p.click('text=예제로 둘러보기'); await tool(p, '교차 검증'); await p.click('summary:has-text("세부 설정")'); await p.click('label:has-text("법인 표기 무시")'); await shot(p, '5-compare'); await p.click('text=검증 시작');
    await p.waitForSelector('dialog[aria-label="교차 검증 결과"]'); await shot(p, '6-result');
    assert.deepEqual(await p.$$eval('.sum tbody td', l => l.map(x => x.textContent).slice(1)), ['5', '4', '1', '1', '2', '2', '0', '0']);
    assert.match(await p.textContent('dialog'), /표기만 다를 수 있음: 바른농기계/);
    await p.click('text=결과를 새 파일로 만들기'); assert.deepEqual(await p.$$eval('.sheettabs button', l => l.map(x => x.textContent)), ['요약', '상세', '+']);
  },
  async '나머지 도구'(p) {
    await p.click('text=예제로 둘러보기'); await full(p);
    await tool(p, '시트 합치기'); await p.click('dialog >> button:text-is("합치기")'); assert.equal(await cell(p, 'A9'), '예제_업체대장.xlsx');
    await tool(p, '중복 찾기'); await p.click('.checks label:has-text("업체명")'); await p.click('text=비슷한 것도 찾기'); await p.click('dialog footer >> text=중복 찾기'); await p.click('dialog >> text=닫기 >> visible=true').catch(() => {});
    await p.keyboard.press('Escape'); await tool(p, '집계표'); await p.click('dialog footer >> text=/^집계$/'); assert.ok(await p.evaluate(() => app.book.name.startsWith('집계표')));
    await p.click('.fname:has-text("예제_신청현황")'); await go(p, 'C1'); await p.click('text=내림차순'); assert.equal(await cell(p, 'C2'), 20000000);
    await p.click('.bar >> text=필터'); await p.click('.fb >> nth=1'); await p.fill('.fmenu input[type=search]', '김제'); await p.click('.fmenu >> text=적용'); assert.equal(await p.evaluate(() => app.sheet.filterHidden.size), 6); await shot(p, '7-filter');
    await go(p, 'A1'); await tool(p, '데이터 정리'); await p.click('dialog >> text=법인 표기 통일'); await p.click('dialog >> text=/^적용$/'); assert.equal(await cell(p, 'A2'), '다솜바이오(주)');
    await tool(p, '시트 나누기'); await p.selectOption('section select >> nth=0', { label: '지역' }); await p.click('dialog footer >> text=나누기'); assert.equal(await p.$$eval('.sheettabs button', l => l.length), 8);
    await p.keyboard.press('Control+f'); await p.fill('dialog input >> nth=0', '가온'); await shot(p, '8-find');
    await p.click('dialog footer >> text=닫기'); await p.click('text=도움말'); await shot(p, '9-help');
  },
  async '간편 화면과 시작 안내'(p) {
    await shot(p, '10-welcome'); assert.equal(await p.locator('.starts button').count(), 9); for (const b of await p.locator('.starts button').all()) if (!/그냥 파일/.test(await b.textContent())) { await b.click(); assert.ok(await p.locator('dialog .steps li').count() > 1, await b.textContent()); await p.keyboard.press('Escape'); await p.waitForSelector('dialog', { state: 'detached' }); };
    assert.equal(await p.locator('.bar button:visible:has-text("병합")').count(), 0); assert.equal(await p.locator('.tools button:visible').count(), 5);
    await p.click('.starts >> text=다른 파일에서 값 찾아 채우기'); assert.ok(await p.locator('dialog footer button.primary').isDisabled());
    const mk = async (n, rows) => { const w = new ExcelJS.Workbook(), s = w.addWorksheet('자료'); rows.forEach(r => s.addRow(r)); const f = path.join(dir, n); await w.xlsx.writeFile(f); return f; };
    const a = await mk('명단.xlsx', [['업체명', '금액'], ['가온농산', 1], ['누리팜', 2]]), b = await mk('대장.xlsx', [['상호', '전화'], ['(주)누리팜', '02'], ['가온농산', '01']]);
    await p.setInputFiles('input[type=file]', a); await p.waitForSelector('.filebox >> text=명단.xlsx'); assert.ok(await p.locator('dialog footer button.primary').isDisabled());
    await p.setInputFiles('input[type=file]', b); await p.waitForSelector('.filebox >> text=대장.xlsx'); await shot(p, '11-guide'); await p.click('dialog footer >> text=다음');
    await p.waitForSelector('dialog.wide'); await p.click('.colpick:has-text("전화") input'); await shot(p, '12-lookup-simple'); await p.click('text=매칭 시작'); await p.click('text=표에 적용'); assert.equal(await cell(p, 'C2'), '01'); assert.equal(await cell(p, 'C3'), '02');
    await p.keyboard.press('Control+z'); await tool(p, '값 가져오기'); await p.waitForSelector('.note2'); assert.ok(await p.isChecked('.colpick:has-text("전화") input')); await p.click('.note2 button'); assert.ok(!await p.isChecked('.colpick:has-text("전화") input')); await p.keyboard.press('Escape');
    const saved = await p.evaluate(() => JSON.stringify(localStorage)); assert.ok(!/가온|누리팜/.test(saved), '자료 값이 저장되면 안 됨');
    await p.click('.morebtn'); await p.click('.menu >> text=/^중복 찾기/'); await p.waitForSelector('dialog'); await p.keyboard.press('Escape');
    await full(p); await p.reload(); assert.ok(await p.locator('.bar button:has-text("병합")').isVisible()); await p.click('text=간편하게 보기'); assert.equal(await p.locator('.bar button:visible:has-text("병합")').count(), 0);
  },
  async '일괄 계산'(p) {
    await p.click('text=예제로 둘러보기'); await tool(p, '일괄 계산'); await shot(p, '13-batch-first');
    await p.click('.tile:has-text("비중")'); await shot(p, '14-batch'); assert.match(await p.textContent('dialog table'), /%/); await p.click('dialog footer >> text=모든 행에 적용');
    const last = () => p.evaluate(() => { const s = app.sheet, c = s.used().cols - 1; return { h: s.get(0, c)?.v, f: s.get(1, c)?.f, v: s.get(1, c)?.v, c }; });
    let r = await last(); assert.equal(r.h, '비중'); assert.match(r.f, /SUM\(\$C\$2/); await shot(p, '15-batch-done');
    await p.keyboard.press('Control+z'); assert.notEqual((await last()).h, '비중');
    await tool(p, '일괄 계산'); await p.click('dialog .tabs >> text=내 계산식'); await p.click('.tile:has-text("직접 만들기")'); await p.fill('.formula', 'ROUND('); assert.ok(await p.locator('dialog .warn').count() + await p.locator('dialog table').count() >= 1);
    await p.fill('.formula', ''); const heads = await p.$$eval('.chips.click button', l => l.map(x => x.textContent)); await p.click(`.chips.click button:text-is("${heads[2]}")`); await p.keyboard.type('*2'); await shot(p, '16-batch-custom');
    await p.click('text=다음에도 쓰게 저장'); await p.fill('dialog[aria-label="내 계산식으로 저장"] input', '두배'); await p.click('dialog[aria-label="내 계산식으로 저장"] footer >> text=저장'); await p.waitForSelector('.tile:has-text("두배")');
    await p.click('dialog footer >> text=모든 행에 적용'); r = await last(); assert.equal(r.h, '두배'); assert.equal(r.v, await cell(p, 'C2') * 2);
    await tool(p, '일괄 계산'); await p.click('.tile:has-text("반올림")'); await p.selectOption('[aria-label="결과 위치"]', { index: 3 }); await p.click('dialog footer >> text=모든 행에 적용'); assert.match(await p.textContent('.toast'), /값으로/); assert.equal(await p.evaluate(() => app.sheet.get(1, 2).f), undefined);
  },
  async '여러 시트 일괄 적용'(p) {
    const w = new ExcelJS.Workbook(); for (const n of ['1월', '2월', '메모']) { const s = w.addWorksheet(n); s.addRow(n === '메모' ? ['내용', '비고'] : ['품목', '수량', '단가']); s.addRow(n === '메모' ? ['a', 'b'] : ['가', 2, 100]); s.addRow(n === '메모' ? ['c', 'd'] : ['나', 3, 200]); }
    const f = path.join(dir, 'multi.xlsx'); await w.xlsx.writeFile(f); await p.setInputFiles('input[type=file]', f); await p.waitForSelector('.fileitem');
    await tool(p, '일괄 계산'); await p.click('.tile:has-text("두 열 계산")'); await p.click('summary:has-text("다른 시트")'); for (const n of ['2월', '메모']) await p.click(`.checks.col label:has-text("${n}")`); await shot(p, '17-multi'); await p.click('dialog footer >> text=모든 행에 적용');
    assert.match(await p.textContent('.toast'), /2개 시트, 4행.*건너뜀: 메모/); assert.deepEqual(await p.evaluate(() => app.book.sheets.map(s => s.get(2, 3)?.v ?? null)), [600, 600, null]);
    const { w: o } = await save(p); assert.equal(o.getWorksheet('2월').getCell('D3').formula, 'IF(OR(B3="",C3=""),"",B3*C3)');
    await p.keyboard.press('Control+z'); assert.deepEqual(await p.evaluate(() => app.book.sheets.map(s => s.used().cols)), [3, 3, 2]);
  },
  async '자료 점검'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('자료'); [['사번', '금액', '이름'], [1, 10, '가'], [2, '20', '나'], [2, 30, '다'], [4, '없음', null]].forEach(r => s.addRow(r)); const f = path.join(dir, 'check.xlsx'); await w.xlsx.writeFile(f);
    await p.setInputFiles('input[type=file]', f); await p.waitForFunction(() => app.books.length === 1); await tool(p, '자료 점검'); await p.waitForSelector('dialog table.click'); await shot(p, '18-inspect');
    await p.click('dialog table.click tr:has-text("번호 중복")'); assert.equal(await p.inputValue('.addr'), 'A3');
    await p.click('.morebtn'); await p.click('.menu >> text=자료 점검'); await p.click('text=노란색으로 표시'); assert.ok(await p.evaluate(() => app.sheet.get(2, 0).s.fill && app.sheet.get(2, 0).v === 2));
  },
  async '동일값 정리'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('자료'); [['지역', '업체', '금액'], ['전북', '(주)가온', 10], ['전북', '가온', 20], ['경기', '누리', 5], ['전북', '(주)가온', 30]].forEach(r => s.addRow(r)); const f = path.join(dir, 'same.xlsx'); await w.xlsx.writeFile(f);
    const open = async m => { await p.click('.morebtn'); await p.click('.menu >> text=/^동일값 정리/'); await p.waitForSelector('dialog .tile'); if (m) await p.click(`.tile button:has-text("${m}")`); }, column = i => p.evaluate(i => app.sheet.rows.slice(1).map(r => r[i]?.v ?? null), i), apply = () => p.click('dialog footer .primary');
    await p.click('.starts >> text=같은 값 정리하기'); await p.setInputFiles('input[type=file]', f); await p.click('dialog footer >> text=다음'); await p.waitForSelector('dialog .tile'); await p.selectOption('[aria-label="정리할 열"]', { label: '업체' }); await p.waitForSelector('dialog code:text-is("가온")'); await shot(p, '19-unify'); await apply(); assert.deepEqual(await column(1), ['(주)가온', '(주)가온', '누리', '(주)가온']);
    await open('같은 값끼리 모으기'); await p.waitForSelector('text=자리가 바뀝니다'); await shot(p, '20-gather'); await apply(); assert.deepEqual(await column(2), [10, 20, 30, 5]);
    await open('같은 값 병합'); await p.waitForSelector('td.chg'); await shot(p, '21-merge'); await apply(); assert.deepEqual(await column(0), ['전북', null, null, '경기']); assert.equal(await p.evaluate(() => app.sheet.merges.length), 1); await shot(p, '22-merged');
    const { w: o } = await save(p); assert.equal(o.worksheets[0].getCell('A4').master.address, 'A2');
    await open('빈칸을 위 값으로'); await apply(); assert.deepEqual(await column(0), ['전북', '전북', '전북', '경기']);
    await open('반복 값 비우기'); await apply(); assert.deepEqual(await column(0), ['전북', null, null, '경기']); await p.keyboard.press('Control+z'); assert.deepEqual(await column(0), ['전북', '전북', '전북', '경기']);
    await open('한 행으로 합치기'); await p.waitForSelector('text=4행 → 2행'); await shot(p, '23-combine'); await apply(); assert.deepEqual(await p.evaluate(() => app.sheet.rows.map(r => r.map(x => x?.v ?? null))), [['지역', '업체', '금액', '합친 행 수'], ['전북', '(주)가온', 60, 3], ['경기', '누리', 5, 1]]);
  },
  async '양식 채우기'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('확인서'); s.mergeCells('A1:C1'); s.getCell('A1').value = '{{업체명}} 참여 확인서'; s.getCell('A3').value = '대표자 성명'; s.getCell('A4').value = '성 명'; s.getCell('B4').border = { bottom: { style: 'thin' } }; s.getCell('A5').value = '신청금액'; s.getCell('B5').numFmt = '#,##0'; s.pageSetup.orientation = 'landscape'; const f = path.join(dir, '확인서.xlsx'); await w.xlsx.writeFile(f);
    const v = new ExcelJS.Workbook(), d = v.addWorksheet('명단'); [['성명', '업체명', '신청금액', '비고'], ['김하나', '가온', 1000, 'x'], ['이두리', '누리', 2000, 'y'], ['박세찬', '다솜', 3000, 'z']].forEach(r => d.addRow(r)); const g = path.join(dir, '명단.xlsx'); await v.xlsx.writeFile(g);
    await p.click('.starts >> text=양식에 자료 채우기'); await p.setInputFiles('input[type=file]', [f, g]); await p.click('dialog footer >> text=다음'); await p.waitForSelector('text=1 / 3: 김하나'); assert.equal(await p.inputValue('[aria-label="성명 넣을 칸"]'), 'B4'); assert.equal(await p.inputValue('[aria-label="신청금액 넣을 칸"]'), 'B5'); assert.equal(await p.inputValue('[aria-label="비고 넣을 칸"]'), '');
    await p.fill('[aria-label="비고 넣을 칸"]', 'C5'); await p.keyboard.press('Tab'); await p.click('dialog >> text=/^다음$/'); assert.match(await p.textContent('dialog tbody'), /누리 참여 확인서.*이두리.*2,000.*y/s); await shot(p, '25-form'); await p.click('dialog footer >> text=만들기'); await p.waitForFunction(() => app.book.sheets.length === 3); assert.equal(await cell(p, 'B4'), '김하나'); await shot(p, '26-formdone');
    const { w: o } = await save(p); assert.deepEqual(o.worksheets.map(x => x.name), ['김하나', '이두리', '박세찬']); assert.equal(o.worksheets[2].getCell('A1').value, '다솜 참여 확인서'); assert.equal(o.worksheets[2].getCell('B4').border.bottom.style, 'thin'); assert.equal(o.worksheets[2].pageSetup.orientation, 'landscape');
    await p.click('.fileitem >> text=확인서.xlsx'); await tool(p, '양식 채우기'); await p.selectOption('[aria-label="결과 형태"]', 'files'); const [dl] = await Promise.all([p.waitForEvent('download'), p.click('dialog footer >> text=만들기')]); const z = await (await import('jszip')).default.loadAsync(await readFile(await dl.path())); assert.deepEqual(Object.keys(z.files).sort(), ['김하나.xlsx', '박세찬.xlsx', '이두리.xlsx']);
  },
  async '골라내기와 표 모양 바꾸기'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('실적'); [['업체', '1월', '2월', '3월'], ['가온', 10, 20, 30], ['누리', 5, null, 15], ['다솜', 40, 50, 60]].forEach(r => s.addRow(r)); const f = path.join(dir, 'wide.xlsx'); await w.xlsx.writeFile(f); await p.setInputFiles('input[type=file]', f); await p.waitForFunction(() => window.app?.sheet);
    const grid = () => p.evaluate(() => app.sheet.rows.map(r => Array.from(r, x => x?.v ?? null))), run = () => p.click('dialog footer .primary');
    await tool(p, '표 모양 바꾸기'); await p.waitForSelector('text=8행 × 3열'); await shot(p, '27-reshape'); await run(); assert.deepEqual((await grid()).slice(0, 3), [['업체', '월', '값'], ['가온', '1월', 10], ['가온', '2월', 20]]);
    await tool(p, '표 모양 바꾸기'); await p.click('.tile button:has-text("세로를 가로로")'); await p.waitForSelector('text=3행 × 4열'); await run(); assert.deepEqual(await grid(), [['업체', '1월', '2월', '3월'], ['가온', 10, 20, 30], ['누리', 5, null, 15], ['다솜', 40, 50, 60]]);
    await tool(p, '골라내기'); await p.selectOption('[aria-label="1번째 조건 열"]', { label: '3월' }); await p.fill('[aria-label="1번째 값"]', '30'); await p.waitForSelector('dialog >> text=2행'); await p.click('text=+ 조건 추가'); await p.selectOption('[aria-label="2번째 조건 열"]', { label: '업체' }); await p.selectOption('[aria-label="2번째 조건"]', 'in'); await p.fill('[aria-label="2번째 명단"]', '다솜\n누리'); await shot(p, '28-extract'); await run(); assert.deepEqual(await grid(), [['업체', '1월', '2월', '3월'], ['다솜', 40, 50, 60]]);
    await p.click('.fileitem >> text=wide'); await tool(p, '골라내기'); await p.selectOption('[aria-label="1번째 조건 열"]', { label: '2월' }); await p.selectOption('[aria-label="1번째 조건"]', 'blank'); await p.selectOption('[aria-label="처리 방법"]', 'remove'); await run(); assert.equal((await grid()).length, 3); await p.keyboard.press('Control+z'); assert.equal((await grid()).length, 4);
  },
  async '이어 채우기·합계·값 붙여넣기'(p) {
    await full(p); await p.click('text=새 문서'); await p.evaluate(() => { const s = app.sheet, L = [['1', '월', '10', '=C1*2'], ['2', '화', '20'], [null, null, '30'], [null, null, '40']]; app.book.edit('t', L.flatMap((r, i) => r.flatMap((v, c) => v == null ? [] : [{ s, r: i, c, cell: v[0] === '=' ? { v: null, f: v.slice(1) } : { v: isNaN(v) ? v : +v } }]))); app.refresh(); });
    const at = a => cell(p, a), drag = async (dx, dy) => { const b = await p.locator('.fillh').boundingBox(); await p.mouse.move(b.x + 4, b.y + 4); await p.mouse.down(); await p.mouse.move(b.x + 4 + dx / 2, b.y + 4 + dy / 2); await p.mouse.move(b.x + dx, b.y + dy); await shot(p, '24-fill'); await p.mouse.up(); };
    await go(p, 'A1:B2'); await drag(0, 40); assert.deepEqual([await at('A4'), await at('B4')], [4, '목']); assert.equal(await p.inputValue('.addr'), 'A1:B4');
    await go(p, 'D1'); await p.dblclick('.fillh'); assert.equal(await at('D4'), 80); assert.equal(await p.evaluate(() => app.sheet.get(3, 3).f), 'C4*2'); assert.equal(await at('D5'), null);
    await go(p, 'C5'); await p.keyboard.press('Alt+Equal'); assert.equal(await at('C5'), 100); await go(p, 'C1:D4'); await p.click('.bar button:text-is("합계")'); assert.equal(await at('D5'), 200);
    await go(p, 'D1:D4'); await p.keyboard.press('Control+c'); await go(p, 'F1'); await p.keyboard.press('Control+Shift+V'); assert.deepEqual(await p.evaluate(() => [app.sheet.get(3, 5).v, app.sheet.get(3, 5).f ?? null]), [80, null]);
    await go(p, 'G1'); await p.click('.scroller', { button: 'right', position: { x: 52 + 88 * 6 + 20, y: 35 } }); await p.click('.menu >> text=값만 붙여넣기'); assert.equal(await at('G4'), 80);
    await go(p, 'D1:D5'); await p.click('.scroller', { button: 'right', position: { x: 52 + 88 * 3 + 20, y: 35 } }); await p.click('.menu >> text=수식을 값으로'); assert.equal(await p.evaluate(() => app.sheet.get(0, 3).f ?? null), null); assert.equal(await at('D5'), 200);
  },
  async '여러 기준 정렬'(p) {
    await p.click('text=예제로 둘러보기'); await full(p); await p.click('text=여러 열 정렬'); await p.selectOption('[aria-label="1번째 기준"]', { label: '신청일' }); await p.click('text=+ 기준 추가'); await p.selectOption('[aria-label="2번째 기준"]', { label: '신청금액' }); await p.selectOption('[aria-label="2번째 순서"]', '1'); await p.click('dialog footer >> text=정렬');
    assert.deepEqual(await p.evaluate(() => app.sheet.rows.slice(1, 4).map(r => r[2].v)), [12000000, 20000000, 8500000]);
  },
  async '큰 파일과 외부 통신 차단'(p) {
    const w = new ExcelJS.Workbook(), s = w.addWorksheet('큰시트'); s.addRow(['번호', '이름', '금액', '두배']); for (let i = 1; i <= 50000; i++) s.addRow([i, '이름' + i, i * 10, { formula: `C${i + 1}*2`, result: i * 20 }]);
    const f = path.join(dir, 'big.xlsx'); await w.xlsx.writeFile(f); const t = Date.now(); await p.setInputFiles('input[type=file]', f); await p.waitForSelector('.fileitem', { timeout: 60000 }); const t1 = Date.now();
    await go(p, 'C2'); await p.keyboard.type('5'); await p.keyboard.press('Enter'); assert.equal(await cell(p, 'D2'), 10); const t2 = Date.now(); await p.keyboard.press('Control+End'); assert.match(await p.inputValue('.addr'), /D50001/); console.log(`  5만 행: 열기 ${t1 - t}ms, 첫 수정 ${t2 - t1}ms`);
    assert.equal(await p.evaluate(() => fetch('https://example.com').then(() => 'ok', () => 'blocked')), 'blocked'); errors.splice(0, errors.length, ...errors.filter(e => !/example\.com|Content Security|Fetch API/.test(e)));
  }
};
let fail = 0;
await Promise.all(Object.entries(cases).map(async ([n, fn]) => { const p = await start(); p.setDefaultTimeout(15000); try { await fn(p); console.log('통과', n); } catch (e) { fail++; console.log('실패', n, e.message.slice(0, 900)); await shot(p, 'fail-' + n); } }));
if (errors.length) { fail++; console.log('오류', errors.slice(0, 5)); }
if (requests.filter(u => !/example\.com/.test(u)).length) { fail++; console.log('외부 요청', requests); }
await br.close(); process.exit(fail ? 1 : 0);
