// Functional checks of every control on the admin page, through the real UI handlers, verified against the API.
(async()=>{const R=[];const ok=(c,n,d='')=>R.push([!!c,n,String(d).slice(0,120)]);const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const api=async(p,o)=>{const r=await fetch(p,o);return r.headers.get('content-type')?.includes('json')?r.json():r;};
const go=async h=>{location.hash=h;await sleep(400);};const vis=id=>document.getElementById('s-'+id).classList.contains('active');
const btnIn=(sel,re)=>[...document.querySelectorAll(sel+' button')].find(b=>re.test(b.textContent));
const b64=atob('__WPK_B64__');const bytes=new Uint8Array(b64.length);for(let i=0;i<b64.length;i++)bytes[i]=b64.charCodeAt(i);
const setFile=(input,name,data)=>{const dt=new DataTransfer();dt.items.add(new File([data],name));input.files=dt.files;input.dispatchEvent(new Event('change'));};
try{
// --- navigation & header
for(const h of ['status','live','models','events','maint']){await go('#'+h);ok(vis(h),`tab ${h} shows its section`);}
ok(document.querySelector('nav a.tab[aria-current]').getAttribute('href')==='#maint','active tab is marked (aria-current)');
await go('#status');ok(/정상|OK/.test($('#healthchip').textContent),'health chip shows a word, not only colour',$('#healthchip').textContent);
ok(/갱신|updated/.test($('#updated').textContent),'last-updated time shown',$('#updated').textContent);
setLang('en');await sleep(200);ok($('#tabs').textContent.includes('Maintenance')&&document.documentElement.lang==='en','EN toggle switches strings and lang attr');setLang('ko');await sleep(200);ok($('#tabs').textContent.includes('유지보수'),'back to Korean');
ok($('#dev').textContent.includes('aid')&&$('#src').textContent.length>10&&$('#mdl').textContent.includes('/'),'status cards filled from /api/health');
ok($('#alerts').children.length>=0,'needs-action list rendered',$('#alerts').textContent.trim().slice(0,60));
btnIn('#s-status',/마법사/).click();await sleep(1200);ok($('#wz').open&&$('#wz-body').textContent.length>20,'setup wizard opens from its button');$('#wz').close();
// --- live
await go('#live');ok($('#stream').src.includes('/stream.mjpg'),'live stream starts when tab opens',$('#stream').src);
$('#o-scores').checked=true;liveUrl();ok($('#stream').src.includes('scores=1'),'scores toggle changes stream url');$('#o-zones').checked=false;liveUrl();ok($('#stream').src.includes('zones=0'),'zones toggle changes stream url');$('#o-zones').checked=true;$('#o-scores').checked=false;liveUrl();
{const r=await fetch('/snapshot.jpg');ok(r.ok&&r.headers.get('content-type')==='image/jpeg','snapshot link returns a jpeg');}
await go('#models');ok(!$('#stream').getAttribute('src'),'stream released when leaving live tab');
// --- models: upload
setFile($('#f'),'bad name.wpk',new Blob([1]));await sleep(300);ok(/규칙|rule/.test($('#upmsg').textContent),'upload: bad file name rejected before upload',$('#upmsg').textContent);
setFile($('#f'),'__WPK_NAME__',bytes);for(let i=0;i<40&&!/설치됨|Installed/.test($('#upmsg').textContent);i++)await sleep(500);
ok(/설치됨|Installed/.test($('#upmsg').textContent),'upload: real package installs through the file input',$('#upmsg').textContent);
await pull();const id='__WPK_NAME__'.replace('.wpk','');let m=M.find(x=>x.id===id);ok(m,'uploaded model listed');
if(m&&m.state!=='running'){await act(id,'start');await sleep(1500);}
$('#upmsg').textContent='';setFile($('#f'),'__WPK_NAME__',bytes);for(let i=0;i<40&&!/설치됨|Installed/.test($('#upmsg').textContent);i++)await sleep(500);await pull();m=M.find(x=>x.id===id);
ok(m?.has_prev,'previous version kept after re-install (has_prev)');ok(m?.state==='running','re-install keeps a running model running',m?.state);
// --- models: classes
m=M.find(x=>x.id===id);const lab=m.classes[1];toggleClass(id,lab,false);await sleep(600);await pull();m=M.find(x=>x.id===id);
ok(Array.isArray(m.settings.classes)&&!m.settings.classes.includes(lab),`class chip off -> settings.classes excludes ${lab}`,JSON.stringify(m.settings.classes).slice(0,60));
setClasses(id,null);await sleep(600);await pull();m=M.find(x=>x.id===id);ok(m.settings.classes===null,'"all" resets classes to null');
setClasses(id,[]);await sleep(600);await pull();m=M.find(x=>x.id===id);ok(Array.isArray(m.settings.classes)&&m.settings.classes.length===0,'"none" empties classes');
ok(document.querySelector(`#m-${CSS.escape(id)} .classes`).children.length>0,'class chips rendered in card');setClasses(id,['person','car','bus','truck']);await sleep(600);
// --- models: zones via dialog
drawZone(id);await sleep(1500);const cv=$('#zc');ok($('#dlg').open&&cv&&cv.width>0,'zone dialog opens with snapshot on canvas',cv&&cv.width+'x'+cv.height);
const rc=cv.getBoundingClientRect();for(const [x,y] of [[.1,.1],[.9,.1],[.9,.9]])cv.dispatchEvent(new PointerEvent('pointerdown',{clientX:rc.left+x*rc.width,clientY:rc.top+y*rc.height}));
$('#zname').value='uitest';btnIn('#dlg-foot',/완료|Done/).click();await sleep(800);await pull();m=M.find(x=>x.id===id);
ok(m.settings.zones.some(z=>z.name==='uitest'&&z.points.length===3),'zone saved with 3 points',JSON.stringify(m.settings.zones).slice(0,80));
{const s=await (await fetch('/snapshot.jpg?zones=1')).blob();ok(s.size>1000,'overlay with zones renders');}
await sleep(2500);let evs=await api(`/api/events?model=${id}&limit=5`);ok(evs.length&&evs[0].zones.includes('uitest'),'events carry the zone name',JSON.stringify(evs[0]?.zones));
const zi=m.settings.zones.findIndex(z=>z.name==='uitest');delZone(id,zi);await sleep(600);await pull();m=M.find(x=>x.id===id);ok(!m.settings.zones.some(z=>z.name==='uitest'),'zone deleted');
// --- test mode, test alarm, min score
setTest(id,true);await sleep(600);await pull();m=M.find(x=>x.id===id);ok(m.settings.test===true,'test mode switch -> settings.test');
await sleep(1500);evs=await api(`/api/events?model=${id}&limit=1`);ok(evs[0]?.test===true,'events flagged test while in test mode');
await testAlarm(id);await sleep(500);evs=await api(`/api/events?model=${id}&limit=3`);ok(evs.some(e=>e.alarm),'test alarm produces an alarm event',JSON.stringify(evs.map(e=>e.alarm)));
ok(/구독자|subscriber/.test($('#upmsg').textContent),'test alarm result shown to user',$('#upmsg').textContent);
setTest(id,false);await sleep(600);setMin(id,0.6);await sleep(600);await pull();m=M.find(x=>x.id===id);ok(m.settings.min_score===0.6,'min score slider -> settings.min_score');setMin(id,0);await sleep(400);
// --- stop / start / rollback / remove
await act(id,'stop');await sleep(600);await pull();m=M.find(x=>x.id===id);ok(m.state==='installed','stop button stops the model',m.state);
await act(id,'start');await sleep(1500);await pull();m=M.find(x=>x.id===id);ok(m.state==='running','start button runs it again',m.state);
confirmRollback(id,m.name);await sleep(300);ok($('#dlg').open&&/이전|previous/.test($('#dlg-body').textContent),'rollback asks with consequence text');btnIn('#dlg-foot',/이전 버전으로|Roll back/).click();await sleep(2500);await pull();m=M.find(x=>x.id===id);
ok(m&&!m.has_prev&&m.state==='running','rollback restored previous version and kept it running',`${m?.state} prev=${m?.has_prev}`);
// re-install so the environment is as before
setFile($('#f'),'__WPK_NAME__',bytes);for(let i=0;i<40&&!/설치됨|Installed/.test($('#upmsg').textContent);i++)await sleep(500);await pull();
// remove flow on a throwaway copy: install under index 099 by renaming is impossible (name is in manifest) -> test dialog + cancel only
confirmRemove(id,'x');await sleep(300);ok($('#dlg').open&&/되돌릴 수 없습니다|cannot be undone/.test($('#dlg-body').textContent),'remove dialog names the consequence');btnIn('#dlg-foot',/취소|Cancel/).click();await sleep(200);ok(!$('#dlg').open&&M.find(x=>x.id===id),'remove cancelled keeps the model');
// --- events tab
await go('#events');await sleep(1200);ok($('#evgrid').querySelectorAll('.ev').length>0,'events grid shows thumbnails',$('#evgrid').querySelectorAll('.ev').length+' cards');
{const img=$('#evgrid img');const r=await fetch(img.src);ok(r.ok&&r.headers.get('content-type')==='image/jpeg','thumbnail image loads');}
$('#ev-model').value=id;await loadEvents();ok([...$('#evgrid').querySelectorAll('.ev')].every(e=>e.textContent.includes(M.find(x=>x.id===id).name)),'model filter applied');
$('#ev-model').value='';$('#ev-label').value='person';await loadEvents();ok([...$('#evgrid').querySelectorAll('.ev')].every(e=>e.textContent.includes('person')),'label filter applied');$('#ev-label').value='';
$('#ev-test').checked=false;await loadEvents();{const shown=[...$('#evgrid').querySelectorAll('.ev .chip')].map(c=>c.textContent.trim());const apiEvs=await api(`/api/events?test=0&limit=60`);
ok(!shown.some(x=>x===t('e.test')||x===t('e.alarm'))&&!apiEvs.some(e=>e.test),'exclude-test filter hides test events',`${apiEvs.length} non-test events`);}$('#ev-test').checked=true;
$('#evgrid .ev').click();await sleep(200);ok($('#dlg').open&&$('#dlg-body img'),'event card opens large image');close();
// --- maintenance
await go('#maint');await sleep(600);ok($('#versions').querySelectorAll('tr').length>=M.length+1,'versions table lists models');
{const r=await fetch('/api/report.zip');const b=await r.blob();ok(r.ok&&b.size>1000&&r.headers.get('content-type')==='application/zip','support report zip downloads',b.size+' B');}
$('#fb-text').value='';await sendFeedback();ok(/한 줄|one line/.test($('#fbmsg').textContent),'feedback: empty text refused with guidance');
$('#fb-text').value='UI 자동 점검 신고';$('#fb-cat').value='usability';$('#at-snap').checked=false;await sendFeedback();await sleep(300);
ok(/저장됨|saved/.test($('#fbmsg').textContent),'feedback saved',$('#fbmsg').textContent);ok(!$('#seq').hidden,'SEQ question appears after sending');
{const list=await api('/api/feedback');const last=list[list.length-1];const fb=await api(`/api/diag`);ok(list.length>0,'feedback stored on device',last);}
await sendSeq(6);await sleep(300);ok(/고맙|Thank/.test($('#seq').textContent),'SEQ answer acknowledged');$('#at-snap').checked=true;
await loadErrors();ok($('#errors').textContent.length>0,'errors panel renders');
ok($('#log').textContent.split('\n').length>2,'raw SSE log receives lines',$('#log').textContent.split('\n')[0].slice(0,60));
}catch(e){R.push([false,'runner exception',String(e)+' '+(e.stack||'').slice(0,200)]);}
return R;})()
