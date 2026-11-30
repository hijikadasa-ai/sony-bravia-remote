"""最小化 / 关闭时的去向选择：收进托盘，还是变成桌面小组件。"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..widgets import set_variant


class MinimizeDialog(QDialog):
    """两个大按钮 + 记住选择。取消则保持窗口原样（不关闭）。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.result_mode: Optional[str] = None
        self.remember = False

        self.setWindowTitle("收起遥控器")
        self.setModal(True)
        self.setFixedWidth(360)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)

        title = QLabel("希望遥控器缩到哪里？")
        title.setObjectName("DialogTitle")
        root.addWidget(title)

        hint = QLabel(
            "桌面小组件是一个可随意拖动的小浮窗，只保留方向键、OK、电源、主页与音量，"
            "不占任务栏。随时可以拖回来或点「大屏」恢复完整界面。"
        )
        hint.setObjectName("Hint")
        hint.setWordWrap(True)
        hint.setMinimumHeight(48)
        root.addWidget(hint)

        buttons = QHBoxLayout()
        buttons.setSpacing(9)

        self.tray_btn = QPushButton("收进托盘")
        self.tray_btn.setFixedHeight(66)
        self.tray_btn.setToolTip("从任务栏消失，双击右下角托盘图标可再次呼出")
        self.tray_btn.clicked.connect(lambda: self._choose("tray"))
        buttons.addWidget(self.tray_btn, 1)

        self.mini_btn = QPushButton("桌面小组件")
        self.mini_btn.setFixedHeight(66)
        self.mini_btn.setToolTip("变成可拖动的小浮窗，常驻桌面")
        self.mini_btn.setStyleSheet("font-size:13px;")
        set_variant(self.mini_btn, "primary")
        self.mini_btn.clicked.connect(lambda: self._choose("mini"))
        buttons.addWidget(self.mini_btn, 1)
        root.addLayout(buttons)

        self.remember_cb = QCheckBox("记住我的选择（以后不再询问）")
        self.remember_cb.setChecked(True)
        root.addWidget(self.remember_cb)

        footer = QHBoxLayout()
        footer.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setFixedHeight(32)
        cancel.setMinimumWidth(72)
        set_variant(cancel, "ghost")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        root.addLayout(footer)

        self.mini_btn.setFocus(Qt.OtherFocusReason)

    def _choose(self, mode: str) -> None:
        self.result_mode = mode
        self.remember = self.remember_cb.isChecked()
        self.accept()
