/**
 * Converts Markdown-formatted assistant text into clean, natural spoken text
 * for browser SpeechSynthesis while preserving prices, quantities, dietary
 * tags, Hinglish text, and meaningful punctuation in ordinary prose.
 */
export function markdownToSpeechText(markdown: string): string {
  if (!markdown) return "";

  const normalized = markdown.replace(/\r\n?/g, "\n");
  const lines = normalized.split("\n");
  const outLines: string[] = [];

  for (const rawLine of lines) {
    let line = rawLine.trim();
    if (!line) {
      outLines.push("");
      continue;
    }

    // Drop horizontal rules (e.g. ---, ***, ___)
    if (/^([-*_])\1{2,}$/.test(line)) {
      continue;
    }

    // Strip blockquote prefix at line start
    line = line.replace(/^>\s?/, "");

    // Strip Markdown heading markers (standard `### Title` and malformed `###1. Title` / `##Menu`)
    // Preserve single `#` followed by digits (e.g. `#123`) when it's not a heading.
    if (/^#{2,6}(?:\s+|(?=[^\s#]))/.test(line)) {
      line = line.replace(/^#{2,6}\s*/, "").replace(/\s+#+$/, "");
    } else if (/^#\s+/.test(line) || /^#(?=[A-Za-z])/.test(line)) {
      line = line.replace(/^#\s*/, "").replace(/\s+#+$/, "");
    }

    // Strip bullet list markers at line start without touching mid-line hyphens/asterisks
    line = line.replace(/^(?:[-*+]|•)\s+/, "");

    // Inline Markdown cleanup
    line = line
      // Markdown links: [label](url) -> label
      .replace(/\[([^\]]+)\]\((?:https?:\/\/|\/)[^)\s]+\)/g, "$1")
      // Bold (**text** or __text__)
      .replace(/\*\*([^*]+)\*\*/g, "$1")
      .replace(/__([^_]+)__/g, "$1")
      // Italic (*text* or _text_) when not surrounded by spaces (preserves `2 * 3`)
      .replace(/(^|[^\w*])\*([^\s*][^*]*?[^\s*]|[^\s*])\*(?=[^\w*]|$)/g, "$1$2")
      .replace(/(^|[^\w_])_([^\s_][^_]*?[^\s_]|[^\s_])_(?=[^\w_]|$)/g, "$1$2")
      // Strikethrough (~~text~~)
      .replace(/~~([^~]+)~~/g, "$1")
      // Inline code (`text`)
      .replace(/`([^`]+)`/g, "$1");

    const cleaned = line.replace(/[ \t]{2,}/g, " ").trim();
    if (cleaned) {
      outLines.push(cleaned);
    }
  }

  return outLines.join("\n").replace(/\n{3,}/g, "\n\n").trim();
}
