"""Transport-independent RPC dispatcher with one cancellable background writer."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from . import __version__, backup
from .vault import Vault, uid
from .faces import model_status
from .baidu import BaiduSource
from .baidu_oauth import BaiduOAuth

METHODS = {'backup.info','backup.start','backup.verify','backup.restore','backup.open','source.relink',
           'status','vault.open','summary','source.add','scan.start','scan.report','faces.start','job.status','job.cancel',
           'timeline','people','graph','image','asset.detail','asset.date','asset.path','person.rename',
           'person.merge','person.merge.preview','person.faces','face.split','face.correct','corrections.list','corrections.undo','relationship.add','story.save','stories','export',
           'draft.list','draft.get','draft.save','draft.discard','relationship.revise','relationship.remove',
           'biometrics.erase','baidu.connect','baidu.disconnect','baidu.status','baidu.list','baidu.import','baidu.scan_photos','baidu.auth.start','baidu.auth.poll','baidu.auth.cancel'}


class Service:
    def __init__(self):
        self.vault: Vault | None = None
        self.vault_session = None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='yorevia-index')
        self.jobs: dict[str, dict] = {}
        self.guard = threading.RLock()
        self.cancel = threading.Event()
        self.active = None
        self.baidu = None
        self.baidu_connection_id = None
        self.baidu_oauth = BaiduOAuth()

    def close(self):
        self.cancel.set()
        self.baidu_oauth.cancel()
        self.baidu = None
        self.baidu_connection_id = None
        self.pool.shutdown(wait=True, cancel_futures=True)
        if self.vault:
            self.vault.close()
            self.vault = None
            self.vault_session = None

    def _start(self, operation, method) -> dict:
        with self.guard:
            if self.active and self.jobs[self.active]['status'] == 'running':
                raise ValueError('已有本地任务在运行，请等待完成或先取消。')
            self.cancel.clear()
            job_id = uid()
            self.active = job_id
            self.jobs[job_id] = dict(id=job_id,method=method,status='running',done=0,total=0,label='正在准备',result=None,error=None)
            if len(self.jobs)>20:
                self.jobs.pop(next(iter(self.jobs)))
        def progress(done,total,label):
            with self.guard:
                self.jobs[job_id].update(done=done,total=total,label=label)
        def run():
            try:
                result=operation(progress,self.cancel.is_set)
                with self.guard:
                    self.jobs[job_id].update(status='cancelled' if result.get('cancelled') else 'done',result=result)
            except Exception as exc:
                with self.guard:
                    self.jobs[job_id].update(status='error',error=str(exc)[:1000])
        self.pool.submit(run)
        return {'job_id':job_id}

    def _completed(self, job_id, method):
        with self.guard:
            job = self.jobs.get(job_id)
            if not job or job['method']!=method or job['status']!='done':
                raise ValueError('请先校验备份，完成后再继续。')
            return job['result']

    def call(self, method: str, params: dict | None = None):
        if method not in METHODS:
            raise ValueError('未知操作')
        p=params or {}
        if method=='status':
            with self.guard:
                active = self.jobs.get(self.active)
                active_job = dict(active) if active and active['status']=='running' else None
                last_backup = next((dict(job) for job in reversed(self.jobs.values())
                    if job['method'].startswith('backup.') and job['status']!='running'), None)
            return {'version':__version__,'active_job':active_job,'last_backup':last_backup,'vault':self.vault.summary() if self.vault else None,
                    'vault_session':self.vault_session,'models':model_status(),'transport':'local','telemetry':False}
        if method=='vault.open':
            if self.active and self.jobs[self.active]['status']=='running':
                raise ValueError('任务运行中，不能切换资料库。')
            selected=Path(p['path']).expanduser().resolve(strict=True)
            if any(backup.is_backup(folder) for folder in (selected,*selected.parents)):
                raise ValueError('请通过「恢复备份」打开备份副本。')
            if not selected.is_dir():
                raise ValueError('请选择文件夹')
            existing=any((selected/name).exists() for name in ('vault.json','vault.sqlite','vault.sqlite-wal','vault.sqlite-shm'))
            root=selected if existing else selected/'YoreviaVault'
            if root.is_symlink() or root.is_junction():
                raise ValueError('资料库内部不允许符号链接。请选择独立的本地目录。')
            if self.vault and root==self.vault.root:
                return self.vault.summary()
            # Open new first so failures never destroy the current in-memory session.
            new_vault=Vault(root)
            if self.vault:
                self.vault.close()
            self.vault=new_vault
            self.vault_session=uid()
            self.active=None
            self.jobs.clear()
            self.baidu_oauth.cancel()
            self.baidu=None
            self.baidu_connection_id=None
            return self.vault.summary()
        # An open viewer, graph or editor can outlive a vault switch in another tab.
        if method.startswith('backup.') or method in ('source.relink','face.correct','person.merge.preview','corrections.list','corrections.undo',
                'relationship.revise', 'relationship.remove') or method.startswith('draft.') or (
            method == 'story.save' and 'draft_id' in p
        ) or 'vault_session' in p:
            if p.get('vault_session') != self.vault_session:
                raise ValueError('资料库已切换。请复制未保存的文字，然后重新打开原资料库。')
            p = {key:value for key,value in p.items() if key != 'vault_session'}
        if method=='job.status':
            with self.guard:
                if p['job_id'] not in self.jobs:
                    raise ValueError('任务不存在')
                return dict(self.jobs[p['job_id']])
        if method=='job.cancel':
            if 'job_id' in p and p['job_id'] != self.active:
                raise ValueError('任务已变化，请刷新后重试。')
            self.cancel.set()
            return {'ok':True}
        # A failed drive must not force the user to create an empty vault in
        # order to restore. Both input and destination require native grants.
        if method=='backup.verify':
            source=p['path']
            return self._start(lambda progress,cancelled:backup.verify(source,progress,cancelled),method)
        if method=='backup.restore':
            checked=self._completed(p.get('verification_id'),'backup.verify')
            folder=p['destination']
            current=self.vault
            return self._start(lambda progress,cancelled:backup.restore(checked['path'],checked['manifest_id'],
                               folder,current,progress,cancelled),method)
        if method=='backup.open':
            result=self._completed(p.get('restore_id'),'backup.restore')
            recovered=Path(result['path'])
            if (recovered.resolve(strict=True)!=recovered or not (recovered/'vault.json').is_file()
                    or not (recovered/'vault.sqlite').is_file()):
                raise ValueError('找不到已恢复的资料库。')
            return self.call('vault.open',{'path': str(recovered)})
        if not self.vault:
            raise ValueError('请先创建或打开人生资料库。')
        v=self.vault
        if method in {'person.merge','face.split','face.correct','corrections.undo'} and self.active and self.jobs[self.active]['status']=='running':
            raise ValueError('请先完成或取消当前整理任务，再修正人物分组。')
        if method.startswith('baidu.'):
            if self.active and self.jobs[self.active]['status']=='running' and method != 'baidu.status':
                raise ValueError('请先完成或取消当前任务，再操作网盘连接。')
            if method=='baidu.status': return {'connected':self.baidu is not None,'oauth_available':bool(self.baidu_oauth.origin),'mode':'session'}
            if method=='baidu.auth.start':
                return self.baidu_oauth.start(p.get('attempt'))
            if method=='baidu.auth.cancel':
                self.baidu_oauth.cancel(p.get('attempt'))
                return {'ok':True}
            if method=='baidu.auth.poll':
                token=self.baidu_oauth.poll(p.get('attempt'))
                if token is None: return {'status':'pending'}
                source=BaiduSource(token)
                listing=source.list()
                if self.vault is not v:
                    raise ValueError('资料库已切换，请重新登录。')
                self.baidu=source
                self.baidu_connection_id=p.get('attempt')
                return {'status':'authorized','listing':listing}
            if method=='baidu.disconnect':
                if p.get('connection_id') and p['connection_id'] != self.baidu_connection_id:
                    return {'ok':True}
                self.baidu_oauth.cancel()
                self.baidu=None
                self.baidu_connection_id=None
                return {'ok':True}
            if method=='baidu.connect':
                source=BaiduSource(p.get('access_token'))
                listing=source.list()
                if self.vault is not v:
                    raise ValueError('资料库已切换，请重新登录。')
                self.baidu=source
                self.baidu_connection_id=p.get('connection_id') or uid()
                return listing
            if not self.baidu: raise ValueError('请先连接百度网盘。')
            if method=='baidu.list': return self.baidu.list(p.get('directory','/'),p.get('page',0))
            if method=='baidu.scan_photos':
                client=self.baidu
                directory=p.get('directory')
                if not isinstance(directory, str) or len(directory) > 4096:
                    raise ValueError('网盘目录格式无效。')
                def scan_photos(progress,cancelled):
                    account=client.account()
                    rows=client.scan_photos(directory,progress,cancelled)
                    return {'cancelled':True,'indexed':0} if rows is None else v.index_baidu_photos(account,rows,cancelled)
                return self._start(scan_photos,method)
            if method=='baidu.import':
                client=self.baidu
                items=client.selection(p.get('ids'))
                parent=Path(p['destination']).expanduser().resolve(strict=True)
                if not parent.is_dir() or parent==v.root or parent.is_relative_to(v.root):
                    raise ValueError('请选择资料库以外的本地下载目录。')
                destination=parent/('Yorevia-Baidu-'+uid())
                destination.mkdir(mode=0o700)
                source=v.add_source(str(destination))
                def download(progress,cancelled):
                    result=client.download(items,destination,progress,cancelled)
                    if not result['cancelled']:
                        result['scan']=v.scan(source['id'],progress,cancelled)
                        result['cancelled']=result['scan'].get('cancelled',False)
                        result['errors']=result['scan'].get('errors',[])
                    return dict(result,source_id=source['id'],destination=str(destination))
                return self._start(download,method)
        if method=='backup.info':
            with v.db() as db:
                db.execute('BEGIN')
                return backup.summary(db)
        if method=='backup.start':
            folder=p['destination']
            return self._start(lambda progress,cancelled:backup.create(v,folder,p.get('include_originals',False),
                               progress,cancelled),method)
        if method=='source.relink':
            if self.active and self.jobs[self.active]['status']=='running':
                raise ValueError('已有本地任务在运行，请等待完成或先取消。')
            return v.relink_source(p['source_id'],p['path'])
        if method=='summary': return v.summary()
        if method=='source.add': return v.add_source(p['path'])
        if method=='scan.report': return v.scan_report(p['source_id'])
        if method=='scan.start': return self._start(lambda progress,cancelled:v.scan(p['source_id'],progress,cancelled,bool(p.get('force',False))),method)
        if method=='faces.start':
            if p.get('consent') is not True:
                raise ValueError('需要你明确同意在本地分析人像。')
            return self._start(lambda progress,cancelled:v.analyze_faces(progress,cancelled),method)
        if method=='timeline': return v.timeline(**p)
        if method=='people': return v.people(**p)
        if method=='graph': return v.graph(**p)
        if method=='image':
            asset_id=p.get('asset_id')
            remote=v.baidu_photo(asset_id) if asset_id and not p.get('face_id') else None
            if remote:
                if not self.baidu or self.baidu.account() != remote['account']:
                    raise ValueError('请连接索引这些照片时使用的百度网盘账户。')
                return self.baidu.photo_preview(remote,p.get('variant','grid'))
            return v.image(asset_id=asset_id,face_id=p.get('face_id'),variant=p.get('variant','grid'))
        if method=='asset.detail': return v.detail(p['asset_id'])
        if method=='asset.path': return {'path':str(v.asset_path(p['asset_id']))}
        if method=='asset.date': return v.set_date(p['asset_id'],p.get('date'))
        if method=='person.rename': return v.rename_person(p['person_id'],p['name'],p.get('description',''))
        if method=='person.merge.preview': return v.preview_merge(p['keep'],p['merge'])
        if method=='person.merge': return v.merge_people(p['keep'],p['merge'],p.get('version'))
        if method=='person.faces': return v.person_faces(p['person_id'],p.get('offset',0),p.get('view','all'),p.get('limit',100))
        if method=='face.correct': return v.correct_faces(**p)
        if method=='corrections.list': return v.correction_history()
        if method=='corrections.undo': return v.undo_correction(p['correction_id'])
        if method=='face.split': return v.split_face(p['face_id'],p.get('name',''))
        if method=='relationship.add': return v.add_relationship(**p)
        if method=='relationship.revise': return v.revise_relationship(**p)
        if method=='relationship.remove': return v.remove_relationship(**p)
        if method=='draft.list': return v.list_drafts()
        if method=='draft.get': return v.get_draft(p['draft_id'])
        if method=='draft.save': return v.save_draft(**p)
        if method=='draft.discard': return v.discard_draft(**p)
        if method=='story.save': return v.save_story(**p)
        if method=='stories': return v.stories(story_id=p.get('story_id'), with_cover=p.get('with_cover') is True)
        if method=='export': return v.export(p.get('locale'))
        if method=='biometrics.erase':
            if self.active and self.jobs[self.active]['status']=='running':
                raise ValueError('请先停止当前扫描任务。')
            if p.get('confirm')!='ERASE':
                raise ValueError('需要明确确认删除本地人像特征。')
            return v.erase_biometrics()
        raise ValueError('操作未实现')
