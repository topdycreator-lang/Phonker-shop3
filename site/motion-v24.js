window.__V23_STILL='backdrop.webp';window.__V23_ANIM='backdrop-motion.webp';
(()=>{
'use strict';
const d=document,D=d.documentElement,$=id=>d.getElementById(id),pic=$('feature-picture'),grid=$('grid'),info=d.querySelector('.feature-info');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const motion=()=>D.dataset.motion!=='off'&&!reduced.matches;
const vibe=()=>window.PhV17?.prefs?.().haptic!==false;
let lastPulse=0;
window.__v23Haptic=function(kind='selection'){
 if(!vibe()||d.hidden)return;
 const now=performance.now();if(kind==='selection'&&now-lastPulse<42)return;lastPulse=now;
 try{const h=window.Telegram?.WebApp?.HapticFeedback;if(h&&window.Telegram.WebApp.isVersionAtLeast?.('6.1')){if(kind==='selection')h.selectionChanged();else if(kind==='success')h.notificationOccurred('success');else h.impactOccurred(kind==='heavy'?'heavy':'light');return}}catch(_){}
 try{navigator.vibrate?.(kind==='success'?[15,25,24]:kind==='heavy'?24:kind==='medium'?14:7)}catch(_){}
};
const studio=d.createElement('div');studio.className='v23-studio';studio.setAttribute('aria-hidden','true');
// The art is a full-bleed background, not an img inheriting product image max-width.
studio.style.setProperty('--studio-still','url("'+window.__V23_STILL+'")');
studio.style.setProperty('--studio-motion','url("'+window.__V23_ANIM+'")');
pic.prepend(studio);
new IntersectionObserver(es=>{for(const e of es)pic.classList.toggle('v23-active',e.isIntersecting)},{threshold:.1}).observe(pic);
const line=d.createElement('div');line.className='v23-dial-control';const caption=d.createElement('span');caption.textContent='Плавная витрина · свайпни';const toggle=d.createElement('button');toggle.type='button';toggle.textContent='Вибрация';toggle.setAttribute('aria-label','Переключить тактильный отклик');const movement=d.createElement('button');movement.type='button';movement.textContent='Анимация';movement.setAttribute('aria-label','Переключить анимации');const sync=()=>{toggle.setAttribute('aria-pressed',String(vibe()));movement.setAttribute('aria-pressed',String(motion()));movement.disabled=reduced.matches};toggle.onclick=()=>{window.PhV17?.setHaptic?.(!vibe());sync()};movement.onclick=()=>{window.PhV17?.setMotion?.(!motion());sync()};line.append(caption,movement,toggle);$('orbit-switcher').after(line);sync();addEventListener('ph:v17prefs',sync);
function perkList(name,desc,price,game){
 const rawName=name;name=String(name).replace(/Пасс Рояль/ig,'Pass Royale').replace(/\(\s*8\s*(?:шт\.?|штук)?\s*\)/ig,' x8').trim();const gem=name.match(/(?:Гемы|Gems)\s*[x×]\s*(\d+)/i),bundle=/[x×]\s*8\s*$/i.test(name);
 if(gem){const n=Number(gem[1]);return [n.toLocaleString('ru-RU')+' гемов',price>0?(price/n).toLocaleString('ru-RU',{maximumFractionDigits:2})+' ₽ / гем':'Гемы для игры']}
 if(bundle){let base=name.replace(/\s*[x×]\s*8\s*$/i,'').trim(),baseP=Object.values(G[game]?.cats||{}).flat().find(p=>p[0]===base);let saving=baseP?Math.round((1-price/(8*baseP[2]))*100):0;return ['8 пропусков',Math.round(price/8)+' ₽ / шт.',saving>0?'−'+saving+'% к 8 отдельно':'Набор']}
 if(name==='Pass Case')return ['3 возможных пасса','33,3% на каждый','3D-превью'];
 if(name==='Brawl Pass')return ['Базовый пропуск','Награды сезона'];
 if(name==='Brawl Pass Plus')return ['Версия Plus','Награды сезона'];
 if(name==='Pro Pass')return ['Версия Pro','Отдельный пропуск'];
 if(/Оба Френка/i.test(name)){let single=G[game]?.cats?.['Особые акции']?.find(p=>p[0]==='Синий Френк');return ['2 варианта',single&&2*single[2]>price?'−'+(2*single[2]-price)+' ₽ к двум отдельно':'Особая акция']}
 if(/Френк/i.test(name))return ['Особая акция',name.startsWith('Синий')?'Синий вариант':'Красный вариант'];
 if(/Pass Royale/i.test(name))return ['Пропуск Royale','Награды сезона'];
 if(/Золотой пропуск|Gold Pass/i.test(name))return ['Gold Pass','Награды сезона'];
 return [String(desc||'Товар').slice(0,40)];
}
function fill(el,values){const nodes=values.map(value=>{let s=d.createElement('span'),i=d.createElement('i');i.setAttribute('aria-hidden','true');s.append(i,d.createTextNode(value));return s});el.replaceChildren(...nodes)}
const perks=d.createElement('div');perks.className='v23-perks';perks.setAttribute('aria-label','Преимущества товара');$('feature-description').after(perks);
let lastKey='';
function productMotion(el,name,idx=0){if(!motion()||!el?.animate)return;const gem=/Гемы|Gems/i.test(name),box=/Case|x8|×8/i.test(name);let frames=gem?[{transform:'translateY(12px) scale(.91) rotate(-3deg)',opacity:.78},{transform:'translateY(-4px) scale(1.04) rotate(1deg)',offset:.72},{transform:'none',opacity:1}]:box?[{transform:'translateY(9px) scale(.9) rotate(-4deg)',opacity:.8},{transform:'rotate(2deg) scale(1.03)',offset:.72},{transform:'none',opacity:1}]:[{transform:'translateX(-11px) rotate(-5deg) scale(.95)',opacity:.75},{transform:'translateX(2px) rotate(1deg)',offset:.74},{transform:'none',opacity:1}];el.animate(frames,{duration:470,delay:Math.min(idx,4)*38,easing:'cubic-bezier(.22,.75,.2,1)',fill:'none'})}
function updateFeature(){const q=window.__showcase?.();if(!q)return;let p=G[q.game]?.cats?.[q.category]?.[q.index];if(!p){perks.replaceChildren();return;}let key=q.game+'|'+q.category+'|'+p[0]+'|'+p[2];if(key===lastKey)return;lastKey=key;fill(perks,perkList(p[0],p[1],Number(p[2]),q.game));if(motion()){for(const [i,n] of [...perks.children].entries())n.animate([{opacity:.3,transform:'translateY(5px) scale(.92)'},{opacity:1,transform:'none'}],{duration:320,delay:i*55,easing:'ease-out'});for(const n of [$('feature-name'),$('feature-price'),$('feature-description')]){n.getAnimations().filter(a=>a.id==='v23-info').forEach(a=>a.cancel());const a=n.animate([{opacity:.5,transform:'translateY(6px)'},{opacity:1,transform:'none'}],{duration:260,easing:'cubic-bezier(.2,.8,.2,1)'});a.id='v23-info'}let front=pic.querySelector('.orbit-product.front .orbit-model-canvas');if(front)productMotion(front,p[0]);}}
new MutationObserver(updateFeature).observe($('feature-name'),{childList:true,subtree:true,characterData:true});updateFeature();
const seen=new WeakSet(),observer=new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting)continue;const el=e.target;observer.unobserve(el);if(seen.has(el))continue;seen.add(el);el.classList.add('v23-seen');if(!motion())continue;const name=el.querySelector('h4')?.textContent||el.querySelector('b')?.textContent||'';const art=el.querySelector('.item-art img');if(art)productMotion(art,name,Number(el.dataset.v23Order)||0);el.animate([{opacity:.78,transform:'translateY(11px)'},{opacity:1,transform:'none'}],{duration:320,delay:Math.min(Number(el.dataset.v23Order)||0,4)*35,easing:'ease-out'});const tags=el.querySelectorAll('.v23-perks span');tags.forEach((s,i)=>s.animate([{opacity:.25,transform:'translateY(5px)'},{opacity:1,transform:'none'}],{duration:350,delay:60+i*50,easing:'ease-out'}))}},{threshold:.18});
let scheduled=false;
function cards(){scheduled=false;const rows=G[cur]?.cats?.[tab]||[];[...grid.querySelectorAll('.item')].forEach((el,i)=>{if(!el.querySelector('.v23-perks')){let name=el.querySelector('h4')?.textContent;let p=rows.find(p=>p[0]===name);if(!p)return;let b=d.createElement('div');b.className='v23-perks';fill(b,perkList(name,p[1],Number(p[2]),cur));const desc=el.querySelector('p');if(desc)desc.after(b);else el.append(b)}el.dataset.v23Order=i;if(!seen.has(el))observer.observe(el)});d.querySelectorAll('.feat,.game,.bn').forEach((el,i)=>{el.dataset.v23Order=i%4;if(!seen.has(el))observer.observe(el)})}
function queue(){if(!scheduled){scheduled=true;requestAnimationFrame(cards)}}new MutationObserver(queue).observe(grid,{childList:true,subtree:true});cards();
})();

(() => {
 let tries=0,done=false;
 function update(){
  if(done||tries++>40)return;
  const c=document.createElement('canvas');c.width=312;c.height=288;
  if(window.__orbitModels?.render(c,'bs','Pass Case',0,.1,false)){
   const art=c.toDataURL('image/png');done=true;
   if(window.PHONKER_ART)window.PHONKER_ART['bs|Pass Case']=art;if(window.__multiArt)window.__multiArt['bs|Pass Case']=art;
   document.querySelectorAll('#grid .item').forEach(el=>{if(el.querySelector('h4')?.textContent==='Pass Case'){const im=el.querySelector('.item-art img');if(im)im.src=art}});
  }else setTimeout(update,100);
 }update();
})();
