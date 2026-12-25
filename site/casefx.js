/* Phonker Shop — Pass Case. Награду выбирает сервер; здесь только её показ. */
(function () {
'use strict';
var T={"Brawl Pass":["pass_bp.png","#ffcf35"],"Brawl Pass Plus":["pass_plus.png","#f0f7ff"],"Pro Pass":["pass_pro.png","#87f33f"]},K=Object.keys(T),busy=false;
function src(n){return (window.PASSCASE_IMG||{})[n]||T[n][0]}
var css=`
#cfx{--c:#ffd23f;--outline:#05140a;position:fixed;inset:0;z-index:2147483000;overflow:auto;overscroll-behavior:contain;display:grid;place-items:center;isolation:isolate;padding: max(12px,env(safe-area-inset-top)) 12px max(16px,env(safe-area-inset-bottom));background:radial-gradient(ellipse at 50% 35%,#167946 0,#063321 52%,#020b07 88%);color:#eafff3;font-family:var(--f,Manrope,system-ui,sans-serif);text-align:center;line-height:1.2}
#cfx *{box-sizing:border-box}#cfx .cfx-grid{position:absolute;inset:0;z-index:-1;pointer-events:none;background:repeating-linear-gradient(45deg,transparent 0 42px,#c5ffcf0a 43px 45px,transparent 46px 86px)}
#cfx .cfx-rays{position:fixed;z-index:-1;pointer-events:none;left:50%;top:50%;width:180vmax;height:180vmax;margin:-90vmax;background:repeating-conic-gradient(var(--c) 0deg 8deg,transparent 8deg 25deg);mask-image:radial-gradient(#000 0,transparent 53%);opacity:.12;animation:cfx-rays 28s linear infinite}
@keyframes cfx-rays{to{transform:rotate(360deg)}}
#cfx .cfx-panel{position:relative;width:min(100%,520px);display:flex;flex-direction:column;align-items:center;gap:12px;padding:12px 0;min-width:0}
#cfx .cfx-brand{display:inline-flex;align-items:center;gap:7px;background:#082f1d;color:#dcffe8;border:2px solid #071a0d;border-radius:8px;box-shadow:0 3px #05140a;padding:6px 12px;font:800 11px/1.1 var(--h,system-ui);letter-spacing:.08em;text-transform:uppercase}
#cfx .cfx-brand b{color:#ffd23f}#cfx .cfx-title{font:900 clamp(24px,6.6vw,43px)/1.08 var(--h,system-ui);letter-spacing:-.04em;margin:4px 0 0;color:#fff;text-shadow:0 4px #07170e,2px 0 #07170e,-2px 0 #07170e;overflow-wrap:anywhere;max-width:100%}
#cfx .cfx-note{max-width:340px;min-height:32px;margin:0;color:#c9e8d5;font:700 13px/1.35 var(--f,system-ui);padding:0 6px}
#cfx .cfx-stage{position:relative;display:grid;place-items:center;width:100%;height:clamp(196px,42vh,290px);min-height:190px;isolation:isolate}
#cfx .cfx-case{position:relative;width:clamp(156px,54vw,228px);height:clamp(136px,46vw,184px);display:grid;place-items:center;transform-origin:50% 85%;animation:cfx-idle 2.7s ease-in-out infinite}
@keyframes cfx-idle{0%,100%{transform:translateY(0) rotate(-2deg)}50%{transform:translateY(-9px) rotate(2deg)}}
#cfx .cfx-shadow{position:absolute;width:60%;height:28px;bottom:10%;border-radius:50%;background:#0007;z-index:-1}
#cfx .cfx-boxbase{position:absolute;inset:27% 2% 2%;border:5px solid var(--outline);border-radius:18px 18px 24px 24px;background:linear-gradient(180deg,#38df82 0 11%,#189a59 12% 65%,#0b6037 66%);box-shadow:0 10px 0 #05140a,inset 0 -7px #084a2d;display:grid;place-items:center}
#cfx .cfx-boxbase:before,#cfx .cfx-boxbase:after{content:'';position:absolute;top:8%;bottom:8%;width:13%;background:#ffd23f;border:3px solid #0a1c0c;transform:skewY(-7deg);border-radius:6px}#cfx .cfx-boxbase:before{left:10%}#cfx .cfx-boxbase:after{right:10%}
#cfx .cfx-lid{position:absolute;z-index:2;left:-2%;right:-2%;top:0;height:37%;background:linear-gradient(180deg,#abff77 0 14%,#44d76e 15% 70%,#1a8c46 71%);border:5px solid var(--outline);border-radius:17px 17px 12px 12px;box-shadow:0 5px #05140a;transform-origin:50% 100%}
#cfx .cfx-lock{z-index:3;position:absolute;width:54px;height:53px;left:50%;top:44%;transform:translate(-50%,-10%);display:grid;place-items:center;background:linear-gradient(#fff5a2,#ffd23f 45%,#ec9817);border:4px solid #07170b;border-radius:12px;box-shadow:0 5px #07170b;color:#082015;font:1000 27px/1 var(--h,system-ui)}
#cfx .cfx-lock:before{content:'★'}#cfx .cfx-floor{position:absolute;bottom:3%;width:70%;height:4px;background:#45e18a;opacity:.5;transform:skewX(-35deg)}
#cfx .cfx-reel{position:absolute;left:0;right:0;top:50%;height:176px;transform:translateY(-50%);overflow:hidden;background:linear-gradient(180deg,#061f14,#0b3f28 45%,#061f14);border:4px solid #04180b;border-radius:18px;box-shadow:0 7px #04140a,inset 0 0 0 2px #1fb86c}
#cfx .cfx-reel:before,#cfx .cfx-reel:after{position:absolute;content:'';top:0;bottom:0;width:38px;z-index:4;pointer-events:none}#cfx .cfx-reel:before{left:0;background:linear-gradient(90deg,#051b12,transparent)}#cfx .cfx-reel:after{right:0;background:linear-gradient(270deg,#051b12,transparent)}
#cfx .cfx-track{position:absolute;left:50%;top:17px;height:132px;display:flex;gap:10px;width:max-content;will-change:transform}
#cfx .cfx-card{position:relative;flex:0 0 112px;width:112px;height:132px;background:linear-gradient(145deg,#fff1,transparent 40%),linear-gradient(180deg,#163d26 45%,var(--r));border:4px solid #07180c;border-radius:13px;box-shadow:0 4px #06190c;display:grid;grid-template-rows:1fr auto;place-items:center;padding:5px;color:#052013;overflow:hidden}
#cfx .cfx-card img{display:block;width:79px;height:79px;object-fit:contain;filter:drop-shadow(0 3px #09231988)}#cfx .cfx-card span{background:#071d13;color:#fff;font:800 10px/1.15 var(--f,system-ui);white-space:nowrap;max-width:100%;padding:5px 4px;border-radius:5px;overflow:hidden;text-overflow:ellipsis}
#cfx .cfx-pointer{position:absolute;z-index:5;pointer-events:none;left:50%;top:0;width:30px;height:19px;background:#ffd23f;transform:translateX(-50%);clip-path:polygon(0 0,100% 0,50% 100%);filter:drop-shadow(0 3px #000)}#cfx .cfx-pointer.bottom{top:auto;bottom:0;transform:translateX(-50%) rotate(180deg)}
#cfx .cfx-reward{position:relative;width:clamp(130px,50vw,198px);height:clamp(152px,54vw,224px);display:flex;align-items:center;justify-content:center;flex-direction:column;gap:8px;border:5px solid #05190d;border-radius:22px;background:linear-gradient(160deg,#326b3d 0 20%,var(--c) 100%);box-shadow:0 9px #04140a,inset 0 0 0 3px #ffffff42;transform-origin:center}
#cfx .cfx-reward img{object-fit:contain;display:block;width:85%;height:78%;filter:drop-shadow(0 7px #0005)}#cfx .cfx-reward small{background:#061d11;color:white;border:2px solid #06150c;border-radius:8px;padding:5px 9px;font:900 11px var(--h,system-ui)}
#cfx .cfx-action{position:relative;min-height:52px;width:min(300px,92%);border:4px solid var(--outline);border-radius:13px;background:linear-gradient(180deg,#fff49a 0 9%,#ffd23f 10% 70%,#efa51c 71%);color:#07180c;font:900 clamp(14px,4.4vw,18px)/1.2 var(--h,system-ui);box-shadow:0 6px var(--outline);padding:12px 15px;cursor:pointer;touch-action:manipulation;transition:transform .12s}
#cfx .cfx-action:active{transform:translateY(5px)}#cfx .cfx-action:focus-visible{outline:3px solid white;outline-offset:3px}#cfx .cfx-action.cfx-skip{background:#133d29;color:#eafff3;border:3px solid #061a10;box-shadow:0 5px #04140a}
#cfx .cfx-confetti{position:absolute;left:50%;top:50%;z-index:4;width:8px;height:13px;border-radius:2px;pointer-events:none}#cfx .cfx-flash{position:fixed;inset:0;background:#f9fff0;z-index:10;pointer-events:none}
@media(max-height:500px){#cfx .cfx-panel{gap:6px;padding:0}#cfx .cfx-stage{height:185px;min-height:170px}#cfx .cfx-case{width:156px;height:140px}#cfx .cfx-reward{width:130px;height:152px}#cfx .cfx-title{font-size:23px}#cfx .cfx-note{min-height:0}#cfx .cfx-action{min-height:44px;padding:7px 12px}}
@media(prefers-reduced-motion:reduce){#cfx .cfx-rays,#cfx .cfx-case{animation:none}#cfx .cfx-action{transition:none}}
`;
function el(tag,cls,parent){var e=document.createElement(tag);if(cls)e.className=cls;if(parent)parent.appendChild(e);return e}
function haptic(kind){try{var h=window.Telegram.WebApp.HapticFeedback;if(kind==='selection')h.selectionChanged();else if(kind==='success')h.notificationOccurred('success');else h.impactOccurred(kind)}catch(e){}}
function open(drops){
 // The sequence is copied; visual filler cannot change the approved reward.
 var rewards=Array.isArray(drops)?drops.filter(function(n){return Object.prototype.hasOwnProperty.call(T,n)}):[];
 if(!rewards.length)return Promise.resolve();
 return new Promise(function(done){
 if(!document.getElementById('cfxcss')){var s=el('style','',document.head);s.id='cfxcss';s.textContent=css}
 var prevFocus=document.activeElement,root=el('div','',document.body);root.id='cfx';root.setAttribute('role','dialog');root.setAttribute('aria-modal','true');root.setAttribute('aria-labelledby','cfx-title');
 var oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden';
 el('div','cfx-grid',root).setAttribute('aria-hidden','true');el('div','cfx-rays',root).setAttribute('aria-hidden','true');var panel=el('div','cfx-panel',root),brand=el('div','cfx-brand',panel);brand.append('PHONKER SHOP • ');el('b','',brand).textContent='PASS CASE';
 var title=el('h2','cfx-title',panel);title.id='cfx-title';title.setAttribute('aria-live','polite');
 var stage=el('div','cfx-stage',panel),note=el('p','cfx-note',panel),btn=el('button','cfx-action',panel);btn.type='button';
 var n=0,phase='ready',generation=0,anims=[],timers=[],waiters=[],focusFrame=0,reduced=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;
 function paint(c){root.style.setProperty('--c',c)}
 function play(node,frames,opts){if(reduced||!node.animate)return Promise.resolve();var a=node.animate(frames,opts);anims.push(a);return a.finished.catch(function(){})}
 function stop(){if(focusFrame&&typeof cancelAnimationFrame==='function')cancelAnimationFrame(focusFrame);focusFrame=0;anims.forEach(function(a){try{a.cancel()}catch(e){}});anims=[];timers.forEach(clearTimeout);timers=[];waiters.forEach(function(r){r()});waiters=[]}
 function flash(){if(reduced)return;var f=el('div','cfx-flash',root);play(f,[{opacity:.55},{opacity:0}],{duration:280,fill:'forwards'}).then(function(){f.remove()})}
 function confetti(){if(reduced)return;for(var i=0;i<30;i++){var k=el('i','cfx-confetti',stage),a=(i/30)*Math.PI*2,r=80+Math.random()*125,x=Math.cos(a)*r,y=Math.sin(a)*r;k.style.background=[T[rewards[n]][1],'#fff','#1ee482','#ffd23f','#ff7951'][i%5];play(k,[{transform:'translate(0,0) rotate(0deg)',opacity:1},{transform:'translate('+x+'px,'+(y-55)+'px) rotate(310deg)',opacity:1,offset:.55},{transform:'translate('+x*1.1+'px,'+(y+130)+'px) rotate(660deg)',opacity:0}],{duration:1100+Math.random()*500,easing:'ease-out',fill:'forwards'}).then((function(p){return function(){p.remove()}})(k))}}
 function ready(){generation++;stop();phase='ready';stage.replaceChildren();paint('#ffd23f');title.textContent='PASS CASE';note.textContent=(rewards.length>1?'Кейс '+(n+1)+' из '+rewards.length+' • ':'')+'Шансы равные: по 33,3% на каждый пасс';
  el('div','cfx-shadow',stage);el('div','cfx-floor',stage);var box=el('div','cfx-case',stage);box.setAttribute('aria-hidden','true');el('div','cfx-boxbase',box);var lid=el('div','cfx-lid',box);el('div','cfx-lock',box);
  btn.classList.remove('cfx-skip');btn.textContent='Открыть кейс';btn.onclick=function(){if(phase!=='ready')return;start(box,lid)};btn.focus({preventScroll:true});
 }
 async function start(box,lid){var g=++generation;phase='opening';title.textContent='Открываем…';note.textContent='Награда уже определена сервером';btn.classList.add('cfx-skip');btn.textContent='Пропустить';btn.onclick=function(){if(phase==='opening'||phase==='reel')reveal()};haptic('medium');
  if(reduced){reveal();return}
  box.style.animation='none';await play(box,[{transform:'translateX(0) rotate(0)'},{transform:'translateX(-3px) rotate(-3deg)'},{transform:'translateX(6px) rotate(5deg)'},{transform:'translateX(-10px) rotate(-7deg)'},{transform:'translateX(12px) rotate(9deg)'},{transform:'translateX(-14px) rotate(-9deg)'},{transform:'translateX(0) rotate(0) scale(1.05)'}],{duration:760,easing:'ease-in',fill:'forwards'});
  if(g!==generation)return;haptic('heavy');flash();await Promise.all([play(lid,[{transform:'translateY(0) rotate(0)'},{transform:'translate(-8px,-78px) rotate(-22deg)',opacity:0}],{duration:270,easing:'ease-out',fill:'forwards'}),play(box,[{opacity:1},{opacity:0}],{duration:320,fill:'forwards'})]);if(g!==generation)return;
  phase='reel';title.textContent='Крутим…';stage.replaceChildren();var reel=el('div','cfx-reel',stage),track=el('div','cfx-track',reel),stopAt=25,startAt=2,offset=Math.floor(Math.random()*K.length);
  el('i','cfx-pointer',reel);el('i','cfx-pointer bottom',reel);
  for(var i=0;i<stopAt+4;i++){var name=i===stopAt?rewards[n]:K[(i+offset)%3],card=el('div','cfx-card',track),m=el('img','',card);card.style.setProperty('--r',T[name][1]);m.src=src(name);m.alt=name;el('span','',card).textContent=name}
  var first=track.children[0],step=track.children[1].offsetLeft-first.offsetLeft,half=first.offsetWidth/2,from=-(startAt*step+half),to=-(stopAt*step+half);track.style.transform='translate3d('+from+'px,0,0)';
  var duration=3100;[180,360,560,780,1040,1350,1750,2220,2750].forEach(function(ms){timers.push(setTimeout(function(){if(g===generation)haptic('selection')},ms))});
  // Synchronize the small card focus effect with the reel's eased progress.
  // Update only the closest cards; the arrow and server-selected stop stay fixed.
  var focused=[];
  function highlight(progress){
   progress=Math.max(0,Math.min(1,progress));var pos=startAt+(stopAt-startAt)*progress, next=[];
   for(var j=Math.max(0,Math.floor(pos)-1);j<=Math.min(track.children.length-1,Math.ceil(pos)+1);j++){
    var near=Math.max(0,1-Math.abs(j-pos));if(!near)continue;
    var card=track.children[j],scale=1+.17*near,tilt=-8*near*(1-Math.pow(progress,6));
    card.style.transform='scale('+scale.toFixed(3)+') rotate('+tilt.toFixed(2)+'deg)';next.push(card);
   }
   focused.forEach(function(card){if(next.indexOf(card)<0)card.style.transform=''});focused=next;
  }
  highlight(0);
  var spin=play(track,[{transform:'translate3d('+from+'px,0,0)'},{transform:'translate3d('+to+'px,0,0)'}],{duration:duration,easing:'cubic-bezier(.08,.69,.15,1)',fill:'forwards'});
  var motion=anims[anims.length-1];
  if(!reduced&&typeof requestAnimationFrame==='function'&&motion&&motion.effect&&motion.effect.getComputedTiming){
   (function syncFocus(){if(g!==generation||phase!=='reel')return;var progress=motion.effect.getComputedTiming().progress;if(typeof progress==='number')highlight(progress);if(progress!==1)focusFrame=requestAnimationFrame(syncFocus)}());
  }
  await spin;if(g!==generation)return;if(focusFrame&&typeof cancelAnimationFrame==='function')cancelAnimationFrame(focusFrame);focusFrame=0;highlight(1);track.style.transform='translate3d('+to+'px,0,0)';
  await new Promise(function(resolve){waiters.push(resolve);timers.push(setTimeout(resolve,220))});if(g===generation)reveal();
 }
 function reveal(){if(phase==='reward'||phase==='closed')return;generation++;stop();phase='reward';var name=rewards[n];paint(T[name][1]);stage.replaceChildren();title.textContent=name+'!';note.textContent='Пасс уже записан в твой заказ';
  var reward=el('div','cfx-reward',stage),m=el('img','',reward);m.src=src(name);m.alt=name;el('small','',reward).textContent='ПОЛУЧЕНО';play(reward,[{transform:'scale(.35) rotate(-8deg)',opacity:0},{transform:'scale(1.13) rotate(3deg)',opacity:1,offset:.66},{transform:'scale(1) rotate(0deg)',opacity:1}],{duration:620,easing:'ease-out',fill:'forwards'});haptic('success');confetti();
  btn.classList.remove('cfx-skip');btn.textContent=n<rewards.length-1?'Открыть следующий':'Забрать';btn.onclick=function(){if(phase!=='reward')return;if(n<rewards.length-1){n++;ready()}else{phase='closed';generation++;stop();root.remove();document.body.style.overflow=oldOverflow;try{prevFocus&&prevFocus.focus({preventScroll:true})}catch(e){}done()}};btn.focus({preventScroll:true});
 }
 root.addEventListener('keydown',function(e){if(e.key==='Tab'){e.preventDefault();btn.focus()}if(e.key==='Escape'&&(phase==='opening'||phase==='reel')){e.preventDefault();reveal()}});ready();
 });
}
function check(){
 if(busy||document.hidden||typeof api!=="function")return;busy=true;
 api("/api/orders").then(function(r){
  var seen=[];try{seen=JSON.parse(localStorage.getItem("cfxSeen"))||[]}catch(e){}
  var o=r&&r.ok&&r.orders.filter(function(o){return o.status==="confirmed"&&!o.delivered&&/выпало:/.test(o.name)&&seen.indexOf(o.id)<0})[0];
  if(!o){busy=false;return}
  var drops=o.name.split("выпало:").slice(1).join(",").split(",").map(function(x){return x.trim()}).filter(function(x){return T[x]});
  if(!drops.length){busy=false;return}
  return open(drops).then(function(){seen.push(o.id);try{localStorage.setItem("cfxSeen",JSON.stringify(seen.slice(-100)))}catch(e){}busy=false})
 }).catch(function(){busy=false})}
window.PassCaseFX={open:open,check:check};
if(!window.PASSCASE_DEMO){setTimeout(check,1500);setInterval(check,6000);document.addEventListener("visibilitychange",check)}
})();
