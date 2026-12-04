"""Regenerate the AXIOM logo files from axiom/ui/logo.py (single source of truth).

    python scripts/generate_assets.py

Outputs assets/logos/: axiom.svg, axiom-app.svg (with background), axiom-<size>.png
(transparent) and axiom.ico (16-256 px). Requires PySide6 and Pillow.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from axiom.ui import logo  # noqa: E402

OUT = ROOT / "assets" / "logos"
PNG_SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)


def main() -> None:
    _app = QApplication.instance() or QApplication([])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "axiom.svg").write_text(logo.svg(), encoding="utf-8")
    (OUT / "axiom-app.svg").write_text(logo.svg(with_background=True), encoding="utf-8")
    for s in PNG_SIZES:
        logo.render_pixmap(s).save(str(OUT / f"axiom-{s}.png"))
    big = Image.open(OUT / "axiom-256.png").convert("RGBA")
    big.save(OUT / "axiom.ico", sizes=[(s, s) for s in ICO_SIZES])
    print(f"Logos générés dans {OUT}")


if __name__ == "__main__":
    main()
