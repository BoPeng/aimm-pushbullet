"""Fixtures for all tests: no token from the environment, no network, pushes faked."""

from typing import Any, Dict, List

import pytest

TOKEN = "o.FAKEtoken0123456789abcdef"


class FakeResponse:
    """What requests returns: a status, and a JSON body (or text)."""

    def __init__(self, status_code: int = 200, body: Any = None, text: str = "") -> None:
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self._body = body
        self.text = text or ("" if body is None else str(body))

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("no body")
        return self._body


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests set PUSHBULLET_TOKEN themselves."""
    monkeypatch.delenv("PUSHBULLET_TOKEN", raising=False)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """A request a test did not fake fails."""
    import requests  # type: ignore

    def refuse(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(requests.Session, "request", refuse)
    monkeypatch.setattr(requests, "post", refuse)
    monkeypatch.setattr(requests, "get", refuse)


@pytest.fixture
def posts(monkeypatch: pytest.MonkeyPatch) -> List[Dict[str, Any]]:
    """The pushes sent: each request's URL and keyword arguments; Pushbullet accepts them."""
    from aimm_pushbullet import channel

    calls: List[Dict[str, Any]] = []

    def fake_post(url: str, **kwargs: Any) -> FakeResponse:
        calls.append({"url": url, **kwargs})
        return FakeResponse(200, {"active": True, "iden": "ujpah72o0sjAoRtnM0jc"})

    monkeypatch.setattr(channel.requests, "post", fake_post)
    return calls
