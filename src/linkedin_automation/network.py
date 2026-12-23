"""LinkedIn for the shared message service: how to sign in, which page to drive."""

from functools import partial
from pathlib import Path

from inbox_automation import Network
from inbox_automation.cli import main as run

from .chrome_cookies import chrome_cookies
from .client import ORIGIN, LinkedIn


async def signed_in(context) -> bool:
    return any(c["name"] == "li_at" and c["value"] for c in await context.cookies(ORIGIN))


NETWORK = Network(id="linkedin", title="LinkedIn", login_url=ORIGIN + "/login", signed_in=signed_in, client=LinkedIn, port=8793,
                  chrome_cookies=lambda profile: chrome_cookies(Path(profile)))
main = partial(run, NETWORK)
