// SPDX-License-Identifier: AGPL-3.0-or-later
// 작성 도우미의 셈: 공문·보고서 문구, 글 다듬기 규칙, 날짜·시각 표기, 줄머리 기호. 화면(writepage.js)과 떨어진 순수 함수만 둔다.
// 적은 글은 어디로도 보내지 않는다. 규칙은 「행정업무의 운영 및 혁신에 관한 규정」 제7조, 같은 규정 시행규칙 제2조·제4조와 행정안전부 「2025 행정업무운영 편람」을 따르고, 앞뒤를 보지 않아도 틀림없는 것만 담는다.
(function(){
'use strict';
const O=typeof window!=='undefined'?window.Office:require('./office.js');

// ── 문구 ────────────────────────────────────────────────────────────────
const PHRASES=[
  ['공문 시작', [
    '1. 관련: ○○부 ○○○과-○○○(20○○. ○. ○., “○○ 행사 관련 협조 요청”)호',
    '1. 귀 기관의 무궁한 발전을 기원합니다.',
    '1. 관련: 「○○○○법」 제○조 및 같은 법 시행령 제○조',
    '2. 위 호와 관련하여 ○○○○을 다음과 같이 알려 드립니다.',
    '2. ○○○○ 추진을 위해 아래와 같이 협조를 요청하오니, 20○○. ○. ○.(○)까지 회신하여 주시기 바랍니다.']],
  ['요청·협조', [
    '바쁘시더라도 기한 안에 제출하여 주시기 바랍니다.',
    '담당 부서에 널리 알려 주시고, 많은 관심과 참여를 부탁드립니다.',
    '해당 사항이 없는 경우에도 ‘해당 없음’으로 회신하여 주시기 바랍니다.',
    '기한까지 회신이 없으면 의견이 없는 것으로 보고 처리하겠습니다.',
    '소속 직원이 참석할 수 있도록 협조하여 주시기 바랍니다.',
    '제출하신 자료에 보완할 사항이 있어 아래와 같이 보완을 요청합니다.']],
  ['회신·제출', [
    '귀 기관에서 요청하신 ○○○○에 대하여 붙임과 같이 회신합니다.',
    '○○○○ 자료를 붙임과 같이 제출합니다.',
    '검토한 결과 별도 의견이 없음을 알려 드립니다.',
    '검토 의견을 다음과 같이 회신하오니 업무에 참고하시기 바랍니다.']],
  ['안내·통보', [
    '○○○○을 아래와 같이 개최하오니 참석하여 주시기 바랍니다.',
    '○○○○ 일정이 다음과 같이 변경되었음을 알려 드립니다.',
    '귀하께서 신청하신 ○○○○의 심사 결과를 다음과 같이 알려 드립니다.',
    '자세한 내용은 ○○○○부(담당자 ○○○, ☎ ○○○-○○○○-○○○○)로 문의하시기 바랍니다.',
    '예산 사정이나 추진 여건에 따라 내용이 바뀔 수 있습니다.']],
  ['일시·장소', [
    '가. 일시: 20○○. ○. ○.(○) 14:00~16:00\n나. 장소: ○○○○ 회의실(○층)\n다. 대상: ○○○○ 담당자 ○○명\n라. 내용: ○○○○ 추진 방향 논의',
    '가. 제출 기한: 20○○. ○. ○.(○) 18:00까지\n나. 제출 방법: 전자우편 또는 전자문서\n다. 제출 서류: 붙임 서식']],
  ['붙임·끝', [
    '붙임  ○○○○ 1부.  끝.',
    '붙임  1. ○○○○ 계획(안) 1부.\n      2. ○○○○ 신청서 서식 1부.  끝.',
    '붙임  ○○○○ 1부(별도 송부).  끝.']],
  ['계획서', [
    '□ 추진 배경',
    '○ (목적) ○○○○을 통해 ○○○○ 기반을 마련하고자 함',
    '○ (필요성) ○○○○ 수요가 늘어남에 따라 체계적인 지원 방안이 필요함',
    '□ 추진 개요\n○ (사업명) ○○○○\n○ (기간) 20○○. ○. ○.~20○○. ○. ○.\n○ (대상) ○○○○\n○ (예산) 금○○○,○○○원(금○○○원)',
    '□ 추진 일정\n○ 계획 수립: 20○○. ○.\n○ 공고 및 접수: 20○○. ○.\n○ 심사 및 선정: 20○○. ○.\n○ 결과 보고: 20○○. ○.',
    '□ 기대 효과\n○ ○○○○을 통한 ○○○○ 활성화\n○ ○○○○ 절차 개선으로 업무 효율 향상']],
  ['보고서', [
    '○○○○ 추진 결과를 다음과 같이 보고드립니다.',
    '○ (성과) 전년 대비 ○○% 증가한 ○○건을 달성함',
    '○ (문제점) ○○○○이 부족하여 ○○○○에 어려움이 있음',
    '○ (개선 방안) ○○○○ 절차를 간소화하고 ○○○○을 확대함',
    '□ 향후 계획\n○ 20○○. ○.: ○○○○ 추진\n○ 20○○. ○.: 결과 점검 및 보완',
    '□ 행정 사항\n○ 소요 예산은 ○○○○ 사업비에서 집행\n○ 세부 사항은 관련 규정에 따름']],
].map(([title, items])=>({title, items}));

// 띄어쓰기는 보지 않고, 여러 낱말이면 모두 들어 있는 문구
function findPhrases(text, groups=PHRASES){ const words=String(text||'').trim().toLowerCase().split(/\s+/).filter(Boolean); if(!words.length) return groups;
  return groups.map(({title, items})=>({title, items:items.filter(t=>words.every(w=>(title+t).toLowerCase().replace(/\s/g,'').includes(w)))})).filter(g=>g.items.length); }

// ── 글 다듬기 ───────────────────────────────────────────────────────────
const WD='일월화수목금토';
const real=(y,m,d)=>{ const t=new Date(y,m-1,d); return t.getFullYear()===y&&t.getMonth()===m-1&&t.getDate()===d?t:null; };
const two=n=>String(n).padStart(2,'0');
const clock=(half,h,m)=>{ h=+h; m=+(m||0); if(m>59||h>24||(half&&(h<1||h>12))) return ''; if(half==='오후'&&h<12) h+=12; if(half==='오전'&&h===12) h=0; return `${two(h)}:${two(m)}`; };
// 그대로 바꾸면 되는 말. [틀린 말, 바른 말, 까닭]
const SPELL='맞춤법에 맞는 말입니다.', LOAN='외래어 표기법에 맞는 말입니다.', EASY='쉬운 우리말로 바꿉니다.', TWICE='같은 뜻이 겹칩니다.', SPACE='띄어쓰기를 바로잡습니다.';
const WORDS=[
  ...'몇일:며칠|됬:됐|할께:할게|드릴께:드릴게|왠만:웬만|금새:금세|역활:역할|희안:희한|일일히:일일이|틈틈히:틈틈이|깨끗히:깨끗이|남여:남녀|일사분란:일사불란|최소값:최솟값|최대값:최댓값|자부담율:자부담률|회계년도:회계 연도|일찌기:일찍이|오랫만:오랜만|갯수:개수|댓가:대가|촛점:초점|싯가:시가|어떻해:어떡해|결제권자:결재권자|내부 결제:내부 결재|내부결제:내부 결재|안되요:안 돼요|않됩니다:안 됩니다|않되:안 되|통채로:통째로|뒤치닥거리:뒤치다꺼리|비률:비율|백분률:백분율|참석율:참석률|출석율:출석률|합격율:합격률|취업율:취업률|경쟁율:경쟁률|달성율:달성률|집행율:집행률|성공율:성공률|이행율:이행률|응답율:응답률|환률:환율|할인률:할인율|증가률:증가율|감소률:감소율|이자률:이자율|참여률:참여율'
    .split('|').map(x=>[...x.split(':'), SPELL]),
  ...'워크샵:워크숍|컨퍼런스:콘퍼런스|서포터즈:서포터스|뱃지:배지|어플리케이션:애플리케이션|메세지:메시지|컨텐츠:콘텐츠|리더쉽:리더십|파트너쉽:파트너십|멤버쉽:멤버십|심포지움:심포지엄|팜플렛:팸플릿|브로셔:브로슈어|프리젠테이션:프레젠테이션|렌트카:렌터카|악세사리:액세서리|플랭카드:플래카드|플랜카드:플래카드|쥬스:주스|까페:카페|타겟:타깃|컨소시움:컨소시엄|비지니스:비즈니스|카달로그:카탈로그|앙케이트:앙케트|로얄티:로열티|라이센스:라이선스|스케쥴:스케줄|악셀러레이터:액셀러레이터'
    .split('|').map(x=>[...x.split(':'), LOAN]),
  ...'금번:이번|금회:이번|시건장치:잠금장치|자동제세동기:자동 심장 충격기|내구 연한:사용 연한|초도순시:첫 시찰|확행 바랍니다:꼭 하시기 바랍니다|적의 조치하기 바람:적절히 조치하기 바랍니다|적의 조치:적절한 조치|수의 시담:가격 협의|예산 지변 과목:예산 과목|여입 결의:회수 결정|킥오프 회의:첫 회의|액션 플랜:실행 계획|가일층:한층 더|행선지:목적지|상회하는:웃도는|하회하는:밑도는|상이한:다른|용이한:쉬운|별건:다른 건|동년:같은 해|동월:같은 달|상기의:위의|차년도:다음 연도|제반:여러|득하여:받아|익일:다음 날|익월:다음 달|익년:다음 해|필히:반드시|양지하시기 바랍니다:알아 두시기 바랍니다|양지하여 주시기 바랍니다:알아 두시기 바랍니다|금일:오늘|금월:이번 달|금년도:올해|금년:올해|별첨과 같이:붙임과 같이'
    .split('|').map(x=>[...x.split(':'), EASY]),
  ...'기간 동안:기간|과반수 이상:과반수|사전에 미리:미리|미리 사전에:미리|매 주마다:주마다|매주마다:매주|매 월마다:달마다|매월마다:매월|매 년마다:해마다|매년마다:매년|하도록 하겠습니다:하겠습니다|되어집니다:됩니다|되어진:된|되어지는:되는|다시 재검토:재검토|서로 상의:상의|가능한 빨리:가능한 한 빨리|가능한 빠른:가능한 한 빠른'
    .split('|').map(x=>[...x.split(':'), x.startsWith('가능한')?'‘가능한 한’이 바른 말입니다.':TWICE]),
  ...'뿐만아니라:뿐만 아니라|할수 있:할 수 있|할수있:할 수 있|할수 없:할 수 없|할수없:할 수 없|될수 있:될 수 있|될수있:될 수 있|될수 없:될 수 없|볼수 있:볼 수 있|볼수있:볼 수 있|수 있으므로써:수 있으므로|해야한다:해야 한다|해야합니다:해야 합니다|하여야한다:하여야 한다|하여야합니다:하여야 합니다|바랍니다만은:바랍니다만'
    .split('|').map(x=>[...x.split(':'), SPACE]),
];
// 앞 글자까지 보아야 하는 것(다른 낱말의 한가운데이면 두는 말)
const WHOLE=new Set(['금일','금월','금년','금년도','익일','익월','익년','필히','금번','금회','별건','동년','동월','상기의','차년도','제반','득하여','상이한','용이한','남여','뱃지','싯가','까페','금새','타겟','환률','비률']);
// 다듬을 곳: {at, len, from, to(바꿀 글, null 이면 사람이 확인), why}. 겹치면 앞의 것, 더 긴 것만
function check(text){ const s=String(text||''), out=[], put=(at,from,to,why)=>{ if(from&&from!==to) out.push({at, len:from.length, from, to, why}); };
  const each=(re,fn)=>{ for(const m of s.matchAll(re)) fn(m); };
  const DATE='날짜는 ‘2026. 1. 5.’처럼 숫자 뒤에 온점을 찍고 한 칸 띄웁니다.', TIME='시각은 24시각제로 쌍점을 넣어 적습니다.';
  // 날짜 — 온점 꼴. 뒤에 (요일)이 있으면 맞는지 본다. 판 번호(1.2.3)나 IP 와 헷갈리지 않게 네 자리(또는 ’26) 해만
  each(/(?<![\d.\-/])(['’‘]?)(\d{4}|\d{2})(\s*[.\-/]\s*)(\d{1,2})(\s*[.\-/]\s*)(\d{1,2})(\.?)(?![\d\-/]|\.\d)(\s*\(([일월화수목금토])(요일)?\))?/g, m=>{
    if(m[2].length===2&&!m[1]) return; const y=m[2].length===2?2000+ +m[2]:+m[2]; if(y<1900||y>2100||m[3].trim()!==m[5].trim()) return;
    const t=real(y,+m[4],+m[6]); if(!t){ put(m.index,m[0],null,'달력에 없는 날짜입니다.'); return; }
    const day=WD[t.getDay()], wrong=m[9]&&m[9]!==day, to=`${m[2].length===2?'’'+m[2]:y}. ${+m[4]}. ${+m[6]}.`+(m[8]?`(${day})`:'');
    put(m.index,m[0],to,wrong?`그날은 ${day}요일입니다. 날짜와 요일 가운데 어느 쪽이 맞는지 확인하세요.`:DATE); });
  each(/(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일(\s*\()([일월화수목금토])(요일)?\)/g, m=>{ const t=real(+m[1],+m[2],+m[3]);
    if(!t) put(m.index,m[0],null,'달력에 없는 날짜입니다.'); else if(WD[t.getDay()]!==m[5]) put(m.index,m[0],m[0].slice(0,m[0].lastIndexOf('('))+`(${WD[t.getDay()]}${m[6]||''})`,`그날은 ${WD[t.getDay()]}요일입니다. 날짜와 요일 가운데 어느 쪽이 맞는지 확인하세요.`); });
  // 시각 — '2시간'은 시각이 아니다
  // 앞 시각에 이어진 끝 시각은 앞 시각보다 늦은 쪽으로 읽는다 (오후 2시~4시 → 16:00, 오전 10시~2시 → 14:00)
  const RANGE=/^\s*(?:부터\s*)?[~∼〜～–-]?\s*$/, after=(from,h,mi)=>{ const k=[+h,+h+12].find(x=>x<24&&x*60+ +(mi||0)>=from); return +h>23||k==null?'':clock('',k,mi); };
  const minutes=t=>+t.slice(0,2)*60+ +t.slice(3); let last=null;
  each(/(?:(오전|오후)\s*)?(?<!\d)(\d{1,2})시(?!간|[가-힣]*도|기|점|설|범|행|작|장|군)(?:\s*(\d{1,2})분|\s*(반)(?![가-힣]))?/g, m=>{ const mi=m[4]?30:m[3], gap=last&&s.slice(last.end,m.index); let to;
    if(!m[1]&&last&&gap&&RANGE.test(gap)&&+m[2]<13) to=after(last.min,m[2],mi);
    else if(!m[1]&&+m[2]<13&&!mi) return;      // '3시'만으로는 오전인지 모른다
    else if(!m[1]&&/^[1-9]$|^1[01]$/.test(m[2])){ put(m.index,m[0],null,'오전인지 오후인지 알 수 없습니다. 확인해 14:30처럼 적으세요.'); return; }
    else to=clock(m[1],m[2],mi);
    if(to){ last={min:minutes(to), end:m.index+m[0].length}; put(m.index,m[0],to,TIME); } });
  each(/(오전|오후)\s*(\d{1,2}):(\d{2})(?!\d)/g, m=>{ const to=clock(m[1],m[2],m[3]); if(!to) return; put(m.index,m[0],to,TIME);
    const at=m.index+m[0].length, e=s.slice(at).match(/^(\s*(?:부터\s*)?[~∼〜～–-]?\s*)(\d{1,2}):(\d{2})(?!\d)/);
    if(e&&e[1]&&+e[2]<13){ const end=after(minutes(to),e[2],e[3]); if(end) put(at+e[1].length,`${e[2]}:${e[3]}`,end,TIME); } });
  each(/(\d{1,2}[.:]\)?(?:\d{2})?|\d\)?|\([일월화수목금토]\))([ \t]+[~∼〜～][ \t]*|[~∼〜～][ \t]+)(?=[\d’(])/g, m=>put(m.index+m[1].length,m[2],'~','물결표는 앞말과 뒷말에 붙여 씁니다.'));
  // 금액
  each(/(?<![가-힣\d])(금)\s*(\d[\d,]*)\s*원(?!\s*[(가-힣])/g, m=>{ const v=+m[2].replace(/,/g,''); if(O&&v>0&&v<1e16) put(m.index,m[0],`금${v.toLocaleString('ko-KR')}원(금${O.hanAmount(v)}원)`,'금액은 숫자 뒤 괄호 안에 한글로도 적습니다.'); });
  each(/(?<![\d,.])(\d{4,15})(\s*원)(?![가-힣]*[본칙])/g, m=>put(m.index,m[1],(+m[1]).toLocaleString('ko-KR'),'금액은 세 자리마다 쉼표를 찍습니다.'));
  each(/(?:일금|금)\s*[\d,]+\s*원정?\s*\((?:일금|금)?\s*[영일이삼사오육칠팔구십백천만억조\s]+원?정?\)/g, m=>{ const r=O&&O.readMoney(m[0]);
    if(r&&r.pair&&!r.same) put(m.index,m[0],null,`숫자는 ${r.pair[0].v.toLocaleString('ko-KR')}원, 한글은 ${r.pair[1].v.toLocaleString('ko-KR')}원입니다. 어느 쪽이 맞는지 확인하세요.`); });
  // 부호와 붙임
  each(/^([ \t]*붙[ \t]*임)[ \t]*[:：][ \t]*(?=\S)/gm, m=>put(m.index,m[0],m[1].replace(/붙[ \t]*임/,'붙임')+'  ','‘붙임’ 뒤에는 쌍점을 찍지 않고 두 칸을 띄웁니다.'));
  each(/([가-힣)\]」])([ \t]+[:：][ \t]*|[:：](?=[^\s\/:：])|：[ \t]*)(?=\S)/g, m=>{ if(!/붙[ \t]*임$/.test(s.slice(0,m.index+1))) put(m.index+1,m[2],': ','쌍점은 앞말에 붙이고 뒤는 한 칸 띄웁니다.'); });
  each(/(?:(?<![가-힣])|(?<=\d[조항]))제\s+(\d+)\s*(조|항|호|회|차|기|장|절)(?![가-힣]{2,}\s*제)/g, m=>put(m.index,m[0],`제${m[1]}${m[2]}`,'‘제’는 뒤의 숫자에 붙여 씁니다.'));
  each(/([가-힣])(\([^()\n]{1,20}\))(은|는|을|를|과|와)(?![가-힣])/g, m=>{ const fix=josa(m[1],m[3],JOSA.has(m[3])?'각':'가'); if(fix) put(m.index,m[0],m[1]+m[2]+fix,'토씨는 괄호 앞 글자에 맞춥니다.'); });
  each(/(?<=^|[\s(])동 (?=(?:사업|규정|지침|위원회|계획|과제|기관|법률|시행령|행사|건은|건과)(?![가-힣]*동))/gm, m=>put(m.index,m[0],'이 ',EASY));
  each(/(?<=^|\s)([가-힣]{2,}) \1(?=\s|[.,)]|$)/gm, m=>{ if(!/^(?:하나|조금|매우|아주|점점|차츰|서로|누구|때로|한발|차례)$/.test(m[1])) put(m.index,m[0],m[1],'같은 말이 두 번 적혀 있습니다.'); });
  for(const [bad,good,why] of WORDS) for(let i=s.indexOf(bad); i>=0; i=s.indexOf(bad,i+bad.length)){
    if(WHOLE.has(bad)&&/[가-힣]/.test(s[i-1]||'')) continue;
    if(bad==='금년'&&s[i+2]==='도'||bad==='금일'&&s[i+2]==='봉') continue;
    let to=good, from=bad; const next=s[i+bad.length]||'';
    const fix=josa(good,next,bad); if(fix){ to+=fix; from+=next; }                // '금일은'→'오늘은', '금번을' 처럼 받침이 달라지면 토씨도 바꾼다
    put(i,from,to,why); }
  // 끝 표시 — 붙임이 있는 글인데 '끝.'이 없을 때
  if(/^[ \t]*붙임(?:[ \t]|[:：])/m.test(s)&&!/끝\s*\.?\s*$/.test(s)){ const end=s.replace(/\s+$/,''), last=end.slice(-1); if(last) out.push({at:end.length-1, len:1, from:last, to:(last==='.'?'.':last+'.')+'  끝.', why:'붙임의 마지막 글자 뒤에 두 칸 띄우고 ‘끝.’을 적습니다.', tail:true}); }
  out.sort((a,b)=>a.at-b.at||b.len-a.len); const kept=[]; let edge=0; for(const f of out) if(f.at>=edge){ kept.push(f); edge=f.at+f.len; } return kept; }
const JOSA=new Set(['은','을','과']);
const batchim=c=>{ const k=c.charCodeAt(0)-0xAC00; return k>=0&&k<11172?k%28:-1; };
function josa(word, next, was){ const b=batchim(word.slice(-1)), a=batchim(was.slice(-1)); if(a<0||b<0||!!a===!!b) return '';
  const pair={은:'는',는:'은',을:'를',를:'을',이:'가',가:'이',과:'와',와:'과'}[next]; return pair||''; }
// 고른 곳(keep: 고치지 않을 자리의 at 모음)만 빼고 고친 글
function apply(text, found, keep=new Set()){ let out='', at=0; for(const f of found){ if(f.to==null||keep.has(f.at)) continue; out+=text.slice(at,f.at)+f.to; at=f.at+f.len; } return out+text.slice(at); }

// ── 줄머리 기호 ─────────────────────────────────────────────────────────
const GANADA='가나다라마바사아자차카타파하';
const HEADS={'1.':i=>`${i+1}. `, '가.':i=>`${GANADA[i%14]}. `, '1)':i=>`${i+1}) `, '가)':i=>`${GANADA[i%14]}) `, '①':i=>i<20?`${String.fromCodePoint(0x2460+i)} `:`(${i+1}) `, '□':()=>'□ ', '○':()=>'○ ', '-':()=>'- ', '없음':()=>''};
// 줄마다 붙어 있던 기호를 떼고 고른 것을 붙인다. 빈 줄은 세지 않는다
function heads(text, kind){ let n=0; const make=HEADS[kind]; if(!make) return text;
  return String(text||'').split('\n').map(line=>{ if(!line.trim()) return line; const m=line.match(/^(\s*)(?:(?:\d{1,2}|[가나다라마바사아자차카타파하])[.)](?!\d)\s*|\((?:\d{1,2}|[가-하])\)\s*|[①-⑳㉮-㉻□■○●◎◇◆▶▷ㅇ•·∙※]\s*|[-–*]\s+)?(.*)$/u); return m[1]+make(n++)+m[2]; }).join('\n'); }

// ── 날짜·시각 표기 ──────────────────────────────────────────────────────
function dateForms(iso){ const m=String(iso||'').match(/^(\d{4})-(\d{2})-(\d{2})$/), t=m&&real(+m[1],+m[2],+m[3]); if(!t) return [];
  const y=+m[1], mo=+m[2], d=+m[3], w=WD[t.getDay()];
  return [['공문', `${y}. ${mo}. ${d}.`], ['요일까지', `${y}. ${mo}. ${d}.(${w})`], ['해 빼고', `${mo}. ${d}.(${w})`], ['기한', `${y}. ${mo}. ${d}.(${w})까지`], ['한글', `${y}년 ${mo}월 ${d}일`]]; }

// ── 항목 정리 ────────────────────────────────────────────────────────────
// 편람: 1. → 가. → 1) → 가) → (1) → (가) → ① → ㉮, 아래 항목은 두 타씩 들여 쓰고 기호 뒤는 한 타
const ORDER='가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허';
const LEVELS=[i=>`${i+1}.`, i=>`${ORDER[i%28]}.`, i=>`${i+1})`, i=>`${ORDER[i%28]})`, i=>`(${i+1})`, i=>`(${ORDER[i%28]})`, i=>i<20?String.fromCodePoint(0x2460+i):`(${i+1})`, i=>i<14?String.fromCodePoint(0x326E+i):`(${ORDER[i%28]})`];
const MARKS=[[/^\d{1,2}\.(?!\s*\d)\s*/,'1.'],[/^[가-하]\.\s*/,'가.'],[/^\d{1,2}\)\s*/,'1)'],[/^[가-하]\)\s*/,'가)'],[/^\(\d{1,2}\)\s*/,'(1)'],[/^\([가-하]\)\s*/,'(가)'],[/^[①-⑳]\s*/,'①'],[/^[㉮-㉻]\s*/,'㉮'],[/^[□■]\s*/,'□'],[/^[○●ㅇ◦]\s*/,'○'],[/^[-–]\s+/,'-'],[/^[ㆍ·∙•]\s*/,'ㆍ'],[/^[◇◆▶▷]\s*/,'◇']];
const mark=line=>{ for(const [re,kind] of MARKS){ const m=line.match(re); if(m&&(!/^[가-하]/.test(m[0])||ORDER.includes(m[0][0]))) return {kind, rest:line.slice(m[0].length)}; } return null; };
// 섞여 있거나 번호가 틀린 항목 기호를 처음 나온 차례대로 단계를 정해 다시 매긴다. 기호 없는 줄과 붙임은 그대로 둔다
function outline(text, style='official'){ let stack=[], count=[];
  return String(text||'').split('\n').map(line=>{ const t=line.trim(); if(!t) return line; if(/^붙\s*임/.test(t)){ stack=[]; count=[]; return line.trim(); }
    const m=mark(t); if(!m) return line; let at=stack.indexOf(m.kind); if(at<0){ stack.push(m.kind); at=stack.length-1; count[at]=0; } else { stack=stack.slice(0,at+1); count=count.slice(0,at+1); count[at]++; }
    if(at>=8) return line; const sign=style==='report'?['□','○','-','ㆍ'][Math.min(at,3)]:LEVELS[at](count[at]); return '  '.repeat(at)+sign+' '+m.rest; }).join('\n'); }

// ── 공문 짜기 ────────────────────────────────────────────────────────────
const KINDS=[
  {name:'협조 요청', title:'○○○○ 관련 협조 요청', text:'○○○○ 추진을 위해 다음과 같이 협조를 요청하오니, 검토 후 회신하여 주시기 바랍니다.', items:'요청 내용: ○○○○\n회신 기한: 20○○. ○. ○.(○)까지\n회신 방법: 전자문서', files:'○○○○ 서식'},
  {name:'자료 제출 요청', title:'○○○○ 자료 제출 요청', text:'○○○○ 현황을 파악하고자 하오니, 다음과 같이 자료를 제출하여 주시기 바랍니다.', items:'제출 자료: ○○○○\n제출 기한: 20○○. ○. ○.(○) 18:00까지\n제출 방법: 전자문서', files:'제출 서식'},
  {name:'회신', title:'○○○○ 관련 회신', text:'귀 기관에서 요청하신 ○○○○에 대하여 다음과 같이 회신합니다.', items:'검토 의견: ○○○○\n근거: ○○○○', files:'검토 의견서'},
  {name:'자료 제출', title:'○○○○ 자료 제출', text:'○○○○ 자료를 붙임과 같이 제출합니다.', items:'', files:'○○○○ 자료'},
  {name:'회의·행사 개최', title:'○○○○ 개최 알림', text:'○○○○을 다음과 같이 개최하오니, 관계자께서 참석하여 주시기 바랍니다.', items:'일시: 20○○. ○. ○.(○) 14:00~16:00\n장소: ○○○○ 회의실\n참석 대상: ○○○○ 담당자\n내용: ○○○○', files:'○○○○ 개최 계획'},
  {name:'알림·안내', title:'○○○○ 안내', text:'○○○○을 다음과 같이 안내하오니, 업무에 참고하시기 바랍니다.', items:'주요 내용: ○○○○\n적용 시기: 20○○. ○. ○.\n문의처: ○○과 ○○○', files:'○○○○ 안내문'},
  {name:'결과 알림', title:'○○○○ 결과 알림', text:'○○○○ 결과를 다음과 같이 알려 드립니다.', items:'대상: ○○○○\n결과: ○○○○\n앞으로의 일정: ○○○○', files:'○○○○ 결과'},
  {name:'내부결재', to:'내부결재', title:'○○○○ 추진 계획(안)', text:'○○○○을 다음과 같이 추진하고자 합니다.', items:'목적: ○○○○\n기간: 20○○. ○. ○.~20○○. ○. ○.\n소요 예산: 금○○○원\n예산 과목: ○○○○', files:'○○○○ 추진 계획(안)'},
];
const rowsOf=t=>String(t||'').split('\n').map(x=>x.trim()).filter(Boolean);
// {to, title, refs(줄마다 하나), text(문단), items(줄마다 항목), files(줄마다 붙임)} → {head, body}
function compose({to='', title='', refs='', text='', items='', files=''}={}){ const ref=rowsOf(refs), paras=rowsOf(text), list=rowsOf(items), add=rowsOf(files), out=[];
  const top=[]; if(ref.length===1) top.push([`관련: ${ref[0]}`]); else if(ref.length) top.push(['관련', ref]); paras.forEach((p,i)=>top.push([p, i===paras.length-1?list:[]])); if(!paras.length&&list.length) list.forEach(x=>top.push([x]));
  const one=top.length===1;                                   // 문단이 하나면 번호 없이 쓰고, 그 아래 항목이 1. 부터 시작한다
  top.forEach(([line, sub=[]],i)=>{ out.push(one?line:`${LEVELS[0](i)} ${line}`); const at=one?0:1; sub.forEach((x,k)=>out.push('  '.repeat(at)+(sub.length>1?LEVELS[at](k)+' ':'')+x)); });
  const file=x=>/(?:\d+|○)\s*(?:부|매|장|개|권|식|점)(?:\s*\(.*\))?\.?$/.test(x)?x.replace(/\.?$/,'.'):`${x} 1부.`;
  if(add.length===1) out.push(`붙임  ${file(add[0])}`); else add.forEach((x,i)=>out.push(`${i?'      ':'붙임  '}${i+1}. ${file(x)}`));
  if(out.length) out[out.length-1]+='  끝.';
  return {head:`수신  ${to||'○○○장관(○○○과장)'}\n(경유)\n제목  ${title}`, body:out.join('\n')}; }

// ── 표 ──────────────────────────────────────────────────────────────────
// 엑셀에서 복사한 글(탭), | 나 쉼표나 두 칸 넘는 빈칸으로 나눈 글 → 줄마다 칸 수가 같은 표
function tableOf(text){ const s=String(text||'').replace(/\r\n?/g,'\n').replace(/\n+$/,''); if(!s.trim()) return []; let rows;
  if(s.includes('\t')){ rows=[[]]; let cell='', q=false; for(let i=0;i<=s.length;i++){ const c=s[i]; if(q){ if(c===undefined){ rows.at(-1).push(cell); break; } if(c==='"'){ if(s[i+1]==='"'){ cell+='"'; i++; } else q=false; } else cell+=c; }
      else if(c==='"'&&cell==='') q=true; else if(c==='\t'||c==='\n'||c===undefined){ rows.at(-1).push(cell); cell=''; if(c==='\n') rows.push([]); } else cell+=c; } }
  else { const lines=s.split('\n').filter(x=>x.trim()), cut=lines.some(x=>x.includes('|'))?x=>x.trim().replace(/^\||\|$/g,'').split('|'):lines.some(x=>/\S {2,}\S/.test(x))?x=>x.trim().split(/ {2,}/):x=>x.split(/,(?!\d{3}(?!\d))/); rows=lines.map(cut).filter(r=>!r.every(c=>/^\s*:?-{2,}:?\s*$/.test(c))); }
  rows=rows.map(r=>r.map(c=>c.replace(/\s*\n\s*/g,' ').trim())).filter(r=>r.some(Boolean)); const n=Math.max(0,...rows.map(r=>r.length)); return rows.map(r=>[...r,...Array(n-r.length).fill('')]); }
const number=t=>{ const m=String(t).trim().match(/^([-△▲]?)\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\s*(원|천원|만원|백만원|명|건|개|회|부|대)?$/); return m&&!/^0\d/.test(m[2])?{v:(m[1]?-1:1)*Number(m[2].replace(/,/g,'')+(m[3]||'')), unit:m[4]||'', dot:(m[3]||'.').length-1}:null; };
const TOTAL=/^(?:합\s*계|총\s*계|소\s*계|계|총합계)$/, PLAIN=/번호|연번|순번|연도|년도|^연$|^년$|코드|전화|날짜|일자|비율|률$|율$|단가|^no\.?$/i;
const shown=(v,dot,unit)=>v.toLocaleString('ko-KR',{minimumFractionDigits:dot, maximumFractionDigits:dot})+unit;
// 표 정리. {head 첫 줄 제목, comma 쉼표, sum 합계 줄, across 합계 칸, order 연번 칸, flip 줄·칸 바꾸기} → {rows, right 숫자 칸, notes}
function tidy(rows, {head=true, comma=true, sum=false, across=false, order=false, flip=false}={}){ const notes=[]; if(!rows.length) return {rows:[], right:[], notes};
  let t=rows.map(r=>[...r]); if(flip) t=t[0].map((_,c)=>t.map(r=>r[c])); const names=head?t[0]:[], last=t.length>2&&t.at(-1).some((c,i)=>i<2&&TOTAL.test(c)), from=head?1:0;
  const width=t[0].length, body=()=>t.slice(from, last?-1:undefined), kind=[]; for(let c=0;c<width;c++){ const cells=body().map(r=>r[c]).filter(x=>x&&x!=='-'), nums=cells.map(number), good=cells.length>0&&nums.every(Boolean)&&new Set(nums.map(n=>n.unit)).size===1; kind[c]=good?{unit:nums[0].unit, dot:Math.max(...nums.map(n=>n.dot)), add:!PLAIN.test(names[c]||''), plain:/번호|연번|순번|연도|년도|^연$|^년$|코드|전화|^no\.?$/i.test(names[c]||'')}:null; }
  const total=(cells,k)=>{ const f=10**k.dot; return cells.reduce((a,x)=>a+Math.round((number(x)?.v||0)*f),0)/f; };
  if(last) for(let c=0;c<width;c++){ const k=kind[c], now=number(t.at(-1)[c]); if(k?.add&&now&&Math.abs(now.v-total(body().map(r=>r[c]),k))>1e-9) notes.push(`‘${names[c]||c+1+'번째 칸'}’의 합계는 ${shown(total(body().map(r=>r[c]),k),k.dot,k.unit)}인데 ${t.at(-1)[c]}(으)로 적혀 있습니다.`); }
  const adds=kind.map((k,c)=>k?.add?c:-1).filter(c=>c>=0);
  if(sum&&!last&&adds.length){ const row=Array(width).fill(''); for(const c of adds) row[c]=shown(total(body().map(r=>r[c]),kind[c]),kind[c].dot,kind[c].unit); const at=row.indexOf(''); if(at>=0) row[at]='합계'; t.push(row); } else if(sum&&!adds.length) notes.push('더할 숫자 칸이 없습니다.');
  if(comma) t=t.map((r,i)=>i<from?r:r.map((x,c)=>{ const n=kind[c]&&!kind[c].plain&&number(x); return n?(/^[△▲]/.test(x)?x[0]+shown(-n.v,n.dot,n.unit):shown(n.v,n.dot,n.unit)):x; }));
  if(across&&adds.length>1){ const units=new Set(adds.map(c=>kind[c].unit)); if(units.size>1) notes.push('단위가 다른 칸이 있어 가로 합계는 넣지 않았습니다.'); else { const k={unit:[...units][0], dot:Math.max(...adds.map(c=>kind[c].dot))}; t=t.map((r,i)=>[...r, i<from?'합계':shown(total(adds.map(c=>r[c]),k),k.dot,k.unit)]); kind.push({}); } }
  if(order){ let n=0; const end=t.length-(last||(sum&&adds.length&&!last)?1:0); t=t.map((r,i)=>[i<from?'연번':i<end?String(++n):'', ...r]); kind.unshift(null); }
  return {rows:t, right:kind.map((k,c)=>k&&!k.plain?c:-1).filter(c=>c>=0), notes}; }

// 문서 전체에서 이 자리만 가리키는 찾을 글. 같은 말이 다른 낱말 속에도 있으면 앞뒤 글자를 붙여 넓힌다. 못 가리키면 null
function pinpoint(text, f, found){ if(f.to==null) return null; const same=new Set(found.filter(g=>g.from===f.from&&g.to===f.to).map(g=>g.at));
  for(let pad=0; pad<=12; pad++) for(const [l,r] of pad?[[pad,0],[0,pad],[pad,pad]]:[[0,0]]){ const a=f.at-l, b=f.at+f.len+r; if(a<0||b>text.length) continue; const find=text.slice(a,b); if(/[\n\t^\u0000-\u001f]/.test(find)||!find.trim()) continue;
    let ok=true; for(let i=text.indexOf(find); i>=0; i=text.indexOf(find,i+1)) if(!same.has(i+l)){ ok=false; break; } if(ok) return [find, text.slice(a,f.at)+f.to+text.slice(f.at+f.len,b)]; } return null; }

// 문서 전체를 고칠 [찾을 글, 바꿀 글] 차례. 하나를 바꾼 글에서 다시 찾으므로 앞의 바꾸기가 뒤의 것을 어긋나게 하지 않는다
const fixId=f=>`${f.from}→${f.to}`;
function plan(text, wanted){ const pairs=[], missed=new Set(); let now=text; while(pairs.length<300){ const found=check(now), f=found.find(x=>x.to!=null&&!x.tail&&wanted.has(fixId(x))&&!missed.has(fixId(x))); if(!f) break;
    const pair=pinpoint(now,f,found); if(!pair){ missed.add(fixId(f)); continue; } pairs.push(pair); now=now.split(pair[0]).join(pair[1]); } return {pairs, missed:[...missed]}; }

// ── 문서 점검 ────────────────────────────────────────────────────────────
// 고칠 답이 정해지지 않아 사람이 보아야 하는 곳: 빠지거나 겹친 번호, 남은 빈칸, 거꾸로 된 기간, 닫지 않은 괄호, 없는 붙임, 되풀이한 문단
const VALUE=t=>{ const n=t.match(/\d+/); if(n) return +n[0]; const c=t.match(/[①-⑳]/); if(c) return c[0].codePointAt(0)-0x2460+1; const k=t.match(/[가-힣]/); return k?ORDER.indexOf(k[0])+1:0; };
function audit(text){ const s=String(text||''), out=[]; let at=0, stack=[], seen=[]; const put=(p,from,why)=>out.push({at:p, len:from.length, from, to:null, why}); const lines=new Map();
  for(const line of s.split('\n')){ const t=line.trim(), start=at+line.indexOf(t), m=t&&mark(t);
    if(/^붙\s*임/.test(t)){ stack=[]; seen=[]; }
    if(m){ const sign=t.slice(0,t.length-m.rest.length).trim(), v=/[□○ㆍ◇-]/.test(m.kind)?0:VALUE(sign), k=stack.indexOf(m.kind); if(k<0){ stack.push(m.kind); seen.push(v); }
      else { const was=seen[k]; stack=stack.slice(0,k+1); seen=seen.slice(0,k+1); seen[k]=v; if(v>1&&v!==was+1) put(start,t.slice(0,40),v===was?`‘${sign}’가 두 번 나옵니다.`:`앞의 번호 다음은 ${LEVELS[['1.','가.','1)','가)','(1)','(가)','①','㉮'].indexOf(m.kind)]?.(was)||'다음 번호'}인데 ${sign}(으)로 적혀 있습니다.`); } }
    const body=m?m.rest:t; for(const [a,b,name] of [['(',')','괄호'],['「','」','낫표'],['“','”','큰따옴표'],['‘','’','작은따옴표']]){ let open=-1, n=0; for(let i=0;i<body.length;i++){ if(body[i]===a){ if(!n++) open=i; } else if(body[i]===b&&n) n--; } if(n) put(start+t.length-body.length+open,body.slice(open,open+30),`${name}를 닫지 않았습니다.`); }
    if(t.length>=25){ if(lines.has(t)) put(start,t.slice(0,40),'같은 문단이 앞에도 있습니다.'); lines.set(t,1); }
    at+=line.length+1; }
  for(const m of s.matchAll(/\{\{[^{}\n]+\}\}|(?:20)?○{2,}(?:[^\s가-힣]*○+)*|(?<![A-Za-z])O{3,}(?![A-Za-z])|_{4,}/g)){ if(m[0]==='○○'&&/[가-힣]/.test(s[m.index-1]||'')) continue; put(m.index,m[0],'채우지 않은 빈칸이 남아 있습니다.'); }      // 김○○ 은 가린 이름
  for(const m of s.matchAll(/(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})\.(?:\([^)]*\))?\s*[~∼～]\s*(?:(\d{4})\.\s*)?(\d{1,2})\.\s*(\d{1,2})\./g)){ const a=real(+m[1],+m[2],+m[3]), b=real(+(m[4]||m[1]),+m[5],+m[6]); if(a&&b&&a>b) put(m.index,m[0],'끝나는 날이 시작하는 날보다 앞섭니다.'); }
  for(const m of s.matchAll(/(?<!\d)(\d{1,2}):(\d{2})\s*[~∼～]\s*(\d{1,2}):(\d{2})(?!\d)/g)) if(+m[1]*60+ +m[2]>=+m[3]*60+ +m[4]) put(m.index,m[0],'끝나는 시각이 시작하는 시각보다 늦지 않습니다. 다음 날까지면 그대로 두세요.');
  const says=s.match(/붙임(?:과 같이|을 참고|의 )/); if(says&&!/^[ \t]*붙임(?:[ \t]|[:：]|\d|\.)/m.test(s)) put(says.index,says[0],'붙임을 말하지만 ‘붙임’ 줄이 없습니다.');
  return out.sort((a,b)=>a.at-b.at); }
// 한글의 찾기에 넣을, 이 자리만 가리키는 글. 없으면 그 글 자체(여럿이면 차례로 찾아간다)
const locate=(text,f)=>(pinpoint(text,{...f,to:f.from},[{...f,to:f.from}])||[f.from.split('\n')[0].replace(/[\^\t]/g,'').slice(0,60)])[0];

// ── 여러 부 만들기 ───────────────────────────────────────────────────────
// 칸 이름 뒤에 :꼴 을 적으면 값을 그 표기로 바꾼다. {{금액:한글}} {{날짜:요일}}
const SHAPES={'쉼표':v=>{ const r=O.readMoney(v); return r?r.v.toLocaleString('ko-KR'):null; }, '한글':v=>{ const r=O.readMoney(v); return r?`금${O.hanAmount(r.v)}원`:null; }, '공문':v=>{ const r=O.readMoney(v); return r?`금${r.v.toLocaleString('ko-KR')}원(금${O.hanAmount(r.v)}원)`:null; },
  '날짜':v=>dateForms(isoOf(v))[0]?.[1]??null, '요일':v=>dateForms(isoOf(v))[1]?.[1]??null, '한글날짜':v=>dateForms(isoOf(v))[4]?.[1]??null};
const isoOf=v=>{ const m=String(v).match(/(\d{4})\D{1,3}(\d{1,2})\D{1,3}(\d{1,2})/); return m?`${m[1]}-${two(m[2])}-${two(m[3])}`:''; };
// 표(첫 줄이 칸 이름)와 양식의 칸 → {copies, missing 명단에 없는 칸, blanks 빈 값의 수, wrong 바꾸지 못한 값}
function mergeRows(fields, table, {file='', today=''}={}){ const head=(table[0]||[]).map(x=>x.replace(/^\{\{|\}\}$/g,'').trim()), rows=table.slice(1), missing=[], wrong=[]; let blanks=0;
  const parts=fields.map(f=>{ const i=f.search(/[:：]/), whole=head.indexOf(f); if(whole>=0||i<0) return {f, name:f, at:whole, shape:null}; const shape=f.slice(i+1).trim(); return {f, name:f.slice(0,i).trim(), at:head.indexOf(f.slice(0,i).trim()), shape:SHAPES[shape]?shape:null}; });
  const auto=(name,i)=>name==='연번'?String(i+1):name==='오늘'?today:null;
  for(const p of parts) if(p.at<0&&auto(p.name,0)==null&&!missing.includes(p.f)) missing.push(p.f);
  const copies=rows.map((r,i)=>{ const values={}; for(const p of parts){ let v=p.at>=0?r[p.at]:auto(p.name,i); if(v==null) continue; if(!v) blanks++; else if(p.shape){ const to=SHAPES[p.shape](v); if(to==null) wrong.push(`${i+1}번째 줄의 ‘${p.name}’: ${v}`); else v=to; } values[p.f]=v; }
    const name=(file||`{{연번}} {{${head[0]||''}}}`).replace(/\{\{\s*([^{}]+?)\s*\}\}/g,(_,k)=>k==='연번'&&!head.includes(k)?String(i+1).padStart(String(rows.length).length,'0'):head.includes(k)?r[head.indexOf(k)]:values[k]??''); return {name:name.trim(), values}; });
  return {copies, missing, blanks, wrong}; }

const api={audit, locate, mergeRows, outline, fixId, plan, KINDS, compose, tableOf, tidy, pinpoint, PHRASES, findPhrases, check, apply, heads, HEADS:Object.keys(HEADS), dateForms};
if(typeof window!=='undefined') window.Writing=api;
if(typeof module!=='undefined') module.exports=api;
})();
