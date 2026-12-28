import {BYOK,keyHeaders,forgetKey,refreshTrial,trialEligible,trialToken,credentialVersion,studioApiUrl} from "./mageKey";
export type Character = {id:string;project_id:string;name:string;description:string;asset_id:string|null;image_url:string|null;source_generation_id:string|null;storage_status:"description_only"|"durable"|"temporary"|"expired"|"unavailable";expires_at:string|null;created_at:string;updated_at:string};
export const characterAvailable=(character:Character)=>Boolean(character.image_url||(!character.asset_id&&character.description.trim()));
export type ModelParams = Record<string,string|boolean>;
export type Kind = "manga" | "anime";
export type Mode = "auto" | "custom";
export type Action = "create" | "refine" | "edit_prompt" | "regenerate" | "reanimate";
export type Job = {
  pdf_import_id?:string|null;pdf_page_number?:number|null;
  recovery_message?:string|null;funding_source?:string;billing_pending?:boolean;
  id: string; project_id: string; parent_id: string | null; source_manga_id: string | null;
  reference_asset_id: string | null; type: Kind; origin: string; action: Action;
  user_prompt: string; selection_mode: Mode; model_id: string | null; architecture: string | null;
  model_params_json: ModelParams; status: "queued"|"in_progress"|"completed"|"failed"|"cancelled";
  output_url: string | null; created_at: string; expired: boolean; submission_pending: boolean;
  gems_refunded?: number; gems_charged: number; error_message: string | null; character_ids_json?:string[]; characters_used?:{id:string;name:string;description:string;portrait_used?:boolean}[];
};
export type Project = {thumbnail_url?:string|null;id:string; title:string; created_at:string};
export type Asset = {asset_id:string; url:string; content_type:string; size:number; expires_at:string};
export type Model = {architecture:string;model_id:string;name:string;description:string;type:"image"|"video";
  supports_image_edit:boolean;supports_image_to_video:boolean;supports_video_edit:boolean;supports_reference_images:boolean;supports_additional_references:boolean;
  max_references:number;durations:string[];resolutions:string[];aspect_ratios:string[];
  estimates?:{resolution:string;seconds:number;audio:boolean|null;gems:number}[];
  default_gems:number|null;defaults:Record<string,string>;supports_audio_toggle:boolean;audio_default:boolean|null;supports_draft:boolean;is_new:boolean};
export type Catalog = {models:Model[];auto:Record<Kind,{architecture:string;model_id:string;params:ModelParams}>};
export type Ticket = Asset & {upload_url:string;method:string;headers:Record<string,string>;fallback_url?:string;fallback_max_bytes?:number;storage_fallback_url?:string|null};
export type Pending = {path:string;payload:Record<string,unknown>};
export const MAX_UPLOAD_MB = 100;
export const MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024;
export const UPLOAD_IMAGE_TYPES = ["image/jpeg", "image/png"] as const;
export function uploadValidationError(file: File): string | null {
  if (!UPLOAD_IMAGE_TYPES.some(type => type === file.type)) return "Please choose a PNG or JPG image.";
  if (file.size === 0) return "This image is empty. Please choose another one.";
  if (file.size > MAX_UPLOAD_BYTES) return `This image is too large. Please choose one up to ${MAX_UPLOAD_MB} MB.`;
  return null;
}
export const active = (j:Job) => j.status==="queued" || j.status==="in_progress";
export class ApiError extends Error { constructor(message:string, public status:number, public code?:string){super(message);} }
export function submissionRejected(error:unknown):boolean {
  return error instanceof ApiError && error.status !== 401 && error.code !== "mage_key_mismatch" && error.status >= 400 && error.status < 500 && error.status !== 408;
}
export function pendingSubmissionRejected(error:unknown,pending:Pending):boolean {
  // Older servers may reject a valid uploaded image on CDN read-back.
  // Retain the existing asset registration so it can be recovered after an upgrade.
  if(pending.path==="/generations/upload-manga"&&error instanceof ApiError&&error.status===422&&
      error.message==="The uploaded file size does not match.")return false;
  return submissionRejected(error);
}
export async function api<T>(path:string, init?:RequestInit):Promise<T> {
  const version=credentialVersion();
  const response=await fetch(studioApiUrl("/api"+path),{...init,redirect:"error",credentials:"same-origin",cache:"no-store",
    headers:{...(init?.body?{"Content-Type":"application/json"}:{}),...init?.headers,...keyHeaders()}});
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
    if(BYOK&&response.status===401&&version===credentialVersion()){forgetKey();window.dispatchEvent(new Event("mage-key-required"));}
    throw new ApiError(message,response.status,code);
  }
  if(path.startsWith("/generations"))void refreshTrial();
  return response.json() as Promise<T>;
}
export const post=<T>(path:string,payload:unknown)=>api<T>(path,{method:"POST",body:JSON.stringify(payload)});
export function read<T>(key:string,fallback:T):T {
  try { const value=localStorage.getItem(key); return value?JSON.parse(value):fallback; }catch{return fallback;}
}
export function save(key:string,value:unknown){try{localStorage.setItem(key,JSON.stringify(value));}catch{}}
export function remove(key:string){try{localStorage.removeItem(key);}catch{}}
export const label=(name:string|null)=>name?name.split("-").map(s=>s.charAt(0).toUpperCase()+s.slice(1)).join(" "):"Uploaded image";

async function uploadComplete(assetId:string):Promise<Asset>{
  return post<Asset>("/uploads/"+assetId+"/complete",{});
}

export async function uploadImage(file:File,onTicket?:(ticket:Ticket)=>void,resumeTicket?:Ticket):Promise<Asset>{
  const invalid = uploadValidationError(file);
  if (invalid) throw new Error(invalid);
  if(BYOK&&trialEligible()){await post("/trial/claim",{trial_token:await trialToken()});await refreshTrial();}
  let ticket:Ticket;
  try {
    ticket=resumeTicket??await post<Ticket>("/uploads/sign",{content_type:file.type,size:file.size});
  } catch(error) {
    if(error instanceof ApiError)throw error;
    throw new Error("Could not connect to the studio to start your upload. Please try again.");
  }
  onTicket?.(ticket);
  try {
    const response=await fetch(ticket.upload_url,{redirect:"error",method:ticket.method,headers:{...ticket.headers,...(ticket.upload_url.startsWith("/api/")?keyHeaders():{})},body:file,credentials:ticket.upload_url.startsWith("/")?"same-origin":"omit"});
    if(!response.ok)throw new Error("Storage rejected the upload.");
  } catch {
    // Some signed storage endpoints reject browser cross-origin transfers.
    // Reuse the same owned asset and let the server send the original bytes.
    if(!ticket.upload_url.startsWith("/")){
      const fallback=ticket.fallback_url;
      if(file.size>(ticket.fallback_max_bytes??0)&&ticket.storage_fallback_url){
        const storage=await post<Pick<Ticket,"upload_url"|"method"|"headers">>("/uploads/"+ticket.asset_id+"/storage-ticket",{});
        // Completion verifies the file even if the PUT response is lost or the object already exists.
        await fetch(storage.upload_url,{method:storage.method,headers:storage.headers,body:file,credentials:"omit"}).catch(()=>undefined);
        return uploadComplete(ticket.asset_id);
      }
      if(!fallback||file.size>(ticket.fallback_max_bytes??0))throw new Error("Direct image upload failed. This file is too large for the backup upload. Try a smaller image.");
      try {
        const response=await fetch(studioApiUrl(fallback),{redirect:"error",method:"PUT",headers:{"Content-Type":file.type,...keyHeaders()},body:file,credentials:"same-origin"});
        if(!response.ok){
          const data=await response.json().catch(()=>null);
          throw new Error(typeof data?.detail==="string"?data.detail:"The backup image upload could not finish.");
        }
      } catch(error) {
        if(error instanceof TypeError)throw new Error("Could not connect to the studio to finish your image upload. Please try again.");
        throw error;
      }
    } else {
      throw new Error("The image upload could not finish. Please select the image again.");
    }
  }
  try {
    return await uploadComplete(ticket.asset_id);
  } catch(error) {
    if(error instanceof ApiError)throw error;
    throw new Error("Your image was transferred, but the studio could not verify it. Please try again.");
  }
}
