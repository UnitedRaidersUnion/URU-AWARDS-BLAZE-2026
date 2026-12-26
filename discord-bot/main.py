# URU BLAZE 2026 — Discord vote notifier
# Existing bot is retained; /letter remains available.
# Keep config.py with BOT_TOKEN on the host. Never commit tokens or service-account keys.

import asyncio
import json
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Optional

import discord
from discord import app_commands
from discord.ext import tasks
import firebase_admin
from firebase_admin import credentials, firestore

from config import BOT_TOKEN
from web_auth import start_auth_server

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

ALLOWED_USER_ID = 862351253337014352
GUILD_ID = 1578709005981720716
VOTE_CHANNEL_ID = 1586367823901368473

MAX_ATTACHMENTS = 10
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_TEXT_LENGTH = 2000
POLL_SECONDS = 8

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("uru-awards-bot")

db = None
watcher_started_at = None


def initialize_firebase():
    """Initialize Firebase Admin using a host environment variable or credentials file."""
    global db, watcher_started_at

    raw_service_account = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    credentials_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

    if raw_service_account:
        service_account_info = json.loads(raw_service_account)
        cred = credentials.Certificate(service_account_info)
    elif credentials_path:
        cred = credentials.Certificate(credentials_path)
    else:
        raise RuntimeError(
            "Firebase credentials missing. Set FIREBASE_SERVICE_ACCOUNT_JSON "
            "or GOOGLE_APPLICATION_CREDENTIALS on the bot host."
        )

    if not firebase_admin._apps:
        firebase_admin.initialize_app(cred, {"projectId": "uru-awards-2026"})
    db = firestore.client()

    state_ref = db.collection("bot_state").document("discord_vote_watcher")
    state = state_ref.get()
    if not state.exists:
        state_ref.set({"startedAt": datetime.now(timezone.utc)})
        state = state_ref.get()
    watcher_started_at = state.to_dict().get("startedAt")
    if watcher_started_at is None:
        watcher_started_at = datetime.now(timezone.utc)
        state_ref.set({"startedAt": watcher_started_at}, merge=True)

    log.info("Firebase Admin подключён к проекту uru-awards-2026.")


# ---------------------------------------------------------------------------
# Existing /letter functionality
# ---------------------------------------------------------------------------

async def safe_reply(interaction: discord.Interaction, message: str) -> None:
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        log.exception("Не удалось отправить ответ пользователю %s", interaction.user)


async def _deliver_letter(
    interaction: discord.Interaction,
    user_id: str,
    text: Optional[str],
    attachments: list[discord.Attachment],
) -> None:
    await interaction.response.defer(ephemeral=True, thinking=True)
    text = text.strip() if text else None

    if text and len(text) > MAX_TEXT_LENGTH:
        await safe_reply(interaction, f"❌ Текст превышает лимит Discord ({MAX_TEXT_LENGTH} символов).")
        return
    if not text and not attachments:
        await safe_reply(interaction, "❌ Укажите текст или прикрепите хотя бы одно вложение.")
        return

    oversized = [att for att in attachments if att.size > MAX_FILE_SIZE]
    if oversized:
        await safe_reply(interaction, "❌ Превышен допустимый размер файла.")
        return

    user_id = user_id.strip()
    if not user_id.isdigit():
        await safe_reply(interaction, "❌ Пользователь не найден.")
        return

    recipient_id = int(user_id)
    try:
        recipient = await bot.fetch_user(recipient_id)
    except discord.NotFound:
        await safe_reply(interaction, "❌ Пользователь не найден.")
        return

    files: list[discord.File] = []
    for att in attachments:
        try:
            files.append(await att.to_file())
        except discord.HTTPException:
            log.exception("Не удалось загрузить вложение '%s'", att.filename)
            await safe_reply(interaction, "❌ Не удалось отправить вложение.")
            return

    try:
        dm = await recipient.create_dm()
        await dm.send(content=text, files=files or discord.utils.MISSING)
    except discord.Forbidden:
        await safe_reply(
            interaction,
            "❌ Пользователь закрыл личные сообщения или запрещает получать сообщения от бота.",
        )
        return
    except discord.HTTPException as exc:
        log.error("Discord API error for user %s: %s (code %s)", recipient_id, exc.text, exc.code)
        if exc.status == 413:
            message = "❌ Превышен допустимый размер файла."
        elif files:
            message = "❌ Не удалось отправить вложение."
        else:
            message = "❌ Произошла ошибка Discord API."
        await safe_reply(interaction, message)
        return

    log.info("Сообщение отправлено пользователю ID %s; вложений: %d", recipient_id, len(files))
    await safe_reply(interaction, "✅ Сообщение успешно отправлено пользователю!")


@app_commands.command(
    name="letter",
    description="Отправить текст и/или вложения пользователю в личные сообщения",
)
@app_commands.describe(
    user_id="Discord ID получателя",
    text="Текст сообщения (необязательно, если есть вложения)",
    attachment_1="Вложение 1 (необязательно)",
    attachment_2="Вложение 2 (необязательно)",
    attachment_3="Вложение 3 (необязательно)",
    attachment_4="Вложение 4 (необязательно)",
    attachment_5="Вложение 5 (необязательно)",
    attachment_6="Вложение 6 (необязательно)",
    attachment_7="Вложение 7 (необязательно)",
    attachment_8="Вложение 8 (необязательно)",
    attachment_9="Вложение 9 (необязательно)",
    attachment_10="Вложение 10 (необязательно)",
)
async def letter(
    interaction: discord.Interaction,
    user_id: str,
    text: Optional[str] = None,
    attachment_1: Optional[discord.Attachment] = None,
    attachment_2: Optional[discord.Attachment] = None,
    attachment_3: Optional[discord.Attachment] = None,
    attachment_4: Optional[discord.Attachment] = None,
    attachment_5: Optional[discord.Attachment] = None,
    attachment_6: Optional[discord.Attachment] = None,
    attachment_7: Optional[discord.Attachment] = None,
    attachment_8: Optional[discord.Attachment] = None,
    attachment_9: Optional[discord.Attachment] = None,
    attachment_10: Optional[discord.Attachment] = None,
) -> None:
    if interaction.user.id != ALLOWED_USER_ID:
        log.warning("Отказано в доступе к /letter: %s (ID: %s)", interaction.user, interaction.user.id)
        await safe_reply(interaction, "❌ У вас нет доступа к этой команде.")
        return

    attachments = [
        att for att in (
            attachment_1, attachment_2, attachment_3, attachment_4, attachment_5,
            attachment_6, attachment_7, attachment_8, attachment_9, attachment_10,
        )
        if att is not None
    ]
    try:
        await _deliver_letter(interaction, user_id, text, attachments)
    except discord.HTTPException:
        log.exception("Ошибка Discord API при выполнении /letter")
        await safe_reply(interaction, "❌ Произошла ошибка Discord API.")
    except Exception:
        log.exception("Непредвиденная ошибка при выполнении /letter")
        await safe_reply(interaction, "❌ Произошла непредвиденная ошибка. Подробности в консоли.")


# ---------------------------------------------------------------------------
# Vote forwarding
# ---------------------------------------------------------------------------

def _format_vote_embed(vote_id: str, vote: dict) -> discord.Embed:
    callsign = str(vote.get("callsign") or "Не указан").strip()
    embed = discord.Embed(
        title="URU BLAZE 2026 — новый голос",
        description=f"**Позывной:** {discord.utils.escape_markdown(callsign)}",
        color=0x8B5CF6,
        timestamp=datetime.now(timezone.utc),
    )
    choices = vote.get("choices") or {}
    if isinstance(choices, dict):
        for nomination_id, choice in choices.items():
            if isinstance(choice, dict):
                nomination = str(choice.get("nomination") or nomination_id)
                candidate = str(choice.get("candidateName") or choice.get("candidateId") or "Не указан")
            else:
                nomination = str(nomination_id)
                candidate = str(choice)
            embed.add_field(
                name=discord.utils.escape_markdown(nomination)[:256],
                value=discord.utils.escape_markdown(candidate)[:1024],
                inline=False,
            )
    embed.set_footer(text=f"URU Awards • ID записи: {vote_id[:12]}")
    return embed


async def _poll_new_votes() -> None:
    if db is None or watcher_started_at is None:
        return

    def load_pending():
        # A persistent start watermark prevents old historical votes from being
        # announced on first deployment; marker docs make restarts idempotent.
        return list(
            db.collection("votes")
            .where("timestamp", ">=", watcher_started_at)
            .stream()
        )

    try:
        documents = await asyncio.to_thread(load_pending)
    except Exception:
        log.exception("Не удалось прочитать голоса из Firestore.")
        return

    channel = bot.get_channel(VOTE_CHANNEL_ID)
    if channel is None:
        try:
            channel = await bot.fetch_channel(VOTE_CHANNEL_ID)
        except discord.HTTPException:
            log.exception("Не удалось получить Discord-канал %s.", VOTE_CHANNEL_ID)
            return

    if not hasattr(channel, "send"):
        log.error("ID %s не указывает на текстовый канал.", VOTE_CHANNEL_ID)
        return
    channel_guild = getattr(channel, "guild", None)
    if channel_guild is None or channel_guild.id != GUILD_ID:
        log.error("Канал %s не принадлежит ожидаемому серверу %s.", VOTE_CHANNEL_ID, GUILD_ID)
        return

    for vote_doc in documents:
        vote_id = vote_doc.id
        marker_ref = db.collection("discord_vote_notifications").document(vote_id)

        try:
            marker = await asyncio.to_thread(marker_ref.get)
            if marker.exists:
                continue

            vote = vote_doc.to_dict() or {}
            # Legacy records do not contain callsign; do not publish a misleading identity.
            if not str(vote.get("callsign") or "").strip():
                continue

            embed = _format_vote_embed(vote_id, vote)
            message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())

            await asyncio.to_thread(
                marker_ref.set,
                {
                    "messageId": str(message.id),
                    "channelId": str(VOTE_CHANNEL_ID),
                    "sentAt": firestore.SERVER_TIMESTAMP,
                },
            )
            log.info("Голос %s отправлен в Discord.", vote_id)
        except discord.HTTPException:
            log.exception("Не удалось отправить голос %s в Discord.", vote_id)
        except Exception:
            log.exception("Ошибка обработки голоса %s.", vote_id)


class LetterBot(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        self.tree.add_command(letter)
        try:
            synced = await self.tree.sync()
        except discord.HTTPException:
            log.exception("Ошибка при регистрации Slash-команд")
            raise
        names = ", ".join(f"/{cmd.name}" for cmd in synced) or "нет"
        log.info("Slash-команды зарегистрированы: %s (всего: %d)", names, len(synced))
        self.vote_watcher.start()
        await start_auth_server(bot, db)

    async def on_ready(self) -> None:
        log.info("Бот запущен: %s (ID: %s)", self.user, self.user.id)

    async def close(self) -> None:
        self.vote_watcher.cancel()
        await super().close()

    @tasks.loop(seconds=POLL_SECONDS)
    async def vote_watcher(self) -> None:
        await _poll_new_votes()

    @vote_watcher.before_loop
    async def before_vote_watcher(self) -> None:
        await self.wait_until_ready()


bot = LetterBot()


@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
) -> None:
    log.error("Ошибка Slash-команды: %s", error, exc_info=error)
    await safe_reply(interaction, "❌ Произошла непредвиденная ошибка. Подробности в консоли.")


def main() -> None:
    if not BOT_TOKEN or BOT_TOKEN.startswith("ВСТАВЬТЕ"):
        log.error("Токен не задан в config.py.")
        sys.exit(1)

    try:
        initialize_firebase()
        bot.run(BOT_TOKEN, log_handler=None)
    except discord.LoginFailure:
        log.error("Неверный Discord-токен. Обновите его в config.py.")
        sys.exit(1)
    except Exception:
        log.exception("Не удалось запустить бота.")
        sys.exit(1)


if __name__ == "__main__":
    main()
