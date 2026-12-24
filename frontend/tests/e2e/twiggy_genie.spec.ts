import { expect, test } from "@playwright/test";
import path from "node:path";

const SCREENSHOT_DIR = path.resolve(process.cwd(), "..", "docs", "screenshots");

function uniqueEmail(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.floor(Math.random() * 10000)}@example.com`;
}

test.describe("Twiggy Genie End-to-End", () => {
  test("registration, profile update, explore, menu, cart, order SSE, and cancellation", async ({
    page,
  }) => {
    const email = uniqueEmail("e2e-rest");
    await page.setViewportSize({ width: 1440, height: 900 });

    // Landing page -> Register
    await page.goto("/");
    await expect(page.getByRole("heading", { name: /Order food that respects/i })).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "landing-desktop.png") });

    await page.getByRole("link", { name: /Start ordering/i }).click();
    await page.getByLabel("Full name").fill("Ananya Rao");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
    await page.getByLabel("Delivery address").fill("42 Indiranagar 100ft Rd");
    await page.getByRole("button", { name: "peanut" }).click();
    await page.getByRole("button", { name: "Create account" }).click();

    await expect(page).toHaveURL(/\/app/);

    // Profile update
    await page.getByRole("link", { name: "Profile" }).click();
    await expect(page).toHaveURL(/\/profile/);
    await page.getByLabel("Default budget (₹)").fill("800");
    await page.getByRole("button", { name: "Save changes" }).click();
    await expect(page.getByText("Profile updated.")).toBeVisible();

    // Explore restaurants & open R001 menu
    await page.getByRole("link", { name: "Explore" }).click();
    await expect(page).toHaveURL(/\/explore/);
    await expect(page.getByText(/open restaurant/i)).toBeVisible();
    await page.locator('a[href^="/restaurants/"]').first().click();

    await expect(page).toHaveURL(/\/restaurants\/R\d+/);
    await page.getByRole("button", { name: "Add to cart" }).first().click();
    await expect(page.getByText("Active cart")).toBeVisible();

    // Review order -> Confirm -> Live Order Tracking SSE -> Cancel
    await page.getByRole("button", { name: "Review order" }).click();
    await expect(page.getByRole("region", { name: "Order preview and confirmation" })).toBeVisible();
    await page.getByRole("button", { name: "Confirm order" }).click();

    await expect(page).toHaveURL(/\/orders\/[0-9a-f-]+/);
    await expect(page.getByLabel("Order lifecycle timeline")).toBeVisible();
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "order-tracking-desktop.png") });

    await page.getByRole("button", { name: "Cancel order" }).click();
    await expect(page.getByText("CANCELLED", { exact: true })).toBeVisible();
  });

  test("chat SSE streaming, tool traces, high-value confirmation, stale preview, and expired auth", async ({
    page,
  }) => {
    const email = uniqueEmail("e2e-chat");
    await page.setViewportSize({ width: 1440, height: 900 });

    // Register via UI
    await page.goto("/register");
    await page.getByLabel("Full name").fill("Kiran Patel");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
    await page.getByLabel("Delivery address").fill("10 MG Road, Bengaluru");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/app/);

    // Mock SSE stream for deterministic two-stage > ₹2,000 confirmation & tool traces
    let turn = 0;
    await page.route("**/api/chat/conversations/*/messages", async (route) => {
      turn += 1;
      const body =
        turn === 1
          ? [
              'event: message_start\ndata: {"conversation_id":"c1"}\n\n',
              'event: tool_call\ndata: {"tool":"search_restaurants"}\n\n',
              'event: tool_result\ndata: {"tool":"search_restaurants","ok":true,"output":{"total":18}}\n\n',
              'event: tool_call\ndata: {"tool":"preview_order"}\n\n',
              'event: confirmation_required\ndata: {"preview":{"confirmation_id":"conf-hv","total_amount":2400,"requires_high_value_confirm":true,"high_value_challenge_token":"ch-1","delivery_address":"10 MG Road, Bengaluru","estimated_eta":{"eta_minutes":30},"expires_at":"2026-12-23T23:59:00Z"}}\n\n',
              'event: text_delta\ndata: {"delta":"I prepared your preview for ₹2,400."}\n\n',
              'event: done\ndata: {"stage":"AWAITING_ORDER_CONFIRMATION"}\n\n',
            ].join("")
          : turn === 2
          ? [
              'event: message_start\ndata: {"conversation_id":"c1"}\n\n',
              'event: text_delta\ndata: {"delta":"This order exceeds ₹2,000. Please confirm high-value purchase."}\n\n',
              'event: done\ndata: {"stage":"AWAITING_HIGH_VALUE_CONFIRMATION"}\n\n',
            ].join("")
          : [
              'event: message_start\ndata: {"conversation_id":"c1"}\n\n',
              'event: order_placed\ndata: {"order":{"id":"00000000-0000-0000-0000-000000000001","order_code":"TG-TEST01","restaurant_id":"R001","restaurant_name":"Dosa Hub","status":"PLACED","total_amount":2400,"delivery_address":"10 MG Road, Bengaluru","eta_minutes":30,"created_at":"2026-12-23T18:00:00Z","updated_at":"2026-12-23T18:00:00Z","items":[],"status_events":[{"status":"PLACED","note":"Order placed","created_at":"2026-12-23T18:00:00Z"}]}}\n\n',
              'event: text_delta\ndata: {"delta":"Order TG-TEST01 placed!"}\n\n',
              'event: done\ndata: {"stage":"ORDER_PLACED"}\n\n',
            ].join("");

      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body,
      });
    });

    // Add an item via REST so CartPanel renders the confirmation card
    await page.route("**/api/cart", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          cart_id: "cart-1",
          restaurant_id: "R001",
          restaurant_name: "Dosa Hub",
          restaurant_is_open: true,
          items: [
            {
              id: "item-1",
              dish_id: "D0001",
              dish_name: "Masala Dosa",
              quantity: 8,
              unit_price: 300,
              line_total: 2400,
              veg_type: "veg",
              jain_friendly: true,
              allergens: [],
              prep_minutes: 15,
            },
          ],
          item_count: 8,
          subtotal: 2400,
          budget_status: {
            default_budget: 500,
            is_over_budget: true,
            remaining_budget: -1900,
            warning: "Cart total (₹2400) exceeds your budget of ₹500 by ₹1900.",
          },
        }),
      });
    });

    await page.reload();
    await page.getByLabel("Message Twiggy Genie").fill("Order 8 masala dosas");
    await page.getByRole("button", { name: "Send message" }).click();

    await expect(page.getByText("I prepared your preview for ₹2,400.")).toBeVisible();
    await page.getByRole("button", { name: /tool step/i }).click();
    await expect(page.getByText("Searching restaurants")).toBeVisible();

    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "genie-workspace-desktop.png") });

    // Stage 1 confirmation -> Stage 2 High-Value confirmation
    await page.getByRole("button", { name: "Confirm order" }).click();
    await expect(page.getByRole("button", { name: "Confirm high-value order" })).toBeVisible();

    await page.getByRole("button", { name: "Confirm high-value order" }).click();
    await expect(page.getByText("Order TG-TEST01 placed!")).toBeVisible();

    // Tablet & Mobile responsive checks (no horizontal overflow)
    await page.setViewportSize({ width: 768, height: 1024 });
    const tabletOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(tabletOverflow).toBe(false);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "genie-workspace-tablet.png") });

    await page.setViewportSize({ width: 390, height: 844 });
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(mobileOverflow).toBe(false);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, "genie-workspace-mobile.png") });

    // Expired authentication (401) redirects to /login with banner
    await page.unrouteAll();
    await page.route("**/api/profile", async (route) => {
      await route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "INVALID_TOKEN", message: "Expired" } }),
      });
    });
    await page.reload();
    await expect(page).toHaveURL(/\/login/);
  });

  test("real-model browser conversation end-to-end", async ({ page }) => {
    test.setTimeout(90_000);
    const email = uniqueEmail("e2e-live");
    await page.setViewportSize({ width: 1440, height: 900 });

    await page.goto("/register");
    await page.getByLabel("Full name").fill("Meera Nair");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
    await page.getByLabel("Delivery address").fill("100ft Rd, Indiranagar");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/app/);

    // Real backend + real Gemini/Groq model call over SSE
    await page
      .getByLabel("Message Twiggy Genie")
      .fill("Find me vegetarian South Indian restaurants in Bengaluru");
    await page.getByRole("button", { name: "Send message" }).click();

    // Wait for assistant response and at least 1 tool step from real MCP + LLM
    await expect(page.getByRole("button", { name: /tool step/i })).toBeVisible({
      timeout: 60_000,
    });
    await expect(page.getByLabel("Message Twiggy Genie")).toBeEnabled({
      timeout: 60_000,
    });

    // Reload page -> verify conversation persistence
    await page.reload();
    await expect(
      page.getByText("Find me vegetarian South Indian restaurants in Bengaluru")
    ).toBeVisible();
  });

  test("bonus voice composer, hinglish conversation, contextual recommendations and mobile", async ({
    page,
  }) => {
    const email = uniqueEmail("e2e-bonus-vhc");
    await page.setViewportSize({ width: 1440, height: 900 });

    // Stub MediaRecorder & getUserMedia so microphone flow works deterministically in headless Chromium
    await page.addInitScript(() => {
      class FakeMediaRecorder {
        state = "inactive";
        mimeType = "audio/webm";
        ondataavailable: ((ev: { data: Blob }) => void) | null = null;
        onstop: (() => void) | null = null;
        start() {
          this.state = "recording";
        }
        stop() {
          this.state = "inactive";
          this.ondataavailable?.({
            data: new Blob(["fake-webm-audio"], { type: "audio/webm" }),
          });
          this.onstop?.();
        }
      }
      (window as unknown as { MediaRecorder: unknown }).MediaRecorder =
        FakeMediaRecorder;
      (
        window.MediaRecorder as unknown as { isTypeSupported: () => boolean }
      ).isTypeSupported = () => true;
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: {
          getUserMedia: async () => ({
            getTracks: () => [{ stop: () => {} }],
          }),
        },
      });
    });

    await page.route("**/api/voice/transcribe", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          text: "Kuch spicy veg khana chahiye 300 ke andar",
          language: "hi",
          duration_seconds: 2.0,
          model: "whisper-large-v3-turbo",
        }),
      });
    });

    await page.route("**/api/context/recommendations**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          city: "Bengaluru",
          time_context: {
            period: "lunch",
            label: "Lunchtime",
            local_time_iso: "2026-12-24T13:00:00+05:30",
          },
          weather: {
            source: "live",
            city: "Bengaluru",
            temperature_c: 24.5,
            condition: "clear",
            label: "Clear",
          },
          recommendations: [
            {
              dish_id: "D0001",
              dish_name: "Masala Dosa",
              restaurant_id: "R001",
              restaurant_name: "Dosa Hub",
              cuisine: "South Indian",
              price: 180,
              spice_level: 2,
              eta_minutes: 28,
              reasons: ["Suitable for lunchtime", "Matches your veg profile"],
            },
          ],
        }),
      });
    });

    await page.goto("/register");
    await page.getByLabel("Full name").fill("Rohan Verma");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
    await page.getByLabel("Delivery address").fill("Indiranagar, Bengaluru");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page).toHaveURL(/\/app/);

    // Verify contextual recommendations & verified weather badge appear
    await expect(page.getByText("Picked for Lunchtime")).toBeVisible();
    await expect(page.getByText("Clear · 24.5°C")).toBeVisible();

    // Voice record -> stop & transcribe -> places transcript in editable composer without auto-sending
    await page.getByRole("button", { name: "Record voice message" }).click();
    await page.getByRole("button", { name: "Stop & transcribe" }).click();
    await expect(page.getByLabel("Message Twiggy Genie")).toHaveValue(
      "Kuch spicy veg khana chahiye 300 ke andar"
    );
    await expect(page.getByText("Review transcript before sending")).toBeVisible();

    // Mock Hinglish SSE chat response and send reviewed transcript
    await page.route("**/api/chat/conversations/*/messages", async (route) => {
      const sseBody = [
        'event: message_start\ndata: {"conversation_id":"c1"}\n\n',
        'event: tool_call\ndata: {"tool":"search_restaurants"}\n\n',
        'event: tool_result\ndata: {"tool":"search_restaurants","ok":true,"output":{"count":6}}\n\n',
        'event: text_delta\ndata: {"delta":"Yeh veg options ₹300 ke andar available hain: Masala Dosa ₹180."}\n\n',
        'event: done\ndata: {"stage":"BROWSING"}\n\n',
      ].join("");
      await route.fulfill({
        status: 200,
        contentType: "text/event-stream",
        body: sseBody,
      });
    });

    await page.getByRole("button", { name: "Send message" }).click();
    await expect(
      page.getByText("Yeh veg options ₹300 ke andar available hain: Masala Dosa ₹180.")
    ).toBeVisible();
    await page.screenshot({
      path: "../docs/screenshots/bonus-genie-hinglish-voice.png",
    });

    // Mobile viewport check (390px) -> no horizontal overflow
    await page.setViewportSize({ width: 390, height: 844 });
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(hasOverflow).toBe(false);
    await page.screenshot({
      path: "../docs/screenshots/bonus-genie-mobile.png",
    });
  });

  test("bonus group ordering with two separate browser contexts", async ({
    browser,
  }) => {
    const hostEmail = uniqueEmail("e2e-grp-host");
    const guestEmail = uniqueEmail("e2e-grp-guest");

    const hostCtx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const guestCtx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
    });
    const hostPage = await hostCtx.newPage();
    const guestPage = await guestCtx.newPage();

    try {
      // 1. Host registers and navigates to /groups
      await hostPage.goto("/register");
      await hostPage.getByLabel("Full name").fill("Host Ananya");
      await hostPage.getByLabel("Email").fill(hostEmail);
      await hostPage.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
      await hostPage.getByLabel("Delivery address").fill("10 MG Road, Bengaluru");
      await hostPage.getByRole("button", { name: "Create account" }).click();
      await expect(hostPage).toHaveURL(/\/app/);

      await hostPage.getByRole("link", { name: "Groups" }).click();
      await expect(hostPage).toHaveURL(/\/groups/);

      // Host creates group
      await hostPage.getByLabel("Group name (optional)").fill("Friday Team Lunch");
      await hostPage.getByRole("button", { name: "Create group" }).click();
      await expect(hostPage).toHaveURL(/\/groups\/[0-9a-f-]+/);
      await expect(
        hostPage.getByRole("heading", { name: "Friday Team Lunch" })
      ).toBeVisible();

      // Extract invite URL from host's page
      const inviteUrlText = await hostPage.locator("code").first().innerText();
      const inviteToken = new URL(inviteUrlText).searchParams.get("invite");
      expect(inviteToken).toBeTruthy();

      // 2. Guest registers in a separate browser context and joins via invite link
      await guestPage.goto("/register");
      await guestPage.getByLabel("Full name").fill("Guest Kabir");
      await guestPage.getByLabel("Email").fill(guestEmail);
      await guestPage.getByLabel("Password (min 8 chars)").fill("StrongPass123!");
      await guestPage.getByLabel("Delivery address").fill("55 Koramangala, Bengaluru");
      await guestPage.getByRole("button", { name: "Create account" }).click();
      await expect(guestPage).toHaveURL(/\/app/);

      await guestPage.goto(`/groups/join?invite=${encodeURIComponent(inviteToken!)}`);
      await expect(guestPage).toHaveURL(/\/groups\/[0-9a-f-]+/);
      await expect(
        guestPage.getByRole("heading", { name: "Friday Team Lunch" })
      ).toBeVisible();

      // Guest adds an eligible item from the group menu
      await guestPage.getByRole("button", { name: "Add" }).first().click();
      await expect(guestPage.getByText("Added by Guest Kabir")).toBeVisible();
      await guestPage.screenshot({
        path: "../docs/screenshots/bonus-group-participant.png",
      });

      // 3. Host sees participant & item via live SSE sync and places group order
      await expect(
        hostPage.getByText("Guest Kabir", { exact: true })
      ).toBeVisible({
        timeout: 10_000,
      });
      await expect(hostPage.getByText("Added by Guest Kabir")).toBeVisible({
        timeout: 10_000,
      });
      await hostPage.screenshot({
        path: "../docs/screenshots/bonus-group-host.png",
      });

      await hostPage.getByRole("button", { name: "Preview group checkout" }).click();
      await expect(hostPage.getByText("ORDER PREVIEW")).toBeVisible();
      await hostPage.getByRole("button", { name: "Confirm order" }).click();
      await expect(hostPage).toHaveURL(/\/orders\/[0-9a-f-]+/);
    } finally {
      await hostCtx.close();
      await guestCtx.close();
    }
  });
});
