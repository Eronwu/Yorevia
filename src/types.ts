export interface Source {
  id:string; name:string; root:string; detached?:number;
  scan_status?:string; scanned_at?:string; scan_processed?:number; scan_force?:boolean;
}
export interface PeriodCount {year:string; count:number; first:string; last:string}
export interface Companion {id:string; name:string; count:number; face_id:string|null}
export interface Summary { periods?:PeriodCount[]; path: string; assets: number; has_local_photos?: boolean; people: number; stories: number; years: string[]; unknown_dates: number; sources: Source[] }
export interface Asset { id: string; kind: 'photo'|'video'|'note'; title: string; excerpt?:string|null; captured_at: string|null; date_source: string; width?: number; height?: number; thumb?: string|null; remote_photo?: boolean; available: number; people_count: number; story_count: number }
export interface Person { id: string; name: string; description: string; count: number; first_seen: string|null; last_seen: string|null; face_id: string|null }
export interface Story { id: string; updated_at?:string; cover_id?:string; title: string; body: string; happened_at: string|null; asset_ids: string[]; person_ids: string[] }
export interface Face { id: string; person_id: string; name: string; confidence: number; locked: number }
export interface AssetDetail extends Asset { note_text: string; faces: Face[]; stories: Story[]; locations: {name:string;relative_path:string;available:number}[] }
export interface Graph { nodes: Person[]; edges: {a:string;b:string;count:number;first_seen?:string|null;last_seen?:string|null}[]; relationships: {id:string;a:string;b:string;label:string;start_date:string|null;end_date:string|null}[] }
export interface Timeline { companions?:Companion[]; companion_count?:number; selected_people?:Pick<Person,"id"|"name">[]; months?: {month:string;count:number}[]; items: Asset[]; total: number; offset: number; limit: number }
export interface Job { id:string;method?:string;status:'running'|'done'|'cancelled'|'error';done:number;total:number;label:string;result:Record<string,unknown>|null;error:string|null }
export interface Status { active_job?:Job|null; last_backup?:Job|null; version:string;vault_session?:string|null;vault:Summary|null;models:{installed:boolean;missing:string[];engine:string};telemetry:boolean;local_web_startup_error?:boolean }
export interface Invoke { <T>(command:string,args?:Record<string,unknown>):Promise<T> }
declare global { interface Window { __TAURI__?:{core:{invoke:Invoke}}; __YOREVIA_TOKEN__?:string; __YOREVIA_LOCAL_WEB__?:boolean } }

export interface DraftSummary {
  draft_id:string;
  story_id:string|null;
  title:string;
  updated_at:string;
}
export interface StoryDraft extends DraftSummary {
  revision:number;
  base_updated_at:string|null;
  body:string;
  happened_at:string|null;
  asset_ids:string[];
  person_ids:string[];
}
