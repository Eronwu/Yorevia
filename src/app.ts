import {openCorrections} from './correctionUI.js';
import {backupCard,backupResult,createPanel,restoreEntry,type BackupCounts} from './backups.js';
import {resumeNotice,scanDetails,sourceRows,type ScanReport} from './imports.js';
import {allCompanions,choosePeriod,companionsStrip,periodText,spanDates,timeChooser} from './period.js';
import {storyIndex,storyPeriods,storyResults} from './storyIndex.js';
import {graphExplorer,type GraphLayer} from './graph.js';
import {openViewer} from './viewer.js';
import {freshFilters,timelineParams,timelineControls,timelineGrid,type TimelineFilters} from './timeline.js';
import {icon} from './icons.js';
import {t,locale,preference,setPreference,subscribe,translateError} from './i18n.js';
import {openStoryEditor} from './storyEditor.js';
import {showBaidu} from './baidu.js';
import type { DraftSummary, StoryDraft, Graph, Job, Person, Status, Story, Summary, Timeline } from './types.js';
import {chooseFolder,isDemo,isDesktop,isLocalWeb,revealAsset,rpc} from './bridge.js';
import {dateLabel,escapeHTML as e,avatar,personName} from './domain.js';

type View='timeline'|'people'|'stories'|'settings';
const root=document.querySelector<HTMLDivElement>('#app')!;
const modal=document.querySelector<HTMLDialogElement>('#modal')!;
const state:TimelineFilters & {view:View;summary:Summary|null;status:Status|null;
  people:Person[];timeline:Timeline;graph:Graph|null;stories:Story[];drafts:DraftSummary[];job:Job|null;lastJob:Job|null;loading:boolean}={
  view:'timeline',summary:null,status:null,...freshFilters(),people:[],
  timeline:{items:[],total:0,offset:0,limit:60},graph:null,stories:[],drafts:[],job:null,lastJob:null,loading:false};
let filtersOpen=false;
let dismissedScan:string|undefined;
let dismissedResume:string|undefined;
let graphFocus:string|undefined;
let storyYear='all',storyQuery='';
let graphLayer:GraphLayer='all';
let closeEditor:(()=>void)|undefined;
let revision=0,searchTimer:ReturnType<typeof setTimeout>,toastTimer:ReturnType<typeof setTimeout>;
const imageCache=new Map<string,string>();
let observer:IntersectionObserver|null=null;
const brand=`<svg class="brand-mark" viewBox="0 0 40 48" fill="none" aria-hidden="true"><path d="M5 8c0 15 15 14 15 32M35 8c0 15-15 14-15 32M20 4v19" stroke="currentColor" stroke-width="1.4"/><circle cx="5" cy="7" r="3" fill="currentColor"/><circle cx="35" cy="7" r="3" fill="currentColor"/><circle cx="20" cy="3" r="2" fill="currentColor"/></svg>`;
function toast(message:string){const el=document.querySelector<HTMLDivElement>('#toast')!;el.textContent=message;el.classList.add('visible');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('visible'),6000);}
function error(err:unknown){toast(translateError(err));}
function yearLabel(){return periodText(state);}
function languagePicker(){
  const labels={system:t("跟随系统"),'zh-CN':'简体中文',en:'English'} as const;
  return `<label class="language-picker">${e(t("界面语言"))} <select id="app-language">${Object.entries(labels).map(([value,label])=>`<option value="${value}"${preference()===value?' selected':''}>${e(label)}</option>`).join('')}</select></label>`;
}
function mobileYear(summary:Pick<Summary,'years'|'unknown_dates'|'assets'>,year:string){
  const options=[...(year==='range'?['range']:[]),'all',...summary.years,...(summary.unknown_dates?['unknown']:[])];
  return `<div class="mobile-brand">${brand}${summary.assets&&state.view!=='settings'?
    `<select id="mobile-year" aria-label="${e(t('按年份筛选'))}">${options.map(value=>
      `<option value="${e(value)}" ${value===year?'selected':''}>${e(value==='range'?t('所选时段'):value==='all'?t('全部时光'):value==='unknown'?t('时间待确认'):value)}</option>`
    ).join('')}</select>`:'Yorevia'}</div>`;
}
async function selectYear(year:string) {
  clearTimeout(searchTimer);
  if(state.view==='stories'){
    storyYear=year;render();
    root.querySelector('main')?.scrollTo(0,0);
    return;
  }
  state.start='';state.end='';state.year=year;state.month='all';state.person=null;state.companion=null;
  if(state.view!=='people')state.view='timeline';
  await refresh();
  root.querySelector('main')?.scrollTo(0,0);
}
function shell(){
  if (!state.summary) return welcome()+jobBanner();
  const s=state.view==='stories'?storyPeriods(state.stories):state.summary;
  const activeYear=state.view==='stories'?storyYear:state.start?'range':state.year;
  const names:{id:View;name:string;en:string}[]=[{id:'timeline',name:t("人生长廊"),en:'TIMELINE'},{id:'people',name:t("同行的人"),en:'PEOPLE'},{id:'stories',name:t("故事手记"),en:'STORIES'}];
  return `<aside class="sidebar"><button class="brand" data-action="home" aria-label="Yorevia">${brand}<span>Yorevia${locale()==='zh-CN'?'<small>往 途</small>':''}</span></button>
    <nav class="nav-main" aria-label="${e(t("主要视图"))}">${names.map(n=>`<button class="nav-item ${state.view===n.id?'active':''}" data-view="${n.id}" aria-label="${e(n.name)}" title="${e(n.name)}" ${state.view===n.id?'aria-current="page"':''}>${icon(n.id)}<span>${n.name}${locale()==='zh-CN'?`<small>${n.en}</small>`:''}</span>${state.view===n.id?'<i></i>':''}</button>`).join('')}</nav>
    <div class="year-nav"><div class="eyebrow">${e(t("人生篇章"))}</div><button class="year ${activeYear==='all'?'selected':''}" data-year="all" aria-pressed="${activeYear==='all'}">${e(t("全部时光"))}<span>—</span></button>
      ${(s?.years||[]).map(y=>`<button class="year ${activeYear===y?'selected':''}" data-year="${e(y)}" aria-pressed="${activeYear===y}">${e(y)}<span>·</span></button>`).join('')}
      ${(s?.unknown_dates||0)>0?`<button class="year muted ${activeYear==='unknown'?'selected':''}" data-year="unknown" aria-pressed="${activeYear==='unknown'}">${e(t("时间待确认"))}<span>${s!.unknown_dates}</span></button>`:''}</div>
    <div class="sidebar-bottom"><button class="nav-item ${state.view==='settings'?'active':''}" data-view="settings" aria-label="${e(t('资料与隐私'))}" title="${e(t('资料与隐私'))}" ${state.view==='settings'?'aria-current="page"':''}>${icon('settings')}<span>${e(t("资料与隐私"))}</span></button><div class="local-note">${icon('lock')}<span>${e(t("记忆留在你的设备上"))}<br><small>${e(t("无账号 · 无上传 · 无遥测"))}</small></span></div></div></aside>
    <main><header class="topbar">${mobileYear(s,activeYear)}<span class="breadcrumb">${e(t("我的人生"))} <span>/</span> ${names.find(n=>n.id===state.view)?.name||t("资料与隐私")}</span><div class="top-actions">${isDemo?`<span class="demo-tag">${e(t("虚构示例 · 只读"))}</span><button class="text-button" data-action="exit-demo">${e(t("退出示例"))}</button>`:`<span class="privacy-dot">${isDesktop?t("本地模式"):isLocalWeb?t("本地网页版"):t("本地开发预览")}</span>`}${isDemo?'':`<button class="button primary small" data-action="add-source">${icon('plus')}${e(t("连接资料"))}</button>`}</div></header>
      <section id="content">${renderPage()}</section><footer class="footer">${e(t("你的人生，你的记忆，你的文件。"))}<span>Yorevia · ${e(state.status?.version || '0.3.0-alpha.1')}</span></footer></main>
      ${jobBanner()}`;
}
function render() {
  const scroll = root.querySelector('main')?.scrollTop ?? 0;
  const years = root.querySelector('.year-nav')?.scrollTop ?? 0;
  const active = root.querySelector<HTMLElement>(':focus');
  const focus = root.querySelector<HTMLElement>('.sidebar button:focus');
  const view = focus?.dataset.view;
  const year = focus?.dataset.year;
  root.innerHTML = shell();
  const main = root.querySelector('main');
  if (main) main.scrollTop = scroll;
  const yearsNav = root.querySelector('.year-nav');
  if(yearsNav)yearsNav.scrollTop=years;
  if(active?.id) {
    const replacement=root.querySelector<HTMLElement>('#'+CSS.escape(active.id));
    replacement?.focus({preventScroll:true});
    if(active instanceof HTMLInputElement && replacement instanceof HTMLInputElement && active.type==='search') {
      replacement.value=active.value;
      replacement.setSelectionRange(active.selectionStart,active.selectionEnd);
    }
  }
  // An async refresh (for example after closing a draft) must not take focus
  // from a keyboard user midway through selecting another view.
  const selector = view ? `[data-view="${CSS.escape(view)}"]` :
    year ? `[data-year="${CSS.escape(year)}"]` : focus?.dataset.action==='home' ? '.brand' : '';
  if (selector) root.querySelector<HTMLButtonElement>(`.sidebar ${selector}`)?.focus({preventScroll:true});
  void hydrateImages();
}
function welcome(){
  const offline = state.status?.local_web_startup_error;
  return `<main class="landing">
    <header><div class="brand">${brand}<span>Yorevia${locale()==='zh-CN'?'<small>往 途</small>':''}</span></div>${languagePicker()}</header>
    <section class="welcome">
      <div class="eyebrow">${e(t("私人的人生地图"))}</div>
      <h1>${e(t("散落的记忆，"))}<br>${e(t("终会成为"))}${locale()==='en'?' ':''}<span>${e(t("来时的路。"))}</span></h1>
      <p>${e(t("连接你的照片、视频和旧日文字，"))}<br>${e(t("沿着时光，重新看见曾经同行的人。"))}</p>
      ${offline?`<p class="warning" role="status">${e(t("未能打开上次的资料库。请确认磁盘已连接且资料库未在其他进程打开，或重新选择。没有创建新库。"))}</p>`:''}
      ${offline?`<button class="button primary large" data-action="retry-vault">${e(t("重新打开上次的资料库"))}</button>`:''}
      <button class="button ${offline?'secondary':'primary'} large" data-action="open-vault" aria-describedby="vault-guide">
        ${icon('folder')}${e(offline?t("重新选择资料库"):t("创建或打开人生资料库"))}${icon('arrow')}
      </button>
      <p id="vault-guide">${offline?e(t("如果资料库已移动，请选择包含 vault.json 的文件夹。")):
        `${e(t("先选一个文件夹保存故事和索引，稍后再选原始照片。"))}<br>${e(t("新建时会在所选位置创建 YoreviaVault 文件夹。"))}`}</p>
      ${isDesktop?'':`<div class="welcome-recovery">${restoreEntry(state.status?.last_backup,!!state.job)}</div>`}
      <a class="quiet-link" href="?demo=1">${e(t("先漫步一段示例人生 ↗"))}</a>
      <div class="welcome-art" aria-hidden="true"><div class="art-ring ring-one"></div><div class="art-ring ring-two"></div><div class="paper-card card-one"><span>2008</span><i></i><small>${e(t("在某处开始。"))}</small></div><div class="paper-card card-two"><span>2016</span><i></i><small>${e(t("一路同行的人。"))}</small></div><div class="paper-card card-three"><span>2023</span><i></i><small>${e(t("仍在路上。"))}</small></div></div>
      <div class="welcome-promise">${icon('leaf')}${e(t("原始文件保持原位。故事、头像与索引，都属于你。"))}</div>
    </section>
  </main>`;
}
function firstImport(s:Summary) {
  const tried = s.sources.length > 0;
  return `${draftLinks()}<section class="first-import">
    <div class="eyebrow">${icon('check')}${e(t("资料库已就绪"))}</div>
    <h1>${e(tried?t("还没找到可显示的资料"):t("从照片文件夹开始"))}</h1>
    <p>${e(tried?t("请检查目录中是否有支持的文件，或在「资料与隐私」中查看任务记录。"):
      t("选择存放照片、视频或文字的文件夹。子文件夹也会一起整理，原件保留在原处。"))}</p>
    <div class="import-actions">
      <button class="button primary large" data-action="local-source" ${state.job?'disabled':''}>${icon('folder')}${e(t("选择原始资料文件夹"))}</button>
      <button class="text-button" data-action="write-story">${icon('stories')}${e(t("写下一段故事"))}</button>
    </div>
    ${tried?`<button class="text-button" data-view="settings">${e(t("资料与隐私"))} ${icon('arrow')}</button>`:''}
    <div class="import-note">${icon('lock')}${e(t("你可以随时连接更多文件夹。人像分析需要单独同意。"))}</div>
  </section>`;
}
function pageHeader(eyebrow:string,title:string,description:string,extra=''){return `<div class="page-heading"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${description}</p></div>${extra}</div>`;}
function empty(title:string,body:string,button=''){return `<div class="empty"><span class="empty-mark">${brand}</span><h3>${title}</h3><p>${body}</p>${button}</div>`;}
function importSummary(){
  const job=state.lastJob;
  if(state.job)return '';
  const resume=resumeNotice(state.summary?.sources??[],dismissedResume);
  if(!job||job.id===dismissedScan||job.method!=='scan.start'||job.status!=='done'||!job.result)return resume;
  const {added,reused,placeholders,errors,walk_errors}=job.result;
  const problems=[errors,walk_errors].some(entries=>Array.isArray(entries)&&entries.length);
  const unknown=state.summary?.unknown_dates??0;
  return resume+`<section class="import-summary" aria-label="${e(t('本次导入'))}">
    <div>
      <span role="status">${icon('folder')}${e(t('本次导入 · 新增 {added} 份 · 已收录 {reused} 份',{added:Number(added),reused:Number(reused)}))}</span>
      ${Number(placeholders)?`<span>${e(t('已跳过 {count} 个云端占位文件',{count:Number(placeholders)}))}</span>`:''}
      ${job.result.source_id?`<button class="text-button" data-action="scan-report" data-source="${e(job.result.source_id)}">${e(problems?t('查看导入异常'):t('查看导入报告'))} ${icon('arrow')}</button>`:''}
      ${unknown&&state.year!=='unknown'?`<button class="text-button" data-action="review-undated">${e(t('全库有 {count} 份日期待确认',{count:unknown}))} ${icon('arrow')}</button>`:''}
    </div>
    <button data-action="dismiss-scan" aria-label="${e(t('收起导入摘要'))}">${icon('close')}</button>
  </section>`;
}
function renderPage():string{
  if(!state.summary)return '';
  if(state.view==='settings')return settingsPage();
  if(state.view==='people')return peoplePage();
  if(state.view==='stories')return storiesPage();
  if(state.summary.assets===0)return importSummary()+firstImport(state.summary);
  const selected=state.year!=='all'&&state.year!=='unknown';
  const heading=selected?`${e(state.year)}<span class="title-divider"> / </span>${e(t("沿途，有你们。"))}`:`${e(t("把时光，"))}${locale()==='en'?' ':''}<span>${e(t("重新连起来。"))}</span>`;
  const peopleStrip=`<section class="time-block">${timeChooser(state,state.summary)}${companionsStrip(state.summary,state.timeline,isDemo)}</section>`;
  const grid=timelineGrid(state.timeline);
  const action=isDemo?`<button class="button secondary" data-view="stories">${icon('stories')}${e(t('查看故事'))}</button>`:
    `<button class="button secondary" data-action="write-story">${icon('stories')}${e(t('写下一段故事'))}</button>`;
  return pageHeader(t("慢慢拾起人生片段"),heading,'',action)
    +importSummary()+draftLinks()+peopleStrip+timelineControls(state,yearLabel(),filtersOpen)
    +(grid||empty(t('没有符合条件的资料'),t('换一个月份、人物或关键词，或清除筛选查看全部时光。')));
}
function peoplePage(){
  const g=state.graph;
  const center=g?.nodes.find(person=>person.id===graphFocus)??g?.nodes[0];
  const title=pageHeader(t('一路同行的人'),t('人物关系图谱'),
    e(t('{period} · 选择人物查看同框照片和手动记录的关系。',{period:yearLabel()})),
    `<div class="people-commands">
      ${state.summary?.people&&!isDemo&&!isDesktop?`<button class="text-button" data-action="correction-log">${icon('undo')}${e(t('纠错记录'))}</button>`:''}
      ${state.summary?.has_local_photos?`<button class="button primary" data-action="analyze-faces">${icon('people')}${e(t('归类本地人像'))}</button>`:''}
    </div>`);
  const period=state.summary?.assets?timeChooser(state,state.summary,true):'';
  if(!g||!center)return title+period+(state.summary?.people?
    empty(t('这一段时光没有人像记录'),t('请切换年份查看其他人物。')):
    empty(t('还没有归类的人像'),t('先连接照片目录，再同意本地人像分析。不会查询陌生人身份，也不会自动推断你们的真实关系。')));
  return title+period+graphExplorer(g,center,graphLayer,!isDemo&&!isDesktop,(state.summary?.people??0)>1);
}
async function focusPerson(id:string,fromSelect=false){
  if(modal.open)modal.close();
  graphFocus=id;state.view='people';
  await refresh();
  const center=root.querySelector<HTMLElement>('.orbit-person.central');
  if(center&&!fromSelect){
    center.focus({preventScroll:true});
    root.querySelector('.graph-toolbar')?.scrollIntoView({block:'nearest'});
  }
}
function draftLinks(all=false) {
  if (!state.drafts.length) return '';
  const items = all ? state.drafts : state.drafts.slice(0,1);
  return `<section class="draft-links" aria-label="${e(t('本地草稿'))}">
    <h2>${e(t('本地草稿'))} <small>${state.drafts.length}</small></h2>
    ${items.map(d => `<button data-resume-draft="${e(d.draft_id)}">
      <span>${e(d.title.trim()||t('未命名草稿'))}</span>
      <time datetime="${e(d.updated_at)}">${e(new Intl.DateTimeFormat(locale(),{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(d.updated_at)))}</time>
      <strong>${e(t('继续写'))} ${icon('arrow')}</strong>
    </button>`).join('')}
    ${!all && state.drafts.length>1?`<button class="text-button" data-view="stories">${e(t('查看全部草稿'))}</button>`:''}
  </section>`;
}
function storiesPage(){return pageHeader(t("留在岁月里的文字"),`${e(t("不止影像，"))}${locale()==='en'?' ':''}<span>${e(t("还有你记得的。"))}</span>`,t("有些转折没有留下照片。这里也为它们留一页。"),isDemo?'':`<button class="button primary" data-action="write-story">${icon('plus')}${e(t("写下故事"))}</button>`)+
  draftLinks(true)+(state.stories.length?storyIndex(state.stories,state.people,storyYear,storyQuery):empty(t("第一篇故事，从你想起的地方开始。"),t("不需要从出生写起，也不需要每天坚持。此刻想到的那一段，就已经足够。")));
}
function settingsPage(){
 if(isDemo)return pageHeader(t('虚构示例 · 只读'),t('资料与隐私'),t('本示例只使用虚构内容。导入资料、写故事和导出需要启动本地网页版。'))+
   `<section class="settings-card">${languagePicker()}</section>`;
 const s=state.summary!;const model=state.status?.models;return pageHeader(t("以隐私为先"),`${e(t("一生的资料，"))}${locale()==='en'?' ':''}<span>${e(t("由你保管。"))}</span>`,t("Yorevia 不设账号、不托管私人资料。原始文件只读访问，所有分析在这台设备完成。"))+
 `<div class="settings-grid">${isDesktop?'':backupCard(state.status?.last_backup,!!state.job)}<section class="settings-card">${languagePicker()}</section><section class="settings-card"><div class="section-title">${icon('folder')}${e(t("人生资料库"))}</div><p class="path">${e(s.path)}</p><p class="hint">${e(t("SQLite 保存记录；头像、预览和导出也保存在这个文件夹中。同步网盘前请关闭应用，不要在两台设备上同时打开同一个资料库。"))}</p><button class="button secondary" data-action="open-vault">${e(t("打开另一个资料库"))}</button></section>
 <section class="settings-card"><div class="section-title">${icon('download')}${e(t("带走你的故事"))}</div><p class="hint">${e(t("导出 ZIP 包含可阅读的 HTML 故事册、Markdown、JSON 索引及图片预览。不包含原始媒体、人脸特征向量或绝对来源路径。"))}</p><button class="button secondary" data-action="export">${e(t("导出我的档案"))}</button></section>
 <section class="settings-card wide"><div class="section-title">${icon('photo')}${e(t("已连接的资料"))}<button class="text-button" data-action="local-source">${e(t("本地文件夹 +"))}</button><button class="text-button" data-action="baidu-source">${e(t("百度网盘 +"))}</button></div>${s.sources.length?sourceRows(s.sources,!!state.job):`<p class="hint">${e(t("尚未连接资料文件夹。支持本地目录，以及已完整下载到本机的网盘同步目录。"))}</p>`}</section>
 <section class="settings-card"><div class="section-title">${icon('people')}${e(t("本地人像模型"))}</div><span class="model-status ${model?.installed?'ready':''}">${model?.installed?t("模型已安装"):t("模型未安装")}</span><p class="hint">${e(t("YuNet + SFace · CPU 本地运行。自动归类只是建议，不保证跨年龄识别正确；你可以合并、拆分或命名。"))}</p>${!model?.installed?`<p class="hint">${e(t("源码开发版需显式运行："))}</p><code>python scripts/fetch_models.py</code><p class="hint">${e(t("此命令仅下载官方模型，不上传照片。桌面发布流水线会内置模型。"))}</p>`:''}<button class="button secondary" data-action="analyze-faces">${e(t("开始人像分析"))}</button></section>
 <section class="settings-card"><div class="section-title">${icon('lock')}${e(t("隐私边界"))}</div><p class="hint">${e(t("资料库尚未加密。能访问磁盘的人也可能看到故事与头像；建议启用系统磁盘加密。没有人脸或地点数据上传，也不加载远程字体与地图。"))}</p><button class="text-button danger" data-action="erase-biometrics">${e(t("删除本地人像特征与头像缓存"))}</button><p class="hint">${e(t("保留你写下的名字、关系和故事。不承诺物理擦除磁盘快照或历史备份。"))}</p></section>
 ${state.lastJob&&state.lastJob.method!=='scan.start'&&!state.lastJob.method?.startsWith('backup.')?`<section class="settings-card wide"><div class="section-title">${e(t("最近一次任务"))}</div><pre class="job-report">${e(JSON.stringify(state.lastJob.result||state.lastJob.error,null,2))}</pre></section>`:''}</div>`;}
async function loadImage(target:Element){
  if(target.classList.contains('loaded')||target.classList.contains('loading'))return;
  const face=target.getAttribute('data-face'),media=target.getAttribute('data-media');
  const remote=target.hasAttribute('data-remote-photo'),variant=target.getAttribute('data-variant')||'grid';
  const session=editorSession(state.status);
  const key=(session??'')+':'+(face?'face:'+variant+':'+face:'media:'+media);
  const status=variant==='detail'?target.parentElement?.querySelector<HTMLElement>('[data-photo-status]'):null;
  const retry=variant==='detail'?target.parentElement?.querySelector<HTMLButtonElement>('[data-action="retry-remote-photo"]'):null;
  target.classList.remove('failed');target.classList.add('loading');
  if(status)status.textContent=remote?t('正在加载网盘预览…'):t('正在打开资料…');
  if(retry)retry.hidden=true;
  try{
    let url=remote?undefined:imageCache.get(key);
    if(!url){const data=await rpc<{data:string|null}>('image',{...(face?{face_id:face,variant}:{asset_id:media,variant}),...vaultScope()});
      if(!data.data)throw new Error(remote?t('网盘暂未提供可用预览。'):t('暂时没有预览'));
      url=data.data;
      if(session!==editorSession(state.status))return;
      if(!remote){if(imageCache.size>180)imageCache.delete(imageCache.keys().next().value!);imageCache.set(key,url);}
    }
    if(target.isConnected){target.setAttribute(target.tagName.toLowerCase()==='image'?'href':'src',url);target.classList.add('loaded');}
    if(status)status.textContent='';
  }catch(err){target.classList.add('failed');if(status)status.textContent=translateError(err);if(retry)retry.hidden=false;}
  finally{target.classList.remove('loading');}
}
async function hydrateImages(){
  observer?.disconnect();
  const queue:Element[]=[];let active=0;
  function pump(){while(active<3&&queue.length){const target=queue.shift()!;if(!target.isConnected)continue;active++;void loadImage(target).finally(()=>{active--;pump();});}}
  observer=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){observer!.unobserve(entry.target);queue.push(entry.target);}pump();},{rootMargin:'0px'});
  document.querySelectorAll('[data-media],[data-face]').forEach(el=>{if(!el.classList.contains('loaded'))observer!.observe(el);});
}
function resetFilters(){
  clearTimeout(searchTimer);
  filtersOpen=false;
  Object.assign(state,freshFilters());
}
function vaultScope(session=editorSession(state.status)){return session?{vault_session:session}:{};}
async function fetchTimeline(session:string|undefined,offset=0,depth=60) {
  const params={...timelineParams(state,offset),...vaultScope(session)};
  const serial=revision;
  const limit=Math.max(60,Math.min(120,depth));
  const page=await rpc<Timeline>('timeline',{...params,limit});
  // Preserve already loaded pages when editing a story or correcting a date.
  while(serial===revision && page.items.length<Math.min(depth,page.total-offset)){
    const next=await rpc<Timeline>('timeline',{
      ...params,offset:offset+page.items.length,limit:Math.min(120,depth-page.items.length),include_months:false,include_companions:false
    });
    if(!next.items.length)break;
    page.items.push(...next.items);
  }
  return page;
}
async function updateTimeline(append=false) {
  const serial=++revision;
  state.loading=true;
  const previous=state.timeline;
  try {
    const result=await fetchTimeline(editorSession(state.status),append?previous.items.length:0);
    if(serial!==revision)return;
    if(append) {
      const ids=new Set(previous.items.map(a=>a.id));
      result.items=[...previous.items,...result.items.filter(a=>!ids.has(a.id))];
      result.months=previous.months;
      result.companions=previous.companions;
      result.companion_count=previous.companion_count;
      result.selected_people=previous.selected_people;
    }
    state.timeline=result;
    render();
  } finally {
    if(serial===revision)state.loading=false;
  }
}
async function refresh(retainDepth=false){
  const serial=++revision;state.loading=true;
  try{const status=await rpc<Status>('status');if(serial!==revision)return;
    if(status.active_job?.method&&watchingJob!==status.active_job.id){
      state.job=status.active_job;
      void watchJob(status.active_job.id,status.active_job.method,vaultScope(editorSession(status))).catch(error);
    }
    if(!status.vault){state.status=status;state.summary=null;state.drafts=[];render();return;}
    const session=editorSession(status);
    if(state.status && editorSession(state.status)!==session){
      resetFilters();imageCache.clear();state.lastJob=null;dismissedResume=undefined;
      graphFocus=undefined;graphLayer='all';state.graph=null;storyYear='all';storyQuery='';
      retainDepth=false;
    }
    const available=state.year==='all'||(state.year==='unknown'?status.vault.unknown_dates>0:status.vault.years.includes(state.year));
    if(!available){
      state.year='all';
      state.month='all';
    }
    if(state.month==='unknown'&&!status.vault.unknown_dates)state.month='all';
    const graphRequest=state.view==='people'?
      rpc<Graph>('graph',{...spanDates(state),focus_id:graphFocus,auto_focus:true,...vaultScope(session)}):Promise.resolve(null);
    const peopleRequest=state.view==='people'?graphRequest.then(g=>g?.nodes??[]):
      state.view!=='stories'?Promise.resolve([]):
      rpc<Person[]>('people',vaultScope(session));
    const [people,timeline,graph,stories,drafts]=await Promise.all([
      peopleRequest,
      state.view==='timeline'?fetchTimeline(session,0,retainDepth?state.timeline.items.length:60):Promise.resolve(state.timeline),
      graphRequest,
      state.view==='stories'?rpc<Story[]>('stories',{with_cover:true,...vaultScope(session)}):Promise.resolve([] as Story[]),
      session?rpc<DraftSummary[]>('draft.list',{vault_session:session}):Promise.resolve([])]);
    if(serial!==revision)return;
    if(state.view==='people'&&!people.some(p=>p.id===graphFocus))graphFocus=people[0]?.id;
    state.status=status;state.summary=status.vault;state.drafts=drafts;state.people=people;state.timeline=timeline;state.graph=graph;state.stories=stories;render();
  }catch(err){error(err);if(!state.summary)render();}finally{if(serial===revision)state.loading=false;}
}
function formError(form:HTMLFormElement,err:unknown){
  const message=form.querySelector('[role=alert]')??document.createElement('p');
  message.setAttribute('role','alert');message.className='warning';
  message.textContent=translateError(err);
  form.append(message);
  message.scrollIntoView({block:'nearest'});
}
function showModal(title:string,body:string,submit?: (data:FormData)=>Promise<void>){
  if(closeEditor)return;
  if(modal.open)modal.close();
  modal.innerHTML=`<button class="modal-close" data-action="close-modal" aria-label="${e(t("关闭"))}">${icon('close')}</button><h2 id="modal-title">${title}</h2>${body}`;
  modal.showModal();
  const form=modal.querySelector('form');
  if(form&&submit)form.onsubmit=async event=>{event.preventDefault();const button=form.querySelector<HTMLButtonElement>('[type=submit]');if(button)button.disabled=true;try{await submit(new FormData(form));if(form.isConnected)modal.close();await refresh();}catch(err){formError(form,err);}finally{if(button)button.disabled=false;}};
  void hydrateImages();
}
async function openVault(){const path=await chooseFolder(t("选择人生资料库的位置（新建时会使用其中的 YoreviaVault 子目录）"),"vault.open");if(!path)return;await rpc('vault.open',{path});state.view='timeline';resetFilters();state.lastJob=null;imageCache.clear();await refresh();}
async function addLocalSource(){if(!state.summary){await openVault();if(!state.summary)return;}const scope=vaultScope();const path=await chooseFolder(t("选择原始照片、视频或文字资料所在的文件夹"),"source.add");if(!path)return;const source=await rpc<{id:string}>('source.add',{path,...scope});state.view='timeline';resetFilters();await beginJob('scan.start',{source_id:source.id},scope);}
async function addSource(){
  if(!state.summary){await openVault();if(!state.summary)return;}
  if(isDemo) {toast(t('虚构示例 · 只读'));return;}
  const cloud = isLocalWeb ? t('递归索引当前目录的照片；浏览时才加载预览，不下载原图。')
    : t('只下载你勾选的文件，不递归导入文件夹，不修改网盘原件。每次最多 100 个文件、2 GiB，单文件最多 1 GiB。选择仅限当前页。');
  showModal(t('连接你的记忆来源'), `<div class="source-choices">
    <button class="source-choice" data-action="local-source">${icon('folder')}
      <span><strong>${e(t('本地照片、视频或文字文件夹'))}</strong>
      <small>${e(t('只读索引文件夹及其子目录，原件保留在原处。'))}</small></span>${icon('arrow')}
    </button>
    <button class="source-choice" data-action="baidu-source">${icon('photo')}
      <span><strong>${e(t('百度网盘 · 开发者预览'))}</strong>
      <small>${e(cloud)} ${e(t('登录仅在本次服务运行期间有效。'))}</small></span>${icon('arrow')}
    </button>
    <p class="hint">${e(t('百度网盘暂需开发者 Access Token，普通用户一键登录尚未上线。'))}</p>
  </div>`);
}
function jobActivity(job:Job){
  if(job.method?.startsWith('backup.'))return t('· 备份与恢复');
  if(job.method==='baidu.scan_photos')return t('· 网盘照片索引');
  if(job.method==='baidu.import')return t('· 所选文件下载与索引');
  if(job.method==='faces.start')return t('· 人像分析');
  return t('· 本地资料索引');
}
function jobLabel(job:Job) {
  // A local filename is user content, even if it looks like an interface string.
  if(job.method==='scan.start' && job.done>0)return job.label;
  if(job.method==='baidu.import' && job.label.startsWith('从百度网盘下载：')){
    return t('从百度网盘下载：{name}',{name:job.label.slice('从百度网盘下载：'.length)});
  }
  return t(job.label);
}
function jobCount(job:Job){
  if(!job.total&&job.method?.startsWith('backup.'))return t('操作在本机进行');
  return job.total?`${job.done} / ${job.total} ${jobActivity(job)}`:
    `${t('已检查 {count} 份',{count:job.done.toLocaleString(locale())})} ${jobActivity(job)}`;
}
function jobBanner(){
  const job=state.job;
  if(!job)return '';
  return `<aside class="job" aria-live="polite"><span class="spinner"></span>
    <div><strong>${e(jobLabel(job))}</strong><small>${e(jobCount(job))}</small>
    <progress ${job.total?`max="${job.total}" value="${job.done}"`:''}></progress></div>
    <button class="text-button" data-action="cancel-job">${e(t("取消"))}</button></aside>`;
}
let watchingJob:string|undefined;
async function beginJob(method:string,params:Record<string,unknown>,scope=vaultScope()){
  const response=await rpc<{job_id:string}>(method,{...params,...scope});
  await watchJob(response.job_id,method,scope);
}
async function watchJob(id:string,method:string,scope:{vault_session?:string}){
  if(watchingJob===id)return;
  watchingJob=id;
  try{
    await pollJob(id,method,scope);
  }finally{
    if(watchingJob===id){
      watchingJob=undefined;
      if(state.job?.id===id){state.job=null;root.querySelector('.job')?.remove();}
    }
  }
}
async function pollJob(id:string,method:string,scope:{vault_session?:string}){
  while(watchingJob===id){
    const job=await rpc<Job>('job.status',{job_id:id,...scope});
    if(watchingJob!==id)return;
    job.method=method;
    if(job.status!=='running'){
      state.lastJob=job;
      if(method==='scan.start')dismissedResume=undefined;
      state.job=null;
      if(method.startsWith('backup.')){
        await refresh();
        if(!modal.open&&state.status?.last_backup?.id===job.id){
          const result=backupResult(job);
          showModal(e(result.title),result.body);
        }else toast(t('请在「资料与隐私」查看备份结果。'));
        return;
      }
      if(job.status==='error') toast(job.error?translateError(job.error):t('任务失败'));
      else if(job.status==='cancelled')toast(t('已取消，已完成的索引保留。'));
      else {
        const errors=Number(job.result?.error_count??(job.result?.errors as unknown[])?.length??0)
          +Number(job.result?.walk_error_count??(job.result?.walk_errors as unknown[])?.length??0);
        if(errors) toast(t('处理完成，有 {count} 项需检查。请看「资料与隐私」中的任务报告。',{count:errors}));
        else if(method==='baidu.scan_photos') toast(t('网盘照片索引完成。浏览时按需加载预览。'));
        else if(method==='scan.start'){
          if(state.view!=='timeline')toast(t('本地索引完成。新增 {added} 份，已收录 {reused} 份。',{added:Number(job.result?.added||0),reused:Number(job.result?.reused||0)}));
        }
        else toast(t('本地整理完成。你的记忆已留在资料库。'));
      }
      await refresh();
      return;
    }
    state.job=job;
    const jobEl=document.querySelector<HTMLElement>('.job');
    if(!jobEl) render();
    else {
      jobEl.querySelector('strong')!.textContent=jobLabel(job);
      jobEl.querySelector('small')!.textContent=jobCount(job);
      const progress=jobEl.querySelector('progress')!;
      if(job.total){progress.max=job.total;progress.value=job.done;}
      else progress.removeAttribute('value');
    }
    await new Promise(r=>setTimeout(r,550));
  }
}
function faceConsent(){const scope=vaultScope();showModal(t("让那些面孔，重新相连。"),`<p>${e(t("将分析已连接照片中的人像，生成本地头像和特征向量，并尝试将同一个人归类。"))}</p><div class="consent-note">${icon('lock')}${e(t("原始照片、人脸特征和人物名字都不上传。不会推断年龄、性别、民族或关系亲疏。自动归类可能出错，请按需要修正。"))}</div>${!state.status?.models.installed?`<p class="warning">${e(t("当前构建未安装模型。请到「资料与隐私」查看离线模型的准备方式。确认后仍会提示缺少模型，不会自动下载。"))}</p>`:''}<form><label class="check-field"><input name="consent" type="checkbox" required>${e(t("我同意在这台设备上分析这些照片中的人像。"))}</label><button class="button primary" type="submit">${e(t("开始本地分析"))}</button></form>`,async()=>{void beginJob('faces.start',{consent:true},scope).catch(error);});}
function editorSession(status:Status|null) {
  return isDesktop || isDemo ? undefined : status?.vault_session ?? undefined;
}
async function writeStory(assetIds:string[]=[],story?:Story,draftId?:string) {
  if (closeEditor) return;
  const origin=modal.querySelector<HTMLElement>('.asset-detail')?.dataset.current;
  const session = editorSession(state.status);
  const draft = draftId ? await rpc<StoryDraft>('draft.get',{vault_session:session,draft_id:draftId}) : undefined;
  // A year filter must never silently remove linked people outside that year.
  const people = state.view==='stories'?state.people:await rpc<Person[]>('people',vaultScope(session));
  if (closeEditor || session !== editorSession(state.status)) return;
  closeEditor = openStoryEditor({
    modal,session,people,assetIds,story,draft,hydrate:hydrateImages,hasAssets:Boolean(state.summary?.assets),
    finished(message,saved) {
      closeEditor=undefined;
      if(saved&&state.view==='stories'){storyYear='all';storyQuery='';}
      if(message) toast(message);
      void refresh(true).then(()=>{
        if(!origin||modal.open||state.view!=='timeline'||editorSession(state.status)!==session)return;
        const card=root.querySelector<HTMLButtonElement>(`.memory-card[data-asset="${CSS.escape(origin)}"]`);
        card?.focus({preventScroll:true});
        card?.scrollIntoView({block:'nearest',inline:'nearest'});
      });
    }
  });
}
function requestClose() {
  if (closeEditor) closeEditor();
  else modal.close();
}
function showAsset(id:string){
  if(closeEditor)return;
  openViewer({
    id,modal,scope:vaultScope(),hydrate:hydrateImages,dateChanged:()=>refresh(true),
    timeline:state.view==='timeline'&&!modal.open?()=>state.timeline:undefined,
    loadMore:()=>updateTimeline(true)
  });
}
async function correctPeople(owner?:string,start?:'merge'|'history',scope=vaultScope()){
  if(isDemo||isDesktop||closeEditor)return;
  await openCorrections({modal,owner,scope,start,hydrate:hydrateImages,changed:async()=>{
    imageCache.clear();
    await refresh(true);
  }});
}

async function showPerson(id:string){
  const scope=vaultScope();
  const all=await rpc<Person[]>('people',scope);
  const p=all.find(x=>x.id===id);
  if(!p)return;
  let tools='';
  if(isDesktop){
    const faceList=await rpc<{items:{id:string;asset_id:string;captured_at:string|null;title:string}[];total:number}>('person.faces',{person_id:id,...scope});
    tools=`${all.length>1?`<div class="merge-row"><label>${e(t("其实是同一个人？"))}<select id="merge-target"><option value="">${e(t("选择另一个分组"))}</option>${all.filter(x=>x.id!==id).map(x=>`<option value="${e(x.id)}">${e(personName(x))} · ${x.count} ${e(t("张"))}</option>`).join('')}</select></label><button class="button secondary small" data-merge="${e(id)}">${e(t("合并到此人物"))}</button></div>`:''}<h3 class="face-heading">${e(t("归类到这里的人像"))} <small>${faceList.total} ${e(t("个 · 显示前 100 个"))}</small></h3><div class="face-review">${faceList.items.map(f=>`<div><button data-asset="${e(f.asset_id)}"><img data-face="${e(f.id)}" alt="${e(f.title)}"><small>${e(f.captured_at?.slice(0,4)||t("未知年份"))}</small></button><button class="text-button" data-split="${e(f.id)}">${e(t("不是此人 · 拆分"))}</button></div>`).join('')}</div>`;
  }else if(!isDemo){
    tools=`<div class="profile-corrections">
      <button class="button secondary" data-profile-review>${icon('check')}${e(t('核对人像'))}</button>
      ${all.length>1?`<button class="text-button" data-profile-merge>${e(t('合并人物'))}${icon('arrow')}</button>`:''}
    </div>`;
  }
  showModal(e(personName(p)),`<div class="person-header">${avatar(p,'large-avatar')}
      <div><p>${e(t("最早影像：{date}",{date:dateLabel(p.first_seen)}))}</p>
      <p>${e(t("最近影像：{date}",{date:dateLabel(p.last_seen)}))}</p>
      <small>${e(t("仅表示资料中的时间，不代表相识或关系结束。"))}</small></div></div>
    <form class="person-form">
      <label>${e(t("你如何称呼这个人"))}<input name="name" maxlength="100" value="${e(p.name)}" placeholder="${e(t("名字或只有你知道的称呼"))}"></label>
      <label>${e(t("关于这个人"))}<textarea name="description" rows="3" maxlength="5000">${e(p.description)}</textarea></label>
      ${isDemo?'':`<button type="submit" class="button primary small">${e(t("保存名字与说明"))}</button>`}
    </form><div class="person-tools">
      <button class="button secondary" data-graph-focus="${e(id)}">${e(t("人物关系图谱"))}</button>
      <button class="button secondary" data-filter-person="${e(id)}">${e(t("查看相关时光"))}</button>
      ${isDemo?'':`<button class="button secondary" data-relate="${e(id)}">${e(t("记录真实关系"))}</button>`}
    </div>${tools}`,async data=>{
    await rpc('person.rename',{person_id:id,name:data.get('name'),description:data.get('description'),...scope});
  });
  const form=modal.querySelector<HTMLFormElement>('.person-form')!;
  if(isDemo)form.querySelectorAll<HTMLInputElement>('input,textarea').forEach(el=>el.disabled=true);
  for(const button of modal.querySelectorAll<HTMLButtonElement>('.profile-corrections button')){
    button.onclick=()=>{
      const data=new FormData(form);
      if((data.get('name')!==p.name||data.get('description')!==p.description)
        &&!window.confirm(t('当前称呼或说明尚未保存。要放弃这些修改并继续吗？')))return;
      void correctPeople(id,button.hasAttribute('data-profile-merge')?'merge':undefined,scope).catch(error);
    };
  }
}
async function relate(id:string,link?:Graph['relationships'][number]){
  if(isDemo){toast(t('虚构示例 · 只读'));return;}
  const scope=vaultScope();
  const all=await rpc<Person[]>('people',scope);
  const partner=all.find(p=>p.id===link?.b);
  const source=all.find(p=>p.id===id);
  if(!source)return;
  showModal(t('关系，由你来定义。'),`<form class="story-form">
    <p class="hint">${e(t('这是你手动记录的关系。系统不会把同框自动当成朋友、同事或家人。'))}</p>
    <strong>${e(personName(source))}${partner?' × '+e(personName(partner)):''}</strong>
    ${link?'':`<label>${e(t('另一个人'))}<select name="b" required><option value="">${e(t('选择人物'))}</option>
      ${all.filter(p=>p.id!==id).map(p=>`<option value="${e(p.id)}">${e(personName(p))}</option>`).join('')}</select></label>`}
    <label>${e(t('关系名称'))}<input name="label" required maxlength="100" value="${e(link?.label)}" placeholder="${e(t('例如：同学 / 同事 / 朋友'))}"></label>
    <div class="two-col">
      <label>${e(t('开始日期（可空）'))}<input type="date" name="start" value="${e(link?.start_date)}"></label>
      <label>${e(t('结束日期（可空）'))}<input type="date" name="end" value="${e(link?.end_date)}"></label>
    </div>
    <div class="editor-buttons">
      <button type="submit" class="button primary">${e(t('保存关系'))}</button>
      ${link?`<button type="button" class="text-button" data-remove-link>${e(t('移除这条关系'))}</button>`:''}
    </div>
  </form>`,async data=>{
    const values={...scope,label:data.get('label'),start_date:data.get('start')||null,end_date:data.get('end')||null};
    if(link)await rpc('relationship.revise',{...values,previous:link});
    else await rpc('relationship.add',{...values,a:id,b:data.get('b')});
    if(state.view==='people'){
      graphLayer='all';
      // A save outside the selected year should still reveal the new record.
      const {year,start_date:first,end_date:last}=spanDates(state);
      const people=state.people;
      const {start_date:start,end_date:end}=values;
      const peer=link?(graphFocus===link.a?link.b:link.a):data.get('b');
      const seen=people.some(p=>p.id===peer&&p.count>0)&&people.some(p=>p.id===graphFocus&&p.count>0);
      const visible=(!first&&year==='all')||(year==='unknown'||(!start&&!end)?seen:
        (!start||String(start)<=(last??year+'-12-31'))&&(!end||String(end)>=(first??year+'-01-01')));
      if(!visible){
        resetFilters();
        toast(t('关系已保存，已切换到全部时光查看。'));
      }
    }
  });
  const remove=modal.querySelector<HTMLButtonElement>('[data-remove-link]');
  if(link&&remove)remove.onclick=async()=>{
    if(!window.confirm(t('移除这条手动关系？同框记录、人物和故事都会保留。')))return;
    remove.disabled=true;
    try{
      await rpc('relationship.remove',{...scope,previous:link});
      if(remove.isConnected)modal.close();
      await refresh();
    }catch(err){if(remove.isConnected)formError(remove.closest('form')!,err);}
    finally{remove.disabled=false;}
  };
}

async function backupAction(target:HTMLElement){
  const {action,source,jobId}=target.dataset;
  const scope=vaultScope();
  const button=target as HTMLButtonElement;
  const panel=target.closest('.backup-info');
  const feedback=panel?.querySelector<HTMLElement>('[role=alert]');
  if(feedback)feedback.textContent='';
  button.disabled=true;
  try{
    if(action==='open-restored'){
      await rpc('backup.open',{restore_id:jobId,...scope});
      modal.close();
      state.view='timeline';
      await refresh();
      toast(t('已打开恢复副本。'));
      return;
    }
    if(action==='reconnect-source'){
      const path=await chooseFolder(t('重新连接原始资料目录'),'source.relink');
      if(!path||!target.isConnected)return;
      await rpc('source.relink',{path,source_id:source,...scope});
      await beginJob('scan.start',{source_id:source,force:true},scope);
      return;
    }
    if(action==='verify-backup'){
      const path=await chooseFolder(t('选择 Yorevia 备份文件夹'),'backup.verify');
      if(path&&target.isConnected)await beginJob('backup.verify',{path},scope);
      return;
    }
    const save=action==='save-backup';
    const method=save?'backup.start':'backup.restore';
    const destination=await chooseFolder(save?t('选择新备份的存放位置'):t('选择恢复副本的存放位置'),method);
    if(!destination||!target.isConnected||!modal.open)return;
    const include_originals=!!panel?.querySelector<HTMLInputElement>('[name=originals]')?.checked;
    const params=save?{destination,include_originals}:{destination,verification_id:jobId};
    modal.close();
    await beginJob(method,params,scope);
  }catch(err){
    if(feedback?.isConnected&&modal.open)feedback.textContent=translateError(err);
    else error(err);
  }finally{button.disabled=false;}
}

async function handleClick(target:HTMLElement){
  const d=target.dataset;
  if(d.view){
    const keyboard = target.matches(':focus-visible');
    clearTimeout(searchTimer);state.view=d.view as View;
    await refresh();
    const main = root.querySelector('main');
    if (main) main.scrollTop=0;
    if (keyboard) root.querySelector<HTMLButtonElement>('.sidebar [aria-current="page"]')?.focus({preventScroll:true});
    return;
  }
  if(d.year){await selectYear(d.year);return;}
  if(d.asset){showAsset(d.asset);return;}
  if(d.graphFocus){await focusPerson(d.graphFocus);return;}
  if(d.layer==='all'||d.layer==='shared'||d.layer==='manual'){
    graphLayer=d.layer;render();
    root.querySelector<HTMLElement>(`[data-layer="${graphLayer}"]`)?.focus({preventScroll:true});
    return;
  }
  if(d.revise){
    const link=state.graph?.relationships.find(r=>r.id===d.revise);
    if(link)await relate(link.a,link);
    return;
  }
  if(d.person){await showPerson(d.person);return;}
  if(d.resumeDraft){await writeStory([],undefined,d.resumeDraft);return;}
  if(d.story){
    const stories=state.view==='stories'?state.stories:await rpc<Story[]>('stories',{story_id:d.story,...vaultScope()});
    const story=stories.find(s=>s.id===d.story);
    if(story&&target.isConnected)await writeStory([],story);
    return;
  }
  if(d.scan||d.verify){if(modal.open)modal.close();await beginJob('scan.start',{source_id:d.scan||d.verify,force:Boolean(d.verify)});return;}
  if(d.reveal){await revealAsset(d.reveal,vaultScope());return;}
  if(d.writeFor){await writeStory([d.writeFor]);return;}
  if(d.filterPerson){
    const {year,start,end,month}=state;
    clearTimeout(searchTimer);
    if(state.view!=='timeline'){resetFilters();Object.assign(state,{year,start,end,month});}
    state.person=d.filterPerson;state.companion=d.companion??null;
    state.view='timeline';modal.close();await refresh();root.querySelector('main')?.scrollTo(0,0);return;
  }
  if(d.relate){await relate(d.relate);return;}
  if(d.merge&&isDesktop){const merge=modal.querySelector<HTMLSelectElement>('#merge-target')?.value;if(!merge){toast(t("请先选择要合并的分组。"));return;}if(!window.confirm(t("将两个分组合并到此人物，并保留关联故事。确认是同一个人吗？")))return;await rpc('person.merge',{keep:d.merge,merge,...vaultScope()});imageCache.clear();await refresh();await showPerson(d.merge);return;}
  if(d.split&&isDesktop){const name=window.prompt(t("将这个人像拆分为新人物。可填写名字，也可留空。"));if(name===null)return;const result=await rpc<{person_id:string}>('face.split',{face_id:d.split,name,...vaultScope()});await refresh();await showPerson(result.person_id);return;}
  switch(d.action){
    case 'review-faces':await correctPeople(d.owner);break;
    case 'correction-log':await correctPeople(undefined,'history');break;
    case 'all-companions':allCompanions(modal,state,vaultScope(),hydrateImages);break;
    case 'pick-time':{
      if(!state.summary)return;
      const graph=state.view==='people';
      const filters=graph?{...freshFilters(),year:state.year,month:state.month,start:state.start,end:state.end}:state;
      choosePeriod(modal,state.summary,filters,vaultScope(),span=>{
        clearTimeout(searchTimer);
        Object.assign(state,span,{person:null,companion:null});
        void refresh().then(()=>{
          root.querySelector<HTMLElement>('[data-action=pick-time]')?.focus({preventScroll:true});
          root.querySelector('main')?.scrollTo(0,0);
        });
      });
      break;
    }
    case 'all-time':await selectYear('all');break;
    case 'dismiss-scan':
      if(d.resumeId)dismissedResume=d.resumeId;
      else dismissedScan=state.lastJob?.id;
      target.closest('.import-summary')?.remove();
      root.querySelector<HTMLInputElement>('#search')?.focus({preventScroll:true});
      break;
    case 'review-undated':resetFilters();await selectYear('unknown');break;
    case 'new-backup':{
      const info=await rpc<BackupCounts>('backup.info',vaultScope());
      if(target.isConnected)showModal(t('创建备份'),createPanel(info));
      break;
    }
    case 'last-backup':{
      const job=state.status?.last_backup;
      if(job){const result=backupResult(job);showModal(e(result.title),result.body);}
      break;
    }
    case 'verify-backup':
    case 'save-backup':
    case 'restore-copy':
    case 'open-restored':
    case 'reconnect-source':await backupAction(target);break;
    case 'scan-report':{
      const src=state.summary?.sources.find(item=>item.id===d.source);
      if(!src)return;
      const report=await rpc<ScanReport>('scan.report',{source_id:src.id,...vaultScope()});
      if(target.isConnected)showModal(t('导入报告'),scanDetails(report,src,!!state.job));
      break;
    }
    case 'home':case 'reset-filters':resetFilters();state.view='timeline';await refresh();root.querySelector('main')?.scrollTo(0,0);break;
    case 'open-vault':await openVault();break;
    case 'retry-vault':{
      const button=target as HTMLButtonElement;
      button.disabled=true;
      try {
        await rpc('local.reopen');
        await refresh();
        toast(t('已重新打开上次的资料库。'));
      } finally {button.disabled=false;}
      break;
    }
    case 'add-source':await addSource();break;
    case 'local-source':modal.close();await addLocalSource();break;
    case 'retry-remote-photo':{const photo=modal.querySelector('[data-variant=detail]');if(photo)await loadImage(photo);break;}
    case 'baidu-source':await showBaidu(modal,beginJob,error,vaultScope());break;
    case 'analyze-faces':if(isDemo){toast(t('虚构示例 · 只读'));return;}if(!state.summary){await openVault();if(!state.summary)return;}faceConsent();break;
    case 'write-story':await writeStory();break;
    case 'toggle-filters':
      filtersOpen=!filtersOpen;
      target.setAttribute('aria-expanded',String(filtersOpen));
      break;
    case 'clear-person':state.person=null;state.companion=null;await updateTimeline();break;
    case 'load-more':{
      const start=state.timeline.items.length;
      (target as HTMLButtonElement).disabled=true;
      try{await updateTimeline(true);}finally{(target as HTMLButtonElement).disabled=false;}
      root.querySelectorAll<HTMLButtonElement>('.memory-card')[start]?.focus();
      break;
    }
    case 'close-modal':requestClose();break;
    case 'cancel-job':if(state.job)await rpc('job.cancel',{job_id:state.job.id,...vaultScope()});break;
    case 'exit-demo':location.href=location.pathname;break;
    case 'export':{const result=await rpc<{path:string;size:number}>('export',{locale:locale(),...vaultScope()});showModal(t("你的故事，已经可以带走。"),`<p>${e(t("导出包已写入人生资料库的 exports 文件夹。"))}</p><p class="path">${e(result.path)}</p><p>${e(t("解压后打开 index.html，即可离线阅读故事册；也可以通过浏览器打印为 PDF。"))}</p><p class="hint">${e(t("约 {size} MB。包含私人文字和预览图，请谨慎分享。",{size:new Intl.NumberFormat(locale(),{minimumFractionDigits:1,maximumFractionDigits:1}).format(result.size/1024/1024)}))}</p>`);break;}
    case 'erase-biometrics':{if(!window.confirm(t("删除所有本地人脸特征与头像缓存？你写下的名字、关系和故事仍然保留。")))return;await rpc('biometrics.erase',{confirm:'ERASE',...vaultScope()});imageCache.clear();await refresh();toast(t("本地特征与头像缓存已删除。历史备份和磁盘快照不在此次删除范围内。"));break;}
  }
}
document.addEventListener('click',event=>{const target=(event.target as Element).closest<HTMLElement>('[data-action],[data-graph-focus],[data-layer],[data-revise],[data-view],[data-year],[data-asset],[data-person],[data-story],[data-resume-draft],[data-scan],[data-verify],[data-reveal],[data-write-for],[data-filter-person],[data-relate],[data-merge],[data-split]');if(target)void handleClick(target).catch(error);});
document.addEventListener('input',event=>{
  const field=event.target;
  if(!(field instanceof HTMLInputElement))return;
  if(field.id==='story-search'){
    storyQuery=field.value;
    const {count,html}=storyResults(state.stories,state.people,storyYear,storyQuery);
    root.querySelector<HTMLElement>('[data-story-total]')!.textContent=t('{count} 篇故事',{count});
    root.querySelector<HTMLElement>('.story-list')!.innerHTML=html;
    void hydrateImages();
    return;
  }
  if(field.id==='find-person'){
    const query=field.value.trim().toLocaleLowerCase();
    const buttons=root.querySelectorAll<HTMLButtonElement>('.person-directory button');
    let matches=0;
    for(const b of buttons){
      b.hidden=!b.querySelector('strong')?.textContent?.toLocaleLowerCase().includes(query);
      if(!b.hidden)matches++;
    }
    root.querySelector<HTMLElement>('[data-no-person]')!.hidden=matches>0;
    return;
  }
  if(field.id!=='search')return;
  clearTimeout(searchTimer);
  if((event as InputEvent).isComposing)return;
  state.query=field.value;
  searchTimer=setTimeout(()=>void updateTimeline().catch(error),250);
});
document.addEventListener('change',event=>{
  const field=event.target;
  if(!(field instanceof HTMLSelectElement))return;
  if(field.id==='graph-center'){void focusPerson(field.value,true).catch(error);return;}
  if(field.id==='mobile-year'){void selectYear(field.value).catch(error);return;}
  if(!field.dataset.filter)return;
  const key=field.dataset.filter;
  if(key==='kind'||key==='month'||key==='linked'||key==='order'){
    clearTimeout(searchTimer);
    state[key]=field.value;
    void updateTimeline().catch(error);
  }
});
document.addEventListener('keydown',event=>{
  const target=event.target as HTMLElement;
  if(!modal.open&&event.key==='/'&&!['INPUT','TEXTAREA','SELECT'].includes(target.tagName)){
    const search=root.querySelector<HTMLInputElement>('#search,#find-person,#story-search');
    if(search){event.preventDefault();search.focus();}
  }
});
modal.addEventListener('cancel',event=>{
  if(event.target===modal && closeEditor){event.preventDefault();closeEditor();}
});
modal.addEventListener('click',event=>{if(event.target===modal){const r=modal.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)requestClose();}});
document.addEventListener('change',event=>{
  const picker=event.target;
  if(!(picker instanceof HTMLSelectElement)||picker.id!=='app-language')return;
  if(modal.open){picker.value=preference();return;}
  const value=picker.value;
  if(value==='system'||value==='zh-CN'||value==='en')setPreference(value);
});
subscribe(()=>{
  // The modal is outside the app shell. Keep open forms and authorization sessions intact.
  const search=document.querySelector<HTMLInputElement>('#search');
  const searching=search===document.activeElement;
  if(search)state.query=search.value;
  const switching=document.activeElement?.id==='app-language';
  render();
  if(switching)document.querySelector<HTMLSelectElement>('#app-language')?.focus();
  if(searching){
    const next=document.querySelector<HTMLInputElement>('#search');
    next?.focus();
    next?.setSelectionRange(search?.selectionStart??0,search?.selectionEnd??0);
  }
});
render();void refresh();
