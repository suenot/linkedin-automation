"""Messages of one signed-in account, through LinkedIn's own web page.

The page asks LinkedIn for conversations and messages itself. This client watches those requests,
keeps their exact form (query ids change with LinkedIn releases) and repeats them from inside the page
with another conversation or time. A message goes through the page's own composer and one click on Send.
"""

import asyncio
import json
import re
import time
from urllib.parse import quote, unquote, urlparse

from .browser import one
from .errors import PublishError
from .parse import conversation, created, elements, message, participant

ORIGIN = "https://www.linkedin.com"
MESSAGING = ORIGIN + "/messaging/"
GRAPHQL = "/voyager/api/voyagerMessagingGraphQL/graphql"
SIGNED_OUT = re.compile(r"^/(login|uas/|authwall|signup|m/login|checkpoint/(lg|rm)|$)")
CHALLENGE = re.compile(r"^/checkpoint/")
CONVERSATION_ID = re.compile(r"[A-Za-z0-9_=-]{8,200}")
REPEATED_HEADERS = {"accept", "csrf-token", "x-li-lang", "x-li-page-instance", "x-li-track", "x-restli-protocol-version"}
PAGE = 20
FETCH = """async ([url, headers]) => {
  const answer = await fetch(url, {headers, credentials: 'include'});
  return [answer.status, answer.ok ? await answer.text() : ''];
}"""
# What the page shows right now. LinkedIn keeps it current itself, so a change here means "ask again".
SHOWN = """() => document.title + [...document.querySelectorAll('.msg-conversation-listitem')].slice(0, 10).map(e => e.innerText).join('|')"""
SCROLL = """() => {
  for (const [name, end] of [['.msg-conversations-container__conversations-list', 1], ['.msg-s-message-list', -1]])
    for (const e of document.querySelectorAll(name)) e.scrollTop = end * e.scrollHeight;
}"""
# Opening the page marks the first conversation as read and clears the badge; reading must not change the mailbox.
READ_MARKS = re.compile(r"/voyager/api/voyagerMessagingDash(MessengerConversations\?ids=|MessagingBadge)")


def signed_out(url: str) -> PublishError | None:
    path = urlparse(url).path or "/"
    if SIGNED_OUT.search(path):
        return PublishError("SIGNED_OUT", "LinkedIn ended this session; run login again.")
    if CHALLENGE.search(path):
        return PublishError("CHALLENGE", "LinkedIn asks for a verification; run login again and pass it in the window.")
    return None


def conversation_id(value: str) -> str:
    if not isinstance(value, str) or not CONVERSATION_ID.fullmatch(value):
        raise PublishError("INVALID_CONVERSATION", "Take the conversation id from the conversations list.")
    return value


def page_size(limit) -> int:
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise PublishError("INVALID_ARGUMENTS", "Limit must be 1-100.")
    return limit


def before_time(value: str | None) -> int:
    """A message id starts with its time, so the oldest message on screen is the cursor of the next page."""
    if not value:
        return int(time.time() * 1000) + 60_000
    stamp = value.split(".", 1)[0]
    if not stamp.isdigit() or len(stamp) > 15:
        raise PublishError("INVALID_ARGUMENTS", "before must be a message id.")
    return int(stamp)


def replaced(url: str, **values) -> str:
    """The same request with other variables, e.g. deliveredAt:1 -> deliveredAt:2."""
    for name, value in values.items():
        url, count = re.subn(rf"(?<![A-Za-z]){name}:[^,()]+", lambda _: f"{name}:{value}", url)
        if count != 1:
            raise PublishError("PAGE_CHANGED", "LinkedIn changed its message requests; update linkedin-automation.", 3)
    return url


class LinkedIn:
    def __init__(self, context, timeout=45):
        self.context, self.timeout = context, timeout
        self.page, self.me, self.handle, self.name = None, None, "", ""
        self.requests, self.first, self._seen, self._tasks = {}, None, asyncio.Event(), set()

    async def open(self):
        """Open the mailbox and learn who is signed in."""
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        await self.page.route(READ_MARKS, self._keep_unread)
        self.page.on("response", self._watch)
        await self.page.goto(MESSAGING, wait_until="domcontentloaded", timeout=self.timeout * 1000)
        await self._wait(lambda: self.first is not None)
        people = [p for c in self.first for p in c.get("conversationParticipants") or [] if (p.get("hostIdentityUrn") or "").endswith(":" + self.me)]
        if people:
            person = participant(people[0])
            self.handle, self.name = person["handle"], person["name"]
        else:  # an empty mailbox names nobody
            self.handle, self.name = self.me, "LinkedIn"
        return self

    async def _keep_unread(self, route):
        if route.request.method in {"GET", "HEAD", "OPTIONS"}:
            await route.continue_()
        else:
            await route.fulfill(status=200, content_type="application/json", body='{"results":{},"errors":{}}')

    def _watch(self, response):
        task = asyncio.ensure_future(self._learn(response))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _learn(self, response):
        url = response.url
        if urlparse(url).path != GRAPHQL or response.status != 200 or "variables=" not in url:
            return
        kind = None
        if "queryId=messengerConversations." in url:
            kind = "older" if "lastUpdatedBefore:" in url else "inbox" if "syncToken" not in url and "query:" not in url else None
        elif "queryId=messengerMessages." in url and "syncToken" not in url:
            kind = "history" if "deliveredAt:" in url and "countBefore:" in url else "thread" if "variables=(conversationUrn:" in url else None
        if not kind or kind in self.requests:
            return
        try:
            headers = {k: v for k, v in (await response.request.all_headers()).items() if k in REPEATED_HEADERS}
            body = json.loads(await response.body()) if kind == "inbox" else None
        except Exception:
            return  # the page moved on; it will ask again
        self.requests[kind] = (url, headers)
        if kind == "inbox":
            owner = re.search(r"fsd_profile(?::|%3A)([A-Za-z0-9_-]+)", url)
            if owner:
                self.me = owner.group(1)
                self.first = elements(body, "messengerConversations")[0]
        self._seen.set()

    async def _wait(self, ready, optional=False):
        deadline = time.monotonic() + (10 if optional else self.timeout)
        while not ready():
            error = signed_out(self.page.url)
            if error:
                raise error
            if time.monotonic() > deadline:
                if optional:
                    return False
                raise PublishError("PAGE_CHANGED", "LinkedIn's messaging page did not load its conversations.", 3)
            self._seen.clear()
            try:
                await asyncio.wait_for(self._seen.wait(), 0.5)
            except TimeoutError:
                pass
        return True

    async def shown(self) -> str:
        error = signed_out(self.page.url)
        if error:
            raise error
        return await self.page.evaluate(SHOWN)

    async def _learned(self, kind) -> bool:
        """The page asks for older pages when its lists are scrolled."""
        if kind not in self.requests:
            await self.page.evaluate(SCROLL)
        return await self._wait(lambda: kind in self.requests, optional=True)

    async def _ask(self, kind, **values):
        await self._wait(lambda: kind in self.requests)
        url, headers = self.requests[kind]
        status, body = await self.page.evaluate(FETCH, [replaced(url, **values), headers])
        if status in {401, 403}:
            raise PublishError("SIGNED_OUT", "LinkedIn ended this session; run login again.")
        if status == 429:
            raise PublishError("RATE_LIMITED", "LinkedIn asks to slow down; try again later.", 3)
        try:
            return json.loads(body)
        except ValueError:
            raise PublishError("LINKEDIN_ERROR", f"LinkedIn answered with status {status}.", 3) from None

    async def conversations(self, limit=PAGE) -> list[dict]:
        limit, found = page_size(limit), {}
        batch = elements(await self._ask("inbox"), "messengerConversations")[0]
        while batch:
            size = len(found)
            for raw in batch:
                item = conversation(raw, self.me)
                found.setdefault(item["id"], item)
            if len(found) >= limit or len(found) == size:
                break
            oldest = min(c.get("lastActivityAt") or 0 for c in batch)
            if not oldest or not await self._learned("older"):
                break
            batch = elements(await self._ask("older", lastUpdatedBefore=oldest), "messengerConversations")[0]
        return sorted(found.values(), key=lambda c: c["updated_at"] or "", reverse=True)[:limit]

    async def messages(self, conversation: str, limit=PAGE, before: str | None = None) -> list[dict]:
        """Newest first."""
        urn = quote(f"urn:li:msg_conversation:(urn:li:fsd_profile:{self.me},{conversation_id(conversation)})", safe="")
        size, moment = page_size(limit), before_time(before)
        if await self._learned("history"):
            body = await self._ask("history", conversationUrn=urn, deliveredAt=moment, countBefore=size)
        elif before is None:
            body = await self._ask("thread", conversationUrn=urn)
        else:
            return []  # LinkedIn's page has shown no way to older messages yet
        found = {m["id"]: m for m in (message(raw, self.me) for raw in elements(body, "messengerMessages")[0])}
        found.pop(before, None)
        return sorted(found.values(), key=lambda m: int(m["id"].split(".", 1)[0]), reverse=True)[:limit]

    async def send(self, conversation: str, text: str, before_send) -> dict | None:
        """Enter the text and click Send once. Without before_send everything but the click is checked."""
        await self.page.goto(f"{ORIGIN}/messaging/thread/{conversation_id(conversation)}/", wait_until="domcontentloaded", timeout=self.timeout * 1000)
        editor = self.page.locator(".msg-form__contenteditable[contenteditable=true]")
        try:
            await editor.first.wait_for(state="visible", timeout=self.timeout * 1000)
        except Exception:
            raise signed_out(self.page.url) or PublishError("CANNOT_REPLY", "This conversation has no message field.", 3) from None
        await one(editor, "the message field")
        self._same(conversation)
        if await self._typed(editor):
            raise PublishError("DRAFT_PRESENT", "This conversation holds an unsent draft; send or delete it on LinkedIn first.", 3)
        try:
            await editor.click()
            for index, line in enumerate(text.split("\n")):
                if index:
                    await self.page.keyboard.press("Shift+Enter")  # a plain Enter may send
                if line:
                    await self.page.keyboard.insert_text(line)
            await self.page.wait_for_timeout(500)
            if await self._typed(editor) != " ".join(text.split()):
                raise PublishError("TEXT_MISMATCH", "The message field does not hold the requested text.", 3)
            button = await one(self.page.locator("button.msg-form__send-button"), "the Send button")
            if not await button.is_enabled():
                raise PublishError("UI_CHANGED", "The Send button is not active.", 3)
            self._same(conversation)
        except BaseException:
            await self._clear(editor)
            raise
        if before_send is None:
            await self._clear(editor)
            return None
        async with self.page.expect_response(lambda r: r.request.method == "POST" and "MessengerMessages?action=createMessage" in r.url,
                                             timeout=self.timeout * 1000) as answer:
            before_send()
            await button.click()
        response = await answer.value
        if response.status >= 400:
            raise PublishError("SEND_REJECTED", f"LinkedIn answered the send with status {response.status}; look at the conversation.", 4)
        try:
            sent = created(json.loads(await response.body()))
        except Exception:
            sent = None
        # Accepted, but in an unknown form: the id is missing, the message is not.
        return sent or {"id": f"{int(time.time() * 1000)}.", "created_at": None}

    def _same(self, conversation):
        if f"/thread/{conversation}/" not in unquote(self.page.url).split("?")[0].rstrip("/") + "/":
            raise PublishError("CONVERSATION_NOT_FOUND", "LinkedIn opened another conversation.", 3)

    async def _typed(self, editor) -> str:
        return " ".join((await editor.inner_text()).split())

    async def _clear(self, editor):
        try:
            await editor.press("ControlOrMeta+A")
            await editor.press("Backspace")
        except Exception:
            pass
