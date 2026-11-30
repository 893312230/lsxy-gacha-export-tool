"""客户端主题：暖白纸感 + 钢蓝/金色点缀（亮色）。"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

BG = "#f5f2ea"
SURFACE = "#ffffff"
SURFACE_ALT = "#eef3f7"
BORDER = "#d9dfe6"
TEXT = "#1f2a37"
MUTED = "#63768a"
ACCENT = "#2f6fb5"
ACCENT_DARK = "#255a94"
GOLD = "#a8863f"
STEEL = "#294d60"
OK = "#2e8b57"
WARN = "#a8690b"
ERROR = "#c0392b"

QSS = f"""
* {{
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", sans-serif;
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QDialog, QWidget#Root {{
    background: {BG};
}}
QWidget#Sidebar {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
QWidget#TopBar {{
    background: {SURFACE};
    border-bottom: 1px solid {BORDER};
}}
QLabel#AppTitle {{
    font-size: 20px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#AppSubtitle {{
    color: {MUTED};
}}
QLabel#PageTitle {{
    font-size: 18px;
    font-weight: 700;
    color: {TEXT};
}}
QLabel#PageHint {{
    color: {MUTED};
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Gold {{
    color: {GOLD};
}}
QLabel#StatValue {{
    font-size: 22px;
    font-weight: 700;
    color: {ACCENT};
}}
QLabel#StatLabel {{
    color: {MUTED};
    font-size: 12px;
}}
QPushButton {{
    background: {ACCENT};
    color: #ffffff;
    border: 0;
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover {{ background: #3a7fc7; }}
QPushButton:pressed {{ background: {ACCENT_DARK}; }}
QPushButton:disabled {{ background: #dbe3ea; color: #8996a5; }}
QPushButton[variant="ghost"] {{
    background: transparent;
    color: {TEXT};
    border: 1px solid {BORDER};
}}
QPushButton[variant="ghost"]:hover {{
    border-color: {ACCENT};
    color: {ACCENT_DARK};
    background: #f7fafd;
}}
QPushButton[variant="gold"] {{
    background: {GOLD};
    color: #ffffff;
}}
QPushButton[variant="danger"] {{
    background: {ERROR};
    color: #ffffff;
}}
QPushButton[variant="danger"]:hover {{ background: #d04a3c; }}
QPushButton[variant="nav"] {{
    background: transparent;
    border: 0;
    border-left: 3px solid transparent;
    border-radius: 0;
    color: {MUTED};
    text-align: left;
    padding: 12px 16px;
    font-weight: 500;
}}
QPushButton[variant="nav"]:hover {{
    background: {SURFACE_ALT};
    color: {TEXT};
}}
QPushButton[variant="nav"]:checked {{
    background: #e7eef5;
    border-left-color: {ACCENT};
    color: {TEXT};
    font-weight: 700;
}}
QGroupBox, QFrame#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    margin-top: 10px;
    padding: 12px;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 12px;
    padding: 0 4px;
    color: {MUTED};
}}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QDateEdit, QPlainTextEdit, QTextEdit {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 7px;
    padding: 6px 8px;
    color: {TEXT};
    selection-background-color: #cfe2f6;
    selection-color: {TEXT};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QDateEdit:focus, QPlainTextEdit:focus {{
    border-color: {ACCENT};
}}
QComboBox QAbstractItemView {{
    background: #ffffff;
    border: 1px solid {BORDER};
    selection-background-color: #dbe9f7;
    selection-color: {TEXT};
}}
QTableWidget, QTableView {{
    background: #ffffff;
    alternate-background-color: #fafbfc;
    border: 1px solid {BORDER};
    border-radius: 8px;
    gridline-color: #e8edf2;
    selection-background-color: #dbe9f7;
    selection-color: {TEXT};
}}
QHeaderView::section {{
    background: {SURFACE_ALT};
    color: #455a6b;
    border: 0;
    border-bottom: 1px solid {BORDER};
    padding: 7px 6px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: {SURFACE_ALT}; border: 0; }}
QListWidget, QTreeWidget {{
    background: #ffffff;
    border: 1px solid {BORDER};
    border-radius: 8px;
}}
QListWidget::item, QTreeWidget::item {{ padding: 6px; }}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background: #dbe9f7;
    color: {TEXT};
}}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 8px; top: -1px; background: #ffffff; }}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 8px 14px;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom-color: {ACCENT}; }}
QProgressBar {{
    background: #edf1f5;
    border: 1px solid {BORDER};
    border-radius: 6px;
    text-align: center;
    height: 14px;
}}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 6px; }}
QScrollArea {{ border: 0; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #c7d2db; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #c7d2db; border-radius: 5px; min-width: 30px; }}
QStatusBar {{ background: {SURFACE}; border-top: 1px solid {BORDER}; color: {MUTED}; }}
QMenuBar {{ background: {SURFACE}; color: {TEXT}; }}
QMenuBar::item:selected {{ background: {SURFACE_ALT}; }}
QMenu {{ background: #ffffff; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 6px 22px; border-radius: 5px; }}
QMenu::item:selected {{ background: #dbe9f7; color: {TEXT}; }}
QCheckBox {{ spacing: 6px; }}
QSplitter::handle {{ background: {BORDER}; }}
QFrame#DomainCard {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#DomainCard:hover {{
    border-color: {ACCENT};
    background: #fbfdff;
}}
QLabel#DomainTitle {{
    font-size: 13px;
    font-weight: 700;
    color: {STEEL};
}}
QLabel#StatusPill {{
    border-radius: 9px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#StatusPill[variant="pill-ok"] {{ background: #e4f3ea; color: {OK}; }}
QLabel#StatusPill[variant="pill-warn"] {{ background: #fbf0d8; color: {WARN}; }}
QLabel#StatusPill[variant="pill-missing"] {{ background: #fbe7e3; color: {ERROR}; }}
QLabel#StatusPill[variant="pill-info"] {{ background: {SURFACE_ALT}; color: {MUTED}; }}
QFrame#EmptyCard {{
    background: #fbfaf6;
    border: 1px dashed {BORDER};
    border-radius: 12px;
}}
QLabel#EmptyTitle {{
    font-size: 15px;
    font-weight: 700;
    color: {TEXT};
}}
QFrame#IssueRow {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 9px;
}}
QFrame#IssueRow:hover {{ border-color: {ACCENT}; }}
QLabel#IssueDot {{ font-size: 12px; }}
QLabel#IssueDot[variant="missing"] {{ color: {ERROR}; }}
QLabel#IssueDot[variant="warn"] {{ color: {WARN}; }}
QLabel#IssueDot[variant="ok"] {{ color: {OK}; }}
QLabel#IssueTitle {{ font-weight: 600; color: {TEXT}; }}
QFrame#PlayerCard {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ffffff, stop:1 #f2f7fb);
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel#PlayerName {{ font-size: 22px; font-weight: 700; color: {STEEL}; }}
QLabel#HeroHint {{ color: {MUTED}; }}
QToolTip {{
    background: #fffdf6;
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 5px;
}}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#fafbfc"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#cfe2f6"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#fffdf6"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#98a6b3"))
    app.setPalette(palette)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setStyleSheet(QSS)
