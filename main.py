import asyncio
import os
import time
from dataclasses import dataclass

import discord
from discord.ext import commands
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "PUT_TOKEN_HERE")
LOG_CHANNEL_NAME = "logs"
ROLE_CHANNEL_NAME = "roles"

intents = discord.Intents.default()
intents.members = True
intents.voice_states = True
intents.guilds = True

bot = commands.Bot(command_prefix="!", intents=intents)
ALLOWED_GUILD_IDS = {1369780538717503592, 1271158014883139624}


@dataclass
class LogEntry:
    description: str
    timestamp: float


log_history: dict[int, list[LogEntry]] = {}
log_message_ids: dict[int, int] = {}
role_message_ids: dict[int, int] = {}
log_update_locks: dict[int, asyncio.Lock] = {}

ROLE_CONFIG = [
    {
        "label": "CS2",
        "role_id": 1370098231425634374,
        "custom_id": "role:cs2",
    },
    {
        "label": "Valorant",
        "role_id": 1438326160680419450,
        "custom_id": "role:valorant",
    },
    {
        "label": "Dota 2",
        "role_id": 1407162779462271017,
        "custom_id": "role:dota2",
    },
    {
        "label": "Pubg",
        "role_id": 1370098349277053040,
        "custom_id": "role:pubg",
    },
    {
        "label": "Apex",
        "role_id": 1370098278447972463,
        "custom_id": "role:apex",
    },
]


def _now() -> float:
    return time.time()


def _format_time(ts: float) -> str:
    return f"<t:{int(ts)}:T>"


def render_embed(entries: list[LogEntry]) -> discord.Embed:
    embed = discord.Embed(title="Последние действия")
    if not entries:
        embed.description = "Пусто."
        embed.set_footer(text="by trour")
        return embed
    embed.description = "\n".join(entry.description for entry in entries)
    embed.set_footer(text="by trour")
    return embed


def render_role_embed() -> discord.Embed:
    embed = discord.Embed(title="Выбор ролей")
    embed.description = "Для получения **роли**, нажмите **кнопку ниже.**ㅤㅤㅤ"
    embed.set_footer(text="by trour")



class RoleButton(discord.ui.Button):
    def __init__(self, label: str, role_id: int, custom_id: str) -> None:
        super().__init__(
            label=label,
            style=discord.ButtonStyle.secondary,
            custom_id=custom_id,
        )
        self.role_id = role_id

    async def callback(self, interaction: discord.Interaction) -> None:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message(
                "Роли доступны только на сервере.", ephemeral=True
            )
            return
        if not self.role_id:
            await interaction.response.send_message(
                "ID роли не настроен.", ephemeral=True
            )
            return
        role = interaction.guild.get_role(self.role_id)
        if role is None:
            await interaction.response.send_message(
                "Роль не найдена на сервере.", ephemeral=True
            )
            return
        member = interaction.user
        if role in member.roles:
            await member.remove_roles(role, reason="Role menu toggle")
            await interaction.response.send_message(
                f"Роль снята: {role.name}", ephemeral=True
            )
        else:
            await member.add_roles(role, reason="Role menu toggle")
            await interaction.response.send_message(
                f"Роль выдана: {role.name}", ephemeral=True
            )


class RoleMenuView(discord.ui.View):
    def __init__(self) -> None:
        super().__init__(timeout=None)
        for entry in ROLE_CONFIG:
            self.add_item(
                RoleButton(
                    label=entry["label"],
                    role_id=entry["role_id"],
                    custom_id=entry["custom_id"],
                )
            )


async def get_log_channel(guild: discord.Guild) -> discord.TextChannel:
    existing = discord.utils.get(guild.text_channels, name=LOG_CHANNEL_NAME)
    if existing:
        await existing.set_permissions(guild.default_role, view_channel=False)
        await existing.set_permissions(guild.me, view_channel=True, send_messages=True, read_message_history=True)
        return existing
    channel = await guild.create_text_channel(LOG_CHANNEL_NAME)
    await channel.set_permissions(guild.default_role, view_channel=False)
    await channel.set_permissions(guild.me, view_channel=True, send_messages=True, read_message_history=True)
    return channel


async def get_role_channel(guild: discord.Guild) -> discord.TextChannel:
    existing = discord.utils.get(guild.text_channels, name=ROLE_CHANNEL_NAME)
    if existing:
        await existing.set_permissions(guild.default_role, view_channel=True, send_messages=False)
        await existing.set_permissions(
            guild.me, view_channel=True, send_messages=True, read_message_history=True
        )
        return existing
    channel = await guild.create_text_channel(ROLE_CHANNEL_NAME)
    await channel.set_permissions(guild.default_role, view_channel=True, send_messages=False)
    await channel.set_permissions(
        guild.me, view_channel=True, send_messages=True, read_message_history=True
    )
    return channel


async def upsert_log_message(guild: discord.Guild) -> None:
    channel = await get_log_channel(guild)
    history = log_history.get(guild.id, [])
    embed = render_embed(history)
    message_id = log_message_ids.get(guild.id)
    if message_id:
        try:
            message = await channel.fetch_message(message_id)
            for attempt in range(3):
                try:
                    await message.edit(embed=embed)
                    return
                except (asyncio.TimeoutError, discord.HTTPException):
                    if attempt == 2:
                        break
                    await asyncio.sleep(1.5 * (attempt + 1))
        except discord.NotFound:
            pass
        except (asyncio.TimeoutError, discord.HTTPException):
            pass
    message = await channel.send(embed=embed)
    log_message_ids[guild.id] = message.id


async def upsert_role_message(guild: discord.Guild) -> None:
    channel = await get_role_channel(guild)
    embed = render_role_embed()
    view = RoleMenuView()
    message_id = role_message_ids.get(guild.id)
    if message_id:
        try:
            message = await channel.fetch_message(message_id)
            await message.edit(embed=embed, view=view)
            return
        except discord.NotFound:
            pass
    async for message in channel.history(limit=50):
        if message.author.id == bot.user.id and message.embeds:
            if message.embeds[0].title == embed.title:
                await message.edit(embed=embed, view=view)
                role_message_ids[guild.id] = message.id
                return
    message = await channel.send(embed=embed, view=view)
    role_message_ids[guild.id] = message.id


async def add_log(guild: discord.Guild, entry: LogEntry) -> None:
    history = log_history.setdefault(guild.id, [])
    history.insert(0, entry)
    if len(history) > 10:
        del history[10:]
    lock = log_update_locks.setdefault(guild.id, asyncio.Lock())
    async with lock:
        await upsert_log_message(guild)


@bot.event
async def on_ready() -> None:
    bot.add_view(RoleMenuView())
    await bot.change_presence(
        activity=discord.Streaming(name="смотрит за жопой муна", url="https://twitch.tv/trourr")
    )
    for guild in bot.guilds:
        channel = await get_log_channel(guild)
        try:
            async for message in channel.history(limit=200):
                if message.author.id == bot.user.id:
                    await message.delete()
        except discord.Forbidden:
            pass
        lock = log_update_locks.setdefault(guild.id, asyncio.Lock())
        async with lock:
            await upsert_log_message(guild)
        await upsert_role_message(guild)


@bot.event
async def on_guild_join(guild: discord.Guild) -> None:
    if guild.id not in ALLOWED_GUILD_IDS:
        await guild.leave()
        return
    await upsert_role_message(guild)


@bot.event
async def on_voice_state_update(
    member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
) -> None:
    guild = member.guild

    if before.channel != after.channel:
        if before.channel is None and after.channel is not None:
            ts = _now()
            entry = LogEntry(
                description=f"[{_format_time(ts)}] {member.mention} зашел в {after.channel.mention}.",
                timestamp=ts,
            )
            await add_log(guild, entry)
        elif before.channel is not None and after.channel is None:
            ts = _now()
            entry = LogEntry(
                description=f"[{_format_time(ts)}] {member.mention} вышел из {before.channel.mention}.",
                timestamp=ts,
            )
            await add_log(guild, entry)
        elif before.channel is not None and after.channel is not None:
            ts = _now()
            entry = LogEntry(
                description=(
                    f"[{_format_time(ts)}] {member.mention} перешел из "
                    f"{before.channel.mention} в {after.channel.mention}."
                ),
                timestamp=ts,
            )
            await add_log(guild, entry)

    if before.mute != after.mute:
        ts = _now()
        moderator = "неизвестен"
        try:
            async for entry in guild.audit_logs(
                limit=1, action=discord.AuditLogAction.member_update
            ):
                if entry.target and entry.target.id == member.id:
                    entry_time = entry.created_at
                    if (discord.utils.utcnow() - entry_time).total_seconds() <= 15:
                        moderator = entry.user.mention if entry.user else "неизвестен"
                    break
        except discord.Forbidden:
            pass
        entry = LogEntry(
            description=(
                f"[{_format_time(ts)}] {member.mention} "
                f"{'откл. микрофон' if after.mute else 'вкл. микрофон'} - {moderator}."
            ),
            timestamp=ts,
        )
        await add_log(guild, entry)

    if before.deaf != after.deaf:
        ts = _now()
        moderator = "неизвестен"
        try:
            async for entry in guild.audit_logs(
                limit=1, action=discord.AuditLogAction.member_update
            ):
                if entry.target and entry.target.id == member.id:
                    entry_time = entry.created_at
                    if (discord.utils.utcnow() - entry_time).total_seconds() <= 15:
                        moderator = entry.user.mention if entry.user else "неизвестен"
                    break
        except discord.Forbidden:
            pass
        entry = LogEntry(
            description=(
                f"[{_format_time(ts)}] {member.mention} "
                f"{'откл. звук' if after.deaf else 'вкл. звук'} - {moderator}."
            ),
            timestamp=ts,
        )
        await add_log(guild, entry)


if TOKEN == "PUT_TOKEN_HERE":
    raise SystemExit("Set DISCORD_TOKEN env var or update TOKEN in main.py")

bot.run(TOKEN)
