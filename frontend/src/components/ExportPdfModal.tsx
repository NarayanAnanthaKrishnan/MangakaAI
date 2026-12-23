"use client";
import {useEffect,useRef,useState} from "react";
import type {Job,Project} from "../lib/studio";
import {buildMangaPdf,pdfFilename,resolveMangaPages,titlePageLayout,titlePageLines} from "../lib/pdfExport";
export function ExportPdfModal({project,jobs,onClose}:{project:Project;jobs:Job[];onClose:()=>void}){
 const [pages,setPages]=useState(()=>resolveMangaPages(project.id,jobs).map(s=>({...s,included:true})));
 const [title,setTitle]=useState(""),[cover,setCover]=useState(true),[compact,setCompact]=useState(false),[busy,setBusy]=useState(false),[progress,setProgress]=useState(""),[error,setError]=useState("");
 const layout=titlePageLayout(title||"Your manga title");
 const [failure,setFailure]=useState<{index:number;resolve:(skip:boolean)=>void}|null>(null);
 const controller=useRef<AbortController|null>(null),dialog=useRef<HTMLElement>(null),locked=useRef(false),pending=useRef<((skip:boolean)=>void)|null>(null);
 const cancel=()=>{controller.current?.abort();pending.current?.(false);pending.current=null;};
 useEffect(()=>{const previous=document.activeElement as HTMLElement;dialog.current?.querySelector<HTMLInputElement>("input")?.focus();return()=>{controller.current?.abort();pending.current?.(false);previous?.focus();};},[]);
 const move=(index:number,delta:number)=>setPages(old=>{const next=[...old];[next[index],next[index+delta]]=[next[index+delta],next[index]];return next;});
 const download=async()=>{if(locked.current||!title.trim())return;locked.current=true;setBusy(true);setError("");const abort=new AbortController();controller.current=abort;
 try{const bytes=await buildMangaPdf(pages.filter(s=>s.included).map(s=>({...s.versions.find(v=>v.id===s.selectedId)!,...(s.pdfImport?{export_slot_id:s.id}:{})})),{title:title.trim(),cover,compact,signal:abort.signal,onProgress:setProgress,onFailure:(_page,index)=>new Promise(resolve=>{pending.current=resolve;setFailure({index,resolve});})});abort.signal.throwIfAborted();const url=URL.createObjectURL(new Blob([new Uint8Array(bytes)],{type:"application/pdf"}));const link=document.createElement("a");link.href=url;link.download=pdfFilename(title);document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);setProgress("PDF downloaded.");}
 catch(e){setError(e instanceof Error&&e.name!=="AbortError"?e.message:"Export cancelled.");setProgress("");}finally{locked.current=false;setBusy(false);setFailure(null);pending.current=null;}};
 return <div className="overlay"><section ref={dialog} className="drawer pdf-export" role="dialog" aria-modal="true" aria-label="Export Manga PDF" onKeyDown={e=>{if(e.key==="Escape"){cancel();onClose();}if(e.key==="Tab"){const items=Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled)')||[]);const first=items[0],last=items.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}}}>
 <div className="drawer-head"><h2>Export Manga PDF</h2><button className="close" aria-label="Close PDF export" onClick={()=>{cancel();onClose();}}>X</button></div>
 <p className="muted">Free export in your browser. No Gems used.</p>
 <label>Manga title<input aria-label="Manga title" placeholder="e.g. The Last Lantern" required value={title} maxLength={200} disabled={busy} onChange={e=>setTitle(e.target.value)}/></label>
 <label className="audio-option"><input type="checkbox" checked={cover} disabled={busy} onChange={e=>setCover(e.target.checked)}/>Include title page</label>
 {cover&&<div className="pdf-cover-preview" aria-label="Title page preview"><svg viewBox="0 0 800 1100" role="img" aria-label="Manga title page preview">
 <rect width="800" height="1100" fill="#faf5e8"/><rect x="40" y="40" width="720" height="1020" fill="none" stroke="#241f1a" opacity=".3"/><rect x="52" y="52" width="696" height="996" fill="none" stroke="#ad2b24" strokeWidth=".5"/>
 {titlePageLines.map((l,i)=><g key={i} stroke="#ad2b24" opacity=".4"><line x1={l.x1} y1={1100-l.y1} x2={l.x2} y2={1100-l.y2}/><line x1={800-l.x1} y1={l.y1} x2={800-l.x2} y2={l.y2}/></g>)}
 {layout.lines.map((line,i)=><g key={i} fontSize={layout.size} fontFamily="Times New Roman, Times, serif" fontStyle="italic" fontWeight="bold" textAnchor="middle"><text x="402" y={1102-layout.startY+i*layout.lineHeight} fill="#ad2b24" opacity=".2">{line}</text><text x="400" y={1100-layout.startY+i*layout.lineHeight} fill="#241f1a">{line}</text></g>)}
 {[layout.startY+layout.size+45,layout.startY-(layout.lines.length-1)*layout.lineHeight-45].map((y,i)=><g key={i} stroke="#ad2b24" fill="#ad2b24"><line x1="320" y1={1100-y} x2="480" y2={1100-y}/><rect x="396" y={1096-y} width="8" height="8"/></g>)}
 </svg></div>}
 <label className="audio-option"><input type="checkbox" checked={compact} disabled={busy} onChange={e=>setCompact(e.target.checked)}/>Compact PDF <small>Smaller JPEG images for sharing</small></label>
 <p>{pages.filter(p=>p.included).length} manga pages selected</p>
 {!pages.length&&<p>No completed manga images are available.</p>}
 {pages.map((slot,index)=>{const version=slot.versions.find(v=>v.id===slot.selectedId)!;return <div className="pdf-page" key={slot.id}>
 <input type="checkbox" aria-label={`Include page ${index+1}`} checked={slot.included} disabled={busy} onChange={e=>setPages(old=>old.map(s=>s.id===slot.id?{...s,included:e.target.checked}:s))}/>
 <img src={version.output_url!} alt={`Page ${index+1}`} loading="lazy"/><div><strong>Page {index+1}</strong>{version.expired&&<p className="error-text">This image expired. Choose another version or skip it.</p>}
 {slot.versions.length>1&&<select aria-label={`Page ${index+1} version`} value={slot.selectedId} disabled={busy} onChange={e=>setPages(old=>old.map(s=>s.id===slot.id?{...s,selectedId:e.target.value}:s))}>{slot.versions.map((v,i)=><option value={v.id} key={v.id}>v{i+1} / {slot.versions.length}</option>)}</select>}</div>
 <button className="small-btn" aria-label={`Move page ${index+1} up`} disabled={busy||index===0} onClick={()=>move(index,-1)}>Up</button><button className="small-btn" aria-label={`Move page ${index+1} down`} disabled={busy||index===pages.length-1} onClick={()=>move(index,1)}>Down</button></div>;})}
 <p role="status" aria-live="polite">{progress}</p>{error&&<p role="alert" className="error-text">{error}</p>}
 {failure&&<div role="alert"><p>Page {failure.index+1} could not be loaded. It may have expired.</p><button className="outline" onClick={()=>{failure.resolve(true);pending.current=null;setFailure(null);}}>Skip page</button></div>}
 {busy?<button className="outline full" onClick={cancel}>Cancel export</button>:<button className="primary full" disabled={!title.trim()||!pages.some(s=>s.included)} onClick={()=>void download()}>Download PDF</button>}
 </section></div>;
}
