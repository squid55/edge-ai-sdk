// Functional checks of the Imager page: make a file from a real model, see the verdict, send to a camera, error path.
(async()=>{const R=[];const ok=(c,n,d='')=>R.push([!!c,n,String(d).slice(0,140)]);const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const file=(b64,name)=>{const s=atob(b64);const a=new Uint8Array(s.length);for(let i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return new File([a],name);};
const setFile=(sel,f)=>{const dt=new DataTransfer();dt.items.add(f);$(sel).files=dt.files;};
const waitFor=async(fn,ms=120000)=>{const t=Date.now();while(Date.now()-t<ms){if(fn())return true;await sleep(500);}return false;};
try{
await sleep(800);
ok($('#target').options.length>=2,'camera targets listed',$('#target').options.length);
ok(/보정 이미지 \d+장|FP32/.test($('#calibnote').textContent),'calibration note shown',$('#calibnote').textContent);
$('#name').value='UiTest';$('#index').value='13';
await make();await sleep(300);ok(/onnx/.test($('#msg').textContent),'make without files is refused with guidance',$('#msg').textContent);
setFile('#onnx',file('__F0_B64__','__F0_NAME__'));setFile('#labels',file('__F1_B64__','__F1_NAME__'));
$('#name').value='bad name';await make();await sleep(300);ok(/영문/.test($('#msg').textContent),'bad name refused before upload');
$('#name').value='UiTest';await make();
ok($('#make').disabled&&$('#prog').style.display!=='none','progress shown while compiling',$('#stage').textContent);
ok(await waitFor(()=>$('#result').style.display==='block'&&!$('#make').disabled),'compile finishes');
ok(/파일이 만들어졌습니다/.test($('#vtitle').textContent),'result says the file is made',$('#vtitle').textContent);
ok($('#vbox').classList.contains('PASS')||$('#vbox').classList.contains('WARN'),'verdict PASS/WARN for the real model',$('#vbox').className+' '+$('#vreason').textContent);
ok(/013_UiTest_1_640x384\.wpk/.test($('#vfile').textContent),'file path shown with the slot name',$('#vfile').textContent);
ok($('#tiles').children.length===3,'three tiles: precision, match rate, speed');
ok($('#joblink a')&&$('#joblink a').href.includes('/jobs/'),'link to the detailed job record');
// next: send to the PC camera
toggle('sendbox');await loadCams();ok([...$('#cams').options].some(o=>/:8080/.test(o.value)),'LAN discovery lists the local camera',$('#cams').options[0].textContent);$('#camurl').value=$('#cams').value||'localhost:8080';await send();await waitFor(()=>/실행 중|실패|연결/.test($('#sendmsg').textContent),60000);
ok(/실행 중: 013_UiTest_1_640x384/.test($('#sendmsg').textContent),'send to camera installs and starts',$('#sendmsg').textContent);
// cards
toggle('cardbox');await loadCards();ok($('#cards').options.length>=1,'card list rendered (may be empty on CI)',$('#cards').options[0].textContent);
// error path: garbage model
setFile('#onnx',new File([new Uint8Array([1,2,3,4])],'junk.onnx'));$('#name').value='Junk';await make();
ok(await waitFor(()=>$('#vbox').classList.contains('ERR'),60000),'garbage model ends in an error card');
ok(/ONNX/.test($('#vtitle').textContent)&&/다시 내보내|export/.test($('#vreason').textContent),'error card says what and how to fix',$('#vtitle').textContent+' / '+$('#vreason').textContent);
ok(document.querySelector('.next').style.display==='none','no next-step buttons after a failure');
}catch(e){R.push([false,'runner exception',String(e)+' '+(e.stack||'').slice(0,200)]);}
return R;})()
