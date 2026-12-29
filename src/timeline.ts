import {t,locale} from './i18n.js';
import {escapeHTML as e,groupAssets,personName} from './domain.js';
import {icon} from './icons.js';
import type {Asset,Person,Timeline} from './types.js';

export interface TimelineFilters {
  year:string;
  start:string;
  end:string;
  month:string;
  query:string;
  person:string|null;
  companion:string|null;
  kind:string;
  linked:string;
  order:string;
}

export function freshFilters():TimelineFilters {
  return {year:'all', start:'', end:'', month:'all', query:'', person:null, companion:null, kind:'all', linked:'all', order:'newest'};
}

export function timelineParams(f:TimelineFilters, offset=0) {
  return {
    year:f.year, month:f.month, ...(f.start?{start_date:f.start,end_date:f.end}:{}), kind:f.kind, stories:f.linked, order:f.order, query:f.query.trim(),
    person_id:f.person, with_person_id:f.companion, include_months:offset===0, include_companions:offset===0, include_excerpt:true,
    limit:60, offset
  };
}

export function labelMonth(key:string) {
  if(key==='unknown')return t('时间待确认');
  const date=new Date(key+'-01T00:00:00Z');
  return Number.isNaN(date.getTime())?key:new Intl.DateTimeFormat(locale(),{
    year:'numeric',month:'long',timeZone:'UTC'
  }).format(date);
}

function filterSelect(name:string,label:string,current:string,items:[string,string][]) {
  return `<select id="filter-${name}" data-filter="${name}" aria-label="${e(label)}"
    class="${items[0]?.[0]===current?'':'filtered'}">${items.map(([value,text])=>
      `<option value="${e(value)}" ${value===current?'selected':''}>${e(text)}</option>`).join('')}</select>`;
}

type TimelineState=TimelineFilters & {timeline:Timeline; people:Person[]};
export function timelineControls(s:TimelineState,year:string,expanded=false) {
  const {timeline,kind,month,order,linked,person,companion}=s;
  const months:[string,string][]=(timeline.months??[]).map(m=>[m.month,`${labelMonth(m.month)} · ${m.count}`]);
  // Preserve the chosen month, even when a second filter has no results in it.
  if(month!=='all'&&!months.some(([key])=>key===month))months.push([month,labelMonth(month)+' · 0']);
  const names=[person,companion].filter(Boolean).map(id=>{
    const p=timeline.selected_people?.find(p=>p.id===id)??s.people.find(p=>p.id===id);
    return p?personName(p):t('未命名人物');
  });
  const active=person||s.query||s.start||s.year!=='all'||month!=='all'||kind!=='all'||linked!=='all'||order!=='newest';
  return `<section class="timeline-tools" aria-label="${e(t('筛选时光'))}">
    <div class="filterbar">
      <div class="filter-caption">
        <strong aria-live="polite">${e(year)} <span>· ${timeline.total} ${e(locale()==='en'&&timeline.total===1?'item':t('份资料'))}</span></strong>
        ${names.length?`<button class="chip" data-action="clear-person">${e(names.join(' × '))} ${companion?e(t('同框')):''} ${icon('close')}</button>`:''}
        ${active?`<button class="text-button clear-filters" data-action="reset-filters">${e(t('清除筛选'))}</button>`:''}
      </div>
      <label class="search">${icon('search')}<input type="search" id="search" maxlength="200" autocomplete="off" placeholder="${e(t('寻找一段记忆…'))}" value="${e(s.query)}" aria-label="${e(t('搜索标题、日记和故事'))}"></label>
      <button class="button secondary small" data-action="toggle-filters" aria-expanded="${expanded}" aria-controls="timeline-options">
        ${icon('settings')}${e(t('筛选'))}${[month!=='all',kind!=='all',linked!=='all',order!=='newest'].filter(Boolean).length||''}
      </button>
    </div>
    <div id="timeline-options" class="timeline-options">
      ${filterSelect('month',t('按月份筛选'),month,[['all',t('所有月份')],...months])}
      ${filterSelect('kind',t('资料类型'),kind,[['all',t('所有类型')],['photo',t('照片')],['video',t('视频')],['note',t('文字')]])}
      ${filterSelect('linked',t('故事状态'),linked,[['all',t('全部故事状态')],['linked',t('已有故事')],['unlinked',t('还没写故事')]])}
      ${filterSelect('order',t('时间顺序'),order,[['newest',t('从近到远')],['oldest',t('从远到近')]])}
    </div></section>`;
}

function memoryCard(asset:Asset) {
  const {id,title,kind,captured_at,thumb,remote_photo:remote,available,story_count,people_count}=asset;
  const preview=thumb||remote?
    `<img ${remote?'data-remote-photo="1"':''} data-media="${e(id)}" alt=""><span class="preview-failed">${e(t('暂时没有预览'))}</span>`:
    `<span class="media-placeholder">${icon(kind==='note'?'stories':kind==='video'?'play':'photo')}
      <span>${e(kind==='note'?t('那时写下的话'):t('暂时没有预览'))}</span></span>`;
  return `<button class="memory-card ${kind==='note'?'note-card':''}" data-asset="${e(id)}">
    <span class="memory-image">
      ${kind==='note'&&asset.excerpt?`<span class="note-excerpt">${icon('stories')}<span>${e(asset.excerpt)}</span></span>`:preview}
      ${kind==='video'?`<span class="video-mark">${icon('play')}</span>`:''}
      ${!available?`<span class="offline-tag">${e(t('原文件离线'))}</span>`:''}
    </span>
    <span class="memory-caption"><span>${e(title)}</span><small>
      ${e(captured_at?.slice(0,10)??t('日期待确认'))}
      ${people_count?`<i>${icon('people')}${people_count}</i>`:''}
      ${story_count?`<i title="${e(t('已有故事'))}">${icon('stories')}${story_count}</i>`:''}
    </small></span>
  </button>`;
}

export function timelineGrid(timeline:Timeline) {
  const totals=new Map(timeline.months?.map(m=>[m.month,m.count]));
  const groups=groupAssets(timeline.items).map(([key,items])=>{
    const count=totals.get(key)??items.length;
    return `<section class="timeline-group" data-month="${e(key)}">
      <div class="month-label"><span class="time-dot"></span><h2>${e(labelMonth(key))}</h2>
      <small>${count} ${e(locale()==='en'&&count===1?'memory':t('份记忆'))}</small></div>
      <div class="memory-grid">${items.map(memoryCard).join('')}</div>
    </section>`;
  }).join('');
  const more=timeline.items.length<timeline.total?
    `<button class="button secondary load-more" data-action="load-more">${e(t('加载更多'))} · ${timeline.items.length} / ${timeline.total}</button>`:'';
  return groups+more;
}
