import pytest

from fake import ANN, ME, Context, Page, raw_conversation, raw_message
from linkedin_automation.client import LinkedIn, replaced, signed_out
from linkedin_automation.errors import PublishError
from linkedin_automation.parse import conversation, created, message


@pytest.fixture
def page():
    mailbox = {f"2-c{n:03}==": [raw_message(n, 1000 + n)] for n in range(1, 46)}
    mailbox["2-long=="] = [raw_message(100 + n, 5000 + n, ME if n % 2 else ANN, f"text {n}") for n in range(30)]
    return Page(mailbox)


async def test_identity_and_paging_through_conversations(page):
    client = await LinkedIn(Context(page), timeout=2).open()
    assert (client.me, client.handle, client.name) == (ME, "max-owner", "Max Owner")
    found = await client.conversations(45)
    assert len(found) == 45 and found[0]["id"] == "2-long==" and found[0]["title"] == "Ann Lee"
    assert len({c["id"] for c in found}) == 45
    assert len(await client.conversations(5)) == 5
    # Cookies stay with the browser; only the request headers LinkedIn's page adds are repeated.
    assert page.asked[0][1] == {"csrf-token": "ajax:1", "accept": "application/graphql"}


async def test_messages_page_back_without_gaps_or_repeats(page):
    client = await LinkedIn(Context(page), timeout=2).open()
    seen, before = [], None
    while batch := await client.messages("2-long==", 11, before):
        seen, before = seen + batch, batch[-1]["id"]
    assert [m["text"] for m in seen] == [f"text {n}" for n in reversed(range(30))]
    assert seen[0]["outgoing"] and not seen[1]["outgoing"]


@pytest.mark.parametrize("status,code", [(401, "SIGNED_OUT"), (429, "RATE_LIMITED"), (500, "LINKEDIN_ERROR")])
async def test_refusals_are_named(page, status, code):
    client = await LinkedIn(Context(page), timeout=2).open()
    page.status = status
    with pytest.raises(PublishError) as failure:
        await client.conversations()
    assert failure.value.code == code


@pytest.mark.parametrize("value", ["", "../feed", "2-a/b/c/d/e", "2-abc),x:(1"])
async def test_a_conversation_id_cannot_change_the_request(page, value):
    client = await LinkedIn(Context(page), timeout=2).open()
    with pytest.raises(PublishError) as failure:
        await client.messages(value)
    assert failure.value.code == "INVALID_CONVERSATION"


def test_signed_out_pages():
    for path, code in (("login", "SIGNED_OUT"), ("uas/login", "SIGNED_OUT"), ("", "SIGNED_OUT"), ("checkpoint/challenge/x", "CHALLENGE")):
        assert signed_out("https://www.linkedin.com/" + path).code == code
    assert signed_out("https://www.linkedin.com/messaging/thread/2-x/") is None


def test_a_changed_request_is_not_guessed():
    with pytest.raises(PublishError) as failure:
        replaced("https://x/?variables=(other:1)", deliveredAt=5)
    assert failure.value.code == "PAGE_CHANGED"


def test_parsing_variants():
    company = {"hostIdentityUrn": "urn:li:fsd_company:7", "participantType": {"organization": {"name": {"text": "Acme"}, "pageUrl": "https://www.linkedin.com/company/acme/"}}}
    raw = raw_message(1, 1700000000123, renderContent=[{"file": {"name": "a.pdf"}, "video": None}], messageBodyRenderFormat="EDITED")
    parsed = message(raw, ME)
    assert parsed["id"] == "1700000000123.2-m1" and parsed["created_at"] == "2023-11-14T22:13:20.123Z"
    assert parsed["edited"] and parsed["attachments"] == [{"kind": "file", "name": "a.pdf"}]
    ad = conversation(raw_conversation("2-ad", [raw], conversationParticipants=[company], disabledFeatures=[{"disabledFeature": "REPLY"}], categories=["SPAM"]), ME)
    assert (ad["title"], ad["can_reply"], ad["folder"]) == ("Acme", False, "spam")
    assert conversation({**raw_conversation("2-e", [raw]), "messages": None}, ME)["last_message"] is None


def test_the_created_message_is_found_by_shape():
    assert created({"value": {"x": [raw_message(9, 1700000000000)]}})["id"] == "1700000000000.2-m9"
    assert created({"value": {}}) is None
