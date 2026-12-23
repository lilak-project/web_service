// Every place the sidebar shows Home (its inbox decides there) also mounts the status line, so a
// refused decision is said, not dropped: "Move to bin" on a file a note uses again looked like
// nothing happening (2026-12-10).   node service_manager/tests/test_home_status.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
const homes = [...src.matchAll(/<HomeView[\s\S]*?\/>/g)]
assert.ok(homes.length >= 1, 'HomeView branches found')   // one since 2026-12-21: the tab-less Home is gone
for (const m of homes) {
  const after = src.slice(m.index + m[0].length, m.index + m[0].length + 400)
  assert.match(after, /^\s*(\{\/\*[\s\S]*?\*\/\}\s*)?<SettingsStatus \/>/, `no status line after HomeView at ${m.index}`)
}
console.log('home status line ok')
