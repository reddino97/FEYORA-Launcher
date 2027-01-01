"""La pagina di FEYORA Helper: telecomando, account, catture, backup, giochi e file per gli emulatori.

La apre il telefono dal QR. Sta in un solo documento, senza richieste esterne: font e
logo sono incorporati. server.py le passa lo stato e ne gestisce ogni richiesta.
"""
import base64
import functools
import html
import json
import os
import time
import urllib.parse

import paths
import rom_library
import themes
import translations

SECTIONS = ("remote", "accounts", "photos", "files")
FONTS = (("Sora", 700, "sora-latin-700-normal.woff2"),
         ("Manrope", 500, "manrope-latin-500-normal.woff2"),
         ("Manrope", 700, "manrope-latin-700-normal.woff2"))
ICONS = {
    "remote": '<path d="M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM3 15h18M12 15v6"/>',
    "accounts": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/>',
    "photos": '<path d="M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2zM3 16l5-5 5 5 3-3 5 5"/><circle cx="15.5" cy="8.5" r="1.5"/>',
    "files": '<path d="M6 2h8l5 5v13a2 2 0 0 1-2 2H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM14 2v6h5M12 18v-6M9 15l3-3 3 3"/>',
    "up": '<path d="M6 15l6-6 6 6"/>', "down": '<path d="M6 9l6 6 6-6"/>',
    "left": '<path d="M15 6l-6 6 6 6"/>', "right": '<path d="M9 6l6 6-6 6"/>',
}

STYLE = """
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
[hidden]{display:none!important}
:root{color-scheme:dark;--ink:#f2f7fa;--soft:#a9b8bf;--line:#ffffff1f;--card:#ffffff0d;--ok:#8be8a3;--warn:#ffd479;--bad:#ffb4ab}
body{margin:0;min-height:100vh;color:var(--ink);font:500 16px/1.5 Manrope,system-ui,sans-serif;
background:radial-gradient(90% 45% at 100% 0,color-mix(in srgb,var(--two) 22%,transparent),transparent),radial-gradient(80% 40% at 0 0,color-mix(in srgb,var(--one) 14%,transparent),transparent),#070c0f;background-attachment:fixed}
main{width:min(100%,680px);margin:auto;padding:max(16px,env(safe-area-inset-top)) 16px calc(28px + env(safe-area-inset-bottom))}
header{display:flex;align-items:center;gap:12px;margin-bottom:16px}
header img{width:44px;height:44px}
h1,h2,h3{font-family:Sora,system-ui,sans-serif;margin:0;line-height:1.25}
h1{font-size:1.2rem}h2{font-size:1.05rem}h3{font-size:.95rem}
p{margin:0;color:var(--soft)}small{display:block;color:var(--soft);font-size:.8rem;line-height:1.45}
header p{font-size:.85rem}
nav{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:4px;padding:4px;margin-bottom:16px;border-radius:18px;background:var(--card);border:1px solid var(--line)}
nav button{flex-direction:column;gap:2px;min-height:58px;padding:6px 0;border-radius:14px;background:none;color:var(--soft);font-size:.75rem}
nav button[aria-selected=true]{background:color-mix(in srgb,var(--one) 18%,transparent);color:var(--one)}
svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
section{display:grid;grid-template-columns:minmax(0,1fr);gap:12px}
.card{display:grid;gap:10px;padding:16px;border:1px solid var(--line);border-radius:20px;background:var(--card)}
.row{display:flex;align-items:center;justify-content:space-between;gap:10px}
.card p{font-size:.9rem}
.pill{flex:none;padding:3px 10px;border-radius:99px;background:#ffffff14;color:var(--soft);font-size:.75rem;font-weight:700}
.pill.ready{background:color-mix(in srgb,var(--ok) 18%,transparent);color:var(--ok)}
.pill.pending{background:color-mix(in srgb,var(--warn) 18%,transparent);color:var(--warn)}
button,a.button{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:48px;padding:10px 16px;border:0;border-radius:14px;background:#ffffff17;color:var(--ink);font:700 .95rem/1.2 Manrope,system-ui,sans-serif;text-decoration:none;cursor:pointer;touch-action:manipulation}
button:active,a.button:active{filter:brightness(1.3)}
button:disabled{opacity:.5}
.main,a.button.main{background:linear-gradient(115deg,var(--one),var(--two));color:var(--on)}
:focus-visible{outline:3px solid var(--one);outline-offset:2px}
form{display:grid;gap:10px}label{font-size:.85rem;font-weight:700}
input[type=text],input[type=password]{width:100%;min-height:48px;padding:10px 14px;border:1px solid var(--line);border-radius:14px;background:#0006;color:var(--ink);font:500 16px Manrope,system-ui,sans-serif}
details{border-top:1px solid var(--line);padding-top:10px}summary{cursor:pointer;color:var(--soft);font-size:.85rem;font-weight:700;min-height:28px}
details>*+*{margin-top:10px}
.notice{padding:12px 14px;margin-bottom:12px;border-radius:14px;border:1px solid var(--line);background:var(--card);color:var(--ink);font-size:.9rem}
.notice.ok{border-color:color-mix(in srgb,var(--ok) 50%,transparent);color:var(--ok)}
.notice.bad{border-color:color-mix(in srgb,var(--bad) 50%,transparent);color:var(--bad)}
#pad{height:min(32vh,300px);border-radius:20px;border:1px solid var(--line);background:linear-gradient(160deg,#ffffff14,#ffffff08);display:grid;place-items:center;text-align:center;color:var(--soft);font-size:.85rem;padding:20px;touch-action:none;user-select:none;-webkit-user-select:none}
#pad.on{border-color:var(--one)}
.keys{display:grid;gap:8px;grid-template-columns:repeat(3,1fr)}.two{display:grid;gap:8px;grid-template-columns:1fr 1fr}
.keys button{min-height:52px}.held{background:color-mix(in srgb,var(--one) 30%,transparent);color:var(--one)}
#write{grid-template-columns:1fr auto}#write button{width:auto}
progress{width:100%;height:6px;border:0;border-radius:9px;overflow:hidden;background:#ffffff1f;accent-color:var(--one)}
progress::-webkit-progress-bar{background:#ffffff1f}progress::-webkit-progress-value{background:var(--one)}progress::-moz-progress-bar{background:var(--one)}
.shots{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr))}
.shot{display:grid;grid-template-columns:minmax(0,1fr);align-content:start;gap:8px;padding:8px;border:1px solid var(--line);border-radius:20px;background:var(--card)}
.shot img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:13px;background:#0006}
.shot .row{padding:0 4px 4px 8px}.shot strong,.shot small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.shot .row>div{min-width:0}.shot a.button{flex:none;width:auto;min-height:44px}
select{width:100%;min-height:48px;padding:10px 14px;border:1px solid var(--line);border-radius:14px;background:#10181c;color:var(--ink);font:700 16px Manrope,system-ui,sans-serif}
#rom-list{display:grid;gap:12px}#rom-list:empty{display:none}
.rom{display:grid;gap:8px;padding:12px;border:1px solid var(--line);border-radius:14px;background:#0003}.rom strong{overflow-wrap:anywhere;font-size:.9rem}
.rom .ok{color:var(--ok)}.rom .bad{color:var(--bad)}.rom .warn{color:var(--warn)}
#home{margin-bottom:12px}
footer{margin-top:20px;display:grid;gap:10px;text-align:center}
@media (prefers-reduced-motion:no-preference){section{animation:in .22s ease-out}@keyframes in{from{opacity:0;transform:translateY(6px)}}}
"""

# La chiave del telefono sta dopo il # dell'indirizzo, cosi' resta anche nell'icona della schermata
# Home. Non si invia mai: si risponde a un numero con HMAC-SHA256, scritto qui perche' i browser
# offrono la loro crittografia solo alle pagine https.
LINK = r"""
const Link=(()=>{
const SAVED='feyora-helper', shape=/^#([\w-]{8,64})\.([\w-]{32,128})$/;
function read(){let value=shape.test(location.hash)?location.hash:'';
  try{if(value)localStorage.setItem(SAVED,value);else value=localStorage.getItem(SAVED)||''}catch(_){}
  return shape.test(value)?value:''}
let saved=read();
function sha256(bytes){
  const K=[],H=[];let prime=2;const root=(n,p)=>{const r=n**(1/p);return(r-Math.floor(r))*4294967296|0};
  while(K.length<64){let is=true;for(let i=2;i*i<=prime;i++)if(prime%i===0){is=false;break}if(is){if(H.length<8)H.push(root(prime,2));K.push(root(prime,3))}prime++}
  const size=bytes.length, data=new Uint8Array((size+72)>>6<<6), view=new DataView(data.buffer), turn=(x,n)=>x>>>n|x<<32-n;
  data.set(bytes);data[size]=128;view.setUint32(data.length-4,size*8);
  for(let at=0;at<data.length;at+=64){const w=[];
    for(let i=0;i<64;i++)w[i]=i<16?view.getInt32(at+i*4):(turn(w[i-2],17)^turn(w[i-2],19)^w[i-2]>>>10)+w[i-7]+(turn(w[i-15],7)^turn(w[i-15],18)^w[i-15]>>>3)+w[i-16]|0;
    let [a,b,c,d,e,f,g,h]=H;
    for(let i=0;i<64;i++){const one=h+(turn(e,6)^turn(e,11)^turn(e,25))+(e&f^~e&g)+K[i]+w[i]|0, two=(turn(a,2)^turn(a,13)^turn(a,22))+(a&b^a&c^b&c)|0;h=g;g=f;f=e;e=d+one|0;d=c;c=b;b=a;a=one+two|0}
    [a,b,c,d,e,f,g,h].forEach((value,i)=>H[i]=H[i]+value|0)}
  const out=new Uint8Array(32);H.forEach((value,i)=>new DataView(out.buffer).setInt32(i*4,value));return out}
function hmac(key,message){const encode=new TextEncoder(), block=new Uint8Array(64), bytes=encode.encode(key);block.set(bytes.length>64?sha256(bytes):bytes);
  const join=(first,second)=>{const all=new Uint8Array(first.length+second.length);all.set(first);all.set(second,first.length);return all};
  return [...sha256(join(block.map(x=>x^92),sha256(join(block.map(x=>x^54),encode.encode(message)))))].map(x=>x.toString(16).padStart(2,'0')).join('')}
async function post(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify(body||{})});
  if(response.status===403){const error=new Error('unknown');error.unknown=true;throw error}
  if(!response.ok)throw new Error('failed');return response.json()}
async function signed(path){const [,id,key]=shape.exec(saved), {nonce}=await post('/app/nonce');return post(path,{id,nonce,proof:hmac(key,nonce)})}
function drop(){saved='';try{localStorage.removeItem(SAVED)}catch(_){}history.replaceState(null,'','/')}
return{get saved(){return saved},hmac,drop,enter:()=>signed('/app/enter'),forget:()=>signed('/app/forget')}
})();
"""
DOOR = r"""
(()=>{
const show=name=>['wait','scan'].forEach(id=>document.getElementById(id).hidden=id!==name);
let tries=0;
async function knock(){
  if(!Link.saved)return show('scan');
  if(document.hidden)return setTimeout(knock,1000);
  try{const {token}=await Link.enter();location.replace('/connect/'+token+Link.saved)}
  catch(error){if(error.unknown){Link.drop();return show('scan')}
    if(++tries>1)document.getElementById('asleep').hidden=false;setTimeout(knock,2500)}}
knock()})();
"""
SCRIPT = r"""
(()=>{
const byId=id=>document.getElementById(id), {token,text,sections}=DATA;
let on=DATA.remote, held=false, queue=Promise.resolve(), alive=true;
function show(name){sections.forEach(item=>{byId('page-'+item).hidden=item!==name;byId('tab-'+item).setAttribute('aria-selected',item===name)});try{sessionStorage.setItem('section',JSON.stringify([token,name]))}catch(_){}}
sections.forEach(item=>byId('tab-'+item).addEventListener('click',()=>show(item)));
/* Rientrando si ritrova la scheda di prima; quella chiesta dal PC vince, la prima volta. */
let last=[];try{last=JSON.parse(sessionStorage.getItem('section'))||[]}catch(_){}
show(!DATA.forced&&sections.includes(last[1])&&(last[0]===token||!DATA.asked)?last[1]:DATA.section);
function over(){if(!alive)return;alive=false;on=false;if(Link.saved){location.replace('/?'+Date.now()+Link.saved);return}   // un indirizzo diverso, o il browser non ricarica
  byId('app').hidden=true;byId('over').hidden=false}
if(Link.saved)history.replaceState(null,'','/'+Link.saved);
/* Il nome del PC resta giusto anche quando il suo indirizzo cambia: se il telefono lo capisce, si usa quello. */
async function settle(){
  if(!Link.saved)return;
  try{await Link.enter()}catch(error){if(error.unknown)Link.drop();return}
  if(DATA.local&&!DATA.forced&&location.origin!==DATA.local){
    const stop=new AbortController(), timer=setTimeout(()=>stop.abort(),2500);
    try{const {id}=await (await fetch(DATA.local+'/ping',{cache:'no-store',signal:stop.signal})).json();
      if(id===DATA.install&&!on&&!sending&&alive){location.replace(DATA.local+'/connect/'+token+Link.saved);return}}catch(_){}finally{clearTimeout(timer)}}
  let hidden=navigator.standalone||matchMedia('(display-mode: standalone)').matches;
  try{hidden=hidden||localStorage.getItem('feyora-home')}catch(_){}
  byId('home-'+(/iPhone|iPad|Macintosh/.test(navigator.userAgent)?'ios':'other')).hidden=false;
  byId('home').hidden=!!hidden}
byId('home-done').addEventListener('click',()=>{byId('home').hidden=true;try{localStorage.setItem('feyora-home','1')}catch(_){}});
let missed=0, beat=0;
async function pulse(){clearTimeout(beat);if(!alive)return;
  if(!document.hidden){
    try{const response=await fetch('/session/check/'+token,{cache:'no-store'});missed=0;if(response.status===404&&!sending)return over()}catch(_){missed++}
    byId('away').hidden=missed<2}
  beat=setTimeout(pulse,missed?2500:5000)}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)pulse()});
async function ask(path,body){
  const response=await fetch(path+'/'+token,{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify(body||{})});
  const result=await response.json().catch(()=>({}));
  if(response.status===404)over();
  if(!response.ok)throw new Error(result.detail||text.failed);
  return result}
byId('end').addEventListener('click',async()=>{alive=false;on=false;clearTimeout(beat);
  if(Link.saved)await Link.forget().catch(()=>{});Link.drop();
  byId('app').hidden=true;byId('over').hidden=false;fetch('/session/end/'+token,{method:'POST'}).catch(()=>{})});

const pad=byId('pad');
if(pad){
  const state=byId('remote-state'), toggle=byId('remote-toggle'), hold=byId('remote-left-hold');
  function render(){byId('remote-controls').hidden=!on;byId('remote-help').hidden=on;toggle.textContent=on?text.disable:text.enable;toggle.classList.toggle('main',!on);state.textContent=on?text.on:text.off;state.classList.toggle('ready',on);hold.classList.toggle('held',held);hold.textContent=held?text.release:text.hold}
  function fail(error){byId('remote-error').textContent=error.message||text.failed;byId('remote-error').hidden=false}
  function send(event){queue=queue.then(()=>on&&alive&&ask('/remote/input',event)).then(()=>{byId('remote-error').hidden=true},fail);return queue}
  function click(button){send({type:'mouse_button',button,down:true});send({type:'mouse_button',button,down:false})}
  toggle.addEventListener('click',async()=>{toggle.disabled=true;try{await ask(on?'/remote/disable':'/remote/enable');on=!on;held=false;byId('remote-error').hidden=true}catch(error){fail(error)}finally{toggle.disabled=false;render()}});
  let move=[0,0], scroll=0, timer=0, waiting=false;
  const fingers=new Map();let most=0, travelled=0, since=0;
  const cut=value=>Math.max(-120,Math.min(120,Math.trunc(value)));
  function flush(){timer=0;if(waiting)return plan();const dx=cut(move[0]),dy=cut(move[1]);if(dx||dy){move=[move[0]-dx,move[1]-dy];waiting=true;send({type:'mouse_move',dx,dy}).then(()=>{waiting=false;if(Math.abs(move[0])>=1||Math.abs(move[1])>=1)plan()})}}
  function plan(){if(!timer)timer=setTimeout(flush,28)}
  pad.addEventListener('pointerdown',event=>{event.preventDefault();if(!fingers.size){most=0;travelled=0;since=Date.now()}fingers.set(event.pointerId,[event.clientX,event.clientY]);most=Math.max(most,fingers.size);pad.classList.add('on');try{pad.setPointerCapture(event.pointerId)}catch(_){}});
  pad.addEventListener('pointermove',event=>{const last=fingers.get(event.pointerId);if(!last)return;event.preventDefault();const dx=event.clientX-last[0],dy=event.clientY-last[1];fingers.set(event.pointerId,[event.clientX,event.clientY]);travelled+=Math.abs(dx)+Math.abs(dy);
    if(most>1){scroll+=dy/fingers.size;while(Math.abs(scroll)>=26){send({type:'wheel',delta:scroll>0?120:-120});scroll-=scroll>0?26:-26}}
    else if(travelled>4){const speed=1.4+Math.min(1.6,Math.hypot(dx,dy)/14);move[0]+=dx*speed;move[1]+=dy*speed;plan()}});
  function lift(event,tap){if(!fingers.delete(event.pointerId)||fingers.size)return;pad.classList.remove('on');scroll=0;if(tap&&travelled<10&&Date.now()-since<400)click(most>1?'right':'left')}
  pad.addEventListener('pointerup',event=>lift(event,true));pad.addEventListener('pointercancel',event=>lift(event,false));
  pad.addEventListener('contextmenu',event=>event.preventDefault());
  hold.addEventListener('click',()=>{held=!held;send({type:'mouse_button',button:'left',down:held});render()});
  byId('remote-right').addEventListener('click',()=>click('right'));
  document.querySelectorAll('[data-key]').forEach(button=>button.addEventListener('click',()=>send({type:'key',key:button.dataset.key})));
  byId('write').addEventListener('submit',event=>{event.preventDefault();const field=byId('remote-text');if(field.value){send({type:'type_text',text:field.value});field.value=''}});
  render();
}

const restore=byId('restore');
restore.addEventListener('click',()=>byId('restore-file').click());
byId('restore-file').addEventListener('change',async event=>{const file=event.target.files[0], result=byId('restore-result');if(!file)return;
  const say=(message,kind)=>{result.hidden=false;result.textContent=message;result.className='notice '+kind};
  restore.disabled=true;result.hidden=true;
  try{const response=await fetch('/backup/restore/'+token,{method:'POST',headers:{'Content-Type':'application/octet-stream'},cache:'no-store',body:file});
    const answer=await response.json().catch(()=>({}));
    if(response.status===404)over();else say(response.ok?answer.message:answer.detail||text.failed,response.ok?'ok':'bad')}
  catch(_){say(text.failed,'bad')}finally{restore.disabled=false;event.target.value=''}});

/* Giochi: si riconosce la console dall'inizio del file, poi si invia; uno alla volta. */
const rom=byId('rom'), romFile=byId('rom-file');let romQueue=Promise.resolve(), sending=0;
const isIndex=file=>/\.(cue|gdi|m3u)$/i.test(file.name);
addEventListener('beforeunload',event=>{if(sending&&alive)event.preventDefault()});
rom.addEventListener('click',()=>romFile.click());
romFile.addEventListener('change',async()=>{const files=[...romFile.files];romFile.value='';
  for(const set of await romSets(files)){const card=romCard(set[0].name);sending++;
    romQueue=romQueue.then(()=>alive&&sendSet(set,card)).catch(error=>card.say(error.message||text.failed,'bad')).finally(()=>{sending--;card.idle()})}});
async function romSets(files){   // un .cue e i file che elenca sono un gioco solo
  const leader=new Map();
  for(const index of files.filter(isIndex)){
    const content=await index.slice(0,65536).text().catch(()=>'');
    const names=new Set([...content.matchAll(/"([^"]+)"|(\S+)/g)].map(found=>found[1]||found[2]).concat(content.split(/\r?\n/).map(line=>line.trim())));
    files.forEach(file=>{if(file!==index&&names.has(file.name))leader.set(file,index)})}
  const sets=new Map();
  files.forEach(file=>{let first=file;for(let step=0;leader.has(first)&&step<9;step++)first=leader.get(first);sets.set(first,[...(sets.get(first)||[]),file])});
  return [...sets].map(([first,all])=>[first,...all.filter(file=>file!==first)])}
function romCard(name){
  const card=document.createElement('div'), title=document.createElement('strong'), state=document.createElement('small'), bar=document.createElement('progress'), stop=document.createElement('button');
  card.className='rom';title.textContent=name;state.setAttribute('role','status');state.textContent=text.waiting;bar.max=1;bar.hidden=true;stop.type='button';stop.textContent=text.cancel;stop.hidden=true;
  card.append(title,state,bar,stop);byId('rom-list').prepend(card);
  return{node:card,bar,stop,say:(message,kind)=>{state.textContent=message;state.className=kind||''},idle:()=>{bar.hidden=true;stop.hidden=true}}}
async function romCheck(file,place){
  const response=await fetch('/rom/check/'+token+'?'+new URLSearchParams({filename:file.name,size:file.size,place}),{method:'POST',headers:{'Content-Type':'application/octet-stream'},cache:'no-store',body:place?null:file.slice(0,DATA.head)});
  const answer=await response.json().catch(()=>({}));
  if(response.status===404)over();
  if(!response.ok)throw new Error(answer.detail||text.failed);
  return answer}
function romChoose(card,choices){return new Promise(resolve=>{
  const select=document.createElement('select'), send=document.createElement('button');
  select.setAttribute('aria-label',text.which);select.append(new Option(text.which,''));choices.forEach(item=>select.append(new Option(item.label,item.id)));
  send.type='button';send.className='main';send.textContent=text.send;send.disabled=true;select.addEventListener('change',()=>send.disabled=!select.value);
  send.addEventListener('click',()=>{select.remove();send.remove();resolve(select.value)});
  card.say(text.unknown,'warn');card.node.append(select,send)})}
function romSend(file,place,card,done,total){return new Promise((resolve,reject)=>{
  const request=new XMLHttpRequest();card.bar.hidden=false;card.stop.hidden=false;card.stop.onclick=()=>request.abort();
  request.open('POST','/rom/upload/'+token+'?'+new URLSearchParams({filename:file.name,size:file.size,place}));
  request.setRequestHeader('Content-Type','application/octet-stream');
  request.upload.onprogress=event=>{const part=(done+Math.min(event.loaded,file.size))/total;card.bar.value=part;card.say(part<1?text.sending+' '+Math.floor(part*100)+'%':text.saving)};
  request.onabort=()=>reject(new Error(text.cancelled));request.onerror=()=>reject(new Error(text.failed));
  request.onload=()=>{let answer={};try{answer=JSON.parse(request.responseText)}catch(_){}
    if(request.status===404)over();
    if(request.status===200)resolve(answer);else reject(new Error(answer.detail||text.failed))};
  request.send(file)})}
async function sendSet(files,card){
  card.say(text.checking);let place='', choices=[];
  for(const file of files){const answer=await romCheck(file,'');place=answer.place;if(!choices.length)choices=answer.choices;if(place)break}
  if(!place)place=await romChoose(card,choices);
  const left=[], total=files.reduce((sum,file)=>sum+file.size,0);let done=0, last=null;
  for(const file of files.slice(1).concat(files[0])){if((await romCheck(file,place)).exists)done+=file.size;else left.push(file)}
  for(const file of left){last=await romSend(file,place,card,done,total);done+=file.size}
  if(last)card.say(last.message,last.complete?'ok':'warn');else card.say(text.there,'ok')}

function status(kind,data){const pill=document.querySelector('[data-file-state="'+kind+'"]');if(!pill)return;pill.textContent=text.states[data.state];pill.classList.toggle('ready',data.state==='ready');pill.classList.toggle('pending',data.state==='received'||data.state==='manual');document.querySelector('[data-file-detail="'+kind+'"]').textContent=data.detail}
document.querySelectorAll('[data-file]').forEach(input=>{
  const kind=input.dataset.file, button=document.querySelector('[data-send="'+kind+'"]'), bar=document.querySelector('[data-bar="'+kind+'"]'), result=document.querySelector('[data-result="'+kind+'"]');
  const say=(message,kindOf)=>{result.hidden=false;result.textContent=message;result.className='notice '+kindOf};
  button.addEventListener('click',()=>input.click());
  input.addEventListener('change',()=>{const file=input.files[0];if(!file)return;input.value='';
    if(!input.dataset.ext.split(',').some(ext=>file.name.toLowerCase().endsWith(ext)))return say(text.wrong+' '+input.dataset.ext.replaceAll(',',', '),'bad');
    if(file.size>Number(input.dataset.limit))return say(text.big,'bad');
    const request=new XMLHttpRequest();button.disabled=true;bar.hidden=false;bar.value=0;result.hidden=true;
    request.open('POST','/emu/upload/'+token+'?'+new URLSearchParams({kind,filename:file.name}));
    request.setRequestHeader('Content-Type','application/octet-stream');
    request.upload.onprogress=event=>{if(event.lengthComputable)bar.value=event.loaded/event.total};
    request.onloadend=()=>{button.disabled=false;bar.hidden=true;let answer={};try{answer=JSON.parse(request.responseText)}catch(_){}
      if(request.status===200){say(answer.message,'ok');Object.entries(answer.statuses||{}).forEach(([name,data])=>status(name,data))}
      else if(request.status===404)over();else say(answer.detail||text.failed,'bad')};
    request.send(file)})});
settle();pulse();
})();
"""


def _inline(path, kind):
    try:
        with open(os.path.join(paths.STATIC_DIR, path), "rb") as file:
            return f"data:{kind};base64,{base64.b64encode(file.read()).decode()}"
    except OSError:
        return ""


@functools.lru_cache(maxsize=1)
def _assets():
    faces = "".join(
        f"@font-face{{font-family:{family};font-weight:{weight};font-display:swap;"
        f"src:url({_inline('fonts/' + name, 'font/woff2')})}}" for family, weight, name in FONTS)
    return faces, _inline("logo-96.png", "image/png")


def _svg(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{ICONS[name]}</svg>'


def _document(language, accent, body):
    one, two, on = themes.colors(accent)
    faces, _logo = _assets()
    return (f'<!doctype html><html lang="{translations.language(language)}"><head>'
            '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,'
            'viewport-fit=cover"><meta name="theme-color" content="#070c0f"><title>FEYORA Helper</title>'
            '<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
            '<meta name="apple-mobile-web-app-title" content="FEYORA"><meta name="apple-mobile-web-app-status-bar-style" content="black">'
            '<link rel="icon" sizes="192x192" href="/icon.png"><link rel="apple-touch-icon" href="/icon.png">'
            f"<style>{faces}:root{{--one:{one};--two:{two};--on:{on}}}{STYLE}</style></head>"
            f"<body><main>{body}</main></body></html>")


def _header(subtitle):
    logo = _assets()[1]
    image = f'<img src="{logo}" alt="">' if logo else ""
    return f"<header>{image}<div><h1>FEYORA Helper</h1><p>{subtitle}</p></div></header>"


def _expired(tr):
    return (f'<div class="card"><h2>{tr("Sessione terminata", "Session ended")}</h2><p>'
            + tr("Per continuare apri FEYORA Helper sul PC e scansiona il nuovo QR.",
                 "To continue, open FEYORA Helper on the PC and scan the new QR code.") + "</p></div>")


def _translator(language):
    """language: il codice della lingua o l'Accept-Language del telefono."""
    return translations.translator(translations.language(language))


def expired(language="it", accent=None):
    tr = _translator(language)
    return _document(language, accent, _header(tr("Il telefono per FEYORA", "Your phone for FEYORA"))
                     + _expired(tr))


def door(language="it", accent=None):
    """L'indirizzo che resta sul telefono: rientra da solo, o dice di scansionare il QR."""
    tr = _translator(language)
    return _document(language, accent, _header(tr("Il telefono per FEYORA", "Your phone for FEYORA")) + f'''
<div id="wait" class="card" role="status"><h2>{tr("Mi collego a FEYORA…", "Connecting to FEYORA…")}</h2><p id="asleep" hidden>{_asleep(tr)}</p></div>
<div id="scan" class="card" hidden><h2>{tr("Collega questo telefono", "Connect this phone")}</h2><p>{tr("Apri FEYORA Helper sul PC e scansiona il QR. Serve una volta sola.", "Open FEYORA Helper on the PC and scan the QR code. You only need to do it once.")}</p></div>
<script>{LINK}{DOOR}</script>''')


def _asleep(tr):
    return tr("FEYORA non risponde: appena si riapre sul PC, mi ricollego da solo.",
              "FEYORA is not answering: as soon as it opens on the PC, I will reconnect by myself.")


def _home(tr):
    return f'''<div id="home" class="card" hidden><h2>{tr("Tieni FEYORA a portata di mano", "Keep FEYORA at hand")}</h2>
<p id="home-ios" hidden>{tr("Tocca Condividi, poi «Aggiungi alla schermata Home»: si apre come un’app.", "Tap Share, then “Add to Home Screen”: it opens like an app.")}</p>
<p id="home-other" hidden>{tr("Apri il menu del browser, poi «Aggiungi a schermata Home»: avrai la sua icona fra le app.", "Open the browser menu, then “Add to Home screen”: you will find its icon among your apps.")}</p>
<button id="home-done" type="button">{tr("Ho capito", "Got it")}</button></div>'''


def _remote(tr, available):
    if not available:
        return ('<div class="card"><h2>' + tr("Telecomando PC", "PC remote control") + "</h2><p>" + tr(
            "Funziona quando FEYORA è aperto con il suo overlay. Accendilo in Impostazioni → HUD.",
            "It works while FEYORA is open with its overlay. Turn it on in Settings → HUD.")
            + "</p></div>")
    arrows = "".join(
        f'<button type="button" data-key="{key}" aria-label="{label}">{content}</button>' if key else "<span></span>"
        for key, label, content in (
            ("ESC", tr("Indietro", "Back"), tr("Indietro", "Back")),
            ("UP", tr("Su", "Up"), _svg("up")),
            ("BACKSPACE", tr("Cancella", "Delete"), tr("Cancella", "Delete")),
            ("LEFT", tr("Sinistra", "Left"), _svg("left")), ("ENTER", "OK", "OK"),
            ("RIGHT", tr("Destra", "Right"), _svg("right")),
            ("TAB", "Tab", "Tab"), ("DOWN", tr("Giù", "Down"), _svg("down")),
            ("SPACE", tr("Spazio", "Space"), tr("Spazio", "Space"))))
    return f'''<div class="card"><div class="row"><h2>{tr("Telecomando PC", "PC remote control")}</h2><span id="remote-state" class="pill"></span></div>
<p id="remote-help">{tr("Il telefono diventa mouse, frecce e tastiera. Usalo solo su una rete fidata.", "Your phone becomes a mouse, arrows and keyboard. Use it only on a trusted network.")}</p>
<button id="remote-toggle" type="button">{tr("Attiva telecomando", "Turn on remote control")}</button>
<p id="remote-error" class="notice bad" role="status" hidden></p></div>
<div id="remote-controls" class="card" hidden>
<div id="pad" role="application" aria-label="Touchpad">{tr("Trascina per muovere il puntatore, tocca per fare clic. Con due dita scorri, o fai clic destro con un tocco.", "Drag to move the pointer, tap to click. Use two fingers to scroll, or tap with both to right-click.")}</div>
<div class="two"><button type="button" id="remote-left-hold"></button><button type="button" id="remote-right">{tr("Clic destro", "Right click")}</button></div>
<form id="write"><input id="remote-text" type="text" autocomplete="off" autocapitalize="off" maxlength="256" aria-label="{tr("Testo da scrivere sul PC", "Text to type on the PC")}" placeholder="{tr("Scrivi sul PC…", "Type on the PC…")}"><button class="main" type="submit">{tr("Invia", "Send")}</button></form>
<div class="keys">{arrows}</div></div>'''


def _photos(tr, token, photos):
    if not photos:
        return (f'<div class="card"><h2>{tr("Nessuna cattura", "No screenshots yet")}</h2><p>' + tr(
            "Mentre giochi apri l’overlay e scegli Cattura: le immagini arrivano qui.",
            "While playing, open the overlay and choose Capture: your images appear here.")
            + "</p></div>")
    cards = []
    for item in photos:
        address = html.escape(f"/photo/{urllib.parse.quote(item['name'], safe='')}/{token}")
        game = html.escape(item["game"])
        taken = time.strftime(tr("%d/%m/%Y, %H:%M", "%Y-%m-%d, %H:%M"), time.localtime(item["taken"]))
        cards.append(f'''<article class="shot"><a href="{address}" target="_blank" rel="noopener"><img src="{address}?small=1" loading="lazy" alt="{game}"></a>
<div class="row"><div><strong>{game}</strong><small>{taken}</small></div><a class="button" href="{address}?download=1" download="{html.escape(item["name"])}">{tr("Scarica", "Download")}</a></div></article>''')
    return f'<div class="shots">{"".join(cards)}</div>'


def _backup(tr, token):
    return f'''<div class="card"><h2>{tr("Backup di FEYORA", "FEYORA backup")}</h2>
<p>{tr("Impostazioni, preferiti, giochi nascosti, ore di gioco e chiavi di SteamGridDB e IsThereAnyDeal. Gli accessi a Steam ed Epic non sono compresi.", "Settings, favourites, hidden games, playtime and your SteamGridDB and IsThereAnyDeal keys. Steam and Epic sign-ins are not included.")}</p>
<a class="button main" href="/backup/{token}" download>{tr("Salva il backup sul telefono", "Save the backup to your phone")}</a>
<button id="restore" type="button">{tr("Ripristina da un file", "Restore from a file")}</button>
<input id="restore-file" type="file" accept=".json,application/json" aria-label="{tr("File di backup", "Backup file")}" hidden>
<p id="restore-result" role="status" hidden></p>
<small>{tr("Il file contiene le tue chiavi: non condividerlo e usa una rete fidata.", "The file contains your keys: do not share it, and use a trusted network.")}</small></div>'''


def _files(tr, files, statuses, states):
    cards = "".join(f'''<div class="card"><div class="row"><h3>{html.escape(spec["label"])}</h3><span class="pill {"ready" if statuses[kind]["state"] == "ready" else "pending" if statuses[kind]["state"] in ("received", "manual") else ""}" data-file-state="{kind}">{states[statuses[kind]["state"]]}</span></div>
<p data-file-detail="{kind}">{html.escape(statuses[kind]["detail"])}</p>
<input type="file" data-file="{kind}" data-ext="{",".join(sorted(spec["ext"]))}" data-limit="{spec["limit"]}" aria-label="{html.escape(spec["label"])}" hidden>
<progress data-bar="{kind}" max="1" value="0" hidden></progress><p data-result="{kind}" role="status" hidden></p>
<button type="button" data-send="{kind}">{tr("Scegli e invia", "Choose and send")}</button></div>'''
                    for kind, spec in files.items())
    return (f'<div class="card"><h2>{tr("File di sistema per gli emulatori", "Emulator system files")}</h2><p>'
            + tr("Invia i file che possiedi: FEYORA li mette dove l’emulatore li cerca. Non li scarica e non controlla se sono validi.",
                 "Send the files you own: FEYORA puts them where the emulator looks. It does not download them or check that they are valid.")
            + f"</p></div>{cards}")


def _games(tr):
    return f'''<div class="card"><h2>{tr("Giochi per gli emulatori", "Games for the emulators")}</h2>
<p>{tr("Invia i giochi che possiedi: FEYORA riconosce la console e li mette nella sua cartella, pronti in libreria. Se un gioco ha un file .cue, scegli insieme anche i .bin.", "Send the games you own: FEYORA recognises the console and puts them in its folder, ready in your library. If a game has a .cue file, choose its .bin files too.")}</p>
<input id="rom-file" type="file" multiple aria-label="{tr("Giochi da inviare", "Games to send")}" hidden>
<button id="rom" class="main" type="button">{tr("Scegli i giochi", "Choose games")}</button><div id="rom-list"></div>
<small>{tr("Durante l’invio tieni aperta questa pagina e lo schermo acceso.", "While sending, keep this page open and the screen on.")}</small></div>'''


def _account(name, state, pill, description, action=""):
    return (f'<article class="card"><div class="row"><h2>{name}</h2><span class="pill {state}">{pill}</span></div>'
            f"<p>{description}</p>{action}</article>")


def _steam(tr, token, state):
    link = (f'<a class="button{" main" if state != "local" else ""}" href="/login/{token}">'
            f'{tr("Accedi con Steam", "Sign in with Steam")}</a><small>'
            + tr("L’accesso avviene sul sito di Steam: FEYORA non vede la password né i codici Steam Guard.",
                 "You sign in on Steam’s website: FEYORA never sees your password or Steam Guard codes.") + "</small>")
    if state == "key":
        form = f'''<form method="post" action="/save-key/{token}" autocomplete="off"><p>{tr("1. Apri la pagina di Steam e crea la chiave. Come dominio va bene qualsiasi nome.", "1. Open the Steam page and create the key. Any name works as the domain.")}</p>
<a class="button" href="https://steamcommunity.com/dev/apikey" target="_blank" rel="noopener noreferrer">{tr("Apri la pagina di Steam", "Open the Steam page")}</a>
<label for="steam-api-key">{tr("2. Incolla qui la chiave Web API", "2. Paste the Web API key here")}</label>
<input id="steam-api-key" name="key" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" required minlength="32" maxlength="32" pattern="[a-fA-F0-9]{{32}}" placeholder="{tr("32 caratteri", "32 characters")}">
<button class="main" type="submit">{tr("Verifica e collega", "Verify and connect")}</button>
<small>{tr("La chiave viene inviata tramite HTTP sulla rete di casa e salvata solo sul PC: usa una rete fidata. Puoi revocarla dalla pagina di Steam.", "The key is sent over HTTP on your home network and saved only on the PC: use a trusted network. You can revoke it on the Steam page.")}</small></form>'''
        return _account("Steam", "pending", tr("Manca la chiave", "Key needed"),
                        tr("Accesso verificato. Resta solo la chiave Web API.",
                           "Sign-in verified. Only the Web API key is left."), form)
    if state == "linked":
        return _account("Steam", "ready", tr("Connesso a FEYORA", "Connected to FEYORA"),
                        tr("La libreria arriva dal tuo account.", "Your library comes from your account."))
    if state == "local":
        return _account("Steam", "ready", tr("Pronto", "Ready"),
                        tr("I giochi si leggono da Steam su questo PC: non serve accedere.",
                           "Games are read from Steam on this PC: no sign-in needed."),
                        f'<details><summary>{tr("Collega l’account (facoltativo)", "Connect the account (optional)")}</summary>'
                        f"<p>{tr('Aggiunge i giochi che Steam su questo PC non elenca.', 'Adds games that Steam on this PC does not list.')}</p>{link}</details>")
    return _account("Steam", "", tr("Non connesso", "Not connected"),
                    tr("Accedi a Steam sul PC, oppure collega qui l’account.",
                       "Sign in to Steam on the PC, or connect the account here."), link)


def _epic(tr, token, state, login_url):
    if login_url:
        action = f'''<p>{tr("1. Accedi sul sito di Epic.", "1. Sign in on Epic’s website.")}</p><a class="button main" href="{html.escape(login_url, quote=True)}" target="_blank" rel="noopener noreferrer">{tr("Apri Epic e accedi", "Open Epic and sign in")}</a>
<form method="post" action="/epic/submit/{token}"><label for="epic-callback">{tr("2. Copia qui il codice che Epic ti mostra", "2. Copy here the code Epic shows you")}</label>
<input id="epic-callback" name="callback" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" required maxlength="4096" placeholder="authorizationCode">
<button class="main" type="submit">{tr("Collega", "Connect")}</button>
<small>{tr("Va bene anche tutta la pagina copiata. Il codice vale una volta sola.", "Pasting the whole page works too. The code can be used only once.")}</small></form>'''
        return _account("Epic Games", "pending", tr("In corso", "In progress"),
                        tr("Bastano due passaggi.", "It takes two steps."), action)
    start = (f'<form method="post" action="/epic/start/{token}"><button class="{"" if state == "local" else "main"}" type="submit">'
             f'{tr("Collega Epic Games", "Connect Epic Games")}</button></form>')
    if state == "linked":
        return _account("Epic Games", "ready", tr("Connesso a FEYORA", "Connected to FEYORA"),
                        tr("La libreria arriva dal tuo account.", "Your library comes from your account."))
    if state == "local":
        return _account("Epic Games", "ready", tr("Pronto", "Ready"),
                        tr("I giochi si leggono da Epic su questo PC: non serve accedere.",
                           "Games are read from Epic on this PC: no sign-in needed."),
                        f'<details><summary>{tr("Collega l’account (facoltativo)", "Connect the account (optional)")}</summary>{start}</details>')
    return _account("Epic Games", "", tr("Non connesso", "Not connected"),
                    tr("Accedi a Epic Games sul PC, oppure collega qui l’account.",
                       "Sign in to Epic Games on the PC, or connect the account here."), start)


def _xbox(tr, state):
    ready, off = tr("Pronto", "Ready"), tr("Non connesso", "Not connected")
    pill, description = {
        "app": (ready, tr("I giochi installati con l’app Xbox compaiono da soli nella Home.",
                          "Games installed with the Xbox app show up in Home by themselves.")),
        "nexus": (ready, tr("Xbox e Game Pass si leggono attraverso Nexus. Se l’accesso scade, rifallo in Nexus sul PC.",
                            "Xbox and Game Pass are read through Nexus. If sign-in expires, sign in again in Nexus on the PC.")),
        "signin": (off, tr("Apri Nexus sul PC e accedi con l’account Microsoft.",
                           "Open Nexus on the PC and sign in with your Microsoft account.")),
        "missing": (off, tr("Su Linux i giochi Xbox e Game Pass passano da Nexus Launcher: installalo e accedi da lì.",
                            "On Linux, Xbox and Game Pass games go through Nexus Launcher: install it and sign in there.")),
    }[state]
    return _account("Xbox", "ready" if pill == ready else "", pill, description)


def render(token, language, *, accent, accounts, files, statuses, remote, remote_available,
           section="", message="", failed=False, epic_login_url="", photos=(), install="", local=""):
    """photos: come le elenca screenshots.listing().

    install e local: il nome di questo FEYORA e il suo indirizzo .local.
    accounts: {"steam": linked|local|key|none, "epic": linked|local|none, "xbox": ...}."""
    tr = _translator(language)
    states = {"ready": tr("Al suo posto", "In place"),
              "received": tr("Attende l’emulatore", "Waiting for the emulator"),
              "manual": tr("Manca un passaggio", "One step left"),
              "missing": tr("Da inviare", "Not sent")}
    names = {"remote": tr("Telecomando", "Remote"), "accounts": tr("Account", "Accounts"),
             "photos": tr("Foto", "Photos"), "files": tr("File", "Files")}
    asked = section in SECTIONS
    # Durante un accesso si resta sugli account, anche se l'indirizzo dice altro.
    forced = bool(message or epic_login_url or accounts["steam"] == "key")
    if forced:
        section = "accounts"
    elif section not in SECTIONS:
        section = "remote" if remote_available else "accounts"
    pages = {
        "remote": _remote(tr, remote_available),
        "accounts": _steam(tr, token, accounts["steam"])
        + _epic(tr, token, accounts["epic"], epic_login_url) + _xbox(tr, accounts["xbox"]),
        "photos": _photos(tr, token, photos),
        "files": _games(tr) + _backup(tr, token) + _files(tr, files, statuses, states),
    }
    if message:
        pages["accounts"] = (f'<p class="notice {"bad" if failed else "ok"}" role="status">'
                             f"{html.escape(message)}</p>") + pages["accounts"]
    data = {"token": token, "remote": bool(remote and remote_available), "section": section,
            "forced": forced, "asked": asked, "install": install, "local": local, "sections": SECTIONS, "head": rom_library.HEAD_BYTES, "text": {
                "enable": tr("Attiva telecomando", "Turn on remote control"),
                "disable": tr("Disattiva telecomando", "Turn off remote control"),
                "on": tr("Attivo", "Remote on"), "off": tr("Spento", "Remote off"),
                "hold": tr("Tieni premuto", "Hold click"), "release": tr("Rilascia", "Release"),
                "failed": tr("Non ha funzionato. Riprova.", "That did not work. Try again."),
                "wrong": tr("Tipo di file non adatto. Servono:", "Wrong file type. Expected:"),
                "big": tr("Il file è troppo grande.", "The file is too large."),
                "waiting": tr("In attesa…", "Waiting…"), "checking": tr("Riconosco la console…", "Finding the console…"),
                "sending": tr("Invio", "Sending"), "saving": tr("Salvataggio sul PC…", "Saving on the PC…"),
                "cancel": tr("Annulla", "Cancel"), "cancelled": tr("Invio annullato.", "Sending cancelled."),
                "unknown": tr("Non riesco a capire di quale console è.", "I cannot tell which console it is for."),
                "which": tr("Scegli la console", "Choose the console"), "send": tr("Invia", "Send"),
                "there": tr("C’è già nella libreria.", "It is already in your library."),
                "states": states}}
    tabs = "".join(f'<button type="button" role="tab" id="tab-{name}" aria-controls="page-{name}" '
                   f'aria-selected="{str(name == section).lower()}">{_svg(name)}{names[name]}</button>'
                   for name in SECTIONS)
    panels = "".join(f'<section id="page-{name}" role="tabpanel" aria-labelledby="tab-{name}"'
                     f'{"" if name == section else " hidden"}>{pages[name]}</section>' for name in SECTIONS)
    # Dentro uno <script> "</" chiuderebbe il blocco.
    values = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return _document(language, accent, f'''{_header(tr("Il telefono per FEYORA", "Your phone for FEYORA"))}<div id="app"><p id="away" class="notice bad" role="status" hidden>{_asleep(tr)}</p>{_home(tr)}<nav role="tablist">{tabs}</nav>{panels}
<footer><button id="end" type="button">{tr("Scollega il telefono", "Disconnect the phone")}</button><small>{tr("Questo telefono resta collegato: quando FEYORA è aperto rientra da solo, senza QR.", "This phone stays connected: when FEYORA is open it gets back in by itself, without the QR code.")}</small></footer></div>
<div id="over" hidden>{_expired(tr)}</div><script>const DATA={values};{LINK}{SCRIPT}</script>''')
