import { expect, test, type Page } from "@playwright/test";

const MOSCOW_TZ = "Europe/Moscow";
const OWNER_USERNAME = process.env.OWNER_USERNAME ?? "owner";
const OWNER_PASSWORD = process.env.OWNER_PASSWORD ?? "owner-dev-password";

function pathnameOf(url: string): string {
  return new URL(url).pathname;
}

function moscowDate(offsetDays: number): string {
  const today = new Intl.DateTimeFormat("en-CA", {
    timeZone: MOSCOW_TZ,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const [year, month, day] = today.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  date.setUTCDate(date.getUTCDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

// Expected "Мои записи"/owner label: the Slot date (a Moscow calendar day,
// YYYY-MM-DD as chosen in #date) plus the slot's "HH:MM" label rendered as
// "ДД.ММ.ГГГГ, ЧЧ:ММ" (spec #26). Independent of the current date.
function expectedDateTime(date: string, timeLabel: string): string {
  const [year, month, day] = date.split("-");
  return `${day}.${month}.${year}, ${timeLabel}`;
}

const SLOT_TIME_ONLY = /^\d{2}:\d{2}$/;

async function expectSlotLabelsShowOnlyTime(page: Page): Promise<void> {
  const labels = await page.locator(".grid .slot").allTextContents();
  expect(labels.length).toBeGreaterThan(0);
  for (const label of labels) {
    expect(label.trim()).toMatch(SLOT_TIME_ONLY);
  }
}

type CreateBookingResult = {
  status: number;
  message: string | null;
  id: number | null;
};

async function createBookingViaSdk(
  page: Page,
  body: {
    slotStartAt: string;
    guestName: string;
    guestEmail: string;
    event_type_id?: number;
    owner_id?: number;
    customEventType?: { title: string; description?: string };
  },
): Promise<CreateBookingResult> {
  return page.evaluate(async (payload) => {
    const sdk = (
      window as unknown as {
        CalendarSDK: {
          bookingsCreate: (options: { body: unknown }) => Promise<{
            response?: { status: number };
            error?: { error: string };
            data?: { id: number };
          }>;
        };
      }
    ).CalendarSDK;
    const result = await sdk.bookingsCreate({ body: payload });
    return {
      status: result.response ? result.response.status : 0,
      message: result.error ? result.error.error : null,
      id: result.data ? result.data.id : null,
    };
  }, body);
}

async function loginOwner(page: Page): Promise<void> {
  await page.goto("/owner/login/");
  await expect(page.getByRole("button", { name: "Войти" })).toBeVisible();
  await page.locator("#username").fill(OWNER_USERNAME);
  await page.locator("#password").fill(OWNER_PASSWORD);
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page).toHaveURL(/\/owner\/$/);
  await expect(page.locator("#ownerTypes")).toContainText("Звонок 30 минут");
}

function waitMyBookings(page: Page) {
  return page.waitForResponse(
    (response) =>
      pathnameOf(response.url()) === "/api/bookings/my/" &&
      response.request().method() === "POST",
  );
}

function waitSlots(page: Page) {
  return page.waitForResponse(
    (response) =>
      pathnameOf(response.url()) === "/api/slots/" &&
      response.request().method() === "GET",
  );
}

async function showSlots(page: Page, date: string): Promise<void> {
  // Set the value directly so only the button click triggers loadSlots(); a
  // change event would race the init/type-change request and could leave the
  // grid rendered for the wrong date.
  await page.locator("#date").evaluate((element, value: string) => {
    (element as HTMLInputElement).value = value;
  }, date);
  const loaded = waitSlots(page);
  await page.getByRole("button", { name: "Показать слоты" }).click();
  await loaded;
  await expect(page.locator(".grid .slot")).toHaveCount(18);
}

// The <select> is nested inside its <label>, so getByLabel with exact text stops
// matching once app.js renders the options into the label. Use the stable id and
// wait for the option explicitly instead.
async function selectEventType(page: Page, label: string): Promise<void> {
  const select = page.locator("#etype");
  await expect(select.locator("option", { hasText: label })).toHaveCount(1);
  await select.selectOption({ label });
}

async function openSlots(page: Page, date: string, typeLabel?: string): Promise<void> {
  const initial = waitSlots(page);
  await page.goto("/");
  await initial;
  await expect(page.locator(".grid .slot")).toHaveCount(18);
  await expect(page.getByRole("button", { name: "Показать слоты" })).toBeVisible();
  if (typeLabel) {
    const typed = waitSlots(page);
    await selectEventType(page, typeLabel);
    await typed;
  }
  await showSlots(page, date);
}

async function bookFirstAvailableSlot(
  page: Page,
  options: { date: string; typeLabel?: string; name: string; email: string },
): Promise<string> {
  await openSlots(page, options.date, options.typeLabel);
  const slot = page.locator(".slot:not(.taken)").first();
  await expect(slot).toBeVisible();
  const label = ((await slot.textContent()) ?? "").trim();
  await slot.click();
  await page.getByPlaceholder("Ваше имя").fill(options.name);
  await page.getByPlaceholder("Email").fill(options.email);
  await page.getByRole("button", { name: "Забронировать" }).click();
  return label;
}

test("гость бронирует слот и видит подтверждение", async ({ page }) => {
  const date = moscowDate(1);
  const label = await bookFirstAvailableSlot(page, {
    date,
    name: "Гость Один",
    email: "guest-one@example.com",
  });

  const expected = expectedDateTime(date, label);
  const msg = page.locator("#msg");
  await expect(msg).toContainText(/Готово! Запись №\d+ создана/);
  await expect(msg).toHaveClass(/flash-success/);
  const my = page.locator("#my");
  await expect(my).toContainText("guest-one@example.com");
  // Spec #26: "Мои записи" shows the date and time, not only the time.
  await expect(my).toContainText(expected);

  // Slot buttons keep showing only "HH:MM"; the taken one is disabled.
  await expectSlotLabelsShowOnlyTime(page);
  const taken = page.locator(".grid .slot.taken").filter({ hasText: label });
  await expect(taken).toBeVisible();
  await expect(taken).toBeDisabled();

  await expect(msg).toHaveText("", { timeout: 8000 });
});

test("второй гость получает отказ на занятый слот", async ({ browser }) => {
  const date = moscowDate(2);
  const firstGuest = await browser.newContext();
  const secondGuest = await browser.newContext();
  const firstPage = await firstGuest.newPage();
  const secondPage = await secondGuest.newPage();

  await openSlots(firstPage, date);
  await openSlots(secondPage, date);

  const firstSlot = firstPage.locator(".slot:not(.taken)").first();
  const secondSlot = secondPage.locator(".slot:not(.taken)").first();
  await expect(firstSlot).toBeVisible();
  await expect(secondSlot).toBeVisible();
  const label = ((await firstSlot.textContent()) ?? "").trim();
  expect(((await secondSlot.textContent()) ?? "").trim()).toBe(label);

  await firstSlot.click();
  await firstPage.getByPlaceholder("Ваше имя").fill("Гость А");
  await firstPage.getByPlaceholder("Email").fill("guest-a@example.com");
  await firstPage.getByRole("button", { name: "Забронировать" }).click();
  await expect(firstPage.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

  await secondSlot.click();
  await secondPage.getByPlaceholder("Ваше имя").fill("Гость Б");
  await secondPage.getByPlaceholder("Email").fill("guest-b@example.com");
  const [conflict] = await Promise.all([
    secondPage.waitForResponse(
      (response) =>
        pathnameOf(response.url()) === "/api/bookings/" &&
        response.request().method() === "POST",
    ),
    secondPage.getByRole("button", { name: "Забронировать" }).click(),
  ]);
  expect(conflict.status()).toBe(409);
  await expect(secondPage.locator("#msg")).toContainText("слот уже занят");
  await expect(secondPage.locator("#my")).not.toContainText("guest-b@example.com");

  await firstGuest.close();
  await secondGuest.close();
});

test("гость бронирует свой тип встречи", async ({ page }) => {
  const title = `Свой звонок ${Date.now()}`;
  const date = moscowDate(4);

  const initial = waitSlots(page);
  await page.goto("/");
  await initial;
  await expect(page.locator(".grid .slot")).toHaveCount(18);
  const typed = waitSlots(page);
  await selectEventType(page, "Свой вариант…");
  await typed;
  await expect(page.locator("#customTypeFields")).toBeVisible();
  await page.getByPlaceholder("Название своего типа").fill(title);
  await page.getByPlaceholder("Описание своего типа").fill("Свой формат");
  await showSlots(page, date);

  const slot = page.locator(".slot:not(.taken)").first();
  await expect(slot).toBeVisible();
  const label = ((await slot.textContent()) ?? "").trim();
  await slot.click();
  await page.getByPlaceholder("Ваше имя").fill("Гость Свой");
  await page.getByPlaceholder("Email").fill("guest-custom@example.com");
  await page.getByPlaceholder("Тема разговора").fill("План проекта");
  await page.getByRole("button", { name: "Забронировать" }).click();

  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  const expected = expectedDateTime(date, label);
  await expect(page.locator("#my")).toContainText(expected);

  await loginOwner(page);
  const upcoming = page.locator("#ownerBookings");
  await expect(upcoming).toContainText(title);
  await expect(upcoming).toContainText("Свой формат");
  await expect(upcoming).toContainText("Тема: План проекта");
  await expect(upcoming).toContainText(expected);
  await expect(page.locator("#ownerTypes")).not.toContainText(title);
});

test("владелец создаёт тип, а гость на него записывается", async ({ page }) => {
  const title = `Знакомство ${Date.now()}`;
  const date = moscowDate(3);
  const guestEmail = "guest-owner@example.com";

  await loginOwner(page);

  await page.getByPlaceholder("Название типа встречи").fill(title);
  await page.getByPlaceholder("Описание (необязательно)").fill("Создан в e2e");
  await page.getByRole("button", { name: "Создать тип встречи" }).click();
  await expect(page.locator("#msg")).toContainText(/Тип встречи №\d+ создан/);
  await expect(page.locator("#ownerTypes")).toContainText(title);

  const label = await bookFirstAvailableSlot(page, {
    date,
    typeLabel: `${title} (30 мин)`,
    name: "Гость Владельца",
    email: guestEmail,
  });
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  const expected = expectedDateTime(date, label);
  await expect(page.locator("#my")).toContainText(expected);

  await page.goto("/owner/");
  const upcoming = page.locator("#ownerBookings");
  await expect(upcoming).toContainText("Гость Владельца");
  await expect(upcoming).toContainText(guestEmail);
  await expect(upcoming).toContainText(title);
  await expect(upcoming).toContainText(expected);
  await expect(upcoming).toContainText("подтверждена");

  const ownerItem = upcoming.locator("li").filter({ hasText: guestEmail });
  const [cancelled] = await Promise.all([
    page.waitForResponse(
      (response) =>
        pathnameOf(response.url()).includes("/cancel/") &&
        response.request().method() === "POST",
    ),
    ownerItem.getByRole("button", { name: "отменить" }).click(),
  ]);
  expect(cancelled.status()).toBe(200);
  await expect(ownerItem).toContainText("отменена");
});

test("гость видит и отменяет свою запись после перезагрузки", async ({ page }) => {
  const date = moscowDate(5);
  const guestName = "Гость Изоляция";
  const guestEmail = "guest-my@example.com";

  const label = await bookFirstAvailableSlot(page, {
    date,
    name: guestName,
    email: guestEmail,
  });
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

  const expected = expectedDateTime(date, label);
  const my = page.locator("#my");
  await expect(my.locator("li")).toHaveCount(1);
  await expect(my).toContainText(label);
  await expect(my).toContainText(expected);
  await expect(my).toContainText(guestName);
  await expect(my).toContainText(guestEmail);
  await expect(my.getByRole("button", { name: "отменить" })).toBeVisible();

  const initBookings = waitMyBookings(page);
  await page.reload();
  await initBookings;
  await expect(page.locator("#etype option").first()).toBeAttached();

  // Set the date value directly so the button click below is the only loadSlots()
  // trigger. A second concurrent loadSlots() can append duplicate #my items and
  // make the "exactly one booking" assertion race.
  await page.locator("#date").evaluate((element, value: string) => {
    (element as HTMLInputElement).value = value;
  }, date);
  const bookingsPromise = waitMyBookings(page);
  await page.getByRole("button", { name: "Показать слоты" }).click();
  const bookings = await bookingsPromise;
  expect(bookings.status()).toBe(200);
  await expect(page.locator(".grid .slot").first()).toBeVisible();

  await expect(my.locator("li")).toHaveCount(1);
  await expect(my).toContainText(label);
  await expect(my).toContainText(expected);
  await expect(my).toContainText(guestName);
  await expect(my).toContainText(guestEmail);
  await expect(my.getByRole("button", { name: "отменить" })).toBeVisible();

  const stored = await page.evaluate(() =>
    JSON.parse(window.localStorage.getItem("calendar.myBookings") ?? "[]"),
  );
  const bookingId = stored[0].id as number;

  const [cancelled] = await Promise.all([
    page.waitForResponse(
      (response) =>
        pathnameOf(response.url()).includes("/cancel/") &&
        response.request().method() === "POST",
    ),
    my.getByRole("button", { name: "отменить" }).click(),
  ]);
  expect(cancelled.status()).toBe(200);
  await expect(page.locator("#msg")).toContainText(/Запись №\d+ отменена/);
  await expect(my.locator("li")).toHaveCount(0);
  const remaining = await page.evaluate(() =>
    window.localStorage.getItem("calendar.myBookings"),
  );
  expect(remaining).toBe("[]");
  expect(remaining).not.toContain(String(bookingId));

  const freed = page.locator(".grid .slot").filter({ hasText: label });
  await expect(freed).toBeVisible();
  await expect(freed).toBeEnabled();
  await expect(freed).not.toHaveClass(/\btaken\b/);

  // Владелец видит отменённую запись со статусом (спека #17).
  await loginOwner(page);
  const ownerItem = page.locator("#ownerBookings li").filter({ hasText: guestEmail });
  await expect(ownerItem).toHaveCount(1);
  await expect(ownerItem).toContainText("отменена");
});

test("другой гость не видит и не может отменить чужую запись", async ({ browser }) => {
  const date = moscowDate(6);
  const firstGuest = await browser.newContext();
  const secondGuest = await browser.newContext();
  const firstPage = await firstGuest.newPage();
  const secondPage = await secondGuest.newPage();

  const firstName = "Гость А Изоляция";
  const firstEmail = "guest-a-isolation@example.com";
  const secondName = "Гость Б Изоляция";
  const secondEmail = "guest-b-isolation@example.com";

  await openSlots(secondPage, date);
  const secondSlot = secondPage.locator(".slot:not(.taken)").first();
  await expect(secondSlot).toBeVisible();
  const label = ((await secondSlot.textContent()) ?? "").trim();
  await secondSlot.click();
  await expect(secondPage.locator("#slotStartAt")).not.toHaveValue("");

  const firstLabel = await bookFirstAvailableSlot(firstPage, {
    date,
    name: firstName,
    email: firstEmail,
  });
  expect(firstLabel).toBe(label);
  await expect(firstPage.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  const firstExpected = expectedDateTime(date, firstLabel);

  const [refreshed] = await Promise.all([
    secondPage.waitForResponse(
      (response) =>
        pathnameOf(response.url()) === "/api/slots/" &&
        response.request().method() === "GET",
    ),
    secondPage.getByRole("button", { name: "Показать слоты" }).click(),
  ]);
  expect(refreshed.status()).toBe(200);

  const takenSlot = secondPage.locator(".grid .slot.taken").filter({ hasText: label });
  await expect(takenSlot).toBeVisible();
  await expect(takenSlot).toBeDisabled();

  const my = secondPage.locator("#my");
  await expect(my.locator("li")).toHaveCount(0);
  await expect(my).not.toContainText(firstName);
  await expect(my).not.toContainText(firstEmail);
  await expect(my).not.toContainText(label);
  await expect(my).not.toContainText(firstExpected);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);

  await secondPage.getByPlaceholder("Ваше имя").fill(secondName);
  await secondPage.getByPlaceholder("Email").fill(secondEmail);
  const [conflict] = await Promise.all([
    secondPage.waitForResponse(
      (response) =>
        pathnameOf(response.url()) === "/api/bookings/" &&
        response.request().method() === "POST",
    ),
    secondPage.getByRole("button", { name: "Забронировать" }).click(),
  ]);
  expect(conflict.status()).toBe(409);
  await expect(secondPage.locator("#msg")).toContainText("слот уже занят");
  await expect(my.locator("li")).toHaveCount(0);
  await expect(my).not.toContainText(secondEmail);
  await expect(my).not.toContainText(firstExpected);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);

  // Гость B знает id брони A, но без токена A отмена запрещена.
  const firstStored = await firstPage.evaluate(() =>
    JSON.parse(window.localStorage.getItem("calendar.myBookings") ?? "[]"),
  );
  const firstBookingId = firstStored[0].id as number;
  const attempt = await secondPage.evaluate(async (id) => {
    const sdk = (
      window as unknown as {
        CalendarSDK: {
          bookingsCancel: (options: {
            path: { id: number };
            body: { guestToken: string };
          }) => Promise<{
            response?: { status: number };
            error?: { error: string };
          }>;
        };
      }
    ).CalendarSDK;
    const result = await sdk.bookingsCancel({
      path: { id },
      body: { guestToken: "forged-token" },
    });
    return {
      status: result.response ? result.response.status : 0,
      message: result.error ? result.error.error : null,
    };
  }, firstBookingId);
  expect(attempt.status).toBe(403);
  expect(attempt.message).toBe("Можно отменять только свои записи");

  await loginOwner(secondPage);
  const ownerItem = secondPage.locator("#ownerBookings li").filter({ hasText: firstEmail });
  await expect(ownerItem).toHaveCount(1);
  await expect(ownerItem).toContainText("подтверждена");

  await firstGuest.close();
  await secondGuest.close();
});

test("владелец входит по форме и выходит по CSRF-форме", async ({ page }) => {
  const response = await page.goto("/owner/");
  expect(response?.status()).toBe(200);
  await expect(page).toHaveURL(/\/owner\/login\/(\?.*)?$/);
  await expect(page.locator("#ownerTypes")).toHaveCount(0);

  await page.locator("#username").fill(OWNER_USERNAME);
  await page.locator("#password").fill("wrong-password");
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page.locator("#loginError")).toContainText("Неверный логин или пароль");
  await expect(page).toHaveURL(/\/owner\/login\/(\?.*)?$/);

  await page.locator("#username").fill(OWNER_USERNAME);
  await page.locator("#password").fill(OWNER_PASSWORD);
  await page.getByRole("button", { name: "Войти" }).click();
  await expect(page).toHaveURL(/\/owner\/$/);
  await expect(page.locator("#ownerTypes")).toContainText("Звонок 30 минут");

  await page.getByRole("button", { name: "Выйти" }).click();
  await expect(page).toHaveURL(/\/owner\/login\/(\?.*)?$/);
  await page.goto("/owner/");
  await expect(page).toHaveURL(/\/owner\/login\/(\?.*)?$/);
});

test("гость A видит свою запись после перезагрузки, гость B — пустой раздел", async ({
  browser,
}) => {
  const date = moscowDate(8);
  const firstGuest = await browser.newContext();
  const secondGuest = await browser.newContext();
  const firstPage = await firstGuest.newPage();
  const secondPage = await secondGuest.newPage();

  const firstName = "Гость A Токен";
  const firstEmail = "guest-a-token@example.com";

  const label = await bookFirstAvailableSlot(firstPage, {
    date,
    name: firstName,
    email: firstEmail,
  });
  await expect(firstPage.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  await expect(firstPage.locator("#my")).toContainText(firstEmail);
  const expected = expectedDateTime(date, label);
  await expect(firstPage.locator("#my")).toContainText(expected);

  const stored = await firstPage.evaluate(() =>
    window.localStorage.getItem("calendar.myBookings"),
  );
  expect(stored).toContain("guestToken");

  const reloaded = waitMyBookings(firstPage);
  await firstPage.reload();
  await reloaded;
  await expect(firstPage.locator("#my")).toContainText(label);
  await expect(firstPage.locator("#my")).toContainText(expected);
  await expect(firstPage.locator("#my")).toContainText(firstName);
  await expect(firstPage.locator("#my")).toContainText(firstEmail);

  await openSlots(secondPage, date);
  const my = secondPage.locator("#my");
  await expect(my.locator("li")).toHaveCount(0);
  await expect(my).not.toContainText(firstName);
  await expect(my).not.toContainText(firstEmail);
  await expect(my).not.toContainText(label);
  await expect(my).not.toContainText(expected);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);

  await firstGuest.close();
  await secondGuest.close();
});

test("владелец видит записи разных гостей рядом", async ({ browser }) => {
  const date = moscowDate(7);
  const firstGuest = await browser.newContext();
  const secondGuest = await browser.newContext();
  const firstPage = await firstGuest.newPage();
  const secondPage = await secondGuest.newPage();

  const firstName = "Гость Сосед А";
  const firstEmail = "guest-neighbor-a@example.com";
  const secondName = "Гость Сосед Б";
  const secondEmail = "guest-neighbor-b@example.com";

  const firstLabel = await bookFirstAvailableSlot(firstPage, {
    date,
    name: firstName,
    email: firstEmail,
  });
  await expect(firstPage.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

  const secondLabel = await bookFirstAvailableSlot(secondPage, {
    date,
    name: secondName,
    email: secondEmail,
  });
  await expect(secondPage.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  expect(secondLabel).not.toBe(firstLabel);

  await firstPage.goto("/owner/");
  await expect(firstPage).toHaveURL(/\/owner\/login\/(\?.*)?$/);
  await loginOwner(firstPage);
  const ownerBookings = firstPage.locator("#ownerBookings");
  await expect(ownerBookings).toContainText(firstName);
  await expect(ownerBookings).toContainText(firstEmail);
  await expect(ownerBookings).toContainText(secondName);
  await expect(ownerBookings).toContainText(secondEmail);
  // Owner page renders the same "ДД.ММ.ГГГГ, ЧЧ:ММ" format as "Мои записи".
  await expect(ownerBookings).toContainText(expectedDateTime(date, firstLabel));
  await expect(ownerBookings).toContainText(expectedDateTime(date, secondLabel));

  await firstGuest.close();
  await secondGuest.close();
});

test("гость видит в моих записях две записи на разные даты с датой и временем", async ({
  page,
}) => {
  const firstDate = moscowDate(9);
  const secondDate = moscowDate(10);
  const guestName = "Гость Две Даты";
  const guestEmail = "guest-two-dates@example.com";

  const firstLabel = await bookFirstAvailableSlot(page, {
    date: firstDate,
    name: guestName,
    email: guestEmail,
  });
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

  const secondLabel = await bookFirstAvailableSlot(page, {
    date: secondDate,
    name: guestName,
    email: guestEmail,
  });
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

  const firstExpected = expectedDateTime(firstDate, firstLabel);
  const secondExpected = expectedDateTime(secondDate, secondLabel);
  expect(firstExpected).not.toBe(secondExpected);

  const my = page.locator("#my");
  await expect(my.locator("li")).toHaveCount(2);
  await expect(my).toContainText(firstExpected);
  await expect(my).toContainText(secondExpected);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(2);
});

test("гость видит отменённую владельцем запись с датой и временем", async ({ page }) => {
  const date = moscowDate(12);
  const guestName = "Гость Отменённый";
  const guestEmail = "guest-cancelled@example.com";

  const label = await bookFirstAvailableSlot(page, {
    date,
    name: guestName,
    email: guestEmail,
  });
  const expected = expectedDateTime(date, label);
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  const my = page.locator("#my");
  await expect(my.locator("li")).toHaveCount(1);
  await expect(my).toContainText(expected);

  // Владелец отменяет запись гостя.
  await loginOwner(page);
  const ownerItem = page.locator("#ownerBookings li").filter({ hasText: guestEmail });
  await expect(ownerItem).toHaveCount(1);
  await expect(ownerItem).toContainText(expected);
  const [cancelled] = await Promise.all([
    page.waitForResponse(
      (response) =>
        pathnameOf(response.url()).includes("/cancel/") &&
        response.request().method() === "POST",
    ),
    ownerItem.getByRole("button", { name: "отменить" }).click(),
  ]);
  expect(cancelled.status()).toBe(200);
  await expect(ownerItem).toContainText("отменена");

  // Гость возвращается на главную: токен ещё в localStorage, запись отменена.
  const initBookings = waitMyBookings(page);
  await page.goto("/");
  await initBookings;
  await expect(my.locator("li")).toHaveCount(1);
  await expect(my).toContainText("Отменена: " + expected);
  await expect(my).toContainText(guestName);
  await expect(my).toContainText(guestEmail);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);

  // После перезагрузки страницы отменённая запись остаётся отменённой.
  const reloaded = waitMyBookings(page);
  await page.reload();
  await reloaded;
  await expect(my.locator("li")).toHaveCount(1);
  await expect(my).toContainText("Отменена: " + expected);
  await expect(my).toContainText(guestName);
  await expect(my).toContainText(guestEmail);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);
});

test("невалидный guest token в localStorage оставляет мои записи пустыми", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".grid .slot")).toHaveCount(18);

  await page.evaluate(() => {
    window.localStorage.setItem(
      "calendar.myBookings",
      JSON.stringify([
        { id: 999999, guestToken: "forged-token" },
        { id: 999998, guestToken: "not-a-signed-token" },
      ]),
    );
  });

  const reloaded = waitMyBookings(page);
  await page.reload();
  const response = await reloaded;
  expect(response.status()).toBe(200);

  const my = page.locator("#my");
  await expect(my.locator("li")).toHaveCount(0);
  await expect(my.getByRole("button", { name: "отменить" })).toHaveCount(0);
});

test("неуспешное бронирование возвращает ошибку и не попадает в мои записи", async ({
  page,
}) => {
  const date = moscowDate(11);
  const guestName = "Гость Отказ";
  const guestEmail = "guest-rejected@example.com";

  const label = await bookFirstAvailableSlot(page, {
    date,
    name: guestName,
    email: guestEmail,
  });
  await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);
  const my = page.locator("#my");
  await expect(my.locator("li")).toHaveCount(1);
  const before = await my.innerText();

  // Занятый Slot — 409 и Error-envelope.
  const occupied = await createBookingViaSdk(page, {
    slotStartAt: `${date}T${label}:00+03:00`,
    guestName,
    guestEmail,
    event_type_id: 1,
  });
  expect(occupied.status).toBe(409);
  expect(occupied.message).toBe("slot already booked");

  // Slot вне 14-дневного окна — 400.
  const outOfWindowDate = moscowDate(15);
  const outOfWindow = await createBookingViaSdk(page, {
    slotStartAt: `${outOfWindowDate}T10:00:00+03:00`,
    guestName,
    guestEmail,
    event_type_id: 1,
  });
  expect(outOfWindow.status).toBe(400);
  expect(outOfWindow.message).toBe("slot outside 14-day window");

  // Slot в прошлом — 400.
  const pastDate = moscowDate(-1);
  const past = await createBookingViaSdk(page, {
    slotStartAt: `${pastDate}T10:00:00+03:00`,
    guestName,
    guestEmail,
    event_type_id: 1,
  });
  expect(past.status).toBe(400);
  expect(past.message).toBe("slot is in the past");

  // Slot не по сетке :00/:30 — 400.
  const offGrid = await createBookingViaSdk(page, {
    slotStartAt: `${date}T10:15:00+03:00`,
    guestName,
    guestEmail,
    event_type_id: 1,
  });
  expect(offGrid.status).toBe(400);
  expect(offGrid.message).toBe("slot must start at :00 or :30");

  // Неуспешные попытки не добавили записей.
  await expect(my.locator("li")).toHaveCount(1);
  expect(await my.innerText()).toBe(before);
  await expect(my).not.toContainText(expectedDateTime(outOfWindowDate, "10:00"));
  await expect(my).not.toContainText(expectedDateTime(pastDate, "10:00"));
  await expect(my).not.toContainText(expectedDateTime(date, "10:15"));
});

// SCOPE: "Мои записи" and the owner page must always render the Slot time in
// Europe/Moscow regardless of the browser's local timezone (spec #26). A
// dedicated context pinned to America/New_York fails if frontend/common.js
// formatDateTime() drops its explicit `timeZone`, which a CI runner (UTC) or a
// developer machine already in Moscow would otherwise not notice.
test("гость и владелец видят московское время в контексте America/New_York", async ({
  browser,
}) => {
  const date = moscowDate(13);
  const guestName = "Гость Нью-Йорк";
  const guestEmail = "guest-new-york@example.com";

  const context = await browser.newContext({ timezoneId: "America/New_York" });
  const page = await context.newPage();
  try {
    // Guard the guard: if the context were not actually on a non-Moscow
    // timezone, a missing `timeZone` in formatDateTime() would go unnoticed.
    const resolvedTz = await page.evaluate(
      () => Intl.DateTimeFormat().resolvedOptions().timeZone,
    );
    expect(resolvedTz).toBe("America/New_York");

    const label = await bookFirstAvailableSlot(page, {
      date,
      name: guestName,
      email: guestEmail,
    });
    await expect(page.locator("#msg")).toContainText(/Готово! Запись №\d+ создана/);

    const expected = expectedDateTime(date, label);
    const my = page.locator("#my");
    await expect(my.locator("li")).toHaveCount(1);
    await expect(my).toContainText(expected);
    await expect(my).toContainText(guestName);
    await expect(my).toContainText(guestEmail);

    // The owner page renders the same "ДД.ММ.ГГГГ, ЧЧ:ММ" Moscow label, in the
    // same non-Moscow context.
    await loginOwner(page);
    const ownerItem = page
      .locator("#ownerBookings li")
      .filter({ hasText: guestEmail });
    await expect(ownerItem).toHaveCount(1);
    await expect(ownerItem).toContainText(expected);
    await expect(ownerItem).toContainText(guestName);
  } finally {
    await context.close();
  }
});
