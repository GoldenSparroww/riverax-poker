CC = gcc
CFLAGS += -Wall -Wextra -std=c11 -pedantic -g -Iinclude -MMD -MP
NAME = riverax_server

SRC_DIR = src
OBJ_DIR = obj
BIN_DIR = bin
TEST_DIR = test

ifeq ($(OS),Windows_NT)
    SHELL    := cmd.exe
    EXE       = $(BIN_DIR)/$(NAME).exe
    RUN_CMD   = $(BIN_DIR)\$(NAME).exe
    VENV_PY   = .venv/Scripts/python.exe
    SETUP_VENV = powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_venv.ps1
    MKDIR     = if not exist "$(1)" mkdir "$(1)"
    RMDIR     = if exist "$(subst /,\,$(1))" rmdir /S /Q "$(subst /,\,$(1))"
    RMPYCACHE = for /d /r $(TEST_DIR) %%d in (__pycache__) do @if exist "%%d" rmdir /S /Q "%%d"
else
    EXE       = $(BIN_DIR)/$(NAME)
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

.PHONY: build run test clear

build: $(EXE)

$(EXE): $(OBJS) | $(BIN_DIR)
	$(CC) $(OBJS) -o $@

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.c | $(OBJ_DIR)
	$(CC) $(CFLAGS) -c $< -o $@

$(BIN_DIR) $(OBJ_DIR):
	$(call MKDIR,$@)

run: $(EXE)
	$(RUN_CMD)

VENV_READY = .venv/.ready

$(VENV_READY): test/requirements.txt scripts/setup_venv.sh scripts/setup_venv.ps1
	$(SETUP_VENV)

test: build $(VENV_READY)
	$(VENV_PY) -m pytest $(TEST_DIR) -v

clear:
	$(call RMDIR,$(BIN_DIR))
	$(call RMDIR,$(OBJ_DIR))
	$(call RMDIR,$(TEST_DIR)/.pytest_cache)
	$(call RMDIR,.pytest_cache)
	$(RMPYCACHE)

-include $(DEPS)
