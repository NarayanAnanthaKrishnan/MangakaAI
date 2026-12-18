export type Kind = "manga" | "anime";
export type Mode = "auto" | "custom";
export type Action = "create" | "refine" | "edit_prompt" | "regenerate";
export type Job = {
  id: string; project_id: string; parent_id: string | null; source_manga_id: string | null;
  reference_asset_id: string | null; type: Kind; origin: string; action: Action;
  user_prompt: string; selection_mode: Mode; model_id: string | null; architecture: string | null;
  model_params_json: Record<string,string>; status: "queued"|"in_progress"|"completed"|"failed"|"cancelled";
  output_url: string | null; created_at: string; expired: boolean; submission_pending: boolean;
  gems_charged: number; error_message: string | null;
};
export type Project = {id:string; title:string; created_at:string};
export type Asset = {asset_id:string; url:string; content_type:string; size:number; expires_at:string};
export type Model = {architecture:string;model_id:string;name:string;description:string;type:"image"|"video";
  supports_image_edit:boolean;supports_image_to_video:boolean;supports_video_edit:boolean;
  max_references:number;durations:string[];resolutions:string[];aspect_ratios:string[];
  default_gems:number|null;defaults:Record<string,string>};
export type Catalog = {models:Model[];auto:Record<Kind,{architecture:string;model_id:string;params:Record<string,string>}>};
export type Ticket = Asset & {upload_url:string;method:string;headers:Record<string,string>};
export type Pending = {path:string;payload:Record<string,unknown>};
export const active = (j:Job) => j.status==="queued" || j.status==="in_progress";
export class ApiError extends Error { constructor(message:string, public status:number, public code?:string){super(message);} }
export function submissionRejected(error:unknown):boolean {
  return error instanceof ApiError && (
    error.code === "creation_limits_unconfigured" ||
    (error.status >= 400 && error.status < 500 && error.status !== 408)
  );
}
export async function api<T>(path:string, init?:RequestInit):Promise<T> {
  const response=await fetch("/api"+path,{...init,credentials:"same-origin",cache:"no-store",
    headers:{...(init?.body?{"Content-Type":"application/json"}:{}),...init?.headers}});
  if(!response.ok){
    let message="Something went wrong. Please try again.";
    let code:string|undefined;
    try {
      const data=await response.json();
      if(typeof data.detail==="string")message=data.detail;
      else if(data.detail && typeof data.detail.message==="string"){
        message=data.detail.message;
        code=typeof data.detail.code==="string"?data.detail.code:undefined;
      }
    } catch {}
    throw new ApiError(message,response.status,code);
  }
  return response.json() as Promise<T>;
}
export const post=<T>(path:string,payload:unknown)=>api<T>(path,{method:"POST",body:JSON.stringify(payload)});
export function read<T>(key:string,fallback:T):T {
  try { const value=localStorage.getItem(key); return value?JSON.parse(value):fallback; }catch{return fallback;}
}
export function save(key:string,value:unknown){try{localStorage.setItem(key,JSON.stringify(value));}catch{}}
export function remove(key:string){try{localStorage.removeItem(key);}catch{}}
export const label=(name:string|null)=>name?name.split("-").map(s=>s.charAt(0).toUpperCase()+s.slice(1)).join(" "):"Uploaded image";
