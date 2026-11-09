CC = gcc
CFLAGS += -Wall -Wextra -std=c11 -pedantic -g -I$(SERVER_DIR)/include -MMD -MP
NAME = riverax_server
CLIENT_NAME = riverax_client

APP_DIR = app
SERVER_DIR = $(APP_DIR)/server
CLIENT_DIR = $(APP_DIR)/client
DIST_DIR = dist
SRC_DIR = $(SERVER_DIR)/src
OBJ_DIR = $(SERVER_DIR)/obj
BIN_DIR = $(SERVER_DIR)/bin
CLIENT_BIN_DIR = $(CLIENT_DIR)/bin
CLIENT_BUILD_DIR = $(CLIENT_DIR)/build
TEST_DIR = tests

ifeq ($(OS),Windows_NT)
    SHELL    := cmd.exe
    EXE       = $(BIN_DIR)/$(NAME).exe
    CLIENT_EXE = $(CLIENT_BIN_DIR)/$(CLIENT_NAME).exe
    COPY      = copy /Y "$(subst /,\,$(1))" "$(subst /,\,$(2))" >nul
    RUN_CMD   = $(subst /,\,$(BIN_DIR))\$(NAME).exe
    VENV_PY   = .venv/Scripts/python.exe
    SETUP_VENV = powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_venv.ps1
    MKDIR     = if not exist "$(1)" mkdir "$(1)"
    RMDIR     = if exist "$(subst /,\,$(1))" rmdir /S /Q "$(subst /,\,$(1))"
    RMPYCACHE = for /d /r $(TEST_DIR) %%d in (__pycache__) do @if exist "%%d" rmdir /S /Q "%%d"
else
    EXE       = $(BIN_DIR)/$(NAME)
    CLIENT_EXE = $(CLIENT_BIN_DIR)/$(CLIENT_NAME)
    COPY      = cp -f "$(1)" "$(2)"
    RUN_CMD   = ./$(EXE)
    VENV_PY   = .venv/bin/python
    SETUP_VENV = sh scripts/setup_venv.sh
    MKDIR     = mkdir -p "$(1)"
    RMDIR     = rm -rf "$(1)"
    RMPYCACHE = find $(TEST_DIR) -type d -name __pycache__ -prune -exec rm -rf {} +
endif

SRCS = $(wildcard $(SRC_DIR)/*.c)
OBJS = $(patsubst $(SRC_DIR)/%.c,$(OBJ_DIR)/%.o,$(SRCS))
DEPS = $(OBJS:.o=.d)

.PHONY: build build-server build-client dist run test clean clear

build: build-server build-client

build-server: $(EXE)

build-client: $(CLIENT_EXE)

dist: build
	$(call MKDIR,$(DIST_DIR))
	$(call COPY,$(EXE),$(DIST_DIR)/)
	$(call COPY,$(CLIENT_EXE),$(DIST_DIR)/)

$(EXE): $(OBJS) | $(BIN_DIR)
	$(CC) $(OBJS) -o $@

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.c | $(OBJ_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BIN_DIR) $(OBJ_DIR):
	$(call MKDIR,$@)

run: $(EXE)
	$(RUN_CMD)

VENV_READY = .venv/.ready

$(VENV_READY): $(TEST_DIR)/requirements.txt $(CLIENT_DIR)/requirements.txt scripts/setup_venv.sh scripts/setup_venv.ps1
	$(SETUP_VENV)

$(CLIENT_EXE): $(CLIENT_DIR)/main.py $(VENV_READY)
	$(VENV_PY) -m PyInstaller --onefile --noconfirm --name $(CLIENT_NAME) --distpath $(CLIENT_BIN_DIR) --workpath $(CLIENT_BUILD_DIR) --specpath $(CLIENT_BUILD_DIR) $(CLIENT_DIR)/main.py

test: build-server $(VENV_READY)
	$(VENV_PY) -m pytest $(TEST_DIR) -v

clear: clean

clean:
	$(call RMDIR,$(BIN_DIR))
	$(call RMDIR,$(OBJ_DIR))
	$(call RMDIR,$(CLIENT_BIN_DIR))
	$(call RMDIR,$(CLIENT_BUILD_DIR))
	$(call RMDIR,$(DIST_DIR))
	$(call RMDIR,$(TEST_DIR)/.pytest_cache)
	$(call RMDIR,.pytest_cache)
	$(call RMDIR,.venv)
	$(RMPYCACHE)

-include $(DEPS)
