"""Bot admins' commands: `/reload` (docs/PLAN.md, *Configuration and deployment*) reads `.env` again;
`/restore-channel` makes again an operation's channel that was deleted by hand (app/channel/service.py, *lost*)."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from app import startup_checks
from app.channel import render
from app.discord_util import reply, require, thinking
from app.i18n import t
from app.permissions import Perm
from app.services import Services


class AdminCog(commands.Cog):
    def __init__(self, services: Services) -> None:
        self.services = services

    @app_commands.command(name="reload", description="Read the bot's settings again")
    @app_commands.default_permissions(manage_guild=True)
    @require(Perm.BOT_ADMIN)
    async def reload(self, interaction: discord.Interaction) -> None:
        result = self.services.store.reload()
        locale = interaction.locale
        if not result.ok:
            lines = "\n".join(f"- `{line}`" for line in result.errors[:20])
            await reply(interaction, t("The settings have errors, nothing was changed:", locale) + "\n" + lines)
            return
        text = t("Settings reloaded.", locale)
        if result.needs_restart:
            text += "\n" + t("These take effect after a restart: {names}", locale,
                             names=", ".join(f"`{name}`" for name in result.needs_restart))
        if interaction.guild is not None:  # names may point elsewhere now: resolve them again
            self.services.ids, problems = startup_checks.check(interaction.guild, self.services.settings)
            if problems:
                text += "\n" + t("Problems with the configuration:", locale) + "\n"
                text += "\n".join(f"- {problem}" for problem in problems[:15])
        await reply(interaction, text[:2000])
        self.services.staff.post(t("Settings reloaded by {member}.", self.services.settings.language,
                                   member=interaction.user.mention))

    @app_commands.command(name="restore-channel", description="Make again an operation's channel deleted by hand")
    @app_commands.describe(operation="The operation whose channel was deleted (start typing its title)")
    @app_commands.default_permissions(manage_guild=True)
    @require(Perm.BOT_ADMIN)
    async def restore_channel(self, interaction: discord.Interaction, operation: str) -> None:
        s, locale = self.services, interaction.locale
        if not operation.isdigit() or s.channels is None:
            await reply(interaction, t("No operation with a deleted channel by that name: pick one from the list.", locale))
            return
        await thinking(interaction)
        if not await s.channels.restore(int(operation)):
            await reply(interaction, t("No operation with a deleted channel by that name: pick one from the list.", locale))
            return
        row = await s.channels.row(int(operation))
        link = f"<#{row.channel_id}>" if row is not None and row.channel_id else "—"
        await reply(interaction, t("The channel is made again: {channel}.", locale, channel=link))
        s.staff.post(t("{member} made the channel of {title} (OP-{id}) again: {channel}.", s.settings.language,
                       member=interaction.user.mention, title=render.plain(row.title if row is not None else "?"),
                       id=int(operation), channel=link))

    @restore_channel.autocomplete("operation")
    async def restore_choices(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        if self.services.channels is None:
            return []
        tz, typed = self.services.settings.tz, current.casefold()
        return [app_commands.Choice(name=(f"{r.start_at.astimezone(tz):%d.%m.%Y} · {r.title}" if r.start_at
                                          else r.title)[:100], value=str(r.operation_id))
                for r in await self.services.channels.lost() if typed in r.title.casefold()][:25]
