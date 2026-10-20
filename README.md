# aimm-pushbullet

Pushbullet notifications for [AI Marketplace Monitor](https://github.com/BoPeng/ai-marketplace-monitor)
(aimm).

aimm searches marketplaces for the items you describe, has an AI rate the listings it finds,
and tells you about the good ones. This plugin lets aimm tell you through
[Pushbullet](https://www.pushbullet.com): a push to your phone and browsers.

## Install

```bash
pip install aimm-pushbullet
```

## Set up

1. Sign in at [pushbullet.com](https://www.pushbullet.com), open **Settings > Account** and
   click **Create Access Token**.
2. Put the token in the environment variable `PUSHBULLET_TOKEN` (for example in your shell
   profile), and add a section to aimm's config:

```toml
[notification.pushbullet]
type = "pushbullet"
pushbullet_token = "${PUSHBULLET_TOKEN}"
# pushbullet_proxy = "http://proxy.example:3128"   # only if you need a proxy
# digest_at = "08:00"                              # a daily digest at 8 am

[user]
notify_with = ["pushbullet"]   # leave out to be notified through every channel
```

The token belongs in the base config (`~/.ai-marketplace-monitor/config.toml`) or the
environment, never in a tenant's file. Pushes go to every device of the Pushbullet account
the token belongs to, so `[user]` needs nothing of its own for Pushbullet.

## In aimm's configure chat

With [aimm-configure](https://github.com/BoPeng/aimm-configure) installed, the chat checks the
access token with `pushbullet.list_devices` (the account's name and devices), and
`pushbullet.send_test` sends a test push once you agree.

## What you receive

- One push per batch of new, updated or discounted listings. It is a link push: tapping it
  opens the first listing, and its text lists every listing with its price, location, seller,
  link and the AI's comment.
- With `digest_at = "08:00"` in the section, the short daily digest.

Pushbullet shows plain text, so `message_format` is always `plain_text` for this channel.
Retries (`max_retries`, `retry_delay`) and rate limits (`rate_limit_enabled`, ...) are aimm's
shared delivery settings. Errors never show the access token.

## Develop

```bash
uv venv .venv
uv pip install -p .venv/bin/python -e ../aimm -e ../aimm-configure -e . pytest pytest-asyncio mypy types-requests
.venv/bin/python -m pytest
```

## License

AGPL-3.0-or-later. Homepage: https://github.com/BoPeng/aimm-pushbullet
