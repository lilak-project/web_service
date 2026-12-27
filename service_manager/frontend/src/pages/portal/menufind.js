/** The settings bar's find box (issue #41), as plain functions: what SidebarPortal.jsx
 *  runs and tests/test_menu_find.mjs checks. */

// What each menu page holds, as dictionary keys (so the find box works in either language):
// its panels' titles and main fields. The settings bar's find box matches these and the
// page's name (issue #41). A page left out is found by its name only.
export const MENU_WORDS = {
  home: ['p_home_view_list', 'p_home_view_group', 'p_home_edit', 'p_inbox'],
  map: ['p_data_mode', 'p_data_summary', 'p_data_services', 'p_rack_tab_sets'],
  sets: ['p_share_sets', 'p_share_tpl', 'p_share_outside'],
  store: ['p_service_catalogue', 'p_portal'],
  me: ['p_account', 'p_display_name', 'p_profile_avatar', 'p_language', 'p_density', 'p_home_view', 'p_email_password',
    'p_access', 'p_my_requests', 'p_cannot_be_undone', 'passkey_title', 'p_home_place'],
  inbox: ['p_ib_decided', 'p_ib_senders'],
  feedback: ['p_new_report', 'p_received_reports', 'p_my_reports'],
  accounts: ['p_access_requests', 'p_accounts'],
  groups: ['p_groups', 'p_new_group_2'],
  invites: ['p_issued_codes', 'p_new_code', 'p_signup_title'],
  paths: ['p_paths_add', 'p_paths_all', 'p_paths_waiting'],
  system: ['p_mcp_tokens', 'p_restart_all', 'p_service_port_pool', 'p_watch', 'p_idle', 'p_autostart'],
  mcp: ['p_mcp_by_set', 'p_mcp_connections', 'p_mcp_tokens'],
  sync: ['p_sa_history', 'p_sa_link_all', 'p_sa_requests', 'p_sa_services_here', 'p_tunnels'],
  handshake: ['portal_hs_title', 'portal_admin_register_manual'],
}

/** Menu entries matching every word of `q`, by name or by what the page holds; any side.
 *  `say` turns a dictionary key into its text (the portal passes `tr`). */
export function findMenu(menu, q, say = (k) => k) {
  const words = String(q || '').toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return menu
  return menu.filter(([key, , label]) => {
    const hay = [label, key, ...(MENU_WORDS[key] || []).map(say)].join(' ').toLowerCase()
    return words.every((w) => hay.includes(w))
  })
}
