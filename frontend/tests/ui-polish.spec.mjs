import {test,expect} from "@playwright/test";

test("verification iframe supports keyboard entry, exit and delayed insertion",async({page})=>{
 test.skip(process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY!=="true");
 await page.route("**/api/trial",route=>route.fulfill({json:{enabled:true,challenge_required:true,site_key:"mock",available:{manga:true,anime:true},states:{manga:"available",anime:"available"}}}));
 await page.route("https://verification.invalid/widget",route=>route.fulfill({contentType:"text/html",body:'<input aria-label="Mock verification"><button>Continue</button>'}));
 await page.addInitScript(()=>{
  window.turnstile={render(element){window.mountVerification=()=>{const frame=document.createElement("iframe");frame.title="Mock verification widget";frame.src="https://verification.invalid/widget";element.append(frame);};return "mock";},remove(){}};
 });
 await page.goto("/");
 await expect(page.getByText("Your first story, on us")).toBeVisible();
 const trigger=page.getByRole("button",{name:"My stories"});
 await trigger.focus();
 const overflow=await page.evaluate(()=>document.body.style.overflow);
 await page.evaluate(()=>window.dispatchEvent(new CustomEvent("trial-challenge",{detail:{resolve(){window.challengeResult="resolved";},reject(){window.challengeResult="cancelled";}}})));
 const dialog=page.getByRole("dialog",{name:"Verify free trial"});
 const close=dialog.getByRole("button",{name:"Close",exact:true});
 await expect(close).toBeFocused();
 await page.keyboard.press("Tab");
 await expect(close).toBeFocused();
 await page.evaluate(()=>window.mountVerification());
 const frame=page.frameLocator('iframe[title="Mock verification widget"]');
 await expect(frame.getByRole("textbox",{name:"Mock verification"})).toBeVisible();
 await page.keyboard.press("Shift+Tab");
 await expect(frame.getByRole("button",{name:"Continue"})).toBeFocused();
 await page.keyboard.press("Shift+Tab");
 await expect(frame.getByRole("textbox")).toBeFocused();
 // Leaving the frame backwards must wrap inside the modal, not to the header.
 await page.keyboard.press("Shift+Tab");
 await expect(close).toBeFocused();
 await page.keyboard.press("Shift+Tab");
 await expect(frame.getByRole("button",{name:"Continue"})).toBeFocused();
 await page.keyboard.press("Tab");
 await expect(close).toBeFocused();
 // Forward wrapping must enter the frame rather than cycling on Close.
 await page.keyboard.press("Tab");
 await expect.poll(()=>page.evaluate(()=>document.activeElement?.tagName)).toBe("IFRAME");
 await close.focus();
 await page.keyboard.press("Escape");
 await expect(dialog).toHaveCount(0);
 expect(await page.evaluate(()=>window.challengeResult)).toBe("cancelled");
 await expect(trigger).toBeFocused();
 expect(await page.evaluate(()=>document.body.style.overflow)).toBe(overflow);
});
test("library retries failures and refreshes on reopen",async({page})=>{
 let fail=true;
 await page.route("**/api/projects",route=>route.request().method()==="GET"?route.fulfill({status:fail?503:200,json:fail?{detail:"Try again"}:{projects:[{id:"saved-story",title:"Earlier adventure",created_at:"2026-01-01T00:00:00Z",thumbnail_url:null}]}}):route.continue());
 await page.goto("/");
 await page.getByRole("button",{name:"My stories"}).click();
 const library=page.getByRole("dialog",{name:"My stories"});
 await expect(library.getByRole("alert")).toContainText("Could not load");
 fail=false;
 await library.getByRole("button",{name:"Retry",exact:true}).click();
 await expect(library.getByRole("button",{name:/Earlier adventure/})).toBeVisible();
 await page.keyboard.press("Escape");
 await expect(library).toHaveCount(0);
 await expect(page.getByRole("button",{name:"My stories"})).toBeFocused();
 await page.getByRole("button",{name:"My stories"}).click();
 await expect(library.getByRole("button",{name:/Earlier adventure/})).toBeVisible();
});
test("key drawer remains usable on mobile in both themes",async({page})=>{
 test.skip(process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY!=="true");
 await page.setViewportSize({width:360,height:780});
 await page.goto("/");
 for(const theme of ["light","dark"]){
 await page.emulateMedia({colorScheme:theme});
 await page.getByRole("button",{name:"Connect key",exact:true}).click();
 const dialog=page.getByRole("dialog",{name:"Connect Mage API Key"});
 await dialog.getByLabel("API key",{exact:true}).fill("mage_sk_ui_test");
 await dialog.getByRole("button",{name:"Show",exact:true}).click();
 await expect(dialog.getByLabel("API key",{exact:true})).toHaveAttribute("type","text");
 expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
 await page.keyboard.press("Escape");
 await expect(dialog).toHaveCount(0);
 }
});
test("trial cards describe each server status",async({page})=>{
 test.skip(process.env.NEXT_PUBLIC_REQUIRE_USER_API_KEY!=="true");
 let status="available";
 await page.route("**/api/trial",route=>route.fulfill({json:{enabled:true,challenge_required:false,site_key:"",available:{manga:status==="available",anime:false},states:{manga:status,anime:"used"}}}));
 for(const [value,label] of [["available","Available"],["running","In progress"],["used","Used"],["unavailable","Temporarily unavailable"]]){
 status=value;
 await page.goto("/");
 await expect(page.locator(".trial-item").filter({hasText:"Free manga"}).getByText(label,{exact:true})).toBeVisible();
 }
});
