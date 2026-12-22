"""The composer and the page requests in the real browser, against an invented page. Nothing leaves this computer.

Run with LINKEDIN_AUTOMATION_BROWSER_TESTS=1.
"""

import json
import os

import pytest

from fake import ME, Page, raw_message
from linkedin_automation.browser import browser_session
from linkedin_automation.client import LinkedIn
from linkedin_automation.errors import PublishError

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


async def test_read_and_send_in_the_real_browser(tmp_path):
    fake, posted = Page({"2-conversation==": [raw_message(1, 1000, text="hello")]}), []

    async def answer(route):
        url = route.request.url
        if "graphql" in url:
            await route.fulfill(json=fake.answer(url))
        elif "createMessage" in url:
            posted.append(route.request.post_data)
            await route.fulfill(json={"value": raw_message(2, 2000, ME)})
        else:
            await route.fulfill(content_type="text/html", body=HTML)

    (tmp_path / "profile").mkdir()
    async with browser_session(tmp_path / "profile") as context:
        await context.route("**/*", answer)
        client = await LinkedIn(context, timeout=10).open()
        assert client.name == "Max Owner" and "Ann" in await client.shown()
        assert [m["text"] for m in await client.messages("2-conversation==")] == ["hello"]
        assert await client.send("2-conversation==", "dry", None) is None and posted == []
        boundary = []
        text = "Привет, Ann\n\nsecond line \U0001f334"
        sent = await client.send("2-conversation==", text, lambda: boundary.append(len(posted)))
        assert sent["id"] == "2000.2-m2" and boundary == [0] and len(posted) == 1
        assert posted[0].split() == text.split()
        with pytest.raises(PublishError) as failure:
            await _draft(client)
        assert failure.value.code == "DRAFT_PRESENT"


async def _draft(client):
    goto = client.page.goto
    client.page.goto = lambda url, **options: goto(url + "?draft", **options)
    try:
        await client.send("2-conversation==", "x", None)
    finally:
        client.page.goto = goto
