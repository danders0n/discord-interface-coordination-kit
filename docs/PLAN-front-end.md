# Plan: the bot as the supervisor's Discord front end

Status: building on `feature/front-end`; steps 1–7 are done (*As built*): this plan's phases 1–5. The channels are
drawn from the supervisor's change feed; members sign up, take offers, rate and approve on Discord; organisers create
and run operations there; attendance, reports and erasure go through the supervisor. Next: phase 6, the release. Written 2026-11-12 from the supervisor's `docs/PLAN-operations.md`
(`D:\Workspace\python\arma-server-supervisior`, interviews 2026-11-11 and 2026-11-12), which is the source of
every rule about operations, people and permissions. This plan says what changes **in this repo**.

`docs/PLAN.md` stays the reference for how things **look and behave on Discord** (the channel's messages and
their order, the thread, the wizard and panel layout, pings and their late rules, the archive). Its rules about
**data and decisions** (sign-up logic, approval, attendance, Steam links, squad.xml, reservations, event
profiles, who may do what) move to the supervisor and are no longer the bot's.

## Goal

The bot keeps no event data of its own. The supervisor owns operations (the bot's *events*), sign-ups, offers,
approval, attendance, ratings, persons, Steam links and squad.xml. The bot:

- pushes the guild's members and roles to the supervisor (the **roster**);
- passes every member's button press, modal and command to the supervisor **in their name** (`X-Act-As`);
- **draws** the event channels, the header calendar and the announcements from what the supervisor returns;
- **delivers** what the supervisor asks to be said (notices) and the pings it schedules itself;
- keeps the Discord plumbing (channel, thread and message ids, categories and their order) and the **archive**
  of members' messages.

**Done when** (each an end-to-end test on the Discord fakes and the fake supervisor):

- A member gets *Klanowicz*. The bot pushes the change, and the supervisor makes their account. Staff press *Send
  login link* in the app; the bot DMs the link, or tells the app that DMs are closed.
- A mission maker creates an operation **in the app**. The bot draws the draft channel `18-12-ibc` without
  anyone touching Discord, and redraws it on every edit made in the app.
- A member presses *Sign up* on Discord while another signs up on Home. The channel shows both; a third press on
  a taken slot gets the supervisor's refusal in words.
- A member's operation is sent for approval in the app. The moderation thread gets the request; a moderator
  presses *Approve* on Discord; the channel turns public and the announcement goes out.
- A slot is freed while the bot is down. When the bot comes back, the reserve member gets the DM, and their 30
  minutes start then.
- The bot is stopped for a day. On start it reads the change feed and the notices, redraws what changed, drops
  the pings that are too late, and delivers the rest.

## Decisions

### What stays, what goes

| Area | Fate |
|---|---|
| `app/events/service.py`, `app/events/groups.py` | **Deleted.** Operations, kinds, approval, proposals, stale drafts and other groups live in the supervisor. |
| `app/events/times.py` | **Kept for input only:** it turns what organisers type (`dd.mm`, `HH:MM`, a start before the assembly = next day) into zone-aware times. The supervisor validates (max days ahead, start after assembly) and its refusal is shown. |
| `app/events/ui.py`, `header.py`, `cog.py`, `words.py` | **Kept, rewired:** the wizard, panel, header and commands call the supervisor. `words.py` shrinks to wording for refusals the supervisor returns as codes. |
| `app/eventchannel/` | **Kept.** `render.py` takes the supervisor's operation JSON instead of bot rows; `sync.py`, `order.py` and `service.py` (channels, thread, categories, redraws, renames) stay. |
| `app/signup/service.py`, `app/orbat/`, `app/approval/` (logic), `app/feedback/` | **Deleted** (ported to the supervisor with their tests). `app/signup/ui.py` and `app/approval/ui.py` stay as buttons that call the supervisor. |
| `app/attendance/service.py`, `stats.py`, `history.py` | **Deleted.** `ui.py` (report, *Edit attendance*, *Rate*) and `cog.py` (`/attendance`, `/profile`, `/mission-maker`, `/group`, `/attendance-report`) stay and read supervisor routes. |
| `app/links/service.py`, `app/squadxml/` | **Deleted.** `/link` and `/unlink` stay (act-as). `links/watch.py` becomes the roster push. Reminder bookkeeping stays (it is delivery). |
| `app/reservations/`, `app/profiles/`, `app/presets.py` | **Deleted.** The supervisor builds and holds the host itself; the bot uploads the preset and mission files and shows the supervisor's report. |
| `app/servers/` (`/server`) | **Deleted.** Servers are controlled in the app only (act-as refuses server control). *(11-24)* Except an operation's own server in its window: the panel's *Server* (*Operation tweaks III*). |
| `app/activity.py` | **Deleted.** Activity lines come from the supervisor as `activity` notices, so changes made in the app are logged too. |
| `app/archive/`, `app/privacy/` (`/privacy` text), `scheduler.py`, `staff_threads.py`, `staff_log.py`, `logs.py`, `heartbeat.py`, `startup_checks.py`, `i18n/`, `discord_util.py`, `resolve.py`, `db/backup.py` | **Kept.** `/privacy-erase` calls the supervisor. |
| `app/permissions.py` | **Shrinks** to the bot's own commands (`/reload`, archive access for *bot admin*). Every other check is the supervisor's. |
| `app/supervisor_client/` | **Rewritten** for the operations API, `X-Act-As`, `If-Match`, the change feed and the notices. |

The bot never went live, so nothing is migrated: the old database is deleted and the Alembic history is replaced
by one new baseline migration.

### Naming

*Operation* in code, commands and texts (Polish *Operacja*), as in the supervisor; ids `OP-n`. `/event …`
becomes `/operation …` and `/events` becomes `/operations`. The supervisor's *reservations* are gone, so the old
warning about keeping "event" and "reservation" apart is dropped.

### Roster

| Topic | Decision |
|---|---|
| What | The whole guild: every member (id, username, display name, role ids), and the guild's roles (id, name, position, colour). |
| When | `PUT /api/members/roster` and `PUT /api/members/roles` at start-up (after the guild is ready) and daily (a scheduled action); `PUT /api/members/{discord_id}` on a join, leave, rename or role change; `PUT /api/members/roles` again when a role is created, renamed or deleted. |
| Guard | A full push that would disable too many accounts answers **409**: the supervisor keeps it waiting for staff. The bot writes one staff-log note and does not retry it until the next daily push. Single-member pushes always apply. |
| Supervisor down | Single-member pushes are queued in a scheduled action and retried; the daily full push repairs anything lost. |
| Intents | Server Members (already required). |

### Acting for members

| Topic | Decision |
|---|---|
| How | Every action a member starts on Discord calls the supervisor with the bot's token plus `X-Act-As: discord:<id>`. The bot never decides who may do what. |
| Refusals | The supervisor answers 403 / 409 / 422 with a message and a code; the bot shows the message privately (following the member's locale through `words.py` for known codes, the supervisor's text otherwise). A disabled account has its own wording ("your account is disabled"). An unknown person is pushed to the roster and the call repeated once; if it still fails: "you are not on the roster yet, try again in a minute". |
| Which buttons | An operation read through act-as carries `my` (the member's slot, list, offer, organiser role) and `actions` (what the supervisor would allow now). The panel and the sign-up picker show only those actions; the supervisor still checks every call. Public messages show buttons for everyone, and a press answers privately. |
| Edits | Panel writes send `If-Match: <revision>`. A 409 answers "the operation changed meanwhile" with a *Reopen* button that reloads the section; nothing is merged by the bot. Sign-up presses send no `If-Match`. |
| Scope | Act-as works only on the supervisor's allow-list (operations, sign-ups, offers, templates, other groups, attendance and reports, ratings, the member's own Steam link, erasure). Staff link management (`/links set`, `remove`, `remark`, `status`, `list`) therefore **moves to the app**, where the confirmation screen is. |

### Sync and drawing

| Topic | Decision |
|---|---|
| Wake-up | The existing `/api/events/stream` client: `operation`, `member` and `notice` events wake the worker; `hello` with `gap: true` and a reconnect do too. |
| Feed | `GET /api/operations/changes?after=<seq>` returns whole operations, oldest first. The bot stores the last `seq` in `bot_state` only after each change is drawn (or queued for a batched redraw that is itself durable). A tombstone deletes the draft channel. `reset: true` means: redraw everything listed and treat operations missing from it as gone. |
| Echo | No skipping: the bot draws its own changes again. Drawing is idempotent (`sync.py` edits a message only when its content differs), and the redraw is batched, so the cost is small and a crash between a call and its redraw loses nothing. |
| Cache | An in-memory map of the last operation read per id, filled at start-up from `GET /api/operations?upcoming=true` and kept current by the feed. It is never the truth: a lost cache is rebuilt the same way. |
| Render | `render.py` builds the same messages as today from the operation JSON: info embed, **OPORD** (five paragraphs, one message each, split at 2000 characters, the images attached), preset, ORBAT or sign-up list (from the supervisor's slots and lists), thread card / link, then the report below it (decided 2026-12-06: what comes after the mission is added under the link, which stays). Files (preset, images) come from `GET /api/operations/{id}/files/{name}` and are cached on disk by hash. |
| Channel lifecycle | Draft → channel in the events category marked DRAFT; pending → WAITING FOR APPROVAL; published → public, read-only, thread made, announcement posted; times or host group changed → renamed (queued, 2 per 10 min); cancelled → CANCELLED and archived at once; tombstone (a deleted draft) → channel deleted. Overwrites follow the organisers (persons → Discord ids) and the Discord roles whose app role holds `operations.manage` or `operations.approve` (from `meta`). |
| Plumbing back | After making the channel or thread, `PUT /api/operations/{id}/discord` (`channel_url`, `thread_url`). |
| Header | The calendar of the next `calendar_days` from the cache; edited when one of its operations changes. |
| Announcement | On publish, in the announcements channel, mentioning the announcement role and the climate's role (from `meta`); edited on change and cancel. |
| Order | `order.py` as today, by the operations' start; in an archive category the newest first (2026-12-04). |

### Pings the bot schedules

The supervisor sends no time-based pings. From each operation's times the bot keeps `scheduled_action` rows,
recomputed on every change of that operation:

| Ping | Rule |
|---|---|
| Sign-up open | At `signup_opens_at`, the announcement and climate roles in the thread; skipped if more than 1 h late. Publishing without a later opening posts no ping (the announcement is it). |
| Reminders | At `times.reminder_minutes` before the assembly, every slot holder (or *Coming*) in the operation's channel (decided 2026-11-22; before, the thread), split past 2000 characters; skipped once a later reminder or the assembly has passed. |

### Notices

`GET /api/notices?after=<id>` (oldest first), then `POST /api/notices/{id}/done` with `delivered` or `failed`
and a reason. A notice past its `expires_at` is marked `expired` without being delivered. The bot records each
notice it starts in `notice_delivery` before acting, so a crash never sends a DM twice.

| Notice | On Discord |
|---|---|
| `approval_requested`, `proposal_requested` | The request embed in the moderation thread with *Approve* / *Reject* (act-as); its message id is kept in `moderation_message`. |
| decision of either | The request embed edited; the creator pinged in the thread (a draft: by DM) with the reason. |
| `stale_draft` | The creator pinged (DM for a draft), a staff-log note, and a pending one re-posted to the moderation thread. |
| `cancelled` | The listed persons pinged in the thread with the reason. |
| `slot_lost` | The listed persons pinged in the thread ("your slot was removed, you are first on the reserve list"). |
| `offer` | One person: a DM with *Take it* / *Decline* (`offer:<id>:take`), or a thread ping if DMs are closed; then `POST /api/operations/{id}/offers/{offer}/delivered` with `dm` or `thread`. The whole reserve list: one thread ping. The DM is edited when the offer is taken, declined or expires (the feed says so). |
| `attendance_reported` | The report message drawn or redrawn; a staff-log copy. |
| `attendance_unconfirmed` | The organisers pinged in the thread. |
| `profile_failed`, `link_duplicate`, `link_request`, `roster_guard` | A staff-log note (a link request links to the app's confirmation screen). |
| `login_link` | `POST /api/notices/{id}/claim` for the URL, then a DM; `failed` with `dm_closed` if Discord refuses, and the app shows staff the link. The URL is never logged. |
| `erased` | Archived messages of that Discord id: author "deleted", content emptied, attachments deleted from disk; ids replaced by `former:<n>`. |
| `announcement` | An organiser's announcement posted in the operation's channel (not the thread, never a DM): the header, the text, the mentions; `failed` with `no_channel` or `channel_archived` (*As built*, *Announcements*). |
| `activity` | Staff-log lines: the supervisor sends what happened as data (`event`, `by`, fields, an English `text`), the bot words it in the config language as `app/activity.py` did (who, what, old → new), mentions silenced (`app/notices/activity.py`; *As built*, 2026-11-19). |

### Commands and buttons

| Command / button | Change |
|---|---|
| *Create operation* (header), the wizard | Ends with `POST /api/operations` (act-as); the supervisor refuses a guest kind without `operations.publish`. |
| Organiser panel | Each section reads the operation through act-as and writes with `If-Match`: details, OPORD (one modal with five fields, one per paragraph; Discord allows five inputs of 4000 characters), ORBAT (text, templates), co-organisers, sign-up opening and limit, *How to join*, hold the host (or *Request the host*), server and base, the mission report and warnings, *Publish* / *Send for approval* / *Withdraw request*, *Copy operation*, *Cancel* / *End operation*, *Don't end automatically*, keep the profile. The freeze from the quiet period is the supervisor's: frozen fields come back in `actions` as unavailable, with the reason. |
| `/operation announce`, the panel's *Announce* | The same modal (text, audience), a private preview, then an act-as `POST /api/operations/{id}/announcements` (*As built*, *Announcements*). |
| `/operation preset`, `image`, `mission` | Download the attachment and upload it (act-as) to the operation's file routes; show the supervisor's report (and, for a member's operation, that nothing is downloaded until approval). Missions over Discord's limit are picked from the server's list (autocomplete from the supervisor). The panel's *Preset* and *Mission* buttons do the same through a modal with a file field (*Mission*: or a server mission's name). |
| Sign-up buttons, the squad picker, `/slot take | leave` | Act-as calls; the reply adds the supervisor's warnings (DLC). |
| `/operations` | The member's sign-ups and the calendar, from act-as reads. |
| `/link`, `/unlink`, *Link now* | Act-as on the member's own Steam link; the reply says the link waits for staff confirmation and gives the squad.xml URL. |
| Link reminders, `/links remind`, `/links reminders` | Kept in the bot: members come from `GET /api/members?unlinked=true`, the bookkeeping (`link_reminder`) stays here. |
| `/links set | remove | remark | status | list` | **Removed** (the app's Steam links and squad.xml pages). |
| *Edit attendance*, *Confirm links*, *Rate* | Act-as calls. |
| `/attendance`, `/profile`, `/mission-maker`, `/group`, `/attendance-report` | Act-as reads; the supervisor applies *who sees what*. |
| `/privacy-erase` | Act-as; the transcripts follow through the `erased` notice. |
| `/archive event` | As today; the HTML takes the operation (info, OPORD, final ORBAT, report) from the supervisor, and who may read it comes from `my` (participant or organiser) plus the *bot admin* role. |
| `/reload` | Kept (*bot admin*). |
| `/server` | **Removed.** |

### Configuration

Removed from `.env`, because the supervisor owns them: `roles.member`, `roles.mission_maker`, `roles.signup`,
`roles.rank`, `roles.remark`, all of `permissions` except `bot_admin`, `dlc_roles`, `events.climate_roles`,
`events.kind_names`, `supervisor.event_server`, `supervisor.base_profile`, `supervisor.profile_swap_minutes`,
`supervisor.profile_keep_days`, from `times` everything except `reminder_minutes`, `archive_hours`,
`calendar_days`, `reply_seconds` and `default_duration_minutes` (the wizard's pre-fill), all of `attendance`,
all of `squad_xml` except `url` (shown at `/link`; or read from `meta`), and `links.delete_after_days`.

Kept: the Discord token, guild, language, time zone (for typed input; a start-up warning if it differs from the
supervisor's), data folder, `group`, `channels`, `roles.announcement`, `permissions.bot_admin`,
`events.discussion`, the kept `times`, `supervisor.url` and `supervisor.token`, `links.reminder_days` and
`links.dms_per_hour`, `archive`, `backup`, `logs`. Added: `links.auto_remind` (off by default, 2026-11-15). `.env.example` and `tests/test_settings.py` follow.

### Database

One new baseline migration. Tables:

| Table | Holds |
|---|---|
| `operation_channel` | operation id, channel id, thread id, card message id, message ids (JSON, keyed as `render.py` keys them), announcement message id, category id, the last drawn `change_seq`, `archived_at`, `exported_at` |
| `moderation_message` | approval request id, operation id, message id |
| `offer_message` | offer id, operation id, where (DM / thread), message id |
| `notice_delivery` | notice id, state, started, finished |
| `archived_message` | as today, keyed by operation id |
| `link_reminder` | as today, by Discord id |
| `scheduled_action` | as today: pings, archive moves, the quarter export, link reminders, the daily roster push, queued member pushes |
| `bot_state` | the last feed `seq`, the last notice id, header message id, staff thread ids |

### Start-up checks

Added: `GET /api/system/info` must report `api_level` ≥ the one this version needs and the operations
capabilities (else the bot refuses to start, with the reason in the log and the staff channel); the bot's account
must hold `integration.act_as`; the supervisor's time zone matches `BOT_TIMEZONE` (warning only). Removed: the
checks for configured member, rank, remark, climate and DLC roles.

### Tests and the fake supervisor

`tests/fake_supervisor.py` is rewritten for the new routes: roster with the guard, act-as (refusing an unknown
or disabled person, and routes off the allow-list), operations with both counters and `If-Match`, the change
feed with tombstones and `reset`, notices with `claim` and `done`, offers with `delivered`, files, `meta`. A test
checks it against the supervisor's `docs/api/openapi-bot.json` (paths, fields, status codes), copied into
`tests/contract/` by a script and refreshed whenever the supervisor's file changes. The deleted services take
their tests with them (they live on, ported, in the supervisor).

The test Discord instance points at a **scratch supervisor** (its own data folder, the supervisor's
`tests/fake_server.py` as the Arma executable) instead of the fake, since holding the host there harms nothing
(*assumed*).

## Phases

Built on a branch, released together with the supervisor's `feature/operations` (its plan, *Delivery*). Each
phase leaves the tests green.

1. **Clean-up and contract:** delete the services, tables and commands listed above; the new baseline
   migration; the trimmed config; the rewritten client (`X-Act-As`, `If-Match`, feed, notices, files, meta); the
   rewritten fake supervisor and its contract test; start-up checks.
2. **Roster:** member and role pushes, the daily full push, the guard's 409, queued retries.
3. **Sync and drawing:** the feed worker, `operation_channel`, rendering from operation JSON (OPORD in five
   messages), the channel lifecycle, plumbing back, header, announcement, order, the scheduled pings.
4. **Actions:** the wizard, the panel with `actions` and `If-Match`, `/operation preset | image | mission`, the
   sign-up buttons and picker, `/slot`, `/operations`, offers (DM, delivered, take), the moderation thread, the
   notices worker with `notice_delivery`, the staff log from `activity` notices.
5. **Members and history:** `/link`, `/unlink`, link reminders from the supervisor's list, login-link DMs, the
   attendance report and editor, *Confirm links*, ratings, the report commands, `/privacy-erase` and the
   `erased` notice, `/archive event` with supervisor data.
6. **Release:** the scratch-supervisor test instance, the README (setup: the bot's supervisor account with the
   `integration` role, the removed settings), `CLAUDE.md`, and `docs/PLAN.md` marked as superseded for data and
   rules (a note at its top pointing here).

## Decisions from the grilling (2026-11-12)

- **Before the branch:** the uncommitted work on master (`activity.py`, the review fixes, `PLAN.md` edits) is
  committed first, so master keeps a working bot. The front-end work then goes on its own branch.
- **Build order:** phases 1–5 are built against the rewritten fake and the contract test
  (`openapi-bot.json`); only phase 6 needs the real supervisor. The bot may run ahead of the supervisor's phases.
- **Unknown person:** on that refusal the bot pushes the member (`PUT /api/members/{id}`) and repeats the call
  once; only if it still fails does the member get "try again in a minute".
- **Old database:** deleted without export (test data only); the new baseline migration starts clean.
- **Notice delivery:** at-most-once. A notice found in `notice_delivery` as started but not finished after a
  crash is marked `failed` (`bot_crashed`), except an `offer` or `login_link`, which are time-critical or
  one-shot: those are marked `failed` so the supervisor re-offers or staff share the link in the app.
- **Late pings:** only the rules in *Pings the bot schedules*; no "we were offline" post.
- **Reset load:** the batched `Redrawer`, soonest start first; edits only when the content differs.
- **Staff links on Discord:** none. All of `/links set | remove | remark | status | list` is app only.

## Assumptions to check

- The test Discord instance can run against a scratch supervisor.
- The squad.xml URL shown at `/link` comes from the supervisor's `meta`, so `.env` drops it.

## As built

### Order (2026-11-12)

The supervisor's contract only had its phases 1–2 (members, roster, notices, the member's own Steam link, system
info, the stream) when building began; the operations, feed, `meta` and file routes come with its phases 3–4. So
the work goes **additive first**: everything that needs only the existing routes is built next to the old bot,
which keeps working on the branch. The deletions and the rewiring of phase 1 (and phases 3–4) follow once the
supervisor publishes the operations routes.

### Step 1: client, contract, roster, notices, live events (2026-11-12)

- **Client** (`app/supervisor_client/`): `request(..., act_as=<discord id>)` sends `X-Act-As: discord:<id>`;
  `SupervisorError.code` is the refusal's `code`. New calls: `me`, `push_roster`, `push_roles`, `push_member`,
  `members`, `my_member`, `link_steam`, `unlink_steam`, `notices`, `notice_done`, `notice_claim`, `stream` (SSE,
  parsed by `sse.py`; a minute of silence ends it, as the supervisor sends a keep-alive every 15 s).
- **Contract:** `tests/contract/openapi-bot.json`, copied by `python scripts/sync_contract.py [supervisor
  checkout]`. `tests/contract_check.py` checks a request (query names, JSON body) against it; the fake supervisor
  runs that check on every contract route and answers 422 `contract: ...`, so a passing test sends only what the
  real supervisor accepts. `tests/test_contract.py`: the fake serves every contract route and nothing else but the
  old routes (`LEGACY`, deleted in the clean-up); the copy equals the supervisor's file when its checkout is next to
  this one (skipped otherwise). The contract's responses are untyped, so their shapes are taken from the
  supervisor's code; status codes are not checked (FastAPI lists only 200 and 422).
- **Roster** (`app/roster/service.py`, no discord.py): actions `roster_push` (start-up = scheduled for now, then
  daily; 15 min retry when down or the member list isn't loaded), `member_push:<id>` (the latest state of one
  member while the supervisor is down; a later push that gets through drops it), `roles_push`. `as_member()` is
  the *unknown person* rule. The bot (`app/bot.py`) pushes on join, leave, nickname or role change, a username or
  global name change, and on role create / rename / delete; bots and `@everyone` are left out.
- **Notices** (`app/notices/service.py`, `deliver.py`; table `notice_delivery`, migration 0014; cursor in
  `bot_state` `notices`): as *Notices* and the grilling's *Notice delivery*, plus: a handler that can't start
  (no guild, supervisor down) raises `Later` and the notice waits, nothing said; another exception is `failed`
  with `error: ...`; a kind without a handler is `failed` / `unsupported`; the bot's clock past `expires_at` is
  `failed` / `expired`. Handlers so far: `login_link` (claim, DM; `dm_closed`, `not_in_guild`, `claim: ...`),
  `roster_guard` (staff note).
- **Live events** (`app/live.py`): there was no stream client yet (the plan said "existing"); `Live` keeps
  `GET /api/events/stream` open, reconnects with the last id (1 s doubling to 60 s), and wakes listeners; a `gap`
  hello or a reconnect after a break wakes all. It listens for `notice` only: the supervisor answers 422 to kinds
  it doesn't know, so `operation` joins with the operations API. The notices worker also polls every minute.
- **Decisions taken while building:**
  - A held roster push (409 `roster_guard`) writes no staff note of the bot's own: the supervisor's `roster_guard`
    notice is the note (with the count and the accounts), so staff read it once.
  - A full push refused for another reason (401, 403, 422) raises, so the scheduler's ERROR reaches the staff log;
    a refused single-member or roles push is only a log warning (the daily push repairs it).
  - The login-link DM is in the config language (a DM outside an interaction has no locale).

### Step 2: Steam links through the supervisor (2026-11-12)

The supervisor's phase 2 (links on persons, squad.xml) is committed, so the bot's links move now rather than in
phase 5.

- **Gone:** `app/squadxml/`, the `steam_link` table (migration 0015), `/links set | remove | status | list |
  remark`, *Write now*, `python -m app import-old-links` (the supervisor has its own), `BOT_SQUAD_XML__*` and
  `BOT_LINKS__DELETE_AFTER_DAYS`, the squad.xml start-up checks, the link expiry after N days without a rank, the
  in-game name lookup at `/link`, and the attendance editor's *Confirm links*.
- **`/link steam`** (no nick: the supervisor's nick rule) and *Link now* call `PUT /api/members/me/steam` through
  act-as; the reply says the link waits for staff and gives `squadxml_url` from the answer. `/unlink` calls
  `DELETE`. Refusals: `link_taken`, `link_invalid` (worded as a bad ID or a custom address, by what was typed).
  The staff log hears of links through the supervisor's `link_request` / `link_duplicate` notices (staff-log notes,
  `app/notices/deliver.py`).
- **Reminders** use `GET /api/members?unlinked=true` instead of the bot's rank roles. A member who gains a role is
  pushed, then asked at once if the supervisor lists them as unlinked and they were never reminded.
  *(2026-11-15)* All of that, the hourly DMs and the first-run announcement only with `BOT_LINKS__AUTO_REMIND=true`;
  off (the default) only `/links remind` reminds. The first test start DMed every ranked member once the
  supervisor's rank roles were set, which the group wants staff to decide. The hourly action stays scheduled and
  skips, so `/reload` turns it on or off; the announcement waits for the first run with it on.
- **Attendance** (until it moves to the supervisor): the report matches only **confirmed** links, read from
  `GET /api/members` (the supervisor's rule). A probable match is still shown; the member links with `/link` and
  staff confirm it in the app.
- **Words for refusals:** the command, button and modal error handlers answer any `SupervisorError` in words
  (`discord_util.supervisor_words`: `unknown_person`, `account_disabled`, `act_as_route`, the supervisor down or
  5xx; the supervisor's message otherwise), logged as INFO / WARNING instead of an ERROR. So an act-as call needs
  no handling of its own.
- **Interim gap:** `/privacy-erase` no longer deletes the member's Steam link (it is in the supervisor, whose
  erasure comes with its phase 5); the confirmation says to remove it in the app.
- `BOT_ROLES__RANK` and `BOT_ROLES__REMARK` stay for `/profile` until the configuration is trimmed in the clean-up.

### Step 3: the supervisor check (2026-11-12)

`app/supervisor_check.py`: at start-up (after `on_ready`) the bot checks `api_level` ≥ `API_LEVEL` (1 for now;
raised with the operations API) and that its own account holds `integration.act_as` (`GET /api/auth/me`), and
compares the supervisor's `utc_offset` with `BOT_TIMEZONE`'s now (a warning). Decisions taken while building:

- **Held back, not refused:** a failed check doesn't stop the bot (under NSSM a refusal would be a restart loop,
  each round posting to the staff channel). The bot stays on Discord and holds back its supervisor work (the
  roster push, the notices, the live events), checking every minute; the problem goes to the staff log once (again
  only if it changes), and a note says when it passes. The old event stack is not gated: it is deleted in the
  clean-up anyway.
- A supervisor that is only unreachable holds back the same way but writes no staff note (its own webhook
  reports it). A refused token (401 / 403) is a blocking problem with a hint at `BOT_SUPERVISOR__TOKEN`.
- No capability is required yet: the operations capabilities are added to the check with the operations API.
- The time zones are compared by today's UTC offset, as `system/info` gives an abbreviation (`CET`), not an IANA
  name.

### Step 4: the switch (2026-11-13)

The supervisor's phase 3 (operations, the feed, `meta`, files) was committed, so phase 1's clean-up and phase 3's
drawing went in together: the kept channel code depended on the deleted `EventService`, so neither could land alone.

- **Gone** (phase 1's list): `app/events/service.py`, `groups.py`, `ui.py`, `cog.py`, `words.py`, `app/signup/`,
  `app/orbat/`, `app/approval/`, `app/feedback/`, `app/attendance/`, `app/reservations/`, `app/profiles/`,
  `app/presets.py`, `app/servers/`, `app/activity.py`, their tests, the 15 old migrations (one baseline now, `0001`),
  the legacy routes of the fake supervisor and the client (servers, reservations, stats, profiles, missions), and the
  settings of *Configuration* (`.env.example` follows; an old `.env` still loads, its removed names reported as
  unknown). The UI modules the plan keeps (wizard, panel, sign-up and approval buttons, attendance UI) went too: they
  are rebuilt against the supervisor's routes from git history in steps 5 and 6, since every line of them called
  the deleted services.
- **Renamed:** `app/events/` is `app/operations/` (`times.py`, `header.py`, `feed.py`), `app/eventchannel/` is
  `app/channel/`; `scheduled_action.event_id` is `operation_id`.
- **Feed** (`app/operations/feed.py`, `Feed`): as *Sync and drawing*; the cursor in `bot_state` `operations`; a
  reset hands every listed operation over and treats those the bot still draws but the list misses as gone; `meta`
  is read on the first run, after a reset and every ten minutes. Woken by the `operation` live event, and every
  minute.
- **Channels** (`app/channel/service.py`, `OperationChannels`): `apply(op)` keeps the operation in
  `operation_channel` and asks for a redraw; `gone(id)` marks it. A redraw converges on what the operation says, so
  it is safe after a crash, a restart or the echo: the channel (an open operation without one gets one, also when
  deleted by hand), the overwrites, the messages, the thread at publishing, the plumbing back
  (`PUT .../discord` only when the URLs differ, so the echo stops there), the announcement, the rename to the
  supervisor's `channel_name`, then the actions (sign-up closing at the start, the sign-up ping, the archive at the
  end + `archive_hours`, or at once when cancelled). A tombstone deletes a draft's channel; an operation gone after
  being published (a reset) is archived. A message (and the announcement) is edited only when its fingerprint
  (content, embeds, buttons, files) differs from `operation_channel.drawn`: Discord caps edits of messages older than
  an hour (30046), and editing all of them on every redraw used it up (2026-11-17). A deleted message's fingerprint
  is dropped (`on_raw_message_delete`; after a restart, the channel's history is read), so the next redraw posts it
  again. A redraw Discord rate-limits keeps what it got through and is tried again 15 minutes on (`draw_retry`).
  Edits of messages older than an hour (the channel's, the announcement, the header) are spaced 6 s apart per channel
  (`sync.Pacer`; Discord's 429s asked for 5.1 to 5.6 s), so the bot waits rather than being refused; a redraw waiting
  holds its operation's lock, so a sign-up rush folds into one next redraw. The header is edited only when its
  fingerprint (kept with its id in `bot_state`) changed, and posted again when deleted (2026-11-19).
- **Render** (`app/channel/render.py`): the info embed from the JSON (`kind_name`, climate role or name, host and
  invited groups, author, times, sign-up state, the preset's mods and Creator DLC names, the mission), the OPORD as
  one message per written paragraph (`situation` ... `command`, each split past 2000 characters; nothing written: one
  message saying so), the banner and the map with the first, the preset message, the thread link, the report under
  it (`sync.LAST`: the card is kept when only the report is new). Files are fetched
  once per content to `<data>/files/<operation>/<hash>/<name>`; a fetch that fails schedules `draw_retry` a minute on.
- **Header:** the calendar from `operation_channel` (published, starting within `calendar_days`), without *Create
  operation* until the wizard returns; a header is recognised by being the bot's message with an embed.
- **Archive:** `ArchiveService` and the exporter work on `operation_channel`; the HTML takes the operation as last
  drawn (info, OPORD, transcript).
- **Erasure:** `/privacy-erase` erases what the bot holds (link reminders, archived messages); the rest waits for
  the supervisor's erasure (phase 5), as the confirmation says.
- **Supervisor check:** `API_LEVEL` 2 and the capabilities `operations`, `operation_feed`, `operation_files`.
- **Decisions taken while building:**
  - **No separate cache.** `operation_channel.operation` holds the operation as last drawn, so the header, the
    archive and a restart read it from the database; a first feed read (`after=0`) lists everything, so nothing reads
    `GET /api/operations?upcoming=true`. The table also keeps `title`, `start_at` and `status` (for the order, the
    quarters and autocomplete) and `gone_at`.
  - An operation the bot never drew that is closed, or past its end + `archive_hours`, gets no channel (a first read
    lists old ones).
  - Until the feed has read `meta`, overwrites aren't rewritten (they would drop the staff roles); the start-up
    redraw runs after the supervisor check, with the feed.
  - **The creator** organises through their account, which the operation JSON names only by username (`created_by`),
    not as a person with a Discord id. The overwrites use the author (the creator unless changed) and the
    co-organisers. To ask the supervisor: a `creator` person in the operation.
  - `/links remind | reminders` need *bot admin* (the only permission left in `.env`).
  - `/archive event` is for the organisers (author, co-organisers) and *bot admin*; participants join when the
    operation carries the sign-ups.
  - The reminder pings wait for the sign-up step: they ping the slot holders, which the operation JSON doesn't carry
    in the phase-3 contract (done in step 5).
  - Polish: *Operacja* is feminine, so the markers are ODWOŁANA, ZAKOŃCZONA. The 479 translations nobody uses any
    more were dropped (the test allows none); they come back from git history with their UI.
- **Contract:** synced to the supervisor's phase 4 (`7366d28`, committed while this step was built). Its 22 new
  routes (ORBAT, sign-ups, offers, templates, approval) are listed as `PENDING` in `tests/test_contract.py`: the fake
  serves them with the sign-up step.

### Step 5: sign-ups, offers, the moderation thread (2026-11-13)

The first half of this plan's phase 4, on the supervisor's phase 4 (`7366d28`). The contract was synced again to its
phase 5 (`6c48fe2`): those 8 routes (attendance, ratings, reports, erasure, *End operation*) are `PENDING` in
`tests/test_contract.py`; the fake serves every other route, the phase-4 ones included (ORBAT, sign-ups, offers,
templates, approval; its `State` gained `set_orbat`, `sign`, `free`, `request` for tests).

- **Client:** `take_slot`, `answer`, `leave`, `accept_offer`, `decline_offer` (act-as), `offer_delivered` (the bot's
  own), `approve_request`, `reject_request` (act-as).
- **Words:** `app/operations/words.py` words the supervisor's operation codes (`taken`, `overlap` with the other
  operation, `bad_orbat` with its problems, `own_request` ...); `discord_util.supervisor_words` uses it, so a refusal
  reaching any button, modal or command error handler is in words with no handling of its own.
- **Render:** `orbat:0` ... after the preset, always (a draft's ORBAT too): the header (start, taken / total, closed
  slots, the sign-up state with its dot, computed from the times, as the operation last read may be older than the
  opening or the start), a block per squad (holders as mentions, 🔒, ⚠ for `flagged`, *closed* / *offered* / *free*),
  Maybe / Can't come / Reserve list, the hint while open. Zeus and training: Coming (with the limit) and Not coming.
- **Buttons** (`app/signup/ui.py`, persistent): under the last ORBAT message of a published operation: the squad lists
  (`squad:<op>:<n>`, squads with a free slot not under offer) and Reserve / Maybe / Can't come / Leave
  (`signup:<op>:<action>`); Zeus: Coming / Not coming / Leave. Not open yet: lists, Reserve and Coming off; started:
  all off; full: Coming off; not published (or over): none. A squad opens the private picker, which reads the
  operation **in the member's name**: no `take` in `my.actions` answers why (not open, closed, an organiser's
  assignment, no permission); the slots are those the member's roles allow. A refused *Sign up* in the picker shows the
  words above fresh lists. Answers add the supervisor's `missing_dlc` warning and, once, *Link now*.
- **`/slot take | leave`** (`app/signup/cog.py`) in an operation's channel or thread (`OperationChannels.by_channel`);
  the autocomplete lists the free slots from the operation as last drawn.
- **Offers** (`app/signup/offers.py`, table `offer_message`): one person: a DM with *Take it* / *No thanks*
  (`offer:<op>:<offer>:take|decline`; the route needs the operation, so the id carries it), DMs closed: the thread;
  the whole reserve list: one thread ping, *Take it* only. Then `delivered` (`dm` / `thread`), whose answer gives the
  deadline, which the message then shows (edited from the content as sent, so a thread's keeps its mention). A
  supervisor that doesn't hear it is told again (`offer_delivered` action), never a second DM. When the feed shows the
  offer no longer open, the message is closed (*has ended*, no buttons), after one fresh read of the operation, since an
  older one from the feed looks the same.
- **Reminders:** `reminder:<op>:<minutes>` actions while ahead, recomputed on every redraw (an offset /reload removed is
  dropped); the slot holders and Coming in the thread (the channel since 2026-11-22, below), skipped once the
  assembly or a later reminder has come.
- **Pings** (`OperationChannels.ping`): the thread, mentions split at 2000 characters, a view on the first message; a
  draft (no thread): by DM; an archived thread (a cancelled operation, archived at once) is opened for the message and
  locked again.
- **Notices:** `activity` (staff-log lines; worded by the bot since 2026-11-19, below), `cancelled` and `slot_lost`
  (pings), `offer` (above);
  `approval_requested` / `proposal_requested`, `approval_decided` / `proposal_decided` and `stale_draft` in
  `app/approval/moderation.py` (`Moderation`, table `moderation_message`): the request embed in the moderation thread
  (kind, who asked, the channel, the date or the old and new times, *Blocked* with the supervisor's reason and Approve
  off) with *Approve* / *Reject* (`approval:<request>:approve|reject`, act-as; Reject asks the reason); a decision draws
  it final without buttons, pings whoever asked (a draft: by DM) and notes it in the staff log; a stale draft pings the
  organisers, notes it, and a pending one's request is posted again (the older message loses its buttons).
- **Watchers:** `OperationChannels.watchers` (offers, moderation) hear `changed(op)` / `gone(id)` from the feed: a
  request withdrawn, replaced by a newer one, or whose operation was deleted is drawn *Withdrawn*; a pending one is
  redrawn when it becomes blocked or free (an in-memory note of what each message shows saves the other edits).
- **Decisions taken while building:**
  - Requests name who asked and who decided by **app username** (`requested_by`, `decided_by`), not as persons, so the
    embed shows the name, not a mention (to ask the supervisor, with the creator person of step 4).
  - `delivered` is reported for an offer to the whole list too (`thread`): harmless, and the app shows it.
  - Polish texts the old bot had come back from git history; "event" became *operacja* in them.

### Step 6: the wizard, the panel, files, `/operations` (2026-11-13)

The rest of this plan's phase 4.

- **Client:** `operations`, `create_operation`, `update_operation`, `set_opord`, `set_organisers` (these three with
  `If-Match`), `operation_step` (publish, submit, withdraw), `cancel_operation`, `delete_operation`, `copy_operation`,
  `groups`, `add_group`, `orbat`, `set_orbat` (`If-Match`), the templates, `slot_action` (lock, unlock, remove, assign),
  `upload` (multipart `file`: preset, mission, map, banner), `pick_mission`, `missions`; all act-as.
- **Wizard** (`app/operations/ui.py`): *Create operation* on the header (`operation:create`, persistent) checks the
  member's permissions (`GET /api/auth/me` in their name: none of create / publish answers "for members"; the guest
  kind is offered only with `operations.publish`) and the category's room, then kind, climate (from `meta`) and groups
  (hosted: invited, guest: host; *New group* adds one), then the details modal. `POST /api/operations` makes the draft;
  the feed is woken and brings the channel like one made in the app, so the answer names `OP-n`, not the channel. The
  wizard is in memory (`wizard:<token>:…`); a control from before a restart says it expired (`EventBot.on_interaction`).
- **Panel:** *Organiser panel* under every open operation's info (`operation:panel:<op>`) reads the operation in the
  member's name and shows a button per section its `my.actions` allows (`operation:act:<op>:<section>`): Details,
  Type and groups (`edit`), OPORD (`opord`: one modal of five fields), ORBAT (`orbat` / `slots`), Sign-up start, Sign-up
  limit (Zeus, training), How to join (guest), Co-organisers, Hold the host (on / off; without Publish it becomes a
  request; removed 11-24, *Operation tweaks IV*), Don't end automatically (internal, hosted), Publish / Send for approval / Withdraw request, Copy operation
  (a week later), Delete draft (with a confirmation) / Cancel operation (with the reason). Its text: the status, what
  publishing still lacks, waiting times or host requests, the supervisor's mission `warnings`, a failed profile, ⚠
  slots, and where the files are set. Every press reads the operation again: a section no longer allowed says so; a
  write sends the revision it read, and a 409 `stale` answers with *Reopen* (that section's button). Nothing is merged.
- **ORBAT tools** (`app/operations/orbat_ui.py`): *Write or paste* (the supervisor's text form, `PUT …/orbat` with its
  revision; the answer lists the squads and how many lost a slot; `bad_orbat` lists its problems), *From a template*,
  *Save as template*, *Rename or delete templates* (those the supervisor marks `mine`), *Lock, assign, remove* (squad,
  slot, then the action; *assign* takes a Discord member).
- **Files** (`app/operations/cog.py`): `/operation preset | image (banner, map) | mission (file or on_server)` in the
  operation's channel or thread: the attachment is uploaded in the member's name; the answer gives the mods or the
  mission's report and warnings, and says when a member's file waits for approval (`staged`). The server's missions
  autocomplete (read at most every 30 s). The panel's *Preset* and *Mission* (decided 2026-11-19; shown for the
  `preset` / `mission` actions, so not in the quiet period's freeze) open a modal with a File Upload field
  (`app/operations/files.py`, shared with the commands); *Mission* also takes the file name of a mission already on
  the server, which is how one over Discord's upload limit is set. The panel's *Images* (decided 2026-12-06; shown
  for the `files` action, every kind, Zeus and training too) opens a modal with two optional File Upload fields, the
  banner and the map image, as `/operation image` (`files.set_images`, `ImageModal`). No upload
  sends `If-Match` (as the commands); no URL download.
- **`/operations`:** the published operations of the next `calendar_days` from `GET /api/operations?upcoming=true` in
  the member's name, with their place (`my.place`) and the channel link.
- **Decisions taken while building:**
  - **Server, base and the event profile's settings stay in the app:** the bot's contract has no list of servers or
    profiles to pick from, so the panel says they are set there.
  - Details send the times only when they moved: unchanged times of an approved member's operation would otherwise be
    a proposal. A proposal (`proposal` in the answer) is said ("sent to the moderators").
  - A picked Discord member (co-organisers, *assign*) becomes a person through `GET /api/members?q=<id>` (the bot's own
    read, as `/link` does); one the supervisor doesn't know is named, nothing is written.
  - The panel button on a channel the member can't read in the supervisor (a draft: 404) answers like any
    non-organiser.
  - The fake supervisor now answers as the real one: `pending` / `closed` for edits refused while pending or over,
    `missing` as `opord.situation` …, a `PATCH` of an approved member's times as a `times` request with `proposal`, and
    a preset upload with its mods and `staged`.

### Step 7: attendance, ratings, reports, erasure (2026-11-14)

This plan's phase 5, on the supervisor's phase 5 (`6c48fe2`). The fake serves every contract route now (`PENDING` is
gone): *End operation*, corrections, ratings, the four reports, the erasure; its `State.report()` reports an
operation's attendance as the supervisor does.

- **Client:** `end_operation`, `correct_attendance`, `rate`, `report` (member, maker, group), `attendance_totals`,
  `erase_member`; all act-as.
- **Report** (`render.report`, keyed `report`, after the ORBAT): attended, no-show, excused, to confirm, played
  without a slot, not linked (with *probably …*), guests, the rating (not for a guest operation), the minimum mission
  time; from the operation's `attendance` and `rating`. Under it (`app/attendance/ui.py`, `attendance:<op>:rate|edit`):
  *Rate the mission* (guest: *the cooperation*) while the window is open, judged from `rating.closes_at` and the clock,
  and a `rating_close` action redraws at the closing (the supervisor writes no change then); *Edit attendance* always.
  A press reads the operation in the member's name: *Rate* needs `rate` in `my.actions` (else why: not open, closed,
  only attendees), the modal is filled with `my.rating`; *Edit* needs `correct`, then a status and a member picker
  (members become persons through `GET /api/members`, so someone missing from the report is added).
- **Panel:** *End operation* (`end_operation`, after the start), with a staff-log note.
- **Commands** (`app/attendance/cog.py`): `/attendance [member]`, `/profile [member]`, `/mission-maker [member]`,
  `/group group` (autocomplete from the groups, by id), `/attendance-report period` (Manage Server visibility; the
  supervisor's staff rule decides) with a CSV the bot writes from the JSON (cells guarded against formulas). What each
  shows is what the supervisor returns for the member (details about oneself and for staff).
- **Notices:** `attendance_reported` (a staff-log line with the counts; the report itself comes with the feed),
  `attendance_unconfirmed` (the organisers pinged in the thread), `profile_failed` (a staff-log note), `erased` (what
  the bot holds of that Discord id, under the supervisor's `former:<n>`).
- **Erasure:** `/privacy-erase member` asks, then erases in the supervisor in the staff member's name (it needs Manage
  users there and refuses one's own account); its `erased` notice empties the bot's link reminders and archived
  messages, so both name the member alike. A member the supervisor never knew (`not_found`) loses only the bot's data,
  and only for *bot admin*. The bot's own counter stays above the supervisor's numbers it has seen.
- **Archive:** `/archive event` is open to the participants too (slot holders, Coming, the report's people, from the
  operation as last drawn).
- **`/privacy`:** rewritten for the front end: what the app keeps and what the bot keeps (reminders, the archive), and
  erasure through staff. The old Steam-link expiry, gone since step 2, is out of it.
- **Decisions taken while building:**
  - Members can't erase themselves from Discord: the supervisor's erasure needs Manage users and refuses one's own
    account, so `/privacy-erase` stays a staff command and `/privacy` says to ask staff.
  - *Edit attendance* is always on the report and answers non-organisers in words (as the sign-up buttons do), rather
    than a second report message for organisers.

### Step 8: the release's documents (2026-11-14)

The first half of this plan's phase 6.

- **README:** rewritten for the front end: what the bot does, the Discord application, the supervisor's side (the
  bot's account with the `integration` role, the Discord roles table, the operations settings, the start-up check),
  the configuration with the settings removed, the commands, data and backups (`files/`, `archive/`), the update
  order, the contract, and the test instance (the fake for the UI, a scratch supervisor for the real thing).
- **`docs/PLAN.md`:** a note at the top: replaced for data and rules, still the reference for the look on Discord.
- **`CLAUDE.md`:** *What this is*, the stack, the cross-cutting rules and the integration section rewritten for the
  front end (`master`'s direct integration is a pointer now).
- **Supervisor check:** it now also requires the phase-4 and phase-5 capabilities the bot uses (`orbat`, `signups`,
  `offers`, `orbat_templates`, `approval`, `operation_attendance`, `ratings`, `reports`, `erasure`), so a supervisor
  without them holds the bot's supervisor work back with the reason instead of refusing calls one by one.
  `API_LEVEL` stays 2 (the supervisor's phases 4 and 5 only added routes).

### The staff log: every operation change (2026-11-19)

A Zeus operation created on the test server left nothing in the staff log: the supervisor sent `activity` notices
only for sign-ups, attendance and links, none for creating, editing, publishing or cancelling. Decided with the owner:
everything a person does to an operation is logged (on Discord or in the app), plus the supervisor's own steps (sign-up
opened / closed, the server profile built, an end when the time ran out); and **the bot words the lines** again, in
the config language, as `master`'s `app/activity.py` did.

- **The notice:** `data` has `event`, `by` (a person `{name, discord_id}`, null for the supervisor), `key`, `title`
  and the event's fields; `text` is the same line in English. The supervisor writes it in its
  `app/operations/activity.py` (36 events: `operation.*`, `orbat.*`, `slot.*`, `signup.*`, `offer.*`,
  `attendance.*`, `link.removed`, `account.renamed`; capability `activity_events`, not required).
- **The bot:** `app/notices/activity.py` (`describe`, no discord.py): one line per change, starting with the notice's
  time, persons as mentions or `@name`, the operation as `**title** (<#channel>)`, times as Discord timestamps, kinds
  by `meta`'s names. An unknown event or a missing field posts the supervisor's `text`, so neither side waits for the
  other (no `API_LEVEL` change).
- Left out: approvals and rejections (the moderation thread's decision note says them), window begun / ended (the
  supervisor's webhook), templates, climates and groups.
- The panel's *End* no longer posts its own line: the supervisor's `operation.ended` says it, also for an end in the
  app.

### Operation tweaks (2026-11-22)

Asked by the owner after the test server: with the supervisor's matching change (its `feature/operation-tweaks`).

- **Reminders go to the operation's channel**, under its messages, not to the thread (`_reminder_action`), so they are
  seen with the operation. They are the bot's own messages outside `operation_channel.messages`: redraws keep to their
  stored ids and append after them, and the archive skips the bot's messages. Without the channel at hand: the thread,
  as other pings. Every other ping still goes to the thread.
- **The preset message is a heading**, `## Modset for the Arma 3 Launcher: name`, with the empty first line, as the
  OPORD's paragraphs.
- **The kind is translated** (`render.kind_name` / `op_kind`): the supervisor's English default names (`Internal`,
  `Guest`, `Hosted`, `Zeus`, `Training`) in the config language (or the member's, privately; `guest` is *External*,
  *Zewnętrzna*); a name its admin chose is shown as it is. Everywhere: the info, the topic, the announcement, the
  header calendar, `/operations`, the wizard, the approval request, the archive, the staff log.
- **An external (guest) operation's author can be typed** (`author_name`, at most 100 characters): someone of the
  host group who isn't on this server. The panel's *Author* (guest only); shown before the person in the info and the
  archive. Organiser rights stay with the creator and the co-organisers.
- **Zeus and training operations have specialist roles** (`specialist_roles`: `[{name, limit}]`, at most 10, names
  unique): the panel's *Specialist roles*, one per line, `Medic x3` for at most 3 (`ui.parse_roles`). A member comes
  *as* one: the persistent list `coming:<op>` (`RoleList`) under the Coming list, a role or *No specialist role*;
  coming already, it changes the role (`answer(..., "coming", role)`, queueable like the other answers). The list
  shows each role with its people and limit, then *Others coming* and *Not coming*. Refusals: `role_full`,
  `unknown_role`, `bad_roles`. The supervisor keeps the role on the sign-up, counts the limit in the same locked step
  as the operation's, and drops a role that an edit removed.
- **The supervisor says *played preset*** for what its code and API still call `climate` (the bot already did).
- **Other groups have details** in the supervisor (logo, notes, member count, TFAR / ACRE, language, contact point,
  representatives from the Discord server, listed only). The contract is synced; the bot shows none of it yet (its
  *New group* still sends the acronym and name).
- **The supervisor draws the ORBAT as a diagram** (its *As built*, *ORBAT diagram*): a squad line may name the squad
  it is under and its NATO symbol, `# 1st Plt < A Coy {inf plt}`, and each squad of `orbat` carries `parent`,
  `unit_type` and `size`. Only the app draws it. The text pasted on Discord passes through unchanged; the bot leaves a
  squad without slots (a headquarters only holding the tree) out of its ORBAT messages and the organisers' squad
  picker. The fake supervisor reads the marks without checking them.

### Operation tweaks II (2026-11-23)

Asked by the owner, with the supervisor's matching change (its *As built*, *A base per kind, Zeus maps, other groups'
squads*).

- **A base profile per kind** is the supervisor's setting (e.g. internal: the mission template, Zeus: the standard
  one, training: another chosen in the app). Nothing changes in the bot: the server and the base stay set in the app.
- **Zeus and training take a map, not a preset and a mission.** They play their base profile's mods and mission; the
  panel's *Map* (`my.actions` has `map` in place of `preset` / `mission`) picks one from the supervisor's Zeus maps
  list (`meta.zeus_maps`, read when pressed) or none (`ui.MapPicker`, a patch of `zeus_map` with `If-Match`,
  queueable as any detail). A map is one mod (and its Zeus mission). The info shows *Map*. `/operation preset |
  mission` on one are refused (`wrong_kind`). The supervisor makes their launcher preset for the players (the base's
  mods and the map's, `files.preset` with `generated`), which the bot draws as any preset: the channel offers it to
  download and the info's *Modset* counts it.
- **Other groups' squads** (external and hosted operations): a squad written `# Name @ACR` belongs to that other
  group, which fills it in its own sign-up. The squad comes with `group`. The ORBAT message leaves them out: one
  line after our squads names them, each group with its squads in ORBAT order ("-# *Other groups: GWAIS (Groupe B,
  CHAR 32) · 7BOW (Groupe D)*", `render.others_line`; decided 2026-12-18, they cluttered the message), the header
  counts our slots only, and the squad lists and the organisers' slot tools leave them out (`render.ours()`). Only
  the organisers' ORBAT tool shows their slots, to type the names (`render.nameable()`). Pressing one anyway:
  `other_group`.
- The fake supervisor mirrors them (`State.zeus_maps`, `standard_preset` and `zeus_preset()`: the standard preset under its uploaded name, or none, `zeus_map`, `@ACR` in
  `set_orbat`, `other_group`).
- Tests: `tests/test_signup.py::test_squads_other_groups_fill_show_as_one_line`,
  `tests/test_organise.py::test_a_zeus_operation_picks_a_map_instead_of_a_preset_and_a_mission`.

### A Zeus operation's minimum (2026-11-23)

Asked by the owner, with the supervisor's matching change (its *As built*, *A Zeus operation's minimum*). Zeus only,
not training.

- **Sign-up closes** at `render.closes(op)`: a Zeus operation's `signup_closes_at`, else the start. `phase()`, the
  info's sign-up state, the "closes ..." line and the scheduled redraw (`CLOSE_KIND`) follow it, so the buttons go
  off then.
- **The panel's *Minimum to go ahead*** (Zeus, `MinimumModal`): when sign-up closes (dd.mm and time; empty: at the
  start), the players needed, and a select *Tell the organisers* / *Cancel it automatically*. A specialist role's own
  minimum is typed with the roles: `Medic 1-3` (at least 1, at most 3), `Medic 1+` (`ui.parse_roles`,
  `render.roles_text`).
- **The list** shows the minimum under the header (`render.requirements_line`: ⏳ what is still needed, "else it is
  cancelled" with the switch; ✅ reached; ⚠ closed short, the organisers decide; ❌ cancelled) and each role's
  `min` (`render.shortfall` words the missing).
- **Notices:** `requirements_missed` pings the organisers in the thread (go ahead or cancel in the panel); a
  `cancelled` notice with `missing` is worded "cancelled: when sign-up closed it still needed ...". The staff log
  words `operation.requirements_missed` and the new details. Refusals: `closes_after_start`,
  `closes_before_opening`, `bad_minimum`.
- The fake supervisor mirrors it (`closes()`, `requirements()`, `check_requirements()`).
- Tests: `tests/test_signup.py::test_a_zeus_operations_minimum_shows_and_is_told_when_sign_up_closes`,
  `tests/test_organise.py::test_a_zeus_operations_minimum_is_set_in_the_panel`.

### Operation tweaks III (2026-11-24)

Asked by the owner (grilled 2026-11-24), with the supervisor's matching change (its `docs/PLAN-operation-server.md`,
decisions and *As built*). It reverses *Server control from Discord: removed* for one operation's own server, in
its window.

Decided:

- **A standard preset for Zeus and training:** staff upload **one** launcher preset (the group's "standard" modset)
  in the app, shared by both kinds; such an operation offers that file instead of the generated `<base> + <map>`
  one, whatever its base profile (none uploaded: the generated one, as before). The map comes separately, as a
  **link to its Steam Workshop page**. The server still loads the base's mods plus the map's.
- **The server doesn't start on its own**, for every kind. The hold still runs on schedule (quiet period, countdown,
  other servers stopped, jobs held), so the host stays free; only the event server's start waits for an organiser.
- **Start / Stop / Restart** for the operation's organisers (and `operations.manage`) while the window is under
  way, as act-as calls. Stop only stops the server: the window goes on and Start works again; Restart picks up a
  changed map or profile; ending the operation stays *End now*. With players connected, Stop and Restart ask first,
  then act at once. At the window's end the server is left running, as before.
- **A reminder at the assembly:** if the server is still stopped then, the organisers are pinged in the thread with
  *Start server*.
- Assumed: a guest operation (no server) has none of it; a map of the game or a Creator DLC (no mod) has no
  Workshop link; `api_level` stays 2 (both projects ship together at the merge), the bot requires the new
  capability `operation_server`.

As built:

- **The map's link:** the supervisor's `zeus_map.mod.workshop_id`; the info's *Map* (`render.map_value`) is the name
  linked to `steamcommunity.com/sharedfiles/filedetails/?id=…` with "Subscribe to the map in the Steam Workshop."
  under it. The standard preset needs nothing of the bot: it comes as `files.preset` (`generated`, `standard`) and is
  drawn as any preset.
- **The server's state:** `window.server_state` (`{state: stopped | starting | running | stopping, profile}`, null
  outside the window); each change of it is a feed change (`changed_fields: ["server"]`), so the info redraws. The
  info's *Server* field (`render.server_line`: ⚪ stopped, the organisers start it; 🟡 starting / stopping; 🟢
  running, "another profile than the operation's" when so) shows while it is published and the window is under way.
- **The panel's *Server*** (first among the sections, when `my.actions` has `server`): the state and what can be
  done now (`ui.server_text`, `server_view`): *Start server* while stopped, *Restart server* and *Stop server* while
  it runs, nothing while it starts or stops. The buttons are the persistent `ServerAction`
  (`operation:server:<op>:<start|stop|restart>`); `ui.control_server` makes the act-as call
  (`SupervisorClient.operation_server`, `POST /api/operations/{id}/server`, a 180 s timeout for a graceful restart;
  **not queued**: wanted now or not at all); on 409 `players_on` it asks "N players are on the server. Stop it
  anyway?" with `ConfirmServer`, which sends it again with `confirm`. Refusals in words: `not_in_window`,
  `no_server`, `busy`, `players_on`, `start_failed` (with the supervisor's reason).
- **The reminder:** `SERVER_KIND` (`server_reminder:<op>`) at the assembly for a published operation with a server
  (`OperationChannels._schedule`); `_server_action` reads the operation fresh (the state moves outside the
  organisers' edits), looks again a minute later while the window hasn't begun, pings the organisers
  (`render.organisers`) in the thread with *Start server* when it is still stopped, and does nothing from the start
  on, when it runs, or when the operation is gone.
- **The staff log** words the supervisor's `operation.server` ("{by} started / restarted / stopped the server of …",
  with the players connected when it was confirmed) and `operation.server_failed`.
- The fake supervisor mirrors it (`window_active()`, `server_state()`, `server_running` / `players` on an
  operation, the route, `standard_preset`); the Discord fakes close the files they "sent", as discord.py does (on
  Windows the redraw couldn't otherwise replace a preset it drew).
- Tests: `tests/test_organise.py::test_the_organisers_start_and_stop_the_server_in_the_window`,
  `::test_the_organisers_hear_at_the_assembly_when_the_server_is_still_stopped`,
  `::test_a_zeus_operation_picks_a_map_instead_of_a_preset_and_a_mission` (the link, the standard preset),
  `tests/test_activity.py::test_the_operations_server_by_hand`.

### Operation tweaks IV (2026-11-24)

Asked by the owner, with the supervisor's matching change (its `docs/PLAN-operation-server.md`, part II).

- **A window touches only its own server.** *Hold the host* is gone in the supervisor (no other server stops or is
  blocked, operations clash only on the same server); jobs not for an operation under way wait for its end, its own
  go first. The bot loses the panel's *Hold the host* toggle and its "host requested" line (an old button answers
  "from an older version"); the supervisor's `hold` field is gone from the operation, `meta.defaults` and the bodies.
- **A server per kind** (`operations.event_server_<kind>` in the supervisor, e.g. server-1 for internal and hosted,
  server-2 for Zeus and training): the wizard needs nothing, the supervisor picks it from the kind. The info embed
  now always names the operation's **server** (each kind may have its own), with its state under it while the
  window is under way.
- The fake supervisor drops `hold`. Tests: `tests/test_organise.py` (the panel's sections, the old *hold* button,
  the server field).

### Operation tweaks V

Asked by the owner (grilled 2026-12-03); the decisions and steps are in the supervisor's
`docs/PLAN-operation-tweaks.md`. Built here so far:

- **Step 1, remove from the attendance (2026-12-03):** *Remove from the report* is the last choice of *Edit
  attendance*'s status list. After the members are picked it asks (`ConfirmRemove`), then `remove_attendance`
  (`POST /api/operations/{id}/attendance/remove` with `person_ids`, act-as, queueable): the lines and the ratings are
  deleted for good. An unknown player has no member to pick: those lines are removed in the app. The staff log words
  `attendance.removed` (`persons`, and `players` by in-game name).
- **Step 2, join the server (2026-12-03):** while the server runs the operation, the info message has the link button
  *Join the server* (`render.join_url`, `panel_view`). It opens the supervisor's page (`join.page_url`, a secret
  address) with the Steam link, since Discord's link buttons don't take `steam://`. The server's start and stop are
  changes in the feed, so the button comes and goes by itself. The bot never gets the game password. No capability is
  required: an older supervisor sends no `join`, and there is no button. Nor is there one for an address without a
  domain, which Discord would refuse together with the message.
- **Step 3, the compatibility preset (2026-12-04):** a modset with a Creator DLC may have a second preset
  (`files.preset_compat`), a file for the players without the DLC. The channel's preset message has both files with
  *With the DLC* / *Without the DLC*. It is uploaded with the panel's *Preset without the DLC* (its own button, since
  it stays when *Preset* is frozen in the quiet period) or `/operation preset players:`. The button is there when the
  supervisor reminds of it (`no_compat_preset`) or there is one, so an older supervisor shows none. A sign-up answers
  with `compat_dlc` as a hint (`words.dlc_lines`), in place of the DLC warning.
- **Step 4, names in another group's slots (2026-12-04):** the slot tools also list other groups' squads, with only
  *Name* (a slot) and *Paste names* (the squad, filled from its first slot). The board shows the names after the slots
  (`render.typed_name`: escaped, never a mention). `render.ours` stays what members sign up for. An older supervisor
  sends no `guest_name`, and those squads are not listed then. Not queued while the supervisor is down, like the other
  slot tools.
- **Step 7, a test before the window (2026-12-04):** the panel's *Test* (a button of its own, not in *Server*, which is
  the window's) is there when `my.actions` has `test`: before the quiet period, once the server profile is built. It
  shows the test that runs (`test_text`: the server, the end, how to join) with the persistent `TestAction` buttons
  *Restart*, *Extend* and *End*, else *Start test*. `operation_test` (`POST /api/operations/{id}/test`, act-as) is not
  queued. The password is only in the answer read in the organiser's name, shown to them alone: the feed's `test` has
  none, so the bot stores none. When no server is free the answer says why for each (`no_test_server`). The staff log
  words `operation.test` and `operation.test_failed`. An older supervisor never offers `test`, so no capability is
  asked for.
- **Maybe coming (2026-12-04):** a Zeus or training operation's buttons are *Coming*, *Maybe coming* (`maybe`) and
  *Leave*. It holds no place and works when the operation is full. *Not coming* answers from before are listed while
  there are any, and an old message's button still sends `cant`. It needs the supervisor of the same day: an older one
  refuses `maybe` there.
- **The archive's order (2026-12-04):** in an archive category the newest operation is at the top (`order.py`,
  `archive=True`), and a channel that isn't an operation's is under them. The events category keeps the soonest first.
  The archive categories that exist are put in order at the bot's next start.

### Operation overrides (2026-12-12)

The supervisor's TODO2 item 4 (its `docs/PLAN-operation-overrides.md`, *For the bot*): staff may move an operation's
times while it is under way and cancel it after its end (console only), and the bot reports a channel deleted by
hand.

- **A channel deleted by hand** while its operation is open (draft, pending, published) is *lost*
  (`operation_channel.lost_at`, migration 0004): seen at once (`EventBot.on_guild_channel_delete` ->
  `OperationChannels.channel_deleted`) or, after the bot was away, at the next redraw (the channel id no longer
  found). The bot's own deletions don't count: a deleted draft is `gone_at` first, an exported one archived. The
  channel is **not made again** (staff deleted it on purpose; the operation is cancelled or moved in the app). The
  supervisor gets `channel_lost: true` on `PUT .../discord` (only with the `operation_channel_lost` capability; it
  clears both links and shows staff an Attention item), and the staff log a line. Meanwhile the info, the OPORD
  and the sign-up buttons are nowhere; the announcement loses its link; reminders and pings go by DM (`ping()`
  without a thread).
- **`/restore-channel operation:`** (bot admins; autocomplete lists the lost ones) makes it again at once; its new
  `channel_url` clears the flag in the supervisor. The staff log hears who did it.
- **`moved`** notice (the slot holders and those Coming): a ping in the thread with the new assembly, start, length
  and the reason (by DM when there is no thread). The staff log words `operation.moved` (the changed times, whether
  the window ended, the reason) and `operation.cancelled_late`. A late cancel tells no member: the supervisor sends
  no notice for it.
- Not required at start-up (an older supervisor sends no `moved` and takes no `channel_lost`). Tests:
  `tests/test_channel.py` (lost, away, restore, the bot's own deletions, an older supervisor),
  `tests/test_signup.py` (the `moved` ping), `tests/test_activity.py`.

### Announcements (2026-12-12)

The supervisor's `docs/PLAN-announcements.md` (*The Discord side*): an operation's organisers, and staff with Manage
operations, post an announcement into the operation's own channel, mentioning its people.

- **Client:** `SupervisorClient.announce(act_as, op_id, text, audience)`; not in `QUEUEABLE` (late news is worse than
  none). The fake serves the route as the real one does (organisers or `operations.manage`, published or ended less
  than 7 days ago, `roles` for manage only, `announce_cooldown_minutes` for those with mentions, the `announcement`
  notice and the `operation.announced` line; `failed` or expired adds `operation.announce_failed`), and puts
  `announce` / `announce_roles` into `my.actions` and `my.refused.announce`. Capability `operation_announce` in the
  fake only: an older supervisor never lists `announce`, so the panel and the command stay quiet.
- **The modal** (`app/operations/announce.py`): a paragraph field (1800) and, in a `ui.Label`, the audiences the
  member may use (*Nobody*, *The slot holders* or for Zeus / training *Those coming*, *The slot holders and the
  reserve list* not for Zeus / training, *The announcement roles* with `announce_roles`; *Nobody* chosen first, as in
  the console). Submitting it shows a private preview (the header in the config language, the text, whom it
  mentions in the member's words) with *Send* / *Cancel*, in memory. `announce_too_soon` turns *Send* into *Send
  without mentions* with the minutes left. A second press while the first is on its way sends nothing
  (`Preview.sending`). Refusals worded in `words.py`.
- **The panel:** *Announce* first after *Server* (my call: the plan's "after Test, before the details" can't hold,
  since the details come before *Test*; it sits with the live controls). The panel is drawn for `ended` too while the
  channel is not archived (`OperationChannels._panel`), where *Announce* (and *Copy*) is all it holds; archiving an
  ended operation redraws it, so the panel goes with the archive.
- **`/operation announce`** in the operation's channel or thread: reads the operation in the member's name, then the
  same modal; otherwise `my.refused.announce` in words, or "only the organisers and staff". An archived channel is
  refused at once (the supervisor takes one for 7 days after the end, the bot archives after 48 hours).
- **Delivery** (`Delivery.announcement`): in the channel under its messages, the bot's own message outside the stored
  ids (as the reminders). `render.shout(by)`: `📢 **Announcement** from <@author>` (the name in bold without a Discord
  id), a blank line, the text as written, a blank line, the mentions: the notice's persons, or for `roles`
  `ids.announcement` and `climate_role_id`. As many mentions as fit go in the first message, then messages of
  mentions only (`_chunks`, 2000). `allowed_mentions` per message: only the users and roles that message lists (at
  most ~95, under Discord's 100), never everyone, so a mention typed in the text pings nobody. Failures: no row, the
  channel gone or deleted (`no_channel`); `archived_at` set or the channel no longer in the category the bot
  recorded for it (`channel_archived`: an archive cut short; not the configured events category, which `/reload`
  may change); Discord refusing the first message (`discord: <status> <text>`). A refusal of a later
  mentions-only message is logged and the notice counts as delivered.
- **Staff log:** `operation.announced` ("{by} posted an announcement in {operation}, without mentions / mentioning N
  people taking part / ... or on the reserve list / mentioning the announcement roles") and
  `operation.announce_failed` (the reason in words: `channel_archived`, `no_channel`, `expired`, `bot_crashed`, else
  as sent). On the failed line the `activity` handler first DMs the author (`by.discord_id`, config language); a
  closed DM is logged only.
- Tests: `tests/test_announce.py` (the fake's route, `my`, the panel, the modal and preview, *Cancel*, too soon,
  Zeus and staff audiences, the command, the delivery and its mentions, chunks, failures with the DM, the panel
  after the end, the wordings).

### A published operation's new kind (2026-12-13)

The supervisor's `docs/PLAN-operation-kind.md` (*For the bot*): staff give a published operation another kind before
its quiet period (console only, `operations.override` with a reason; capability `operation_kind_change`). The
supervisor carries the sign-ups over: to Zeus / training the slot holders, then the reserve list, become Coming up to
the sign-up limit and the rest *Maybe coming*, the ORBAT goes; from Zeus / training those Coming go to the reserve
list; between kinds with an ORBAT, or between Zeus and training, nothing moves.

- **`kind_changed`** notice, one per `place` (`coming`, `maybe`, `reserve`, `kept`) to the persons now there: a ping
  in the thread (by DM without one) with the new kind (`new_kind_name`, translated when it is the default) and the
  reason. Nothing else on Discord changes by hand: the channel redraws from the change feed as for any edit (the
  ORBAT pages give way to the Coming list, or back; `sync.plan` deletes the messages no longer wanted), the sign-up
  buttons follow the kind, and reminders read the operation as stored, the slot holders and Coming of the new kind.
- **Staff log:** `operation.kind_changed` (the old and new kind, the other details changed with it, where the
  sign-ups went in counts, the ORBAT's slots and the files removed, the reason).
- The fake's `change_kind` does what the real override does. An older supervisor sends neither. Tests:
  `tests/test_signup.py` (both directions on one channel, the pings per place, the staff line),
  `tests/test_activity.py`.

### Next

The rest of phase 6, which needs the owner: the test instance against a scratch supervisor (its own checkout and data
folder, `tests/fake_server.py` as the Arma executable, the test Discord server and bot token), running the plan's
*Done when* scenarios by hand; then the merge, together with the supervisor's `feature/operations`.

## Not in this plan

- Server control from Discord, beyond an operation's own server in its window (*Operation tweaks III*).
- Staff management of Steam links and squad.xml on Discord (the app does it).
- Any data or rule the supervisor owns, and any fallback for a supervisor without the operations API.
