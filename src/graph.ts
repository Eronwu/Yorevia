import {t} from './i18n.js';
import {avatar,escapeHTML as e,personName} from './domain.js';
import {icon} from './icons.js';
import type {Graph,Person} from './types.js';

export type GraphLayer='all'|'shared'|'manual';
type Neighbor={
  person:Person;
  evidence?:Graph['edges'][number];
  labels:Graph['relationships'];
};

/** Manual relationships and sightings can coexist. Neither is evidence for the other. */
export function graphNeighbors(graph:Graph,id:string,layer:GraphLayer) {
  const peers=new Map<string,Neighbor>();
  for(const person of graph.nodes)if(person.id!==id)peers.set(person.id,{person,labels:[]});
  function other(link:{a:string;b:string}){
    return peers.get(link.a===id?link.b:link.b===id?link.a:'');
  }
  if(layer!=='manual')for(const edge of graph.edges){
    const peer=other(edge);
    if(peer)peer.evidence=edge;
  }
  if(layer!=='shared')for(const label of graph.relationships)other(label)?.labels.push(label);
  return [...peers.values()].filter(peer=>peer.evidence||peer.labels.length)
    .sort((a,b)=>Number(!!b.labels.length)-Number(!!a.labels.length)||
      (b.evidence?.count??0)-(a.evidence?.count??0));
}

export function orbitLayout(count:number) {
  const center={x:count===1?32:50,y:50};
  const positions=Array.from({length:count},(_,i)=>{
    if(count===1)return {x:68,y:50};
    const angle=i*2*Math.PI/count-(count===2?0:Math.PI/2);
    return {x:50+Math.cos(angle)*36,y:50+Math.sin(angle)*34};
  });
  return {center,positions};
}

function orbit(centerPerson:Person,neighbors:Neighbor[]) {
  const visible=neighbors.slice(0,8);
  const {center,positions}=orbitLayout(visible.length);
  const links=visible.map((peer,i)=>{
    const point=positions[i]!;
    const offset=peer.labels.length&&peer.evidence?3:0;
    const draw=(d:number,style:string)=>{
      const angle=Math.atan2(point.y-center.y,point.x-center.x);
      const cx=(center.x+point.x)/2-Math.sin(angle)*d;
      const cy=(center.y+point.y)/2+Math.cos(angle)*d;
      return `<path class="${style}" d="M${center.x} ${center.y} Q${cx} ${cy} ${point.x} ${point.y}" vector-effect="non-scaling-stroke"/>`;
    };
    return (peer.evidence?draw(offset,'shared-line'):'')+(peer.labels.length?draw(-offset,'manual-line'):'');
  }).join('');
  const node=(p:Person,point:{x:number;y:number},main=false)=>
    `<button class="orbit-person ${main?'central':''}" style="left:${point.x}%;top:${point.y}%"
      ${main?'data-person':'data-graph-focus'}="${e(p.id)}" title="${e(personName(p))}"
      aria-label="${e(main?t('查看{name}',{name:personName(p)}):t('以{name}为中心',{name:personName(p)}))}">
      ${avatar(p)}<span>${e(personName(p))}</span></button>`;
  return `<div class="orbit-map" role="group" aria-label="${e(t('人物关系图谱'))}">
    <svg aria-hidden="true" viewBox="0 0 100 100" preserveAspectRatio="none">
      <ellipse cx="50" cy="50" rx="36" ry="34"/><ellipse cx="50" cy="50" rx="23" ry="21"/>${links}
    </svg>
    ${node(centerPerson,center,true)}${visible.map((p,i)=>node(p.person,positions[i]!)).join('')}
  </div>`;
}

function peerRow(center:Person,{person,evidence,labels}:Neighbor,editable:boolean) {
  const range=evidence?.first_seen?.slice(0,4);
  const last=evidence?.last_seen?.slice(0,4);
  const years=range?range+(last&&last!==range?' – '+last:''):'';
  return `<li data-peer="${e(person.id)}">
    <button class="peer-name" data-graph-focus="${e(person.id)}"
      aria-label="${e(t('以{name}为中心',{name:personName(person)}))}">${avatar(person)}${e(personName(person))}</button>
    ${evidence?`<button class="shared-memories" data-filter-person="${e(center.id)}" data-companion="${e(person.id)}">
      ${e(t('查看 {count} 张同框照片',{count:evidence.count}))}${icon('arrow')}</button>`:''}
    ${years?`<small>${e(years)}</small>`:''}
    ${!person.count?`<small>${e(t('当前范围内没有影像'))}</small>`:''}
    ${labels.map(r=>{
      const dates=r.start_date||r.end_date?`${r.start_date||'…'} – ${r.end_date||'…'}`:'';
      return `<div class="manual-label"><strong>${e(r.label)}</strong>
        ${dates?`<small>${e(dates)}</small>`:''}
        ${editable?`<button class="text-button" data-revise="${e(r.id)}">${e(t('编辑关系'))}</button>`:''}
      </div>`;
    }).join('')}
  </li>`;
}

export function graphExplorer(g:Graph,center:Person,layer:GraphLayer,editable:boolean,canRecord=g.nodes.length>1) {
  const peers=graphNeighbors(g,center.id,layer);
  const options:[GraphLayer,string][]=[['all',t('全部')],['shared',t('同框证据')],['manual',t('手动关系')]];
  return `<section class="graph-explorer">
    <div class="graph-toolbar">
      <label>${e(t('中心人物'))}
        <select id="graph-center" class="index-select">${g.nodes.map(p=>
          `<option value="${e(p.id)}" ${p.id===center.id?'selected':''}>${e(personName(p))}</option>`).join('')}</select>
      </label>
      <div class="graph-switch" role="group" aria-label="${e(t('图谱内容'))}">
        ${options.map(([id,label])=>`<button data-layer="${id}" aria-pressed="${id===layer}">${e(label)}</button>`).join('')}
      </div>
    </div>
    <div class="graph-layout">
      <div class="graph-canvas">
        ${orbit(center,peers)}
        <div class="graph-key">
          <span>${e(t('同框证据'))}</span><span>${e(t('手动关系'))}</span>
          <small>${e(t('同框仅表示一起出现在照片中。'))}</small>
        </div>
      </div>
      <section class="connection-list">
        <header>
          <button class="center-profile" data-person="${e(center.id)}">${e(personName(center))}${icon('arrow')}</button>
          <div class="center-actions">
            ${center.count?`<button class="text-button" data-filter-person="${e(center.id)}">${e(t('查看相关时光'))}</button>`:
              `<small>${e(t('当前范围内没有影像'))}</small>`}
            ${editable?`<button class="text-button" data-action="review-faces" data-owner="${e(center.id)}">${icon('check')}${e(t('核对人像'))}</button>`:''}
            ${editable&&canRecord?`<button class="text-button" data-relate="${e(center.id)}">${icon('plus')}${e(t('记录关系'))}</button>`:''}
          </div>
        </header>
        ${peers.length>8?`<p class="hint">${e(t('图中展示 8 人，下方列出全部 {count} 人。',{count:peers.length}))}</p>`:''}
        ${peers.length?`<ul>${peers.map(peer=>peerRow(center,peer,editable)).join('')}</ul>`:
          `<p class="hint">${e(t('此范围内还没有符合条件的记录。可以切换年份、人物或图谱内容。'))}</p>`}
      </section>
    </div>
    <div class="directory-heading">
      <h2>${e(t('人物索引'))} <small>${g.nodes.length}</small></h2>
      <label class="search">${icon('search')}<input type="search" id="find-person" autocomplete="off" maxlength="100" aria-label="${e(t('查找人物'))}" placeholder="${e(t('查找人物'))}"></label>
    </div>
    <div class="person-directory">${g.nodes.map(p=>`<button data-graph-focus="${e(p.id)}" aria-pressed="${p.id===center.id}">
      ${avatar(p)}<span><strong>${e(personName(p))}</strong><small>${p.count} ${e(t('份影像'))}</small></span>
    </button>`).join('')}</div>
    <p class="hint" data-no-person hidden>${e(t('没有找到匹配的人物。'))}</p>
  </section>`;
}
