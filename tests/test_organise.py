"""Creating and organising operations on Discord (docs/PLAN-front-end.md, phase 4): the wizard, the organiser panel
with ``actions`` and ``If-Match``, the ORBAT tools, ``/operation preset | image | mission`` and ``/operations``, on
the Discord fakes and the fake supervisor."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from conftest import HEADER
from fakes import FakeAttachment, invoke
from test_channel import at, row, run, stack  # noqa: F401  (stack: a fixture)
from test_signup import ORBAT, OPORD, PUBLISH, acting, controls, front, moderation_thread, press, said  # noqa: F401

from app.channel import render
from app.discord_util import on_modal_error
from app.links.service import LinkService
from app.operations import ui
from app.operations.cog import OperationCog
from app.operations.orbat_ui import OrbatTools, SlotTools
from app.operations.ui import CreateOperation, PanelAction, PanelButton

CREATE = "operations.create"


@pytest.fixture
async def organise(front, fake):  # noqa: F811
    """The front end, plus Steam links' person lookup (the panel maps picked members to persons) and the meta the
    feed reads. Anna (1) may create operations; Bob (2) may create and publish."""
    front.links = LinkService(front.db, front.supervisor, front.roster.as_member, front.scheduler.clock)
    fake.persons["1"]["permissions"] += [CREATE]
    fake.persons["2"]["permissions"] += [CREATE, PUBLISH]
    fake.climates = [{"id": 1, "name": "Winter", "role_id": None}]
    await run(front)  # (the feed reads the meta on its first run)
    yield front


def submit(modal, **values) -> None:
    """Type into a modal's fields (by attribute name)."""
    for name, value in values.items():
        getattr(modal, name)._value = value


def modal_of(interaction):
    return interaction.response.modals[-1]


async def panel_press(organise, guild, who: int, op_id: int, action: str):
    pressed = acting(organise, guild, who)
    await press(PanelAction(op_id, action), pressed)
    return pressed


# ---------------------------------------------------------------- the wizard


async def test_the_wizard_makes_a_draft_and_the_feed_brings_its_channel(organise, guild, fake, clock):
    started = acting(organise, guild, 1)
    await press(CreateOperation(), started)
    choices = started.replies[-1].kwargs["view"]
    kinds = controls(choices)[f"wizard:{choices.token}:kind"]
    assert "guest" not in [o.value for o in kinds.options]  # (a guest operation needs Publish operations)
    await choices._chosen(acting(organise, guild, 1), "kind", ["internal"])
    await choices._chosen(acting(organise, guild, 1), "climate", ["Winter"])
    go = acting(organise, guild, 1)
    await choices._go(go)
    details = modal_of(go)
    submit(details, name="Ibis", date="10.11", assembly="19:30", start="20:00", duration="2h30")
    made = acting(organise, guild, 1)
    await details.on_submit(made)
    assert said(made) == ("Your draft OP-1 is made; its channel appears in a moment. Finish it there with Organiser "
                          "panel.")
    op = fake.operations[1]
    assert (op["title"], op["kind"], op["climate"], op["duration_minutes"]) == ("Ibis", "internal", "Winter", 150)
    assert op["assembly_at"] == datetime(2026, 11, 10, 18, 30, tzinfo=UTC)  # 19:30 in Warsaw
    await run(organise)
    channel = guild.get_channel((await row(organise, 1)).channel_id)
    assert list(controls(channel.messages[0].view)) == ["operation:panel:1"]  # the panel under the info
    assert ui.LIVE == set()  # (the wizard is done)


async def test_the_wizard_words_a_mistyped_date(organise, guild):
    started = acting(organise, guild, 1)
    await press(CreateOperation(), started)
    choices = started.replies[-1].kwargs["view"]
    await choices._chosen(acting(organise, guild, 1), "kind", ["internal"])
    go = acting(organise, guild, 1)
    await choices._go(go)
    details = modal_of(go)
    submit(details, name="Ibis", date="31.02", assembly="19:30", start="20:00", duration="3h")
    typed = acting(organise, guild, 1)
    await details.on_submit(typed)
    assert said(typed) == "Type the date as dd.mm or dd.mm.yyyy."


async def test_a_wizard_from_before_a_restart_says_it_expired(organise, guild):
    pressed = acting(organise, guild, 1)
    pressed.data = {"custom_id": "wizard:0123456789ab:go"}
    assert await ui.expired(pressed)
    assert said(pressed) == "This wizard has expired (the bot restarted). Press Create operation again."


async def test_the_header_carries_create_operation(organise, guild):
    await organise.channels.header.draw()
    (header,) = guild.get_channel(HEADER).messages
    assert list(controls(header.view)) == ["operation:create"]


# ---------------------------------------------------------------- the panel


async def test_the_panel_shows_what_the_supervisor_allows(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    opened = acting(organise, guild, 1)
    await press(PanelButton(op["id"]), opened)
    text, view = said(opened), opened.replies[-1].kwargs["view"]
    assert text.startswith("**Ibis** · OP-1 · Draft\nStill missing: the OPORD's Situation, the OPORD's Mission.")
    sections = [custom_id.split(":")[-1] for custom_id in controls(view)]
    assert sections == ["details", "choices", "opord", "images", "orbat", "preset", "mission", "signup", "organisers",
                        "autoend", "submit", "copy", "delete"]  # (no Hold the host any more)
    stranger = acting(organise, guild, 3)
    await press(PanelButton(op["id"]), stranger)
    assert said(stranger) == "The panel is for this operation's organisers."


async def test_the_opord_is_written_in_one_modal_and_drawn(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    await run(organise)
    pressed = await panel_press(organise, guild, 1, op["id"], "opord")
    modal = modal_of(pressed)
    modal.fields["situation"]._value, modal.fields["mission"]._value = "Enemy north.", "Take the bridge."
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved."
    assert fake.operations[op["id"]]["opord"] == {"situation": "Enemy north.", "mission": "Take the bridge."}
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    assert any(m.text.endswith("## Sytuacja\nEnemy north.") for m in channel.messages)


async def test_a_change_made_meanwhile_is_answered_with_reopen(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    pressed = await panel_press(organise, guild, 1, op["id"], "details")
    modal = modal_of(pressed)
    fake.change(op["id"], title="Ibis (renamed in the app)")
    submit(modal, name="Ibis II")
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "The operation changed meanwhile; open it again to see the change."
    assert list(controls(saved.replies[-1].kwargs["view"])) == [f"operation:act:{op['id']}:details"]
    assert fake.operations[op["id"]]["title"] == "Ibis (renamed in the app)"


async def test_new_times_of_an_approved_members_operation_go_to_the_moderators(organise, guild, fake):
    op = fake.operation("Ibis", status="published", opord=OPORD, author_person_id=1)
    pressed = await panel_press(organise, guild, 1, op["id"], "details")
    modal = modal_of(pressed)
    submit(modal, start="21:00")
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "New times sent to the moderators; nothing changes until they approve."
    assert fake.operations[op["id"]]["start_at"] == op["start_at"]
    await run(organise)
    await organise.notices.run_once()
    message = (await moderation_thread(organise, guild)).sent[-1]
    assert message.embeds[0].title == "Przenieść operację: Ibis"


async def test_send_for_approval_needs_the_opord_and_can_be_withdrawn(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    early = await panel_press(organise, guild, 1, op["id"], "submit")
    assert said(early) == "Still missing: the OPORD's Situation, the OPORD's Mission."
    fake.change(op["id"], opord=OPORD)
    sent = await panel_press(organise, guild, 1, op["id"], "submit")
    assert said(sent) == "Sent to the moderators for approval."
    assert fake.operations[op["id"]]["status"] == "pending"
    back = await panel_press(organise, guild, 1, op["id"], "withdraw")
    assert said(back) == "The request is withdrawn; the operation is a draft again."
    assert fake.operations[op["id"]]["status"] == "draft"


async def test_a_publisher_publishes_and_a_button_no_longer_allowed_says_so(organise, guild, fake):
    op = fake.operation("Ibis", opord=OPORD, author_person_id=2, by="bob")
    done = await panel_press(organise, guild, 2, op["id"], "publish")
    assert said(done) == "Published."
    again = await panel_press(organise, guild, 2, op["id"], "publish")
    assert said(again) == "That can't be done now; open the panel again to see what can."


async def test_co_organisers_and_cancel(organise, guild, fake):
    op = fake.operation("Ibis", status="published", opord=OPORD, author_person_id=1)
    pressed = await panel_press(organise, guild, 1, op["id"], "organisers")
    organisers = pressed.replies[-1].kwargs["view"]
    added = acting(organise, guild, 1)
    await organisers._change(added, [guild.members[3]], True)
    assert said(added) == "Saved." and fake.operations[op["id"]]["organisers"] == [3]
    old = await panel_press(organise, guild, 1, op["id"], "hold")  # (a button from before: gone)
    assert said(old) == "That button is from an older version; open the panel again."
    cancelled = await panel_press(organise, guild, 1, op["id"], "cancel")
    modal = modal_of(cancelled)
    submit(modal, text="Rain")
    done = acting(organise, guild, 1)
    await modal.on_submit(done)
    assert said(done) == "Cancelled."
    assert (fake.operations[op["id"]]["status"], fake.operations[op["id"]]["cancel_reason"]) == ("cancelled", "Rain")


async def test_a_zeus_operations_specialist_roles_and_a_guest_operations_author(organise, guild, fake):
    zeus = fake.operation("Night", kind="zeus", author_person_id=1, specialist_roles=[{"name": "Medic", "limit": 2}])
    pressed = await panel_press(organise, guild, 1, zeus["id"], "roles")
    modal = modal_of(pressed)
    assert modal.text.default == "Medic x2"
    submit(modal, text="Command x1\n\n  Medic  \nPilot x0")
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved."
    assert fake.operations[zeus["id"]]["specialist_roles"] == [
        {"name": "Command", "limit": 1, "min": None}, {"name": "Medic", "limit": None, "min": None},
        {"name": "Pilot", "limit": None, "min": None}]
    guest = fake.operation("Theirs", kind="guest", author_person_id=1)
    opened = acting(organise, guild, 1)
    await press(PanelButton(guest["id"]), opened)
    assert "author" in [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]
    pressed = await panel_press(organise, guild, 1, guest["id"], "author")
    modal = modal_of(pressed)
    submit(modal, text=" Cpt. Smith ")
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved." and fake.operations[guest["id"]]["author_name"] == "Cpt. Smith"


async def test_a_zeus_operation_picks_a_map_instead_of_a_preset_and_a_mission(organise, guild, fake):
    """Zeus and training use their base profile's mods and mission; the panel's *Map* adds one from the
    supervisor's Zeus maps list (its one mod and its Zeus mission), the info shows it as its Workshop link, and the
    players get staff's standard preset, the file under its own name, to download in the channel (without one, no
    preset: nothing is made up)."""
    cup = {"id": 5, "name": "CUP Terrains", "workshop_id": "583496184"}
    fake.zeus_maps = [{"id": 1, "name": "Tanoa", "mission": "zeus.Tanoa", "world": "Tanoa", "mod": cup, "mod_id": 5}]
    zeus = fake.operation("Night", kind="zeus", author_person_id=1)
    opened = acting(organise, guild, 1)
    await press(PanelButton(zeus["id"]), opened)
    sections = [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]
    assert "map" in sections and "preset" not in sections and "mission" not in sections
    pressed = await panel_press(organise, guild, 1, zeus["id"], "map")
    assert said(pressed).startswith("Map: none (the base profile's own mission)")
    picker = pressed.replies[-1].kwargs["view"]
    assert [o.label for o in picker.children[0].options] == ["None: the base profile's own mission", "Tanoa"]
    chose = acting(organise, guild, 1)
    await picker._chosen(chose, "Tanoa")
    assert chose.original_edits[-1]["content"] == "Saved."
    assert fake.operations[zeus["id"]]["zeus_map"]["mission"] == "zeus.Tanoa"
    await run(organise)
    channel = guild.get_channel((await row(organise, zeus["id"])).channel_id)
    fields = {f.name: f.value for f in channel.messages[0].embeds[0].fields}
    assert fields["Mapa"] == ("[Tanoa](https://steamcommunity.com/sharedfiles/filedetails/?id=583496184)\n"
                              "-# Zasubskrybuj mapę w Warsztacie Steam.")  # (its Workshop page: players subscribe)
    assert "Modset" not in fields and "preset" not in (await row(organise, zeus["id"])).messages  # (no standard one)
    # staff's standard preset: the file under the name it was uploaded with; the map stays a link
    fake.standard_preset = {"name": "IBC Standard", "mods": [["463939057", "ACE"], ["450814997", "CBA_A3"]],
                            "file": "IBC standard 2026.html"}
    fake.zeus_preset(zeus["id"])
    await run(organise)
    fields = {f.name: f.value for f in channel.messages[0].embeds[0].fields}
    assert fields["Modset"] == "IBC Standard: 2 mody" and fields["Mapa"].startswith("[Tanoa](")
    drawn = await row(organise, zeus["id"])
    preset = channel.get_partial_message(drawn.messages["preset"])._find()
    assert preset.content.endswith("## Modset do Arma 3 Launchera: IBC Standard")
    assert preset.kwargs["files"][0].filename == "IBC standard 2026.html"
    fake.standard_preset = None
    again = await panel_press(organise, guild, 1, zeus["id"], "map")
    assert said(again).startswith("Map: Tanoa")
    none = acting(organise, guild, 1)
    await again.replies[-1].kwargs["view"]._chosen(none, ui.NO_MAP)
    assert fake.operations[zeus["id"]]["zeus_map"] is None
    assert "preset" not in fake.operations[zeus["id"]]["files"]  # (the standard one is gone: none is made)
    internal = fake.operation("Raid", author_person_id=1)
    refused = await panel_press(organise, guild, 1, internal["id"], "map")
    assert said(refused) == "That can't be done now; open the panel again to see what can."


def test_the_join_link_is_one_discord_takes():
    def url(page, status="published"):
        return render.join_url({"status": status, "join": {"page_url": page}})

    assert url("https://example.com/ass/join#op-1/0a") == "https://example.com/ass/join#op-1/0a"
    assert url("http://localhost:8000/join#op-1/0a") is None and url("https://example.com/" + "x" * 500) is None
    assert url("https://example.com/join#op-1/0a", "ended") is None and url(None) is None
    assert render.join_url({"status": "published"}) is None and render.join_url({"status": "published", "join": None}) is None


async def test_the_organisers_start_and_stop_the_server_in_the_window(organise, guild, fake, clock):
    """The supervisor never starts an operation's server: in its window the panel's *Server* starts, restarts and
    stops it (act-as), with players on it asks first; the info shows the state; outside the window there is none."""
    op = fake.operation("Raid", status="published", author_person_id=1,
                        assembly=clock.now + timedelta(hours=2))
    opened = acting(organise, guild, 1)
    await press(PanelButton(op["id"]), opened)
    assert "server" not in [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]  # (not yet)
    early = acting(organise, guild, 1)
    await press(ui.ServerAction(op["id"], "start"), early)  # an old button: the supervisor refuses
    assert said(early) == "The server can be started and stopped only while the operation's window is under way."

    at(clock, fake, clock.now + timedelta(hours=1, minutes=30))  # the window (assembly - 45 min) is under way
    fake.change(op["id"], revision=False, note="")  # (the supervisor's ticker: the window's begin is in the feed)
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    fields = {f.name: f.value for f in channel.messages[0].embeds[0].fields}
    assert fields["Serwer"] == "Event\n⚪ Zatrzymany: uruchamiają go organizatorzy."  # (its server, and its state)
    opened = acting(organise, guild, 1)
    await press(PanelButton(op["id"]), opened)
    assert [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])][0] == "server"  # first
    pressed = await panel_press(organise, guild, 1, op["id"], "server")
    assert said(pressed).startswith("⚪ Stopped: the organisers start it.")
    assert list(controls(pressed.replies[-1].kwargs["view"])) == [f"operation:server:{op['id']}:start"]
    started = acting(organise, guild, 1)
    await press(ui.ServerAction(op["id"], "start"), started)
    assert said(started) == "The server is starting." and fake.operations[op["id"]]["server_running"] is True
    assert ("POST", "/api/operations/{op_id}/server", "1") in fake.acted  # (in Anna's name)
    await run(organise)
    fields = {f.name: f.value for f in channel.messages[0].embeds[0].fields}
    assert fields["Serwer"] == "Event\n🟢 Działa"
    join = channel.messages[0].view.children[0]  # the info's link to the supervisor's join page, while it runs
    assert (join.label, join.url) == ("Dołącz do serwera", f"https://app.test/join#op-{op['id']}/{op['id']:032x}")
    pressed = await panel_press(organise, guild, 1, op["id"], "server")
    assert list(controls(pressed.replies[-1].kwargs["view"])) == [
        f"operation:server:{op['id']}:restart", f"operation:server:{op['id']}:stop"]

    fake.operations[op["id"]]["players"] = 4
    stop = acting(organise, guild, 1)
    await press(ui.ServerAction(op["id"], "stop"), stop)
    assert said(stop) == "4 players are on the server. Stop it anyway?"
    assert fake.operations[op["id"]]["server_running"] is True  # (not yet)
    sure = acting(organise, guild, 1)
    await stop.replies[-1].kwargs["view"]._go(sure)
    assert sure.original_edits[-1]["content"] == "The server is stopped; the operation goes on."
    assert fake.operations[op["id"]]["server_running"] is False
    await run(organise)
    assert list(controls(channel.messages[0].view)) == [f"operation:panel:{op['id']}"]  # (no link any more)
    stranger = acting(organise, guild, 3)
    await press(ui.ServerAction(op["id"], "start"), stranger)
    assert said(stranger) == "You don't have the permission for this."


async def test_the_organisers_test_the_operation_before_its_window(organise, guild, fake, clock):
    """The panel's *Test* once the server profile is built: the server it gets, how to join (only in the private
    answer), Extend, players on, the end; the reasons when no server is free."""
    op = fake.operation("Raid", author_person_id=1, assembly=clock.now + timedelta(days=2))
    opened = acting(organise, guild, 1)
    await press(PanelButton(op["id"]), opened)
    assert "test" not in [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]  # (not built yet)
    fake.operations[op["id"]]["profile_built"] = True
    pressed = await panel_press(organise, guild, 1, op["id"], "test")
    assert said(pressed).startswith("Try the mission and the mods on a server")
    assert list(controls(pressed.replies[-1].kwargs["view"])) == [f"operation:test:{op['id']}:start"]

    fake.busy_servers = {"event": "players", "spare": "window"}
    none = acting(organise, guild, 1)
    await press(ui.TestAction(op["id"], "start"), none)
    assert said(none) == ("No server is free for a test:\n- Event: players are connected\n"
                          "- Spare: an operation is about to begin there")
    fake.busy_servers = {"event": "players"}
    started = acting(organise, guild, 1)
    await press(ui.TestAction(op["id"], "start"), started)
    ends = int((clock.now + timedelta(hours=1)).timestamp())
    assert said(started) == (f"🟡 The test is starting on Spare\nIt ends at <t:{ends}:t> (<t:{ends}:R>).\n"
                             "Event is busy, so the test runs on another server.\n"
                             "Address: `play.test:2402`\nPassword: ``se`cret``")
    assert list(controls(started.replies[-1].kwargs["view"])) == [f"operation:test:{op['id']}:extend"]  # (starting)
    assert ("POST", "/api/operations/{op_id}/test", "1") in fake.acted
    await run(organise)
    stored = await row(organise, op["id"])
    assert "se`cret" not in str(vars(stored)) and "play.test" not in str(vars(stored))  # (the feed has no password)

    fake.operations[op["id"]]["test"]["state"] = "running"
    fake.operations[op["id"]]["players"] = 4
    pressed = await panel_press(organise, guild, 1, op["id"], "test")
    assert said(pressed).startswith("🟢 The test runs on Spare")
    assert list(controls(pressed.replies[-1].kwargs["view"])) == [
        f"operation:test:{op['id']}:{action}" for action in ("restart", "extend", "stop")]
    longer = acting(organise, guild, 1)
    await press(ui.TestAction(op["id"], "extend"), longer)
    assert f"<t:{ends + 3600}:t>" in said(longer)
    stop = acting(organise, guild, 1)
    await press(ui.TestAction(op["id"], "stop"), stop)
    assert said(stop) == "4 players are on the server. Stop it anyway?" and fake.operations[op["id"]]["test"]
    sure = acting(organise, guild, 1)
    await stop.replies[-1].kwargs["view"]._go(sure)
    assert sure.original_edits[-1]["content"] == "The test ended." and fake.operations[op["id"]]["test"] is None
    late = acting(organise, guild, 1)
    await press(ui.TestAction(op["id"], "extend"), late)
    assert said(late) == "No test of this operation runs."
    stranger = acting(organise, guild, 3)
    await press(ui.TestAction(op["id"], "start"), stranger)
    assert said(stranger) == "That no longer exists."  # (a draft is not shown to others)


async def test_the_organisers_hear_at_the_assembly_when_the_server_is_still_stopped(organise, guild, fake, clock):
    """At the assembly the organisers are pinged in the thread with *Start server* if the server is still stopped;
    not when it runs, nor after the start."""
    op = fake.operation("Raid", status="published", author_person_id=1, assembly=clock.now + timedelta(hours=2))
    await run(organise)
    thread = guild.get_thread((await row(organise, op["id"])).thread_id)
    before = len(thread.sent)
    at(clock, fake, op["assembly_at"])
    await organise.scheduler.run_due()
    ping = thread.sent[-1]
    assert len(thread.sent) == before + 1 and ping.content.startswith(
        "Serwer operacji Raid jest wciąż zatrzymany") and "<@1>" in ping.content
    assert list(controls(ping.view)) == [f"operation:server:{op['id']}:start"]

    running = fake.operation("Night", status="published", author_person_id=1, assembly=clock.now + timedelta(hours=2))
    await run(organise)
    fake.operations[running["id"]]["server_running"] = True
    thread = guild.get_thread((await row(organise, running["id"])).thread_id)
    before = len(thread.sent)
    at(clock, fake, running["assembly_at"])
    await organise.scheduler.run_due()
    assert len(thread.sent) == before  # (running: nothing to say)

    late = fake.operation("Late", status="published", author_person_id=1, assembly=clock.now + timedelta(hours=2))
    await run(organise)
    thread = guild.get_thread((await row(organise, late["id"])).thread_id)
    before = len(thread.sent)
    at(clock, fake, late["start_at"] + timedelta(minutes=5))  # (the bot was away at the assembly)
    await organise.scheduler.run_due()
    assert len(thread.sent) == before  # (after the start: no use any more)


async def test_a_zeus_operations_minimum_is_set_in_the_panel(organise, guild, fake, clock):
    """*Minimum to go ahead* (Zeus only): when sign-up closes, how many must come, cancel or tell when short; a
    role's own minimum is typed with the roles (``Medic 1-3``)."""
    zeus = fake.operation("Night", kind="zeus", author_person_id=1)
    opened = acting(organise, guild, 1)
    await press(PanelButton(zeus["id"]), opened)
    assert "minimum" in [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]
    pressed = await panel_press(organise, guild, 1, zeus["id"], "minimum")
    modal = modal_of(pressed)
    submit(modal, date="x", time="18:00", players="4")
    wrong = acting(organise, guild, 1)
    await modal.on_submit(wrong)
    assert said(wrong).startswith("Type the date")  # (the date's own words)
    closes = zeus["assembly_at"].astimezone(organise.settings.tz) - timedelta(hours=2)
    submit(modal, date=f"{closes:%d.%m}", time=f"{closes:%H:%M}", players="4")
    modal.auto._values = ["yes"]
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved."
    op = fake.operations[zeus["id"]]
    assert (op["min_players"], op["auto_cancel"]) == (4, True) and op["signup_closes_at"] == closes.astimezone(UTC)
    roles = await panel_press(organise, guild, 1, zeus["id"], "roles")
    modal = modal_of(roles)
    submit(modal, text="Medic 1-3\nPilot 2+\nCommand x1")
    await modal.on_submit(acting(organise, guild, 1))
    assert fake.operations[zeus["id"]]["specialist_roles"] == [
        {"name": "Medic", "limit": 3, "min": 1}, {"name": "Pilot", "limit": None, "min": 2},
        {"name": "Command", "limit": 1, "min": None}]
    training = fake.operation("Drill", kind="training", author_person_id=1)
    opened = acting(organise, guild, 1)
    await press(PanelButton(training["id"]), opened)
    assert "minimum" not in [c.split(":")[-1] for c in controls(opened.replies[-1].kwargs["view"])]


async def test_a_draft_is_deleted_after_a_confirmation(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    asked = await panel_press(organise, guild, 1, op["id"], "delete")
    confirm = asked.replies[-1].kwargs["view"]
    sure = acting(organise, guild, 1)
    await confirm._delete(sure)
    assert sure.original_edits[-1]["content"] == "Deleted." and op["id"] not in fake.operations


# ---------------------------------------------------------------- the ORBAT


async def test_the_orbat_is_pasted_saved_as_a_template_and_taken_from_it(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    pressed = await panel_press(organise, guild, 1, op["id"], "orbat")
    tools = pressed.replies[-1].kwargs["view"]
    assert isinstance(tools, OrbatTools)
    asked = acting(organise, guild, 1)
    await tools._paste(asked)
    modal = modal_of(asked)
    submit(modal, text=ORBAT)
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved: 2 squads: Alpha (3), Bravo (1)."
    naming = acting(organise, guild, 1)
    await tools._save(naming)
    name = modal_of(naming)
    submit(name, text="Platoon")
    kept = acting(organise, guild, 1)
    await name.on_submit(kept)
    assert said(kept) == "Template saved." and fake.templates[0]["name"] == "Platoon"
    other = fake.operation("Heron", author_person_id=1)
    tools = OrbatTools(acting(organise, guild, 1), fake.out(fake.operations[other["id"]], fake.persons["1"]))
    listed = acting(organise, guild, 1)
    await tools._template(listed)
    select = listed.replies[-1].kwargs["view"].children[0]
    select._values = [str(fake.templates[0]["id"])]
    taken = acting(organise, guild, 1)
    await select.callback(taken)
    assert said(taken) == "Saved: 2 squads: Alpha (3), Bravo (1)."
    assert len(fake.slots(fake.operations[other["id"]])) == 4


async def test_a_bad_orbat_lists_its_problems(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    tools = OrbatTools(acting(organise, guild, 1), fake.out(fake.operations[op["id"]], fake.persons["1"]))
    asked = acting(organise, guild, 1)
    await tools._paste(asked)
    modal = modal_of(asked)
    submit(modal, text="Lead\n# Alpha\nRifleman [Medic]")
    saved = acting(organise, guild, 1)
    try:  # (as Discord runs a modal: its error handler on a refusal)
        await modal.on_submit(saved)
    except Exception as exc:  # noqa: BLE001
        await on_modal_error(modal, saved, exc)
    assert said(saved).startswith("The ORBAT has problems:\n- Line 1: a slot before the first squad")


async def test_an_organiser_assigns_a_member_to_a_slot(organise, guild, fake):
    op = fake.operation("Ibis", status="published", opord=OPORD, author_person_id=1)
    fake.set_orbat(op["id"], ORBAT)
    lead = fake.slots(fake.operations[op["id"]])[0]["id"]
    tools = SlotTools(acting(organise, guild, 1), fake.out(fake.operations[op["id"]], fake.persons["1"]))
    tools.slot_id = lead
    done = acting(organise, guild, 1)
    await tools._act(done, "assign", guild.members[3])
    assert said(done) == "Saved."
    slot = fake.slot(fake.operations[op["id"]], lead)
    assert (slot["holder"], slot["locked"]) == (fake.persons["3"]["id"], True)
    fake.set_orbat(op["id"], "# HQ {hq}\n" + ORBAT.replace("# Alpha", "# Alpha < HQ"))
    tools = SlotTools(acting(organise, guild, 1), fake.out(fake.operations[op["id"]], fake.persons["1"]))
    assert "HQ" not in [option.label for option in tools.children[0].options]  # (a squad without slots: nothing to pick)


async def test_an_organiser_types_who_comes_for_another_group(organise, guild, fake):
    fake.groups = [{"id": 7, "acronym": "3RD", "name": "3rd Rangers"}]
    op = fake.operation("Ibis", kind="guest", host_group_id=7, how_to_join="ts3", status="published", opord=OPORD, author_person_id=1)
    fake.set_orbat(op["id"], "# Alpha\nLead\n# Bravo @3RD\nSL\nRifleman x2\n")
    bravo = fake.operations[op["id"]]["squads"][1]
    tools = SlotTools(acting(organise, guild, 1), fake.out(fake.operations[op["id"]], fake.persons["1"]))
    assert [(o.label, o.description) for o in tools.children[0].options] == [("Alpha", None), ("Bravo", "3RD")]
    await tools._squad(acting(organise, guild, 1), bravo["id"])
    assert [c.label for c in tools.children[2:]] == ["Paste names"]
    asked = acting(organise, guild, 1)
    await tools._names(asked, bravo["id"])
    modal, saved = modal_of(asked), acting(organise, guild, 1)
    submit(modal, text="Kowalski\n\nNowak\n")
    await modal.on_submit(saved)
    assert said(saved) == "Saved." and [s["guest_name"] for s in bravo["slots"]] == ["Kowalski", "Nowak", ""]
    await tools._slot(acting(organise, guild, 1), bravo["slots"][1]["id"])
    assert [c.label for c in tools.children[2:]] == ["Name", "Paste names"]  # (nothing to lock or assign)
    asked = acting(organise, guild, 1)
    await tools._name(asked, bravo["slots"][1]["id"])
    modal = modal_of(asked)
    assert modal.text.default == "Nowak"  # (as the paste left it)
    submit(modal, text="")
    await modal.on_submit(acting(organise, guild, 1))
    assert [s["guest_name"] for s in bravo["slots"]] == ["Kowalski", "", ""]
    asked, saved = acting(organise, guild, 1), acting(organise, guild, 1)
    await tools._names(asked, bravo["id"])
    modal = modal_of(asked)
    submit(modal, text="a\nb\nc\nd")
    try:
        await modal.on_submit(saved)
    except Exception as exc:  # noqa: BLE001
        await on_modal_error(modal, saved, exc)
    assert said(saved) == "4 names for 3 slots: write the squad's slots in the ORBAT first."


# ---------------------------------------------------------------- files and the list


async def test_files_are_uploaded_in_the_operations_channel(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    fake.server_missions = ["ibis.Altis.pbo"]
    await run(organise)
    channel_id = (await row(organise, op["id"])).channel_id
    cog = OperationCog(organise)
    preset = '<tr data-type="ModContainer"></tr>' * 2
    uploaded = acting(organise, guild, 1, channel_id)
    await invoke(cog.preset, cog, uploaded, file=FakeAttachment("ibis.html", preset.encode()))
    assert said(uploaded) == "Preset saved: 2 mods.\nIt reaches the server once the operation is approved."
    image = acting(organise, guild, 1, channel_id)
    await invoke(cog.image, cog, image, file=FakeAttachment("map.png", b"png"), slot="map")
    assert said(image) == "Saved." and "map" in fake.operations[op["id"]]["files"]
    picked = acting(organise, guild, 1, channel_id)
    await invoke(cog.mission, cog, picked, on_server="ibis.Altis.pbo")
    assert said(picked).startswith("Mission set: ibis.Altis.pbo")
    elsewhere = acting(organise, guild, 1, 12345)
    await invoke(cog.preset, cog, elsewhere, file=FakeAttachment("ibis.html", preset.encode()))
    assert said(elsewhere) == "Use this in an operation's channel or its thread."


DLC_PRESET = b'<tr data-type="ModContainer"></tr><tr data-type="DlcContainer"></tr>'


async def test_a_preset_without_the_dlc(organise, guild, fake):
    """A modset with a Creator DLC may have a second preset: asked for, uploaded and drawn next to the first."""
    op = fake.operation("Ibis", author_person_id=1)
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    cog = OperationCog(organise)
    none = acting(organise, guild, 1, channel.id)
    await invoke(cog.preset, cog, none, file=FakeAttachment("c.html", b"x"), players="preset_compat")
    assert said(none) == "The operation's preset has no Creator DLC, so it needs no preset without the DLC."
    assert "compat" not in ui.panel_sections(fake.out(fake.operations[op["id"]], fake.persons["1"]))
    first = acting(organise, guild, 1, channel.id)
    await invoke(cog.preset, cog, first, file=FakeAttachment("ibis.html", DLC_PRESET))
    assert said(first).endswith("⚠ The preset needs S.O.G. Prairie Fire: add a preset without the DLC for players who "
                                "don't own it (not required).")
    out = fake.out(fake.operations[op["id"]], fake.persons["1"])
    out["my"]["actions"] = [a for a in out["my"]["actions"] if a not in ("preset", "mission")]  # (frozen)
    assert "compat" in ui.panel_sections(out)

    modal = modal_of(await panel_press(organise, guild, 1, op["id"], "compat"))
    modal.file._values = [FakeAttachment("ibis.html", b'<tr data-type="ModContainer"></tr>' * 2)]
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Preset saved: 2 mods."  # (nothing waits for an approval: it never reaches the server)
    await run(organise)
    message = channel.get_partial_message((await row(organise, op["id"])).messages["preset"])._find()
    assert message.text.endswith("\nZ DLC: ibis.html\nBez DLC: compat-ibis.html")
    files = message.edits[-1]["attachments"] if message.edits else message.kwargs["files"]
    assert [f.filename for f in files] == ["ibis.html", "compat-ibis.html"]


async def test_the_panel_takes_the_preset_and_the_mission_as_files(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    fake.server_missions = ["big.Altis.pbo"]
    pressed = await panel_press(organise, guild, 1, op["id"], "preset")
    modal = modal_of(pressed)
    modal.file._values = [FakeAttachment("ibis.html", b'<tr data-type="ModContainer"></tr>' * 3)]
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Preset saved: 3 mods.\nIt reaches the server once the operation is approved."
    assert fake.operations[op["id"]]["files"]["preset"]["staged"]
    wrong = acting(organise, guild, 1)
    modal.file._values = [FakeAttachment("ibis.txt", b"mods")]
    await modal.on_submit(wrong)
    assert said(wrong) == "Send the .html preset exported from the Arma 3 Launcher."

    pressed = await panel_press(organise, guild, 1, op["id"], "mission")
    modal = modal_of(pressed)
    empty = acting(organise, guild, 1)
    await modal.on_submit(empty)
    assert said(empty) == "Attach the mission's .pbo, or pick a mission already on the server."
    modal.file._values = [FakeAttachment("ibis.Altis.pbo", b"pbo")]
    uploaded = acting(organise, guild, 1)
    await modal.on_submit(uploaded)
    assert said(uploaded).startswith("Mission set: ibis.Altis.pbo")
    modal.file._values, modal.on_server._value = [], " big.Altis.pbo "
    picked = acting(organise, guild, 1)
    await modal.on_submit(picked)
    assert said(picked).startswith("Mission set: big.Altis.pbo")
    assert fake.operations[op["id"]]["mission"]["name"] == "big.Altis.pbo"


async def test_the_preset_and_mission_buttons_follow_the_supervisors_actions(organise, guild, fake):
    op = fake.operation("Ibis", author_person_id=1)
    out = fake.out(fake.operations[op["id"]], fake.persons["1"])
    out["my"]["actions"] = [a for a in out["my"]["actions"] if a not in ("preset", "mission")]  # (frozen)
    assert {"preset", "mission"}.isdisjoint(ui.panel_sections(out))
    assert "images" in ui.panel_sections(out)  # (the images are files too: also in the quiet period)


@pytest.mark.parametrize("kind", ["zeus", "training", "internal"])
async def test_the_panel_takes_the_banner_and_the_map_image(organise, guild, fake, kind):
    op = fake.operation("Night", kind=kind, author_person_id=1)
    assert "images" in ui.panel_sections(fake.out(fake.operations[op["id"]], fake.persons["1"]))
    modal = modal_of(await panel_press(organise, guild, 1, op["id"], "images"))
    empty = acting(organise, guild, 1)
    await modal.on_submit(empty)
    assert said(empty) == "Attach a banner or a map image."
    modal.fields["banner"]._values = [FakeAttachment("banner.png", b"png")]
    modal.fields["map"]._values = [FakeAttachment("map.jpg", b"jpg")]
    saved = acting(organise, guild, 1)
    await modal.on_submit(saved)
    assert said(saved) == "Saved." and {"banner", "map"} <= set(fake.operations[op["id"]]["files"])
    again = modal_of(await panel_press(organise, guild, 1, op["id"], "images"))
    assert again.children[0].description == "There is one: a new file replaces it."


async def test_operations_lists_the_coming_ones_with_the_members_place(organise, guild, fake, clock):
    op = fake.operation("Ibis", status="published", opord=OPORD)
    fake.set_orbat(op["id"], ORBAT)
    fake.sign(op["id"], 1, slot_id=fake.slots(fake.operations[op["id"]])[0]["id"])
    fake.operation("Far", status="published", opord=OPORD, assembly=clock.now + timedelta(days=60))
    await run(organise)
    cog = OperationCog(organise)
    asked = acting(organise, guild, 1)
    await invoke(cog.operations, cog, asked)
    listing = asked.replies[-1].embeds[0].description
    assert "**Ibis**" in listing and "__your slot: Lead__" in listing and "Far" not in listing
