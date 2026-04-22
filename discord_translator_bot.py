"""
discord_translator_bot.py
==========================

This script implements a minimal translation relay bot for Discord.  The goal of
the project is to provide a proof‑of‑concept (MVP) that can be run on a small
server without incurring paid API costs.  It listens for messages in one
channel, translates the content into a target language using a free Python
library, then posts the translated content to another channel via a webhook.
Webhook posting allows the translated message to appear as if it were sent by
the original user (complete with their avatar and nickname), mirroring how
commercial bots like TMajesty and Talksy present translations【288069890056253†L10-L55】.

**Disclaimer:** This code uses the `googletrans` library, which is an
unofficial wrapper around Google Translate【462844183931493†L277-L307】.  It does not require an API
key but may break if Google changes their internal API.  For a production
application you should evaluate official or self‑hosted translation APIs【462844183931493†L333-L385】.

To use this bot you will need to:

* Create a Discord bot application and obtain its token.
* Invite the bot to your server with the `Manage Webhooks` permission.  This
  permission is required to create and manage the webhook used for posting
  translated messages【288069890056253†L98-L103】.
* Enable `Message Content Intent` for your bot (both in code and in the
  developer portal) so it can read and translate message text.
* Update the configuration values at the bottom of this file with your
  Discord bot token, the ID of the channel to listen in, the ID of the
  channel to post translations to, and the target language code.

Run the bot with `python discord_translator_bot.py`.  The script uses
asynchronous code provided by the ``discord.py`` library and will start
listening for messages immediately after connecting.
"""

import asyncio
import io
import json
import logging
import os
from typing import Dict, List, Optional, Tuple

import discord
from discord.ext import commands

# googletrans is an unofficial Google Translate API.  It provides a simple
# interface that automatically detects the source language and translates to the
# specified destination language.  According to its documentation, it works
# without requiring an API key and is suitable for quick scripts or learning
# projects【462844183931493†L277-L307】.
from googletrans import Translator


class TranslationBot(commands.Bot):
    """
    A minimal Discord bot that relays translated messages via webhook and
    supports dynamic configuration of channel mappings through commands.

    The bot maintains a mapping from source channel ID to a tuple of
    (target_channel_id, target_language).  When a user sends a message in
    a source channel, the bot will translate the message to the target
    language and forward it to the corresponding target channel via a
    webhook.  Mappings are stored in a JSON file (`mappings.json`) on
    disk so that they persist across restarts.
    """

    def __init__(
        self,
        *args,
        **kwargs,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.translator = Translator()
        # Mapping from source channel ID to (target channel ID, target language)
        self.channel_map: Dict[int, Tuple[int, str]] = {}
        self._webhook_cache: Dict[int, discord.Webhook] = {}
        self._mappings_file = "mappings.json"

    async def setup_hook(self) -> None:
        """Load saved mappings before the bot becomes ready."""
        await self.load_mappings()

    async def on_ready(self) -> None:
        logging.info(f"Logged in as {self.user} (ID: {self.user.id})")
        logging.info("------")

    async def load_mappings(self) -> None:
        """Load channel mappings from a JSON file, if it exists."""
        try:
            with open(self._mappings_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for src_id, config in data.items():
                self.channel_map[int(src_id)] = (int(config["target_channel_id"]), config["language"])
            logging.info(f"Loaded {len(self.channel_map)} channel mappings from {self._mappings_file}")
        except FileNotFoundError:
            logging.info("No existing channel mappings file found; starting with an empty map.")
        except Exception as exc:
            logging.exception(f"Failed to load channel mappings: {exc}")

    async def save_mappings(self) -> None:
        """Persist current channel mappings to disk."""
        try:
            data = {}
            for src_id, (tgt_id, lang) in self.channel_map.items():
                data[str(src_id)] = {"target_channel_id": tgt_id, "language": lang}
            with open(self._mappings_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            logging.info(f"Saved {len(self.channel_map)} channel mappings to {self._mappings_file}")
        except Exception as exc:
            logging.exception(f"Failed to save channel mappings: {exc}")

    async def on_ready(self) -> None:
        logging.info(f"Logged in as {self.user} (ID: {self.user.id})")
        logging.info("------")

    async def get_or_create_webhook(self, target_channel: discord.TextChannel) -> discord.Webhook:
        """
        Retrieve a cached webhook for the target channel or create one if none
        exists.  Each target channel has its own webhook so that the correct
        channel is used when sending messages.
        """
        if target_channel.id in self._webhook_cache:
            return self._webhook_cache[target_channel.id]
        # Look for an existing webhook owned by the bot
        webhooks: List[discord.Webhook] = await target_channel.webhooks()
        webhook = None
        for wh in webhooks:
            if wh.user == self.user:
                webhook = wh
                break
        if webhook is None:
            webhook = await target_channel.create_webhook(name="translation_webhook")
            logging.info(
                f"Created webhook {webhook.name} in channel {target_channel.name}"
            )
        self._webhook_cache[target_channel.id] = webhook
        return webhook

    async def on_message(self, message: discord.Message) -> None:
        """
        Intercept messages, translate and relay them based on configured
        channel mappings.  Commands are processed before translation.
        """
        # Always process commands even if they come from the source channel
        await self.process_commands(message)
        # Ignore messages from bots (including ourselves)
        if message.author.bot:
            return
        # Only handle messages if this channel is configured as a source
        mapping = self.channel_map.get(message.channel.id)
        if mapping is None:
            return
        target_channel_id, target_language = mapping
        target_channel = self.get_channel(target_channel_id)
        if not isinstance(target_channel, discord.TextChannel):
            logging.warning(
                f"Configured target channel ID {target_channel_id} is not a text channel"
            )
            return

        # Perform translation.  googletrans automatically detects the source
        # language; specifying `dest` sets the target language.  In the event of
        # an error (e.g., due to API changes), the original text is returned.
        try:
            result = await asyncio.get_event_loop().run_in_executor(
                None, self.translator.translate, message.content, None, target_language
            )
            translated_text = result.text
        except Exception as exc:
            logging.exception(f"Translation failed: {exc}")
            translated_text = message.content  # Fallback to original

        # Download attachments, if any.  Images, GIFs and videos are preserved
        files: List[discord.File] = []
        for attachment in message.attachments:
            # Skip attachments exceeding 8 MB (upload limit for most Discord servers)
            if attachment.size > 8 * 1024 * 1024:
                continue
            byte_data = await attachment.read()
            file_obj = discord.File(io.BytesIO(byte_data), filename=attachment.filename)
            files.append(file_obj)

        # Construct the username for the webhook: include language code for clarity
        username = f"{message.author.display_name} | {target_language.upper()}"
        avatar_url = (message.author.avatar.url if message.author.avatar else message.author.default_avatar.url)

        # Send via webhook for the target channel
        webhook = await self.get_or_create_webhook(target_channel)
        await webhook.send(
            content=translated_text,
            username=username,
            avatar_url=avatar_url,
            files=files,
        )

    # ------------------------------------------------------------------
    # Command definitions
    #
    @commands.command(name="set_channels")
    @commands.has_permissions(manage_channels=True)
    async def set_channels(self, ctx: commands.Context, src: discord.TextChannel, tgt: discord.TextChannel, lang: str) -> None:
        """
        Configure a channel pair for translation.

        Usage: `!set_channels #source-channel #target-channel <language>`

        Only users with the `Manage Channels` permission can set mappings.  The
        language should be provided as an ISO 639‑1 code (e.g., en, ru, fr).  If
        a mapping for the source channel already exists, it will be updated.
        After setting, the mapping is saved to disk.
        """
        self.channel_map[src.id] = (tgt.id, lang)
        await self.save_mappings()
        await ctx.send(
            f"✅ Translation configured: messages from {src.mention} will be translated to '{lang}' and sent to {tgt.mention}"
        )

    @commands.command(name="remove_channels")
    @commands.has_permissions(manage_channels=True)
    async def remove_channels(self, ctx: commands.Context, src: discord.TextChannel) -> None:
        """
        Remove a translation mapping for a source channel.

        Usage: `!remove_channels #source-channel`
        """
        if src.id in self.channel_map:
            del self.channel_map[src.id]
            # Also remove cached webhook for the old target channel
            to_remove = []
            for chan_id, mapping in list(self.channel_map.items()):
                if chan_id == src.id:
                    to_remove.append(chan_id)
            for chan_id in to_remove:
                self._webhook_cache.pop(chan_id, None)
            await self.save_mappings()
            await ctx.send(f"🗑️ Removed translation mapping for {src.mention}")
        else:
            await ctx.send(f"⚠️ No translation mapping found for {src.mention}")

    @commands.command(name="list_channels")
    async def list_channels(self, ctx: commands.Context) -> None:
        """
        List all configured channel translation mappings.

        Usage: `!list_channels`
        """
        if not self.channel_map:
            await ctx.send("🔍 No channel translations are configured.")
            return
        lines = []
        for src_id, (tgt_id, lang) in self.channel_map.items():
            src_chan = self.get_channel(src_id)
            tgt_chan = self.get_channel(tgt_id)
            src_name = src_chan.mention if isinstance(src_chan, discord.TextChannel) else f"<#{src_id}>"
            tgt_name = tgt_chan.mention if isinstance(tgt_chan, discord.TextChannel) else f"<#{tgt_id}>"
            lines.append(f"• {src_name} → {tgt_name} ({lang})")
        await ctx.send("**Configured translations:**\n" + "\n".join(lines))


def main():
    # Configure logging for the bot
    logging.basicConfig(level=logging.INFO)

    # Read the Discord bot token from an environment variable.  Never hard‑code
    # tokens into source code or commit them to version control.  You can set
    # this variable in your hosting provider's configuration panel.
    bot_token = os.environ.get("DISCORD_TOKEN")
    if not bot_token:
        raise RuntimeError(
            "DISCORD_TOKEN environment variable not set; please configure it in your hosting environment."
        )

    intents = discord.Intents.default()
    intents.message_content = True  # Required to read message content

    # Instantiate the bot without any hard‑coded channel IDs; mappings will be set
    # via commands at runtime.  The command prefix is set to '!' by default.
    bot = TranslationBot(command_prefix="!", intents=intents)
    bot.run(bot_token)


if __name__ == "__main__":
    main()