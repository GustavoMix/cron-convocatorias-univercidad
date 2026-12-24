"""Reglas de texto: qué es una convocatoria, de qué tipo es y cuándo vence."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

BOLIVIA = timezone(timedelta(hours=-4))  # Bolivia no cambia de hora


def hoy() -> date:
    return datetime.now(BOLIVIA).date()


def ahora_iso() -> str:
    return datetime.now(BOLIVIA).isoformat(timespec="seconds")


def limpiar(texto: str | None) -> str:
    # NFKC pasa a letras normales los títulos escritos con 𝐥𝐞𝐭𝐫𝐚𝐬 𝐝𝐞 𝐚𝐝𝐨𝐫𝐧𝐨.
    t = unicodedata.normalize("NFKC", texto or "").replace("\u200b", "")
    return re.sub(r"\s+", " ", t).strip()


def norm(texto: str | None) -> str:
    """Minúsculas, sin tildes y con espacios simples."""
    t = unicodedata.normalize("NFKD", texto or "")
    return limpiar("".join(c for c in t if not unicodedata.combining(c)).lower())


def huella(*partes: str) -> str:
    return hashlib.sha1("|".join(partes).encode()).hexdigest()[:16]


# --- ¿Es una convocatoria? ---------------------------------------------------
SI = re.compile(
    r"\bconvocatorias?\b|\bconvoca(?:n|mos)?\b|\bpostulacion(?:es)?\b|\bpostula(?:te)?\b|"
    r"\bbecas?\b|\bbecari[oa]s?\b|\bconcurso de (?:meritos|examen|competencia)|"
    r"\bexamen(?:es)? de (?:ingreso|admision|suficiencia|competencia)|"
    r"\bprueba de (?:suficiencia|admision)|\bpre ?-?universitario\b|\bprefacultativo\b|"
    r"\badmision(?:es)?\b.{0,40}\b20\d\d|\bingreso directo\b|\badmision (?:directa|especial)|"
    r"\binscripciones? (?:abiertas?|desde|hasta|para|al?|del?)\b|"
    r"\bauxiliar(?:es|ias?)? de (?:docencia|laboratorio|investigacion)|\bayudantias?\b|"
    r"\brequerimiento de personal\b|\bvacancias?\b"
)
NO = re.compile(
    r"\bfutbol|\bfutsal|\bseleccion (?:nacional|boliviana|absoluta|sub)|\bconvocados?\b.{0,30}\bpartido|"
    r"\bconferencia de prensa\b|\blicitacion|\banpe\b|\badquisicion de\b|\bcontratacion de (?:obra|servicio|reforma)|"
    r"\b(?:re)?adecuacion\b|\bcotizacion(?:es)?\b|\bproveedor|\bestudio de mercado\b|\bfirma de convenio|\breconoce la\b|\bmarcha\b|\bparo\b|\bcabildo\b"
)
RESULTADO = re.compile(
    r"\bsin convocatorias\b|\btodas nuestras convocatorias\b|\borden de servicio\b|\bposesion de\b|\bninguna convocatoria\b|^expirad[oa]\b|\bbeneficiari[oa]s de\b|\bentrega de certificados\b|\btras destacar\b|"
    r"\b(?:resultados?|nomina|lista) (?:finales? )?(?:de|del|oficial)\b|\bfelicita(?:mos|ciones)?\b|"
    r"\bconvocatoria (?:desierta|cerrada|anulada)"
)


def es_portada(url: str) -> bool:
    """Un enlace a la página de inicio nunca es una convocatoria concreta."""
    return bool(re.fullmatch(r"https?://[^/]+(?:/(?:inicio|home|index\.\w+)?/?)?", url))


def descartada(texto: str) -> bool:
    n = norm(re.sub(r"[_\-+]+", " ", texto))
    return bool(NO.search(n) or RESULTADO.search(n))


def es_convocatoria(texto: str) -> bool:
    return bool(SI.search(norm(re.sub(r"[_\-+]+", " ", texto)))) and not descartada(texto)


# Una página fija que solo dice «Becas» informa, pero no convoca.
FIRME = re.compile(
    r"\bconvocatorias?\b|\bconvoca|\bconv\b|\bconcurso de\b|\bexamen(?:es)? de\b|\bprueba de suficiencia\b|"
    r"\binscripciones?\b|\bpostulaciones? (?:abiertas?|hasta|desde|para)|\bingreso directo\b|\b20[23]\d\b"
)
VACIAS = {"convocatoria", "convocatorias", "conv", "copy", "copia", "adenda", "publica", "interna", "externa",
          "final", "nro", "num", "numero", "gestion", "arte", "para", "documento", "comunicado"}


def es_firme(titulo: str) -> bool:
    return es_convocatoria(titulo) and bool(FIRME.search(norm(titulo)))


def es_vago(titulo: str) -> bool:
    """«convocatoria 65» o «convocatorias (1)» no dicen de qué se trata."""
    return not [p for p in re.findall(r"[a-z]{4,}", norm(titulo)) if p not in VACIAS]


def materia(texto: str) -> str | None:
    """En las convocatorias docentes el título suele traer un código; la materia está en el documento."""
    m = re.search(r"\bdocente (?:en|para|de) (?:la |las )?(?:asignatura|materia)s?(?: de)?:?\s+([^.,;:(|]{4,60})", texto, re.I)
    if not m:
        return None
    t = re.split(r"\b(?:gesti[oó]n|sede|paralelo|sigla|para|con)\b", limpiar(m[1]), flags=re.I)[0].strip(" -–")
    t = re.sub(r"\bl(l*)$", lambda x: "I" * len(x[0]), t)  # el OCR lee «II» como «ll»
    return (re.sub(r"\bI+$", lambda x: x[0].upper(), t.capitalize(), flags=re.I) if t.isupper() or t[:4].isupper() else t) if len(t) >= 4 else None


def titulo_desde(texto: str) -> str | None:
    """Saca del documento la frase que dice a qué se convoca."""
    m = re.search(r"\b(?:se\s+)?convoca(?:toria)?\b[^.;]{0,60}?\b(?:a|al|para|de)\s[^.;:]{20,140}", texto, re.I)
    if not m:
        return None
    t = limpiar(m[0])
    if len(t) > 130:
        t = t[:130].rsplit(" ", 1)[0] + "…"
    return t.capitalize() if t.isupper() else t[0].upper() + t[1:]


# El orden importa: gana la primera que coincide.
CATEGORIAS = (
    ("auxiliares", r"\bauxiliar(?:es|ias?)?\b|\bayudantias?\b"),
    ("elecciones", r"\beleccion(?:es)?\b|\bclaustro\b|\bfrente (?:universitario|estudiantil)"),
    ("docentes", r"\bdocentes?\b|\bdocencia\b|\bexamen de suficiencia\b|\bcatedratic|\bprofesor|\btiempo horario\b|\bdth\b"),
    ("becas", r"\bbecas?\b|\bbecari[oa]"),
    ("posgrado", r"\bpost?gra|\bmaestrias?\b|\bdiplomados?\b|\bdoctorado|\bespecialidad(?:es)?\b"),
    ("admision", r"\badmision|\bingreso\b|\bpre ?-?universitario|\bprefacultativo|\bp\.?s\.?a\b|\bvestibular\b|"
                 r"\bbachiller|\bsuficiencia academica|\binscripcion"),
    ("investigacion", r"\binvestigacion|\bproyectos concursables|\bferia cientifica|\barticulos cientificos"),
    ("personal", r"\badministrativ|\bconsultor|\bpersonal\b|\bcargo\b|\bvacancia|\bdirector"),
)


def categoria(titulo: str, detalle: str = "") -> str:
    for texto in (norm(titulo), norm(detalle)[:600]):
        for nombre, patron in CATEGORIAS:
            if re.search(patron, texto):
                return nombre
    return "otras"


# --- Fechas ------------------------------------------------------------------
MESES = {m: i for i, m in enumerate(
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(), 1)}
MESES["setiembre"] = 9
FECHA = re.compile(
    r"\b(?P<d>\d{1,2})\s*(?:de\s+)?(?P<mes>" + "|".join(MESES) + r")\b(?:\s*(?:del?|,)?\s*(?:ano\s+)?(?P<a>20\d\d))?"
    r"|\b(?P<d2>\d{1,2})[/.\-](?P<m2>\d{1,2})[/.\-](?P<a2>20\d\d|\d\d)\b"
)
CLAVE_FUERTE = re.compile(r"\bhasta\b|\blimite\b|\bcierre\b|\bplazo\b|\bvence|\bvencimiento\b|\bultimo dia\b")
CLAVE_DEBIL = re.compile(r"(?:\bal|\ba)\s+(?:\w+\s+)?$")
EXPLICITA = re.compile(r"\b(?:fecha|plazo) (?:limite|maxim[oa]|de cierre)(?: (?:de|para) (?:la |las )?(?:postulacion|inscripcion|recepcion|"
                       r"presentacion|entrega)(?:es)?)?[^.]{0,25}$")
# De qué se hablaba justo antes de la fecha: gana la última mención.
TEMA = re.compile(
    r"(?P<si>\binscripcion|\bpostulacion|\bpostular\b|\bregistro\b|\bconvocatoria abierta|"
    r"\b(?:recepcion|presentacion|entrega|presentar) (?:de )?(?:l[oa]s? |sus? )?(?:document|postulacion|carpeta|requisito|file|sobre|solicitud))|"
    r"(?P<no>\bclases\b|\bdesarrollo del\b|\bduracion\b|\bvigencia\b|\bresultados?\b|\bevaluacion|\brealizacion|\bfinalizacion|\binicio de|\bdesignacion|\bactividades academicas|"
    r"\bpublicacion|\bpublicar[ae]?n?\b|\bplataforma del curso\b|\bimpugnacion|\bmatricula|\bentrevista|\bexamen (?:escrito|presencial|oral)|\bcontrato|\banos al\b)"
)


def _fecha(m: re.Match, ref: date) -> date | None:
    try:
        if m["d2"]:
            a = int(m["a2"])
            return date(a if a > 99 else 2000 + a, int(m["m2"]), int(m["d2"]))
        d, mes = int(m["d"]), MESES[m["mes"]]
        if m["a"]:
            return date(int(m["a"]), mes, d)
        # Sin año: la primera ocurrencia que no quede muy atrás de la publicación.
        f = date(ref.year, mes, d)
        return date(ref.year + 1, mes, d) if f < ref - timedelta(days=45) else f
    except ValueError:
        return None


def _plano(texto: str) -> str:
    """Como norm(), pero conserva el largo para poder citar el texto original."""
    return "".join((unicodedata.normalize("NFKD", c)[0].lower() or c)[0] for c in texto)


def plazo(texto: str, publicada: date | None = None) -> tuple[date | None, str | None]:
    """(fecha de cierre, frase de donde sale). Solo cuentan las fechas anunciadas como cierre."""
    texto = limpiar(texto)
    n, ref = _plano(texto), publicada or hoy()
    niveles: tuple[list, ...] = ([], [], [], [])
    fin_previo = 0
    for m in FECHA.finditer(n):
        cerca, antes = n[max(fin_previo, m.start() - 70):m.start()], n[max(0, m.start() - 170):m.start()]
        fin_previo = m.end()
        f = _fecha(m, ref)
        if not f or not ref - timedelta(days=60) <= f <= ref + timedelta(days=400):
            continue
        sin_anio = not (m["a"] or m["a2"])
        if sin_anio and not -60 <= (f - ref).days <= 150:  # el año se supuso: solo vale si queda cerca
            continue
        fuerte, debil = CLAVE_FUERTE.search(cerca), CLAVE_DEBIL.search(cerca)
        tema = next((t.lastgroup for t in reversed(list(TEMA.finditer(antes)))), None)
        if EXPLICITA.search(cerca):
            nivel = 0
        elif (fuerte or debil) and tema == "si":
            nivel = 1
        elif (fuerte or debil) and tema is None:
            nivel = 2 if fuerte else 3
        else:
            continue
        niveles[nivel].append((f, m))
    for candidatas in niveles:
        if candidatas:
            # Con varias etapas gana la última: es peor dar por cerrada una que sigue abierta.
            # Salvo si dice «fecha límite»: ahí la primera es la propia y las demás, de otras listadas abajo.
            f, m = candidatas[0] if candidatas is niveles[0] else max(candidatas, key=lambda x: x[0])
            ini = max(0, m.start() - 110)
            ini = texto.find(" ", ini, m.start()) + 1 or m.start() if ini else 0
            return f, ("…" if ini else "") + texto[ini:m.end()].strip()
    return None, None


def fecha_limite(texto: str, publicada: date | None = None) -> date | None:
    return plazo(texto, publicada)[0]


def a_fecha(valor) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def fecha_en_url(url: str) -> date | None:
    """WordPress guarda los archivos en /AAAA/MM/."""
    m = re.search(r"/(20\d\d)/(0[1-9]|1[0-2])/", url)
    return date(int(m[1]), int(m[2]), 1) if m else None


def es_vieja(titulo: str, publicada: date | None, limite: date | None, max_dias: int = 150) -> bool:
    h = hoy()
    if limite and limite >= h:
        return False
    if publicada:
        return publicada < h - timedelta(days=max_dias)
    anios = [int(a) for a in re.findall(r"(?<!\d)(20[12]\d)(?!\d)", titulo)]
    return bool(anios) and max(anios) < h.year
