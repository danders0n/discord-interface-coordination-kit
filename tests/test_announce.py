"""Announcements in an operation's channel (the supervisor's docs/PLAN-announcements.md, *The Discord side*): the fake's
route, the panel's *Announce* and ``/operation announce`` with their modal and private preview, the ``announcement``
notice posted in the channel, and the staff-log lines with the author's DM when it was not posted."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import timedelta

import pytest
from conftest import ANNOUNCEMENT
from fakes import invoke
from test_channel import at, row, run, stack  # noqa: F401  (stack: a fixture)
from test_organise import modal_of, organise, panel_press, submit  # noqa: F401  (organise: a fixture)
from test_signup import ORBAT, OPORD, acting, controls, front, press, published, said  # noqa: F401

from app.notices.activity import describe
from app.operations import ui
from app.operations.announce import AnnounceModal, Preview
from app.operations.cog import OperationCog
from app.supervisor_client import SupervisorError

MANAGE = "operations.manage"


def announcements(fake, op_id: int) -> list[dict]:
    return [n for n in fake.notices if n["kind"] == "announcement" and n["operation_id"] == op_id]


def lines(fake, event: str) -> list[dict]:
    return [n["data"] for n in fake.notices if n["kind"] == "activity" and n["data"]["event"] == event]


def holding(fake, op, *discord_ids: int) -> None:
    """Members in the ORBAT's first slots, in order."""
    for discord_id, slot in zip(discord_ids, fake.slots(fake.operations[op["id"]])):
        fake.sign(op["id"], discord_id, slot_id=slot["id"])


async def preview_of(organise, guild, op_id: int, text: str, audience: str = "none", who: int = 1) -> Preview:
    """The panel's *Announce*, typed and submitted: the private preview."""
    pressed = await panel_press(organise, guild, who, op_id, "announce")
    modal = modal_of(pressed)
    assert isinstance(modal, AnnounceModal)
    submit(modal, text=text)
    modal.audience._values = [audience]  # (what Discord sends for the select)
    typed = acting(organise, guild, who)
    await modal.on_submit(typed)
    preview = typed.replies[-1].kwargs["view"]
    preview.shown = said(typed)
    return preview


async def send(organise, guild, preview: Preview, who: int = 1):
    pressed = acting(organise, guild, who)
    await preview.children[0].callback(pressed)
    return pressed


# ---------------------------------------------------------------- the fake supervisor's route


async def test_the_route_checks_like_the_supervisor(organise, fake, clock):
    op = published(fake)
    holding(fake, op, 2, 3)
    client = organise.supervisor
    with pytest.raises(SupervisorError) as caught:
        await client.announce(2, op["id"], "Hi", "attending")  # (Bob holds a slot, organises nothing)
    assert caught.value.code == "not_allowed"
    with pytest.raises(SupervisorError) as caught:
        await client.announce(1, op["id"], "Hi", "roles")
    assert caught.value.code == "announce_roles"
    sent = await client.announce(1, op["id"], "**Assembly** moved to 19:30", "attending")
    assert sent["mentions"] == 2 and sent["audience"] == "attending"
    (notice,) = announcements(fake, op["id"])
    assert notice["persons"] == ["2", "3"] and notice["data"]["by"] == {"name": "anna", "discord_id": "1"}
    assert notice["data"]["text"] == "**Assembly** moved to 19:30"
    (line,) = lines(fake, "operation.announced")
    assert (line["audience"], line["count"]) == ("attending", 2)
    with pytest.raises(SupervisorError) as caught:  # mentions wait for the cooldown
        await client.announce(1, op["id"], "Again", "reserve")
    assert caught.value.code == "announce_too_soon" and caught.value.body["params"]["minutes"] == 10
    assert caught.value.body["until"]
    assert (await client.announce(1, op["id"], "No pings", "none"))["mentions"] == 0  # one without never waits
    at(clock, fake, clock.now + timedelta(minutes=11))
    assert (await client.announce(1, op["id"], "Again", "reserve"))["mentions"] == 2
    fake.persons["2"]["permissions"].append(MANAGE)  # staff: any operation, and the roles (mentions too: they wait)
    at(clock, fake, clock.now + timedelta(minutes=11))
    assert (await client.announce(2, op["id"], "Staff", "roles"))["mentions"] == 0
    draft = fake.operation("Draft")
    with pytest.raises(SupervisorError) as caught:
        await client.announce(1, draft["id"], "Too early")
    assert caught.value.code == "announce_not_published"


async def test_announce_is_in_my_actions_while_the_state_takes_one(organise, fake, clock):
    op = published(fake)
    mine = fake.out(fake.operations[op["id"]], fake.persons["1"])["my"]
    assert "announce" in mine["actions"] and "announce_roles" not in mine["actions"] and mine["refused"] == {}
    draft = fake.operation("Draft")
    mine = fake.out(fake.operations[draft["id"]], fake.persons["1"])["my"]
    assert "announce" not in mine["actions"] and mine["refused"]["announce"]["code"] == "announce_not_published"
    fake.change(op["id"], revision=False, status="ended", ended_at=clock.now)
    assert ui.panel_sections(fake.out(fake.operations[op["id"]], fake.persons["1"])) == ["announce", "copy"]
    at(clock, fake, clock.now + timedelta(days=8))
    mine = fake.out(fake.operations[op["id"]], fake.persons["1"])["my"]
    assert "announce" not in mine["actions"] and mine["refused"]["announce"]["code"] == "announce_too_late"


# ---------------------------------------------------------------- the panel, the modal and the preview


async def test_the_panel_announces_with_a_preview(organise, guild, fake):
    op = published(fake)
    holding(fake, op, 2, 3)
    opened = acting(organise, guild, 1)
    await press(ui.PanelButton(op["id"]), opened)
    sections = [custom_id.split(":")[-1] for custom_id in controls(opened.replies[-1].kwargs["view"])]
    assert sections[0] == "announce"
    pressed = await panel_press(organise, guild, 1, op["id"], "announce")
    options = [(o.value, o.label) for o in modal_of(pressed).audience.options]
    assert options == [("none", "Nobody"), ("attending", "The slot holders"),
                       ("reserve", "The slot holders and the reserve list")]  # (no roles without Manage operations)
    preview = await preview_of(organise, guild, op["id"], "  **Assembly** moved to 19:30\n", "attending")
    assert preview.shown == ("-# Preview: the operation's channel will show this.\n📢 **Ogłoszenie** od <@1>\n\n"
                             "**Assembly** moved to 19:30\n\n-# It mentions the slot holders.")
    assert announcements(fake, op["id"]) == []  # (nothing is sent before Send)
    sent = await send(organise, guild, preview)
    assert sent.original_edits[-1]["content"] == "Sent: it appears in the operation's channel in a moment."
    (notice,) = announcements(fake, op["id"])
    assert (notice["data"]["audience"], notice["persons"]) == ("attending", ["2", "3"])


async def test_cancel_sends_nothing(organise, guild, fake):
    op = published(fake)
    preview = await preview_of(organise, guild, op["id"], "Hello")
    cancelled = acting(organise, guild, 1)
    await preview.children[1].callback(cancelled)
    assert said(cancelled) == "Not sent." and announcements(fake, op["id"]) == []


async def test_a_double_press_sends_once(organise, guild, fake):
    op = published(fake)
    preview = await preview_of(organise, guild, op["id"], "Once")
    await asyncio.gather(send(organise, guild, preview), send(organise, guild, preview))  # (the second while the first is on its way)
    await send(organise, guild, preview)  # (and one after it was sent)
    assert len(announcements(fake, op["id"])) == 1


async def test_too_soon_offers_to_send_without_mentions(organise, guild, fake):
    op = published(fake)
    await organise.supervisor.announce(1, op["id"], "First", "attending")
    preview = await preview_of(organise, guild, op["id"], "Second", "reserve")
    refused = await send(organise, guild, preview)
    shown = refused.original_edits[-1]["content"]
    assert shown.startswith("⚠ An announcement mentioned people a short time ago: wait 10 min to mention them again, "
                            "or send it without mentions.\n") and shown.endswith("-# It mentions nobody.")
    assert preview.children[0].label == "Send without mentions"
    await send(organise, guild, preview)
    assert [n["data"]["audience"] for n in announcements(fake, op["id"])] == ["attending", "none"]


async def test_zeus_offers_those_coming_and_staff_the_roles(organise, guild, fake):
    op = fake.operation("Night", kind="zeus", status="published")
    fake.persons["2"]["permissions"].append(MANAGE)
    pressed = await panel_press(organise, guild, 2, op["id"], "announce")
    assert [(o.value, o.label) for o in modal_of(pressed).audience.options] == [
        ("none", "Nobody"), ("attending", "Those coming"), ("roles", "The announcement roles")]


# ---------------------------------------------------------------- /operation announce


async def test_the_command_works_in_the_operations_channel_or_thread(organise, guild, fake):
    op = published(fake)
    draft = fake.operation("Draft")
    await run(organise)
    cog = OperationCog(organise)
    elsewhere = acting(organise, guild, 1, 12345)
    await invoke(cog.announce, cog, elsewhere)
    assert said(elsewhere) == "Use this in an operation's channel or its thread."
    in_draft = acting(organise, guild, 1, (await row(organise, draft["id"])).channel_id)
    await invoke(cog.announce, cog, in_draft)
    assert said(in_draft) == "Announcements go to the operation's channel only after it is published."
    not_mine = acting(organise, guild, 2, (await row(organise, op["id"])).channel_id)
    await invoke(cog.announce, cog, not_mine)
    assert said(not_mine) == "Only the operation's organisers and staff announce in its channel."
    in_thread = acting(organise, guild, 1, (await row(organise, op["id"])).thread_id)
    await invoke(cog.announce, cog, in_thread)
    assert isinstance(modal_of(in_thread), AnnounceModal)


# ---------------------------------------------------------------- the notice, posted in the channel


async def test_the_announcement_is_posted_in_the_channel_pinging_only_its_people(organise, guild, fake):
    op = published(fake)
    holding(fake, op, 2, 3)
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    before = len(channel.messages)
    await organise.supervisor.announce(1, op["id"], "Bring <@4> and @everyone", "attending")
    await organise.notices.run_once()
    (posted,) = channel.messages[before:]
    assert posted.text == "📢 **Ogłoszenie** od <@1>\n\nBring <@4> and @everyone\n\n<@2> <@3>"
    allowed = posted.kwargs["allowed_mentions"]
    assert [u.id for u in allowed.users] == [2, 3] and allowed.roles == [] and allowed.everyone is False
    thread = guild.get_thread((await row(organise, op["id"])).thread_id)
    assert not any("Ogłoszenie" in (m.text or "") for m in thread.sent)  # (never the thread)
    assert announcements(fake, op["id"])[0]["state"] == "delivered"
    await run(organise)  # a redraw keeps to its own messages
    assert channel.messages[before].text == posted.text


async def test_the_roles_and_many_mentions_split_at_2000(organise, guild, fake):
    op = published(fake, climate_role_id="777")
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    before = len(channel.messages)
    fake.notice("announcement", operation_id=op["id"], data={
        "key": f"OP-{op['id']}", "title": "Ibis", "text": "x" * 1800, "audience": "roles",
        "by": {"name": "mm", "discord_id": None}, "climate_role_id": "777"})
    await organise.notices.run_once()
    (posted,) = channel.messages[before:]  # (the roles fit under the longest text)
    assert posted.text == "📢 **Ogłoszenie** od **mm**\n\n" + "x" * 1800 + f"\n\n<@&{ANNOUNCEMENT}> <@&777>"
    assert [r.id for r in posted.kwargs["allowed_mentions"].roles] == [ANNOUNCEMENT, 777]
    assert posted.kwargs["allowed_mentions"].users == []
    persons = [str(10**17 + n) for n in range(150)]  # (Discord ids: 18 digits)
    fake.notice("announcement", operation_id=op["id"], persons=persons, data={
        "key": f"OP-{op['id']}", "title": "Ibis", "text": "Many", "audience": "reserve",
        "by": {"name": "anna", "discord_id": "1"}})
    await organise.notices.run_once()
    parts = channel.messages[before + 1:]
    assert len(parts) == 2 and all(len(p.text) <= 2000 for p in parts)
    assert sum(len(p.kwargs["allowed_mentions"].users) for p in parts) == 150  # (at most 100 a message: Discord's cap)
    assert all(len(p.kwargs["allowed_mentions"].users) <= 100 for p in parts)


async def test_the_command_refuses_an_archived_channel(organise, guild, fake, clock):
    op = published(fake)
    await run(organise)
    fake.change(op["id"], revision=False, status="ended", ended_at=clock.now)  # (the supervisor still takes one)
    await run(organise)
    await organise.channels.archive(op["id"])
    cog = OperationCog(organise)
    there = acting(organise, guild, 1, (await row(organise, op["id"])).channel_id)
    await invoke(cog.announce, cog, there)
    assert said(there) == "This operation's channel is archived: announcements can't be posted there any more."
    assert not there.response.modals


async def test_the_channel_counts_where_the_bot_put_it(organise, guild, fake, clock):
    op = published(fake)
    await run(organise)
    organise.ids = dataclasses.replace(organise.ids, events_category=999)  # (/reload: another events category; open channels stay)
    await organise.supervisor.announce(1, op["id"], "Still here", "none")
    await organise.notices.run_once()
    assert announcements(fake, op["id"])[-1]["state"] == "delivered"
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    channel.category_id = 999  # (moved by an archive cut short, before it was recorded)
    at(clock, fake, clock.now + timedelta(minutes=1))
    await organise.supervisor.announce(1, op["id"], "Moved", "none")
    await organise.notices.run_once()
    assert (announcements(fake, op["id"])[-1]["state"], announcements(fake, op["id"])[-1]["reason"]) == \
        ("failed", "channel_archived")


async def test_an_archived_or_missing_channel_fails_and_the_author_hears_it(organise, guild, fake):
    op = published(fake)
    await run(organise)
    await organise.channels.archive(op["id"])
    await organise.supervisor.announce(1, op["id"], "Late news", "none")
    await organise.notices.run_once()
    (notice,) = announcements(fake, op["id"])
    assert (notice["state"], notice["reason"]) == ("failed", "channel_archived")
    (line,) = lines(fake, "operation.announce_failed")
    assert (line["reason"], line["by"]["discord_id"]) == ("channel_archived", "1")
    organise.staff.drain()
    await organise.notices.run_once()  # the staff-log line, and the DM
    await asyncio.sleep(0)
    (note,) = organise.staff.drain()
    assert "nie zostało opublikowane: jej kanał jest zarchiwizowany." in note
    (dm,) = guild.members[1].dms
    assert dm.content == ("Twoje ogłoszenie dla Ibis nie zostało opublikowane: jej kanał jest zarchiwizowany. Wyślij je "
                          "ponownie z Panelu organizatora.")
    nowhere = fake.notice("announcement", operation_id=99, data={"text": "?", "audience": "none", "by": None})
    guild.members[1].dms_closed = True  # (a closed DM is fine: the staff log has it)
    await organise.notices.run_once()
    assert (nowhere["state"], nowhere["reason"]) == ("failed", "no_channel")


async def test_the_panel_stays_after_the_end_until_the_archive(organise, guild, fake, clock):
    op = published(fake)
    await run(organise)
    fake.change(op["id"], revision=False, status="ended", ended_at=clock.now)
    await run(organise)
    channel = guild.get_channel((await row(organise, op["id"])).channel_id)
    assert f"operation:panel:{op['id']}" in controls(channel.messages[0].view)
    await organise.channels.archive(op["id"])
    await run(organise)
    view = channel.messages[0].view
    assert view is None or f"operation:panel:{op['id']}" not in controls(view)


# ---------------------------------------------------------------- the staff log


def test_the_staff_log_words_both_lines():
    op = {"key": "OP-7", "title": "Ibis"}
    anna = {"name": "anna", "discord_id": "11"}
    said_ = describe({"event": "operation.announced", **op, "by": anna, "audience": "attending", "count": 3}, "en",
                     channel_id=55)
    assert said_ == "<@11> posted an announcement in **Ibis** (<#55>), mentioning 3 people taking part."
    assert describe({"event": "operation.announced", **op, "by": anna, "audience": "roles", "count": None},
                    "en") == "<@11> posted an announcement in **Ibis**, mentioning the announcement roles."
    assert describe({"event": "operation.announced", **op, "by": anna, "audience": "none", "count": 0}, "pl") == \
        "<@11> opublikował(a) ogłoszenie w **Ibis**, bez oznaczeń."
    failed = describe({"event": "operation.announce_failed", **op, "by": anna, "reason": "expired",
                       "audience": "none", "notice": 4}, "en")
    assert failed == "The announcement of <@11> in **Ibis** was not posted: the bot did not post it in time."
    odd = describe({"event": "operation.announce_failed", **op, "by": anna, "reason": "discord: 403 Missing Access",
                    "audience": "none", "notice": 4}, "en")
    assert odd.endswith("was not posted: discord: 403 Missing Access.")
