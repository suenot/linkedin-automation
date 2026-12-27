# linkedin-automation

Read and send the LinkedIn messages of your own account from the command line or through a small local HTTP API.
It drives LinkedIn's own web page in [Camoufox](https://github.com/daijro/camoufox); there is no official LinkedIn API for personal messages.

> **Know the risk.** LinkedIn's User Agreement forbids automated access. LinkedIn may end the session, ask for a verification or restrict the account. Use it only for your own account and at a human pace. It is not a tool for mass outreach: sends are limited to 40 a day unless you change that.

## Install

Needs Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/). macOS or Linux; on Linux also `xvfb`.

```bash
git clone https://github.com/suenot/linkedin-automation
cd linkedin-automation
uv sync
uv run linkedin-automation login --account main
```

`login` opens a browser window. Sign in there; the window closes by itself. The password goes only to LinkedIn's page. The first run downloads the browser build that the installed Camoufox package was released with.

On macOS `login --account main --chrome-profile Default` copies the LinkedIn session from Chrome instead. LinkedIn can notice that the session moved to another browser and end it, in Chrome too, so prefer the window.

## Command line

Every command prints one line of JSON to stdout; diagnostics go to stderr.

```bash
uv run linkedin-automation accounts
uv run linkedin-automation conversations --account main --limit 20
uv run linkedin-automation messages --account main --conversation 2-abc== --limit 20
uv run linkedin-automation send --account main --conversation 2-abc== --request-id hello-1 --text "Hello"
uv run linkedin-automation status --account main --request-id hello-1
uv run linkedin-automation logout --account main
```

| Exit code | Meaning |
|---|---|
| 0 | Done |
| 2 | Wrong input, or a sign-in is needed |
| 3 | Failed before anything was sent |
| 4 | The click on Send happened, but LinkedIn did not confirm it or the result could not be saved. Look at the conversation; the same request is never sent again |

`messages --before MESSAGE_ID` reads the messages before that one.

A `--request-id` names one message. Once the message has left, repeating the command returns the first result and does not send twice; a request that failed before that (exit code 3) is tried again. `send --dry-run` types the message, checks it, clears the field and does not click Send.

Reading does not mark conversations as read: the page's own "read" reports are answered locally.

## Local service

```bash
export LINKEDIN_AUTOMATION_TOKEN="$(openssl rand -hex 24)"
uv run linkedin-automation serve --port 8793
```

The service keeps one headless browser open per account and listens on 127.0.0.1 only. Every request needs `Authorization: Bearer <token>`.

| Request | Answer |
|---|---|
| `GET /health` | `{status, version, core}` |
| `GET /accounts` | `{accounts: [{account, name, handle, status, error}]}`; status is `signing_in`, `starting`, `ready`, `signed_out` or `error` |
| `POST /accounts` | Opens a sign-in window for a new account: `202 {account, status}` |
| `POST /accounts/{account}/login` | Opens a sign-in window for an account that was signed out |
| `DELETE /accounts/{account}` | Deletes the session from this computer |
| `GET /accounts/{account}/conversations?limit=20` | `{conversations: [...]}`, latest first |
| `GET /accounts/{account}/conversations/{id}/messages?limit=20&before=MESSAGE_ID` | `{messages: [...]}`, newest first |
| `POST /accounts/{account}/conversations/{id}/messages` | Body `{text, request_id}`; answers `{status, message, error}` |
| `GET /events?after=CURSOR&wait=25` | Waits for new messages: `{events: [{account, conversation, message}], cursor, reset}`. `reset: true` means events may have been missed, so read the conversations again |

Errors are `{error: {code, message}}`. New messages are noticed by looking at the open page, which LinkedIn updates itself, so waiting costs no extra requests.

[Vasya](https://github.com/suenot/vasyaapp) uses this service for LinkedIn.

## Settings

| Variable | Default | |
|---|---|---|
| `LINKEDIN_AUTOMATION_STATE_DIR` | `~/.local/state/linkedin-automation` | Browser profiles and the send journal, readable only by you |
| `LINKEDIN_AUTOMATION_DAILY_SENDS` | `40` | Messages an account may send in 24 hours |
| `LINKEDIN_AUTOMATION_TOKEN` | | Secret for `serve` |

The journal keeps a digest of each message, not its text.

## Limits

Reading was checked against LinkedIn itself. Sending was so far checked only in the real browser against an invented page.

What was not checked live still needs people with real accounts: [testers wanted](https://github.com/suenot/linkedin-automation/issues/7).

Text messages in existing conversations. Attachments are listed by kind and name; they are not downloaded or sent. There are no connection requests, posts or profile search.

## Development

The sign-in window, send journal, HTTP service and command line come from [inbox-automation](https://github.com/suenot/inbox-automation), the core shared with the packages of other networks. This repository holds what is LinkedIn's own: its page and its data.

```bash
uv run pytest
LINKEDIN_AUTOMATION_BROWSER_TESTS=1 uv run pytest   # also drives the real browser against an invented page
```

MIT
