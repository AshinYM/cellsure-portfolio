'use strict';
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>[...r.querySelectorAll(s)];
const fresh=()=>({role:'mp',version:3,status:'검토 대기',approved:1,template:1,file:'ORG_A_회신_합성.xlsx',comment:'반려 사유 반영',reasons:[],planning:{},events:[],adjustments:[],scenarios:[],assignment:null});
let state;try{state=JSON.parse(sessionStorage.getItem('cellsure-mock-v1'))||fresh()}catch{state=fresh()}
const SELF_MSG='올린 사람은 승인·반려할 수 없습니다. 다른 경영기획 담당자가 처리합니다.';
const selfUploaded=()=>state.role==='mp'&&state.uploadedByRole==='mp';
let selected=new Set(), activeReason='r1', returnHash=null, drag=false;
const save=()=>{sessionStorage.setItem('cellsure-mock-v1',JSON.stringify(state));update()};
const escapeHtml=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(msg){$('#toast').textContent=msg;$('#toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('#toast').hidden=true,4500)}
const controls=document.createElement('div');controls.className='mock-controls';controls.innerHTML='<span class="mock-pill">LOCAL DEMO · 합성 데이터</span><select id="role" aria-label="목업 역할"><option value="mp">경영기획 · 전체</option><option value="org">조직 담당자 · ORG-A</option></select><button class="btn" id="spec">명세 표시</button><button class="btn" id="reset">초기화</button>';
$('.topbar').append(controls);$('#role').value=state.role;
$('.topbar .warn').textContent='와이어프레임 v0.1 기반 · 외부 공유 금지 · 실제 인증/파싱/메일/S3 연동 없음';
document.body.insertAdjacentHTML('beforeend','<div id="toast" role="status" hidden></div><div id="modal" hidden><div class="dialog modal-dialog" role="dialog" aria-modal="true" aria-labelledby="modal-title"><h3 id="modal-title"></h3><div id="modal-body"></div><p id="modal-error" style="color:#aa493b"></p><button class="btn primary" id="modal-ok">확인</button><button class="btn" id="modal-cancel">취소</button></div></div>');
let modalAction, previousFocus;
function modal(title,body,action){previousFocus=document.activeElement;$('#modal-title').textContent=title;$('#modal-body').innerHTML=body;$('#modal-error').textContent='';modalAction=action;$('#modal').hidden=false;($('#modal textarea')||$('#modal-ok')).focus()}
function closeModal(){$('#modal').hidden=true;previousFocus?.focus()}
$('#modal-cancel').onclick=closeModal;$('#modal-ok').onclick=()=>{if(modalAction()!==false)closeModal()};
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal();if(e.key==='Tab'&&!$('#modal').hidden){const f=$$('button,textarea,input', $('#modal')).filter(x=>!x.disabled);if(e.shiftKey&&document.activeElement===f[0]){e.preventDefault();f.at(-1).focus()}else if(!e.shiftKey&&document.activeElement===f.at(-1)){e.preventDefault();f[0].focus()}}});
$('#spec').onclick=()=>document.body.classList.toggle('show-spec');$('#reset').onclick=()=>modal('목업 초기화','<p>이 탭의 합성 작업 기록을 초기화합니다.</p>',()=>{state=fresh();save();location.reload()});
$('#role').onchange=e=>{state.role=e.target.value;save();guard()};
$$('table.t').forEach(t=>{const w=document.createElement('div');w.className='scroll-table';t.before(w);w.append(t)});
$$('section .frame').forEach(f=>{const strip=document.createElement('div');strip.className='live-strip';strip.innerHTML='<span>합성 시연 · 브라우저 탭 안에만 저장</span><span>실제 파일을 선택하지 마세요</span>';f.before(strip)});
const deny=document.createElement('div');deny.className='denied';deny.hidden=true;deny.innerHTML='<h3>접근 권한이 없습니다</h3><p>조직 담당자는 자기 조직 데이터만 확인할 수 있습니다.</p><a class="btn primary" href="#ui-09">제출 현황으로</a>';$('#main').append(deny);
function guard(){const id=location.hash.slice(1),section=document.getElementById(id);const allowed=state.role==='mp'||!['ui-02','ui-08','ui-11','ui-12','ui-13','ui-14','ui-15','ui-16'].includes(id);deny.hidden=allowed;if(section)section.hidden=!allowed;$$('#nav a').forEach(a=>{const forbidden=state.role==='org'&&['#ui-02','#ui-08','#ui-11','#ui-12','#ui-13','#ui-14','#ui-15','#ui-16'].includes(a.hash);a.hidden=forbidden});if(section?.dataset.roles==='tbd'){toast('평가 결과 열람자는 미결입니다. 이 화면은 개발 검수용 예시입니다.')}update()}
window.addEventListener('hashchange',guard);
function event(action){state.events.push({action,time:new Date().toLocaleTimeString('ko-KR'),version:state.version});save()}
const values={r1:'외주 일정 앞당김',r2:'수수료율 변경',r3:'5월 캠페인을 4월로 앞당김'};
const upload=$('#ui-03');const fileButton=$$('button',upload).find(x=>x.textContent.includes('파일 고르기'));
fileButton.onclick=()=>modal('합성 파일 선택','<p>원본 파일을 읽지 않는 시연입니다. 선택한 합성 시나리오로 인식 화면을 구성합니다.</p><select id="fixture"><option value="normal">정상 합성 파일</option><option value="warning">확인 필요 칸이 있는 합성 파일</option><option value="broken">손상 파일 오류 시연</option></select>',()=>{state.fixture=$('#fixture').value;state.file=state.fixture==='broken'?'손상_합성.xlsx':'ORG_A_회신_합성.xlsx';$$('.box',upload).at(-1).textContent=state.file;save()});
function uploadFile(){const tpl=$$('input[name=tpl3]',upload).findIndex(x=>x.checked)+1;if(tpl!==1){modal('첨부2·3 개발용 미리보기','<p>업로드 권한이 미결(D-20)입니다. 서비스 업로드를 실행하지 않고, 인식 결과 화면만 미리 봅니다.</p>',()=>{state.template=tpl;save();location.hash='ui-04'});return}if(state.fixture==='broken'){toast('UNREADABLE_FILE · 손상 파일은 수락되지 않았습니다.');return}modal('합성 파일 업로드',`<p>새 버전 v${state.version+1}을 만듭니다. 기존 검토 대기본은 대체됨으로 보존됩니다. 파싱은 고정 합성 결과로 시연합니다.</p>`,()=>{const old=state.version;state.version++;state.previous=old;state.comparison=state.approved;state.status='검토 대기';state.template=1;state.uploadedByRole=state.role;state.comment=$('textarea',upload).value;selected.clear();state.reasons=[];event('업로드 · 이전 v'+old+' 보존');location.hash='ui-04';toast('합성 파싱 완료 · 실제 파일을 처리하지 않았습니다.')})}
const upLink=$$('a',upload).find(a=>a.textContent.trim()==='업로드');upLink.onclick=e=>{e.preventDefault();uploadFile()};
function chooseCell(cell,add){if(!add)selected.clear();if(selected.has(cell.dataset.key))selected.delete(cell.dataset.key);else selected.add(cell.dataset.key);$$('#ui-10 .grid td').forEach(c=>c.classList.toggle('sel',selected.has(c.dataset.key)));renderSelection()}
$$('table.grid').forEach((table,ti)=>{$$('tbody tr',table).forEach((row,ri)=>$$('td',row).forEach((cell,ci)=>{cell.dataset.key=ri+':'+ci;cell.tabIndex=0;cell.setAttribute('aria-label',`${ri+1}행 ${ci+1}열 ${cell.textContent}`);cell.addEventListener('click',e=>{const section=cell.closest('section');if(section.id==='ui-10'){if(!cell.matches('.gplan,.gest'))return toast('소명은 갭 표시가 있는 셀에서 선택합니다.');chooseCell(cell,e.ctrlKey||e.metaKey||e.shiftKey)}else{$$('.sel',table).forEach(c=>c.classList.remove('sel'));cell.classList.add('sel');toast(`합성 셀 ${String.fromCharCode(65+ci)}${ri+1} · ${cell.textContent.trim()} · 읽기 전용`)}});cell.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();cell.click()}});cell.addEventListener('pointerdown',e=>{if(cell.closest('section').id==='ui-10'&&cell.matches('.gplan,.gest')){drag=true;if(!e.ctrlKey&&!e.metaKey)selected.clear()}});cell.addEventListener('pointerenter',()=>{if(drag&&cell.closest('section').id==='ui-10'&&cell.matches('.gplan,.gest')){selected.add(cell.dataset.key);cell.classList.add('sel');renderSelection()}})}))});
document.addEventListener('pointerup',()=>drag=false);
const selection=document.createElement('div');selection.className='selected-info';$('textarea[aria-label="소명"]').before(selection);
function renderSelection(){const label=$$('#ui-10 .area>.lbl').find(l=>l.textContent.includes('(F)'));if(label)label.textContent='(F) 소명 작성 — 선택 '+selected.size+'칸';selection.textContent=`선택한 갭 셀 ${selected.size}개 · 금액 요약은 D-06 미결로 계산하지 않습니다.`}
renderSelection();
$$('.sheets').forEach(tabs=>$$('span',tabs).forEach(tab=>{tab.tabIndex=0;tab.onclick=()=>{$$('span',tabs).forEach(x=>x.classList.toggle('on',x===tab));toast(tab.textContent+' · 합성 배치 예시입니다.')}}));
function requestReview(){if(state.template!==1)return toast('첨부2·3은 인식 결과까지만 제공합니다.');modal('검토 요청','<p>선택한 소명 개정을 제출한 시연 기록을 남깁니다. 전체 갭 소명 의무를 적용하지 않습니다. 서비스에서는 최신 반려본의 검토 재요청이 수락되면 같은 버전이 검토 대기로 돌아갑니다(Q-C13 확정(11/24)).</p>',()=>{state.submitted=true;event('검토 요청 (시연)');location.hash='ui-09'})}
function approve(){if(state.role!=='mp')return toast('권한이 없습니다');if(selfUploaded())return toast(SELF_MSG);if(state.template!==1)return toast('첨부1만 승인 가능합니다.');if(state.status!=='검토 대기')return toast('검토 대기 합성본을 선택하세요.');modal('파일 전체 승인',`<p>ORG-A 현재 반영 버전을 v${state.approved} → v${state.version}으로 바꿉니다. 확인 필요 칸은 승인을 차단하지 않습니다.</p>`,()=>{state.preApproval={status:state.status,approved:state.approved};state.approved=state.version;state.status='승인';event('파일 전체 승인');location.hash='ui-13';toast('승인 사건과 현재 반영본을 목업에 기록했습니다.')})}
function reject(){if(selfUploaded())return toast(SELF_MSG);if(state.status!=='검토 대기')return toast('검토 대기 합성본에서 반려를 시연하세요.');modal('파일 반려','<p>반려 사유를 남깁니다. 실제 메일은 발송되지 않습니다.</p><textarea id="reject-text" aria-label="반려 사유" placeholder="반려 사유를 입력하세요"></textarea>',()=>{const t=$('#reject-text').value.trim();if(!t){$('#modal-error').textContent='반려 사유를 입력하세요.';return false}state.status='반려';state.rejection=t;event('반려 · '+t);location.hash='ui-09'})}
function revoke(){if(state.status!=='승인')return toast('승인된 버전에서만 철회를 시연합니다.');modal('승인 철회','<p>승인 직전 상태와 철회 로그를 시연합니다. 저장된 시나리오는 저장 시점 스냅샷이라 바뀌지 않습니다. 현재 반영 포인터와 후속 버전 정책은 D-03 미결이므로 이 화면에서 집계 재계산을 중단합니다.</p>',()=>{state.status=state.preApproval.status;state.revocationPending=true;event('승인 철회 · 집계 정책 확인 필요');toast('철회 기록 저장 · 저장된 시나리오는 그대로 · 집계 후속 처리는 D-03 확인 필요')})}
function update(){if(!$('#role'))return;$$('.chrome>span:first-child').forEach(c=>c.textContent=state.role==='mp'?'경영기획 담당자 · 전체 조직':'조직 담당자 · ORG-A');
 const rows=$$('#ui-09 table.t tbody tr');rows.forEach(r=>{r.hidden=state.role==='org'&&r.cells[0].textContent!=='ORG-A'});if(rows[0]){rows[0].cells[2].textContent='v'+state.version;rows[0].cells[3].textContent=state.status;rows[0].cells[4].textContent=state.status==='승인'?'-':state.status==='반려'?'반려 · 조직 차례':state.submitted?'검토 요청됨 · 경영기획 차례':'소명 전 · 조직 차례';rows[0].cells[6].textContent='v'+state.approved;rows[0].cells[8].innerHTML=state.role==='org'?'<a class="btn primary" href="#ui-10">소명 작성</a>':'<a class="btn primary" href="#ui-11">검토 열기</a>'}
 const orgArea=$$('#ui-09 .area').find(a=>a.textContent.includes('조직 담당자로 로그인'));if(orgArea)orgArea.hidden=state.role!=='org';
 $$('#ui-05 select[aria-label="조직"] option').forEach(o=>o.hidden=state.role==='org'&&o.textContent!=='ORG-A');
 const node=$$('#ui-05 .node')[2];if(node){$('h5',node).textContent=`v${state.version} · ${state.status}`;node.classList.toggle('cur',state.approved===state.version)}
 const strip=$('#ui-11 .live-strip');if(strip)strip.textContent=`ORG-A · v${state.version} ${state.status} · 현재 반영 v${state.approved} · 비교 기준 v${state.comparison||1} (고정)`;
 $$('#ui-05 .btn').filter(b=>b.textContent.includes('승인(')).forEach(b=>b.hidden=state.role!=='mp');
 $$('#ui-10 textarea,#ui-10 button,#ui-10 a.btn').forEach(el=>{if('disabled'in el)el.disabled=state.status==='반려'||state.status==='승인'});
 const rev=$$('#ui-11 button').find(b=>b.textContent.includes('승인 철회'));if(rev){rev.classList.toggle('off',state.status!=='승인');rev.setAttribute('aria-disabled',String(state.status!=='승인'))}
 const self=selfUploaded()&&state.status==='검토 대기';$$('#ui-11 a.btn,#ui-11 button').filter(b=>['승인','반려'].includes(b.textContent.trim())).forEach(b=>{b.classList.toggle('off',self);b.setAttribute('aria-disabled',String(self))});const sn=$('#self-note');if(sn)sn.hidden=!self;
 const destination=$('#ui-04 a[href="#ui-10"]');if(destination)destination.hidden=state.template!==1;
 const body=$('#ui-04 .live-strip');if(body)body.textContent=`첨부${state.template} · ${state.file} · ${state.template===1?'합성 파싱 결과':'권한 미결 · 개발용 인식 화면 미리보기'} · 실제 파싱 아님`;
 renderHistory();renderAggregate();renderScenarios();renderReasons();syncDetails();}
function renderHistory(){['ui-05','ui-11'].forEach(id=>{let h=$('#'+id+' .live-history');if(!h){h=document.createElement('div');h.className='live-history';$('#'+id+' .frame>.body').append(h)}h.replaceChildren();state.events.slice(-6).forEach(ev=>{const p=document.createElement('div');p.textContent=`${ev.time} · v${ev.version} · ${ev.action}`;h.append(p)})})}
function renderAggregate(){const t=$('#ui-13 table.t');if(!t)return;const rr=$$('tbody tr',t);const a=state.approved===1?100n:150n;const adjustment=-25n+state.adjustments.filter(x=>x.month==='2026-04').reduce((s,x)=>s+BigInt(x.amount),0n);if(state.revocationPending){rr.forEach(r=>{if(r.cells[3])r.cells[3].textContent='정책 확인 필요'});return}rr[0].cells[1].textContent='v'+state.approved+' (승인)';rr[0].cells[2].textContent=state.approved===state.version?'이번 회차 승인':'새 제출 미승인 — 직전 승인값 사용';rr[0].cells[3].textContent=a.toString();rr[3].cells[1].textContent=(a+540n).toString();rr[4].cells[1].textContent=adjustment.toString();rr[5].cells[1].textContent=(a+540n+adjustment).toString();const grid=$$('#ui-06 .grid tbody tr');if(grid[0])grid[0].cells[5].textContent=a.toString();const total=a+540n,now=$('#scn-now tbody');if(now){[total,adjustment,total+adjustment].forEach((v,i)=>now.rows[i].cells[1].textContent=v.toString())}const cn=$$('#ui-13 table.t')[2];if(cn){cn.tBodies[0].rows[0].cells[2].textContent=total.toString();cn.tBodies[0].rows[2].cells[1].textContent=(total+120n).toString()}}
function renderScenarios(){const t=$('#ui-14 table.t tbody');if(!t)return;$$('tr[data-live]',t).forEach(r=>r.remove());state.scenarios.forEach(s=>{const r=document.createElement('tr');r.dataset.live='1';r.innerHTML='<td><input type="checkbox" aria-label="비교 선택"></td><td></td><td>방금</td>';r.cells[1].textContent=s.name;t.append(r)})}
// Match controls in the supplied wireframe, preserving its screen/area layout.
document.addEventListener('click',e=>{const b=e.target.closest('button,a.btn');if(!b||b.closest('#modal')||b.closest('.mock-controls')||b===fileButton||b===upLink)return;const section=b.closest('section');if(!section)return;const id=section.id,label=b.textContent.trim();if(id==='ui-09'&&b.closest('tr')&&b.closest('tr').cells[0].textContent!=='ORG-A'&&b.tagName==='A'){e.preventDefault();toast('ORG-A가 동작 시연 대상입니다. 다른 조직 행은 배치 예시입니다.');return}if(b.dataset.reason){activeReason=b.dataset.reason;if(id==='ui-11'){const original=values[activeReason]||state.reasons.find(r=>r.id===activeReason)?.content||'';const detail=$$('#ui-11 .area').find(a=>a.textContent.includes('(E) 선택 소명'));if(detail){$('.lbl',detail).firstChild.textContent='선택 소명: '+b.textContent.split(' · ')[0];const source=$('.box',detail);if(source)source.textContent=original;$('textarea',detail).value=state.planning[activeReason]||original}}return}const stop=()=>e.preventDefault();
 if(id==='ui-01'&&label.includes('Google')){stop();returnHash=null;location.hash='ui-09';toast('역할 시연으로 진입했습니다. Google 인증을 실행하지 않았습니다.');return}
 if(id==='ui-10'){
 if(label==='전체 선택'){stop();toast('전체 선택 범위는 D-17 미결입니다. 셀 클릭·드래그·Ctrl+클릭을 사용하세요.');return}
 if(label==='선택 해제'){selected.clear();$$('#ui-10 .sel').forEach(c=>c.classList.remove('sel'));renderSelection();return}
 if(label.startsWith('소명 저장')){if(!selected.size)return toast('소명을 연결할 갭 셀을 먼저 선택하세요.');const content=$('textarea[aria-label="소명"]').value.trim();if(!content)return toast('소명을 입력하세요.');const reason={id:'live'+Date.now(),content,cells:[...selected]};state.reasons.push(reason);$$('#ui-10 .grid td').filter(c=>selected.has(c.dataset.key)).forEach(c=>{c.dataset.reasons=(c.dataset.reasons||'')+' '+reason.id;c.classList.add('rl');if(reason.cells.length===1)c.classList.add('memo')});event('조직 소명 개정 저장');toast('소명 원문과 셀 연결을 저장했습니다. 금액은 미결로 계산하지 않습니다.');return}
 if(label==='검토 요청'){stop();requestReview();return}}
 if((id==='ui-05'&&label.startsWith('승인('))||(id==='ui-11'&&label==='승인')){stop();approve();return}
 if(id==='ui-11'&&label==='반려'){stop();reject();return}
 if(id==='ui-11'&&label.startsWith('승인 철회')){stop();revoke();return}
 if(id==='ui-11'&&label==='소명 다시 불러오기'){$('textarea',section).value=values[activeReason]||state.reasons.find(r=>r.id===activeReason)?.content||'';toast('원문을 편집기에 불러왔습니다. 원문은 변경되지 않습니다.');return}
 if(id==='ui-11'&&label==='정리본 저장'){state.planning[activeReason]=$('textarea',section).value;event('경영기획 정리본 별도 개정 저장');toast('원문과 분리하여 정리본을 저장했습니다.');return}
 if(id==='ui-09'&&label==='수동 Ping'){const row=b.closest('tr');if(row?.cells[2].textContent==='-')return toast('파일 없는 대상 Ping은 API 계약 확인이 필요합니다.');modal('수동 Ping 시연','<p>책임 정·부에게 알림 요청 기록만 남깁니다. 실제 메일을 발송하지 않습니다. 중복/트리거 정책은 미결입니다.</p>',()=>{event('수동 Ping 시연');if(row)row.cells[7].textContent='시연 요청 기록 · 실제 발송 없음';toast('목업 알림 요청 기록 저장')});return}
 if(label==='반려 사유 보기'){toast(state.rejection||'합성 예시: 제출 근거 보완 요청');return}
 if(id==='ui-02'&&label==='저장'){const s=$$('select',section);state.assignment=s.map(x=>x.value);event('사용자 배정 시연');const r=$$('table.t tbody tr',section).at(-1);r.cells[2].textContent=s[0].value;r.cells[3].textContent=s[1].value;r.cells[4].textContent=s[2].value;toast('합성 사용자 배정 저장 · 실제 권한 부여 아님');return}
 if(id==='ui-13'&&label==='항목 추가'){const amount=$('input[aria-label="금액"]',section).value,reason=$('input[aria-label="사유"]',section).value,month=$('input[aria-label="월"]',section).value;if(!/^-?\d+$/.test(amount)||!reason.trim()||!/^2026-(0[1-9]|1[0-2])$/.test(month))return toast('시연은 2026년 월·정수 금액·사유를 입력하세요.');state.adjustments.push({month,amount,reason});const tables=$$('table.t',section);const r=tables[1].tBodies[0].insertRow(0);[month,amount,reason,'경영기획','방금'].forEach(v=>r.insertCell().textContent=v);event('별도 Contingency 개정 (합성 시연)');toast('Contingency 저장 · 승인 없이 전사 집계에 별도 줄로 반영됩니다.');return}
 if(id==='ui-13'&&label.includes('.xlsx')){toast('DECISION_REQUIRED · 출력 단위/양식 보존 미결. 가짜 XLSX를 생성하지 않습니다.');return}
 if(id==='ui-14'&&label==='현재 상태 저장'){const name=$('input[type=text]',section).value.trim();if(!name)return toast('시나리오 이름을 입력하세요.');if(state.revocationPending)return toast('D-03 철회 이후 집계 정책 확인 필요');const now=$$('#scn-now tbody tr'),n=r=>BigInt(now[r].cells[1].textContent);state.scenarios.push({name,org:n(0).toString(),cont:n(1).toString(),at:'방금'});event('시나리오 현재 상태 저장');toast('현재 전사 집계를 스냅샷으로 저장했습니다. 조직별 반영 버전은 자동 기록됩니다.');return}
 if(id==='ui-15'&&label==='저장'){toast('DECISION_REQUIRED · 결합/기준/리마인드 규칙 미결. 운영 정책으로 저장하지 않았습니다.');return}
 if(label==='원본 파일'){toast('합성 배치 시연입니다. 보관된 원본 파일은 없습니다.');return}
 if(id==='ui-16'&&label==='보내기'){toast('Agent는 고도화 범위입니다. 모델을 호출하지 않습니다.');return}
});
// Correct wireframe examples that could otherwise imply settled policy.
$$('#ui-15 input[type=number]').forEach(x=>{x.value='';x.placeholder='미결'});
$('#ui-16 .chat:not(.q)').textContent='승인본 숫자와 출처를 보여주는 고도화 자리입니다. 미승인 소명 공개 범위는 미결이므로 응답을 생성하지 않습니다.';
// CP-01 is a component reference, not an extra workflow screen.
$$('#ui-03 .box').at(-1).textContent=state.file;
if(!location.hash)location.hash='ui-09';guard();

function renderReasons(){['ui-10','ui-11'].forEach(id=>{const sec=$('#'+id),area=$$('.area',sec).find(a=>a.textContent.includes(id==='ui-10'?'(G) 소명 목록':'(D) 소명 목록'));if(!area)return;$$('[data-live-reason]',area).forEach(x=>x.remove());state.reasons.forEach(r=>{const b=document.createElement('button');b.className='btn';b.dataset.reason=r.id;b.dataset.liveReason='1';b.textContent=r.content+' · '+r.cells.length+'칸';area.append(b);$$('.grid td',sec).filter(c=>r.cells.includes(c.dataset.key)).forEach(c=>{c.dataset.reasons=((c.dataset.reasons||'').split(' ').filter(Boolean).filter(k=>k!==r.id).concat(r.id)).join(' ');c.classList.add('rl')})})})}

function syncDetails(){
 const h=$('#ui-11 .body .area');if(h){const label=$('.lbl',h);if(label){h.replaceChildren(label,document.createTextNode(`ORG-A · 첨부1 · 2026 · v${state.version} · ${state.status} · 비교 기준 v${state.comparison||1} · 현재 반영 v${state.approved}`))}}
 const cur=$$('#ui-05 .area').find(a=>a.textContent.includes('(B) 현재'));if(cur)cur.textContent=`(B) 현재 반영 버전: v${state.approved}`;
 const ro=$('#ui-10');let warning=$('.mock-readonly',ro);if(!warning){warning=document.createElement('div');warning.className='banner mock-readonly';$('.frame',ro).prepend(warning)}warning.hidden=!['승인','반려'].includes(state.status);warning.textContent=`v${state.version} · ${state.status==='반려'?'반려 · 조직 차례 · 검토 재요청은 화면 명세 참조':'승인 · 읽기 전용'}`;
 const fileArea=$$('#ui-04 .area').find(a=>a.textContent.includes('(A) 파일'));if(fileArea){const label=$('.lbl',fileArea);if(label)fileArea.replaceChildren(label,document.createTextNode(`${state.file} · ORG-A · 첨부${state.template} · v${state.version} · 양식 설정 rev.2 (합성)`))}const src=$('#ui-10 .grid td.sel');if(src)src.setAttribute('aria-selected','true');
}
// Preserve explanatory mock values but do not describe the four-row sample as a performance implementation.
$$('.vs').forEach(n=>n.textContent='원본 시트·행열 순서의 합성 배치 예시 · 실제 대용량 가상 스크롤 검증 전');
const orgFilter=$('#ui-09 select[aria-label="조직"]'),statusFilter=$('#ui-09 select[aria-label="상태"]');
orgFilter.innerHTML='<option value="">조직: 전체</option>'+['A','B','C','D','E'].map(x=>`<option>ORG-${x}</option>`).join('');
statusFilter.innerHTML='<option value="">상태: 전체</option>'+['검토 대기','승인','반려','미제출'].map(x=>`<option>${x}</option>`).join('');
function filterSubmissions(){$$('#ui-09 table.t tbody tr').forEach(r=>{r.hidden=(state.role==='org'&&r.cells[0].textContent!=='ORG-A')||(orgFilter.value&&r.cells[0].textContent!==orgFilter.value)||(statusFilter.value&&!r.cells[3].textContent.includes(statusFilter.value))})}
orgFilter.onchange=filterSubmissions;statusFilter.onchange=filterSubmissions;
const comparison=$$('#ui-14 table.t')[2];
const compareButton=document.createElement('button');compareButton.className='btn';compareButton.textContent='선택한 저장 구성 비교';$('#ui-14 .frame>.body').append(compareButton);
compareButton.onclick=()=>{const rows=$$('#ui-14 table.t')[0].tBodies[0].rows;const choices=[...rows].map((r,i)=>({r,i})).filter(({r})=>$('input',r)?.checked);if(choices.length!==2)return toast('저장한 시나리오 두 개를 선택하세요.');const resolve=i=>i===0?{name:'S1',org:600n,cont:-20n,at:'11-07'}:i===1?{name:'S2',org:640n,cont:-25n,at:'11-08'}:(x=>({name:x.name,org:BigInt(x.org),cont:BigInt(x.cont),at:x.at}))(state.scenarios[i-2]);const L=resolve(choices[0].i),R=resolve(choices[1].i);if(comparison){const rr=$$('tbody tr',comparison);[[L.org,R.org],[L.cont,R.cont],[L.org+L.cont,R.org+R.cont]].forEach((v,i)=>{rr[i].cells[1].textContent=v[0].toString();rr[i].cells[2].textContent=v[1].toString();rr[i].cells[3].textContent=(v[1]-v[0]).toString();rr[i].cells[4].textContent=i===1?'월 총액 비교':`${L.name}(${L.at} 저장) ↔ ${R.name}(${R.at} 저장)`})}toast('선택한 시나리오의 저장 시점 차이를 표시했습니다.')};
syncDetails();

const summaryTable=$('#ui-10 .col.narrow table.t');if(summaryTable){summaryTable.tBodies[0].rows[0].cells[1].textContent='미결 · D-06';}

// Product presentation follows the FigJam flow. UI IDs remain stable for traceability.
const pageInfo={
'ui-01':['로그인','계정으로 접속하고 담당 조직의 업무를 이어갑니다.'],
'ui-02':['사용자 관리','역할과 담당 조직, 책임 정·부를 지정합니다.'],
'ui-03':['새 버전 제출','원장과 양식을 선택하고 회신 파일을 올립니다.'],
'ui-04':['인식 결과','읽어들인 수치와 확인이 필요한 칸을 검토합니다.'],
'ui-05':['원장 · 버전 이력','업로드 순서와 승인 기준, 현재 반영본을 확인합니다.'],
'ui-06':['승인본 조회','승인된 버전의 숫자를 원천 셀까지 확인합니다.'],
'ui-07':['버전 비교','두 버전의 변경 내용을 항목과 기간별로 대조합니다.'],
'ui-08':['검증 결과','합성 데이터 정답표와 측정 결과를 대조합니다.'],
'ui-09':['제출 현황','조직별 제출과 검토 진행 상황을 확인합니다.'],
'ui-10':['갭 확인 · 소명 작성','변경된 셀을 묶어 사유를 작성하고 검토를 요청합니다.'],
'ui-11':['검토 · 승인','제출된 숫자와 소명을 검토하고 파일 전체를 판단합니다.'],
'ui-12':['갭 분석','조직과 월별 갭을 살펴보고 세부 출처와 소명을 확인합니다.'],
'ui-13':['전사 집계','승인된 조직 수치와 별도 조정분을 나누어 확인합니다.'],
'ui-14':['시나리오','현재 상태를 저장하고 시점이 다른 시나리오끼리 비교합니다.'],
'ui-15':['기준 · 알림 설정','갭 기준과 책임 정·부의 알림 수신 설정을 관리합니다.'],
'ui-16':['Agent','승인본 조회와 근거 검색을 위한 고도화 화면입니다.']};
const navNames={'ui-09':'제출 현황','ui-03':'새 버전 제출','ui-05':'원장 · 버전 이력','ui-06':'승인본 조회','ui-12':'갭 분석','ui-13':'전사 집계','ui-14':'시나리오','ui-02':'사용자 관리','ui-15':'기준 · 알림','ui-08':'검증 결과','ui-01':'로그인','ui-16':'Agent'};
const nav=document.getElementById('nav');
const navPaths=[
 '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 9v11"/>',
 '<path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5"/>',
 '<path d="M4 5h16v15H4zM8 2v6m8-6v6M8 12h8m-8 4h5"/>',
 '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 3v18m6-18v18M3 15h18"/>',
 '<path d="M4 20h17M7 16v-5m6 5V4m6 12V8"/>',
 '<path d="M19 4H6l7 8-7 8h13"/>',
 '<rect x="3" y="4" width="12" height="13" rx="2"/><path d="M8 17v3h13V8h-6"/>'
];
const navIcon=i=>'<span class="nav-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'+navPaths[i]+'</svg></span>';
nav.innerHTML='<div class="workspace"><span class="workspace-symbol">C</span><div><b>경영계획 관리</b><small>CellSure workspace</small></div></div><div class="nav-caption">업무</div>'+['ui-09','ui-03','ui-05','ui-06','ui-12','ui-13','ui-14'].map((id,i)=>`<a href="#${id}">${navIcon(i)}${navNames[id]}</a>`).join('')+'<div class="nav-caption">관리</div>'+['ui-02','ui-15','ui-08'].map(id=>`<a href="#${id}">${navNames[id]}</a>`).join('')+'<div class="nav-bottom"><a href="#overview">업무 흐름 안내 ↗</a><a href="#ui-16">Agent <small>고도화</small></a><div class="nav-footnote">합성 데이터 목업<br>외부 공유 금지</div></div>';
$$('.screen-head').forEach(head=>{const section=head.closest('section'),info=pageInfo[section.id];if(!info)return;$('h2',head).textContent=info[0];const desc=document.createElement('p');desc.className='page-description';desc.textContent=info[1];head.after(desc)});
$$('.lbl').forEach(label=>{label.dataset.original=label.textContent;label.textContent=label.textContent.replace(/^\([A-Z]\)\s*/,'').replace(/\s*—.*$/,'').replace(/\s*\(.*?\)/g,'').trim()});
// Keep original labels available for event code which finds areas by their source labels.
// Area lookups use textContent in the existing controller, so retain source markers as hidden reference text.
$$('.lbl').forEach(label=>{const original=document.createElement('span');original.className='source-label';original.textContent=label.dataset.original;label.append(original)});
$$('.note,.tbd,.vs,.future,.live-strip,.sample,.meta,.states,.uidbig,.badge,.chrome').forEach(el=>el.classList.add('spec-detail'));
$$('section .frame>.body>p').forEach(p=>{if(p.textContent.includes('확인 상자')||p.textContent.includes('버전 상태는 최소'))p.classList.add('spec-detail')});
$$('#ui-10 .legend,#ui-11 .legend').forEach(l=>l.classList.add('sheet-legend'));
const head=$('.topbar');$('.warn',head).textContent='경영계획 · 2026';$('.brand-dot',head).remove();$('.mock-pill').textContent='합성 데이터';$('#spec').textContent='명세 보기';
const stepPaths={submit:[['ui-09','제출 현황'],['ui-03','파일 업로드'],['ui-04','인식 결과'],['ui-10','소명 작성'],['ui-09','검토 요청']],review:[['ui-09','제출 현황'],['ui-11','검토 · 판단'],['ui-13','전사 집계'],['ui-14','시나리오']],query:[['ui-05','원장 · 버전'],['ui-06','승인본 조회'],['ui-07','두 버전 비교']]};
function layoutFlow(){
 const id=location.hash.slice(1);$$('.flow-steps').forEach(x=>x.remove());const section=document.getElementById(id);if(!section)return;
 const path=['ui-03','ui-04','ui-10'].includes(id)?stepPaths.submit:['ui-05','ui-06','ui-07'].includes(id)?stepPaths.query:stepPaths.review;
 if(!['ui-01','ui-02','ui-08','ui-15','ui-16','overview','cp-01'].includes(id)){const steps=document.createElement('div');steps.className='flow-steps';steps.setAttribute('aria-label','업무 진행 단계');steps.innerHTML=path.map(([target,label],i)=>`<a href="#${target}" class="${target===id?'current':''}"><span>${String(i+1).padStart(2,'0')}</span>${label}</a>`).join('<i>→</i>');$('.page-description',section).after(steps)}
 $$('#nav a').forEach(a=>{a.classList.toggle('active',a.hash==='#'+id||(id==='ui-04'||id==='ui-10')&&a.hash==='#ui-03'||id==='ui-07'&&a.hash==='#ui-05');a.hidden=state.role==='org'&&['#ui-02','#ui-08','#ui-11','#ui-12','#ui-13','#ui-14','#ui-15','#ui-16'].includes(a.hash)});
 const upload=$('#ui-09 .page-action');if(upload)upload.remove();if(id==='ui-09'){const a=document.createElement('a');a.href='#ui-03';a.className='btn primary page-action';a.textContent='+ 새 버전 제출';$('.screen-head',section).append(a)}
 document.body.dataset.page=id;
}
window.addEventListener('hashchange',layoutFlow);$('#role').addEventListener('change',layoutFlow);
// An understated document masthead and a single table toolbar replace stacked containers.
const submissionFilters=$('#ui-09 .frame>.body>.row');if(submissionFilters)submissionFilters.classList.add('table-toolbar');
const cycleLabel=document.createElement('div');cycleLabel.className='cycle-label';cycleLabel.textContent='2026 경영계획 / 11월 수집 회차';$('#ui-09 .screen-head').before(cycleLabel);
const subSummary=document.createElement('div');subSummary.className='submission-summary';subSummary.innerHTML='<div><strong>05</strong><span>제출 대상 조직</span></div><div><strong>02</strong><span>검토 대기</span></div><div><strong>01</strong><span>승인</span></div><div><strong>01</strong><span>반려</span></div><div><strong>01</strong><span>미제출</span></div>';$('#ui-09 .flow-steps')?.after(subSummary);if(!subSummary.isConnected)$('#ui-09 .page-description').after(subSummary);
// Original wireframe tables keep their row/column hierarchy, with status given a restrained text accent.
$$('#ui-09 table.t tbody tr').forEach(r=>{r.cells[0].classList.add('org-name');r.cells[3].classList.add('status-cell')});
$$('.sheets span').forEach(x=>x.setAttribute('role','button'));
$$('section').forEach(section=>{if(!pageInfo[section.id])return;const chrome=$('.chrome',section);if(chrome){const meta=document.createElement('div');meta.className='document-meta';meta.innerHTML='<span>2026 경영계획</span><span>11월 회차</span><span>합성 시연</span>';chrome.after(meta)}});
// Every flow node has a direct, visible route; annex 2/3 stop at recognition.
const recognizeActions=$('#ui-04 a[href="#ui-10"]');if(recognizeActions)recognizeActions.textContent='갭 확인 · 소명 작성 →';
const lineageAction=$('#ui-04 a[href="#ui-05"]');if(lineageAction)lineageAction.textContent='원장 · 버전 이력';
$$('#ui-05 a.btn').forEach(a=>a.textContent=a.textContent.replace(/^\(D\)\s*/,'').replace(' (MVP-2)','').replace('(MVP-1)',''));
const clearDemoNotes=$$('#ui-09 .area').find(x=>x.textContent.includes('조직 담당자로 로그인'));if(clearDemoNotes)clearDemoNotes.classList.add('spec-detail');
layoutFlow();
const coreUpdate=update;
update=function(){coreUpdate();refreshPresentation()};
function refreshPresentation(){
 const rows=$$('#ui-09 table.t tbody tr').filter(r=>state.role==='mp'||r.cells[0].textContent==='ORG-A');
 const counts=[rows.length,...['검토 대기','승인','반려','미제출'].map(status=>rows.filter(r=>r.cells[3].textContent.includes(status)).length)];
 $$('.submission-summary strong').forEach((el,i)=>el.textContent=String(counts[i]).padStart(2,'0'));
 $$('#ui-09 .status-cell').forEach(c=>{c.dataset.status=c.textContent.trim()});
 const organization=$('#ui-09 select[aria-label="조직"]');if(organization){organization.disabled=state.role==='org';$$('option',organization).forEach(o=>o.hidden=state.role==='org'&&o.value&&o.value!=='ORG-A')}
 const info=$('#ui-11 .document-meta');if(info)info.innerHTML=`<span>ORG-A · 첨부1</span><span>v${state.version} · ${escapeHtml(state.status)}</span><span>현재 반영 v${state.approved}</span>`;
}
const oldLayout=layoutFlow;
layoutFlow=function(){oldLayout();const id=location.hash.slice(1);if(id==='ui-09'&&state.role==='org'){const flow=$('#ui-09 .flow-steps');if(flow)flow.innerHTML=stepPaths.submit.slice(0,4).map(([target,label],i)=>`<a href="#${target}" class="${i===0?'current':''}"><span>${String(i+1).padStart(2,'0')}</span>${label}</a>`).join('<i>→</i>')}refreshPresentation()};
window.addEventListener('hashchange',layoutFlow);$('#role').addEventListener('change',layoutFlow);
layoutFlow();
const reviewNotice=$('#ui-11 .banner');if(reviewNotice){reviewNotice.dataset.detail=reviewNotice.textContent;reviewNotice.textContent='확인 필요 칸 1개 · 원본과 대조해 주세요. 검토와 승인은 계속 진행할 수 있습니다.'}
const reviewLegend=document.createElement('div');reviewLegend.className='legend';reviewLegend.innerHTML='<span><i class="t">계</i> 계획 대비 갭</span><span><i class="t">추</i> 추정 변경 갭</span><span><i class="t">소</i> 소명 연결</span><span><i class="t">!</i> 확인 필요</span>';$('#ui-11 .gridwrap').before(reviewLegend);
const targetArea=$$('#ui-11 .area').find(a=>a.textContent.includes('(A) 대상'));if(targetArea)targetArea.classList.add('spec-detail');
const requestLink=$('#ui-10 a[href="#ui-09"]');if(requestLink)requestLink.textContent='검토 요청';

// Page-level guidance is written for the person doing the work, separate from implementation notes.
const pageGuides={
'overview':['업무 흐름을 먼저 확인하세요',['조직 담당자는 회신 파일을 올린 뒤 변경된 셀에 소명을 작성합니다.','경영기획은 소명을 검토하고 파일 전체를 승인하거나 반려합니다.','전사 집계에는 승인된 숫자만 반영됩니다.'],'첨부2·3은 인식 결과 확인까지 진행합니다.'],
'cp-01':['격자 표시 읽는 법',['셀을 선택하면 해당 숫자의 위치와 해석을 확인할 수 있습니다.','계는 계획 대비 갭, 추는 직전 승인본 대비 추정 변경 갭입니다.','소는 소명이 연결된 셀, !는 사람이 확인해야 할 칸입니다.'],'격자에서 숫자를 직접 수정할 수 없습니다.'],
'ui-01':['접속 후 담당 업무를 시작하세요',['Google 계정으로 로그인합니다. 이 목업에서는 역할 선택으로 대신합니다.','담당 역할과 조직이 지정돼 있는지 확인합니다.','제출 현황에서 업무를 시작하거나 메일로 받은 화면으로 이동합니다.'],'실제 Google 인증은 연결되어 있지 않습니다.'],
'ui-02':['사용자의 담당 범위를 지정하세요',['목록에서 배정할 사용자를 선택합니다.','역할과 담당 조직을 지정하고 책임 정·부를 구분합니다.','저장한 배정 내용을 다시 확인합니다.'],'역할 배정은 경영기획이 수행합니다. 로그인만으로 조직 권한이 부여되지는 않습니다.'],
'ui-03':['회신 파일을 새 버전으로 제출하세요',['양식과 조직·연도에 해당하는 원장을 선택합니다.','파일과 실적·추정 경계 월, 업로드 코멘트를 확인합니다.','업로드한 뒤 인식 결과에서 수치와 확인 필요 칸을 살펴봅니다.'],'같은 원장에 검토 대기본이 있으면 새 파일이 이를 대체합니다. 기존 파일은 이력으로 보존됩니다.'],
'ui-04':['읽어들인 결과를 확인하세요',['인식률과 확인 필요 칸 목록을 살펴봅니다.','격자에서 셀을 선택해 조직·계정·기간·원본 위치를 확인합니다.','첨부1은 소명 작성으로, 첨부2·3은 목록으로 이동합니다.'],'확인 필요 칸은 검토 대상입니다. 숫자가 잘못됐다면 원본 엑셀을 수정해 새 버전으로 제출하세요.'],
'ui-05':['이전 제출과 현재 반영본을 구분하세요',['조직·양식·연도로 원장을 선택합니다.','버전 노드에서 상태와 업로드 당시 비교 기준을 확인합니다.','승인본을 조회하거나 버전 두 개를 골라 변경 내용을 비교합니다.'],'이전 버전은 직전 업로드이며, 갭 비교 기준은 업로드 당시 승인본으로 고정됩니다.'],
'ui-06':['승인된 숫자의 근거를 확인하세요',['원장을 선택하고 최신 승인본 또는 특정 승인 버전을 고릅니다.','원본 순서의 격자에서 필요한 수치를 찾습니다.','셀을 선택해 파일·시트·위치와 값의 해석을 확인합니다.'],'승인본이 없으면 미승인 파일로 대신 표시하지 않습니다.'],
'ui-07':['두 버전의 차이를 대조하세요',['원장 이력에서 비교할 두 버전을 선택합니다.','계정과 기간 조건을 확인합니다.','A·B 값과 차이, 양쪽의 원본 출처를 함께 읽습니다.'],'이 비교는 갭 계산 기준이나 현재 반영본을 변경하지 않습니다.'],
'ui-08':['데이터셋의 최신 실측을 확인하세요',['합성 데이터셋을 선택합니다.','지표별 분자·분모·비율과 대상 버전을 확인합니다.','측정 시각과 실험 기록을 대조합니다.'],'표의 수치는 합성 화면 예시이며 실제 측정 결과가 아닙니다.'],
'ui-09':['현재 처리할 제출본을 찾으세요',['회차와 조직·상태 조건을 선택합니다.','최신 제출본의 상태와 현재 집계에 반영된 버전을 구분합니다.','조직 담당자는 소명을 작성하고, 경영기획은 검토 화면으로 이동합니다.'],'새 파일을 제출해도 승인 전까지 집계는 직전 승인값을 유지합니다.'],
'ui-10':['변경된 셀에 소명을 연결하세요',['계·추 표식이 있는 갭 셀을 클릭하거나 드래그해 선택합니다. Ctrl+클릭으로 추가 선택할 수 있습니다.','선택한 셀 묶음의 사유를 적고 소명을 저장합니다.','저장한 소명과 연결 셀을 확인한 뒤 검토를 요청합니다.'],'! 표시는 갭이 아닌 확인 필요 칸입니다. 소명 금액은 직접 입력하지 않습니다.'],
'ui-11':['숫자와 원문을 함께 검토하세요',['소명 목록을 선택해 왼쪽 격자의 연결 셀을 확인합니다.','조직 원문을 읽고 필요하면 별도의 소명 정리본을 작성합니다.','파일 전체를 승인하거나 사유를 적어 반려합니다. 승인 후에는 철회 동작을 확인할 수 있습니다.'],'조직 소명 원문은 보존됩니다. 승인은 현재 반영본을 바꾸며, 반려는 기존 승인값을 유지합니다.'],
'ui-12':['큰 변동에서 세부 근거로 내려가세요',['회차·조직·계정·월과 갭 종류, 비교 기준(계획비·전월·전분기·전년 동월·전년 동분기)을 선택합니다.','모아 보기에서 갭이 발생한 위치를 찾습니다.','요약 셀의 기여 세부와 소명을 살펴보고 해당 버전을 검토합니다.'],'셀 수는 금액 합계가 아닙니다. 요약·세부의 중복 합산에 주의하세요.'],
'ui-13':['승인분과 별도 조정분을 나누어 보세요',['조직별로 사용된 승인 버전과 수치를 확인합니다.','Contingency의 월·금액·사유와 변경 이력을 살펴봅니다.','연결 합산(내부거래 소거 전)을 확인하고, 현재 상태를 시나리오로 저장하거나 출력 동작을 확인합니다.'],'Contingency는 경영기획만 입력하며 조직 제출 숫자를 고치는 기능이 아닙니다. 내보내기에는 들어가지 않고, 이 목업의 출력은 미결 안내까지만 제공합니다.'],
'ui-14':['현재 상태를 저장하고 시점별로 비교하세요',['현재 전사 집계(조직별 현재 반영 버전 + Contingency)를 확인합니다.','이름을 붙여 현재 상태를 저장합니다. 조직별 반영 버전은 자동 기록되며 고르지 않습니다.','저장한 시나리오 두 개를 선택해 승인분·Contingency분·합계의 차이를 비교합니다.'],'미승인 제출본은 집계에 들어가지 않습니다. 저장한 시나리오는 스냅샷이라 이후 승인·철회로 바뀌지 않습니다.'],
'ui-15':['갭 기준과 알림 조건을 확인하세요',['현재 회차에 고정된 기준과 다음 회차 기준을 구분합니다.','조직별 책임 정·부의 Ping 수신 여부를 확인합니다.','리마인드 조건을 확인하고 변경 사항을 검토합니다.'],'기준값·결합 방식·리마인드 적용 규칙은 미결입니다. 목업에서는 운영 설정으로 저장하지 않습니다.'],
'ui-16':['고도화 화면의 연결 위치를 확인하세요',['승인본 숫자와 관련 근거를 질문하는 화면입니다.','숫자 각주는 승인본의 셀로, 글 각주는 원문으로 연결됩니다.','조회와 검색을 보조하며 승인·수정·발송을 수행하지 않습니다.'],'현재는 화면 자리만 제공합니다. 실제 모델 호출이나 응답 생성은 하지 않습니다.']};
Object.entries(pageGuides).forEach(([id,[title,steps,note]])=>{const section=document.getElementById(id);if(!section)return;const guide=document.createElement('details');guide.className='page-guide';const heading=document.createElement('summary');heading.textContent=title+' · 사용 안내';const ol=document.createElement('ol');steps.forEach(text=>{const li=document.createElement('li');li.textContent=text;ol.append(li)});const foot=document.createElement('p');foot.textContent=note;guide.append(heading,ol,foot);const anchor=$('.flow-steps',section)||$('.page-description',section)||$('.screen-head',section);anchor.after(guide)});
// Keep page guidance in a stable position when role/navigation refresh rebuilds the flow strip.
const guideLayout=layoutFlow;
layoutFlow=function(){guideLayout();const section=document.getElementById(location.hash.slice(1));const guide=section&&$('.page-guide',section),steps=section&&$('.flow-steps',section);if(guide&&steps)steps.after(guide)};
window.addEventListener('hashchange',layoutFlow);$('#role').addEventListener('change',layoutFlow);
layoutFlow();

// Reuse the same reason control for grid-to-inspector and inspector-to-grid selection.
document.addEventListener('click', e=>{
 const cell=e.target.closest('#ui-10 .grid td[data-reasons],#ui-11 .grid td[data-reasons]');
 if(!cell)return;
 const reason=cell.dataset.reasons.trim().split(/\s+/)[0];
 const control=$$('[data-reason]',cell.closest('section')).find(button=>button.dataset.reason===reason);
 if(control&&control.getAttribute('aria-pressed')!=='true')control.click();
});
const submissionCaption=document.createElement('caption');
submissionCaption.textContent='조직별 제출 내역';
$('#ui-09 table.t').prepend(submissionCaption);
const measurementNotice=document.createElement('p');
measurementNotice.className='fixture-notice';
measurementNotice.textContent='합성 데이터 예시 · 아래 지표는 실제 측정 결과가 아닙니다.';
$('#ui-08 .scroll-table').before(measurementNotice);
$$('table.grid').forEach(table=>{
 const caption=document.createElement('caption');
 caption.textContent='원본 시트 · 읽기 전용';
 table.prepend(caption);
});

// Hide the unresolved amount example so it cannot contradict the selected reason.
const selectedSummary=$$('#ui-11 .field').find(field=>field.textContent.includes('계정별 금액 요약'));
if(selectedSummary)selectedSummary.classList.add('spec-detail');
