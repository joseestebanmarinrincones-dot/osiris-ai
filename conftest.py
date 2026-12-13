from __future__ import annotations

import sys
from pathlib import Path

# Permite importar el paquete `osiris` aunque pytest se lance con el script
# `pytest` desde otra ubicación (por ejemplo, en GitHub Actions).
ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
