# CLAUDE.md

KIV/UPS semester project: network multiplayer Poker (Texas Hold'em No-Limit) over TCP
with a text protocol. Server in C (BSD sockets only, no networking/serialization libraries),
client in Python with a GUI.

## Communication

- Talk to the user in Czech.

## Sources of truth

- Assignment: `docs/cz/assignment.pdf`
- Protocol: `docs/cz/protocol.md`
- State machine: `docs/cz/state_machine.puml`
- Rules and decisions: `docs/cz/decisions_about_game_rules.md`
- Protocol, FSM and rules are agreed upon. Do not change them without asking.

## Working style

- Build iteratively in logical parts. After each part stop, summarize it (what was added,
  how it was verified, what the user should decide) and wait for the user's review.
- Keep the project reasonably simple.
- Tests: Python integration tests only (pytest), few but covering the important places.
- Do not commit unless asked.
- **The user's edits to generated code are deliberate and targeted.** Never overwrite,
  revert or "clean up" them without permission. Always re-read a file before editing it,
  change only what the task requires, and if a user change seems to conflict with the task
  (e.g. breaks a test), point it out and ask instead of silently fixing it.

## Code style (C)

- Comments in code are in English only (documentation in `docs/cz` stays Czech).
- Opening brace of a function is on the same line as the function header (K&R),
  also for multi-line headers:

```c
int foo(int x) {
    return x;
}
```

- `const`:
  - always `const T *` for pointers to data the function only reads,
  - `const` on local variables that do not change after initialization,
  - never `const` on by-value parameters in prototypes (it means nothing to the caller).
- Types: `int` by default (config values, counts, ordinary arithmetic); `size_t` for sizes
  and buffer lengths; fixed-width types (`uint8_t`, `uint16_t`, ...) only where width matters
  (wire format, large arrays such as a deck); `unsigned` for bit operations or intended
  wrap-around. Order struct members by meaning, not by size. Validate ranges when parsing
  instead of relying on the type.
- Prefer `//` comments over `/**/` when the comment is one-liner, otherwise use `/**/`.
  Two exceptions:
  - Comment after `endif` of an inclusion guard, this one will use `/**/` always.
  - Comment of function in `.h` or `static` in `.c files`, this one will use `/**/` always.
- Multiline parentheses are written modern way, no double tab (8 spaces), like curly braces,
  (4 spaces) e.g.:

```c
LOG_ERROR(
    "--silence-timeout (%d) must be greater than --ping-interval (%d)",
    cfg->silence_timeout, cfg->ping_interval
);
```

- Always write include official `<lib.h>` before user-made ones `"lib.h"`.

## Platform and build

- Server: Linux only. No Windows code or compat layer; use
  `poll()`, `close()`, `fcntl()`, `MSG_NOSIGNAL` directly.
- Client: cross-platform, delivered as plain `.py` (no PyInstaller), minimum Python 3.10
  (no syntax newer than 3.10).
- Compiler flags: `gcc -Wall -Wextra -std=c11 -pedantic -D_POSIX_C_SOURCE=200809L`, must
  build without warnings. Modules live in `app/server/src/<module>/<module>.c|h`, included as
  `"config/config.h"`.
- Commands: `make build-server`, `make build` (server + client copy to `dist/`), `make test`
  (venv + pytest).
