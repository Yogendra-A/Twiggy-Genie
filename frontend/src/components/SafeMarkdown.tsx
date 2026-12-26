import { Fragment, type ReactNode } from "react";

function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|__[^_]+__|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (
      ((part.startsWith("**") && part.endsWith("**")) ||
        (part.startsWith("__") && part.endsWith("__"))) &&
      part.length > 4
    ) {
      return (
        <strong key={idx} className="font-semibold text-ink">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded bg-cream px-1.5 py-0.5 text-xs font-medium text-ink"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function parseHeading(trimmed: string): { level: number; text: string } | null {
  // Standard headings (`# Title` .. `###### Title`)
  const stdMatch = /^(#{1,6})\s+(.+?)(?:\s+#+)?$/.exec(trimmed);
  if (stdMatch) {
    return { level: stdMatch[1].length, text: stdMatch[2].trim() };
  }
  // Malformed headings missing space after `##`–`######` (e.g. `###1. Chaat Hub 1`, `##Menu`)
  const malformedMulti = /^(#{2,6})([^\s#].*?)(?:\s+#+)?$/.exec(trimmed);
  if (malformedMulti) {
    return { level: malformedMulti[1].length, text: malformedMulti[2].trim() };
  }
  // Malformed H1 missing space when followed by a letter (avoids `#123` order refs)
  const malformedH1 = /^(#)([A-Za-z].*?)(?:\s+#+)?$/.exec(trimmed);
  if (malformedH1) {
    return { level: 1, text: malformedH1[2].trim() };
  }
  return null;
}

function renderHeading(level: number, text: string, key: string): ReactNode {
  const inline = renderInline(text);
  switch (level) {
    case 1:
      return (
        <h1 key={key} className="mt-2 mb-1 text-base font-bold text-ink">
          {inline}
        </h1>
      );
    case 2:
      return (
        <h2 key={key} className="mt-2 mb-1 text-[15px] font-bold text-ink">
          {inline}
        </h2>
      );
    case 3:
      return (
        <h3 key={key} className="mt-1.5 mb-0.5 text-sm font-semibold text-ink">
          {inline}
        </h3>
      );
    case 4:
      return (
        <h4 key={key} className="mt-1 mb-0.5 text-sm font-semibold text-ink">
          {inline}
        </h4>
      );
    case 5:
      return (
        <h5 key={key} className="mt-1 mb-0.5 text-xs font-semibold uppercase tracking-wide text-ink">
          {inline}
        </h5>
      );
    default:
      return (
        <h6 key={key} className="mt-1 mb-0.5 text-xs font-semibold text-muted">
          {inline}
        </h6>
      );
  }
}

/**
 * Renders assistant text safely without raw HTML injection.
 */
export function SafeMarkdown({ content }: { content: string }) {
  const lines = content.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let ulItems: string[] = [];
  let olItems: { num: number; text: string }[] = [];

  const flushUl = (keyPrefix: string) => {
    if (ulItems.length === 0) return;
    blocks.push(
      <ul key={keyPrefix} className="my-1.5 list-disc space-y-1 pl-5">
        {ulItems.map((item, i) => (
          <li key={i}>{renderInline(item)}</li>
        ))}
      </ul>
    );
    ulItems = [];
  };

  const flushOl = (keyPrefix: string) => {
    if (olItems.length === 0) return;
    const startNum = olItems[0].num;
    blocks.push(
      <ol
        key={keyPrefix}
        start={startNum !== 1 ? startNum : undefined}
        className="my-1.5 list-decimal space-y-1 pl-5"
      >
        {olItems.map((item, i) => (
          <li key={i}>{renderInline(item.text)}</li>
        ))}
      </ol>
    );
    olItems = [];
  };

  lines.forEach((rawLine, idx) => {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushUl(`ul-${idx}`);
      flushOl(`ol-${idx}`);
      return;
    }

    if (/^([-*_])\1{2,}$/.test(trimmed)) {
      flushUl(`ul-${idx}`);
      flushOl(`ol-${idx}`);
      blocks.push(<hr key={`hr-${idx}`} className="my-2 border-line" />);
      return;
    }

    const heading = parseHeading(trimmed);
    if (heading) {
      flushUl(`ul-${idx}`);
      flushOl(`ol-${idx}`);
      blocks.push(renderHeading(heading.level, heading.text, `h-${idx}`));
      return;
    }

    const ulMatch = /^(?:[-*+]|•)\s+(.+)$/.exec(trimmed);
    if (ulMatch) {
      flushOl(`ol-${idx}`);
      ulItems.push(ulMatch[1]);
      return;
    }

    const olMatch = /^(\d+)[.)]\s+(.+)$/.exec(trimmed);
    if (olMatch) {
      flushUl(`ul-${idx}`);
      olItems.push({ num: Number(olMatch[1]), text: olMatch[2] });
      return;
    }

    flushUl(`ul-${idx}`);
    flushOl(`ol-${idx}`);
    blocks.push(
      <p key={`p-${idx}`} className="leading-relaxed">
        {renderInline(trimmed)}
      </p>
    );
  });

  flushUl("ul-end");
  flushOl("ol-end");

  return <div className="space-y-1.5 text-sm">{blocks}</div>;
}
