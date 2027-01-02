#!/bin/zsh
# Every automated check in the stack, in one go. Run before a commit/deploy:
#
#   ~/web_service/scripts/test-all.sh          # all of it
#   ~/web_service/scripts/test-all.sh --quick  # skip the frontend build
#
# Exit code is non-zero when anything fails. Nothing here touches live data:
# the backend tests use a throwaway data root.
set -u
ROOT=${0:A:h:h}
PY=$ROOT/service_manager/.venv/bin/python
fail=0
step() {
  print -P "%B── $1%b"
  shift
  if "$@"; then print -P "%F{green}   ok%f"; else print -P "%F{red}   FAILED%f"; fail=1; fi
}

# Run python from a neutral directory: from $ROOT the folder `lilak_portal_auth/`
# would shadow the installed package of the same name.
cd /tmp
step "backend imports"            $PY -c "import sys; sys.path.insert(0, '$ROOT/service_manager'); from app import main"
step "portal security tests"      $PY -W ignore $ROOT/service_manager/tests/test_security.py
step "idle stop tests"            $PY -W ignore $ROOT/service_manager/tests/test_idle.py
step "content folder tests"       $PY -W ignore $ROOT/service_manager/tests/test_content.py
step "service port tests"         $PY -W ignore $ROOT/service_manager/tests/test_ports.py
step "portal mcp tests"           $PY -W ignore $ROOT/service_manager/tests/test_mcp.py
step "portal passkey tests"       $PY -W ignore $ROOT/service_manager/tests/test_passkeys.py
step "portal layout tests"        $PY -W ignore $ROOT/service_manager/tests/test_layout.py
step "portal chat tests"          $PY -W ignore $ROOT/service_manager/tests/test_chat.py
step "owner-only rooms"           $PY -W ignore $ROOT/service_manager/tests/test_owner_rooms.py
step "chat room agent"            $PY -W ignore $ROOT/service_manager/tests/test_room_agent.py
step "chat key tests"             $PY -W ignore $ROOT/service_manager/tests/test_chat_keys.py
step "webpages (sandboxed pages)"  $PY -W ignore $ROOT/service_manager/tests/test_webpages.py
step "chat command tests"         node $ROOT/service_manager/tests/test_chat_commands.mjs
step "menu find tests"          node $ROOT/service_manager/tests/test_menu_find.mjs
step "issue nav tests"            node $ROOT/service_manager/tests/test_issue_nav.mjs
step "mcp folded tests"           node $ROOT/service_manager/tests/test_mcp_folded.mjs
step "mcp rename script tests"   $PY -W ignore $ROOT/service_manager/tests/test_rename_mcp_clients.py
step "service rename tests"      $PY -W ignore $ROOT/service_manager/tests/test_rename_services.py
step "group card tests"           node $ROOT/service_manager/tests/test_group_cards.mjs
step "reload panel tests"         node $ROOT/service_manager/tests/test_reload_panel.mjs
step "shortcuts tests"            node $ROOT/service_manager/tests/test_shortcuts.mjs
step "appearance tests"           node $ROOT/service_manager/tests/test_appearance.mjs
step "inbox made tests"           node $ROOT/service_manager/tests/test_inbox_made.mjs
step "home status line"           node $ROOT/service_manager/tests/test_home_status.mjs
step "chat focus/dim/lightbox"   node $ROOT/service_manager/tests/test_chat_focus.mjs
step "capture notice view"       node $ROOT/service_manager/tests/test_capture_view.mjs
step "community page"           node $ROOT/service_manager/tests/test_community.mjs
step "project delete tests"       $PY -W ignore $ROOT/service_manager/tests/test_project_delete.py
step "multi-project proxy tests"  $PY -W ignore $ROOT/service_manager/tests/test_multi_proxy.py
step "help tests"                 $PY -W ignore $ROOT/service_manager/tests/test_help.py
step "dashboard tests"            $PY -W ignore $ROOT/service_manager/tests/test_dashboard.py
step "entry default tests"        $PY -W ignore $ROOT/service_manager/tests/test_entry_default.py
step "capture tests"              $PY -W ignore $ROOT/service_manager/tests/test_captures.py
step "same-host header"           $PY -W ignore $ROOT/service_manager/tests/test_same_host.py
step "tidy runboard tests"        $PY -W ignore $ROOT/service_manager/tests/test_tidy_runboard.py
step "tidy slides tests"          $PY -W ignore $ROOT/service_manager/tests/test_tidy_slides.py
step "analysis run safety tests"  $PY -W ignore $ROOT/analysis/backend/test_run_safety.py
step "icon clean tests"         $PY -W ignore $ROOT/service_manager/tests/test_icon_clean.py
step "spawn stdin tests"         $PY -W ignore $ROOT/service_manager/tests/test_spawn_stdin.py
step "sandbox dist tests"        $PY -W ignore $ROOT/service_manager/tests/test_sandbox_dist.py
step "pid file tests"            $PY -W ignore $ROOT/service_manager/tests/test_pid_file.py
step "group to set"              $PY -W ignore $ROOT/service_manager/tests/test_group_to_set.py
step "data size tests"            $PY -W ignore $ROOT/service_manager/tests/test_datasize.py
step "data clean tests"           $PY -W ignore $ROOT/service_manager/tests/test_data_clean.py
step "store pip tests"            $PY -W ignore $ROOT/service_manager/tests/test_store_pip.py
step "admin new account tests"    $PY -W ignore $ROOT/service_manager/tests/test_admin_create_user.py
step "serve python tests"         $PY -W ignore $ROOT/service_manager/tests/test_serve_python.py
step "account home place tests"    $PY -W ignore $ROOT/service_manager/tests/test_home_place.py
step "chat codex events tests"    $PY -W ignore $ROOT/service_manager/tests/test_codex_events.py
step "chat codex queue tests"     $PY -W ignore $ROOT/service_manager/tests/test_codex_steer.py
step "chat screen checks"         zsh -c "cd $ROOT/service_manager/tests && node test_chat_choices.mjs && node test_chat_replies.mjs && node test_chat_tables.mjs"
step "chat relay selftest"        $PY $ROOT/service_manager/scripts/chat_relay.py --selftest
step "portal agent tests"         $PY -W ignore $ROOT/service_manager/tests/test_agent.py
step "portal delegate tests"         $PY -W ignore $ROOT/service_manager/tests/test_delegate.py
step "portal set-admin tests"         $PY -W ignore $ROOT/service_manager/tests/test_set_admins.py
step "tasks that run by themselves" $PY -W ignore $ROOT/service_manager/tests/test_autotasks.py
step "portal outside-path tests"      $PY -W ignore $ROOT/service_manager/tests/test_reach.py
step "portal inbox sender tests"      $PY -W ignore $ROOT/service_manager/tests/test_senders.py
step "portal store neon tests"    $PY -W ignore $ROOT/service_manager/tests/test_store_neon.py
step "portal auth language tests" $PY -W ignore $ROOT/service_manager/tests/test_portal_auth_lang.py
step "portal autostart tests"     $PY -W ignore $ROOT/service_manager/tests/test_autostart.py
step "rack store security tests"  $PY -W ignore $ROOT/lilak_rack/tests/test_store_security.py
step "rack store folder tests"    $PY -W ignore $ROOT/lilak_rack/tests/test_store_folders.py
step "sync opt-out tests"         $PY -W ignore $ROOT/service_manager/tests/test_sync_optout.py
step "chat room on two servers"  $PY -W ignore $ROOT/service_manager/tests/test_room_sync.py
step 'set shortcuts'              $PY -W ignore $ROOT/service_manager/tests/test_set_links.py
step "sync split (two portals)"   $PY -W ignore $ROOT/service_manager/tests/test_sync_split.py
step "server map tests"           $PY -W ignore $ROOT/service_manager/tests/test_sync_map.py
step "server map screen"          node $ROOT/service_manager/tests/test_server_map.mjs
step "sync groups (two portals)"  $PY -W ignore $ROOT/service_manager/tests/test_sync_group.py
step "rack store tag tests"       $PY -W ignore $ROOT/lilak_rack/tests/test_store_tags.py
step "note picture sizes"         $PY -W ignore $ROOT/lilak_rack/tests/test_note_pixels.py
step "rack store upload tests"    $PY -W ignore $ROOT/lilak_rack/tests/test_store_uploads.py
step "rack conference role tests" $PY -W ignore $ROOT/lilak_rack/tests/test_conference_roles.py
step "inbox tests"               $PY -W ignore $ROOT/lilak_rack/inbox/backend/test_inbox.py
step "inbox google syncs"        $PY -W ignore $ROOT/lilak_rack/inbox/backend/test_gcalheld.py
step "server admin access tests" $PY -W ignore $ROOT/server_admin/backend/test_access.py
step "server admin self-check"   $PY -W ignore $ROOT/server_admin/backend/sysread.py
step "kubeboard tests"          $PY -W ignore $ROOT/lilak_pipeline/kubeboard/backend/test_kubeboard.py
step "parlib tests"               $PY -W ignore $ROOT/lilak_log/parlib/tests/test_lilak_par.py
step "parameters backend tests"   $PY -W ignore $ROOT/lilak_log/parameters/backend/test_parameters.py
step "sync merge self-test"       $PY $ROOT/service_manager/app/sync_merge.py
step "ui kit tests (vitest)"      zsh -c "cd $ROOT/lilak_ui && npx vitest run --reporter=dot"
step "racklist tests (vitest)"    zsh -c "cd $ROOT/lilak_rack && npx vitest run --reporter=dot"
if [[ ${1:-} != --quick ]]; then
  step "portal frontend builds"   zsh -c "cd $ROOT/service_manager/frontend && LILAK_UI_PATH=$ROOT/lilak_ui npm run build --silent >/dev/null"
fi

(( fail )) && print -P "%F{red}%Bsome checks failed%b%f" || print -P "%F{green}%Ball checks passed%b%f"
exit $fail
