"""Sign-ups, offers, reminders and the moderation thread (docs/PLAN-front-end.md, *Done when*, phase 4), on the
Discord fakes and the fake supervisor: members press buttons on Discord (act-as), others act in the app (the fake's
``sign`` / ``set_orbat`` / ``request``), and the bot draws, delivers and pings."""

from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import MODERATOR, STAFF
from fakes import FakeInteraction, FakeMember, FakeRole, invoke
from test_channel import at, row, run, stack, texts  # noqa: F401  (stack: the fixture)

from app.approval.moderation import Moderation
from app.approval.ui import ApprovalAction, RejectModal
from app.notices.deliver import Delivery
from app.notices.service import Notices
from app.roster.service import Roster
from app.signup.cog import SlotCog
from app.signup.offers import Offers
from app.signup.ui import OfferAction, RoleList, SignupAction, SquadList

SIGNUP, APPROVE, PUBLISH = "operations.signup", "operations.approve", "operations.publish"
ORBAT = "# Alpha\nLead\nRifleman x2\n# Bravo\nMedic"
OPORD = {"situation": "S", "mission": "M"}


@pytest.fixture
async def front(stack, guild, fake):  # noqa: F811
    """The channels and the feed, plus the roster (act-as), the notices worker, offers and the moderation thread.
    Anna (1), Bob (2) and Cid (3) may sign up; Mod (4) approves."""
    s = stack
    s.roster = Roster(s.supervisor, s.scheduler, lambda: None, lambda: None, lambda _id: None)
    s.notices = Notices(s.db, s.supervisor, s.scheduler.clock)
    s.offers = Offers(s, lambda: guild, guild.messageable)
    s.moderation = Moderation(s, lambda: guild)
    Delivery(s, lambda: guild).install(s.notices, s.offers, s.moderation)
    s.channels.watchers += [s.offers, s.moderation]
    fake.persons["1"]["permissions"] = [SIGNUP]
    fake.person(2, "bob", permissions=[SIGNUP])
    fake.person(3, "cid", permissions=[SIGNUP])
    fake.person(4, "mod", permissions=[SIGNUP, APPROVE])
    for discord_id, name in ((1, "anna"), (2, "bob"), (3, "cid"), (4, "mod")):
        guild.members[discord_id] = FakeMember(discord_id, name)
    guild.members[4].roles = [FakeRole(MODERATOR, "Moderator")]
    yield s


def acting(front, guild, discord_id: int, channel_id: int | None = None) -> FakeInteraction:
    interaction = FakeInteraction(front, guild.members[discord_id], guild=guild)
    interaction.channel_id = channel_id
    return interaction


async def press(item, interaction) -> None:
    """A persistent button or list as discord.py runs it: the callback only (what it raises is logged, never passed
    to ``View.on_error``), so a refusal must be answered by the callback itself (``discord_util.answers``)."""
    await item.callback(interaction)


def said(interaction) -> str:
    return interaction.replies[-1].content if interaction.replies else interaction.response.edited[-1]["content"]


def published(fake, title: str = "Ibis", orbat: str = ORBAT, **fields):
    op = fake.operation(title, status="published", opord=OPORD, **fields)
    if orbat:
        fake.set_orbat(op["id"], orbat)
    return fake.operations[op["id"]]


def slots(fake, op) -> dict[str, int]:
    """Slot ids by "Squad/Name n" (n counts repeats from 1)."""
    found, seen = {}, {}
    for squad in fake.operations[op["id"]]["squads"]:
        for slot in squad["slots"]:
            name = f"{squad['name']}/{slot['name']}"
            seen[name] = seen.get(name, 0) + 1
            found[name if seen[name] == 1 else f"{name} {seen[name]}"] = slot["id"]
    return found


def controls(view) -> dict[str, object]:
    """A view's buttons and lists by custom id (a persistent one's are DynamicItems around them)."""
    return {item.custom_id: item for item in (getattr(child, "item", child) for child in view.children)}


async def channel_of(front, guild, op):
    return guild.get_channel((await row(front, op["id"])).channel_id)


# ---------------------------------------------------------------- the ORBAT and its buttons


async def test_a_draft_shows_its_orbat_without_buttons(front, guild, fake):
    op = fake.operation("Ibis")
    fake.set_orbat(op["id"], ORBAT)
    await run(front)
    channel = await channel_of(front, guild, op)
    orbat = channel.get_partial_message((await row(front, op["id"])).messages["orbat:0"])._find()
    assert "Zapisy po publikacji" in orbat.text and "`1.` Lead — *wolny*" in orbat.text
    assert orbat.view is None


async def test_a_headquarters_without_slots_is_left_out_of_the_list(front, guild, fake):
    """The supervisor's diagram may have a squad that only holds others (``< Parent``); Discord lists slots only."""
    op = fake.operation("Ibis")
    fake.set_orbat(op["id"], "# TF Aegis {hq bn}\n# Alpha < TF Aegis {inf sqd}\nLead\n")
    assert [(s["name"], s["parent"] is not None, s["unit_type"]) for s in fake.operations[op["id"]]["squads"]] == [
        ("TF Aegis", False, "hq"), ("Alpha", True, "inf")]
    await run(front)
    channel = await channel_of(front, guild, op)
    orbat = channel.get_partial_message((await row(front, op["id"])).messages["orbat:0"])._find()
    assert "**Alpha**" in orbat.text and "TF Aegis" not in orbat.text


async def test_squads_other_groups_fill_show_as_one_line(front, guild, fake):
    """An external (or hosted) operation's ORBAT may give squads to other groups (``# Name @ACR``): they sign up on
    their own, so the message names them in one line, each group with its squads, never their slots or the names
    typed into them; the header counts our slots only, and the lists don't offer them."""
    fake.groups = [{"id": 7, "acronym": "3RD", "name": "3rd Rangers"}, {"id": 8, "acronym": "M*F", "name": "MFO"}]
    op = published(fake, kind="guest", host_group_id=7, how_to_join="ts3",
                   orbat="# Ours\nLead\n# Theirs < Ours @3rd\nSL\nRifleman x2\n# Mortars @M*F\nGunner\n"
                         "# Platoon HQ @3RD\n")
    assert [s["name"] for s in fake.operations[op["id"]]["squads"]] == ["Ours", "Theirs", "Mortars", "Platoon HQ"]
    fake.operations[op["id"]]["squads"][1]["slots"][1]["guest_name"] = "Jan Kowalski"
    await run(front)
    channel = await channel_of(front, guild, op)
    board = "\n".join(texts(channel))
    assert "**Ours**\n`1.` Lead — *wolny*\n\n-# Inne grupy: 3RD (Theirs, Platoon HQ) · M\\*F (Mortars)" in board
    assert "SL" not in board and "Gunner" not in board and "Kowalski" not in board and "**Theirs**" not in board
    assert "Zajęte sloty: **0/1**" in board and "inne grupy" not in board
    squads = controls(channel.messages[-2].view)[f"squad:{op['id']}:0"]
    assert [o.label for o in squads.options] == ["Ours"]
    taken = acting(front, guild, 3, channel.id)
    cog = SlotCog(front)
    await invoke(cog.take, cog, taken, slot=str(slots(fake, op)["Theirs/SL"]))
    assert said(taken) == "Another group fills that squad in its own sign-up."


async def test_a_sign_up_says_which_dlc_the_member_has_no_role_for(front, guild, fake):
    op = fake.operation("Ibis", status="published")
    fake.set_orbat(op["id"], ORBAT)
    await run(front)
    channel, cog = await channel_of(front, guild, op), SlotCog(front)
    fake.outcome = {"missing_dlc": ["Global Mobilization"], "compat_dlc": ["S.O.G. Prairie Fire"]}
    taken = acting(front, guild, 3, channel.id)
    await invoke(cog.take, cog, taken, slot=str(slots(fake, op)["Alpha/Rifleman"]))
    assert "⚠ This mission needs Creator DLC you have no role for: Global Mobilization." in said(taken)
    assert "You have no role for S.O.G. Prairie Fire: if you don't own it, load the preset without the DLC" in said(taken)


async def test_a_press_and_a_sign_up_in_the_app_both_show_and_a_taken_slot_is_refused(front, guild, fake):
    op = published(fake)
    ids = slots(fake, op)
    await run(front)
    fake.sign(op["id"], 2, slot_id=ids["Alpha/Rifleman"])  # Bob, on Home
    pick = acting(front, guild, 1)
    pick.data = {"values": [str(fake.operations[op["id"]]["squads"][0]["id"])]}
    await press(SquadList(op["id"], 0), pick)
    picker = pick.replies[-1].kwargs["view"]
    await picker._slot(acting(front, guild, 1), ids["Alpha/Lead"])
    confirm = acting(front, guild, 1)
    await picker._confirm(confirm)
    assert confirm.response.edited[-1]["content"] == "You have the slot. See you there!"
    await run(front)
    channel = await channel_of(front, guild, op)
    board = "\n".join(texts(channel))
    assert "`1.` Lead — <@1>" in board and "`2.` Rifleman — <@2>" in board
    assert "Zajęte sloty: **2/4**" in board
    taken = acting(front, guild, 3, channel.id)  # Cid tries Bob's slot
    cog = SlotCog(front)
    await invoke(cog.take, cog, taken, slot=str(ids["Alpha/Rifleman"]))
    assert said(taken) == "Someone was faster: that slot is taken."


async def test_the_buttons_follow_the_sign_up_state(front, guild, fake, clock):
    op = published(fake, signup_opens_at=clock.now + timedelta(hours=2))
    await run(front)
    view = (await channel_of(front, guild, op)).messages[-2].view  # (the last ORBAT message; the thread card last)
    disabled = {custom_id: item.disabled for custom_id, item in controls(view).items()}
    assert disabled[f"signup:{op['id']}:maybe"] is False and disabled[f"signup:{op['id']}:reserve"] is True
    assert disabled[f"squad:{op['id']}:0"] is True
    reserve = acting(front, guild, 1)
    await press(SignupAction(op["id"], "maybe"), reserve)
    assert said(reserve) == "Noted."
    at(clock, fake, op["start_at"] + timedelta(minutes=1))
    await run(front)  # the start: drawn again, everything off
    view = (await channel_of(front, guild, op)).messages[-2].view
    assert all(item.disabled for item in controls(view).values())


async def test_picking_needs_the_supervisors_take_and_says_why_not(front, guild, fake, clock):
    op = published(fake, signup_opens_at=clock.now + timedelta(hours=2))
    await run(front)
    pick = acting(front, guild, 1)
    pick.data = {"values": ["1"]}
    await press(SquadList(op["id"], 0), pick)
    assert said(pick) == "Sign-up isn't open yet."


async def test_a_zeus_operation_counts_coming_and_turns_coming_off_when_full(front, guild, fake):
    op = published(fake, kind="zeus", orbat="", signup_limit=1)
    await run(front)
    coming = acting(front, guild, 1)
    await press(SignupAction(op["id"], "coming"), coming)
    assert said(coming) == "You are coming. See you there!"
    await run(front)
    channel = await channel_of(front, guild, op)
    board = "\n".join(texts(channel))
    assert "**Będę** (1/1)\n<@1>" in board
    view = channel.messages[-2].view
    assert controls(view)[f"signup:{op['id']}:coming"].disabled is True
    late = acting(front, guild, 2)
    await press(SignupAction(op["id"], "coming"), late)
    assert said(late) == "The operation is full."


async def test_a_zeus_operation_is_answered_with_coming_or_maybe_coming(front, guild, fake):
    op = published(fake, kind="zeus", orbat="", signup_limit=1)
    await run(front)
    view = (await channel_of(front, guild, op)).messages[-2].view
    assert [(b.custom_id.split(":")[-1], b.label) for b in controls(view).values()] == \
        [("coming", "Będę"), ("maybe", "Może będę"), ("leave", "Wypisz się")]
    await press(SignupAction(op["id"], "coming"), acting(front, guild, 1))
    maybe = acting(front, guild, 2)
    await press(SignupAction(op["id"], "maybe"), maybe)  # (full or not)
    assert said(maybe) == "Noted."
    await run(front)
    board = "\n".join(texts(await channel_of(front, guild, op)))
    assert "**Będę** (1/1)\n<@1>" in board and "**Może będę** (1)\n<@2>" in board and "Nie będę" not in board
    await press(SignupAction(op["id"], "cant"), acting(front, guild, 2))  # a message of before still has Not coming
    await run(front)
    board = "\n".join(texts(await channel_of(front, guild, op)))
    assert "**Może będę** (0)" in board and "**Nie będę** (1)\n<@2>" in board


async def test_a_zeus_operation_lists_coming_by_specialist_role(front, guild, fake):
    roles = [{"name": "Command", "limit": 1}, {"name": "Medic", "limit": None}]
    op = published(fake, kind="zeus", orbat="", specialist_roles=roles)
    await run(front)
    anna = acting(front, guild, 1)
    anna.data = {"values": ["Command"]}
    await press(RoleList(op["id"]), anna)
    assert said(anna) == "You are coming as Command. See you there!"
    bob = acting(front, guild, 2)
    bob.data = {"values": ["Command"]}
    await press(RoleList(op["id"]), bob)
    assert said(bob) == "That specialist role is full."
    await press(SignupAction(op["id"], "coming"), acting(front, guild, 2))  # (Coming without a role still works)
    await run(front)
    channel = await channel_of(front, guild, op)
    board = "\n".join(texts(channel))
    assert "**Command** (1/1)\n<@1>" in board and "**Medic** (0)\n—" in board and "**Pozostali** (1)\n<@2>" in board
    picker = controls(channel.messages[-2].view)[f"coming:{op['id']}"]
    assert [o.label for o in picker.options] == ["Command", "Medic", "Bez roli specjalisty"]
    assert picker.options[0].description == "Pełna · 1/1"
    medic = acting(front, guild, 2)
    medic.data = {"values": ["Medic"]}
    await press(RoleList(op["id"]), medic)  # coming already: the role changes
    assert [e.get("role") for e in fake.operations[op["id"]]["signups"] if e["person_id"] == 2] == ["Medic"]


async def test_a_zeus_operations_minimum_shows_and_is_told_when_sign_up_closes(front, guild, fake, clock):
    """A Zeus operation's minimum to go ahead (players, a specialist role's ``min``) shows under its list while sign-up
    is open; when it closes short, the organisers are pinged, or with ``auto_cancel`` those coming hear it is
    cancelled and why."""
    closes = clock.now + timedelta(days=1)
    told = published(fake, "Night", kind="zeus", orbat="", min_players=2, signup_closes_at=closes,
                     specialist_roles=[{"name": "Medic", "limit": 2, "min": 1}])
    gone = published(fake, "Short", kind="zeus", orbat="", min_players=2, auto_cancel=True, signup_closes_at=closes)
    await run(front)
    board = "\n".join(texts(await channel_of(front, guild, told)))
    assert "⏳ Do odbycia się operacji brakuje: jeszcze 2 graczy, jeszcze Medic: 1" in board
    assert "**Medic** (0/2, min. 1)" in board and f"zamknięcie <t:{int(closes.timestamp())}:f>" in board
    short = "\n".join(texts(await channel_of(front, guild, gone)))
    assert "(inaczej zostanie odwołana przy zamknięciu zapisów)" in short
    await press(SignupAction(gone["id"], "coming"), acting(front, guild, 2))

    at(clock, fake, closes + timedelta(minutes=1))  # sign-up has closed
    late = acting(front, guild, 3)
    await press(SignupAction(told["id"], "coming"), late)
    assert said(late) == "Sign-up has closed."
    fake.check_requirements()
    await front.notices.run_once()
    thread = guild.get_thread((await row(front, told["id"])).thread_id)
    assert thread.sent[-1].text.startswith("Zapisy na Night zamknęły się bez minimum: brakuje: jeszcze 2 graczy, "
                                           "jeszcze Medic: 1.") and "<@1>" in thread.sent[-1].text
    cancelled = guild.get_thread((await row(front, gone["id"])).thread_id).sent[-1]
    assert cancelled.text.startswith("Short jest odwołana: przy zamknięciu zapisów brakowało: jeszcze 1 gracz.")
    assert "<@2>" in cancelled.text
    await run(front)
    board = "\n".join(texts(await channel_of(front, guild, told)))
    assert "⚠ Zapisy zamknęły się bez minimum (jeszcze 2 graczy, jeszcze Medic: 1); decydują organizatorzy." in board


async def test_the_info_translates_the_kind_and_shows_a_typed_author(front, guild, fake):
    op = published(fake, kind="guest", orbat="", author_person_id=1, author_name="Cpt. Smith", how_to_join="ts3")
    await run(front)
    fields = {f.name: f.value for f in (await channel_of(front, guild, op)).messages[0].embeds[0].fields}
    assert fields["Rodzaj"] == "Zewnętrzna" and fields["Autor"] == "Cpt. Smith"
    from app.channel import render
    assert render.kind_name("zeus", "Zeus night", "pl") == "Zeus night"  # (renamed in the supervisor: as it is)
    assert render.kind_name("training", "Training", "pl") == "Szkolenie"


async def test_an_unknown_refusal_shows_the_supervisors_message(front, guild, fake):
    op = published(fake)
    await run(front)
    fake.persons["3"]["permissions"] = []  # Cid may no longer sign up
    leave = acting(front, guild, 3)
    await press(SignupAction(op["id"], "leave"), leave)
    assert said(leave) == "You don't have the permission for this."


# ---------------------------------------------------------------- offers


async def test_a_slot_freed_while_the_bot_was_down_is_offered_by_dm_when_it_is_back(front, guild, fake, clock):
    op = published(fake)
    ids = slots(fake, op)
    for discord_id, slot in ((1, "Alpha/Lead"), (2, "Alpha/Rifleman"), (3, "Alpha/Rifleman 2")):
        fake.sign(op["id"], discord_id, slot_id=ids[slot])
    fake.sign(op["id"], 4, status="reserve")  # (the app's shortcut: the free Medic doesn't stop it)
    await run(front)
    at(clock, fake, clock.now + timedelta(hours=5))  # (the bot is down a while)
    leave = acting(front, guild, 2)
    await press(SignupAction(op["id"], "leave"), leave)  # freed: offered to Mod, who waits for delivery
    offer = fake.operations[op["id"]]["offers"][0]
    assert offer["expires_at"] is None
    await front.notices.run_once()
    (dm,) = guild.members[4].dms
    assert dm.text.startswith("W Ibis zwolnił się slot dla ciebie: Alpha / Rifleman.")
    assert "Oferta czeka na ciebie do <t:" in dm.text  # the 30 minutes start at delivery
    assert offer["delivered_via"] == "dm" and offer["expires_at"] == clock.now + timedelta(minutes=30)
    take = acting(front, guild, 4)
    await press(OfferAction(op["id"], offer["id"], "take"), take)
    assert said(take) == "You have the slot. See you there!"
    await run(front)
    assert dm.text == "Oferta slotu w Ibis wygasła." and dm.view is None


async def test_closed_dms_get_the_offer_in_the_thread(front, guild, fake):
    op = published(fake)
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Alpha/Lead"])
    fake.sign(op["id"], 2, status="reserve")
    await run(front)
    guild.members[2].dms_closed = True
    fake.free(fake.operations[op["id"]], fake.slot(fake.operations[op["id"]], ids["Alpha/Lead"]))
    await front.notices.run_once()
    thread = guild.get_thread((await row(front, op["id"])).thread_id)
    ping = thread.sent[-1]
    assert "Bierzesz go? <@2>\nOferta czeka na ciebie do <t:" in ping.text and ping.view is not None
    assert fake.operations[op["id"]]["offers"][0]["delivered_via"] == "thread"


async def test_near_the_assembly_the_whole_reserve_list_is_offered_in_the_thread(front, guild, fake, clock):
    op = published(fake, assembly=clock.now + timedelta(minutes=30))
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Alpha/Lead"])
    for discord_id in (2, 3):
        fake.sign(op["id"], discord_id, status="reserve")
    await run(front)
    fake.free(fake.operations[op["id"]], fake.slot(fake.operations[op["id"]], ids["Alpha/Lead"]))
    await front.notices.run_once()
    thread = guild.get_thread((await row(front, op["id"])).thread_id)
    ping = thread.sent[-1]
    assert "<@2> <@3>" in ping.text and [item.label for item in controls(ping.view).values()] == ["Biorę"]
    assert guild.members[2].dms == []


# ---------------------------------------------------------------- reminders and pings


async def test_reminders_ping_the_holders_in_the_channel_and_a_late_one_is_skipped(front, guild, fake, clock):
    op = published(fake, assembly=clock.now + timedelta(days=2))
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Alpha/Lead"])
    await run(front)
    drawn = await row(front, op["id"])
    channel, thread = guild.get_channel(drawn.channel_id), guild.get_thread(drawn.thread_id)
    drawn_ids = set(drawn.messages.values())
    at(clock, fake, op["assembly_at"] - timedelta(minutes=30))  # down through the day's reminder and the hour's
    await run(front)
    reminders = [m.text for m in channel.sent if m.text.startswith("Przypomnienie")]
    assert len(reminders) == 1 and reminders[0].endswith("<@1>")  # in the channel, under the operation
    assert not [m for m in thread.sent if m.text.startswith("Przypomnienie")]
    fake.change(op["id"], title="Ibis II")  # a redraw after it: the bot's messages edited in place, nothing re-posted
    await run(front)
    assert set((await row(front, op["id"])).messages.values()) == drawn_ids


async def test_cancelled_slot_lost_and_activity_notices(front, guild, fake):
    op = published(fake)
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Bravo/Medic"])
    await run(front)
    fake.set_orbat(op["id"], "# Alpha\nLead")  # the Medic is gone: Anna first on the reserve list
    fake.notice("activity", operation_id=op["id"], data={"text": "OP-1 Ibis: @anna took Alpha / Lead"})  # (an older supervisor)
    fake.notice("activity", operation_id=op["id"], data={
        "event": "slot.took", "key": "OP-1", "title": "Ibis", "by": {"name": "anna", "discord_id": "1"},
        "person": {"name": "anna", "discord_id": "1"}, "slot": "Alpha / Lead", "from_slot": None, "from_offer": False,
        "text": "OP-1 Ibis: @anna took Alpha / Lead"})
    fake.notice("cancelled", operation_id=op["id"], persons=[1], data={"title": "Ibis", "reason": "Rain"})
    await run(front)
    await front.notices.run_once()
    channel_row = await row(front, op["id"])
    thread = guild.get_thread(channel_row.thread_id)
    pings = [m.text for m in thread.sent]
    assert "Twój slot w Ibis zniknął z ORBAT-u; jesteś pierwszy na liście rezerwowej. <@1>" in pings
    assert "Ibis została odwołana. Powód: Rain <@1>" in pings
    staff = front.staff.drain()  # (each line starts with the time it happened)
    assert [s.partition(" ")[2] for s in staff] == [
        "OP-1 Ibis: @anna took Alpha / Lead", f"<@1> zajmuje Alpha / Lead w **Ibis** (<#{channel_row.channel_id}>)."]


async def test_a_moved_notice_pings_those_taking_part_and_goes_by_dm_without_a_channel(front, guild, fake):
    op = published(fake)
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Bravo/Medic"])
    await run(front)
    data = {"key": "OP-1", "title": "Ibis", "reason": "Server down", "assembly_at": "2026-11-21T18:30:00+00:00",
            "start_at": "2026-11-21T19:00:00+00:00", "duration_minutes": 150}
    fake.notice("moved", operation_id=op["id"], persons=[1], data=data)
    await front.notices.run_once()
    thread = guild.get_thread((await row(front, op["id"])).thread_id)
    assert thread.sent[-1].text == ("Ibis ma nowe godziny: zbiórka <t:1795285800:f>, start <t:1795287600:f>, czas "
                                    "trwania 2 h 30 min. Powód: Server down <@1>")
    channel = guild.get_channel((await row(front, op["id"])).channel_id)  # the channel deleted by hand: a DM
    await channel.delete()
    await front.channels.channel_deleted(channel.id)
    fake.notice("moved", operation_id=op["id"], persons=[1], data=data | {"reason": None})
    await front.notices.run_once()
    dm = guild.members[1].dms[-1].text
    assert dm.startswith("Ibis ma nowe godziny:") and "Powód" not in dm


async def test_a_new_kind_redraws_the_channel_and_tells_each_member_where_they_are(front, guild, fake):
    """Staff change a published operation's kind (the supervisor's override): the ORBAT pages give way to the Coming
    list and back, with no message of the old shape left, and each place hears its own ping."""
    op = published(fake)
    ids = slots(fake, op)
    fake.sign(op["id"], 1, slot_id=ids["Alpha/Lead"])
    fake.sign(op["id"], 2, status="reserve")
    await run(front)
    channel = await channel_of(front, guild, op)
    assert any("**Alpha**" in text for text in texts(channel))

    fake.change_kind(op["id"], "zeus", signup_limit=1)
    await run(front)
    await front.notices.run_once()
    channel = await channel_of(front, guild, op)
    board = "\n".join(texts(channel))
    assert "**Będę** (1/1)\n<@1>" in board and "**Może będę** (1)\n<@2>" in board
    assert "**Alpha**" not in board and board.count("**Będę**") == 1
    thread = guild.get_thread((await row(front, op["id"])).thread_id)
    pings = [m.text for m in thread.sent]
    assert "Ibis ma nowy rodzaj: Zeus. Jesteś na liście „Będę”. Powód: It grew <@1>" in pings
    assert "Ibis ma nowy rodzaj: Zeus. Lista „Będę” jest pełna: jesteś na liście „Może będę”. Powód: It grew <@2>" in pings
    staff = [s.partition(" ")[2] for s in front.staff.drain()]
    assert f"<@1> zmienia rodzaj **Ibis** (<#{channel.id}>): Wewnętrzna → Zeus. Zapisy: 1 osoba teraz w „Będę”, " \
           "1 osoba w „Może będę” (ponad limit). ORBAT (4 sloty) został usunięty. Powód: It grew" in staff

    fake.change_kind(op["id"], "internal", reason="")
    fake.set_orbat(op["id"], ORBAT)
    await run(front)
    await front.notices.run_once()
    board = "\n".join(texts(channel))
    assert "**Alpha**" in board and "**Będę**" not in board
    assert thread.sent[-1].text == "Ibis ma nowy rodzaj: Wewnętrzna, z ORBAT-em. Jesteś na liście rezerwowej: zajmij " \
                                   "wolny slot na kanale. <@1>"


async def test_a_cancelled_operations_ping_reaches_its_archived_thread(front, guild, fake):
    op = published(fake)
    await run(front)
    fake.change(op["id"], status="cancelled", cancel_reason="Rain")
    await run(front)
    thread = guild.get_thread((await row(front, op["id"])).thread_id) or guild.threads[(await row(front, op["id"])).thread_id]
    assert thread.archived
    fake.notice("cancelled", operation_id=op["id"], persons=[1], data={"title": "Ibis", "reason": "Rain"})
    await front.notices.run_once()
    assert thread.sent[-1].text.endswith("<@1>") and thread.archived and thread.locked


# ---------------------------------------------------------------- the moderation thread


async def moderation_thread(front, guild):
    return await front.threads.get(guild, guild.get_channel(STAFF), "moderation")


async def test_a_request_is_approved_on_discord_and_the_channel_turns_public(front, guild, fake):
    op = fake.operation("Ibis", opord=OPORD, author_person_id=1)
    await run(front)
    fake.operations[op["id"]]["status"] = "pending"
    request = fake.request(op["id"], by="anna")
    fake.change(op["id"], revision=False, status="pending")
    await run(front)
    await front.notices.run_once()
    thread = await moderation_thread(front, guild)
    (message,) = thread.sent
    assert message.embeds[0].title == "Opublikować operację: Ibis"
    assert list(controls(message.view)) == [f"approval:{request['id']}:approve", f"approval:{request['id']}:reject"]
    approve = acting(front, guild, 4)
    await press(ApprovalAction(request["id"], "approve"), approve)
    assert said(approve) == "Approved."
    await run(front)
    await front.notices.run_once()
    assert fake.operations[op["id"]]["status"] == "published"
    drawn = await row(front, op["id"])
    assert drawn.thread_id and drawn.announcement_id  # public: the thread made, the announcement out
    decision = next(f for f in message.embeds[0].fields if f.name == "Decyzja")
    assert decision.value == "Zatwierdzone przez mod" and message.view is None
    pinged = guild.get_thread(drawn.thread_id).sent[-1].text
    assert pinged.startswith("Zatwierdzono: Opublikować operację – Ibis.") and pinged.endswith("<@1>")


async def test_a_moderator_rejects_with_a_reason_and_nobody_decides_their_own(front, guild, fake):
    op = fake.operation("Ibis", opord=OPORD, status="pending", author_person_id=1)
    request = fake.request(op["id"], by="mod")
    await run(front)
    await front.notices.run_once()
    own = acting(front, guild, 4)
    await press(ApprovalAction(request["id"], "approve"), own)
    assert said(own) == "Nobody decides their own request."
    fake.persons["2"]["permissions"].append(APPROVE)
    asked = acting(front, guild, 2)
    await press(ApprovalAction(request["id"], "reject"), asked)
    modal = asked.response.modals[0]
    assert isinstance(modal, RejectModal)
    modal.reason._value = "No mission yet"
    submitted = acting(front, guild, 2)
    await modal.on_submit(submitted)
    assert said(submitted) == "Rejected."
    await run(front)
    assert fake.operations[op["id"]]["status"] == "draft"
    message = (await moderation_thread(front, guild)).sent[0]
    decision = next(f for f in message.embeds[0].fields if f.name == "Decyzja")
    assert decision.value == "Odrzucone przez bob: No mission yet"


async def test_a_withdrawn_request_loses_its_buttons(front, guild, fake):
    op = fake.operation("Ibis", opord=OPORD, status="pending")
    request = fake.request(op["id"])
    await run(front)
    await front.notices.run_once()
    request["state"] = "withdrawn"
    fake.change(op["id"], revision=False, status="draft")
    await run(front)
    message = (await moderation_thread(front, guild)).sent[0]
    assert message.view is None
    assert next(f for f in message.embeds[0].fields if f.name == "Decyzja").value == "Wycofane"


async def test_a_stale_pending_draft_is_reminded_and_its_request_posted_again(front, guild, fake, clock):
    op = fake.operation("Ibis", opord=OPORD, status="pending", author_person_id=1)
    fake.request(op["id"])
    await run(front)
    await front.notices.run_once()
    fake.notice("stale_draft", operation_id=op["id"], persons=[1], data={
        "title": "Ibis", "stage": "reminder", "status": "pending",
        "deleted_at": (clock.now + timedelta(hours=24)).isoformat()})
    await front.notices.run_once()
    assert guild.members[1].dms[-1].text.startswith("Ibis wciąż nie jest opublikowana")  # a draft: by DM
    thread = await moderation_thread(front, guild)
    assert len(thread.sent) == 2 and thread.sent[0].view is None and thread.sent[1].view is not None
    assert any(note.startswith("Wciąż nieopublikowana: Ibis") for note in front.staff.drain())
