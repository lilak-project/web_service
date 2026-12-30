// Keep cells as strings, including leading zeroes and formula-like text.
export function csvRows(text, delimiter = ',') {
  const rows = []
  let row = [], cell = '', quoted = false
  const source = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  for (let i = 0; i < source.length; i++) {
    const ch = source[i]
    if (quoted) {
      if (ch !== '"') cell += ch
      else if (source[i + 1] === '"') { cell += '"'; i++ }
      else quoted = false
    } else if (ch === '"' && !cell) quoted = true
    else if (ch === delimiter || ch === '\n') {
      row.push(cell)
      cell = ''
      if (row.length > 64) return []
      if (ch === '\n') {
        rows.push(row)
        row = []
        if (rows.length > 100) break
      }
    } else cell += ch
  }
  if (quoted) return []
  if (row.length || cell) rows.push([...row, cell])
  return rows
}

function cells(line) {
  return line.trim().replace(/^\||(?<!\\)\|$/g, '').split(/(?<!\\)\|/).map(s => s.trim().replace(/\\\|/g, '|'))
}

// Parse only pipe tables. Keep ordinary chat, issue links and mentions intact.
export function tableBlocks(text) {
  if (!text?.includes('|')) return null
  const lines = text.split(/\r?\n/)
  const blocks = []
  let start = 0, fenced = false
  for (let i = 0; i < lines.length - 1; i++) {
    if (/^\s*(?:```|~~~)/.test(lines[i])) fenced = !fenced
    if (fenced || !lines[i].includes('|') || !lines[i+1].includes('|')) continue
    const headers = cells(lines[i]), rule = cells(lines[i+1])
    if (headers.length !== rule.length || !rule.every(v => /^:?-{3,}:?$/.test(v))) continue
    if (i > start) blocks.push(lines.slice(start, i).join('\n'))
    const rows = [headers]
    i++
    while (i + 1 < lines.length && lines[i+1].includes('|')) rows.push(cells(lines[++i]))
    blocks.push(rows)
    start = i + 1
  }
  if (!blocks.length) return null
  if (start < lines.length) blocks.push(lines.slice(start).join('\n'))
  return blocks
}
