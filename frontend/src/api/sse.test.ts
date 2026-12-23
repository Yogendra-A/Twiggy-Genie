import { describe, expect, it } from "vitest";

import { consumeSSEStream, parseSSEFrame, type ParsedSSEEvent } from "./sse";

describe("SSE frame parser and chunked stream consumer", () => {
  it("parses multiline data and CRLF frames", () => {
    const raw = 'event: text_delta\r\nid: 42\r\ndata: {"delta":\r\ndata: "hello"}';
    const parsed = parseSSEFrame(raw);
    expect(parsed).toEqual({
      event: "text_delta",
      id: "42",
      data: { delta: "hello" },
    });
  });

  it("consumes partial chunks progressively", async () => {
    const encoder = new TextEncoder();
    const chunks = [
      'event: message_start\ndata: {"conversation_id":"c1"}\n',
      '\nevent: tool_call\ndata: {"tool":"search_restaurants"}\n\n',
      'event: done\ndata: {"stage":"BROWSING"}\n\n',
    ];
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) {
          controller.enqueue(encoder.encode(chunk));
        }
        controller.close();
      },
    });

    const events: ParsedSSEEvent[] = [];
    await consumeSSEStream(stream, (ev) => events.push(ev));

    expect(events.map((e) => e.event)).toEqual([
      "message_start",
      "tool_call",
      "done",
    ]);
    expect(events[1].data).toEqual({ tool: "search_restaurants" });
  });
});
