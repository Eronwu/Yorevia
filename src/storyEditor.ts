import {referencePanel,attachReferences} from './storyLinks.js';
import {rpc, isDemo} from './bridge.js';
import {escapeHTML as e,dateLabel} from './domain.js';
import {t, translateError} from './i18n.js';
import type {Person, Story, StoryDraft} from './types.js';

type DraftRef = Pick<StoryDraft,'draft_id'|'revision'>;
type Outcome = 'save'|'copy'|'keep'|'discard';
const staleDraft = '草稿已变更或移除。请重新打开草稿。';
const changedVault = '资料库已切换。请复制未保存的文字，然后重新打开原资料库。';
const changedStory = '故事已在其他窗口更新。请另存为新故事，保留两个版本。';
interface EditorOptions {
  modal:HTMLDialogElement;
  session?:string;
  people:Person[];
  hasAssets:boolean;
  hydrate:()=>void;
  assetIds:string[];
  story?:Story;
  draft?:StoryDraft;
  finished:(message?:string,saved?:boolean)=>void;
}

export function openStoryEditor({modal, session, people, assetIds, story, draft, finished, hydrate, hasAssets}:EditorOptions) {
  const initial = draft ?? story;
  const storyId = draft?.story_id ?? story?.id ?? null;
  const base = draft?.base_updated_at ?? story?.updated_at ?? null;
  const linked = new Set(initial?.asset_ids ?? assetIds);
  const selected = new Set(initial?.person_ids);
  const heading = draft ? t('继续写草稿') : story ? t('续写这段故事') : t('你想从哪里说起？');
  modal.innerHTML = `
    <button class="modal-close" data-action="close-modal" aria-label="${e(t('关闭'))}">×</button>
    <h2 id="modal-title">${e(isDemo?t('查看故事'):heading)}</h2>
    <form class="story-form story-editor" autocomplete="off">
      <div class="editor-layout">
        <section class="writing-pane">
          <div class="writing-toolbar">
            <span data-length></span>
            <button type="button" class="text-button" data-preview-story aria-pressed="false">${e(t('预览故事'))}</button>
          </div>
          <div class="writing-fields">
            <label>${e(t('故事标题'))}
              <input name="title" maxlength="200" required autofocus placeholder="${e(t('例如：第一次独自离开家的那天'))}">
            </label>
            <label class="story-date">${e(t('发生日期'))}
              <input type="date" name="date" value="${e(initial?.happened_at ?? '')}">
              <small>${e(t('不确定时留空'))}</small>
            </label>
            <label>${e(t('当时的故事'))}
              <textarea name="body" rows="10" placeholder="${e(t('画面之外，还有哪些你记得的细节？'))}"></textarea>
            </label>
          </div>
          <article class="story-paper" hidden tabindex="0"><h3></h3><time></time><p></p></article>
        </section>
        ${referencePanel(people,selected,hasAssets)}
      </div>
      <div class="editor-actions">
        <div class="editor-notes">
          <span role="status" data-draft-state="idle" ${session?'':'hidden'}></span>
          <span role="alert" data-editor-error></span>
        </div>
        <div class="editor-buttons" ${isDemo?'hidden':''}>
          ${session?`<button class="text-button" type="button" data-save-draft>${e(t('保留草稿并关闭'))}</button>`:''}
          <button class="button secondary" type="button" data-save-copy hidden>${e(t('另存为新故事'))}</button>
          <button class="button primary" type="submit" aria-keyshortcuts="Control+Enter Meta+Enter">${e(t('保存这段故事'))}<kbd aria-hidden="true">Ctrl / ⌘ ↵</kbd></button>
        </div>
      </div>
    </form>
    <dialog class="draft-confirm" aria-labelledby="draft-confirm-title" aria-describedby="draft-explainer">
      <h2 id="draft-confirm-title">${e(t('要保留这次修改吗？'))}</h2>
      <p id="draft-explainer">${e(session?t('草稿只保存在当前资料库。放弃后，已保存的故事仍会保留。'):t('关闭后，未保存的修改会丢失。'))}</p>
      <div class="editor-buttons">
        <button class="button secondary" data-continue-editing autofocus>${e(t('继续写'))}</button>
        ${session?`<button class="button primary" data-keep-draft>${e(t('保留草稿并关闭'))}</button>`:''}
        <button class="text-button" data-discard-draft>${e(session?t('放弃草稿'):t('放弃修改'))}</button>
      </div>
    </dialog>`;
  const form = modal.querySelector<HTMLFormElement>('.story-editor')!;
  const title = form.querySelector<HTMLInputElement>('[name=title]')!;
  const body = form.querySelector<HTMLTextAreaElement>('[name=body]')!;
  // Assign values directly: parsing textarea markup strips an initial newline.
  title.value = initial?.title ?? '';
  body.value = initial?.body ?? '';
  const question = modal.querySelector<HTMLDialogElement>('.draft-confirm')!;
  const status = form.querySelector<HTMLElement>('[data-draft-state]')!;
  const warning = form.querySelector<HTMLElement>('[data-editor-error]')!;
  const copy = form.querySelector<HTMLButtonElement>('[data-save-copy]')!;
  const scope = session ? {vault_session:session} : {};
  let ref:DraftRef|undefined = draft && {draft_id:draft.draft_id, revision:draft.revision};
  let timer:ReturnType<typeof setTimeout>|undefined;
  let writing:Promise<void>|undefined;
  let busy = false;
  let conflict:'draft'|'vault'|undefined;
  let edits = 0, persisted = 0;

  function values() {
    const data = new FormData(form);
    return {
      title:title.value, body:body.value, happened_at:data.get('date') || null,
      asset_ids:[...linked], person_ids:data.getAll('person'), story_id:storyId, base_updated_at:base
    };
  }
  const original = JSON.stringify(values());
  const detachReferences=attachReferences(form,linked,scope,hydrate);
  const fields=form.querySelector<HTMLElement>('.writing-fields')!;
  const preview=form.querySelector<HTMLButtonElement>('[data-preview-story]')!;
  const paper=form.querySelector<HTMLElement>('.story-paper')!;
  const length=form.querySelector<HTMLElement>('[data-length]')!;
  function updateLength(){
    length.textContent=t('正文 {count} 字',{count:Array.from(body.value).length});
  }
  function reading(on:boolean){
    preview.setAttribute('aria-pressed',String(on));
    preview.textContent=on?t('返回编辑'):t('预览故事');
    fields.hidden=on;paper.hidden=!on;
    if(on){
      const date=form.querySelector<HTMLInputElement>('[name=date]')!.value;
      paper.querySelector('h3')!.textContent=title.value.trim()||t('未命名草稿');
      paper.querySelector('time')!.textContent=date?dateLabel(date):'';
      paper.querySelector('p')!.textContent=body.value||t('正文还没有内容。');
    }
  }
  updateLength();
  body.addEventListener('input',updateLength);
  preview.onclick=()=>{reading(paper.hidden);if(paper.hidden)body.focus();else paper.focus({preventScroll:true});};
  form.addEventListener('invalid',()=>reading(false),true);
  form.addEventListener('keydown',event=>{
    if(!event.isComposing&&event.key==='Escape'&&(event.target as Element).matches('[data-editor-search]')){
      event.preventDefault();
      requestClose();
      return;
    }
    if(!isDemo&&!event.isComposing&&event.key==='Enter'&&(event.ctrlKey||event.metaKey)){
      event.preventDefault();if(!busy)form.requestSubmit();
    }
  });
  function inform(kind:string, message:string) {
    status.dataset.draftState = kind;
    if (status.textContent !== message) status.textContent = message;
  }
  function beforeUnload(event:BeforeUnloadEvent) {
    if (edits !== persisted || busy) {
      if (!busy) autosave();
      event.preventDefault();
      event.returnValue = true;
    }
  }
  function onVisibility() {
    if (document.hidden && !busy && edits !== persisted) autosave();
  }
  async function store() {
    if (!session || persisted === edits) return;
    const version = edits;
    inform('saving', t('正在保存草稿…'));
    ref = await rpc<DraftRef>('draft.save', {...scope, ...ref, ...values()});
    persisted = version;
    if (edits === version) inform('saved', t('草稿已保存到当前资料库'));
  }
  function handleConflict(err:unknown) {
    if (!(err instanceof Error)) return;
    if (err.message === staleDraft) {
      // Do not write or remove the other tab's revision. Keep the text here,
      // allowing this window to save its own draft or a separate story.
      ref = undefined;
      conflict = 'draft';
      persisted = -1;
      copy.hidden = false;
    } else if (err.message === changedVault) {
      ref = undefined;
      conflict = 'vault';
      persisted = -1;
      copy.hidden = true;
    }
  }
  function autosave() {
    clearTimeout(timer);
    timer = undefined;
    if (!session || busy || writing || edits === persisted) return;
    const version = edits;
    writing = store().catch(err => {
      handleConflict(err);
      inform('error', t('草稿未保存。{reason}', {reason:translateError(err)}));
    }).finally(() => {
      writing = undefined;
      // Keep only the latest input while an earlier write is in flight.
      if (!busy && version !== edits) autosave();
    });
  }
  form.addEventListener('input', event => {
    if((event.target as Element).matches('[data-editor-search]')||isDemo)return;
    edits++;
    if (!session) return;
    if (!ref && !writing && !conflict && JSON.stringify(values()) === original) {
      clearTimeout(timer);
      timer = undefined;
      persisted = edits;
      inform('idle', t('草稿自动保存在当前资料库，不随故事导出。'));
      return;
    }
    inform('pending', t('正在保存草稿…'));
    // Throttle rather than restart a debounce on each key: long, uninterrupted
    // writing sessions still get frequent recovery points.
    timer ??= setTimeout(autosave, 350);
  });

  function exit(message?:string,saved=false) {
    clearTimeout(timer);
    detachReferences();
    window.removeEventListener('beforeunload', beforeUnload);
    document.removeEventListener('visibilitychange', onVisibility);
    modal.close();
    modal.replaceChildren();
    finished(message,saved);
  }
  async function finish(outcome:Outcome) {
    if (busy) return;
    busy = true;
    clearTimeout(timer);
    timer = undefined;
    question.close();
    form.inert = true;
    warning.textContent = '';
    try {
      // Resolve an earlier revision before saving, keeping or deleting this one.
      await writing;
      if (conflict==='vault' && outcome!=='discard') {
        throw new Error(changedVault);
      }
      if (outcome === 'keep') {
        // An unedited draft may have been saved or discarded by another tab.
        // Check before promising the user it is still available.
        if (ref && persisted === edits) {
          const current = await rpc<DraftRef>('draft.get', {...scope, draft_id:ref.draft_id});
          if (current.revision !== ref.revision) throw new Error(staleDraft);
        } else {
          await store();
        }
        exit(ref ? t('草稿已保存，可在「故事手记」中继续写。') : undefined);
      } else if (outcome === 'discard') {
        if (ref) await rpc('draft.discard', {...scope, ...ref});
        exit();
      } else {
        if (conflict==='draft' && outcome !== 'copy') throw new Error(t('请将这次修改另存为新故事，或保留为独立草稿。'));
        await rpc('story.save', {...scope, ...ref, ...values(), as_copy:outcome==='copy'});
        exit(t('故事已保存到你的资料库。'),true);
      }
    } catch (err) {
      handleConflict(err);
      const message = translateError(err);
      warning.textContent = message;
      if (outcome === 'keep') inform('error', t('草稿未保存。{reason}', {reason:message}));
      if (outcome === 'save' && err instanceof Error && err.message === changedStory) copy.hidden = false;
      if (outcome === 'save' && !conflict && session && edits !== persisted) timer = setTimeout(autosave, 350);
      warning.scrollIntoView({block:'nearest'});
    } finally {
      form.inert = false;
      busy = false;
    }
  }
  function requestClose() {
    if (busy || question.open) return;
    if (isDemo) {exit();return;}
    if (conflict || ref || writing || JSON.stringify(values()) !== original) question.showModal();
    else exit();
  }
  form.onsubmit = event => {event.preventDefault(); if(!isDemo)void finish('save');};
  copy.onclick = () => {if (form.reportValidity()) void finish('copy');};
  form.querySelector('[data-save-draft]')?.addEventListener('click', () => void finish('keep'));
  question.querySelector('[data-continue-editing]')!.addEventListener('click', () => question.close());
  question.querySelector('[data-keep-draft]')?.addEventListener('click', () => void finish('keep'));
  question.querySelector('[data-discard-draft]')!.addEventListener('click', () => void finish('discard'));
  if (session) inform(ref?'saved':'idle', ref?t('草稿已保存到当前资料库'):t('草稿自动保存在当前资料库，不随故事导出。'));
  if (isDemo) {
    form.querySelectorAll('input,textarea,button').forEach(control=>control.setAttribute('disabled',''));
    reading(true);
    preview.hidden=true;
    form.querySelectorAll('.person-checks label:not(:has(:checked))').forEach(label=>label.remove());
    if(!selected.size)form.querySelector('.story-people')?.remove();
    warning.classList.add('demo-label');
    warning.textContent = t('虚构示例 · 只读');
  }
  window.addEventListener('beforeunload', beforeUnload);
  document.addEventListener('visibilitychange', onVisibility);
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
  hydrate();
  if (!isDemo) (title.value ? body : title).focus({preventScroll:true});
  return requestClose;
}
