import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, characterAvailable, post, uploadImage } from "../lib/studio";
import type { Character, Job } from "../lib/studio";

export type CastEditor = { character?: Character; source?: Job };

export function CastStrip({characters, activeIds, loading, error, note, onToggle, onAdd, onEdit, onDelete, onRetry, editingOriginal, disabled=false}:{
  characters:Character[]; activeIds:string[]; loading:boolean; error:string; note:string;
  onToggle:(id:string)=>void;onAdd:()=>void;onEdit:(c:Character)=>void;onDelete:(c:Character)=>void;onRetry:()=>void;editingOriginal:boolean;disabled?:boolean;
}){
  return <section className="cast-strip" aria-label="Story cast">
    <div className="cast-heading"><span>Cast</span>{editingOriginal&&<small>Uses the original cast</small>}<button type="button" className="cast-add" disabled={loading||disabled} onClick={onAdd}>＋ Character</button></div>
    {loading&&<p className="muted">Loading characters…</p>}
    {error&&<p className="cast-note">{error} <button type="button" className="text-button" onClick={onRetry}>Retry</button></p>}
    {characters.length>0&&<div className="cast-list">{characters.map(c=><div className={"cast-chip "+(activeIds.includes(c.id)?"cast-selected":"")} key={c.id}>
      <button type="button" className="cast-toggle" aria-label={"Include "+c.name} aria-pressed={activeIds.includes(c.id)} disabled={disabled||loading||editingOriginal||(!activeIds.includes(c.id)&&!characterAvailable(c))} onClick={()=>onToggle(c.id)}>
        {c.image_url?<img src={c.image_url} alt=""/>:<span className="cast-avatar-fallback" aria-hidden="true">{c.storage_status==="description_only"?c.name.trim().split(/\s+/).slice(0,2).map(word=>Array.from(word)[0]).join("").toUpperCase():"?"}</span>}<span><strong>{c.name}</strong>{!c.image_url?<small>{c.storage_status==="description_only"?"Description":c.storage_status==="expired"?"Expired":"Unavailable"}</small>:c.storage_status==="temporary"&&c.expires_at?<small>Until {new Date(c.expires_at).toLocaleDateString()}</small>:null}</span><span aria-hidden="true">{activeIds.includes(c.id)?"✓":"○"}</span>
      </button><details className="cast-menu"><summary aria-label={"Manage "+c.name}>⋯</summary><div><button type="button" disabled={disabled||loading} onClick={()=>onEdit(c)}>Edit or replace</button><button type="button" disabled={disabled||loading} onClick={()=>onDelete(c)}>Remove</button></div></details>
    </div>)}</div>}
    {note&&<p className="cast-note">{note}</p>}
  </section>;
}

export function CharacterDrawer({ensureProject, editor, pages, onClose, onSaved}:{ensureProject:()=>Promise<string>;editor:CastEditor;pages:Job[];onClose:()=>void;onSaved:(character:Character)=>void}){
  const [name,setName]=useState(editor.character?.name||"");
  const [description,setDescription]=useState(editor.character?.description||"");
  const [source,setSource]=useState(editor.source?.id||"");
  const [assetId,setAssetId]=useState("");
  const [removePortrait,setRemovePortrait]=useState(false);
  const [preview,setPreview]=useState(editor.source?.output_url||editor.character?.image_url||null);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const dialog=useRef<HTMLElement>(null),input=useRef<HTMLInputElement>(null),pending=useRef(false);
  const page=pages.find(p=>p.id===source);
  const hasPortrait=Boolean(assetId||source||(!removePortrait&&editor.character?.asset_id));
  const fromPage=Boolean(source||(!assetId&&!removePortrait&&editor.character?.source_generation_id));
  const needsDescription=fromPage||!hasPortrait;
  const canSave=Boolean(name.trim()&&(!needsDescription||description.trim()));
  useEffect(()=>{const previous=document.activeElement as HTMLElement|null;input.current?.focus();
    const handler=(e:KeyboardEvent)=>{if(e.key==="Escape"&&!busy)onClose();if(e.key==="Tab"){const items=Array.from(dialog.current?.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled])")||[]);if(e.shiftKey&&document.activeElement===items[0]){e.preventDefault();items.at(-1)?.focus();}else if(!e.shiftKey&&document.activeElement===items.at(-1)){e.preventDefault();items[0]?.focus();}}};
    window.addEventListener("keydown",handler);return()=>{window.removeEventListener("keydown",handler);previous?.focus();};
  },[busy,onClose]);
  const upload=async(file:File)=>{setBusy(true);setError("");try{const asset=await uploadImage(file);setAssetId(asset.asset_id);setSource("");setRemovePortrait(false);setPreview(asset.url);}catch(e){setError(e instanceof Error?e.message:"Upload failed.");}finally{setBusy(false);}};
  const clearPortrait=()=>{setAssetId("");setSource("");setPreview(null);setRemovePortrait(true);};
  const submit=async(e:FormEvent)=>{e.preventDefault();if(pending.current||busy||!canSave)return;pending.current=true;setBusy(true);setError("");try{
    const body:Record<string,string|boolean>={name:name.trim(),description:description.trim()};
    if(assetId)body.asset_id=assetId;else if(source)body.source_generation_id=source;
    else if(removePortrait&&editor.character?.asset_id)body.remove_portrait=true;
    const saved=editor.character?await api<Character>("/characters/"+editor.character.id,{method:"PATCH",body:JSON.stringify(body)}):await post<Character>("/projects/"+await ensureProject()+"/characters",body);
    onSaved(saved);
  }catch(e){setError(e instanceof Error?e.message:"Could not save character.");}finally{pending.current=false;setBusy(false);}};
  return <div className="overlay" onClick={()=>{if(!busy)onClose();}}><section ref={dialog} className="drawer cast-drawer" role="dialog" aria-modal="true" aria-label={editor.character?"Edit character":"Add character"} onClick={e=>e.stopPropagation()}>
    <div className="drawer-head"><h2>{editor.character?"Edit character":"Add a character"}</h2><button type="button" className="close" disabled={busy} aria-label="Close character drawer" onClick={onClose}>×</button></div>
    <p className="muted">Describe your character, upload a portrait, or do both to help keep them consistent throughout your story.</p>
    <form className="cast-form" onSubmit={submit}>
      <label>Name<input ref={input} value={name} onChange={e=>setName(e.target.value)} maxLength={80} required placeholder="Akira"/></label>
      <label>What makes them recognizable?{!needsDescription&&<small> (optional)</small>}<textarea value={description} onChange={e=>setDescription(e.target.value)} maxLength={300} required={needsDescription} rows={3} placeholder="Dark cloak, scar across left eye…"/></label>
      {preview&&<img className="cast-preview" src={preview} alt="Character reference"/>}
      {hasPortrait&&<button type="button" className="text-button cast-remove-portrait" disabled={busy} onClick={clearPortrait}>Remove portrait</button>}
      <label className="cast-file">Upload portrait <small>(optional)</small><input aria-label="Upload character portrait" type="file" accept="image/jpeg,image/png" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value="";if(file)void upload(file);}}/></label>
      {pages.length>0&&<label>Or pick from your manga<select value={source} disabled={busy} onChange={e=>{const value=e.target.value;setSource(value);if(value){setAssetId("");setRemovePortrait(false);setPreview(pages.find(p=>p.id===value)?.output_url||null);}else if(!assetId)setPreview(removePortrait?null:editor.character?.image_url||null);}}><option value="">Select a page</option>{pages.map((p,i)=><option key={p.id} value={p.id}>Manga version {i+1} · {p.user_prompt.slice(0,50)||"Uploaded page"}</option>)}</select></label>}
      {page&&<p className="muted">Describe which character on this page you want to save.</p>}
      {editor.character?.storage_status==="expired"&&!assetId&&!source&&!removePortrait&&<p className="cast-note">This image expired. Upload a replacement or remove the portrait and describe your character.</p>}
      {error&&<p className="cast-note" role="alert">{error}</p>}
      <button className="primary full" disabled={busy||!canSave}>{busy?"Saving…":"Save character"}</button>
    </form>
  </section></div>;
}
