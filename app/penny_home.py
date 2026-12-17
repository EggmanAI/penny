# penny_home.py - One home window for Penny: status, setup, model, look, voice, learning, and general settings.
from __future__ import annotations

import os
import platform
import threading
from pathlib import Path

from PySide6.QtCore import QEventLoop, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from penny_character import paint_penny
from penny_memory import StudyMemory
from penny_models import (
    BUILTIN_MODELS,
    EFFORT_CAPABLE,
    EFFORT_LEVELS,
    PROVIDERS,
    fetch_models,
    provider_meta,
    test_model_full,
)
from penny_settings import (
    HERE,
    HOME,
    MODELS,
    autostart_enabled,
    effort_for,
    engine_env,
    found,
    keep_key,
    list_audio_devices,
    load,
    provider,
    provider_label,
    save,
    set_autostart,
    try_model,
)
from penny_skills import HOME as SKILLS_HOME

STARTERS = (
    ("Teach me how volcanoes work", "Explains step by step and draws a diagram"),
    ("Draw a plant cell", "Sketches each part right on your screen"),
    ("Take me to the blackboard", "Opens a full-screen chalk board to study together"),
)

DEFAULT_PALETTE = {
    "bg": "#181a22",
    "sidebar": "#13151c",
    "card": "#222531",
    "card_hover": "#2a2e3d",
    "border": "#323646",
    "text": "#fffdf8",
    "quiet": "#a9b0c0",
    "accent": "#ffc636",
    "accent_hover": "#ffd666",
    "accent_fg": "#1e2028",
    "voice_yours": "#3d8bff",
    "voice_hers": "#f7a912",
    "glow": "#1f7bff",
    "ok": "#34c759",
    "warn": "#ff9d3c",
    "danger": "#e05a68",
}


def _app_version() -> str:
    try:
        from freefall import __version__

        return f"Penny on Freefall {__version__}"
    except Exception:
        return "Penny"


def _themes_list():
    """Return available theme dicts. Step 4 plugs in penny_themes; Classic is always available."""
    try:
        import penny_themes

        return penny_themes.list_themes()
    except ImportError:
        return [
            {
                "id": "classic",
                "name": "Classic",
                "subtitle": "Warm yellow pencil with blue & gold voice line",
                "palette": dict(DEFAULT_PALETTE),
            }
        ]


def _palette_for(theme_id: str | None = None) -> dict:
    want = (theme_id or load().get("theme") or "classic").lower()
    for t in _themes_list():
        if t["id"] == want:
            return {**DEFAULT_PALETTE, **t.get("palette", {})}
    return dict(DEFAULT_PALETTE)


def _window_stylesheet(pal: dict) -> str:
    return f"""
        QMainWindow, QWidget#root {{ background: {pal['bg']}; color: {pal['text']}; font-family: "Segoe UI"; }}
        QFrame#sidebar {{ background: {pal['sidebar']}; border-right: 1px solid {pal['border']}; }}
        QFrame#wizBar {{ background: {pal['sidebar']}; border-bottom: 1px solid {pal['border']}; }}
        QFrame#wizFooter {{ background: {pal['sidebar']}; border-top: 1px solid {pal['border']}; }}
        QScrollArea {{ background: transparent; border: 0; }}
        QWidget#scrollBody {{ background: transparent; }}
        QScrollBar:vertical {{
            background: transparent;
            width: 8px;
            margin: 4px 2px 4px 0;
        }}
        QScrollBar::handle:vertical {{
            background: #3a3f52;
            border-radius: 4px;
            min-height: 28px;
        }}
        QScrollBar::handle:vertical:hover {{ background: #505770; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QFrame[card="true"] {{
            background: {pal['card']};
            border: 1px solid {pal['border']};
            border-radius: 14px;
        }}
        QLabel {{ color: {pal['text']}; font-family: "Segoe UI"; font-size: 14px; background: transparent; border: 0; }}
        QLabel[role="h1"] {{ font-size: 22px; font-weight: 700; }}
        QLabel[role="h2"] {{ font-size: 15px; font-weight: 600; }}
        QLabel[role="quiet"] {{ color: {pal['quiet']}; font-size: 13px; }}
        QLabel[role="stat"] {{ font-size: 26px; font-weight: 700; color: {pal['accent']}; }}
        QPushButton {{
            background: #2c3040;
            color: {pal['text']};
            border: 1px solid {pal['border']};
            border-radius: 10px;
            padding: 8px 15px;
            font-family: "Segoe UI";
            font-size: 13px;
            font-weight: 600;
        }}
        QPushButton:hover {{ background: #373c50; }}
        QPushButton:disabled {{ background: #222531; color: #6e7487; border-color: #292d3b; }}
        QPushButton[primary="true"] {{
            background: {pal['accent']};
            color: {pal['accent_fg']};
            border: 0;
            font-size: 14px;
            font-weight: 700;
        }}
        QPushButton[primary="true"]:hover {{ background: {pal['accent_hover']}; }}
        QPushButton[nav="true"] {{
            background: transparent;
            border: 0;
            border-radius: 10px;
            text-align: left;
            padding: 10px 14px;
            font-size: 14px;
            font-weight: 600;
            color: {pal['quiet']};
        }}
        QPushButton[nav="true"]:hover {{ background: #222531; color: {pal['text']}; }}
        QPushButton[nav="true"][active="true"] {{
            background: {pal['card']};
            color: {pal['accent']};
            border: 1px solid {pal['border']};
        }}
        QPushButton[pill="true"] {{
            background: #282c3a;
            border: 1px solid {pal['border']};
            border-radius: 10px;
            padding: 8px 14px;
        }}
        QPushButton[pill="true"]:checked {{
            background: {pal['accent']};
            color: {pal['accent_fg']};
            border-color: {pal['accent']};
        }}
        QPushButton[starter="true"] {{
            background: {pal['card']};
            border: 1px solid {pal['border']};
            border-radius: 12px;
            text-align: left;
            padding: 12px 14px;
        }}
        QPushButton[starter="true"]:hover {{
            background: {pal['card_hover']};
            border-color: {pal['accent']};
        }}
        QPushButton[danger="true"] {{
            background: transparent;
            color: {pal['danger']};
            border: 1px solid #4a2a32;
            border-radius: 10px;
            padding: 9px 14px;
        }}
        QPushButton[danger="true"]:hover {{ background: #3b2028; color: #ff99a4; }}
        QLineEdit, QComboBox {{
            background: #1a1d26;
            color: {pal['text']};
            border: 1px solid {pal['border']};
            border-radius: 9px;
            padding: 8px 11px;
            font-family: "Segoe UI";
            font-size: 13px;
        }}
        QLineEdit:focus, QComboBox:focus {{ border-color: {pal['accent']}; }}
        QComboBox QAbstractItemView {{
            background: #222531;
            color: {pal['text']};
            selection-background-color: {pal['accent']};
            selection-color: {pal['accent_fg']};
            border: 1px solid {pal['border']};
        }}
        QRadioButton, QCheckBox {{
            color: {pal['text']};
            font-family: "Segoe UI";
            font-size: 14px;
            spacing: 9px;
            background: transparent;
        }}
        QRadioButton::indicator {{
            width: 16px;
            height: 16px;
            border-radius: 8px;
            border: 2px solid #565d75;
            background: #181a22;
        }}
        QRadioButton::indicator:checked {{
            border: 5px solid {pal['accent']};
            background: #181a22;
        }}
        QCheckBox::indicator {{
            width: 17px;
            height: 17px;
            border-radius: 5px;
            border: 1.5px solid #565d75;
            background: #181a22;
        }}
        QCheckBox::indicator:checked {{
            border-color: {pal['accent']};
            background: {pal['accent']};
        }}
        QSlider::groove:horizontal {{
            height: 6px;
            background: #2e3242;
            border-radius: 3px;
        }}
        QSlider::sub-page:horizontal {{
            background: {pal['accent']};
            border-radius: 3px;
        }}
        QSlider::handle:horizontal {{
            width: 18px;
            height: 18px;
            margin: -6px 0;
            border-radius: 9px;
            background: {pal['accent']};
        }}
    """


def _card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setProperty("card", True)
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    return frame, lay


class PennyEmblem(QWidget):
    """Small painted Penny mark for the sidebar and hero banner."""

    def __init__(self, size=48, theme_id="classic", parent=None):
        super().__init__(parent)
        self.theme_id = theme_id
        self.setFixedSize(size, size)

    def set_theme(self, theme_id: str):
        self.theme_id = theme_id
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        pal = _palette_for(self.theme_id)
        try:
            import penny_themes

            penny_themes.paint_emblem(p, self.theme_id, QRectF(0, 0, w, h))
            return
        except Exception:
            pass
        sky = QLinearGradient(0, 0, w, h)
        sky.setColorAt(0, QColor(pal["glow"]).lighter(125))
        sky.setColorAt(1, QColor(pal["glow"]).darker(120))
        p.setPen(Qt.NoPen)
        p.setBrush(sky)
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), w * 0.24, w * 0.24)
        p.translate(w * 0.34, h * 0.84)
        p.rotate(26)
        long = w * 0.72
        paint_penny(p, long, long * 0.31)


class MicMeter(QWidget):
    """Smooth horizontal live microphone level bar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(16)
        self._level = 0.0
        self._target = 0.0
        self._accent = QColor("#34c759")
        self._timer = QTimer(self, interval=33, timeout=self._step)
        self._timer.start()

    def set_level(self, v: float):
        self._target = max(0.0, min(1.0, float(v)))

    def _step(self):
        speed = 0.42 if self._target > self._level else 0.16
        nxt = self._level + (self._target - self._level) * speed
        if abs(nxt - self._level) > 0.004:
            self._level = nxt
            self.update()
        self._target *= 0.90  # gentle decay if no fresh packet arrives

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 2, self.width(), self.height() - 4)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#14161f"))
        p.drawRoundedRect(r, 6, 6)
        if self._level > 0.01:
            fill_w = max(10.0, r.width() * self._level)
            grad = QLinearGradient(0, 0, r.width(), 0)
            grad.setColorAt(0.0, QColor("#34c759"))
            grad.setColorAt(0.65, QColor("#ffc636"))
            grad.setColorAt(1.0, QColor("#ff7b54"))
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(r.x(), r.y(), min(r.width(), fill_w), r.height()), 6, 6)
        # Subtle segment ticks for visual clarity.
        p.setPen(QPen(QColor(24, 26, 34, 150), 1.5))
        for i in range(1, 16):
            x = r.width() * i / 16
            p.drawLine(QPointF(x, r.top()), QPointF(x, r.bottom()))


class ThemePreview(QWidget):
    """Live preview of a Penny theme: corner glow, panel, button, voice indicator, and pointer."""

    def __init__(self, theme_id="classic", compact=False, parent=None):
        super().__init__(parent)
        self.theme_id = theme_id
        self.compact = compact
        self.setFixedHeight(92 if compact else 148)

    def set_theme(self, theme_id: str):
        self.theme_id = theme_id
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        pal = _palette_for(self.theme_id)
        try:
            import penny_themes

            penny_themes.paint_preview(p, self.theme_id, r, compact=self.compact)
            return
        except Exception:
            pass
        # Desktop backdrop
        p.setPen(QPen(QColor(pal["border"]), 1.2))
        p.setBrush(QColor("#12141b"))
        p.drawRoundedRect(r, 12, 12)
        # Corner light
        glow = QRadialGradient(QPointF(r.right(), r.top()), r.height() * 0.95)
        c = QColor(pal["glow"])
        c.setAlpha(140)
        glow.setColorAt(0, c)
        c2 = QColor(pal["glow"])
        c2.setAlpha(0)
        glow.setColorAt(1, c2)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(r, 12, 12)
        p.setClipPath(clip)
        p.fillRect(r, glow)
        # Mini panel + accent button
        card = QRectF(r.left() + 14, r.top() + 14, r.width() * 0.44, r.height() - 28)
        p.setPen(QPen(QColor(pal["border"]), 1))
        p.setBrush(QColor(pal["card"]))
        p.drawRoundedRect(card, 9, 9)
        btn = QRectF(card.left() + 10, card.bottom() - (22 if self.compact else 30), card.width() - 20, 14 if self.compact else 20)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal["accent"]))
        p.drawRoundedRect(btn, 5, 5)
        # Voice line + Penny pencil at bottom-right
        base_y = r.bottom() - (20 if self.compact else 28)
        x_end = r.right() - (26 if self.compact else 46)
        x_start = card.right() + 14
        wave = QPainterPath(QPointF(x_start, base_y))
        steps = 24
        for i in range(1, steps + 1):
            t = i / steps
            wx = x_start + (x_end - x_start) * t
            amp = (6 if self.compact else 11) * (t ** 0.8)
            wy = base_y + amp * (0.7 * (1 if i % 2 else -1) * (0.5 + 0.5 * t))
            wave.lineTo(wx, wy)
        p.setPen(QPen(QColor(pal["voice_hers"]), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(wave)
        p.save()
        p.translate(x_end, base_y)
        p.rotate(14)
        paint_penny(p, 38 if self.compact else 54, 11 if self.compact else 15)
        p.restore()
        p.restore()


class ThemeCard(QFrame):
    """Clickable theme picture card."""

    clicked = Signal(str)

    def __init__(self, theme: dict, selected=False, parent=None):
        super().__init__(parent)
        self.theme_id = theme["id"]
        self._selected = selected
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(6)
        self.preview = ThemePreview(self.theme_id, compact=True)
        lay.addWidget(self.preview)
        name = QLabel(theme["name"])
        name.setStyleSheet("font-weight:700;font-size:14px;")
        sub = QLabel(theme.get("subtitle", ""))
        sub.setProperty("role", "quiet")
        sub.setWordWrap(True)
        lay.addWidget(name)
        lay.addWidget(sub)
        self.set_selected(selected)

    def set_selected(self, on: bool):
        self._selected = on
        pal = _palette_for(self.theme_id if on else None)
        border = pal["accent"] if on else pal["border"]
        bw = 2 if on else 1
        self.setStyleSheet(f"ThemeCard{{background:{pal['card']};border:{bw}px solid {border};border-radius:14px;}}")

    def mousePressEvent(self, _):
        self.clicked.emit(self.theme_id)


class _SignalBridge(QObject):
    model_tested = Signal(dict)
    models_loaded = Signal(str, list, str)
    cli_checked = Signal(str, dict)
    cli_installed = Signal(bool, str)
    connected = Signal(str, str)


try:
    from penny_plans import PlanRows
except ModuleNotFoundError:
    class PlanRows:
        """Signing in with a plan is not part of this version: their makers do not allow it in other people's apps."""

        def _nothing(self, *_):
            pass

        _refresh_cli_status = _poll_cli_auth = _on_cli_checked = _render_cli_status = _on_cli_action = _on_cli_installed = _nothing


class HomeWindow(QMainWindow, PlanRows):
    """Unified 'Penny' window: Home, Model, Look, Voice & hearing, Learning, General, plus guided first start."""

    PAGES = ("home", "model", "look", "board", "voice", "learning", "general")

    def __init__(self, penny=None, first_start: bool = False, on_model_saved=None, parent=None):
        super().__init__(parent)
        self.penny = penny
        self.first_start = first_start
        self.on_model_saved = on_model_saved or (penny.new_model if penny is not None else (lambda: None))
        self._setup_accepted = False
        self._setup_loop: QEventLoop | None = None
        self._wizard_step = 0
        self._bridge = _SignalBridge(self)
        self._bridge.model_tested.connect(self._on_model_tested)
        self._bridge.models_loaded.connect(self._on_models_loaded)
        self._bridge.cli_checked.connect(self._on_cli_checked)
        self._bridge.cli_installed.connect(self._on_cli_installed)
        self._bridge.connected.connect(self._on_connected)
        self._connecting = False
        self._cli_state: dict[str, dict] = {}
        self._auth_poll = QTimer(self, interval=2000, timeout=self._poll_cli_auth)
        self._theme_cards: dict[str, ThemeCard] = {}
        self._theme_cards_wiz: dict[str, ThemeCard] = {}

        self.setWindowTitle("Penny")
        self.setFont(QFont("Segoe UI", 10))
        icon_path = HERE / "app" / "penny.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(900, 640)
        self.setMinimumSize(780, 560)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- Left sidebar (hidden during guided first start) ----
        self.sidebar = QFrame(objectName="sidebar")
        self.sidebar.setFixedWidth(202)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(14, 18, 14, 16)
        sb.setSpacing(6)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        self.emblem = PennyEmblem(38, load().get("theme", "classic"))
        brand_lbl = QLabel("Penny")
        brand_lbl.setStyleSheet("font-size:20px;font-weight:700;")
        brand.addWidget(self.emblem)
        brand.addWidget(brand_lbl, 1)
        sb.addLayout(brand)
        sb.addSpacing(12)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label in (
            ("home", "Home"),
            ("model", "Model"),
            ("look", "Look"),
            ("board", "Whiteboard"),
            ("voice", "Voice && hearing"),
            ("learning", "Learning"),
            ("general", "General"),
        ):
            btn = QPushButton(label)
            btn.setProperty("nav", True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self.show_page(k))
            sb.addWidget(btn)
            self.nav_buttons[key] = btn

        sb.addStretch(1)
        self.quit_btn = QPushButton("Quit Penny")
        self.quit_btn.setProperty("danger", True)
        self.quit_btn.setCursor(Qt.PointingHandCursor)
        self.quit_btn.clicked.connect(self._quit_penny)
        sb.addWidget(self.quit_btn)
        outer.addWidget(self.sidebar)

        # ---- Main stack (normal pages + guided first-start wizard) ----
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        outer.addLayout(right, 1)

        # Guided first-start header & footer (visible only when first_start=True)
        self.wiz_bar = QFrame(objectName="wizBar")
        wb = QHBoxLayout(self.wiz_bar)
        wb.setContentsMargins(24, 14, 24, 14)
        self.wiz_emblem = PennyEmblem(34, load().get("theme", "classic"))
        self.wiz_title = QLabel("Hi, I'm Penny — let's get set up (Step 1 of 3)")
        self.wiz_title.setProperty("role", "h2")
        wb.addWidget(self.wiz_emblem)
        wb.addSpacing(8)
        wb.addWidget(self.wiz_title, 1)
        right.addWidget(self.wiz_bar)

        self.stack = QStackedWidget()
        right.addWidget(self.stack, 1)

        self.wiz_footer = QFrame(objectName="wizFooter")
        wf = QHBoxLayout(self.wiz_footer)
        wf.setContentsMargins(24, 12, 24, 12)
        self.wiz_back = QPushButton("Back")
        self.wiz_back.setCursor(Qt.PointingHandCursor)
        self.wiz_back.clicked.connect(self._wiz_prev)
        self.wiz_skip = QPushButton("Skip for now")
        self.wiz_skip.setCursor(Qt.PointingHandCursor)
        self.wiz_skip.clicked.connect(self._wiz_on)
        self.wiz_next = QPushButton("Next")
        self.wiz_next.setProperty("primary", True)
        self.wiz_next.setCursor(Qt.PointingHandCursor)
        self.wiz_next.clicked.connect(self._wiz_next)
        wf.addWidget(self.wiz_back)
        wf.addStretch(1)
        wf.addWidget(self.wiz_skip)
        wf.addWidget(self.wiz_next)
        right.addWidget(self.wiz_footer)

        # Build the pages
        self.page_widgets: dict[str, QWidget] = {}
        for key, builder in (
            ("home", self._build_home_page),
            ("model", self._build_model_page),
            ("look", self._build_look_page),
            ("board", self._build_board_page),
            ("voice", self._build_voice_page),
            ("learning", self._build_learning_page),
            ("general", self._build_general_page),
        ):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            body = QWidget(objectName="scrollBody")
            lay = QVBoxLayout(body)
            lay.setContentsMargins(28, 22, 28, 24)
            lay.setSpacing(14)
            builder(lay)
            lay.addStretch(1)
            scroll.setWidget(body)
            self.stack.addWidget(scroll)
            self.page_widgets[key] = scroll

        self.apply_theme(load().get("theme", "classic"))
        if first_start:
            self._enter_wizard()
        else:
            self.wiz_bar.hide()
            self.wiz_footer.hide()
            self.show_page("home")

    # -------------------------------------------------------------- helpers
    def apply_theme(self, theme_id: str):
        pal = _palette_for(theme_id)
        self.setStyleSheet(_window_stylesheet(pal))
        self.emblem.set_theme(theme_id)
        self.wiz_emblem.set_theme(theme_id)
        if hasattr(self, "hero_emblem"):
            self.hero_emblem.set_theme(theme_id)
        if hasattr(self, "look_preview"):
            self.look_preview.set_theme(theme_id)
        for tid, card in self._theme_cards.items():
            card.set_selected(tid == theme_id)

    def show_page(self, key: str):
        if key not in self.page_widgets:
            key = "home"
        self.stack.setCurrentWidget(self.page_widgets[key])
        for k, btn in self.nav_buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if key == "home":
            self.refresh_home()
        elif key == "learning":
            self.refresh_learning()
        elif key == "general":
            self.refresh_general()
        elif key == "look":
            self.refresh_themes()
        elif key == "board":
            self.refresh_board()

    def open_window(self, page: str | None = None):
        """Show and bring Penny's Home window to the front."""
        if page:
            self.first_start = False
            self.sidebar.show()
            self.wiz_bar.hide()
            self.wiz_footer.hide()
            self.show_page(page)
        else:
            self.refresh_home()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self._set_mic_meter(True)

    def _set_mic_meter(self, on: bool):
        if self.penny is not None and getattr(self.penny, "speech", None) is not None:
            self.penny.speech.send("meter", on=on)

    def feed_mic_level(self, level: float):
        if hasattr(self, "home_meter"):
            self.home_meter.set_level(level)
        if hasattr(self, "voice_meter"):
            self.voice_meter.set_level(level)

    def show_mic_test_result(self, ok: bool, text: str):
        if not hasattr(self, "mic_test_btn"):
            return
        self.mic_test_btn.setEnabled(True)
        self.mic_test_btn.setText("Test my mic")
        if not ok:
            self.mic_test_result.setText("Could not hear your microphone. Check the mic chosen above.")
        elif text.strip():
            self.mic_test_result.setText(f'I heard: "{text.strip()}"')
        else:
            self.mic_test_result.setText("No words heard. Try speaking a bit closer and click Test my mic again.")

    def closeEvent(self, e):
        self._set_mic_meter(False)
        if self._setup_loop is not None and self._setup_loop.isRunning():
            self._setup_loop.quit()
            e.accept()
            return
        # Closing the window leaves Penny running quietly in the tray.
        e.ignore()
        self.hide()

    def _quit_penny(self):
        self._set_mic_meter(False)
        if self._setup_loop is not None and self._setup_loop.isRunning():
            self._setup_accepted = False
            self._setup_loop.quit()
            self.hide()
            return
        QApplication.instance().quit()

    # -------------------------------------------------------- guided wizard
    def _enter_wizard(self):
        self.first_start = True
        self.sidebar.hide()
        self.wiz_bar.show()
        self.wiz_footer.show()
        self._wizard_step = 0
        self._sync_wizard()

    def _sync_wizard(self):
        steps = [
            ("model", "Hi, I'm Penny — Step 1 of 3: Pick who thinks for me", "Next"),
            ("voice", "Step 2 of 3: Check your microphone", "Next"),
            ("look", "Step 3 of 3: Pick how Penny looks", "Start Penny"),
        ]
        page_key, heading, next_label = steps[self._wizard_step]
        self.wiz_title.setText(heading)
        self.wiz_back.setVisible(self._wizard_step > 0)
        self.wiz_skip.setVisible(self._wizard_step < 2)
        self.wiz_next.setText(next_label)
        self.show_page(page_key)

    def _wiz_prev(self):
        if self._wizard_step > 0:
            self._wizard_step -= 1
            self._sync_wizard()

    def _wiz_next(self):
        if self._wizard_step == 0 and not load().get("provider"):
            # Save the currently chosen provider if none saved yet (no key needed or key saved).
            if not self._save_model_selection(silent=False):
                return  # it says what is missing; "Skip for now" goes on without
        self._wiz_on()

    def _wiz_on(self):
        if self._wizard_step < 2:
            self._wizard_step += 1
            self._sync_wizard()
            return
        self._setup_accepted = True
        self.first_start = False
        self.sidebar.show()
        self.wiz_bar.hide()
        self.wiz_footer.hide()
        self.show_page("home")
        if self._setup_loop is not None and self._setup_loop.isRunning():
            self._setup_loop.quit()
            self.hide()

    def exec_setup(self) -> bool:
        """Show the guided first-start flow modally and return True when finished."""
        self.show()
        self.raise_()
        self.activateWindow()
        self._setup_loop = QEventLoop(self)
        self._setup_loop.exec()
        return self._setup_accepted

    # ------------------------------------------------------------ Page: Home
    def _build_home_page(self, lay: QVBoxLayout):
        hero, hlay = _card()
        top = QHBoxLayout()
        top.setSpacing(14)
        self.hero_emblem = PennyEmblem(60, load().get("theme", "classic"))
        top.addWidget(self.hero_emblem)

        info = QVBoxLayout()
        info.setSpacing(3)
        self.ready_title = QLabel("Penny is ready")
        self.ready_title.setProperty("role", "h1")
        self.ready_sub = QLabel("")
        self.ready_sub.setProperty("role", "quiet")
        info.addWidget(self.ready_title)
        info.addWidget(self.ready_sub)
        top.addLayout(info, 1)

        change_btn = QPushButton("Change model")
        change_btn.setCursor(Qt.PointingHandCursor)
        change_btn.clicked.connect(lambda: self.show_page("model"))
        top.addWidget(change_btn, 0, Qt.AlignTop)
        hlay.addLayout(top)

        # Live microphone level row
        mic_row = QHBoxLayout()
        mic_row.setSpacing(10)
        self.home_mic_lbl = QLabel("Microphone")
        self.home_mic_lbl.setProperty("role", "quiet")
        self.home_meter = MicMeter()
        mic_row.addWidget(self.home_mic_lbl)
        mic_row.addWidget(self.home_meter, 1)
        hlay.addLayout(mic_row)

        # Big Talk + Type actions
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.talk_btn = QPushButton("Talk to Penny")
        self.talk_btn.setProperty("primary", True)
        self.talk_btn.setMinimumHeight(46)
        self.talk_btn.setCursor(Qt.PointingHandCursor)
        self.talk_btn.clicked.connect(self._on_talk)

        type_btn = QPushButton("Type instead")
        type_btn.setMinimumHeight(46)
        type_btn.setCursor(Qt.PointingHandCursor)
        type_btn.clicked.connect(self._on_type)

        actions.addWidget(self.talk_btn, 2)
        actions.addWidget(type_btn, 1)
        hlay.addLayout(actions)
        lay.addWidget(hero)

        # 3 things to try
        try_hdr = QLabel("3 things to try")
        try_hdr.setProperty("role", "h2")
        lay.addWidget(try_hdr)

        for prompt, desc in STARTERS:
            btn = QPushButton(f'"{prompt}"\n{desc}')
            btn.setProperty("starter", True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, p=prompt: self._try_starter(p))
            lay.addWidget(btn)

    def refresh_home(self):
        cfg = load()
        has_model = bool(cfg.get("provider"))
        mic_ok = getattr(self.penny, "mic_ok", True) if self.penny is not None else True
        if not has_model:
            self.ready_title.setText("Pick a model to start")
            self.ready_sub.setText("Choose Claude, ChatGPT, Gemini, or another model in the Model tab.")
        elif not mic_ok:
            self.ready_title.setText("Penny is ready (check mic)")
            self.ready_sub.setText(f"Model: {provider_label()}  •  No microphone heard yet — you can still type.")
        else:
            mode = "Always listening" if cfg.get("always", False) else 'Say "Penny" to wake'
            self.ready_title.setText("Penny is ready")
            self.ready_sub.setText(f"Model: {provider_label()}  •  {mode}")

    def _on_talk(self):
        if self.penny is not None:
            self.hide()
            self.penny.call()

    def _on_type(self):
        if self.penny is not None:
            self.hide()
            self.penny.type_instead()

    def _try_starter(self, prompt: str):
        if self.penny is not None:
            self.hide()
            self.penny.handle(prompt)

    # ----------------------------------------------------------- Page: Model
    def show_model_notice(self, text: str):
        """Show a friendly plain-words banner when a runtime error brings the user here."""
        if hasattr(self, "model_notice"):
            self.model_notice.setText(text)
            self.model_notice.setVisible(bool(text))

    def _build_model_page(self, lay: QVBoxLayout):
        hdr = QLabel("Model")
        hdr.setProperty("role", "h1")
        sub = QLabel("Pick who thinks and draws for Penny. Everything saves and works right away.")
        sub.setProperty("role", "quiet")
        sub.setWordWrap(True)
        lay.addWidget(hdr)
        lay.addWidget(sub)

        self.model_notice = QLabel("")
        self.model_notice.setWordWrap(True)
        self.model_notice.setStyleSheet(
            "background:#3a2b18;border:1px solid #ff9d3c;border-radius:10px;padding:10px 14px;color:#ffe6c2;font-weight:600;"
        )
        self.model_notice.hide()
        lay.addWidget(self.model_notice)

        # Card 1: Provider grid
        pcard, play = _card()
        plbl = QLabel("1. Choose a provider")
        plbl.setProperty("role", "h2")
        play.addWidget(plbl)

        grid_w = QWidget()
        grid = QGridLayout(grid_w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(8)
        self.model_group = QButtonGroup(self)
        now = load().get("provider", "")
        cur_vendor = now.split(":")[0].lower() if now else ""
        if cur_vendor == "codex":
            cur_vendor = "chatgpt"
        start = next((i for i, p in enumerate(PROVIDERS) if p["id"] == cur_vendor), None)
        if start is None:
            start = next((i for i, p in enumerate(PROVIDERS) if found(p["id"] + ":")), 0)

        for i, pinfo in enumerate(PROVIDERS):
            b = QPushButton(pinfo["name"])
            b.setProperty("pill", True)
            b.setCheckable(True)
            b.setChecked(i == start)
            b.setCursor(Qt.PointingHandCursor)
            self.model_group.addButton(b, i)
            grid.addWidget(b, i // 2, i % 2)
        play.addWidget(grid_w)

        self.provider_desc = QLabel("")
        self.provider_desc.setProperty("role", "quiet")
        self.provider_desc.setWordWrap(True)
        play.addWidget(self.provider_desc)
        lay.addWidget(pcard)

        # Card 2: Connect + Model picker + 3-check Test
        ccard, clay = _card()
        clbl = QLabel("2. Connect and pick a model")
        clbl.setProperty("role", "h2")
        clay.addWidget(clbl)

        # CLI connect row (Claude account / ChatGPT account)
        self.cli_row_widget = QWidget()
        cr = QHBoxLayout(self.cli_row_widget)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.setSpacing(10)
        self.cli_badge = QLabel("Checking…")
        self.cli_badge.setStyleSheet("font-weight:600;")
        self.cli_connect_btn = QPushButton("Connect Claude")
        self.cli_connect_btn.setProperty("primary", True)
        self.cli_connect_btn.setCursor(Qt.PointingHandCursor)
        self.cli_connect_btn.clicked.connect(self._on_cli_action)
        self.cli_recheck_btn = QPushButton("Re-check")
        self.cli_recheck_btn.setCursor(Qt.PointingHandCursor)
        self.cli_recheck_btn.clicked.connect(self._refresh_cli_status)
        cr.addWidget(self.cli_badge, 1)
        cr.addWidget(self.cli_connect_btn)
        cr.addWidget(self.cli_recheck_btn)
        clay.addWidget(self.cli_row_widget)

        # One click: OpenRouter makes a key for Penny while you are signed in there
        self.connect_row_widget = QWidget()
        cn = QHBoxLayout(self.connect_row_widget)
        cn.setContentsMargins(0, 0, 0, 0)
        cn.setSpacing(12)
        self.connect_btn = QPushButton("Connect OpenRouter")
        self.connect_btn.setProperty("primary", True)
        self.connect_btn.setCursor(Qt.PointingHandCursor)
        self.connect_btn.clicked.connect(self._on_connect)
        self.connect_note = QLabel("")
        self.connect_note.setProperty("role", "quiet")
        self.connect_note.setWordWrap(True)
        cn.addWidget(self.connect_btn)
        cn.addWidget(self.connect_note, 1)
        clay.addWidget(self.connect_row_widget)

        # Custom base URL row (Custom model / OpenAI-compatible)
        self.url_row_widget = QWidget()
        ur = QHBoxLayout(self.url_row_widget)
        ur.setContentsMargins(0, 0, 0, 0)
        ur.setSpacing(8)
        ur.addWidget(QLabel("Address"))
        self.url_edit = QLineEdit(load().get("custom_base_url", ""))
        self.url_edit.setPlaceholderText("e.g. https://api.groq.com/openai/v1 or http://localhost:1234/v1")
        ur.addWidget(self.url_edit, 1)
        clay.addWidget(self.url_row_widget)

        # API key row (Anthropic, OpenAI, Gemini, OpenRouter, or optional for Custom model)
        self.key_row_widget = QWidget()
        kr = QHBoxLayout(self.key_row_widget)
        kr.setContentsMargins(0, 0, 0, 0)
        kr.setSpacing(8)
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_link = QPushButton("Get a key")
        self.key_link.setCursor(Qt.PointingHandCursor)
        self.key_link.clicked.connect(self._open_provider_link)
        kr.addWidget(self.key_edit, 1)
        kr.addWidget(self.key_link)
        clay.addWidget(self.key_row_widget)

        # Model list dropdown + Refresh + inline "Other…" box
        mrow = QHBoxLayout()
        mrow.setSpacing(8)
        mrow.addWidget(QLabel("Model"))
        self.model_combo = QComboBox()
        self.model_combo.currentTextChanged.connect(self._on_model_combo_changed)
        self.refresh_models_btn = QPushButton("Refresh list")
        self.refresh_models_btn.setCursor(Qt.PointingHandCursor)
        self.refresh_models_btn.clicked.connect(self._fetch_models_async)
        mrow.addWidget(self.model_combo, 1)
        mrow.addWidget(self.refresh_models_btn)
        clay.addLayout(mrow)

        self.model_other_edit = QLineEdit()
        self.model_other_edit.setPlaceholderText("Type the exact model ID…")
        self.model_other_edit.hide()
        clay.addWidget(self.model_other_edit)

        self.model_list_note = QLabel("")
        self.model_list_note.setProperty("role", "quiet")
        clay.addWidget(self.model_list_note)

        self.model_status = QLabel("")
        self.model_status.setProperty("role", "quiet")
        self.model_status.setWordWrap(True)
        clay.addWidget(self.model_status)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.model_test_btn = QPushButton("Test model")
        self.model_test_btn.setCursor(Qt.PointingHandCursor)
        self.model_test_btn.clicked.connect(self._test_model_now)
        self.model_save_btn = QPushButton("Save")
        self.model_save_btn.setProperty("primary", True)
        self.model_save_btn.setCursor(Qt.PointingHandCursor)
        self.model_save_btn.clicked.connect(lambda: self._save_model_selection(silent=False))
        btn_row.addWidget(self.model_test_btn)
        btn_row.addWidget(self.model_save_btn)
        btn_row.addStretch(1)
        clay.addLayout(btn_row)
        lay.addWidget(ccard)

        # Card 3: Effort (Fast / Balanced / Deep — hidden where unsupported)
        self.effort_card, elay = _card()
        elbl = QLabel("3. Effort")
        elbl.setProperty("role", "h2")
        elay.addWidget(elbl)

        cfg = load()
        self.talk_effort_group, self.talk_effort_hint = self._build_effort_row(
            elay, "Talking && teaching", effort_for(), is_draw=False
        )
        self.draw_effort_group, self.draw_effort_hint = self._build_effort_row(
            elay, "Drawings", effort_for(drawing=True), is_draw=True
        )
        lay.addWidget(self.effort_card)

        self.model_group.idClicked.connect(self._on_provider_changed)
        self._on_provider_changed()

    def _build_effort_row(self, parent_lay: QVBoxLayout, title: str, current: str, is_draw: bool):
        lbl = QLabel(title.replace("&&", "&"))
        lbl.setStyleSheet("font-weight:600;")
        parent_lay.addWidget(lbl)
        row = QHBoxLayout()
        row.setSpacing(8)
        grp = QButtonGroup(self)
        hint_lbl = QLabel("")
        hint_lbl.setProperty("role", "quiet")
        for idx, (code, label, desc) in enumerate(EFFORT_LEVELS):
            b = QPushButton(label)
            b.setProperty("pill", True)
            b.setCheckable(True)
            b.setChecked(code == current)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, c=code, d=desc, h=hint_lbl, dr=is_draw: self._set_effort(c, d, h, dr))
            grp.addButton(b, idx)
            row.addWidget(b, 1)
            if code == current:
                hint_lbl.setText(desc)
        parent_lay.addLayout(row)
        parent_lay.addWidget(hint_lbl)
        return grp, hint_lbl

    def _set_effort(self, code: str, desc: str, hint_lbl: QLabel, is_draw: bool):
        hint_lbl.setText(desc)
        if is_draw:
            save(draw_effort=code)
        else:
            save(talk_effort=code)

    def _current_provider(self) -> dict:
        idx = self.model_group.checkedId()
        return PROVIDERS[idx] if 0 <= idx < len(PROVIDERS) else PROVIDERS[0]

    def _open_provider_link(self):
        QDesktopServices.openUrl(QUrl(self._current_provider()["link"]))

    def _on_provider_changed(self, *_):
        pinfo = self._current_provider()
        vendor, kind, key_var = pinfo["id"], pinfo["kind"], pinfo["key_var"]
        self.provider_desc.setText(pinfo["needs"])
        self.cli_row_widget.setVisible(kind == "cli")
        self.url_row_widget.setVisible(kind == "custom")
        self.key_row_widget.setVisible(kind in ("key", "custom"))
        self.connect_row_widget.setVisible(vendor == "openrouter")
        if vendor == "openrouter":
            self._render_connect()
        self.effort_card.setVisible(vendor in EFFORT_CAPABLE)

        saved_keys = load().get("keys", {})
        self.key_edit.setText("")
        if kind == "custom":
            self.key_edit.setPlaceholderText(
                "Key saved (optional) — paste a new one to change" if key_var in saved_keys else "Optional API key (leave empty for local servers)"
            )
            self.key_link.setText("Server help")
        else:
            self.key_edit.setPlaceholderText(
                "Key saved — paste a new one to change it" if key_var in saved_keys else "Paste your API key here"
            )
            self.key_link.setText("Get a key")
        if vendor == "openrouter":
            self.key_edit.setPlaceholderText("Or paste a key you have already")
            self.key_link.setText("Add credit")

        self.model_status.setText("")
        if kind == "cli":
            self._render_cli_status(vendor, self._cli_state.get(vendor))
            self._refresh_cli_status()
        else:
            self._auth_poll.stop()

        # Populate immediately with built-in list, then fetch live provider list in background.
        self._populate_model_combo(vendor, list(BUILTIN_MODELS.get(vendor, [])), "")
        self._fetch_models_async()

    def _populate_model_combo(self, vendor: str, models: list[str], note: str):
        pinfo = provider_meta(vendor)
        now = load().get("provider", "")
        saved_vendor, _, saved_model = now.partition(":")
        if saved_vendor.lower() == "codex":
            saved_vendor = "chatgpt"
        want = saved_model if saved_vendor.lower() == vendor else pinfo["default_model"]

        items = list(dict.fromkeys(m for m in models if m))
        if want and want not in items and want != "Other…":
            items.insert(0, want)

        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        for m in items:
            self.model_combo.addItem(m)
        self.model_combo.addItem("Other…")
        if want and (idx := self.model_combo.findText(want)) >= 0:
            self.model_combo.setCurrentIndex(idx)
            self.model_other_edit.hide()
        elif items:
            self.model_combo.setCurrentIndex(0)
            self.model_other_edit.hide()
        else:
            self.model_combo.setCurrentText("Other…")
            self.model_other_edit.setText(want)
            self.model_other_edit.show()
        self.model_combo.blockSignals(False)
        self.model_list_note.setText(note)

    def _on_model_combo_changed(self, text: str):
        is_other = text == "Other…"
        self.model_other_edit.setVisible(is_other)
        if is_other:
            self.model_other_edit.setFocus()

    def _selected_model_name(self) -> str:
        cur = self.model_combo.currentText().strip()
        if cur == "Other…":
            return self.model_other_edit.text().strip()
        return "" if cur == "default" else cur

    def _selected_spec_and_env(self) -> tuple[str, dict[str, str], str]:
        pinfo = self._current_provider()
        vendor, key_var = pinfo["id"], pinfo["key_var"]
        model = self._selected_model_name()
        spec = f"{vendor}:{model}"
        env = dict(engine_env())
        typed_key = self.key_edit.text().strip()
        if key_var and typed_key:
            env[key_var] = typed_key
        if vendor == "openai-compatible":
            url = self.url_edit.text().strip()
            if not url:
                return spec, env, "Enter the server address first (for example http://localhost:1234/v1)."
            env["FREEFALL_OPENAI_COMPATIBLE_BASE_URL"] = url
            if not model:
                return spec, env, "Pick or type a model name first."
        if pinfo["kind"] == "key" and not typed_key and key_var not in load().get("keys", {}):
            return spec, env, "Click Connect OpenRouter first." if vendor == "openrouter" else "Paste your API key first."
        return spec, env, ""

    def _fetch_models_async(self):
        pinfo = self._current_provider()
        vendor = pinfo["id"]
        env = engine_env()
        api_key = self.key_edit.text().strip() or (env.get(pinfo["key_var"], "") if pinfo["key_var"] else "")
        base_url = self.url_edit.text().strip() if vendor == "openai-compatible" else ""
        self.model_list_note.setText("Loading models…")

        def work():
            models, note = fetch_models(vendor, api_key=api_key, base_url=base_url)
            self._bridge.models_loaded.emit(vendor, models, note)

        threading.Thread(target=work, daemon=True).start()

    def _on_models_loaded(self, vendor: str, models: list, note: str):
        if self._current_provider()["id"] != vendor:
            return
        self._populate_model_combo(vendor, models, note)

    # ---- one click: OpenRouter ----
    def _render_connect(self):
        have = "OPENROUTER_API_KEY" in load().get("keys", {})
        self.connect_btn.setText("Cancel" if self._connecting else "Connect again" if have else "Connect OpenRouter")
        self.connect_note.setText("Finish signing in on the page that opened in your browser…" if self._connecting
                                  else "Connected. You only need credit on your account." if have
                                  else "Opens your browser. Sign in, click Authorize, done.")

    def _on_connect(self):
        if self._connecting:
            self._connecting = False
            return
        from penny_connect import connect

        self._connecting = True
        self._render_connect()
        self.model_status.setText("")

        def work():
            key, wrong = connect(stop=lambda: not self._connecting)
            self._bridge.connected.emit(key, wrong)

        threading.Thread(target=work, daemon=True).start()

    def _on_connected(self, key: str, wrong: str):
        self._connecting = False
        if key:
            keep_key("OPENROUTER_API_KEY", key)
            if self._current_provider()["id"] == "openrouter":
                self._save_model_selection(silent=True)
            self.raise_()
            self.activateWindow()
        self._render_connect()
        self.model_status.setText("Connected! Click Test to see if everything works." if key else wrong)

    # ---- Save & 3-check Test ----
    def _save_model_selection(self, silent: bool = False):
        pinfo = self._current_provider()
        spec, _, err = self._selected_spec_and_env()
        if err:
            if not silent:
                self.model_status.setText(err)
            return False
        key_var = pinfo["key_var"]
        typed_key = self.key_edit.text().strip()
        if key_var and typed_key:
            keep_key(key_var, typed_key)
        if pinfo["id"] == "openai-compatible":
            save(custom_base_url=self.url_edit.text().strip())
        save(provider=spec)
        self.model_notice.hide()
        if not silent:
            self.model_status.setText(f"Saved! Penny is now using {provider_label(spec)}.")
        self.refresh_home()
        self.on_model_saved()
        return True

    def _test_model_now(self):
        spec, env, err = self._selected_spec_and_env()
        if err:
            self.model_status.setText(err)
            return
        self.model_test_btn.setEnabled(False)
        self.model_save_btn.setEnabled(False)
        self.model_status.setText("Testing 3 things: answering, seeing a picture, and Penny's drawing format…")

        def work():
            res = test_model_full(spec, env)
            self._bridge.model_tested.emit(res)

        threading.Thread(target=work, daemon=True).start()

    def _on_model_tested(self, res: dict):
        self.model_test_btn.setEnabled(True)
        self.model_save_btn.setEnabled(True)
        self.model_status.setText(res.get("message", "Test finished."))
        if res.get("answers"):
            self._save_model_selection(silent=True)
            self.model_status.setText(res.get("message", "") + "  Saved.")

    # ------------------------------------------------------------ Page: Look
    def _build_look_page(self, lay: QVBoxLayout):
        hdr = QLabel("Look")
        hdr.setProperty("role", "h1")
        sub = QLabel("Pick a look for Penny's pencil, voice line, corner light, panels, and this window.")
        sub.setProperty("role", "quiet")
        sub.setWordWrap(True)
        lay.addWidget(hdr)
        lay.addWidget(sub)

        prev_card, play = _card()
        plbl = QLabel("Live preview")
        plbl.setProperty("role", "h2")
        self.look_preview = ThemePreview(load().get("theme", "classic"), compact=False)
        play.addWidget(plbl)
        play.addWidget(self.look_preview)
        lay.addWidget(prev_card)

        self.theme_grid_wrap = QWidget()
        self.theme_grid = QHBoxLayout(self.theme_grid_wrap)
        self.theme_grid.setContentsMargins(0, 0, 0, 0)
        self.theme_grid.setSpacing(12)
        lay.addWidget(self.theme_grid_wrap)
        self.refresh_themes()

    def refresh_themes(self):
        while self.theme_grid.count():
            item = self.theme_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._theme_cards.clear()
        cur = load().get("theme", "classic")
        for theme in _themes_list():
            card = ThemeCard(theme, selected=(theme["id"] == cur))
            card.clicked.connect(self._select_theme)
            self.theme_grid.addWidget(card, 1)
            self._theme_cards[theme["id"]] = card

    def _select_theme(self, theme_id: str):
        save(theme=theme_id)
        self.apply_theme(theme_id)
        if self.penny is not None and hasattr(self.penny, "apply_theme"):
            self.penny.apply_theme(theme_id)

    # -------------------------------------------------------- Page: Whiteboard
    def _build_board_page(self, lay: QVBoxLayout):
        from penny_boardpage import BoardPage

        self.board_page = BoardPage(self, lay, _card)

    def refresh_board(self):
        self.board_page.refresh()

    # -------------------------------------------------- Page: Voice & hearing
    def _build_voice_page(self, lay: QVBoxLayout):
        hdr = QLabel("Voice & hearing")
        hdr.setProperty("role", "h1")
        sub = QLabel("Pick Penny's voice, speed, microphone, and speaker. Everything works right away.")
        sub.setProperty("role", "quiet")
        lay.addWidget(hdr)
        lay.addWidget(sub)

        cfg = load()
        # Voice + speed card
        vcard, vlay = _card()
        vlbl = QLabel("Voice")
        vlbl.setProperty("role", "h2")
        vlay.addWidget(vlbl)

        vrow = QHBoxLayout()
        vrow.setSpacing(8)
        self.voice_group = QButtonGroup(self)
        cur_voice = cfg.get("voice", "female")
        for key, label in (("female", "Female"), ("male", "Male"), ("british", "British"), ("deep", "Deep")):
            b = QPushButton(label)
            b.setProperty("pill", True)
            b.setCheckable(True)
            b.setChecked(key == cur_voice)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_voice(k))
            self.voice_group.addButton(b)
            vrow.addWidget(b, 1)
        vlay.addLayout(vrow)

        srow = QHBoxLayout()
        cur_speed = float(cfg.get("speed", 1.08))
        self.speed_lbl = QLabel(f"Speed: {cur_speed:.2f}×")
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(80, 150)
        self.speed_slider.setValue(int(round(cur_speed * 100)))
        self.speed_slider.valueChanged.connect(self._set_speed)
        srow.addWidget(self.speed_lbl)
        srow.addWidget(self.speed_slider, 1)
        vlay.addLayout(srow)
        lay.addWidget(vcard)

        # Devices + Mic Test card
        dcard, dlay = _card()
        dlbl = QLabel("Microphone & speaker")
        dlbl.setProperty("role", "h2")
        dlay.addWidget(dlbl)

        mics, speakers = list_audio_devices()
        mrow = QHBoxLayout()
        mrow.addWidget(QLabel("Microphone"), 0)
        self.mic_combo = QComboBox()
        self.mic_combo.addItem("Windows default", "")
        for m in mics:
            self.mic_combo.addItem(m, m)
        saved_mic = cfg.get("mic", "")
        if saved_mic:
            idx = self.mic_combo.findData(saved_mic)
            if idx >= 0:
                self.mic_combo.setCurrentIndex(idx)
        self.mic_combo.currentIndexChanged.connect(self._devices_changed)
        mrow.addWidget(self.mic_combo, 1)
        dlay.addLayout(mrow)

        sp_row = QHBoxLayout()
        sp_row.addWidget(QLabel("Speaker"), 0)
        self.spk_combo = QComboBox()
        self.spk_combo.addItem("Windows default", "")
        for s in speakers:
            self.spk_combo.addItem(s, s)
        saved_spk = cfg.get("speaker", "")
        if saved_spk:
            idx = self.spk_combo.findData(saved_spk)
            if idx >= 0:
                self.spk_combo.setCurrentIndex(idx)
        self.spk_combo.currentIndexChanged.connect(self._devices_changed)
        sp_row.addWidget(self.spk_combo, 1)
        dlay.addLayout(sp_row)

        self.voice_meter = MicMeter()
        dlay.addWidget(self.voice_meter)

        trow = QHBoxLayout()
        self.mic_test_btn = QPushButton("Test my mic")
        self.mic_test_btn.setCursor(Qt.PointingHandCursor)
        self.mic_test_btn.clicked.connect(self._start_mic_test)
        self.mic_test_result = QLabel("Click to record 3 seconds and see what Penny hears.")
        self.mic_test_result.setProperty("role", "quiet")
        self.mic_test_result.setWordWrap(True)
        trow.addWidget(self.mic_test_btn)
        trow.addWidget(self.mic_test_result, 1)
        dlay.addLayout(trow)
        lay.addWidget(dcard)

        # Behavior toggles card
        bcard, blay = _card()
        self.always_cb = QCheckBox('Always listen (never say "Penny", uses more tokens)')
        self.always_cb.setChecked(bool(cfg.get("always", False)))
        self.always_cb.toggled.connect(self._set_always)

        self.sounds_cb = QCheckBox("Drawing sounds (chalk, pencil and eraser)")
        self.sounds_cb.setChecked(bool(cfg.get("sounds", True)))
        self.sounds_cb.toggled.connect(self._set_sounds)

        blay.addWidget(self.always_cb)
        blay.addWidget(self.sounds_cb)
        lay.addWidget(bcard)

    def _set_voice(self, name: str):
        speed = self.speed_slider.value() / 100.0
        save(voice=name, speed=round(speed, 2))
        if self.penny is not None:
            self.penny.voice = (name, round(speed, 2))
            self.penny.speech.send("voice", name=name, speed=round(speed, 2))

    def _set_speed(self, val: int):
        speed = round(val / 100.0, 2)
        self.speed_lbl.setText(f"Speed: {speed:.2f}×")
        name = load().get("voice", "female")
        save(speed=speed)
        if self.penny is not None:
            self.penny.voice = (name, speed)
            self.penny.speech.send("voice", name=name, speed=speed)

    def _devices_changed(self, *_):
        mic = self.mic_combo.currentData() or ""
        spk = self.spk_combo.currentData() or ""
        save(mic=mic, speaker=spk)
        if self.penny is not None and getattr(self.penny, "speech", None) is not None:
            self.penny.speech.send("devices", mic=mic, speaker=spk)

    def _start_mic_test(self):
        self.mic_test_btn.setEnabled(False)
        self.mic_test_btn.setText("Listening (3s)…")
        self.mic_test_result.setText("Say a short sentence now…")
        if self.penny is not None and getattr(self.penny, "speech", None) is not None and self.penny.speech.ready:
            self.penny.speech.send("test_mic")
        else:
            QTimer.singleShot(400, lambda: self.show_mic_test_result(False, ""))

    def _set_always(self, on: bool):
        save(always=on)
        if self.penny is not None:
            self.penny.set_always(on)
        self.refresh_home()

    def _set_sounds(self, on: bool):
        save(sounds=on)
        if self.penny is not None:
            self.penny.set_sounds(on)

    # -------------------------------------------------------- Page: Learning
    def _study_memory(self) -> StudyMemory:
        if self.penny is not None and getattr(self.penny, "study", None) is not None:
            return self.penny.study
        return StudyMemory(HOME / "study.json")

    def _build_learning_page(self, lay: QVBoxLayout):
        hdr = QLabel("Learning")
        hdr.setProperty("role", "h1")
        sub = QLabel("What Penny remembers from your quizzes and study sessions.")
        sub.setProperty("role", "quiet")
        lay.addWidget(hdr)
        lay.addWidget(sub)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(12)
        self.stat_due = self._stat_tile("Due now", "0")
        self.stat_streak = self._stat_tile("Days in a row", "0")
        self.stat_total = self._stat_tile("Saved items", "0")
        for tile in (self.stat_due, self.stat_streak, self.stat_total):
            stats_row.addWidget(tile, 1)
        lay.addLayout(stats_row)

        wcard, wlay = _card()
        whdr = QHBoxLayout()
        wtitle = QLabel("Weak topics")
        wtitle.setProperty("role", "h2")
        quiz_btn = QPushButton("Quiz me now")
        quiz_btn.setProperty("primary", True)
        quiz_btn.setCursor(Qt.PointingHandCursor)
        quiz_btn.clicked.connect(lambda: self._try_starter("Quiz me on what is due"))
        whdr.addWidget(wtitle, 1)
        whdr.addWidget(quiz_btn)
        wlay.addLayout(whdr)

        self.weak_lbl = QLabel("Nothing tough recorded yet.")
        self.weak_lbl.setProperty("role", "quiet")
        self.weak_lbl.setWordWrap(True)
        wlay.addWidget(self.weak_lbl)
        lay.addWidget(wcard)

        fcard, flay = _card()
        flbl = QLabel("Forget something")
        flbl.setProperty("role", "h2")
        flay.addWidget(flbl)

        frow = QHBoxLayout()
        self.forget_edit = QLineEdit()
        self.forget_edit.setPlaceholderText("Type a topic or word to forget…")
        forget_btn = QPushButton("Forget")
        forget_btn.setCursor(Qt.PointingHandCursor)
        forget_btn.clicked.connect(self._forget_topic)
        frow.addWidget(self.forget_edit, 1)
        frow.addWidget(forget_btn)
        flay.addLayout(frow)

        self.forget_status = QLabel("")
        self.forget_status.setProperty("role", "quiet")
        flay.addWidget(self.forget_status)

        self.items_box = QVBoxLayout()
        self.items_box.setSpacing(6)
        flay.addLayout(self.items_box)
        lay.addWidget(fcard)
        self.refresh_learning()

    def _stat_tile(self, label: str, value: str) -> QFrame:
        card, clay = _card()
        val = QLabel(value)
        val.setProperty("role", "stat")
        cap = QLabel(label)
        cap.setProperty("role", "quiet")
        clay.addWidget(val)
        clay.addWidget(cap)
        card._val = val  # type: ignore[attr-defined]
        return card

    def refresh_learning(self):
        mem = self._study_memory()
        s = mem.summary()
        self.stat_due._val.setText(str(s["due"]))  # type: ignore[attr-defined]
        self.stat_streak._val.setText(str(s["streak_days"]))  # type: ignore[attr-defined]
        self.stat_total._val.setText(str(s["total"]))  # type: ignore[attr-defined]
        if s["weak_topics"]:
            self.weak_lbl.setText("  •  ".join(s["weak_topics"]))
        else:
            self.weak_lbl.setText("No weak topics yet — ask Penny to teach or quiz you!")

        while self.items_box.count():
            it = self.items_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for item in mem.items[:10]:
            row_w = QWidget()
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 2, 0, 2)
            txt = QLabel(f"[{item.get('topic') or 'General'}] {item['question'][:70]}")
            txt.setProperty("role", "quiet")
            btn = QPushButton("Forget")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _=False, q=item["question"]: self._forget_words(q))
            rl.addWidget(txt, 1)
            rl.addWidget(btn)
            self.items_box.addWidget(row_w)

    def _forget_topic(self):
        words = self.forget_edit.text().strip()
        if not words:
            return
        self._forget_words(words)
        self.forget_edit.clear()

    def _forget_words(self, words: str):
        gone = self._study_memory().forget(words)
        self.forget_status.setText(f"Forgot {gone} item{'s' if gone != 1 else ''}." if gone else "Nothing matched that.")
        self.refresh_learning()

    # --------------------------------------------------------- Page: General
    def _build_general_page(self, lay: QVBoxLayout):
        hdr = QLabel("General")
        hdr.setProperty("role", "h1")
        lay.addWidget(hdr)

        # Startup card
        scard, slay = _card()
        self.autostart_cb = QCheckBox("Start Penny automatically when Windows signs in")
        self.autostart_cb.setChecked(autostart_enabled())
        self.autostart_cb.toggled.connect(self._toggle_autostart)
        snote = QLabel("Starts silently in your system tray with no popup window.")
        snote.setProperty("role", "quiet")
        slay.addWidget(self.autostart_cb)
        slay.addWidget(snote)
        lay.addWidget(scard)

        # Files & version card
        fcard, flay = _card()
        flbl = QLabel("Files & version")
        flbl.setProperty("role", "h2")
        flay.addWidget(flbl)

        for label, path in (
            ("Settings & keys", HOME),
            ("Memory & timers", SKILLS_HOME),
            ("Penny app folder", HERE),
        ):
            row = QHBoxLayout()
            row.addWidget(QLabel(label), 0)
            pl = QLabel(str(path))
            pl.setProperty("role", "quiet")
            pl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            open_btn = QPushButton("Open")
            open_btn.setCursor(Qt.PointingHandCursor)
            open_btn.clicked.connect(lambda _=False, p=path: self._open_folder(p))
            row.addWidget(pl, 1)
            row.addWidget(open_btn)
            flay.addLayout(row)

        ver = QLabel(f"{_app_version()}  •  Python {platform.python_version()}")
        ver.setProperty("role", "quiet")
        flay.addWidget(ver)
        lay.addWidget(fcard)

        # Privacy card (plain words)
        pcard, play = _card()
        plbl = QLabel("What is sent to the model")
        plbl.setProperty("role", "h2")
        pbody = QLabel(
            "• Stays on this PC: your microphone audio, speech-to-text (Parakeet), Penny's voice (Kokoro), "
            "and your API keys (locked with Windows).\n"
            "• Sent to your model when you talk to Penny: the words you said as text, a picture of your screen so she can see "
            "what you're looking at, and short notes about what she drew on the board.\n"
            "• With \"Always listen\" on, something you say to someone else can be sent too, before she knows it was not for her. "
            "Switch it off and nothing is sent until you say \"Penny\"."
        )
        pbody.setProperty("role", "quiet")
        pbody.setWordWrap(True)
        play.addWidget(plbl)
        play.addWidget(pbody)
        lay.addWidget(pcard)

    def refresh_general(self):
        self.autostart_cb.blockSignals(True)
        self.autostart_cb.setChecked(autostart_enabled())
        self.autostart_cb.blockSignals(False)

    def _toggle_autostart(self, on: bool):
        ok = set_autostart(on)
        if not ok:
            self.refresh_general()

    @staticmethod
    def _open_folder(path: Path):
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
