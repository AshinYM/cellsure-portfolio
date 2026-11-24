'use strict';
const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const specs = [
 ['ui-01','로그인','MVP-1','공통','서비스 첫 진입 · 메일 링크','ui-05','Google 로그인 뒤 MVP-1은 원장·계보, MVP-2는 제출 현황으로 이동합니다.','인증 중·실패·지정 대기를 구분합니다. 초기 경영기획은 운영 설정에 연결합니다(CELL-133).','Vena · 역할별 업무 진입'],
 ['ui-02','사용자 역할·조직 지정','MVP-1','경영기획','사용자 관리','ui-09','사용자 목록과 역할·조직·책임 정·부 편집 영역을 나란히 둡니다.','조직 단위 C-08, 실명·이메일 표시 Q-I3 미결. 충돌·권한 없음 상태를 표시합니다.','공통 · 목록과 상세 패널'],
 ['ui-03','파일 업로드','MVP-1','조직 담당자 · 경영기획','원장·계보 · 제출 현황 · 재제출','ui-04','조직·양식·연도로 원장을 고르고 파일·경계 월·코멘트를 확인합니다.','검토 대기본 대체를 안내합니다. 월별 제출 대상 연결은 D-14, 첨부2·3 권한은 C-06, 파일은 20MB 이하로 선택합니다. 운영 업로드 한도와 중복은 D-24 미결입니다.','Datarails · 원본 파일 중심'],
 ['ui-04','인식 결과','MVP-1','자기 조직 · 경영기획 전체','파일 처리 완료 · 버전 열기','ui-10','읽기 전용 격자 68%, 셀 해석·확인 필요 목록 32%. 위치를 누르면 해당 셀을 강조합니다.','첨부1의 다음 단계는 MVP-2에서 소명, MVP-1에서 계보입니다. 첨부2·3은 인식 확인에서 종료합니다.','Datarails · 격자와 원천 추적'],
 ['ui-05','원장·버전 계보','MVP-1','자기 조직 · 경영기획 전체','로그인 뒤 첫 화면 · 원장 메뉴','ui-06','버전 노드는 업로드 시간순으로 연결합니다. 현재 반영본과 업로드 당시 비교 기준을 구분합니다.','MVP-1 기준 버전 지정은 경영기획이 수행합니다. MVP-2 승인 진입점 중복은 확인 필요 4번입니다.','Datarails · 버전과 원본 이력'],
 ['ui-06','기준 버전 조회','MVP-1','자기 조직 · 경영기획 전체','승인 버전 · 기준 버전 메뉴','ui-05','최신 승인본·승인 버전·시점 조건을 위에 두고 원본 격자를 조회합니다.','승인본이 없으면 빈 상태를 보입니다. 과거 시점 D-14, 최신의 정의 D-12 미결입니다.','Datarails · 승인 수치와 출처'],
 ['ui-07','두 버전 비교','MVP-1','자기 조직 · 경영기획 전체','계보에서 두 버전 선택','ui-05','조직·계정·기간별 A값·B값·차이와 양쪽 출처를 일반 표로 보여줍니다.','비교는 갭 계산 기준을 바꾸지 않습니다. 첨부1 신규·삭제는 확정 줄 키로 구분합니다. 다른 원장 대응과 모호한 중복 저장은 D-02, 단위는 D-05 미결입니다.','Numeric · 비교 기준과 차이 표'],
 ['ui-08','검증 결과','MVP-1','경영기획','검증 결과 메뉴','ui-09','측정 회차별 분자·분모·비율·대상 버전·시각을 결과 파일 기준으로 표시합니다. MLflow 기록은 MVP 통합 이후이며 그전에는 미기록으로 표시합니다.','인식률 분모는 D-08을 따릅니다. 경영기획이 결과 파일의 최신 실측을 조회합니다. 목표·통과 기준은 D-22에서 정합니다.','Tremor · 지표와 테이블'],
 ['ui-09','제출 현황','MVP-2','자기 조직 · 경영기획 전체','업무 홈 · 검토 요청 뒤','ui-11','회차·상태·조직 필터 아래 제출 목록을 둡니다. 최신 제출본과 현재 반영본을 별도 열에 표시하고 제출 상태로 조직 또는 경영기획 차례를 안내합니다. 경영기획의 "내 차례" 강조는 검토 큐 행에만 적용합니다.','회차 없음과 해당 회차에 제출 대상 없음은 별도 상태입니다. 수동 Ping은 경영기획 전용입니다. 상태 확장 Q-T5·D-04는 미결입니다.','Vena Tasks · 필터와 업무 목록'],
 ['ui-10','갭 확인·소명 작성','MVP-2','조직 담당자','첨부1 인식 결과 · 제출 현황 · Ping','ui-09','고정 비교 기준 아래 격자 68%, 셀 연결 소명 작성·목록 32%. 계·추·소·!와 무늬를 병행합니다.','! 확인 필요 칸은 소명 대상에서 제외합니다. 전체 선택 범위 D-17, 요약 금액 D-06 미결입니다.','Numeric · 갭 표와 소명 인스펙터'],
 ['ui-11','검토·승인','MVP-2','경영기획','검토 큐 · 원장·계보','ui-13','격자 68%, 검토 패널 32%. 조직 원문 위·경영기획 정리본 아래로 구성합니다. 소명을 누르면 제출 상태와 무관하게 연결 셀이 강조됩니다. 정리본 작성·승인·반려는 검토 큐에서 진행하며 판단은 파일 전체 단위입니다.','업로더 본인의 승인·반려를 제한합니다. 반려 사유 필수. 승인 철회와 후속 버전 D-03은 미결입니다.','Numeric · 표와 근거를 함께 검토'],
 ['ui-12','갭 분석','MVP-2','경영기획','갭 분석 메뉴','ui-11','비교 기준 5종을 상단에 두고 갭 셀 수·요약→세부·소명 모아 보기를 연결합니다.','계획비·전월·전분기·전년 동월·전년 동분기는 조회 기준입니다. 탐지·Ping은 계·추 두 갭을 사용합니다.','Numeric · 변동 분석과 세부 탐색'],
 ['ui-13','전사 집계·Contingency','MVP-2','경영기획','승인 후 · 전사 집계 메뉴','ui-14','승인분 합계·Contingency·조정 후 추정의 3줄을 표 하단에 고정합니다. 연결 합산은 별도 영역입니다.','조정분은 월별 전사 총액이고 별도 승인 없이 반영됩니다. 내보내기에서 제외. 연결 합산은 내부거래 소거 전입니다.','Pigment · 승인분과 조정분 분리'],
 ['ui-14','시나리오 저장·비교','MVP-2','경영기획','전사 집계 · 시나리오 메뉴','ui-13','현재 상태를 이름과 함께 저장하고, 두 시점의 조직 승인분·조정분·합계 차이를 비교합니다.','저장 시 반영 버전은 자동 기록됩니다. 이후 승인·철회로 저장 시점 숫자가 바뀌지 않습니다.','Pigment · 저장 시점 비교'],
 ['ui-15','설정 · 갭 기준·Ping','MVP-2','경영기획','설정 메뉴','ui-09','현재 회차 기준은 조회, 다음 회차 기준·수신자·리마인드는 편집 영역으로 구분합니다.','기준값 Q-C7, 결합·음수·분모 D-05, 마감일·영업일 Q-C2 미결. 예시 기준을 기본값으로 넣지 않습니다.','공통 · 설정과 적용 시점'],
 ['ui-16','Agent 대화','고도화','경영기획 · 조직 담당자 미결','고도화 Agent 메뉴','ui-06','대화 목록·질문·답변·출처 각주로 구성합니다. 숫자 각주는 승인본 셀로, 글 각주는 원문으로 연결합니다.','고도화 화면 자리입니다. 조회 권한 D-20, 미승인 자료 Q-T3, 답변 기준 D-22는 미결입니다.','Pigment · 질의와 출처 연결'],
 ['cp-01','엑셀형 격자','공용','UI-04·06·10·11·12','각 화면에 포함','ui-10','A·B·C 열, 1·2·3 행, 원본 시트 순서, 고정 헤더와 시트 탭을 공용 구성으로 둡니다.','GR-1 읽기 전용. 다중 선택은 UI-10 전용. 라이브러리·대용량 가상 스크롤 성능은 검증 대상입니다.','Univer · 시트 구조와 읽기 전용']
];
const stageKeys = ['MVP-1','MVP-2','고도화','공용'];
const patternHTML = '<div class="pattern-key"><span><i class="sample-cell gplan">계</i> 계획 대비 갭</span><span><i class="sample-cell gest">추</i> 추정 변경 갭</span><span><i class="sample-cell gplan gest">계·추</i> 두 갭 중첩</span><span><i class="sample-cell chk">!</i> 확인 필요</span><span><i class="sample-cell memo">소</i> 셀 메모</span></div>';
$('#pattern-key').innerHTML = patternHTML;
function routeLink(id, text) {
 const link = document.createElement('a');
 link.href = '#' + id;
 link.textContent = text;
 return link;
}
for (const stage of stageKeys) {
 const list = document.createElement('div');
 list.className = 'index-group';
 const heading = document.createElement('h2');
 heading.textContent = stage;
 list.append(heading);
 const group = document.createElement('div');
 group.className = 'atlas-group';
 const title = document.createElement('h2');
 title.textContent = stage;
 const cards = document.createElement('div');
 cards.className = 'atlas-grid';
 group.append(title, cards);
 for (const spec of specs.filter(item => item[2] === stage)) {
  const [id, name] = spec;
  list.append(routeLink(id, id.toUpperCase() + '  ' + name));
  const card = routeLink(id, '');
  card.className = 'screen-card';
  const frame = document.createElement('div');
  frame.className = 'screen-miniature';
  frame.dataset.layout = ['ui-04','ui-10','ui-11','cp-01'].includes(id) ? 'split' : id === 'ui-01' ? 'login' : id === 'ui-16' ? 'chat' : id === 'ui-05' ? 'lineage' : 'table';
  frame.innerHTML = '<div class="mini-top"></div><div class="mini-body"><div class="mini-nav"></div><div class="mini-content"><div class="mini-filter"></div><div class="mini-lines"></div></div><div class="mini-inspector"></div></div>';
  const label = document.createElement('div');
  label.className = 'card-label';
  const code = document.createElement('span');
  code.textContent = id.toUpperCase();
  const text = document.createElement('b');
  text.textContent = name;
  label.append(code, text);
  card.append(frame,label);
  cards.append(card);
 }
 $('#screen-links').append(list);
 $('#screen-atlas').append(group);
}
function flowNode(id, label) {
 const node = routeLink(id, '');
 const code = document.createElement('span');
 code.textContent = id.toUpperCase();
 const text = document.createElement('b');
 text.textContent = label;
 node.append(code,text);
 return node;
}
const flows = [
 ['조직 담당자 · 제출과 소명', [['ui-01','로그인'],['ui-09','자기 조직 현황'],['ui-03','파일 업로드'],['ui-04','인식 결과'],['ui-10','갭 확인·소명'],['ui-09','검토 요청 후 현황']], '첨부2·3은 UI-04에서 인식 결과 확인 후 UI-05로 돌아갑니다. 반려 사유는 UI-09에서 확인합니다. 최신 반려본은 UI-10에서 소명을 수정해 검토를 재요청하고, 엑셀 수정본은 UI-03에서 새 버전으로 제출합니다.'],
 ['경영기획 · 검토와 집계', [['ui-01','로그인'],['ui-09','전체 제출 현황'],['ui-11','검토·승인'],['ui-13','전사 집계'],['ui-14','시점 저장·비교'],['ui-13','승인 숫자 내보내기']], 'UI-11 승인 → 현재 반영본 갱신. 반려 → 사유 필수·조직 차례. 최신 반려본이 재요청하면 검토 큐로 돌아옵니다. 철회 → 판단 이력 보존·후속 정책 D-03 확인.'],
 ['MVP-1 · 기준 버전과 차이 조회', [['ui-01','로그인'],['ui-05','원장·계보'],['ui-05','승인·기준 지정'],['ui-06','기준 버전 조회'],['ui-05','두 버전 선택'],['ui-07','두 버전 비교']], 'MVP-1 로그인 후 첫 화면은 UI-05입니다. 승인 버튼은 경영기획 전용이며, 자기가 올린 파일 판단 제한을 함께 적용합니다.'],
 ['분석 · 원천 근거 확인', [['ui-12','갭 요약'],['ui-12','기여 세부 행'],['ui-11','제출본·소명 검토']], '조회 기준 5종과 자동 탐지 두 갭을 구분합니다. 첨부2 자회사 값은 UI-13 연결 합산에 별도 사용합니다.']
];
for (const [name, nodes, note] of flows) {
 const article = document.createElement('article');
 article.className = 'flow-lane';
 const heading = document.createElement('h2');
 heading.textContent = name;
 const chain = document.createElement('div');
 chain.className = 'flow-chain';
 nodes.forEach(([id,label], index) => {
  if(index) { const arrow=document.createElement('span'); arrow.className='wire-arrow'; arrow.textContent='→'; chain.append(arrow); }
  chain.append(flowNode(id,label));
 });
 const paragraph = document.createElement('p');
 paragraph.className = 'flow-condition';
 paragraph.textContent = note;
 article.append(heading,chain,paragraph);
 $('#flow-diagrams').append(article);
}
const menu = [['ui-09','제출 현황'],['ui-03','파일 업로드'],['ui-05','원장·계보'],['ui-06','기준 버전'],['ui-12','갭 분석'],['ui-13','전사 집계'],['ui-14','시나리오'],['ui-02','사용자 관리'],['ui-15','설정']];
for (const spec of specs) {
 const [id,name,stage,role,entry,next,layout,policy,reference] = spec;
 const section = document.getElementById(id);
 section.classList.add('document-page','screen-document');
 const originalMeta = $('.meta', section);
 const originalHeading = $('.screen-head', section);
 const frame = $('.frame',section);
 const content = $('.body:not(.states)',frame);
 const stateViews = $('.states',frame);
 const sourceNotes = document.createElement('details');
 sourceNotes.className = 'source-notes';
 sourceNotes.innerHTML = '<summary>PM 명세 · FN·FR·상태별 세부 주석</summary>';
 if(originalMeta) sourceNotes.append(originalMeta);
 for (const note of $$('.note,.vs', content)) sourceNotes.append(note);
 for (const note of $$(':scope > .note',section)) sourceNotes.append(note);
 if(stateViews) sourceNotes.append(stateViews);
 const dialogs = $$('.dialog', content);
 for (const dialog of dialogs) { dialog.classList.add('dialog-variant'); sourceNotes.append(dialog); }
 $('.chrome',frame)?.remove();
 originalHeading?.remove();
 const title = document.createElement('div');
 title.className = 'document-heading screen-title';
 title.innerHTML = '<div class="doc-eyebrow">' + id.toUpperCase() + ' · ' + stage + ' · ' + role + '</div><h1 tabindex="-1">' + name + '</h1><p>진입 ' + entry + '</p>';
 $('h1', title).id = id + '-title';
 section.setAttribute('aria-labelledby', id + '-title');
 const strip = document.createElement('div');
 strip.className = 'artboard-caption';
 strip.innerHTML = '<span>PC 화면 배치 · 회색 영역은 정보 묶음</span><span>영역 A–I는 아래 주석과 연결 · 합성 데이터</span>';
 const scroll = document.createElement('div');
 scroll.className = 'artboard-scroll';
 const board = document.createElement('div');
 board.className = 'artboard';
 const bar = document.createElement('div');
 bar.className = 'product-bar';
 bar.innerHTML = '<b>CellSure</b><span>2026 경영계획 / 11월 회차</span><span>' + role + '</span>';
 const sidebar = document.createElement('nav');
 sidebar.className = 'product-nav';
 sidebar.setAttribute('aria-label',name+' 화면의 서비스 메뉴');
 const ownScope = id === 'ui-10';
 for(const [target,label] of menu) {
  if(ownScope && ['ui-12','ui-13','ui-14','ui-02','ui-15'].includes(target)) continue;
  const link=routeLink(target,label);
  if(target===id || (id==='ui-04'||id==='ui-10')&&target==='ui-03' || id==='ui-11'&&target==='ui-09' || id==='ui-07'&&target==='ui-05') link.className='selected';
  sidebar.append(link);
 }
 const productContent = document.createElement('div');
 productContent.className='product-content';
 productContent.innerHTML='<div class="product-title"><b>'+name+'</b><span>'+id.toUpperCase()+'</span></div>';
 productContent.append(frame);
 board.append(bar,sidebar,productContent);
 if(id==='ui-01') board.classList.add('login-board');
 if(id==='ui-16') board.classList.add('future-board');
 scroll.append(board);
 const annotations=document.createElement('div');
 annotations.className='design-annotations';
 annotations.innerHTML='<article><h2>배치·동작</h2><p>'+layout+'</p></article><article><h2>권한·조건·미결</h2><p>'+policy+'</p></article><article><h2>다음 화면·참고 패턴</h2><p>'+reference+'</p></article>';
 annotations.lastElementChild.append(routeLink(next,'연결 화면 '+next.toUpperCase()+' →'));
 const navigation=document.createElement('div');
 navigation.className='screen-footer';
 navigation.append(routeLink('screens','← 전체 화면 목록'));
 navigation.append(routeLink('flows','사용자 흐름 보기'));
 section.replaceChildren(title,strip,scroll,annotations,sourceNotes,navigation);
}
// Mark the fixed split and expose every original area label as a wireframe callout.
for(const id of ['ui-04','ui-10','ui-11']) {
 const section=document.getElementById(id);
 const grid=$('.gridwrap',section);
 const split=grid.parentElement.parentElement;
 split.classList.add('wire-split');
 grid.parentElement.classList.add('wire-sheet');
 $('.col.narrow',split).classList.add('wire-inspector');
 const label=document.createElement('div');
 label.className='split-ratio';
 label.innerHTML='<span>CP-01 · 읽기 전용 격자 68%</span><span>상세·소명 패널 32%</span>';
 split.before(label);
}
$$('table.t').forEach(table=>{
 const wrap=document.createElement('div');wrap.className='table-scroll';table.before(wrap);wrap.append(table);
});
const aggregate=$('#ui-13 table.t');
aggregate.classList.add('aggregate-table');
aggregate.closest('.table-scroll').classList.add('aggregate-scroll');
for(const [index,name] of [[3,'approved-total'],[4,'adjustment-total'],[5,'company-total']]) aggregate.tBodies[0].rows[index].classList.add(name);
// The doc keeps unconfirmed defaults blank and exposes decisions in its annotations.
$$('#ui-15 input[type=number]').forEach(input=>{input.removeAttribute('value');input.placeholder='미결';input.value='';});
$$('.artboard input,.artboard select,.artboard textarea').forEach(control=>{
 if(control.matches('textarea,input[type=text],input[type=number]')) control.readOnly=true;
 else control.disabled=true;
});
$$('table.grid').forEach(table=>{
 table.setAttribute('aria-readonly','true');
 $$('tbody td',table).forEach((cell,index)=>{cell.tabIndex=0;cell.dataset.cellIndex=index;});
});
$$('.num').forEach(cell=>{
 const text=cell.firstChild;
 if(text?.nodeType!==Node.TEXT_NODE) return;
 const value=text.textContent.trim();
 if(/^-\d+(?:\.\d+)?$/.test(value)) text.textContent='('+value.slice(1)+')';
});
const agentAnswer = $('#ui-16 .chat:not(.q)');
agentAnswer.replaceChildren(document.createTextNode('답변 영역 · 승인본의 조회 수치와 근거 문장을 표시합니다. '));
const citation = routeLink('ui-06', '[1] ORG-A · 승인 v1 · OpEx 세부 E1');
agentAnswer.append(citation);
const pages=$$('#document-main > section');
function showPage(){
 const id=location.hash.slice(1)||'screens';
 const page=pages.find(element=>element.id===id)||$('#screens');
 for(const element of pages) element.hidden=element!==page;
 for(const link of $$('.screen-index a,.review-header nav a')) {
  if(link.hash==='#'+page.id) link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');
 }
 $('h1',page)?.focus({preventScroll:true});
 window.scrollTo(0,0);
 document.title=(specs.find(item=>item[0]===page.id)?.[1]||$('h1',page).textContent)+' · CellSure 와이어프레임';
}
window.addEventListener('hashchange',showPage);
$('#annotations').addEventListener('change',event=>document.body.classList.toggle('hide-annotations',!event.target.checked));
let feedbackTimer;
function feedback(text){
 const box=$('#review-feedback');box.textContent=text;box.hidden=false;
 clearTimeout(feedbackTimer);feedbackTimer=setTimeout(()=>box.hidden=true,3000);
}
document.addEventListener('click',event=>{
 const reason=event.target.closest('[data-reason]');
 if(reason){
  const section=reason.closest('section');
  $$('[data-reason]',section).forEach(button=>button.setAttribute('aria-pressed',String(button===reason)));
  $$('[data-reasons]',section).forEach(cell=>cell.classList.toggle('hl',cell.dataset.reasons.split(' ').includes(reason.dataset.reason)));
  return;
 }
 const button=event.target.closest('.artboard button');
 if(button) feedback('배치 검토용 조작부 · '+button.textContent.trim());
 const cell=event.target.closest('table.grid td');
 if(cell && cell.closest('section').id!=='ui-10'){
  $$('.sel',cell.closest('table')).forEach(item=>item.classList.remove('sel'));cell.classList.add('sel');
 }
});
let drag=null;
const gapTable=$('#ui-10 table.grid');
function paintSelection(keys){$$('td',gapTable).forEach(cell=>cell.classList.toggle('sel',keys.has(cell.dataset.cellIndex)));}
gapTable.addEventListener('pointerdown',event=>{
 const cell=event.target.closest('td.gplan,td.gest');if(!cell)return;
 const add=event.ctrlKey||event.metaKey;
 const keys=new Set(add?$$('td.sel',gapTable).map(item=>item.dataset.cellIndex):[]);
 if(add&&keys.has(cell.dataset.cellIndex))keys.delete(cell.dataset.cellIndex);else keys.add(cell.dataset.cellIndex);
 drag={cell,keys};paintSelection(keys);event.preventDefault();
});
document.addEventListener('pointermove',event=>{
 if(!drag)return;
 const cell=document.elementFromPoint(event.clientX,event.clientY)?.closest('#ui-10 td.gplan,#ui-10 td.gest');
 if(!cell)return;drag.keys.add(cell.dataset.cellIndex);paintSelection(drag.keys);
});
document.addEventListener('pointerup',()=>drag=null);
document.addEventListener('pointercancel',()=>drag=null);
document.addEventListener('keydown',event=>{
 const cell=event.target.closest('table.grid td');
 if(cell&&(event.key==='Enter'||event.key===' ')) {
  event.preventDefault();
  if(cell.closest('table')===gapTable&&cell.matches('.gplan,.gest')){
   const keys=new Set(event.ctrlKey||event.metaKey?$$('td.sel',gapTable).map(item=>item.dataset.cellIndex):[]);
   if(keys.has(cell.dataset.cellIndex))keys.delete(cell.dataset.cellIndex);else keys.add(cell.dataset.cellIndex);
   paintSelection(keys);
  }else cell.click();
 }
});
showPage();
