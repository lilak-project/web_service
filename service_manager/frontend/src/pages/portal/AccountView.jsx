import Select from 'lilak-ui/components/Select.jsx'
import { useEffect, useState } from 'react'
import { Button, Icon, Avatar, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { useLang } from '../../context/LangContext'
import GroupsAdmin from './GroupsAdmin'
import InvitesAdmin from './InvitesAdmin'
import PathsAdmin from './PathsAdmin'
import { Field, FieldActions, Panel, Row, Pill, fieldGrid, fieldInput, fieldMuted, fieldChip, FIELD_TEXT, FIELD_CARD_CLASS } from './Field'
import SystemAdmin from './SystemAdmin'
import McpView from './McpView'
import ShortcutsView from './ShortcutsView'
import HelpView from './HelpView'
import CommunityView from './CommunityView'
import SyncAll from './SyncAll'
import { notify } from './settingsMsg'
import FeedbackView from './FeedbackView'
import InboxView from './InboxView'
import AgentsView from './AgentsView'
import GuideView from './GuideView'
import ProfileEditor from './ProfileEditor'
import GroupMark from './GroupMark'
import CloseX from './CloseX'
import ExpandBox from './ExpandBox'
import PasskeysPanel from './PasskeysPanel'
import HomePlace from './HomePlace'
import NewAccount from './NewAccount'

const LANG_NAMES = { ko: '한국어', en: 'English', ja: '日本語', zh: '中文' }

/**
 * AccountView — account settings. A LEFT vertical menu switches between sub-tabs:
 * "My account" (everyone) and, for admins, "Accounts" / "Groups" / "Invite codes".
 * (The vertical menu is intentionally distinct from the horizontal main nav tabs.)
 */

// Card chrome moved to .set-card (settings.css); this is just the gap below one.
const card = { marginBottom: 10 }
const rowS = { display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }
const input = { ...fieldInput }
const pwOverlay = { position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }
const pwDialog = { background: 'var(--surface-1, #fff)', border: '1px solid var(--dock-border-default)', borderRadius: 8, padding: 16, width: 320, maxWidth: '90vw', boxShadow: '0 8px 32px rgba(0,0,0,0.25)' }

/**
 * Masked password prompt — replaces window.prompt() for anything that asks for a
 * password (window.prompt echoes input as plaintext and can't be masked).
 */
function PwPrompt({ title, confirmLabel, cancelLabel, onSubmit, onCancel }) {
  const [v, setV] = useState('')
  return (
    <div style={pwOverlay} onClick={onCancel}>
      <div style={pwDialog} onClick={(e) => e.stopPropagation()}>
        <div style={{ ...FIELD_TEXT, color: 'var(--dock-text-primary)', marginBottom: 10 }}>{title}</div>
        <input type="password" autoFocus value={v} onChange={(e) => setV(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter') onSubmit(v); if (e.key === 'Escape') onCancel() }}
          name="portal-confirm-pw" autoComplete="new-password" data-1p-ignore data-lpignore="true"
          style={{ ...input, width: '100%', marginBottom: 12 }} />
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <Button variant="secondary" onClick={onCancel}>{cancelLabel}</Button>
          <Button variant="primary" onClick={() => onSubmit(v)}>{confirmLabel}</Button>
        </div>
      </div>
    </div>
  )
}

// The settings sub-menu, shared so the header can drive it on narrow screens.
// Pages only a manager sees; the menu marks them, and draws a rule between two groups.
const MANAGER_GROUPS = [['map', 'sets', 'store'], ['accounts', 'groups', 'invites'], ['data', 'paths', 'system', 'mcp', 'auto'], ['sync', 'handshake']]
export const MANAGER_PAGES = new Set(MANAGER_GROUPS.flat())
export const managerGroup = (key) => MANAGER_GROUPS.findIndex((g) => g.includes(key))
export function settingsMenu(isManager, lang, canSets = false) {
  return [
    // Home and its pages first: the account menu is where the cover starts.
    ['home', 'home', tr("p_home")],
    ...(isManager ? [
      // Every service (the three looks on one page), then the sets that join their projects.
      ['map', 'tree', tr("p_home_tab_services")],
      ['sets', 'link', tr("p_rack_tab_sets")],
      ['store', 'gear', tr("p_home_tab_store")],
    ] : canSets ? [['sets', 'link', tr("p_rack_tab_sets")], ['invites', 'key', tr("p_invite_codes")]] : []),   // a project admin: sets, and codes for their projects
    ['me', 'user', tr("p_my_account")],
    // The inbox, then the issues (the issues page keeps its old key, so a remembered menu still opens it).
    ['inbox', 'bell', tr("p_inbox")],
    ['feedback', 'warning-circle', tr("p_feedback")],
    ['community', 'chats', tr("p_community")],     // #49: each chat room's history and the issues filed from it
    ['shortcuts', 'keyboard', tr("p_shortcuts")],   // #43: every key, by where it works
    ['help', 'book-open', tr("p_help")],   // #55, #27: guides and release notes (repository markdown)
    // ['agents', 'robot', tr("ag_title")],   // hidden until an AI API key is registered; the page (AgentsView) stays
    ...(isManager ? [
      ['accounts', 'users', tr("p_accounts")],
      ['groups', 'tree', tr("p_groups")],
      ['invites', 'key', tr("p_invite_codes")],
      ['data', 'stack', tr("p_data_mode")],          // what web_service keeps on disk, and cleaning it (DataView)
      ['paths', 'folder', tr("p_paths_title")],      // host paths each service may use (outside the portal's data)
      ['system', 'sliders', tr("p_system")],
      ['mcp', 'robot', 'MCP'],
      ['auto', 'refresh', tr("p_at_menu_name")],     // what runs by itself: pause it, take it off (AutoTasks)
      ['sync', 'link', tr("p_sa_tab")],
      ['handshake', 'plug', tr("p_handshake")],
    ] : []),
  ]
}

// tab/onTab make the active sub-tab controllable from the header; hideMenu drops
// the left sidebar (the header dropdown navigates instead) on narrow screens.
export default function AccountView({ isManager, onChanged, onAccountGone, tab: tabProp, onTab, hideMenu = false, homeDefault, onHomeDefault, agentFocus }) {
  const { lang, setLang, langs } = useLang()
  async function signOutEverywhere() {
    try {
      await launcher.post('/account/sign-out-everywhere')
      window.dispatchEvent(new Event('portal:signed-out'))   // this one went too
    } catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') }
  }
  // The language is the account's: saved on it, so it follows the person.
  async function changeLang(v) {
    setLang(v)
    try { await launcher.put('/account/prefs', { lang: v }); notify(tr('p_language_saved'), 'ok') }
    catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') }
  }
  // On <html>, so the bar beside this page changes the moment it is picked.
  const [density, setDensity] = useState(document.documentElement.dataset.portalBar || 'wide')
  async function changeDensity(v) {
    setDensity(v)
    if (v === 'wide') delete document.documentElement.dataset.portalBar
    else document.documentElement.dataset.portalBar = v
    try { await launcher.put('/account/prefs', { density: v }); notify(tr('p_density_saved'), 'ok') }
    catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') }
  }
  // The DAQ (NEON) screens' skin: each service's own, or one for all. The sidebar keeps the
  // browser's copy in step (SidebarPortal, `lilak.neon-skin`), which those pages follow at once.
  const [neonSkin, setNeonSkin] = useState(() => {
    try { const v = localStorage.getItem('lilak.neon-skin'); return v === 'tong' || v === 'neon' ? v : 'auto' } catch { return 'auto' }
  })
  async function changeNeonSkin(v) {
    setNeonSkin(v)
    window.dispatchEvent(new CustomEvent('portal:neon-skin', { detail: v }))
    try { await launcher.put('/account/prefs', { neonSkin: v }); notify(tr('p_skin_saved'), 'ok') }
    catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') }
  }
  async function changeHomeView(v) {
    onHomeDefault?.(v)
    try { await launcher.put('/account/prefs', { homeView: v }); notify(tr('p_home_view_saved'), 'ok') }
    catch (e) { notify(e?.response?.data?.detail || tr('p_failed'), 'bad') }
  }
  const L = (ko, en) => (lang === 'ko' ? ko : en)
  const [me, setMe] = useState(null)
  const [users, setUsers] = useState([])
  const [services, setServices] = useState([])
  const [requests, setRequests] = useState([])
  const [mine, setMine] = useState([])                 // my own access requests, newest first
  const [mailAsk, setMailAsk] = useState(null)         // my change of address, when held: { status, comments }
  const [groupFilter, setGroupFilter] = useState('')
  const [tabInner, setTabInner] = useState('me')       // uncontrolled fallback
  const tab = tabProp ?? tabInner                      // 'me' | 'feedback' | 'accounts' | …
  const setTab = onTab ?? setTabInner
  const [msg, setMsg] = useState('')
  const [f, setF] = useState({ code: '', cur: '', npw: '', email: '' })
  const [dname, setDname] = useState('')               // display-name edit field (login id stays fixed)
  const [openUser, setOpenUser] = useState(null)       // accounts: expanded user id
  const [agrant, setAgrant] = useState({ svc: '', proj: '' })   // scoped-admin grant form (open user)
  const [projCache, setProjCache] = useState({})                // svc -> [projects] for the grant dropdown
  const [pwAsk, setPwAsk] = useState(null)             // masked password prompt: { title, resolve }
  const setField = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }))
  // Promise-based replacement for window.prompt() for password entry (masked input).
  const askPassword = (title) => new Promise((resolve) => setPwAsk({ title, resolve }))

  async function load() {
    try {
      setMe((await launcher.get('/account')).data)
      // Requests this account may answer (a project admin has some too), and its own.
      setRequests((await launcher.get('/admin/access-requests')).data)
      const mr = (await launcher.get('/access-requests')).data
      setMine(mr.mine || [])
      setMailAsk(mr.email || null)
      if (mr.unseen) launcher.post('/access-requests/seen').then(() => window.dispatchEvent(new Event('portal:requests'))).catch(() => {})
      if (isManager) {
        setUsers((await launcher.get('/admin/users?detail=1')).data)
        setServices((await launcher.get('/admin/services')).data)
      }
    } catch (e) { const m = e?.response?.data?.detail || 'load failed'; setMsg(m); notify(m, 'bad') }
  }
  useEffect(() => { load() }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (me) setDname(me.display_name || me.username || '') }, [me?.display_name, me?.username])

  const say = (m, tone) => { setMsg(m); notify(m, tone) }
  async function run(p, ok) { try { const r = await p; say(ok(r), 'ok'); await load(); onChanged?.() } catch (e) { say(e?.response?.data?.detail || tr("p_failed"), 'bad') } }

  // ── self actions ──
  const redeem = () => f.code.trim() && run(launcher.post('/invite-codes/redeem', { code: f.code.trim() }),
    (r) => {
      setF((s) => ({ ...s, code: '' }))
      const d = r.data
      return d.kind === 'group' ? tr("p_joined_group", d.group)
        : tr("p_granted", d.service, d.project ? '/' + d.project : '')
    })
  const changePw = () => (f.cur && f.npw) && run(launcher.post('/account/password', { current_password: f.cur, new_password: f.npw }),
    (r) => {
      setF((s) => ({ ...s, cur: '', npw: '' }))
      // Every other session ended; this one carries on with the new token.
      if (r.data?.access_token) window.dispatchEvent(new CustomEvent('portal:token', { detail: r.data.access_token }))
      return tr("p_password_changed")
    })
  // Change only the display name (shown in the portal, nptoy, community). The login
  // id (username) is intentionally left fixed.
  const changeName = () => dname.trim() !== (me.display_name || me.username || '') && run(launcher.post('/account/profile', { display_name: dname.trim() || null }),
    () => tr("p_display_name_changed"))
  const requestEmail = () => f.email.trim() && run(launcher.post('/account/request-email', { new_email: f.email.trim() }),
    () => { setF((s) => ({ ...s, email: '' })); return tr("p_email_change_requested_awaiting_admin") })
  // Yearly re-verification: a code is mailed, then typed here. (vcode.echo: a laptop with no mailer.)
  const [vcode, setVcode] = useState(null)     // null = not asked; { text, echo }
  const reverify = async () => {
    try {
      const { data } = await launcher.post('/account/verify', {})
      setVcode({ text: '', echo: data.verify_code || '' })
      say(tr('p_verify_sent', data.email), 'ok')
    } catch (e) { say(e?.response?.data?.detail || tr("p_failed"), 'bad') }
  }
  const reverifyCode = () => run(launcher.post('/account/verify', { code: vcode.text }).then((r) => { setVcode(null); return r }),
    () => tr("p_verified_2"))
  async function deleteSelf() {
    const pw = await askPassword(tr("p_delete_your_account_this_cannot"))
    if (pw == null) return
    try { await launcher.delete('/account', { data: { password: pw } }); onAccountGone?.() } catch (e) { say(e?.response?.data?.detail || tr("p_failed"), 'bad') }
  }

  // ── admin actions on a user ──
  const adminSetPw = async (u) => { const p = await askPassword(tr("p_new_password_for", u.username)); if (p) run(launcher.post(`/admin/users/${u.id}/password`, { new_password: p }), () => tr("p_password_reset")) }
  const adminVerify = (u) => run(launcher.post(`/admin/users/${u.id}/verify`), () => tr("p_verified", u.username))
  const adminRequestVerify = (u) => run(launcher.post(`/admin/users/${u.id}/request-verify`), (r) => r.data.verify_url ? tr("p_verify_link_dev", r.data.verify_url) : tr("p_verification_requested"))
  const adminResetPwEmail = (u) => { if (!window.confirm(tr("p_issue_a_new_random_password", u.username))) return; run(launcher.post(`/admin/users/${u.id}/reset-password-email`), (r) => r.data.password ? tr("p_new_password_dev", r.data.password) : tr("p_emailed")) }
  const adminApprove = (u, approve) => run(launcher.post(`/admin/users/${u.id}/approve-email`, { approve }), () => approve ? tr("p_email_approved") : tr("p_rejected_2"))
  const adminDelete = async (u) => { const pw = await askPassword(tr("p_delete_enter_your_password_to", u.username)); if (pw == null) return; run(launcher.delete(`/admin/users/${u.id}`, { data: { password: pw } }), () => tr("p_deleted")) }
  const adminRole = (u) => {
    const to = u.role === 'manager' ? 'user' : 'manager'
    // Promoting to manager = GLOBAL admin over every service and project — warn first.
    if (to === 'manager' && !window.confirm(tr("p_promote_to_global_manager_a", u.username))) return
    run(launcher.post(`/admin/users/${u.id}/role`, { role: to }), () => tr("p_from_to", u.username, to))
  }
  const adminActive = (u) => run(launcher.post(`/admin/users/${u.id}/active`, { active: u.is_active === false }), () => (u.is_active === false ? tr('p_user_activated') : tr('p_user_deactivated')))
  const removeFromGroup = (u, g) => run(launcher.delete(`/admin/groups/${g.id}/members/${u.id}`), () => tr("p_removed_from", g.name))
  const resolveReq = (rid, action) => run(launcher.post(`/admin/access-requests/${rid}`, { action }).then((r) => { window.dispatchEvent(new Event('portal:requests')); return r }), () => action === 'approve' ? tr("p_approved") : tr("p_rejected_2"))
  // scoped (service/project) admin: grant sets is_admin (also grants access); revoke drops admin, keeps access.
  const grantScopedAdmin = (u) => agrant.svc && run(launcher.post('/admin/permissions', { user_id: u.id, service: agrant.svc, project: agrant.proj.trim(), admin: true }), () => { setAgrant({ svc: '', proj: '' }); return tr("p_admin_granted") })
  const revokeScopedAdmin = (u, p) => run(launcher.post('/admin/permissions', { user_id: u.id, service: p.service, project: p.project || '', admin: false }), () => tr("p_admin_revoked"))
  // Selecting a service loads its project list once, for the project dropdown
  // (a single-project service 404s → empty list → only "whole service" remains).
  async function agrantPickSvc(svc) {
    setAgrant({ svc, proj: '' })
    if (svc && !projCache[svc]) {
      try { const r = await launcher.get(`/services/${svc}/projects`); setProjCache((c) => ({ ...c, [svc]: r.data })) }
      catch { setProjCache((c) => ({ ...c, [svc]: [] })) }
    }
  }

  if (!me) return <div style={{ color: 'var(--dock-text-primary)', fontSize: 'var(--fs-small,12px)' }}>{msg || '…'}</div>

  const verifyText = (ago, left) => (ago == null ? tr("p_unverified")
    : tr("p_verified_d_ago_d_left", ago, left))
  const verifyChip = me.verification_current
    ? <Pill tone="ok">{verifyText(me.verify_days_ago, me.verify_days_left)}</Pill>
    : <Pill tone="bad">{tr("p_re_verify")}{me.verify_days_ago != null ? ` (${me.verify_days_ago}d)` : ''}</Pill>

  const MENU = settingsMenu(isManager, lang, !!me?.scoped_admin)
  const menuBtn = ([key, icon, label]) => {
    const on = tab === key
    return (
      <button key={key} type="button" onClick={() => setTab(key)} style={{
        display: 'flex', alignItems: 'center', gap: 8, width: '100%', textAlign: 'left',
        padding: '7px 4px', cursor: 'pointer', fontSize: 'var(--fs-medium, 14px)',
        border: 'none', background: 'transparent',
        color: on ? 'var(--dock-text-primary)' : 'var(--dock-text-primary)', fontWeight: on ? 600 : 400,
        textDecoration: on ? 'underline' : 'none', textUnderlineOffset: 4, textDecorationThickness: 2 }}><Icon name={icon} size={15} /> {label}</button>
    )
  }

  const permChips = (list, keyPrefix) => list.map((p, i) => (
    <span key={keyPrefix + i} style={{ ...fieldChip, fontFamily: 'var(--font-mono)' }}>
      {p.service}{p.project ? '/' + p.project : ' (' + tr("p_all") + ')'}{p.group ? ' · ' + p.group : ''}
    </span>
  ))

  // Requests waiting for this account's answer: every one for a manager, their projects' for an admin.
  const Requests = requests.length > 0 && (
    <Panel bare title={tr("p_access_requests")} hint={String(requests.length)}>
      {requests.map((r) => (
        <Row key={r.id}>
          <span>{r.username}</span>
          <span className="sub mono">→ {r.service}{r.project ? '/' + r.project : ''}</span>
          <span className="sp" />
          <Button variant="primary" onClick={() => resolveReq(r.id, 'approve')}>{tr("p_approve")}</Button>
          <Button variant="secondary" onClick={() => resolveReq(r.id, 'reject')}>{tr("p_reject")}</Button>
        </Row>
      ))}
    </Panel>
  )
  const reqTone = { approved: 'ok', rejected: 'bad', held: 'warn' }
  const reqWord = { approved: tr("p_approved"), rejected: tr("p_rejected_2"), pending: tr("p_req_waiting"), held: tr("p_ib_st_held") }
  // What the one who decides said when holding a request: read here, then ask again.
  const said = (list) => (list || []).map((m, i) => (
    <span key={i} className="sub" style={{ flexBasis: '100%' }}>{m.by}: {m.text}</span>
  ))

  const MyAccount = (
    <>
      {Requests}
      {mine.length > 0 && (
        <Panel bare title={tr("p_my_requests")} hint={String(mine.length)}>
          {mine.map((r) => (
            <Row key={r.id}>
              <span className="mono">{r.service}{r.project ? '/' + r.project : ''}</span>
              <Pill tone={reqTone[r.status]}>{reqWord[r.status] || r.status}</Pill>
              <span className="sub">{(r.created_at || '').slice(0, 10)}</span>
              {r.status === 'held' && (<>
                <span className="sp" />
                <Button variant="secondary" onClick={() => run(launcher.post('/access-requests', { service: r.service, project: r.project || '' }), () => tr("p_req_again_done"))}>{tr("p_req_again")}</Button>
              </>)}
              {said(r.comments)}
            </Row>
          ))}
        </Panel>
      )}
      <Panel title={tr("p_account")} hint={`@${me.username}${isManager ? ' · ' + tr("p_manager") : ''}`}>
        <Field label={tr("p_name")}>
          <span>{me.display_name || me.username}</span>
          {(me.groups || []).map((g) => (
            <span key={g.id} style={fieldChip}><GroupMark icon={g.icon} color={g.color} size={13} /> {g.name}</span>
          ))}
        </Field>

        <Field label={tr("p_profile_avatar")} align="start">
          <ProfileEditor me={me} onSaved={load} />
        </Field>

        <Field label={tr("p_display_name")}>
          <input value={dname} onChange={(e) => setDname(e.target.value)} placeholder={me.username} style={{ ...input, flex: 1 }}
            onKeyDown={(e) => e.key === 'Enter' && changeName()}
            name="portal-display-name" autoComplete="off" data-1p-ignore data-lpignore="true" />
        </Field>
        <FieldActions>
          <Button variant="secondary" disabled={dname.trim() === (me.display_name || me.username || '')} onClick={changeName}>{tr("p_update")}</Button>
          <span style={fieldMuted}>{tr("p_login_id_fixed", me.username)}</span>
        </FieldActions>

        <Field label={tr('p_language')}>
          {/* Each language by its own name, so it can be found in any of them. */}
          <Select value={lang} onChange={(e) => changeLang(e.target.value)} style={{ ...input, flex: 'none', minWidth: 160 }}>
            {(langs || ['ko', 'en']).map((l) => <option key={l} value={l}>{LANG_NAMES[l] || l}</option>)}
          </Select>
          <span style={fieldMuted}>{tr('p_language_hint')}</span>
        </Field>

        <Field label={tr('p_density')}>
          <Select value={density} onChange={(e) => changeDensity(e.target.value)} style={{ ...input, flex: 'none', minWidth: 160 }}>
            <option value="wide">{tr('p_density_wide')}</option>
            <option value="compact">{tr('p_density_compact')}</option>
          </Select>
          <span style={fieldMuted}>{tr('p_density_hint')}</span>
        </Field>

        <Field label={tr('p_skin')}>
          <Select value={neonSkin} onChange={(e) => changeNeonSkin(e.target.value)} style={{ ...input, flex: 'none', minWidth: 160 }}>
            <option value="auto">{tr('p_skin_auto')}</option>
            <option value="neon">{tr('p_skin_neon')}</option>
            <option value="tong">{tr('p_skin_tong')}</option>
          </Select>
          <span style={fieldMuted}>{tr('p_skin_hint')}</span>
        </Field>

        <Field label={tr('p_home_view')}>
          <Select value={homeDefault || 'list'} onChange={(e) => changeHomeView(e.target.value)} style={{ ...input, flex: 'none', minWidth: 160 }}>
            <option value="list">{tr('p_home_view_list')}</option>
            <option value="group">{tr('p_home_view_group')}</option>
            <option value="service">{tr('p_home_view_service')}</option>
          </Select>
          <span style={fieldMuted}>{tr('p_home_view_hint')}</span>
        </Field>
      </Panel>
      <HomePlace />

      <Panel title={tr("p_email_password")}>
        <Field label={tr("p_email")}>
          <span>{me.email}</span>
          {verifyChip}
          {me.pending_email && <span style={fieldChip}>{tr("p_pending")}: {me.pending_email}</span>}
          {mailAsk?.status === 'held' && <Pill tone="warn">{tr("p_ib_st_held")}</Pill>}
          {said(mailAsk?.comments)}
        </Field>

        <Field label={tr("p_change_email")}>
          <input value={f.email} onChange={setField('email')} placeholder={tr("p_new_email_admin_approved")} style={{ ...input, flex: 1 }}
            name="portal-new-email" autoComplete="off" data-1p-ignore data-lpignore="true" />
        </Field>
        <FieldActions>
          <Button variant="secondary" disabled={!f.email.trim()} onClick={requestEmail}>{tr("p_request")}</Button>
        </FieldActions>

        {/* Everyone's, not a manager's: it is the ordinary account whose verification lapses. */}
        <Field label={tr("p_email_verification")}>
          {me.verification_current
            ? <span>{tr("p_verified_2")}</span>
            : <span style={{ color: 'var(--dock-danger-text)' }}>{tr("p_verification_lapsed_projects_are_view")}</span>}
        </Field>
        {vcode && (
          <Field label={tr('p_verify_code')}>
            <input className="keep-font" inputMode="numeric" maxLength={6} placeholder="------" value={vcode.text}
              onChange={(e) => setVcode({ ...vcode, text: e.target.value.replace(/\D/g, '').slice(0, 6) })}
              style={{ ...input, width: 150, textAlign: 'center', letterSpacing: 5 }} />
            {vcode.echo && <span style={fieldMuted}>DEV {vcode.echo}</span>}
          </Field>
        )}
        <FieldActions>
          {vcode && <Button variant="primary" disabled={vcode.text.length !== 6} onClick={reverifyCode}>{tr('p_verify_confirm')}</Button>}
          <Button variant={me.verification_current || vcode ? 'secondary' : 'primary'} onClick={reverify}>
            {tr(vcode ? 'p_verify_resend' : 'p_verify_send')}
          </Button>
        </FieldActions>

        <Field label={tr("p_change_password")}>
          <input type="password" value={f.cur} onChange={setField('cur')} placeholder={tr("p_current")} style={{ ...input, flex: 1 }}
            name="portal-cur-pw" autoComplete="new-password" data-1p-ignore data-lpignore="true" />
          <input type="password" value={f.npw} onChange={setField('npw')} placeholder={tr("p_new")} style={{ ...input, flex: 1 }}
            name="portal-new-pw" autoComplete="new-password" data-1p-ignore data-lpignore="true" />
        </Field>
        <FieldActions>
          <Button variant="secondary" disabled={!f.cur || !f.npw} onClick={changePw}>{tr("p_update")}</Button>
        </FieldActions>

        {/* Every session this account has, here and on any other machine. */}
        <Field label={tr('p_sessions')}>
          <span style={fieldMuted}>{tr('p_sessions_hint')}</span>
        </Field>
        <FieldActions>
          <Button variant="dangerSoft" onClick={signOutEverywhere}>{tr('p_sign_out_everywhere')}</Button>
        </FieldActions>
      </Panel>

      <PasskeysPanel />

      <Panel title={tr("p_access")} hint={tr("p_granted_by_an_administrator")}>
        <Field label={tr("p_my_access")} align="start">
          {((me.permissions || []).length + (me.inherited_permissions || []).length) === 0
            ? <span style={fieldMuted}>{tr("p_no_access_yet")}</span>
            : <>{permChips(me.permissions || [], 'd')}{permChips(me.inherited_permissions || [], 'g')}</>}
        </Field>
        {(me.role === 'manager' || (me.admin_scopes || []).length > 0) && (
          <Field label={tr("p_i_administer")} align="start">
            {me.role === 'manager'
              ? tr("p_everything_manager")
              : permChips(me.admin_scopes || [], 'a')}
          </Field>
        )}

        <Field label={tr("p_invite_code")}>
          <input value={f.code} onChange={setField('code')} placeholder="XXXXXXXX" style={{ ...input, flex: 1 }} onKeyDown={(e) => e.key === 'Enter' && redeem()}
            name="portal-invite-code" autoComplete="off" data-1p-ignore data-lpignore="true" />
        </Field>
        <FieldActions>
          <Button variant="primary" disabled={!f.code.trim()} onClick={redeem}>{tr("p_add")}</Button>
          <span style={fieldMuted}>{tr("p_a_code_you_were_given")}</span>
        </FieldActions>
      </Panel>

      {/* Signing out belongs with the account, not on the cover's account card:
          it is something you do TO this account, like changing its password. */}
      <Panel danger title={tr("p_cannot_be_undone")}>
        <Field label={tr("p_delete_account")}>{tr("p_the_account_goes_what_it")}</Field>
        <FieldActions>
          <Button variant="dangerSoft" onClick={deleteSelf}>{tr("p_delete_account")}</Button>
        </FieldActions>
      </Panel>
    </>
  )


  // You are listed too — first, marked, and without the buttons that could lock you out.
  const shownUsers = [...users].sort((a, b) => (b.id === me.id) - (a.id === me.id))
    .filter((u) => !groupFilter || (u.groups || []).some((g) => String(g.id) === String(groupFilter)))

  const Accounts = (
    <>
      {Requests}
      <NewAccount onMade={load} />
      <Panel bare title={tr("p_accounts")} hint={`${shownUsers.length}`}
        right={
          <Select value={groupFilter} onChange={(e) => setGroupFilter(e.target.value)} style={{ ...input, maxWidth: 200 }}>
            <option value="">{tr("p_by_group_all")}</option>
            {Array.from(new Map(users.flatMap((u) => u.groups || []).map((g) => [g.id, g])).values())
              .map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </Select>}>
      <div className="set-list">
      {shownUsers.map((u) => (
        <ExpandBox key={u.id} open={openUser === u.id}
          onToggle={() => setOpenUser(openUser === u.id ? null : u.id)}
          outerProps={{ className: openUser === u.id ? 'on' : undefined }}
          style={{ opacity: u.is_active === false ? 0.6 : 1 }}
          icon={<Avatar icon={u.profile_shape} color={u.profile_color} seed={u.username} size={26} />}
          title={u.username}
          badges={<>
            <Pill tone={u.role === 'manager' ? 'warn' : undefined}>{u.role}</Pill>
            {u.is_active === false && <Pill tone="bad">{tr("p_inactive")}</Pill>}
            {u.id === me.id && <Pill tone="ok">{tr("p_you")}</Pill>}
          </>}
        >
            <div className={FIELD_CARD_CLASS}>
              <Field label={tr("p_email_verification_2")}>
                {u.email} · {u.verification_current === false ? <span style={{ color: 'var(--dock-danger-text)' }}>{tr("p_re_verify")}</span>
                  : (u.verify_days_left != null ? tr("p_verified_d_left", u.verify_days_left) : tr("p_unverified"))}
              </Field>
              <FieldActions>
                <Button variant="secondary" onClick={() => adminRequestVerify(u)}>{tr("p_request_verification")}</Button>
                <Button variant="secondary" onClick={() => adminVerify(u)}>{tr("p_verify")}</Button>
              </FieldActions>

              {u.pending_email && (
                <>
                  <Field label={tr("p_pending_email_change")}>{u.pending_email}</Field>
                  <FieldActions>
                    <Button variant="primary" onClick={() => adminApprove(u, true)}>{tr("p_approve")}</Button>
                    <Button variant="secondary" onClick={() => adminApprove(u, false)}>{tr("p_reject")}</Button>
                  </FieldActions>
                </>
              )}

              <Field label={tr("p_role")}>{u.role}</Field>
              {u.id !== me.id && <FieldActions>
                <Button variant="secondary" onClick={() => adminRole(u)}>{u.role === 'manager' ? tr("p_revoke_manager") : tr("p_grant_manager")}</Button>
              </FieldActions>}

              <Field label={tr("p_groups")} align="start">
                {(u.groups || []).length === 0
                  ? <span style={fieldMuted}>—</span>
                  : (u.groups || []).map((g) => (
                      <span key={g.id} style={fieldChip}>
                        <GroupMark icon={g.icon} color={g.color} size={13} /> {g.name}
                        <CloseX onClick={() => removeFromGroup(u, g)} title={tr("p_remove")} />
                      </span>
                    ))}
              </Field>

              {/* A manager holds every service already — the grant rows would only be noise. */}
              {u.role === 'manager' ? <Field label={tr("p_permissions")}>{tr("p_adm_manager_all")}</Field> : <>
              {/* service permissions — direct grants vs group-inherited, shown separately */}
              <Field label={tr("p_direct_permissions")} align="start">
                {(u.permissions || []).length === 0
                  ? <span style={fieldMuted}>{tr("p_no_direct_grants")}</span>
                  : permChips(u.permissions || [], 'd')}
              </Field>
              <Field label={tr("p_inherited_group_permissions")} align="start">
                {(u.inherited_permissions || []).length === 0
                  ? <span style={fieldMuted}>{tr("p_no_inherited_grants")}</span>
                  : permChips(u.inherited_permissions || [], 'g')}
              </Field>

              {/* scoped (service/project) admin grants */}
              <Field label={tr("p_admin_service_project")} align="start">
                {(u.permissions || []).filter((p) => p.admin).length === 0 && (u.inherited_permissions || []).filter((p) => p.admin).length === 0
                  ? <span style={fieldMuted}>{tr("p_no_admin_grants")}</span>
                  : <>
                      {(u.permissions || []).filter((p) => p.admin).map((p, i) => (
                        <span key={'d' + i} style={{ ...fieldChip, fontFamily: 'var(--font-mono)' }}>{p.service}{p.project ? '/' + p.project : ' (' + tr("p_all") + ')'}
                          <CloseX onClick={() => revokeScopedAdmin(u, p)} title={tr("p_revoke")} />
                        </span>
                      ))}
                      {/* group-inherited admin: revoked from the group, not per-user — no × here */}
                      {(u.inherited_permissions || []).filter((p) => p.admin).map((p, i) => (
                        <span key={'g' + i} style={{ ...fieldChip, fontFamily: 'var(--font-mono)' }} title={tr("p_inherited_from_group")}>
                          {p.service}{p.project ? '/' + p.project : ' (' + tr("p_all") + ')'} · {p.group}
                        </span>
                      ))}
                    </>}
              </Field>
              {openUser === u.id && (
                <FieldActions>
                  <Select value={agrant.svc} onChange={(e) => agrantPickSvc(e.target.value)} style={{ ...input, height: 28, maxWidth: 180 }}>
                    <option value="">{tr("p_service")}</option>
                    {services.map((s) => <option key={s.name} value={s.name}>{s.label || s.name}</option>)}
                  </Select>
                  <Select value={agrant.proj} onChange={(e) => setAgrant((s) => ({ ...s, proj: e.target.value }))} disabled={!agrant.svc} style={{ ...input, height: 28, flex: 1, minWidth: 140 }}>
                    <option value="">{tr("p_all_whole_service")}</option>
                    {(projCache[agrant.svc] || []).map((p) => <option key={p.name} value={p.name}>{p.label || p.name}</option>)}
                  </Select>
                  <Button variant="secondary" disabled={!agrant.svc} onClick={() => grantScopedAdmin(u)}>{tr("p_grant_admin")}</Button>
                </FieldActions>
              )}
              </>}

              <Field label={tr("p_password")}>
                {tr("p_mail_a_new_one_or")}
              </Field>
              <FieldActions>
                <Button variant="secondary" onClick={() => adminResetPwEmail(u)}>{tr("p_change_password_via_email")}</Button>
                <Button variant="secondary" onClick={() => adminSetPw(u)}>{tr("p_set_password")}</Button>
              </FieldActions>

              <Field label={tr("p_account")}>
                {tr(u.id === me.id ? "p_my_account_hint" : "p_turn_this_account_off_or")}
              </Field>
              <FieldActions>
                {u.id === me.id
                  ? <Button variant="secondary" onClick={() => setTab('me')}>{tr("p_my_account")}</Button>
                  : <>
                      <Button variant="warning" onClick={() => adminActive(u)}>{u.is_active === false ? tr("p_activate") : tr("p_deactivate")}</Button>
                      <Button variant="dangerSoft" onClick={() => adminDelete(u)}><Icon name="trash" size={14} /> {tr("p_delete_account")}</Button>
                    </>}
              </FieldActions>
            </div>
        </ExpandBox>
      ))}
      {shownUsers.length === 0 && <Row className="empty">{tr("p_no_other_accounts")}</Row>}
      </div>
      </Panel>
    </>
  )

  const content = tab === 'me' ? MyAccount
    : tab === 'inbox' ? <InboxView decided isManager={isManager} />
    : tab === 'feedback' ? <FeedbackView isManager={isManager} me={me?.username} />
    : tab === 'agents' ? <AgentsView isManager={isManager} focus={agentFocus} />
    : tab === 'accounts' ? Accounts
    : tab === 'groups' ? <GroupsAdmin users={users} services={services} onChanged={load} />
    : tab === 'invites' ? <InvitesAdmin services={services} onChanged={load} scopes={isManager ? null : (me.admin_scopes || [])} />
    : tab === 'paths' ? <PathsAdmin />
    : tab === 'system' ? <SystemAdmin />
    : tab === 'mcp' ? <McpView />
    : tab === 'community' ? <CommunityView />
    : tab === 'shortcuts' ? <ShortcutsView />
    : tab === 'help' ? <HelpView />
    : tab === 'sync' ? <SyncAll />
    : tab === 'handshake' ? <GuideView onChanged={onChanged} />
    : MyAccount

  return (
    <div>
      {pwAsk && (
        <PwPrompt title={pwAsk.title} confirmLabel={tr("p_ok")} cancelLabel={tr("p_cancel")}
          onSubmit={(v) => { pwAsk.resolve(v); setPwAsk(null) }}
          onCancel={() => { pwAsk.resolve(null); setPwAsk(null) }} />
      )}
      {/* The page's one size change: its name. Every other word on the page is
          the same size, so this is what tells you where you are. */}
      {hideMenu && <h1 className="set-title">{(MENU.find(([k]) => k === tab) || MENU[0])[2]}</h1>}
      <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start' }}>
        {/* Narrow screens drop the sidebar — the header's settings dropdown navigates. */}
        {!hideMenu && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4, width: 150, flexShrink: 0,
            borderRight: '1px solid var(--dock-border-subtle)', paddingRight: 8 }}>
            {MENU.map(menuBtn)}
          </div>
        )}
        <div style={{ flex: 1, minWidth: 0 }}>{content}</div>
      </div>
    </div>
  )
}
