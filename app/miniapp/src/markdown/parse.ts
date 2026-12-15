import { safeSourceUrl } from '../api/sources';

export interface MarkdownSpan {
  text: string;
  bold?: boolean;
  italic?: boolean;
  strike?: boolean;
  code?: boolean;
  href?: string;
}

export interface MarkdownListItem {
  marker: string;
  ordered: boolean;
  depth: number;
  spans: MarkdownSpan[];
}

export type MarkdownAlign = 'left' | 'center' | 'right';

export type MarkdownBlock =
  | { type: 'paragraph'; spans: MarkdownSpan[] }
  | { type: 'heading'; level: 1 | 2 | 3 | 4 | 5 | 6; spans: MarkdownSpan[] }
  | { type: 'code'; language: string; code: string }
  | { type: 'list'; items: MarkdownListItem[] }
  | { type: 'quote'; spans: MarkdownSpan[] }
  | { type: 'table'; align: MarkdownAlign[]; header: MarkdownSpan[][]; rows: MarkdownSpan[][][] }
  | { type: 'divider' };

interface SpanStyle {
  bold?: boolean;
  italic?: boolean;
  strike?: boolean;
  code?: boolean;
}

interface FenceOpen {
  char: string;
  length: number;
  language: string;
}

interface ListMarker {
  indent: number;
  token: string;
  ordered: boolean;
  content: string;
}

interface LinkMatch {
  label: string;
  dest: string;
  end: number;
}

const MAX_INLINE_DEPTH = 8;

function isWordChar(ch: string): boolean {
  return /[A-Za-z0-9]/.test(ch);
}

function pushSpan(out: MarkdownSpan[], text: string, style: SpanStyle, href?: string): void {
  if (!text) return;
  const last = out[out.length - 1];
  if (last && last.href === href && !!last.bold === !!style.bold && !!last.italic === !!style.italic
    && !!last.strike === !!style.strike && !!last.code === !!style.code) {
    last.text += text;
    return;
  }
  const span: MarkdownSpan = { text };
  if (style.bold) span.bold = true;
  if (style.italic) span.italic = true;
  if (style.strike) span.strike = true;
  if (style.code) span.code = true;
  if (href) span.href = href;
  out.push(span);
}

function concatSpans(left: MarkdownSpan[], right: MarkdownSpan[]): MarkdownSpan[] {
  const out: MarkdownSpan[] = left.map(span => ({ ...span }));
  for (const span of right) {
    pushSpan(out, span.text, { bold: span.bold, italic: span.italic, strike: span.strike, code: span.code }, span.href);
  }
  return out;
}

function unescapeMarkdown(value: string): string {
  return value.replace(/\\([\\`*_{}\[\]()#+\-.!>~|])/g, '$1');
}

function sanitizeHref(raw: string): string | undefined {
  const value = unescapeMarkdown(raw.trim());
  return value && safeSourceUrl(value) ? value : undefined;
}

function findCodeClose(source: string, from: number, ticks: number): number {
  let i = from;
  while (i < source.length) {
    if (source[i] === '`') {
      let run = 0;
      while (source[i + run] === '`') run++;
      if (run === ticks) return i;
      i += run;
      continue;
    }
    i++;
  }
  return -1;
}

/** Returns the start of the closing delimiter run that should be consumed. */
function findEmphasisClose(source: string, from: number, marker: string, length: number): number {
  let i = from;
  while (i < source.length) {
    const ch = source[i];
    if (ch === '\\') { i += 2; continue; }
    if (ch === '`') {
      let ticks = 0;
      while (source[i + ticks] === '`') ticks++;
      const close = findCodeClose(source, i + ticks, ticks);
      i = close >= 0 ? close + ticks : i + ticks;
      continue;
    }
    if (ch === marker) {
      let run = 0;
      while (source[i + run] === marker) run++;
      let closeIndex = -1;
      if (length === 1) {
        if (run === 1) closeIndex = i;
        else if (run >= 3) closeIndex = i + run - 1;
      } else if (run >= length) {
        closeIndex = i + run - length;
      }
      if (closeIndex > from && closeIndex + length <= source.length) {
        const previous = source[closeIndex - 1] ?? '';
        const next = source[closeIndex + length] ?? '';
        const rightFlanking = previous !== '' && !/\s/.test(previous);
        const intraword = marker === '_' && isWordChar(previous) && isWordChar(next);
        if (rightFlanking && !intraword) return closeIndex;
      }
      i += run;
      continue;
    }
    i++;
  }
  return -1;
}

function parseLinkAt(source: string, open: number): LinkMatch | null {
  let depth = 0;
  let labelEnd = -1;
  for (let i = open; i < source.length; i++) {
    const ch = source[i];
    if (ch === '\\') { i++; continue; }
    if (ch === '`') {
      let ticks = 0;
      while (source[i + ticks] === '`') ticks++;
      const close = findCodeClose(source, i + ticks, ticks);
      i = close >= 0 ? close + ticks - 1 : i + ticks - 1;
      continue;
    }
    if (ch === '[') { depth++; continue; }
    if (ch === ']') {
      depth--;
      if (depth === 0) { labelEnd = i; break; }
    }
  }
  if (labelEnd < 0 || source[labelEnd + 1] !== '(') return null;
  let parens = 0;
  let close = -1;
  for (let i = labelEnd + 1; i < source.length; i++) {
    const ch = source[i];
    if (ch === '\\') { i++; continue; }
    if (ch === '(') parens++;
    else if (ch === ')') {
      parens--;
      if (parens === 0) { close = i; break; }
    }
  }
  if (close < 0) return null;
  let dest = source.slice(labelEnd + 2, close).trim();
  if (dest.startsWith('<')) {
    const end = dest.indexOf('>');
    if (end > 0) dest = dest.slice(1, end);
  } else {
    const space = dest.search(/\s/);
    if (space >= 0) dest = dest.slice(0, space);
  }
  return { label: source.slice(open + 1, labelEnd), dest, end: close + 1 };
}

function countChar(value: string, target: string): number {
  let count = 0;
  for (const ch of value) if (ch === target) count++;
  return count;
}

function trimUrl(value: string): string {
  let result = value;
  while (/[.,;:!?'"”’]$/.test(result)) result = result.slice(0, -1);
  while (/[，。；：！？、）】》]$/.test(result)) result = result.slice(0, -1);
  while (result.endsWith(')') && countChar(result, ')') > countChar(result, '(')) result = result.slice(0, -1);
  return result;
}

export function parseInline(source: string, style: SpanStyle = {}, href?: string, depth = 0): MarkdownSpan[] {
  const out: MarkdownSpan[] = [];
  if (!source) return out;
  if (depth > MAX_INLINE_DEPTH) { pushSpan(out, source, style, href); return out; }
  let buffer = '';
  const flush = () => {
    if (buffer) { pushSpan(out, buffer, style, href); buffer = ''; }
  };
  let i = 0;
  while (i < source.length) {
    const ch = source[i];
    if (ch === '\\' && i + 1 < source.length && /[\\`*_{}\[\]()#+\-.!>~|]/.test(source[i + 1])) {
      buffer += source[i + 1]; i += 2; continue;
    }
    if (ch === '\n') { buffer += '\n'; i++; continue; }
    if (ch === '`') {
      let run = 0;
      while (source[i + run] === '`') run++;
      const close = findCodeClose(source, i + run, run);
      if (close >= 0) {
        flush();
        let code = source.slice(i + run, close);
        if (code.length >= 2 && code.startsWith(' ') && code.endsWith(' ') && /[^ ]/.test(code)) code = code.slice(1, -1);
        pushSpan(out, code, { ...style, code: true }, href);
        i = close + run;
        continue;
      }
      buffer += source.slice(i, i + run); i += run; continue;
    }
    if (ch === '<') {
      const br = /^<br\s*\/?>/i.exec(source.slice(i));
      if (br) { buffer += '\n'; i += br[0].length; continue; }
      const auto = /^<((?:https?:\/\/)[^\s<>]+)>/i.exec(source.slice(i));
      if (auto) {
        flush();
        pushSpan(out, auto[1], style, sanitizeHref(auto[1]) ?? href);
        i += auto[0].length; continue;
      }
      buffer += ch; i++; continue;
    }
    if (ch === '!' && source[i + 1] === '[') {
      const match = parseLinkAt(source, i + 1);
      if (match) {
        flush();
        out.push(...parseInline(match.label || '图片', style, href ?? sanitizeHref(match.dest), depth + 1));
        i = match.end; continue;
      }
      buffer += ch; i++; continue;
    }
    if (ch === '[') {
      const match = parseLinkAt(source, i);
      if (match) {
        flush();
        out.push(...parseInline(match.label, style, href ?? sanitizeHref(match.dest), depth + 1));
        i = match.end; continue;
      }
      buffer += ch; i++; continue;
    }
    if ((ch === 'h' || ch === 'H') && (i === 0 || !isWordChar(source[i - 1]))) {
      const url = /^https?:\/\/[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+/i.exec(source.slice(i));
      if (url) {
        const value = trimUrl(url[0]);
        const target = value ? sanitizeHref(value) : undefined;
        if (target) {
          flush();
          pushSpan(out, value, style, target);
          i += value.length; continue;
        }
      }
    }
    if (ch === '*' || ch === '_' || ch === '~') {
      let run = 0;
      while (source[i + run] === ch) run++;
      const next = source[i + run] ?? '';
      const prev = source[i - 1] ?? '';
      const canOpen = next !== '' && !/\s/.test(next) && !(ch === '_' && isWordChar(prev) && isWordChar(next));
      if (canOpen) {
        let length = 0;
        let nextStyle: SpanStyle = style;
        if (ch === '~') {
          if (run >= 2) { length = 2; nextStyle = { ...style, strike: true }; }
        } else if (run >= 3) {
          length = 3; nextStyle = { ...style, bold: true, italic: true };
        } else if (run >= 2) {
          length = 2; nextStyle = { ...style, bold: true };
        } else {
          length = 1; nextStyle = { ...style, italic: true };
        }
        if (length > 0) {
          const close = findEmphasisClose(source, i + length, ch, length);
          if (close >= 0) {
            flush();
            out.push(...parseInline(source.slice(i + length, close), nextStyle, href, depth + 1));
            i = close + length; continue;
          }
        }
      }
      buffer += source.slice(i, i + run); i += run; continue;
    }
    buffer += ch; i++;
  }
  flush();
  return out;
}

function matchFenceOpen(line: string): FenceOpen | null {
  const match = /^ {0,3}(`{3,}|~{3,})[ \t]*(.*)$/.exec(line);
  if (!match) return null;
  const marker = match[1];
  const info = match[2].trim();
  if (marker[0] === '`' && info.includes('`')) return null;
  const language = (info.split(/\s+/)[0] ?? '').replace(/[^A-Za-z0-9_+#.-]/g, '').slice(0, 32);
  return { char: marker[0], length: marker.length, language };
}

function isDivider(line: string): boolean {
  const trimmed = line.trim();
  return /^(?:\*[ \t]*){3,}$/.test(trimmed) || /^(?:-[ \t]*){3,}$/.test(trimmed) || /^(?:_[ \t]*){3,}$/.test(trimmed);
}

function matchListItem(line: string): ListMarker | null {
  const match = /^([ \t]*)([-+*]|\d{1,9}[.)])(?:[ \t]+(.*))?$/.exec(line);
  if (!match) return null;
  let indent = 0;
  for (const ch of match[1]) indent += ch === '\t' ? 4 : 1;
  const token = match[2];
  return { indent, token, ordered: /^\d/.test(token), content: match[3] ?? '' };
}

function splitTableRow(line: string): string[] {
  let value = line.trim();
  if (value.startsWith('|')) value = value.slice(1);
  if (value.endsWith('|') && !value.endsWith('\\|')) value = value.slice(0, -1);
  const cells: string[] = [];
  let current = '';
  for (let i = 0; i < value.length; i++) {
    const ch = value[i];
    if (ch === '\\' && i + 1 < value.length) { current += ch + value[i + 1]; i++; continue; }
    if (ch === '|') { cells.push(current); current = ''; continue; }
    current += ch;
  }
  cells.push(current);
  return cells;
}

function isTableDelimiter(line: string): boolean {
  if (!line.includes('|')) return false;
  const cells = splitTableRow(line);
  return cells.length > 0 && cells.every(cell => /^:?-{1,}:?$/.test(cell.trim()));
}

function isTableStart(lines: string[], index: number): boolean {
  return lines[index].includes('|') && index + 1 < lines.length && isTableDelimiter(lines[index + 1]);
}

function alignment(cell: string): MarkdownAlign {
  const value = cell.trim();
  if (value.startsWith(':') && value.endsWith(':')) return 'center';
  if (value.endsWith(':')) return 'right';
  return 'left';
}

function startsBlock(lines: string[], index: number): boolean {
  const line = lines[index];
  return !!matchFenceOpen(line)
    || /^ {0,3}#{1,6}(?:[ \t]|$)/.test(line)
    || isDivider(line)
    || /^ {0,3}>/.test(line)
    || !!matchListItem(line)
    || isTableStart(lines, index);
}

function parseList(lines: string[], start: number): { block: MarkdownBlock | null; next: number } {
  const items: MarkdownListItem[] = [];
  const indents: number[] = [];
  let current: MarkdownListItem | null = null;
  let topOrdered: boolean | null = null;
  let i = start;
  while (i < lines.length) {
    const raw = lines[i];
    if (!raw.trim()) {
      let k = i + 1;
      while (k < lines.length && !lines[k].trim()) k++;
      if (k < lines.length && matchListItem(lines[k])) { i = k; continue; }
      break;
    }
    const item = matchListItem(raw);
    if (item) {
      while (indents.length && item.indent < indents[indents.length - 1]) indents.pop();
      if (!indents.length || item.indent > indents[indents.length - 1]) indents.push(item.indent);
      const depth = indents.length - 1;
      if (depth === 0) {
        if (topOrdered === null) topOrdered = item.ordered;
        else if (item.ordered !== topOrdered) break;
      }
      let marker = item.ordered ? item.token.replace(/\)$/, '.') : '•';
      let content = item.content;
      const task = /^\[([ xX])\](?:[ \t]+|$)/.exec(content);
      if (task) {
        marker = task[1].toLowerCase() === 'x' ? '☑' : '☐';
        content = content.slice(task[0].length);
      }
      const entry: MarkdownListItem = { marker, ordered: item.ordered && !task, depth, spans: parseInline(content.trim()) };
      items.push(entry);
      current = entry;
      i++;
      continue;
    }
    if (matchFenceOpen(raw) || isDivider(raw) || /^ {0,3}#{1,6}(?:[ \t]|$)/.test(raw)
      || /^ {0,3}>/.test(raw) || isTableStart(lines, i)) break;
    if (current) {
      const extra = parseInline(raw.trim());
      current.spans = concatSpans(current.spans, [{ text: '\n' }, ...extra]);
      i++;
      continue;
    }
    break;
  }
  return { block: items.length ? { type: 'list', items } : null, next: i };
}

/**
 * Parses chat Markdown into a render tree. Fenced code blocks and inline
 * constructs tolerate missing closing markers so partially streamed answers
 * can render immediately.
 */
export function parseMarkdown(input: string): MarkdownBlock[] {
  const lines = input.replace(/\r\n?/g, '\n').split('\n');
  const blocks: MarkdownBlock[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const fence = matchFenceOpen(line);
    if (fence) {
      let j = i + 1;
      let closed = false;
      for (; j < lines.length; j++) {
        const close = /^ {0,3}(`{3,}|~{3,})[ \t]*$/.exec(lines[j]);
        if (close && close[1][0] === fence.char && close[1].length >= fence.length) { closed = true; break; }
      }
      const code = (closed ? lines.slice(i + 1, j) : lines.slice(i + 1)).join('\n');
      blocks.push({ type: 'code', language: fence.language, code });
      i = closed ? j + 1 : lines.length;
      continue;
    }
    const heading = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$/.exec(line);
    if (heading) {
      const text = (heading[2] ?? '').replace(/[ \t]+#+[ \t]*$/, '');
      blocks.push({ type: 'heading', level: heading[1].length as 1 | 2 | 3 | 4 | 5 | 6, spans: parseInline(text) });
      i++;
      continue;
    }
    if (isDivider(line)) { blocks.push({ type: 'divider' }); i++; continue; }
    if (/^ {0,3}>/.test(line)) {
      let spans: MarkdownSpan[] = [];
      while (i < lines.length) {
        const quoted = /^ {0,3}>[ \t]?(.*)$/.exec(lines[i]);
        if (!quoted) break;
        let content = quoted[1];
        while (/^ {0,3}>/.test(content)) content = content.replace(/^ {0,3}>[ \t]?/, '');
        if (!content.trim()) {
          if (spans.length) spans = concatSpans(spans, [{ text: '\n' }]);
        } else {
          if (spans.length) spans = concatSpans(spans, [{ text: '\n' }]);
          spans = concatSpans(spans, parseInline(content.trim()));
        }
        i++;
      }
      if (spans.length) blocks.push({ type: 'quote', spans });
      continue;
    }
    if (matchListItem(line)) {
      const parsed = parseList(lines, i);
      if (parsed.block) blocks.push(parsed.block);
      i = parsed.next;
      continue;
    }
    if (isTableStart(lines, i)) {
      const headerCells = splitTableRow(lines[i]);
      const delimiterCells = splitTableRow(lines[i + 1]);
      const align = headerCells.map((_, index) => alignment(delimiterCells[index] ?? ''));
      const header = headerCells.map(cell => parseInline(cell.trim()));
      const rows: MarkdownSpan[][][] = [];
      let j = i + 2;
      while (j < lines.length && lines[j].trim() && lines[j].includes('|') && !matchFenceOpen(lines[j])) {
        const cells = splitTableRow(lines[j]);
        const row: MarkdownSpan[][] = [];
        for (let column = 0; column < headerCells.length; column++) row.push(parseInline((cells[column] ?? '').trim()));
        rows.push(row);
        j++;
      }
      blocks.push({ type: 'table', align, header, rows });
      i = j;
      continue;
    }
    if (i + 1 < lines.length && /^ {0,3}(=+|-+)[ \t]*$/.test(lines[i + 1])) {
      blocks.push({ type: 'heading', level: lines[i + 1].trim()[0] === '=' ? 1 : 2, spans: parseInline(line.trim()) });
      i += 2;
      continue;
    }
    const parts = [line.trim()];
    let j = i + 1;
    while (j < lines.length && lines[j].trim() && !startsBlock(lines, j)) {
      if (j + 1 < lines.length && /^ {0,3}(=+|-+)[ \t]*$/.test(lines[j + 1])) break;
      parts.push(lines[j].trim());
      j++;
    }
    blocks.push({ type: 'paragraph', spans: parseInline(parts.join('\n')) });
    i = j;
  }
  return blocks;
}
