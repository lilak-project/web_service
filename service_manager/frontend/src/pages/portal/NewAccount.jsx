import Select from 'lilak-ui/components/Select.jsx'
import { useState } from 'react'
import { Button, tr } from 'lilak-ui'
import { launcher } from '../../api'
import { Field, FieldActions, Panel, fieldInput } from './Field'
import { notify } from './settingsMsg'

/**
 * NewAccount — Settings → Accounts, managers only: make an account by hand (POST /api/admin/users).
 * The manager types the password (twice); the email, if any, counts as verified. A second press
 * on the page makes it — no window.confirm. The built-in `admin` can be made only while no
 * account has that name (the server decides; other reserved names stay closed).
 */
const EMPTY = { username: '', display_name: '', email: '', role: 'user', password: '', again: '' }

export default function NewAccount({ onMade }) {
  const [f, setF] = useState(EMPTY)
  const [ask, setAsk] = useState(false)
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => { setAsk(false); setF((s) => ({ ...s, [k]: e.target.value })) }
  const name = f.username.trim()
  const mismatch = f.again !== '' && f.password !== f.again
  const ready = name && f.password && f.password === f.again
  const make = () => {
    setBusy(true)
    launcher.post('/admin/users', { username: name, password: f.password, display_name: f.display_name.trim(), email: f.email.trim(), role: f.role })
      .then((r) => { notify(tr('p_newacct_done', r.data.username), 'ok'); setF(EMPTY); setAsk(false); onMade?.() })
      .catch((e) => { notify(e?.response?.data?.detail || tr('p_failed'), 'bad'); setAsk(false) })
      .finally(() => setBusy(false))
  }
  return (
    <Panel title={tr('p_newacct')} fold open={false}>
      <Field label={tr('p_newacct_id')} hint={tr('p_newacct_h_id')}>
        <input value={f.username} onChange={set('username')} autoComplete="off" style={{ ...fieldInput, maxWidth: 220 }} aria-label={tr('p_newacct_id')} />
      </Field>
      <Field label={tr('p_newacct_display')} hint={tr('p_newacct_h_display')}>
        <input value={f.display_name} onChange={set('display_name')} autoComplete="off" style={{ ...fieldInput, maxWidth: 220 }} aria-label={tr('p_newacct_display')} />
      </Field>
      <Field label={tr('p_newacct_email')} hint={tr('p_newacct_h_email')}>
        <input type="email" value={f.email} onChange={set('email')} autoComplete="off" style={{ ...fieldInput, maxWidth: 260 }} aria-label={tr('p_newacct_email')} />
      </Field>
      <Field label={tr('p_newacct_role')} hint={tr('p_newacct_h_role')}>
        <Select value={f.role} onChange={set('role')} style={{ ...fieldInput, maxWidth: 160 }}>
          <option value="user">user</option>
          <option value="manager">manager</option>
        </Select>
      </Field>
      <Field label={tr('p_newacct_pw')} hint={mismatch ? <span style={{ color: 'var(--dock-danger-text)' }}>{tr('p_newacct_mismatch')}</span> : tr('p_newacct_h_pw')}>
        <input type="password" value={f.password} onChange={set('password')} autoComplete="new-password" style={{ ...fieldInput, maxWidth: 200 }} aria-label={tr('p_newacct_pw')} />
        <input type="password" value={f.again} onChange={set('again')} autoComplete="new-password" placeholder={tr('p_newacct_again')} style={{ ...fieldInput, maxWidth: 200 }} aria-label={tr('p_newacct_again')} />
      </Field>
      <FieldActions>
        {ask ? (
          <>
            <span style={{ color: 'var(--dock-warning-text)' }}>{tr('p_newacct_ask', name, f.role)}</span>
            <Button variant="primary" disabled={busy} onClick={make}>{tr('p_newacct_go')}</Button>
            <Button variant="secondary" onClick={() => setAsk(false)}>{tr('p_cancel')}</Button>
          </>
        ) : (
          <Button variant="primary" disabled={!ready} onClick={() => setAsk(true)}>{tr('p_newacct_make')}</Button>
        )}
      </FieldActions>
    </Panel>
  )
}
