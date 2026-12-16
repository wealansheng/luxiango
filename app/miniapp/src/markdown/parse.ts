import MarkdownIt from 'markdown-it';
import type { Token } from 'markdown-it';
import { safePublicUrl } from '../api/safe-url';

export type RichNode = RichElement | { type: 'text'; text: string };
export interface RichElement {
  type: 'node';
  name: string;
  attrs: Record<string, string>;
  children: RichNode[];
}
export type MarkdownBlock =
  | { type: 'rich'; nodes: RichNode[] }
  | { type: 'code'; language: string; code: string }
  | { type: 'table'; nodes: RichNode[]; width: number };
export interface MarkdownLink { label: string; href: string }
export interface MarkdownDocument { blocks: MarkdownBlock[]; links: MarkdownLink[] }

// MarkdownIt only parses syntax. All displayed nodes and attributes are constructed here.
const markdown = new MarkdownIt({ html: false, linkify: true, breaks: true, maxNesting: 20 });
markdown.linkify.set({ fuzzyEmail: false, fuzzyLink: false });

const styles: Record<string, string> = {
  p: 'margin:0 0 10px;line-height:1.8;overflow-wrap:anywhere;',
  h1: 'font-size:23px;font-weight:700;line-height:1.45;margin:18px 0 10px;',
  h2: 'font-size:21px;font-weight:700;line-height:1.5;margin:16px 0 9px;',
  h3: 'font-size:18px;font-weight:700;line-height:1.5;margin:14px 0 8px;',
  h4: 'font-size:16px;font-weight:700;margin:12px 0 6px;',
  h5: 'font-size:16px;font-weight:700;margin:12px 0 6px;',
  h6: 'font-size:15px;font-weight:700;margin:12px 0 6px;',
  strong: 'font-weight:700;', em: 'font-style:italic;', s: 'text-decoration:line-through;',
  ul: 'margin:8px 0;padding-left:24px;list-style-type:disc;',
  ol: 'margin:8px 0;padding-left:26px;list-style-type:decimal;',
  li: 'margin:5px 0;padding-left:2px;line-height:1.8;',
  blockquote: 'margin:10px 0;padding:9px 14px;border-left:3px solid #9db6de;background:#edf3fc;color:#52647b;',
  code: 'font-family:Consolas,Menlo,monospace;font-size:0.88em;padding:2px 5px;background:#eaf0f8;border-radius:4px;white-space:pre-wrap;',
  pre: 'margin:10px 0;padding:12px;background:#edf2f8;border-radius:10px;white-space:pre-wrap;overflow-wrap:anywhere;',
  table: 'border-collapse:collapse;width:100%;table-layout:fixed;font-size:14px;line-height:1.65;',
  th: 'padding:10px 12px;border:1px solid #dbe4f0;background:#edf3fc;font-weight:600;vertical-align:top;word-break:break-word;',
  td: 'padding:10px 12px;border:1px solid #dbe4f0;vertical-align:top;word-break:break-word;',
  hr: 'margin:16px 0;border:0;border-top:1px solid #dbe4f0;',
};
const allowed = new Set([...Object.keys(styles), 'span', 'br', 'thead', 'tbody', 'tr']);

function element(name: string): RichElement {
  const tag = allowed.has(name) ? name : 'span';
  return { type: 'node', name: tag, attrs: styles[tag] ? { style: styles[tag] } : {}, children: [] };
}
function appendText(nodes: RichNode[], text: string): void {
  if (!text) return;
  const last = nodes[nodes.length - 1];
  if (last?.type === 'text') last.text += text;
  else nodes.push({ type: 'text', text });
}
function textOf(node: RichNode): string {
  return node.type === 'text' ? node.text : node.name === 'br' ? '\n' : node.children.map(textOf).join('');
}
function columns(node: RichNode): number {
  if (node.type === 'text') return 0;
  if (node.name === 'tr') return node.children.filter(child => child.type === 'node' && ['th', 'td'].includes(child.name)).length;
  for (const child of node.children) { const count = columns(child); if (count) return count; }
  return 0;
}

/** Native rich-text nodes preserve nested Markdown without requiring HTML/DOM APIs in WeChat. */
export function parseMarkdown(source: string): MarkdownDocument {
  const codes = new Map<RichElement, { language: string; code: string }>();
  const links = new Map<string, MarkdownLink>();
  const targets = new Map<RichElement, string>();

  function render(tokens: Token[], inList = false): RichNode[] {
    const root = element('span');
    const stack: RichElement[] = [root];
    for (let index = 0; index < tokens.length; index++) {
      const token = tokens[index];
      const current = stack[stack.length - 1];
      if (token.type === 'inline') {
        current.children.push(...render(token.children ?? [], inList || stack.some(node => node.name === 'li')));
      } else if (token.nesting === 1) {
        const node = element(token.type === 'link_open' ? 'span' : token.tag);
        if (token.type === 'link_open') {
          const href = token.attrGet('href');
          if (safePublicUrl(href)) {
            // Native rich-text does not dispatch inline link taps on every platform.
            // Keep the label readable; actual actions are rendered below as native buttons.
            targets.set(node, href);
          }
        }
        if (token.tag === 'ol') {
          const start = String(token.attrGet('start') ?? '');
          if (start && /^\d{1,9}$/.test(start)) node.attrs.start = start;
        }
        if (token.tag === 'td' || token.tag === 'th') {
          const match = /^text-align:(left|center|right)$/.exec(String(token.attrGet('style') ?? ''));
          if (match) node.attrs.style += `text-align:${match[1]};`;
        }
        // Tight lists use hidden paragraph tokens; remove their extra spacing without flattening structure.
        if (token.hidden && token.tag === 'p') node.attrs.style = 'margin:0;line-height:1.8;';
        current.children.push(node);
        stack.push(node);
      } else if (token.nesting === -1) {
        if (stack.length > 1) {
          const node = stack.pop()!;
          const href = targets.get(node);
          if (href && !links.has(href)) links.set(href, { href, label: textOf(node).trim().slice(0, 120) || href });
        }
      } else if (token.type === 'softbreak' || token.type === 'hardbreak') {
        current.children.push(element('br'));
      } else if (token.type === 'code_inline') {
        const node = element('code');
        appendText(node.children, token.content);
        current.children.push(node);
      } else if (token.type === 'fence' || token.type === 'code_block') {
        const pre = element('pre');
        const code = token.content.replace(/\n$/, '');
        const language = token.info.trim().split(/\s+/)[0].replace(/[^A-Za-z0-9_+#.-]/g, '').slice(0, 32);
        appendText(pre.children, code);
        codes.set(pre, { language, code });
        current.children.push(pre);
      } else if (token.type === 'hr') {
        current.children.push(element('hr'));
      } else if (token.type === 'image') {
        // Image alt text remains readable; model-supplied remote URLs never load automatically.
        appendText(current.children, token.content || String(token.attrGet('alt') ?? '') || '图片');
      } else if (token.type === 'text') {
        const text = inList && index === 0 ? token.content.replace(/^\[([ xX])\]\s+/, (_, value: string) => value.toLowerCase() === 'x' ? '☑ ' : '☐ ') : token.content;
        appendText(current.children, text);
      } else if (token.content) {
        appendText(current.children, token.content);
      }
    }
    return root.children;
  }

  const nodes = render(markdown.parse(source.replace(/\r\n?/g, '\n'), {}));
  const blocks: MarkdownBlock[] = nodes.map(node => {
    if (node.type === 'node') {
      const code = codes.get(node);
      if (code) return { type: 'code', ...code };
      if (node.name === 'table') return { type: 'table', nodes: [node], width: Math.max(300, columns(node) * 148) };
    }
    return { type: 'rich', nodes: [node] };
  });
  return { blocks, links: [...links.values()] };
}
