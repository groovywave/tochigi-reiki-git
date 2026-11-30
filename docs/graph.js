export const kinds = {'直接引用': '#145c85', '間接的依存関係': '#16786a', '推定関係': '#a26015', 'AI分析': '#753a93'};
const namespace = 'http://www.w3.org/2000/svg';
function node(tag, attrs, text) {
  const result = document.createElementNS(namespace, tag);
  for (const [key, value] of Object.entries(attrs)) result.setAttribute(key, value);
  if (text !== undefined) result.textContent = text;
  return result;
}

export function drawNetwork(view, select) {
  const columns = new Map();
  for (const n of view.nodes) {
    if (!columns.has(n.level)) columns.set(n.level, []);
    columns.get(n.level).push(n);
  }
  const width = Math.max(440, columns.size * 250);
  const height = Math.max(140, Math.max(...[...columns.values()].map(group => group.length)) * 54 + 42);
  const svg = node('svg', {width, height, viewBox: '0 0 ' + width + ' ' + height,
    'aria-label': '依存関係ネットワーク'});
  svg.append(node('rect', {width, height, fill: '#fff'}));
  const positions = new Map();
  for (const [level, group] of columns) {
    group.forEach((n, i) => positions.set(n.id, {x: 126 + 250 * level, y: (height - (group.length - 1) * 54) / 2 + i * 54}));
  }
  const defs = node('defs', {});
  for (const [index, color] of Object.values(kinds).entries()) {
    const marker = node('marker', {id: 'arrow-' + index, viewBox: '0 0 10 10', refX: 9, refY: 5,
      markerWidth: 6, markerHeight: 6, orient: 'auto-start-reverse'});
    marker.append(node('path', {d: 'M 0 0 L 10 5 L 0 10 z', fill: color}));
    defs.append(marker);
  }
  svg.append(defs);
  for (const edge of view.edges) {
    const a = positions.get(edge.source);
    const b = positions.get(edge.target);
    const sign = Math.sign(b.x - a.x);
    const start = a.x + (sign || 1) * 103;
    const end = b.x - (sign || -1) * 104;
    const path = a.x === b.x
      ? 'M ' + start + ' ' + (a.y - 6) + ' C ' + (start + 25) + ' ' + (a.y - 18) + ' ' + (end + 25) + ' ' + (b.y + 18) + ' ' + end + ' ' + (b.y + 6)
      : 'M ' + start + ' ' + a.y + ' C ' + ((start + end) / 2) + ' ' + a.y + ' ' + ((start + end) / 2) + ' ' + b.y + ' ' + end + ' ' + b.y;
    const line = node('path', {d: path, fill: 'none', stroke: kinds[edge.kind], 'stroke-width': 1.6,
      'stroke-dasharray': edge.kind === '推定関係' ? '3 5' : edge.kind === '間接的依存関係' ? '9 5' : 'none',
      'marker-end': 'url(#arrow-' + Object.keys(kinds).indexOf(edge.kind) + ')'});
    line.append(node('title', {}, edge.kind + (edge.impact ? ' ／ ' + edge.impact : '')));
    svg.append(line);
  }
  for (const entry of view.nodes) {
    const {x, y} = positions.get(entry.id);
    const group = node('g', {role: 'button', tabindex: 0, 'aria-label': entry.title});
    group.append(node('title', {}, entry.title), node('rect', {x: x - 103, y: y - 18, width: 206,
      height: 36, rx: 6, fill: entry.level ? '#eef5fa' : '#d4eef0', stroke: '#38627e'}));
    const label = [...entry.title];
    group.append(node('text', {x, y: y + 5, 'font-size': 12, 'font-family': 'sans-serif', 'text-anchor': 'middle',
      fill: '#18334b'}, label.length > 15 ? label.slice(0, 14).join('') + '…' : entry.title));
    group.onclick = () => select(entry);
    group.onkeydown = event => {
      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(entry); }
    };
    svg.append(group);
  }
  return svg;
}

export async function graphImage(svg, format) {
  const source = new Blob([new XMLSerializer().serializeToString(svg)], {type: 'image/svg+xml;charset=utf-8'});
  if (format === 'svg') return source;
  const url = URL.createObjectURL(source);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    const canvas = document.createElement('canvas');
    canvas.width = img.width;
    canvas.height = img.height;
    canvas.getContext('2d').drawImage(img, 0, 0);
    return await new Promise((resolve, reject) =>
      canvas.toBlob(blob => blob ? resolve(blob) : reject(Error('PNGの生成に失敗しました')), 'image/png'));
  } finally { URL.revokeObjectURL(url); }
}
