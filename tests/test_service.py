"""LinkedIn's client behind the shared service: the HTTP answers Vasya relies on."""

import asyncio
from contextlib import asynccontextmanager

import pytest
from aiohttp.test_utils import TestClient, TestServer
from inbox_automation import service as module
from inbox_automation.service import Service, application
from inbox_automation.state import State

from fake import ANN, Context, Page, raw_message
from linkedin_automation.network import NETWORK

TOKEN = "t" * 32


@pytest.fixture
async def api(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "LOOK_EVERY", 0.01)
    page = Page({"2-conversation==": [raw_message(1, 1000)]})

    @asynccontextmanager
    async def session(profile, headless=True):
        yield Context(page)

    service = Service(NETWORK, State(tmp_path / "state"), session)
    async with TestClient(TestServer(application(service, TOKEN)), headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        client.page = page
        yield client


async def ready(api):
    async with asyncio.timeout(5):
        while True:
            accounts = (await (await api.get("/accounts")).json())["accounts"]
            if accounts and accounts[0]["status"] not in {"signing_in", "starting"}:
                return accounts[0]
            await asyncio.sleep(0.01)


async def test_sign_in_read_live_and_forget(api):
    added = await api.post("/accounts")
    assert added.status == 202 and (await added.json())["account"] == "linkedin-1"
    assert await ready(api) == {"account": "linkedin-1", "name": "Max Owner", "handle": "max-owner", "status": "ready", "error": None}
    path = "/accounts/linkedin-1/conversations"
    assert (await (await api.get(path)).json())["conversations"][0]["id"] == "2-conversation=="
    assert len((await (await api.get(path + "/2-conversation==/messages?limit=5")).json())["messages"]) == 1
    start = await (await api.get("/events")).json()
    await asyncio.sleep(0.1)
    api.page.mailbox["2-conversation=="] += [raw_message(2, 2000, ANN, "one"), raw_message(3, 3000, ANN, "two")]
    api.page.title = "changed"
    found, cursor = [], start["cursor"]
    async with asyncio.timeout(5):
        while len(found) < 2:
            news = await (await api.get("/events", params={"after": cursor, "wait": 5})).json()
            found, cursor = found + news["events"], news["cursor"]
    assert [e["message"]["text"] for e in found] == ["one", "two"]
    assert (await api.delete("/accounts/linkedin-1")).status == 200
    assert (await (await api.get("/accounts")).json())["accounts"] == []


async def test_a_signed_out_page_waits_for_the_owner(api):
    await api.post("/accounts")
    await ready(api)
    api.page.url = "https://www.linkedin.com/login"
    async with asyncio.timeout(5):
        while (await ready(api))["status"] == "ready":
            await asyncio.sleep(0.01)
    assert (await ready(api))["status"] == "signed_out"
