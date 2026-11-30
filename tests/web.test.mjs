import assert from 'node:assert/strict';
import {readFile, readdir, mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {execFileSync} from 'node:child_process';
import {test} from 'node:test';
import {checkQuery, expand, extract, normalize, scan, splitLaw, types, validateAnalysis} from '../docs/engine.mjs';
import {csv, workbook} from '../docs/export.mjs';

const read = async path => JSON.parse(await readFile(new URL(path, import.meta.url)));
const corpus = await read('../docs/data/laws.json');
const ids = new Set(corpus.laws.map(row => row.id));
const sample = corpus.laws.find(row => row.id === 'e101RG00001943');
const cond = (pattern, kind = 'text', exclude = false) => ({pattern, kind, exclude});

test('corpus inventory, lossless unit coverage, and Git history', async () => {
  const meta = await read('../metadata.json');
  assert.equal(corpus.expected, meta.total_laws);
  assert.equal(ids.size, corpus.expected);
  assert.equal(corpus.as_of_date, meta.as_of_date);
  const sourceFiles = (await readdir(new URL('../laws', import.meta.url), {recursive: true})).filter(p => p.endsWith('.md'));
  assert.deepEqual(sourceFiles.map(path => 'laws/' + path).sort(), corpus.laws.map(row => row.path).sort());
  for (const law of corpus.laws) {
    assert.match(law.url, /^https:\/\/pref\.tochigi\.g-reiki\.net\//);
    const source = await readFile(new URL('../' + law.path, import.meta.url), 'utf8');
    assert.equal(law.text.trim(), source.slice(source.indexOf('\n---\n') + 5).trim());
    assert.ok(!law.text.includes('\ufffd'));
    for (const scope of ['article', 'paragraph', 'item']) {
      const blocks = splitLaw(law, scope);
      const nonblank = text => text.split('\n').map(x => x.trimEnd()).filter(x => x.trim());
      assert.deepEqual(blocks.flatMap(x => nonblank(x.text)), nonblank(law.text), law.id + ':' + scope);
      assert.equal(new Set(blocks.map(x => x.id)).size, blocks.length);
    }
  }
  const history = await read('../docs/data/history.json');
  for (const id of ids) assert.ok(history.some(row => row.id === id));
  const revisions = await read('../docs/data/history/' + sample.id + '.json');
  assert.match(revisions[0].sha, /^[0-9a-f]{40}$/);
  assert.ok(revisions[0].rows.some(row => row[3].join('\n').includes('県税')));
});

test('all laws scanned, literal oracle, AND, OR, NOT, regex and invalid query', () => {
  const expected = corpus.laws.filter(law => normalize(law.text).includes('消費税')).map(law => law.id);
  for (const scope of ['article', 'paragraph', 'item']) {
    const result = scan(corpus, {scope, mode: 'OR', conditions: [cond('消費税')]});
    assert.deepEqual([...new Set(result.hits.map(hit => hit.lawId))], expected);
    assert.equal(result.audit.expected, corpus.expected);
    assert.equal(result.audit.processed, corpus.expected);
    assert.deepEqual(result.audit.errors, []);
  }
  const r = scan(corpus, {scope: 'item', mode: 'AND', conditions: [
    cond('事業税'), cond('所得金額|収入金額', 'regex'), cond('不動産取得税', 'text', true)]});
  assert.ok(r.hits.some(h => h.lawId === sample.id && h.location === '第2条 第1項 第1号'));
  assert.ok(r.hits.every(h => /事業税/.test(h.text) && /所得金額|収入金額/.test(h.text) && !h.text.includes('不動産取得税')));
  assert.ok(splitLaw(sample, 'paragraph').some(h => h.location === '第3条 第2項'));
  const q = {scope: 'article', mode: 'OR', conditions: [cond('消費税'), cond('県民税')]};
  assert.ok(scan(corpus, q).hits.length > scan(corpus, {...q, mode: 'AND'}).hits.length);
  assert.throws(() => checkQuery({...q, conditions: [cond('[', 'regex')]}));
  assert.equal(scan({...corpus, laws: [{...sample, text: null}]}, q).audit.errors[0].lawId, sample.id);
});

test('extraction from the full corpus and a known abbreviated citation', {timeout: 90000}, () => {
  const graph = extract(corpus);
  const nodes = new Set(graph.nodes.map(n => n.id));
  assert.ok(graph.edges.length > corpus.expected);
  for (const e of graph.edges) {
    assert.ok(nodes.has(e.source) && nodes.has(e.target) && e.evidence && e.line > 0);
  }
  const related = graph.edges.filter(e => e.source === sample.id);
  const target = 'external:過疎地域の持続的発展の支援に関する特別措置法';
  assert.ok(related.some(e => e.target === target && e.kind === '直接引用' && e.provision === '第8条第1項'));
  assert.ok(related.some(e => e.target === target && e.kind === '推定関係' && e.citation === '法第2条第2項'
    && e.evidence.includes('取得(法第2条第2項')));
  assert.ok(related.some(e => e.kind === '推定関係' && e.citation === '省令第2条'
    && e.target.endsWith('措置が適用される場合等を定める省令')));
  const view = expand(graph, sample.id, 2, 'outgoing', ['直接引用', '推定関係', '間接的依存関係']);
  assert.ok(view.nodes.some(n => n.id === target && n.level === 1));
  assert.ok(view.nodes.length <= 60);
});

test('directed indirect relationships and classification filter', () => {
  const graph = {nodes: ['a', 'b', 'c', 'd'].map(id => ({id, title: id})), edges: [
    {source: 'a', target: 'b', kind: '直接引用'},
    {source: 'b', target: 'c', kind: '直接引用'},
    {source: 'c', target: 'd', kind: '推定関係'},
  ]};
  const kinds = ['直接引用', '推定関係', '間接的依存関係'];
  assert.ok(expand(graph, 'a', 3, 'outgoing', kinds).edges.some(e => e.target === 'c' && e.kind === kinds[2]));
  assert.ok(expand(graph, 'c', 3, 'incoming', kinds).edges.some(e => e.source === 'a' && e.kind === kinds[2]));
  assert.ok(!expand(graph, 'a', 3, 'outgoing', kinds.slice(0, 2)).edges.some(e => e.kind === kinds[2]));
  assert.ok(!expand(graph, 'a', 3, 'outgoing', kinds).edges.some(e => e.target === 'd' && e.kind === kinds[2]));
});

test('Copilot import accepts the five categories, rejects duplicate/stale/foreign IDs, and escapes XLSX and CSV', async () => {
  const hits = new Map(types.map((_, i) => [String(i), {}]));
  const results = types.map((type, i) => ({id: String(i), type, reason: '<img>', dependencies: [{target: '地方税法'}]}));
  const date = corpus.as_of_date;
  assert.deepEqual(validateAnalysis({as_of_date: date, results}, hits, date), results);
  for (const bad of [[results[0], results[0]], [{...results[0], id: 'other'}], [{...results[0], type: '不明'}]]) {
    assert.throws(() => validateAnalysis({as_of_date: date, results: bad}, hits, date));
  }
  assert.throws(() => validateAnalysis({as_of_date: '1990-01-01', results}, hits, date));
  const values = [['日本語', '<原文>', '=1+1', '  @文字']];
  assert.equal(csv(values), '\ufeff"日本語","<原文>","\'=1+1","\'  @文字"');
  const dir = await mkdtemp(join(tmpdir(), 'reiki-web-'));
  try {
    const path = join(dir, 'export.xlsx');
    const long = '原文🌱'.repeat(16001);
    await writeFile(path, Buffer.from(await workbook([values[0], ['日本語', long, '=1+1', '  @文字']]).arrayBuffer()));
    execFileSync('python', ['-c', `
import sys, zipfile, xml.etree.ElementTree as ET
with zipfile.ZipFile(sys.argv[1]) as archive:
    assert archive.testzip() is None
    for name in archive.namelist():
        ET.fromstring(archive.read(name))
    sheet = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
    rows = sheet.findall('.//{*}row')
    values = [value.text for value in rows[1].findall('.//{*}t')]
    assert values[0] == '日本語'
    assert values[2] == '=1+1'
    assert values[1] + ''.join(values[4:]) == '原文🌱' * 16001
    assert not sheet.findall('.//{*}f')
`, path]);
  } finally {
    await rm(dir, {recursive: true, force: true});
  }
});
