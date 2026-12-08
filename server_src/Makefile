CC = gcc
CFLAGS += -Wall -Wextra -std=c11 -pedantic -g -D_POSIX_C_SOURCE=200809L -I$(SRC_DIR) -MMD -MP
EXE = riverax_server

SRC_DIR = src
OBJ_DIR = obj

# Modules in subdirectories of src/
SRCS = $(wildcard $(SRC_DIR)/*.c $(SRC_DIR)/*/*.c)
OBJS = $(patsubst $(SRC_DIR)/%.c,$(OBJ_DIR)/%.o,$(SRCS))
DEPS = $(OBJS:.o=.d)

.PHONY: build clear

build: $(EXE)

$(EXE): $(OBJS)
	$(CC) $(OBJS) -o $@

$(OBJ_DIR)/%.o: $(SRC_DIR)/%.c
	mkdir -p $(dir $@)
	$(CC) $(CFLAGS) -c $< -o $@

clear:
	rm -rf obj riverax_server

-include $(DEPS)
