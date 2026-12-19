// Functional checks of every control on the core admin page (Live, Models, Report), through the real handlers, verified via the API.
(async()=>{const R=[];const ok=(c,n,d='')=>R.push([!!c,n,String(d).slice(0,120)]);const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const api=async(p)=>(await fetch(p)).json();const go=async h=>{location.hash=h;await sleep(400);};const vis=id=>document.getElementById('s-'+id).classList.contains('active');
const btnIn=(sel,re)=>[...document.querySelectorAll(sel+' button')].find(b=>re.test(b.textContent));
const b64=atob('__WPK_B64__');const bytes=new Uint8Array(b64.length);for(let i=0;i<b64.length;i++)bytes[i]=b64.charCodeAt(i);
const setFile=(input,name,data)=>{const dt=new DataTransfer();dt.items.add(new File([data],name));input.files=dt.files;input.dispatchEvent(new Event('change'));};
const upload=async()=>{$('#upmsg').textContent='';setFile($('#f'),'__WPK_NAME__',bytes);for(let i=0;i<40&&!/Installed/.test($('#upmsg').textContent);i++)await sleep(500);await pull();};
try{
// header & tabs
for(const h of ['live','models']){await go('#'+h);ok(vis(h),`tab ${h} shows its section`);}
ok(document.querySelector('nav a.tab[aria-current]').getAttribute('href')==='#models','active tab is marked (aria-current)');
ok(/OK|Problem/.test($('#healthchip').textContent),'health chip shows a word, not only colour',$('#healthchip').textContent);
ok($('#tabs').textContent.includes('Models')&&document.documentElement.lang==='en','page is in English, lang attribute set');
// live
await go('#live');ok($('#stream').src.includes('/stream.mjpg'),'live stream starts when tab opens',$('#stream').src);
{const r=await fetch('/snapshot.jpg');ok(r.ok&&r.headers.get('content-type')==='image/jpeg','snapshot endpoint returns a jpeg');}
await go('#models');ok(!$('#stream').getAttribute('src'),'stream released when leaving live tab');
// models: upload
setFile($('#f'),'bad name.wpk',new Blob([1]));await sleep(300);ok(/rule/.test($('#upmsg').textContent),'upload: bad file name rejected before upload',$('#upmsg').textContent);
await upload();ok(/Installed/.test($('#upmsg').textContent),'upload: real package installs through the file input',$('#upmsg').textContent);
const id='__WPK_NAME__'.replace('.wpk','');let m=M.find(x=>x.id===id);ok(m,'uploaded model listed');
if(m&&m.state!=='running'){await act(id,'start');await sleep(1500);await pull();m=M.find(x=>x.id===id);}
await upload();m=M.find(x=>x.id===id);ok(m?.has_prev,'previous version kept after re-install (has_prev)');ok(m?.state==='running','re-install keeps a running model running',m?.state);
ok(document.querySelector(`#m-${CSS.escape(id)} .stats`).children.length===3,'model card shows three stat tiles');
ok(/Running/.test(document.querySelector(`#m-${CSS.escape(id)} .state`).textContent),'state shown as a word on the card');
await sleep(2500);await pull();m=M.find(x=>x.id===id);ok(m.stats.frames>0,'running model processes frames',m.stats.frames);
ok($('#legend').textContent.includes(m.name),'live legend lists the running model');
// stop / start
await act(id,'stop');await sleep(600);await pull();m=M.find(x=>x.id===id);ok(m.state==='installed','stop button stops the model',m.state);
ok(btnIn(`#m-${CSS.escape(id)}`,/Start/),'card offers Start when stopped');
await act(id,'start');await sleep(1500);await pull();m=M.find(x=>x.id===id);ok(m.state==='running','start button runs it again',m.state);
// remove dialog
confirmRemove(id,m.name);await sleep(300);ok($('#dlg').open&&/cannot be undone/.test($('#dlg-body').textContent),'remove dialog names the consequence');btnIn('#dlg-foot',/Cancel/).click();await sleep(200);ok(!$('#dlg').open&&M.find(x=>x.id===id),'remove cancelled keeps the model');
// banner
ok($('#banner').hidden===!$('#alerts').children.length,'banner visible only when something needs action',$('#alerts').children.length+' items');
// report
openReport();await sleep(300);ok($('#dlg').open&&$('#fb-text'),'report dialog opens from the header button');
btnIn('#dlg-foot',/Send/).click();await sleep(300);ok(/one line/.test($('#fbmsg').textContent),'report: empty text refused with guidance');
$('#fb-text').value='automatic UI check report';$('#fb-cat').value='other';btnIn('#dlg-foot',/Send/).click();for(let i=0;i<20&&!/saved/.test($('#fbmsg').textContent);i++)await sleep(300);
ok(/saved/.test($('#fbmsg').textContent),'report saved with snapshot and state',$('#fbmsg').textContent);
{const r=await fetch($('#dlg-body a').href);const b=await r.blob();ok(r.ok&&b.size>1000&&r.headers.get('content-type')==='application/zip','support report zip downloads from the dialog',b.size+' B');}
close();
}catch(e){R.push([false,'runner exception',String(e)+' '+(e.stack||'').slice(0,200)]);}
return R;})()
