from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSettings,
    QSize,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QCloseEvent,
    QKeyEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..config import Settings
from ..paths import resource_path
from ..telemetry import TelemetrySnapshot
from ..version import VERSION
from . import theme
from .widgets import (
    ArcReactor,
    ChatView,
    GlyphButton,
    HeaderBar,
    Sparkline,
    StatusPill,
    TelemetryCard,
    Waveform,
)

_STATE_LABELS = {
    "idle": ("EN ESPERA", theme.CYAN_SOFT),
    "listening": ("ESCUCHANDO", theme.AMBER),
    "thinking": ("PROCESANDO", theme.VIOLET),
    "speaking": ("RESPONDIENDO", theme.CYAN),
    "error": ("ALERTA", theme.RED),
}

_STATE_HINTS = {
    "idle": "Di «{wake}» para despertarme.",
    "listening": "Habla ahora. Te escucho.",
    "thinking": "Consultando los sistemas…",
    "speaking": "Reproduciendo respuesta.",
    "error": "Revisa los detalles en el registro.",
}


class HudWindow(QWidget):
    mic_requested = Signal()
    settings_requested = Signal()
    new_conversation_requested = Signal()
    quit_requested = Signal()
    hidden_to_tray = Signal()
    text_submitted = Signal(str)

    def __init__(self, settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings
        self._state = "idle"
        self._allow_close = False
        self._fade: QPropertyAnimation | None = None
        self._pos_timer = QTimer(self)
        self._pos_timer.setSingleShot(True)
        self._pos_timer.setInterval(500)
        self._pos_timer.timeout.connect(self._save_position)
        self._qsettings = QSettings("Osiris", "Osiris")
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(180)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setWindowTitle("Osiris")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            if settings.always_on_top
            else Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(940, 660)
        self.resize(1000, 705)
        self._build_ui()
        self._restore_position()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(30, 22, 30, 20)
        root.setSpacing(10)

        self.header = HeaderBar()
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(10)

        icon_path = resource_path("assets", "icon.png")
        self.logo = QLabel()
        if icon_path.exists():
            pix = QPixmap(str(icon_path))
            self.logo.setPixmap(pix.scaled(34, 34, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        self.logo.setFixedSize(36, 36)
        header_layout.addWidget(self.logo)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(0)
        self.title_label = QLabel((self.settings.assistant_name or "OSIRIS").upper())
        self.title_label.setFont(theme.spaced_font(15, QFont.Weight.DemiBold, 4.2, "Bahnschrift"))
        self.title_label.setStyleSheet(f"color: {theme.TEXT}; background: transparent;")
        self.subtitle_label = QLabel("PERSONAL ASSISTANT  ·  OSIRIS CORE")
        self.subtitle_label.setFont(theme.spaced_font(6.5, QFont.Weight.Medium, 1.8, "Bahnschrift"))
        self.subtitle_label.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.subtitle_label)
        header_layout.addLayout(title_box)
        header_layout.addStretch(1)

        self.status_pill = StatusPill()
        header_layout.addWidget(self.status_pill, 0, Qt.AlignmentFlag.AlignVCenter)

        self.settings_button = GlyphButton("settings", 34)
        self.settings_button.setToolTip("Ajustes")
        self.settings_button.clicked.connect(self.settings_requested.emit)
        header_layout.addWidget(self.settings_button)

        self.minimize_button = GlyphButton("minimize", 34)
        self.minimize_button.setToolTip("Ocultar en la bandeja")
        self.minimize_button.clicked.connect(self.hide_hud)
        header_layout.addWidget(self.minimize_button)

        self.close_button = GlyphButton("close", 34, theme.RED)
        self.close_button.setToolTip("Ocultar en la bandeja (la app sigue activa)")
        self.close_button.clicked.connect(self.hide_hud)
        header_layout.addWidget(self.close_button)
        root.addWidget(self.header)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background: rgba(70, 180, 210, 45); border: none;")
        root.addWidget(divider)

        body = QHBoxLayout()
        body.setContentsMargins(0, 2, 0, 0)
        body.setSpacing(18)
        root.addLayout(body, 1)

        # Columna izquierda: reactor + estado + micrófono.
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(5)
        left_box = QWidget()
        left_box.setFixedWidth(356)
        left_box.setLayout(left)
        body.addWidget(left_box)

        self.reactor = ArcReactor()
        self.reactor.setFixedHeight(280)
        left.addWidget(self.reactor, 0, Qt.AlignmentFlag.AlignHCenter)

        self.state_label = QLabel("EN ESPERA")
        self.state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.state_label.setFont(theme.spaced_font(13, QFont.Weight.DemiBold, 4.0, "Bahnschrift"))
        self.state_label.setStyleSheet(f"color: {theme.CYAN}; background: transparent;")
        left.addWidget(self.state_label)

        self.hint_label = QLabel(self._hint_for_state("idle"))
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        self.hint_label.setFont(theme.font(9))
        self.hint_label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        self.hint_label.setMinimumHeight(30)
        left.addWidget(self.hint_label)

        self.waveform = Waveform()
        self.waveform.setFixedHeight(44)
        self.waveform.setFixedWidth(330)
        left.addWidget(self.waveform, 0, Qt.AlignmentFlag.AlignHCenter)

        self.listen_button = QPushButton("ESCUCHAR AHORA")
        self.listen_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.listen_button.setFixedHeight(34)
        self.listen_button.setFont(theme.spaced_font(8, QFont.Weight.DemiBold, 2.2, "Bahnschrift"))
        self.listen_button.setStyleSheet(
            f"""
            QPushButton {{
                background: rgba(9, 34, 47, 190);
                color: {theme.CYAN};
                border: 1px solid rgba(88, 230, 255, 95);
                border-radius: 17px;
                padding: 0 20px;
            }}
            QPushButton:hover {{
                background: rgba(20, 64, 82, 220);
                border-color: {theme.CYAN};
            }}
            QPushButton:pressed {{ background: rgba(8, 24, 35, 220); }}
            """
        )
        self.listen_button.clicked.connect(self.mic_requested.emit)
        left.addWidget(self.listen_button, 0, Qt.AlignmentFlag.AlignHCenter)

        self.device_label = QLabel("MIC · sistema   |   SALIDA · sistema")
        self.device_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.device_label.setFont(theme.mono_font(7))
        self.device_label.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        self.device_label.setWordWrap(False)
        left.addWidget(self.device_label)

        status_frame = QFrame()
        status_frame.setObjectName("CoreStatus")
        status_frame.setFixedWidth(326)
        status_frame.setFixedHeight(70)
        status_frame.setStyleSheet(
            """
            QFrame#CoreStatus {
                background: rgba(7, 24, 35, 120);
                border: 1px solid rgba(55, 145, 175, 55);
                border-radius: 8px;
            }
            QLabel { background: transparent; border: none; }
            """
        )
        status_grid = QGridLayout(status_frame)
        status_grid.setContentsMargins(12, 8, 12, 8)
        status_grid.setVerticalSpacing(4)
        status_grid.setHorizontalSpacing(8)
        rows = [
            ("VOZ", "voice_value"),
            ("CEREBRO", "brain_value"),
            ("ACTIVACIÓN", "wake_value"),
        ]
        for i, (title, attr) in enumerate(rows):
            label = QLabel(title)
            label.setFont(theme.spaced_font(6.8, QFont.Weight.Medium, 1.6, "Bahnschrift"))
            label.setStyleSheet(f"color: {theme.MUTED_DARK};")
            status_grid.addWidget(label, i, 0)
            value = QLabel("—")
            value.setFont(theme.mono_font(7.4))
            value.setStyleSheet(f"color: {theme.CYAN_SOFT};")
            value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            status_grid.addWidget(value, i, 1)
            setattr(self, attr, value)
        left.addWidget(status_frame, 0, Qt.AlignmentFlag.AlignHCenter)
        left.addStretch(1)

        self._refresh_core_status()

        sep = QFrame()
        sep.setFixedWidth(1)
        sep.setStyleSheet("background: rgba(70, 180, 210, 35); border: none;")
        body.addWidget(sep)

        # Columna derecha: telemetría + chat + entrada.
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        body.addLayout(right, 1)

        telemetry_head = QHBoxLayout()
        telemetry_head.setContentsMargins(2, 0, 2, 0)
        telemetry_title = QLabel("TELEMETRÍA DEL SISTEMA")
        telemetry_title.setFont(theme.spaced_font(8, QFont.Weight.DemiBold, 2.2, "Bahnschrift"))
        telemetry_title.setStyleSheet(f"color: {theme.CYAN_SOFT}; background: transparent;")
        telemetry_head.addWidget(telemetry_title)
        telemetry_head.addStretch(1)
        self.live_label = QLabel("●  LIVE")
        self.live_label.setFont(theme.mono_font(7.5, QFont.Weight.Bold))
        self.live_label.setStyleSheet(f"color: {theme.GREEN}; background: transparent;")
        telemetry_head.addWidget(self.live_label)
        self.source_label = QLabel("SENSORES · —")
        self.source_label.setFont(theme.mono_font(7))
        self.source_label.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        telemetry_head.addWidget(self.source_label)
        right.addLayout(telemetry_head)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(9)
        grid.setVerticalSpacing(9)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.cpu_card = TelemetryCard("CPU", theme.CYAN)
        self.gpu_card = TelemetryCard("GPU", theme.CYAN)
        self.ram_card = TelemetryCard("RAM", theme.CYAN)
        self.fan_card = TelemetryCard("VENTILADORES", theme.AMBER)
        for card in (self.cpu_card, self.gpu_card, self.ram_card, self.fan_card):
            card.setFixedHeight(108)
        grid.addWidget(self.cpu_card, 0, 0)
        grid.addWidget(self.gpu_card, 0, 1)
        grid.addWidget(self.ram_card, 1, 0)
        grid.addWidget(self.fan_card, 1, 1)
        right.addLayout(grid)

        self.telemetry_footer = QLabel("VRAM —   ·   SENSORES BÁSICOS")
        self.telemetry_footer.setFont(theme.mono_font(7))
        self.telemetry_footer.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent; padding-left: 2px;")
        right.addWidget(self.telemetry_footer)

        chat_head = QHBoxLayout()
        chat_head.setContentsMargins(2, 2, 2, 0)
        chat_title = QLabel("REGISTRO DE MISIÓN")
        chat_title.setFont(theme.spaced_font(8, QFont.Weight.DemiBold, 2.2, "Bahnschrift"))
        chat_title.setStyleSheet(f"color: {theme.CYAN_SOFT}; background: transparent;")
        chat_head.addWidget(chat_title)
        chat_head.addStretch(1)
        self.clear_button = QPushButton("NUEVA CONVERSACIÓN")
        self.clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_button.setFont(theme.spaced_font(7, QFont.Weight.Medium, 1.2, "Bahnschrift"))
        self.clear_button.setStyleSheet(
            f"QPushButton {{ background: transparent; border: none; color: {theme.MUTED}; padding: 2px; }}"
            f"QPushButton:hover {{ color: {theme.CYAN}; }}"
        )
        self.clear_button.clicked.connect(self.new_conversation_requested.emit)
        chat_head.addWidget(self.clear_button)
        right.addLayout(chat_head)

        self.chat = ChatView()
        self.chat.assistant_name = (self.settings.assistant_name or "Osiris").upper()
        self.chat.setMinimumHeight(175)
        self.chat.setStyleSheet(
            "QScrollArea { background: rgba(3, 12, 19, 110); border: 1px solid rgba(40, 110, 130, 45); "
            "border-radius: 10px; }"
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 1px; }"
            "QScrollBar::handle:vertical { background: rgba(65, 150, 175, 100); min-height: 26px; border-radius: 4px; }"
            "QScrollBar::handle:vertical:hover { background: rgba(88, 230, 255, 150); }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }"
        )
        right.addWidget(self.chat, 1)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Escribe una pregunta o usa el micrófono…")
        self.input.setFont(theme.font(9.5))
        self.input.setFixedHeight(42)
        self.input.setStyleSheet(
            f"""
            QLineEdit {{
                background: rgba(7, 25, 37, 210);
                border: 1px solid rgba(42, 108, 130, 120);
                border-radius: 21px;
                padding: 0 16px;
                color: {theme.TEXT};
                selection-background-color: #1b6d85;
            }}
            QLineEdit:focus {{ border: 1px solid {theme.CYAN_SOFT}; }}
            """
        )
        self.input.returnPressed.connect(self._submit_text)
        input_row.addWidget(self.input, 1)

        self.send_button = GlyphButton("send", 42)
        self.send_button.setToolTip("Enviar pregunta")
        self.send_button.clicked.connect(self._submit_text)
        input_row.addWidget(self.send_button)

        self.mic_button = GlyphButton("mic", 42, theme.CYAN)
        self.mic_button.setToolTip("Escuchar ahora")
        self.mic_button.clicked.connect(self.mic_requested.emit)
        input_row.addWidget(self.mic_button)
        right.addLayout(input_row)

        footer = QHBoxLayout()
        footer.setContentsMargins(3, 0, 3, 0)
        self.footer_left = QLabel(f"OSIRIS v{VERSION}  ·  NÚCLEO EN LÍNEA")
        self.footer_left.setFont(theme.mono_font(6.8))
        self.footer_left.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        footer.addWidget(self.footer_left)
        footer.addStretch(1)
        footer_right = QLabel("ESC · OCULTAR   |   CIERRA PARA SEGUNDO PLANO")
        footer_right.setFont(theme.mono_font(6.8))
        footer_right.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        footer.addWidget(footer_right)
        root.addLayout(footer)

        self._add_welcome()

    def _add_welcome(self) -> None:
        self.chat.add_message(
            "assistant",
            "Hola. Soy Osiris. Estoy en línea y mis sensores están activos. "
            "Di «Osiris» cuando me necesites o escribe tu pregunta aquí abajo.",
        )

    def _hint_for_state(self, state: str) -> str:
        wake = (self.settings.wake_word or "osiris").capitalize()
        return _STATE_HINTS.get(state, "").format(wake=wake)

    def _refresh_core_status(self) -> None:
        if not hasattr(self, "voice_value"):
            return
        settings = self.settings
        engine = settings.effective_tts_engine()
        if settings.tts_engine == "auto":
            voice = "TETO · FISH" if engine == "fish" else "TETO · APROX."
        else:
            voice = {
                "fish": "TETO · FISH",
                "edge": "EDGE TTS",
                "sapi": "WINDOWS SAPI",
            }.get(engine, engine.upper())
        brain = "GEMINI" if settings.llm_provider == "gemini" else "OPENCODE"
        if settings.llm_provider == "gemini" and not settings.gemini_api_key.strip():
            brain = "GEMINI · SIN CLAVE"
        self.voice_value.setText(voice)
        self.brain_value.setText(brain)
        self.wake_value.setText("«" + (settings.wake_word or "osiris").upper() + "»")
        self.brain_value.setStyleSheet(
            f"color: {theme.AMBER if 'SIN CLAVE' in brain else theme.CYAN_SOFT};"
        )

    def _submit_text(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.text_submitted.emit(text)

    # ------------------------------------------------------------- Behaviour
    def set_state(self, state: str) -> None:
        self._state = state if state in _STATE_LABELS else "idle"
        label, color = _STATE_LABELS[self._state]
        self.state_label.setText(label)
        self.state_label.setStyleSheet(f"color: {color}; background: transparent;")
        self.hint_label.setText(self._hint_for_state(self._state))
        self.hint_label.setStyleSheet(
            f"color: {theme.RED if self._state == 'error' else theme.MUTED}; background: transparent;"
        )
        self.reactor.set_state(self._state)
        self.waveform.set_state(self._state)
        pill_text = {
            "idle": "EN LÍNEA",
            "listening": "ESCUCHANDO",
            "thinking": "PROCESANDO",
            "speaking": "HABLANDO",
            "error": "ALERTA",
        }[self._state]
        self.status_pill.set_status(pill_text, color)
        self.mic_button.setChecked(self._state == "listening")
        self.mic_button.set_accent(theme.AMBER if self._state == "listening" else theme.CYAN)
        active = self._state != "idle"
        for card in (self.cpu_card, self.gpu_card, self.ram_card, self.fan_card):
            card.set_active(active)
        if self._state == "idle":
            self.device_label.setStyleSheet(f"color: {theme.MUTED_DARK}; background: transparent;")
        else:
            self.device_label.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")

    def set_status(self, text: str) -> None:
        if text:
            self.hint_label.setText(text)

    def reset_status(self) -> None:
        self.hint_label.setText(self._hint_for_state(self._state))

    def set_level(self, level: float) -> None:
        self.reactor.set_level(level)
        self.waveform.set_level(level)

    def add_message(self, role: str, text: str) -> None:
        self.chat.add_message(role, text)

    def add_error(self, text: str) -> None:
        self.chat.add_error(text)

    def clear_chat(self) -> None:
        self.chat.clear_chat()
        self._add_welcome()

    def set_audio_info(self, input_name: str, output_name: str, wake_word: str) -> None:
        left = self._short_device(input_name)
        right = self._short_device(output_name)
        self.device_label.setText(f"MIC · {left}   |   SALIDA · {right}")
        self.device_label.setToolTip(f"Micrófono: {input_name}\nSalida: {output_name}")
        self.hint_label.setText(self._hint_for_state("idle"))

    @staticmethod
    def _short_device(name: str) -> str:
        text = (name or "sistema").strip()
        if "predeterminado" in text.lower():
            return "Windows"
        text = text.replace("Micrófono", "Mic").replace("Altavoces", "Spk")
        return text if len(text) <= 24 else text[:22].rstrip() + "…"

    def update_settings(self, settings: Settings) -> None:
        self.settings = settings
        self.title_label.setText((settings.assistant_name or "OSIRIS").upper())
        self.chat.assistant_name = (settings.assistant_name or "OSIRIS").upper()
        if self._state == "idle":
            self.hint_label.setText(self._hint_for_state("idle"))
        self.set_always_on_top(settings.always_on_top)
        self._refresh_core_status()

    def set_telemetry(self, snapshot: TelemetrySnapshot | None) -> None:
        if snapshot is None:
            return
        cpu_temp = f"{snapshot.cpu_temp:.0f}°C" if snapshot.cpu_temp is not None else "TEMP N/D"
        freq = f"{snapshot.cpu_freq_ghz:.1f} GHz" if snapshot.cpu_freq_ghz else "freq N/D"
        self.cpu_card.update_metrics(
            f"{snapshot.cpu_percent:.0f}",
            "% USO",
            f"{freq}  ·  {cpu_temp}",
            snapshot.cpu_percent,
            accent=theme.CYAN,
        )
        gpu_temp = snapshot.gpu_temp
        gpu_color = theme.CYAN
        if gpu_temp is not None and gpu_temp >= 82:
            gpu_color = theme.RED
        elif gpu_temp is not None and gpu_temp >= 70:
            gpu_color = theme.AMBER
        if snapshot.gpu_percent is not None:
            gpu_primary = f"{snapshot.gpu_percent:.0f}"
            gpu_unit = "% USO"
            gpu_hist = snapshot.gpu_percent
        else:
            gpu_primary = "—"
            gpu_unit = "SENSOR N/D"
            gpu_hist = None
        temp_text = f"{gpu_temp:.0f}°C" if gpu_temp is not None else "TEMP N/D"
        power_text = f"{snapshot.gpu_power:.0f} W" if snapshot.gpu_power is not None else "PWR N/D"
        self.gpu_card.update_metrics(
            gpu_primary,
            gpu_unit,
            f"{temp_text}  ·  {power_text}",
            gpu_hist,
            accent=gpu_color,
        )
        self.ram_card.update_metrics(
            f"{snapshot.ram_percent:.0f}",
            "% USO",
            f"{snapshot.ram_used_gb:.1f} / {snapshot.ram_total_gb:.1f} GB",
            snapshot.ram_percent,
            accent=theme.GREEN,
        )

        cpu_fan = None
        for fan in snapshot.fans:
            if "cpu" in fan.name.lower() or "ventilador" in fan.name.lower():
                cpu_fan = fan
                break
        if snapshot.gpu_fan_rpm is not None:
            fan_primary = f"{snapshot.gpu_fan_rpm}"
            fan_unit = "RPM GPU"
            fan_hist = snapshot.gpu_fan_percent
        elif snapshot.gpu_fan_percent is not None:
            fan_primary = f"{snapshot.gpu_fan_percent}"
            fan_unit = "% GPU"
            fan_hist = snapshot.gpu_fan_percent
        else:
            fan_primary = "—"
            fan_unit = "RPM"
            fan_hist = None
        cpu_fan_text = f"{cpu_fan.rpm} RPM" if cpu_fan and cpu_fan.rpm else "N/D"
        pct = f"{snapshot.gpu_fan_percent:.0f}%" if snapshot.gpu_fan_percent is not None else "—"
        self.fan_card.update_metrics(
            fan_primary,
            fan_unit,
            f"GPU {pct}  ·  CPU {cpu_fan_text}",
            fan_hist,
            fan_percent=snapshot.gpu_fan_percent,
            accent=theme.AMBER,
        )
        vram = "VRAM —"
        if snapshot.vram_used_gb is not None and snapshot.vram_total_gb is not None:
            vram = f"VRAM {snapshot.vram_used_gb:.1f} / {snapshot.vram_total_gb:.1f} GB"
        source = snapshot.source or "BÁSICO"
        self.telemetry_footer.setText(f"{vram}   ·   SENSORES {source}")
        self.source_label.setText(f"SENSORES · {source}")
        gpu_name = snapshot.gpu_name or "GPU"
        gpu_tooltip = gpu_name
        if snapshot.gpu_hotspot is not None:
            gpu_tooltip += f"\nHotspot: {snapshot.gpu_hotspot:.0f}°C"
        if snapshot.vram_used_gb is not None and snapshot.vram_total_gb is not None:
            gpu_tooltip += f"\nVRAM: {snapshot.vram_used_gb:.1f} / {snapshot.vram_total_gb:.1f} GB"
        self.gpu_card.setToolTip(gpu_tooltip)
        cpu_tooltip = snapshot.cpu_name or "CPU"
        if snapshot.cpu_temp is None:
            cpu_tooltip += (
                "\nLa temperatura de CPU no está expuesta por Windows. "
                "Puedes verla si ejecutas LibreHardwareMonitor en segundo plano."
            )
        self.cpu_card.setToolTip(cpu_tooltip)
        fan_lines = [f"{fan.name}: {fan.rpm} RPM" for fan in snapshot.fans if fan.rpm is not None]
        if fan_lines:
            self.fan_card.setToolTip("\n".join(fan_lines))
        else:
            self.fan_card.setToolTip("No hay ventiladores detectados.")

    def set_always_on_top(self, enabled: bool) -> None:
        flags = self.windowFlags()
        if enabled:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        else:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        if self.isVisible():
            self.show()

    # ---------------------------------------------------------------- Window
    def show_hud(self) -> None:
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        if self._fade is not None:
            self._fade.stop()
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()

    def hide_hud(self) -> None:
        if not self.isVisible():
            return
        if self._fade is not None:
            self._fade.stop()
        self._save_position()
        self.hide()
        self.hidden_to_tray.emit()

    def prepare_quit(self) -> None:
        self._allow_close = True

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._allow_close:
            event.accept()
            return
        self.hide_hud()
        event.ignore()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.hide_hud()
            return
        super().keyPressEvent(event)

    def _restore_position(self) -> None:
        screens = QApplication.screens()
        saved = None
        try:
            x = self._qsettings.value("ui/x")
            y = self._qsettings.value("ui/y")
            if x is not None and y is not None:
                saved = (int(x), int(y))
        except Exception:
            saved = None
        if saved:
            self.move(*saved)
            if any(screen.availableGeometry().intersects(self.frameGeometry()) for screen in screens):
                return
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.right() - self.width() - 26, geo.bottom() - self.height() - 22)

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if self._pos_timer.isActive():
            self._pos_timer.stop()
        self._pos_timer.start()

    def _save_position(self) -> None:
        self._qsettings.setValue("ui/x", self.x())
        self._qsettings.setValue("ui/y", self.y())

    # ----------------------------------------------------------------- Paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel = QRectF(12, 12, self.width() - 24, self.height() - 24)
        path = QPainterPath()
        path.addRoundedRect(panel, 20, 20)

        # Sombra.
        shadow = QPainterPath()
        shadow.addRoundedRect(panel.adjusted(-3, 4, 3, 7), 22, 22)
        painter.fillPath(shadow, QColor(0, 0, 0, 150))

        fill = QLinearGradient(panel.topLeft(), panel.bottomRight())
        fill.setColorAt(0.0, QColor(6, 20, 31, 246))
        fill.setColorAt(0.55, QColor(4, 13, 22, 248))
        fill.setColorAt(1.0, QColor(3, 10, 17, 250))
        painter.fillPath(path, fill)

        painter.save()
        painter.setClipPath(path)
        painter.setPen(QPen(QColor(80, 210, 245, 14), 1))
        step = 38
        y = panel.top()
        while y < panel.bottom():
            painter.drawLine(QPointF(panel.left(), y), QPointF(panel.right(), y))
            y += step
        x = panel.left()
        while x < panel.right():
            painter.drawLine(QPointF(x, panel.top()), QPointF(x, panel.bottom()))
            x += step
        glow = QLinearGradient(panel.left(), panel.top(), panel.right(), panel.top())
        glow.setColorAt(0.0, QColor(88, 230, 255, 0))
        glow.setColorAt(0.5, QColor(88, 230, 255, 70))
        glow.setColorAt(1.0, QColor(88, 230, 255, 0))
        painter.fillRect(QRectF(panel.left(), panel.top(), panel.width(), 1.3), glow)
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(88, 220, 255, 55), 1.0))
        painter.drawPath(path)

        # Esquinas HUD.
        pen = QPen(QColor(88, 230, 255, 130), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        m = 24
        length = 18
        for sx, sy, dx, dy in (
            (panel.left() + m, panel.top() + m, 1, 1),
            (panel.right() - m, panel.top() + m, -1, 1),
            (panel.left() + m, panel.bottom() - m, 1, -1),
            (panel.right() - m, panel.bottom() - m, -1, -1),
        ):
            painter.drawLine(QPointF(sx, sy), QPointF(sx + dx * length, sy))
            painter.drawLine(QPointF(sx, sy), QPointF(sx, sy + dy * length))

        # Marca superior.
        painter.setPen(QPen(QColor(88, 230, 255, 90), 1.0))
        painter.drawLine(
            QPointF(panel.center().x() - 40, panel.top() + 1),
            QPointF(panel.center().x() + 40, panel.top() + 1),
        )
