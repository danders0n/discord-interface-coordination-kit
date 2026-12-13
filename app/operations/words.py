"""The supervisor's refusal codes for operations in the member's words (docs/PLAN-front-end.md, *Acting for members*,
*Refusals*). A code the bot doesn't know is shown as the supervisor's own message (``discord_util.supervisor_words``)."""

from __future__ import annotations

from typing import Any

from app.i18n import t
from app.operations import times


def time_problem(problem: times.Problem, locale: Any) -> str:
    """What an organiser typed in the wizard or the panel, refused before anything is sent."""
    return {
        times.Problem.BAD_DATE: t("Type the date as dd.mm or dd.mm.yyyy.", locale),
        times.Problem.PAST: t("That date has passed.", locale),
        times.Problem.TOO_FAR: t("That date is too far ahead.", locale),
        times.Problem.BAD_TIME: t("Type times as HH:MM.", locale),
        times.Problem.BAD_DURATION: t("Type the duration as minutes or like 3h or 2h30 (15 min to 24 h).", locale),
    }[problem]


def missing(items: list[Any], locale: Any) -> str:
    """``incomplete``'s list (``opord.situation``, ``how_to_join``) in words."""
    names = {"opord.situation": t("the OPORD's Situation", locale), "opord.mission": t("the OPORD's Mission", locale),
             "how_to_join": t("How to join", locale)}
    return t("Still missing: {items}.", locale, items=", ".join(names.get(str(i), str(i)) for i in items))


def dlc_lines(body: dict[str, Any], locale: Any) -> list[str]:
    """What a sign-up's ``outcome`` says about the preset's Creator DLC: those the member needs and has no role for,
    and those the preset without the DLC does without."""
    outcome, lines = body.get("outcome") or {}, []
    if outcome.get("missing_dlc"):
        lines.append(t("⚠ This mission needs Creator DLC you have no role for: {dlc}.", locale,
                       dlc=", ".join(str(d) for d in outcome["missing_dlc"])))
    if outcome.get("compat_dlc"):
        lines.append(t("You have no role for {dlc}: if you don't own it, load the preset without the DLC from the "
                       "operation's channel.", locale, dlc=", ".join(str(d) for d in outcome["compat_dlc"])))
    return lines


def refusal(code: str | None, body: Any, locale: Any) -> str | None:
    """Words for ``code`` (a refusal's ``body`` gives the details some codes carry), or None for a code not listed."""
    body = body if isinstance(body, dict) else {}
    if code == "incomplete":
        return missing(list(body.get("missing") or []), locale)
    if code == "overlap":
        other = body.get("other") if isinstance(body.get("other"), dict) else {}
        return t("You already have a place in {title} ({key}) at that time.", locale,
                 title=other.get("title") or "?", key=other.get("key") or "?")
    if code == "bad_orbat":
        problems = [str(p) for p in body.get("problems") or []][:10]
        return t("The ORBAT has problems:", locale) + "\n" + "\n".join(f"- {p}" for p in problems)
    if code == "players_on":
        return t("Players are on the server ({players}).", locale, players=body.get("players") or "?")
    if code == "start_failed":
        return t("The server did not start: {reason}", locale,
                 reason=str(body.get("detail") or "?").removeprefix("The server did not start: ")[:500])
    if code == "no_test_server":
        why = {"archived": t("archived", locale), "protected": t("protected", locale),
               "test": t("another test runs there", locale), "changing": t("starting or stopping", locale),
               "players": t("players are connected", locale),
               "window": t("an operation is about to begin there", locale)}
        servers = [s for s in body.get("servers") or [] if isinstance(s, dict)][:20]
        return t("No server is free for a test:", locale) + "".join(
            f"\n- {s.get('name') or s.get('slug')}: {why.get(str(s.get('code')), s.get('reason') or '?')}" for s in servers)
    params = body.get("params") if isinstance(body.get("params"), dict) else {}
    if code == "announce_too_soon":
        return t("An announcement mentioned people a short time ago: wait {minutes} min to mention them again, or send "
                 "it without mentions.", locale, minutes=params.get("minutes") or "?")
    if code == "announce_too_late":
        return t("The operation ended more than {days} days ago: its channel is archived.", locale,
                 days=params.get("days") or 7)
    if code == "too_many_names":
        return t("{names} names for {slots} slots: write the squad's slots in the ORBAT first.", locale,
                 names=body.get("names") or "?", slots=body.get("slots") or "?")
    words = {
        "not_published": t("The operation isn't published yet.", locale),
        "not_open": t("Sign-up isn't open yet.", locale),
        "closed": t("Sign-up has closed.", locale),
        "not_allowed": t("You don't have the permission for this.", locale),
        "no_person": t("Your app account isn't tied to a Discord member.", locale),
        "wrong_kind": t("That doesn't work for this operation.", locale),
        "no_slot": t("That slot no longer exists.", locale),
        "taken": t("Someone was faster: that slot is taken.", locale),
        "offered": t("That slot is being offered to the reserve list.", locale),
        "locked": t("That slot is locked by the organisers.", locale),
        "other_group": t("Another group fills that squad in its own sign-up.", locale),
        "not_other_group": t("Names are only for the slots of another group's squad.", locale),
        "no_squad": t("That squad no longer exists.", locale),
        "unknown_map": t("There is no such map in the Zeus maps list.", locale),
        "closes_after_start": t("Sign-up must close before the start.", locale),
        "closes_before_opening": t("Sign-up must close after it opens.", locale),
        "bad_minimum": t("The minimum of players is a whole number, at most the sign-up limit.", locale),
        "role": t("That slot needs a role you don't have.", locale),
        "full": t("The operation is full.", locale),
        "role_full": t("That specialist role is full.", locale),
        "unknown_role": t("This operation has no such specialist role.", locale),
        "bad_roles": t("Each specialist role needs a name of its own (at most 40 characters) and a minimum not above "
                       "its limit; at most 10 roles.", locale),
        "not_full": t("There is a free slot for you: take it instead of the reserve list.", locale),
        "already": t("You are there already.", locale),
        "not_signed_up": t("You aren't signed up.", locale),
        "offer_gone": t("That offer is no longer open.", locale),
        "not_pending": t("This request was decided meanwhile.", locale),
        "own_request": t("Nobody decides their own request.", locale),
        "not_found": t("That no longer exists.", locale),
        # organising
        "stale": t("The operation changed meanwhile; open it again to see the change.", locale),
        "pending": t("The operation waits for approval; withdraw the request to change it.", locale),
        "needs_approval": t("Publishing needs approval: press Send for approval.", locale),
        "publish_instead": t("This one needs no approval: press Publish.", locale),
        "kind_not_allowed": t("Only mission makers and above make guest operations.", locale),
        "needs_host": t("A guest operation needs its host group.", locale),
        "unknown_climate": t("That played preset is not in the list.", locale),
        "not_draft": t("That works only for a draft.", locale),
        "started": t("The operation has started.", locale),
        "past": t("That time is over: the assembly must be in the future.", locale),
        "start_before_assembly": t("The start is before the assembly.", locale),
        "signup_after_start": t("Sign-up must open before the operation starts.", locale),
        "too_far": t("That date is too far ahead.", locale),
        "frozen_times": t("The operation is about to begin: its times can't move now.", locale),
        "group_exists": t("Another group has that acronym.", locale),
        "exists": t("Another group has that acronym.", locale),
        "name_taken": t("A template of that name exists already.", locale),
        "not_pbo": t("Send the mission's .pbo file.", locale),
        "not_an_image": t("Send a PNG, JPG or WEBP image.", locale),
        "bad_preset": t("That file is not an Arma 3 Launcher preset.", locale),
        "no_cdlc": t("The operation's preset has no Creator DLC, so it needs no preset without the DLC.", locale),
        "too_large": t("That file is too large.", locale),
        "unknown_mission": t("There is no such mission on the server.", locale),
        # the operation's server (docs/PLAN-front-end.md, *Operation tweaks III*)
        "not_in_window": t("The server can be started and stopped only while the operation's window is under way.",
                           locale),
        "no_server": t("This operation has no server of ours.", locale),
        "busy": t("The server is starting or stopping: try again in a moment.", locale),
        # a test before the window (docs/PLAN-front-end.md, *Operation tweaks V*)
        "test_too_late": t("The operation is about to begin or under way: a test is possible only before that.", locale),
        "test_not_released": t("The operation can be tested after it was published: its files aren't on the server yet.",
                               locale),
        "test_not_built": t("The server profile isn't ready yet: try again in a few minutes.", locale),
        "test_running": t("A test of this operation runs already: open the panel again.", locale),
        "no_test": t("No test of this operation runs.", locale),
        "test_limit": t("The test can't be longer: an operation needs the server after it.", locale),
        # announcements in the operation's channel (the supervisor's docs/PLAN-announcements.md)
        "announce_not_published": t("Announcements go to the operation's channel only after it is published.", locale),
        "announce_roles": t("Only staff with Manage operations mention the announcement roles.", locale),
        "empty": t("The announcement is empty.", locale),
        # attendance, ratings, erasure
        "not_started": t("The operation hasn't started yet: cancel it instead.", locale),
        "no_report": t("There is no attendance report yet.", locale),
        "rating_closed": t("Ratings for this operation have closed.", locale),
        "not_attended": t("Only those who attended rate the mission.", locale),
        "bad_stars": t("Give 1 to 5 stars.", locale),
        "self": t("Nobody erases their own account here: ask another admin.", locale),
        "erased": t("That member was erased already.", locale),
        "forbidden": t("You don't have the permission for this.", locale),
    }
    return words.get(code or "")
