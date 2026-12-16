"""python -m airpointer [--demo] [--dry-run] [--data-dir DIR]"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="airpointer", description="用攝影機追蹤手部來控制滑鼠游標")
    parser.add_argument("--demo", action="store_true", help="用模擬的雙手代替攝影機，並且不控制真正的滑鼠")
    parser.add_argument("--dry-run", action="store_true", help="使用攝影機，但不控制真正的滑鼠")
    parser.add_argument("--data-dir", type=Path, default=Path("data"), help="設定、校正與實驗結果的資料夾")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from PyQt6.QtWidgets import QApplication

    from .calibration import Calibration
    from .mouse import NullMouse, SystemMouse
    from .tracker import CameraSource, SimulatedSource
    from .ui.main_window import MainWindow
    from .ui import theme

    app = QApplication(sys.argv[:1])
    theme.apply(app)
    window = MainWindow(args.data_dir, (lambda _: SimulatedSource()) if args.demo else CameraSource,
                        NullMouse if args.demo or args.dry_run else SystemMouse)
    if args.demo:          # the simulated hand cannot follow calibration targets
        window.calibration = Calibration.fit(SimulatedSource.CORNERS, dominant_hand="Right")
        window.toggle_camera()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
