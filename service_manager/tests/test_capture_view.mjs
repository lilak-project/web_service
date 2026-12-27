// A capture notice's View opens the Inbox's own large view (2026-12-17): one CaptureViewer with the
// same tools, Esc taken first, and a delete said to every list of captures.
//   node service_manager/tests/test_capture_view.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const src = readFileSync(new URL('../frontend/src/pages/portal/Captures.jsx', import.meta.url), 'utf8')
const shot = src.slice(src.indexOf('export function ShotView'), src.indexOf('export default function Captures'))
assert.match(shot, /<CaptureViewer /, 'notice View is the Inbox viewer')
assert.equal((src.match(/className="pl-cap-big"/g) || []).length, 1, 'one large view only')
for (const k of ['p_cap_send', 'p_cap_copy_pic', 'p_cap_copy_path', 'p_cap_delete', 'p_cap_close']) assert.ok(src.includes(`'${k}'`), k)
assert.match(src, /addEventListener\('keydown', key, true\)/, 'Esc caught first')
assert.match(src, /box\.current\?\.focus\(\)/, 'takes the keyboard from a service frame')
for (const f of ['SidebarPortal.jsx', 'PortalChat.jsx']) assert.match(readFileSync(new URL(`../frontend/src/pages/portal/${f}`, import.meta.url), 'utf8'), /addEventListener\(CAPTURES_CHANGED/, `${f} follows a delete`)
console.log('capture view ok')

// "See in the inbox" opens that capture there (2026-12-17): asked by name, the panel unfolds and shows it.
{ const side = readFileSync(new URL('../frontend/src/pages/portal/SidebarPortal.jsx', import.meta.url), 'utf8')
  assert.match(side, /openCapture\(shot\.name\);[^}]*openSettings\('inbox'\)/, 'notice asks for its capture')
  assert.match(src, /useState\(\(\) => !!pendingOpen\)/, 'a panel mounted after the ask opens')
  assert.match(src, /list\.findIndex\(\(c\) => c\.name === want\)/, 'opened by name, any page') }
console.log('capture see-in-inbox ok')
// The chat's "Capture the page now" (2026-12-21): one press takes it, attaches it, shuts the menu, and
// the line above the input shows what the message carries (the menu left open looked like a choice still to make).
{ const chat = readFileSync(new URL('../frontend/src/pages/portal/PortalChat.jsx', import.meta.url), 'utf8')
  const fn = chat.slice(chat.indexOf('async function shootBehind'), chat.indexOf('const dropAtt'))
  assert.match(fn, /if \(r\?\.ok\) \{ await attachCapture\(r\.name\); setPanel\(''\) \}/, 'a taken shot is attached and the menu shuts')
  assert.match(chat, /atts\.length > 0 && panel !== 'atts' && \(\s*<div className="pc-attline">/, 'the attachments show under a shut menu')
  assert.ok(chat.indexOf('{bigAtt && <Lightbox') > chat.indexOf('<div className="pc-input">'), 'their large view works with the menu shut') }
console.log('chat capture attaches ok')
// An issue's pictures open in the same large view (2026-12-21): its text, comments and sent files; the
// capture-only tools (send to note, path, delete) are left out of that view, Close and Esc stay.
{ const fb = readFileSync(new URL('../frontend/src/pages/portal/FeedbackView.jsx', import.meta.url), 'utf8')
  assert.match(fb, /import \{ CaptureViewer \} from '\.\/Captures'/)
  assert.match(fb, /<CaptureViewer plain list=\{\[pic\]\}/, 'issues open the large view, plain')
  assert.match(fb, /closest\?\.\('img'\)[^}]*onPic\(/, 'a picture in the markdown opens it')
  assert.match(fb, /<ReportFiles r=\{r\} onPic=\{onPic\} \/>/, 'a sent file opens it')
  assert.doesNotMatch(fb.slice(fb.indexOf('function ReportFiles'), fb.indexOf('export const KIND')), /target="_blank"[^>]*><img/, 'no new tab for a picture')
  const v = src.slice(src.indexOf('export function CaptureViewer'), src.indexOf('export function ShotView'))
  for (const k of ['notes.length > 0', 'disabled={!c.path}', 'sure="p_cap_delete_sure"']) assert.ok(v.includes(`{!plain && ${k}`) || v.includes(`!plain && <Button ${k}`) || new RegExp(`!plain && [^\\n]*${k.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`).test(v), `capture-only: ${k}`)
  assert.match(v, /'Escape'\) onClose\(\)/) }
console.log('issue pictures open large ok')
// The buttons answer for themselves (2026-12-24): what came of a press was said under the large view, unseen.
{ const tool = readFileSync(new URL('../frontend/src/pages/portal/ToolButton.jsx', import.meta.url), 'utf8')
  const css = readFileSync(new URL('../frontend/src/pages/portal/sidebar.css', import.meta.url), 'utf8')
  const v = src.slice(src.indexOf('export function CaptureViewer'), src.indexOf('export function ShotView'))
  assert.equal((v.match(/notify\(/g) || []).length, 1, 'only a delete, which closes the view, is said on the page')
  assert.match(tool, /if \(working\.current\) return/, 'no second press while at work')
  assert.match(css, /\.pl-tool:active/, 'a press shows')
  assert.match(css, /\.pl-tool-says > span \{ grid-area: 1 \/ 1; visibility: hidden/, 'no wording changes its size') }
console.log('tool buttons ok')
