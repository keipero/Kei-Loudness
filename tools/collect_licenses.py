"""Copy the license texts of everything bundled into the Windows build."""

import shutil
import sys
from importlib.metadata import distribution
from pathlib import Path

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
shutil.copy(Path(sys.base_prefix) / "LICENSE.txt", target / "Python-LICENSE.txt")
for text in (Path(__file__).parents[1] / "third_party").glob("*.txt"):
    shutil.copy(text, target)
lines = ["Bundled components", ""]
for name in ("PySide6-Essentials", "shiboken6", "numpy", "scipy", "PyAudioWPatch", "pyinstaller"):
    dist = distribution(name)
    meta = dist.metadata
    found = [f for f in dist.files or [] if ".dist-info" in str(f)
             and "Qt-Commercial" not in f.name  # the open-source license applies here
             and any(w in f.name.upper() for w in ("LICENSE", "LICENCE", "COPYING", "NOTICE", "GPL"))]
    for i, f in enumerate(found):
        shutil.copy(dist.locate_file(f), target / f"{name}-{i}-{f.name}")
    terms = meta.get("License-Expression") or (meta.get("License") or "see file").splitlines()[0]
    lines.append(f"{name} {dist.version}: {terms} ({len(found)} license files)")
lines += ["", "PySide6, shiboken6 and Qt: see Qt-PySide6-lgpl-3.0.txt and Qt-PySide6-gpl-3.0.txt.",
          "Qt and PySide6 are used under the LGPLv3 as separate, replaceable DLLs.",
          "Source code: https://download.qt.io/official_releases/QtForPython/ and",
          "https://download.qt.io/official_releases/qt/"]
(target / "README.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("\n".join(lines))
