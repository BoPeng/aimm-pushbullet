"""Pushbullet: [notification.*] sections, the pushes sent (faked), and errors."""

from __future__ import annotations

from logging import getLogger
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest
import requests  # type: ignore
from ai_marketplace_monitor.ai import AIResponse
from ai_marketplace_monitor.channels import notification_section, supported_channels
from ai_marketplace_monitor.digest import Digest, DigestListing, ItemDigest
from ai_marketplace_monitor.notification import NotificationStatus
from ai_marketplace_monitor.testing import demo_listing
from ai_marketplace_monitor.utils import is_sensitive_key

from aimm_pushbullet import PushbulletError, PushbulletNotificationConfig, channel
from tests.conftest import TOKEN, FakeResponse


def pushbullet(**kwargs: Any) -> PushbulletNotificationConfig:
    return PushbulletNotificationConfig(name="pushbullet", **{"pushbullet_token": TOKEN, **kwargs})


# ------------------------------------------------------------------------------ sections


def test_the_plugin_is_registered() -> None:
    assert supported_channels["pushbullet"] is PushbulletNotificationConfig


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("pushbullet", {"pushbullet_token": TOKEN}),  # by its name
        ("phone", {"type": "pushbullet", "pushbullet_token": TOKEN}),
        ("phone", {"pushbullet_token": TOKEN}),  # by its options
    ],
)
def test_the_sections_of_pushbullet(name: str, values: Dict[str, Any]) -> None:
    section = notification_section(name, values)
    assert isinstance(section, PushbulletNotificationConfig)
    assert section.pushbullet_token == TOKEN


def test_the_token_is_a_secret() -> None:
    # a tenant file may not set it
    assert is_sensitive_key("pushbullet_token")


def test_token_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PUSHBULLET_TOKEN", f" {TOKEN} ")
    config = PushbulletNotificationConfig(name="p", pushbullet_token="${PUSHBULLET_TOKEN}")
    assert config.pushbullet_token == TOKEN


def test_an_unset_token_variable_sends_nothing() -> None:
    with pytest.warns(UserWarning, match="PUSHBULLET_TOKEN"):
        config = PushbulletNotificationConfig(name="p", pushbullet_token="${PUSHBULLET_TOKEN}")
    assert not config._has_required_fields()
    assert config.send_message_with_retry("t", "m") is False


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"pushbullet_token": " "}, "non-empty pushbullet_token"),
        ({"pushbullet_proxy": "proxy.example"}, "proxy URL"),
    ],
)
def test_invalid_settings(fields: Dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        pushbullet(**fields)


def test_messages_are_plain_text() -> None:
    assert pushbullet(message_format="markdown").message_format == "plain_text"


def test_guidance() -> None:
    assert PushbulletNotificationConfig.display_name == "Pushbullet"
    assert "Pushbullet" in PushbulletNotificationConfig.type_description
    starter = PushbulletNotificationConfig.starter_config("phone")
    assert starter.startswith("[notification.phone]\n")
    assert 'pushbullet_token = "${PUSHBULLET_TOKEN}"' in starter
    guide = PushbulletNotificationConfig.option_help()
    assert "Create Access Token" in guide["pushbullet_token"]
    assert set(guide) == {"pushbullet_token", "pushbullet_proxy"}


# ------------------------------------------------------------------------------ pushes


def test_a_note(posts: List[Dict[str, Any]]) -> None:
    assert pushbullet().send_message("New listing", "A bike for $50") is True
    (call,) = posts
    assert call["url"] == "https://api.pushbullet.com/v2/pushes"
    assert call["headers"] == {"Access-Token": TOKEN}
    assert call["json"] == {
        "type": "note",
        "title": "New listing",
        "body": "A bike for $50\n\nSent by https://github.com/BoPeng/ai-marketplace-monitor",
    }
    assert call["proxies"] is None
    assert call["timeout"] == 10


def test_through_a_proxy(posts: List[Dict[str, Any]]) -> None:
    pushbullet(pushbullet_proxy="http://proxy.example:3128").send_message("t", "m")
    assert posts[0]["proxies"] == {
        "http": "http://proxy.example:3128",
        "https": "http://proxy.example:3128",
    }


def test_listings_are_a_link_push_to_the_first(posts: List[Dict[str, Any]]) -> None:
    listings = [
        demo_listing("7", "Trek Domane", name="bike"),
        demo_listing("8", "Giant TCR", name="bike"),
    ]
    assert pushbullet().notify(
        listings,
        [
            AIResponse(score=5, comment="Great match"),
            AIResponse(score=4, comment="Good"),
        ],
        [NotificationStatus.NOT_NOTIFIED] * 2,
    )
    (call,) = posts
    push = call["json"]
    assert push["type"] == "link"
    assert push["url"] == "https://demo.example/item/7"
    assert push["title"] == "Found 2 new bikes from demo"
    # plain text, with every listing's link
    assert "[Great deal (5)] Trek Domane\n" in push["body"]
    assert "https://demo.example/item/8\n" in push["body"]
    assert "**" not in push["body"]


def test_the_digest_is_short_and_plain(posts: List[Dict[str, Any]]) -> None:
    match = DigestListing(
        title="Trek Domane",
        price="$500",
        url="https://demo.example/item/7",
        location="Houston",
        item="bike",
        time=0,
        rating=5,
    )
    total = ItemDigest("all", searches=3, notified=[match])
    assert pushbullet().send_digest(Digest(0, 86400, total, [ItemDigest("bike")]))
    push = posts[0]["json"]
    assert push["type"] == "note"
    assert push["title"] == "AI Marketplace Monitor daily digest: 1 match"
    assert "[5] Trek Domane" in push["body"] and "](" not in push["body"]


# ------------------------------------------------------------------------------ errors


@pytest.mark.parametrize(
    ("response", "detail"),
    [
        (
            FakeResponse(401, {"error": {"message": "Access token is missing or invalid."}}),
            "(401): Access token is missing or invalid.",
        ),
        (FakeResponse(429, {"error": {"message": "rate limited"}}), "rate limited"),
        (FakeResponse(502, text=f"proxy echoed {TOKEN}"), "proxy echoed <redacted>"),
        (FakeResponse(500), "no details"),
    ],
)
def test_a_refused_push_raises_without_the_token(
    monkeypatch: pytest.MonkeyPatch, response: FakeResponse, detail: str
) -> None:
    monkeypatch.setattr(channel.requests, "post", lambda url, **kwargs: response)
    with pytest.raises(PushbulletError) as e:
        pushbullet().send_message("t", "m")
    assert detail in str(e.value)
    assert TOKEN not in str(e.value)


def test_a_connection_error_does_not_show_the_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(url: str, **kwargs: Any) -> None:
        raise requests.ConnectionError(f"cannot connect, headers {kwargs['headers']}")

    monkeypatch.setattr(channel.requests, "post", fail)
    with pytest.raises(PushbulletError, match="Could not reach Pushbullet") as e:
        pushbullet().send_message("t", "m")
    assert TOKEN not in str(e.value)
    assert e.value.__suppress_context__


def test_failed_pushes_are_retried_and_reported(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    post = MagicMock(return_value=FakeResponse(401, {"error": {"message": f"bad {TOKEN}"}}))
    monkeypatch.setattr(channel.requests, "post", post)
    with caplog.at_level("DEBUG"):
        sent = pushbullet(max_retries=2, retry_delay=0).send_message_with_retry(
            "t", "m", logger=getLogger("test")
        )
    assert sent is False
    assert post.call_count == 2
    assert "Max retries reached" in caplog.text
    assert TOKEN not in caplog.text
