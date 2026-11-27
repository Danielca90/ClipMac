"""Entry point for the Windows executable."""

import sys
from pathlib import Path

from clipsmac.app import App


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--verify-window":
        app = App()
        app.detect = lambda: None
        app.update()
        assert app.viewer.winfo_exists() and app.camera.winfo_exists()
        app.shutdown()
        Path(sys.argv[2]).write_text("ClipMac initialized successfully.", encoding="utf-8")
    else:
        App().mainloop()
