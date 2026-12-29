import {rpc, chooseFolder, isDemo, isLocalWeb} from './bridge.js';
import {escapeHTML as e} from './domain.js';
import {t, translateError} from './i18n.js';
interface Entry {id:string;name:string;path:string;directory:boolean;size:number;supported:boolean}
interface Listing {items:Entry[];directory:string;page:number;has_more:boolean}
let invocation=0;
let pendingClose:Promise<void>|null=null;
// A developer-only bridge until the public OAuth service is deployed. No credential storage.
export async function showBaidu(modal:HTMLDialogElement, beginJob:(method:string,p:Record<string,unknown>,scope?:{vault_session?:string})=>Promise<void>,
                                onError:(err:unknown)=>void,scope:{vault_session?:string}={}){
  if(isDemo)throw new Error('示例不会连接真实网盘，请使用桌面版或本地开发预览。');
  const request=<T>(method:string,params:Record<string,unknown>={})=>rpc<T>(method,{...params,...scope});
  const current=++invocation;
  // close() queues an event: finish it before installing this session's listener.
  // Repeated clicks share the pending close, and only the newest invocation opens.
  if(modal.open&&!pendingClose){
    pendingClose=new Promise<void>(resolve=>{
      modal.addEventListener('close',()=>{pendingClose=null;resolve();},{once:true});
      modal.close();
    });
  }
  if(pendingClose)await pendingClose;
  if(current!==invocation)return;
  let generation=0;
  let oauthAvailable=false;
  let authAttempt:string|null=null;
  let timer:ReturnType<typeof setTimeout>|undefined;
  const stopAuth=()=>{if(timer)clearTimeout(timer);const attempt=authAttempt;authAttempt=null;if(attempt)void request('baidu.auth.cancel',{attempt}).catch(()=>{});};
  modal.addEventListener('close',()=>{generation++;stopAuth();const input=modal.querySelector<HTMLInputElement>('input[type=password]');if(input)input.value='';},{once:true});
  const shell=(body:string)=>{modal.innerHTML=`<button class="modal-close" data-action="close-modal" aria-label="${e(t('关闭'))}">×</button><h2 id="modal-title">${e(t('百度网盘 · 开发者预览'))}</h2>${body}<p role="alert" id="baidu-error"></p>`;};
  const failure=(err:unknown)=>{const el=modal.querySelector('#baidu-error');if(el)el.textContent=err instanceof Error || typeof err === 'string' ? translateError(err) : t('网盘请求失败');};
  const authorize=async()=>{
    const gen=++generation;stopAuth();const attempt=crypto.randomUUID();authAttempt=attempt;
    shell(`<p>${e(t('正在启动百度官方授权…'))}</p>`);
    try{
      const result=await request<{user_code:string;verification_url:string;interval:number;browser_opened:boolean}>('baidu.auth.start',{attempt});
      if(!modal.open||gen!==generation){await request('baidu.auth.cancel',{attempt});return;}
      shell(`<p>${e(t('请在系统浏览器中登录百度，并输入本次验证码：'))}</p><p><strong>${e(result.user_code)}</strong></p><p class="hint">${e(t('仅在百度官方页面输入。请确认页面中的应用名称为 Yorevia，完成后返回此窗口。授权服务会短暂处理用户令牌，但不接收网盘文件。关闭此窗口会取消等待。'))}</p><p>${e(t('如浏览器未打开，请手动打开：'))}${e(result.verification_url)}</p><button class="button secondary" id="auth-cancel">${e(t('取消登录'))}</button>`);
      modal.querySelector('#auth-cancel')!.addEventListener('click',()=>{generation++;stopAuth();connect();});
      const poll=async()=>{
        try{
          const state=await request<{status:string;listing?:Listing}>('baidu.auth.poll',{attempt});
          if(!modal.open||gen!==generation){if(state.status==='authorized')await request('baidu.disconnect',{connection_id:attempt});return;}
          if(state.status==='authorized'&&state.listing){authAttempt=null;browse(state.listing);return;}
          timer=setTimeout(()=>void poll(),result.interval*1000);
        }catch(err){if(modal.open&&gen===generation){stopAuth();connect();failure(err);}}
      };
      timer=setTimeout(()=>void poll(),result.interval*1000);
    }catch(err){if(modal.open&&gen===generation){stopAuth();connect();failure(err);}}
  };
  const connect=()=>{
    shell(`<p>${e(t('仅供已取得授权的开发者测试。目前尚未接入面向普通用户的登录服务。'))}</p><p class="hint">${e(t('输入百度网盘 Access Token（不是应用 SecretKey）。令牌仅在本次应用进程中保留，退出或断开即清除；不会写入资料库。请勿将令牌发到聊天或提交 GitHub。'))}</p><form><label>Access Token<input type="password" name="token" autocomplete="off" required maxlength="4096"></label><button class="button primary" type="submit">${e(t('连接并浏览'))}</button></form>`);
    if(oauthAvailable){
      const form=modal.querySelector('form')!;
      const login=document.createElement('button');login.className='button primary';login.type='button';login.textContent=t('使用百度账号授权（测试版）');
      form.before(login);login.onclick=()=>void authorize();
      const hint=modal.querySelector('h2+p');if(hint)hint.textContent=t('授权服务测试版。通过百度官方页面登录，或展开开发者令牌入口。');
      const details=document.createElement('details');const summary=document.createElement('summary');summary.textContent=t('开发者令牌入口');details.append(summary);form.before(details);details.append(form);
    }
    modal.querySelector('form')!.onsubmit=async event=>{
      event.preventDefault();const input=modal.querySelector<HTMLInputElement>('input')!;const token=input.value;input.value='';
      const button=modal.querySelector<HTMLButtonElement>('[type=submit]')!;button.disabled=true;const gen=++generation;const connectionId=crypto.randomUUID();
      try{const listing=await request<Listing>('baidu.connect',{access_token:token,connection_id:connectionId});if(modal.open&&gen===generation)browse(listing);else await request('baidu.disconnect',{connection_id:connectionId});}catch(err){if(gen===generation){failure(err);button.disabled=false;}}
    };
  };
  const load=async(directory:string,page=0)=>{
    const gen=++generation;modal.querySelectorAll<HTMLButtonElement>('button:not(.modal-close)').forEach(b=>b.disabled=true);
    try{const listing=await request<Listing>('baidu.list',{directory,page});if(modal.open&&gen===generation)browse(listing);}catch(err){if(gen===generation){failure(err);modal.querySelectorAll<HTMLButtonElement>('button').forEach(b=>b.disabled=false);}}
  };
  const browse=(listing:Listing)=>{
    shell(`<p class="hint">${isLocalWeb?e(t('递归索引当前目录的照片；浏览时才加载预览，不下载原图。')):e(t('只下载你勾选的文件，不递归导入文件夹，不修改网盘原件。每次最多 100 个文件、2 GiB，单文件最多 1 GiB。选择仅限当前页。'))}</p><p class="path">${e(listing.directory)}</p><div><button class="button secondary" id="baidu-up" ${listing.directory==='/'?'disabled':''}>${e(t('上一级'))}</button> <button class="text-button" id="baidu-disconnect">${e(t('断开连接'))}</button></div><form><div class="baidu-files">${listing.items.map((item,index)=>item.directory?`<div><button type="button" class="text-button" data-baidu-folder="${index}">📁 ${e(item.name)}</button></div>`:isLocalWeb?`<div>${e(item.name)}</div>`:`<label class="check-field"><input type="checkbox" name="file" value="${e(item.id)}" ${!item.supported||item.size>1024**3?'disabled':''}>${e(item.name)} · ${(item.size/1024/1024).toFixed(1)} MiB${!item.supported?e(t('（暂不支持）')):''}</label>`).join('')||`<p>${e(t('此目录为空。'))}</p>`}</div><p>${e(t('第 {page} 页',{page:listing.page+1}))} <button type="button" class="text-button" id="baidu-prev" ${!listing.page?'disabled':''}>${e(t('上一页'))}</button><button type="button" class="text-button" id="baidu-next" ${!listing.has_more?'disabled':''}>${e(t('下一页'))}</button></p><button class="button primary" type="submit">${e(t(isLocalWeb?'索引当前文件夹与子目录':'选择本地位置并导入勾选文件'))}</button></form>${isLocalWeb?'':`<p class="hint">${e(t('会在你选择的位置新建专用文件夹，再索引到人生资料库。下载需要网络并占用本地磁盘；文件不会传到 Yorevia 服务器。取消后已下载文件保留，可在资料来源中增量扫描。'))}</p>`}`);
    modal.querySelector('#baidu-up')!.addEventListener('click',()=>void load(listing.directory.replace(/\/[^/]+\/?$/,'')||'/'));
    modal.querySelector('#baidu-prev')!.addEventListener('click',()=>void load(listing.directory,listing.page-1));
    modal.querySelector('#baidu-next')!.addEventListener('click',()=>void load(listing.directory,listing.page+1));
    modal.querySelectorAll<HTMLElement>('[data-baidu-folder]').forEach(b=>b.addEventListener('click',()=>void load(listing.items[Number(b.dataset.baiduFolder)]!.path)));
    modal.querySelector('#baidu-disconnect')!.addEventListener('click',async()=>{const gen=++generation;try{await request('baidu.disconnect');if(modal.open&&gen===generation)connect();}catch(err){failure(err);}});
    modal.querySelector('form')!.onsubmit=async event=>{
      event.preventDefault();const form=event.currentTarget as HTMLFormElement;
      if(isLocalWeb){modal.close();try{await beginJob('baidu.scan_photos',{directory:listing.directory},scope);}catch(err){onError(err);}return;}
      const ids=new FormData(form).getAll('file');
      if(!ids.length){failure(new Error('请先勾选文件。'));return;}
      const gen=++generation;form.querySelectorAll<HTMLButtonElement>('button').forEach(b=>b.disabled=true);
      try{const destination=await chooseFolder(t('选择网盘文件的本地保存位置（资料库以外）'),'baidu.import');if(!modal.open||gen!==generation)return;if(!destination){browse(listing);return;}modal.close();await beginJob('baidu.import',{ids,destination},scope);}catch(err){if(modal.open)failure(err);else onError(err);}finally{form.querySelectorAll<HTMLButtonElement>('button').forEach(b=>b.disabled=false);}
    };
  };
  shell(`<p>${e(t('正在检查连接…'))}</p>`);modal.showModal();
  const gen=generation;
  try{const status=await request<{connected:boolean;oauth_available?:boolean}>('baidu.status');if(!modal.open||gen!==generation)return;oauthAvailable=Boolean(status.oauth_available);if(status.connected)await load('/');else connect();}catch(err){failure(err);}
}
