"""Where the game keeps the things this tool reads and writes."""
from __future__ import annotations

import re

SOURCE_LANGUAGE = "Chinese"  # Simplified Chinese; Traditional is "ChineseTraditional"
ENGLISH = "English"

# Paks that define the game folder
BASE_PAKS = ("Data/Gustav.pak", "Data/Shared.pak")
EXECUTABLES = ("bg3", "bg3.exe", "bg3_dx11.exe")  # native Linux, Vulkan, DirectX 11
# Huge audio and animation paks that never hold text
SKIP_PAKS = ("voice.pak", "english_animations.pak")

# Compiled conversations: every spoken line, narrator line and dialogue choice is named here
DIALOG_RE = re.compile(r"^(?:Mods|Public)/[^/]+/Story/DialogsBinary/.+\.lsf$")
# Handle lists for books, letters and newspapers (--include-books)
BOOKS_RE = re.compile(r"^(?:Mods|Public)/[^/]+/Localization/[^/]*(?:Books|Letters|Gazette)[^/]*\.lsf$", re.IGNORECASE)

_GUI = "Public/Game/GUI"
FONT_DIR = f"{_GUI}/Assets/Fonts"
FALLBACK_LIST = f"{_GUI}/FallbackFonts.lsx"
# The theme's two text fonts, and the files behind the fallback families
PRIMARY_FONTS = {"Alegreya": f"{FONT_DIR}/Alegreya/Alegreya-Regular.ttf",
                 "Alegreya Sans": f"{FONT_DIR}/AlegreyaSans/AlegreyaSans-Regular.ttf"}
FALLBACK_FONTS = {"Quadraat Offc Pro": f"{FONT_DIR}/QuadraatOffcPro/QuadraatOffcPro.ttf",
                  "Noto Serif SC": f"{FONT_DIR}/NotoSerifSC-Regular.otf"}
HANZI_FAMILY = "Noto Serif SC"
