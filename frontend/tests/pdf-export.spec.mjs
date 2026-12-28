import {test,expect} from "@playwright/test";
import {readFile} from "node:fs/promises";
import {PDFDocument,PDFName,PDFDict} from "pdf-lib";
import {resolveMangaPages,uniquePages,safeCoverTitle} from "../src/lib/pdfExport.ts";
const job=(id,parent_id=null,action="create",extra={})=>({id,project_id:"story",parent_id,action,type:"manga",origin:"generated",status:"completed",output_url:`https://images.example/${id}.png`,created_at:`2026-12-01T00:00:${id.padStart(2,"0")}Z`,model_params_json:{},selection_mode:"auto",expired:false,...extra});
test("PDF resolver preserves slots and collapses versions",()=>{
 const rows=[job("1"),job("2","1","regenerate"),job("3","2","refine"),job("4","3","retry"),job("5","4","retry",{status:"failed"}),job("6"),job("7",null,"create",{origin:"uploaded"}),job("8",null,"create",{type:"anime"})];
 const slots=resolveMangaPages("story",rows);expect(slots.map(s=>s.selectedId)).toEqual(["4","6","7"]);expect(slots[0].versions).toHaveLength(4);
 expect(uniquePages([rows[0],rows[0],{...rows[1],output_url:rows[0].output_url+"#fragment"}])).toHaveLength(1);
 expect(resolveMangaPages("story",[job("1"),job("2"),job("3")])).toHaveLength(3);
 expect(resolveMangaPages("story",[job("1"),{...job("2","1"),action:undefined}])).toHaveLength(1);
 expect(resolveMangaPages("story",[job("1"),job("2","1","regenerate")])[0].selectedId).toBe("2");
 expect(resolveMangaPages("story",[job("1"),job("2","1","refine"),job("3","1","refine")])).toHaveLength(1);
 expect(resolveMangaPages("story",[job("1"),job("2","1","create")])).toHaveLength(2);
 expect(resolveMangaPages("story",[job("1","missing","refine"),job("2","missing","refine")])).toHaveLength(1);
 expect(resolveMangaPages("story",[job("1","2","refine"),job("2","1","refine")])).toHaveLength(1);
 expect(resolveMangaPages("story",[job("1",null,"create",{status:"failed"}),job("2",null,"create",{status:"queued"})])).toHaveLength(0);
 expect(safeCoverTitle("\u6f22\u753b \ud83c\udf89")).toBe("Mangaka AI Story");expect(safeCoverTitle("Caf\u00e9 \u2014 \u2018Story\u2019")).toBe("Cafe - 'Story'");
});
test("PDF export downloads mixed images from an older story without paid requests",async({page})=>{
 const rows=[job("1"),job("2","1","regenerate"),job("3"),job("4","3","refine"),job("5","4","retry",{status:"failed"}),job("6",null,"create",{origin:"uploaded"}),job("7",null,"create",{type:"anime"})];
 const files=["page.png","page.jpg","page.webp"];
 for(const row of rows){const file=files[row.id==="6"?2:["3","4","5"].includes(row.id)?1:0];await page.route(row.output_url,r=>r.fulfill({path:`tests/fixtures/pdf/${file}`,contentType:"application/octet-stream"}));}
 const project={id:"story",title:"\u6f22\u753b \ud83c\udf89",created_at:"2026-12-01"};
 const forbidden=[];page.on("request",r=>{if(r.url().endsWith("/api/balance")||r.method()==="POST"&&r.url().includes("/api/generations"))forbidden.push(r.url());});
 await page.route("**/api/projects",r=>r.fulfill({json:{projects:[project]}}));
 await page.route("**/api/projects/story",r=>r.fulfill({json:{project,generations:rows}}));
 await page.route("**/api/generations/active",r=>r.fulfill({json:{generations:[]}}));
 await page.route("**/api/projects/story/characters",r=>r.fulfill({json:{characters:[]}}));
 await page.goto("/?story=story");await page.getByRole("button",{name:"Finish Manga (PDF)"}).click();
 await expect(page.getByText("3 manga pages selected")).toBeVisible();
 await expect(page.getByRole("textbox",{name:"Manga title",exact:true})).toHaveValue("");await expect(page.getByRole("button",{name:"Download PDF",exact:true})).toBeDisabled();
 await page.getByRole("textbox",{name:"Manga title",exact:true}).fill("The Last Lantern");
 await expect(page.getByLabel("Cover artwork")).toHaveCount(0);await expect(page.locator(".pdf-cover-preview image")).toHaveCount(0);
 await page.emulateMedia({reducedMotion:"reduce",colorScheme:"dark"});
 await expect(page.locator(".pdf-cover-preview")).toHaveCSS("animation-name","none");
 await page.getByLabel("Page 1 version").selectOption("1");await page.getByLabel("Move page 1 down").click();
 const downloadPromise=page.waitForEvent("download");await page.getByRole("button",{name:"Download PDF",exact:true}).click();const download=await downloadPromise;
 expect(download.suggestedFilename()).toBe("the-last-lantern.pdf");const bytes=await readFile(await download.path());expect(bytes.subarray(0,5).toString()).toBe("%PDF-");await download.saveAs(test.info().outputPath("manga.pdf"));const pdf=await PDFDocument.load(bytes);expect(pdf.getPageCount()).toBe(4);expect(pdf.getPage(0).node.Resources().lookupMaybe(PDFName.of("XObject"),PDFDict)?.keys().length||0).toBe(0);
 const ratios=pdf.getPages().slice(1).map(p=>p.getWidth()/p.getHeight());expect(ratios[0]).toBeCloseTo(1.5);expect(ratios[1]).toBeCloseTo(2/3);expect(ratios[2]).toBeCloseTo(1);expect(forbidden).toEqual([]);
 await page.getByLabel("Include title page").uncheck();await page.getByLabel("Compact PDF").check();
 await page.route(rows[3].output_url,r=>r.fulfill({status:404,body:"Gone"}));
 const compactDownload=page.waitForEvent("download");await page.getByRole("button",{name:"Download PDF",exact:true}).click();await page.getByRole("button",{name:"Skip page"}).click();const compactFile=await compactDownload;const compactPdf=await PDFDocument.load(await readFile(await compactFile.path()));expect(compactPdf.getPageCount()).toBe(2);
 await page.getByRole("button",{name:"Download PDF",exact:true}).click();await expect(page.getByRole("button",{name:"Skip page"})).toBeVisible();await page.getByRole("button",{name:"Cancel export"}).click();await expect(page.getByText("Export cancelled.", {exact:true})).toBeVisible();expect(forbidden).toEqual([]);
 await page.getByRole("button",{name:"Close PDF export"}).click();await page.getByRole("button",{name:"Finish Manga (PDF)"}).click();await expect(page.getByRole("textbox",{name:"Manga title",exact:true})).toHaveValue("");
 await page.getByRole("textbox",{name:"Manga title",exact:true}).fill("Second Title");await expect(page.getByRole("img",{name:"Manga title page preview"})).toBeVisible();
});

// These journeys use isolated mock services; dedicated spending tests cover cancellation.
test.beforeEach(async({page})=>{page.on("dialog",dialog=>dialog.accept());});
