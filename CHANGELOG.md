# Changelog

## [Unreleased]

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
