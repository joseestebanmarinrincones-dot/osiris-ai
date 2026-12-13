from __future__ import annotations

from osiris.config import Settings
from osiris.controller import format_telemetry
from osiris.telemetry import FanInfo, TelemetrySnapshot


def test_format_telemetry():
    settings = Settings()
    snapshot = TelemetrySnapshot(
        cpu_percent=20,
        cpu_temp=55,
        cpu_freq_ghz=3.8,
        cpu_name="Ryzen",
        ram_percent=50,
        ram_used_gb=8,
        ram_total_gb=16,
        gpu_name="Radeon",
        gpu_percent=30,
        gpu_temp=60,
        gpu_fan_rpm=1800,
        gpu_fan_percent=55,
        gpu_power=100,
        vram_used_gb=4,
        vram_total_gb=8,
        fans=[FanInfo("GPU", 1800, 55), FanInfo("CPU Fan", 900)],
        source="TEST",
    )
    text = format_telemetry(snapshot)
    assert "CPU" in text
    assert "RAM" in text
    assert "Radeon" in text
    assert "1800 RPM" in text
    assert "900 RPM" in text
    assert format_telemetry(None) == ""


def test_lhm_json_parser():
    from unittest.mock import patch

    import osiris.telemetry as telemetry

    sample = {
        "Text": "Sensor",
        "Children": [
            {
                "Text": "Computer",
                "Children": [
                    {
                        "Text": "AMD Ryzen 7 5700G",
                        "Children": [
                            {
                                "Text": "Temperatures",
                                "Children": [
                                    {"Text": "Core (Tctl/Tdie)", "Value": "55,5 °C", "Children": []}
                                ],
                            },
                            {
                                "Text": "Fans",
                                "Children": [{"Text": "CPU Fan", "Value": "950 RPM", "Children": []}],
                            },
                        ],
                    },
                    {
                        "Text": "GPU",
                        "Children": [
                            {"Text": "GPU Core", "Value": "45 °C", "Children": []},
                            {"Text": "GPU Fan", "Value": "1000 RPM", "Children": []},
                        ],
                    },
                ],
            }
        ],
    }

    class FakeResponse:
        status_code = 200

        def json(self):
            return sample

    with patch("requests.get", return_value=FakeResponse()):
        data = telemetry._lhm_http_sensor_data()
    assert data["cpu_temp_candidates"]
    assert abs(data["cpu_temp_candidates"][0][1] - 55.5) < 0.1
    assert any(fan.rpm == 950 for fan in data["fans"])
    assert not any("GPU" in fan.name for fan in data["fans"])


def test_settings_defaults_sane():
    settings = Settings()
    settings.validate()
    assert settings.wake_word == "osiris"
    assert settings.effective_tts_engine() in {"edge", "fish"}
    assert settings.max_history >= 1
    assert settings.end_silence_ms == 2600
    settings.end_silence_ms = 100
    settings.validate()
    assert settings.end_silence_ms == 1200
    settings.end_silence_ms = 99999
    settings.validate()
    assert settings.end_silence_ms == 6000
