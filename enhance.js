/* V17 UX features. No payment, prices, odds, authentication or server data mutation. */
(() => {
 'use strict';
 if(window.PhV17)return;
 const D=document,root=D.documentElement,$=id=>D.getElementById(id);
 const store=(k,v)=>{try{localStorage.setItem('ph-v17-'+k,JSON.stringify(v))}catch(_){}};
 const get=(k,f)=>{try{return JSON.parse(localStorage.getItem('ph-v17-'+k))??f}catch(_){return f}};
 const defaults={density:'normal',large:false,contrast:false,motion:!matchMedia('(prefers-reduced-motion: reduce)').matches,bg:true,haptic:true,systemTheme:false};
 let prefs={...defaults,...get('prefs',{})},recent=get('recent',[]),compare=[],sort='default',budget='all',mode='catalog',inspector=null,refreshing=false;
 const create=(tag,cls='',text='')=>{let e=D.createElement(tag);if(cls)e.className=cls;if(text)e.textContent=text;return e};
 const button=(label,fn,cls='v17-btn')=>{let b=create('button',cls,label);b.type='button';b.addEventListener('click',fn);return b};
 const money=n=>Number(n).toLocaleString('ru-RU')+' ₽';
 const notify=s=>{if(typeof toast==='function')toast(s);else{let n=$('v17-status');if(n)n.textContent=s}};
 const products=()=>{try{return Object.keys(G).flatMap(g=>Object.entries(G[g].cats).flatMap(([t,arr])=>arr.map((p,i)=>({g,t,p,i,id:g+'|'+t+'|'+p[0]}))))}catch(_){return[]}};
 const resolve=id=>products().find(x=>x.id===id);
 const selected=()=>{try{const a=window.__showcase?.();return a?products().find(x=>x.g===a.game&&x.t===a.category&&x.i===a.index):null}catch(_){return null}};
 const thumb=(row)=>{const a=create('img','v17-thumb');a.alt=row.p[0];a.decoding='async';try{a.src=window.__marketArt?.(row.g,row.p[0])||icon(row.g,row.p[0])}catch(_){}return a};
 const themeQuery=matchMedia('(prefers-color-scheme: dark)');
 function applyPrefs(){
  root.dataset.density=prefs.density;root.dataset.largeText=prefs.large?'yes':'no';root.dataset.contrast=prefs.contrast?'high':'normal';root.dataset.motion=prefs.motion?'on':'off';root.dataset.bgFx=prefs.bg?'on':'off';
  store('prefs',prefs);
  if(prefs.systemTheme&&typeof setTheme==='function')setTheme(themeQuery.matches?'dark':'light');
  dispatchEvent(new CustomEvent('ph:v17prefs',{detail:{...prefs}}));
 }
 themeQuery.addEventListener?.('change',()=>{if(prefs.systemTheme&&typeof setTheme==='function')setTheme(themeQuery.matches?'dark':'light')});
 function remember(r){if(!r)return;recent=[r.id,...recent.filter(id=>id!==r.id)].slice(0,8);store('recent',recent);updateBadges()}
 function updateBadges(){const b=$('v17-compare');if(b)b.textContent='Сравнение'+(compare.length?' · '+compare.length:'');const h=$('v17-recent');if(h)h.textContent='Недавние'+(recent.length?' · '+recent.length:'')}
 function copy(text){if(navigator.clipboard?.writeText)return navigator.clipboard.writeText(text).then(()=>notify('Скопировано')).catch(()=>fallback());return fallback();function fallback(){const ta=create('textarea');ta.value=text;ta.style.cssText='position:fixed;left:8px;top:8px;opacity:.001';D.body.append(ta);ta.select();let ok=false;try{ok=D.execCommand('copy')}catch(_){}ta.remove();if(ok)notify('Скопировано');else{const f=create('textarea','v17-copy');f.value=text;f.readOnly=true;dialog('Скопируй текст',f);f.select()}}}
 function productText(r){return G[r.g].n+' · '+r.p[0]+'\n'+r.p[1]+'\n'+money(r.p[2])}
 function addRow(row){
  // Call the original checkout/cart entry point with its original index, not a sorted index.
  if(!row)return;remember(row);
  const oldG=cur,oldT=tab;try{cur=row.g;tab=row.t;add(row.i)}finally{cur=oldG;tab=oldT}
 }
 let dlg=create('dialog','v17-dialog');dlg.id='v17-dialog';dlg.setAttribute('aria-labelledby','v17-dialog-title');
 const inner=create('section','v17-dialog-content'),head=create('div','v17-dialog-head'),title=create('h2','', 'Настройки');title.id='v17-dialog-title';
 const closeBtn=button('×',()=>close(),'v17-close');closeBtn.setAttribute('aria-label','Закрыть окно');
 head.append(title,closeBtn);const content=create('div','v17-dialog-body');inner.append(head,content);dlg.append(inner);D.body.append(dlg);
 let previousFocus=null;
 function stopInspector(){if(inspector){inspector.stop();inspector=null}}
 function close(){stopInspector();if(dlg.open){if(typeof dlg.close==='function')dlg.close();else dlg.removeAttribute('open')}previousFocus?.focus?.({preventScroll:true});previousFocus=null}
 dlg.addEventListener('close',stopInspector);dlg.addEventListener('cancel',e=>{e.preventDefault();close()});dlg.addEventListener('click',e=>{if(e.target===dlg)close()});
 function dialog(name,node){stopInspector();title.textContent=name;content.replaceChildren(node);if(!dlg.open){previousFocus=D.activeElement;if(typeof dlg.showModal==='function')dlg.showModal();else dlg.setAttribute('open','')}closeBtn.focus({preventScroll:true})}
 function switchRow(label,description,value,onchange){let l=create('label','v17-toggle-row'),txt=create('span');txt.append(create('b','',label),create('small','',description));let i=create('input');i.type='checkbox';i.checked=Boolean(value);i.addEventListener('change',()=>onchange(i.checked));l.append(txt,i);return l}
 function field(label,control){let l=create('label','v17-field');l.append(create('span','',label),control);return l}
 function selectBox(options,value,fn){let s=create('select','v17-field-control');for(const [v,t] of options){let o=create('option','',t);o.value=v;s.append(o)}s.value=value;s.addEventListener('change',()=>fn(s.value));return s}
 function settings(){
  const box=create('div','v17-settings');
  box.append(create('h3','','Внешний вид и скорость'));
  box.append(field('Карточки товаров',selectBox([['normal','Обычные'],['compact','Компактные']],prefs.density,v=>{prefs.density=v;applyPrefs()})));
  const ctl=(k,label,desc)=>switchRow(label,desc,prefs[k],v=>{prefs[k]=v;applyPrefs()});
  box.append(ctl('large','Крупный текст','Удобнее читать с телефона'),ctl('contrast','Высокий контраст','Ярче границы и надписи'),ctl('motion','Анимации витрины','Выключи ради экономии ресурсов'),ctl('bg','3D-фигурки на фоне','Отключи фон на слабом устройстве'),ctl('haptic','Тактильная отдача','Короткая вибрация, если телефон поддерживает'),ctl('systemTheme','Тема как в системе','Светлая или тёмная автоматически'));
  box.append(button('Сбросить настройки',()=>{prefs={...defaults};applyPrefs();settings()}));
  dialog('Настройки магазина',box);
 }
 function toggleCompare(r){if(compare.includes(r.id))compare=compare.filter(id=>id!==r.id);else{if(compare.length>=3){notify('Можно сравнить до трёх товаров');return}compare.push(r.id)}updateBadges();decorateCompare()}
 function decorateCompare(){D.querySelectorAll('[data-v17-compare-id]').forEach(b=>{let active=compare.includes(b.dataset.v17CompareId);b.setAttribute('aria-pressed',String(active));b.textContent=active?'✓ В сравнении':'Сравнить'})}
 function comparison(){
  const rows=compare.map(resolve).filter(Boolean),box=create('div','v17-compare-list');
  if(!rows.length){box.append(create('p','','Добавь до трёх товаров кнопкой «Сравнить» в каталоге.'));dialog('Сравнение товаров',box);return}
  const min=Math.min(...rows.map(x=>+x.p[2]));
  for(const r of rows){let item=create('article','v17-compare-row');let body=create('div');body.append(create('h3','',r.p[0]),create('small','',G[r.g].n+' · '+r.t),create('p','',r.p[1]),create('b','',money(r.p[2])),create('small','',+r.p[2]===min?'Самая низкая цена среди выбранных':'На '+money(+r.p[2]-min)+' дороже'));let remove=button('Убрать',()=>{toggleCompare(r);comparison()});item.append(thumb(r),body,remove);box.append(item)}
  box.append(button('Очистить сравнение',()=>{compare=[];updateBadges();decorateCompare();comparison()}));dialog('Сравнение товаров',box)
 }
 function history(){
  let box=create('div','v17-recent-list');let rows=recent.map(resolve).filter(Boolean);if(!rows.length)box.append(create('p','','Просмотренные товары появятся здесь. История только на этом устройстве.'));for(const r of rows){const b=button('',()=>details(r),'v17-recent-row');const name=create('span','',r.p[0]);name.append(create('small','',G[r.g].n));b.append(thumb(r),name,create('b','',money(r.p[2])));box.append(b)}
  if(rows.length)box.append(button('Очистить историю',()=>{recent=[];store('recent',recent);updateBadges();history()}));dialog('Недавние товары',box)
 }
 function details(r){
  if(!r)return;remember(r);const box=create('div','v17-details');let visual=create('div','v17-viewer'),image=thumb(r),can=create('canvas','v17-inspect');can.width=240;can.height=220;can.setAttribute('aria-label','Трёхмерная модель '+r.p[0]);can.tabIndex=0;
  visual.append(image,can);let rotation=.4,zoom=100,auto=prefs.motion,drag=null,stopped=false,raf=0,last=0;
  let zoomCtl=create('input');zoomCtl.type='range';zoomCtl.min='75';zoomCtl.max='140';zoomCtl.value='100';zoomCtl.setAttribute('aria-label','Масштаб модели');
  function drawOnce(t=0){if(stopped)return;let ok=false;try{ok=window.__orbitModels?.render(can,r.g,r.p[0],t,rotation,false)}catch(_){}can.style.opacity=ok?'1':'0';image.style.opacity=ok?'0':'1';can.style.transform=image.style.transform='scale('+zoom/100+')'}
  function frame(t){if(stopped)return;if(t-last>85){if(auto&&!drag)rotation+=.07;drawOnce(auto?t/1000:0);last=t}raf=requestAnimationFrame(frame)}
  zoomCtl.oninput=()=>{zoom=Number(zoomCtl.value);drawOnce(0)};
  const spin=button(auto?'Пауза':'Вращать',()=>{auto=!auto;spin.textContent=auto?'Пауза':'Вращать';drawOnce(0)});
  const reset=button('Сбросить вид',()=>{rotation=.4;zoom=100;zoomCtl.value='100';drawOnce(0)});
  can.addEventListener('pointerdown',e=>{drag={x:e.clientX,rot:rotation};try{can.setPointerCapture(e.pointerId)}catch(_){}});
  can.addEventListener('pointermove',e=>{if(drag){rotation=drag.rot+(e.clientX-drag.x)*.02;drawOnce(0)}});
  for(const n of ['pointerup','pointercancel','lostpointercapture'])can.addEventListener(n,()=>drag=null);
  can.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();rotation+=(e.key==='ArrowLeft'?-1:1)*.35;drawOnce(0)}});
  let controls=create('div','v17-inline');controls.append(spin,reset);
  let group=create('div','v17-inline');const buy=button('В корзину',()=>{close();addRow(r)},'v17-btn v17-primary');
  group.append(buy,button('Скопировать товар',()=>copy(productText(r))),button(compare.includes(r.id)?'Убрать из сравнения':'Сравнить',()=>{toggleCompare(r);details(r)}));
  box.append(visual,create('small','v17-status','Поверни модель пальцем или стрелками'),controls,field('Масштаб',zoomCtl),create('p','',G[r.g].n+' · '+r.t),create('p','',r.p[1]),create('h3','',money(r.p[2])),group);
  dialog(r.p[0],box);inspector={stop(){stopped=true;cancelAnimationFrame(raf)}};drawOnce();raf=requestAnimationFrame(frame);
 }
 const shop=$('shop'),tabs=$('tabs'),grid=$('grid'),search=$('quick-search');
 function buildTools(){
  const pills=create('div','v17-utilities');pills.id='v17-utilities';
  let st=button('⚙ Настройки',settings);st.id='v17-settings';let cm=button('Сравнение',comparison);cm.id='v17-compare';let hist=button('Недавние',history);hist.id='v17-recent';pills.append(st,cm,hist);
  const searchRow=D.querySelector('.quickbar');if(searchRow)searchRow.before(pills);else $('orbit-switcher')?.before(pills);updateBadges();
  const prof=$('prof');prof?.append(button('Настройки магазина',()=>{panel();settings()}));
  if(tabs&&grid){
   let bar=create('div','v17-filter'),crumb=create('p','v17-breadcrumb'),result=create('span','v17-result');bar.id='v17-filter';crumb.id='v17-crumb';result.id='v17-count';result.setAttribute('aria-live','polite');
   let order=selectBox([['default','По умолчанию'],['asc','Сначала дешевле'],['desc','Сначала дороже'],['name','По названию']],sort,v=>{sort=v;filterCards()});order.id='v17-sort';order.setAttribute('aria-label','Сортировка товаров');
   let cost=selectBox([['all','Любая цена'],['300','До 300 ₽'],['500','До 500 ₽'],['1000','До 1000 ₽'],['2000','До 2000 ₽']],budget,v=>{budget=v;filterCards()});cost.id='v17-budget';cost.setAttribute('aria-label','Бюджет');
   let reset=button('Сбросить',()=>{sort='default';budget='all';order.value=sort;cost.value=budget;filterCards()});
   let row=create('div','v17-filter-controls');row.append(order,cost,reset);bar.append(crumb,row,result);tabs.after(bar);
   let empty=create('div','v17-empty','Нет товаров по выбранному бюджету. Измени фильтр или сбрось его.');empty.id='v17-empty';empty.hidden=true;grid.after(empty);
  }
  let info=$('feature-name');if(info){let b=button('3D-просмотр',()=>details(selected()),'v17-btn v17-inspect-btn');b.id='v17-feature-details';const actions=$('feature-add')?.parentElement;actions?.after(b)}
  if(search){
   let box=search.parentElement;let clear=button('×',()=>{search.value='';search.dispatchEvent(new Event('input',{bubbles:true}));search.focus()},'v17-search-clear');clear.id='v17-clear-search';clear.setAttribute('aria-label','Очистить поиск');box.append(clear);
   const suggestions=create('div','v17-suggestions');suggestions.append(create('small','','Популярное:'));for(let q of ['Brawl Pass Plus','Гемы','Пасс Рояль','Золотой пропуск'])suggestions.append(button(q,()=>{search.value=q;search.dispatchEvent(new Event('input',{bubbles:true}));search.focus()},'v17-chip'));
   searchRow?.after(suggestions);
   const old=search.oninput;const aliases={'бп':'brawl pass','бп+':'brawl pass plus','бравл пасс':'brawl pass','пасс рояль':'pass royale','рояль':'royale','голд пасс':'золотой пропуск','кок':'clash of clans','крэ':'clash royale','бс':'brawl stars'};
   if(old)search.oninput=function(e){let q=search.value,alias=aliases[q.trim().toLowerCase()];if(alias){search.value=alias;old.call(search,e);search.value=q;const res=$('quick-results');if(!res?.querySelector('.qres'))old.call(search,e)}else old.call(search,e);clear.hidden=!search.value};
   clear.hidden=!search.value;
   D.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();search.scrollIntoView({block:'center'});search.focus()}else if(e.key==='Escape'&&D.activeElement===search){$('quick-results')?.classList.remove('on');search.blur()}});
  }
  const faq=$('faqBox');if(faq){let input=create('input','v17-faq-search');input.type='search';input.placeholder='Найти ответ…';input.setAttribute('aria-label','Поиск по вопросам');faq.before(input);input.oninput=()=>{let q=input.value.toLowerCase().trim();[...faq.children].forEach(n=>n.hidden=!n.textContent.toLowerCase().includes(q))}}
  const cart=$('cart');if(cart){
   let row=create('div','v17-cart-tools');let sum=create('p','v17-status');sum.id='v17-cart-count';
   let copyB=button('Скопировать список',()=>{try{const rows=Object.values(C);if(!rows.length)return notify('Корзина пуста');copy(rows.map(x=>x.n+' × '+x.q+' = '+money(x.p*x.q)).join('\n')+'\nИтого: '+$('sum').textContent)}catch(_){}});copyB.id='v17-cart-copy';
   let clear=button('Очистить',()=>{if(!Object.keys(C).length)return;const box=create('div');box.append(create('p','','Удалить все товары из корзины?'),button('Да, очистить',()=>{if(typeof PAYTX!=='undefined'&&PAYTX){notify('Сначала завершите текущую оплату');close();return}for(const id of Object.keys(C))delete C[id];sv();upd();close();notify('Корзина очищена')},'v17-btn v17-danger'),button('Отмена',close));dialog('Очистка корзины',box)});clear.id='v17-cart-clear';
   row.append(copyB,clear);$('list')?.after(sum,row);
   const list=$('list');if(list)new MutationObserver(cartState).observe(list,{childList:true});
   cartState();
  }
  let up=button('↑',()=>scrollTo({top:0,behavior:prefs.motion?'smooth':'instant'}),'v17-up');up.id='v17-up';up.setAttribute('aria-label','Наверх');up.hidden=true;D.body.append(up);
  const progress=create('div','v17-progress');progress.setAttribute('aria-hidden','true');D.body.append(progress);
  const updateScroll=()=>{up.hidden=scrollY<550;let m=Math.max(1,D.documentElement.scrollHeight-innerHeight);progress.style.transform='scaleX('+Math.min(1,scrollY/m)+')'};
  addEventListener('scroll',updateScroll,{passive:true});addEventListener('resize',updateScroll,{passive:true});updateScroll();
  const status=create('div','v17-offline','Нет подключения к интернету. Проверь сеть перед заказом.');status.id='v17-status';status.setAttribute('role','status');D.body.append(status);
  function online(){status.hidden=navigator.onLine!==false}addEventListener('online',online);addEventListener('offline',online);online();
 }
 function cartState(){try{const rows=Object.values(C);const q=rows.reduce((n,x)=>n+Number(x.q||0),0);$('v17-cart-count').textContent=rows.length+' позиций · '+q+' шт.';for(const id of ['v17-cart-copy','v17-cart-clear'])$(id).disabled=!rows.length;D.querySelectorAll('#cart .qty').forEach(el=>{let buttons=el.querySelectorAll('button');if(buttons[0])buttons[0].setAttribute('aria-label','Уменьшить количество');if(buttons[1])buttons[1].setAttribute('aria-label','Увеличить количество')})}catch(_){}}
 function filterCards(){
  if(!grid)return;let cards=[...grid.querySelectorAll('.item')];if(sort==='asc'||sort==='desc')cards.sort((a,b)=>(Number(a.dataset.price)-Number(b.dataset.price))*(sort==='asc'?1:-1));else if(sort==='name')cards.sort((a,b)=>a.querySelector('h4').textContent.localeCompare(b.querySelector('h4').textContent,'ru'));else cards.sort((a,b)=>Number(a.dataset.v17Order)-Number(b.dataset.v17Order));
  let n=0;for(const card of cards){card.hidden=budget!=='all'&&Number(card.dataset.price)>Number(budget);if(!card.hidden)n++;grid.append(card)}
  if($('v17-count'))$('v17-count').textContent='Показано '+n+' из '+cards.length;
  if($('v17-empty'))$('v17-empty').hidden=!!n||!cards.length;
 }
 function enhanceCards(){
  if(refreshing||!grid)return;refreshing=true;
  try{
   let list=products().filter(x=>x.g===cur&&x.t===tab);
   if($('v17-crumb'))$('v17-crumb').textContent=(G[cur]?.n||'')+' / '+(tab||'');
   for(const [i,card] of [...grid.querySelectorAll('.item')].entries()){
    const n=card.querySelector('h4')?.textContent,r=list.find(x=>x.p[0]===n)||list[i];if(!r)continue;
    card.dataset.price=String(r.p[2]);card.dataset.v17Order=String(r.i);
    if(card.querySelector('.v17-card-actions'))continue;
    let actions=create('div','v17-card-actions');let more=button('Подробнее',()=>details(r),'v17-card-btn');let cmp=button('Сравнить',()=>toggleCompare(r),'v17-card-btn');cmp.dataset.v17CompareId=r.id;actions.append(more,cmp);card.append(actions);
    const art=card.querySelector('.item-art');if(art){art.tabIndex=0;art.setAttribute('role','button');art.setAttribute('aria-label','Подробнее: '+r.p[0]);art.onclick=()=>details(r);art.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();details(r)}}}
   }
   filterCards();decorateCompare();
  }finally{refreshing=false}
 }
 buildTools();applyPrefs();
 let prevDraw=window.draw;if(typeof prevDraw==='function')window.draw=function(){let v=prevDraw.apply(this,arguments);enhanceCards();return v};enhanceCards();
 D.addEventListener('click',e=>{
  if(!e.isTrusted)return;const b=e.target.closest?.('button,a,[role=button]');if(!b||b.disabled)return;
  if(prefs.haptic&&!b.matches('#feature-next,#feature-prev,.orbit-product,.feature-dot')&&!b.closest('.v23-dial-control')){window.__v23Haptic?.('light')}
  if(b.matches('#feature-next,#feature-prev,.orbit-product,.feature-dot'))setTimeout(()=>remember(selected()),220);
  if(b.matches('#feature-add'))remember(selected());
 },{capture:true,passive:true});
 window.PhV17={setHaptic:value=>{prefs.haptic=!!value;applyPrefs()},setMotion:value=>{prefs.motion=!!value;applyPrefs()},prefs:()=>({...prefs}),products:()=>products().length,settings,details,comparison,history,filter:filterCards};
})();
