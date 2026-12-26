// Tiny, safe markdown: **bold**, bullet/numbered lists and line breaks. No HTML injection possible
// (everything is rendered as React text nodes).
import { Fragment, type ReactElement } from "react";

function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : <Fragment key={i}>{part}</Fragment>,
  );
}

// No emoji in the interface: the model is told not to use them, and any that slip through are removed here.
const EMOJI = /[\p{Extended_Pictographic}\u{FE0F}\u{200D}\u{20E3}]/gu;
export const stripEmoji = (t: string) => t.replace(EMOJI, "").replace(/[ \t]{2,}/g, " ");

export default function Markdown({ text }: { text: string }) {
  const lines = stripEmoji(text).replace(/\r/g, "").split("\n");
  const blocks: ReactElement[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(<ul key={`l${blocks.length}`}>{list.map((li, i) => <li key={i}>{inline(li)}</li>)}</ul>);
      list = [];
    }
  };
  lines.forEach((raw) => {
    const line = raw.trim();
    const m = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (m) {
      list.push(m[1]);
      return;
    }
    flush();
    if (line) blocks.push(<p key={`p${blocks.length}`}>{inline(line.replace(/^#+\s*/, ""))}</p>);
  });
  flush();
  return <div className="md">{blocks}</div>;
}
