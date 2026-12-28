export interface BoldEdit {
  value: string;
  start: number;
  end: number;
}

// List marker or heading sign at the start of a line; bold goes after it
const LINE_START = /^(\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)?)(.*?)(\s*)$/;

/** Makes the selected text bold (`**text**`), or plain again when it already is bold. */
export function toggleBold(value: string, start: number, end: number): BoldEdit {
  // Spaces at the edges stay outside: "** text**" would not be shown as bold
  while (start < end && /\s/.test(value[start])) start += 1;
  while (end > start && /\s/.test(value[end - 1])) end -= 1;
  const selected = value.slice(start, end);

  if (value.slice(start - 2, start) === '**' && value.slice(end, end + 2) === '**') {
    return { value: value.slice(0, start - 2) + selected + value.slice(end + 2), start: start - 2, end: end - 2 };
  }
  if (selected.includes('**')) {
    const plain = selected.replace(/\*\*/g, '');
    return { value: value.slice(0, start) + plain + value.slice(end), start, end: start + plain.length };
  }
  if (!selected) {
    return { value: `${value.slice(0, start)}****${value.slice(end)}`, start: start + 2, end: start + 2 };
  }
  const bold = selected.includes('\n')
    ? selected
        .split('\n')
        .map((line) => line.replace(LINE_START, (_m, lead, text, tail) => (text ? `${lead}**${text}**${tail}` : line)))
        .join('\n')
    : selected.replace(LINE_START, '$1**$2**$3');
  const outer = bold.startsWith('**') && !selected.includes('\n') ? 2 : 0;
  return { value: value.slice(0, start) + bold + value.slice(end), start: start + outer, end: start + bold.length - outer };
}

export const stripBold = (text?: string | null): string => (text || '').replace(/\*\*/g, '');
