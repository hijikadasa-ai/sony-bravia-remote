"""开发用：离屏渲染桌面小组件，检查布局与字体（不联网、不读写用户配置）。"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("SONY_REMOTE_HOME", os.path.join(ROOT, ".preview_home"))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication

from app.config import Config
from app.core import keys as keydb
from app.core.service import DeviceState, RemoteService
from app.ui.main_window import MainWindow
from app.ui.mini_widget import MiniRemote
from app.ui.tasks import TaskRunner


def main() -> None:
    app = QApplication(sys.argv)
    cfg = Config()
    service = RemoteService(cfg)
    runner = TaskRunner(max_threads=1)
    win = MainWindow(cfg, service, runner)

    mini = MiniRemote(win)
    state = DeviceState(
        model="XR-85X90K", online=True, power="active", volume=8, muted=False,
        max_volume=100, latency_ms=13, keys=dict(keydb.KEY_CODES),
    )
    mini.apply_state(state)
    mini.move(-4000, -4000)   # 移出可视区，避免打断使用者
    mini.show()
    app.processEvents()

    out = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(out, ".preview_mini.png")
    mini.grab().save(path)
    win.tabs.setCurrentIndex(0)
    mini.close()
    print(f"rendered {path}  size={mini.width()}x{mini.height()}")
    # 三个按钮的实际宽度，确认文字不被裁
    for btn in (mini.power_btn, mini.home_btn, mini.back_btn):
        print(f"  {btn.text()}: {btn.width()}x{btn.height()} hint={btn.sizeHint().width()}")


if __name__ == "__main__":
    main()
