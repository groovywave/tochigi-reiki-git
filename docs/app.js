import {checkQuery, expand, types, validateAnalysis} from './engine.js';
import {csv, download, workbook} from './export.js';
import {drawNetwork, graphImage, kinds} from './graph.js';

const $ = id => document.getElementById(id);
function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function option(value, text = value) {
  const node = element('option', text);
  node.value = value;
  return node;
}
function official(url) {
  let safe;
  try { safe = new URL(url); } catch { return element('span'); }
  if (safe.origin !== 'https://pref.tochigi.g-reiki.net') return element('span');
  const link = element('a', '公式例規集で開く');
  link.href = safe.href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}
const action = (id, status, fn) => {
  $(id).onclick = async () => {
    try { await fn(); }
    catch (error) { $(status).textContent = error.message; }
  };
};
function jsonFile(name, value) {
  download(name, new Blob([JSON.stringify(value, null, 2)], {type: 'application/json'}));
}

let worker;
let sequence = 0;
const pending = new Map();
function stopWorker(message) {
  worker?.terminate();
  worker = undefined;
  for (const request of pending.values()) request.reject(Error(message));
  pending.clear();
}
function ask(type, query) {
  if (!worker) {
    worker = new Worker('./worker.js', {type: 'module'});
    worker.onmessage = ({data: {id, result, error}}) => {
      const request = pending.get(id);
      pending.delete(id);
      if (error) request?.reject(Error(error));
      else request?.resolve(result);
    };
    worker.onerror = () => stopWorker('データ処理に失敗しました。操作を再試行してください。');
  }
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    pending.set(id, {resolve, reject});
    worker.postMessage({type, query, id});
  });
}
let meta;
let laws;
const hits = new Map();
const analysis = new Map();
let runs = [];
let currentPage = 0;

function addCondition(condition = {pattern: '', kind: 'text', exclude: false}) {
  const row = element('div');
  row.className = 'condition controls';
  const pattern = element('input');
  pattern.type = 'text';
  pattern.placeholder = '例：道路法';
  pattern.setAttribute('aria-label', '検索語または式');
  pattern.maxLength = 1000;
  pattern.value = condition.pattern;
  const kind = element('select');
  kind.setAttribute('aria-label', '検索種別');
  kind.append(option('text', '文字列'), option('regex', '正規表現'));
  kind.value = condition.kind;
  const label = element('label');
  label.className = 'choice';
  const exclude = element('input');
  exclude.type = 'checkbox';
  exclude.checked = condition.exclude;
  label.append(exclude, '除外（NOT）');
  const remove = element('button', '削除');
  remove.onclick = () => {
    row.remove();
    if (!$('conditions').children.length) addCondition();
    updateOptionsState();
  };
  const options = element('div');
  options.className = 'condition-options';
  options.append(kind, label, remove);
  row.append(pattern, options);
  $('conditions').append(row);
  return pattern;
}

function getQuery() {
  return {scope: $('scope').value, mode: $('mode').value,
    conditions: [...$('conditions').children].map(row => ({
      pattern: row.querySelector('input[type=text]').value,
      kind: row.querySelector('select').value,
      exclude: row.querySelector('input[type=checkbox]').checked,
    })).filter(c => c.pattern.trim())};
}

function setQuery(query) {
  checkQuery(query);
  $('scope').value = query.scope;
  $('mode').value = query.mode;
  $('conditions').replaceChildren();
  query.conditions.forEach(addCondition);
  updateOptionsState();
  if ($('options-state').textContent) $('search-options').open = true;
}
function updateOptionsState() {
  const query = getQuery();
  const advanced = query.scope !== 'article' || query.mode !== 'OR' ||
    $('conditions').children.length > 1 || query.conditions.some(c => c.kind === 'regex' || c.exclude);
  $('options-state').textContent = advanced ? '（設定あり）' : '';
}

const panels = new Map([['search-panel', 'search-workspace'], ['network', 'network'],
  ['copilot', 'copilot'], ['history', 'history']]);
function showWorkspace() {
  const requested = location.hash.slice(1);
  const current = panels.has(requested) ? requested : 'search-panel';
  for (const [hash, id] of panels) {
    $(id).hidden = hash !== current;
    const link = document.querySelector('.workspace-nav a[href="#' + hash + '"]');
    if (hash === current) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  if (requested === 'candidates') $('candidates').scrollIntoView();
}
window.addEventListener('hashchange', showWorkspace);
showWorkspace();

function renderRuns() {
  $('audit-details').hidden = !runs.length;
  $('runs').replaceChildren(...runs.map((run, index) => {
    const details = element('details');
    details.append(element('summary', '検索 ' + (index + 1) + ' ｜ 対象 ' + run.expected + ' ／ 処理 ' +
      run.processed + ' ／ 失敗 ' + run.errors.length + ' ／ 該当 ' + run.matchingLaws +
      '例規・' + run.matchingUnits + '単位'));
    const list = element('ul');
    for (const count of run.counts) {
      list.append(element('li', (count.exclude ? '除外 ' : '') + count.pattern + ' ｜ ' + count.laws +
        '例規・' + count.units + '単位'));
    }
    for (const error of run.errors) list.append(element('li', error.lawId + ' ｜ ' + error.error));
    details.append(list);
    return details;
  }));
}

function renderCandidates() {
  const filter = $('filter').value;
  const pageSize = 25;
  $('candidates').hidden = !runs.length && !hits.size;
  $('result-tools').hidden = !runs.length && !hits.size;
  const entries = [...hits.values()].filter(hit =>
    !filter || (analysis.get(hit.id)?.type ?? 'pending') === filter);
  currentPage = Math.min(currentPage, Math.max(0, Math.ceil(entries.length / pageSize) - 1));
  $('candidate-status').textContent = '候補 ' + hits.size + '件 ／ 未分析 ' + (hits.size - analysis.size) +
    '件 ／ 表示 ' + entries.length + '件（' + (currentPage + 1) + ' / ' +
    Math.max(1, Math.ceil(entries.length / pageSize)) + 'ページ）';
  $('pagination').hidden = entries.length <= pageSize;
  $('previous').disabled = currentPage === 0;
  $('next').disabled = (currentPage + 1) * pageSize >= entries.length;
  const results = entries.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map(hit => {
    const ai = analysis.get(hit.id);
    const item = element('details');
    item.append(element('summary', hit.title + ' ｜ ' + hit.location + ' ｜ ' + (ai ? 'AI：' + ai.type : '未分析')),
      element('p', '機械抽出 ｜ ' + hit.id + ' ｜ 検索語 ' + (hit.matched.join('、') || '除外条件のみ')),
      element('pre', hit.text), official(hit.url));
    if (ai) item.append(element('p', 'AIの判断根拠'), element('pre', ai.reason),
      element('p', 'AIの依存先 ｜ ' + (ai.dependencies.map(d => d.target).join('、') || 'なし')));
    return item;
  });
  $('results').replaceChildren(...(results.length ? results : [element('p', '該当する条文はありません。')]));
}

$('add').onclick = () => {
  addCondition().focus();
  updateOptionsState();
};
$('search-panel').addEventListener('change', updateOptionsState);
$('conditions').addEventListener('input', updateOptionsState);
$('conditions').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.isComposing && event.target.matches('input[type=text]')) $('search').click();
});
$('cancel').onclick = () => stopWorker('検索を中止しました');
action('search', 'audit', async () => {
  const query = getQuery();
  checkQuery(query);
  $('search').disabled = true;
  $('cancel').hidden = false;
  $('cancel').disabled = false;
  $('audit').textContent = '全例規を走査しています…';
  try {
    const result = await ask('search', query);
    runs.push(result.audit);
    for (const hit of result.hits) {
      const existing = hits.get(hit.id);
      if (existing) existing.matched = [...new Set([...existing.matched, ...hit.matched])];
      else hits.set(hit.id, hit);
    }
    $('audit').textContent = '検索 ' + runs.length + ' を記録しました（今回 ' + result.hits.length + '件）';
    currentPage = 0;
    renderRuns();
    renderCandidates();
  } finally {
    $('search').disabled = false;
    $('cancel').disabled = true;
    $('cancel').hidden = true;
  }
});
$('previous').onclick = () => { currentPage--; renderCandidates(); };
$('next').onclick = () => { currentPage++; renderCandidates(); };
$('filter').onchange = () => { currentPage = 0; renderCandidates(); };
action('clear', 'candidate-status', () => {
  if (!hits.size && !runs.length) return;
  if (!confirm('候補、AI分析、検索記録を消去しますか？')) return;
  hits.clear();
  analysis.clear();
  runs = [];
  $('audit').textContent = '';
  renderRuns();
  renderCandidates();
});
for (const value of types) $('filter').append(option(value));

function snapshot() {
  if (!meta) throw Error('例規を読み込んでください');
  return {version: 1, as_of_date: meta.as_of_date, task: $('task').value, query: getQuery(), runs,
    candidates: [...hits.values()], results: [...analysis.values()]};
}
function rows() {
  const header = ['基準日', '候補ID', '例規名', '位置', '原文', '公式URL', '機械抽出条件', 'AI影響区分', 'AI判断根拠', 'AI依存先'];
  return [header, ...[...hits.values()].map(hit => {
    const ai = analysis.get(hit.id);
    return [meta.as_of_date, hit.id, hit.title, hit.location, hit.text, hit.url, hit.matched.join(' / '),
      ai?.type ?? '未分析', ai?.reason ?? '', ai?.dependencies.map(d => d.target).join(' / ') ?? ''];
  })];
}
action('csv', 'candidate-status', () => download('reiki.csv', new Blob([csv(rows())], {type: 'text/csv;charset=utf-8'})));
action('xlsx', 'candidate-status', () => download('reiki.xlsx', workbook(rows())));
action('json', 'candidate-status', () => jsonFile('reiki.json', snapshot()));
action('txt', 'candidate-status', () => download('reiki.txt', new Blob([JSON.stringify(snapshot(), null, 2)], {type: 'text/plain;charset=utf-8'})));

action('batch', 'copilot-status', () => {
  if (!meta) throw Error('例規を読み込んでください');
  const candidates = [...hits.values()].filter(hit => !analysis.has(hit.id)).slice(0, 30);
  if (!candidates.length) throw Error('未分析候補がありません');
  jsonFile('reiki-copilot-batch.json', {as_of_date: meta.as_of_date, task: $('task').value, candidates});
  $('copilot-status').textContent = '未分析候補 ' + candidates.length + '件を保存しました';
});

const schema = {scope: 'article', mode: 'OR', conditions: [{pattern: '地方税法', kind: 'text', exclude: false}]};
action('plan', 'copilot-status', () => {
  $('prompt-output').value = $('task').value + '\n\n改正の影響候補を機械抽出する検索条件を設計してください。法令名、条番号、略称、関連用語、税率、算定式、金額、関連制度、旧用語を検討してください。\n以下の形式のJSONオブジェクトのみを返してください。scope は article/paragraph/item、mode は AND/OR、kind は text/regex、除外条件の exclude は true、正規表現は JavaScript 形式でフラグ不要です。候補を広く拾う場合は OR を使ってください。\n' + JSON.stringify(schema, null, 2);
});
action('prompt', 'copilot-status', () => {
  if (!meta) throw Error('例規を読み込んでください');
  const example = {as_of_date: meta.as_of_date, results: [{id: '添付の候補ID', type: '要確認',
    reason: '原文と改正の根拠', dependencies: [{target: '依存先の正式名称'}]}]};
  $('prompt-output').value = $('task').value + '\n\nアプリから出力した JSON または TXT を添付し、未分析候補をID単位で評価してください。区分は「' + types.join('」「') +
    '」のいずれかです。根拠には原文と改正との対応を記し、推定を明示してください。依存先がなければ dependencies は空配列、未処理の候補は results に含めないでください。次の形式のJSONのみを返してください。\n' +
    JSON.stringify(example, null, 2);
});
action('copy', 'copilot-status', async () => {
  const output = $('prompt-output');
  output.select();
  await navigator.clipboard.writeText(output.value);
  $('copilot-status').textContent = 'プロンプトをコピーしました';
});
$('import-file').onchange = async () => {
  const file = $('import-file').files[0];
  try {
    if (!file) return;
    if (file.size > 160 * 1024 * 1024) throw Error('160 MB 以下のファイルを選択してください');
    $('import-text').value = await file.text();
  } catch (error) { $('copilot-status').textContent = error.message; }
};
function readImport() {
  const raw = $('import-text').value.trim();
  try { return JSON.parse(raw.replace(/^```(?:json)?\s*([\s\S]*?)\s*```$/i, '$1')); }
  catch { throw Error('JSONの構文を確認してください'); }
}
action('import-query', 'copilot-status', () => {
  setQuery(readImport());
  $('copilot-status').textContent = '検索条件を読み込みました。全文検索で条件を編集して実行できます。';
});
action('import-analysis', 'copilot-status', () => {
  const rows = validateAnalysis(readImport(), hits, meta?.as_of_date);
  for (const row of rows) analysis.set(row.id, row);
  renderCandidates();
  $('copilot-status').textContent = 'AI分析 ' + rows.length + '件を取り込みました（未分析 ' + (hits.size - analysis.size) + '件）';
});
action('restore', 'copilot-status', () => {
  const value = readImport();
  if (!meta || value?.version !== 1 || value.as_of_date !== meta.as_of_date ||
      !Array.isArray(value.candidates) || !Array.isArray(value.runs)) throw Error('保存形式または基準日を確認してください');
  const restored = new Map();
  for (const c of value.candidates) {
    const law = laws.get(c?.lawId);
    if (!law || !new RegExp('^' + law.id + ':(article|paragraph|item):[1-9][0-9]*$').test(c.id) ||
        restored.has(c.id) || typeof c.text !== 'string' || typeof c.location !== 'string' ||
        !Array.isArray(c.matched) || c.matched.some(word => typeof word !== 'string')) throw Error('保存済み候補の形式を確認してください');
    restored.set(c.id, {id: c.id, lawId: law.id, title: law.title, url: law.url,
      location: c.location, text: c.text, line: Number(c.id.split(':').at(-1)), matched: c.matched});
  }
  for (const run of value.runs) {
    if (!run || !Array.isArray(run.errors) || !Array.isArray(run.counts) ||
        run.errors.some(e => !e || typeof e.error !== 'string') ||
        run.counts.some(c => !c || typeof c.pattern !== 'string')) throw Error('走査記録の形式を確認してください');
  }
  const restoredAnalysis = validateAnalysis(value, restored, meta.as_of_date);
  if (value.query?.conditions?.length) setQuery(value.query);
  hits.clear();
  analysis.clear();
  for (const [id, hit] of restored) hits.set(id, hit);
  for (const row of restoredAnalysis) analysis.set(row.id, row);
  runs = value.runs;
  $('task').value = typeof value.task === 'string' ? value.task : '';
  $('audit').textContent = '保存した検索記録 ' + runs.length + '件を復元しました';
  renderRuns();
  renderCandidates();
  $('copilot-status').textContent = '保存した作業を復元しました';
});

let graph;
let view;
let nextNode = 0;
let graphRequest = 0;
const kindInputs = new Map();
for (const kind of Object.keys(kinds)) {
  const label = element('label');
  label.className = 'choice';
  const box = element('input');
  box.type = 'checkbox';
  box.checked = true;
  const swatch = element('span');
  swatch.className = 'swatch ' + ['direct', 'indirect', 'inferred', 'ai'][kindInputs.size];
  swatch.setAttribute('aria-hidden', 'true');
  label.append(box, swatch, kind);
  $('graph-kinds').append(label);
  kindInputs.set(kind, box);
}

function updateRoots() {
  if (!graph) return;
  const field = $('root-node');
  const selected = field.value;
  const filter = $('node-filter').value.trim().normalize('NFKC').toLowerCase();
  const matches = graph.nodes.filter(n => (n.title.normalize('NFKC') + ' ' + n.id).toLowerCase().includes(filter));
  field.replaceChildren(...matches.map(n => option(n.id, n.title)));
  if (matches.some(n => n.id === selected)) field.value = selected;
}
$('node-filter').oninput = updateRoots;
function setGraph(value, source) {
  graph = value;
  view = undefined;
  nextNode++;
  $('graph-settings').hidden = false;
  $('graph-json').hidden = false;
  $('diagram').hidden = true;
  $('graph-exports').hidden = true;
  $('diagram').replaceChildren();
  $('detail').replaceChildren();
  $('node-filter').value = '';
  updateRoots();
  $('graph-status').textContent = source + ' ｜ ' + graph.nodes.length + 'ノード ／ ' + graph.edges.length +
    '件の関係・根拠。起点を選んで表示してください。';
}

action('build-graph', 'graph-status', async () => {
  const request = ++graphRequest;
  $('build-graph').disabled = true;
  $('graph-status').textContent = '全例規から引用を抽出しています…';
  try {
    const value = await ask('graph');
    if (request === graphRequest) setGraph(value, '機械抽出');
  } finally { $('build-graph').disabled = false; }
});
action('ai-graph', 'graph-status', () => {
  if (!analysis.size) throw Error('AI分析を取り込んでください');
  ++graphRequest;
  const nodes = new Map();
  const byTitle = new Map();
  for (const law of laws.values()) {
    const key = law.title.normalize('NFKC');
    byTitle.set(key, byTitle.has(key) ? null : law);
  }
  const edges = [];
  for (const ai of analysis.values()) {
    const hit = hits.get(ai.id);
    const source = laws.get(hit.lawId);
    nodes.set(source.id, source);
    for (const d of ai.dependencies) {
      const target = byTitle.get(d.target.normalize('NFKC')) ?? {id: 'ai:' + d.target, title: d.target};
      nodes.set(target.id, target);
      edges.push({source: source.id, target: target.id, kind: 'AI分析', impact: ai.type,
        evidence: ai.reason, original: hit.text, location: hit.location, candidate: hit.id});
    }
  }
  setGraph({nodes: [...nodes.values()], edges}, 'AI分析');
});
action('graph-json', 'graph-status', () => {
  if (!graph) throw Error('引用抽出またはAI作図を実行してください');
  jsonFile('dependencies.json', {as_of_date: meta.as_of_date, ...graph, displayed: view ?? null});
});

async function showNode(node) {
  const token = ++nextNode;
  const details = $('detail');
  details.replaceChildren(element('h3', node.title), official(node.url));
  const list = element('div');
  const adjacent = view.edges.filter(e => e.source === node.id || e.target === node.id);
  const names = new Map(view.nodes.map(n => [n.id, n.title]));
  for (const edge of adjacent) {
    const row = element('details');
    row.append(element('summary', edge.kind + ' ｜ ' + names.get(edge.source) + ' → ' +
      names.get(edge.target) + ' ｜ 根拠 ' + edge.references.length + '件'));
    row.addEventListener('toggle', () => {
      if (!row.open || row.childElementCount > 1) return;
      for (const ref of edge.references) row.append(element('p',
        [ref.impact, ref.location, ref.citation, ref.provision].filter(Boolean).join(' ｜ ')),
      element('pre', ref.evidence ?? ''), ...(ref.original ? [element('pre', ref.original)] : []));
    });
    if (!node.url && !list.childElementCount) row.open = true;
    list.append(row);
  }
  details.append(list);
  if (!laws.has(node.id)) return;
  try {
    const law = await ask('original', node.id);
    if (nextNode !== token) return;
    const original = element('details');
    original.open = true;
    original.append(element('summary', '収録原文'), element('pre', law.text));
    details.append(original);
  } catch (error) {
    if (nextNode === token) details.append(element('p', error.message));
  }
}
action('draw', 'graph-status', () => {
  if (!graph) throw Error('引用抽出またはAI作図を実行してください');
  const depth = Number($('depth').value);
  if (!Number.isInteger(depth) || depth < 1 || depth > 6) throw Error('階層は1～6を指定してください');
  const enabled = [...kindInputs].filter(([, box]) => box.checked).map(([kind]) => kind);
  view = expand(graph, $('root-node').value, depth, $('direction').value, enabled);
  nextNode++;
  $('detail').replaceChildren();
  $('diagram').replaceChildren(drawNetwork(view, showNode));
  $('diagram').hidden = false;
  $('graph-exports').hidden = false;
  $('graph-status').textContent = view.nodes.length + 'ノード ／ ' + view.edges.length + '関係' +
    (view.truncated ? ' ｜ 表示上限60ノード。起点、方向、階層、関係種別で絞り込んでください。' : '');
});
for (const kind of ['svg', 'png']) action(kind, 'graph-status', async () => {
  const svg = $('diagram').querySelector('svg');
  if (!svg) throw Error('依存関係図を表示してください');
  download('dependencies.' + kind, await graphImage(svg, kind));
});

let historyIndex = new Map();
let revisions = [];
let historyRequest = 0;
async function getData(path) {
  const response = await fetch(path, {cache: 'no-cache'});
  if (!response.ok) throw Error('データ取得に失敗しました（HTTP ' + response.status + '）');
  return response.json();
}
async function initialize() {
  try {
    meta = await ask('load');
    laws = new Map(meta.laws.map(l => [l.id, l]));
    $('status').textContent = '例規集基準日 ' + meta.as_of_date + ' ｜ 収録 ' + meta.expected.toLocaleString('ja-JP') + '件';
    $('search').disabled = false;
    $('build-graph').disabled = false;
  } catch (error) {
    $('status').textContent = error.message;
  }
  try {
    historyIndex = new Map((await getData('./data/history.json')).map(row => [row.id, row]));
    $('history-law').replaceChildren(...[...historyIndex.values()].map(row =>
      option(row.id, (laws?.get(row.id)?.title ?? row.id + '（現行データなし）') + ' / ' + row.revisions + '版')));
  } catch (error) { $('history-status').textContent = error.message; }
}
function renderRevision() {
  const revision = revisions[Number($('revision').value)];
  if (!revision) return;
  const table = element('table');
  const headings = element('tr');
  headings.append(element('th', '旧（直前の収録版）'), element('th', '新（選択した変更版）'));
  const head = element('thead');
  head.append(headings);
  const body = element('tbody');
  for (const [oldLine, newLine, oldText, newText] of revision.rows) {
    const row = element('tr');
    for (const [line, text] of [[oldLine, oldText], [newLine, newText]]) {
      const cell = element('td');
      cell.append(element('p', text.length ? line + '行目から' : '該当行なし'), element('pre', text.join('\n')));
      row.append(cell);
    }
    body.append(row);
  }
  table.append(head, body);
  const commit = element('a', 'Gitコミットを開く');
  commit.href = 'https://github.com/groovywave/tochigi-reiki-git/commit/' + encodeURIComponent(revision.sha);
  commit.target = '_blank';
  commit.rel = 'noopener noreferrer';
  $('history-result').replaceChildren(commit, revision.rows.length ? table : element('p', '本文に差分はありません。'));
  $('history-status').textContent = revision.date + ' ｜ ' + revision.sha.slice(0, 12) +
    (Number($('revision').value) === revisions.length - 1 ? ' ｜ Gitでの初回収録。旧版はありません。' : '');
}
$('revision').onchange = renderRevision;
$('history-law').onchange = () => {
  historyRequest++;
  $('revision').replaceChildren();
  $('history-result').replaceChildren();
  $('history-status').textContent = '';
};
action('load-history', 'history-status', async () => {
  const id = $('history-law').value;
  if (!historyIndex.has(id) || !/^[a-zA-Z0-9]+$/.test(id)) throw Error('例規を選択してください');
  const request = ++historyRequest;
  const result = await getData('./data/history/' + id + '.json');
  if (request !== historyRequest) return;
  revisions = result;
  $('revision').replaceChildren(...revisions.map((r, i) => option(String(i), r.date + ' / ' + r.sha.slice(0, 10))));
  renderRevision();
});
addCondition();
renderCandidates();
initialize();
