import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { getApiBaseUrl } from "../api/client";

const MANDATORY_TOOLS = [
  { name: "search_restaurants", desc: "Filter restaurants by city, cuisine, diet, price, spice, and ETA." },
  { name: "get_menu", desc: "Inspect dishes, prices, allergens, and per-user eligibility." },
  { name: "add_to_cart", desc: "Add eligible dishes with server-side diet and allergen checks." },
  { name: "view_cart", desc: "Inspect current cart items, subtotal, and budget warnings." },
  { name: "preview_order", desc: "Generate an expiring single-use confirmation_id and ETA." },
  { name: "place_order", desc: "Atomically place an order using confirmation_id (plus challenge > ₹2,000)." },
  { name: "track_order", desc: "Retrieve live simulated lifecycle status and events." },
  { name: "cancel_order", desc: "Cancel an owned order while in PLACED or ACCEPTED status." },
];

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <button
      type="button"
      onClick={handleCopy}
      aria-label={label}
      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1 text-xs font-medium text-ink hover:bg-cream"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-leaf" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

export function IntegrationsPage() {
  const baseUrl = getApiBaseUrl();
  const mcpEndpoint = `${baseUrl}/mcp`;
  const evalEndpoint = `${baseUrl}/api/eval/token`;

  const evalCurl = `curl -X POST "${evalEndpoint}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'`;

  const mcpClientConfig = JSON.stringify(
    {
      mcpServers: {
        "twiggy-genie": {
          transport: "streamable-http",
          url: mcpEndpoint,
          headers: {
            Authorization: "Bearer <YOUR_EVAL_OR_LOGIN_TOKEN>",
          },
        },
      },
    },
    null,
    2
  );

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-4 py-8 sm:px-6">
      <div className="rounded-2xl border border-line bg-surface p-6 shadow-sm">
        <h1 className="text-xl font-bold text-ink">Remote MCP Server Integration</h1>
        <p className="mt-1 text-sm text-muted">
          Connect external MCP clients and evaluators to Twiggy Genie using stateless
          Streamable HTTP and Bearer JWT authentication.
        </p>

        <div className="mt-5 grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-line bg-cream/60 p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                MCP Endpoint
              </span>
              <CopyButton text={mcpEndpoint} label="Copy MCP endpoint URL" />
            </div>
            <code className="mt-2 block break-all text-sm font-medium text-ink">
              {mcpEndpoint}
            </code>
          </div>

          <div className="rounded-xl border border-line bg-cream/60 p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wide text-muted">
                Evaluator Token Route
              </span>
              <CopyButton text={evalEndpoint} label="Copy evaluator token URL" />
            </div>
            <code className="mt-2 block break-all text-sm font-medium text-ink">
              POST {evalEndpoint}
            </code>
          </div>
        </div>
      </div>

      <div className="rounded-2xl border border-line bg-surface p-6 shadow-sm">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-ink">
            1. Obtain an isolated evaluator token
          </h2>
          <CopyButton text={evalCurl} label="Copy evaluator curl command" />
        </div>
        <pre className="mt-3 overflow-x-auto rounded-xl bg-ink p-4 text-xs text-cream">
          {evalCurl}
        </pre>

        <div className="mt-5 flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-ink">
            2. External MCP client configuration
          </h2>
          <CopyButton text={mcpClientConfig} label="Copy MCP client config" />
        </div>
        <pre className="mt-3 overflow-x-auto rounded-xl bg-ink p-4 text-xs text-cream">
          {mcpClientConfig}
        </pre>

        <p className="mt-4 text-xs text-muted">
          Optional Windows Inspector check: run{" "}
          <code className="rounded bg-cream px-1.5 py-0.5 text-ink">
            npx.cmd @modelcontextprotocol/inspector
          </code>{" "}
          and select <strong>Streamable HTTP</strong> with header{" "}
          <code className="rounded bg-cream px-1.5 py-0.5 text-ink">
            Authorization: Bearer &lt;token&gt;
          </code>
          .
        </p>
      </div>

      <div className="rounded-2xl border border-line bg-surface p-6 shadow-sm">
        <h2 className="text-base font-semibold text-ink">
          Mandatory MCP Tools (8)
        </h2>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {MANDATORY_TOOLS.map((t) => (
            <div key={t.name} className="rounded-xl border border-line bg-cream/40 p-3">
              <code className="text-xs font-semibold text-coral">{t.name}</code>
              <p className="mt-1 text-xs text-muted">{t.desc}</p>
            </div>
          ))}
        </div>
      </div>
    </main>
  );
}
