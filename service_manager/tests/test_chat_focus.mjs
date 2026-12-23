// The chat (PortalChat) dims the page behind it (#41), closes when focus goes back to the page
// or a press lands on it (#42), and a picture click shows it large instead of saving it (#44).
//   node service_manager/tests/test_chat_focus.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
const css = readFileSync(new URL('../frontend/src/pages/portal/chat.css', import.meta.url), 'utf8')
assert.match(src, /<div className={`pc-dim\$\{hiding \? . pc-hidden. : ..\}`} onPointerDown=\{\(\) => onClose\?\.\(\)\} \/>/, 'dim layer closes on press')
assert.match(src, /addEventListener\('focusin', away\)/, 'focus outside closes')
assert.match(src, /activeElement\?\.tagName === 'IFRAME'\) onClose/, 'focus into a service frame closes')
assert.match(src, /className="pc-img"[^>]*onClick=\{\(\) => setBig\(true\)\}/, 'picture click opens the lightbox')
assert.doesNotMatch(src.match(/<img className="pc-img"[^>]*>/)[0], /save|download/, 'picture click does not save')
const z = (sel) => Number(css.match(new RegExp(`\\${sel} \\{[^}]*z-index: (\\d+)`))[1])
assert.ok(z('.pc-dim') < 70 && z('.pc-lightbox') > 70, 'dim under the chat, lightbox over it')
console.log('chat focus ok')

// 2026-12-16: a writing-bar hint stays on one line (cut where longer), and /issue's is short.
{ const { readFileSync: rf } = await import('node:fs')
  const css = rf(new URL('../frontend/src/pages/portal/chat.css', import.meta.url), 'utf8')
  const en = rf(new URL('../frontend/src/i18n/en.js', import.meta.url), 'utf8'), ko = rf(new URL('../frontend/src/i18n/ko.js', import.meta.url), 'utf8')
  assert.match(css, /\.pc-row textarea::placeholder \{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; \}/, 'one-line hint')
  const len = (src) => /pc_cmd_d_issue: '([^']*)'/.exec(src)[1].length
  assert.ok(len(en) <= 30 && len(ko) <= 20, '/issue hint fits the bar') }
console.log('chat hint ok')
