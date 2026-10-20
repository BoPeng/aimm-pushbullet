"""A channel that sends pushes through Pushbullet's REST API.

A push goes to every device of the Pushbullet account the access token belongs to. A message
about listings is a link push that opens the first listing; the text lists every listing with
its link. Pushbullet shows plain text, so messages are always plain text.
"""

from dataclasses import dataclass
from logging import Logger
from typing import Any, ClassVar, Dict, List, Mapping, Type

import requests  # type: ignore
from ai_marketplace_monitor.notification import (
    CHANNEL,
    PushNotificationConfig,
    notification_field,
)

PUSHES_URL = "https://api.pushbullet.com/v2/pushes"
PROJECT_URL = "https://github.com/BoPeng/ai-marketplace-monitor"
TOKEN_ENV = "PUSHBULLET_TOKEN"
TIMEOUT = 10


class PushbulletError(RuntimeError):
    """Pushbullet did not accept a push. The message never has the access token."""


@dataclass
class PushbulletNotificationConfig(PushNotificationConfig):
    """Send notifications as Pushbullet pushes."""

    notify_method = "pushbullet"
    display_name = "Pushbullet"
    type_description = "Pushbullet: pushes to your phone and browsers, with an access token"
    required_fields: ClassVar[List[str]] = ["pushbullet_token"]

    pushbullet_token: str | None = notification_field(CHANNEL)
    # a proxy for the requests to Pushbullet, e.g. "http://proxy.example:3128"
    pushbullet_proxy: str | None = notification_field(CHANNEL)

    def handle_pushbullet_token(self: "PushbulletNotificationConfig") -> None:
        if self.pushbullet_token is None:
            return
        if not isinstance(self.pushbullet_token, str) or not self.pushbullet_token.strip():
            # never echo the value: it is a credential
            raise ValueError(
                f'A non-empty pushbullet_token is needed, e.g. pushbullet_token = "${{{TOKEN_ENV}}}".'
            )
        self.pushbullet_token = self.pushbullet_token.strip()

    def handle_pushbullet_proxy(self: "PushbulletNotificationConfig") -> None:
        if self.pushbullet_proxy is None:
            return
        if not isinstance(self.pushbullet_proxy, str) or "://" not in self.pushbullet_proxy:
            raise ValueError(
                'pushbullet_proxy must be a proxy URL such as "http://proxy.example:3128".'
            )
        self.pushbullet_proxy = self.pushbullet_proxy.strip()

    def handle_message_format(self: "PushbulletNotificationConfig") -> None:
        # Pushbullet does not render Markdown
        self.message_format = "plain_text"

    # --- guidance ---------------------------------------------------------------------------

    @classmethod
    def starter_config(cls: Type["PushbulletNotificationConfig"], name: str = "") -> str:
        return (
            f"[notification.{name or 'pushbullet'}]\n"
            'type = "pushbullet"\n'
            f'pushbullet_token = "${{{TOKEN_ENV}}}"\n'
        )

    @classmethod
    def option_help(cls: Type["PushbulletNotificationConfig"]) -> Mapping[str, Any]:
        return {
            "pushbullet_token": (
                "Your Pushbullet access token: sign in at https://www.pushbullet.com, open "
                "Settings > Account and click 'Create Access Token'. Keep it out of the file: "
                f'pushbullet_token = "${{{TOKEN_ENV}}}" reads the environment variable '
                f"{TOKEN_ENV}. Pushes go to every device of that account."
            ),
            "pushbullet_proxy": (
                'A proxy for the requests to Pushbullet, such as "http://proxy.example:3128". '
                "Leave it out to connect directly."
            ),
        }

    @classmethod
    def configure_tools(
        cls: Type["PushbulletNotificationConfig"], provider: str
    ) -> List[Dict[str, Any]]:
        """The tools of aimm's configure chat: check the token, send a test push."""
        from .configure import tools

        return tools(provider)

    @classmethod
    def playbook(cls: Type["PushbulletNotificationConfig"], kind: str) -> str:
        """What the configure chat's playbook says about setting up Pushbullet."""
        from .configure import playbook

        return playbook(kind)

    # --- sending ----------------------------------------------------------------------------

    def push(self: "PushbulletNotificationConfig", title: str, message: str) -> Dict[str, Any]:
        """The push of a message: a link push to the first listing, else a note."""
        body: Dict[str, Any] = {
            "type": "note",
            "title": title,
            "body": f"{message}\n\nSent by {PROJECT_URL}",
        }
        urls = [x.post_url.split("?")[0] for x in self.message_listings if x.post_url]
        if urls:
            body.update(type="link", url=urls[0])
        return body

    def send_message(
        self: "PushbulletNotificationConfig",
        title: str,
        message: str,
        logger: Logger | None = None,
    ) -> bool:
        assert self.pushbullet_token is not None
        proxies = (
            {"http": self.pushbullet_proxy, "https": self.pushbullet_proxy}
            if self.pushbullet_proxy
            else None
        )
        try:
            response = requests.post(
                PUSHES_URL,
                json=self.push(title, message),
                headers={"Access-Token": self.pushbullet_token},
                proxies=proxies,
                timeout=TIMEOUT,
            )
        except requests.RequestException as e:
            # from None: the request's own error is not kept (nor its headers)
            raise PushbulletError(f"Could not reach Pushbullet: {self._redact(str(e))}") from None
        if not response.ok:
            raise PushbulletError(
                f"Pushbullet refused the push ({response.status_code}): "
                f"{self._redact(_error_detail(response))}"
            )
        # aimm logs the message it sent
        return True

    def _redact(self: "PushbulletNotificationConfig", text: str) -> str:
        return text.replace(self.pushbullet_token, "<redacted>") if self.pushbullet_token else text


def _error_detail(response: Any) -> str:
    """What Pushbullet says is wrong: ``{"error": {"message": ...}}``, else the body."""
    try:
        error = response.json().get("error") or {}
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
    except (ValueError, AttributeError):
        pass
    return str(response.text)[:200] or "no details"
