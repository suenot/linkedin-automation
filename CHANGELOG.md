# Changelog

## [Unreleased]

## [0.2.2] - 2026-12-25

### Fixed

- One conversation that cannot be read no longer drops the events of all those after it. The service opens the mailbox again and repeats the read; if it fails again, only the newest message of that conversation is reported.
- Deleting one of the newest conversations no longer reports an old one as new.
- On a busy account, up to 100 conversations with news at one look are reported. Before, it was 20, and the rest went by without an event.
- When a message left and the journal could not be written after that (a full disk), `send` ends with exit code 4 (`SUBMISSION_UNCERTAIN`). Before, it was 3, which means that nothing was sent.

### Changed

- The shared core is inbox-automation 0.3.4. The README names the supported systems and says that Linux also needs `xvfb`.

## [0.2.1] - 2026-12-24

### Fixed

- When LinkedIn accepts a message but does not name it in its answer, the id now comes from the conversation itself. Before, it was made up from the clock, so the same message could appear twice in an inbox application. If the conversation does not show the message either, the command ends with exit code 4.
- An answer from LinkedIn that stops halfway no longer holds the account: after 20 seconds it is given up. After a send the command then ends with exit code 4, unless the conversation shows the message.
- Ctrl+C during `send`: once the message may have left, the exit code is 4. Before, it was 3, which means that nothing was sent.
- The README says when a repeated `--request-id` is tried again, and its commands work as written after `uv sync`.

## [0.2.0] - 2026-12-24

### Changed

- The sign-in window, send journal, HTTP service and command line now come from [inbox-automation](https://github.com/suenot/inbox-automation), shared with other networks. Commands, settings, saved sessions and the HTTP API stay the same.
- `GET /health` also names the version of the shared core.

### Fixed

- Two messages that arrive in the same millisecond are both reported as new.

## [0.1.0] - 2026-12-22

### Added

- Sign in in a visible browser window, or copy the session from Chrome on macOS.
- Read conversations and messages without marking them as read.
- Send a text message once per request ID, with a dry run and a daily limit.
- `serve`: a loopback HTTP API that keeps the mailboxes open and reports new messages.
