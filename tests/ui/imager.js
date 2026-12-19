// Functional checks of the Imager page: make a file from a real model, see the verdict, send to a camera, error path.
(async()=>{const R=[];const ok=(c,n,d='')=>R.push([!!c,n,String(d).slice(0,140)]);const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const file=(b64,name)=>{const s=atob(b64);const a=new Uint8Array(s.length);for(let i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return new File([a],name);};
const setFile=(sel,f)=>{const dt=new DataTransfer();dt.items.add(f);$(sel).files=dt.files;};
const waitFor=async(fn,ms=120000)=>{const t=Date.now();while(Date.now()-t<ms){if(fn())return true;await sleep(500);}return false;};
try{
await sleep(800);
ok($('#target').options.length>=2,'camera targets listed',$('#target').options.length);
await waitFor(()=>CAMS.length>0||/No camera/.test($('#camsel').textContent),8000);
ok(CAMS.length>0&&$('#camsel').value===CAMS[0].url,'step 2 lists LAN cameras and preselects the first',$('#camsel').options[0].textContent);
ok($('#target').value===CAMS[0].target,'target follows the chosen camera',$('#target').value);
$('#target').value='nt98566';tgtNote();ok(/Differs from/.test($('#tgtnote').textContent),'mismatch between camera and target is flagged');$('#target').value=CAMS[0].target;tgtNote();
ok(/\d+ calibration images|FP32/.test($('#calibnote').textContent),'calibration note shown',$('#calibnote').textContent);
$('#name').value='UiTest';$('#index').value='13';
await make();await sleep(300);ok(/onnx/.test($('#msg').textContent),'make without files is refused with guidance',$('#msg').textContent);
setFile('#onnx',file('__F0_B64__','__F0_NAME__'));setFile('#labels',file('__F1_B64__','__F1_NAME__'));
$('#name').value='bad name';await make();await sleep(300);ok(/letters and digits/.test($('#msg').textContent),'bad name refused before upload');
$('#name').value='UiTest';await make();
ok($('#make').disabled&&$('#prog').style.display!=='none','progress shown while compiling',$('#stage').textContent);
ok(await waitFor(()=>$('#result').style.display==='block'&&!$('#make').disabled),'compile finishes');
ok(/Package created/.test($('#vtitle').textContent),'result says the file is made',$('#vtitle').textContent);
ok($('#vbox').classList.contains('PASS')||$('#vbox').classList.contains('WARN'),'verdict PASS/WARN for the real model',$('#vbox').className+' '+$('#vreason').textContent);
ok(/013_UiTest_1_640x384\.wpk/.test($('#vfile').textContent),'file path shown with the slot name',$('#vfile').textContent);
ok($('#tiles').children.length===4&&/test only|unsigned/.test($('#tiles').children[0].textContent),'four tiles, first says unsigned/test-only before a licence',$('#tiles').children[0].textContent);
ok(/Unsigned/.test($('#licnote').textContent),'licence row says unsigned');
// install a licence through the page, remake: the package is signed
setFile('#licfile',new File(['demo s-demo-secret-change-me\n'],'license.txt'));await uploadLicense();await sleep(300);
ok(/Licence saved: demo/.test($('#licmsg').textContent)&&/Signed: demo/.test($('#licnote').textContent),'licence file accepted and shown',$('#licmsg').textContent);
setFile('#licfile',new File(['bad'],'license.txt'));await uploadLicense();await sleep(300);ok(/format/.test($('#licmsg').textContent),'malformed licence refused with the expected format');
$('#name').value='UiSigned';$('#index').value='18';await make();ok(await waitFor(()=>$('#result').style.display==='block'&&!$('#make').disabled),'signed compile finishes');
ok(/demo/.test($('#tiles').children[0].textContent),'first tile shows the signing key id',$('#tiles').children[0].textContent);
$('#name').value='UiTest';$('#index').value='13';await make();await waitFor(()=>$('#result').style.display==='block'&&!$('#make').disabled);
ok($('#joblink a')&&$('#joblink a').href.includes('/jobs/'),'link to the detailed job record');
ok(document.querySelectorAll('#steps li').length===4&&[...document.querySelectorAll('#steps li')].every(li=>li.classList.contains('ok')),'four steps all ticked after success',[...document.querySelectorAll('#steps li')].map(li=>li.className).join(','));
ok(/opset/.test($('#steps li .d').textContent),'step detail shows model facts',$('#steps li .d').textContent);
ok(/--name UiTest --index 13/.test($('#cmd').textContent)&&/__F0_NAME__/.test($('#cmd').textContent),'equivalent command line shown with the real file names',$('#cmd').textContent);
{const r=await fetch($('#joblink a[href*=bundle]').href);const b=await r.blob();ok(r.ok&&r.headers.get('content-type')==='application/zip'&&b.size>300,'support bundle zip downloads',b.size+' B');}
// next: send to the PC camera
toggle('sendbox');await loadCams();ok([...$('#cams').options].some(o=>/:8080/.test(o.value)),'LAN discovery lists the local camera',$('#cams').options[0].textContent);$('#camurl').value=$('#cams').value||'localhost:8080';await send();await waitFor(()=>/processing|running|Failed|error|reach/.test($('#sendmsg').textContent),60000);
ok(/processing 013_UiTest_1_640x384: \d+ frames/.test($('#sendmsg').textContent),'send to camera installs, starts and confirms frames processed',$('#sendmsg').textContent);
{const r=await fetch($('#respfile').href);const t=await r.text();ok(r.ok&&/\[model\]/.test(t)&&/name = UiTest/.test(t)&&/\[camera\]/.test(t),'response .ini downloads with model and camera sections',t.split('\n').slice(0,3).join(' | '));}
// cards
toggle('cardbox');await loadCards();ok($('#cards').options.length>=1,'card list rendered (may be empty on CI)',$('#cards').options[0].textContent);
// error path: garbage model
setFile('#onnx',new File([new Uint8Array([1,2,3,4])],'junk.onnx'));$('#name').value='Junk';await make();
ok(await waitFor(()=>$('#vbox').classList.contains('ERR'),60000),'garbage model ends in an error card');
ok(/ONNX/.test($('#vtitle').textContent)&&/Export/.test($('#vreason').textContent),'error card says what and how to fix',$('#vtitle').textContent+' / '+$('#vreason').textContent);
ok(document.querySelector('.next').style.display==='none','no next-step buttons after a failure');
ok($('#steps li.bad')&&$('#steps li.bad').textContent.includes('ONNX'),'failed step marked in the checklist',$('#steps li.bad')&&$('#steps li.bad').textContent);
ok($('#joblink a[href*=bundle]'),'support bundle offered on failure too');
}catch(e){R.push([false,'runner exception',String(e)+' '+(e.stack||'').slice(0,200)]);}
return R;})()
