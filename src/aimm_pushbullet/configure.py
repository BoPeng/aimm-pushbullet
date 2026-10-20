"""The tools and playbook text this channel adds to aimm's configure chat.

aimm-configure calls ``PushbulletNotificationConfig.configure_tools`` and ``playbook``; the
tools are plain dicts, so this module needs no import of aimm-configure. Each ``run`` gets the
values in effect of the section (with ``[user]``'s values under it, ``${VAR}`` read) and finds
values for the AI to set; it never changes the configuration.
"""

import os
from dataclasses import fields
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Type

import requests  # type: ignore

if TYPE_CHECKING:
    from .channel import PushbulletNotificationConfig

API_URL = "https://api.pushbullet.com/v2"
TEST_TITLE = "AI Marketplace Monitor test"
TEST_MESSAGE = (
    "This is a test push from AI Marketplace Monitor. If you can read it, Pushbullet "
    "notifications work."
)


def _cls() -> Type["PushbulletNotificationConfig"]:
    from .channel import PushbulletNotificationConfig

    return PushbulletNotificationConfig


def channel(section: Mapping[str, Any]) -> "PushbulletNotificationConfig":
    """The channel of a section's values; the token from PUSHBULLET_TOKEN if it has none."""
    from .channel import TOKEN_ENV

    cls = _cls()
    allowed = {f.name for f in fields(cls)} - {"name"}
    values = {k: v for k, v in section.items() if k in allowed and v is not None}
    if not values.get("pushbullet_token"):
        values["pushbullet_token"] = os.environ.get(TOKEN_ENV) or None
    if not values.get("pushbullet_token"):
        raise ValueError(
            f'There is no access token: set pushbullet_token (e.g. "${{{TOKEN_ENV}}}") or the '
            f"environment variable {TOKEN_ENV}; create one at https://www.pushbullet.com, "
            "Settings > Account > Create Access Token."
        )
    return cls.from_section("pushbullet", values)


def _get(push: "PushbulletNotificationConfig", path: str, **params: str) -> Any:
    """GET a Pushbullet resource with the section's token (and proxy)."""
    from .channel import TIMEOUT, PushbulletError, _error_detail

    assert push.pushbullet_token is not None
    proxies = (
        {"http": push.pushbullet_proxy, "https": push.pushbullet_proxy}
        if push.pushbullet_proxy
        else None
    )
    try:
        response = requests.get(
            f"{API_URL}/{path}",
            params=params or None,
            headers={"Access-Token": push.pushbullet_token},
            proxies=proxies,
            timeout=TIMEOUT,
        )
    except requests.RequestException as e:
        # from None: the request's own error is not kept (nor its headers)
        raise PushbulletError(f"Could not reach Pushbullet: {push._redact(str(e))}") from None
    if response.status_code in (401, 403):
        raise PushbulletError(
            f"Pushbullet refused the access token ({response.status_code}): "
            f"{push._redact(_error_detail(response))}. The token may be wrong or revoked, or "
            "the account inactive: sign in at https://www.pushbullet.com and create a new "
            "token under Settings > Account."
        )
    if not response.ok:
        raise PushbulletError(
            f"Pushbullet answered {response.status_code}: "
            f"{push._redact(_error_detail(response))}"
        )
    try:
        return response.json()
    except ValueError:
        raise PushbulletError("Pushbullet's answer is not JSON.") from None


def list_devices(section: Mapping[str, Any]) -> Dict[str, Any]:
    """The account the token belongs to, and its active devices: a check of the token."""
    push = channel(section)
    me = _get(push, "users/me") or {}
    listed = (_get(push, "devices", active="true") or {}).get("devices") or []
    devices = [
        {
            "nickname": d.get("nickname") or d.get("model") or d.get("type") or "",
            "iden": d.get("iden", ""),
            "type": d.get("type", ""),
        }
        for d in listed
        if isinstance(d, Mapping) and d.get("active", True) and d.get("pushable", True)
    ]
    result: Dict[str, Any] = {"account": me.get("name", ""), "devices": devices}
    if not devices:
        result["hint"] = (
            "The token works, but the account has no device to push to: install the "
            "Pushbullet app or browser extension and sign in."
        )
    return result


def send_test(section: Mapping[str, Any]) -> Dict[str, Any]:
    """Send a test push to every device of the account, through the channel's own code."""
    channel(section).send_message(TEST_TITLE, TEST_MESSAGE)
    return {"sent": True}


def tools(provider: str) -> List[Dict[str, Any]]:
    return [
        {
            "name": "list_devices",
            "help": (
                "Check the Pushbullet access token: the account's name and its devices "
                "(nickname, iden). Pushes go to every device."
            ),
            "args": {},
            "run": list_devices,
        },
        {
            "name": "send_test",
            "help": "Send a test push to the account's devices, to check the setup.",
            "args": {},
            "run": send_test,
            "confirm": "Send a test Pushbullet push to your devices?",
        },
    ]


def playbook(kind: str) -> str:
    from .channel import TOKEN_ENV

    if kind != "notification":
        return ""
    return (
        "- The access token: the user signs in at https://www.pushbullet.com, opens Settings > "
        "Account and clicks Create Access Token, and puts it in the environment variable "
        f'{TOKEN_ENV}; the section has pushbullet_token = "${{{TOKEN_ENV}}}". There is no '
        "[user] value: pushes go to every device of the token's account.\n"
        "- Check the token with pushbullet.list_devices (a 401 means a wrong or revoked "
        "token), then offer pushbullet.send_test: an account Pushbullet deems inactive can "
        "still list its devices but have its pushes refused (401), which only a push shows."
    )
