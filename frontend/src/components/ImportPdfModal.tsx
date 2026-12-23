"use client";
import {useEffect,useRef,useState} from "react";
import type {PDFDocumentProxy} from "pdfjs-dist";
import {importTitle,readMangaPdf,renderPdfPage,selectedPages} from "../lib/pdfImport";
import {api,post,read,save,remove,uploadImage} from "../lib/studio";
import type {Asset,Job,Project,Ticket} from "../lib/studio";
type RecordPage={number:number;key:string;ticket?:Ticket;asset?:Asset;job?:Job};
type Journal={id:string;projectId?:string;pages:RecordPage[]};
export function ImportPdfModal({file,project,remaining,onClose,onImported}:{file:File;project:Project|null;remaining:number;onClose:()=>void;onImported:(id:string,jobs:Job[])=>Promise<void>}){
 const [pdf,setPdf]=useState<PDFDocumentProxy|null>(null),[title,setTitle]=useState(importTitle(file.name)),[selection,setSelection]=useState<number[]>([]),[thumbs,setThumbs]=useState<Record<number,string>>({}),[batch,setBatch]=useState(0),[busy,setBusy]=useState(false),[progress,setProgress]=useState("Opening PDF..."),[error,setError]=useState("");
 const key=`mangaka-pdf-import:${project?.id||"new"}:${file.name}:${file.size}:${file.lastModified}`;
 const journal=useRef<Journal|null>(read<Journal|null>(key,null)),stop=useRef(false),locked=useRef(false),dialog=useRef<HTMLElement>(null);
 useEffect(()=>{let alive=true;let document:PDFDocumentProxy|undefined;void readMangaPdf(file).then(value=>{document=value;if(!alive){void value.loadingTask.destroy();return;}setPdf(value);setSelection(journal.current?.pages.map(p=>p.number)||Array.from({length:Math.min(value.numPages,remaining)},(_,i)=>i+1));setProgress("");}).catch(e=>{if(alive){setError(e.message);setProgress("");}});dialog.current?.querySelector<HTMLInputElement>("input")?.focus();return()=>{alive=false;stop.current=true;void document?.loadingTask.destroy();};},[file,remaining]);
 useEffect(()=>{if(!pdf)return;let alive=true;const urls:string[]=[];void(async()=>{for(let i=batch*20+1;i<=Math.min(pdf.numPages,(batch+1)*20);i++){if(!alive)return;try{const blob=await renderPdfPage(pdf,i,true);if(!alive)return;const url=URL.createObjectURL(blob);urls.push(url);setThumbs(old=>({...old,[i]:url}));}catch{if(alive)setError(`Page ${i} could not be previewed.`);}}})();return()=>{alive=false;urls.forEach(URL.revokeObjectURL);setThumbs({});};},[pdf,batch]);
 const persist=()=>save(key,journal.current);
 const importPages=async()=>{if(locked.current||!pdf||!selection.length||!title.trim())return;locked.current=true;stop.current=false;setBusy(true);setError("");
 try{if(!journal.current){journal.current={id:crypto.randomUUID(),projectId:project?.id,pages:selection.map(number=>({number,key:crypto.randomUUID()}))};persist();}
 const current=journal.current;
 for(let i=0;i<current.pages.length;i++){if(stop.current)break;const page=current.pages[i];if(page.job)continue;setProgress(`Uploading page ${i+1} of ${current.pages.length}...`);
 const pending=read<{payload:{idempotency_key?:string}}|null>("mangaka-pending",null);if(pending&&pending.payload.idempotency_key!==page.key)throw new Error("Recover the previous submission before importing more pages.");
 if(page.ticket&&Date.parse(page.ticket.expires_at)<=Date.now()){page.ticket=undefined;page.asset=undefined;persist();}
 if(!page.asset){if(page.ticket){try{page.asset=await post<Asset>("/uploads/"+page.ticket.asset_id+"/complete",{});}catch{/* Transfer can be resumed with the same owned ticket. */}}
 if(!page.asset){const blob=await renderPdfPage(pdf,page.number);if(stop.current)break;const image=new File([blob],`page-${page.number}.${blob.type==="image/png"?"png":"jpg"}`,{type:blob.type});page.asset=await uploadImage(image,ticket=>{page.ticket=ticket;persist();},page.ticket);persist();}}
 if(!current.projectId){const created=await post<Project>("/projects",{title:title.trim()});current.projectId=created.id;persist();}
 const payload={project_id:current.projectId,asset_id:page.asset.asset_id,idempotency_key:page.key,pdf_import_id:current.id,pdf_page_number:page.number};
 save("mangaka-pending",{path:"/generations/upload-manga",payload});page.job=await post<Job>("/generations/upload-manga",payload);remove("mangaka-pending");persist();
 }
 const jobs=current.pages.flatMap(p=>p.job?[p.job]:[]);if(current.pages.every(p=>p.job)){remove(key);await onImported(current.projectId!,jobs);onClose();}else setProgress(`${jobs.length} pages imported. Remaining pages are paused.`);
 }catch(e){setError(e instanceof Error?e.message:"Import paused. Please retry remaining pages.");}finally{locked.current=false;setBusy(false);}};
 return <div className="overlay"><section ref={dialog} className="drawer pdf-import" role="dialog" aria-modal="true" aria-label="Import Manga PDF" onKeyDown={e=>{if(e.key==="Escape"){if(busy)stop.current=true;else onClose();}if(e.key==="Tab"){const items=Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled)')||[]);const first=items[0],last=items.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}}}}>
 <div className="drawer-head"><h2>Import Manga PDF</h2><button className="close" disabled={busy} aria-label="Close PDF import" onClick={onClose}>X</button></div>
 {project?<p>Appending to {project.title}</p>:<label>Story title<input aria-label="Story title" maxLength={200} value={title} disabled={busy||!!journal.current?.projectId} onChange={e=>setTitle(e.target.value)}/></label>}
 <p className="muted">Importing uses 0 Gems. Once imported, you can animate each page individually.</p><p>{selection.length} / {remaining} pages selected</p><p>Select up to {remaining} pages. Imported PDF pages per story: 10 maximum.</p>
 {pdf&&<><button className="small-btn" disabled={busy||!!journal.current} onClick={()=>setSelection(selectedPages(Array.from({length:pdf.numPages},(_,i)=>i+1),remaining))}>Select all (max {remaining})</button><button className="small-btn" disabled={busy||!!journal.current} onClick={()=>setSelection([])}>Clear</button>
 <div className="pdf-import-grid">{Array.from({length:Math.min(20,pdf.numPages-batch*20)},(_,i)=>batch*20+i+1).map(number=><label key={number}><input type="checkbox" aria-label={`Import page ${number}`} checked={selection.includes(number)} disabled={busy||!!journal.current||!selection.includes(number)&&selection.length>=remaining} onChange={e=>setSelection(old=>e.target.checked?selectedPages([...old,number],remaining):old.filter(n=>n!==number))}/>{thumbs[number]?<img src={thumbs[number]} alt={`PDF page ${number}`}/>:<span>Loading preview...</span>}Page {number}</label>)}</div>
 {pdf.numPages>20&&<div><button disabled={!batch||busy} onClick={()=>setBatch(b=>b-1)}>Previous previews</button><span> Pages {batch*20+1}-{Math.min(pdf.numPages,(batch+1)*20)} of {pdf.numPages} </span><button disabled={(batch+1)*20>=pdf.numPages||busy} onClick={()=>setBatch(b=>b+1)}>Next previews</button></div>}
 <p>Import order</p>{selection.map((n,i)=><div key={n}>Page {n} <button aria-label={`Move imported page ${n} up`} disabled={!i||busy||!!journal.current} onClick={()=>setSelection(old=>{const next=[...old];[next[i-1],next[i]]=[next[i],next[i-1]];return next;})}>Up</button><button aria-label={`Move imported page ${n} down`} disabled={i===selection.length-1||busy||!!journal.current} onClick={()=>setSelection(old=>{const next=[...old];[next[i+1],next[i]]=[next[i],next[i+1]];return next;})}>Down</button></div>)}</>}
 <p role="status">{progress}</p>{error&&<p className="error-text" role="alert">{error}</p>}
 {busy?<button className="outline full" onClick={()=>{stop.current=true;}}>Pause import</button>:<button className="primary full" disabled={!pdf||!selection.length||!title.trim()} onClick={()=>void importPages()}>{journal.current?"Retry remaining":`Import ${selection.length} pages`}</button>}
 {journal.current?.projectId&&<button disabled={busy} onClick={()=>{const current=journal.current!;void onImported(current.projectId!,current.pages.flatMap(p=>p.job?[p.job]:[])).then(onClose);}}>Open imported pages</button>}
 </section></div>;
}
