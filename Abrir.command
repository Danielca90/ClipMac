#!/bin/bash
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v ffmpeg >/dev/null || ! python3.13 -c 'import tkinter' 2>/dev/null; then
    echo "Instala las dependencias en Terminal: brew install ffmpeg python-tk@3.13"
    read -r -p "Presiona Enter para cerrar."
    exit 1
fi
exec python3.13 -m clipsmac
