"""The operation channel's messages (docs/PLAN-front-end.md, *Sync and drawing*, *Render*), drawn from the operation
as the supervisor returns it (its JSON, ``GET /api/operations/changes``).

Pure functions: an operation and a :class:`Context` in, :class:`Message` payloads out, keyed in channel order:
``info`` (an embed), the OPORD's paragraphs (``situation``, ``mission``, ``execution``, ``sustainment``, ``command``;
each its own message, continued in ``<paragraph>:1`` ... past Discord's 2000 characters; the banner and the map go
with the first), ``preset`` (the launcher file), then ``orbat:0`` ... (the ORBAT, or a Zeus or training operation's
Coming list; the sign-up buttons go on the last, see ``app.signup.ui``), the link to the discussion thread
(Discord's own "started a thread" card while nothing new goes before it, see ``sync``), and below it ``report`` (the
attendance after the mission, once the supervisor has it, with *Rate* and *Edit attendance*, see
``app.attendance.ui``).
The paragraphs are the organisers' Markdown, shown as Discord renders it; an unwritten one is left out. Everything is
in the public language; mentions are sent without pinging, and edits never ping."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import discord

from app.i18n import t

MAX_CONTENT = 2000
MAX_URL = 512  # of a link button
MARKDOWN = re.compile(r"([\\*_`~|>#])")
SPACER = "​\n"  # an empty first line: Discord trims a plain one
COLOURS = {"draft": 0x95A5A6, "pending": 0xF1C40F, "published": 0x2ECC71, "ended": 0x3498DB, "cancelled": 0xE74C3C}
PARAGRAPHS = ("situation", "mission", "execution", "sustainment", "command")
OPEN = ("draft", "pending", "published")
COMING = ("zeus", "training")  # no ORBAT: Coming / Maybe coming


@dataclass
class Message:
    content: str | None = None
    embeds: list[discord.Embed] = field(default_factory=list)
    view: discord.ui.View | None = None  # buttons, attached by the Discord side (a View needs a running loop)
    files: list[Path] = field(default_factory=list)  # attached on sending; on editing only when replace_files
    replace_files: bool = False

    @property
    def tag(self) -> str:
        """Changes when a file changes, so the Discord side knows to upload it again."""
        return ";".join(f"{p.name}:{p.stat().st_mtime_ns}" for p in self.files if p.is_file())


@dataclass
class Context:
    """What the messages need besides the operation."""

    language: str
    now: datetime
    files: dict[str, Path] = field(default_factory=dict)  # slot (preset, map, banner) -> the file on disk
    thread_id: int | None = None


def when(op: dict[str, Any], name: str) -> datetime | None:
    """One of the operation's times (ISO, zone-aware) as a datetime."""
    value = op.get(name)
    return datetime.fromisoformat(value) if value else None


def ts(value: datetime, style: str) -> str:
    return discord.utils.format_dt(value, style)  # type: ignore[arg-type]


def duration(minutes: int, language: str) -> str:
    hours, rest = divmod(minutes, 60)
    if not rest:
        return t("{hours} h", language, hours=hours)
    if not hours:
        return t("{minutes} min", language, minutes=rest)
    return t("{hours} h {minutes} min", language, hours=hours, minutes=rest)


def plain(text: str) -> str:
    """Typed names shown as typed: markdown characters escaped."""
    return MARKDOWN.sub(r"\\\1", text or "")


def typed_name(name: str) -> str:
    """Who comes for another group, typed by an organiser: never a mention or a link, only their name."""
    return plain(name).replace("<", "\\<").replace("[", "\\[").replace("@", "@\u200b")


def person(entry: dict[str, Any] | None) -> str:
    """A person of the operation: their mention when the supervisor gave the Discord id, else their name."""
    if not entry:
        return "—"
    discord_id = str(entry.get("discord_id") or "")
    return f"<@{discord_id}>" if discord_id.isdigit() else plain(entry.get("display_name") or entry.get("username") or "?")


def organisers(op: dict[str, Any]) -> list[int]:
    """The Discord ids of the operation's author and co-organisers (the creator is the author unless changed)."""
    found = []
    for entry in [op.get("author"), *(op.get("organisers") or [])]:
        discord_id = str((entry or {}).get("discord_id") or "")
        if discord_id.isdigit():
            found.append(int(discord_id))
    return list(dict.fromkeys(found))


SUPERVISOR_KINDS = {"internal": "Internal", "guest": "Guest", "hosted": "Hosted", "zeus": "Zeus", "training": "Training"}


def kind_name(kind: str, name: str | None, language: Any) -> str:
    """An operation's kind in ``language``. ``name`` is the supervisor's (``kind_name``, ``meta``'s kinds): one its
    admin chose is shown as it is; its English default is translated."""
    if name and name != SUPERVISOR_KINDS.get(kind):
        return name
    words = {"internal": t("Internal", language), "guest": t("External", language), "hosted": t("Hosted", language),
             "zeus": t("Zeus", language), "training": t("Training", language)}
    return words.get(kind, name or kind)


def op_kind(op: dict[str, Any], language: Any) -> str:
    return kind_name(op.get("kind") or "", op.get("kind_name"), language)


def closes(op: dict[str, Any]) -> datetime | None:
    """When sign-up closes: a Zeus operation's ``signup_closes_at`` (the supervisor checks its minimum then), else
    the start."""
    if op.get("kind") == "zeus" and op.get("signup_closes_at"):
        return when(op, "signup_closes_at")
    return when(op, "start_at")


def signup_state(op: dict[str, Any], now: datetime, language: str) -> str:
    start, opens = closes(op), when(op, "signup_opens_at")
    if op["status"] in ("draft", "pending"):
        return t("Opens when the operation is published", language)
    if op["status"] != "published" or (start is not None and now >= start):
        return t("Closed", language)
    if opens is not None and now < opens:
        return t("Opens {when}", language, when=ts(opens, "R"))
    return t("Open", language)


def marker(status: str, language: str) -> str | None:
    return {"draft": t("DRAFT", language), "pending": t("WAITING FOR APPROVAL", language),
            "cancelled": t("CANCELLED", language), "ended": t("ENDED", language)}.get(status)


def info(op: dict[str, Any], ctx: Context) -> Message:
    language, status = ctx.language, op["status"]
    mark = marker(status, language)
    embed = discord.Embed(title=f"{mark} · {op['title']}" if mark else op["title"], colour=COLOURS.get(status, 0x2ECC71))
    if status == "cancelled" and op.get("cancel_reason"):
        embed.description = t("Cancelled: {reason}", language, reason=op["cancel_reason"])
    embed.add_field(name=t("Kind", language), value=op_kind(op, language))
    if op.get("climate_role_id"):
        embed.add_field(name=t("Played preset", language), value=f"<@&{op['climate_role_id']}>")
    elif op.get("climate"):
        embed.add_field(name=t("Played preset", language), value=plain(op["climate"]))
    host = op.get("host_group")
    if host:
        embed.add_field(name=t("Host", language), value=f"{plain(host['acronym'])} · {plain(host['name'])}")
    if op.get("groups"):
        embed.add_field(name=t("Invited", language), value=", ".join(plain(g["acronym"]) for g in op["groups"]))
    if (op.get("author_name") or "").strip():  # (typed: a guest operation's author who isn't a member here)
        embed.add_field(name=t("Author", language), value=plain(op["author_name"].strip()))
    elif op.get("author"):
        embed.add_field(name=t("Author", language), value=person(op["author"]))
    assembly, start = when(op, "assembly_at"), when(op, "start_at")
    embed.add_field(name=t("Date", language), value=ts(assembly, "D"), inline=False)
    embed.add_field(name=t("Assembly", language), value=f"{ts(assembly, 't')} ({ts(assembly, 'R')})")
    embed.add_field(name=t("Start", language), value=ts(start, "t"))
    embed.add_field(name=t("Duration", language), value=duration(op["duration_minutes"], language))
    embed.add_field(name=t("Sign-up", language), value=signup_state(op, ctx.now, language), inline=False)
    preset = (op.get("files") or {}).get("preset")
    if preset:
        modset = t(("{name}: {count} mod", "{name}: {count} mods"), language,
                   name=plain(preset.get("preset_name") or t("Preset", language)), count=len(preset.get("mods") or ()))
        if preset.get("cdlc_names"):
            modset += "\n" + t("Creator DLC: {dlc}", language, dlc=", ".join(preset["cdlc_names"]))
        embed.add_field(name=t("Modset", language), value=modset[:1024], inline=False)
    mission = op.get("mission") or {}
    if mission.get("name"):
        embed.add_field(name=t("Mission", language), value=plain(mission["name"]), inline=False)
    if op["kind"] in COMING and op.get("zeus_map"):  # (added to the base profile's modset; players subscribe to it)
        embed.add_field(name=t("Map", language), value=map_value(op["zeus_map"], language)[:1024], inline=False)
    server, state = op.get("server"), (op.get("window") or {}).get("server_state")
    if server and op["kind"] != "guest":  # (which one: each kind may have its own)
        value = plain(server.get("name") or server.get("slug") or "")
        if state and status == "published":  # (while the window is under way: its organisers start it)
            value += "\n" + server_line(state, language)
        embed.add_field(name=t("Server", language), value=value[:1024], inline=False)
    if op["kind"] == "guest" and op.get("how_to_join"):
        embed.add_field(name=t("How to join", language), value=op["how_to_join"][:1024], inline=False)
    return Message(embeds=[embed])


def join_url(op: dict[str, Any]) -> str | None:
    """The supervisor's page to join the operation's server, for a link button: while the server runs the operation
    (``join.page_url``: a secret address, with the game password on the page). Only an address Discord takes: it
    refuses the whole message for one without a domain (``http://localhost``) or a longer one."""
    url = str((op.get("join") or {}).get("page_url") or "")
    parts = urlsplit(url)
    if op["status"] != "published" or parts.scheme not in ("http", "https") or "." not in (parts.hostname or ""):
        return None
    return url if len(url) <= MAX_URL else None


WORKSHOP = "https://steamcommunity.com/sharedfiles/filedetails/?id={id}"


def map_value(zeus_map: dict[str, Any], language: str) -> str:
    """A Zeus / training operation's map: its name, linked to its Steam Workshop page when it is a Workshop mod (the
    players subscribe to it; the preset, the group's standard one, may not hold it)."""
    name = plain(zeus_map.get("name") or "")
    workshop = str((zeus_map.get("mod") or {}).get("workshop_id") or "")
    if not workshop.isdigit():
        return name
    return f"[{name}]({WORKSHOP.format(id=workshop)})\n-# " + t("Subscribe to the map in the Steam Workshop.", language)


def server_line(state: dict[str, Any], language: Any) -> str:
    """The operation's server in its window (``window.server_state``)."""
    words = {"stopped": "⚪ " + t("Stopped: the organisers start it.", language),
             "starting": "🟡 " + t("Starting…", language),
             "running": "🟢 " + t("Running", language),
             "stopping": "🟡 " + t("Stopping…", language)}
    line = words.get(str(state.get("state")), str(state.get("state")))
    if state.get("state") == "running" and state.get("profile") is False:
        line += " " + t("(another profile than the operation's)", language)
    return line


def texts(blocks: list[str], separator: str = "\n", limit: int = MAX_CONTENT) -> list[str]:
    """``blocks`` (a squad, a paragraph) one after another in messages of at most ``limit`` characters. A block that
    doesn't fit goes whole onto the next message; only one longer than a message is cut, at its lines."""
    pages = [""]
    for block in blocks:
        lines = [block] if len(block) <= limit else [
            line[i:i + limit] for line in block.split("\n") for i in range(0, max(len(line), 1), limit)]
        for number, line in enumerate(lines):
            glue = ("\n" if number else separator) if pages[-1] else ""
            if len(pages[-1]) + len(glue) + len(line) > limit:
                pages.append(line)
            else:
                pages[-1] += glue + line
    return pages


def heading(paragraph: str, language: str) -> str:
    return {"situation": t("Situation", language), "mission": t("Mission", language),
            "execution": t("Execution", language), "sustainment": t("Sustainment", language),
            "command": t("Command & signal", language)}[paragraph]


def opord(op: dict[str, Any], ctx: Context) -> dict[str, Message]:
    """One message per written paragraph (``## Heading`` and the text), split past 2000 characters; the banner and
    the map go with the first. Nothing written: one message saying so, under ``situation``."""
    language, written = ctx.language, op.get("opord") or {}
    found: dict[str, Message] = {}
    for paragraph in PARAGRAPHS:
        body = written.get(paragraph)
        if not isinstance(body, str) or not body.strip():
            continue
        lines = [f"{SPACER}## {heading(paragraph, language)}", *body.strip().split("\n")]
        for number, page in enumerate(texts(lines)):
            found[paragraph if number == 0 else f"{paragraph}:{number}"] = Message(content=page)
    if not found:
        found["situation"] = Message(content=f"{SPACER}## {t('OPORD', language)}\n{t('Not written yet.', language)}")
    first = next(iter(found.values()))
    first.files = [ctx.files[slot] for slot in ("banner", "map") if slot in ctx.files and ctx.files[slot].is_file()]
    return found


def phase(op: dict[str, Any], now: datetime) -> str:
    """The sign-up's state now, as the supervisor names it (``not_published``, ``not_open``, ``open``, ``closed``),
    from the times: the operation as last read may be older than the opening or the start."""
    if op["status"] in ("draft", "pending"):
        return "not_published"
    start, opens = closes(op), when(op, "signup_opens_at")
    if op["status"] != "published" or (start is not None and now >= start):
        return "closed"
    return "not_open" if opens is not None and now < opens else "open"


def _mentions(entries: list[dict[str, Any]], language: str, glue: str, limit: int) -> str:
    """The persons (mentions or names) that fit ``limit`` characters, then "and N more"."""
    out, used = [], 0
    for index, entry in enumerate(entries):
        text = person(entry)
        if used + len(text) + len(glue) > limit:
            return glue.join(out) + glue + t("and {count} more", language, count=len(entries) - index)
        out.append(text)
        used += len(text) + len(glue)
    return glue.join(out) or "—"


def theirs(squad: dict[str, Any]) -> bool:
    """A squad another group fills (guest / hosted, ``# Name @ACR``): its own sign-up, nobody signs up here."""
    return bool(squad.get("group"))


def ours(op: dict[str, Any]) -> list[dict[str, Any]]:
    """The squads members sign up for here: with slots, not another group's."""
    return [squad for squad in op.get("orbat") or [] if squad.get("slots") and not theirs(squad)]


def nameable(op: dict[str, Any]) -> list[dict[str, Any]]:
    """Other groups' squads whose slots take a typed name (an older supervisor sends no ``guest_name``)."""
    return [squad for squad in op.get("orbat") or [] if theirs(squad) and any("guest_name" in s for s in squad.get("slots") or [])]


def _slot_line(number: int, slot: dict[str, Any], language: str) -> str:
    """```1.` Name (@Role) — holder``; a free, closed or offered slot in words."""
    role = slot.get("required_role") or {}
    role_text = f" (<@&{role['id']}>)" if str(role.get("id") or "").isdigit() else (
        f" ({plain(role.get('name') or '')})" if role else "")
    if slot.get("holder"):
        holder = person(slot["holder"]) + (" \U0001F512" if slot.get("locked") else "") + (
            " ⚠" if slot.get("flagged") else "")
    elif slot.get("locked"):
        holder = f"\U0001F512 *{t('closed', language)}*"
    elif slot.get("offered"):
        holder = f"*{t('offered', language)}*"
    else:
        holder = f"*{t('free', language)}*"
    return f"`{number}.` {plain(slot['name'])}{role_text} — {holder}"


def _state_line(op: dict[str, Any], now: datetime, language: str) -> str:
    """The sign-up's state with a coloured dot: after publishing, from a time, open until the start, closed."""
    state = phase(op, now)
    if state == "not_published":
        return "⚪ **" + t("Sign-up after publishing", language) + "**"
    if state == "closed":
        return "\U0001F534 **" + t("Sign-up closed", language) + "**"
    if state == "not_open":
        return "\U0001F7E1 **" + t("Sign-up opens {when}", language, when=ts(when(op, "signup_opens_at"), "f")) + "**"
    return "\U0001F7E2 **" + t("Sign-up open", language) + "** – " + t("closes {when}", language,
                                                                       when=ts(closes(op), "f"))


def _header(op: dict[str, Any], ctx: Context, counted: str, closed: int = 0, other: int = 0) -> str:
    """``## Sign-up: title``, the start, how many are in (``counted``), the slots closed and those other groups fill,
    the state."""
    line = f"{t('Start: {when}', ctx.language, when=ts(when(op, 'start_at'), 'F'))} • {counted}"
    if closed:
        line += f" • \U0001F512 {closed}"
    if other:
        line += " • " + t("other groups: {count}", ctx.language, count=other)
    return SPACER + "\n".join([f"## {t('Sign-up: {title}', ctx.language, title=plain(op['title']))}", line,
                               _state_line(op, ctx.now, ctx.language)])


def orbat(op: dict[str, Any], ctx: Context) -> list[Message]:
    """The header, a block per squad (its name in bold, its slots numbered), the other answers, and while sign-up
    is open the hint to the slot lists under the last message (docs/PLAN.md, decided 2026-11-01)."""
    language, squads, lists = ctx.language, op.get("orbat") or [], op.get("signups") or {}
    counts = op.get("slots") or {}
    blocks = [_header(op, ctx, t("Taken slots: {taken}", language,
                                 taken=f"**{counts.get('taken', 0)}/{counts.get('total', 0)}**"),
                      counts.get("closed", 0), counts.get("other", 0))]
    for squad in squads:
        if theirs(squad):  # another group fills it in its own sign-up: no sign-up here, only the names organisers typed
            head = f"**{plain(squad['name'])}** · *{t('{group} signs up for it on its own', language, group=plain(squad['group']['acronym']))}*"
            lines = [f"`{n}.` {plain(slot['name'])}" + (f" — {typed_name(slot['guest_name'])}" if slot.get("guest_name") else "")
                     for n, slot in enumerate(squad.get("slots") or [], 1)]
            blocks.append("\n".join([head, *lines]))
            continue
        if not squad.get("slots"):  # a headquarters that only holds the tree (the supervisor's diagram)
            continue
        lines = [_slot_line(n, slot, language) for n, slot in enumerate(squad["slots"], 1)]
        blocks.append("\n".join([f"**{plain(squad['name'])}**", *lines]))
    if not squads:
        blocks.append(t("Not set yet.", language))
    for status, name in (("maybe", t("Maybe", language)), ("cant", t("Can't come", language)),
                         ("reserve", t("Reserve list", language))):
        if entries := lists.get(status):
            blocks.append(f"**{name}** ({len(entries)})\n{_mentions(entries, language, ', ', 1000)}")
    if squads and phase(op, ctx.now) == "open":
        blocks.append("-# " + t("Pick your squad from the list below, then the slot, and press Sign up. Taking "
                                "another slot moves your sign-up.", language))
    return [Message(content=text) for text in texts(blocks, "\n\n")]


def roles_text(roles: list[dict[str, Any]], glue: str = "\n") -> str:
    """A Zeus or training operation's specialist roles as organisers type them: ``Medic x3`` (at most 3), ``Medic
    1-3`` (at least 1 to go ahead, at most 3; Zeus), ``Medic 1+`` (at least 1), ``Command``."""
    def one(r: dict[str, Any]) -> str:
        if r.get("min") and r.get("limit"):
            return f"{r['name']} {r['min']}-{r['limit']}"
        if r.get("min"):
            return f"{r['name']} {r['min']}+"
        return f"{r['name']} x{r['limit']}" if r.get("limit") else str(r["name"])
    return glue.join(one(r) for r in roles)


def specialist_roles(op: dict[str, Any]) -> list[dict[str, Any]]:
    """The operation's specialist roles with how many come as each (``signup.roles``; else counted from the list)."""
    counted = (op.get("signup") or {}).get("roles")
    if counted is not None:
        return list(counted)
    coming = (op.get("signups") or {}).get("coming") or []
    return [{"name": r["name"], "limit": r.get("limit"), "min": r.get("min"),
             "count": sum(1 for p in coming if p.get("role") == r["name"])} for r in op.get("specialist_roles") or []]


def shortfall(missing: dict[str, Any], language: Any) -> str:
    """What a Zeus operation still lacks to go ahead: "2 more players, 1 more Medic"."""
    parts = [t(("{count} more player", "{count} more players"), language, count=int(missing["players"]))] \
        if missing.get("players") else []
    parts += [t("{count} more {role}", language, count=int(r["min"]) - int(r["count"]), role=plain(r["name"]))
              for r in missing.get("roles") or []]
    return ", ".join(parts)


def requirements_line(op: dict[str, Any], language: Any) -> str | None:
    """A Zeus operation's minimum to go ahead (``signup.requirements``): what it needs and still lacks, or what the
    check at the close found."""
    found = (op.get("signup") or {}).get("requirements")
    if not found or op["kind"] != "zeus":
        return None
    state, missing = found.get("state"), found.get("missing") or {}
    if state == "cancelled":
        return "❌ " + t("Cancelled: short of the minimum when sign-up closed ({short}).", language,
                         short=shortfall(missing, language))
    if state == "missed":
        return "⚠ " + t("Sign-up closed short of the minimum ({short}); the organisers decide.", language,
                        short=shortfall(missing, language))
    if state == "met" or found.get("met"):
        return "✅ " + t("The minimum to go ahead is reached.", language)
    needs = t("To go ahead it needs: {short}", language, short=shortfall(missing, language))
    if found.get("auto_cancel"):
        needs += " " + t("(else it is cancelled when sign-up closes)", language)
    return "⏳ " + needs


def coming_list(op: dict[str, Any], ctx: Context) -> list[Message]:
    """A Zeus or training operation: the header (and a Zeus operation's minimum), then Coming, one person per line
    (by specialist role when it has some: each role with its limit and minimum, then those coming as none), and Maybe
    coming. Not coming is only what was answered before there was a Maybe."""
    language, lists = ctx.language, op.get("signups") or {}
    coming, maybe, not_coming = (lists.get(name) or [] for name in ("coming", "maybe", "cant"))
    limit = f"/{op['signup_limit']}" if op.get("signup_limit") else ""
    header = _header(op, ctx, t("Coming: {count}", language, count=f"**{len(coming)}{limit}**"))
    if line := requirements_line(op, language):
        header += "\n" + line
    blocks = [header]
    roles = specialist_roles(op)
    if roles:
        for role in roles:
            people = [p for p in coming if p.get("role") == role["name"]]
            cap = f"/{role['limit']}" if role.get("limit") else ""
            if role.get("min") and op["kind"] == "zeus":
                cap += ", " + t("min {count}", language, count=int(role["min"]))
            blocks.append(f"**{plain(role['name'])}** ({len(people)}{cap})\n{_mentions(people, language, chr(10), 1000)}")
        named = {r["name"] for r in roles}
        rest = [p for p in coming if p.get("role") not in named]
        blocks.append(f"**{t('Others coming', language)}** ({len(rest)})\n{_mentions(rest, language, chr(10), 1500)}")
    else:
        blocks.append(f"**{t('Coming', language)}** ({len(coming)}{limit})\n{_mentions(coming, language, chr(10), 1500)}")
    blocks.append(f"**{t('Maybe coming', language)}** ({len(maybe)})\n{_mentions(maybe, language, chr(10), 1500)}")
    if not_coming:
        blocks.append(f"**{t('Not coming', language)}** ({len(not_coming)})\n{_mentions(not_coming, language, chr(10), 1500)}")
    if roles and phase(op, ctx.now) == "open":
        blocks.append("-# " + t("Pick a specialist role from the list below to come as it, or press Coming.", language))
    return [Message(content=text) for text in texts(blocks, "\n\n")]


def signup_messages(op: dict[str, Any], ctx: Context) -> dict[str, Message]:
    """``orbat:0`` ...: the ORBAT, or a Zeus or training operation's list."""
    pages = coming_list(op, ctx) if op["kind"] in COMING else orbat(op, ctx)
    return {f"orbat:{number}": page for number, page in enumerate(pages)}


def participants(op: dict[str, Any]) -> list[int]:
    """The Discord ids of those who took part: slot holders, Coming, and everyone in the attendance report."""
    entries = [slot.get("holder") for squad in op.get("orbat") or [] for slot in squad.get("slots") or []]
    entries += (op.get("signups") or {}).get("coming") or []
    entries += [e.get("person") for e in (op.get("attendance") or {}).get("entries") or []]
    found = [str((e or {}).get("discord_id") or "") for e in entries]
    return list(dict.fromkeys(int(i) for i in found if i.isdigit()))


def status_name(status: str, language: str) -> str:
    return {"attended": t("Attended", language), "no_show": t("No-show", language), "excused": t("Excused", language),
            "to_confirm": t("To confirm", language), "not_linked": t("Not linked", language),
            "walk_in": t("Played without a slot", language)}.get(status, status)


def stars(average: float | None, count: int, language: str) -> str:
    if average is None:
        return t("no ratings yet", language)
    return t(("{average} ★ ({count} rating)", "{average} ★ ({count} ratings)"), language, average=f"{average:.1f}",
             count=count)


def _items(items: list[str], language: str, limit: int = 1000) -> str:
    """Items that fit ``limit`` characters, then "and N more"."""
    out, used = [], 0
    for index, item in enumerate(items):
        if used + len(item) + 2 > limit:
            return ", ".join(out) + " " + t("and {count} more", language, count=len(items) - index)
        out.append(item)
        used += len(item) + 2
    return ", ".join(out) or "—"


def report(op: dict[str, Any], ctx: Context) -> Message | None:
    """The attendance report (docs/PLAN.md, *Supervisor: attendance*, *Report*), once the supervisor has one."""
    attendance, language = op.get("attendance") or {}, ctx.language
    if attendance.get("state") not in ("reported", "unavailable"):
        return None
    embed = discord.Embed(title=t("Attendance", language), colour=COLOURS["ended"])
    if attendance["state"] == "unavailable":
        embed.description = t("The server's statistics couldn't be read; the organisers can fill the attendance in "
                              "with Edit attendance.", language)
    entries = attendance.get("entries") or []

    def who(entry: dict[str, Any]) -> str:
        return person(entry["person"]) if entry.get("person") else plain(entry.get("name") or entry.get("steam_id") or "?")

    for status in ("attended", "no_show", "excused", "to_confirm", "walk_in"):
        found = [who(e) for e in entries if e.get("status") == status]
        if found:
            embed.add_field(name=f"{status_name(status, language)} ({len(found)})", value=_items(found, language),
                            inline=False)
    unlinked = [who(e) + (" (" + t("probably {name}", language, name=plain(e["probable_name"])) + ")"
                          if e.get("probable_name") else "") for e in entries if e.get("status") == "not_linked"]
    if unlinked:
        embed.add_field(name=f"{status_name('not_linked', language)} ({len(unlinked)})",
                        value=_items(unlinked, language), inline=False)
    if attendance.get("guests"):
        embed.add_field(name=t("Guests", language), value=t(("{count} player", "{count} players"), language,
                                                            count=int(attendance["guests"])), inline=False)
    if not embed.fields and not embed.description:
        embed.description = t("Nobody played.", language)
    rating = op.get("rating") or {}
    if op["kind"] != "guest" and rating.get("count"):
        embed.add_field(name=t("Rating", language), value=stars(rating.get("average"), int(rating["count"]), language),
                        inline=False)
    if op["kind"] != "guest" and attendance["state"] == "reported" and attendance.get("min_minutes"):
        embed.set_footer(text=t("Attended: at least {minutes} min of mission time.", language,
                                minutes=attendance["min_minutes"]))
    return Message(content="​", embeds=[embed])  # the empty line above it


def messages(op: dict[str, Any], ctx: Context) -> dict[str, Message]:
    """Every message of the channel, keyed in channel order."""
    found = {"info": info(op, ctx)}
    found |= opord(op, ctx)
    preset, compat = ctx.files.get("preset"), ctx.files.get("preset_compat")
    if preset is not None and preset.is_file():
        name = ((op.get("files") or {}).get("preset") or {}).get("preset_name") or preset.name
        heading_text = t("Modset for the Arma 3 Launcher: {name}", ctx.language, name=plain(name))
        text, attached = f"{SPACER}## {heading_text}", [preset]  # (a heading, as the OPORD's)
        if compat is not None and compat.is_file():
            attached.append(compat)
            text += "\n" + t("With the DLC: {file}", ctx.language, file=plain(preset.name))
            text += "\n" + t("Without the DLC: {file}", ctx.language, file=plain(compat.name))
        found["preset"] = Message(content=text, files=attached)
    found |= signup_messages(op, ctx)
    if ctx.thread_id:
        found["discussion"] = Message(content=f"💬 <#{ctx.thread_id}>")
    drawn = report(op, ctx)
    if drawn is not None:  # (below the discussion link: posted after the mission, the link stays)
        found["report"] = drawn
    return found


def topic(op: dict[str, Any], tz: Any, language: Any) -> str:
    assembly = when(op, "assembly_at")
    return f"{op['title']} · {op_kind(op, language)} · {assembly.astimezone(tz):%d.%m %H:%M}"


def announcement(op: dict[str, Any], language: str, channel_id: int | None) -> Message:
    """The notice in the announcements channel; its mentions are in the content (sent once, never re-pinged)."""
    assembly = when(op, "assembly_at")
    mark = t("CANCELLED", language) + " · " if op["status"] == "cancelled" else ""
    embed = discord.Embed(title=f"{mark}{op['title']}", colour=COLOURS.get(op["status"], 0x2ECC71),
                          description=f"{op_kind(op, language)}\n{ts(assembly, 'F')} ({ts(assembly, 'R')})")
    if channel_id:
        embed.add_field(name=t("Details and sign-up", language), value=f"<#{channel_id}>")
    return Message(embeds=[embed])


def shout(by: dict[str, Any] | None, language: Any) -> str:
    """The first line of an organiser's announcement in the operation's channel: ``📢 Announcement from @author``
    (the author's name in bold when the supervisor has no Discord member for them)."""
    discord_id = str((by or {}).get("discord_id") or "")
    author = f"<@{discord_id}>" if discord_id.isdigit() else f"**{plain((by or {}).get('name') or '?')}**"
    return t("📢 **Announcement** from {author}", language, author=author)
