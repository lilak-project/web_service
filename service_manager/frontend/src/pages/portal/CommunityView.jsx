import { useEffect, useState } from 'react'
import { Avatar, avatarFor, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { Panel, Pill, Row } from './Field'
import { openIssue } from './FeedbackView'
import { Att } from './PortalChat'
import ChatTable from './ChatTable'
import { tableBlocks } from './chatTables'

function MessageBody({ text }) {
  return (tableBlocks(text) || [text]).map((block, i) => typeof block === 'string'
    ? <div key={i} className="cm-text">{block}</div>
    : <ChatTable key={i} rows={block} />)
}

/**
 * Community (대화방, #49): every chat room this account may use, its whole history and the
 * issues filed from it with /issue. Read only; writing is the chat's (the button opens it there).
 * Rooms and messages are the chat's own API; the issues are /reports/room (own, a manager all).
 */
const roomName = (r) => (r.key === 'portal' ? tr('pc_room_all') : r.key === 'system' ? tr('pc_room_system')
  : `${r.service_label} · ${r.label}`)
const when = (iso) => (iso ? new Date(iso).toLocaleString() : '')

export default function CommunityView() {
  const [rooms, setRooms] = useState([])
  const [room, setRoom] = useState('portal')
  const [side, setSide] = useState('talk')            // 'talk' | 'issues'
  const [msgs, setMsgs] = useState([])
  const [more, setMore] = useState(false)
  const [issues, setIssues] = useState([])
  const [err, setErr] = useState('')

  useEffect(() => { launcher.get('/chat/rooms').then((r) => setRooms(r.data || [])).catch((e) => setErr(errText(e, tr('p_failed')))) }, [])
  useEffect(() => {
    setMsgs([]); setIssues([]); setErr('')
    launcher.get('/chat/messages', { params: { room } })
      .then((r) => { const m = r.data.messages || []; setMsgs(m); setMore(m.length >= 80) })
      .catch((e) => setErr(errText(e, tr('p_failed'))))
    launcher.get('/reports/room', { params: { room } }).then((r) => setIssues(Array.isArray(r.data) ? r.data : [])).catch(() => {})
  }, [room])

  async function older() {
    if (!msgs.length) return
    try {
      const { data } = await launcher.get('/chat/messages', { params: { room, before: msgs[0].id } })
      const m = data.messages || []
      setMsgs((x) => [...m, ...x]); setMore(m.length >= 80)
    } catch (e) { setErr(errText(e, tr('p_failed'))) }
  }
  // The chat opens itself on a room when asked this way (a framed page's chat button does the same).
  const openChat = () => window.postMessage({ type: 'lilak:chat', room }, window.location.origin)

  const tabs = (
    <>
      {[['talk', tr('p_cm_talk')], ['issues', `${tr('p_cm_issues')} ${issues.length}`]].map(([k, l]) => (
        <button key={k} type="button" className="set-plain" aria-pressed={side === k} onClick={() => setSide(k)}>{l}</button>
      ))}
      <span style={{ flex: 1 }} />
      <button type="button" className="set-plain" onClick={openChat}>{tr('p_cm_open_chat')}</button>
    </>
  )
  return (
    <div className="cm-grid">
      <Panel title={tr('p_community')} className="cm-rooms">
        {rooms.map((r) => (
          <Row key={r.key} className={`cm-room${r.key === room ? ' on' : ''}`} onClick={() => setRoom(r.key)}
            role="button" tabIndex={0} onKeyDown={(e) => { if (e.key === 'Enter') setRoom(r.key) }}>{roomName(r)}</Row>
        ))}
      </Panel>
      <Panel strip={tabs} className="cm-main">
        {err && <Row className="empty">{err}</Row>}
        {side === 'talk' ? (<>
          {more && <Row><button type="button" className="set-plain" onClick={older}>{tr('p_cm_older')}</button></Row>}
          {!err && msgs.length === 0 && <Row className="empty">{tr('p_cm_empty')}</Row>}
          {msgs.map((m) => (
            <div key={m.id} className="cm-msg">
              <Avatar {...avatarFor({ username: m.author_username, shape: m.author_shape, color: m.author_color })} size={22} />
              <div className="cm-body">
                <div className="cm-head"><b>{m.author_name}</b>{m.via && <span> · {m.via}</span>}<span className="cm-time">{when(m.created_at)}</span></div>
                {m.reply_to_author && <div className="cm-quote">↳ {m.reply_to_author}: {m.reply_to_body}</div>}
                <MessageBody text={m.deleted ? '—' : m.body} />
                {(m.attachments || []).map((a) => <Att key={a.id} a={a} room={room} />)}
              </div>
            </div>
          ))}
        </>) : (<>
          <Row className="empty">{tr('p_cm_issues_hint')}</Row>
          {issues.length === 0 && <Row className="empty">{tr('p_cm_no_issues')}</Row>}
          {issues.map((r) => (
            <Row key={r.id} className="cm-issue" role="button" tabIndex={0} onClick={() => openIssue({ id: r.id })}
              onKeyDown={(e) => { if (e.key === 'Enter') openIssue({ id: r.id }) }}>
              <span className="mono">{r.number ? `#${r.number}` : `P${r.id}`}</span>
              <span className="cm-subj" title={r.subject}>{r.subject}</span>
              <Pill tone={r.status === 'open' ? 'warn' : 'ok'}>{r.status}</Pill>
              <span className="cm-time">{when(r.created_at)}</span>
            </Row>
          ))}
        </>)}
      </Panel>
    </div>
  )
}
