import argparse
import logging
import os
import sys


# The options only prefill the connect screen, the user can change them there
def read_command_line() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Riverax Poker client")
    parser.add_argument("--host", default="127.0.0.1", help="prefilled address of the server")
    parser.add_argument("--port", default="10000", help="prefilled port of the server")
    parser.add_argument("--nick", default="", help="prefilled nickname")
    # the process id keeps the logs of more clients in one folder apart
    parser.add_argument("--log-file", default=f"client_{os.getpid()}.log")
    return parser.parse_args()


def start_logging(log_file: str) -> None:
    log_format = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    try:
        logging.basicConfig(
            filename=log_file, level=logging.INFO, format=log_format, encoding="utf-8"
        )
    except OSError as error:
        logging.basicConfig(level=logging.INFO, format=log_format)
        logging.warning("cannot write to the log file, logging to stderr: %s", error)


def main() -> int:
    args = read_command_line()
    start_logging(args.log_file)
    try:
        import tkinter
    except ImportError:
        print("tkinter is missing, install it (e.g. sudo apt install python3-tk)", file=sys.stderr)
        return 1

    from gui import PokerWindow
    from session import Session

    try:
        window = PokerWindow(Session(), args.host, args.port, args.nick)
    except tkinter.TclError as error:
        print(f"cannot open the window: {error}", file=sys.stderr)
        return 1
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
