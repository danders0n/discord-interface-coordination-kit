"""Staff-log lines from the supervisor's ``activity`` notices (app/notices/activity.py): each event worded in the
config language, persons as mentions or names, the channel link, and the supervisor's English text as the fallback."""

from datetime import UTC, datetime

from app.notices.activity import WORDINGS, describe

ANNA = {"name": "anna", "discord_id": "11"}
MM = {"name": "mm", "discord_id": None}
OP = {"key": "OP-7", "title": "Zeus night"}
AT = datetime(2026, 11, 20, 18, 30, tzinfo=UTC)
NINETEEN, TWENTY, DAY_BEFORE = "2026-11-21T19:00:00+00:00", "2026-11-21T20:00:00+00:00", "2026-11-20T19:00:00+00:00"


def ts(iso: str, style: str = "f") -> str:
    return f"<t:{int(datetime.fromisoformat(iso).timestamp())}:{style}>"


def line(event: str, language: str = "en", channel_id: int | None = 55, **fields) -> str:
    return describe({"event": event, **OP, **fields}, language, channel_id=channel_id, kinds={"zeus": "Zeus"})


def test_the_operation_and_who():
    created = line("operation.created", by=MM, kind="zeus", assembly_at=NINETEEN)
    assert created == f"@mm created **Zeus night** (<#55>) (Zeus, assembly {ts(NINETEEN)})."
    assert line("operation.created", "pl", by=ANNA, kind="zeus", assembly_at=NINETEEN) == \
        f"<@11> tworzy **Zeus night** (<#55>) (Zeus, zbiórka {ts(NINETEEN)})."
    assert line("operation.signup_opened", "pl", channel_id=None, by=None) == "Zapisy na **Zeus night** są otwarte."
    assert line("operation.ended", by=None, how="time") == "**Zeus night** (<#55>) ended: its time is over."
    assert line("operation.ended", "pl", by=MM, how="manual") == "@mm kończy **Zeus night** (<#55>)."
    stamped = describe({"event": "operation.published", **OP, "by": ANNA}, "en", at=AT)
    assert stamped == f"{ts(AT.isoformat(), 'T')} <@11> published **Zeus night**."


def test_an_edit_is_one_line_per_detail():
    text = line("operation.changed", "pl", by=MM, changes=[
        {"field": "title", "old": "Zeus", "new": "Zeus night"},
        {"field": "start_at", "old": NINETEEN, "new": TWENTY},
        {"field": "signup_opens_at", "old": None, "new": DAY_BEFORE},
        {"field": "duration_minutes", "old": 120, "new": 150},
        {"field": "public", "old": True, "new": False},
        {"field": "note", "old": None, "new": None, "quiet": True},
        {"field": "something_new", "old": "a", "new": "b"}])
    assert text.split("\n") == [
        "@mm zmienia „Tytuł” w **Zeus night** (<#55>): Zeus → Zeus night.",
        f"@mm zmienia „Start” w **Zeus night** (<#55>): {ts(NINETEEN)} → {ts(TWENTY)}.",
        f"@mm zmienia „Otwarcie zapisów” w **Zeus night** (<#55>): przy publikacji → {ts(DAY_BEFORE)}.",
        "@mm zmienia „Czas trwania” w **Zeus night** (<#55>): 2 h → 2 h 30 min.",
        "@mm zmienia „Publiczna” w **Zeus night** (<#55>): tak → nie.",
        "@mm zmienia „Notatka” w **Zeus night** (<#55>).",
        "@mm zmienia „something_new” w **Zeus night** (<#55>): a → b."]


def test_the_presets():
    assert line("operation.file", by=MM, slot="preset_compat", action="set", name="Ibis compat", mods=2) == \
        "@mm uploaded the preset without the DLC Ibis compat for **Zeus night** (<#55>)."
    assert line("operation.file", by=MM, slot="preset_compat", action="removed", name="x") == \
        "@mm removed the preset without the DLC of **Zeus night** (<#55>)."


def test_sign_ups_and_the_orbat():
    assert line("signup.answered", person=ANNA, status="cant", kind="zeus") == \
        "<@11> answered Not coming for **Zeus night** (<#55>)."
    assert line("signup.answered", "pl", person=ANNA, status="maybe", kind="zeus") == \
        "<@11> odpowiada „Może będę” na **Zeus night** (<#55>)."
    assert line("signup.answered", "pl", person=ANNA, status="coming", kind="zeus") == \
        "<@11> odpowiada „Będę” na **Zeus night** (<#55>)."
    assert line("slot.took", person=ANNA, slot="Alpha / Lead", from_slot="Bravo / Medic", from_offer=True) == \
        "<@11> moved from Bravo / Medic to Alpha / Lead in **Zeus night** (<#55>). (from an offer)"
    assert line("orbat.set", "pl", by=MM, slots=5, displaced=[ANNA]) == \
        "@mm ustawia ORBAT **Zeus night** (<#55>): 5 slotów. Ich slot zniknął, są teraz na początku listy " \
        "rezerwowej: <@11>"
    assert line("offer.made", slots=["Alpha / Lead"], person=None, until=NINETEEN) == \
        f"Alpha / Lead in **Zeus night** (<#55>) offered to the whole reserve list until {ts(NINETEEN, 't')}."
    assert line("operation.organisers", by=MM, added=[ANNA], removed=[{"name": "bob", "discord_id": None}]).split("\n") == [
        "@mm made <@11> a co-organiser of **Zeus night** (<#55>).",
        "@mm removed @bob from the co-organisers of **Zeus night** (<#55>)."]


def test_the_operations_server_by_hand():
    assert line("operation.server", by=ANNA, action="start") == "<@11> started the server of **Zeus night** (<#55>)."
    assert line("operation.server", "pl", by=ANNA, action="stop", players=3) == \
        "<@11> zatrzymuje serwer **Zeus night** (<#55>). Połączeni byli 3 gracze."
    assert line("operation.server", by=MM, action="restart", players=1) == \
        "@mm restarted the server of **Zeus night** (<#55>). 1 player was connected."
    assert line("operation.server_failed", by=ANNA, action="start", reason="No profile is assigned") == \
        "The server of **Zeus night** (<#55>) did not start for <@11>: No profile is assigned"


def test_a_test_before_the_window():
    until = "2026-12-05T20:00:00+00:00"
    assert line("operation.test", by=ANNA, action="start", server="Spare", port=2402, until=until) == \
        "<@11> started a test of **Zeus night** (<#55>) on Spare, until <t:1796500800:t>."
    assert line("operation.test", by=ANNA, action="extend", server="Spare", until=until) == \
        "<@11> extended the test of **Zeus night** (<#55>) on Spare until <t:1796500800:t>."
    assert line("operation.test", by=MM, action="restart", server="Spare", players=2) == \
        "@mm restarted the test of **Zeus night** (<#55>) on Spare. 2 players were connected."
    assert line("operation.test", by=ANNA, action="stop", server="Spare") == \
        "<@11> ended the test of **Zeus night** (<#55>) on Spare."
    assert line("operation.test", "pl", by=None, action="end", server="Spare", how="window") == \
        "Test operacji **Zeus night** (<#55>) na serwerze Spare się skończył: zaraz zaczyna się operacja."
    assert line("operation.test_failed", by=ANNA, action="start", server="Spare", reason="No such folder") == \
        "The test of **Zeus night** (<#55>) on Spare did not start for <@11>: No such folder"


def test_lines_removed_from_the_attendance():
    assert line("attendance.removed", by=MM, persons=[ANNA], players=["*Who*"]) == \
        "@mm removed from the attendance of **Zeus night** (<#55>): <@11>, \\*Who\\*."
    assert line("attendance.removed", "pl", by=ANNA, persons=[], players=["Duch"]) == \
        "<@11> usuwa z obecności w **Zeus night** (<#55>): Duch."


def test_the_overrides():
    moved = line("operation.moved", by=ANNA, reason="Server down", window_ended=False, changes=[
        {"field": "start_at", "old": NINETEEN, "new": TWENTY}, {"field": "duration_minutes", "old": 120, "new": 90}])
    assert moved == (f"<@11> moved **Zeus night** (<#55>) while it was under way: Start {ts(NINETEEN)} → {ts(TWENTY)}; "
                     "Duration 2 h → 1 h 30 min. Reason: Server down")
    assert line("operation.moved", "pl", channel_id=None, by=MM, reason="x", window_ended=True, changes=[
        {"field": "assembly_at", "old": DAY_BEFORE, "new": NINETEEN}]) == (
        f"@mm przesunął(-ęła) **Zeus night** w trakcie: Zbiórka {ts(DAY_BEFORE)} → {ts(NINETEEN)}. Jej okno się "
        "zakończyło; wróci w nowych godzinach. Powód: x")
    assert line("operation.cancelled_late", by=MM, reason="Channel deleted") == (
        "@mm cancelled **Zeus night** (<#55>) after it was over: its attendance and ratings no longer count. "
        "Reason: Channel deleted")


def test_a_new_kind():
    full = line("operation.kind_changed", by=ANNA, reason="It grew", old_kind="internal", new_kind="zeus",
                changes=[{"field": "signup_limit", "old": None, "new": 20}], to_coming=3, to_reserve=None, to_maybe=1,
                orbat_slots=12, files=["preset", "mission"])
    assert full == ("<@11> changed the kind of **Zeus night** (<#55>): Internal → Zeus. Also: Sign-up limit none → 20. "
                    "Sign-ups: 3 members now Coming, 1 member on Maybe coming (over the limit). The ORBAT (12 slots) "
                    "was removed. Removed: Preset, Mission. Reason: It grew")
    assert line("operation.kind_changed", "pl", channel_id=None, by=MM, reason="Mniej chętnych", old_kind="zeus",
                new_kind="internal", to_reserve=5) == (
        "@mm zmienia rodzaj **Zeus night**: Zeus → Wewnętrzna. Zapisy: 5 osób teraz na liście rezerwowej. "
        "Powód: Mniej chętnych")


def test_what_isnt_known_is_the_supervisors_text():
    assert describe({"event": "operation.teleported", "text": "OP-7 Zeus night: *beamed* up"}, "pl") == \
        "OP-7 Zeus night: \\*beamed\\* up"
    assert describe({"event": "slot.took", "text": "OP-7: anna took a slot"}, "pl") == "OP-7: anna took a slot"  # (fields missing)
    assert describe({"text": "OP-7 Zeus night: @anna: Coming"}, "en") == "OP-7 Zeus night: @anna: Coming"  # an older supervisor
    assert describe({"event": "operation.file", **OP, "by": MM, "slot": "poster", "action": "set", "text": "x"}, "en") == "x"
    assert describe({}, "en") == ""


def test_every_event_of_the_supervisor_is_worded():
    assert set(WORDINGS) == {
        "operation.created", "operation.copied", "operation.changed", "operation.opord", "operation.organisers",
        "operation.file", "operation.mission", "operation.published", "operation.submitted", "operation.withdrawn",
        "operation.cancelled", "operation.moved", "operation.cancelled_late", "operation.kind_changed", "operation.deleted", "operation.ended", "operation.extended", "operation.profile_build",
        "operation.profile_built", "operation.signup_opened", "operation.signup_closed",
        "operation.requirements_missed", "operation.server", "operation.server_failed", "operation.test",
        "operation.test_failed", "operation.announced", "operation.announce_failed", "orbat.set", "orbat.cleared",
        "slot.took", "slot.left", "signup.answered", "offer.made", "offer.declined", "offer.expired", "slot.locked",
        "slot.assigned", "slot.removed", "slot.guest", "slot.guests", "signup.placed", "signup.freed", "attendance.corrected", "attendance.removed",
        "attendance.confirmed", "attendance.rated", "link.removed", "account.renamed"}
