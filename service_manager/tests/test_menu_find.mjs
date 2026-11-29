// The settings bar's find box (frontend/src/pages/portal/menufind.js, issue #41), without a browser.
//   node service_manager/tests/test_menu_find.mjs
import assert from 'node:assert/strict'
import { findMenu } from '../frontend/src/pages/portal/menufind.js'

const menu = [['home', 'home', 'Home'], ['me', 'user', 'My account'], ['mcp', 'robot', 'MCP'], ['system', 'sliders', 'System']]
const say = (k) => ({ p_language: 'Language', p_mcp_tokens: 'MCP tokens', passkey_title: 'Passkeys' })[k] || k
const keys = (q) => findMenu(menu, q, say).map(([k]) => k)
assert.deepEqual(keys(''), ['home', 'me', 'mcp', 'system'])       // nothing typed: all of them
assert.deepEqual(keys('account'), ['me'])                          // by the page's name
assert.deepEqual(keys('LANGUAGE'), ['me'])                         // by what the page holds, any case
assert.deepEqual(keys('mcp tokens').sort(), ['mcp', 'system'])     // every word must match
assert.deepEqual(keys('nothing-here'), [])
console.log('menu find ok')
