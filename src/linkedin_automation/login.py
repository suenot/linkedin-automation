"""Signing in: a visible window where the owner signs in, or an import from their Chrome."""

import asyncio
from pathlib import Path

from .browser import browser_session
from .client import ORIGIN, LinkedIn
from .errors import PublishError

CHROME = Path("~/Library/Application Support/Google/Chrome").expanduser()


async def signed_in(context) -> bool:
    return any(c["name"] == "li_at" and c["value"] for c in await context.cookies(ORIGIN))


async def sign_in(state, account: str, chrome_profile: str | None = None, timeout=900, session=browser_session, client=LinkedIn) -> dict:
    """Returns the bound account. The password is typed by a person into LinkedIn's own page and is never seen here."""
    known = any(a["account"] == account for a in state.accounts())
    cookies = None
    if chrome_profile is not None:
        from .chrome_cookies import chrome_cookies
        if Path(chrome_profile).name != chrome_profile:
            raise PublishError("INVALID_ARGUMENTS", "Name a Chrome profile directory, for example Default.")
        cookies = await asyncio.to_thread(chrome_cookies, CHROME / chrome_profile)
    try:
        with state.lock(account):
            async with session(state.profile(account), cookies is not None) as context:
                if cookies is not None:
                    await context.add_cookies(cookies)
                elif not await signed_in(context):
                    page = context.pages[0] if context.pages else await context.new_page()
                    await page.goto(ORIGIN + "/login", wait_until="domcontentloaded")
                    await _wait_for_owner(context, timeout)
                linkedin = await client(context).open()
            state.bind(account, linkedin.me, linkedin.handle, linkedin.name)
    except BaseException:
        if not known:
            state.forget(account)
        raise
    return state.account(account)


async def _wait_for_owner(context, timeout):
    closed = asyncio.Event()
    context.on("close", lambda *_: closed.set())
    try:
        async with asyncio.timeout(timeout):
            while not await signed_in(context):
                if closed.is_set() or not context.pages:
                    raise PublishError("LOGIN_CANCELLED", "The sign-in window was closed.")
                await asyncio.sleep(1)
    except TimeoutError:
        raise PublishError("LOGIN_TIMEOUT", "Nobody finished the sign-in in time.") from None
    except PublishError:
        raise
    except Exception:
        raise PublishError("LOGIN_CANCELLED", "The sign-in window was closed.") from None
