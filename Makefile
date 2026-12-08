CC = gcc
CFLAGS += -Wall -Wextra -std=c11 -pedantic -g -D_POSIX_C_SOURCE=200809L -I$(SRC_DIR) -MMD -MP
NAME = riverax_server

APP_DIR = app
SERVER_DIR = $(APP_DIR)/server
CLIENT_DIR = $(APP_DIR)/client
DIST_DIR = dist
SRC_DIR = $(SERVER_DIR)/src
OBJ_DIR = $(SERVER_DIR)/obj
BIN_DIR = $(SERVER_DIR)/bin
TEST_DIR = tests

ifeq ($(OS),Windows_NT)
   SHELL     := cmd.exe
   EXE       = $(BIN_DIR)/$(NAME)
   COPY      = copy /Y "$(subst /,\,$(1))" "$(subst /,\,$(2))" >nul
   VENV_PY   = .venv/Scripts/python.exe
   SETUP_DEV = powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_dev.ps1
   MKDIR     = if not exist "$(1)" mkdir "$(1)"
   RMDIR     = if exist "$(subst /,\,$(1))" rmdir /S /Q "$(subst /,\,$(1))"
   RMPYCACHE = for /d /r $(TEST_DIR) %%d in (__pycache__) do @if exist "%%d" rmdir /S /Q "%%d"
else
   EXE       = $(BIN_DIR)/$(NAME)
   COPY      = cp -f "$(1)" "$(2)"
   VENV_PY   = .venv/bin/python
   SETUP_DEV = bash scripts/setup_dev.sh
   MKDIR     = mkdir -p "$(1)"
   RMDIR     = rm -rf "$(1)"
   RMPYCACHE = find $(TEST_DIR) -type d -name __pycache__ -prune -exec rm -rf {} +
endif

# Modules in subdirectories (up to 3 levels below src/)
SRCS = $(wildcard $(SRC_DIR)/*.c $(SRC_DIR)/*/*.c $(SRC_DIR)/*/*/*.c $(SRC_DIR)/*/*/*/*.c)
OBJS = $(patsubst $(SRC_DIR)/%.c,$(OBJ_DIR)/%.o,$(SRCS))
DEPS = $(OBJS:.o=.d)

CLIENT_SRCS = $(wildcard $(CLIENT_DIR)/*.py)
CLIENT_DIST_DIR = $(DIST_DIR)/client
CLIENT_DIST = $(patsubst $(CLIENT_DIR)/%.py,$(CLIENT_DIST_DIR)/%.py,$(CLIENT_SRCS))

.PHONY: build build-server build-client setup-dev test test-valgrind clear

# Full build
build: build-server build-client
	$(call MKDIR,$(DIST_DIR))
	$(call COPY,$(EXE),$(DIST_DIR)/)

# Development environment
setup-dev:
	$(SETUP_DEV)

# Server
build-server: $(EXE)

$(EXE): $(OBJS) | $(BIN_DIR)
	$(CC) $(OBJS) -o $@

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.c
	$(call MKDIR,$(dir $@))
	$(CC) $(CFLAGS) -c $< -o $@

$(BIN_DIR):
	$(call MKDIR,$@)

# Client
build-client: $(CLIENT_DIST) setup-dev

$(CLIENT_DIST_DIR)/%.py: $(CLIENT_DIR)/%.py
	$(call MKDIR,$(CLIENT_DIST_DIR))
	$(call COPY,$<,$@)

# Tests
test: setup-dev build-server
	$(VENV_PY) -m pytest $(TEST_DIR) -v

test-valgrind: setup-dev build-server
	VALGRIND=1 $(VENV_PY) -m pytest $(TEST_DIR) -v

# Cleanup
clear:
	$(call RMDIR,$(BIN_DIR))
	$(call RMDIR,$(OBJ_DIR))
	$(call RMDIR,$(DIST_DIR))
	$(call RMDIR,$(TEST_DIR)/.pytest_cache)
	$(call RMDIR,.pytest_cache)
	$(call RMDIR,.venv)
	$(RMPYCACHE)

-include $(DEPS)
