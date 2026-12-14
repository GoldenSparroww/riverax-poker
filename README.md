# Riverax Poker: Poker Texas Hold'em

A network multiplayer No-Limit Texas Hold'em for 2 to 9 players, made as a semester project for the
KIV/UPS course. The server is written in C (Linux, BSD sockets only), the client in Python with
a tkinter GUI (Linux and Windows). They communicate over TCP with a custom text protocol.

More information (protocol, state machine, game rules, architecture) is in the documentation:

- English: [`docs/en/documentation.pdf`](docs/en/documentation.pdf), other files in [`docs/en`](docs/en)
- Czech: [`docs/cz/documentation.pdf`](docs/cz/documentation.pdf), other files in [`docs/cz`](docs/cz)

## Linux

How to build the server and the client? (the result is in the `dist/` folder)

```bash
make build
```

How to run the server? (no arguments, all defaults)

```bash
./dist/riverax_server
```

How to run the client? (no arguments, all defaults)

```bash
./dist/client/.venv/bin/python ./dist/client/main.py
```

## Windows

The server is not supported on Windows, `make build` ends with a message.

How to build and run the client? (no arguments, all defaults)

```bash
make build-client
./dist/client/.venv/Scripts/python.exe ./dist/client/main.py
```

## Development

```bash
make test    # tests (own .venv with pytest in tests/)
make clear   # removes the build, dist/ and both .venv
```
