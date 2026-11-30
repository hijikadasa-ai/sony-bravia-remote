"""桌面小组件：可随意拖动的迷你遥控器。

只保留最常用的几个键：方向盘 + OK、电源、主页、返回、音量。
无边框、置顶、不占任务栏，按住空白处即可拖动，拖到屏幕边缘自动吸附，
位置记忆在配置里，下次呼出还原。

与主窗口共用同一个 RemoteService 与指令队列，所以指令顺序、错误处理、
配对引导都和完整界面完全一致；这里只做更紧凑的呈现。
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from ..core.errors import AuthRequired, NetworkError, TvError
from . import theme
from .widgets import DPad, HoldButton, StatusDot, set_variant

SHADOW = 9          # 窗口四周留给阴影的透明边距
PANEL_W = 168       # 面板宽度（不含阴影）
DPAD_SIZE = 148

MINI_STYLE = f"""
QWidget#MiniPanel {{
    background: rgba(19, 22, 27, 236);
    border: 1px solid rgba(96, 108, 128, 0.55);
    border-radius: 18px;
}}
QLabel#MiniTitle {{
    color: {theme.TEXT_DIM};
    font-size: 10px;
    letter-spacing: 1px;
}}
QLabel#MiniVolume {{
    color: {theme.TEXT};
    font-size: 14px;
    font-weight: 600;
}}
QLabel#MiniVolume[state="muted"] {{ color: {theme.TEXT_DIM}; }}
QPushButton#MiniChip {{
    background: transparent;
    border: none;
    border-radius: 6px;
    color: {theme.TEXT_DIM};
    font-size: 10px;
    padding: 0px;
}}
QPushButton#MiniChip:hover {{ background: rgba(255, 255, 255, 0.09); color: {theme.TEXT}; }}
QPushButton#MiniChip:pressed {{ background: rgba(75, 139, 245, 0.35); }}

/* 常用键：电源 / 主页 / 返回（小组件是独立顶层窗口，需自带样式） */
QPushButton#MiniKey {{
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(120, 134, 156, 0.32);
    border-radius: 10px;
    color: {theme.TEXT};
    font-size: 12px;
    padding: 0px;
}}
QPushButton#MiniKey:hover {{ background: rgba(255, 255, 255, 0.13); border-color: rgba(150, 165, 190, 0.55); }}
QPushButton#MiniKey:pressed {{ background: rgba(75, 139, 245, 0.38); border-color: {theme.ACCENT}; }}
QPushButton#MiniKey[variant="danger"] {{
    background: rgba(86, 34, 38, 0.62);
    border: 1px solid rgba(150, 66, 70, 0.65);
    color: #ff8b88;
}}
QPushButton#MiniKey[variant="danger"]:hover {{ background: rgba(110, 43, 48, 0.78); border-color: rgba(180, 80, 84, 0.8); }}
QPushButton#MiniKey[variant="danger"]:pressed {{ background: rgba(140, 52, 58, 0.9); }}
"""


class _Grip(QWidget):
    """左上角的拖动柄（自绘点阵，不依赖字体符号）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(10, 16)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.TEXT_DIM))
        for row in range(2):
            for col in range(2):
                p.drawEllipse(QPointF(2.5 + col * 5.0, 5.0 + row * 6.0), 1.4, 1.4)
        p.end()


class _VolumeLabel(QLabel):
    """音量数值：滚轮可加减，点击可静音。"""

    stepped = Signal(int)
    clicked = Signal()

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta:
            self.stepped.emit(1 if delta > 0 else -1)
        event.accept()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)


class MiniRemote(QWidget):
    """桌面迷你遥控。"""

    def __init__(self, main_window) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.main = main_window
        self.config = main_window.config
        self.service = main_window.service

        self._drag_offset: Optional[QPoint] = None
        self._bare_title = "BRAVIA"
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._clear_flash)

        self.setWindowTitle("索尼电视遥控器 · 小组件")
        self.setStyleSheet(MINI_STYLE)
        self._build()
        self.adjustSize()
        self.setFixedSize(PANEL_W + SHADOW * 2, self.sizeHint().height())

    # ================================================================== 构建
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(SHADOW, SHADOW, SHADOW, SHADOW)
        outer.setSpacing(0)

        self.panel = QWidget(self)
        self.panel.setObjectName("MiniPanel")
        self.panel.setFixedWidth(PANEL_W)
        outer.addWidget(self.panel)

        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(7)

        # ---- 拖动条：拖动柄 + 状态点 + 标题 + 大屏 / 收起
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(6)
        bar.addWidget(_Grip())
        self.dot = StatusDot()
        bar.addWidget(self.dot)
        self.title = QLabel(self._bare_title)
        self.title.setObjectName("MiniTitle")
        bar.addWidget(self.title)
        bar.addStretch(1)

        self.expand_btn = HoldButton("大屏")
        self.expand_btn.setObjectName("MiniChip")
        self.expand_btn.setFixedSize(30, 18)
        self.expand_btn.setToolTip("打开完整遥控器")
        self.expand_btn.fired.connect(self._expand)
        bar.addWidget(self.expand_btn)

        self.close_btn = HoldButton("×")
        self.close_btn.setObjectName("MiniChip")
        self.close_btn.setFixedSize(18, 18)
        self.close_btn.setToolTip("收起小组件（留在系统托盘）")
        self.close_btn.fired.connect(self._collapse)
        bar.addWidget(self.close_btn)
        lay.addLayout(bar)

        # ---- 电源 / 主页 / 返回
        top = QHBoxLayout()
        top.setSpacing(6)
        self.power_btn = HoldButton("电源")
        self.power_btn.setObjectName("MiniKey")
        self.power_btn.setFixedHeight(30)
        self.power_btn.setToolTip("开机 / 关机")
        set_variant(self.power_btn, "danger")
        self.power_btn.fired.connect(lambda: self._do("电源", self.service.power_toggle))
        top.addWidget(self.power_btn, 1)

        self.home_btn = HoldButton("主页")
        self.home_btn.setObjectName("MiniKey")
        self.home_btn.setFixedHeight(30)
        self.home_btn.setToolTip("回到电视主页")
        self.home_btn.fired.connect(lambda: self._press("Home"))
        top.addWidget(self.home_btn, 1)

        self.back_btn = HoldButton("返回")
        self.back_btn.setObjectName("MiniKey")
        self.back_btn.setFixedHeight(30)
        self.back_btn.setToolTip("返回上一级")
        self.back_btn.fired.connect(lambda: self._press("Return"))
        top.addWidget(self.back_btn, 1)
        lay.addLayout(top)

        # ---- 方向盘
        self.dpad = DPad(size=DPAD_SIZE)
        self.dpad.keyPressed.connect(self._press)
        lay.addWidget(self.dpad, 0, Qt.AlignHCenter)

        # ---- 音量
        vol = QHBoxLayout()
        vol.setSpacing(6)
        self.vol_down = HoldButton("−", repeat=True)
        self.vol_down.setFixedSize(40, 30)
        self.vol_down.setToolTip("音量 −（可长按）")
        self.vol_down.setStyleSheet("font-size:16px; border-radius:10px;")
        self.vol_down.fired.connect(lambda: self._press("VolumeDown"))
        vol.addWidget(self.vol_down)

        self.volume_label = _VolumeLabel("--")
        self.volume_label.setObjectName("MiniVolume")
        self.volume_label.setAlignment(Qt.AlignCenter)
        self.volume_label.setToolTip("滚轮调音量，点击静音")
        self.volume_label.setCursor(Qt.PointingHandCursor)
        self.volume_label.stepped.connect(self._wheel_volume)
        self.volume_label.clicked.connect(lambda: self._do("静音", self.service.toggle_mute))
        vol.addWidget(self.volume_label, 1)

        self.vol_up = HoldButton("+", repeat=True)
        self.vol_up.setFixedSize(40, 30)
        self.vol_up.setToolTip("音量 +（可长按）")
        self.vol_up.setStyleSheet("font-size:16px; border-radius:10px;")
        self.vol_up.fired.connect(lambda: self._press("VolumeUp"))
        vol.addWidget(self.vol_up)
        lay.addLayout(vol)

    # ================================================================== 指令
    def _press(self, name: str) -> None:
        self.main.cmd_runner.submit(lambda: self.service.press(name), on_err=self._on_error)

    def _do(self, label: str, fn) -> None:
        self.main.cmd_runner.submit(fn, on_err=self._on_error)

    def _wheel_volume(self, step: int) -> None:
        self._press("VolumeUp" if step > 0 else "VolumeDown")

    def _on_error(self, exc: Exception) -> None:
        if isinstance(exc, AuthRequired):
            # 配对必须在完整界面里完成，先把主窗口摆出来再走统一错误分级
            self.main.show_full()
            self.main._on_error(exc)
            return
        if isinstance(exc, NetworkError):
            self._flash("电视未响应", "#ff8b88")
            return
        if isinstance(exc, TvError):
            self._flash(str(exc)[:14], "#ff8b88")
            return
        self._flash(f"失败：{exc}"[:16], "#ff8b88")

    # ================================================================== 状态
    def apply_state(self, state) -> None:
        if state.needs_pairing:
            self.dot.set_color("#e0a33a")
        elif not state.online:
            self.dot.set_color(theme.DANGER)
        elif state.power == "standby":
            self.dot.set_color("#e0a33a")
        else:
            self.dot.set_color(theme.OK_GREEN)

        if not state.online:
            self.volume_label.setText("--")
            self.volume_label.setProperty("state", "")
        elif state.muted:
            self.volume_label.setText("静音")
            self.volume_label.setProperty("state", "muted")
        else:
            self.volume_label.setText(str(state.volume))
            self.volume_label.setProperty("state", "")
        style = self.volume_label.style()
        style.unpolish(self.volume_label)
        style.polish(self.volume_label)

    def _flash(self, text: str, color: str = "", msec: int = 1800) -> None:
        self.title.setText(text)
        self.title.setStyleSheet(f"color:{color};" if color else "")
        self._flash_timer.start(msec)

    def notify(self, text: str, msec: int = 2200) -> None:
        """在标题位置短暂提示一句（不占额外空间）。"""
        self._flash(text, "", msec)

    def _clear_flash(self) -> None:
        self.title.setText(self._bare_title)
        self.title.setStyleSheet("")

    # ================================================================== 位置
    def present(self) -> None:
        """还原上次位置并显示。"""
        self._restore_position()
        self.show()
        self.raise_()

    def _restore_position(self) -> None:
        x, y = int(self.config.ui.mini_x), int(self.config.ui.mini_y)
        if x >= 0 and y >= 0:
            screen = QApplication.screenAt(QPoint(x + self.width() // 2, y + self.height() // 2))
            if screen is not None:
                self.move(x, y)
                return
        # 默认：右下角，留出托盘与任务栏的位置
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        self.move(area.right() - self.width() - 24, area.bottom() - self.height() - 64)

    def _clamp_to_screen(self) -> None:
        center = self.geometry().center()
        screen = QApplication.screenAt(center) or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        x = max(area.left(), min(self.x(), area.right() - self.width() + 1))
        y = max(area.top(), min(self.y(), area.bottom() - self.height() + 1))
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def _snap_to_edges(self) -> None:
        """靠近屏幕边缘时自动吸附，贴边摆放更整齐。"""
        self._clamp_to_screen()
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        threshold = 34
        x, y = self.x(), self.y()
        if abs(x - area.left()) <= threshold:
            x = area.left()
        if abs(area.right() - (x + self.width()) + 1) <= threshold:
            x = area.right() - self.width() + 1
        if abs(y - area.top()) <= threshold:
            y = area.top()
        if abs(area.bottom() - (y + self.height()) + 1) <= threshold:
            y = area.bottom() - self.height() + 1
        self.move(x, y)

    def _save_position(self) -> None:
        self.config.ui.mini_x = self.x()
        self.config.ui.mini_y = self.y()
        try:
            self.config.save()
        except OSError:
            pass

    # ================================================================== 事件
    def _expand(self) -> None:
        self.main.show_full()

    def _open_settings(self) -> None:
        # 设置对话框挂在主窗口上，先把完整界面摆出来再打开
        self.main.show_full()
        self.main.open_settings()

    def _collapse(self) -> None:
        self.hide()
        self.main.hidden_to_tray.emit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self._snap_to_edges()
            self._save_position()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._expand()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.addAction("打开完整遥控器").triggered.connect(self._expand)
        menu.addAction("收起到系统托盘").triggered.connect(self._collapse)
        menu.addSeparator()
        menu.addAction("设置…").triggered.connect(self._open_settings)
        menu.addSeparator()
        menu.addAction("退出程序").triggered.connect(self.main.quit_requested.emit)
        menu.exec(event.globalPos())

    def hideEvent(self, event) -> None:
        self._save_position()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        """在面板外侧画几层半透明圆角，模拟柔和投影。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        geo = self.panel.geometry()
        for index, alpha in enumerate((24, 18, 12)):
            spread = index * 2
            rect = QRectF(geo).adjusted(-spread, -spread + 1 + index, spread, spread + 2 + index)
            p.setBrush(QColor(0, 0, 0, alpha))
            p.drawRoundedRect(rect, 18 + spread, 18 + spread)
        p.end()
