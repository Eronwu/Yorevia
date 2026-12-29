import {isDemo,rpc} from './bridge.js';
import {dateEvidence,dateLabel,escapeHTML as e} from './domain.js';
import {t,translateError} from './i18n.js';
import {icon} from './icons.js';
import type {AssetDetail,Timeline} from './types.js';

interface ViewerOptions {
  modal:HTMLDialogElement;
  id:string;
  scope:{vault_session?:string};
  timeline?:()=>Timeline;
  loadMore:()=>Promise<void>;
  hydrate:()=>Promise<void>;
  dateChanged:()=>Promise<void>;
}

function viewerStage(a:AssetDetail) {
  if(a.kind==='note')return `<pre class="viewer-note" tabindex="0">${e(a.note_text||t('这份文字是空的。'))}</pre>`;
  if(!(a.thumb||a.remote_photo))return `<div class="viewer-missing">${icon('photo')}${e(t('暂时没有预览'))}</div>`;
  return `<div class="viewer-stage">
    <img class="detail-photo" draggable="false" ${a.remote_photo?'data-remote-photo="1"':''} data-variant="detail"
      data-media="${e(a.id)}" alt="${e(a.title)}">
    <p data-photo-status role="status"></p>
    <button class="button secondary small" data-action="retry-remote-photo" hidden>${e(a.remote_photo?t('重试网盘预览'):t('重试预览'))}</button>
  </div>`;
}

function viewerInfo(a:AssetDetail) {
  const faces=Array.from(new Map(a.faces.map(f=>[f.person_id,f])).values());
  return `<aside class="viewer-info">
    <div class="asset-meta">
      <strong>${e(dateLabel(a.captured_at))}</strong>
      <span>${e(a.captured_at?dateEvidence(a.date_source):t('日期待确认'))}</span>
    </div>
    ${a.kind==='video'?`<p class="hint">${e(t('视频仅显示预览帧。'))}</p>`:''}
    ${!isDemo?`<details class="viewer-date"><summary>${e(t('修正日期'))}</summary>
      <form class="date-correction"><label>${e(t('发生日期'))}
        <input id="corrected-date" type="date" value="${e(a.captured_at?.slice(0,10)||'')}"></label>
        <button class="button secondary small" type="submit" data-save-date>${e(t('保存日期'))}</button>
      </form></details>`:''}
    <div class="detail-faces">${faces.map(f=>`<button class="face-chip" data-person="${e(f.person_id)}">
      <span class="avatar small-avatar">${f.id?`<img data-face="${e(f.id)}" alt="">`:e(f.name.slice(0,1))}</span>
      ${e(f.name||t("未命名人物"))}</button>`).join('')}</div>
    ${isDemo?'':`<button class="button primary" data-write-for="${e(a.id)}">${icon('stories')}${e(t('写下这段故事'))}</button>`}
    <div class="detail-stories">${a.stories.map(story=>`<article>
      <small>${e(dateLabel(story.happened_at))}</small><h3>${e(story.title)}</h3><p>${e(story.body)}</p>
      <button class="text-button" data-story="${e(story.id)}">${e(isDemo?t('查看故事'):t('继续写'))} ${icon('arrow')}</button>
    </article>`).join('')}</div>
    <div class="viewer-source">
      ${a.width&&a.height?`<span>${a.width} × ${a.height} px</span>`:''}
      ${a.remote_photo||isDemo?'':`<button class="text-button" data-reveal="${e(a.id)}">${e(t('在文件夹中查看 ↗'))}</button>`}
      <p class="hint">${a.locations.map(l=>e(l.name+'/'+l.relative_path)).join('<br>')||e(t('只读示例资料'))}</p>
    </div>
  </aside>`;
}

function viewerStrip(items:Timeline['items'],index:number) {
  if(index<0||items.length<2)return '';
  const start=Math.max(0,Math.min(index-3,items.length-7));
  return `<div class="viewer-strip" role="group" aria-label="${e(t('附近的资料'))}">${items.slice(start,start+7).map((a,i)=>
    `<button data-film="${i+start}" title="${e(a.title)}" aria-label="${e(a.title)}" ${i+start===index?'aria-current="true"':''}>
      ${a.thumb&&!a.remote_photo?`<img data-media="${e(a.id)}" alt="">`:icon(a.kind==='note'?'stories':a.kind==='video'?'play':'photo')}
    </button>`).join('')}</div>`;
}

function viewerControls(canZoom:boolean) {
  return `<div class="viewer-tools">
    ${canZoom?`<button data-zoom="out" aria-label="${e(t('缩小'))}" disabled>−</button>
      <button data-zoom="reset" aria-label="${e(t('适应窗口'))}" title="${e(t('适应窗口'))}">100%</button>
      <button data-zoom="in" aria-label="${e(t('放大'))}">+</button>`:''}
    <button class="viewer-info-toggle" data-viewer="info" aria-expanded="true">${e(t('隐藏详情'))}</button>
  </div>`;
}

// Coordinates are relative to the fitted preview, even when the original is portrait.
export function clampPan(value:number,viewport:number,content:number,scale:number) {
  const margin=Math.max(0,(content*scale-viewport)/2);
  return Math.min(margin,Math.max(-margin,value));
}

function installZoom(frame:HTMLElement,a:AssetDetail,scope:ViewerOptions['scope'],step:(by:number)=>void) {
  const stage=frame.querySelector<HTMLElement>('.viewer-stage');
  const image=stage?.querySelector<HTMLImageElement>('.detail-photo');
  if(!stage||!image)return;
  const levels=[1,1.5,2,3,4];
  const reset=frame.querySelector<HTMLButtonElement>('[data-zoom=reset]')!;
  const plus=frame.querySelector<HTMLButtonElement>('[data-zoom=in]')!;
  const minus=frame.querySelector<HTMLButtonElement>('[data-zoom=out]')!;
  const quality=frame.querySelector<HTMLElement>('[data-quality]')!;
  let level=0, x=0, y=0, tried=false;
  let drag:{id:number;left:number;top:number;x:number;y:number}|undefined;
  function paint(){
    const scale=levels[level]!;
    const w=stage!.clientWidth,h=stage!.clientHeight;
    const fit=Math.min(w/image!.naturalWidth,h/image!.naturalHeight);
    x=clampPan(x,w,image!.naturalWidth*fit,scale);
    y=clampPan(y,h,image!.naturalHeight*fit,scale);
    image!.style.transform=`translate(${x}px,${y}px) scale(${scale})`;
    stage!.classList.toggle('zoomed',level>0);
    reset.textContent=`${scale*100}%`;
    minus.disabled=level===0;
    plus.disabled=level===levels.length-1;
  }
  async function requestZoom(){
    if(tried||isDemo||a.remote_photo||a.kind!=='photo'||!((a.width??0)>1280||(a.height??0)>960))return;
    tried=true;
    quality.textContent=t('正在读取高清预览…');
    try{
      const {data}=await rpc<{data:string|null}>('image',{asset_id:a.id,variant:'zoom',...scope});
      if(!data)throw new Error();
      const next=new Image();
      next.src=data;
      await next.decode();
      if(!image!.isConnected)return;
      image!.src=data;
      quality.textContent=t('高清预览');
    }catch{
      quality.textContent=t('高清预览不可用，保留当前画面。');
    }
  }
  function zoom(value:number) {
    if(!image!.naturalWidth)return;
    level=Math.min(levels.length-1,Math.max(0,value));
    if(level)void requestZoom();
    paint();
  }
  reset.onclick=()=>zoom(0);
  minus.onclick=()=>zoom(level-1);
  plus.onclick=()=>zoom(level+1);
  stage.ondblclick=()=>zoom(level?0:2);
  stage.onpointerdown=event=>{
    if(!event.isPrimary||event.button!==0||(event.target as Element).closest('button'))return;
    drag={id:event.pointerId,left:event.clientX,top:event.clientY,x,y};
    stage.setPointerCapture(event.pointerId);
  };
  stage.onpointermove=event=>{
    if(!level||drag?.id!==event.pointerId)return;
    x=drag.x+event.clientX-drag.left;
    y=drag.y+event.clientY-drag.top;
    paint();
  };
  stage.onpointercancel=()=>{drag=undefined;};
  stage.onpointerup=event=>{
    if(drag?.id!==event.pointerId)return;
    const dx=event.clientX-drag.left,dy=event.clientY-drag.top;
    drag=undefined;
    if(!level&&Math.abs(dx)>54&&Math.abs(dx)>1.5*Math.abs(dy))step(dx<0?1:-1);
  };
  image.onload=paint;
  const size=new ResizeObserver(()=>{if(image.naturalWidth)paint();});
  size.observe(stage);
  return ()=>size.disconnect();
}

// One controller per open dialog. A response for a detached dialog never reopens it.
export function openViewer({modal,id,scope,timeline,hydrate,loadMore,dateChanged}:ViewerOptions){
  const shell=document.createElement('div');
  shell.className='asset-detail';
  shell.tabIndex=-1;
  shell.innerHTML=`<div class="viewer-head"><h2 id="modal-title">${e(t('正在打开资料…'))}</h2>
    <button data-action="close-modal" aria-label="${e(t('关闭'))}">${icon('close')}</button></div>`;
  modal.replaceChildren(shell);
  if(!modal.open)modal.showModal();
  modal.scrollTop=0;
  shell.focus({preventScroll:true});
  let current=id,busy=false,hidden=false;
  let disposeZoom:(()=>void)|undefined;
  const active=()=>modal.open&&shell.isConnected;
  function onClose(){
    if(active())return; // Ignore a queued close from the dialog previously shown.
    disposeZoom?.();
    modal.removeEventListener('close',onClose);
    if(!modal.open&&shell.isConnected){
      shell.remove();
      if(timeline){
        const card=document.querySelector<HTMLElement>(`.memory-card[data-asset="${CSS.escape(current)}"]`);
        card?.focus({preventScroll:true});
        card?.scrollIntoView({block:'nearest',inline:'nearest'});
      }
    }
  }
  modal.addEventListener('close',onClose);
  function fail(err:unknown){
    if(!active())return;
    const notice=shell.querySelector('[data-viewer-error]')??document.createElement('div');
    notice.setAttribute('data-viewer-error','');
    notice.setAttribute('role','alert');
    notice.textContent=translateError(err);
    shell.append(notice);
  }
  function syncInfo(){
    shell.classList.toggle('hide-info',hidden);
    const toggle=shell.querySelector('[data-viewer=info]')!;
    toggle.textContent=hidden?t('显示详情'):t('隐藏详情');
    toggle.setAttribute('aria-expanded',String(!hidden));
  }
  function step(by:number){
    const page=timeline?.();
    if(!page||busy||!active())return;
    const index=page.items.findIndex(item=>item.id===current);
    const next=index+by;
    if(index<0||next<0||next>=page.total)return;
    void show(next);
  }
  async function show(index?:number){
    if(busy||!active())return;
    busy=true;
    shell.setAttribute('aria-busy','true');
    try{
      if(index!==undefined&&timeline&&index>=timeline().items.length)await loadMore();
      if(!active())return;
      const target=index===undefined?current:timeline?.().items[index]?.id;
      if(!target)throw new Error(t('资料已变动，请重新打开时间轴。'));
      const a=await rpc<AssetDetail>('asset.detail',{asset_id:target,...scope});
      if(!active())return;
      disposeZoom?.();
      current=a.id;
      shell.dataset.current=a.id;
      const page=timeline?.();
      const position=page?.items.findIndex(item=>item.id===current)??-1;
      const type=a.kind==='note'?t('文字'):a.kind==='video'?t('视频'):t('照片');
      const canZoom=Boolean(a.kind!=='note'&&(a.thumb||a.remote_photo));
      const previous=(document.activeElement as HTMLElement|null)?.dataset.viewer;
      shell.innerHTML=`<div class="viewer-head">
        <span>${e(type)}</span>
        <h2 id="modal-title" title="${e(a.title)}" aria-live="polite">${e(a.title)}</h2>
        ${page&&position>=0?`<div class="viewer-nav">
          <button data-viewer="prev" aria-keyshortcuts="ArrowLeft" aria-label="${e(t('上一项'))}" ${!position?'disabled':''}>${icon('arrow')}</button>
          <span aria-live="polite">${position+1} / ${page.total}</span>
          <button data-viewer="next" aria-keyshortcuts="ArrowRight" aria-label="${e(t('下一项'))}" ${position+1>=page.total?'disabled':''}>${icon('arrow')}</button>
        </div>`:''}
        <button class="viewer-close" data-action="close-modal" aria-label="${e(t('关闭'))}">${icon('close')}</button>
      </div>
      <div class="viewer-body"><div class="viewer-media">
        ${viewerStage(a)}
        <div class="viewer-bar"><span data-quality role="status">${a.remote_photo?e(t('网盘预览')):''}</span>${viewerControls(canZoom)}</div>
        ${page?viewerStrip(page.items,position):''}
      </div>${viewerInfo(a)}</div>
      <div data-viewer-error role="alert"></div>`;
      syncInfo();
      const form=shell.querySelector<HTMLFormElement>('.date-correction');
      if(form)form.onsubmit=async event=>{
        event.preventDefault();
        if(busy)return;
        const date=form.querySelector<HTMLInputElement>('input')!.value;
        busy=true;
        form.querySelector('button')!.disabled=true;
        try{
          await rpc('asset.date',{asset_id:a.id,date:date||null,...scope});
          await dateChanged();
          busy=false;
          await show();
        }catch(err){busy=false;fail(err);}
        finally{form.querySelector('button')!.disabled=false;}
      };
      disposeZoom=installZoom(shell,a,scope,step);
      modal.scrollTop=0;
      const focus=previous?shell.querySelector<HTMLElement>(`[data-viewer="${previous}"]:not(:disabled)`):null;
      (focus??shell).focus({preventScroll:true});
      void hydrate();
    }catch(err){fail(err);}
    finally{busy=false;shell.removeAttribute('aria-busy');}
  }
  shell.onclick=event=>{
    const button=(event.target as Element).closest('button');
    if(!button)return;
    if(button.dataset.viewer==='prev')step(-1);
    if(button.dataset.viewer==='next')step(1);
    if(button.dataset.viewer==='info'){hidden=!hidden;syncInfo();}
    if(button.dataset.film!==undefined&&!busy&&!button.hasAttribute('aria-current'))void show(Number(button.dataset.film));
  };
  shell.onkeydown=event=>{
    if(event.altKey||event.metaKey||event.ctrlKey||event.isComposing||
        (event.target as Element).closest('input,textarea,select,[contenteditable]'))return;
    if(event.key==='ArrowLeft'||event.key==='ArrowRight'){
      event.preventDefault();step(event.key==='ArrowRight'?1:-1);
    }
    const zoom=event.key==='+'||event.key==='='?'in':event.key==='-'?'out':event.key==='0'?'reset':null;
    if(zoom){
      event.preventDefault();
      shell.querySelector<HTMLButtonElement>(`[data-zoom="${zoom}"]`)?.click();
    }
  };
  void show();
}
