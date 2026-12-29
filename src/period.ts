import {rpc} from './bridge.js';
import {avatar,escapeHTML as e,personName} from './domain.js';
import {icon} from './icons.js';
import {locale,t,translateError} from './i18n.js';
import {labelMonth,timelineParams,type TimelineFilters} from './timeline.js';
import type {PeriodCount,Summary,Timeline} from './types.js';

type Span=Pick<TimelineFilters,'year'|'month'|'start'|'end'>;
const allTime=():Span=>({year:'all',month:'all',start:'',end:''});
const yearTime=(year:string):Span=>({...allTime(),year});

export function spanDates(span:Span) {
  if(span.year==='unknown'||span.month==='unknown')return {year:'unknown'};
  if(span.month!=='all'){
    const last=new Date(span.month+'-01T00:00:00Z');
    last.setUTCMonth(last.getUTCMonth()+1,0);
    const first=span.month+'-01',final=last.toISOString().slice(0,10);
    return {year:'all',start_date:span.start>first?span.start:first,
      end_date:span.end&&span.end<final?span.end:final};
  }
  return span.start?{year:'all',start_date:span.start,end_date:span.end}:{year:span.year};
}

export function periodText(span:Span){
  if(span.month!=='all')return labelMonth(span.month);
  if(span.year==='unknown')return t('时间待确认');
  if(span.year!=='all')return t('{year} 年',{year:span.year});
  if(!span.start)return t('全部时光');
  const first=span.start.replaceAll('-','.'),last=span.end.replaceAll('-','.');
  if(first===last)return first;
  if(first.endsWith('.01.01')&&last.endsWith('.12.31')){
    if(first.slice(0,4)===last.slice(0,4))return t('{year} 年',{year:first.slice(0,4)});
    return first.slice(0,4)+' – '+last.slice(0,4);
  }
  return first+' – '+last;
}

function inPeriod(year:string,span:Span){
  const date=spanDates(span);
  return date.year!=='all'?year===date.year:
    !date.start_date||year>=date.start_date.slice(0,4)&&year<=date.end_date!.slice(0,4);
}

function periodOverview(records:PeriodCount[],span:Span){
  if(!records.length)return '';
  const data=[...records].reverse();
  const max=Math.max(...data.map(r=>r.count));
  return `<span class="period-mini" aria-hidden="true"><span>${e(data[0]!.year)}</span><i>
    ${data.map(({year,count})=>`<b class="${inPeriod(year,span)?'active':''}" style="height:${Math.round(18+82*Math.sqrt(count/max))}%"></b>`).join('')}
    </i>${data.length>1?`<span>${e(data.at(-1)!.year)}</span>`:''}</span>`;
}

export function timeChooser(span:Span,summary:Summary,compact=false) {
  const active=span.year!=='all'||span.month!=='all'||!!span.start;
  return `<div class="time-chooser ${compact?'compact':''}">
    <button class="time-trigger" data-action="pick-time" aria-haspopup="dialog">
      <span class="calendar-mark">${icon('calendar')}</span>
      <span class="period-name"><small>${e(t('时光选择'))}</small><strong>${e(periodText(span))}</strong></span>
      ${periodOverview(summary.periods??[],span)}
      <span class="choose-dates">${e(t('选择时间段'))} ${icon('chevron')}</span>
    </button>
    ${active?`<button class="time-clear" data-action="all-time" title="${e(t('全部时光'))}" aria-label="${e(t('清除时间段'))}">${icon('close')}</button>`:''}
  </div>`;
}

export function companionsStrip(summary:Summary,page:Timeline,demo:boolean){
  const companions=page.companions??[],count=page.companion_count??0;
  if(!summary.people&&!companions.length){
    if(!summary.has_local_photos||demo)return '';
    return `<section class="people-invitation">${icon('people')}<div><strong>${e(t("找回那些曾经同行的人"))}</strong><p>${e(t("你同意后，照片中的人像将在本地归类。名字与真实关系，由你来确认。"))}</p></div><button class="button secondary" data-action="analyze-faces">${e(t("开始本地人像分析"))}</button></section>`;
  }
  return `<section class="period-people" aria-label="${e(t('这一段时光的同行者'))}">
    <div class="strip-heading">
      <strong>${e(t('这一段时光的同行者'))}<small aria-live="polite">${count}</small></strong>
      <div class="period-links">
        ${count>companions.length?`<button class="text-button" data-action="all-companions" aria-haspopup="dialog">${e(t('查看全部 {count} 人',{count}))}</button>`:''}
        <button class="text-button" data-view="people">${e(t('展开人物图谱'))} ${icon('arrow')}</button>
      </div>
    </div>
    ${count?`<div class="avatar-row">${companions.map(p=>`<button class="person-mini" data-person="${e(p.id)}">
        ${avatar(p)}<span><strong>${e(personName(p))}</strong><small>${e(t('{count} 份影像',{count:p.count}))}</small></span>
      </button>`).join('')}
    </div>`:`<p class="hint">${e(t('这些资料中还没有已归类的人像。'))}</p>`}
  </section>`;
}

export function allCompanions(modal:HTMLDialogElement,current:TimelineFilters,scope:{vault_session?:string},
    hydrate:()=>Promise<void>){
  // Keep the exact month, story, person and text filters behind the visible count.
  const params={...timelineParams(current),...scope,limit:1,include_excerpt:false,include_months:false};
  const limit=18;
  modal.innerHTML=`<section class="period-directory">
    <div class="period-head">
      <div><span class="eyebrow">${e(periodText(current))}</span><h2 id="modal-title">${e(t('这一段时光的同行者'))}</h2></div>
      <button data-action="close-modal" aria-label="${e(t('关闭'))}">${icon('close')}</button>
    </div>
    <label class="search">${icon('search')}<input type="search" maxlength="100" autocomplete="off"
      placeholder="${e(t('查找人物'))}" aria-label="${e(t('查找人物'))}"></label>
    <p role="status"></p><div class="directory-results"></div>
  </section>`;
  const search=modal.querySelector<HTMLInputElement>('input')!;
  const status=modal.querySelector<HTMLElement>('[role=status]')!;
  const results=modal.querySelector<HTMLElement>('.directory-results')!;
  let revision=0,timer:ReturnType<typeof setTimeout>;
  async function load(offset:number,serial=++revision){
    status.textContent=t('正在统计…');
    try{
      const page=await rpc<Timeline>('timeline',{...params,companion_limit:limit,
        companion_offset:offset,companion_query:search.value.trim()});
      if(!modal.open||!results.isConnected||serial!==revision)return;
      const list=page.companions??[],count=page.companion_count??0;
      if(!list.length&&offset){await load(0);return;}
      status.textContent=count?t('{total} 份资料 · {count} 位同行者',{total:page.total,count}):t('未找到人物');
      results.innerHTML=`<div class="review-targets">${list.map(person=>`<button data-person="${e(person.id)}">
        ${avatar(person)}<span>${e(personName(person))}<small>${e(t('{count} 份影像',{count:person.count}))}</small></span>
        ${icon('arrow')}</button>`).join('')}</div>
        ${count>limit?`<div class="review-pagination">
          <button class="button secondary" data-step="-1" ${offset?'':'disabled'}>${e(t('上一页'))}</button>
          <span>${Math.floor(offset/limit)+1} / ${Math.ceil(count/limit)}</span>
          <button class="button secondary" data-step="1" ${offset+limit<count?'':'disabled'}>${e(t('下一页'))}</button>
        </div>`:''}`;
      for(const button of results.querySelectorAll<HTMLButtonElement>('[data-step]')){
        button.onclick=()=>{search.focus({preventScroll:true});void load(offset+Number(button.dataset.step)*limit);};
      }
      modal.scrollTop=0;
      void hydrate();
    }catch(err){
      if(serial===revision){status.textContent=translateError(err);results.replaceChildren();}
    }
  }
  search.oninput=()=>{
    const serial=++revision;
    clearTimeout(timer);
    results.replaceChildren();
    status.textContent=t('正在统计…');
    timer=setTimeout(()=>void load(0,serial),200);
  };
  modal.addEventListener('close',()=>{revision++;clearTimeout(timer);},{once:true});
  modal.showModal();
  search.focus();
  void load(0);
}

export function choosePeriod(modal:HTMLDialogElement,summary:Summary,current:TimelineFilters,
    scope:{vault_session?:string},commit:(span:Span)=>void){
  const data=[...(summary.periods??[])].reverse();
  const max=Math.max(1,...data.map(p=>p.count));
  const first=data[0]?.first,last=data.at(-1)?.last;
  const selected=spanDates(current);
  let pending:Span=selected.start_date?
    {...allTime(),start:selected.start_date,end:selected.end_date!}:yearTime(selected.year);
  let anchor:string|undefined,drag:string|undefined;
  let serial=0,clock:ReturnType<typeof setTimeout>|undefined;
  modal.innerHTML=`<form class="period-panel">
    <div class="period-head">
      <div><span class="eyebrow">${e(t('人生长廊'))}</span><h2 id="modal-title">${e(t('选择一段时光'))}</h2></div>
      <button type="button" data-action="close-modal" aria-label="${e(t('关闭'))}">${icon('close')}</button>
    </div>
    <div class="period-quick">
      <button type="button" data-period-preset="all">${e(t('全部时光'))}</button>
      ${last?`<button type="button" data-period-preset="${last.slice(0,4)}">${e(t('{year} 年',{year:last.slice(0,4)}))}</button>`:''}
      ${summary.unknown_dates?`<button type="button" data-period-preset="unknown">${e(t('时间待确认'))} · ${summary.unknown_dates}</button>`:''}
    </div>
    ${data.length?`<div class="period-picker">
      <p>${e(t('选择起止年份，或在下方指定日期。'))}</p>
      <div class="year-chart" role="group" aria-label="${e(t('各年资料数量'))}">${data.map(({year,count})=>
        `<button type="button" data-period-year="${e(year)}" aria-label="${e(t('{year} 年 · {count} 份资料',{year,count}))}">
          <span>${count}</span><i style="height:${Math.round(14+55*Math.sqrt(count/max))}px"></i><strong>${e(year)}</strong></button>`
        ).join('')}</div>
    </div>`:''}
    <div class="period-fields">
      <label>${e(t('开始日期'))}<input type="date" name="start" max="9999-12-31" min="0001-01-01"></label>
      <span>${icon('arrow')}</span>
      <label>${e(t('结束日期'))}<input type="date" name="end" max="9999-12-31" min="0001-01-01"></label>
    </div>
    <div class="period-foot">
      <p role="status" data-period-preview></p>
      <button type="submit" class="button primary">${e(t('查看这段时光'))}${icon('arrow')}</button>
    </div>
  </form>`;
  const form=modal.querySelector<HTMLFormElement>('.period-panel')!;
  const start=form.querySelector<HTMLInputElement>('[name=start]')!;
  const end=form.querySelector<HTMLInputElement>('[name=end]')!;
  const preview=form.querySelector<HTMLElement>('[data-period-preview]')!;
  const apply=form.querySelector<HTMLButtonElement>('[type=submit]')!;
  const bars=form.querySelectorAll<HTMLButtonElement>('[data-period-year]');
  const quick=form.querySelectorAll<HTMLButtonElement>('[data-period-preset]');
  function draw(fill=true){
    const token=++serial;
    clearTimeout(clock);
    const year=pending.year;
    if(fill){
      const exact=year!=='all'&&year!=='unknown';
      start.value=exact?year+'-01-01':pending.start||(year==='all'?first??'':'');
      end.value=exact?year+'-12-31':pending.end||(year==='all'?last??'':'');
    }
    const invalid=!fill&&(!start.value||!end.value||start.value>end.value||!start.validity.valid||!end.validity.valid);
    apply.disabled=invalid;
    for(const bar of bars){
      bar.setAttribute('aria-pressed',String(!invalid&&inPeriod(bar.dataset.periodYear!,pending)));
      bar.classList.toggle('anchor',anchor===bar.dataset.periodYear);
    }
    for(const b of quick)b.setAttribute('aria-pressed',String(!invalid&&!pending.start&&year===b.dataset.periodPreset));
    if(invalid){preview.textContent=t('请选择有效的起止日期。');return;}
    preview.textContent=t('正在统计…');
    clock=setTimeout(async()=>{
      try{
        const params=timelineParams({...current,...pending,person:null,companion:null});
        const page=await rpc<Timeline>('timeline',{...params,...scope,limit:1,include_months:false,include_excerpt:false});
        if(form.isConnected&&token===serial)preview.textContent=t('{total} 份资料 · {count} 位同行者',
          {total:page.total,count:page.companion_count??0});
      }catch(err){if(token===serial)preview.textContent=translateError(err);}
    },140);
  }
  function interval(a:string,b:string){
    const [left,right]=a<b?[a,b]:[b,a];
    pending=left===right?yearTime(left):{...allTime(),start:left+'-01-01',end:right+'-12-31'};
    draw();
  }
  for(const b of quick)b.onclick=()=>{anchor=undefined;pending=yearTime(b.dataset.periodPreset!);draw();};
  for(const b of bars){
    const year=b.dataset.periodYear!;
    b.onclick=()=>{
      if(anchor&&anchor!==year){const a=anchor;anchor=undefined;interval(a,year);}
      else{anchor=year;interval(year,year);}
    };
    b.onpointerdown=event=>{
      if(event.pointerType!=='mouse'||event.button!==0)return;
      drag=year;
    };
    b.onpointerenter=event=>{
      if(drag&&event.buttons===1&&drag!==year){anchor=undefined;interval(drag,year);}
      else if(!event.buttons)drag=undefined;
    };
  }
  form.onpointerup=()=>{drag=undefined;};
  for(const field of [start,end])field.oninput=()=>{
    anchor=undefined;pending={...allTime(),start:start.value,end:end.value};draw(false);
  };
  form.onsubmit=event=>{
    event.preventDefault();
    if(apply.disabled)return;
    modal.close();
    commit(pending);
  };
  modal.addEventListener('close',()=>{serial++;clearTimeout(clock);},{once:true});
  modal.showModal();
  draw();
  const chosen=[...bars].find(b=>b.classList.contains('anchor')||b.getAttribute('aria-pressed')==='true');
  if(chosen)chosen.scrollIntoView({inline:'nearest',block:'nearest'});
}
