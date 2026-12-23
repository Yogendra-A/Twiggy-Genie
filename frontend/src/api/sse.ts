export interface ParsedSSEEvent<T = unknown> {
  event: string;
  data: T;
  id?: string;
}

/**
 * Parses a single raw SSE frame (handling CRLF, multiline data:, and optional event/id).
 */
export function parseSSEFrame(rawFrame: string): ParsedSSEEvent | null {
  const lines = rawFrame.replace(/\r\n/g, "\n").split("\n");
  let eventName = "message";
  let eventId: string | undefined;
  const dataLines: string[] = [];

  for (const line of lines) {
    if (!line || line.startsWith(":")) {
      continue;
    }
    const colonIdx = line.indexOf(":");
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx);
    let value = colonIdx === -1 ? "" : line.slice(colonIdx + 1);
    if (value.startsWith(" ")) {
      value = value.slice(1);
    }

    if (field === "event") {
      eventName = value || "message";
    } else if (field === "data") {
      dataLines.push(value);
    } else if (field === "id") {
      eventId = value;
    }
  }

  if (dataLines.length === 0) {
    return null;
  }

  const joined = dataLines.join("\n");
  let parsedData: unknown = joined;
  try {
    parsedData = JSON.parse(joined);
  } catch {
    // Keep raw string when frame payload is plain text
  }

  return {
    event: eventName,
    data: parsedData,
    ...(eventId ? { id: eventId } : {}),
  };
}

/**
 * Consumes a ReadableStream<Uint8Array> from fetch() and dispatches SSE frames progressively.
 */
export async function consumeSSEStream(
  body: ReadableStream<Uint8Array>,
  onEvent: (ev: ParsedSSEEvent) => void,
  signal?: AbortSignal
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      if (signal?.aborted) {
        break;
      }
      const { value, done } = await reader.read();
      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");

      let boundary = buffer.indexOf("\n\n");
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const parsed = parseSSEFrame(frame);
        if (parsed) {
          onEvent(parsed);
        }
        boundary = buffer.indexOf("\n\n");
      }
    }

    const tail = buffer.trim();
    if (tail) {
      const parsed = parseSSEFrame(tail);
      if (parsed) {
        onEvent(parsed);
      }
    }
  } finally {
    reader.releaseLock();
  }
}
