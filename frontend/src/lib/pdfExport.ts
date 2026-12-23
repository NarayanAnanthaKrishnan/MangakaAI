import type { Job } from "./studio";

export type PageSlot = {id:string;versions:Job[];selectedId:string;pdfImport?:boolean};
export function normalizedImageUrl(value:string):string {
  try { const url=new URL(value,"https://local.invalid");url.hash="";return url.href; } catch {return value.trim();}
}
export function resolveMangaPages(projectId:string,rows:Job[]):PageSlot[] {
  const ordered=rows.filter(r=>r.project_id===projectId&&r.type==="manga").slice().sort((a,b)=>a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id));
  const index=new Map(ordered.map(r=>[r.id,r]));
  const root=(row:Job):string=>{const seen:string[]=[];let current=row;while(current.parent_id&&current.action!=="create") {
    if(seen.includes(current.id))return [...seen,current.id].sort()[0];seen.push(current.id);
    const parent=index.get(current.parent_id);if(!parent)return current.parent_id;current=parent;
  }return current.id;};
  const groups=new Map<string,Job[]>();
  for(const row of index.values()){const key=root(row);const list=groups.get(key)||[];list.push(row);groups.set(key,list);}
  return [...groups].map(([id,versions])=>({id,versions:versions.filter(r=>r.status==="completed"&&r.output_url?.trim()),pdfImport:!!index.get(id)?.pdf_import_id,time:(index.get(id)||versions[0]).created_at}))
    .filter(s=>s.versions.length).sort((a,b)=>a.time.localeCompare(b.time)||a.id.localeCompare(b.id))
    .map(({id,versions,pdfImport})=>({id,versions,pdfImport,selectedId:versions[versions.length-1].id}));
}
export type ExportPage=Job & {export_slot_id?:string};
export function uniquePages(pages:ExportPage[]):ExportPage[]{const ids=new Set<string>(),urls=new Set<string>();return pages.filter(p=>{const url=normalizedImageUrl(p.output_url||"");if(ids.has(p.id)||!p.export_slot_id&&urls.has(url))return false;ids.add(p.id);if(!p.export_slot_id)urls.add(url);return true;});}
export function safeCoverTitle(value:string):string{return value.normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[\u2018\u2019]/g,"'").replace(/[\u201c\u201d]/g,'"').replace(/[\u2013\u2014]/g,"-").replace(/[^\x20-\x7e]/g,"").trim()||"Mangaka AI Story";}
export function pdfFilename(value:string):string{return (safeCoverTitle(value).toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,80)||"mangaka-ai-story")+".pdf";}
export function imageFormat(bytes:Uint8Array):"png"|"jpg"|null {return bytes[0]===137&&bytes[1]===80&&bytes[2]===78&&bytes[3]===71&&bytes[4]===13&&bytes[5]===10&&bytes[6]===26&&bytes[7]===10?"png":bytes[0]===255&&bytes[1]===216&&bytes[2]===255?"jpg":null;}
async function imageBytes(url:string,signal:AbortSignal):Promise<Uint8Array>{
 const response=await fetch(url,{mode:"cors",credentials:new URL(url,location.href).origin===location.origin?"same-origin":"omit",signal});if(!response.ok)throw new Error("Image unavailable ("+response.status+")");
 const reader=response.body?.getReader();if(!reader)throw new Error("Empty image");const chunks:Uint8Array[]=[];let size=0;
 try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>100*1024*1024)throw new Error("Image exceeds 100 MB");chunks.push(value);}}finally{await reader.cancel();reader.releaseLock();}
 const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}return bytes;
}
async function jpeg(bytes:Uint8Array,compact:boolean):Promise<Uint8Array>{
 const bitmap=await createImageBitmap(new Blob([new Uint8Array(bytes)]));const canvas=document.createElement("canvas");
 try{const scale=compact?Math.min(1,2048/Math.max(bitmap.width,bitmap.height)):1;canvas.width=Math.max(1,Math.round(bitmap.width*scale));canvas.height=Math.max(1,Math.round(bitmap.height*scale));const ctx=canvas.getContext("2d");if(!ctx)throw new Error("Image conversion unavailable");ctx.fillStyle="white";ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(bitmap,0,0,canvas.width,canvas.height);const blob=await new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error("Image conversion failed")),"image/jpeg",compact?.85:.92));return new Uint8Array(await blob.arrayBuffer());}finally{bitmap.close();canvas.width=canvas.height=0;}
}
export function coverTitleLines(value:string):string[]{
 const parts=safeCoverTitle(value).match(/.{1,30}(?:\s|$)|\S{1,30}/g)||[];
 return parts.map(s=>s.trim()).filter(Boolean).slice(0,7);
}
export function titlePageLayout(title:string){
 const lines=coverTitleLines(title);const size=Math.min(76,640/Math.max(...lines.map(l=>l.length),1));
 return {lines,size,lineHeight:size*1.3,startY:550+(lines.length-1)*size*1.3/2};
}
export const titlePageLines=Array.from({length:9},(_,i)=>({x1:45+i*17,y1:85,x2:45,y2:85+i*17}));
export type ExportOptions={title:string;cover:boolean;compact:boolean;signal:AbortSignal;onProgress:(text:string)=>void;onFailure:(page:Job,index:number)=>Promise<boolean>};
export async function buildMangaPdf(pages:ExportPage[],options:ExportOptions):Promise<Uint8Array>{
 const {PDFDocument,StandardFonts,rgb}=await import("pdf-lib");const pdf=await PDFDocument.create();let count=0;
 const selected=uniquePages(pages);
 for(let i=0;i<selected.length;i++){
  options.signal.throwIfAborted();options.onProgress(`Fetching page ${i+1} of ${selected.length}...`);
  try{let bytes=await imageBytes(selected[i].output_url!,AbortSignal.any([options.signal,AbortSignal.timeout(30000)]));let format=imageFormat(bytes);if(options.compact||!format){bytes=await jpeg(bytes,options.compact);format="jpg";}options.signal.throwIfAborted();const image=format==="png"?await pdf.embedPng(bytes):await pdf.embedJpg(bytes);const scale=1200/Math.max(image.width,image.height);const page=pdf.addPage([image.width*scale,image.height*scale]);page.drawImage(image,{x:0,y:0,width:page.getWidth(),height:page.getHeight()});count++;}
  catch(error){if(options.signal.aborted)throw error;if(!await options.onFailure(selected[i],i))throw new DOMException("Export cancelled","AbortError");}
 }
 options.signal.throwIfAborted();if(!count)throw new Error("No available pages to export.");options.onProgress("Building PDF...");
 if(options.cover){
  const page=pdf.insertPage(0,[800,1100]);const ink=rgb(.13,.12,.11),red=rgb(.68,.17,.14);
  page.drawRectangle({x:0,y:0,width:800,height:1100,color:rgb(.98,.96,.91)});
  page.drawRectangle({x:40,y:40,width:720,height:1020,borderWidth:1,borderColor:ink,opacity:.3});
  page.drawRectangle({x:52,y:52,width:696,height:996,borderWidth:.5,borderColor:red});
  for(const line of titlePageLines){page.drawLine({start:{x:line.x1,y:line.y1},end:{x:line.x2,y:line.y2},thickness:1,color:red,opacity:.4});page.drawLine({start:{x:800-line.x1,y:1100-line.y1},end:{x:800-line.x2,y:1100-line.y2},thickness:1,color:red,opacity:.4});}
  const font=await pdf.embedFont(StandardFonts.TimesRomanBoldItalic);const layout=titlePageLayout(options.title);
  layout.lines.forEach((text,i)=>{const width=font.widthOfTextAtSize(text,layout.size);const x=(800-width)/2,y=layout.startY-i*layout.lineHeight;page.drawText(text,{x:x+2,y:y-2,size:layout.size,font,color:red,opacity:.2});page.drawText(text,{x,y,size:layout.size,font,color:ink});});
  const top=layout.startY+layout.size+45,bottom=layout.startY-(layout.lines.length-1)*layout.lineHeight-45;
  for(const y of [top,bottom]){page.drawLine({start:{x:320,y},end:{x:480,y},thickness:1,color:red});page.drawRectangle({x:396,y:y-4,width:8,height:8,color:red});}
 }
 options.signal.throwIfAborted();
 return pdf.save();
}
