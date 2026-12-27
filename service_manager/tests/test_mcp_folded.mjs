// #48: the MCP page's connection panels start folded (Panel open={false}).
import { readFileSync } from 'node:fs'
import assert from 'node:assert'
const src = readFileSync(new URL('../frontend/src/pages/portal/McpView.jsx', import.meta.url), 'utf8')
for (const key of ['p_mcp_connections', 'p_mcp_add_cmd']) {
  const m = src.match(new RegExp(`<Panel[^>]*title=\\{tr\\('${key}'\\)\\}`))
  assert(m, `panel ${key} missing`)
  assert(/open=\{false\}/.test(m[0]), `panel ${key} should start folded`)
}
console.log('mcp folded ok')
// The set token's copy buttons say "copied" on themselves: a group's own page shows no ok message.
const rack = readFileSync(new URL('../frontend/src/pages/portal/RackView.jsx', import.meta.url), 'utf8')
for (const what of ['line', 'token']) assert(rack.includes(`tok.copied === '${what}' ? 'p_mcp_copied'`), `copy ${what} should say it copied`)
