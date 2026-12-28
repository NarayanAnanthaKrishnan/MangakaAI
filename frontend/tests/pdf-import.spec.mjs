import {test,expect} from "@playwright/test";
import {PDFDocument,StandardFonts,rgb} from "pdf-lib";
import {readFile} from "node:fs/promises";
import {importTitle,renderScale,selectedPages,readMangaPdf} from "../src/lib/pdfImport.ts";
import {resolveMangaPages,uniquePages} from "../src/lib/pdfExport.ts";
async function document(pages){const pdf=await PDFDocument.create();const font=await pdf.embedFont(StandardFonts.Helvetica);for(let i=1;i<=pages;i++){const page=pdf.addPage([300,450]);page.drawRectangle({x:10,y:10,width:280,height:430,color:rgb(.8,.8-i*.02,.7)});page.drawText(`Page ${i}`,{x:40,y:300,font,size:28});}return Buffer.from(await pdf.save());}

test("Escape pauses an active PDF import and remaining pages can resume",async({page})=>{
 test.skip(process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY==="true","Keyless import regression");
 let release;
 const gate=new Promise(resolve=>{release=resolve;});
 let signs=0,registrations=0;
 await page.route("**/api/uploads/sign",async route=>{
  signs++;
  if(signs===1)await gate;
  await route.continue();
 });
 page.on("response",response=>{if(response.url().endsWith("/api/generations/upload-manga")&&response.ok())registrations++;});
 await page.goto("/");
 await expect(page.getByRole("button",{name:"Upload your own manga"})).toBeEnabled();
 const input=page.locator('input[type=file][accept*="application/pdf"]');
 await input.setInputFiles({name:"Keyboard_Pause.pdf",mimeType:"application/pdf",buffer:await document(2)});
 const dialog=page.getByRole("dialog",{name:"Import Manga PDF"});
 await expect(dialog.getByText("2 / 10 pages selected")).toBeVisible();
 try{
  await dialog.getByRole("button",{name:"Import 2 pages",exact:true}).click();
  await expect.poll(()=>signs).toBe(1);
  await expect(dialog.getByRole("button",{name:"Close PDF import"})).toBeDisabled();
  await page.keyboard.press("Escape");
 }finally{release();}
 await expect(dialog.getByRole("status")).toContainText("Remaining pages are paused.");
 expect(signs).toBe(1);
 expect(registrations).toBe(1);
 await dialog.getByRole("button",{name:"Retry remaining"}).click();
 await expect(dialog).toHaveCount(0);
 expect(signs).toBe(2);
 expect(registrations).toBe(2);
 await expect(page.getByRole("navigation",{name:"Manga pages"}).getByRole("button")).toHaveCount(2);
 // Escape still closes an idle importer.
 await input.setInputFiles({name:"Idle.pdf",mimeType:"application/pdf",buffer:await document(1)});
 await expect(dialog).toBeVisible();
 await page.keyboard.press("Escape");
 await expect(dialog).toHaveCount(0);
});
test("PDF import validation and slot identity",async()=>{
 expect(importTitle("The_Epic-Battle.pdf")).toBe("The Epic Battle");expect(selectedPages(Array.from({length:14},(_,i)=>i+1),10)).toHaveLength(10);expect(renderScale(10000,5000)*10000).toBeLessThanOrEqual(2048);
 await expect(readMangaPdf(new File(["not PDF"],"bad.pdf"))).rejects.toThrow("valid PDF");
 const rows=Array.from({length:10},(_,i)=>({id:String(i),project_id:"story",type:"manga",origin:"uploaded",action:"create",parent_id:null,status:"completed",output_url:"https://example.com/same.png",created_at:String(i).padStart(2,"0"),pdf_import_id:"batch"}));const slots=resolveMangaPages("story",rows);expect(slots).toHaveLength(10);expect(uniquePages(slots.map(s=>({...s.versions[0],export_slot_id:s.id})))).toHaveLength(10);
});
test("PDF selection imports three pages into one story, animates page two and exports",async({page})=>{
 const paid=[],balance=[];page.on("request",r=>{if(r.url().endsWith("/api/balance"))balance.push(r.url());if(r.method()==="POST"&&/\/api\/generations\/(manga|anime)$/.test(r.url()))paid.push(r.postDataJSON());});
 await page.goto("/");await expect(page.getByRole("button",{name:"Upload your own manga"})).toBeEnabled();
 const input=page.locator('input[type=file][accept*="application/pdf"]');await input.setInputFiles({name:"The_Epic_Battle.pdf",mimeType:"application/pdf",buffer:await document(14)});
 await expect(page.getByText("10 / 10 pages selected")).toBeVisible();await expect(page.getByLabel("Import page 11",{exact:true})).toBeDisabled();await page.getByRole("button",{name:"Close PDF import"}).click();
 await input.setInputFiles({name:"The_Epic_Battle.pdf",mimeType:"application/pdf",buffer:await document(4)});await expect(page.getByText("4 / 10 pages selected")).toBeVisible();await page.getByLabel("Import page 1",{exact:true}).uncheck();await expect(page.getByText("3 / 10 pages selected")).toBeVisible();
 const registration=[];page.on("response",async r=>{if(r.url().endsWith("/api/generations/upload-manga")&&r.ok())registration.push(await r.json());});
 await page.getByRole("button",{name:"Import 3 pages",exact:true}).click();await expect(page.getByRole("dialog",{name:"Import Manga PDF"})).toHaveCount(0,{timeout:30000});
 const strip=page.getByRole("navigation",{name:"Manga pages"});await expect(strip.getByRole("button")).toHaveCount(3);expect(registration).toHaveLength(3);expect(new Set(registration.map(r=>r.project_id)).size).toBe(1);expect(registration.map(r=>r.pdf_page_number)).toEqual([2,3,4]);expect(paid).toEqual([]);expect(balance).toEqual([]);
 let signs=0;await page.route("**/api/uploads/sign",route=>{signs++;return signs===2?route.fulfill({status:429,json:{detail:"Please retry later"}}):route.continue();});
 await input.setInputFiles({name:"Second_Chapter.pdf",mimeType:"application/pdf",buffer:await document(2)});await expect(page.getByText("2 / 7 pages selected")).toBeVisible();await page.getByRole("button",{name:"Import 2 pages",exact:true}).click();await expect(page.getByRole("dialog",{name:"Import Manga PDF"}).getByRole("alert")).toContainText("retry later");await page.getByRole("button",{name:"Retry remaining"}).click();await expect(page.getByRole("dialog",{name:"Import Manga PDF"})).toHaveCount(0,{timeout:30000});await expect(strip.getByRole("button")).toHaveCount(5);expect(registration).toHaveLength(5);expect(new Set(registration.map(r=>r.project_id)).size).toBe(1);expect(paid).toEqual([]);
 const held=new Map();page.on("response",async response=>{if(response.url().endsWith("/api/generations/anime")&&response.ok()){const job=await response.json();held.set(job.id,job);}});await page.route("**/api/generations/*",route=>{const id=new URL(route.request().url()).pathname.split("/").pop();return route.request().method()==="GET"&&held.has(id)?route.fulfill({json:held.get(id)}):route.continue();});
 await strip.getByRole("button",{name:"Page 2",exact:true}).click();const request=page.waitForRequest(r=>r.url().endsWith("/api/generations/anime")&&r.method()==="POST");await page.locator(".preview-manga").getByRole("button",{name:"Bring to life"}).click();expect((await request).postDataJSON().source_manga_id).toBe(registration[1].id);
 await page.getByRole("button",{name:"Finish Manga (PDF)"}).click();await expect(page.getByText("5 manga pages selected")).toBeVisible();await page.getByRole("textbox",{name:"Manga title",exact:true}).fill("Imported Chapter");const download=page.waitForEvent("download");await page.getByRole("button",{name:"Download PDF",exact:true}).click();const file=await download;const bytes=await readFile(await file.path());expect((await PDFDocument.load(bytes)).getPageCount()).toBe(6);
 await expect(page.locator('input[type=file][accept="image/jpeg,image/png"]')).toHaveCount(1);expect(balance).toEqual([]);
 await page.getByRole("button",{name:"Close PDF export"}).click();
 for(const number of [1,3]){await strip.getByRole("button",{name:`Page ${number}`,exact:true}).click();const done=page.waitForResponse(r=>r.url().endsWith("/api/generations/anime")&&r.request().method()==="POST");await page.locator(".preview-manga").getByRole("button",{name:"Bring to life"}).click();expect((await done).status()).toBe(202);}
 await strip.getByRole("button",{name:"Page 4",exact:true}).click();const limited=page.waitForResponse(r=>r.url().endsWith("/api/generations/anime")&&r.request().method()==="POST");await page.locator(".preview-manga").getByRole("button",{name:"Bring to life"}).click();expect((await limited).status()).toBe(429);await expect(page.getByText("You have several creations running. Try again when one finishes.")).toBeVisible();for(const job of held.values())await page.request.post(`/api/generations/${job.id}/cancel`,{data:{}});
});


test("multi-page studio keeps desktop previews beside conversation and stacks on mobile",async({page})=>{
 const project={id:"layout-story",title:"Ten-page manga",created_at:"2026-12-01"};
 const rows=Array.from({length:10},(_,i)=>({id:`page-${i}`,project_id:project.id,parent_id:null,source_manga_id:null,type:"manga",origin:"uploaded",action:"create",status:"completed",output_url:"/api/mock-media/manga",created_at:`2026-12-01T00:00:${String(i).padStart(2,"0")}Z`,user_prompt:"",model_id:null,model_params_json:{},selection_mode:"auto",expired:false,pdf_import_id:"layout-import"}));
 await page.route("**/api/projects",r=>r.fulfill({json:{projects:[project]}}));
 await page.route("**/api/projects/layout-story",r=>r.fulfill({json:{project,generations:rows}}));
 await page.route("**/api/projects/layout-story/characters",r=>r.fulfill({json:{characters:[]}}));
 await page.route("**/api/generations/active",r=>r.fulfill({json:{generations:[]}}));
 await page.goto("/?story=layout-story");await expect(page.getByRole("navigation",{name:"Manga pages"}).getByRole("button")).toHaveCount(10);
 for(const size of [{width:1280,height:720},{width:1366,height:768},{width:1920,height:1080}]){
  await page.setViewportSize(size);
  for(const colorScheme of ["light","dark"]){
   await page.emulateMedia({colorScheme,reducedMotion:"reduce"});await page.evaluate(()=>window.scrollTo(0,0));
   const sidebar=await page.locator(".conversation").boundingBox(),area=await page.locator(".studio-preview-area").boundingBox();
   const manga=await page.locator(".preview-manga").boundingBox(),anime=await page.locator(".preview-anime").boundingBox();
   expect(Math.abs(area.y-sidebar.y)).toBeLessThan(2);expect(area.x).toBeGreaterThan(sidebar.x+sidebar.width);expect(anime.x).toBeGreaterThan(manga.x+manga.width);expect(Math.abs(manga.y-anime.y)).toBeLessThan(2);
   for(const selector of [".preview-manga .media-frame",".preview-anime .media-frame"]){const media=await page.locator(selector).boundingBox();expect(media.y).toBeGreaterThan(0);expect(media.y+160).toBeLessThan(size.height);}
   expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(size.width);
  }
 }
 await page.setViewportSize({width:1366,height:768});await page.screenshot({path:test.info().outputPath("desktop-layout.png")});
 await page.setViewportSize({width:390,height:844});const sidebar=await page.locator(".conversation").boundingBox(),area=await page.locator(".studio-preview-area").boundingBox();expect(area.y).toBeLessThan(sidebar.y);const manga=await page.locator(".preview-manga").boundingBox(),anime=await page.locator(".preview-anime").boundingBox();expect(anime.y).toBeGreaterThan(manga.y+manga.height);expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

// These journeys use isolated mock services; dedicated spending tests cover cancellation.
test.beforeEach(async({page})=>{page.on("dialog",dialog=>dialog.accept());});
