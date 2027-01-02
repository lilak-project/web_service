"""
Portal data model — accounts + service registry + permissions, all in one DB.

`User` is a superset of an elog user (same column names/types for the fields that
matter), so a portal token minted from this row carries every attribute an elog
backend needs to link/provision a matching local user on entry.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, Float, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


def _now() -> datetime:
    return datetime.utcnow()


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    display_name = Column(String(128))
    email = Column(String(256), nullable=True, index=True)
    phone = Column(String(64), nullable=True)
    # System role: "user" | "manager" (manager == portal admin).
    role = Column(String(16), nullable=False, default="user")
    experiment_role = Column(String(64), nullable=True)
    participation_from = Column(String(10), nullable=True)
    participation_to = Column(String(10), nullable=True)
    profile_color = Column(String(16), nullable=True)
    profile_shape = Column(String(32), nullable=True)
    preferences_json = Column(Text, nullable=True)
    password_hash = Column(String(256), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    # Email ownership confirmation. New signups start unverified and cannot log
    # in until they click the verification link. `verify_token` is the one-time
    # secret in that link (cleared once used). The "send email" step is pluggable
    # — local dev surfaces the link directly; production swaps in Firebase.
    email_verified = Column(Boolean, nullable=False, default=False)
    verify_token = Column(String(64), nullable=True, index=True)
    # When the address was last (re-)verified. Verification expires annually: once
    # it's older than VERIFY_VALID_DAYS the account keeps its login but its project
    # permissions drop to view-only until it re-verifies.
    email_verified_at = Column(DateTime, nullable=True)
    # A requested new email awaiting admin approval (email changes are gated).
    pending_email = Column(String(256), nullable=True)
    created_at = Column(DateTime, nullable=False, default=_now)
    updated_at = Column(DateTime, nullable=False, default=_now, onupdate=_now)


# Email verification is valid for a year; after that, re-verify to keep entering.
VERIFY_VALID_DAYS = 365


# ── Service registry / visibility ────────────────────────────────────────────
# 0 PUBLIC     — listed on the signed-OUT cover as well; anyone may see that it
#                exists. Opt-in, never a default: marking a service public is an
#                admin saying "the internet may know this name".
# 1 PRIVATE    — only accounts holding a grant see it at all.
# 2 PROTECTED  — any signed-in account sees it and may ask for access.
# 3 ADMIN      — managers only.
VIS_PUBLIC, VIS_PRIVATE, VIS_PROTECTED, VIS_ADMIN = 0, 1, 2, 3
DEFAULT_VISIBILITY = VIS_PROTECTED


class Service(Base):
    """Portal-level metadata for a service. The *manifest* (service.json) holds
    how to run/reach it; this row holds who may see/enter it."""
    __tablename__ = "portal_services"

    name = Column(String(128), primary_key=True)
    kind = Column(String(32), nullable=False, default="elog")
    visibility = Column(Integer, nullable=False, default=DEFAULT_VISIBILITY)


class ServicePermission(Base):
    __tablename__ = "portal_permissions"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    service_name = Column(String(128), nullable=False, index=True)
    # Per-project grant. "" (empty) means a whole-service grant covering every
    # project in it; a non-empty value grants just that one project.
    project = Column(String(128), nullable=False, default="")
    # Also confers ADMIN over this scope (service if project=="", else that project):
    # a scoped admin — recognised + can enter, distinct from a global manager.
    is_admin = Column(Boolean, nullable=False, default=False)
    __table_args__ = (UniqueConstraint("user_id", "service_name", "project", name="uq_user_service_project"),)


class AccessRequest(Base):
    __tablename__ = "portal_access_requests"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    service_name = Column(String(128), nullable=False, index=True)
    project = Column(String(128), nullable=False, default="")
    status = Column(String(16), nullable=False, default="pending")  # pending|approved|rejected
    created_at = Column(DateTime, default=_now)


# ── Groups (assign accounts to groups; grant permissions per group) ───────────
class Group(Base):
    __tablename__ = "portal_groups"

    id = Column(Integer, primary_key=True)
    name = Column(String(64), unique=True, nullable=False, index=True)
    description = Column(String(256), nullable=True)
    icon = Column(String(64), nullable=True)     # square-mark icon (kit ICONS name)
    color = Column(String(16), nullable=True)    # group colour (hex)
    created_at = Column(DateTime, default=_now)


class GroupMembership(Base):
    """A user belongs to a group (many-to-many; one account can be in several)."""
    __tablename__ = "portal_group_members"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    group_id = Column(Integer, nullable=False, index=True)
    __table_args__ = (UniqueConstraint("user_id", "group_id", name="uq_user_group"),)


class GroupPermission(Base):
    """A group's grant to a service / single project. Every member inherits it."""
    __tablename__ = "portal_group_permissions"

    id = Column(Integer, primary_key=True)
    group_id = Column(Integer, nullable=False, index=True)
    service_name = Column(String(128), nullable=False, index=True)
    project = Column(String(128), nullable=False, default="")   # "" = whole service
    # Every member is also a scoped ADMIN of this scope (mirrors ServicePermission.is_admin).
    is_admin = Column(Boolean, nullable=False, default=False)
    __table_args__ = (UniqueConstraint("group_id", "service_name", "project", name="uq_group_service_project"),)


class InviteCode(Base):
    """A redeemable code granting access without admin approval.

    `kind`:
      "project" — grants a service / single project (service_name + project).
      "group"   — joins a group (group_id); the member then inherits that group's
                  project grants.
    The code string may be admin-chosen (≥8 chars) or auto-generated. Reusable
    until it expires or is revoked."""
    __tablename__ = "portal_invite_codes"

    id = Column(Integer, primary_key=True)
    code = Column(String(64), unique=True, nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="project")   # "project" | "group"
    service_name = Column(String(128), nullable=False, default="")
    project = Column(String(128), nullable=False, default="")      # "" = whole service
    group_id = Column(Integer, nullable=True)                      # for kind="group"
    expires_at = Column(DateTime, nullable=False)
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=_now)
    uses = Column(Integer, nullable=False, default=0)
    # Redemption cap. 0 = unlimited; 1 = single-use; N = N redemptions, then "used".
    max_uses = Column(Integer, nullable=False, default=0)
    active = Column(Boolean, nullable=False, default=True)
    # Signing up with this code skips email verification (auto-approved).
    no_verify = Column(Boolean, nullable=False, default=False)


# ── Feedback: bug reports / recommendations / inquiries ───────────────────────
class Setting(Base):
    """Runtime-editable portal settings, keyed by name (e.g. the managed-service
    port window). Admin-editable via the manage UI; falls back to config defaults
    when a key is absent, so a fresh DB behaves exactly as before."""
    __tablename__ = "portal_settings"

    key = Column(String(64), primary_key=True)
    value = Column(Text, nullable=False, default="")
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class Report(Base):
    """A message from a user to the admins. `kind` sorts the intent
    (bug | recommendation | inquiry); admins reply and mark it resolved."""
    __tablename__ = "portal_reports"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    kind = Column(String(16), nullable=False, default="inquiry")   # bug | recommendation | inquiry
    subject = Column(String(200), nullable=False, default="")
    body = Column(Text, nullable=False, default="")
    status = Column(String(16), nullable=False, default="open")    # open | resolved
    reply = Column(Text, nullable=True)                            # admin's answer
    # Files sent with it (a chat `/report` with a picture): [{id, name, type, size}], the
    # files kept in _portal/chat_uploads; seen by its writer and the admins.
    attachments_json = Column(Text, nullable=False, default="[]")
    # Shaped as a GitHub issue: labels (the kind is one), closed with a reason (completed | not_planned) by
    # someone at a time, edited_at once its title or body changed.
    labels_json = Column(Text, nullable=False, default="[]")
    state_reason = Column(String(16), nullable=True)
    closed_by = Column(String(80), nullable=True)
    closed_at = Column(DateTime, nullable=True)
    edited_at = Column(DateTime, nullable=True)
    # Upstream (routers/issues.py): ext_id is its id there (the GitHub issue on the main portal, main's
    # report id on a sub), number its GitHub number (known on a sub too), ext_dirty a change here not yet
    # sent. A report relayed from a sub portal (or opened on GitHub) has user_id 0, its writer's name in
    # author and where it came from in origin (its id there in origin_id).
    ext_id = Column(String(64), nullable=True)
    number = Column(Integer, nullable=True)
    ext_dirty = Column(Boolean, nullable=False, default=False)
    author = Column(String(80), nullable=False, default="")
    origin = Column(String(80), nullable=False, default="")
    origin_id = Column(Integer, nullable=True)
    # The chat room it was filed from with /issue ("portal", "system", "svc/proj"); None otherwise (#49).
    chat_room = Column(String(260), nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ReportComment(Base):
    """One message in a report's thread (the admin's old single reply became the first). origin: '' written
    here, 'github', or the portal it came from; ext_id its id upstream once sent (or where it came from)."""
    __tablename__ = "portal_report_comments"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, nullable=False, index=True)
    user_id = Column(Integer, nullable=True)
    author = Column(String(80), nullable=False, default="")
    origin = Column(String(80), nullable=False, default="")
    origin_id = Column(Integer, nullable=True)
    body = Column(Text, nullable=False, default="")
    ext_id = Column(String(64), nullable=True)
    ext_dirty = Column(Boolean, nullable=False, default=False)   # edited or deleted here, not yet sent
    deleted = Column(Boolean, nullable=False, default=False)     # kept as a tombstone so the deletion travels
    edited_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class ReportEvent(Base):
    """A line in a report's timeline that is not a comment: closed (detail: the reason), reopened, labeled,
    unlabeled (detail: the label), renamed (detail: the old title). Each side records its own."""
    __tablename__ = "portal_report_events"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, nullable=False, index=True)
    kind = Column(String(16), nullable=False)
    actor = Column(String(80), nullable=False, default="")
    detail = Column(String(200), nullable=False, default="")
    created_at = Column(DateTime, default=_now)


class McpToken(Base):
    """A token Claude uses at /mcp and nowhere else. Only its hash is kept; the
    owner's grants still decide what it reaches. See app/mcp_tokens.py."""
    __tablename__ = "portal_mcp_tokens"

    id = Column(Integer, primary_key=True)
    name = Column(String(64), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    user_id = Column(Integer, nullable=False, index=True)
    can_write = Column(Boolean, nullable=False, default=False)
    # Commas of `service` or `service/project`; empty is everything the owner reaches.
    scope = Column(String(512), nullable=False, default="")
    # The name it goes by in the Claude / Codex config (lilak-manage): what an agent calls it, shown with its reach.
    client = Column(String(64), nullable=False, default="")
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=_now)


class McpConnection(Base):
    """An MCP client the portal has seen: one row per MCP session (the Mcp-Session-Id handed out at
    initialize), else per token and address. Kept SEEN_DAYS (routers/mcp.py); times are epoch seconds."""
    __tablename__ = "portal_mcp_connections"

    sid = Column(String(80), primary_key=True)
    token_id = Column(Integer, nullable=False, index=True)
    client = Column(String(80), nullable=False, default="")
    agent = Column(String(120), nullable=False, default="")
    where = Column(String(64), nullable=False, default="")
    calls = Column(Integer, nullable=False, default=0)
    tool = Column(String(64), nullable=False, default="")
    first = Column(Float, nullable=False)
    last = Column(Float, nullable=False, index=True)


class Passkey(Base):
    """A WebAuthn credential (Touch ID, Face ID, a security key) that signs this
    account in without a password. Only the public key is kept. Bound to the host
    it was made on (`rp_id`): a passkey from the Mac's localhost does not open
    the server portal. See app/routers/passkeys.py."""
    __tablename__ = "portal_passkeys"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    credential_id = Column(String(512), nullable=False, unique=True, index=True)   # base64url
    public_key = Column(Text, nullable=False)                                      # base64url COSE key
    sign_count = Column(Integer, nullable=False, default=0)
    rp_id = Column(String(256), nullable=False)
    name = Column(String(64), nullable=False, default="")
    created_at = Column(DateTime, default=_now)
    last_used_at = Column(DateTime, nullable=True)


class LlmKey(Base):
    """An AI provider key the portal holds for platform agents. The secret is
    encrypted (app/llm_keys.py) and never leaves the portal except to the agent
    worker, for one run. `uses`: where it may be spent — "portal" (the default
    for any project) and/or "svc/proj"; a project's own key wins over the default.
    kind "login" holds no secret: the worker's machine is signed in to the CLI
    itself (a subscription, for testing)."""
    __tablename__ = "portal_llm_keys"

    id = Column(Integer, primary_key=True)
    name = Column(String(64), nullable=False)
    provider = Column(String(16), nullable=False)       # claude | openai
    kind = Column(String(16), nullable=False)           # api | login
    secret = Column(Text, nullable=True)                # Fernet token; None for login
    hint = Column(String(16), nullable=False, default="")   # first characters, to recognise it
    uses = Column(Text, nullable=False, default="[]")   # JSON list of "portal" | "svc/proj"
    created_by = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=_now)
    last_used_at = Column(DateTime, nullable=True)


class AgentRun(Base):
    """One job handed to a platform agent: who asked, for which project, with
    which key, and what came of it. The worker (app/agent_worker.py) runs it."""
    __tablename__ = "portal_agent_runs"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, nullable=False, index=True)
    service = Column(String(128), nullable=False)
    project = Column(String(128), nullable=False, default="")
    provider = Column(String(16), nullable=False)
    model = Column(String(64), nullable=False, default="")
    approval = Column(String(16), nullable=False, default="human")   # human | similar | auto
    task = Column(Text, nullable=False)
    # queued|running|done|failed; a chat room's also held|cancelled|merged|stopping|stopped (app/room_agent.py)
    status = Column(String(16), nullable=False, default="queued", index=True)
    room = Column(String(260), nullable=False, default="", server_default="", index=True)   # the chat room whose agent this is for
    key_id = Column(Integer, nullable=True)
    result = Column(Text, nullable=True)
    tokens_in = Column(Integer, nullable=True)
    tokens_out = Column(Integer, nullable=True)
    cost_usd = Column(String(16), nullable=True)
    created_at = Column(DateTime, default=_now)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class ChatMessage(Base):
    """A line in the portal chat (the speech bubbles over the cover). `room` is
    "portal" (everyone signed in) or "svc/proj" (who may enter that project).
    A message that asked an agent carries the run; its answer is read from it."""
    __tablename__ = "portal_chat_messages"

    id = Column(Integer, primary_key=True)
    room = Column(String(260), nullable=False, index=True)
    user_id = Column(Integer, nullable=True, index=True)
    author_name = Column(String(128), nullable=False, default="")
    body = Column(Text, nullable=False, default="")
    reply_to_id = Column(Integer, nullable=True)
    attachments_json = Column(Text, nullable=False, default="[]")
    # Account ids this message @mentions, resolved when it was sent; 0 = @all.
    mentions_json = Column(Text, nullable=False, default="[]")
    # Written by a program on the account's behalf (an MCP token's name, e.g. a Claude
    # session answering @claude), not typed by the person: drawn as that, not as them.
    via = Column(String(64), nullable=False, default="")
    run_id = Column(Integer, nullable=True)
    deleted = Column(Boolean, nullable=False, default=False)
    # Its name on every server, in a room that is synced (app/room_sync.py); "" until it is first looked at.
    uid = Column(String(32), nullable=False, default="", server_default="")
    created_at = Column(DateTime, default=_now)


class ChatRoom(Base):
    """A project chat room someone opened. The portal room and each account's
    system room always exist and have no row; a project's room exists from the
    moment someone who may enter the project opens it."""
    __tablename__ = "portal_chat_rooms"

    id = Column(Integer, primary_key=True)
    key = Column(String(260), nullable=False, unique=True, index=True)     # "svc/proj"
    created_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=_now)
