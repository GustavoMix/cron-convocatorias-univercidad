"""Decide si un intento programado debe correr o si su turno ya se cumplió.

    python -m convocatorias.turno schedule
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ESPERA = timedelta(hours=3)  # más que lo que dura un turno, menos que lo que separa a dos


def toca(evento: str, actualizado: str | None, ahora: datetime) -> bool:
    if evento != "schedule" or not actualizado:
        return True
    return ahora - datetime.fromisoformat(actualizado) >= ESPERA


if __name__ == "__main__":
    try:
        ultima = json.loads((Path(__file__).parent.parent / "convocatorias.json").read_text(encoding="utf-8")).get("actualizado")
    except (OSError, ValueError):
        ultima = None
    print("correr=" + ("si" if toca(sys.argv[1], ultima, datetime.now(timezone.utc)) else "no"))
