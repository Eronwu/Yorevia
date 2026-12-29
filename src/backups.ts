import {escapeHTML as e} from './domain.js';
import {locale,t,translateError} from './i18n.js';
import {icon} from './icons.js';
import type {Job} from './types.js';

export interface BackupCounts {
  assets:number;stories:number;drafts:number;people:number;faces:number;relationships:number;
  originals:number;original_bytes:number;remote:number;offline:number;
}
interface BackupRecord {
  counts:BackupCounts;created_at:string;path:string;include_originals:boolean;files:number;bytes:number;
}

function dataSize(bytes:number){
  const unit=bytes>=1073741824?'GiB':bytes>=1048576?'MiB':'KiB';
  const factor=unit==='GiB'?1073741824:unit==='MiB'?1048576:1024;
  return (bytes/factor).toLocaleString(locale(),{maximumFractionDigits:1})+' '+unit;
}

function backupTitle(job:Job){
  if(job.status==='error')return t('操作未完成');
  if(job.status==='cancelled')return t('已取消');
  if(job.method==='backup.restore')return t('恢复副本已就绪');
  if(job.method==='backup.verify')return t('备份校验通过');
  return t('备份已创建并校验');
}

export function restoreEntry(last:Job|null|undefined,busy:boolean){
  return `<button class="text-button" data-action="verify-backup" ${busy?'disabled':''}>${icon('undo')}${e(t('校验与恢复备份'))}</button>
    ${last?`<button class="text-button backup-last" data-action="last-backup" ${busy?'disabled':''}>${e(backupTitle(last))} ${icon('arrow')}</button>`:''}`;
}

export function backupCard(last:Job|null|undefined,busy:boolean){
  return `<section class="settings-card wide backup-card">
    <div class="section-title">${icon('backup')}${e(t('资料库备份与恢复'))}</div>
    <p>${e(t('保存故事、草稿、人物关系、人像分组和预览图。可选包含本地原件。恢复时会创建独立的资料库。'))}</p>
    <div class="backup-actions">
      <button class="button primary small" data-action="new-backup" ${busy?'disabled':''}>${icon('backup')}${e(t('创建备份'))}</button>
      ${restoreEntry(last,busy)}
    </div>
  </section>`;
}

function backupFigures(c:BackupCounts){
  const fields=[
    [t('资料'),c.assets],[t('故事'),c.stories],[t('草稿'),c.drafts],
    [t('人物'),c.people],[t('手动关系'),c.relationships],[t('人像'),c.faces]
  ] as const;
  return `<dl class="report-metrics">${fields.map(([key,n])=>
    `<div><dt>${e(key)}</dt><dd>${e(n.toLocaleString(locale()))}</dd></div>`).join('')}</dl>`;
}

function excluded(c:BackupCounts){
  return `<p class="hint">${e(t('网盘原件和离线文件不包含在备份内。已保存的网盘索引仍会保留。'))}
    ${c.offline||c.remote?e(t('离线位置 {offline} 个，网盘资料 {cloud} 份。',{offline:c.offline,cloud:c.remote})):''}</p>`;
}

export function createPanel(counts:BackupCounts){
  return `<div class="backup-info">
    <p>${e(t('备份会包含已保存的内容。请先等待草稿保存完成。'))}</p>
    ${backupFigures(counts)}
    <label class="backup-choice">
      <input type="checkbox" name="originals" ${counts.originals?'':'disabled'}>
      <span><strong>${e(t('同时备份本地原件'))}</strong>
        <small>${e(t('已连接的 {count} 个文件，约 {size}。不同位置的副本分别计算。',{count:counts.originals,size:dataSize(counts.original_bytes)}))}</small>
      </span>
    </label>
    ${excluded(counts)}
    <p class="privacy-caution">${icon('lock')}${e(t('备份未加密，包含私人文字、路径和人像数据。建议保存到受保护的独立磁盘。'))}</p>
    <button class="button primary" data-action="save-backup">${icon('folder')}${e(t('选择存放位置并备份'))}</button>
    <p class="hint" role="alert"></p>
  </div>`;
}

export function backupResult(job:Job){
  const title=backupTitle(job);
  if(job.status!=='done'){
    const message=job.status==='cancelled'?t('已取消，原资料库保持不变。'):translateError(job.error);
    return {title,body:`<p role="alert" class="warning">${e(message)}</p>`};
  }
  const data=job.result as unknown as BackupRecord;
  const isCopy=job.method==='backup.restore',verify=job.method==='backup.verify';
  const action=isCopy?'open-restored':verify?'restore-copy':'';
  return {title,body:`<div class="backup-info">
    <div class="backup-ok">${icon('check')}${e(data.include_originals?t('资料库及本地原件'):t('仅资料库'))}
      <span>${e(dataSize(data.bytes))} · ${e(t('{count} 个文件',{count:data.files}))}</span>
    </div>
    <p class="hint">${e(t('备份时间'))} · ${e(new Date(data.created_at).toLocaleString(locale()))}</p>
    <p class="path">${e(data.path)}</p>
    ${backupFigures(data.counts)}
    ${!isCopy?excluded(data.counts):''}
    ${!data.include_originals&&data.counts.originals?`<p class="hint">${e(t('恢复后可直接阅读故事和预览。打开原件前，请到「资料与隐私」重新连接原始文件夹。'))}</p>`:''}
    ${verify?`<p class="privacy-caution">${icon('lock')}${e(t('请只恢复自己信任的备份。恢复会写入新目录，当前资料库保持不变。'))}</p>`:''}
    ${isCopy?`<p>${e(t('原资料库已保留。打开副本会切换当前资料库，请先保存其他标签页的内容。'))}</p>`:''}
    ${action?`<button class="button primary" data-action="${action}" data-job-id="${e(job.id)}">
      ${icon('folder')}${e(isCopy?t('打开恢复副本'):t('选择新位置并恢复'))}</button>`:
      `<p>${e(t('请保留整个备份文件夹。需要恢复时，选择该文件夹进行校验。'))}</p>`}
    <p class="hint" role="alert"></p>
  </div>`};
}
