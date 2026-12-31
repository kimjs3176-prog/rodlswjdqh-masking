// SPDX-License-Identifier: AGPL-3.0-or-later
// 통합 검색(Ctrl+K)의 바로 답하기와, 기능을 업무 말로 찾는 낱말. 화면과 떨어진 순수 함수만 둔다. 적은 글은 어디로도 보내지 않는다.
(function () {
'use strict';
const inNode = typeof require !== 'undefined';
const O = inNode ? require('./office.js') : window.Office, R = inNode ? require('./repeat.js') : window.Repeat;

// 메뉴 이름을 몰라도 하려는 일을 적으면 찾는다. 이름에 이미 든 말은 적지 않는다
const WORDS = {
  mask: '주민번호 주민등록번호 전화번호 계좌번호 마스킹 비식별 지우기 비공개 정보공개 검은칠',
  shrink: '압축 메일 첨부 크기 큰파일 용량 초과', hwp: 'hwpx 압축 메일 첨부 크기 큰파일 용량 초과',
  bind: '병합 분할 묶기 쪽 추출 나누기 사진을 pdf로 변환 붙임 합본', photo: '문서 촬영 그림자 접힌 구겨진 스캐너 보정 펴기',
  image: '자르기 돌리기 모자이크 도장 화살표 배경 사진 크기 줄이기 밝기 캡처', edit: '도장 직인 서명 글 넣기 고치기 쪽 순서 돌리기 삭제 형광펜',
  forms: '양식 템플릿 기술이전 직무발명 계획서 보고서 신청서 공고 안내문 신구조문 명부 서명부 동의서 위촉 협약 회의록 공문 hwpx', excel: '엑셀로컬 xlsx csv 브이룩업 vlookup 중복 제거 피벗 명단 대조 합치기 필터 정렬',
  write: '공문 기안 맞춤법 표 합계 서식 정리 번호 띄어쓰기 한컴 상용구', merge: '메일머지 위촉장 상장 수료증 안내문 여러 장 명단으로 만들기',
  company: '사업자등록번호 휴업 폐업 상호 거래처 국세청 대표자', dupes: '같은 파일 사본 디스크 정리 용량 확보',
  dates: '영업일 근무일 디데이 며칠 휴일 납기 계약기간 공휴일', money: '일금 숫자 금액 변환 원정', signs: '특수문자 기호 동그라미 숫자 화살표 단위 괄호',
  cost: '용역 원가 견적 인건비 예정가격 일반관리비 이윤', receipt: '영수증 하이패스 여비 정산 통행료 코레일', weekly: '주간업무 실적 계획 보고',
  dock: '항상 위 반쪽 옆에 붙이기', backup: '보관 저장 usb', update: '버전 최신', trash: '복구 삭제한 되돌리기', transfer: '핸드폰 스마트폰 동기화 옮기기',
};

// ---------------------------------------------------------------- 셈
// 숫자와 + - × ÷ ( ) 만 읽는다. 끝까지 읽지 못하면 null
function calc(text) {
  const t = text.replace(/[,\s원]/g, '').replace(/[×xX]/g, '*').replace(/÷/g, '/');
  if (!/^[\d.+\-*/()%]+$/.test(t) || !/\d%?[+\-*/]/.test(t) || /^\d{1,4}([-/.])\d{1,2}(\1\d{1,2})?$/.test(t) || /^0\d+-/.test(t) || (t.match(/-/g) || []).length > 1 && /^[\d-]+$/.test(t)) return null;      // 날짜·전화·번호는 셈이 아니다
  let i = 0;
  const num = () => {
    if (t[i] === '(') { i++; const v = sum(); if (t[i++] !== ')') return NaN; return v; }
    if (t[i] === '-') { i++; return -num(); }
    const m = /^(?:\d+(?:\.\d+)?)/.exec(t.slice(i));
    if (!m) return NaN;
    i += m[0].length;
    if (t[i] === '%') { i++; return m[0] / 100; }
    return +m[0];
  };
  const mul = () => { let v = num(); while (t[i] === '*' || t[i] === '/') { const op = t[i++], w = num(); v = op === '*' ? v * w : v / w; } return v; };
  const sum = () => { let v = mul(); while (t[i] === '+' || t[i] === '-') { const op = t[i++], w = mul(); v = op === '+' ? v + w : v - w; } return v; };
  const v = sum();
  return i === t.length && Number.isFinite(v) && Math.abs(v) < 1e15 ? Number(v.toPrecision(15)) : null;
}

const comma = (n) => n.toLocaleString('ko-KR', { maximumFractionDigits: 6 });
const bizOk = (n) => /^\d{10}$/.test(n) && ((d) => (10 - ([1, 3, 7, 1, 3, 7, 1, 3, 5].reduce((s, w, i) => s + w * d[i], 0) + Math.floor(d[8] * 5 / 10)) % 10) % 10 === d[9])([...n].map(Number));

function dayAnswer(date, today, how = '') {
  const hol = O.HOLIDAYS, off = hol[date] || (/[토일]/.test(O.dotDate(date).slice(-2, -1)) ? '쉬는 날' : ''), gap = O.between(today, date, hol);
  const left = !gap.days ? '오늘' : gap.back ? `${gap.days}일 전` : `${gap.days}일 뒤 · ${O.dueTag({ date }, today, hol).split('· ')[1] || ''}`;
  return { kind: '날짜', title: O.dotDate(date), desc: [how, left, off, O.holGap(hol, [today, date]) ? '공휴일 확인 필요' : ''].filter(Boolean).join(' · '), copy: O.dotDate(date) };
}
function dates(q, today) {
  const hol = O.HOLIDAYS;
  let m = /^(?:오늘(?:부터|로부터)?\s*)?(근무일|영업일|평일)?\s*(\d{1,4})\s*(근무일|영업일|평일|일|주|개월|달|년)\s*(뒤|후|전)$/.exec(q);
  if (m) {
    const n = +m[2] * (m[4] === '전' ? -1 : 1), work = m[1] || /근무일|영업일|평일/.test(m[3]), unit = m[3];
    if (work && unit !== '일' && !/근무일|영업일|평일/.test(unit) || Math.abs(n) > 3660) return [];
    let date;
    if (/개월|달|년/.test(unit)) {
      const [y, mon, d] = today.split('-').map(Number), first = new Date(y, mon - 1 + n * (unit === '년' ? 12 : 1), 1), last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
      date = O.iso(new Date(first.getFullYear(), first.getMonth(), Math.min(d, last)));
    } else date = O.addDays(today, unit === '주' ? n * 7 : n, work ? 'work' : 'day', hol).date;
    return [dayAnswer(date, today, work ? '주말·공휴일 뺌' : '')];
  }
  m = /^(\d{4})[-./년]\s*(\d{1,2})[-./월]\s*(\d{1,2})[.일]?$/.exec(q);      // 지난 날도 요일을 알 수 있게
  if (m) { const d = new Date(+m[1], m[2] - 1, +m[3]); return d.getMonth() === m[2] - 1 && d.getDate() === +m[3] ? [dayAnswer(O.iso(d), today)] : []; }
  if (/^(?:오늘|내일|모레|글피|(?:이번|다음)\s?주.*|[월화수목금토일]요일|월말|\d{1,2}\s?[/월]\s?\d{1,2}일?)$/.test(q)) { const { due } = R.until(`${q}까지 일`, today); if (due) return [dayAnswer(due, today)]; }
  return [];
}

function money(q) {
  const vat = /^(?:부가세|부가가치세|vat)\s*(.+)$|^(.+?)\s*(?:부가세|부가가치세|vat)$/i.exec(q), text = vat ? vat[1] || vat[2] : q;
  const bare = text.replace(/[\s,]/g, '');
  if (!vat && (/^0/.test(bare) || /^\d{1,4}$/.test(bare) || !/^(?:[₩￦]|일?금)?(?:\d+(?:\.\d+)?|[\d일이삼사오육칠팔구십백천]+(?=[만억조]))[\d일이삼사오육칠팔구십백천만억조]*(?:원정?)?$/.test(bare))) return [];
  if (!vat && /^[^\d]{1,2}$/.test(bare)) return [];      // '이만', '조만' 은 이름이나 낱말일 때가 많다
  const v = O.hanToNum(text);
  if (!v || !Number.isSafeInteger(v)) return [];
  if (vat) { const net = Math.round(v / 1.1), tax = Math.floor(v / 10); return [{ kind: '금액', title: `공급가액 ${comma(net)}원 + 부가세 ${comma(v - net)}원`, desc: `${comma(v)}원에 부가세가 들어 있을 때`, copy: `${comma(net)}원, 부가세 ${comma(v - net)}원` }, { kind: '금액', title: `합계 ${comma(v + tax)}원`, desc: `${comma(v)}원에 부가세 ${comma(tax)}원을 더할 때`, copy: `${comma(v + tax)}원` }]; }
  const [[, official], [, paper]] = O.moneyForms(v);
  return [{ kind: '금액', title: official, desc: '공문 표기', copy: official }, { kind: '금액', title: paper, desc: '지출결의서 표기', copy: paper }];
}

// 적은 말에 바로 줄 수 있는 답. copy: 누르면 복사할 글, company: 기업조회할 번호, todo·note: 바로 넣을 글
function answers(text, today) {
  const q = text.trim();
  if (!q || q.length > 200) return [];
  const put = /^(할\s?일|메모)\s*[:：]?\s+(.+)$/.exec(q);
  if (put) {
    if (put[1] === '메모') return [{ kind: '넣기', title: `메모로 저장: ${put[2]}`, desc: '', note: put[2] }];
    const t = R.read(put[2], today);
    return [{ kind: '넣기', title: `할 일로 넣기: ${t.task}`, desc: [t.due && `${O.dotDate(t.due)}까지`, t.repeat && R.label(t.repeat, t.due)].filter(Boolean).join(' · '), todo: t }];
  }
  const digits = q.replace(/[\s-]/g, '');
  if (/^\d{3}-?\d{2}-?\d{5}$/.test(q.replace(/\s/g, '')) && (q.includes('-') || bizOk(digits)) && !/^0\d\d?-/.test(q)) return [{ kind: '조회', title: `사업자등록번호 ${digits.slice(0, 3)}-${digits.slice(3, 5)}-${digits.slice(5)} 기업조회`, desc: bizOk(digits) ? '번호의 짜임은 맞습니다' : '잘못 적은 번호입니다 (검증 숫자가 맞지 않음)', company: digits }];
  const day = dates(q, today);
  if (day.length) return day;
  const v = calc(q);
  if (v != null) return [{ kind: '셈', title: `${comma(v)}`, desc: Number.isInteger(v) && v >= 10000 ? `${O.hanAmount(v)}` : '', copy: comma(v) }];
  return money(q);
}

const api = { WORDS, answers, calc, bizOk };
if (inNode) module.exports = api; else window.Quick = api;
})();
