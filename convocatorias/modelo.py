"""Forma común de cada convocatoria y archivos parciales entre jobs."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .texto import ahora_iso, categoria, huella, limpiar, norm, plazo

RAIZ = Path(__file__).resolve().parent.parent
FUENTES = RAIZ / "fuentes.json"
SALIDA = RAIZ / "convocatorias.json"
SALUD = RAIZ / "salud_fuentes.json"
RESUMEN = RAIZ / "CONVOCATORIAS.md"
PARCIALES = RAIZ / "parciales"


def leer(ruta: Path, defecto):
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else defecto


def escribir(ruta: Path, datos) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pulir(titulo: str) -> str:
    """Quita adornos del inicio y restos del nombre de archivo: «convocatoria 5 copy (1)»."""
    t = re.sub(r"^[^\w¡¿«\"(]+", "", limpiar(titulo))
    t = re.sub(r"(?:[\s–-]+(?:copy|copia|ok)|\s*\(\d+\))+$", "", t, flags=re.I)
    return t[:1].upper() + t[1:220]


def crear(uni: dict, *, titulo: str, url: str, origen: str, fuente: str, texto: str = "",
          publicada: date | None = None, imagen: str | None = None, clave: str | None = None) -> dict:
    titulo, texto = pulir(titulo), limpiar(texto)
    if not imagen and re.search(r"\.(?:png|jpe?g|webp)$", url, re.I):
        imagen = url  # afiche publicado como imagen suelta
    limite, cita = plazo(f"{titulo}. {texto}", publicada)
    return {
        "id": huella(uni["sigla"], clave or url.split("#")[0].rstrip("/")),
        "titulo": titulo,
        "universidad": uni["nombre"],
        "sigla": uni["sigla"],
        "departamento": uni["departamento"],
        "tipo_universidad": uni["tipo"],
        "categoria": categoria(titulo, texto),
        "origen": origen,          # web | facebook | noticias
        "fuente": fuente,
        "url": url,
        "imagen": imagen,
        "resumen": texto if len(texto) <= 1200 else texto[:1200].rsplit(" ", 1)[0] + "…",
        "publicada": publicada.isoformat() if publicada else None,
        "fecha_limite": limite.isoformat() if limite else None,
        "plazo_texto": cita,
    }


def clave_titulo(c: dict) -> str | None:
    """Une la misma convocatoria vista en varios lugares; los títulos cortos no alcanzan."""
    t = "".join(ch for ch in norm(c["titulo"]) if ch.isalnum())
    return f"{c['sigla']}|{t}" if len(t) >= 20 else None


def salud(uni: dict, fuente: str, tipo: str, ok: bool, encontradas: int = 0, error: str | None = None) -> dict:
    return {"sigla": uni["sigla"], "fuente": fuente, "tipo": tipo, "ok": ok,
            "encontradas": encontradas, "error": error, "revisado_en": ahora_iso()}
