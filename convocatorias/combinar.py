"""Parte 3: une los parciales con el historial y publica los archivos finales.

    python -m convocatorias.combinar
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from datetime import datetime, timedelta

from . import modelo
from .texto import a_fecha, ahora_iso, descartada, es_portada, es_vago, hoy

DIAS_HISTORIAL = 120
PRIORIDAD = {"web": 0, "facebook": 1, "noticias": 2}


def unir(previas: list[dict], nuevas: list[dict], ahora: str) -> list[dict]:
    # Al mejorar los filtros, lo que ya no pasa también sale del historial.
    todas = {c["id"]: dict(c) for c in previas if not (
        descartada(c["titulo"]) or es_portada(c["url"]) or es_vago(c["titulo"]) and len(c["resumen"] or "") <= 60)}
    for c in todas.values():
        if not c.get("plazo_texto"):  # fecha del primer lector, que confundía las etapas
            c["fecha_limite"] = c["plazo_texto"] = None
    for c in nuevas:
        vieja = todas.get(c["id"], {})
        fila = {**vieja, **c, "primera_vez": vieja.get("primera_vez", ahora), "ultima_vez": ahora}
        # Una relectura sin fecha ni texto no borra lo que ya se sabía.
        # Pero si el documento se releyó con un lector mejor, manda lo nuevo.
        if vieja.get("detalle_leido") == c.get("detalle_leido"):
            if not c["fecha_limite"]:
                fila["fecha_limite"], fila["plazo_texto"] = vieja.get("fecha_limite"), vieja.get("plazo_texto")
            for k in ("publicada", "resumen", "imagen"):
                fila[k] = c.get(k) or vieja.get(k)
        todas[c["id"]] = fila

    dentro = {c["imagen"] for c in todas.values() if c["imagen"] and c["imagen"] != c["url"]}
    todas = {k: c for k, c in todas.items() if c["url"] not in dentro}

    # La misma convocatoria en web, Facebook y noticias queda una sola vez.
    unicas, por_titulo = [], {}
    for c in sorted(todas.values(), key=lambda c: (PRIORIDAD[c["origen"]], c["primera_vez"], c["id"])):
        clave = modelo.clave_titulo(c)
        otra = por_titulo.get(clave) if clave else None
        if otra is None:
            c.setdefault("tambien_en", [])
            unicas.append(c)
            if clave:
                por_titulo[clave] = c
            continue
        otra["primera_vez"] = min(otra["primera_vez"], c["primera_vez"])
        otra["ultima_vez"] = max(otra["ultima_vez"], c["ultima_vez"])
        if not otra["fecha_limite"]:
            otra["fecha_limite"], otra["plazo_texto"] = c["fecha_limite"], c.get("plazo_texto")
        otra["imagen"] = otra["imagen"] or c["imagen"]
        # El código pfbid de Facebook cambia en cada visita: se compara lo que va antes.
        vistos = {u.split("pfbid")[0] for u in (otra["url"], *otra["tambien_en"])}
        if c["url"].split("pfbid")[0] not in vistos and len(otra["tambien_en"]) < 5:
            otra["tambien_en"].append(c["url"])

    h, momento, final = hoy(), datetime.fromisoformat(ahora), []
    for c in unicas:
        limite = a_fecha(c["fecha_limite"])
        c["estado"] = "sin_fecha" if not limite else "abierta" if limite >= h else "cerrada"
        c["dias_restantes"] = (limite - h).days if limite and limite >= h else None
        c["nueva"] = momento - datetime.fromisoformat(c["primera_vez"]) < timedelta(hours=24)
        if limite and limite >= h or a_fecha(c["ultima_vez"]) >= h - timedelta(days=DIAS_HISTORIAL):
            final.append(c)
    orden = {"abierta": 0, "sin_fecha": 1, "cerrada": 2}
    final.sort(key=lambda c: c["publicada"] or c["primera_vez"][:10], reverse=True)
    final.sort(key=lambda c: (orden[c["estado"]], c["fecha_limite"] or "" if c["estado"] == "abierta" else ""))
    return final


def unir_salud(previa: list[dict], nueva: list[dict]) -> list[dict]:
    antes = {(s["tipo"], s["fuente"], s["sigla"]): s for s in previa}
    for s in nueva:
        k = (s["tipo"], s["fuente"], s["sigla"])
        v = antes.get(k, {})
        antes[k] = {**s, "fallas_seguidas": 0 if s["ok"] else v.get("fallas_seguidas", 0) + 1,
                    "ultima_vez_ok": s["revisado_en"] if s["ok"] else v.get("ultima_vez_ok")}
    # Una página que lleva 60 corridas (20 días) sin responder deja de visitarse por memoria.
    return [antes[k] for k in sorted(antes) if antes[k].get("fallas_seguidas", 0) < 60]


def md(texto: str) -> str:
    return re.sub(r"([\\|\[\]<>*_`@#])", r"\\\1", texto)


def resumen(datos: dict, salud: list[dict]) -> str:
    lineas = ["# Convocatorias universitarias de Bolivia", "",
              f"Actualizado: **{datos['actualizado'][:16].replace('T', ' ')}** (hora de Bolivia) · "
              f"{datos['total']} en total · {datos['por_estado'].get('abierta', 0)} abiertas con fecha · "
              f"{datos['nuevas']} nuevas en 24 h", "",
              "> La fecha límite se detecta automáticamente. Confírmala siempre en el enlace original.", ""]
    for estado, nombre in (("abierta", "Abiertas con fecha límite"), ("sin_fecha", "Sin fecha límite detectada")):
        filas = [c for c in datos["convocatorias"] if c["estado"] == estado][:100]
        if not filas:
            continue
        lineas += [f"## {nombre}", "", "| Universidad | Convocatoria | Tipo | Cierra | Origen |", "|---|---|---|---|---|"]
        for c in filas:
            url = c["url"].replace(" ", "%20").replace("(", "%28").replace(")", "%29").replace("|", "%7C")
            lineas.append(f"| {c['sigla']} | {'🆕 ' if c['nueva'] else ''}[{md(c['titulo'][:130])}]({url}) | "
                          f"{c['categoria']} | {c['fecha_limite'] or '—'} | {c['origen']} |")
        lineas.append("")
    malas = [s for s in salud if not s["ok"]]
    if malas:
        lineas += [f"<details><summary>Fuentes que no respondieron ({len(malas)} de {len(salud)})</summary>", ""]
        lineas += [f"- {s['sigla']} · {s['fuente']} · {md(s['error'] or '')} ({s['fallas_seguidas']} seguidas)" for s in malas]
        lineas += ["", "</details>", ""]
    return "\n".join(lineas)


def main() -> int:
    partes = [modelo.leer(p, {}) for p in sorted(modelo.PARCIALES.glob("*.json"))]
    nuevas = [i for p in partes for i in p.get("items", [])]
    revisadas = [s for p in partes for s in p.get("salud", [])]
    ahora = ahora_iso()
    filas = unir(modelo.leer(modelo.SALIDA, {}).get("convocatorias", []), nuevas, ahora)
    datos = {"version": 1, "actualizado": ahora, "total": len(filas), "nuevas": sum(c["nueva"] for c in filas),
             "por_estado": dict(Counter(c["estado"] for c in filas)),
             "por_categoria": dict(Counter(c["categoria"] for c in filas)),
             "por_universidad": dict(Counter(c["sigla"] for c in filas)), "convocatorias": filas}
    salud = unir_salud(modelo.leer(modelo.SALUD, []), revisadas)
    # Las páginas reemplazadas en fuentes.json ya no se vigilan.
    anotadas = {u["sigla"]: [f.lower() for f in u.get("facebook", [])] for u in modelo.leer(modelo.FUENTES, [])}
    salud = [s for s in salud if s["tipo"] != "facebook" or not anotadas.get(s["sigla"])
             or s["fuente"].lower() in anotadas[s["sigla"]]]
    modelo.escribir(modelo.SALIDA, datos)
    modelo.escribir(modelo.SALUD, salud)
    modelo.RESUMEN.write_text(resumen(datos, salud), encoding="utf-8")
    bien = sum(s["ok"] for s in revisadas)
    print(f"{len(filas)} convocatorias, {datos['nuevas']} nuevas. Fuentes: {bien} de {len(revisadas)} respondieron.")
    return 0


def verificar() -> int:
    """Marca la corrida en rojo si una parte entera no respondió (después de publicar)."""
    codigo = 0
    for parte in ("web", "facebook"):
        salud = modelo.leer(modelo.PARCIALES / f"{parte}.json", {}).get("salud", [])
        if not any(s["ok"] for s in salud):
            print(f"::error::Ninguna fuente de {parte} respondió en esta corrida")
            codigo = 1
    return codigo


if __name__ == "__main__":
    sys.exit(verificar() if "--verificar" in sys.argv else main())
