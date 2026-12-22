"""Invented LinkedIn answers in the shape the real page receives, and a fake page that serves them."""

import json
import re
from urllib.parse import unquote

ME, ANN = "ACoAAme", "ACoAAann"
BASE = "https://www.linkedin.com/voyager/api/voyagerMessagingGraphQL/graphql?queryId="


def person(member, first, last, slug):
    return {"hostIdentityUrn": f"urn:li:fsd_profile:{member}", "participantType": {"organization": None, "member": {
        "firstName": {"text": first}, "lastName": {"text": last}, "profileUrl": f"https://www.linkedin.com/in/{slug}"}}}


PEOPLE = {ME: person(ME, "Max", "Owner", "max-owner"), ANN: person(ANN, "Ann", "Lee", "ann-lee")}


def raw_message(number, at, sender=ANN, text="hi", **extra):
    return {"entityUrn": f"urn:li:msg_message:(urn:li:fsd_profile:{ME},2-m{number})", "deliveredAt": at, "sender": PEOPLE[sender],
            "body": {"text": text}, "messageBodyRenderFormat": "DEFAULT", "renderContent": [], **extra}


def raw_conversation(name, messages, **extra):
    return {"entityUrn": f"urn:li:msg_conversation:(urn:li:fsd_profile:{ME},{name})", "conversationParticipants": [PEOPLE[ANN], PEOPLE[ME]],
            "unreadCount": 1, "lastActivityAt": messages[-1]["deliveredAt"], "categories": ["INBOX", "PRIMARY_INBOX"], "title": None,
            "groupChat": False, "disabledFeatures": [], "messages": {"elements": messages[-1:]}, **extra}


class Request:
    method = "GET"

    async def all_headers(self):
        return {"csrf-token": "ajax:1", "cookie": "secret", "accept": "application/graphql"}


class Response:
    status, request = 200, Request()

    def __init__(self, url, body):
        self.url, self._body = url, body

    async def body(self):
        return json.dumps(self._body).encode()


class Page:
    """Answers like LinkedIn: 20 conversations a page, history up to and including a time."""

    def __init__(self, mailbox, url="https://www.linkedin.com/messaging/thread/x/"):
        self.mailbox, self.url, self.asked, self.status, self.listener, self.title = mailbox, url, [], 200, None, "t"

    async def route(self, *_):
        pass

    def on(self, _, listener):
        self.listener = listener

    async def goto(self, *_, **__):
        urn = f"urn%3Ali%3Amsg_conversation%3A%28urn%3Ali%3Afsd_profile%3A{ME}%2C2-first%29"
        for url in (f"{BASE}messengerConversations.aa&variables=(mailboxUrn:urn%3Ali%3Afsd_profile%3A{ME})",
                    f"{BASE}messengerConversations.bb&variables=(query:(predicateUnions:List((conversationCategoryPredicate:(category:PRIMARY_INBOX)))),count:20,mailboxUrn:urn%3Ali%3Afsd_profile%3A{ME},lastUpdatedBefore:5)",
                    f"{BASE}messengerMessages.cc&variables=(deliveredAt:7,conversationUrn:{urn},countBefore:20,countAfter:0)"):
            self.listener(Response(url, self.answer(url)))

    async def evaluate(self, script, argument=None):
        if argument is None:
            return self.title
        self.asked.append(argument)
        return [self.status, json.dumps(self.answer(argument[0])) if self.status == 200 else ""]

    def answer(self, url):
        if "messengerConversations" in url:
            found = sorted((raw_conversation(n, m) for n, m in self.mailbox.items()), key=lambda c: -c["lastActivityAt"])
            limit = re.search(r"lastUpdatedBefore:(\d+)", url)
            if limit:
                found = [c for c in found if c["lastActivityAt"] < int(limit[1])]
            return {"data": {"_type": "x", "messengerConversationsBySomething": {"metadata": {}, "elements": found[:20]}}}
        name, at = re.search(r",(2-[^)]*)\)", unquote(url))[1], int(re.search(r"deliveredAt:(\d+)", url)[1])
        count = int(re.search(r"countBefore:(\d+)", url)[1])
        found = [m for m in self.mailbox.get(name, []) if m["deliveredAt"] <= at]
        return {"data": {"messengerMessagesByAnchorTimestamp": {"metadata": {}, "elements": found[-count:]}}}


class Context:
    def __init__(self, page):
        self.pages = [page]

    async def cookies(self, _):
        return [{"name": "li_at", "value": "x"}]
