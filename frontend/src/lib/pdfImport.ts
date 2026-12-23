import type {PDFDocumentProxy} from "pdfjs-dist";
export const PDF_LIMIT=50*1024*1024;
export const importTitle=(name:string)=>name.replace(/\.pdf$/i,"").replace(/[_-]+/g," ").replace(/[\x00-\x1f]/g,"").trim().slice(0,200)||"Imported manga";
export const renderScale=(width:number,height:number,maxEdge=2048)=>Math.min(2,maxEdge/Math.max(width,height));
export function selectedPages(pages:number[],capacity:number){return [...new Set(pages)].slice(0,Math.max(0,Math.min(10,capacity)));}
export async function readMangaPdf(file:File):Promise<PDFDocumentProxy>{
 if(file.size>PDF_LIMIT)throw new Error("Choose a PDF up to 50 MB.");const bytes=new Uint8Array(await file.arrayBuffer());
 if(new TextDecoder().decode(bytes.subarray(0,5))!=="%PDF-")throw new Error("Choose a valid PDF file.");
 const pdfjs=await import("pdfjs-dist");pdfjs.GlobalWorkerOptions.workerSrc="/pdf.worker.min.mjs";
 const task=pdfjs.getDocument({data:bytes,cMapUrl:"/pdfjs/cmaps/",cMapPacked:true,standardFontDataUrl:"/pdfjs/standard_fonts/",wasmUrl:"/pdfjs/wasm/"});
 task.onPassword=()=>{void task.destroy();};
 try{return await task.promise;}catch{await task.destroy();throw new Error("This PDF cannot be opened. It may be corrupt or password-protected.");}
}
export async function renderPdfPage(pdf:PDFDocumentProxy,pageNumber:number,thumbnail=false):Promise<Blob>{
 const page=await pdf.getPage(pageNumber);const canvas=document.createElement("canvas");
 try{const original=page.getViewport({scale:1});const viewport=page.getViewport({scale:renderScale(original.width,original.height,thumbnail?320:2048)});canvas.width=Math.max(1,Math.floor(viewport.width));canvas.height=Math.max(1,Math.floor(viewport.height));
 await page.render({canvas,viewport,background:"rgb(255,255,255)"}).promise;
 const encode=(type:string,quality?:number)=>new Promise<Blob>((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error("Could not render this PDF page.")),type,quality));
 let blob=await encode("image/png");if(!thumbnail&&blob.size>4*1024*1024){blob=await encode("image/jpeg",.92);while(blob.size>4*1024*1024&&canvas.width>256&&canvas.height>256){const temp=document.createElement("canvas");temp.width=Math.floor(canvas.width*.8);temp.height=Math.floor(canvas.height*.8);temp.getContext("2d")!.drawImage(canvas,0,0,temp.width,temp.height);canvas.width=temp.width;canvas.height=temp.height;canvas.getContext("2d")!.drawImage(temp,0,0);temp.width=temp.height=0;blob=await encode("image/jpeg",.92);}}
 if(!thumbnail&&blob.size>4*1024*1024)throw new Error("This page is too large to import.");return blob;
 }finally{page.cleanup();canvas.width=canvas.height=0;}
}
