import asyncio
from contextlib import asynccontextmanager

import pytest
from aiohttp.test_utils import TestClient, TestServer

from fake import ANN, Context, Page, raw_message
from linkedin_automation import service as module
from linkedin_automation.service import Events, Service, application
from linkedin_automation.state import State

TOKEN = "t" * 32


@pytest.fixture
async def api(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "LOOK_EVERY", 0.01)
    page = Page({"2-conversation==": [raw_message(1, 1000)]})

    @asynccontextmanager
    async def session(profile, headless=True):
        yield Context(page)

    service = Service(State(tmp_path / "state"), session)
    async with TestClient(TestServer(application(service, TOKEN)), headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        client.page, client.service = page, service
        yield client


async def ready(api):
    async with asyncio.timeout(5):
        while True:
            accounts = (await (await api.get("/accounts")).json())["accounts"]
            if accounts and accounts[0]["status"] != "signing_in" and accounts[0]["status"] != "starting":
                return accounts[0]
            await asyncio.sleep(0.01)


async def test_every_path_needs_the_token(api):
    for path in ("/health", "/accounts", "/events", "/nothing"):
        assert (await api.get(path, headers={"Authorization": "Bearer wrong"})).status == 401


async def test_sign_in_read_live_and_forget(api):
    added = await api.post("/accounts")
    assert added.status == 202 and (await added.json())["account"] == "linkedin-1"
    assert await ready(api) == {"account": "linkedin-1", "name": "Max Owner", "handle": "max-owner", "status": "ready", "error": None}
    path = "/accounts/linkedin-1/conversations"
    assert (await (await api.get(path)).json())["conversations"][0]["id"] == "2-conversation=="
    assert len((await (await api.get(path + "/2-conversation==/messages?limit=5")).json())["messages"]) == 1
    start = await (await api.get("/events")).json()
    assert start["reset"]
    await asyncio.sleep(0.1)
    api.page.mailbox["2-conversation=="] += [raw_message(2, 2000, ANN, "one"), raw_message(3, 3000, ANN, "two")]
    api.page.title = "changed"
    news = await (await api.get("/events", params={"after": start["cursor"], "wait": 5})).json()
    if len(news["events"]) < 2:
        news["events"] += (await (await api.get("/events", params={"after": news["cursor"], "wait": 5})).json())["events"]
    assert [e["message"]["text"] for e in news["events"]] == ["one", "two"]
    assert (await api.delete("/accounts/linkedin-1")).status == 200
    assert (await (await api.get("/accounts")).json())["accounts"] == []
    assert (await api.get(path)).status == 404


async def test_a_ended_session_stops_and_says_so(api):
    await api.post("/accounts")
    await ready(api)
    api.page.url = "https://www.linkedin.com/login"
    async with asyncio.timeout(5):
        while (await ready(api))["status"] == "ready":
            await asyncio.sleep(0.01)
    assert (await ready(api))["status"] == "signed_out"
    assert (await api.get("/accounts/linkedin-1/conversations")).status == 409


async def test_send_validates_and_reports(api):
    await api.post("/accounts")
    await ready(api)
    path = "/accounts/linkedin-1/conversations/2-conversation==/messages"
    assert (await api.post(path, data="x")).status == 400
    assert (await api.post(path, json={"text": " ", "request_id": "r"})).status == 400
    sent = []

    async def fake_send(conversation, text, before_send):
        before_send()
        sent.append(text)
        return {"id": "9.2-m9", "created_at": None}

    api.service.boxes["linkedin-1"].client.send = fake_send
    for _ in range(2):
        answer = await api.post(path, json={"text": "hello", "request_id": "r1"})
        assert answer.status == 200 and (await answer.json())["message"]["id"] == "9.2-m9"
    assert sent == ["hello"]


async def test_event_cursor():
    events = Events(size=2)
    start = (await events.after("", 0))["cursor"]
    assert await events.after(start, 0.01) == {"events": [], "cursor": start, "reset": False}
    for number in range(2):
        await events.add({"n": number})
    assert [e["n"] for e in (await events.after(start, 0))["events"]] == [0, 1]
    await events.add({"n": 2})
    assert (await events.after(start, 0))["reset"]  # the oldest event is gone, so say that something was missed
