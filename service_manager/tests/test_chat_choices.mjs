import assert from 'node:assert/strict'
import { quickReplies } from '../frontend/src/pages/portal/quickReplies.js'
assert.deepEqual(quickReplies('선택\n\n[표 보기](send)\n[다시](send)'), {body:'선택', choices:['표 보기','다시']})
for (const s of ['[제목](https://example.org)', '[/issue](send)', '[@agent](send)', '~~~\n[예시](send)', '[표 보기](send) 다음']) {
  assert.deepEqual(quickReplies(s), {body:s, choices:[]})
}
console.log('chat choices ok')
