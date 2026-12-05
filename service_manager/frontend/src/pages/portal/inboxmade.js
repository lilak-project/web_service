// Which decided inbox candidates get "Open what it made" (InboxView), kept free of React so
// tests/test_inbox_made.mjs runs it without a browser.

// A yes that made nothing to open: a bin (note, record, unused files) or tags (added in several places).
const MADE_NOT = new Set(['note_delete', 'record_delete', 'file_delete', 'tags'])

/** Approved, of a kind that makes a record, and `made` says where (one decided before it kept an id has none). */
export const opensMade = (c) => c?.status === 'approved' && !MADE_NOT.has(c.kind)
  && !!c.made?.svc && !!c.made?.proj && !!c.made?.id
