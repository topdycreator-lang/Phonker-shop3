(()=>{
const disc=document.getElementById('orbit-disc'),stage=document.getElementById('orbit-stage'),pic=document.getElementById('feature-picture');if(!disc||!stage||!pic)return;
const can=document.createElement('canvas');can.className='tray-model-ps1';can.width=200;can.height=115;can.setAttribute('aria-hidden','true');disc.replaceChildren(can);disc.classList.add('real-tray');const ctx=can.getContext('2d',{alpha:true});ctx.imageSmoothingEnabled=false;
const atlas=new Image();atlas.src=window.__V24_TRAY_ATLAS||'tray-atlas.webp';let last=-1,queued=false,visible=true;
function frame(){queued=false;if(!visible||document.hidden||!atlas.complete||!atlas.naturalWidth)return;const deg=parseFloat(disc.style.getPropertyValue('--turn'))||0;const i=((Math.round(deg/5)%72)+72)%72;if(i===last)return;last=i;ctx.clearRect(0,0,200,115);ctx.drawImage(atlas,i%8*200,Math.floor(i/8)*115,200,115,0,0,200,115);can.dataset.angle=String(Math.round(deg));can.dataset.frame=i;can.dataset.triangles='1932'}
function schedule(){if(!queued){queued=true;requestAnimationFrame(frame)}}
atlas.onload=schedule;new MutationObserver(schedule).observe(disc,{attributes:true,attributeFilter:['style']});
new IntersectionObserver(es=>{for(const e of es)visible=e.isIntersecting;if(visible){last=-1;schedule()}},{threshold:.02}).observe(pic);
addEventListener('visibilitychange',schedule);window.__tray3d={draw:schedule,source:'Original Blender model',frames:72};schedule();
})();
