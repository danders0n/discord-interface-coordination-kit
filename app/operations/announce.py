"""Announcements in an operation's own channel (the supervisor's docs/PLAN-announcements.md, *The Discord side*).

The panel's *Announce* and ``/operation announce`` open :class:`AnnounceModal`: the text and whom it mentions (the
audiences the member's ``my.actions`` allow). Submitting it shows a private preview, the message as the channel will
show it, with *Send* / *Cancel* (:class:`Preview`, in memory: nothing is stored). *Send* calls the supervisor in the
member's name; it checks, works out the people and adds an ``announcement`` notice, which
:meth:`app.notices.deliver.Delivery.announcement` posts. Sent is final. Not queued while the supervisor is away: late
news is worse than none."""

from __future__ import annotations

from typing import Any

import discord

from app.channel import render
from app.discord_util import finish, reply, services
from app.i18n import t
from app.operations.words import refusal
from app.signup.ui import act
from app.supervisor_client import SupervisorError

TIMEOUT = 15 * 60
MAX_TEXT = 1800  # the supervisor's: one message with the header and the first mentions


def audiences(op: dict[str, Any], locale: Any) -> list[tuple[str, str]]:
    """``(audience, label)`` the member may choose: the roles only with ``announce_roles``; Zeus and training have
    those coming and no reserve list."""
    actions = set((op.get("my") or {}).get("actions") or [])
    coming = op["kind"] in render.COMING
    found = [("none", t("Nobody", locale)),
             ("attending", t("Those coming", locale) if coming else t("The slot holders", locale))]
    if not coming:
        found.append(("reserve", t("The slot holders and the reserve list", locale)))
    if "announce_roles" in actions:
        found.append(("roles", t("The announcement roles", locale)))
    return found


def mentions(op: dict[str, Any], audience: str, locale: Any) -> str:
    """Whom it mentions, in words, for the preview."""
    if audience == "attending":
        return t("It mentions those coming.", locale) if op["kind"] in render.COMING else \
            t("It mentions the slot holders.", locale)
    return {"reserve": t("It mentions the slot holders and the reserve list.", locale),
            "roles": t("It mentions the announcement roles.", locale)}.get(audience, t("It mentions nobody.", locale))


async def start(interaction: discord.Interaction, op: dict[str, Any]) -> None:
    """Open the modal, or say why not (the state's refusal from ``my.refused``, else only the organisers)."""
    my = op.get("my") or {}
    if "announce" in (my.get("actions") or []):
        await interaction.response.send_modal(AnnounceModal(interaction, op))
        return
    refused = (my.get("refused") or {}).get("announce")
    locale = interaction.locale
    if isinstance(refused, dict):
        words = refusal(refused.get("code"), refused, locale) or str(refused.get("detail") or "")
    else:
        words = t("Only the operation's organisers and staff announce in its channel.", locale)
    await reply(interaction, words)


class AnnounceModal(discord.ui.Modal):
    def __init__(self, interaction: discord.Interaction, op: dict[str, Any]) -> None:
        locale = interaction.locale
        super().__init__(title=t("Announcement", locale)[:45], timeout=TIMEOUT)
        self.op = op
        self.text = discord.ui.TextInput(label=t("Text (Markdown)", locale)[:45], style=discord.TextStyle.paragraph,
                                         max_length=MAX_TEXT)
        self.audience = discord.ui.Select(required=False, options=[
            discord.SelectOption(label=label[:100], value=value, default=value == "none")
            for value, label in audiences(op, locale)])
        self.add_item(self.text)
        self.add_item(discord.ui.Label(text=t("Mention", locale)[:45], component=self.audience))

    async def on_submit(self, interaction: discord.Interaction) -> None:
        text, audience = self.text.value.strip(), (self.audience.values or ["none"])[0]
        if not text:
            await reply(interaction, t("The announcement is empty.", interaction.locale))
            return
        preview = Preview(interaction, self.op, text, audience)
        await reply(interaction, preview.content(interaction), view=preview)


class Preview(discord.ui.View):
    """The announcement as the channel will show it, privately, with *Send* / *Cancel*; on ``announce_too_soon``
    *Send without mentions*."""

    def __init__(self, interaction: discord.Interaction, op: dict[str, Any], text: str, audience: str) -> None:
        super().__init__(timeout=TIMEOUT)
        self.op, self.text, self.audience = op, text, audience
        self.sending = False  # (a second press while the first is on its way sends nothing)
        self._draw(t("Send", interaction.locale), audience, interaction.locale)

    def _draw(self, label: str, audience: str, locale: Any) -> None:
        """*Send* (for ``audience``) and *Cancel*."""
        self.clear_items()
        send = discord.ui.Button(label=label, style=discord.ButtonStyle.primary)
        send.callback = lambda interaction: self._send(interaction, audience)
        cancel = discord.ui.Button(label=t("Cancel", locale), style=discord.ButtonStyle.secondary)
        cancel.callback = self._cancel
        self.add_item(send)
        self.add_item(cancel)

    def content(self, interaction: discord.Interaction, audience: str | None = None, note: str = "") -> str:
        """The header in the channel's language, the text, then whom it mentions in the member's words."""
        locale, audience = interaction.locale, audience or self.audience
        me = {"discord_id": str(interaction.user.id), "name": getattr(interaction.user, "display_name", "?")}
        lines = [*([note] if note else []),
                 "-# " + t("Preview: the operation's channel will show this.", locale),
                 render.shout(me, services(interaction).settings.language), "", self.text, "",
                 "-# " + mentions(self.op, audience, locale)]
        return "\n".join(lines)[:render.MAX_CONTENT]

    async def _send(self, interaction: discord.Interaction, audience: str) -> None:
        await interaction.response.defer()  # (finish() edits the preview)
        if self.sending or self.is_finished():
            return
        self.sending = True
        client, op_id, locale = services(interaction).supervisor, int(self.op["id"]), interaction.locale
        try:
            await act(interaction, lambda me: client.announce(me, op_id, self.text, audience))
        except SupervisorError as exc:
            self.sending = False  # (refused: nothing was sent, so it may go again)
            if exc.code != "announce_too_soon" or audience == "none":
                raise
            note = "⚠ " + (refusal(exc.code, exc.body, locale) or exc.message)
            self._draw(t("Send without mentions", locale), "none", locale)
            await interaction.edit_original_response(content=self.content(interaction, "none", note), view=self)
            return
        except BaseException:
            self.sending = False
            raise
        self.stop()
        await finish(interaction, t("Sent: it appears in the operation's channel in a moment.", locale))

    async def _cancel(self, interaction: discord.Interaction) -> None:
        self.stop()
        await finish(interaction, t("Not sent.", interaction.locale))
