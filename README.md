# Discord Translator MVP

This repository contains a minimal viable product (MVP) Discord bot that
relays messages between channels and translates them on the fly.  It uses
webhooks to post translations under the original user's name and avatar,
providing a natural conversation flow similar to commercial translator bots.

## Features

* **Dynamic channel mapping:** Administrators can link a source and target
  channel and specify a target language using the `!set_channels`
  command.  Mappings persist across restarts in a `mappings.json` file.
* **Automatic translation:** Messages are translated using
  [googletrans](https://pypi.org/project/googletrans/), a free Python library
  that implements Google Translate【830992694255011†L104-L117】.
* **Webhooks for identity:** Translated messages appear with the original
  author's display name and avatar, and include attachments (images,
  GIFs, small video files).
* **Simple commands:** `!list_channels` displays current mappings and
  `!remove_channels` removes an existing mapping.  Only users with
  *Manage Channels* permission can modify mappings.

## Setup

1. Create a bot on the [Discord Developer Portal](https://discord.com/developers/applications), enable the
   `MESSAGE_CONTENT` intent and invite it to your server with the
   **Manage Webhooks** permission.
2. Clone this repository or upload the files to your hosting provider.
3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Set your bot token as the environment variable `DISCORD_TOKEN`.  Never
   commit your token to source control or share it publicly.
5. Run the bot:

   ```bash
   python discord_translator_bot.py
   ```

## Usage

After starting the bot, configure a translation bridge with:

```text
!set_channels #source-channel #target-channel <language>
```

For example, to translate messages from `#ru-chat` to `#eng-chat` in
English:

```text
!set_channels #ru-chat #eng-chat en
```

Use `!list_channels` to view current mappings and `!remove_channels` to remove
a mapping.  The bot will listen in configured source channels, translate
messages and attachments, and post them via webhook in the corresponding
target channels.

## Hosting

This project is designed to run in any environment that can execute Python
scripts and provide network access.  It should work on free tiers of
Discord bot hosting services such as JustRunMy.App or HeavenCloud (which
offer always‑on containers with environment variable support【431483158432674†L48-L56】).
Set the `DISCORD_TOKEN` as a secret/environment variable in your host's
panel and deploy the code.  Once running, use the commands above to set up
translations in your server.
