import assert from 'node:assert/strict';
import { once } from 'node:events';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { loadConfig } from '../dist/api/config.js';
import { createApp } from '../dist/api/server.js';

test('imported artifacts match recorded SHA-256', async () => {
  const info = JSON.parse((await readFile(new URL('../BUILD_INFO.json', import.meta.url), 'utf8')).replace(/^\uFEFF/, ''));
  for (const file of info.files) {
    const bytes = await readFile(new URL(`../${file.path}`, import.meta.url));
    assert.equal(createHash('sha256').update(bytes).digest('hex'), file.sha256, file.path);
  }
});

test('real HTTP runtime serves local cities, validates inputs and guards optional key', async () => {
  const server = createApp({ config: { ...loadConfig(), port: 0, host: '127.0.0.1', apiKey: 'runtime-test',
    dataDir: new URL('../data', import.meta.url).pathname.replace(/^\/(\w:)/, '$1'),
    dataBaseUrl: null, logRequests: false, rateLimitPerMinute: 0 } });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  const base = `http://127.0.0.1:${server.address().port}`;
  try {
    assert.equal((await fetch(`${base}/v1/cities`)).status, 401);
    const headers = { 'X-API-Key': 'runtime-test' };
    assert.equal((await fetch(`${base}/v1/health`, { headers })).status, 200);
    const cities = await (await fetch(`${base}/v1/cities?hot_only=false`, { headers })).json();
    assert.equal(cities.origin, 'file');
    assert.ok(cities.cities.some(city => city.cityId === '034' && city.cityName.includes('上海')));
    assert.equal((await fetch(`${base}/v1/search`, { headers })).status, 400);
    assert.equal((await fetch(`${base}/v1/unknown`, { headers })).status, 404);
  } finally {
    server.closeAllConnections();
    await new Promise(resolve => server.close(resolve));
  }
});
