import Select from 'lilak-ui/components/Select.jsx'
import { useEffect, useState } from 'react'
import { Button, Icon, tr } from 'lilak-ui'
import { launcher, errText } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Row, Pill, fieldInput, fieldMuted, fieldChip } from './Field'
import { notify } from './settingsMsg'
import { lookOf } from './RackView'
import Tile from './ServiceTile'

/**
 * GroupManagePanel — a service group's settings, in the same panels the account
 * screens are built from. The sidebar's band IS the group, so its tools do not
 * have to live in its header, and a modal for access was one layer too many.
 */
const VIS = [[0, 'portal_vis_public'], [1, 'portal_vis_private'], [2, 'portal_vis_protected'], [3, 'portal_vis_admin']]

/** Show / hide one card on the cover. The endpoint differs for a builtin, the
 *  meaning does not — and it is the one setting every band's members share, so
 *  both panels below offer it on the member row itself. */
async function setCardHidden(card, hidden, L, onChanged) {
  const builtin = !!card.builtin
  try {
    await launcher.put(builtin ? '/admin/home-builtin' : '/admin/home-service',
      builtin ? { key: card.builtin, hidden } : { name: card.name, hidden })
    const n = card.label || card.name
    notify(hidden ? tr("p_hidden_2", n) : tr("p_shown_2", n), 'ok')
    onChanged?.()
  } catch (e) { notify(errText(e, tr("p_failed")), 'bad') }
}

/** One member of a band: what it is, whether the cover shows it, and the toggle. */
function MemberRow({ card, L, onChanged, onHide }) {
  return (
    <Row>
      <Tile small icon={card.icon || 'circle'} color={card.color} look={lookOf(card)} />
      <span>{card.label || card.name}</span>
      {card.hidden ? <Pill tone="warn">{tr("p_hidden")}</Pill> : <Pill tone="ok">{tr("p_shown")}</Pill>}
      <span className="sp" />
      <Button variant={card.hidden ? 'warning' : 'secondary'}
        onClick={() => (onHide ? onHide(card, !card.hidden) : setCardHidden(card, !card.hidden, L, onChanged))}>
        <Icon name={card.hidden ? 'eye' : 'eye-off'} size={15} />
        {card.hidden ? tr("p_show") : tr("p_hide")}
      </Button>
    </Row>
  )
}

/** What only a shared group's own page has, under its panel from Service groups (RackView onlyGroup):
 *  its members' own cover switch, and what lands on every member at once. The same rows as that
 *  panel — a tinted title cell, the content beside it (.rk-grp). */
export default function GroupManagePanel({ group, members = [], onChanged }) {
  const { t } = useLang()
  const [users, setUsers] = useState([])
  const [info, setInfo] = useState(null)       // { services, grants }
  const [pick, setPick] = useState('')
  const [asAdmin, setAsAdmin] = useState(false)

  async function load() {
    try {
      const [u, p] = await Promise.all([
        launcher.get('/admin/users'),
        launcher.get(`/admin/service-groups/${group.id}/permissions`),
      ])
      setUsers(u.data || []); setInfo(p.data)
    } catch (e) { notify(errText(e, 'load failed'), 'bad') }
  }
  useEffect(() => { load() }, [group.id])  // eslint-disable-line react-hooks/exhaustive-deps

  async function run(p, ok) {
    try { await p; if (ok) notify(ok, 'ok'); await load(); onChanged?.() }
    catch (e) { notify(errText(e, tr("p_failed")), 'bad') }
  }
  const setVis = (v) => v && run(launcher.put(`/admin/service-groups/${group.id}/visibility`, { visibility: Number(v) }),
    tr("p_applied_to_every_member"))
  const grant = () => pick && run(launcher.post(`/admin/service-groups/${group.id}/permissions`, { user_id: Number(pick), admin: asAdmin }),
    tr("p_granted_2")).then(() => { setPick(''); setAsAdmin(false) })
  const revoke = (uid) => run(launcher.delete(`/admin/service-groups/${group.id}/permissions`, { data: { user_id: uid } }),
    tr("p_revoked"))

  const grants = info?.grants || info?.users || []
  const LINE = { display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', minHeight: 30 }
  // A title cell down the whole block, its lines one under another beside it (as Admins in the panel).
  const stack = (label, lines) => (
    <div className="set-card adm-stack">
      <span>{label}</span>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 2, minWidth: 0 }}>
        {lines.map((line, i) => <div key={i} style={LINE}>{line}</div>)}
      </div>
    </div>
  )

  return (
    <Panel bare className="rk-setp rk-grp" title={tr("p_to_every_member_at_once")}
      hint={(info?.services || []).join(', ') || '—'}>
      {/* The members, with the one setting each of them has of its own. */}
      {stack(`${tr("p_members_2")} (${members.length})`, members.length ? members.map((c) => <>
        <Tile small icon={c.icon || 'circle'} color={c.color} look={lookOf(c)} />
        <span>{c.label || c.name}</span>
        {c.hidden ? <Pill tone="warn">{tr("p_hidden")}</Pill> : <Pill tone="ok">{tr("p_shown")}</Pill>}
        <span style={{ flex: 1 }} />
        <button type="button" onClick={() => setCardHidden(c, !c.hidden, null, onChanged)}>{c.hidden ? tr("p_show") : tr("p_hide")}</button>
      </>) : [<span style={fieldMuted}>{tr("p_none_yet_drag_a_card")}</span>])}
      {/* Everything here lands on EVERY member service at once — the reason a group is worth making. */}
      <Row className="cols" style={TWO}>
        <span className="sub">{tr("p_visibility")}</span>
        <span style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <Select value="" onChange={(e) => setVis(e.target.value)} style={{ ...fieldInput, maxWidth: 220 }}>
            <option value="">{tr("p_apply_to_all")}</option>
            {VIS.map(([v, k]) => <option key={v} value={v}>{t(k)}</option>)}
          </Select>
        </span>
      </Row>
      {stack(tr("p_access"), [
        grants.length === 0 ? <span style={fieldMuted}>{tr("p_nobody_yet")}</span>
          : grants.map((g) => (
            <span key={g.user_id ?? g.id ?? g.username} style={fieldChip}>
              {g.username}{g.admin ? ' · admin' : ''}
              <button type="button" className="set-plain set-x" title={tr("p_revoke")}
                onClick={() => revoke(g.user_id ?? g.id)}>✕</button>
            </span>
          )),
        <>
          <Select value={pick} onChange={(e) => setPick(e.target.value)} style={{ ...fieldInput, maxWidth: 220 }}>
            <option value="">{tr("p_pick_an_account")}</option>
            {users.map((u) => <option key={u.id} value={u.id}>{u.username}{u.role === 'manager' ? ' · admin' : ''}</option>)}
          </Select>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
            <input type="checkbox" checked={asAdmin} onChange={(e) => setAsAdmin(e.target.checked)} />
            {tr("p_as_admin")}
          </label>
          <button type="button" disabled={!pick} onClick={grant}>{tr("p_grant")}</button>
        </>,
      ])}
    </Panel>
  )
}
const TWO = { gridTemplateColumns: 'minmax(140px, 200px) 1fr' }

/**
 * FixedGroupPanel — the manage screen for the two bands the portal keeps for
 * itself, System and No group. Neither is a stored group, so it has no name,
 * icon or grants of its own and nothing to delete. What its members DO have is
 * a Home-screen setting each, so that is what this page is: one row per card,
 * shown or hidden, settable here. Everything else about a card stays on the
 * card's own page, one click away in the bar.
 */
// onHide(card, hidden): a personal sidebar's own hiding, instead of the shared cover's (a manager's).
export function FixedGroupPanel({ band, onChanged, onHide }) {
  const { lang } = useLang()
  const L = (ko, en) => (lang === 'ko' ? ko : en)
  const system = band.g.fixed
  const members = band.items || []


  return (
    <div className="svc-mg">
      <Panel bare title={band.g.name} hint={String(members.length)}>
        {members.length === 0 && (
          <Row className="empty">
            {system ? tr("p_no_builtin_tools")
              : tr("p_every_card_is_in_a")}
          </Row>
        )}
        {members.map((c) => <MemberRow key={`${c.name}/${c.project_card || ''}`} card={c} L={L} onChanged={onChanged} onHide={onHide} />)}
      </Panel>

    </div>
  )
}
