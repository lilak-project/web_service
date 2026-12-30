import assert from 'node:assert/strict'
import { csvRows, tableBlocks } from '../frontend/src/pages/portal/chatTables.js'
assert.deepEqual(csvRows('\uFEFF이름,값\r\n"가,나",001\r\n"두\n줄","a""b"\n'),
  [['이름','값'],['가,나','001'],['두\n줄','a"b']])
assert.deepEqual(csvRows('A\tB\n1\t2', '\t'), [['A','B'],['1','2']])
assert.equal(csvRows('x,y\n'.repeat(110)).length, 101)
assert.deepEqual(tableBlocks('설명\n| A | B |\n|---|---:|\n| 1 | 가\\|나 |\n끝'),
  ['설명',[['A','B'],['1','가|나']],'끝'])
assert.equal(tableBlocks('a | b\nnot a table'), null)
assert.equal(tableBlocks('~~~\na|b\n---|---\n~~~'), null)
console.log('chat tables ok')
