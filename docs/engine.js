const number = '[0-9〇零一二三四五六七八九十百千万]+';
const article = '第' + number + '条(?:の' + number + ')*';
const articleHeading = new RegExp('^#{1,6} (' + article + ')');
const provision = article + '(?:第' + number + '項)?(?:第' + number + '号)?';
const clause = new RegExp('^(' + number + ')[　\\t ]+');
const item = /^- [(（]([^）)]+)[)）](?:の([0-9〇零一二三四五六七八九十百千万]+))?\s/;
export const types = ['直接的影響', '間接的影響', '実務上の影響', '影響なし', '要確認'];
export const normalize = text => text.normalize('NFKC');

export function splitLaw(law, scope) {
  const lines = law.text.split('\n');
  const blocks = [];
  let start = 0;
  let section = '前文';
  let heading = section;
  let paragraph = 1;
  let location = section;
  function next(index, label) {
    if (index > start) {
      const text = lines.slice(start, index).join('\n').trimEnd();
      if (text.trim()) blocks.push({id: law.id + ':' + scope + ':' + (start + 1),
        lawId: law.id, title: law.title, url: law.url, line: start + 1, location, text});
    }
    location = label;
    start = index;
  }
  for (const [index, line] of lines.entries()) {
    const a = line.match(articleHeading);
    if (/^#{1,6} /.test(line)) {
      if (!a) section = line.replace(/^#+ /, '');
      heading = a && section.startsWith('附則') ? section + ' ' + a[1] : a?.[1] ?? section;
      paragraph = 1;
      next(index, a && scope !== 'article' ? heading + ' 第1項' : heading);
      continue;
    }
    const p = line.match(clause);
    if (p && scope !== 'article') {
      paragraph = p[1];
      next(index, heading + ' 第' + paragraph + '項');
      continue;
    }
    const i = line.match(item);
    if (i && scope === 'item') next(index, heading + ' 第' + paragraph + '項 第' + i[1] + '号' +
      (i[2] ? 'の' + i[2] : ''));
  }
  next(lines.length, location);
  return blocks;
}

export function checkQuery(query) {
  if (!query || !['article', 'paragraph', 'item'].includes(query.scope) ||
      !['AND', 'OR'].includes(query.mode) || !Array.isArray(query.conditions) ||
      query.conditions.length < 1 || query.conditions.length > 100) throw Error('検索条件の形式を確認してください');
  return query.conditions.map(c => {
    if (!c || typeof c.pattern !== 'string' || !c.pattern.trim() || c.pattern.length > 1000 ||
        !['text', 'regex'].includes(c.kind) || typeof c.exclude !== 'boolean') {
      throw Error('検索語、検索種別、除外の指定を確認してください');
    }
    const pattern = c.kind === 'regex' ? new RegExp(c.pattern, 'u') : normalize(c.pattern);
    return {...c, test: typeof pattern === 'string' ? text => text.includes(pattern) : text => pattern.test(text)};
  });
}

export function scan(corpus, query, index = new Map()) {
  const conditions = checkQuery(query);
  const counts = conditions.map(({pattern, kind, exclude}) => ({pattern, kind, exclude, units: 0, laws: 0}));
  const hits = [];
  const errors = [];
  let processed = 0;
  for (const law of corpus.laws) {
    try {
      const blocks = index.get(query.scope)?.get(law.id) ?? splitLaw(law, query.scope);
      const seen = new Set();
      for (const block of blocks) {
        const text = normalize(block.text);
        const matched = conditions.map((c, i) => {
          const yes = c.test(text);
          if (yes) {
            counts[i].units++;
            seen.add(i);
          }
          return yes;
        });
        const included = conditions.flatMap((c, i) => c.exclude ? [] : [matched[i]]);
        if (conditions.some((c, i) => c.exclude && matched[i])) continue;
        if (included.length && !(query.mode === 'AND' ? included.every(Boolean) : included.some(Boolean))) continue;
        hits.push({...block, matched: conditions.flatMap((c, i) => matched[i] ? [c.pattern] : [])});
      }
      for (const i of seen) counts[i].laws++;
      processed++;
    } catch (error) {
      errors.push({lawId: law.id, error: error.message});
    }
  }
  return {hits, audit: {expected: corpus.expected, processed, errors, counts,
    matchingLaws: new Set(hits.map(h => h.lawId)).size, matchingUnits: hits.length, query}};
}

const localReference = '同(?:法(?!人)|令|規則|条例|条|項|号)|前(?:条|項|号)|次(?:条|項|号)';
const numberedName = /([\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}ー・A-Za-z0-9]{1,190}?(?:法律|条例|規則|規程|省令|政令|施行令|憲法|法|告示|要綱))\(((?:明治|大正|昭和|平成|令和)(?:元|\d+)年[^()。]{0,30}?第\d+号)/gu;
const commonNames = ['日本国憲法', '地方自治法', '地方税法', '消費税法', '地方公務員法', '行政手続法',
  '個人情報の保護に関する法律', '道路法', '建築基準法', '学校教育法', '森林法', '河川法', '民法', '刑法'];
const suffix = '(?:施行令|施行規則|施行細則)';
const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

export function extract(corpus) {
  const names = new Map(commonNames.map(name => [name, {id: 'external:' + name, title: name}]));
  for (const law of corpus.laws) {
    const name = normalize(law.title);
    const existing = names.get(name);
    names.set(name, existing && !existing.id.startsWith('external:')
      ? {id: 'ambiguous:' + name, title: name, ambiguous: true} : law);
  }
  const numbered = new Map();
  for (const law of corpus.laws) {
    for (const match of normalize(law.text).matchAll(numberedName)) {
      const name = match[1].replace(/^.*(?:法律である|規定する|掲げる|基づく|に定める|適用する|を除く|による廃止前の|において)/, '');
      if (name.length < 3 || /^(?:この|本|同|旧)?(?:法律|条例|規則|規程|省令|政令|告示|要綱)$/.test(name)) continue;
      if (!numbered.has(match[2])) numbered.set(match[2], new Set());
      numbered.get(match[2]).add(name);
    }
  }
  for (const variants of numbered.values()) {
    const ordered = [...variants].sort((a, b) => Number(names.has(b)) - Number(names.has(a)) || a.length - b.length);
    for (const name of ordered) {
      if (name !== ordered[0] && name.endsWith(ordered[0])) continue;
      if (!names.has(name)) names.set(name, {id: 'external:' + name, title: name, learned: true});
    }
  }
  const alternatives = [...names.keys()].sort((a, b) => b.length - a.length).map(escape).join('|');
  const direct = new RegExp('(' + alternatives + ')(?!' + suffix + ')', 'gu');
  const definition = /以下([^。\n「」]{0,35})「([^」\n]{1,40})」(?:と|を)いう/g;
  const edges = [];
  const nodes = new Map(corpus.laws.map(({id, title, url}) => [id, {id, title, url}]));
  for (const law of corpus.laws) {
    const aliases = new Map();
    let previous;
    for (const block of splitLaw(law, 'article')) {
      const text = normalize(block.text);
      const originalLines = block.text.split('\n');
      const matches = [...text.matchAll(direct)].filter(m =>
        !text.startsWith('# ') || m.index > text.indexOf('\n'));
      const defs = [...text.matchAll(definition)];
      for (const def of defs) {
        const before = matches.findLast(m => m.index < def.index);
        if (!before || !/^\s*(?:\((?:(?:明治|大正|昭和|平成|令和)(?:元|\d+)年)[^()\n]{0,70}?号[。；;、,]?\s*|\()?$/u
          .test(text.slice(before.index + before[0].length, def.index))) continue;
        const values = aliases.get(def[2]) ?? [];
        values.push({law: names.get(before[0]), block: block.id, local: Boolean(def[1].trim()), index: def.index});
        aliases.set(def[2], values);
      }
      const refs = matches.map(m => ({index: m.index, raw: m[0], target: names.get(m[0]), kind: '直接引用'}));
      const shortcuts = [...new Set([...aliases.keys(), '法', '令', '条例', '規則', '省令', '政令'])].sort((a, b) => b.length - a.length);
      const short = new RegExp('(' + localReference + '|' + shortcuts.map(escape).join('|') +
        ')(' + provision + '|第' + number + '[項号])?', 'gu');
      const enactments = [...text.matchAll(/\((?:明治|大正|昭和|平成|令和)(?:元|\d+)年[^()。]{0,30}?第\d+号/gu)];
      for (const m of text.matchAll(short)) {
        if (enactments.some(e => e.index < m.index && m.index < e.index + e[0].length)) continue;
        if (matches.some(d => d.index <= m.index && m.index < d.index + d[0].length)) continue;
        if (!m[2] && !/^(?:同(?:法|令|規則|条例|条|項|号)|[前次][条項号])$/.test(m[1])) continue;
        refs.push({index: m.index, raw: m[0], abbreviation: m[1], provision: m[2] ?? ''});
      }
      for (const m of text.matchAll(new RegExp(provision, 'gu'))) {
        if (m.index < 8 && text.startsWith('### ')) continue;
        if (refs.some(r => r.index < m.index && (r.index + r.raw.length > m.index ||
          /^(?:\([^()]{0,95}\)\s*)?$/.test(text.slice(r.index + r.raw.length, m.index))))) continue;
        refs.push({index: m.index, raw: m[0], provision: m[0], target: law, kind: '推定関係'});
      }
      const seen = new Set();
      for (const ref of refs.sort((a, b) => a.index - b.index)) {
        let {target, kind} = ref;
        const after = text.slice(ref.index + ref.raw.length, ref.index + ref.raw.length + 140);
        const cited = ref.provision || after.match(new RegExp('^(?:\\([^()]{0,95}\\)\\s*)?(' + provision + ')'))?.[1] || '';
        if (!target) {
          const applicable = (aliases.get(ref.abbreviation) ?? []).filter(a =>
            a.block === block.id ? a.index < ref.index : !a.local);
          const candidates = new Map(applicable.map(a => [a.law.id, a.law]));
          if (/^同[法令]|^同(?:条例|規則)/.test(ref.abbreviation)) target = previous;
          else if (/^(?:同|前|次)[条項号]$/.test(ref.abbreviation)) {
            target = ref.abbreviation.startsWith('同') ? previous : law;
          } else if (candidates.size === 1) target = candidates.values().next().value;
          target ??= {id: 'unresolved:' + law.id + ':' + ref.abbreviation, title: ref.abbreviation + '（参照先未確定）'};
          kind = '推定関係';
        }
        if (target.ambiguous || (target.learned && !cited && !/^\((?:明治|大正|昭和|平成|令和)/.test(after))) {
          kind = '推定関係';
        }
        if (!target.id.startsWith('unresolved:')) previous = target;
        const key = JSON.stringify([target.id, kind, ref.raw, cited]);
        if (seen.has(key)) continue;
        seen.add(key);
        if (!nodes.has(target.id)) nodes.set(target.id, {id: target.id, title: target.title});
        const row = text.slice(0, ref.index).split('\n').length - 1;
        const evidence = originalLines[row];
        edges.push({source: law.id, target: target.id, kind, citation: ref.raw, provision: cited,
          evidence, location: block.location, line: block.line + row, candidate: block.id});
      }
    }
  }
  return {nodes: [...nodes.values()], edges};
}

export function expand(graph, root, depth, direction, kinds, limit = 60) {
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  if (!nodes.has(root)) throw Error('起点を選択してください');
  const adjacency = new Map();
  function add(from, to, edge) {
    if (!adjacency.has(from)) adjacency.set(from, []);
    adjacency.get(from).push([to, edge]);
  }
  for (const edge of graph.edges) {
    if (!kinds.includes(edge.kind) && !(edge.kind === '直接引用' && kinds.includes('間接的依存関係'))) continue;
    if (direction !== 'incoming') add(edge.source, edge.target, edge);
    if (direction !== 'outgoing') add(edge.target, edge.source, edge);
  }
  const levels = new Map([[root, 0]]);
  const queue = [root];
  const edges = new Map();
  let truncated = false;
  function record(edge) {
    const key = JSON.stringify([edge.source, edge.target, edge.kind, edge.impact]);
    const grouped = edges.get(key);
    if (grouped) grouped.references.push(edge);
    else edges.set(key, {...edge, references: [edge]});
  }
  for (const from of queue) {
    const level = levels.get(from);
    if (level >= depth) continue;
    for (const [to, edge] of adjacency.get(from) ?? []) {
      if (!levels.has(to)) {
        if (queue.length >= limit) {
          truncated = true;
          continue;
        }
        levels.set(to, level + 1);
        queue.push(to);
      }
      if (kinds.includes(edge.kind)) record(edge);
    }
  }
  if (kinds.includes('間接的依存関係')) {
    for (const orientation of ['outgoing', 'incoming']) {
      if (direction !== 'both' && direction !== orientation) continue;
      const paths = new Map([[root, []]]);
      for (const [from, path] of paths) {
        if (path.length === depth) continue;
        for (const [to, edge] of adjacency.get(from) ?? []) {
          if (paths.has(to) || !levels.has(to) || edge.kind !== '直接引用' ||
              (orientation === 'outgoing' ? edge.source !== from : edge.target !== from)) continue;
          const chain = orientation === 'outgoing' ? [...path, edge] : [edge, ...path];
          paths.set(to, chain);
          if (chain.length > 1) {
            record({source: chain[0].source, target: chain.at(-1).target, kind: '間接的依存関係',
              evidence: chain.map(e => nodes.get(e.source).title).concat(nodes.get(chain.at(-1).target).title).join(' → '),
              chain});
          }
        }
      }
    }
  }
  return {nodes: queue.map(id => ({...nodes.get(id), level: levels.get(id)})), edges: [...edges.values()], truncated};
}

export function validateAnalysis(value, hits, date) {
  if (!value || value.as_of_date !== date || !Array.isArray(value.results)) {
    throw Error('基準日と results 配列を確認してください');
  }
  const seen = new Set();
  return value.results.map(row => {
    if (!row || !hits.has(row.id) || seen.has(row.id) || !types.includes(row.type) ||
        typeof row.reason !== 'string' || !row.reason.trim() || row.reason.length > 10000 ||
        !Array.isArray(row.dependencies) || row.dependencies.length > 50 ||
        row.dependencies.some(d => !d || typeof d.target !== 'string' || !d.target.trim() || d.target.length > 300)) {
      throw Error('候補ID、重複、影響区分、判断根拠、依存先を確認してください');
    }
    seen.add(row.id);
    return {id: row.id, type: row.type, reason: row.reason,
      dependencies: row.dependencies.map(d => ({target: d.target.trim()}))};
  });
}
