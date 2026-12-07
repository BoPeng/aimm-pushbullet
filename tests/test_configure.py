"""The configure chat's Pushbullet tools: check the token and send a test, with the API faked."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import pytest

from aimm_pushbullet import PushbulletNotificationConfig
from aimm_pushbullet import configure as cfg
from tests.conftest import TOKEN, FakeResponse

ME = FakeResponse(200, {"iden": "u1", "name": "Ann Lee", "email": "ann@example.com"})
DEVICES = FakeResponse(
    200,
    {
        "devices": [
            {"iden": "d1", "nickname": "Pixel", "type": "android", "active": True},
            {"iden": "d2", "model": "Chrome", "type": "chrome", "active": True},
            {"iden": "d3", "nickname": "Old", "active": True, "pushable": False},
        ]
    },
)


class FakeGets:
    """Pushbullet's answers to GETs, in order, and each request."""

    def __init__(self) -> None:
        self.answers: List[Any] = []
        self.requests: List[Dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.requests.append({"url": url, **kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def gets(monkeypatch: pytest.MonkeyPatch) -> FakeGets:
    fake = FakeGets()
    monkeypatch.setattr(cfg.requests, "get", fake.get)
    return fake


def test_the_tools_and_playbook_are_offered() -> None:
    tools = {t["name"]: t for t in PushbulletNotificationConfig.configure_tools("pushbullet")}
    assert set(tools) == {"list_devices", "send_test"}
    assert "confirm" not in tools["list_devices"] and tools["send_test"]["confirm"]
    text = PushbulletNotificationConfig.playbook("notification")
    assert "pushbullet.list_devices" in text and "PUSHBULLET_TOKEN" in text
    assert PushbulletNotificationConfig.playbook("ai") == ""


def test_list_devices_names_the_account_and_its_devices(gets: FakeGets) -> None:
    gets.answers += [ME, DEVICES]
    result = cfg.list_devices({"pushbullet_token": TOKEN})
    # the account's name, not its email address
    assert result == {
        "account": "Ann Lee",
        "devices": [
            {"nickname": "Pixel", "iden": "d1", "type": "android"},
            {"nickname": "Chrome", "iden": "d2", "type": "chrome"},
        ],
    }
    assert [r["url"].rsplit("/", 1)[-1] for r in gets.requests] == ["me", "devices"]
    assert gets.requests[0]["headers"] == {"Access-Token": TOKEN}
    assert gets.requests[1]["params"] == {"active": "true"}
    assert gets.requests[0]["proxies"] is None


def test_the_token_comes_from_the_environment_and_the_proxy_is_used(
    gets: FakeGets, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="PUSHBULLET_TOKEN"):
        cfg.list_devices({})
    monkeypatch.setenv("PUSHBULLET_TOKEN", TOKEN)
    gets.answers += [ME, FakeResponse(200, {"devices": []})]
    result = cfg.list_devices({"pushbullet_proxy": "http://proxy.example:3128"})
    assert result["devices"] == [] and "no device" in result["hint"]
    assert gets.requests[0]["headers"] == {"Access-Token": TOKEN}
    assert gets.requests[0]["proxies"]["https"] == "http://proxy.example:3128"


def test_a_refused_token_is_explained_without_showing_it(gets: FakeGets) -> None:
    import requests  # type: ignore

    gets.answers.append(
        FakeResponse(401, {"error": {"message": f"Account not active, token {TOKEN}"}})
    )
    with pytest.raises(RuntimeError, match="refused the access token") as e:
        cfg.list_devices({"pushbullet_token": TOKEN})
    assert TOKEN not in str(e.value) and "Account not active" in str(e.value)
    gets.answers.append(requests.ConnectionError(f"header Access-Token: {TOKEN}"))
    with pytest.raises(RuntimeError, match="Could not reach") as e:
        cfg.list_devices({"pushbullet_token": TOKEN})
    assert TOKEN not in str(e.value)
    gets.answers.append(FakeResponse(503, text="busy"))
    with pytest.raises(RuntimeError, match="503"):
        cfg.list_devices({"pushbullet_token": TOKEN})


def test_send_test_sends_through_the_channel(posts: List[Dict[str, Any]]) -> None:
    assert cfg.send_test({"pushbullet_token": TOKEN}) == {"sent": True}
    assert posts[0]["json"]["type"] == "note" and "test push" in posts[0]["json"]["body"]
    assert posts[0]["headers"] == {"Access-Token": TOKEN}


# --- through aimm-configure -------------------------------------------------------------------


async def test_the_configure_chat_runs_the_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    gets: FakeGets,
    posts: List[Dict[str, Any]],
) -> None:
    configure = pytest.importorskip("aimm_configure")
    monkeypatch.setenv("PUSHBULLET_TOKEN", TOKEN)
    path = tmp_path / "config.toml"
    path.write_text(
        '[notification.pushbullet]\ntype = "pushbullet"\n'
        'pushbullet_token = "${PUSHBULLET_TOKEN}"\n[user]\nemail = "ann@example.com"\n'
    )

    class Yes:
        async def say(self, text: str, kind: str = "info") -> None:
            pass

        async def ask(self, prompt: str) -> str:
            raise EOFError

        async def confirm(self, prompt: str) -> bool:
            return True

    tools = configure.ConfigTools(path, ui=Yes())
    assert {"pushbullet.list_devices", "pushbullet.send_test"} <= set(tools.plugin_tools)
    gets.answers += [ME, DEVICES]
    result = await tools.call("pushbullet.list_devices", {})
    assert result["account"] == "Ann Lee" and len(result["devices"]) == 2
    assert gets.requests[0]["headers"] == {"Access-Token": TOKEN}

    assert (await tools.call("pushbullet.send_test", {}))["sent"] is True
    assert (await configure.ConfigTools(path).call("pushbullet.send_test", {}))["confirm_required"]
    assert len(posts) == 1

    gets.answers.append(FakeResponse(401, {"error": {"message": "Access token is missing"}}))
    assert "refused the access token" in (await tools.call("pushbullet.list_devices", {}))["error"]

    guide = tools.guide("notification")
    assert "pushbullet.list_devices" in guide["tools"]
    assert "pushbullet.list_devices" in guide["playbook"]
