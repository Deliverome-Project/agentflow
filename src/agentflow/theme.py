"""Deliverome / Accessible Surfaceome typography and tokens, shared by desktop and plots."""

from pathlib import Path

ASSETS = Path(__file__).parent / "assets" / "fonts"
BERRY = "#922038"
CORAL = "#e2655e"
INK = "#1f1718"
MUTED = "#6f5d5a"
BG = "#ffffff"
LINE = "#e7e7ea"
SOFT = "#fcf7f8"


def setup_plots():
    import matplotlib as mpl
    from matplotlib import font_manager

    for path in ASSETS.glob("*.ttf"):
        if str(path) not in {f.fname for f in font_manager.fontManager.ttflist}:
            font_manager.fontManager.addfont(path)
    mpl.rcParams.update(
        {
            "font.family": "Manrope",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": LINE,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": INK,
            "figure.facecolor": BG,
        }
    )


SURFACE = "#f7f5f6"
SAGE_BG = "#edf6f2"
SAGE_INK = "#245c4b"
SAGE_LINE = "#c5dfd3"
AMBER_BG = "#fdf4e4"
AMBER_INK = "#8a5210"
AMBER_LINE = "#ecd2a0"


def desktop_style():
    icons = ASSETS.parent / "icons"
    return f"""
    QWidget {{ font-family: "Manrope"; font-size: 12px; color: {INK}; }}
    QMainWindow, QDialog, QWidget#root {{ background: {SURFACE}; }}
    QWidget#analysis_panel {{ background: transparent; }}
    QLabel {{ background: transparent; }}
    QLabel#brand {{ font-family: "Playfair Display"; font-size: 21px; color: {BERRY}; }}
    QLabel#brand_large {{ font-family: "Playfair Display"; font-size: 28px; color: {BERRY}; }}
    QLabel#title {{ font-family: "Manrope"; font-size: 20px; font-weight: 600; }}
    QLabel#muted {{ color: {MUTED}; }}
    QLabel#eyebrow {{ color: {BERRY}; font-size: 10px; font-weight: 700; letter-spacing: 0.6px; }}
    QLabel#metric {{ font-family: "Manrope"; font-size: 22px; font-weight: 600; color: {BERRY}; }}
    QLabel#badge {{ background: {SOFT}; color: {BERRY}; border: 1px solid #f0cfd6; border-radius: 6px; padding: 4px 9px; font-size: 11px; font-weight: 600; }}
    QLabel#badge[state="reviewed"] {{ background: {SAGE_BG}; color: {SAGE_INK}; border: 1px solid {SAGE_LINE}; }}
    QLabel#badge[state="exception"] {{ background: {AMBER_BG}; color: {AMBER_INK}; border: 1px solid {AMBER_LINE}; }}
    QLabel#badge[state="draft"] {{ background: {SOFT}; color: {BERRY}; border: 1px solid #f0cfd6; }}
    QLabel#review_warn, QPushButton#review_warn {{ background: {AMBER_BG}; color: {AMBER_INK}; border: 1px solid {AMBER_LINE}; border-radius: 6px; padding: 4px 9px; font-size: 11px; font-weight: 600; }}
    QPushButton#review_warn:hover {{ background: #fae8c5; border-color: #d6a95c; color: {AMBER_INK}; }}
    QFrame#card {{ background: {BG}; border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#divider {{ background: {LINE}; max-width: 1px; min-width: 1px; margin: 3px 2px; }}
    QTreeWidget {{ background: transparent; border: none; outline: none; show-decoration-selected: 1; }}
    QTreeWidget::branch {{ background: transparent; border: none; }}
    QTreeWidget::branch:selected {{ background: {SOFT}; border: none; }}
    QTreeWidget::branch:hover:!selected {{ background: #f3eff1; }}
    QTreeWidget::item {{ padding: 6px 6px; margin: 1px 0; border-radius: 6px; border-left: 2px solid transparent; }}
    QTreeWidget::item:selected {{ color: {BERRY}; background: {SOFT}; border-left: 2px solid {BERRY}; }}
    QTreeWidget::item:hover:!selected {{ background: #f3eff1; }}
    QTreeWidget:focus {{ outline: none; }}
    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ padding: 10px 10px; margin: 2px 0; border-radius: 7px; }}
    QListWidget::item:selected {{ color: {BERRY}; background: {SOFT}; }}
    QListWidget::item:hover {{ background: #f3eff1; }}
    QPushButton {{ background: {BG}; border: 1px solid {LINE}; border-radius: 6px;
                    padding: 5px 10px; font-weight: 500; }}
    QPushButton:hover {{ border-color: {BERRY}; background: {SOFT}; }}
    QPushButton:pressed, QPushButton:checked {{ background: {SOFT}; color: {BERRY}; border-color: #d8a2ae; }}
    QPushButton#primary {{ background: {BERRY}; color: white; border-color: {BERRY}; font-weight: 600; }}
    QPushButton#primary:hover {{ background: #7b1830; border-color: #7b1830; }}
    QPushButton#subtle {{ background: transparent; border: 1px solid transparent; color: {MUTED}; padding: 4px 8px; }}
    QPushButton#subtle:hover {{ background: {SOFT}; color: {BERRY}; border-color: #f0cfd6; }}
    QPushButton#pill {{ background: {SOFT}; color: {BERRY}; border: 1px solid #ebd0d6; border-radius: 6px; padding: 4px 9px; font-size: 11px; font-weight: 600; }}
    QPushButton#pill:hover {{ background: #f7e6ea; border-color: {BERRY}; }}
    QPushButton:disabled {{ color: #a6a3a4; background: #f6f5f5; border-color: {LINE}; }}
    QPushButton#primary:disabled {{ color: #a6a3a4; background: #f6f5f5; border-color: {LINE}; }}
    QPushButton#subtle:disabled {{ color: #bdb7b8; background: transparent; border-color: transparent; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: {BG}; border: 1px solid {LINE}; border-radius: 6px;
                           padding: 5px 7px; min-width: 48px; }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {BERRY}; }}
    QScrollBar:vertical {{ background: transparent; width: 7px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: #d9cbd1; border-radius: 3px; min-height: 24px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    QTableWidget {{ background: {BG}; gridline-color: {LINE}; border: 1px solid {LINE};
                     selection-background-color: {SOFT}; selection-color: {BERRY}; }}
    QHeaderView::section {{ background: {SOFT}; border: none; padding: 7px; color: {BERRY}; }}
    QToolBar {{ background: {BG}; border: none; }}
    QWidget#sidebar {{ background: {BG}; border: 1px solid {LINE}; border-radius: 10px; }}
    QWidget#experiment_bar {{ background: {BG}; border: 1px solid {LINE}; border-radius: 10px; }}
    QWidget#gallery {{ background: {BG}; border: 1px solid {LINE}; border-radius: 10px; }}
    QFrame#display_drawer {{ background: #fbf9fa; border: 1px solid {LINE}; border-radius: 8px; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
    QComboBox::drop-down {{ border: none; width: 20px; }}
    QComboBox::down-arrow {{ image: url("{icons / "chevron.svg"}"); width: 11px; height: 11px; }}
    QComboBox {{ padding-right: 22px; }}
    QComboBox QAbstractItemView {{ background: {BG}; selection-background-color: {SOFT}; selection-color: {BERRY}; padding: 5px; outline: none; }}
    QMenu {{ background: {BG}; border: 1px solid {LINE}; border-radius: 8px; padding: 5px; }}
    QMenu::item {{ padding: 7px 18px; border-radius: 5px; }}
    QMenu::item:selected {{ background: {SOFT}; color: {BERRY}; }}
    QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px; }}
    QCheckBox {{ spacing: 6px; padding: 2px 0; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #c5b7b1; border-radius: 4px; background: {BG}; }}
    QCheckBox::indicator:checked {{ background: {BERRY}; border: 2px solid {BERRY}; image: url("{icons / "check.svg"}"); }}
    QSplitter::handle {{ background: transparent; width: 8px; }}
    QSplitter::handle:hover {{ background: #e3d6da; border-radius: 3px; }}
    QScrollBar:horizontal {{ background: transparent; height: 7px; }}
    QScrollBar::handle:horizontal {{ background: #d9cbd1; border-radius: 3px; min-width: 24px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: transparent; }}
    QToolTip {{ background: {BG}; border: 1px solid {LINE}; padding: 6px; color: {INK}; }}
    """
