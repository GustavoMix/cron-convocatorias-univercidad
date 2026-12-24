"""Parte 1: sitios web oficiales, PDF y noticias. También descubre las páginas de Facebook.

    python -m convocatorias.web [--solo UMSA]
"""
from __future__ import annotations

import argparse
import re
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from email.utils import parsedate_to_datetime
from urllib.parse import unquote, urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

from . import documentos, modelo
from .texto import (a_fecha, es_convocatoria, es_firme, es_portada, es_vago, es_vieja, fecha_en_url, fecha_limite, limpiar, materia, norm,
                    titulo_desde)

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

MAX_BYTES = 12_000_000
MAX_PAGINAS = 10      # secciones por universidad
LECTURA = 5           # subirlo hace releer todo lo guardado con el lector mejorado
MAX_DETALLES = 90     # PDF/notas nuevas que se abren por corrida para hallar la fecha límite
PAUSA = 0.7
PLAZO = 600           # segundos por universidad

SECCION = re.compile(r"convocatoria|\bbecas?\b|admision|postula|concurso|preuniversitario|prefacultativo|"
                     r"comunicados?|avisos|noticias")
GENERICO = re.compile(r"^(?:ver|leer|descargar?|ingresar?|click|clic|aqui|mas|pdf|abrir|detalles?|informacion|"
                      r"continuar|saber|conoce|download|read|ir)\b")
MENU = re.compile(r"\b(?:nav|navbar|menu|submenu|breadcrumbs?|sidebar|footer|topbar)\b|menu-item|mega-?menu", re.I)
ARCHIVO = re.compile(r"\.(?:pdf|docx?|jpe?g|png|webp)(?:$|[/?])", re.I)
IGNORAR = re.compile(r"\.(?:zip|rar|xlsx?|pptx?|mp4|mp3|css|js)(?:$|\?)|/wp-login|/login", re.I)
FB_NO = {"sharer", "sharer.php", "share", "share.php", "dialog", "plugins", "tr", "login", "watch", "events",
         "hashtag", "photo", "photo.php", "story.php", "permalink.php", "reel", "policies", "help", "groups", "l.php"}


class Web:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": "ConvocatoriasBot/1.0 (lector de convocatorias publicas)",
                               "Accept-Language": "es-BO,es;q=0.9"})
        self.ultima = 0.0

    def get(self, url: str, **kw) -> requests.Response:
        time.sleep(max(0.0, self.ultima + PAUSA - time.monotonic()))
        try:
            with self.s.get(url, timeout=(12, 25), stream=True, **kw) as r:
                r.raise_for_status()
                cuerpo = bytearray()
                for trozo in r.iter_content(65536):
                    cuerpo += trozo
                    if len(cuerpo) > MAX_BYTES:
                        raise ValueError("archivo demasiado grande")
                r._content = bytes(cuerpo)
                return r
        finally:
            self.ultima = time.monotonic()


def error_corto(e: Exception) -> str:
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"HTTP {e.response.status_code}"
    return f"{type(e).__name__}: {e}"[:160]


def texto_html(html: str) -> str:
    return limpiar(BeautifulSoup(html or "", "html.parser").get_text(" "))


def es_del_sitio(url: str, dominios: list[str]) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in dominios)


def paginas_facebook(sopa: BeautifulSoup) -> list[str]:
    halladas = []
    for a in sopa.select('a[href*="facebook.com"], a[href*="fb.com"]'):
        u = urlparse(a["href"].strip())
        host = (u.hostname or "").lower()
        if not (host in ("facebook.com", "fb.com") or host.endswith((".facebook.com", ".fb.com"))):
            continue
        partes = [p for p in u.path.split("/") if p]
        m = re.search(r"(?:^|&)id=(\d+)", u.query)
        if partes and partes[0] == "profile.php" and m:
            ident = m[1]
        elif len(partes) >= 3 and partes[0] in ("people", "pages"):
            ident = partes[2]
        elif partes and partes[0].lower() not in FB_NO:
            # /p/Nombre-1000... es el formato nuevo de página sin alias
            ident = partes[1].rsplit("-", 1)[-1] if partes[0] == "p" and len(partes) > 1 else partes[0]
        else:
            continue
        # Las plantillas web dejan enlaces de muestra como facebook.com/wordpress.
        if re.fullmatch(r"[\w.\-]{4,}", ident) and ident.lower() not in ("wordpress", "facebook", "joomla"):
            halladas.append(f"https://www.facebook.com/{ident}")
    return list(dict.fromkeys(halladas))


def en_menu(a) -> bool:
    for p in a.parents:
        if p.name in ("nav", "footer"):
            return True
        if p.name in ("body", "html"):
            return False
        if MENU.search(" ".join(p.get("class") or [])):
            return True
    return False


def titulo_enlace(a, url: str) -> str:
    """Texto del enlace; si solo dice «Descargar», usa el bloque que lo rodea o el nombre del archivo."""
    t = limpiar(a.get_text(" ")) or limpiar(a.get("title"))
    if len(t) >= 12 and not GENERICO.match(norm(t)):
        return t
    for padre in list(a.parents)[:4]:
        # Un bloque con muchos enlaces es un menú o un listado: su texto no describe a este.
        if len(padre.find_all("a", limit=4)) > 3:
            break
        cabeza = padre.find(["h1", "h2", "h3", "h4", "h5"])
        bloque = limpiar(cabeza.get_text(" ") if cabeza else padre.get_text(" "))
        if 12 <= len(bloque) <= 220 and not GENERICO.match(norm(bloque)):
            return bloque
    nombres = [p for p in urlparse(url).path.split("/") if re.search(r"\.\w{3,4}$", p)]
    if nombres:
        return limpiar(re.sub(r"[_\-+]+", " ", unquote(nombres[-1]).rsplit(".", 1)[0]))
    return t


def leer_html(uni: dict, html: str, base: str) -> tuple[list[dict], list[str], list[str]]:
    """Devuelve (convocatorias, secciones por visitar, páginas de Facebook)."""
    sopa = BeautifulSoup(html, "html.parser")
    items, secciones = [], []
    for a in sopa.select("a[href]"):
        href = a["href"].strip()
        if href.startswith(("#", "javascript:", "mailto:", "tel:", "whatsapp:")):
            continue
        url = urldefrag(urljoin(base, href))[0]
        if not url.startswith("http") or IGNORAR.search(url) or not es_del_sitio(url, uni["dominios"]):
            continue
        titulo = titulo_enlace(a, url)
        corto = len(titulo.split()) <= 3 and not re.search(r"\d", titulo)
        es_archivo = bool(ARCHIVO.search(url))
        if not es_archivo and corto and SECCION.search(norm(f"{titulo} {urlparse(url).path}")):
            secciones.append(url)
        elif not corto and es_firme(titulo) and not en_menu(a) and not es_portada(url):
            titulo = re.sub(r"^vigente\s+", "", titulo, flags=re.I)
            items.append(modelo.crear(uni, titulo=titulo, url=url, origen="web",
                                      fuente=urlparse(base).hostname, publicada=fecha_en_url(url)))
    return items, list(dict.fromkeys(secciones)), paginas_facebook(sopa)


def leer_wordpress(web: Web, uni: dict, raiz: str) -> list[dict]:
    """La API pública de WordPress da título, texto y fecha exacta."""
    items = []
    for tipo in ("posts", "media"):
        r = web.get(f"{raiz}/wp-json/wp/v2/{tipo}",
                    params={"search": "convocatoria", "per_page": 30, "orderby": "date"})
        for p in r.json():
            titulo = texto_html(p["title"]["rendered"])
            if tipo == "media":
                titulo = re.sub(r"[_\-]+", " ", titulo)
            texto = texto_html((p.get("content") or {}).get("rendered", ""))
            if es_convocatoria(titulo) or (tipo == "posts" and es_convocatoria(texto[:300])):
                items.append(modelo.crear(
                    uni, titulo=titulo, url=p.get("source_url") or p["link"], origen="web",
                    fuente=urlparse(raiz).hostname, texto=texto, publicada=a_fecha(p.get("date"))))
    return items


def adjuntos(sopa: BeautifulSoup, base: str) -> list[str]:
    """PDF y afiches puestos dentro de la nota; muchas páginas no traen más que eso."""
    pdfs, fotos = [], []
    for x in sopa.select("a[href], iframe[src], embed[src], object[data], img[src]"):
        dir_ = x.get("href") or x.get("data-src") or x.get("data-lazy-src") or x.get("src") or x.get("data") or ""
        # Los visores llevan el PDF adentro: viewer.html?file=https://…/x.pdf
        m = re.search(r"[?&](?:file|url|src)=([^&]+\.pdf)", dir_, re.I)
        url = urljoin(base, unquote(m[1]) if m else dir_)
        if not url.startswith("http"):
            continue
        ruta = urlparse(url).path.lower()
        if ".pdf" in ruta:
            pdfs.append(url)
        elif re.search(r"\.(?:png|jpe?g|webp)$", ruta) and not re.search(r"logo|icon|banner|avatar|escudo", ruta):
            fotos.append(url)
    return list(dict.fromkeys(pdfs))[:1] + list(dict.fromkeys(fotos))[:1]


def cuerpo_de(sopa: BeautifulSoup):
    for x in sopa.select("script, style, noscript, nav, header, footer, aside, form"):
        x.decompose()
    return (sopa.find("article") or sopa.find("main")
            or sopa.select_one(".entry-content, .post-content, .elementor-location-single, #content, .content")
            or sopa.body)


def original(url: str) -> str:
    """WordPress inserta copias reducidas (afiche-724x1024.png); la original se lee mejor."""
    return re.sub(r"-\d{2,4}x\d{2,4}(?=\.\w{3,4}$)", "", url)


def leer_detalle(web: Web, item: dict) -> tuple[str, str | None]:
    """Devuelve (texto, afiche)."""
    r = web.get(item["url"])
    texto = documentos.texto_de(r.content, r.headers.get("content-type", ""))
    if texto is not None:
        return texto, None
    if "html" not in r.headers.get("content-type", ""):
        return "", None
    cuerpo = cuerpo_de(BeautifulSoup(r.content, "html.parser"))
    if cuerpo is None:
        return "", None
    texto, afiche = limpiar(cuerpo.get_text(" ")), None
    # Sin <article> el texto puede ser una portada entera: no sirve para fechas ni resumen.
    if cuerpo.name == "body" and len(texto) > 4000:
        texto = ""
    if fecha_limite(texto, a_fecha(item["publicada"])) is None:
        for url in adjuntos(cuerpo, r.url):
            try:
                try:
                    a = web.get(original(url))
                except requests.HTTPError:
                    a = web.get(url)
                extra = documentos.texto_de(a.content, a.headers.get("content-type", "")) or ""
            except Exception:
                continue
            if len(extra) > 60:
                texto = f"{texto} {extra}"
                if ".pdf" not in url.lower():
                    afiche = a.url
    return texto, afiche


def leer_noticias(web: Web, uni: dict) -> list[dict]:
    alias = uni.get("alias") or [uni["nombre"], uni["sigla"]]
    consulta = "(" + " OR ".join(f'"{a}"' for a in alias) + ") (convocatoria OR becas OR admisión OR inscripciones)"
    r = web.get("https://news.google.com/rss/search",
                params={"q": f"{consulta} Bolivia when:45d", "hl": "es-419", "gl": "BO", "ceid": "BO:es-419"})
    return noticias_rss(uni, r.content, alias)


def noticias_rss(uni: dict, xml: bytes, alias: list[str]) -> list[dict]:
    import xml.etree.ElementTree as ET
    items = []
    for it in ET.fromstring(xml).iter("item"):
        medio = it.findtext("source") or "Noticias"
        titulo = (it.findtext("title") or "").removesuffix(f" - {medio}")
        n = norm(titulo)
        if not es_convocatoria(titulo) or not any(re.search(rf"\b{re.escape(norm(a))}\b", n) for a in alias):
            continue
        try:
            publicada = parsedate_to_datetime(it.findtext("pubDate")).date()
        except (TypeError, ValueError):
            publicada = None
        items.append(modelo.crear(uni, titulo=titulo, url=it.findtext("link"), origen="noticias",
                                  fuente=medio, publicada=publicada, clave=f"{medio}|{n}"))
    return items


def revisar(uni: dict, conocidas: dict[str, dict]) -> dict:
    web, inicio = Web(), time.monotonic()
    hallados: dict[str, dict] = {}
    salud, facebook = [], list(uni.get("facebook", []))

    def agregar(items: list[dict]) -> int:
        utiles = [i for i in items if not es_vieja(f"{i['titulo']} {i['url']}", a_fecha(i["publicada"]),
                                                   a_fecha(i["fecha_limite"]))]
        for i in utiles:
            hallados.setdefault(i["id"], i)
        return len(utiles)

    cola, vistas, semillas, reintento = list(uni["web"]), set(), set(uni["web"]), set()
    while cola and len(vistas) < MAX_PAGINAS + len(semillas) and time.monotonic() - inicio < PLAZO:
        url = cola.pop(0)
        if url.rstrip("/") in vistas:
            continue
        vistas.add(url.rstrip("/"))
        try:
            try:
                r = web.get(url)
            except requests.ConnectionError:  # varios sitios .bo tienen el HTTPS mal configurado
                if url not in semillas:
                    raise
                r = web.get(url.replace("https://", "http://", 1))
            if "html" not in r.headers.get("content-type", "html"):
                continue
            items, secciones, fb = leer_html(uni, r.content, r.url)
            n = agregar(items)
            facebook += [] if uni.get("facebook") else fb
            cola += secciones
            if b"/wp-content/" in r.content and url in semillas:
                partes = urlparse(r.url)
                # Los multisitio (ucb.edu.bo/sucre) tienen su API bajo la misma ruta.
                for raiz in dict.fromkeys((r.url.split("?")[0].rstrip("/"), f"{partes.scheme}://{partes.netloc}")):
                    try:
                        n += agregar(leer_wordpress(web, uni, raiz))
                        break
                    except (requests.RequestException, ValueError, KeyError, TypeError):
                        continue
            if url in semillas:
                salud.append(modelo.salud(uni, url, "web", True, n))
        except (requests.RequestException, ValueError) as e:
            codigo = e.response.status_code if isinstance(e, requests.HTTPError) else 500
            if url in semillas and url not in reintento and codigo >= 500:
                # Muchos sitios .bo se caen por ratos: segunda oportunidad al final.
                reintento.add(url)
                vistas.discard(url.rstrip("/"))
                cola.append(url)
            elif url in semillas:
                salud.append(modelo.salud(uni, url, "web", False, error=error_corto(e)))

    try:
        n = agregar(leer_noticias(web, uni))
        salud.append(modelo.salud(uni, "Google Noticias", "noticias", True, n))
    except Exception as e:  # un RSS roto no debe tumbar a la universidad
        salud.append(modelo.salud(uni, "Google Noticias", "noticias", False, error=error_corto(e)))

    abiertos = 0
    for i in list(hallados.values()):
        if i["origen"] != "web" or (i["fecha_limite"] and not es_vago(i["titulo"])):
            continue
        if conocidas.get(i["id"], {}).get("detalle_leido") == LECTURA:
            i["detalle_leido"] = LECTURA
            i["titulo"] = conocidas[i["id"]]["titulo"]
            continue
        if abiertos >= MAX_DETALLES or time.monotonic() - inicio > PLAZO:
            break
        abiertos += 1
        try:
            texto, afiche = leer_detalle(web, i)
        except Exception:  # PDF dañado, enlace caído...: queda sin fecha límite
            texto, afiche = "", None
        titulo = es_vago(i["titulo"]) and titulo_desde(texto) or i["titulo"]
        if (m := materia(texto)) and norm(m) not in norm(titulo):
            titulo = f"{m}: {titulo}"
        nuevo = modelo.crear(uni, titulo=titulo, url=i["url"], origen="web", fuente=i["fuente"],
                             texto=texto or i["resumen"], publicada=a_fecha(i["publicada"]),
                             imagen=afiche)
        hallados[i["id"]] = {**nuevo, "detalle_leido": LECTURA}

    # El afiche suelto y la nota que lo contiene son la misma convocatoria, y una sección no es ninguna.
    dentro = {i["imagen"] for i in hallados.values() if i["imagen"] and i["imagen"] != i["url"]}
    hallados = {k: i for k, i in hallados.items() if i["url"] not in dentro and i["url"].rstrip("/") not in vistas}
    # «Convocatoria 64» sin nada legible adentro no le sirve a nadie.
    hallados = {k: i for k, i in hallados.items()
                if not es_vago(i["titulo"]) or len(i["resumen"] or "") > 60 or i.get("detalle_leido") and
                len(conocidas.get(k, {}).get("resumen") or "") > 60}
    print(f"{uni['sigla']:<10} {len(hallados):>3} convocatorias, {len(vistas)} páginas, "
          f"{len(set(facebook))} Facebook", flush=True)
    # Más de 4 suelen ser enlaces a facultades o terceros: las primeras son las institucionales.
    return {"items": list(hallados.values()), "salud": salud,
            "facebook": [{"sigla": uni["sigla"], "url": u} for u in list(dict.fromkeys(facebook))[:4]]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--solo", help="sigla de una universidad")
    args = ap.parse_args()
    unis = [u for u in modelo.leer(modelo.FUENTES, []) if not args.solo or u["sigla"] == args.solo.upper()]
    conocidas = {c["id"]: c for c in modelo.leer(modelo.SALIDA, {}).get("convocatorias", [])}
    # En paralelo entre universidades, pero de a una petición por sitio.
    with ThreadPoolExecutor(8) as ex:
        partes = list(ex.map(lambda u: revisar(u, conocidas), unis))
    modelo.escribir(modelo.PARCIALES / "web.json",
                    {k: [x for p in partes for x in p[k]] for k in ("items", "salud", "facebook")})


if __name__ == "__main__":
    main()
