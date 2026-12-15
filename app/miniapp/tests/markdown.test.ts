import assert from 'node:assert/strict';
import test from 'node:test';
import { parseInline, parseMarkdown } from '../src/markdown/parse';

test('inline formatting covers bold, italic, strike, code and links', () => {
  const spans = parseInline('**粗体** 与 *斜体*、~~删除~~、`code`、[链接](https://example.com/a)');
  assert.deepEqual(spans, [
    { text: '粗体', bold: true },
    { text: ' 与 ' },
    { text: '斜体', italic: true },
    { text: '、' },
    { text: '删除', strike: true },
    { text: '、' },
    { text: 'code', code: true },
    { text: '、' },
    { text: '链接', href: 'https://example.com/a' },
  ]);
});

test('nested emphasis, escapes and snake_case stay readable', () => {
  assert.deepEqual(parseInline('**粗体中的 *斜体* 和 `代码`**'), [
    { text: '粗体中的 ', bold: true },
    { text: '斜体', bold: true, italic: true },
    { text: ' 和 ', bold: true },
    { text: '代码', bold: true, code: true },
  ]);
  assert.deepEqual(parseInline('***两者***'), [{ text: '两者', bold: true, italic: true }]);
  assert.deepEqual(parseInline('**粗体 *斜体***'), [
    { text: '粗体 ', bold: true },
    { text: '斜体', bold: true, italic: true },
  ]);
  assert.deepEqual(parseInline('*斜体 **粗体***'), [
    { text: '斜体 ', italic: true },
    { text: '粗体', bold: true, italic: true },
  ]);
  assert.deepEqual(parseInline('snake_case_name'), [{ text: 'snake_case_name' }]);
  assert.deepEqual(parseInline('\\*不斜体\\* 与 `**不粗体**`'), [{ text: '*不斜体* 与 ' }, { text: '**不粗体**', code: true }]);
});

test('lists keep order, task markers and nesting depth', () => {
  const blocks = parseMarkdown('- 第一项\n- 第二项\n  1. 子项\n  2. 子项二\n- [x] 已完成\n- [ ] 待办\n\n3. 第三项');
  const first = blocks[0];
  assert.equal(first.type, 'list');
  if (first.type !== 'list') return;
  assert.deepEqual(first.items.map(item => item.marker), ['•', '•', '1.', '2.', '☑', '☐']);
  assert.deepEqual(first.items.map(item => item.depth), [0, 0, 1, 1, 0, 0]);
  assert.deepEqual(first.items.map(item => item.spans.map(span => span.text).join('')), ['第一项', '第二项', '子项', '子项二', '已完成', '待办']);
  const second = blocks[1];
  assert.equal(second.type, 'list');
  if (second.type !== 'list') return;
  assert.equal(second.items[0].marker, '3.');
});

test('code blocks preserve content, language and tolerate a missing closing fence', () => {
  const blocks = parseMarkdown('说明：\n\n```ts\nconst a = 1;\nconsole.log(a);\n```\n\n结尾');
  assert.equal(blocks.length, 3);
  assert.deepEqual(blocks[1], { type: 'code', language: 'ts', code: 'const a = 1;\nconsole.log(a);' });
  assert.deepEqual(parseMarkdown('```js\nconst a = 1'), [{ type: 'code', language: 'js', code: 'const a = 1' }]);
  assert.deepEqual(parseMarkdown('```\n未闭合'), [{ type: 'code', language: '', code: '未闭合' }]);
});

test('streaming prefixes can be rendered at every character', () => {
  const answer = '## 路线\n\n从**人民广场**出发：\n\n1. 乘坐地铁2号线\n2. 在虹桥火车站下车\n\n```text\n2号线 → 虹桥火车站\n```\n\n> 请以实际运营为准\n\n| 线路 | 方向 |\n| :--- | ---: |\n| 71路 | 申昆路 |\n\n---\n\n访问 https://example.com/path。';
  for (let end = 0; end <= answer.length; end++) {
    const blocks = parseMarkdown(answer.slice(0, end));
    assert.doesNotThrow(() => JSON.stringify(blocks));
    assert.ok(blocks.every(block => typeof block.type === 'string'));
  }
  const partial = parseMarkdown('从**人民');
  assert.equal(partial[0].type, 'paragraph');
  if (partial[0].type === 'paragraph') assert.equal(partial[0].spans.map(span => span.text).join(''), '从**人民');
  const bold = parseMarkdown('从**人民广场**出发');
  assert.equal(bold[0].type, 'paragraph');
  if (bold[0].type === 'paragraph') assert.deepEqual(bold[0].spans[1], { text: '人民广场', bold: true });

  const final = parseMarkdown(answer);
  assert.deepEqual(final.map(block => block.type), ['heading', 'paragraph', 'list', 'code', 'quote', 'table', 'divider', 'paragraph']);
  const table = final[5];
  if (table.type === 'table') {
    assert.deepEqual(table.align, ['left', 'right']);
    assert.deepEqual(table.rows[0].map(cell => cell[0].text), ['71路', '申昆路']);
  }
  const link = final[7];
  if (link.type === 'paragraph') {
    assert.equal(link.spans.find(span => span.href)?.href, 'https://example.com/path');
  }
});

test('unsafe links and raw HTML never become executable markup', () => {
  const spans = parseInline('[危险](javascript:alert(1)) <script>alert(1)</script> ![图](data:text/html,x)');
  assert.ok(spans.every(span => !span.href));
  assert.equal(spans.map(span => span.text).join(''), '危险 <script>alert(1)</script> 图');
  assert.deepEqual(parseInline('[站点](<https://example.com/a> "标题")'), [{ text: '站点', href: 'https://example.com/a' }]);
});

test('headings, quotes, dividers, setext and hard line breaks', () => {
  const blocks = parseMarkdown('# 一级标题 ##\n\n二级\n---\n\n> 提示 **注意**\n> 第二行\n\n***\n\n第一行\n第二行');
  assert.deepEqual(blocks.map(block => block.type), ['heading', 'heading', 'quote', 'divider', 'paragraph']);
  const heading = blocks[0];
  if (heading.type === 'heading') assert.equal(heading.level, 1);
  if (heading.type === 'heading') assert.equal(heading.spans[0].text, '一级标题');
  const quote = blocks[2];
  if (quote.type === 'quote') {
    assert.equal(quote.spans.map(span => span.text).join(''), '提示 注意\n第二行');
    assert.deepEqual(quote.spans[1], { text: '注意', bold: true });
  }
  const paragraph = blocks[4];
  if (paragraph.type === 'paragraph') assert.equal(paragraph.spans[0].text, '第一行\n第二行');
});

test('table cells keep escaped pipes and inline formatting', () => {
  const blocks = parseMarkdown('| 站点 | 说明 |\n| :---: | --- |\n| A \\| B | **可换乘** |');
  assert.equal(blocks.length, 1);
  const table = blocks[0];
  if (table.type !== 'table') return;
  assert.deepEqual(table.align, ['center', 'left']);
  assert.equal(table.rows[0][0][0].text, 'A | B');
  assert.deepEqual(table.rows[0][1][0], { text: '可换乘', bold: true });
});

test('empty and whitespace-only input renders no blocks', () => {
  assert.deepEqual(parseMarkdown(''), []);
  assert.deepEqual(parseMarkdown('  \n\n '), []);
});
