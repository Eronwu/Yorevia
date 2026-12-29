import {escapeHTML as e} from './domain.js';
import {t,locale} from './i18n.js';
import {icon} from './icons.js';
import type {Source} from './types.js';

export interface ScanReport {
  status:string; source_id:string; updated_at:string; elapsed_ms:number;
  processed:number; added:number; unchanged:number; duplicates:number; placeholders:number;
  error_count:number; walk_error_count:number;
  errors:{file:string;message:string}[];
  walk_errors:string[];
}

function scanState(status:string){
  switch(status){
    case 'done':return t('扫描完成');
    case 'interrupted':return t('扫描中断');
    case 'cancelled':return t('已取消');
    case 'running':return t('正在扫描');
    default:return t('尚未扫描');
  }
}

export function sourceRows(sources:Source[],busy:boolean){
  return sources.map(src=>{
    const resume=['cancelled','interrupted'].includes(src.scan_status??'');
    return `<div class="source-row indexed-source"><div>
      <strong>${e(src.name)}</strong><p class="path">${e(src.root)}</p>
      ${src.scan_status?`<div class="source-status">
        <span>${e(scanState(src.scan_status))}</span>
        <button class="text-button" data-action="scan-report" data-source="${e(src.id)}">${e(t('查看导入报告'))} ${icon('arrow')}</button>
      </div>`:''}
      </div>
      ${src.detached?`<button class="button secondary small" data-action="reconnect-source" data-source="${e(src.id)}" ${busy?'disabled':''}>${e(t('重新连接原件'))}</button>`:`<button class="button secondary small" data-scan="${e(src.id)}" ${busy?'disabled':''}>${e(resume?t('继续扫描'):t('增量扫描'))}</button>
      <button class="text-button" data-verify="${e(src.id)}" ${busy?'disabled':''}>${e(t("校验全部"))}</button>`}</div>`;
  }).join('');
}

export function scanDetails(report:ScanReport,name:string,busy:boolean){
  const values=[
    [t('已检查'),report.processed],[t('新增资料'),report.added],[t('未改动'),report.unchanged],
    [t('内容已收录'),report.duplicates],[t('云端占位文件'),report.placeholders],
    [t('需要检查'),report.error_count+report.walk_error_count]
  ] as const;
  const problems=[...report.walk_errors,...report.errors.map(row=>row.file+' — '+row.message)];
  const finished=report.status==='done';
  return `<div class="scan-details">
    <strong>${e(name)}</strong>
    <p class="hint">${e(scanState(report.status))} · ${e(new Date(report.updated_at).toLocaleString(locale()))} · ${e(t('{n} 秒',{n:(report.elapsed_ms/1000).toFixed(1)}))}</p>
    <dl class="report-metrics">${values.map(([label,count])=>`<div><dt>${e(label)}</dt><dd>${e(count.toLocaleString(locale()))}</dd></div>`).join('')}</dl>
    ${problems.length?`<h3>${e(t('未完成的项目'))}</h3>
      <p class="hint">${e(t('仅显示前 100 个文件和 10 项目录异常。检查权限或重新连接磁盘后可再次扫描。'))}</p>
      <ul>${problems.map(message=>`<li>${e(message)}</li>`).join('')}</ul>`:''}
    <p class="hint">${e(t('增量扫描会重新遍历目录，跳过大小和修改时间未变的文件。校验全部会重新读取文件内容。'))}</p>
    ${busy?'':`<button class="button primary" data-scan="${e(report.source_id)}">${e(finished?t('再次扫描'):t('继续扫描'))}</button>`}
  </div>`;
}
