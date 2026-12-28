import {test,expect} from "@playwright/test";
test.skip(process.env.SPONSORED_TRIAL_ENABLED!=="true","Sponsored trial suite");
test("sample stays read-only without consuming an unused manga trial",async({page})=>{
 const calls=[];
 page.on("request",request=>{if(request.method()==="POST")calls.push(new URL(request.url()).pathname);});
 await page.goto("/");
 await expect(page.locator(".trial-panel")).toHaveCount(0);
 await page.getByRole("button",{name:"Explore sample story"}).click();
 await expect(page.getByRole("heading",{name:"Midnight Train"})).toBeVisible();
 for(const name of ["Finish Manga (PDF)","Bring to life","Change this page"])
  await expect(page.getByRole("button",{name,exact:true})).toHaveCount(0);
 await expect(page.getByRole("dialog")).toHaveCount(0);
 await page.getByRole("button",{name:"Close sample"}).click();
 expect(calls.filter(path=>path.startsWith("/api/generations/"))).toEqual([]);
 expect(calls).not.toContain("/api/trial/claim");
 expect(calls).not.toContain("/api/showcase/sample-midnight-train/clone");
});
test("one free manga survives refresh; video and further manga require BYOK",async({page})=>{
 await page.goto("/");
 await expect(page.locator(".trial-panel")).toHaveCount(0);
 await page.getByLabel("What story do you want to create?").fill("A cat watching rain");
 await page.locator("form.composer").getByRole("button",{name:"Create free manga"}).click();
 await expect(page.getByRole("button",{name:/Bring to life|Connect Mage key to animate/})).toBeEnabled({timeout:15000});
 await expect(page.getByRole("dialog",{name:"Connect Mage API Key"})).toHaveCount(0);
 await page.reload();
 await page.getByRole("button",{name:/Bring to life|Connect Mage key to animate/}).click();
 await expect(page.getByRole("dialog",{name:"Connect your Mage key to animate"})).toBeVisible();
 await page.getByRole("button",{name:"Close",exact:true}).click();
 await page.getByLabel("What story do you want to create?").fill("A second page");
 await page.locator("form.composer").getByRole("button",{name:"Create manga"}).click();
 await expect(page.getByRole("dialog",{name:"Connect Mage API Key"})).toBeVisible();
 await page.getByRole("button",{name:"Close",exact:true}).click();
 await page.getByRole("button",{name:/^Bring to life/}).click();
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_after_trial");
 const animated=page.waitForResponse(r=>r.url().endsWith('/api/generations/anime')&&r.request().method()==='POST');
 await page.getByRole("button",{name:"Connect & animate"}).click();
 expect((await (await animated).json()).funding_source).toBe('byok');
 await expect(page.getByLabel('Anime preview')).toBeVisible({timeout:20000});
 await page.getByLabel("What story do you want to create?").fill("A second page");
 const created=page.waitForResponse(response=>response.url().endsWith("/api/generations/manga")&&response.request().method()==="POST");
 await page.locator("form.composer").getByRole("button",{name:"Create manga"}).click();
 const response=await created;
 expect(response.status()).toBe(202);
 expect((await response.json()).funding_source).toBe("byok");
});


test("animation connection rejects invalid keys and cancels delayed verification",async({page},testInfo)=>{
 const videos=[];
 page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/generations/anime"))videos.push(r);});
 await page.goto("/");
 await page.getByLabel("What story do you want to create?").fill("A fox crossing a bridge");
 await page.locator("form.composer").getByRole("button",{name:"Create free manga"}).click();
 const animate=page.getByRole("button",{name:/^Bring to life/});
 await expect(animate).toBeEnabled({timeout:15000});
 await animate.click();
 const dialog=page.getByRole("dialog",{name:"Connect your Mage key to animate"});
 for(const [width,colorScheme] of [[1280,"light"],[360,"dark"]]){
  await page.setViewportSize({width,height:900});await page.emulateMedia({colorScheme});
  expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.screenshot({path:testInfo.outputPath(`connect-${width}-${colorScheme}.png`)});
 }
 await page.route("**/api/byok/verify",route=>route.fulfill({status:401,json:{detail:"Check your Mage API key."}}));
 await page.getByLabel("API key",{exact:true}).fill("bad-key");
 await page.getByRole("button",{name:"Connect & animate"}).click();
 await expect(dialog.getByRole("alert")).toContainText("Check your Mage API key.");
 expect(videos).toHaveLength(0);
 let release;
 const delayed=new Promise(resolve=>{release=resolve;});
 await page.route("**/api/byok/verify",async route=>{await delayed;await route.fulfill({json:{valid:true,remaining_gems:5000}}).catch(()=>{});});
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_delayed");
 const requested=page.waitForRequest(r=>r.url().endsWith("/api/byok/verify"));
 await page.getByRole("button",{name:"Connect & animate"}).click();await requested;
 await page.keyboard.press("Escape");release();
 await expect(page.getByRole("dialog")).toHaveCount(0);
 await expect(animate).toBeFocused();
 expect(videos).toHaveLength(0);
 expect(await page.evaluate(()=>sessionStorage.getItem("mangaka-mage-key"))).toBeNull();
});
