import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {createRequire} from 'node:module';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';

const require = createRequire(import.meta.url);
const {chromium} = require('playwright');

test('project-site URL, all-law search, Copilot, exports, history and safe rendering', {timeout: 120000}, async () => {
  const assets = {'html': 'text/html', 'css': 'text/css', 'js': 'text/javascript', 'json': 'application/json'};
  const prefix = '/tochigi-reiki-git/';
  const server = createServer(async (request, response) => {
    const pathname = new URL(request.url, 'http://localhost').pathname;
    const file = pathname.startsWith(prefix) && (pathname.slice(prefix.length) || 'index.html');
    try {
      assert.match(file, /^[a-zA-Z0-9/._-]+$/);
      assert.ok(!file.includes('..'));
      const data = await readFile(new URL('../docs/' + file, import.meta.url));
      response.writeHead(200, {'Content-Type': assets[file.split('.').at(-1)] + '; charset=utf-8'});
      response.end(data);
    } catch {
      response.writeHead(404).end();
    }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({executablePath: process.env.REIKI_CHROMIUM || undefined});
    const page = await browser.newPage();
    const origin = 'http://127.0.0.1:' + server.address().port;
    const requests = [];
    const errors = [];
    page.on('request', r => requests.push(r.url()));
    page.on('pageerror', e => errors.push(e.message));
    await page.goto(origin + prefix);
    await page.waitForFunction(() => document.querySelector('#status').textContent.includes('収録'));
    const corpus = JSON.parse(await readFile(new URL('../docs/data/laws.json', import.meta.url)));
    assert.match(await page.locator('#status').innerText(), new RegExp(corpus.as_of_date));
    const nav = hash => page.locator('.workspace-nav a[href="#' + hash + '"]');
    const searchInput = page.getByRole('textbox', {name: '検索語または式'});
    assert.ok(await searchInput.isVisible());
    for (const id of ['scope', 'candidates', 'copilot', 'network', 'history', 'cancel']) {
      assert.ok(await page.locator('#' + id).isHidden(), id + ' should be hidden initially');
    }
    await searchInput.fill('消費税');
    await searchInput.press('Enter');
    await page.waitForFunction(() => document.querySelector('#audit').textContent.includes('検索 1 を記録'));
    const query = {scope: 'article', mode: 'OR', conditions: [{kind: 'text', pattern: '消費税', exclude: false}]};
    await nav('copilot').click();
    await page.locator('#search-panel').waitFor({state: 'hidden'});
    await page.locator('#import-text').fill(JSON.stringify(query));
    await page.locator('#import-query').click();
    await page.goBack();
    await searchInput.waitFor();
    assert.equal(await searchInput.inputValue(), '消費税');
    assert.match(await page.locator('#runs summary').textContent(), new RegExp('処理 ' + corpus.expected + ' ／ 失敗 0'));
    const before = await page.locator('#candidate-status').innerText();
    await page.locator('#search').click();
    await page.waitForFunction(() => document.querySelector('#audit').textContent.includes('検索 2 を記録'));
    assert.equal(await page.locator('#candidate-status').innerText(), before);

    async function exported(id) {
      const waiting = page.waitForEvent('download');
      await page.locator('#' + id).click();
      const file = await waiting;
      return readFile(await file.path());
    }
    await page.locator('#result-tools summary').click();
    const snapshot = JSON.parse(await exported('json'));
    assert.equal(snapshot.runs.length, 2);
    assert.equal(snapshot.runs[0].expected, corpus.expected);
    assert.equal(snapshot.runs[0].processed, corpus.expected);
    assert.deepEqual(snapshot.runs[0].errors, []);
    await nav('copilot').click();
    assert.equal(JSON.parse(await exported('batch')).candidates.length, Math.min(30, snapshot.candidates.length));
    assert.ok(snapshot.candidates.length > 0);
    const hostileContent = '<script>window.reikiXss = true</script>';
    const result = {as_of_date: corpus.as_of_date, results: [{id: snapshot.candidates[0].id,
      type: '要確認', reason: hostileContent, dependencies: [{target: hostileContent}]}]};
    await page.locator('#import-file').setInputFiles({
      name: 'copilot.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(result)),
    });
    await page.waitForFunction(() => document.querySelector('#import-text').value.includes('要確認'));
    await page.locator('#import-analysis').click();
    await page.getByText('AI分析 1件を取り込みました', {exact: false}).waitFor();
    await nav('search-panel').click();
    await page.locator('#results summary').first().click();
    assert.ok((await page.locator('#results').innerText()).includes(hostileContent));
    assert.equal(await page.evaluate(() => window.reikiXss), undefined);
    assert.equal(await page.locator('#results script, #detail script').count(), 0);
    await nav('network').click();
    await page.locator('#ai-graph').click();
    await page.locator('#draw').click();
    assert.equal(await page.locator('#diagram svg [role=button]').count(), 2);
    assert.match(await page.locator('#diagram').innerText(), /<script>/);
    assert.equal(await page.locator('#diagram script').count(), 0);
    assert.match((await exported('svg')).toString(), /&lt;script&gt;/);
    assert.equal((await exported('png')).subarray(1, 4).toString(), 'PNG');
    await nav('search-panel').click();
    assert.equal((await exported('xlsx')).subarray(0, 2).toString(), 'PK');
    assert.match((await exported('csv')).toString(), /消費税/);
    const saved = await exported('txt');
    assert.equal(JSON.parse(saved).results[0].reason, hostileContent);
    await nav('copilot').click();
    await page.locator('#import-text').fill(saved.toString());
    await page.locator('#restore').click();
    await page.getByText('保存した作業を復元しました', {exact: true}).waitFor();
    await nav('network').click();
    await page.locator('#build-graph').click();
    await page.waitForFunction(() => document.querySelector('#graph-status').textContent.startsWith('機械抽出'),
      undefined, {timeout: 60000});
    await page.locator('#node-filter').fill('e101RG00001943');
    await page.locator('#draw').click();
    assert.ok(await page.locator('#diagram svg [role=button]').count() > 1);
    await page.locator('#diagram svg [role=button]').first().click();
    await page.getByText('収録原文', {exact: true}).waitFor();
    assert.match(await page.locator('#detail').innerText(), /県税の課税免除/);
    await nav('history').click();
    await page.locator('#history-law').selectOption('e101RG00001943');
    await page.locator('#load-history').click();
    await page.locator('#history-result table').waitFor();
    assert.match(await page.locator('#history-result').innerText(), /県税の課税免除/);
    await page.setViewportSize({width: 360, height: 800});
    await nav('search-panel').click();
    await page.locator('#search-options summary').click();
    await page.locator('#add').click();
    await searchInput.last().fill('道路法');
    assert.match(await page.locator('#options-state').textContent(), /設定あり/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
    const externalRequests = requests.filter(url => /^https?:/.test(url) && !url.startsWith(origin + prefix));
    assert.deepEqual(externalRequests, []);
  } finally {
    await browser?.close();
    server.close();
  }
});
