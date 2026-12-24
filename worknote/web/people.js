// SPDX-License-Identifier: AGPL-3.0-or-later
// 아무렇게나 적힌 글(명함, 메일 서명, 메신저 글, 엑셀 표)에서 연락처를 뽑는다. 글은 어디로도 보내지 않는다.
(function () {
'use strict';
const Office = typeof window !== 'undefined' ? window.Office : require('./office.js');
const FIELDS = ['name', 'org', 'dept', 'position', 'mobile', 'phone', 'email', 'memo'];

// ---------------------------------------------------------------- 낱말 알아보기
const TITLE_CORE = '대표이사|대표|회장|부회장|사장|부사장|전무이사|상무이사|전무|상무|이사장|이사|감사|고문|본부장|부장|차장|과장|대리|주임|사원|계장|반장|실장|팀장|센터장|소장|원장|부원장|단장|국장|처장|지사장|지점장|점장|파트장|그룹장|총장|학장|교장|교감|위원장|연구소장|연구위원|연구원|선임|책임|수석|전임|교수|교사|강사|박사|변호사|변리사|세무사|회계사|노무사|법무사|감정평가사|건축사|기술사|주무관|사무관|서기관|행정관|조사관|심사관|비서|매니저|간사|인턴|팀원|위원|연구관|연구사|지도관|지도사|전문관|전문위원|전문원|실무관|실무원|주사보|주사|서기보|서기|공무직|기간제|무기계약직|수의사|과장보좌|보좌관';
const TITLE_PRE = '(?:지방)?(?:농업|농촌|행정|임업|수의|환경|보건|시설|공업|전산|축산|해양수산|녹지|세무|사회복지)|지방|수석|책임|선임|주임|전임|위촉|객원|총괄|겸임|초빙|명예|부|조|상임|비상임|전문|선임급|책임급';
const JOSA = '(?:이고|이며|이구요|이고요|입니다|이에요|예요|에게|한테|께서|께|으로|로|은|는|이|가|을|를|의|과|와|도)?';
const TITLE_RX = new RegExp(`^((?:${TITLE_PRE})?(?:${TITLE_CORE}))(?:님)?${JOSA}$`);
const FUSED_RX = new RegExp(`^([가-힣]{2,4}?)((?:${TITLE_PRE})?(?:${TITLE_CORE}))(?:님)?${JOSA}$`);
const EN_TITLE = /^(?:(?:Senior|Junior|Chief|General|Deputy|Assistant|Vice|Sales|Project|Product|Marketing|Managing|Principal|Staff|Research|Technical|Software|Executive)\s+)*(?:CEO|CTO|CFO|COO|CMO|President|Director|Manager|Engineer|Officer|Researcher|Professor|Consultant|Analyst|Designer|Developer|Lead|Partner|Associate|Attorney)$/i;
const ORG_RX = /㈜|㈶|㈳|㈲|주식회사|유한회사|^(?:재단|사단)법인|(?:회사|법인|협회|학회|공사|공단|재단|진흥원|개발원|평가원|관리원|기술원|과학원|교육원|농업기술원|정보원|품질원|의료원|대학교|대학원|대학|고등학교|중학교|초등학교|유치원|어린이집|병원|의원|약국|은행|상사|물산|전자|건설|산업|기업|상회|식품|제약|화학|물류|통신|조합|농협|축협|수협|농원|농장|위원회|시청|군청|구청|도청|교육청|경찰청|농업기술센터|식량원|원예원|축산원|농과원|특작원|농기원|농촌진흥청|산림청|특허청|주민센터|행정복지센터|테크|테크놀로지|테크놀러지|시스템즈?|솔루션즈?|소프트|엔지니어링|컨설팅|코리아|홀딩스|파트너스|스튜디오|연합회|사무소|상공회의소|특허법인|법무법인|세무법인|회계법인|영농조합법인|농업회사법인)$/;
const EN_ORG = /\b(?:Inc|Corp|Corporation|Ltd|LLC|Company|Co|Group|University|Institute|Bank|Lab|Labs|Technologies|Solutions|Korea)\b\.?/i;
const DEPT_RX = /(?:팀|부|과|실|처|국|본부|센터|사업부|사업단|사업소|지사|지점|지부|파트|그룹|단|연구소|담당관|담당관실|영업소|출장소|사무국|기획관|T\/F|TF|TFT)$/;
const DEPT_STEM = /^(?:홍보|정보|안전|기보|자원|작물|육종|종자|토양|농업|농촌|식량|민원|전산|연구|주차|구매|인사|지원|조사|심사|감사|교육|전략|계약|주택|원예|조달|차량|진흥|유통|하천|도로|방재|보안|채권|여신|수신|복지|문화|체육|기획|총무|재무|회계|영업|생산|품질|개발|기술|관리|운영|사업|행정|법무|홍보|마케팅|디자인|물류|자재|설비|시설|환경|건축|토목|농정|축산|산림|세무|예산|경리|경영|고객|서비스|신사업|해외|국제|수출|무역|편집|제작|비서|원무|간호|입학|학생|교무|노무|노사|방송|전기|기계|임상|구조|현장|공사|공무|견적|설계|이전|인증|창업|투자|특허|평가|검사|분석|시험)/;
const isDept = (w) => /^[가-힣A-Za-z0-9·&/-]{2,}$/.test(w) && DEPT_RX.test(w) && !TITLE_RX.test(w) && (w.length > 2 || DEPT_STEM.test(w)) && (w.length >= 5 || /(?:팀|센터|본부|지사|지점|지부|파트|그룹|담당관|사업부|사업단|연구소|사무국|TF|TFT)$/.test(w) || DEPT_STEM.test(w) || !Office.cellName(w));
const isOrg = (w) => ORG_RX.test(w) && !TITLE_RX.test(w) || /^[가-힣]{4,}연구원$/.test(w) && !TITLE_RX.test(w) || /^[가-힣]{2,}(?:청|부처)$/.test(w) && w.length >= 3 && !Office.cellName(w);
const DEPT_HEAD = /^(.+(?:팀|과|부|실|국|센터|본부|지점|지사|단|연구소))장(?:님)?$/;       // 총무팀장 → 총무팀, 팀장
const CORP = /^(?:주식회사|유한회사|(?:재단|사단|특허|법무|세무|회계|노무|농업회사|영농조합)법인)$/;
const strip = (w) => w.replace(/(?:님|씨|귀하)$/, '');
const isName = (w) => Office.cellName(w) && !/^이(?:에|예|구|고)요$/.test(w) && !isOrg(w) && !(DEPT_RX.test(w) && DEPT_STEM.test(w)) && !/(?:팀|센터|본부|지사)$/.test(w);
const SENTENCE = /(?:니다|세요|니까|까요|에요|예요|해요|어요|아요|네요|군요|바람|부탁|드림|올림|배상)[\s.!?~^]*$|[?!]\s*$/;
const EN_NAME = /^[A-Z][a-z]+(?:[ -](?:[A-Z]\.?|[A-Z][a-z'’]+(?:-[A-Za-z][a-z]+)?)){1,2}$/;

// ---------------------------------------------------------------- 항목 이름
const LABELS = [
  ['name', '이름|성명|성함|담당자명|고객명|Name'], ['who', '담당자|담당|실무자|대표자|연락 ?담당|(?:[가-힣]{2,4} ?)?문의처?|연락처|받는 ?사람|보낸 ?사람'],
  ['org', '소속|회사명|회사|기관명|기관|상호|업체명|업체|거래처|단체명|Company'], ['dept', '부서명|부서|소속 ?부서|팀|Dept'],
  ['position', '직위|직책|직급|직함|Title|Position'], ['address', '주소|소재지|Address|Add'],
  ['work', '담당 ?업무|업무|비고|메모|참고|Note'], ['web', '홈페이지|웹사이트|Homepage|Web|URL'],
  ['mobile', '휴대폰 ?번호|휴대폰|휴대전화|핸드폰|모바일|무선|개인 ?번호|Mobile|Cell|H\\.? ?P|C\\.? ?P|M|H'],
  ['fax', '팩스 ?번호|팩스|전송|Fax|F'], ['phone', '사무실 ?전화|사무실|유선|직통 ?전화|직통|대표 ?전화|대표 ?번호|회사 ?전화|전화 ?번호|전화|내선|Phone|Office|Tel|T|O|P'],
  ['email', '이메일 ?주소|이메일|전자 ?우편|메일 ?주소|메일|e-?mail|mail|E'],
].map(([k, rx]) => [k, new RegExp(`^(?:${rx})$`, 'i')]);
const kindOf = (label) => { const t = label.replace(/^[\s\-•·*▪■□○●◦☎✆📞📱✉📧🏠]+|[\s.)]+$/gu, ''); return LABELS.find(([, rx]) => rx.test(t))?.[0] || null; };
// 이름표로만 적힌 낱말. 값이 아니다
const BARE = /^(?:담당|담당자|실무자|문의|문의처|연락처|협조자|전화|전화번호|휴대폰|휴대전화|핸드폰|이메일|메일|팩스|전송|이름|성명|소속|부서|부서명|직위|직급|직책|비고|업무|담당업무|연번|순번)$/;
const HEAD = [['name', /^(?:이름|성명|성함|담당자명?|대표자명?|name)$/i], ['org', /^(?:소속|소속기관|회사명?|기관명?|업체명?|상호명?|거래처명?|단체명?|company)$/i], ['dept', /^(?:부서명?|소속부서|팀명?|department|dept)$/i],
  ['position', /^(?:직위|직책|직급|직함|직위\/?직책|title|position)$/i], ['mobile', /^(?:휴대폰|휴대전화|핸드폰|모바일|h\.?p\.?|mobile|cell|휴대폰번호|휴대전화번호|핸드폰번호)$/i],
  ['phone', /^(?:전화|전화번호|연락처|사무실|사무실전화|사무실번호|직통|직통번호|내선|유선|유선전화|tel|phone|office)$/i], ['email', /^(?:이메일|이메일주소|메일|메일주소|전자우편|e-?mail)$/i],
  ['memo', /^(?:메모|비고|참고)$/], ['skip', /^(?:no\.?|번호|순번|연번|구분번호|#)$/i]];

// ---------------------------------------------------------------- 번호
const PHONE = new RegExp('(?<![\\d-])(?:'
  + '(?:\\(?(?:\\+|00) ?82\\)?|(?<=[^\\d]|^)82(?=[- ]))[-. ]*(?:\\(0\\) ?)?0?(?<cc>\\d{1,2})[-. )]*(?<b1>\\d{3,4})[-. ]*(?<c1>\\d{4})'
  + '|\\(?(?<a>050\\d|01[016789]|02|0[3-7]\\d)\\)?(?: ?[-.)] ?| )?(?<b2>\\d{3,4})(?: ?[-.] ?| )?(?<c2>\\d{4})'
  + '|(?<z>10)-(?<b4>\\d{4})-(?<c4>\\d{4})'                              // 엑셀에서 맨 앞 0 이 빠진 휴대전화
  + '|(?<r>1[568]\\d\\d)[-. ](?<c3>\\d{4})'
  + ')(?![\\d-]*\\d)(?<tail>(?:~\\d{1,4})?(?:\\s*[,(]?\\s*(?:내선|교환|ext\\.?)\\s*(?:번호)?\\s*[:.]?\\s*(?<ext>\\d{2,5})\\)?)?)', 'gi');
function phoneOf(g) {
  const base = g.cc ? `${g.cc === '2' ? '02' : `0${g.cc}`}-${g.b1}-${g.c1}` : g.a ? `${g.a}-${g.b2}-${g.c2}` : g.z ? `010-${g.b4}-${g.c4}` : `${g.r}-${g.c3}`;
  return base + (/^~\d+/.exec(g.tail || '')?.[0] || '') + (g.ext ? ` (내선 ${g.ext})` : '');
}
// 지역 번호 없이 적은 번호(238-0976). 연도로 시작하는 문서 번호(2026-1234)나 긴 번호의 한 토막은 아니다
const LOCAL = /(?<![\d-])(?:[2-9]\d{2}|[3-9]\d{3})-\d{4}(?![\d-])/;
const isMobile = (n) => /^01[016789]-/.test(n);
const EMAIL = /[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}/g;
const WEB = /(?:https?:\/\/|www\.)[^\s,;<>()]+/gi;
const SIDO = '서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|충청[남북]도|전북|전남|전라[남북]도|경북|경남|경상[남북]도|제주';
const ADDRESS = new RegExp(`(?:\\[?\\(?\\d{5}\\)?\\]?\\s*)?(?:${SIDO})(?:특별자치시|특별자치도|특별시|광역시|도|시)?\\s+[가-힣]+(?:시|군|구|읍|면|동|로|길).*\\d.*$`);

// ---------------------------------------------------------------- 한 줄 읽기
const tidy = (s) => s.replace(/㈜/g, '(주)').replace(/㈶/g, '(재)').replace(/㈳/g, '(사)').replace(/㈲/g, '(유)').replace(/\s+/g, ' ').trim();
const trimMark = (s) => s.replace(/^[\s\-–•·*▪■□○●◦☎✆✉,;:|/>.]+|[\s\-–•·*,;:|/<☎✆✉]+$/g, '').replace(/^[📞📱📧🏠🏢]+\s*/u, '').trim();

function words(text, out, loose) {               // 전화·메일을 뺀 글 조각에서 이름·직위·부서·소속을 가린다
  const seg = trimMark(text);
  if (!seg) return;
  const lead = /^(이름|성명|성함|소속|회사명?|부서|직위|직책|직급)\s+(.+)$/.exec(seg);      // 쌍점 없이 '성명 홍길동'
  if (lead) { labelled(kindOf(lead[1]), lead[2], out, loose); return; }
  if (EN_TITLE.test(seg)) { out.push(['position', seg]); return; }
  if (EN_ORG.test(seg) && !/[가-힣]/.test(seg)) { out.push(['org', tidy(seg)]); return; }
  if (EN_NAME.test(seg)) { out.push(['enname', seg]); return; }
  if (BARE.test(seg)) return;
  let s = seg.replace(/^([가-힣]) ([가-힣]) ([가-힣])(?= |$)/, (m, a, b, c) => (isName(a + b + c) ? a + b + c : m))
    .replace(/(^| )([가-힣]) ([가-힣]{2})(?= |$)/, (m, p, a, b) => (isName(a + b) && !isDept(b) ? p + a + b : m));
  const list = s.split(/\s+/).flatMap((w) => { const m = DEPT_HEAD.exec(w); return m && isDept(m[1]) && !TITLE_RX.test(w) && (DEPT_STEM.test(w) || /\d/.test(w) || w.length >= 5) ? [m[1], `${/(?:연구소|센터|본부|지점|지사|.)$/.exec(m[1])[0].replace('연구소', '소')}장`] : [w]; });
  // 공문 끝의 '주무관 홍길동 팀장 김영희 과장 박보람'. 첫 사람이 담당자라 뒤에 적힌 번호를 받도록 맨 나중에 둔다
  if (list.length >= 4 && list.length % 2 === 0 && list.every((w, i) => (i % 2 ? isName(strip(w)) && !TITLE_RX.test(w) : TITLE_RX.test(w) || /^담당자?$/.test(w)))) {
    for (let i = list.length - 2; i >= 0; i -= 2) { out.push(['name', strip(list[i + 1])]); if (TITLE_RX.test(list[i])) out.push(['position', TITLE_RX.exec(list[i])[1]]); }
    return;
  }
  const kind = list.map((w) => (BARE.test(w) ? 'label' : ''));
  let name = -1, title = '';
  list.forEach((w, i) => { if (TITLE_RX.test(w)) { kind[i] = 'position'; title = title || w; } });
  for (let i = 0; i < list.length && name < 0; i++) {        // 직위 옆 이름, 붙여 쓴 이름(홍길동과장)이 가장 확실하다
    const w = strip(list[i]);
    if (!kind[i] && (kind[i + 1] === 'position' || kind[i - 1] === 'position') && isName(w)) { name = i; list[i] = w; }
  }
  for (let i = 0; i < list.length && name < 0; i++) {
    const m = !kind[i] && !isName(list[i]) && FUSED_RX.exec(list[i]);
    if (m && isName(m[1])) { name = i; list[i] = m[1]; out.push(['position', m[2]]); }
  }
  if (name < 0) {
    const plain = list.map((w, i) => (kind[i] ? '' : strip(w).replace(/(?:입니다|이고|이며|의|은|는)$/, (j, at) => (at >= 3 ? '' : j))));
    const found = plain.map((w, i) => (w && isName(w) ? i : -1)).filter((i) => i >= 0);
    const good = found.filter((i) => plain[i].length === 3 || list.length === 1 || /(?:님|씨|귀하)$/.test(list[i]));
    if (good.length && (!loose || plain[good[0]].length === 3)) { name = good.at(-1); list[name] = plain[name]; }
  }
  if (name >= 0) { kind[name] = 'name'; out.push(['name', list[name]]); }
  list.forEach((w, i) => {
    if (kind[i] === 'position') out.push(['position', TITLE_RX.exec(w)[1]]);
    else if (!kind[i]) kind[i] = isOrg(w) ? 'org' : isDept(w) ? 'dept' : '';
  });
  list.forEach((w, i) => { if (CORP.test(w) && i + 1 < list.length && !kind[i + 1]) kind[i + 1] = 'org'; });
  const lastOrg = kind.lastIndexOf('org');
  if (!loose) for (let i = 0; i < lastOrg; i++) if (!kind[i]) kind[i] = 'org';              // '한국 농업 회사'
  const orgs = list.filter((_, i) => kind[i] === 'org'), depts = list.filter((_, i) => kind[i] === 'dept');
  if (orgs.length) out.push(['org', tidy(orgs.join(' '))]);
  if (depts.length) out.push(['dept', depts.join(' ')]);
  const rest = list.filter((_, i) => !kind[i]).join(' ');
  if (rest && !loose && list.length === 1 && /^[가-힣A-Za-z&]{3,12}$/.test(rest)) { out.push(['solo', rest]); return; }      // 따로 떨어진 한 낱말: 회사 이름일 수 있다
  if (rest && !loose) out.push([(name >= 0 || title || depts.length) && !orgs.length && /[가-힣A-Za-z]{2}/.test(rest) && kind.indexOf('') < (name >= 0 ? name : kind.length) ? 'maybeorg' : 'other', tidy(rest)]);
}

const LABEL_AT = /^\s*([^:：\d@]{1,12}?)\s*[:：]\s*(.*)$/;
function free(text, out, loose) {                // 쉼표·빗금·괄호·탭으로 나눈 조각마다
  for (const part of text.split(/[|,;\t·•"“”<>()[\]{}]|\s\/\s|\/|\s{2,}|\s[-–]\s/)) {
    const m = LABEL_AT.exec(part), k = m && kindOf(m[1]);
    if (k) labelled(k, m[2], out, loose);
    else words(part, out, loose);
  }
}
function labelled(kind, value, out, loose) {
  const v = trimMark(value);
  if (!v) return;
  if (kind === 'name') { const got = []; words(v, got, false); if (got.some(([k]) => k === 'name')) out.push(...got); else out.push(['name', tidy(v)]); }
  else if (kind === 'who') free(v, out, loose);
  else if (kind === 'org' || kind === 'dept') {
    const got = []; words(v, got, false);
    const both = got.some(([k]) => k === 'org' || k === 'maybeorg') && got.some(([k]) => k === 'dept') && kind === 'org';
    if (both) for (const [k, x] of got) out.push([k === 'maybeorg' ? 'org' : k, x]);
    else out.push([kind, tidy(v)]);
  } else if (kind === 'position') out.push(['position', tidy(v)]);
  else if (kind === 'address') out.push(['address', tidy(v)]);
  else if (kind === 'work') out.push(['other', tidy(v)]);
  else if (kind === 'web') out.push(['web', v]);
  else out.push(['other', tidy(v)]);
}
function readLine(raw) {
  const out = [];
  let line = raw;
  const whole = LABEL_AT.exec(line), wk = whole && kindOf(whole[1]);
  if (wk === 'address' || wk === 'work' && !PHONE.test(line)) { PHONE.lastIndex = 0; labelled(wk, whole[2], out); return out; }
  PHONE.lastIndex = 0;
  const hits = [];
  const take = (rx, make) => { rx.lastIndex = 0; for (let m; (m = rx.exec(line));) { hits.push({ at: m.index, end: m.index + m[0].length, ...make(m) }); } };
  take(EMAIL, (m) => ({ key: 'email', value: m[0] }));
  take(WEB, (m) => ({ key: 'web', value: m[0].replace(/[.)]+$/, '') }));
  take(PHONE, (m) => ({ key: 'tel', value: phoneOf(m.groups) }));
  if (!hits.length) { const m = LOCAL.exec(line) || /(?:내선|교환)\s*(?:번호)?\s*[:.]?\s*(\d{3,5})(?![\d-])/.exec(line); if (m) hits.push({ at: m.index, end: m.index + m[0].length, key: 'tel', value: m[1] ? `내선 ${m[1]}` : m[0] }); }
  hits.sort((a, b) => a.at - b.at);
  const contact = hits.length > 0, loose = SENTENCE.test(line) || /(?:번호|메일|연락처)(?:는|은|로)\s/.test(line);
  let at = 0;
  const pieces = [];
  for (const hit of hits) {
    if (hit.at < at) continue;                   // 메일 주소 속 숫자
    let before = line.slice(at, hit.at), label = null;
    const lab = /(?:^|[\s,;|/()<>\t·-])([^\s,;|/()<>\t:：·-]{1,8}(?: ?(?:번호|전화|주소|폰|P))?|H\.? ?P|C\.? ?P|e-mail)\s*[:：.)☎]?\s*[(<]?\s*$/iu.exec(before);
    if (lab) { const k = kindOf(lab[1]); if (k && !['name', 'org', 'dept', 'position'].includes(k)) { label = k; before = before.slice(0, lab.index + lab[0].indexOf(lab[1])); } }
    pieces.push(['text', before]);
    let end = hit.end;
    const after = /^\s*\(([^()]{1,6})\)/.exec(line.slice(end));
    if (after && ['mobile', 'phone', 'fax'].includes(kindOf(after[1]))) { label = kindOf(after[1]); end += after[0].length; }
    pieces.push([hit.key === 'tel' ? (label === 'fax' ? 'fax' : isMobile(hit.value) ? 'mobile' : 'phone') : hit.key, hit.value]);
    at = end;
  }
  pieces.push(['text', line.slice(at)]);
  if (!contact) {
    const a = ADDRESS.exec(line);
    if (a) { free(line.slice(0, a.index), out); out.push(['address', tidy(a[0])]); return out; }
    if (loose) { const got = []; const own = /^(?:안녕하세요[.,!]?\s*)?(.{0,30}?)(?:입니다|드림|올림|배상)[\s.!]*$/.exec(line); if (own) free(own[1], got, true); return got.some(([k]) => k === 'name') ? got : [['left', raw.trim()]]; }
  }
  for (const [k, v] of pieces) {
    if (k !== 'text') out.push([k, v]);
    else { const a = ADDRESS.exec(v); if (a) { free(v.slice(0, a.index), out, loose); out.push(['address', tidy(trimMark(a[0]))]); } else free(v, out, loose); }
  }
  return out;
}

// ---------------------------------------------------------------- 사람마다 모으기
const blank = () => ({ name: '', org: '', dept: '', position: '', mobile: '', phone: '', email: '', notes: [], others: [], solo: '', lines: 0 });
const hasContact = (p) => !!(p.mobile || p.phone || p.email);
const digits = (s) => s.replace(/\D/g, '');
const add = (list, v) => { if (v && !list.includes(v)) list.push(v); };
function put(p, k, v) {
  if (k === 'mobile' || k === 'phone' || k === 'email') {
    if (!p[k]) p[k] = v;
    else if (p[k].toLowerCase() !== v.toLowerCase()) add(p.notes, `${{ mobile: '휴대전화', phone: '전화', email: '이메일' }[k]}: ${v}`);
  } else if (k === 'fax') add(p.notes, `팩스: ${v}`);
  else if (k === 'web') add(p.notes, `홈페이지: ${v}`);
  else if (k === 'address') add(p.notes, `주소: ${v}`);
  else if (k === 'maybeorg') { if (!p.org) p.org = v; else if (p.org !== v) add(p.others, v); }
  else if (k === 'solo') { if (!p.solo) p.solo = v; else add(p.others, v); }
  else if (k === 'other') add(p.others, v);
  else if (!p[k]) p[k] = v;
  else if (p[k] !== v) { if (k === 'position' && !p[k].includes(v)) p[k] += ` ${v}`; else if (k !== 'position') add(p.others, v); }
}

function freeText(lines, left) {
  const read = lines.map((raw) => (raw.trim() ? readLine(raw) : null));
  for (const toks of read) if (toks) {           // 영문 이름은 그 줄에 한글 이름이 없을 때만 이름으로 본다
    const ko = toks.some(([k]) => k === 'name');
    for (const t of toks) if (t[0] === 'enname') t[0] = ko ? 'other' : 'name';
  }
  const named = (toks) => !!toks?.some(([k]) => k === 'name');
  const people = [];
  let cur = null, head = null, gap = true;
  const start = () => { cur = blank(); people.push(cur); return cur; };
  read.forEach((toks, i) => {
    if (!toks) { gap = true; return; }
    if (toks.length && toks.every(([k]) => k === 'left')) { left.push(toks[0][1]); return; }
    const mine = toks.filter(([k]) => k !== 'left');
    if (!mine.length) return;
    let blockNamed = false;                      // 이 줄부터 빈 줄까지에 이름이 있는지
    for (let j = i; j < read.length && read[j]; j++) if (named(read[j])) { blockNamed = true; break; }
    const names = mine.filter(([k]) => k === 'name').length, contacts = mine.filter(([k]) => ['mobile', 'phone', 'email'].includes(k)).length;
    if (gap && blockNamed && cur?.name) cur = null;
    if (gap && cur && !cur.name && hasContact(cur) && blockNamed) cur = null;
    gap = false;
    if (!names) {
      const place = mine.every(([k]) => ['org', 'dept', 'maybeorg', 'solo', 'other'].includes(k)) && mine.some(([k]) => k !== 'other');
      const next = read.slice(i + 1).find((t) => t && !t.every(([k]) => k === 'left'));
      if (place && named(next) && (!cur || cur.name && hasContact(cur) && (cur.org || cur.lines === 1))) {      // 뒤에 올 사람들의 소속을 적은 줄
        cur = null;
        head = { org: '', dept: '', others: [], notes: [], solo: '', used: 0 };
        for (const [k, v] of mine) put(head, k === 'solo' ? 'maybeorg' : k, v);
        return;
      }
      if (cur && (!cur.name || cur.lines === 1) && contacts && mine.some(([k, v]) => ['mobile', 'email'].includes(k) && cur[k] && cur[k] !== v)) cur = null;     // 이름 없이 번호·메일만 적은 줄: 누구 것인지 알 수 없어 따로 둔다
      if (!cur) start();
      for (const [k, v] of mine) put(cur, k, v);
      if (contacts && cur.lines) head = null;    // 여러 줄로 적은 사람: 소속 줄은 그 사람 것이다
      cur.lines += 1;
      return;
    }
    let order = mine;
    if (names === 1) order = [...mine.filter(([k]) => k === 'name'), ...mine.filter(([k]) => k !== 'name')];
    else if (contacts && ['mobile', 'phone', 'email'].includes(mine[0][0]) && mine.at(-1)[0] === 'name') {       // 번호 이름 번호 이름
      order = []; let hold = [];
      for (const t of mine) { if (t[0] === 'name') { order.push(t, ...hold); hold = []; } else hold.push(t); }
      order.push(...hold);
    } else {                                     // 조각 안에서 이름보다 먼저 나온 소속을 이름 뒤로
      order = []; let hold = [];
      for (const t of mine) {
        if (t[0] === 'name') { order.push(t, ...hold); hold = []; }
        else if (['org', 'position', 'dept', 'maybeorg', 'solo'].includes(t[0]) && (!order.length || order.at(-1) && ['mobile', 'phone', 'email'].includes(order.at(-1)[0]))) hold.push(t);
        else order.push(t);
      }
      order.push(...hold);
    }
    for (const [k, v] of order) {
      if (k === 'name') {
        if (!cur || cur.name) start();
        cur.name = v;
        cur.head = head;
        if (head) head.used += 1;
      } else put(cur || start(), k, v);
    }
    cur.lines += 1;
  });
  for (const p of people) if (p.head) { if (!p.org) p.org = p.head.org; if (!p.dept && (!p.org || p.org === p.head.org)) p.dept = p.head.dept; for (const o of p.head.others) add(p.others, o); }
  return people;
}

// 홈페이지의 표를 복사하면 칸마다 한 줄이 되기도 한다. 항목 이름이 이어진 줄을 머리로 보고 도로 표로 만든다. '이름 / 홍길동' 처럼 번갈아 적은 것은 한 줄로 잇는다
const headOf = (n) => { const t = n.replace(/\s/g, ''), short = t.replace(/\([^()]*\)$/, ''); return (HEAD.find(([, rx]) => rx.test(t)) || HEAD.find(([, rx]) => rx.test(short)))?.[0] || ''; };
const headLike = (l) => !!headOf(l) || /^(?:담당 ?업무|주요 ?업무|업무|구분|팩스|팩스 ?번호|주소)$/.test(l.trim());
function stand(lines) {
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    if (!headLike(lines[i])) { out.push(lines[i]); continue; }
    let j = i;
    const heads = [];
    while (j < lines.length && (headLike(lines[j]) || !lines[j].trim() && heads.length && headLike(lines[j + 1] || ''))) { if (lines[j].trim()) heads.push(lines[j].trim()); j++; }
    const cols = heads.map(headOf), n = heads.length;
    if (n >= 2 && cols.includes('name')) {
      const cells = [];
      let end = j;
      for (; end < lines.length && !headLike(lines[end]); end++) if (lines[end].trim()) cells.push(lines[end].trim());
      const rows = Array.from({ length: Math.ceil(cells.length / n) }, (_, k) => cells.slice(k * n, k * n + n));
      const fits = rows.length && cells.every((c) => !c.includes('\t')) && rows.every((row) => row.length >= n - 1 && cols.every((c, k) => {
        const v = row[k] || '', tel = (LOCAL.test(v) || (PHONE.lastIndex = 0, PHONE.test(v)));
        return c === 'mobile' || c === 'phone' ? tel || /^[-\s\d]*$/.test(v) : c === 'email' ? /@|^-?$/.test(v) : !tel;
      }));
      if (fits) { out.push('', heads.join('\t'), ...rows.map((row) => row.join('\t')), ''); i = end - 1; } else i = j - 1;      // 맞지 않으면 머리만 버린다
      continue;
    }
    if (n === 1 && lines[j]?.trim() && !/[:：\t]/.test(lines[j])) { out.push(`${heads[0]}: ${lines[j].trim()}`); i = j; continue; }
    out.push(lines[i]);
  }
  return out;
}

function table(lines, left) {                    // 첫 줄에 항목 이름이 있는 표 (엑셀에서 복사, 표시로 그린 표, CSV)
  for (let i = 0; i < Math.min(lines.length, 6); i++) {
    const sep = ['\t', '|', ','].find((c) => lines[i].split(c).length > 1);
    if (!sep) continue;
    const cut = (l) => { const c = l.split(sep).map((x) => x.trim().replace(/^"|"$/g, '')); return sep === '|' ? c.slice(l.trim().startsWith('|') ? 1 : 0, l.trim().endsWith('|') ? -1 : undefined) : c; };
    const names = cut(lines[i]), cols = names.map(headOf);
    if (!cols.includes('name') || cols.filter((c) => c && c !== 'skip').length < 2) continue;
    const people = [], above = {};
    const lead = cols.indexOf('name');
    let j = i + 1;
    for (; j < lines.length && lines[j].trim() && lines[j].includes(sep); j++) {
      let cells = cut(lines[j]);
      const short = cols.length - cells.length, telAt = cols.findIndex((c) => c === 'phone' || c === 'mobile');
      const tel = (v) => { PHONE.lastIndex = 0; return PHONE.test(v || ''); };
      if (people.length && short > 0 && short <= lead && telAt >= 0 && !tel(cells[telAt]) && tel(cells[telAt - short])) cells = [...Array(short).fill(''), ...cells];      // 여러 줄에 걸친 앞 칸은 다음 줄부터 빠져 있다
      if (cells.every((c) => /^[-:=\s]*$/.test(c))) continue;
      const p = blank(); p.lines = 1;
      cols.forEach((k, n) => { if (n < lead && (k === 'org' || k === 'dept')) { if (cells[n]) above[n] = cells[n]; else if (above[n]) cells[n] = above[n]; } });      // 합쳐진 소속·부서 칸은 첫 줄에만 있다
      cells.forEach((v, n) => {
        const k = cols[n] === 'skip' && tel(v) ? 'phone' : cols[n];      // '번호' 가 순번이 아니라 전화번호인 표
        if (!v || k === 'skip') return;
        if (k === 'mobile' || k === 'phone') {
          const fixed = /^10\d{8}$/.test(digits(v)) && !/^\+|^0/.test(v) ? `0${digits(v)}` : v;
          PHONE.lastIndex = 0;
          const got = [...fixed.matchAll(PHONE)].map((m) => phoneOf(m.groups));
          if (got.length) for (const x of got) put(p, isMobile(x) ? 'mobile' : 'phone', x); else put(p, k, v);
        } else if (k === 'email') { const got = v.match(EMAIL); for (const x of got || [v]) put(p, 'email', x); }
        else if (k === 'memo') add(p.notes, v);
        else if (k === 'name') { const got = []; words(v.replace(/[()]/g, ' '), got, false); const nm = got.find(([x]) => x === 'name'); p.name = nm ? nm[1] : tidy(v); if (nm) for (const [x, y] of got) if (x === 'position' && !cols.includes('position')) put(p, x, y); }
        else if (k) put(p, k, tidy(v));
        else if (names[n]) add(p.notes, `${names[n]}: ${v}`);
      });
      if (p.name || hasContact(p)) people.push(p); else left.push(lines[j].trim());
    }
    if (people.length) return { people, before: lines.slice(0, i), after: lines.slice(j) };
  }
  return null;
}

const same = (a, b) => (!!a.mobile && digits(a.mobile) === digits(b.mobile)) || (!!a.email && a.email.toLowerCase() === (b.email || '').toLowerCase());
const flat = (s) => s.replace(/\(주\)|㈜|주식회사|[\s-]/g, '').toLowerCase();
const clash = (a, b, k) => !!a[k] && !!b[k] && flat(a[k]) !== flat(b[k]);
// 같은 사람인지: 이름이 같고 번호·메일·소속이 어긋나지 않거나, 이름이 어긋나지 않고 휴대전화·메일이 같다 (대표 메일을 함께 쓰는 다른 사람은 다른 사람)
function samePerson(a, b) {
  const an = (a.name || '').replace(/\s/g, ''), bn = (b.name || '').replace(/\s/g, '');
  if (an && bn && an !== bn) return false;
  if (same(a, b)) return true;
  return !!an && an === bn && !clash(a, b, 'mobile') && !clash(a, b, 'email') && !clash(a, b, 'org');
}

// 아주 긴 줄은 낱말 사이에서 끊어 읽는다 (한 줄이 길수록 몇 곱절 느려지지 않게)
const MAX_LINE = 3000;
function chop(l) {
  const out = [];
  while (l.length > MAX_LINE) { const at = Math.max(...[',', ';', '\t', ' '].map((c) => l.lastIndexOf(c, MAX_LINE))) + 1 || MAX_LINE; out.push(l.slice(0, at)); l = l.slice(at); }
  return [...out, l];
}
const spaced = (l) => l.replace(/^(\s*)((?:[가-힣] +){1,4}[가-힣])(?=\s*[:：\t])/, (m, a, b) => (kindOf(b.replace(/ /g, '')) ? a + b.replace(/ /g, '') : m));      // '성 명 :'
// 공문 끝의 시행·접수 줄, 공개 여부, 메신저가 붙인 시각은 연락처와 상관없다
const noise = (l) => (/^\s*시행\s.+-\d+.*$|^\s*협조자\s*$/.test(l) || !/[\t|,]/.test(l) && / /.test(l.trim()) && l.trim().split(/ +/).every((w) => BARE.test(w)) ? '' : l.replace(/[/\s]*(?:대국민|부분|비) ?공개\s*$/, '').replace(/\[?(?:오전|오후) ?\d{1,2}:\d{2}\]?/g, ' ').replace(/^\s*우\s*(?=\d{5}\s)/, ''));
function parse(text) {
  const left = [];
  const lines = stand(String(text || '').replace(/[\p{Extended_Pictographic}\ufe0f]/gu, ' ').replace(/[ㆍ・]/g, '·').normalize('NFKC').replace(/\r\n?/g, '\n').replace(/[\u200b-\u200d\u2060\ufeff\u00ad]/g, '')
    .replace(/[‐‑‒–—―−ㅡ]/g, '-').replace(/\(\s*주\s*\)/g, '㈜').replace(/\(\s*재\s*\)/g, '㈶').replace(/\(\s*사\s*\)/g, '㈳').replace(/\(\s*유\s*\)/g, '㈲').replace(/mailto:/gi, '').replace(/ {4,}/g, '   ')
    .split('\n').flatMap(chop).flatMap((l) => ((l.match(EMAIL) || []).length > 1 && /[;>]/.test(l) ? l.split(/;|(?<=>)\s*,/) : [l])).map((l) => l.replace(/^\s*(?:>\s*)+/, '').replace(/^\s*(?:\d{1,3}[.)]|[-•·*▪■□○●◦])\s+/, '')).map((l) => (/^[\s\-=_*~]*$/.test(l) ? '' : noise(spaced(l)))));
  const t = table(lines, left);
  const found = t ? [...freeText(t.before, left), ...t.people, ...freeText(t.after, left)] : freeText(lines, left);
  const people = [], known = new Map();          // 이름·휴대전화·메일로 먼저 찾아 둔다 (수천 명이어도 빠르게)
  const marks = (r) => [r.name && `n${r.name.replace(/\s/g, '')}`, r.mobile && `m${digits(r.mobile)}`, r.email && `e${r.email.toLowerCase()}`].filter(Boolean);
  for (const p of found) {
    if (!p.name && !hasContact(p)) { for (const v of [p.org, p.dept, p.position, p.solo, ...p.others, ...p.notes]) if (v) left.push(v); continue; }
    if (p.solo) { if (!p.org) p.org = p.solo; else if (p.solo !== p.org) add(p.others, p.solo); }
    const rec = { name: tidy(p.name), org: p.org, dept: p.dept, position: p.position, mobile: p.mobile, phone: p.phone, email: p.email, memo: [...p.others, ...p.notes].join('\n') };
    let twin = marks(rec).flatMap((m) => known.get(m) || []).find((q) => samePerson(q, rec));
    if (twin) Object.assign(twin, fill(twin, rec)); else people.push(twin = rec);
    for (const m of marks(twin)) { const list = known.get(m); if (!list) known.set(m, [twin]); else if (list.length < 50 && !list.includes(twin)) list.push(twin); }
  }
  return { people, left };
}

// 이미 있는 연락처에서 비어 있는 칸만 채울 값. 다른 번호·메일은 메모에 적고, 적혀 있던 것은 바꾸지 않는다
function fill(old, rec) {
  const out = {}, notes = [];
  for (const k of FIELDS) {
    if (k === 'memo' || !rec[k]) continue;
    if (!old[k]) out[k] = rec[k];
    else if (clash(old, rec, k) && !(old.memo || '').includes(rec[k])) notes.push(`${{ org: '소속', dept: '부서', position: '직위', mobile: '휴대전화', phone: '전화', email: '이메일', name: '이름' }[k]}: ${rec[k]}`);
  }
  for (const l of (rec.memo || '').split('\n')) if (l && !(old.memo || '').split('\n').includes(l)) notes.push(l);
  if (notes.length) out.memo = [old.memo, ...notes].filter(Boolean).join('\n');
  return out;
}

// 겹치는 연락처 묶음 [{ keep: 남길 것, rest: 합칠 것들, values: 남길 것에 더할 값, sure }]. sure 는 휴대전화나 메일까지 같은 묶음
function twins(list) {
  const full = (c) => FIELDS.filter((k) => c[k]).length, groups = [], known = new Map();
  const marks = (r) => [r.name?.trim() && `n${r.name.replace(/\s/g, '')}`, digits(r.mobile || '') && `m${digits(r.mobile)}`, r.email && `e${r.email.toLowerCase()}`].filter(Boolean);
  const order = [...list].sort((a, b) => !a.name?.trim() - !b.name?.trim() || (b.favorite || 0) - (a.favorite || 0) || full(b) - full(a) || a.id - b.id);      // 많이 적힌 것에 합친다
  for (const c of order) {
    if (!marks(c).length) continue;
    const near = [...new Set(marks(c).flatMap((m) => known.get(m) || []))].filter((g) => samePerson(g.all, c));
    const exact = near.filter((g) => same(g.all, c));
    const to = exact.length === 1 ? exact[0] : !exact.length && near.length === 1 ? near[0] : null;      // 여럿과 맞으면 누구인지 알 수 없다
    if (to) { to.sure &&= exact.length === 1; to.rest.push(c); Object.assign(to.all, fill(to.all, c)); } else if (!near.length) groups.push({ keep: c, rest: [], all: { ...c }, sure: true });
    const g = to || (near.length ? null : groups.at(-1));
    if (g) for (const m of marks(g.all)) { const at = known.get(m); if (!at) known.set(m, [g]); else if (at.length < 50 && !at.includes(g)) at.push(g); }
  }
  return groups.filter((g) => g.rest.length).map(({ keep, rest, all, sure }) => ({ keep, rest, sure,
    values: Object.fromEntries([...FIELDS.filter((k) => all[k] !== keep[k]).map((k) => [k, all[k]]), ...(rest.some((c) => c.favorite) && !keep.favorite ? [['favorite', 1]] : [])]) }));
}

// '김가람 과장, 총무팀 이나래' 처럼 적은 참석자에 맞는 연락처. 이름이 같은 사람이 여럿이고 소속으로도 가릴 수 없으면 엉뚱한 사람일 수 있어 뺀다
const squash = (s) => String(s || '').replace(/\s/g, '').toLowerCase();
function named(list, text) {
  const out = [], has = (t) => list.some((c) => squash(c.name) && squash(t).includes(squash(c.name)));
  // '김가람/대한물산' 은 한 사람, '김가람/이나래' 는 두 사람
  const parts = String(text || '').split(/[,，·;\n]+/).flatMap((p) => { const bits = p.split('/'); return bits.length > 1 && bits.every(has) ? bits : [bits.join(' ')]; });
  for (const part of parts) {
    const words = part.replace(/[()[\]]/g, ' ').split(/\s+/).filter(Boolean).map((w) => w.replace(/님$/, '')), spans = new Map();      // '남궁 라온' 처럼 띄어 적은 이름도
    for (let i = 0; i < words.length; i++) for (let n = 1; n < 5 && i + n <= words.length; n++) spans.set(squash(words.slice(i, i + n).join('')), [i, i + n]);
    let names = [...new Set(list.map((c) => squash(c.name)).filter((n) => n && spans.has(n)))];
    names = names.filter((a) => !names.some((b) => b !== a && b.length > a.length && spans.get(b)[0] <= spans.get(a)[0] && spans.get(b)[1] >= spans.get(a)[1]));      // '이 나래' 는 나래가 아니라 이나래
    names.sort((a, b) => spans.get(a)[0] - spans.get(b)[0]);
    // 이름과 직위를 뺀 나머지는 소속으로 본다. 하나라도 연락처와 다르면 이름만 같은 다른 사람일 수 있다
    const where = words.filter((w, k) => !names.some((n) => k >= spans.get(n)[0] && k < spans.get(n)[1]) && !TITLE_RX.test(w) && !/^(?:외|및|등|\d{1,3}[명인]?|0\d[\d-]{7,}|불참|온라인|대면|비대면|배석|(?:참석|참여)?(?:예정|자)?|참석|참여|[&+-])$/.test(w)).map(squash);
    const fits = (c) => where.every((w) => [c.org, c.dept].some((x) => x && w.length > 1 && squash(x).includes(w)));
    for (const n of names) {
      let found = list.filter((c) => squash(c.name) === n);
      if (where.length) found = found.filter((c) => fits(c) || (found.length === 1 && !c.org?.trim() && !c.dept?.trim() && where.every((w) => w.length > 1)));
      if (found.length === 1 && !out.includes(found[0])) out.push(found[0]);
    }
  }
  return out;
}
// 이메일 칸에서 주소 하나 ('이름 <주소>' 나 여럿을 적은 칸이면 처음 것)
const mailOf = (c) => /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/.exec(c.email || '')?.[0] || '';

const api = { mailOf, FIELDS, parse, samePerson, fill, twins, named };
if (typeof window !== 'undefined') window.People = api;
if (typeof module !== 'undefined') module.exports = api;
})();
