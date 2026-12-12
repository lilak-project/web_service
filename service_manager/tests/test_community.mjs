// #49 Community (대화방): the account menu has the page, and the chat's /issue sends the room it was
// typed in, so the page can list a room's issues.   node service_manager/tests/test_community.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const read = (f) => readFileSync(new URL(`../frontend/src/${f}`, import.meta.url), 'utf8')
assert.match(read('pages/portal/PortalChat.jsx'), /launcher\.post\('\/reports', \{[^}]*chat_room: room \}/, '/issue sends its room')
const acc = read('pages/portal/AccountView.jsx')
assert.match(acc, /\['community', 'chats', tr\("p_community"\)\]/, 'in the account menu')
assert.match(acc, /tab === 'community' \? <CommunityView \/>/, 'the page is drawn')
const page = read('pages/portal/CommunityView.jsx')
assert.match(page, /'\/reports\/room'/, 'issues come from the room endpoint')
assert.doesNotMatch(page, /launcher\.(post|put|delete)/, 'read only')
for (const f of ['i18n/ko.js', 'i18n/en.js']) assert.match(read(f), /p_community:/, `${f} has the name`)
console.log('community ok')
