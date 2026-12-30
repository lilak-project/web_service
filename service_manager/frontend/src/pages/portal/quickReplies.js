// Only a trailing group of standalone links. The visible label is the entire payload.
export function quickReplies(body) {
  const lines = body.trimEnd().split(/\r?\n/)
  const choices = []
  while (lines.length && choices.length < 5) {
    const match = /^\[([^\[\]\x00-\x1f\u200b-\u200f\u202a-\u202e\u2066-\u2069]{1,100})\]\(send\)$/.exec(lines.at(-1))
    if (!match) break
    const label = match[1].trim()
    if (!label || /^[/@]/.test(label)) break
    choices.unshift(label)
    lines.pop()
  }
  if (!choices.length || lines.filter(l => /^\s*(?:```|~~~)/.test(l)).length % 2) return { body, choices: [] }
  return { body: lines.join('\n').trimEnd(), choices }
}
