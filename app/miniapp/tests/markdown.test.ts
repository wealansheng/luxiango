import assert from 'node:assert/strict';
import test from 'node:test';
import { parseMarkdown } from '../src/markdown/parse';
import type { MarkdownDocument, RichElement, RichNode } from '../src/markdown/parse';
import { ChatSession } from '../src/api/session';
import type { ChatRequest, StreamCallbacks } from '../src/types/chat';

function nodeText(node: RichNode): string {
  return node.type === 'text' ? node.text : node.name === 'br' ? '\n' : node.children.map(nodeText).join('');
}
function elements(document: MarkdownDocument): RichElement[] {
  const output: RichElement[] = [];
  function visit(node: RichNode) {
    if (node.type === 'text') return;
    output.push(node);
    node.children.forEach(visit);
  }
  document.blocks.forEach(block => { if (block.type !== 'code') block.nodes.forEach(visit); });
  return output;
}
function text(document: MarkdownDocument): string {
  return document.blocks.map(block => block.type === 'code' ? block.code : block.nodes.map(nodeText).join('')).join('\n');
}

test('CommonMark handles nested emphasis, adjacent formatting, escaped markers and inline code', () => {
  const document = parseMarkdown('**粗体中的 *斜体* 和 `代码`**；***两者***；\\*原样\\*；snake_case_name；~~删除~~');
  const nodes = elements(document);
  const bold = nodes.find(node => node.name === 'strong' && nodeText(node).startsWith('粗体中的'))!;
  assert.ok(bold.children.some(child => child.type === 'node' && child.name === 'em'));
  assert.ok(bold.children.some(child => child.type === 'node' && child.name === 'code'));
  assert.ok(nodes.some(node => node.name === 's' && nodeText(node) === '删除'));
  assert.ok(nodes.some(node => node.name === 'strong' && nodeText(node) === '两者'));
  assert.match(text(document), /\*原样\*；snake_case_name/);
});

test('nested lists keep parent-child structure and non-default ordered starts', () => {
  const document = parseMarkdown('3. 第一项\n   - 子项\n     1. 孙项\n   - 子项二\n4. 第二项');
  const nodes = elements(document);
  const ordered = nodes.find(node => node.name === 'ol')!;
  assert.equal(ordered.attrs.start, '3');
  const parent = ordered.children.find(node => node.type === 'node' && node.name === 'li') as RichElement;
  const nested = parent.children.find(node => node.type === 'node' && node.name === 'ul') as RichElement;
  assert.ok(nested);
  assert.ok(nodes.filter(node => node.name === 'ol').length === 2);
  assert.match(nodeText(parent), /第一项.*子项.*孙项/s);
  assert.match(text(document), /第二项/);
});

test('quotes preserve headings, paragraphs and nested lists rather than flattening them', () => {
  const document = parseMarkdown('> ## 注意事项\n>\n> 第一段 **说明**\n>\n> - 检查站名\n>   - 核对方向\n\n后续正文');
  const quote = elements(document).find(node => node.name === 'blockquote')!;
  assert.ok(quote.children.some(node => node.type === 'node' && node.name === 'h2'));
  assert.ok(quote.children.some(node => node.type === 'node' && node.name === 'ul'));
  assert.match(nodeText(quote), /注意事项.*检查站名.*核对方向/s);
  assert.match(text(document), /后续正文/);
});

test('fenced, unclosed, indented and nested code preserve whitespace and literal markup', () => {
  const source = '```ts\n  const x = "**原样**";\n\n    console.log(x);\n```';
  assert.deepEqual(parseMarkdown(source).blocks[0], { type: 'code', language: 'ts', code: '  const x = "**原样**";\n\n    console.log(x);' });
  assert.deepEqual(parseMarkdown('```js\nconst x = 1').blocks[0], { type: 'code', language: 'js', code: 'const x = 1' });
  assert.deepEqual(parseMarkdown('    <script>literal</script>').blocks[0], { type: 'code', language: '', code: '<script>literal</script>' });
  const nested = elements(parseMarkdown('> ```js\n> const x = 1;\n> ```'));
  assert.ok(nested.some(node => node.name === 'pre' && nodeText(node) === 'const x = 1;'));
});

test('tables keep consistent columns, alignment and escaped pipes for horizontal scrolling', () => {
  const table = parseMarkdown('| 站点 | 备注 | 耗时 |\n| :--- | :---: | ---: |\n| A \\| B | **可换乘** | `10` |').blocks[0];
  assert.equal(table.type, 'table');
  if (table.type !== 'table') return;
  assert.equal(table.width, 444);
  const nodes = elements({ blocks: [table], links: [] });
  const cells = nodes.filter(node => node.name === 'td');
  assert.equal(nodeText(cells[0]), 'A | B');
  assert.match(cells[1].attrs.style, /text-align:center/);
  assert.match(cells[2].attrs.style, /text-align:right/);
  assert.ok(cells[1].children.some(node => node.type === 'node' && node.name === 'strong'));
});

test('entities decode once, setext headings and line breaks retain their meaning', () => {
  const document = parseMarkdown('标题\n===\n\n&#x4E2D;&#25991; &amp; &lt;tag&gt;\n第二行  \n第三行\n\n---');
  assert.ok(elements(document).some(node => node.name === 'h1'));
  assert.ok(elements(document).some(node => node.name === 'hr'));
  assert.match(text(document), /中文 & <tag>\n第二行\n第三行/);
});

test('reference links resolve through definitions, preserve formatting and deduplicate destinations', () => {
  const document = parseMarkdown('[**运营方**][notice] 与 [查看公告](https://example.com/a)\n\n[notice]: https://example.com/a "官方公告"');
  assert.deepEqual(document.links, [{ href: 'https://example.com/a', label: '运营方' }]);
  assert.ok(elements(document).some(node => node.name === 'strong' && nodeText(node) === '运营方'));
  assert.deepEqual(parseMarkdown('访问 https://example.com/path。').links, [{ href: 'https://example.com/path', label: 'https://example.com/path' }]);
});

test('unsafe URLs, HTML, image URLs and injected attributes cannot create executable or tracking nodes', () => {
  const document = parseMarkdown('<script>alert(1)</script>\n\n<img src=x onerror=alert(1)>\n\n[危险](javascript:alert(1)) [本机](http://127.0.0.1/x) ![地图](https://example.com/tracker.png)');
  assert.deepEqual(document.links, []);
  assert.ok(elements(document).every(node => !['script', 'iframe', 'img', 'a', 'input'].includes(node.name)));
  assert.ok(elements(document).every(node => Object.keys(node.attrs).every(key => key === 'style' || key === 'start')));
  assert.match(text(document), /<script>/);
  assert.match(text(document), /地图/);
});

test('task markers stay textual and all streaming prefixes remain renderable', () => {
  assert.match(text(parseMarkdown('- [x] 已完成\n- [ ] 待办')), /☑ 已完成.*☐ 待办/s);
  const source = '## 路线\n\n从**人民广场**出发\n\n1. 乘坐地铁\n   - 核对方向\n\n```text\n虹桥火车站\n```\n\n| 线路 | 时长 |\n| --- | --- |\n| 2号线 | 30分钟 |\n\n[公告](https://example.com/a)';
  for (let end = 0; end <= source.length; end++) {
    const document = parseMarkdown(source.slice(0, end));
    assert.doesNotThrow(() => JSON.stringify(document));
    assert.ok(document.blocks.every(block => ['rich', 'code', 'table'].includes(block.type)));
  }
  assert.match(text(parseMarkdown('从**人民')), /从\*\*人民/);
  assert.ok(elements(parseMarkdown('从**人民广场**出发')).some(node => node.name === 'strong' && nodeText(node) === '人民广场'));
});

test('rendering does not replace the original Markdown in session history', () => {
  const requests: ChatRequest[] = [], handlers: StreamCallbacks[] = [];
  const session = new ChatSession((request, callbacks) => { requests.push(request); handlers.push(callbacks); return { abort() {} }; });
  session.send('如何出行');
  handlers[0].onEvent({ type: 'answer_delta', content: '**乘坐' });
  parseMarkdown(session.turns[0].assistant);
  handlers[0].onEvent({ type: 'answer_delta', content: '地铁**\n\n1. 上车' });
  parseMarkdown(session.turns[0].assistant);
  handlers[0].onEvent({ type: 'done' });
  session.send('继续');
  assert.equal(requests[1].messages[1].content, '**乘坐地铁**\n\n1. 上车');
  assert.deepEqual(parseMarkdown(' \n\n'), { blocks: [], links: [] });
});
