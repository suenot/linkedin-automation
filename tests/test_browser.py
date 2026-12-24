"""The composer and the page requests in the real browser, against an invented page. Nothing leaves this computer.

Run with LINKEDIN_AUTOMATION_BROWSER_TESTS=1.
"""

import asyncio
from functools import partial
import os
import time

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import Error as PageError, Response
import pytest

from inbox_automation import InboxError
from inbox_automation.browser import browser_session

from fake import ME, Page, raw_message
from linkedin_automation import client as linkedin
from linkedin_automation.client import FETCH, LinkedIn

pytestmark = pytest.mark.skipif(not os.environ.get("LINKEDIN_AUTOMATION_BROWSER_TESTS"), reason="needs the browser")
OWNER = f"urn%3Ali%3Afsd_profile%3A{ME}"
HTML = f"""<!doctype html><title>Messages</title><p class="msg-conversation-listitem">Ann</p>
<div class="msg-form__contenteditable" contenteditable="true" role="textbox"></div>
<button class="msg-form__send-button" type="submit" disabled>Send</button>
<script>
const field = document.querySelector('.msg-form__contenteditable'), send = document.querySelector('button');
if (location.search === '?draft') field.textContent = 'unsent';
field.addEventListener('input', () => send.disabled = !field.innerText.trim());
send.onclick = () => fetch('/voyager/api/voyagerMessagingDashMessengerMessages?action=createMessage', {{method: 'POST', body: field.innerText}});
fetch('/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerConversations.aa&variables=(mailboxUrn:{OWNER})');
fetch('/voyager/api/voyagerMessagingGraphQL/graphql?queryId=messengerMessages.cc&variables=(deliveredAt:7,conversationUrn:urn%3Ali%3Amsg_conversation%3A%28{OWNER}%2C2-first%29,countBefore:20,countAfter:0)');
</script>"""


async def test_read_and_send_in_the_real_browser(tmp_path, monkeypatch):
    fake, posted = Page({"2-conversation==": [raw_message(1, 1000, text="hello")]}), []
    unnamed, lost = "accepted without a name", []

    async def stall(request):
        answer = web.StreamResponse(headers={"access-control-allow-origin": "https://www.linkedin.com", "access-control-allow-credentials": "true", "content-length": "10"})
        await answer.prepare(request)
        await answer.write(b"half")
        await asyncio.sleep(5)
        return answer

    app = web.Application()
    app.router.add_route("*", "/stall", stall)

    async def answer(route):
        url = route.request.url
        if url.endswith("/stall"):
            await route.continue_()  # to the invented server on this computer
        elif "graphql" in url:
            await route.fulfill(json=fake.answer(url))
        elif "createMessage" in url:
            posted.append(route.request.post_data)
            if posted[-1] == unnamed and not lost:
                fake.mailbox["2-conversation=="].append(raw_message(3, int(time.time() * 1000), ME, unnamed))
            await route.fulfill(json={"value": {} if posted[-1] == unnamed else raw_message(2, 2000, ME)})
        else:
            await route.fulfill(content_type="text/html", body=HTML)

    (tmp_path / "profile").mkdir()
    async with TestServer(app) as server, browser_session(tmp_path / "profile") as context:
        await context.route("**/*", answer)
        client = await LinkedIn(context, timeout=10).open()
        assert client.name == "Max Owner" and "Ann" in await client.shown()
        assert [m["text"] for m in await client.messages("2-conversation==")] == ["hello"]
        with pytest.raises(PageError):  # an answer that stops halfway does not hold the page
            await asyncio.wait_for(client.page.evaluate(FETCH, [str(server.make_url("/stall")), {}, 500]), 4)
        assert await client.send("2-conversation==", "dry", None) is None and posted == []
        boundary = []
        text = "Привет, Ann\n\nsecond line \U0001f334"
        sent = await client.send("2-conversation==", text, lambda: boundary.append(len(posted)))
        assert sent["id"] == "2000.2-m2" and boundary == [0] and len(posted) == 1
        assert posted[0].split() == text.split()
        sent = await client.send("2-conversation==", unnamed, lambda: None)
        assert sent["id"].endswith(".2-m3") and sent["created_at"] and len(posted) == 2
        # The answer stops halfway and the conversation shows nothing new: the same words sent a moment ago are not this message.
        lost.append(True)
        with monkeypatch.context() as patch:
            patch.setattr(linkedin, "ANSWER_WITHIN", 2)
            patch.setattr(linkedin, "accepted_message", partial(linkedin.accepted_message, within=0.1))
            patch.setattr(Response, "body", lambda _: asyncio.sleep(60))
            with pytest.raises(InboxError) as failure:
                await asyncio.wait_for(client.send("2-conversation==", unnamed, lambda: None), 30)
        assert (failure.value.code, failure.value.exit_code) == ("SUBMISSION_UNCERTAIN", 4) and len(posted) == 3
        with pytest.raises(InboxError) as failure:
            await _draft(client)
        assert failure.value.code == "DRAFT_PRESENT"


async def _draft(client):
    goto = client.page.goto
    client.page.goto = lambda url, **options: goto(url + "?draft", **options)
    try:
        await client.send("2-conversation==", "x", None)
    finally:
        client.page.goto = goto
