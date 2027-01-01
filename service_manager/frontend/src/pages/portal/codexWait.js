// Old relay versions stored each tick as a reply. Leave history intact on
// disk but draw the current wait in a single row under the request.
export const oldNotice = m => m.via && m.reply_to_id && m.body?.startsWith('⏳ 자동 안내 · ')

// The portal serializes naive UTC datetimes. Preserve explicit offsets too.
export function chatTimestamp(stamp) {
  if (!stamp) return NaN
  return Date.parse(/(?:Z|[+-]\d\d:\d\d)$/i.test(stamp) ? stamp : stamp + 'Z')
}

export function pendingSince(messages) {
  const pending = new Map()
  for (const m of messages) {
    if (m.deleted || oldNotice(m)) continue
    if (m.via && m.reply_to_id && !m.body.startsWith('[진행]')) pending.delete(m.reply_to_id)
    if (m.via || m.run || !/^@codex(?:\s|$)/i.test(m.body)) continue
    const start = chatTimestamp(m.created_at)
    if (Number.isFinite(start)) pending.set(m.id, start)
  }
  return pending
}

export function isNetworkError(error) {
  if (error?.response) return [502, 503, 504].includes(error.response.status)
  return ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(error?.code) ||
    error?.message === 'Network Error'
}
