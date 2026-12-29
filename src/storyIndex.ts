import {dateLabel,escapeHTML as e,personName} from './domain.js';
import {icon} from './icons.js';
import {t} from './i18n.js';
import type {Person,Story} from './types.js';

export function storyPeriods(stories:Story[]) {
  const dates=stories.map(s=>s.happened_at?.slice(0,4)??'');
  return {
    years:[...new Set(dates.filter(Boolean))].sort().reverse(),
    unknown_dates:dates.filter(d=>!d).length,assets:stories.length
  };
}

export function storyResults(stories:Story[],people:Person[],year:string,query:string) {
  const names=new Map(people.map(person=>[person.id,personName(person)]));
  const key=query.trim().toLocaleLowerCase();
  const found=stories.filter(s=>year==='all'||(s.happened_at?.slice(0,4)??'unknown')===year)
    .map(story=>({story,people:story.person_ids.map(id=>names.get(id)??t('未命名人物'))}))
    .filter(({story,people})=>!key||[story.title,story.body,...people].some(v=>v.toLocaleLowerCase().includes(key)));
  const list=found.map(({story:s,people},i)=>`<button class="story-card" data-story="${e(s.id)}">
    ${s.cover_id?`<span class="story-cover"><img data-media="${e(s.cover_id)}" alt=""></span>`:
      `<span class="chapter-number">${String(i+1).padStart(2,'0')}</span>`}
    <div>
      <small>${e(dateLabel(s.happened_at))}</small>
      <h2>${e(s.title)}</h2>
      <p>${e(s.body.slice(0,220))}${s.body.length>220?'…':''}</p>
      <span class="story-footer">${e(t('引用 {count} 份资料',{count:s.asset_ids.length}))}
        ${people.length?`<span>${e(people.join(' · '))}</span>`:''}${icon('arrow')}</span>
    </div>
  </button>`).join('');
  return {count:found.length,html:list||`<p class="hint">${e(t('没有匹配的故事，试试另一个年份或关键词。'))}</p>`};
}

export function storyIndex(stories:Story[],people:Person[],year:string,query:string){
  const {count,html}=storyResults(stories,people,year,query);
  return `<section class="story-index">
    <div class="story-find">
      <span role="status" data-story-total>${e(t('{count} 篇故事',{count}))}</span>
      <label class="search">${icon('search')}<input type="search" autocomplete="off" id="story-search"
        maxlength="200" value="${e(query)}" placeholder="${e(t('搜索标题、正文或人物'))}" aria-label="${e(t('搜索标题、正文或人物'))}"></label>
    </div>
    <div class="story-list">${html}</div>
  </section>`;
}
