import {rpc} from './bridge.js';
import {avatar,dateLabel,escapeHTML as e,personName} from './domain.js';
import {icon} from './icons.js';
import {locale,t,translateError} from './i18n.js';
import type {Person} from './types.js';

type ReviewView='all'|'pending'|'confirmed'|'ignored';
type Correction='move'|'split'|'confirm'|'ignore'|'restore'|'merge';
interface ReviewFace { id:string; asset_id:string; title:string; captured_at:string|null; locked:number; ignored:number }
interface ReviewPage {
  items:ReviewFace[]; total:number; offset:number; limit:number;
  counts:{total:number;pending:number;confirmed:number;ignored:number}
}
interface MergeImpact { version:string; faces:number; shared:number; stories:number; drafts:number; relationships:number; mutual:number }
interface HistoryRow { id:string; action:Correction; owner_id:string; owner_name:string; other_name:string; created_at:string; quantity:number }
interface ReviewOptions {
  modal:HTMLDialogElement; scope:{vault_session?:string}; owner?:string; start?:'merge'|'history';
  hydrate:()=>Promise<void>; changed:()=>Promise<void>;
}

function correctionLabel(action:Correction){
  return {confirm:t('确认归类'),move:t('移到其他人物'),split:t('拆为新人物'),ignore:t('忽略误识别'),
    restore:t('恢复人像'),merge:t('合并人物')}[action];
}

function reviewCard(f:ReviewFace,checked:boolean){
  const date=dateLabel(f.captured_at);
  const label=f.ignored?t('已忽略'):f.locked?t('已确认'):t('待核对');
  return `<article class="review-card">
    <button data-review-face="${e(f.id)}" title="${e(f.title)}" aria-pressed="${checked}"
      aria-label="${e([f.title,date,label].join(' · '))}">
      <span class="review-thumb"><img data-face="${e(f.id)}" data-variant="review" alt="">
        <span class="review-check">${icon('check')}</span></span>
      <strong>${e(date)}</strong></button>
    <div><small class="${f.ignored?'ignored':f.locked?'confirmed':''}">${e(label)}</small>
      <button data-original="${e(f.id)}" aria-label="${e(t('查看照片'))} · ${e(f.title)}">${icon('photo')}</button></div>
  </article>`;
}

function historyItem(row:HistoryRow){
  const owner=personName({id:row.owner_id,name:row.owner_name});
  const other=row.other_name||t('未命名人物');
  const direction=row.action==='merge'?`${other} → ${owner}`:
    row.action==='split'||row.action==='move'?`${owner} → ${other}`:owner;
  const when=new Date(row.created_at).toLocaleString(locale(),{dateStyle:'medium',timeStyle:'short'});
  return `<li><div><strong>${e(direction)}</strong>
    <span>${e(correctionLabel(row.action))} · ${e(t('{count} 张人像',{count:row.quantity}))}</span>
    <time datetime="${e(row.created_at)}">${e(when)}</time></div>
    <button class="button secondary" data-undo="${e(row.id)}">${icon('undo')}${e(t('撤销'))}</button></li>`;
}

export async function openCorrections({modal,scope,owner,start,hydrate,changed}:ReviewOptions){
  // The scope travels with this dialog even if another window changes libraries.
  const host=document.createElement('section');
  host.className='correction-panel';
  host.innerHTML=`<header><h2 id="modal-title" tabindex="-1"></h2>
    <button data-action="close-modal" aria-label="${e(t('关闭'))}">${icon('close')}</button></header>
    <div class="review-alert" role="alert"></div><div class="review-status" role="status"></div>
    <div class="review-body"></div>`;
  modal.replaceChildren(host);
  if(!modal.open)modal.showModal();
  const title=host.querySelector<HTMLElement>('h2')!;
  const body=host.querySelector<HTMLElement>('.review-body')!;
  const alert=host.querySelector<HTMLElement>('[role=alert]')!;
  const status=host.querySelector<HTMLElement>('[role=status]')!;
  const selected=new Set<string>();
  const active=()=>modal.open&&host.isConnected;
  const back=`<button class="text-button" data-back>${icon('undo')}${e(t('返回核对'))}</button>`;
  let people:Person[]=[];
  let person:Person|undefined;
  let view:ReviewView='all';
  let offset=0,scrollTop=0;
  let page:ReviewPage;
  let busy=false;
  let lastId:string|undefined;
  let mode:'move'|'merge'='move';
  let mergeTarget:Person|undefined;
  let impact:MergeImpact|undefined;
  let screen:'review'|'history'|'sub'='review';

  function draw(heading:string,html:string,next:typeof screen='sub'){
    if(!active())return;
    if(screen==='review'&&next==='sub')scrollTop=modal.scrollTop;
    screen=next;
    title.textContent=heading;
    body.innerHTML=html;
    alert.textContent='';
    status.replaceChildren();
    modal.scrollTop=0;
    title.focus({preventScroll:true});
    void hydrate();
  }
  function success(message:string,undo?:string){
    status.textContent=message;
    if(undo){
      const button=document.createElement('button');
      button.className='text-button';
      button.dataset.undo=undo;
      button.textContent=t('撤销');
      status.append(button);
    }
  }
  async function run(work:()=>Promise<void>){
    if(busy||!active())return;
    busy=true;
    alert.textContent='';
    host.setAttribute('aria-busy','true');
    try{await work();}
    catch(err){
      if(!active())return;
      alert.textContent=translateError(err);
      const reload=document.createElement('button');
      reload.className='text-button';
      reload.dataset.reload='';
      reload.textContent=t('重新加载');
      alert.append(reload);
      modal.scrollTop=0;
    }finally{host.removeAttribute('aria-busy');busy=false;}
  }

  async function directory(){
    people=await rpc<Person[]>('people',scope);
    person=people.find(p=>p.id===owner);
  }
  function selectionBar(){
    const bar=body.querySelector<HTMLElement>('.review-selection');
    if(!bar)return;
    const all=!!page.items.length&&page.items.every(f=>selected.has(f.id));
    const action=(key:Correction,primary=false,disabled=false)=>`<button class="button small ${primary?'primary':'secondary'}"
        data-correct="${key}" ${disabled?'disabled':''}>${e(correctionLabel(key))}</button>`;
    const canConfirm=page.items.some(f=>selected.has(f.id)&&!f.locked);
    bar.innerHTML=`<button data-page-all aria-pressed="${all}" class="text-button">${e(all?t('取消全选'):t('全选本页'))}</button>
      <span aria-live="polite">${e(t('已选 {n} 张',{n:selected.size}))}</span>
      ${selected.size?`<div>${view==='ignored'?action('restore',true):
        action('confirm',true,!canConfirm)+action('move',false,people.length<2)+action('split')+action('ignore')}</div>`:
        `<small>${e(view==='ignored'?t('选择需要恢复的人像。'):t('点选人像进行批量纠错，点击照片图标查看原图预览。'))}</small>`}`;
  }

  function review(){
    if(!person)return;
    const tabs: [ReviewView,string,number][]=[
      ['all',t('全部'),page.counts.total],['pending',t('待核对'),page.counts.pending],
      ['confirmed',t('已确认'),page.counts.confirmed],['ignored',t('已忽略'),page.counts.ignored]];
    const pages=Math.ceil(page.total/page.limit);
    draw(t('核对人像'),`<div class="review-person">
      ${avatar(person)}<div><strong>${e(personName(person))}</strong><small>${e(t('此人物在整个资料库中的人像'))}</small></div>
      <nav>${people.length>1?`<button class="button small secondary" data-correct="merge">${e(t('合并人物'))}</button>`:''}
        <button class="text-button" data-history>${icon('undo')}${e(t('纠错记录'))}</button></nav></div>
      <div class="review-tabs">${tabs.map(([key,label,count])=>
        `<button data-review-view="${key}" aria-pressed="${view===key}">${e(label)} <span>${count}</span></button>`).join('')}</div>
      ${page.items.length?`<div class="review-selection"></div>
        <div class="review-grid">${page.items.map(f=>reviewCard(f,selected.has(f.id))).join('')}</div>`:
        `<p class="review-empty">${e(view==='pending'?t('没有待核对的人像。'):t('此分组下没有人像。'))}</p>`}
      ${pages>1?`<footer class="review-pagination">
        <button class="button secondary" data-page="-1" ${!offset?'disabled':''}>${e(t('上一页'))}</button>
        <span>${Math.floor(offset/page.limit)+1} / ${pages}</span>
        <button class="button secondary" data-page="1" ${offset+page.limit>=page.total?'disabled':''}>${e(t('下一页'))}</button>
      </footer>`:''}`,'review');
    selectionBar();
  }
  async function loadPage(){
    page=await rpc<ReviewPage>('person.faces',{...scope,person_id:owner,view,offset,limit:24});
    offset=page.offset;
    selected.clear();
    review();
  }
  async function history(){
    const list=await rpc<HistoryRow[]>('corrections.list',scope);
    draw(t('纠错记录'),`${person?back:''}
      <p class="review-explanation">${e(t('仅保留最近 20 次操作。若相关分组或引用已有改动，撤销会暂停以保护新内容。'))}</p>
      ${list.length?`<ul class="review-history">${list.map(historyItem).join('')}</ul>`:
        `<p class="review-empty">${e(t('还没有可撤销的纠错。'))}</p>`}`,'history');
  }
  async function reload(){
    if(owner)await directory();
    if(!person||screen==='history'){
      if(person){
        page=await rpc<ReviewPage>('person.faces',{...scope,person_id:owner,view,offset,limit:24});
        offset=page.offset;
        selected.clear();
      }
      await history();
    }else await loadPage();
  }

  function chosen(){
    return page.items.filter(f=>selected.has(f.id));
  }
  function choiceSummary(){
    return `<div class="review-chosen">${chosen().slice(0,4).map(f=>
      `<img data-face="${e(f.id)}" data-variant="review" alt="">`).join('')}
      <span>${e(t('已选 {n} 张',{n:selected.size}))}</span></div>`;
  }
  function pickTarget(action:'merge'|'move'){
    mode=action;
    mergeTarget=undefined;
    impact=undefined;
    draw(correctionLabel(action),`${back}
      ${action==='move'?choiceSummary():''}
      <p class="review-explanation">${e(action==='merge'?t('选择要合并到「{name}」的另一个分组。下一步可核对影响。',{name:personName(person!)}):
        t('仅移动选中的人像，原有故事和关系将留在原人物下。'))}</p>
      <label class="search">${icon('search')}<input type="search" id="review-search"
        placeholder="${e(t('查找人物'))}" aria-label="${e(t('查找人物'))}"></label>
      <div class="review-targets"></div>`);
    function targets(query:string){
      const matches=people.filter(p=>p.id!==owner&&personName(p).toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));
      body.querySelector<HTMLElement>('.review-targets')!.innerHTML=matches.length?matches.map(p=>
        `<button data-target-person="${e(p.id)}">${avatar(p)}<span>${e(personName(p))}<small>${e(t('{count} 张照片',{count:p.count}))}</small></span>${icon('arrow')}</button>`
      ).join(''):`<p class="review-empty">${e(t('未找到人物'))}</p>`;
      void hydrate();
    }
    const field=body.querySelector<HTMLInputElement>('#review-search')!;
    field.oninput=()=>targets(field.value);
    targets('');
  }
  async function previewMerge(target:Person){
    const info=await rpc<MergeImpact>('person.merge.preview',{...scope,keep:owner,merge:target.id});
    impact=info;
    mergeTarget=target;
    const pair=[target,person!].map(p=>`<div>${avatar(p)}<strong>${e(personName(p))}</strong></div>`);
    draw(t('合并前核对'),`<button class="text-button" data-correct="merge">${icon('undo')}${e(t('重新选择人物'))}</button>
      <div class="review-pair">${pair.join(icon('arrow'))}</div>
      <p class="review-explanation">${e(t('将「{source}」并入「{target}」，保留原有称呼、说明和关联内容。',{
        source:personName(target),target:personName(person!) }))}</p>
      <dl class="review-impact">${[[t('人像'),info.faces],[t('故事'),info.stories],[t('草稿'),info.drafts],[t('关系'),info.relationships]]
        .map(([label,n])=>`<div><dt>${e(label)}</dt><dd>${n}</dd></div>`).join('')}</dl>
      ${info.shared?`<p class="review-caution">${e(t('两人曾在 {count} 张照片中同框，请仔细确认是否为同一人。',{count:info.shared}))}</p>`:''}
      ${info.mutual?`<p class="review-caution">${e(t('合并后将移除两人之间的 {count} 条关系。',{count:info.mutual}))}</p>`:''}
      <footer>${back}<button class="button primary" data-apply="merge">${e(t('确认是同一人并合并'))}</button></footer>`);
  }
  function confirmAction(action:'split'|'ignore'|'move',target?:Person){
    const explanation=action==='ignore'?t('将从人物、同框记录和时光同行者中隐藏。原照片会保留，可在「已忽略」中恢复。'):
      action==='split'?t('所选人像将归入一个新人物，原有故事和关系保持不变。'):
        t('将选中的人像移到「{name}」并标为已确认。',{name:personName(target!)});
    draw(correctionLabel(action),`${back}${choiceSummary()}<p class="review-explanation">${e(explanation)}</p>
      ${action==='split'?`<label class="review-name">${e(t('新人物称呼（选填）'))}<input maxlength="100" name="new-person"></label>`:''}
      ${target?`<div class="review-pair"><div>${avatar(target)}<strong>${e(personName(target))}</strong></div></div>`:''}
      <footer><button class="button primary" data-apply="${action}" data-destination="${e(target?.id)}">${e(correctionLabel(action))}</button></footer>`);
  }

  async function update(action:Correction,target?:string){
    let result:{correction_id:string};
    if(action==='merge'){
      if(!impact||!mergeTarget)return;
      result=await rpc('person.merge',{...scope,keep:owner,merge:mergeTarget.id,version:impact.version});
    }else{
      const rows=chosen();
      if(!rows.length)return;
      const expected=Object.fromEntries(rows.map(f=>[f.id,f.locked]));
      const name=body.querySelector<HTMLInputElement>('[name=new-person]')?.value||'';
      result=await rpc('face.correct',{...scope,action,person_id:owner,face_ids:rows.map(f=>f.id),expected,target_id:target,name});
    }
    selected.clear();
    await changed();
    if(!active())return;
    await reload();
    success(t('已完成「{action}」',{action:correctionLabel(action)}),result.correction_id);
  }

  async function handle(button:HTMLButtonElement){
    const d=button.dataset;
    if(d.reload!==undefined){await reload();return;}
    if(d.undo){
      await rpc('corrections.undo',{...scope,correction_id:d.undo});
      await changed();
      if(active()){await reload();success(t('已撤销本次纠错。'));}
      return;
    }
    if(d.history!==undefined){scrollTop=modal.scrollTop;await history();return;}
    if(d.back!==undefined){
      review();
      modal.scrollTop=scrollTop;
      if(lastId)body.querySelector<HTMLButtonElement>(`[data-original="${CSS.escape(lastId)}"]`)?.focus({preventScroll:true});
      lastId=undefined;
      return;
    }
    if(d.original){
      const f=page.items.find(f=>f.id===d.original);
      if(!f)return;
      lastId=f.id;
      draw(t('查看照片'),`${back}<figure class="review-photo">
        <img data-media="${e(f.asset_id)}" alt="${e(t('暂时没有预览'))}">
        <figcaption>${e(f.title)} · ${e(dateLabel(f.captured_at))}</figcaption>
      </figure>`);
      return;
    }
    if(d.reviewView||d.page){
      if(d.reviewView){view=d.reviewView as ReviewView;offset=0;}
      else offset+=Number(d.page)*page.limit;
      await loadPage();
      return;
    }
    if(d.pageAll!==undefined||d.reviewFace){
      if(d.reviewFace){
        if(selected.has(d.reviewFace))selected.delete(d.reviewFace);
        else selected.add(d.reviewFace);
      }else if(selected.size===page.items.length)selected.clear();
      else for(const f of page.items)selected.add(f.id);
      for(const card of body.querySelectorAll<HTMLButtonElement>('[data-review-face]')){
        card.setAttribute('aria-pressed',String(selected.has(card.dataset.reviewFace!)));
      }
      selectionBar();
      if(d.pageAll!==undefined)body.querySelector<HTMLButtonElement>('[data-page-all]')?.focus({preventScroll:true});
      return;
    }
    if(d.targetPerson){
      const target=people.find(p=>p.id===d.targetPerson);
      if(!target)return;
      if(mode==='merge')await previewMerge(target);
      else confirmAction('move',target);
      return;
    }
    if(d.correct==='merge'||d.correct==='move'){pickTarget(d.correct);return;}
    if(d.correct==='split'||d.correct==='ignore'){confirmAction(d.correct);return;}
    if(d.correct==='restore'||d.correct==='confirm'){await update(d.correct);return;}
    if(d.apply)await update(d.apply as Correction,d.destination);
  }

  host.onclick=event=>{
    const button=(event.target as Element).closest('button');
    if(button&&!button.dataset.action&&!button.disabled)void run(()=>handle(button));
  };
  title.textContent=start==='history'?t('纠错记录'):t('核对人像');
  await run(async()=>{
    if(start==='history'){await history();return;}
    await directory();
    if(!person)throw new Error(t('人物不存在'));
    await loadPage();
    if(start==='merge'&&people.length>1)pickTarget('merge');
  });
}
