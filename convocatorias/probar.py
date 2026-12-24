"""Prueba fuentes antes de anotarlas en fuentes.json, desde la misma red donde corre el cron.

    python -m convocatorias.probar https://sitio.edu.bo/ https://www.facebook.com/PAGINA
"""
from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import facebook
from .web import Web, error_corto


def probar_web(url: str) -> str:
    try:
        r = Web().get(url)
        titulo = re.search(rb"<title[^>]*>([^<]*)", r.content, re.I)
        n = len(re.findall(rb"convocatoria", r.content, re.I))
        return f"OK    {url} -> {r.url} | {len(r.content)} bytes | «convocatoria» x{n} | " + (
            titulo[1].decode("utf-8", "replace").strip()[:70] if titulo else "sin título")
    except Exception as e:
        return f"FALLA {url} | {error_corto(e)}"


def main() -> None:
    urls = [u for a in sys.argv[1:] for u in a.split()]
    paginas = [u for u in urls if "facebook.com/" in u]
    with ThreadPoolExecutor(12) as ex:
        for linea in ex.map(probar_web, [u for u in urls if u not in paginas]):
            print(linea, flush=True)
    if not paginas:
        return
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        page = navegador.new_context(locale="es-419").new_page()
        for u in paginas:
            try:
                posts = facebook.leer_plugin(facebook.abrir(page, facebook.recuadro(u)))
                fechas = sorted((x["publicada"] for x in posts if x["publicada"]), reverse=True)
                print(f"{'OK   ' if posts else 'VACIA'} {u} | {len(posts)} posts | último {fechas[0] if fechas else '-'} | "
                      + (posts[0]["texto"][:70] if posts else page.inner_text("body")[:90].replace("\n", " ")), flush=True)
            except Exception as e:
                print(f"FALLA {u} | {str(e)[:100]}", flush=True)
            time.sleep(facebook.PAUSA)
        navegador.close()


if __name__ == "__main__":
    main()
