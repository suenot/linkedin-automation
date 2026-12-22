"""LinkedIn's messenger responses as plain dictionaries. No network and no browser here."""

from datetime import datetime, timezone

ATTACHMENT_NAMES = {"file": "file", "vectorImage": "image", "video": "video", "audio": "audio", "externalMedia": "gif",
                    "hostUrnData": "shared", "forwardedMessageContent": "forwarded", "conversationAdsMessageContent": "ad",
                    "messageAdRenderContent": "ad", "videoMeeting": "meeting"}


def tail(urn: str) -> str:
    """urn:li:msg_message:(urn:li:fsd_profile:ME,2-abc) -> 2-abc"""
    return urn.rsplit(",", 1)[1].rstrip(")") if isinstance(urn, str) and "," in urn else ""


def member_id(urn: str) -> str:
    return urn.rsplit(":", 1)[1] if isinstance(urn, str) and ":" in urn else ""


def iso(milliseconds) -> str | None:
    if not isinstance(milliseconds, (int, float)) or milliseconds <= 0:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def text_of(value) -> str:
    return (value or {}).get("text") or "" if isinstance(value, dict) else ""


def elements(payload: dict, prefix: str) -> tuple[list, dict]:
    """The one collection of a GraphQL answer, whatever its exact name is."""
    for name, value in ((payload or {}).get("data") or {}).items():
        if name.startswith(prefix) and isinstance(value, dict):
            return [e for e in value.get("elements") or [] if isinstance(e, dict)], value.get("metadata") or {}
    raise ValueError("no such collection")


def participant(value: dict) -> dict:
    kinds = (value or {}).get("participantType") or {}
    member, company = kinds.get("member") or {}, kinds.get("organization") or {}
    if member:
        name = " ".join(filter(None, (text_of(member.get("firstName")), text_of(member.get("lastName")))))
        url = member.get("profileUrl") or ""
    else:
        name, url = text_of(company.get("name")), company.get("pageUrl") or ""
    return {"id": member_id((value or {}).get("hostIdentityUrn")), "handle": url.split("?")[0].rstrip("/").rsplit("/", 1)[-1], "name": name or "LinkedIn"}


def attachments(content) -> list[dict]:
    found = []
    for item in content or []:
        for key, value in (item or {}).items():
            if value and not key.startswith("_") and isinstance(value, dict):
                found.append({"kind": ATTACHMENT_NAMES.get(key, "other"), "name": value.get("name") if isinstance(value.get("name"), str) else None})
    return found


def message(value: dict, me: str) -> dict:
    sent, sender = value.get("deliveredAt") or 0, value.get("sender") or {}
    who = participant(sender)
    return {"id": f"{int(sent)}.{tail(value.get('entityUrn'))}", "sender": who, "outgoing": who["id"] == me,
            "text": text_of(value.get("body")), "subject": value.get("subject") or None, "created_at": iso(sent),
            "edited": value.get("messageBodyRenderFormat") == "EDITED", "deleted": value.get("messageBodyRenderFormat") == "RECALLED",
            "attachments": attachments(value.get("renderContent"))}


def conversation(value: dict, me: str) -> dict:
    people = [participant(p) for p in value.get("conversationParticipants") or []]
    others = [p for p in people if p["id"] != me] or people
    categories = value.get("categories") or []
    title = value.get("title")
    title = title if isinstance(title, str) else text_of(title)
    last = max(((value.get("messages") or {}).get("elements") or []), key=lambda m: m.get("deliveredAt") or 0, default=None)
    disabled = {f.get("disabledFeature") for f in value.get("disabledFeatures") or []}
    return {"id": tail(value.get("entityUrn")), "title": title or ", ".join(p["name"] for p in others) or "LinkedIn",
            "group": bool(value.get("groupChat")), "participants": others, "unread": int(value.get("unreadCount") or 0),
            "can_reply": "REPLY" not in disabled, "folder": next((c for c in ("SPAM", "ARCHIVE") if c in categories), "INBOX").lower(),
            "updated_at": iso(value.get("lastActivityAt")), "last_message": message(last, me) if last else None}


def created(payload) -> dict | None:
    """The message in the answer to a send, found by its shape because the envelope differs between releases."""
    queue = [payload]
    while queue:
        value = queue.pop(0)
        if isinstance(value, dict):
            if value.get("deliveredAt") and "msg_message" in str(value.get("entityUrn")):
                return {"id": f"{int(value['deliveredAt'])}.{tail(value['entityUrn'])}", "created_at": iso(value["deliveredAt"])}
            queue.extend(value.values())
        elif isinstance(value, list):
            queue.extend(value)
    return None
