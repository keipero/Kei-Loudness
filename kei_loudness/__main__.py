import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from .capture import LoopbackMonitor
from .ui import MonitorWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Kei-Loudness")
    frozen = getattr(sys, "frozen", False)
    folder = Path(sys.executable).parent if frozen else Path(__file__).parents[1]
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    monitor = LoopbackMonitor(settings.value("device", "") or None)
    monitor.start()
    window = MonitorWindow(monitor, settings)
    window.show()
    try:
        return app.exec()
    finally:
        monitor.stop()


if __name__ == "__main__":
    sys.exit(main())
