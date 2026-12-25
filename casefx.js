/* Открытие Pass Case. Результат выбирает сервер, анимация только показывает его. */
(function(){
var T={"Brawl Pass":["pass_bp.png","#ffb800"],"Brawl Pass Plus":["pass_plus.png","#35d6ff"],"Pro Pass":["pass_pro.png","#8cff2e"]},K=Object.keys(T),busy=false;
function src(n){return (window.PASSCASE_IMG||{})[n]||T[n][0]}
var css="#cfx{--c:#7b4dff;position:fixed;inset:0;z-index:2147483000;overflow:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:26px;background:#171040;color:#fff;font-family:system-ui,sans-serif;text-align:center}"
+"#cfx .rays{position:absolute;left:50%;top:50%;width:220vmax;height:220vmax;margin:-110vmax;background:repeating-conic-gradient(var(--c) 0 8deg,transparent 8deg 20deg);opacity:.22;-webkit-mask:radial-gradient(#000 8%,transparent 55%);mask:radial-gradient(#000 8%,transparent 55%);animation:cfxr 24s linear infinite}@keyframes cfxr{to{transform:rotate(360deg)}}"
+"#cfx h2{position:relative;margin:0;min-height:40px;font:900 32px system-ui;text-shadow:0 4px 0 #000}#cfx p{position:relative;margin:0;padding:0 20px;font-size:14px;opacity:.85}"
+"#cfx .win{position:relative;width:100%;height:190px}#cfx .c{position:absolute;left:50%;top:20px;width:130px;height:150px;margin-left:-65px;border:4px solid #000;border-radius:18px;box-sizing:border-box;background:linear-gradient(#2d2470 60%,var(--r));box-shadow:0 7px 0 #000;display:flex;align-items:center;justify-content:center;transition:opacity .3s}"
+"#cfx .c img{width:104px;height:104px;object-fit:contain;filter:drop-shadow(0 5px 0 rgba(0,0,0,.45))}"
+"#cfx .pin{position:absolute;left:50%;margin-left:-16px;width:32px;height:24px;z-index:3;background:#fff;clip-path:polygon(0 0,100% 0,50% 100%);top:0}#cfx .pin+.pin{top:auto;bottom:0;transform:rotate(180deg)}"
+"#cfx button{position:relative;min-width:220px;padding:15px 30px;border:4px solid #000;border-radius:16px;background:#ffcf1a;color:#000;font:900 18px system-ui;box-shadow:0 7px 0 #000}#cfx button:active{transform:translateY(5px);box-shadow:0 2px 0 #000}"
+"#cfx .k{position:absolute;left:50%;top:50%;z-index:4;width:10px;height:16px;pointer-events:none}#cfx .fl{position:absolute;inset:0;background:#fff;z-index:5;pointer-events:none}"
+"@media(prefers-reduced-motion:reduce){#cfx .rays{animation:none}#cfx .fl{display:none}}";
function el(tag,cls,parent){var e=document.createElement(tag);if(cls)e.className=cls;if(parent)parent.appendChild(e);return e}
function haptic(kind){try{var h=Telegram.WebApp.HapticFeedback;kind?h.notificationOccurred(kind):h.selectionChanged()}catch(e){}}
function open(drops){return new Promise(function(done){
 if(!document.getElementById("cfxcss")){var s=el("style","",document.head);s.id="cfxcss";s.textContent=css}
 var root=el("div","",document.body);root.id="cfx";root.setAttribute("role","dialog");
 el("div","rays",root);var title=el("h2","",root),win=el("div","win",root),note=el("p","",root),btn=el("button","",root),n=0;
 function paint(c){root.style.setProperty("--c",c)}
 function ready(){
  win.innerHTML="";paint("#7b4dff");title.textContent="Pass Case";note.textContent="Шансы равные: по 33,3% на каждый пасс";
  var cards=[],STOP=42,shift=Math.random()*3|0,pos=0,last=0;
  for(var i=0;i<STOP+4;i++){var name=i===STOP?drops[n]:K[(i+shift)%3],c=el("div","c",win),m=el("img","",c);m.src=src(name);m.alt=name;c.style.setProperty("--r",T[name][1]);cards.push(c)}
  el("i","pin",win);el("i","pin",win);
  function draw(v){cards.forEach(function(c,i){var x=(i-pos)*146,near=Math.max(0,1-Math.abs(x)/146);c.style.display=Math.abs(x)>innerWidth?"none":"";c.style.transform="translateX("+x+"px) scale("+(.88+.24*near)+") rotate("+(-Math.min(10,v*22))+"deg)"})}
  draw(0);btn.textContent="Открыть кейс";
  btn.onclick=function(){
   var still=matchMedia("(prefers-reduced-motion:reduce)").matches,dur=still?1:6200,start=performance.now()+(still?0:650),tick=0;
   title.textContent="Крутим…";btn.textContent="Пропустить";btn.onclick=function(){dur=1;start=0};
   if(!still)win.animate([0,-9,9,-12,12,-6,0].map(function(x){return{transform:"translateX("+x+"px)"}}),650);
   (function frame(now){
    var p=Math.min(1,Math.max(0,(now-start)/dur));pos=STOP*(1-Math.pow(1-p,4));draw(Math.abs(pos-last));last=pos;
    if(Math.round(pos)!==tick){tick=Math.round(pos);haptic()}
    if(p<1)requestAnimationFrame(frame);else{draw(0);reveal(cards,STOP)}
   })(performance.now())}}
 function reveal(cards,STOP){
  var name=drops[n],col=T[name][1];paint(col);haptic("success");title.textContent=name+"!";note.textContent="Пасс уже записан в твой заказ";
  cards.forEach(function(c,i){if(i!==STOP)c.style.opacity=0});
  cards[STOP].animate([{transform:"scale(1.12)"},{transform:"scale(.85) rotate(-8deg)"},{transform:"scale(1.6) rotate(6deg)"},{transform:"scale(1.32)"}],{duration:800,fill:"forwards",easing:"ease-out"});
  var f=el("div","fl",root);f.animate([{opacity:.9},{opacity:0}],{duration:450,fill:"forwards"}).onfinish=f.remove.bind(f);
  for(var i=0;i<70;i++){var k=el("i","k",root),a=Math.random()*6.283,r=90+Math.random()*230,x=Math.cos(a)*r,y=Math.sin(a)*r;k.style.background=[col,"#fff","#ff3d81","#ffcf1a"][i%4];
   k.animate([{transform:"translate(0,0)",opacity:1},{transform:"translate("+x+"px,"+(y-60)+"px) rotate(360deg)",opacity:1,offset:.55},{transform:"translate("+x*1.15+"px,"+(y+220)+"px) rotate(800deg)",opacity:0}],{duration:1400+Math.random()*900,easing:"ease-out",fill:"forwards"}).onfinish=k.remove.bind(k)}
  var more=n<drops.length-1;btn.textContent=more?"Открыть следующий":"Забрать";
  btn.onclick=function(){if(more){n++;ready()}else{root.remove();done()}}}
 ready()})}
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
