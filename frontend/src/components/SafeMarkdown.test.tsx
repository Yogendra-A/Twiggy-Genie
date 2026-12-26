import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SafeMarkdown } from "./SafeMarkdown";

describe("SafeMarkdown", () => {
  it("renders standard headings, bullet lists, numbered lists, bold text, and paragraphs", () => {
    const md = [
      "### 1. Chaat Hub 1",
      "- **Mysore Masala Dosa** — ₹343 (veg)",
      "* Paneer Tikka — ₹250",
      "",
      "1. Confirm your cart",
      "2. Place order with `D0001`",
      "",
      "Enjoy your meal!",
    ].join("\n");

    const html = renderToStaticMarkup(<SafeMarkdown content={md} />);
    expect(html).toContain("<h3");
    expect(html).toContain(">1. Chaat Hub 1</h3>");
    expect(html).toContain("<ul");
    expect(html).toContain("<strong");
    expect(html).toContain("Mysore Masala Dosa</strong> — ₹343 (veg)");
    expect(html).toContain("<ol");
    expect(html).toContain("<li>Confirm your cart</li>");
    expect(html).toContain("<code");
    expect(html).toContain("D0001</code>");
    expect(html).toContain("<p");
    expect(html).toContain("Enjoy your meal!</p>");
  });

  it("handles malformed heading spacing gracefully without breaking #123 references", () => {
    const md = [
      "###1. Chaat Hub 1",
      "##Menu",
      "#Top Picks",
      "#123 is your order reference.",
    ].join("\n");

    const html = renderToStaticMarkup(<SafeMarkdown content={md} />);
    expect(html).toContain(">1. Chaat Hub 1</h3>");
    expect(html).toContain(">Menu</h2>");
    expect(html).toContain(">Top Picks</h1>");
    expect(html).toContain(">#123 is your order reference.</p>");
  });

  it("escapes raw HTML to preserve XSS-safe rendering", () => {
    const md = "### <script>alert(1)</script>\n- <img src=x onerror=alert(1)>";
    const html = renderToStaticMarkup(<SafeMarkdown content={md} />);
    expect(html).not.toContain("<script>");
    expect(html).not.toContain("<img");
    expect(html).toContain("&lt;script&gt;alert(1)&lt;/script&gt;");
    expect(html).toContain("&lt;img src=x onerror=alert(1)&gt;");
  });
});
