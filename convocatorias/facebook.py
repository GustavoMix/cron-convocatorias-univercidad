"""Parte 2: publicaciones públicas de las páginas de Facebook de las universidades.

    python -m convocatorias.facebook
    python -m convocatorias.facebook --url https://www.facebook.com/PAGINA

Mismo criterio que cron-canales-facebook: sin login, sin camuflar el navegador y
sin rotar IP. Cuando Facebook empieza a pedir sesión se termina la corrida, y la
siguiente sigue con las páginas que llevan más tiempo sin revisarse.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

from bs4 import BeautifulSoup, NavigableString

from . import documentos, modelo
from .texto import BOLIVIA, es_convocatoria, es_vieja, hoy, limpiar, norm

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


def leer_pagina(html: str) -> list[dict]:
    """Página normal: los posts vienen como JSON dentro del HTML."""
    posts = {}
    for s in BeautifulSoup(html, "html.parser").select('script[type="application/json"]'):
        t = s.string or ""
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


CUANDO = re.compile(
    r"^(?:(?P<n>\d+)\s*(?P<u>min|m|h|d|sem|w)|(?P<d>\d{1,2}) (?:de )?(?P<mes>[a-z]{3})[a-z]*\.?(?: (?:de )?(?P<a>20\d\d))?"
    r"|(?P<mes2>[a-z]{3})[a-z]* (?P<d2>\d{1,2})(?:, (?P<a2>20\d\d))?|(?P<ayer>ayer|yesterday)\b.*)$")
MES = {m: i // 2 + 1 for i, m in enumerate(
    "ene jan feb feb mar mar abr apr may may jun jun jul jul ago aug sep sep oct oct nov nov dic dec".split())}


def cuando(texto: str) -> date | None:
    """«13h», «2d», «16 dic» o «Dec 16» a fecha."""
    m = CUANDO.match(norm(texto))
    if not m:
        return None
    if m["ayer"]:
        return hoy() - timedelta(days=1)
    if m["n"]:
        dias = {"d": 1, "sem": 7, "w": 7}.get(m["u"], 0) * int(m["n"])
        horas = int(m["n"]) if m["u"] == "h" else 0
        return (datetime.now(BOLIVIA) - timedelta(days=dias, hours=horas)).date()
    mes, d, a = MES.get(m["mes"] or m["mes2"]), int(m["d"] or m["d2"]), m["a"] or m["a2"]
    try:
        f = date(int(a) if a else hoy().year, mes, d)
        return f.replace(year=f.year - 1) if not a and f > hoy() else f
    except (TypeError, ValueError):
        return None


def leer_plugin(html: str) -> list[dict]:
    """Page Plugin: el recuadro oficial de Facebook para incrustar páginas en webs.

    No trae marcas estables, pero cada post empieza igual: nombre de la página y luego hace cuánto salió.
    """
    sopa = BeautifulSoup(html, "html.parser")
    for x in sopa(["script", "style", "noscript", "title"]):
        x.decompose()
    trozos = []  # (texto, imagen) en el orden en que se ven
    for x in (sopa.body or sopa).descendants:
        if isinstance(x, NavigableString):
            if t := limpiar(x):
                trozos.append((t, None))
        elif x.name == "img":
            trozos.append((x.get("alt") or "", x.get("src") or ""))
    textos = [t for t, img in trozos if img is None]
    if not textos:
        return []
    nombre = textos[0]
    inicios = []
    for i, (t, img) in enumerate(trozos):
        if img is None and t == nombre:
            sigue = next(((j, u) for j, (u, im) in enumerate(trozos[i + 1:i + 6], i + 1) if im is None), None)
            if sigue and cuando(sigue[1]):
                inicios.append((sigue[0], cuando(sigue[1])))
    posts = []
    for k, (ini, fecha) in enumerate(inicios):
        cuerpo = trozos[ini + 1:inicios[k + 1][0] if k + 1 < len(inicios) else None]
        # Lo suelto con solo cifras son reacciones y la duración de los videos.
        texto = " ".join(t for t, img in cuerpo if img is None and re.search(r"[^\W\d]{2}", t) and t != nombre)
        fotos = [(alt, src) for alt, src in cuerpo if src is not None]
        imagen = next((src for alt, src in fotos if "scontent" in src and "emoji" not in src), None)
        if p := _post(texto, [alt for alt, _ in fotos], None, None, imagen):
            posts.append({**p, "publicada": fecha})
    return posts


def a_convocatoria(uni: dict, pagina: str, p: dict) -> dict | None:
    todo = f"{p['texto']} {p['ocr']}".strip()
    if not es_convocatoria(todo[:1200]):
        return None
    lineas = [x for x in map(limpiar, re.split(r"\n|(?<=[.!?]) ", p["texto"])) if len(re.findall(r"\w", x)) >= 10]
    # La línea que nombra la convocatoria es mejor título que un saludo.
    titulo = next((x for x in lineas if es_convocatoria(x)), None) or (lineas[0] if lineas else p["ocr"])
    # Facebook cambia el enlace pfbid en cada visita, así que la identidad sale del texto.
    item = modelo.crear(uni, titulo=titulo.replace("#", "")[:160], url=(p["url"] or pagina), origen="facebook", fuente=pagina,
                        texto=todo, publicada=p["publicada"], imagen=p["imagen"],
                        clave=f"{pagina.lower()}|{norm(todo)[:200]}")
    limite = datetime.fromisoformat(item["fecha_limite"]).date() if item["fecha_limite"] else None
    return None if es_vieja(titulo, p["publicada"], limite) else item


def leer_afiche(page, p: dict) -> None:
    """Facebook no siempre transcribe la imagen; si el texto no alcanza, se lee aquí."""
    if not p["imagen"] or p["ocr"] or (len(p["texto"]) > 250 and not es_convocatoria(p["texto"][:1200])):
        return
    try:
        r = page.request.get(p["imagen"], timeout=20000)
        p["ocr"] = documentos.texto_de(r.body(), r.headers.get("content-type", "")) or ""
    except Exception:
        pass


class Bloqueado(Exception):
    pass


class PideSesion(Exception):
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


def abrir(page, url: str) -> str:
    page.goto(url, wait_until="domcontentloaded", timeout=35000)
    page.wait_for_timeout(3500)
    if "/login" in page.url:
        raise PideSesion("Facebook pide iniciar sesión")
    html = page.content()
    if any(b in html.lower() for b in BLOQUEO):
        raise Bloqueado("Facebook indicó bloqueo temporal")
    return html


def recuadro(pagina: str) -> str:
    """Page Plugin: la vista que Facebook ofrece para mostrar una página en otros sitios, sin cuenta."""
    return ("https://www.facebook.com/plugins/page.php?tabs=timeline&width=500&height=1500"
            f"&locale=es_LA&href={quote(pagina, safe='')}")


def visitar(page, pagina: str) -> list[dict]:
    """El recuadro oficial trae varios posts; la página normal, sin sesión, solo el último."""
    posts = leer_plugin(abrir(page, recuadro(pagina)))
    if not posts:
        abrir(page, pagina)
        cerrar_dialogo(page)
        page.wait_for_timeout(1000)
        posts = leer_pagina(page.content())
    if not posts:
        raise RuntimeError(f"sin publicaciones visibles en «{page.title()[:50]}»")
    return posts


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
    revisadas = {s["fuente"].lower(): s["revisado_en"] for s in modelo.leer(modelo.SALUD, []) if s["tipo"] == "facebook"}
    lote = [unicas[k] for k in sorted(unicas, key=lambda k: revisadas.get(k, ""))]
    print(f"{len(lote)} páginas de Facebook")

    items, salud, muros = {}, [], 0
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
                    muros = 0
                    for x in posts:
                        leer_afiche(page, x)
                    nuevas = [c for c in (a_convocatoria(uni, pagina, x) for x in posts) if c]
                    items.update({c["id"]: c for c in nuevas})
                    salud.append(modelo.salud(uni, pagina, "facebook", True, len(nuevas)))
                    print(f"  {uni['sigla']:<10} {pagina}: {len(posts)} posts, {len(nuevas)} convocatorias", flush=True)
                except Bloqueado as e:
                    salud.append(modelo.salud(uni, pagina, "facebook", False, error=str(e)))
                    print("  Bloqueo temporal: se detiene la lectura.")
                    break
                except PideSesion as e:
                    salud.append(modelo.salud(uni, pagina, "facebook", False, error=str(e)))
                    print(f"  {uni['sigla']:<10} {pagina}: {e}", flush=True)
                    muros += 1
                    if muros == 4:
                        print(f"  Quedan {len(lote) - n - 1} páginas para la próxima corrida.")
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
