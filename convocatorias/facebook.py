"""Parte 2: publicaciones públicas de las páginas de Facebook de las universidades.

    python -m convocatorias.facebook
    python -m convocatorias.facebook --url https://www.facebook.com/PAGINA

Mismo criterio que cron-canales-facebook: sin login, sin camuflar el navegador y
sin rotar IP. Si Facebook avisa que bloqueó, se detiene la lectura.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime
from urllib.parse import quote

from bs4 import BeautifulSoup

from . import modelo
from .texto import BOLIVIA, es_convocatoria, es_vieja, limpiar, norm

PAUSA = 5
BLOQUEO = ("temporarily blocked", "temporalmente bloqueado", "bloqueado temporalmente")
# Facebook describe las imágenes y transcribe su texto: ahí están muchos afiches.
ALT = re.compile(r"(?:texto que dice|text that says)\s*[\"'“«‘]?(.+)", re.I | re.S)


def _buscar(nodo, clave):
    """Todos los valores de una clave dentro de un JSON anidado, en orden."""
    pila = [nodo]
    while pila:
        x = pila.pop()
        if isinstance(x, dict):
            if clave in x:
                yield x[clave]
            pila.extend(reversed(list(x.values())))
        elif isinstance(x, list):
            pila.extend(reversed(x))


def _historias(nodo):
    pila = [nodo]
    while pila:
        x = pila.pop()
        if isinstance(x, dict):
            if "post_id" in x and "comet_sections" in x:
                yield x
                continue
            pila.extend(reversed(list(x.values())))
        elif isinstance(x, list):
            pila.extend(reversed(x))


def texto_de_imagen(alt) -> str:
    m = ALT.search(alt) if isinstance(alt, str) else None
    return limpiar(m[1]).strip("\"'”»’. ") if m else ""


def _post(texto, imagenes, url, momento, imagen) -> dict | None:
    texto = (texto or "").strip()
    ocr = " ".join(dict.fromkeys(filter(None, map(texto_de_imagen, imagenes))))
    if not (texto or ocr):
        return None
    return {"texto": texto, "ocr": ocr, "url": url, "imagen": imagen,
            "publicada": datetime.fromtimestamp(momento, BOLIVIA).date() if momento else None}


def leer_pagina(html: str, extra: list[str] = ()) -> list[dict]:
    """Página normal: los posts vienen como JSON dentro del HTML y en lo que carga al bajar (extra)."""
    posts = {}
    textos = [s.string or "" for s in BeautifulSoup(html, "html.parser").select('script[type="application/json"]')]
    for t in textos + [linea for cuerpo in extra for linea in cuerpo.splitlines()]:
        if "comet_sections" not in t:
            continue
        try:
            datos = json.loads(t)
        except ValueError:
            continue
        for h in _historias(datos):
            texto = next((m["text"] for m in _buscar(h, "message") if isinstance(m, dict) and m.get("text")), "")
            url = next((u for k in ("wwwURL", "permalink_url", "url") for u in _buscar(h, k)
                        if isinstance(u, str) and re.search(r"/posts/|/permalink|story_fbid|/videos/|/reel/", u)), None)
            momento = next((t for t in _buscar(h, "creation_time") if isinstance(t, int)), None)
            imagen = next((i["uri"] for k in ("photo_image", "image") for i in _buscar(h, k)
                           if isinstance(i, dict) and str(i.get("uri", "")).startswith("https://scontent")), None)
            if p := _post(texto, _buscar(h, "accessibility_caption"), url, momento, imagen):
                posts.setdefault(h["post_id"], p)
    return list(posts.values())


def leer_plugin(html: str) -> list[dict]:
    """Page Plugin: el recuadro oficial de Facebook para incrustar páginas en webs."""
    posts = []
    sopa = BeautifulSoup(html, "html.parser")
    for hora in sopa.select("abbr[data-utime]"):
        caja = hora.find_parent(class_=re.compile("userContentWrapper")) or hora.find_parent(attrs={"role": "article"})
        if caja is None:
            continue
        msg = caja.select_one('[data-testid="post_message"], .userContent')
        enlace = hora.find_parent("a")
        url = enlace.get("href", "") if enlace else ""
        url = "https://www.facebook.com" + url if url.startswith("/") else url
        fotos = caja.select("img[alt]")
        imagen = next((i["src"] for i in fotos if "scontent" in i.get("src", "")), None)
        posts.append(_post(msg.get_text("\n") if msg else "", [i["alt"] for i in fotos], url or None,
                           int(hora["data-utime"]), imagen))
    return [p for p in posts if p]


def a_convocatoria(uni: dict, pagina: str, p: dict) -> dict | None:
    todo = f"{p['texto']} {p['ocr']}".strip()
    if not es_convocatoria(todo[:1200]):
        return None
    lineas = [x for x in map(limpiar, p["texto"].splitlines()) if len(re.findall(r"\w", x)) >= 10]
    # La línea que nombra la convocatoria es mejor título que un saludo.
    titulo = next((x for x in lineas if es_convocatoria(x)), None) or (lineas[0] if lineas else p["ocr"])
    # Facebook cambia el enlace pfbid en cada visita, así que la identidad sale del texto.
    item = modelo.crear(uni, titulo=titulo[:160], url=(p["url"] or pagina), origen="facebook", fuente=pagina,
                        texto=todo, publicada=p["publicada"], imagen=p["imagen"],
                        clave=f"{pagina.lower()}|{norm(todo)[:200]}")
    limite = datetime.fromisoformat(item["fecha_limite"]).date() if item["fecha_limite"] else None
    return None if es_vieja(titulo, p["publicada"], limite) else item


class Bloqueado(Exception):
    pass


def cerrar_dialogo(page) -> None:
    """Cookies y el recuadro «Inicia sesión», que Facebook deja cerrar."""
    for selector in ('[role="dialog"] [aria-label="Cerrar"]', '[role="dialog"] [aria-label="Close"]',
                     'text="Permitir todas las cookies"'):
        try:
            boton = page.locator(selector).first
            if boton.is_visible():
                boton.click(timeout=1000)
        except Exception:
            pass


def visitar(page, pagina: str) -> list[dict]:
    cargas = []

    def anotar(r):
        if "/api/graphql" in r.url:
            try:
                cargas.append(r.text())
            except Exception:
                pass

    pistas = []
    page.on("response", anotar)
    try:
        page.goto(pagina, wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(2500)
        cerrar_dialogo(page)
        for _ in range(4):
            page.mouse.wheel(0, 2500)
            page.wait_for_timeout(1300)
        html = page.content()
        if any(b in html.lower() for b in BLOQUEO):
            raise Bloqueado("Facebook indicó bloqueo temporal")
        if posts := leer_pagina(html, cargas):
            return posts
        pistas.append("pide iniciar sesión" if "/login" in page.url else
                      f"«{page.title()[:40]}», {len(html) // 1024} KB, {len(cargas)} cargas")
    except Bloqueado:
        raise
    except Exception as e:
        pistas.append(type(e).__name__)
    finally:
        page.remove_listener("response", anotar)

    try:
        page.goto("https://www.facebook.com/plugins/page.php?tabs=timeline&width=500&height=1500"
                  f"&locale=es_LA&href={quote(pagina, safe='')}", wait_until="domcontentloaded", timeout=35000)
        page.wait_for_timeout(2500)
        html = page.content()
        if posts := leer_plugin(html):
            return posts
        pistas.append(f"plugin {len(html) // 1024} KB")
    except Exception as e:
        pistas.append(f"plugin {type(e).__name__}")
    raise RuntimeError("sin publicaciones visibles: " + "; ".join(pistas))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="probar una sola página")
    args = ap.parse_args()

    unis = {u["sigla"]: u for u in modelo.leer(modelo.FUENTES, [])}
    paginas = {}
    if args.url:
        prueba = {"sigla": "PRUEBA", "nombre": "Prueba", "departamento": "", "tipo": ""}
        paginas[args.url] = prueba
    else:
        # Las anotadas a mano, las halladas hoy y las que ya se conocían (por si hoy la web está caída).
        for u in unis.values():
            paginas.update({f: u for f in u.get("facebook", [])})
        for f in modelo.leer(modelo.PARCIALES / "web.json", {}).get("facebook", []):
            paginas.setdefault(f["url"], unis[f["sigla"]])
        for s in modelo.leer(modelo.SALUD, []):
            if s["tipo"] == "facebook" and s["sigla"] in unis and not unis[s["sigla"]].get("facebook"):
                paginas.setdefault(s["fuente"], unis[s["sigla"]])
    unicas = {u.lower(): (u, uni) for u, uni in paginas.items()}
    lote = list(unicas.values())
    print(f"{len(lote)} páginas de Facebook")

    items, salud = {}, []
    if lote:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            navegador = p.chromium.launch()
            page = navegador.new_context(locale="es-419", viewport={"width": 1365, "height": 1600}).new_page()
            for n, (pagina, uni) in enumerate(lote):
                if n:
                    time.sleep(PAUSA)
                try:
                    posts = visitar(page, pagina)
                    nuevas = [c for c in (a_convocatoria(uni, pagina, x) for x in posts) if c]
                    items.update({c["id"]: c for c in nuevas})
                    salud.append(modelo.salud(uni, pagina, "facebook", True, len(nuevas)))
                    print(f"  {uni['sigla']:<10} {pagina}: {len(posts)} posts, {len(nuevas)} convocatorias", flush=True)
                except Bloqueado as e:
                    salud.append(modelo.salud(uni, pagina, "facebook", False, error=str(e)))
                    print("  Bloqueo temporal: se detiene la lectura.")
                    break
                except Exception as e:
                    salud.append(modelo.salud(uni, pagina, "facebook", False, error=str(e)[:160]))
                    print(f"  {uni['sigla']:<10} {pagina}: {str(e)[:160]}", flush=True)
                finally:
                    # Se guarda en cada paso: si el job se corta por tiempo, lo leído igual se publica.
                    if not args.url:
                        modelo.escribir(modelo.PARCIALES / "facebook.json",
                                        {"items": list(items.values()), "salud": salud})
            navegador.close()
    if args.url:
        print(json.dumps(list(items.values()), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
