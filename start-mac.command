#!/bin/bash
# Double-click to start RTI Compare (Mac). The first start installs what is needed (a few minutes).
# One-time setup needed: see README.md ("Mac").
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
	echo "Python 3 was not found."
	echo "Install it from https://www.python.org/downloads/ and try again."
	read -r -p "Press Enter to close..."
	exit 1
fi
if [ ! -x .venv/bin/python ]; then
	echo "First start: installing PyQt5 and numpy. This takes a few minutes..."
	if ! python3 -m venv .venv || ! .venv/bin/python -m pip install --upgrade pip \
		|| ! .venv/bin/python -m pip install -r requirements.txt; then
		echo "Installation failed. Check your internet connection and try again."
		rm -rf .venv
		read -r -p "Press Enter to close..."
		exit 1
	fi
fi
.venv/bin/python butterfly_viewer/rti_compare.py "$@" || read -r -p "Something went wrong (see above). Press Enter to close..."
