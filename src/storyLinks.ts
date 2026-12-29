import {rpc,isDemo} from './bridge.js';
import {dateLabel,escapeHTML as e,personName} from './domain.js';
import {icon} from './icons.js';
import {t,translateError} from './i18n.js';
import type {Asset,Person,Timeline} from './types.js';

export function referencePanel(people:Person[],selected:Set<string>,hasAssets:boolean) {
  if(!people.length&&!hasAssets)return '';
  const refs=people.map(person=>`<label>
    <input type="checkbox" name="person" value="${e(person.id)}" ${selected.has(person.id)?'checked':''}>
    <span>${e(personName(person))}</span></label>`).join('');
  return `<aside class="story-references">
    <div class="reference-heading">
      <h3>${e(t('参考资料'))} <small data-link-count></small></h3>
      ${hasAssets&&!isDemo?`<button type="button" class="text-button" data-pick-assets aria-expanded="false" aria-controls="asset-picker">${icon('plus')}${e(t('添加资料'))}</button>`:''}
    </div>
    <div data-story-links></div>
    <div id="asset-picker" hidden>
      <input type="search" maxlength="200" data-editor-search id="asset-search" aria-label="${e(t('搜索资料'))}" placeholder="${e(t('搜索标题、日记和故事'))}">
      <div data-picker-results></div>
      <div class="picker-pages">
        <button type="button" class="text-button" data-picker-prev>${e(t('上一页'))}</button>
        <small role="status" data-picker-count></small>
        <button type="button" class="text-button" data-picker-next>${e(t('下一页'))}</button>
      </div>
    </div>
    <p class="hint" role="status" data-link-message></p>
    ${refs?`<fieldset class="story-people"><legend>${e(t('与这段故事有关的人'))} <small data-person-count></small></legend>
      ${people.length>6?`<input type="search" maxlength="100" id="person-search" data-editor-search aria-label="${e(t('查找人物'))}" placeholder="${e(t('查找人物'))}">`:''}
      <div class="person-checks">${refs}</div>
      <span class="hint" data-people-empty hidden>${e(t('没有找到匹配的人物。'))}</span>
    </fieldset>`:''}
  </aside>`;
}

// Changes to linked IDs participate in the same revision as the title, body and people.
// Search and pagination are transient UI state. They must not create drafts.
export function attachReferences(form:HTMLFormElement,selected:Set<string>,scope:{vault_session?:string},hydrate:()=>void) {
  if(!form.querySelector('.story-references'))return ()=>{};
  const links=form.querySelector<HTMLElement>('[data-story-links]')!;
  const count=form.querySelector<HTMLElement>('[data-link-count]')!;
  const note=form.querySelector<HTMLElement>('[data-link-message]')!;
  const picker=form.querySelector<HTMLElement>('#asset-picker')!;
  const toggle=form.querySelector<HTMLButtonElement>('[data-pick-assets]');
  const search=form.querySelector<HTMLInputElement>('#asset-search')!;
  const results=form.querySelector<HTMLElement>('[data-picker-results]')!;
  const pageLabel=form.querySelector<HTMLElement>('[data-picker-count]')!;
  const prev=form.querySelector<HTMLButtonElement>('[data-picker-prev]')!;
  const next=form.querySelector<HTMLButtonElement>('[data-picker-next]')!;
  const summaries=new Map<string,Asset>();
  const size=6;
  let offset=0,revision=0;
  let timer:ReturnType<typeof setTimeout>|undefined;

  function thumb(a?:Asset) {
    return `<span class="link-thumb">${a?.thumb&&!a.remote_photo?
      `<img data-media="${e(a.id)}" alt="">`:icon(a?.kind==='note'?'stories':a?.kind==='video'?'play':'photo')}</span>`;
  }
  function title(a?:Asset) {
    return `<span class="link-title"><strong>${e(a?.title||t('资料信息暂不可用'))}</strong>
      ${a?`<small>${e(dateLabel(a.captured_at))}</small>`:''}</span>`;
  }
  function renderLinks() {
    count.textContent=String(selected.size);
    links.innerHTML=[...selected].map(id=>{
      const item=summaries.get(id);
      return `<div class="selected-link">${thumb(item)}${title(item)}
        ${isDemo?'':`<button type="button" data-unlink="${e(id)}" aria-label="${e(t('移除引用 {title}',{title:item?.title??''}))}">${icon('close')}</button>`}
      </div>`;
    }).join('');
    for(const button of results.querySelectorAll<HTMLButtonElement>('[data-pick]')){
      button.setAttribute('aria-pressed',String(selected.has(button.dataset.pick!)));
    }
    hydrate();
  }
  async function resolveLinks(){
    const ids=[...selected];
    if(!ids.length)return;
    try{
      for(let i=0;i<ids.length;i+=120){
        const batch=await rpc<Timeline>('timeline',{...scope,asset_ids:ids.slice(i,i+120),limit:120});
        if(!form.isConnected)return;
        for(const a of batch.items)summaries.set(a.id,a);
      }
    }catch(err){
      note.textContent=t('资料预览加载失败，已有引用会保留。{reason}',{reason:translateError(err)});
    }
    if(form.isConnected)renderLinks();
  }
  async function list(start=0,reveal=false) {
    const serial=++revision;
    clearTimeout(timer);
    results.replaceChildren();
    prev.disabled=next.disabled=true;
    pageLabel.textContent=t('正在打开资料…');
    try{
      const batch=await rpc<Timeline>('timeline',{...scope,query:search.value,limit:size,offset:start});
      if(!form.isConnected||serial!==revision)return;
      offset=batch.offset;
      prev.disabled=!offset;
      next.disabled=offset+batch.items.length>=batch.total;
      pageLabel.textContent=batch.total?`${offset+1} – ${offset+batch.items.length} / ${batch.total}`:t('没有符合条件的资料');
      results.innerHTML=batch.items.map(a=>{
        summaries.set(a.id,a);
        return `<button type="button" data-pick="${e(a.id)}" aria-pressed="${selected.has(a.id)}">
          ${thumb(a)}${title(a)}${icon('check')}</button>`;
      }).join('');
      results.scrollTop=0;
      if(reveal&&matchMedia('(max-width:820px)').matches) {
        picker.scrollIntoView({block:'center',inline:'nearest'});
      }
      hydrate();
    }catch(err){if(serial===revision)pageLabel.textContent=translateError(err);}
  }
  toggle?.addEventListener('click',()=>{
    picker.hidden=!picker.hidden;
    toggle.setAttribute('aria-expanded',String(!picker.hidden));
    toggle.textContent=picker.hidden?t('添加资料'):t('完成选择');
    if(!picker.hidden){search.focus();void list(0,true);}
    else{revision++;clearTimeout(timer);}
  });
  prev.onclick=()=>void list(Math.max(0,offset-size));
  next.onclick=()=>void list(offset+size);
  search.oninput=event=>{
    clearTimeout(timer);revision++;
    if(!(event as InputEvent).isComposing)timer=setTimeout(()=>void list(),220);
  };
  const peopleSearch=form.querySelector<HTMLInputElement>('#person-search');
  if(peopleSearch)peopleSearch.oninput=()=>{
    const query=peopleSearch.value.trim().toLocaleLowerCase();
    let matches=0;
    for(const label of form.querySelectorAll<HTMLLabelElement>('.person-checks label')){
      label.hidden=!label.textContent?.toLocaleLowerCase().includes(query);
      if(!label.hidden)matches++;
    }
    form.querySelector<HTMLElement>('[data-people-empty]')!.hidden=matches>0;
  };
  for(const field of form.querySelectorAll<HTMLInputElement>('[data-editor-search]')){
    field.onkeydown=event=>{
      if(event.key==='Enter'&&!event.isComposing){
        event.preventDefault();event.stopPropagation();
        if(field===search)void list();
      }
    };
  }
  function countPeople(){
    const peopleCount=form.querySelector<HTMLElement>('[data-person-count]');
    if(peopleCount)peopleCount.textContent=String(form.querySelectorAll('[name=person]:checked').length);
  }
  form.addEventListener('change',countPeople);
  form.addEventListener('click',event=>{
    const button=(event.target as Element).closest<HTMLButtonElement>('[data-pick],[data-unlink]');
    if(!button||isDemo||form.inert)return;
    const id=button.dataset.pick??button.dataset.unlink!;
    if(selected.has(id))selected.delete(id);else selected.add(id);
    renderLinks();
    if(button.dataset.unlink)(links.querySelector('button')??toggle)?.focus();
    form.dispatchEvent(new Event('input',{bubbles:true}));
  });
  renderLinks();
  countPeople();
  void resolveLinks();
  return ()=>{revision++;clearTimeout(timer);};
}
