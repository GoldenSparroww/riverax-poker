#ifndef MSG_H
#define MSG_H

#include <stddef.h>

#define MSG_PREFIX "PKR;"
#define PREFIX_LEN (sizeof MSG_PREFIX - 1)

// ErrorMsg codes (protocol.md, section 6)
#define ERR_FORMAT 1       // unknown name, wrong number or type of arguments
#define ERR_STATE 2        // msg not allowed in the current state
#define ERR_NICK 3         // invalid or taken nickname
#define ERR_ROOM 4         // room not found / full / game already running
#define ERR_SERVER_FULL 5
#define ERR_RECONNECT 6    // nothing to reconnect

// ErrorMsg texts, English, for display and logs only (the client uses the code)
#define ERR_TXT_FORMAT "invalid message format"
#define ERR_TXT_STATE "message not allowed in this state"
#define ERR_TXT_NICK_INVALID "invalid nickname"
#define ERR_TXT_NICK_TAKEN "nickname taken"
#define ERR_TXT_SERVER_FULL "server is full"
#define ERR_TXT_ROOM_NOT_FOUND "room not found"
#define ERR_TXT_ROOM_FULL "room is full"
#define ERR_TXT_GAME_RUNNING "game already running"
#define ERR_TXT_RECONNECT "nothing to reconnect"

// Msg names (protocol.md, sections 3 and 4), without MSG_PREFIX (session_send adds it)
// client -> server
#define MSG_PONG "PongMsg"
#define MSG_NICKNAME "NicknameMsg"
#define MSG_RECONNECT "ReconnectMsg"
#define MSG_CORRECT_QUIT "CorrectQuitMsg"
#define MSG_ROOMS "RoomsMsg"
#define MSG_JOIN "JoinMsg"
#define MSG_LEAVE "LeaveMsg"
#define MSG_READY "ReadyMsg"
#define MSG_READY_CANCEL "ReadyCancelMsg"
#define MSG_ACTION "ActionMsg"
#define MSG_FORCED_QUIT "ForcedQuitMsg"
// server -> client
#define MSG_PING "PingMsg"
#define MSG_ACK "AckMsg"
#define MSG_ERROR "ErrorMsg"
#define MSG_ACTION_ERROR "ActionErrorMsg"
#define MSG_NICKNAME_OK "NicknameOkMsg"
#define MSG_ROOM_LIST "RoomListMsg"
#define MSG_ROOM_INFO "RoomInfoMsg"
#define MSG_GAME_START "GameStartMsg"
#define MSG_NEW_HAND "NewHandMsg"
#define MSG_YOUR_TURN "YourTurnMsg"
#define MSG_PLAYER_ACTION "PlayerActionMsg"
#define MSG_BOARD "BoardMsg"
#define MSG_HAND_END "HandEndMsg"
#define MSG_GAME_END "GameEndMsg"
#define MSG_GAME_ENDED "GameEndedMsg"
#define MSG_DISCONNECT "DisconnectMsg"
#define MSG_RECONNECTED "ReconnectedMsg"
#define MSG_PLAYER_REMOVED "PlayerRemovedMsg"
#define MSG_BUSTED "BustedMsg"
#define MSG_STATE "StateMsg"

#define MSG_MAX_FIELDS 4  // name + at most 3 args, more is always an invalid format
#define NICK_MIN_LEN 3
#define NICK_MAX_LEN 16
#define UINT_MAX_DIGITS 9  // protocol type uint, fits into int

/*
 * Checks a msg or its beginning. A complete msg has "\r\n" already removed, an incomplete
 * one may end with '\r' that waits for its '\n'. Returns NULL if OK, else the reason.
 * `complete` = 1: "'\r' on the end | non-ASCII symbols | prefix != PKR;" then error
 * `complete` = 0: "non-printable characters | prefix first n (<=4) chars do not align with PKR;" then error
 */
const char *msg_check(const char *s, size_t len, int complete);

/*
 * Splits s (a msg without the prefix) by ';' in place, fields[0] is the msg name.
 * Empty fields are kept. Returns the number of fields, or -1 if there are more than max.
 */
int msg_split(char *s, char **fields, int max);

/* Returns 1 if s is a valid nick (NICK_MIN_LEN-NICK_MAX_LEN chars [A-Za-z0-9_]), else 0. */
int msg_is_valid_nick(const char *s);

/*
 * Parses the protocol type uint: decimal digits only, no sign, no leading zeros (except "0"),
 * at most UINT_MAX_DIGITS digits. Returns 0 and stores the value, or -1 if s is not a uint.
 */
int msg_parse_uint(const char *s, int *out);

#endif /* MSG_H */
