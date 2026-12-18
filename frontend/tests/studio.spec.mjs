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
