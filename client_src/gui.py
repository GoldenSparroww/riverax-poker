import logging
import time
import tkinter as tk
from tkinter import font, ttk
from typing import List, Optional

import protocol
from game_model import GameModel, Player
from session import IN_GAME_STATES, Session, State, find_login_input_error

log = logging.getLogger("gui")

SESSION_POLL_MS = 50
RED_SUITS = "HD"
TABLE_COLOR = "#1f6b45"
ERROR_COLOR = "#b3261e"
NOTICE_COLOR = "#1d4e89"
BOARD_CARD_COUNT = 5
MY_CARD_COUNT = 2
CARD_WIDTH = 72
CARD_HEIGHT = 56


def draw_suit(canvas: tk.Canvas, suit: str, x: int, y: int, color: str) -> None:
    """
    Draws a 24x24 suit with the center at x, y. Shapes are used instead of the Unicode symbols,
    because Tk without Xft (e.g. in Python from uv) may have no font with them.
    """
    def draw_polygon(*points: int) -> None:
        """Polygon from points relative to the center of the suit."""
        moved = [value + (y if i % 2 else x) for i, value in enumerate(points)]
        canvas.create_polygon(*moved, fill=color, outline=color)

    def draw_circle(center_x: int, center_y: int, radius: int) -> None:
        """Circle with the center relative to the center of the suit."""
        canvas.create_oval(
            x + center_x - radius, y + center_y - radius,
            x + center_x + radius, y + center_y + radius, fill=color, outline=color,
        )

    if suit == "D":
        draw_polygon(0, -12, 9, 0, 0, 12, -9, 0)
    elif suit == "H":
        draw_circle(-5, -5, 6)
        draw_circle(5, -5, 6)
        draw_polygon(-10, -2, 0, -5, 10, -2, 0, 12)
    elif suit == "S":
        draw_circle(-5, 3, 6)
        draw_circle(5, 3, 6)
        draw_polygon(-10, 0, 0, -12, 10, 0, 0, 5)
        draw_polygon(0, 3, 4, 12, -4, 12)
    else:
        draw_circle(0, -6, 5)
        draw_circle(-6, 3, 5)
        draw_circle(6, 3, 5)
        draw_polygon(0, -5, 5, 12, -5, 12)


def set_button_enabled(button: ttk.Button, is_enabled: bool) -> None:
    """Enables or disables a ttk button."""
    button.state(["!disabled" if is_enabled else "disabled"])


class CardRow(tk.Frame):
    """A row of card places, a place without a card is empty."""

    def __init__(self, parent: tk.Misc, card_count: int) -> None:
        """Creates card_count empty card places."""
        super().__init__(parent, bg=TABLE_COLOR)
        # Tk without Xft cannot scale every font, Liberation Sans is the safer choice there
        has_liberation = "liberation sans" in (name.lower() for name in font.families(self))
        family = "Liberation Sans" if has_liberation else "Helvetica"
        self.rank_font = (family, -26, "bold")  # negative = size in pixels
        self.card_places = []
        for _ in range(card_count):
            place = tk.Canvas(self, width=CARD_WIDTH, height=CARD_HEIGHT, highlightthickness=0)
            place.pack(side="left", padx=3)
            self.card_places.append(place)

    def show_cards(self, cards: List[str]) -> None:
        """Draws the cards from the left, the remaining places are left empty."""
        for i, place in enumerate(self.card_places):
            place.delete("all")
            if i < len(cards):
                rank, suit = cards[i]
                color = "#c62828" if suit in RED_SUITS else "black"
                place.config(bg="white")
                place.create_text(
                    CARD_WIDTH // 2 - 15, CARD_HEIGHT // 2, text="10" if rank == "T" else rank,
                    font=self.rank_font, fill=color,
                )
                draw_suit(place, suit, CARD_WIDTH // 2 + 17, CARD_HEIGHT // 2, color)
            else:
                place.config(bg="#2c7f55")


class ConnectScreen(ttk.Frame):
    """The address of the server and the nickname."""

    def __init__(self, parent: tk.Misc, session: Session, host: str, port: str, nick: str) -> None:
        """Creates the form, the entries are prefilled from the command line options."""
        super().__init__(parent, padding=40)
        self.session = session
        self.host_text = tk.StringVar(value=host)
        self.port_text = tk.StringVar(value=port)
        self.nick_text = tk.StringVar(value=nick)

        form = ttk.Frame(self)
        form.pack()  # centered
        ttk.Label(form, text="Riverax Poker", font=("TkDefaultFont", 20, "bold")).grid(
            row=0, column=0, columnspan=2, pady=(0, 20)
        )
        self.entries = []
        fields = [("Server", self.host_text), ("Port", self.port_text), ("Nickname", self.nick_text)]
        for row, (label, variable) in enumerate(fields, start=1):
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="e", padx=8, pady=4)
            entry = ttk.Entry(form, textvariable=variable, width=28)
            entry.grid(row=row, column=1, pady=4)
            entry.bind("<Return>", lambda _event: self.connect_with_typed_values())
            self.entries.append(entry)

        self.connect_button = ttk.Button(
            form, text="Connect", command=self.connect_with_typed_values
        )
        self.connect_button.grid(row=4, column=1, sticky="ew", pady=(12, 4))
        self.cancel_button = ttk.Button(form, text="Cancel", command=session.stop_connecting)
        self.cancel_button.grid(row=5, column=1, sticky="ew")
        self.status_label = ttk.Label(form)
        self.status_label.grid(row=6, column=0, columnspan=2, pady=12)

    def connect_with_typed_values(self) -> None:
        """Checks the typed values and starts the login, or shows the error in the info bar."""
        host = self.host_text.get().strip()
        port_text = self.port_text.get().strip()
        nick = self.nick_text.get().strip()
        error = find_login_input_error(host, port_text, nick)
        if error is not None:
            self.session.notice = error
        else:
            self.session.start_login(host, int(port_text), nick)

    def refresh_from_session(self) -> None:
        """Disables the form while connecting."""
        is_connecting = self.session.state == State.CONNECTED
        for entry in self.entries:
            entry.state(["disabled" if is_connecting else "!disabled"])
        set_button_enabled(self.connect_button, not is_connecting)
        set_button_enabled(self.cancel_button, is_connecting)
        self.status_label.config(text="Connecting to the server..." if is_connecting else "")


class LobbyScreen(ttk.Frame):
    """The list of rooms and the players of my room."""

    ROOM_COLUMNS = [
        ("room", "Room", 60), ("players", "Players", 80), ("state", "State", 110),
        ("blinds", "Blinds", 90), ("buy_in", "Buy-in", 90),
    ]

    def __init__(self, parent: tk.Misc, session: Session) -> None:
        """Creates both tables and their buttons once, refresh_from_session only fills them."""
        super().__init__(parent, padding=12)
        self.session = session
        self.columnconfigure(0, weight=3)
        self.columnconfigure(1, weight=2)
        self.rowconfigure(1, weight=1)

        self.title_label = ttk.Label(self, font=("TkDefaultFont", 14, "bold"))
        self.title_label.grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.room_label = ttk.Label(self, font=("TkDefaultFont", 12, "bold"))
        self.room_label.grid(row=0, column=1, sticky="w", padx=(12, 0))

        self.room_table = ttk.Treeview(
            self, columns=[name for name, _, _ in self.ROOM_COLUMNS], show="headings",
            selectmode="browse",
        )
        for name, title, width in self.ROOM_COLUMNS:
            self.room_table.heading(name, text=title)
            self.room_table.column(name, width=width, anchor="center")
        self.room_table.grid(row=1, column=0, sticky="nsew")
        self.room_table.bind("<<TreeviewSelect>>", lambda _event: self.refresh_buttons())
        self.room_table.bind("<Double-1>", lambda _event: self.join_selected_room())

        self.member_table = ttk.Treeview(self, columns=("nick", "ready"), show="headings")
        self.member_table.heading("nick", text="Player")
        self.member_table.heading("ready", text="Ready")
        self.member_table.column("nick", width=140)
        self.member_table.column("ready", width=70, anchor="center")
        self.member_table.grid(row=1, column=1, sticky="nsew", padx=(12, 0))

        room_buttons = ttk.Frame(self)
        room_buttons.grid(row=2, column=0, sticky="w", pady=8)
        self.join_button = ttk.Button(
            room_buttons, text="Join room", command=self.join_selected_room
        )
        self.refresh_button = ttk.Button(
            room_buttons, text="Refresh", command=session.request_room_list
        )
        self.log_out_button = ttk.Button(
            room_buttons, text="Log out", command=session.request_log_out
        )
        for button in (self.join_button, self.refresh_button, self.log_out_button):
            button.pack(side="left", padx=(0, 6))

        member_buttons = ttk.Frame(self)
        member_buttons.grid(row=2, column=1, sticky="w", padx=(12, 0))
        self.ready_button = ttk.Button(member_buttons, text="Ready", command=session.request_ready)
        self.not_ready_button = ttk.Button(
            member_buttons, text="Not ready", command=session.request_ready_cancel
        )
        self.leave_button = ttk.Button(
            member_buttons, text="Leave room", command=session.request_leave_room
        )
        for button in (self.ready_button, self.not_ready_button, self.leave_button):
            button.pack(side="left", padx=(0, 6))

    def find_selected_room_id(self) -> Optional[int]:
        """Id of the room selected in the table, None if nothing is selected."""
        selection = self.room_table.selection()
        return int(selection[0]) if selection else None

    def join_selected_room(self) -> None:
        """Sends JoinMsg for the selected room."""
        room_id = self.find_selected_room_id()
        if room_id is not None:
            self.session.request_join_room(room_id)

    def refresh_from_session(self) -> None:
        """Rewrites both tables from the session, the selected room stays selected."""
        self.title_label.config(text=f"Lobby - {self.session.nick}")
        if self.session.room_id is None:
            self.room_label.config(text="You are in no room")
        else:
            self.room_label.config(text=f"Room {self.session.room_id}")

        selected_room_id = self.find_selected_room_id()
        self.room_table.delete(*self.room_table.get_children())
        for room in self.session.rooms:
            self.room_table.insert("", "end", iid=str(room.room_id), values=(
                room.room_id, f"{room.player_count}/{room.max_players}",
                "game running" if room.state == "GAME" else "waiting",
                f"{room.small_blind}/{room.big_blind}", room.buy_in,
            ))
        if selected_room_id is not None and self.room_table.exists(str(selected_room_id)):
            self.room_table.selection_set(str(selected_room_id))

        self.member_table.delete(*self.member_table.get_children())
        for nick, is_ready in self.session.room_members:
            self.member_table.insert("", "end", values=(nick, "yes" if is_ready else "no"))
        self.refresh_buttons()

    def refresh_buttons(self) -> None:
        """Enables only the buttons whose request can be sent now."""
        can_send = self.session.can_send_request
        is_room_selected = self.find_selected_room_id() is not None
        set_button_enabled(self.join_button, is_room_selected and can_send(protocol.MSG_JOIN))
        set_button_enabled(self.refresh_button, can_send(protocol.MSG_ROOMS))
        set_button_enabled(self.log_out_button, can_send(protocol.MSG_CORRECT_QUIT))
        set_button_enabled(self.ready_button, can_send(protocol.MSG_READY))
        set_button_enabled(self.not_ready_button, can_send(protocol.MSG_READY_CANCEL))
        set_button_enabled(self.leave_button, can_send(protocol.MSG_LEAVE))


class GameScreen(ttk.Frame):
    """The table: players, cards, pot, my actions and the log of events."""

    PLAYER_COLUMNS = [
        ("turn", "", 30), ("nick", "Player", 150), ("stack", "Stack", 80), ("bet", "Bet", 80),
        ("state", "State", 130), ("cards", "Cards", 90),
    ]

    def __init__(self, parent: tk.Misc, session: Session) -> None:
        """Creates all widgets once, refresh_from_session only changes their content."""
        super().__init__(parent, padding=12)
        self.session = session
        self.prefilled_turn: Optional[tuple] = None  # for which turn the raise amount was prefilled
        self.shown_event_log: Optional[List[str]] = None
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(4, weight=1)

        self.title_label = ttk.Label(self, font=("TkDefaultFont", 12, "bold"))
        self.title_label.grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.leave_button = ttk.Button(
            self, text="Leave game", command=session.request_leave_game
        )
        self.leave_button.grid(row=0, column=0, sticky="e")

        self.player_table = ttk.Treeview(
            self, columns=[name for name, _, _ in self.PLAYER_COLUMNS], show="headings",
            selectmode="none", height=6,
        )
        for name, title, width in self.PLAYER_COLUMNS:
            self.player_table.heading(name, text=title)
            self.player_table.column(name, width=width, anchor="center")
        self.player_table.tag_configure("on_turn", background="#fff3c4")
        self.player_table.tag_configure("not_in_hand", foreground="#8a8a8a")
        self.player_table.tag_configure("disconnected", foreground="white", background=ERROR_COLOR)
        self.player_table.grid(row=1, column=0, sticky="nsew")

        self.build_card_area().grid(row=2, column=0, sticky="ew", pady=8)
        self.build_action_area().grid(row=3, column=0, sticky="ew")

        log_frame = ttk.Frame(self)
        log_frame.grid(row=4, column=0, sticky="nsew", pady=(8, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.event_list = tk.Listbox(log_frame, height=8, activestyle="none")
        scrollbar = ttk.Scrollbar(log_frame, command=self.event_list.yview)
        self.event_list.config(yscrollcommand=scrollbar.set)
        self.event_list.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

    def build_card_area(self) -> tk.Frame:
        """Creates the green area with the board, the pot and my cards."""
        area = tk.Frame(self, bg=TABLE_COLOR, padx=12, pady=10)
        area.columnconfigure(1, weight=1)
        text_style = {"bg": TABLE_COLOR, "fg": "white", "font": ("TkDefaultFont", 12, "bold")}
        tk.Label(area, text="Board", **text_style).grid(row=0, column=0, sticky="w")
        self.board_cards = CardRow(area, BOARD_CARD_COUNT)
        self.board_cards.grid(row=1, column=0)
        self.pot_label = tk.Label(area, **text_style)
        self.pot_label.grid(row=1, column=1)
        tk.Label(area, text="Your cards", **text_style).grid(row=0, column=2, sticky="w")
        self.my_cards = CardRow(area, MY_CARD_COUNT)
        self.my_cards.grid(row=1, column=2)
        return area

    def build_action_area(self) -> ttk.Frame:
        """Creates the turn label, the action buttons and the raise amount entry."""
        area = ttk.Frame(self)
        self.turn_label = ttk.Label(area, font=("TkDefaultFont", 12, "bold"))
        self.turn_label.pack(anchor="w", pady=(0, 6))
        buttons = ttk.Frame(area)
        buttons.pack(anchor="w")

        self.action_buttons = {}
        for action in ("FOLD", "CHECK", "CALL"):
            button = ttk.Button(
                buttons, text=action.capitalize(),
                command=lambda action=action: self.session.request_action(action),
            )
            button.pack(side="left", padx=(0, 6))
            self.action_buttons[action] = button

        self.raise_amount_text = tk.StringVar()
        self.action_buttons["RAISE"] = ttk.Button(
            buttons, text="Raise to", command=self.raise_to_typed_amount
        )
        self.action_buttons["RAISE"].pack(side="left", padx=(12, 4))
        self.raise_entry = ttk.Spinbox(buttons, textvariable=self.raise_amount_text, width=10)
        self.raise_entry.bind("<Return>", lambda _event: self.raise_to_typed_amount())
        self.raise_entry.pack(side="left")
        self.all_in_button = ttk.Button(buttons, text="All-in", command=self.raise_all_in)
        self.all_in_button.pack(side="left", padx=4)
        self.raise_range_label = ttk.Label(buttons)
        self.raise_range_label.pack(side="left", padx=6)
        return area

    def can_play_action(self, action: str) -> bool:
        """True if I am on turn, no request is pending and the rules allow the action."""
        return (
            self.session.can_send_request(protocol.MSG_ACTION)
            and action in self.session.game.list_my_allowed_actions()
        )

    def raise_to_typed_amount(self) -> None:
        """Sends RAISE with the typed amount, or shows why the amount is invalid."""
        if not self.can_play_action("RAISE"):
            return
        amount_text = self.raise_amount_text.get().strip()
        error = self.session.game.find_raise_amount_error(amount_text)
        if error is not None:
            self.session.notice = error
        else:
            self.session.request_action("RAISE", int(amount_text))

    def raise_all_in(self) -> None:
        """Sends RAISE with my whole stack."""
        if self.can_play_action("RAISE"):
            self.session.request_action("RAISE", self.session.game.my_all_in_amount)

    def refresh_from_session(self) -> None:
        """Redraws the whole table from session.game."""
        game = self.session.game
        if game is None:
            return
        self.title_label.config(
            text=f"Room {game.room_id}, blinds {game.small_blind}/{game.big_blind} - {game.my_nick}"
        )
        self.board_cards.show_cards(game.board)
        self.my_cards.show_cards(game.my_cards)
        self.pot_label.config(text=f"Pot: {game.pot}")
        set_button_enabled(
            self.leave_button, self.session.can_send_request(protocol.MSG_FORCED_QUIT)
        )
        self.refresh_player_table(game)
        self.refresh_action_area(game)
        self.refresh_event_list(game)
        self.refresh_turn_label()

    def refresh_player_table(self, game: GameModel) -> None:
        """Rewrites the player table, highlights the player on turn and disconnected players."""
        self.player_table.delete(*self.player_table.get_children())
        for player in game.players.values():
            is_on_turn = player.nick == game.nick_on_turn
            if player.is_disconnected:
                tag = "disconnected"
            elif is_on_turn:
                tag = "on_turn"
            else:
                tag = "" if player.state in ("ACTIVE", "ALLIN") else "not_in_hand"
            nick_text = player.nick
            if player.nick == game.dealer:
                nick_text += " (D)"
            if player.nick == game.my_nick:
                nick_text += " - you"
            self.player_table.insert("", "end", tags=(tag,), values=(
                ">" if is_on_turn else "", nick_text, player.stack, player.bet,
                self.describe_player_state(player),
                " ".join(player.shown_cards),
            ))

    @staticmethod
    def describe_player_state(player: Player) -> str:
        """Text of the State column."""
        if player.is_disconnected:
            return "DISCONNECTED"
        return {
            "ACTIVE": "playing", "FOLDED": "folded", "ALLIN": "all-in", "OUT": "out of chips",
            "LEFT": "left the game",
        }[player.state]

    def refresh_action_area(self, game: GameModel) -> None:
        """Enables the allowed actions, prefills the raise amount once per turn."""
        for action, button in self.action_buttons.items():
            set_button_enabled(button, self.can_play_action(action))
        can_raise = self.can_play_action("RAISE")
        set_button_enabled(self.all_in_button, can_raise)
        self.raise_entry.state(["!disabled" if can_raise else "disabled"])

        call_amount = min(game.to_call, game.me.stack)
        can_call = self.can_play_action("CALL")
        self.action_buttons["CALL"].config(text=f"Call {call_amount}" if can_call else "Call")

        if can_raise:
            lowest, highest = game.my_lowest_raise, game.my_all_in_amount
            self.raise_range_label.config(text=f"{lowest} - {highest}")
            if self.prefilled_turn != (game, game.turn_count):  # keep what the user is typing
                self.prefilled_turn = (game, game.turn_count)
                self.raise_entry.config(from_=lowest, to=highest, increment=max(1, game.big_blind))
                self.raise_amount_text.set(str(lowest))
        else:
            self.raise_range_label.config(text="")

    def refresh_event_list(self, game: GameModel) -> None:
        """Appends only the new events, clears the list when a new game starts."""
        if self.shown_event_log is not game.event_log:  # a new game
            self.shown_event_log = game.event_log
            self.event_list.delete(0, "end")
        shown_count = self.event_list.size()
        if shown_count < len(game.event_log):
            self.event_list.insert("end", *game.event_log[shown_count:])
            self.event_list.see("end")

    def refresh_turn_label(self) -> None:
        """Called also between msgs, because of the countdown."""
        game = self.session.game
        if game is not None:
            self.turn_label.config(text=self.describe_turn(game))

    def describe_turn(self, game: GameModel) -> str:
        """Who is on turn and how many seconds are left."""
        if game.nick_on_turn is None:
            if self.session.state == State.HAND_FINISH:
                return "The hand is over"
            return ""
        if game.players[game.nick_on_turn].is_disconnected:
            return f"The game waits for {game.nick_on_turn} to reconnect"
        text = "YOUR TURN" if game.nick_on_turn == game.my_nick else f"{game.nick_on_turn} is on turn"
        if game.turn_deadline is not None:
            seconds_left = max(0, round(game.turn_deadline - time.monotonic()))
            text += f" ({seconds_left} s)"
        return text


class PokerWindow(tk.Tk):
    """
    The main window: a bar with information for the user and one of the three screens.
    It periodically lets the session process the events from the network and shows the result.
    """

    def __init__(self, session: Session, host: str, port: str, nick: str) -> None:
        """Creates the info bar and all three screens (hidden) and starts poll_session."""
        super().__init__()
        self.session = session
        self.title("Riverax Poker")
        self.geometry("860x680")
        self.minsize(760, 600)
        # Before X, close session first 
        self.protocol("WM_DELETE_WINDOW", self.close_window)

        self.info_bar = tk.Frame(self)
        self.info_bar.pack(fill="x")
        self.info_label = tk.Label(self.info_bar, fg="white", pady=6, wraplength=640)
        self.info_label.pack(side="left", fill="x", expand=True)
        self.stop_button = ttk.Button(
            self.info_bar, text="Stop reconnecting", command=session.stop_connecting
        )

        self.connect_screen = ConnectScreen(self, session, host, port, nick)
        self.lobby_screen = LobbyScreen(self, session)
        self.game_screen = GameScreen(self, session)
        self.current_screen: Optional[ttk.Frame] = None

        # what was shown last, the user's clicks change it too
        self.shown_status: Optional[tuple] = None
        self.poll_session()

    def poll_session(self) -> None:
        """
        Runs every SESSION_POLL_MS: processes the network events, redraws the screen only
        if something changed, and updates the info bar and the turn countdown every time.
        """
        try:
            has_news = self.session.process_connection_events()
            status = (
                self.session.state, self.session.notice, len(self.session.pending_requests)
            )
            if has_news or status != self.shown_status:
                self.shown_status = status
                self.show_screen_for_state()
                self.current_screen.refresh_from_session()
            self.refresh_info_bar()
            if self.current_screen is self.game_screen:
                self.game_screen.refresh_turn_label()
        finally:
            self.after(SESSION_POLL_MS, self.poll_session)

    def show_screen_for_state(self) -> None:
        """Shows the screen that belongs to the session state, hides the previous one."""
        state = self.session.state
        if state == State.DISCONNECTED:
            return  # the last screen stays visible (disabled), the info bar tells what happens
        if state in (State.OFFLINE, State.CONNECTED):
            screen = self.connect_screen
        elif state in IN_GAME_STATES:
            screen = self.game_screen
        else:
            screen = self.lobby_screen

        if screen is not self.current_screen:
            if self.current_screen is not None:
                self.current_screen.pack_forget()
            screen.pack(fill="both", expand=True)
            self.current_screen = screen

    def refresh_info_bar(self) -> None:
        """Shows the notice of the session, or the reconnect countdown with the Stop button."""
        is_recovering = self.session.state == State.DISCONNECTED
        if is_recovering:
            text = (
                "Connection to the server lost, reconnecting automatically "
                f"({self.session.recovery_seconds_left} s left)"
            )
            color = ERROR_COLOR
        else:
            text = self.session.notice
            color = NOTICE_COLOR if text else self.cget("bg")
        if self.info_label.cget("text") != text or self.info_label.cget("bg") != color:
            self.info_label.config(text=text, bg=color)
            self.info_bar.config(bg=color)
        if is_recovering and not self.stop_button.winfo_ismapped():
            self.stop_button.pack(side="right", padx=8)
        elif not is_recovering and self.stop_button.winfo_ismapped():
            self.stop_button.pack_forget()

    def close_window(self) -> None:
        """Ends the session (logout in the lobby) and closes the window."""
        self.session.close_for_exit()
        self.destroy()

    def report_callback_exception(self, exc, val, tb) -> None:
        """An unexpected error in a GUI callback is logged, the window lives on."""
        if issubclass(exc, KeyboardInterrupt):  # Ctrl+C in the terminal
            self.close_window()
            return
        log.error("error in the GUI", exc_info=(exc, val, tb))
