// The chat (PortalChat) dims the page behind it (#41), closes when focus goes back to the page
// or a press lands on it (#42), and a picture click shows it large instead of saving it (#44).
//   node service_manager/tests/test_chat_focus.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
const css = readFileSync(new URL('../frontend/src/pages/portal/chat.css', import.meta.url), 'utf8')
assert.match(src, /<div className="pc-dim" onPointerDown=\{\(\) => onClose\?\.\(\)\} \/>/, 'dim layer closes on press')
assert.match(src, /addEventListener\('focusin', away\)/, 'focus outside closes')
assert.match(src, /activeElement\?\.tagName === 'IFRAME'\) onClose/, 'focus into a service frame closes')
assert.match(src, /className="pc-img"[^>]*onClick=\{\(\) => setBig\(true\)\}/, 'picture click opens the lightbox')
assert.doesNotMatch(src.match(/<img className="pc-img"[^>]*>/)[0], /save|download/, 'picture click does not save')
const z = (sel) => Number(css.match(new RegExp(`\\${sel} \\{[^}]*z-index: (\\d+)`))[1])
assert.ok(z('.pc-dim') < 70 && z('.pc-lightbox') > 70, 'dim under the chat, lightbox over it')
console.log('chat focus ok')
