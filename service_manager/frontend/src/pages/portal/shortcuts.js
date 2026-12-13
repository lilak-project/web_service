// The account menu's Shortcuts page (#43): every key the portal and its services answer, in one list.
// Each row is [keys, dictionary key of what it does]; a group names where the keys work.
import { CMDS } from './chatcmd.js'

export const SHORTCUT_GROUPS = [
  { title: 'p_sc_g_cmd', hint: 'p_sc_g_cmd_hint', rows: [
    ['Esc', 'p_sc_esc'],
    ['j / k  ·  ↓ / ↑', 'p_sc_jk'],
    ['g g  ·  G', 'p_sc_gG'],
    ['l / Enter  ·  →', 'p_sc_l'],
    ['h  ·  ←', 'p_sc_h'],
    ['u', 'p_sc_u'],
    ['0', 'p_sc_0'],
    ['1 – 4', 'p_sc_14'],
    ['`', 'p_sc_tick'],
    ['t', 'p_sc_t'],
    ['s', 'p_sc_s'],
    ['i', 'p_sc_i'],
    ['Space', 'p_sc_space'],
    ['⌘R / Ctrl+R', 'p_sc_reload'],
    ['⌘F / Ctrl+F', 'p_sc_find'],
  ] },
  { title: 'p_sc_g_edit', hint: 'p_sc_g_edit_hint', rows: [
    ['⌘S / Ctrl+S', 'p_sc_save'],
    ['⌥W / Alt+W', 'p_sc_close'],
  ] },
  { title: 'p_sc_g_chat', hint: 'p_sc_g_chat_hint', rows: [['⌘J / Ctrl+J', 'p_sc_chat_key'], ...CMDS.map((c) => [`/${c.name}${c.alias?.length ? `  ·  /${c.alias[0]}` : ''}`, `p_sc_chat_${c.name}`])] },
]
