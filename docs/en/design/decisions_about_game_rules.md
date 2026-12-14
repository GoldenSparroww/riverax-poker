# Decisions about the rules and the behaviour of the server

Rules that neither the protocol nor the diagram determine. Values in capitals are constants from `app/server/src/config/config.h` (timers in seconds).

## A. Clarification of the broader rules

### 1. Busted player with 3+ players

- A player who has no chips after `HandEndMsg` gets `BustedMsg` (only them) and moves to `GAME_LOST`. They are no longer dealt cards (status `OUT`).
- `BustedMsg` is sent only when the game goes on (at least two players with chips remain). If busting the player ends the game, `GameEndMsg` comes as usual.
- In `GAME_LOST` the player is a spectator: they get the messages from the room and at the end of the game `GameEndMsg` + `GameEndedMsg`. They can leave with `ForcedQuitMsg`.
- The spectator also gets `NewHandMsg` (new dealer and stacks), only with an empty cards field.

### 2. Outage during the game

Two independent things:

- **Detecting the outage.** The server detects the outage immediately (TCP close or reset), or after `DEFAULT_SILENCE_TIMEOUT` of silence (ping). At that moment it sends `DisconnectMsg` to everyone and `DEFAULT_RECONNECT_TIMEOUT` starts. So the others do not learn about it only after the reconnect expires.
- **The turn timer (`DEFAULT_TURN_TIMEOUT`)** runs only for a connected player. A player who is connected but does not play (asleep): after it expires, auto-`CHECK`/`FOLD`; it is not an outage and never leads to removal.

What happens depending on the situation:

| Situation | Behaviour |
| --- | --- |
| the disconnected player is not on turn | the game goes on, the others know from `DisconnectMsg` |
| the disconnected player's turn comes | the server sends `YourTurnMsg`, the turn timer does not run, the game waits until the player returns or their `DEFAULT_RECONNECT_TIMEOUT` from the outage expires |
| the player disconnects on turn and the outage is detected before the turn time expires | the turn timer stops, after returning the player gets `StateMsg`, `YourTurnMsg` and the full `DEFAULT_TURN_TIMEOUT` |
| the turn time expires before the server detects the outage (the connection went silent without closing) | the usual auto-`CHECK`/`FOLD` happens, the outage is announced afterwards |
| the player returns within `DEFAULT_RECONNECT_TIMEOUT` | `StateMsg`, the others get `ReconnectedMsg`, the player plays on |
| `DEFAULT_RECONNECT_TIMEOUT` expires | the player is folded (their bets stay in the pot, the remaining chips are lost), the others get `PlayerRemovedMsg`, the game goes on; if one player remains, the game ends |
| the game ends while the player is disconnected | the session of the disconnected player ends (outside a game nobody waits for a return), the nick is freed; `ReconnectMsg` then gets `ErrorMsg` 6 and the client logs in again |

A disconnection can therefore stop the game for at most the rest of `DEFAULT_RECONNECT_TIMEOUT`, and only when it is the player's turn. The game never waits `DEFAULT_TURN_TIMEOUT` + `DEFAULT_RECONNECT_TIMEOUT`. After `DEFAULT_RECONNECT_TIMEOUT` expires, the disconnected player does not become a spectator (`GAME_LOST`): they are removed and their session ends (see `protocol.md`, section 7). If they lose their chips while disconnected, they are busted like the others (`OUT`, `BustedMsg` has nobody to go to). If they return in time, `StateMsg` shows them as `OUT` and they remain a spectator.

### 3. `ForcedQuitMsg`

- The player returns to `LOBBY_WAITING` (without a room), the others get `PlayerRemovedMsg`.
- Their cards are folded, the chips in the pot stay and the remaining stack is lost (the same as when busted).
- If a single player remains, the game ends (`HandEndMsg` → `GameEndMsg` → `GameEndedMsg`).

### 4. `LOBBY_READY` outside `IN_GAME`

- An outage in `LOBBY_READY` ends the session the same way as in the other lobby states: the player is removed from the room, the nick is freed.
- Recovery makes sense only from `GameStartMsg` on.

### 5. Taking over the connection on reconnect

- `ReconnectMsg` succeeds only for players in the `DISCONNECTED` state, otherwise `ErrorMsg` 6. The client retries every 2–3 s, every attempt is a new TCP connection (the invalid message counter is per connection), for at most `DEFAULT_RECONNECT_TIMEOUT` from the outage.
- A possible later refinement (advanced implementation, not handled yet): if the player's old connection has an unanswered `PingMsg` (one or more consecutive missing `PongMsg`) and the same nick asks with `ReconnectMsg`, the server treats it as an outage, closes the old connection and performs the reconnect. A healthy connection is not affected, because it answers the ping within milliseconds.
- Does not apply to `NicknameMsg`: a taken nick gets `ErrorMsg` 3.

### 6. Side pots and the number of players

- For more players with different stacks the engine computes side pots.
- Splitting: every pot is won by the best hand among the players who contributed to it and did not fold. A tie splits it evenly, the indivisible remainder goes to the first winner to the left of the dealer.
- The unmatched part of the highest bet is returned to the player who bet it.

## B. Clarification of the simpler rules (more technical)

| Topic                  | Rule                                                                                                                              |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Game start             | at least 2 players are in the room and all of them are `LOBBY_READY`                                                              |
| Joining a running game | a room in the `GAME` state refuses `JoinMsg` (`ErrorMsg` 4)                                                                       |
| After the game ends    | everyone goes to `LOBBY_WAITING` without a room, the room is empty and in the `WAIT` state                                        |
| Room properties        | buy_in, max. players and blinds are given in the server configuration (a file, one line = one room) and do not change at run time; every player starts with the room's `buy_in`, blinds do not rise |
| Invalid messages       | 3 consecutive invalid messages = disconnection; a valid message (except `PongMsg`) resets the counter; foreign data and more than 512 characters immediately |
| Seat order             | the order of joining the room, the dealer moves around the seats and skips busted players                                         |
| First dealer           | seat 0, i.e. the player who joined the room first                                                                                 |
| Dealing                | one card at a time around the table, starting with the player left of the dealer; no cards are burned                            |
| Heads-up (2 players)   | the dealer is also the small blind, acts first preflop, after the flop the big blind acts first                                   |
| Order of turns         | preflop starts with the player after the big blind, the other rounds with the player after the dealer                             |
| `CHECK` / `CALL`       | `CHECK` only when `toCall = 0`, `CALL` only when `toCall > 0`; `CALL` with a stack smaller than `toCall` is an all-in call        |
| `FOLD`                 | always allowed, even when `CHECK` would be possible                                                                               |
| `RAISE`                | `amount` must be at least `minRaise` and at most the player's bet + stack; a smaller `amount` is valid only as all-in (the whole rest of the stack) |
| `minRaise`             | the current highest bet in the round + the size of the last raise (at least the big blind)                                        |
| Short all-in           | an all-in smaller than `minRaise` does not reopen the betting for players who have already acted; their `RAISE` gets `ActionErrorMsg` (they may only `CALL`/`FOLD`), but `YourTurnMsg` still shows `minRaise`, the protocol cannot express the ban on raising |
| Short big blind        | if a player cannot pay the whole big blind, they go all-in with what they have; the others still match the whole big blind       |
| Shuffling              | Fisher–Yates; for tests the server can be started with `--seed N` (deterministic shuffling)                                       |
| Pause between hands    | `DEFAULT_HAND_PAUSE` after `HandEndMsg`, so the client has time to show the result                                                |
| End of hand on folding | if a single non-folded player remains, they take the pot without a showdown (`showdown = 0`)                                      |
| End of game            | a single player with chips remains, or a single player in the game (after outages and leaving)                                    |
| Server full            | the total player limit counts from accepting the connection (including players not logged in); over the limit `ErrorMsg` 5 and close. Disconnected players do not count towards the limit, when the server is full a reconnect may be refused and the client tries again |
| Server configuration   | IP, port, number of rooms, player limit; for tests also the timers (turn, ping, reconnect) as optional parameters                 |
| Logging                | connecting, disconnecting, joining a room, game start and end, moves, errors and invalid data                                     |
