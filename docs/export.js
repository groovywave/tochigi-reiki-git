const encoder = new TextEncoder();
const xml = value => String(value ?? '').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, '')
  .replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&apos;'}[char]));
const crcTable = Array.from({length: 256}, (_, n) => {
  for (let bit = 0; bit < 8; bit++) n = n & 1 ? (n >>> 1) ^ 0xedb88320 : n >>> 1;
  return n;
});

function zip(files) {
  const records = [];
  const directory = [];
  let offset = 0;
  let size = 0;
  for (const [path, content] of Object.entries(files)) {
    const name = encoder.encode(path);
    const data = encoder.encode(content);
    let crc = 0xffffffff;
    for (const byte of data) crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 255];
    crc ^= 0xffffffff;
    const local = new Uint8Array(30 + name.length);
    const central = new Uint8Array(46 + name.length);
    const l = new DataView(local.buffer);
    const c = new DataView(central.buffer);
    l.setUint32(0, 0x04034b50, true);
    c.setUint32(0, 0x02014b50, true);
    c.setUint16(4, 20, true);
    for (const [view, shift] of [[l, 0], [c, 2]]) {
      view.setUint16(4 + shift, 20, true);
      view.setUint16(12 + shift, 33, true);
      view.setUint32(14 + shift, crc, true);
      view.setUint32(18 + shift, data.length, true);
      view.setUint32(22 + shift, data.length, true);
      view.setUint16(26 + shift, name.length, true);
    }
    c.setUint32(42, offset, true);
    local.set(name, 30);
    central.set(name, 46);
    records.push(local, data);
    directory.push(central);
    offset += local.length + data.length;
    size += central.length;
  }
  const end = new DataView(new ArrayBuffer(22));
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, directory.length, true);
  end.setUint16(10, directory.length, true);
  end.setUint32(12, size, true);
  end.setUint32(16, offset, true);
  return new Blob([...records, ...directory, end.buffer],
    {type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}

export function workbook(rows) {
  const main = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
  const office = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
  const packageRel = 'http://schemas.openxmlformats.org/package/2006/relationships';
  // Excel has a 32,767-character limit per cell. Keep continuation cells to the right.
  const header = [...rows[0]];
  const split = new Map();
  for (const row of rows.slice(1)) {
    row.forEach((value, column) => {
      if (String(value ?? '').length <= 32000) return;
      const pieces = [...String(value ?? '').matchAll(/[\s\S]{1,16000}/gu)].map(match => match[0]);
      if (!split.has(column)) split.set(column, 0);
      split.set(column, Math.max(split.get(column), pieces.length - 1));
    });
  }
  for (const [column, n] of split) {
    for (let i = 1; i <= n; i++) header.push(rows[0][column] + '（続き ' + i + '）');
  }
  const data = rows.map((row, index) => {
    const cells = index ? [...row] : header;
    if (index) for (const [column, n] of split) {
      const raw = String(row[column] ?? '');
      const parts = raw.length <= 32000 ? [raw] : [...raw.matchAll(/[\s\S]{1,16000}/gu)].map(match => match[0]);
      cells[column] = parts[0];
      for (let i = 1; i <= n; i++) cells.push(parts[i] ?? '');
    }
    return '<row r="' + (index + 1) + '">' + cells.map(value =>
      '<c t="inlineStr"><is><t xml:space="preserve">' + xml(value) + '</t></is></c>').join('') + '</row>';
  }).join('');
  return zip({
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>' +
      '<Default Extension="xml" ContentType="application/xml"/>' +
      '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>' +
      '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
    '_rels/.rels': '<Relationships xmlns="' + packageRel + '"><Relationship Id="rId1" Type="' +
      office + '/officeDocument" Target="xl/workbook.xml"/></Relationships>',
    'xl/workbook.xml': '<workbook xmlns="' + main + '" xmlns:r="' + office +
      '"><sheets><sheet name="分析候補" sheetId="1" r:id="rId1"/></sheets></workbook>',
    'xl/_rels/workbook.xml.rels': '<Relationships xmlns="' + packageRel + '"><Relationship Id="rId1" Type="' +
      office + '/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
    'xl/worksheets/sheet1.xml': '<worksheet xmlns="' + main + '"><sheetData>' + data + '</sheetData></worksheet>',
  });
}

export function csv(rows) {
  const quote = value => '"' + String(value ?? '').replace(/^(?:\s*[=+@-]|[\t\r\n])/, "'$&").replaceAll('"', '""') + '"';
  return '\ufeff' + rows.map(row => row.map(quote).join(',')).join('\r\n');
}

export function download(name, blob) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}
