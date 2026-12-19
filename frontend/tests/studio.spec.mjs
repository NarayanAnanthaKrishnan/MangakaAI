import { test, expect } from "@playwright/test";
import { resolve } from "node:path";

test("create, animate, refine and restore a story", async ({page}) => {
  await page.goto("/");
  await page.getByLabel("What story do you want to create?").fill("A cat watching rain");
  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();
  await page.reload();
  await expect(page.getByLabel("Anime preview")).toBeVisible({timeout:25000});
  await page.getByRole("button",{name:"Refine",exact:true}).first().click();
  await page.getByLabel("What would you like to change?").fill("More rain");
  await page.locator("form.composer").getByRole("button",{name:"Refine"}).click();
  await expect(page.getByRole("button",{name:"Previous manga version"})).toBeEnabled({timeout:15000});
});

test("restore an attached reference before submitting", async ({page}) => {
  await page.goto("/");
  await page.getByLabel("What story do you want to create?").fill("My saved draft");
  await page.locator('input[type="file"]').first().setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByAltText("Attached reference")).toBeVisible({timeout:15000});
  await page.reload();
  await expect(page.getByAltText("Attached reference")).toBeVisible({timeout:15000});
  await expect(page.getByLabel("What story do you want to create?")).toHaveValue("My saved draft");
});

test("upload a manga and cancel an active animation", async ({page}) => {
  await page.goto("/");
  await page.locator('input[type="file"]').nth(1).setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await page.getByRole("button",{name:"Bring to life"}).click();
  page.once("dialog",dialog=>dialog.accept());
  await page.getByRole("button",{name:"Stop creation"}).click();
  await expect(page.getByText("Creation stopped")).toBeVisible();
});

test("custom mode and mobile layout", async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto("/");
  await page.getByRole("button",{name:"Choose models"}).click();
  await expect(page.getByLabel("Image model")).toBeVisible({timeout:10000});
  await expect(page.getByLabel("Video model")).toBeVisible();
  await page.getByRole("button",{name:"Return to Auto"}).click();
  await expect(page.getByLabel("Image model")).not.toBeVisible();
});

test("save a story character, refresh cast selection, and generate another version", async ({page}) => {
  await page.goto("/");
  await page.getByLabel("What story do you want to create?").fill("A cat watching rain");
  await page.getByRole("button",{name:"Create manga"}).click();
  await expect(page.getByRole("button",{name:"Save character"})).toBeVisible({timeout:15000});
  await page.getByRole("button",{name:"Save character"}).click();
  await page.getByLabel("Name", {exact:true}).fill("Akira");
  await page.getByLabel("What makes them recognizable?").fill("The cat by the window");
  await page.getByRole("button",{name:"Save character"}).last().click();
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
  await page.goto("/");
  await page.locator('input[type="file"]').nth(1).setInputFiles(resolve("../backend/media/mock.png"));
  await expect(page.getByRole("button",{name:"Bring to life"})).toBeEnabled({timeout:15000});
  await expect(page.getByAltText("Created manga page")).toBeVisible();
});


test("create a cast before the first manga and restore the draft", async ({page}) => {
  await page.goto("/");
  await page.getByRole("button",{name:/Character/}).click();
  await page.getByRole("button",{name:"Close character drawer"}).click();
  await expect(page).not.toHaveURL(/story=/);
  await page.getByRole("button",{name:/Character/}).click();
  await page.getByLabel("Name",{exact:true}).fill("Hana");
  await page.getByLabel("Upload character portrait").setInputFiles(resolve("../backend/media/mock.png"));
  await page.getByRole("button",{name:"Save character"}).click();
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
  await page.goto("/");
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
  await page.goto("/");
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
  await page.goto("/");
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
