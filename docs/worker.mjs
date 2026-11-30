import {extract, scan, splitLaw} from './engine.mjs';

let corpus;
let citations;
const index = new Map();

self.onmessage = async ({data: {id, type, query}}) => {
  try {
    if (!corpus) {
      const response = await fetch('./data/laws.json', {cache: 'no-cache'});
      if (!response.ok) throw Error('データ取得に失敗しました（HTTP ' + response.status + '）');
      const value = await response.json();
      if (value.laws?.length !== value.expected || new Set(value.laws.map(law => law.id)).size !== value.expected) {
        throw Error('収録件数またはIDが一致しません');
      }
      corpus = value;
    }
    let result;
    if (type === 'load') {
      result = {as_of_date: corpus.as_of_date, expected: corpus.expected,
        laws: corpus.laws.map(({id, title, url}) => ({id, title, url}))};
    } else if (type === 'search') {
      if (!index.has(query.scope)) {
        index.set(query.scope, new Map(corpus.laws.map(law => [law.id, splitLaw(law, query.scope)])));
      }
      result = scan(corpus, query, index);
    } else if (type === 'graph') {
      citations ??= extract(corpus);
      result = citations;
    } else if (type === 'original') {
      result = corpus.laws.find(law => law.id === query);
    }
    self.postMessage({id, result});
  } catch (error) {
    self.postMessage({id, error: error.message});
  }
};
