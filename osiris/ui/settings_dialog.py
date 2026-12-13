from __future__ import annotations

import os
from dataclasses import replace

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..audio import devices
from ..audio.player import AudioPlayer
from ..audio.tts import (
    CURATED_EDGE_VOICES,
    EDGE_PREVIEW_TEXT,
    TTSService,
    fetch_edge_voices,
    list_sapi_voices,
)
from ..brain.llm import test_connection
from ..config import DEFAULT_FISH_MODEL, Settings, save_settings
from ..version import GITHUB_URL, VERSION
from . import theme
from .async_utils import run_task

FISH_KEYS_URL = "https://fish.audio/account/api-keys"
FISH_TETO_URL = f"https://fish.audio/m/{DEFAULT_FISH_MODEL}/"
GEMINI_KEYS_URL = "https://aistudio.google.com/app/apikey"


class SettingsDialog(QDialog):
    updates_requested = Signal()

    def __init__(self, controller, initial_tab: int = 0, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.settings: Settings = controller.settings.copy()
        self._tasks: list = []
        self._devices_loaded: dict[str, list] = {"input": [], "output": []}
        self._preview_player = AudioPlayer(self)
        self._preview_player.failed.connect(self._on_preview_error)
        self._preview_player.finished.connect(self._on_preview_done)
        self.finished.connect(self._resume_wake_after_preview)
        self._sapi_voices: list[str] = []
        self._edge_catalog_loaded = False

        self.setObjectName("SettingsDialog")
        self.setWindowTitle("Osiris · Ajustes")
        self.setWindowIcon(theme.app_icon())
        self.setModal(False)
        self.resize(820, 650)
        self.setMinimumSize(720, 560)
        self.setStyleSheet(theme.settings_stylesheet())
        self._build()
        self._load_from_settings(self.settings)
        self.tabs.setCurrentIndex(initial_tab)
        self._update_engine_states()

    # ------------------------------------------------------------------ UI
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("AJUSTES DEL NÚCLEO")
        title.setObjectName("DialogTitle")
        subtitle = QLabel("Audio, voz, inteligencia y comportamiento de Osiris.")
        subtitle.setObjectName("DialogSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        version = QLabel(f"v{VERSION}")
        version.setObjectName("DialogSubtitle")
        version.setFont(theme.mono_font(8))
        header.addWidget(version, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        root.addWidget(self.tabs, 1)

        self.tabs.addTab(self._wrap_scroll(self._build_audio_tab()), "AUDIO")
        self.tabs.addTab(self._wrap_scroll(self._build_voice_tab()), "VOZ")
        self.tabs.addTab(self._wrap_scroll(self._build_brain_tab()), "CEREBRO")
        self.tabs.addTab(self._wrap_scroll(self._build_general_tab()), "GENERAL")

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.status_label = QLabel("")
        self.status_label.setObjectName("SectionHint")
        self.status_label.setWordWrap(True)
        buttons.addWidget(self.status_label, 1)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        save = QPushButton("Guardar")
        save.setObjectName("PrimaryButton")
        save.setDefault(True)
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        root.addLayout(buttons)

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        widget.setStyleSheet("background: transparent;")
        scroll.setWidget(widget)
        return scroll

    # ----------------------------------------------------------------- Audio
    def _build_audio_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        devices_box = QGroupBox("DISPOSITIVOS DE AUDIO")
        form = QFormLayout(devices_box)
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.show_all_apis = QCheckBox("Mostrar todas las APIs de audio (MME, DirectSound, WASAPI…)")
        self.show_all_apis.stateChanged.connect(self._reload_devices)

        self.input_combo = QComboBox()
        self.input_combo.setMinimumWidth(340)
        input_row = QHBoxLayout()
        input_row.addWidget(self.input_combo, 1)
        refresh_in = QPushButton("Actualizar")
        refresh_in.clicked.connect(self._reload_devices)
        input_row.addWidget(refresh_in)
        form.addRow("Micrófono", input_row)

        self.output_combo = QComboBox()
        self.output_combo.setMinimumWidth(340)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_combo, 1)
        refresh_out = QPushButton("Actualizar")
        refresh_out.clicked.connect(self._reload_devices)
        output_row.addWidget(refresh_out)
        form.addRow("Salida de audio", output_row)
        form.addRow("", self.show_all_apis)
        layout.addWidget(devices_box)

        wake_box = QGroupBox("ACTIVACIÓN POR VOZ")
        wake_form = QFormLayout(wake_box)
        wake_form.setSpacing(10)
        self.wake_word = QLineEdit()
        self.wake_word.setPlaceholderText("osiris")
        wake_form.addRow("Palabra de activación", self.wake_word)
        self.stt_combo = QComboBox()
        self.stt_combo.addItem("Rápida · 40 MB (recomendada)", "small")
        self.stt_combo.addItem("Precisa · 1,4 GB (mejor transcripción local)", "full")
        wake_form.addRow("Modelo de reconocimiento", self.stt_combo)
        self.pause_slider, pause_row = self._slider_row(1200, 5000, 2600, " ms", signed=False)
        wake_form.addRow("Pausa antes de responder", pause_row)
        hint = QLabel(
            "Cuánto silencio espera después de hablar antes de cerrar el micrófono. "
            "Súbelo si haces pausas largas; la pregunta puede durar hasta 20 s. "
            "El modelo Precisa tarda más en cargar pero transcribe mejor."
        )
        hint.setObjectName("SectionHint")
        hint.setWordWrap(True)
        wake_form.addRow("", hint)
        layout.addWidget(wake_box)

        note = QLabel(
            "Los cambios de micrófono, salida o modelo de voz se aplican al guardar. "
            "El modelo de reconocimiento se descarga la primera vez."
        )
        note.setObjectName("SectionHint")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------ Voz
    def _build_voice_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        engine_box = QGroupBox("MOTOR DE VOZ")
        engine_layout = QFormLayout(engine_box)
        engine_layout.setSpacing(10)
        self.tts_engine = QComboBox()
        self.tts_engine.addItem("Automática · Teto real si hay Fish Audio, si no Teto aproximada", "auto")
        self.tts_engine.addItem("Teto real · Fish Audio (requiere API key)", "fish")
        self.tts_engine.addItem("Teto aproximada · Microsoft Edge (gratis, internet)", "edge")
        self.tts_engine.addItem("Voces de Windows · SAPI (offline)", "sapi")
        self.tts_engine.currentIndexChanged.connect(self._update_engine_states)
        engine_layout.addRow("Motor", self.tts_engine)
        layout.addWidget(engine_box)

        self.fish_box = QGroupBox("TETO REAL · FISH AUDIO")
        fish_form = QFormLayout(self.fish_box)
        fish_form.setSpacing(9)
        self.fish_key = QLineEdit()
        self.fish_key.setPlaceholderText("Pega aquí tu API key de Fish Audio")
        self.fish_key.setEchoMode(QLineEdit.EchoMode.Password)
        fish_form.addRow("API key", self.fish_key)
        self.fish_model = QLineEdit()
        fish_form.addRow("Modelo de voz", self.fish_model)
        self.fish_tts_model = QComboBox()
        self.fish_tts_model.addItem("Gratis · s3-pro-free", "s3-pro-free")
        self.fish_tts_model.addItem("Calidad · s3-pro", "s3-pro")
        fish_form.addRow("Calidad TTS", self.fish_tts_model)
        self.fish_latency = QComboBox()
        self.fish_latency.addItem("Equilibrada", "balanced")
        self.fish_latency.addItem("Baja latencia", "low")
        self.fish_latency.addItem("Máxima calidad", "normal")
        fish_form.addRow("Latencia", self.fish_latency)
        links = QHBoxLayout()
        key_btn = QPushButton("Obtener API key")
        key_btn.setObjectName("LinkButton")
        key_btn.clicked.connect(lambda: self._open_url(FISH_KEYS_URL))
        model_btn = QPushButton("Abrir modelo Teto (español)")
        model_btn.setObjectName("LinkButton")
        model_btn.clicked.connect(lambda: self._open_url(FISH_TETO_URL))
        reset_btn = QPushButton("Restaurar modelo por defecto")
        reset_btn.setObjectName("LinkButton")
        reset_btn.clicked.connect(lambda: self.fish_model.setText(DEFAULT_FISH_MODEL))
        links.addWidget(key_btn)
        links.addWidget(model_btn)
        links.addWidget(reset_btn)
        links.addStretch(1)
        fish_form.addRow("", links)
        fish_hint = QLabel(
            "Fish Audio permite probar su API con créditos gratuitos. El modelo «Kasane Teto "
            "(español)» es un modelo de la comunidad; los derechos de la voz pertenecen a sus "
            "creadores. Si la API falla, Osiris usa automáticamente la voz aproximada."
        )
        fish_hint.setObjectName("KeyHint")
        fish_hint.setWordWrap(True)
        fish_form.addRow("", fish_hint)
        layout.addWidget(self.fish_box)

        self.edge_box = QGroupBox("TETO APROXIMADA · MICROSOFT EDGE")
        edge_form = QFormLayout(self.edge_box)
        edge_form.setSpacing(9)
        self.edge_voice = QComboBox()
        self.edge_voice.setEditable(True)
        self.edge_voice.setMinimumWidth(340)
        self._fill_edge_voices()
        edge_form.addRow("Voz", self.edge_voice)
        edge_buttons = QHBoxLayout()
        apply_teto = QPushButton("Aplicar estilo Teto")
        apply_teto.clicked.connect(self._apply_teto_style)
        edge_buttons.addWidget(apply_teto)
        load_voices = QPushButton("Cargar todas las voces de Edge")
        load_voices.clicked.connect(self._load_edge_voices)
        edge_buttons.addWidget(load_voices)
        edge_buttons.addStretch(1)
        edge_form.addRow("", edge_buttons)
        self.edge_rate, rate_row = self._slider_row(-50, 50, 8, "%")
        self.edge_pitch, pitch_row = self._slider_row(-50, 50, 18, "Hz")
        edge_form.addRow("Velocidad", rate_row)
        edge_form.addRow("Tono", pitch_row)
        edge_hint = QLabel(
            "La voz de Edge necesita internet y es gratuita. El estilo Teto sube el tono y la "
            "velocidad de Dalia (México). Puedes elegir cualquier otra voz del catálogo."
        )
        edge_hint.setObjectName("KeyHint")
        edge_hint.setWordWrap(True)
        edge_form.addRow("", edge_hint)
        layout.addWidget(self.edge_box)

        self.sapi_box = QGroupBox("VOCES DE WINDOWS · SAPI5")
        sapi_form = QFormLayout(self.sapi_box)
        sapi_form.setSpacing(9)
        self.sapi_voice = QComboBox()
        self.sapi_voice.setMinimumWidth(340)
        sapi_row = QHBoxLayout()
        sapi_row.addWidget(self.sapi_voice, 1)
        sapi_refresh = QPushButton("Actualizar")
        sapi_refresh.clicked.connect(self._reload_sapi_voices)
        sapi_row.addWidget(sapi_refresh)
        sapi_form.addRow("Voz instalada", sapi_row)
        self.sapi_rate, sapi_row_slider = self._slider_row(-10, 10, 2, "", signed=False)
        sapi_form.addRow("Velocidad", sapi_row_slider)
        sapi_hint = QLabel(
            "Incluye las voces predeterminadas de Windows (Sabina, Helena, Zira…). Puedes "
            "instalar más desde Configuración de Windows → Hora e idioma → Voz. Las voces "
            "SAPI funcionan sin internet."
        )
        sapi_hint.setObjectName("KeyHint")
        sapi_hint.setWordWrap(True)
        sapi_form.addRow("", sapi_hint)
        layout.addWidget(self.sapi_box)

        preview_box = QGroupBox("PRUEBA DE VOZ")
        preview_layout = QVBoxLayout(preview_box)
        preview_layout.setSpacing(7)
        self.preview_text = QLineEdit()
        self.preview_text.setText(EDGE_PREVIEW_TEXT)
        preview_layout.addWidget(self.preview_text)
        preview_buttons = QHBoxLayout()
        self.preview_button = QPushButton("Reproducir prueba")
        self.preview_button.setObjectName("PrimaryButton")
        self.preview_button.clicked.connect(self._preview_voice)
        preview_buttons.addWidget(self.preview_button)
        self.preview_status = QLabel("")
        self.preview_status.setObjectName("SectionHint")
        self.preview_status.setWordWrap(True)
        preview_buttons.addWidget(self.preview_status, 1)
        preview_layout.addLayout(preview_buttons)
        layout.addWidget(preview_box)

        self.show_keys = QCheckBox("Mostrar claves")
        self.show_keys.stateChanged.connect(self._toggle_keys)
        layout.addWidget(self.show_keys)
        layout.addStretch(1)
        return page

    # --------------------------------------------------------------- Cerebro
    def _build_brain_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        provider_box = QGroupBox("PROVEEDOR DE INTELIGENCIA")
        provider_form = QFormLayout(provider_box)
        self.provider = QComboBox()
        self.provider.addItem("Google Gemini · audio nativo (recomendado)", "gemini")
        self.provider.addItem("OpenCode · CLI local", "opencode")
        self.provider.currentIndexChanged.connect(self._update_provider_states)
        provider_form.addRow("Cerebro", self.provider)
        provider_hint = QLabel(
            "Gemini puede escuchar directamente el audio de tu pregunta, así que entiende "
            "mejor acentos y nombres. OpenCode usa la transcripción local y no necesita clave "
            "de Google, pero sí tener OpenCode instalado y autenticado."
        )
        provider_hint.setObjectName("SectionHint")
        provider_hint.setWordWrap(True)
        provider_form.addRow("", provider_hint)
        layout.addWidget(provider_box)

        self.gemini_box = QGroupBox("GEMINI")
        gemini_form = QFormLayout(self.gemini_box)
        gemini_form.setSpacing(9)
        self.gemini_key = QLineEdit()
        self.gemini_key.setPlaceholderText("AIza…")
        self.gemini_key.setEchoMode(QLineEdit.EchoMode.Password)
        gemini_form.addRow("API key", self.gemini_key)
        self.gemini_model = QComboBox()
        self.gemini_model.setEditable(True)
        for model in ("gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.5-pro", "gemini-2.0-flash"):
            self.gemini_model.addItem(model)
        gemini_form.addRow("Modelo", self.gemini_model)
        gemini_links = QHBoxLayout()
        get_key = QPushButton("Obtener API key gratis")
        get_key.setObjectName("LinkButton")
        get_key.clicked.connect(lambda: self._open_url(GEMINI_KEYS_URL))
        gemini_links.addWidget(get_key)
        gemini_links.addStretch(1)
        gemini_form.addRow("", gemini_links)
        layout.addWidget(self.gemini_box)

        self.opencode_box = QGroupBox("OPENCODE")
        opencode_form = QFormLayout(self.opencode_box)
        opencode_form.setSpacing(9)
        self.opencode_command = QLineEdit()
        self.opencode_command.setPlaceholderText("opencode")
        opencode_form.addRow("Comando", self.opencode_command)
        self.opencode_model = QLineEdit()
        self.opencode_model.setPlaceholderText("vacío = modelo predeterminado (ej. provider/modelo)")
        opencode_form.addRow("Modelo", self.opencode_model)
        oc_hint = QLabel(
            "Se ejecuta en un directorio temporal y en modo solo conversación. Instala OpenCode "
            "y ejecuta «opencode auth login» una vez. Modelo vacío usa tu modelo predeterminado."
        )
        oc_hint.setObjectName("KeyHint")
        oc_hint.setWordWrap(True)
        opencode_form.addRow("", oc_hint)
        layout.addWidget(self.opencode_box)

        test_box = QGroupBox("DIAGNÓSTICO")
        test_layout = QVBoxLayout(test_box)
        test_row = QHBoxLayout()
        self.test_brain_button = QPushButton("Probar conexión")
        self.test_brain_button.clicked.connect(self._test_brain)
        test_row.addWidget(self.test_brain_button)
        self.brain_status = QLabel("")
        self.brain_status.setObjectName("SectionHint")
        self.brain_status.setWordWrap(True)
        test_row.addWidget(self.brain_status, 1)
        test_layout.addLayout(test_row)
        layout.addWidget(test_box)

        self.show_keys_brain = QCheckBox("Mostrar claves")
        self.show_keys_brain.stateChanged.connect(self._toggle_keys)
        layout.addWidget(self.show_keys_brain)
        layout.addStretch(1)
        return page

    # --------------------------------------------------------------- General
    def _build_general_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        identity = QGroupBox("IDENTIDAD")
        form = QFormLayout(identity)
        self.assistant_name = QLineEdit()
        form.addRow("Nombre del asistente", self.assistant_name)
        self.user_name = QLineEdit()
        self.user_name.setPlaceholderText("Opcional")
        form.addRow("Tu nombre", self.user_name)
        self.max_history = QSpinBox()
        self.max_history.setRange(1, 20)
        self.max_history.setSuffix(" intercambios")
        form.addRow("Memoria", self.max_history)
        layout.addWidget(identity)

        behavior = QGroupBox("COMPORTAMIENTO")
        behavior_layout = QVBoxLayout(behavior)
        behavior_layout.setSpacing(7)
        self.start_minimized = QCheckBox("Iniciar oculto en la bandeja del sistema")
        self.start_with_windows = QCheckBox("Iniciar con Windows (segundo plano)")
        self.always_on_top = QCheckBox("Mantener la interfaz siempre visible")
        self.mute_tts = QCheckBox("Silenciar la voz (seguir mostrando las respuestas)")
        self.auto_update = QCheckBox("Buscar e instalar actualizaciones automáticamente")
        for box in (
            self.start_minimized,
            self.start_with_windows,
            self.always_on_top,
            self.mute_tts,
            self.auto_update,
        ):
            behavior_layout.addWidget(box)
        layout.addWidget(behavior)

        updates = QGroupBox("ACTUALIZACIONES")
        update_layout = QVBoxLayout(updates)
        update_layout.setSpacing(6)
        version = QLabel(f"Osiris {VERSION} · {GITHUB_URL}")
        version.setObjectName("SectionHint")
        version.setWordWrap(True)
        update_layout.addWidget(version)
        update_row = QHBoxLayout()
        check = QPushButton("Buscar actualizaciones")
        check.clicked.connect(self._check_updates)
        update_row.addWidget(check)
        github = QPushButton("Abrir GitHub")
        github.setObjectName("LinkButton")
        github.clicked.connect(lambda: self._open_url(GITHUB_URL))
        update_row.addWidget(github)
        update_row.addStretch(1)
        update_layout.addLayout(update_row)
        update_hint = QLabel(
            "Cada nueva versión publicada en GitHub se descarga en segundo plano. Al reiniciar, "
            "Osiris se actualiza solo."
        )
        update_hint.setObjectName("KeyHint")
        update_hint.setWordWrap(True)
        update_layout.addWidget(update_hint)
        layout.addWidget(updates)

        danger = QGroupBox("CONVERSACIÓN")
        danger_layout = QHBoxLayout(danger)
        clear = QPushButton("Borrar conversación")
        clear.clicked.connect(self._clear_conversation)
        danger_layout.addWidget(clear)
        danger_layout.addStretch(1)
        layout.addWidget(danger)

        note = QLabel(
            "Las claves se guardan en tu equipo (%APPDATA%\\Osiris\\settings.json) y nunca se "
            "suben a GitHub. No compartas tu archivo de ajustes."
        )
        note.setObjectName("KeyHint")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _slider_row(self, minimum: int, maximum: int, value: int, suffix: str, signed: bool = True):
        container = QWidget()
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        label = QLabel()
        label.setFont(theme.mono_font(8.5))
        label.setMinimumWidth(50)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def update(value_: int) -> None:
            if signed:
                text = f"{value_:+d}{suffix}"
            else:
                text = f"{value_:d}{suffix}"
            label.setText(text)

        slider.valueChanged.connect(update)
        update(value)
        row.addWidget(slider, 1)
        row.addWidget(label)
        return slider, container

    # ------------------------------------------------------------- Población
    def _fill_edge_voices(self, catalog: list[dict[str, str]] | None = None) -> None:
        current = self.edge_voice.currentText() if hasattr(self, "edge_voice") else ""
        self.edge_voice.blockSignals(True)
        self.edge_voice.clear()
        if catalog:
            for item in catalog:
                self.edge_voice.addItem(item["label"], item["short"])
        else:
            for short, label in CURATED_EDGE_VOICES.items():
                self.edge_voice.addItem(label, short)
        if current:
            idx = self.edge_voice.findText(current)
            if idx >= 0:
                self.edge_voice.setCurrentIndex(idx)
            else:
                self.edge_voice.setEditText(current)
        self.edge_voice.blockSignals(False)

    def _reload_devices(self) -> None:
        include_all = self.show_all_apis.isChecked()
        try:
            self._devices_loaded = {
                "input": devices.list_devices("input", include_all=include_all),
                "output": devices.list_devices("output", include_all=include_all),
            }
        except Exception as exc:
            self._devices_loaded = {"input": [], "output": []}
            self.status_label.setText(f"No pude listar los dispositivos: {exc}")
        current_in = self.input_combo.currentData()
        current_out = self.output_combo.currentData()
        for combo, kind in ((self.input_combo, "input"), (self.output_combo, "output")):
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("Predeterminado de Windows", None)
            for device in self._devices_loaded.get(kind, []):
                combo.addItem(device.label, (device.index, device.name))
            combo.blockSignals(False)
        self._select_device(self.input_combo, current_in or self._saved_device("input"))
        self._select_device(self.output_combo, current_out or self._saved_device("output"))

    def _saved_device(self, kind: str):
        if kind == "input":
            if self.settings.input_device is None:
                return None
            return (self.settings.input_device, self.settings.input_device_name)
        if self.settings.output_device is None:
            return None
        return (self.settings.output_device, self.settings.output_device_name)

    @staticmethod
    def _select_device(combo: QComboBox, value) -> None:
        if value is None:
            combo.setCurrentIndex(0)
            return
        index = -1
        for i in range(combo.count()):
            data = combo.itemData(i)
            if isinstance(data, tuple) and data and data[0] == value[0]:
                index = i
                break
        if index < 0 and value and len(value) > 1:
            for i in range(combo.count()):
                data = combo.itemData(i)
                if isinstance(data, tuple) and data[1] == value[1]:
                    index = i
                    break
        combo.setCurrentIndex(max(0, index))

    def _reload_sapi_voices(self) -> None:
        self._sapi_voices = list_sapi_voices()
        current = self.sapi_voice.currentText() if self.sapi_voice.count() else self.settings.sapi_voice
        self.sapi_voice.blockSignals(True)
        self.sapi_voice.clear()
        if not self._sapi_voices:
            self.sapi_voice.addItem("No hay voces SAPI instaladas", "")
        else:
            for voice in self._sapi_voices:
                self.sapi_voice.addItem(voice, voice)
            if current:
                idx = self.sapi_voice.findText(current)
                if idx >= 0:
                    self.sapi_voice.setCurrentIndex(idx)
            else:
                # Preferimos una voz en español para que el primer uso sea natural.
                for i in range(self.sapi_voice.count()):
                    label = self.sapi_voice.itemText(i).lower()
                    if "spanish" in label or "español" in label or "espanol" in label:
                        self.sapi_voice.setCurrentIndex(i)
                        break
        self.sapi_voice.blockSignals(False)

    # ------------------------------------------------------------------ Load
    def _load_from_settings(self, settings: Settings) -> None:
        self.wake_word.setText(settings.wake_word)
        self.show_all_apis.setChecked(settings.show_all_audio_apis)
        self._reload_devices()
        self._select_device(self.input_combo, self._saved_device("input"))
        self._select_device(self.output_combo, self._saved_device("output"))
        idx = self.stt_combo.findData(settings.stt_model)
        self.stt_combo.setCurrentIndex(max(0, idx))
        self.pause_slider.setValue(settings.end_silence_ms)

        idx = self.tts_engine.findData(settings.tts_engine)
        self.tts_engine.setCurrentIndex(max(0, idx))
        self.fish_key.setText(settings.fish_api_key)
        self.fish_model.setText(settings.fish_model)
        idx = self.fish_tts_model.findData(settings.fish_tts_model)
        self.fish_tts_model.setCurrentIndex(max(0, idx))
        idx = self.fish_latency.findData(settings.fish_latency)
        self.fish_latency.setCurrentIndex(max(0, idx))

        idx = self.edge_voice.findData(settings.edge_voice)
        if idx < 0:
            self.edge_voice.setEditText(settings.edge_voice)
        else:
            self.edge_voice.setCurrentIndex(idx)
        self.edge_rate.setValue(self._parse_slider(settings.edge_rate, 8))
        self.edge_pitch.setValue(self._parse_slider(settings.edge_pitch, 18))

        self._reload_sapi_voices()
        idx = self.sapi_voice.findText(settings.sapi_voice)
        if idx >= 0:
            self.sapi_voice.setCurrentIndex(idx)
        self.sapi_rate.setValue(settings.sapi_rate)

        idx = self.provider.findData(settings.llm_provider)
        self.provider.setCurrentIndex(max(0, idx))
        self.gemini_key.setText(settings.gemini_api_key)
        if settings.gemini_model:
            found = self.gemini_model.findText(settings.gemini_model)
            if found < 0:
                self.gemini_model.addItem(settings.gemini_model)
                found = self.gemini_model.findText(settings.gemini_model)
            self.gemini_model.setCurrentIndex(found)
        self.opencode_command.setText(settings.opencode_command)
        self.opencode_model.setText(settings.opencode_model)

        self.assistant_name.setText(settings.assistant_name)
        self.user_name.setText(settings.user_name)
        self.max_history.setValue(settings.max_history)
        self.start_minimized.setChecked(settings.start_minimized)
        self.start_with_windows.setChecked(settings.start_with_windows)
        self.always_on_top.setChecked(settings.always_on_top)
        self.mute_tts.setChecked(settings.mute_tts)
        self.auto_update.setChecked(settings.auto_update)
        self._update_provider_states()
        self._update_engine_states()

    @staticmethod
    def _parse_slider(value: str, default: int) -> int:
        try:
            return int("".join(ch for ch in (value or "") if ch in "+-0123456789"))
        except Exception:
            return default

    # ---------------------------------------------------------------- States
    def _update_engine_states(self) -> None:
        engine = self.tts_engine.currentData()
        self.fish_box.setVisible(engine in {"auto", "fish"})
        self.edge_box.setVisible(engine in {"auto", "edge"})
        self.sapi_box.setVisible(engine == "sapi")

    def _update_provider_states(self) -> None:
        provider = self.provider.currentData()
        self.gemini_box.setVisible(provider == "gemini")
        self.opencode_box.setVisible(provider == "opencode")

    def _apply_teto_style(self) -> None:
        idx = self.edge_voice.findData("es-MX-DaliaNeural")
        if idx >= 0:
            self.edge_voice.setCurrentIndex(idx)
        else:
            self.edge_voice.setEditText("es-MX-DaliaNeural")
        self.edge_rate.setValue(8)
        self.edge_pitch.setValue(18)
        self.status_label.setText("Estilo Teto aplicado: Dalia +8% de velocidad y +18 Hz de tono.")

    def _toggle_keys(self) -> None:
        show = self.show_keys.isChecked() or self.show_keys_brain.isChecked()
        mode = QLineEdit.EchoMode.Normal if show else QLineEdit.EchoMode.Password
        self.fish_key.setEchoMode(mode)
        self.gemini_key.setEchoMode(mode)

    def _open_url(self, url: str) -> None:
        QDesktopServices.openUrl(QUrl(url))

    # --------------------------------------------------------------- Actions
    def _preview_voice(self) -> None:
        text = self.preview_text.text().strip() or EDGE_PREVIEW_TEXT
        tmp = self._collect_settings(validate=False)
        try:
            self.controller.wake.pause()
        except Exception:
            pass
        engine = tmp.effective_tts_engine()
        if engine == "fish" and not tmp.fish_api_key.strip():
            self.preview_status.setText("No hay API key de Fish; se usará la voz de respaldo.")
        self.preview_button.setEnabled(False)
        self.preview_status.setText("Generando voz…")

        def work():
            return TTSService(tmp).synthesize(text)

        def done(result):
            self.preview_button.setEnabled(True)
            if getattr(result, "warning", None):
                self.preview_status.setText(result.warning)
            else:
                engine_name = {
                    "fish": "Teto · Fish Audio",
                    "edge": "Edge · Teto aproximada",
                    "sapi": "Voz de Windows",
                }.get(result.engine, result.engine)
                self.preview_status.setText(f"Reproduciendo: {engine_name}")
            index = self._output_index(tmp)
            self._preview_player.play(result.clip, index)

        def error(message: str) -> None:
            self.preview_button.setEnabled(True)
            self.preview_status.setText("Error: " + message)
            self._resume_wake_after_preview()

        run_task(self, work, done, error, self._tasks)

    def _test_brain(self) -> None:
        tmp = self._collect_settings(validate=False)
        if tmp.llm_provider == "gemini" and not tmp.gemini_api_key.strip():
            self.brain_status.setText("Escribe una API key de Gemini primero.")
            return
        self.test_brain_button.setEnabled(False)
        self.brain_status.setText("Probando conexión…")

        def done(result):
            self.test_brain_button.setEnabled(True)
            self.brain_status.setText(f"✓ {result}")

        def error(message):
            self.test_brain_button.setEnabled(True)
            self.brain_status.setText("✗ " + message)

        run_task(self, lambda: test_connection(tmp), done, error, self._tasks)

    def _load_edge_voices(self) -> None:
        self.status_label.setText("Cargando catálogo de voces de Edge…")

        def done(result):
            self._edge_catalog_loaded = True
            self._fill_edge_voices(result)
            self.status_label.setText(f"{len(result)} voces de Edge cargadas.")
            self._load_from_settings(self._collect_settings(validate=False))

        def error(message):
            self.status_label.setText("No pude cargar el catálogo: " + message)

        run_task(self, fetch_edge_voices, done, error, self._tasks)

    def _on_preview_done(self) -> None:
        self._resume_wake_after_preview()
        if self.preview_button.isEnabled():
            self.preview_status.setText("Prueba completada.")

    def _on_preview_error(self, message: str) -> None:
        self.preview_button.setEnabled(True)
        self.preview_status.setText("Error al reproducir: " + message)
        self._resume_wake_after_preview()

    def _resume_wake_after_preview(self, *args) -> None:
        try:
            if getattr(self.controller, "_state", "idle") in {"thinking", "speaking"}:
                return
            self.controller.wake.resume()
        except Exception:
            pass

    def _check_updates(self) -> None:
        self.updates_requested.emit()

    def _clear_conversation(self) -> None:
        if QMessageBox.question(
            self,
            "Borrar conversación",
            "¿Quieres borrar la conversación actual y la memoria de Osiris?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes:
            self.controller.clear_conversation()
            self.status_label.setText("Conversación borrada.")

    # --------------------------------------------------------------- Collect
    def _output_index(self, settings: Settings) -> int | None:
        return devices.resolve_device(
            settings.output_device,
            settings.output_device_name,
            "output",
        )

    def _collect_settings(self, validate: bool = True) -> Settings:
        data = self.settings.copy()
        value = self.input_combo.currentData()
        if value:
            data.input_device, data.input_device_name = value[0], value[1]
        else:
            data.input_device, data.input_device_name = None, ""
        value = self.output_combo.currentData()
        if value:
            data.output_device, data.output_device_name = value[0], value[1]
        else:
            data.output_device, data.output_device_name = None, ""

        data.show_all_audio_apis = self.show_all_apis.isChecked()
        data.wake_word = self.wake_word.text().strip().lower() or "osiris"
        data.stt_model = self.stt_combo.currentData() or "small"
        data.end_silence_ms = self.pause_slider.value()
        data.tts_engine = self.tts_engine.currentData() or "auto"
        data.fish_api_key = self.fish_key.text().strip()
        data.fish_model = self.fish_model.text().strip() or DEFAULT_FISH_MODEL
        data.fish_tts_model = self.fish_tts_model.currentData() or "s3-pro-free"
        data.fish_latency = self.fish_latency.currentData() or "balanced"
        voice = self.edge_voice.currentData()
        if not voice or self.edge_voice.currentText() not in {
            self.edge_voice.itemText(i) for i in range(self.edge_voice.count())
        }:
            voice = self.edge_voice.currentText().strip()
        data.edge_voice = voice or "es-MX-DaliaNeural"
        data.edge_rate = f"{self.edge_rate.value():+d}%"
        data.edge_pitch = f"{self.edge_pitch.value():+d}Hz"
        data.sapi_voice = self.sapi_voice.currentText() if self.sapi_voice.currentData() else ""
        data.sapi_rate = self.sapi_rate.value()
        data.llm_provider = self.provider.currentData() or "gemini"
        data.gemini_api_key = self.gemini_key.text().strip()
        data.gemini_model = self.gemini_model.currentText().strip() or "gemini-2.5-flash"
        data.opencode_command = self.opencode_command.text().strip() or "opencode"
        data.opencode_model = self.opencode_model.text().strip()
        data.assistant_name = self.assistant_name.text().strip() or "Osiris"
        data.user_name = self.user_name.text().strip()
        data.max_history = self.max_history.value()
        data.start_minimized = self.start_minimized.isChecked()
        data.start_with_windows = self.start_with_windows.isChecked()
        data.always_on_top = self.always_on_top.isChecked()
        data.mute_tts = self.mute_tts.isChecked()
        data.auto_update = self.auto_update.isChecked()
        data.onboarded = True
        if validate:
            data.validate()
        return data

    def _save(self) -> None:
        data = self._collect_settings()
        try:
            self.controller.apply_settings(data)
        except Exception as exc:
            QMessageBox.warning(self, "No se pudo guardar", str(exc))
            return
        self.accept()
