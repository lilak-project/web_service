import Select from 'lilak-ui/components/Select.jsx'
import { useEffect, useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { useLang } from '../../context/LangContext'
import { Panel, Row, Pill, Field, FieldActions, fieldInput, fieldMuted, fieldChip } from './Field'
import { notify } from './settingsMsg'

/**
 * InvitesAdmin — admin invite-code manager (in the Account screen). One place to
 * mint, list, extend and revoke every code. Two kinds:
 *   project — grants a service / single project on redeem.
 *   group   — joins the redeemer to a group, inheriting that group's project grants.
 * The code may be auto-generated or admin-chosen (8–64 chars). Expiry 1–365 days.
 */
const input = fieldInput

// Manager-only: which email domains sign up without a code. Saved in the portal, so it
// replaces the server's SIGNUP_ALLOWED_DOMAINS without a restart.
function SignupDomains() {
  const [d, setD] = useState(null)
  const [text, setText] = useState('')
  const [codes, setCodes] = useState(false)
  const fail = (e) => notify(e?.response?.data?.detail || tr('p_failed'), 'bad')
  const take = (r) => { setD(r.data); setText(r.data.domains.join(', ')); setCodes(r.data.admin_codes) }
  useEffect(() => { launcher.get('/admin/system/signup').then(take).catch(fail) }, [])
  if (!d) return null
  const list = text.split(/[\s,]+/).filter(Boolean)
  const dirty = list.join(',') !== d.domains.join(',') || codes !== d.admin_codes
  const save = () => launcher.put('/admin/system/signup', { domains: list, admin_codes: codes })
    .then((r) => { take(r); notify(tr('p_saved'), 'ok') }).catch(fail)
  return (
    <Panel title={tr('p_signup_title')}>
      <Field label={tr('p_signup_domains')} hint={tr('p_signup_hint')}>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={tr('p_signup_domains_ph')}
          style={{ ...input, flex: 1, minWidth: 260 }} aria-label={tr('p_signup_domains')} />
      </Field>
      {/* What is SAVED, apart from the box being typed in — a placeholder is never read as a value. */}
      <Field label={tr('p_signup_saved')} hint={dirty ? tr('p_signup_unsaved') : null}>
        {d.domains.length
          ? d.domains.map((x) => <span key={x} className="mono" style={{ ...fieldChip, padding: '0 8px' }}>{x}</span>)
          : <span className="set-fieldhint warn" style={{ flexBasis: 'auto' }}>{tr('p_signup_open')}</span>}
      </Field>
      <Field label={tr('p_signup_admin_codes')} hint={tr('p_signup_admin_codes_line')}>
        <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
          <input type="checkbox" checked={codes} onChange={(e) => setCodes(e.target.checked)} />
          {tr('p_signup_admin_codes_hint')}
        </label>
      </Field>
      <FieldActions>
        <Button variant="primary" disabled={!dirty} onClick={save}>{tr('p_save')}</Button>
      </FieldActions>
    </Panel>
  )
}

// `scopes` (a project admin's, not a manager's): codes only for those service/project pairs —
// no groups, no skipping email verification, and such a code does not open sign-up by itself.
export default function InvitesAdmin({ services, onChanged, scopes }) {
  const { lang } = useLang()
  const [codes, setCodes] = useState([])
  const [groups, setGroups] = useState([])
  const [projCache, setProjCache] = useState({})
  // In-page steps instead of window.prompt/confirm: {id, what: 'extend'|'delete', days}.
  const [ask, setAsk] = useState(null)
  const [f, setF] = useState({ kind: 'project', service: '', project: '', group_id: '', days: 7, code: '', max_uses: 0, count: 1, no_verify: false })
  const setF1 = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }))

  async function load() {
    try {
      const [c, g] = await Promise.all([launcher.get('/admin/invite-codes'), scopes ? { data: [] } : launcher.get('/admin/groups')])
      setCodes(c.data); setGroups(g.data)
    } catch (e) { notify(e?.response?.data?.detail || 'load failed', 'bad') }
  }
  useEffect(() => { load() }, [])  // eslint-disable-line react-hooks/exhaustive-deps
  async function run(p, ok) { try { const r = await p; if (ok) notify(ok(r), 'ok'); await load(); onChanged?.() } catch (e) { notify(e?.response?.data?.detail || tr("p_failed"), 'bad') } }

  async function pickSvc(svc) {
    setF((s) => ({ ...s, service: svc, project: '' }))
    if (svc && !projCache[svc]) {
      try { const r = await launcher.get(`/services/${svc}/projects`); setProjCache((c) => ({ ...c, [svc]: r.data })) }
      catch { setProjCache((c) => ({ ...c, [svc]: [] })) }
    }
  }

  function create() {
    const count = Math.max(1, Math.min(100, Number(f.count) || 1))
    const body = { kind: f.kind, days: Number(f.days) || 7, code: f.code.trim() || undefined,
      max_uses: Math.max(0, Number(f.max_uses) || 0), count, no_verify: !!f.no_verify }
    if (f.kind === 'project') { body.service = f.service; body.project = f.project }
    else body.group_id = Number(f.group_id)
    if (f.kind === 'project' ? !f.service : !f.group_id) { notify(tr("p_pick_a_target"), 'bad'); return }
    run(launcher.post('/admin/invite-codes', body), (r) => {
      setF((s) => ({ ...s, code: '' }))
      const codes = (r.data.codes || []).map((c) => c.code)
      return codes.length > 1 ? tr("p_created", codes.length, codes.join(', '))
        : tr("p_code_2", codes[0] || r.data.code)
    })
  }
  const extend = (c) => { const d = Math.max(1, Math.min(365, Number(ask?.days) || 7)); setAsk(null); run(launcher.put(`/admin/invite-codes/${c.id}`, { days: d }), () => tr("p_extended")) }
  const pruneExpired = () => run(launcher.post('/admin/invite-codes/prune-expired'), (r) => tr("p_expired_codes_deleted", r.data.deleted))
  const del = (c) => { setAsk(null); run(launcher.delete(`/admin/invite-codes/${c.id}`), () => tr("p_deleted")) }
  const asking = (c, what) => ask?.id === c.id && ask.what === what
  const copy = (code) => { try { navigator.clipboard.writeText(code) } catch { /* ignore */ } notify(tr("p_copied_2", code), 'ok') }
  const fmt = (iso) => { try { return new Date(iso).toLocaleDateString() } catch { return iso } }

  return (
    <div>
      {!scopes && <SignupDomains />}
      {/* create — one aligned control per row (label column + input column) */}
      <Panel title={tr("p_new_code")}>
        {!scopes && (
        <Field label={tr("p_kind")} hint={tr("p_inv_h_kind")}>
          <Select value={f.kind} onChange={setF1('kind')} style={{ ...input, maxWidth: 220 }}>
            <option value="project">{tr("p_project_service")}</option>
            <option value="group">{tr("p_group_2")}</option>
          </Select>
        </Field>
        )}

        <Field label={tr("p_target")} hint={tr("p_inv_h_target")}>
          {scopes ? (
            <Select value={f.service ? `${f.service}/${f.project}` : ''} style={{ ...input, maxWidth: 300 }}
              onChange={(e) => { const [service, project = ''] = e.target.value.split('/'); setF((s) => ({ ...s, service, project })) }}>
              <option value="">{tr("p_pick_a_target")}</option>
              {scopes.map((a) => <option key={`${a.service}/${a.project}`} value={`${a.service}/${a.project || ''}`}>{a.service}{a.project ? '/' + a.project : ''}</option>)}
            </Select>
          ) : f.kind === 'project' ? (
            <>
              <Select value={f.service} onChange={(e) => pickSvc(e.target.value)} style={{ ...input, maxWidth: 150 }}>
                <option value="">{tr("p_service_3")}</option>
                {services.map((s) => <option key={s.name} value={s.name}>{s.name}</option>)}
              </Select>
              <Select value={f.project} onChange={setF1('project')} style={{ ...input, maxWidth: 150 }} disabled={!f.service}>
                <option value="">{tr("p_all")}</option>
                {(projCache[f.service] || []).map((p) => <option key={p.name} value={p.name}>{p.label || p.name}</option>)}
              </Select>
            </>
          ) : (
            <Select value={f.group_id} onChange={setF1('group_id')} style={{ ...input, maxWidth: 200 }}>
              <option value="">{tr("p_group_3")}</option>
              {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
            </Select>
          )}
        </Field>

        <Field label={tr("p_custom_code")} hint={tr("p_inv_h_code")}>
          <input value={f.code} onChange={setF1('code')} disabled={Number(f.count) > 1}
            placeholder={Number(f.count) > 1 ? tr("p_auto_for_bulk") : tr("p_optional_8_chars")}
            style={{ ...input, maxWidth: 260, opacity: Number(f.count) > 1 ? 0.5 : 1 }} />
        </Field>

        <Field label={tr("p_valid_for")} hint={tr("p_inv_h_days")}>
          <input type="number" min={1} max={365} value={f.days} onChange={setF1('days')} style={{ ...input, width: 80 }} />
          <span style={fieldMuted}>{tr("p_days")}</span>
        </Field>

        <Field label={tr("p_max_uses")} hint={tr("p_inv_h_uses")}>
          <input type="number" min={0} max={100000} value={f.max_uses} onChange={setF1('max_uses')} style={{ ...input, width: 80 }} />
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
            <input type="checkbox" checked={Number(f.max_uses) === 1} onChange={(e) => setF((s) => ({ ...s, max_uses: e.target.checked ? 1 : 0 }))} />
            {tr("p_single_use")}
          </label>
        </Field>

        <Field label={tr("p_how_many")} hint={tr("p_inv_h_count")}>
          <input type="number" min={1} max={100} value={f.count} onChange={setF1('count')} style={{ ...input, width: 80 }} />
        </Field>

        {!scopes && (
        <Field label={tr("p_inv_verify")} hint={tr("p_inv_h_verify")}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}>
            <input type="checkbox" checked={!!f.no_verify} onChange={(e) => setF((s) => ({ ...s, no_verify: e.target.checked }))} />
            {tr("p_skip_email_verify")}
          </label>
        </Field>
        )}

        <FieldActions>
          <Button variant="primary" onClick={create}>{tr("p_generate")}</Button>
        </FieldActions>
      </Panel>

      {/* list — one ROW per issued code, so ten codes read as a list and not as
          ten boxes. The code, what it grants, its state, what you can do to it. */}
      <Panel bare title={tr("p_issued_codes")} hint={String(codes.length)}
        right={!scopes && codes.some((c) => c.status === 'expired')
          ? <Button variant="dangerSoft" onClick={pruneExpired}>{tr("p_delete_expired")}</Button>
          : null}>
        {codes.length === 0 && <Row className="empty">{tr("p_no_codes")}</Row>}
        {codes.map((c) => (
          <Row key={c.id}>
            <span className="mono">{c.code}</span>
            <Pill>{c.kind === 'group' ? `${tr("p_group_2")}: ${c.group}` : `${c.service}${c.project ? '/' + c.project : ''}`}</Pill>
            {c.no_verify && <Pill tone="warn">{tr("p_no_verify")}</Pill>}
            <Pill tone={c.status === 'active' ? 'ok' : 'bad'}>{c.status}</Pill>
            <span className="sub">
              {c.uses}/{c.max_uses ? c.max_uses : '∞'}{tr("p_x")}{c.max_uses === 1 ? tr("p_single") : ''} · ~{fmt(c.expires_at)}
            </span>
            <span className="sp" />
            <Button variant="secondary" onClick={() => copy(c.code)}>{tr("p_copy")}</Button>
            {asking(c, 'extend') ? (
              <>
                <input type="number" min={1} max={365} value={ask.days} autoFocus aria-label={tr("p_extend_by_days_1_365")}
                  onChange={(e) => setAsk({ ...ask, days: e.target.value })}
                  onKeyDown={(e) => { if (e.key === 'Enter') extend(c); if (e.key === 'Escape') { e.stopPropagation(); setAsk(null) } }}
                  style={{ ...input, width: 70 }} />
                <span style={fieldMuted}>{tr("p_days")}</span>
                <Button variant="primary" onClick={() => extend(c)}>{tr("p_extend")}</Button>
                <Button variant="secondary" onClick={() => setAsk(null)}>{tr("p_cancel")}</Button>
              </>
            ) : asking(c, 'delete') ? (
              <>
                <span style={{ ...fieldMuted, color: 'var(--dock-danger-text)' }}>{tr("p_delete_code", c.code)}</span>
                <Button variant="danger" onClick={() => del(c)}>{tr("p_remove_2")}</Button>
                <Button variant="secondary" onClick={() => setAsk(null)}>{tr("p_cancel")}</Button>
              </>
            ) : (
              <>
                <Button variant="secondary" onClick={() => setAsk({ id: c.id, what: 'extend', days: 7 })}>{tr("p_extend")}</Button>
                <Button variant="dangerSoft" onClick={() => setAsk({ id: c.id, what: 'delete' })}>{tr("p_remove_2")}</Button>
              </>
            )}
          </Row>
        ))}
      </Panel>
    </div>
  )
}
