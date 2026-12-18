import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { api, post, uploadImage } from "../lib/studio";
import type { Character, Job } from "../lib/studio";

export type CastEditor = { character?: Character; source?: Job };

export function CastStrip({characters, activeIds, loading, error, note, onToggle, onAdd, onEdit, onDelete, onRetry, editingOriginal}:{
  characters:Character[]; activeIds:string[]; loading:boolean; error:string; note:string;
  onToggle:(id:string)=>void;onAdd:()=>void;onEdit:(c:Character)=>void;onDelete:(c:Character)=>void;onRetry:()=>void;editingOriginal:boolean;
}){
  return <section className="cast-strip" aria-label="Story cast">
    <div className="cast-heading"><span>Cast</span>{editingOriginal&&<small>Uses the original cast</small>}<button type="button" className="cast-add" disabled={loading} onClick={onAdd}>＋ Character</button></div>
    {loading&&<p className="muted">Loading characters…</p>}
    {error&&<p className="cast-note">{error} <button type="button" className="text-button" onClick={onRetry}>Retry</button></p>}
    {characters.length>0&&<div className="cast-list">{characters.map(c=><div className={"cast-chip "+(activeIds.includes(c.id)?"cast-selected":"")} key={c.id}>
      <button type="button" className="cast-toggle" aria-label={"Include "+c.name} aria-pressed={activeIds.includes(c.id)} disabled={editingOriginal||(!activeIds.includes(c.id)&&!c.image_url)} onClick={()=>onToggle(c.id)}>
        {c.image_url?<img src={c.image_url} alt=""/>:<span className="cast-avatar-fallback">?</span>}<span><strong>{c.name}</strong>{!c.image_url?<small>{c.storage_status==="expired"?"Expired":"Unavailable"}</small>:c.storage_status==="temporary"&&c.expires_at?<small>Until {new Date(c.expires_at).toLocaleDateString()}</small>:null}</span><span aria-hidden="true">{activeIds.includes(c.id)?"✓":"○"}</span>
      </button><details className="cast-menu"><summary aria-label={"Manage "+c.name}>⋯</summary><div><button type="button" onClick={()=>onEdit(c)}>Edit or replace</button><button type="button" onClick={()=>onDelete(c)}>Remove</button></div></details>
    </div>)}</div>}
    {note&&<p className="cast-note">{note}</p>}
  </section>;
}

export function CharacterDrawer({projectId, editor, pages, onClose, onSaved}:{projectId:string;editor:CastEditor;pages:Job[];onClose:()=>void;onSaved:(character:Character)=>void}){
  const [name,setName]=useState(editor.character?.name||"");
  const [description,setDescription]=useState(editor.character?.description||"");
  const [source,setSource]=useState(editor.source?.id||"");
  const [assetId,setAssetId]=useState("");
  const [preview,setPreview]=useState(editor.source?.output_url||editor.character?.image_url||null);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const dialog=useRef<HTMLElement>(null),input=useRef<HTMLInputElement>(null);
  const page=pages.find(p=>p.id===source);
  const fromPage=Boolean(source||(!assetId&&editor.character?.source_generation_id));
  useEffect(()=>{const previous=document.activeElement as HTMLElement|null;input.current?.focus();
    const handler=(e:KeyboardEvent)=>{if(e.key==="Escape"&&!busy)onClose();if(e.key==="Tab"){const items=Array.from(dialog.current?.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled])")||[]);if(e.shiftKey&&document.activeElement===items[0]){e.preventDefault();items.at(-1)?.focus();}else if(!e.shiftKey&&document.activeElement===items.at(-1)){e.preventDefault();items[0]?.focus();}}};
    window.addEventListener("keydown",handler);return()=>{window.removeEventListener("keydown",handler);previous?.focus();};
  },[busy,onClose]);
  const upload=async(file:File)=>{setBusy(true);setError("");try{const asset=await uploadImage(file);setAssetId(asset.asset_id);setSource("");setPreview(asset.url);}catch(e){setError(e instanceof Error?e.message:"Upload failed.");}finally{setBusy(false);}};
  const submit=async(e:FormEvent)=>{e.preventDefault();setBusy(true);setError("");try{
    const body:Record<string,string>={name:name.trim(),description:description.trim()};
    if(assetId)body.asset_id=assetId;else if(source)body.source_generation_id=source;
    const saved=editor.character?await api<Character>("/characters/"+editor.character.id,{method:"PATCH",body:JSON.stringify(body)}):await post<Character>("/projects/"+projectId+"/characters",body);
    onSaved(saved);
  }catch(e){setError(e instanceof Error?e.message:"Could not save character.");}finally{setBusy(false);}};
  return <div className="overlay" onClick={()=>{if(!busy)onClose();}}><section ref={dialog} className="drawer cast-drawer" role="dialog" aria-modal="true" aria-label={editor.character?"Edit character":"Add character"} onClick={e=>e.stopPropagation()}>
    <div className="drawer-head"><h2>{editor.character?"Edit character":"Add a character"}</h2><button type="button" className="close" disabled={busy} aria-label="Close character drawer" onClick={onClose}>×</button></div>
    <p className="muted">Keep the same face, outfit and distinguishing details throughout your story.</p>
    <form className="cast-form" onSubmit={submit}>
      <label>Name<input ref={input} value={name} onChange={e=>setName(e.target.value)} maxLength={80} required placeholder="Akira"/></label>
      <label>What makes them recognizable?{!fromPage&&<small> (optional)</small>}<textarea value={description} onChange={e=>setDescription(e.target.value)} maxLength={300} required={fromPage} rows={3} placeholder="Dark cloak, scar across left eye…"/></label>
      {preview&&<img className="cast-preview" src={preview} alt="Character reference"/>}
      <label className="cast-file">Upload portrait<input aria-label="Upload character portrait" type="file" accept="image/jpeg,image/png" disabled={busy} onChange={e=>{const file=e.target.files?.[0];e.target.value="";if(file)void upload(file);}}/></label>
      {pages.length>0&&<label>Or pick from your manga<select value={source} disabled={busy} onChange={e=>{const value=e.target.value;setSource(value);if(value){setAssetId("");setPreview(pages.find(p=>p.id===value)?.output_url||null);}else if(!assetId)setPreview(editor.character?.image_url||null);}}><option value="">Select a page</option>{pages.map((p,i)=><option key={p.id} value={p.id}>Manga version {i+1} · {p.user_prompt.slice(0,50)||"Uploaded page"}</option>)}</select></label>}
      {page&&<p className="muted">Describe which character on this page you want to save.</p>}
      {editor.character?.storage_status==="expired"&&!assetId&&!source&&<p className="cast-note">This image expired. Upload a replacement to use it again.</p>}
      {error&&<p className="cast-note" role="alert">{error}</p>}
      <button className="primary full" disabled={busy||!name.trim()||(fromPage&&!description.trim())||(!editor.character&&!source&&!assetId)}>{busy?"Saving…":"Save character"}</button>
    </form>
  </section></div>;
}
