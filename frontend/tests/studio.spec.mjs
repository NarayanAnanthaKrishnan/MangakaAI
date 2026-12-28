import { test, expect } from "@playwright/test";
import { resolve } from "node:path";

test("balance requests follow the frontend visibility flag", async ({ page }) => {
  const enabled = process.env.NEXT_PUBLIC_SHOW_GEM_BALANCE === "true";
  const requests = [];
  page.on("request", request => { if (request.url().endsWith("/api/balance")) requests.push(request); });
  const balanceResponse = enabled ? page.waitForResponse(response => response.url().endsWith("/api/balance")) : null;
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Upload your own manga" })).toBeEnabled();
  if (enabled) {
    const response = await balanceResponse;
    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual({ remaining_gems: null });
    expect(requests.length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Choose models" }).click();
    await expect(page.locator(".balance-note")).toHaveText("Shared demo balance");
  } else {
    expect(requests).toHaveLength(0);
    await page.getByRole("button", { name: "Choose models" }).click();
    await expect(page.locator(".balance-note")).toHaveCount(0);
    await expect(page.getByText(/Shared demo balance|Gems left/)).toHaveCount(0);
  }
});

test("studio pages and API responses include baseline security headers", async ({ page }) => {
  const pageResponse = await page.goto("/");
  expect(pageResponse).not.toBeNull();
  expect(pageResponse.headers()["x-content-type-options"]).toBe("nosniff");
  expect(pageResponse.headers()["referrer-policy"]).toBe("strict-origin-when-cross-origin");
  expect(pageResponse.headers()["x-frame-options"]).toBe("DENY");
  const health = await page.request.get("/api/health");
  expect(health.status()).toBe(200);
  expect(health.headers()["x-content-type-options"]).toBe("nosniff");
  expect(health.headers()["referrer-policy"]).toBe("strict-origin-when-cross-origin");
  expect(health.headers()["x-frame-options"]).toBe("DENY");
});

test("manga picker accepts PDF while reference and Cast stay PNG or JPG", async ({ page }) => {
  await openStudio(page);
  let signed = 0;
  await page.route("**/api/uploads/sign", route => { signed++; return route.continue(); });
  const pageInputs = page.locator('.shell > input[type="file"]');
  await expect(pageInputs).toHaveCount(2);
  await expect(pageInputs.nth(0)).toHaveAttribute("accept", "image/jpeg,image/png");
  await expect(pageInputs.nth(1)).toHaveAttribute("accept", "image/jpeg,image/png,application/pdf,.pdf");
  const webp = { name: "sample.webp", mimeType: "image/webp", buffer: Buffer.from("RIFF0000WEBPVP8 ", "ascii") };
  await pageInputs.nth(1).setInputFiles(webp);
  await expect(page.locator(".upload-inline-error")).toContainText("PNG or JPG");
  expect(signed).toBe(0);
  await page.getByRole("button", { name: /Character/ }).click();
  const dialog = page.getByRole("dialog", { name: "Add character" });
  const portrait = dialog.getByLabel("Upload character portrait");
  await expect(portrait).toHaveAttribute("accept", "image/jpeg,image/png");
  await portrait.setInputFiles(webp);
  await expect(dialog.getByRole("alert")).toContainText("PNG or JPG");
  expect(signed).toBe(0);
});

async function openStudio(page) {
  await page.goto("/");
  await expect(page.getByRole("button",{name:"Upload your own manga"})).toBeEnabled();
}

test("the finished showcase plays its bundled anime", async ({page}) => {
  await openStudio(page);
  await page.getByRole("button", {name:"Explore sample story"}).click();
  const sample=page.getByRole("region", {name:"Midnight Train"});
  const manga=sample.getByRole("img");
  await expect.poll(()=>manga.evaluate(element=>element.naturalWidth)).toBeGreaterThan(0);
  const animation=sample.getByLabel("Midnight Train sample animation");
  await animation.evaluate(element=>{element.muted=true;return element.play();});
  await expect.poll(()=>animation.evaluate(element=>element.currentTime)).toBeGreaterThan(0);
  expect(await animation.evaluate(element=>element.duration)).toBeGreaterThan(11);
  await animation.evaluate(element=>element.pause());
  for(const width of [1280,390]){
    await page.setViewportSize({width,height:900});
    await sample.scrollIntoViewIfNeeded();
    const bounds=await sample.locator(".story-showcase-media").evaluate(element=>Array.from(element.children).map(child=>{const r=child.getBoundingClientRect();return {x:r.x,y:r.y};}));
    expect(width===1280?bounds[0].x<bounds[1].x:bounds[0].y<bounds[1].y).toBe(true);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width);
    await page.screenshot({path:`../testing/midnight-train-${width}.png`});
  }
  await sample.getByRole("button",{name:"Close sample"}).click();
  await expect(animation).toHaveCount(0);
  const video=page.getByLabel("Midnight Train anime preview");
  await expect(video).toBeVisible();
  await video.evaluate(element=>{element.muted=true;return element.play();});
  await expect.poll(()=>video.evaluate(element=>element.currentTime)).toBeGreaterThan(0);
});

test("why try features alternate, stack and open the existing composer controls", async ({page}) => {
  await page.setViewportSize({width:1280,height:900});
  await page.addInitScript(()=>localStorage.setItem("mangaka-theme","light"));
  await openStudio(page);
  const section=page.getByRole("region",{name:"Why Try Mangaka AI"});
  const rows=section.getByRole("article");
  await expect(rows).toHaveCount(4);
  for(let index=0;index<4;index++){
    const [copy,visual]=await rows.nth(index).evaluate(row=>Array.from(row.children).map(child=>child.getBoundingClientRect().left));
    expect(index%2===0?copy<visual:copy>visual).toBe(true);
  }
  const frame=rows.first().locator(".feature-frame");
  const light=await frame.evaluate(el=>getComputedStyle(el).backgroundColor);
  await page.getByLabel("Appearance",{exact:true}).click();
  await page.getByRole("button",{name:"Dark",exact:true}).click();
  await expect.poll(()=>frame.evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe(light);
  await page.setViewportSize({width:390,height:844});
  for(let index=0;index<4;index++){
    const [copy,visual]=await rows.nth(index).evaluate(row=>Array.from(row.children).map(child=>child.getBoundingClientRect().top));
    expect(copy).toBeLessThan(visual);
  }
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  const prompt=page.getByLabel("What story do you want to create?");
  await prompt.fill("A saved draft");
  await section.getByRole("button",{name:"Pitch a Scene"}).click();
  await expect(prompt).toBeFocused();
  await section.getByRole("button",{name:"Try a Quick Prompt"}).click();
  await expect(prompt).toBeFocused();
  await expect(prompt).toHaveValue("A saved draft");
  await expect(page.getByRole("button",{name:"Upload your own manga"})).toBeEnabled();
  for(const [label,index] of [["Add a Reference",0],["Upload Your Manga",1]]){
    const chooser=page.waitForEvent("filechooser");
    await section.getByRole("button",{name:label,exact:true}).click();
    const input=(await chooser).element();
    expect(await input.evaluate(el=>Array.from(document.querySelectorAll('input[type="file"]')).indexOf(el))).toBe(index);
  }
});

test("genre slideshow advances automatically and respects playback and motion preferences", async ({page}) => {
  await openStudio(page);
  const section=page.getByRole("region",{name:"Every Genre in Between"});
  await section.locator(".genre-track").scrollIntoViewIfNeeded();
  const first=section.getByRole("tab",{name:"Photo to manga"});
  const second=section.getByRole("tab",{name:"Shonen battle"});
  await expect(first).toHaveAttribute("aria-selected","true");
  await expect(second).toHaveAttribute("aria-selected","true",{timeout:6500});
  await section.getByRole("button",{name:"Pause slideshow"}).click();
  await page.waitForTimeout(5000);
  await expect(second).toHaveAttribute("aria-selected","true");
  await section.getByRole("button",{name:"Play slideshow"}).click();
  await expect(section.getByRole("tab",{name:"Shojo romance"})).toHaveAttribute("aria-selected","true",{timeout:6500});
  await page.emulateMedia({reducedMotion:"reduce"});
  await expect(section.getByRole("button",{name:"Pause slideshow"})).toHaveCount(0);
  await page.waitForTimeout(5000);
  await expect(section.getByRole("tab",{name:"Shojo romance"})).toHaveAttribute("aria-selected","true");
});

test("genre showcase navigates, copies and applies prompts on desktop and mobile", async ({page,context}) => {
  await context.grantPermissions(["clipboard-read","clipboard-write"]);
  await page.setViewportSize({width:1280,height:900});
  await page.addInitScript(()=>localStorage.setItem("mangaka-theme","light"));
  await openStudio(page);
  const section=page.getByRole("region",{name:"Every Genre in Between"});
  const tabs=section.getByRole("tab");
  await expect(tabs).toHaveCount(5);
  await section.getByRole("tab",{name:"Shonen battle"}).click();
  await expect(section.getByRole("tab",{name:"Shonen battle"})).toHaveAttribute("aria-selected","true");
  await expect.poll(()=>section.locator(".genre-slide[data-active=true]").evaluate(el=>{
    const outer=el.parentElement.getBoundingClientRect(),inner=el.getBoundingClientRect();
    return Math.abs(inner.left+inner.width/2-outer.left-outer.width/2);
  })).toBeLessThan(3);
  await section.getByRole("button",{name:"Show more"}).click();
  await expect(section.getByRole("button",{name:"Show less"})).toBeVisible();
  await section.getByRole("button",{name:"Copy prompt"}).click();
  await expect(section.getByRole("button",{name:"Copied"})).toBeVisible();
  await expect.poll(()=>page.evaluate(()=>navigator.clipboard.readText())).toContain("Shonen manga page: a white-haired hero");
  await expect(section.getByRole("button",{name:"Copy prompt"})).toBeVisible({timeout:4000});
  const light=await tabs.first().evaluate(el=>getComputedStyle(el).backgroundColor);
  await page.getByLabel("Appearance",{exact:true}).click();
  await page.getByRole("button",{name:"Dark",exact:true}).click();
  await expect.poll(()=>tabs.first().evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe(light);
  await page.setViewportSize({width:390,height:844});
  await section.getByRole("tab",{name:"Horror"}).click();
  await expect(section.getByRole("tab",{name:"Horror"})).toHaveAttribute("aria-selected","true");
  await expect.poll(()=>section.locator(".genre-slide[data-active=true]").evaluate(el=>{
    const outer=el.parentElement.getBoundingClientRect(),inner=el.getBoundingClientRect();
    return Math.abs(inner.left+inner.width/2-outer.left-outer.width/2);
  })).toBeLessThan(3);
  await section.getByRole("button",{name:"Next genre"}).click();
  await expect(section.getByRole("tab",{name:"Mecha"})).toHaveAttribute("aria-selected","true");
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  await section.getByRole("button",{name:"Try this prompt"}).click();
  const prompt=page.getByLabel("What story do you want to create?");
  await expect(prompt).toBeFocused();
  await expect(prompt).toHaveValue("Mecha manga splash page: a battle-scarred giant robot kneels in a ruined coastal city at dawn with its pilot standing on its palm, cockpit close-up below.");
  await expect(page.getByRole("button",{name:"Shonen action",exact:true})).toHaveAttribute("aria-pressed","true");
});

test("welcome steps respond to theme and layout and return focus to the composer", async ({page}) => {
  await page.setViewportSize({width:1280,height:900});
  await page.addInitScript(()=>localStorage.setItem("mangaka-theme","light"));
  await openStudio(page);
  const section=page.getByRole("region",{name:"How Your Story Comes to Life"});
  const intro=section.getByRole("heading",{level:2}).locator("..");
  const cards=section.getByRole("listitem");
  await expect(cards).toHaveCount(4);
  await expect(intro).toHaveCSS("position","sticky");
  const lightBackground=await cards.first().evaluate(el=>getComputedStyle(el).backgroundColor);
  await page.getByLabel("Appearance",{exact:true}).click();
  await page.getByRole("button",{name:"Dark",exact:true}).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await expect.poll(()=>cards.first().evaluate(el=>getComputedStyle(el).backgroundColor)).not.toBe(lightBackground);
  await page.setViewportSize({width:390,height:844});
  await expect(intro).toHaveCSS("position","relative");
  await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth)).toBe(390);
  const prompt=page.getByLabel("What story do you want to create?");
  await prompt.fill("My draft story");
  await section.getByRole("button",{name:"Start Your Story"}).click();
  await expect(prompt).toBeFocused();
  await expect(prompt).toHaveValue("My draft story");
});

test("create, animate, refine and restore a story", async ({page}) => {
  await openStudio(page);
  await page.getByLabel("What story do you want to create?").fill("A cat watching rain");
  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();
  await page.reload();
  await expect(page.getByLabel("Anime preview")).toBeVisible({timeout:25000});
  await page.getByRole("button",{name:/^Change this page/}).first().click();
  await page.getByLabel("What would you like to change?").fill("More rain");
  await page.locator("form.composer").getByRole("button",{name:"Change this page"}).click();
  await expect(page.getByRole("button",{name:"Previous manga version"})).toBeEnabled({timeout:15000});
  await expect(page.locator(".preview-manga").getByText("More",{exact:true})).toHaveCount(0);
  await page.getByRole("button",{name:"Previous manga version"}).click();
  await expect(page.locator(".preview-manga").getByText("More",{exact:true})).toHaveCount(0);
  await expect(page.locator(".preview-manga").getByRole("button",{name:"Change this page"})).toHaveCount(1);
  await expect(page.locator(".preview-anime .preview-actions").getByRole("button",{name:"Change this page"})).toHaveCount(0);
  await page.locator(".conversation").getByRole("button",{name:"Rewrite the story"}).click();
  await expect(page.locator("#story-prompt")).toHaveValue("A cat watching rain");
});

test("welcome upload shows its size limit on hover and focus", async ({page}) => {
  await openStudio(page);
  let signed = 0;
  await page.route("**/api/uploads/sign", route => { signed++; return route.continue(); });
  const upload = page.getByRole("button",{name:"Upload your own manga"});
  await expect(upload).toHaveAttribute("aria-describedby");
  await upload.hover();
  await expect(page.getByRole("tooltip")).toContainText("Images up to 100 MB");
  await page.mouse.move(0, 0);
  await expect(page.getByRole("tooltip")).toHaveCount(0);
  await upload.focus();
  await expect(page.getByRole("tooltip")).toContainText("PDF up to 50 MB / 10 pages");
  await page.evaluate(() => {
    const chunk = new Blob([new Uint8Array(1024 * 1024)]);
    const file = new File(Array(101).fill(chunk), "large.png", { type: "image/png" });
    const transfer = new DataTransfer();
    transfer.items.add(file);
    const input = document.querySelectorAll('input[type="file"]')[1];
    input.files = transfer.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await expect(page.locator(".upload-inline-error")).toContainText("up to 100 MB");
  expect(signed).toBe(0);
});

test("restore an attached reference before submitting", async ({page}) => {
  await openStudio(page);
  await page.getByLabel("What story do you want to create?").fill("My saved draft");
  await page.locator('input[type="file"]').first().setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByAltText("Attached reference")).toBeVisible({timeout:15000});
  await page.reload();
  await expect(page.getByAltText("Attached reference")).toBeVisible({timeout:15000});
  await expect(page.getByLabel("What story do you want to create?")).toHaveValue("My saved draft");
});

test("upload a manga and cancel an active animation", async ({page}) => {
  await openStudio(page);
  await page.locator('input[type="file"]').nth(1).setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();

  await page.getByRole("button",{name:"Stop creation"}).click();
  await expect(page.getByText("Creation stopped")).toBeVisible();
});

test("custom mode and mobile layout", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await openStudio(page);
  await page.getByRole("button",{name:"Choose models"}).click();
  await expect(page.getByLabel("Image model")).toBeVisible({timeout:10000});
  await expect(page.getByLabel("Video model")).toBeVisible();
  await page.getByRole("button",{name:"Return to Auto"}).click();
  await expect(page.getByLabel("Image model")).not.toBeVisible();
});

test("save a story character, refresh cast selection, and generate another version", async ({page}) => {
  await openStudio(page);
  await page.getByLabel("What story do you want to create?").fill("A cat watching rain");
  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Save to Cast"})).toBeVisible({timeout:15000});
  await page.getByRole("button",{name:"Save to Cast"}).click();
  await page.getByLabel("Name", {exact:true}).fill("Akira");
  await page.getByLabel("What makes them recognizable?").fill("The cat by the window");
  await page.getByRole("dialog",{name:"Add character"}).getByRole("button",{name:"Save character"}).click();
  const chip=page.getByRole("button",{name:"Include Akira"});
  await expect(chip).toHaveAttribute("aria-pressed","true");
  await chip.click();
  await page.reload();
  await expect(chip).toHaveAttribute("aria-pressed","false");
  await chip.click();
  await page.getByRole("button",{name:"Bring to life"}).click();
  await expect(page.getByLabel("Anime preview")).toBeVisible({timeout:25000});
});

test("browser storage failure falls back to the owned upload endpoint", async ({page})=>{
  await page.route("**/api/uploads/sign",async route=>{
    const response=await route.fetch();
    const ticket=await response.json();
    await route.fulfill({response,json:{...ticket,upload_url:"https://storage.googleapis.com/test-blocked/image.png"}});
  });
  await page.route("https://storage.googleapis.com/test-blocked/**",route=>route.abort());
  await openStudio(page);
  await page.locator('input[type="file"]').nth(1).setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await expect(page.getByAltText("Created manga page")).toBeVisible();
});


test("create a cast before the first manga and restore the draft", async ({page}) => {
  await openStudio(page);
  await page.getByRole("button",{name:/Character/}).click();
  await page.getByRole("button",{name:"Close character drawer"}).click();
  await expect(page).not.toHaveURL(/story=/);
  await page.getByRole("button",{name:/Character/}).click();
  await page.getByLabel("Name",{exact:true}).fill("Hana");
  await page.getByLabel("Upload character portrait").setInputFiles(resolve("../backend/media/mock.png"));
  await page.getByRole("dialog",{name:"Add character"}).getByRole("button",{name:"Save character"}).click();
  const chip=page.getByRole("button",{name:"Include Hana"});
  await expect(chip).toHaveAttribute("aria-pressed","true");
  await expect(page).toHaveURL(/story=/);
  const url=page.url();
  await page.getByLabel("What story do you want to create?").fill("Hana explores a shrine");
  await page.reload();
  await expect(chip).toHaveAttribute("aria-pressed","true");
  await expect(page.getByLabel("What story do you want to create?")).toHaveValue("Hana explores a shrine");
  const submission=page.waitForRequest(r=>r.url().endsWith("/api/generations/manga")&&r.method()==="POST");
  await page.getByRole("button",{name:"Create manga"}).click();
  expect((await submission).postDataJSON().character_ids).toHaveLength(1);
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await expect(page).toHaveURL(url);
  await expect(page.getByRole("heading",{name:"Hana explores a shrine"})).toBeVisible();
});

test("appearance follows the system, persists, and preserves the story composer", async ({page}) => {
  await page.emulateMedia({colorScheme:"dark", reducedMotion:"reduce"});
  const hydrationErrors=[];
  page.on("console", message=>{
    if(message.type()==="error"&&/hydrat|server rendered/i.test(message.text())) hydrationErrors.push(message.text());
  });
  await openStudio(page);
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  const prompt=page.getByLabel("What story do you want to create?");
  await prompt.fill("A rainy evening in the city");
  await page.getByLabel("Appearance",{exact:true}).click();
  await page.getByRole("button",{name:"Light",exact:true}).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  await expect(prompt).toHaveValue("A rainy evening in the city");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  await expect(prompt).toHaveValue("A rainy evening in the city");
  await page.getByLabel("Appearance",{exact:true}).click();
  await page.getByRole("button",{name:"System",exact:true}).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme","dark");
  await page.emulateMedia({colorScheme:"light", reducedMotion:"reduce"});
  await expect(page.locator("html")).toHaveAttribute("data-theme","light");
  expect(hydrationErrors).toEqual([]);
});

test("cinematic visuals respect reduced motion and a small viewport", async ({page}) => {
  await page.setViewportSize({width:360,height:800});
  await page.emulateMedia({colorScheme:"dark", reducedMotion:"reduce"});
  await openStudio(page);
  await expect(page.locator(".floating-manga").first()).not.toBeVisible();
  await expect(page.locator(".hero")).toHaveCSS("animation-name","none");
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  await page.getByRole("button",{name:"Choose models"}).click();
  await expect(page.getByRole("dialog",{name:"Choose models"})).toBeVisible();
  await page.getByRole("button",{name:"Return to Auto"}).click();
  await page.getByRole("button",{name:/Character/}).click();
  await expect(page.getByRole("dialog",{name:"Add character"})).toBeVisible();
  await page.getByRole("button",{name:"Close character drawer"}).click();
  await expect(page.getByRole("button",{name:"Create manga"})).toBeVisible();
});

test("a description-only character is active for the first manga after refresh", async ({page}) => {
  await openStudio(page);
  await page.getByRole("button",{name:/Character/}).click();
  const drawer=page.getByRole("dialog",{name:"Add character"});
  await drawer.getByLabel("Name",{exact:true}).fill("Akira");
  const save=drawer.getByRole("button",{name:"Save character"});
  await expect(save).toBeDisabled();
  await drawer.getByLabel("What makes them recognizable?").fill("Dark cloak and red scarf");
  await expect(save).toBeEnabled();
  await save.click();
  const chip=page.getByRole("button",{name:"Include Akira"});
  await expect(chip).toHaveAttribute("aria-pressed","true");
  await expect(chip).toContainText("Description");
  await chip.click();
  await expect(chip).toHaveAttribute("aria-pressed","false");
  await chip.click();
  await page.reload();
  await expect(chip).toHaveAttribute("aria-pressed","true");
  await page.getByLabel("What story do you want to create?").fill("Akira visits a shrine");
  const result=page.waitForResponse(r=>r.url().endsWith("/api/generations/manga")&&r.request().method()==="POST");
  await page.getByRole("button",{name:"Create manga"}).click();
  const job=await (await result).json();
  expect(job.characters_used).toEqual([{id:expect.any(String),name:"Akira",description:"Dark cloak and red scarf",portrait_used:false}]);
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
});


test("Auto formats persist and Custom offers live-compatible models", async ({page}) => {
  await page.setViewportSize({width:1280,height:900});
  await openStudio(page);
  await page.getByLabel("Page format").selectOption("9:16");
  const footer = page.locator(".hero .composer-footer");
  const submit = await footer.getByRole("button",{name:"Create manga"}).boundingBox();
  const mode = await footer.getByRole("group",{name:"Creation mode"}).boundingBox();
  expect(Math.abs(submit.y+submit.height/2-mode.y-mode.height/2)).toBeLessThan(5);
  expect(submit.x).toBeGreaterThan(mode.x+mode.width);
  await page.reload();
  await expect(page.getByLabel("Page format")).toHaveValue("9:16");
  await page.getByRole("button",{name:"Choose models"}).click();
  await expect(page.getByLabel("Image model").locator("option")).toHaveCount(8);
  await expect(page.getByLabel("Video model").locator("option")).toHaveCount(10);
  await expect(page.getByLabel("Video model")).toHaveValue("lemon/lemon-2");
  await page.getByLabel("Video resolution").selectOption("1080p");
  await page.getByRole("button",{name:"Return to Auto"}).click();
  await page.getByLabel("What story do you want to create?").fill("A cat in rain");
  const imageRequest=page.waitForRequest(r=>r.url().endsWith("/api/generations/manga")&&r.method()==="POST");
  await page.getByRole("button",{name:"Create manga"}).click();
  expect((await imageRequest).postDataJSON().model_params.aspect_ratio).toBe("9:16");
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByLabel("Video format").selectOption("9:16");
  const videoRequest=page.waitForRequest(r=>r.url().endsWith("/api/generations/anime")&&r.method()==="POST");
  await page.getByRole("button",{name:"Bring to life"}).click();
  expect((await videoRequest).postDataJSON().model_params.aspect_ratio).toBe("9:16");
});

test("startup, estimates, history and responsive preview bounds", async ({page}) => {
  test.setTimeout(90000);
  await page.route("**/api/balance", route=>route.fulfill({json:{remaining_gems:4321}}));
  let release;
  const gate=new Promise(resolve=>{release=resolve;});
  await page.route("**/api/health",async route=>{await gate;await route.continue();});
  await page.goto("/",{waitUntil:"domcontentloaded"});
  await expect(page.getByRole("status",{name:""}).filter({hasText:"Loading your studio"})).toBeVisible();
  release();
  await page.getByRole("button",{name:"My stories"}).click();
  await expect(page.getByText("Stories you make will live here")).toBeVisible();
  await page.getByLabel("Close stories").click();
  await expect(page.getByRole("button",{name:"Create manga"})).toHaveAttribute("aria-description","Est. ~76 Gems");
  await page.getByLabel("What story do you want to create?").fill("Two lanterns at dusk");
  await page.getByRole("button",{name:"Create manga"}).hover();
  await expect(page.getByRole("tooltip")).toContainText("~76 Gems");
  await page.getByRole("button",{name:"Create manga"}).focus();
  await expect(page.getByRole("tooltip")).toBeVisible();

  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();
  await expect(page.getByLabel("Anime preview")).toBeVisible({timeout:25000});
  await page.getByRole("button",{name:"Choose models"}).click();
  if(process.env.NEXT_PUBLIC_SHOW_GEM_BALANCE==="true") await expect(page.getByText("4,321 Gems left")).toBeVisible();
  else await expect(page.getByText("4,321 Gems left")).toHaveCount(0);
  await expect(page.getByText("default configuration")).toHaveCount(0);
  await expect(page.getByLabel("Video duration")).toHaveValue("10");
  for (const ratio of ["16:9","1:1","3:4","9:16"]) {
    await page.getByLabel("Image aspect ratio").selectOption(ratio);
    await page.getByLabel("Video aspect ratio").selectOption(ratio);
  }
  await page.getByLabel("Image resolution").selectOption("2K");
  await page.getByLabel("Video resolution").selectOption("720p");
  await page.getByLabel("Audio",{exact:true}).check();
  const videoEstimate=page.locator(".model-section").last().locator(".drawer-estimate");
  await expect(videoEstimate).toContainText("~2,226 Gems");
  await page.getByLabel("Video duration").selectOption("5");
  await expect(videoEstimate).toContainText("~1,113 Gems");
  await page.getByLabel("Video resolution").selectOption("1080p");
  await expect(videoEstimate).toContainText("Estimate unavailable");
  await page.getByLabel("Video model").selectOption("melon/melon-pro");
  await page.getByLabel("Video resolution").selectOption("720p");
  await expect(videoEstimate).toContainText("~1,050 Gems");
  await page.getByLabel("Video model").selectOption("lemon/lemon-2");
  await page.getByLabel("Video resolution").selectOption("720p");
  await page.getByLabel("Audio",{exact:true}).check();
  await page.getByRole("button",{name:"Done",exact:true}).click();
  await expect(page.locator(".preview-anime .preview-actions").getByRole("button",{name:"Change this page"})).toHaveCount(0);
  await expect(page.locator(".preview-anime .preview-actions").getByRole("button",{name:"Same story, new drawing"})).toHaveCount(0);
  await expect(page.locator(".preview-anime .preview-actions").getByRole("button",{name:"Rewrite the story"})).toHaveCount(0);
  for (const button of await page.locator(".preview-manga .preview-actions button[aria-description]").all()) {
    await expect(button).toHaveAttribute("aria-description",/~[\d,]+ Gems|Estimate unavailable/);
  }
  await expect(page.locator(".preview-manga .gem-estimate-anchor > .primary.full")).toHaveAttribute("aria-description","Est. ~2,226 Gems");
  // Supply actual portrait, square and landscape media to the mounted viewers.
  for (const [w,h] of [[16,9],[1,1],[3,4],[9,16]]) {
    await page.evaluate(async ([w,h])=>{
      const canvas=document.createElement("canvas");
      canvas.width=w*40;canvas.height=h*40;
      const ctx=canvas.getContext("2d");
      const video=document.querySelector(".media-frame video");
      const image=document.querySelector(".media-frame img");
      video.srcObject?.getTracks().forEach(track=>track.stop());
      video.srcObject=canvas.captureStream(10);
      video.muted=true;
      ctx.fillRect(0,0,canvas.width,canvas.height);
      await video.play();
      image.src=canvas.toDataURL();
      await image.decode();
    },[w,h]);
    await expect.poll(()=>page.locator(".media-frame video").evaluate(v=>v.videoWidth/v.videoHeight)).toBeCloseTo(w/h);
    for (const media of await page.locator(".media-frame img,.media-frame video").all()) {
      const bounds=await media.evaluate(el=>{
        const frame=el.closest(".media-frame").getBoundingClientRect(), box=el.getBoundingClientRect();
        return {fit:getComputedStyle(el).objectFit,width:box.width,height:box.height,frameWidth:frame.width,frameHeight:frame.height};
      });
      expect(bounds.fit).toBe("contain");
      expect(bounds.width).toBeLessThanOrEqual(bounds.frameWidth+1);
      expect(bounds.height).toBeLessThanOrEqual(bounds.frameHeight+1);
    }
  }
  await page.getByRole("button",{name:/^Change this page/}).first().click();
  await page.getByLabel("What would you like to change?").fill("More rain");
  await expect(page.locator(".conversation .composer-submit")).toHaveAttribute("aria-description",/~[\d,]+ Gems|Estimate unavailable/);
  for (const width of [390,1200,1280,1366,1440]) {
    await page.setViewportSize({width,height:850});
    const footer=page.locator(".conversation .composer-footer");
    const action=await footer.locator(".composer-action").boundingBox();
    const composer=await page.locator(".conversation .composer").boundingBox();
    expect(action.x+action.width).toBeLessThanOrEqual(composer.x+composer.width+1);
    expect(action.x+action.width).toBeGreaterThan(composer.x+composer.width-30);
    for (const theme of ["light","dark"]) {
      await page.emulateMedia({colorScheme:theme});
      for (const node of await page.locator(".preview-card,.composer-submit,.version-nav,.media-frame video,.media-frame img").all()) {
        const box=await node.boundingBox();
        expect(box.x).toBeGreaterThanOrEqual(-1);
        expect(box.x+box.width).toBeLessThanOrEqual(width+1);
      }
    }
  }
  await page.getByRole("button",{name:"New story"}).click();
  await expect(page.getByText("Your anime is ready!")).toHaveCount(0);
  await page.getByRole("button",{name:"My stories"}).click();
  await expect(page.locator(".story-row img")).toBeVisible();
});

test("switching stories while a completion poll is in flight keeps the destination quiet",async ({page})=>{
  await openStudio(page);
  let finishPoll;
  let pollStarted;
  const held=new Promise(resolve=>{finishPoll=resolve;});
  const started=new Promise(resolve=>{pollStarted=resolve;});
  await page.route("**/api/generations/*",async route=>{
    if(route.request().method()!=="GET"||route.request().url().endsWith("/active"))return route.continue();
    const result=await route.fetch();
    const job=await result.json();
    pollStarted();
    await held;
    await route.fulfill({response:result,json:{...job,status:"completed",output_url:"/examples/finished-manga.jpg"}});
  });
  await page.getByLabel("What story do you want to create?").fill("First story");
  await page.getByRole("button",{name:"Create manga"}).click();
  await started;
  await page.getByRole("button",{name:"New story"}).click();
  await page.locator('input[type="file"]').nth(1).setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled();
  const received=page.waitForResponse(r=>r.request().method()==="GET"&&r.url().includes("/api/generations/")&&!r.url().endsWith("/active"));
  finishPoll();
  await received;
  await expect(page.getByText("Your manga is ready!")).toHaveCount(0);
  await page.getByRole("button",{name:"My stories"}).click();
  await page.locator(".story-row").filter({hasText:"First story"}).click();
  await expect(page.getByRole("heading",{name:"First story"})).toBeVisible();
  await expect(page.getByText("Your manga is ready!")).toHaveCount(0);
});

test("sidebar footer and manga-based video changes", async ({page})=>{
  test.setTimeout(90000);
  await openStudio(page);
  await page.getByLabel("What story do you want to create?").fill("A cat in rain");
  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();
  await expect(page.getByLabel("Anime preview")).toBeVisible({timeout:25000});
  await page.locator(".preview-manga").getByRole("button",{name:"Change this page"}).click();
  await page.getByLabel("What would you like to change?").fill("Brighter lanterns");
  for(const width of [260,280,300]){
    await page.locator(".conversation").evaluate((node,width)=>{node.style.width=width+"px";node.style.flex="none";},width);
    const tools=await page.locator(".conversation .composer-tools").boundingBox();
    const submit=await page.locator(".conversation .composer-submit").boundingBox();
    const footer=await page.locator(".conversation .composer-footer").boundingBox();
    expect(submit.y).toBeGreaterThan(tools.y+tools.height-1);
    expect(Math.abs(submit.width-footer.width)).toBeLessThan(3);
    expect(tools.x+tools.width).toBeLessThanOrEqual(footer.x+footer.width+1);
    await expect(page.locator(".conversation .composer-submit")).toHaveAttribute("aria-description",/~[\d,]+ Gems|Estimate unavailable/);
    for(const theme of ["light","dark"]){
      await page.emulateMedia({colorScheme:theme,reducedMotion:"reduce"});
      const control=await page.locator(".conversation .composer-tools .composer-mode").boundingBox();
      expect(control.x+control.width).toBeLessThanOrEqual(footer.x+footer.width+1);
    }
  }
  await page.locator(".conversation").evaluate(node=>{node.style.width="";node.style.flex="";});
  await page.getByRole("button",{name:"Cancel editing"}).click();
  await page.locator(".preview-anime").getByRole("button",{name:"Change the video"}).click();
  const panel=page.getByRole("dialog",{name:"Change the video"});
  await expect(panel).toBeVisible();
  for(const width of [1280,390]){
    await page.setViewportSize({width,height:850});
    for(const theme of ["light","dark"]){
      await page.emulateMedia({colorScheme:theme,reducedMotion:"reduce"});
      await expect(panel).toHaveCSS("animation-name","none");
      const bounds=await panel.boundingBox();
      expect(bounds.x).toBeGreaterThanOrEqual(-1);
      expect(bounds.x+bounds.width).toBeLessThanOrEqual(width+1);
    }
  }
  await panel.getByLabel("What should change?").fill("Closer camera framing");
  await panel.getByRole("button",{name:"Heavier rain"}).click();
  await panel.getByLabel("Video audio").uncheck();
  await expect(panel.getByRole("button",{name:"Create new cut"})).toHaveAttribute("aria-description",/~[\d,]+ Gems|Estimate unavailable/);
  const request=page.waitForRequest(r=>r.url().endsWith("/reanimate")&&r.method()==="POST");
  await panel.getByRole("button",{name:"Create new cut"}).click();
  const body=(await request).postDataJSON();
  expect(body.prompt).toContain("Closer camera framing");
  expect(body.generate_audio).toBe(false);
  await expect(page.getByRole("button",{name:"Previous anime version"})).toBeEnabled({timeout:25000});
  await page.getByRole("button",{name:"Previous anime version"}).click();
  await expect(page.getByLabel("Anime preview")).toBeVisible();
  await expect(page.locator(".preview-anime").getByRole("button",{name:/Download MP4/})).toBeVisible();
});


test("new video models expose valid draft and 4K choices after reload", async ({page}) => {
  await openStudio(page);
  await page.getByRole("button",{name:"Choose models"}).click();
  const choices=await page.getByLabel("Video model").locator("option").evaluateAll(options=>options.map(option=>option.value));
  expect(choices).toEqual(["", "lemon/lemon-2", "melon/melon-pro", "cherry/cherry-2-pro", "magi/magi-2.0", "wan_3/wan-3.0", "minimax_h3/minimax-h3", "seedance/seedance-2.6", "seedance/seedance-2.6-flash", "muse_video/muse-video-2.0"]);
  await page.getByLabel("Video model").selectOption("cherry/cherry-2-pro");
  await expect(page.locator(".model-section").last().locator(".new-badge")).toHaveText("New");
  await expect(page.getByLabel("Draft mode")).toBeVisible();
  await page.getByLabel("Draft mode").check();
  await expect(page.getByLabel("Video resolution")).toHaveValue("480p");
  await page.getByLabel("Video resolution").selectOption("4k");
  await expect(page.getByLabel("Draft mode")).not.toBeChecked();
  await page.getByLabel("Video model").selectOption("lemon/lemon-2");
  await expect(page.getByLabel("Draft mode")).toHaveCount(0);
  await page.getByLabel("Video resolution").selectOption("4k");
  await page.getByRole("button",{name:"Done"}).click();
  await page.reload();
  await page.getByRole("button",{name:"Choose models"}).click();
  await expect(page.getByLabel("Video model")).toHaveValue("lemon/lemon-2");
  await expect(page.getByLabel("Video resolution")).toHaveValue("4k");
});

// These journeys use isolated mock services; dedicated spending tests cover cancellation.
test.beforeEach(async({page})=>{page.on("dialog",dialog=>dialog.accept());});
