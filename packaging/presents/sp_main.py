"""ShepherdPresents for Windows and Mac: points the app at its bundled Bible, songs,
backgrounds and fonts, then starts it. Built by .github/workflows/presents-desktop.yml."""
import os
import sys

base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("SP_SYSTEM_DATA", os.path.join(base, "data"))
os.environ.setdefault("SP_FONTS_DIR", os.path.join(base, "fonts"))
os.environ.setdefault("SP_APP_ICON", os.path.join(base, "shepherdpresents.png"))

from shepherdpresents.app import main  # noqa: E402

if __name__ == "__main__":
    main()
