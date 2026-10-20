"""Pushbullet through aimm's engine: the demo marketplace and AI, notified by a faked push.

The base config has the Pushbullet section with the token; the tenant's file has its item and
its ``[user]``.
"""

from __future__ import annotations

from typing import Any, Dict, List

import pytest
from ai_marketplace_monitor.engine import Engine, EngineOptions, MemorySource
from ai_marketplace_monitor.evaluations import NOTIFIED, REJECTED, iter_evaluations
from ai_marketplace_monitor.seller import Seller
from ai_marketplace_monitor.testing import (
    DemoAI,
    DemoMarketplace,
    MemoryStore,
    demo_listing,
    install_demo_providers,
)

from tests.conftest import TOKEN

FAST: Dict[str, Any] = {
    "poll_interval": 0,
    "notify_settle": 0.005,
    "retry_delay": 0.005,
    "idle_wait": 0.02,
}


def stock(engine: Engine) -> None:
    for marketplace in engine.instances(DemoMarketplace):
        found = [demo_listing("1", "Trek road bike"), demo_listing("2", "Rusty bike")]
        marketplace.results = {"bike": found}
        for listing in found:
            marketplace.details[listing.id] = demo_listing(
                listing.id,
                listing.title,
                description="Good.",
                seller_id=f"s{listing.id}",
            )
            marketplace.sellers[f"s{listing.id}"] = Seller(id=f"s{listing.id}", name="Pat")


async def test_a_tenant_is_notified_through_pushbullet(
    monkeypatch: pytest.MonkeyPatch, posts: List[Dict[str, Any]]
) -> None:
    install_demo_providers(monkeypatch)
    monkeypatch.setenv("PUSHBULLET_TOKEN", TOKEN)
    base = {
        "monitor": {"tenant_sections": ["item", "user"]},
        "marketplace": {"demo": {"search_city": "houston"}},
        "ai": {"demo": {}},
        "notification": {
            "phone": {"type": "pushbullet", "pushbullet_token": "${PUSHBULLET_TOKEN}"}
        },
    }
    source = MemorySource(base)
    source.set("alice", {"item": {"bike": {"search_phrases": "bike"}}, "user": {}})
    engine = Engine(source, EngineOptions(**FAST), store=MemoryStore())
    engine.open()
    assert engine.errors == {}
    stock(engine)
    # the first listing rated is a great match, the other is not
    ai = engine.instances(DemoAI)[0]
    ai.answers = ["Rating 5: Great match.", "Rating 1: No."]
    await engine.start()
    await engine.drain()

    records = {r.id: r.stage for r in iter_evaluations(engine.tenants["alice"].store)}
    assert sorted(records.values()) == sorted([NOTIFIED, REJECTED])
    (call,) = posts
    assert call["headers"] == {"Access-Token": TOKEN}
    push = call["json"]
    assert push["title"] == "Found 1 new bike from demo"
    notified = next(i for i, stage in records.items() if stage == NOTIFIED)
    assert push["type"] == "link"
    assert push["url"] == f"https://demo.example/item/{notified}"
    assert "Great match" in push["body"]
    await engine.stop()
