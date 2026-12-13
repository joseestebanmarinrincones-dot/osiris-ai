from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from ..paths import resource_path

# Paleta principal.
CYAN = "#58e6ff"
CYAN_SOFT = "#2b9fbe"
CYAN_DARK = "#123845"
AMBER = "#ffbd5c"
VIOLET = "#a99bff"
RED = "#ff6578"
GREEN = "#74f7c6"
TEXT = "#e4fbff"
MUTED = "#7fa9b8"
MUTED_DARK = "#4d7484"
BG = "#040a12"
PANEL = "#07141f"
PANEL_2 = "#0a1d2a"
BORDER = "#174154"


def color(hex_value: str, alpha: int = 255) -> QColor:
    c = QColor(hex_value)
    c.setAlpha(alpha)
    return c


def font(size: int | float, weight: QFont.Weight = QFont.Weight.Normal, family: str | None = None) -> QFont:
    result = QFont()
    result.setFamilies([family or "Segoe UI", "Segoe UI", "Arial"])
    result.setPointSizeF(float(size))
    result.setWeight(weight)
    return result


def spaced_font(
    size: int | float,
    weight: QFont.Weight = QFont.Weight.Medium,
    spacing: float = 1.6,
    family: str = "Bahnschrift",
) -> QFont:
    result = font(size, weight, family)
    result.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return result


def mono_font(size: int | float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    result = font(size, weight, "Consolas")
    result.setStyleHint(QFont.StyleHint.Monospace)
    return result


def app_icon() -> QIcon:
    path = resource_path("assets", "icon.png")
    if path.exists():
        return QIcon(str(path))
    return QIcon()


def apply_base_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setFont(font(10))
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#06111d"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Base, QColor("#081a28"))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#0a1d2a"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Button, QColor("#0a1d2a"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#1b6d85"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#07141f"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT))
    app.setPalette(palette)
    app.setWindowIcon(app_icon())
    app.setStyleSheet(
        f"""
        QToolTip {{
            color: {TEXT};
            background-color: #061521;
            border: 1px solid #1c546b;
            border-radius: 6px;
            padding: 6px 8px;
        }}
        QMenu {{
            background-color: #061521;
            color: {TEXT};
            border: 1px solid #1c546b;
            border-radius: 8px;
            padding: 6px;
        }}
        QMenu::item {{
            padding: 7px 26px 7px 20px;
            border-radius: 5px;
            background: transparent;
        }}
        QMenu::item:selected {{ background-color: #0f3a4c; }}
        QMenu::separator {{ height: 1px; background: #153848; margin: 5px 8px; }}
        QMessageBox {{ background-color: #06111d; color: {TEXT}; }}
        """
    )


def settings_stylesheet() -> str:
    chevron = resource_path("assets", "chevron.png").as_posix()
    return f"""
    QDialog#SettingsDialog {{
        background-color: #050f19;
        color: {TEXT};
    }}
    QWidget {{
        color: {TEXT};
        font-family: "Segoe UI";
        font-size: 10pt;
    }}
    QLabel#DialogTitle {{
        font-family: "Bahnschrift";
        font-size: 20pt;
        font-weight: 600;
        color: {TEXT};
    }}
    QLabel#DialogSubtitle {{
        color: {MUTED};
        font-size: 9pt;
    }}
    QLabel#SectionHint {{
        color: {MUTED};
        font-size: 9pt;
    }}
    QLabel#KeyHint {{
        color: {MUTED};
        font-size: 8.5pt;
    }}
    QTabWidget::pane {{
        border: 1px solid #173d4e;
        border-radius: 10px;
        background-color: #071521;
        top: -1px;
        padding: 12px;
    }}
    QTabBar::tab {{
        background: transparent;
        color: {MUTED};
        padding: 9px 18px;
        margin-right: 4px;
        border: 1px solid transparent;
        border-top-left-radius: 7px;
        border-top-right-radius: 7px;
        font-family: "Bahnschrift";
        letter-spacing: 1px;
    }}
    QTabBar::tab:selected {{
        color: {CYAN};
        background: #0a2433;
        border: 1px solid #1d5268;
        border-bottom-color: #0a2433;
    }}
    QTabBar::tab:hover {{ color: {TEXT}; }}
    QGroupBox {{
        border: 1px solid #173d4e;
        border-radius: 9px;
        margin-top: 14px;
        padding: 14px 12px 10px 12px;
        font-family: "Bahnschrift";
        color: {CYAN};
        letter-spacing: 1px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 14px;
        padding: 0 5px;
        color: {CYAN};
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background-color: #081a28;
        border: 1px solid #1b4a5f;
        border-radius: 6px;
        padding: 7px 9px;
        color: {TEXT};
        selection-background-color: #1b6d85;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border: 1px solid {CYAN_SOFT}; }}
    QLineEdit:disabled, QComboBox:disabled {{ color: #577b89; background: #06131d; }}
    QComboBox::drop-down {{
        border: none;
        width: 26px;
        subcontrol-origin: padding;
        subcontrol-position: center right;
    }}
    QComboBox::down-arrow {{
        image: url("{chevron}");
        width: 12px;
        height: 8px;
    }}
    QComboBox QAbstractItemView {{
        background-color: #081a28;
        color: {TEXT};
        border: 1px solid #1b4a5f;
        selection-background-color: #12455b;
        outline: none;
    }}
    QPushButton {{
        background-color: #0b2939;
        border: 1px solid #1d566d;
        border-radius: 6px;
        padding: 8px 16px;
        color: {TEXT};
        font-family: "Bahnschrift";
        letter-spacing: 0.4px;
    }}
    QPushButton:hover {{ background-color: #113b50; border-color: #2e8eab; }}
    QPushButton:pressed {{ background-color: #0a2331; }}
    QPushButton:disabled {{ color: #567582; background: #07141f; border-color: #123039; }}
    QPushButton#PrimaryButton {{
        background-color: #0d6079;
        border: 1px solid #39c7e8;
        color: #ffffff;
        font-weight: 600;
    }}
    QPushButton#PrimaryButton:hover {{ background-color: #117e9e; }}
    QPushButton#LinkButton {{
        background: transparent;
        border: none;
        color: {CYAN};
        padding: 2px;
        text-align: left;
    }}
    QPushButton#LinkButton:hover {{ color: #b8f5ff; }}
    QCheckBox {{ color: {TEXT}; spacing: 8px; }}
    QCheckBox::indicator {{
        width: 16px; height: 16px;
        border: 1px solid #2a6a83;
        border-radius: 4px;
        background: #071a27;
    }}
    QCheckBox::indicator:checked {{ background-color: #1a8da8; border-color: {CYAN}; }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: #12313f;
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {CYAN};
        border: 1px solid #c8f8ff;
        width: 13px;
        height: 13px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    QSlider::sub-page:horizontal {{ background: #1f8ba5; border-radius: 2px; }}
    QScrollBar:vertical {{
        background: transparent; width: 9px; margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #1b4a5f; min-height: 24px; border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{ background: #2a718c; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    """
