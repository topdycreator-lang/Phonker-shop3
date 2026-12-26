(function(){'use strict';const $=id=>document.getElementById(id);
let orbitGame='bs',orbitCat='Пассы',orbitKey='';
let index=0,position=0,target=0,raf=0,items=[],nodes=[],drag=null,wasDrag=false,detent=0;
function settleSelection(p,feedback){const n=Math.round(p);if(n!==detent&&items.length){detent=n;details(n);if(feedback)window.__v23Haptic?.('selection')}}
const pic=$('feature-picture'),stage=$('orbit-stage'),reduce=matchMedia('(prefers-reduced-motion: reduce)');
function list(){return G[orbitGame]?.cats[orbitCat]||[]}
function mod(i){return ((i%items.length)+items.length)%items.length}
function layout(){
 if(!items.length){$('feature-add').disabled=true;return;}
 nodes.forEach((b,j)=>{
 const angle=(j-position)*Math.PI*2/items.length,depth=Math.cos(angle),side=Math.sin(angle);
 const pair=items.length===2;const x=pair?50-23*Math.cos(angle+.25):50+side*32,y=pair?48+depth*8:46+depth*16,scale=pair?.92+(depth+1)*.105:.48+Math.pow((depth+1)/2,2.1)*.79,alpha=pair?.90+(depth+1)*.05:.76+(depth+1)*.12;
 b.style.left=x+'%';b.style.top=y+'%';b.style.transform='translate3d(-50%,-50%,0) scale('+scale+')';b.style.opacity=alpha;b.style.zIndex=String(10+Math.round((depth+1)*20));b.style.setProperty('--tilt',((side*-9))+'deg');
 b.classList.toggle('front',j===index);b.setAttribute('aria-current',String(j===index));b.tabIndex=j===index?0:-1;
 });
 $('orbit-disc').style.setProperty('--turn',(-position*360/items.length)+'deg');
 stage.dataset.position=position.toFixed(3);$('feature-add').disabled=!items[index]?.[3]||stage.classList.contains('rotating');
}
function details(i){
 index=mod(i);const p=items[index];$('feature-add').disabled=!p[3];const info=[p[0].toUpperCase().replace(/ГЕМЫ X/,'GEMS ×'),/Гемы/i.test(p[0])?'basic':/x8/i.test(p[0])?'bundle':p[0]==='Pass Case'?'case':'plus'];
 pic.dataset.kind=info[1];
 $('feature-type').textContent=Array(3).fill(info[0]).join('\n');
 $('feature-counter').textContent=String(index+1).padStart(2,'0')+' / '+String(items.length).padStart(2,'0');
 $('feature-name').textContent=p[0];$('feature-art-name').textContent=p[0];$('feature-price').textContent=p[2]+' ₽';$('feature-art-price').textContent=p[2]+' ₽';$('feature-description').textContent=p[1];$('feature-tag').textContent=orbitCat.toUpperCase();$('spot-preview').hidden=true;document.querySelector('.feature-game').textContent=G[orbitGame].n;$('spot-catalog').textContent='В каталог →';
 Array.from($('feature-dots').children).forEach((b,j)=>b.setAttribute('aria-current',String(j===index)));
 stage.setAttribute('aria-label','Витрина: '+p[0]+'; тяните влево или вправо');
}
function animateTo(n){if(!items.length)return;
 target=n;cancelAnimationFrame(raf);
 if(reduce.matches||document.documentElement.dataset.motion==='off'){position=target;settleSelection(position,true);stage.classList.remove('rotating');layout();return}
 const from=position,diff=target-from,start=performance.now(),duration=620+Math.min(380,Math.abs(diff)*110);
 stage.classList.add('rotating');$('feature-add').disabled=true;
 const frame=now=>{const t=Math.min(1,(now-start)/duration),e=1-Math.pow(1-t,4);position=from+diff*e;settleSelection(position,true);layout();
 if(t<1)raf=requestAnimationFrame(frame);else{position=target;settleSelection(position,false);stage.classList.remove('rotating');layout();raf=0;window.__v23Haptic?.('light')}};
 raf=requestAnimationFrame(frame);
}
function goTo(j){if(!items.length)return;let closest=Math.round(target/items.length)*items.length+j;while(closest-target>items.length/2)closest-=items.length;while(closest-target< -items.length/2)closest+=items.length;animateTo(closest)}
function initOrbit(){
 cancelAnimationFrame(raf);raf=0;nodes.forEach(n=>n.remove());nodes=[];items=list();pic.dataset.count=String(items.length);target=position=index=detent=0;stage.classList.remove('rotating');if(!items.length){$('feature-name').textContent='Нет товаров';$('feature-description').textContent='Попробуй другую категорию.';$('feature-price').textContent='';$('feature-art-name').textContent='';$('feature-art-price').textContent='';$('feature-add').disabled=true;$('feature-prev').disabled=true;$('feature-next').disabled=true;$('feature-dots').replaceChildren();return;}
 $('feature-prev').disabled=items.length<2;$('feature-next').disabled=items.length<2;
 const dots=$('feature-dots');dots.replaceChildren();
 items.forEach((p,j)=>{
 const b=document.createElement('button');b.type='button';b.className='orbit-product';b.dataset.item=j;b.setAttribute('aria-label','Выбрать '+p[0]);
 const art=new Image();art.src=window.__marketArt(orbitGame,p[0]);art.alt=p[0];art.draggable=false;art.className='orbit-art';b.append(art);const canvas=document.createElement('canvas');canvas.width=156;canvas.height=144;canvas.className='orbit-model-canvas';canvas.setAttribute('aria-hidden','true');b.append(canvas);
 const shadow=document.createElement('span');shadow.className='orbit-shadow';b.prepend(shadow);
 b.addEventListener('click',()=>{if(!wasDrag)goTo(j)});stage.append(b);nodes.push(b);
 const dot=document.createElement('button');dot.type='button';dot.className='feature-dot';dot.setAttribute('aria-label','Показать '+p[0]);dot.onclick=()=>goTo(j);dots.append(dot);
 });details(0);layout();let min=Math.min(...items.map(p=>Number(p[2])));document.querySelector('.feature-overline>span').innerHTML='<b>'+items.length+'</b> товаров <span id="feature-counter"></span>';$('feature-badge').innerHTML='от <b>'+min+' ₽</b>';details(0);
}
$('feature-prev').onclick=()=>animateTo(Math.round(target)-1);
$('feature-next').onclick=()=>animateTo(Math.round(target)+1);
$('feature-add').onclick=()=>{const p=items[index];if(!p||!p[3]||stage.classList.contains('rotating'))return;const prevG=cur,prevT=tab;cur=orbitGame;tab=orbitCat;try{add(index)}finally{cur=prevG;tab=prevT}};
stage.addEventListener('pointerdown',e=>{if(e.button!==0)return;drag={id:e.pointerId,x:e.clientX,y:e.clientY,from:position,start:performance.now(),moved:false};wasDrag=false});
stage.addEventListener('pointermove',e=>{if(!drag||drag.id!==e.pointerId)return;const dx=e.clientX-drag.x,dy=e.clientY-drag.y;if(!drag.moved){if(Math.abs(dy)>12&&Math.abs(dy)>Math.abs(dx)) {drag=null;return} if(Math.abs(dx)<9)return;drag.moved=true;wasDrag=true;cancelAnimationFrame(raf);raf=0;stage.classList.add('rotating');try{stage.setPointerCapture(e.pointerId)}catch(_){}}
position=drag.from-dx/Math.max(72,stage.clientWidth*.29);settleSelection(position,true);layout();
});
function endDrag(e,cancel=false){if(!drag||e.pointerId!==drag.id)return;const d=drag;drag=null;if(d.moved){const dx=e.clientX-d.x,dt=Math.max(50,performance.now()-d.start),boost=cancel?0:Math.max(-1.65,Math.min(1.65,-dx/dt*.42));animateTo(Math.round(position+boost));setTimeout(()=>wasDrag=false,120)}}
stage.addEventListener('pointerup',e=>endDrag(e));stage.addEventListener('pointercancel',e=>endDrag(e,true));
stage.addEventListener('keydown',e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();animateTo(Math.round(target)+(e.key==='ArrowRight'?1:-1))}});

function showcase(g,c){
 if(!G[g])return;
 if(!G[g].cats[c])c=Object.keys(G[g].cats)[0];
 const key=g+'|'+c+'|'+(G[g].cats[c]||[]).map(p=>p[0]+':'+p[2]+':'+p[3]).join(',');
 if(key===orbitKey)return;
 orbitGame=g;orbitCat=c;orbitKey=key;
 document.querySelectorAll('[data-orbit-game]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.orbitGame===g)));
 const categories=$('orbit-cats');categories.replaceChildren();
 for(const n of Object.keys(G[g].cats)){const b=document.createElement('button');b.type='button';b.textContent=n;b.setAttribute('aria-pressed',String(n===c));b.onclick=()=>catalogChoice(g,n);categories.append(b)}
 initOrbit();
}
function catalogChoice(g,c){
 cur=g;tab=c||Object.keys(G[g].cats)[0];$('gt').innerHTML='<span class="gt-ico"><img src="'+IM[G[g].s]+'" alt=""></span>'+G[g].n;$('shop').classList.add('on');draw();highlightGame();
 showcase(g,tab)
}
document.querySelectorAll('[data-orbit-game]').forEach(b=>b.onclick=()=>{let g=b.dataset.orbitGame;catalogChoice(g,g==='bs'||g==='cr'?'Пассы':'Золотой пропуск')});
window.__showcase=()=>({game:orbitGame,category:orbitCat,count:items.length,index});
window.__showCatalog=()=>{catalogChoice(orbitGame,orbitCat);$('shop').scrollIntoView({behavior:'smooth'})};

let lastFrame=-Infinity,visible=true,frameCount=0,modelRAF=0;
const observe=new IntersectionObserver(es=>{for(const e of es)visible=e.isIntersecting; if(visible)queueModelFrame()},{threshold:.03});observe.observe(pic);
function queueModelFrame(){if(!modelRAF&&visible&&!document.hidden)modelRAF=requestAnimationFrame(frameModels)}
function frameModels(t){
 modelRAF=0;if(!visible||document.hidden)return;
 if(!pic.classList.contains('scrolling')&&t-lastFrame>55){
  lastFrame=t;frameCount++;const ts=reduce.matches||document.documentElement.dataset.motion==='off'?0:t/1000;let moving=stage.classList.contains('rotating');
  nodes.forEach((b,j)=>{
    const a=(j-position)*Math.PI*2/items.length,c=b.querySelector('canvas'),isNear=Math.cos(a)>.2;
    if(c&&(!b.classList.contains('model-ready')||j===index||moving&&frameCount%2===0||isNear&&frameCount%3===0||frameCount%5===j%5)){
       if(window.__orbitModels?.render(c,orbitGame,items[j][0],ts,a,moving))b.classList.add('model-ready');
    }
  });
 } 
 if((!reduce.matches&&document.documentElement.dataset.motion!=='off')||nodes.some(b=>!b.classList.contains('model-ready')))queueModelFrame();
}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)queueModelFrame()});addEventListener('ph:v17prefs',queueModelFrame);
new MutationObserver(()=>queueModelFrame()).observe(stage,{attributes:true,attributeFilter:['data-position']});
queueModelFrame();

function highlightGame(){document.querySelectorAll('#gamesBox .game').forEach((el,i)=>el.classList.toggle('selected-game',Object.keys(G)[i]===cur))}
const previousOpen=openG;window.openG=function(k){if(!G[k]||!Object.keys(G[k].cats).length)return;previousOpen(k);highlightGame()};
const previousDraw=draw;window.draw=function(){previousDraw();if(cur&&tab)showcase(cur,tab);highlightGame()};
cur='bs';tab=G.bs.cats['Пассы']?'Пассы':Object.keys(G.bs.cats)[0];
catalogChoice(cur,tab);
let scrollTimer=0;addEventListener('scroll',()=>{pic.classList.add('scrolling');clearTimeout(scrollTimer);scrollTimer=setTimeout(()=>pic.classList.remove('scrolling'),150)},{passive:true});
const topNav=document.getElementById('links');
function scrollSection(hash){const el=document.querySelector(hash);if(!el)return;let h=document.querySelector('header').getBoundingClientRect().height;let top=hash==='#top'?0:Math.max(0,el.getBoundingClientRect().top+scrollY-h-12);window.scrollTo({top,behavior:reduce.matches?'auto':'smooth'});topNav?.querySelectorAll('a').forEach(a=>a.classList.toggle('selected',a.getAttribute('href')===(hash==='#shop'?'#games':hash)))}
document.addEventListener('click',e=>{const a=e.target.closest('a[href^="#"]');if(!a)return;let hash=a.getAttribute('href');if(['#top','#games','#help','#faq','#how','#shop'].includes(hash)){e.preventDefault();e.stopPropagation();if(hash==='#games'&&a.hasAttribute('onclick')&&a.textContent.trim()==='Гемы'){catalogChoice(orbitGame,'Гемы');scrollSection('#shop');return;}scrollSection(hash)}},true);
$('spot-catalog').onclick=()=>{window.__showCatalog?.();scrollSection('#shop')};
const styleControls=document.querySelector('main .appearance-switch');
if(styleControls){let b=document.createElement('button');b.id='catalog-vote';b.type='button';b.textContent='Голосование';b.onclick=()=>window.ThemeVote.open();styleControls.append(b)}
const tray=document.querySelector('#prof');if(tray&&styleControls){let x=styleControls.cloneNode(true);x.querySelector('#catalog-vote')?.remove();tray.append(x)}
const root=document.documentElement;
const surfaceKey='phonker-surface-style';
let surface='md3';
try{if(localStorage.getItem(surfaceKey)==='glass')surface='glass'}catch(_){}
if(tray){const controls=document.querySelector('main .surface-switch');if(controls)tray.append(controls.cloneNode(true))}
function applySurface(){
 const actual=root.dataset.version==='legacy'?'glass':surface;
 const changed=root.dataset.style!==actual;
 root.dataset.style=actual;
 document.querySelectorAll('[data-surface-choice]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.surfaceChoice===surface)));
 if(changed){
  if(actual==='md3')window.PhGlass?.setMode('fast');
  window.dispatchEvent(new CustomEvent('ph:style',{detail:actual}));
 }
}
document.querySelectorAll('[data-surface-choice]').forEach(b=>b.onclick=()=>{
 if(root.dataset.version==='legacy')return;
 surface=b.dataset.surfaceChoice==='glass'?'glass':'md3';
 try{localStorage.setItem(surfaceKey,surface)}catch(_){}
 applySurface();
});
function applyStyle(v){
 const old=v==='glass',changed=root.dataset.version!==(old?'legacy':'modern');root.dataset.version=old?'legacy':'modern';
 document.querySelectorAll('.legacy-home').forEach(e=>e.hidden=!old);
 document.querySelectorAll('link[rel=stylesheet]').forEach(l=>{if(/(?:release-style|motion-v24)\.css/.test(l.getAttribute('href')))l.disabled=old});
 const legacy=$('legacy-style');if(legacy)legacy.disabled=!old;
 if(changed)$('shop').classList.toggle('on',!old);
 const games=$('games');games.querySelector('h2').textContent=old?'Выбери игру':'Каталог товаров';games.querySelector('.sub').textContent=old?'Откроем актуальные цены и товары.':'Выбери игру и категорию товаров.';
 document.querySelectorAll('[data-style-choice]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.styleChoice===v)));
 applySurface();
}
document.querySelectorAll('[data-style-choice]').forEach(b=>b.onclick=()=>window.ThemeVote.choose(b.dataset.styleChoice));
applyStyle('md3');window.ThemeVote.start({applyStyle,openLogin:()=>{panel('prof')}});
})()
