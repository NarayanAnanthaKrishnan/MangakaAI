import {test,expect} from "@playwright/test";
test.skip(process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY!=="true","BYOK suite");
test("sample preview is keyless and connection defaults to tab storage",async({page})=>{
 const videos=[];page.on("request",r=>{if(r.method()==="POST"&&r.url().endsWith("/api/generations/anime"))videos.push(r);});
 await page.goto("/");
 await page.getByRole("button",{name:"Explore sample story"}).click();
 await expect(page.getByRole("heading",{name:"Midnight Train"})).toBeVisible();
 await expect(page.getByRole("dialog")).toHaveCount(0);
 await expect(page.getByAltText(/^Midnight Train:/)).toBeVisible();
 await expect(page.getByLabel("Midnight Train sample animation")).toHaveAttribute("controls", "");
 await expect(page.getByRole("heading",{name:"Meet the cast",exact:true})).toBeVisible();
 for(const name of ["Finish Manga (PDF)","Bring to life","Change this page"])
  await expect(page.getByRole("button",{name,exact:true})).toHaveCount(0);
 await page.getByRole("button",{name:"Close sample"}).click();
 await expect(page.getByLabel("Midnight Train sample animation")).toHaveCount(0);
 await page.getByRole("button",{name:"Connect key",exact:true}).click();
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_browser_test");
 await page.getByRole("button",{name:"Verify & Connect"}).click();
 await expect(page.getByRole("button",{name:"~5,000 Gems"})).toBeVisible();
 expect(videos).toHaveLength(0);
 expect(await page.evaluate(()=>sessionStorage.getItem("mangaka-mage-key"))).toBe("mage_sk_browser_test");
 expect(await page.evaluate(()=>localStorage.getItem("mangaka-mage-key"))).toBeNull();
 await page.getByRole("navigation",{name:"Studio navigation"}).getByRole("button",{name:/Gems|Mage connected/}).click();
 await page.getByRole("button",{name:"Disconnect / Forget key"}).click();
 expect(await page.evaluate(()=>sessionStorage.getItem("mangaka-mage-key"))).toBeNull();
});

test("upload prompts for a key; remembering persists and sends the key only to API requests",async({page})=>{
 await page.goto("/");
 await page.getByRole("button",{name:"Upload your own manga"}).click();
 await expect(page.getByRole("dialog",{name:"Connect Mage API Key"})).toBeVisible();
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_remember_test");
 await page.getByLabel("Remember key in this browser").check();
 const verified=page.waitForRequest(r=>r.url().endsWith("/api/byok/verify"));
 await page.getByRole("button",{name:"Verify & Connect"}).click();
 expect((await verified).headers()["x-mage-api-key"]).toBe("mage_sk_remember_test");
 await expect(page.getByRole("navigation",{name:"Studio navigation"}).getByRole("button",{name:/Gems|Mage connected/})).toBeVisible();
 expect(await page.evaluate(()=>localStorage.getItem("mangaka-mage-key"))).toBe("mage_sk_remember_test");
 expect(await page.evaluate(()=>sessionStorage.getItem("mangaka-mage-key"))).toBeNull();
 const models=page.waitForRequest(r=>r.url().endsWith("/api/models"));
 await page.reload();
 expect((await models).headers()["x-mage-api-key"]).toBe("mage_sk_remember_test");
 await page.getByRole("navigation",{name:"Studio navigation"}).getByRole("button",{name:/Gems|Mage connected/}).click();
 await page.getByRole("button",{name:"Disconnect / Forget key"}).click();
 expect(await page.evaluate(()=>localStorage.getItem("mangaka-mage-key"))).toBeNull();
});


test("wrong key pauses tracking until reconnection",async({page})=>{
 await page.goto("/");
 await page.getByRole("button",{name:"Connect key",exact:true}).click();
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_first_key");
 await page.getByRole("button",{name:"Verify & Connect"}).click();
 let polls=0;
 const pattern="**/api/generations/*";
 await page.route(pattern,async route=>{
  if(route.request().method()!=="GET"||route.request().url().endsWith("/active"))return route.continue();
  polls++;
  await route.fulfill({status:409,json:{detail:{code:"mage_key_mismatch",message:"Reconnect the original Mage key."}}});
 });
 await page.getByLabel("What story do you want to create?").fill("A train in the mist");
 await page.locator("form.composer").getByRole("button",{name:"Create manga"}).click();
 await expect(page.getByText("This creation needs the Mage key originally used. Your story is saved.")).toBeVisible();
 const stopped=polls;
 await page.waitForTimeout(3500);
 expect(polls).toBe(stopped);
 await page.unroute(pattern);
 await page.getByRole("button",{name:"Reconnect original key"}).click();
 await page.getByLabel("API key",{exact:true}).fill("mage_sk_first_key");
 await page.getByRole("button",{name:"Verify & Connect"}).click();
 await expect(page.getByRole("button",{name:/^Bring to life/})).toBeEnabled({timeout:15000});
});

// These journeys use isolated mock services; dedicated spending tests cover cancellation.
test.beforeEach(async({page})=>{page.on("dialog",dialog=>dialog.accept());});
