# The client is plain Python without external packages, the build only prepares
# a virtual environment (.venv) with a suitable Python.

ifeq ($(OS),Windows_NT)
   SHELL := cmd.exe
   SETUP = powershell -NoProfile -ExecutionPolicy Bypass -File setup_dev.ps1
   CLEAR = powershell -NoProfile -Command "Remove-Item -Recurse -Force -ErrorAction SilentlyContinue .venv, __pycache__, client_*.log; exit 0"
else
   SETUP = bash setup_dev.sh
   CLEAR = rm -rf .venv __pycache__ client_*.log
endif

.PHONY: build clear

build:
	$(SETUP)

clear:
	$(CLEAR)
