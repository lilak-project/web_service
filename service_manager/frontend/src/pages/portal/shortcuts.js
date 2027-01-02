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
    ['⌘U / Ctrl+U', 'p_sc_home'],
    ['⌘[ / Ctrl+[', 'p_card_prev'],
    ['⌘R / Ctrl+R', 'p_sc_reload'],
  ] },
  // The rack services' ⌥ keys, as their own list (⌥/) has them: lilak_rack racklist/altkeys.jsx (2026-12-25).
  { title: 'p_sc_g_rack_go', hint: 'p_sc_g_rack_hint', rows: [
    ['⌥/', 'p_sc_rk_sheet'],
    ['⌥1', 'p_sc_rk_to_list'],
    ['⌥2', 'p_sc_rk_to_tabs'],
    ['⌥3  ·  ⌥4', 'p_sc_rk_to_edit'],
    ['⌥J / ⌥K', 'p_sc_rk_down_up'],
    ['⌥H / ⌥L', 'p_sc_rk_left_right'],
    ['⌥Enter', 'p_sc_rk_row'],
    ['⌥- / ⌥=', 'p_sc_rk_tabs'],
    ['⌥[ / ⌥]', 'p_sc_rk_etabs'],
    ['⌥T', 'p_sc_rk_today'],
  ] },
  { title: 'p_sc_g_rack_do', hint: 'p_sc_g_rack_do_hint', rows: [
    ['⌥N  ·  n', 'p_sc_rk_new'],
    ['⌥F', 'p_sc_rk_find'],
    ['⌥A  ·  ⌘Enter', 'p_sc_rk_all'],
    ['⌥G', 'p_sc_rk_filter'],
    ['⇧⌥G', 'p_sc_rk_filter_off'],
    ['⌥M', 'p_sc_rk_menu'],
    ['⌥R  ·  ⌘R / Ctrl+R', 'p_sc_reload'],
  ] },
  { title: 'p_sc_g_edit', hint: 'p_sc_g_edit_hint', rows: [
    ['⌥S  ·  ⌘S / Ctrl+S', 'p_sc_save'],
    ['⌥W  ·  ⌥X', 'p_sc_close'],
    ['⇧⌥W', 'p_sc_rk_close_all'],
    ['⌥8  ·  ⌥9', 'p_sc_rk_half'],
    ['⌥0', 'p_sc_rk_full'],
  ] },
  { title: 'p_sc_g_chat', hint: 'p_sc_g_chat_hint', rows: [['⌘I / Ctrl+I', 'p_sc_chat_i'], ['⌘J / Ctrl+J', 'p_sc_chat_j'], [';', 'p_sc_chat_semi'], ...CMDS.map((c) => [`/${c.name}${c.alias?.length ? `  ·  /${c.alias[0]}` : ''}`, `p_sc_chat_${c.name}`])] },
]
