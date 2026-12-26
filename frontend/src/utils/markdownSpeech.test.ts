import { describe, expect, it } from "vitest";
import { markdownToSpeechText } from "./markdownSpeech";

describe("markdownToSpeechText", () => {
  it("strips Markdown headings, bullets, bold, code, and links cleanly", () => {
    const md = [
      "### 1. Chaat Hub 1",
      "##Menu",
      "###2. Dosa Junction 7 ##",
      "- **Mysore Masala Dosa** — ₹343 (veg, 2x)",
      "* *Jain Paneer Tikka* (`D0042`) — ₹280",
      "1. [View Menu](https://twiggy-genie-one-sand.vercel.app/restaurants/R001)",
    ].join("\n");

    const spoken = markdownToSpeechText(md);
    expect(spoken).not.toContain("###");
    expect(spoken).not.toContain("##");
    expect(spoken).not.toContain("**");
    expect(spoken).not.toContain("`");
    expect(spoken).not.toContain("https://");
    expect(spoken).toContain("1. Chaat Hub 1");
    expect(spoken).toContain("Menu");
    expect(spoken).toContain("2. Dosa Junction 7");
    expect(spoken).toContain("Mysore Masala Dosa — ₹343 (veg, 2x)");
    expect(spoken).toContain("Jain Paneer Tikka (D0042) — ₹280");
    expect(spoken).toContain("1. View Menu");
  });

  it("preserves Hinglish text, dietary tags, prices, quantities, and ordinary symbols", () => {
    const md =
      "**Kuch spicy veg khana** ₹300 ke andar: Order #123, 25-30 mins ETA, 100% non-veg free, 2 * 3 = 6, chef's special (jain-friendly).";
    const spoken = markdownToSpeechText(md);
    expect(spoken).toBe(
      "Kuch spicy veg khana ₹300 ke andar: Order #123, 25-30 mins ETA, 100% non-veg free, 2 * 3 = 6, chef's special (jain-friendly)."
    );
  });
});
