import io
import json
import shutil
import unittest
import zipfile
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup

from convocatorias import combinar, documentos, facebook, modelo, turno, web
from convocatorias.texto import (BOLIVIA, categoria, es_convocatoria, es_firme, es_vago, es_vieja, fecha_limite, hoy, materia, plazo, titulo_desde)

UNI = {"sigla": "UX", "nombre": "Universidad X", "departamento": "La Paz", "tipo": "publica",
       "dominios": ["ux.edu.bo"], "web": []}


class Texto(unittest.TestCase):
    def test_filtro(self):
        for t in ("Convocatoria docente 2026", "convocatoria_de_personal_docente", "Se convoca a concurso de méritos",
                  "Beca alimentación gestión 2027", "Prueba de Suficiencia Académica", "PRE-UNIVERSITARIO 2027"):
            self.assertTrue(es_convocatoria(t), t)
        for t in ("Convocatoria a la selección boliviana de fútbol", "Resultados de la convocatoria docente",
                  "Convocatoria ANPE adquisición de equipos", "Sin convocatorias por el momento", "Feliz Navidad"):
            self.assertFalse(es_convocatoria(t), t)

    def test_categoria(self):
        self.assertEqual(categoria("Convocatoria auxiliares de docencia"), "auxiliares")
        self.assertEqual(categoria("Convocatoria docente tiempo horario"), "docentes")
        self.assertEqual(categoria("Beca comedor"), "becas")
        self.assertEqual(categoria("Convocatoria 5/2026", "examen de ingreso"), "admision")

    def test_fecha_limite(self):
        ref = date(2026, 12, 20)
        casos = {
            "Recepción hasta el viernes 15 de enero de 2027": date(2027, 1, 15),
            "Inscripciones del 5 al 20 de enero": date(2027, 1, 20),
            "Fecha límite: 08/01/2027": date(2027, 1, 8),
            "Publicado el 3 de diciembre de 2026": None,
            "hasta el 31 de febrero de 2027": None,
            # Casos reales de la UMSA, UTO y UAJMS
            "Inicio de trámites 07/12/2026 Fecha límite de postulación 18/01/2027 Resultados hasta el 5 de febrero de 2027":
                date(2027, 1, 18),
            "Inscripción a la Prueba de Suficiencia (P.S.A.) del 9 al 24 de diciembre de 2026 y del 2 al 19 de enero de 2027. "
            "La evaluación se realizará el jueves 21 de enero de 2027": date(2027, 1, 19),
            "La inscripción al curso se realizará del 07 al 23 de diciembre de 2026. Inicio del curso: 05 de enero de 2027. "
            "Finalización del curso: 20 de enero de 2027": date(2026, 12, 23),
            "desde su designación hasta el 24 de diciembre. El plazo de la presentación de los documentos se amplía hasta el "
            "26 de octubre del 2026 hasta horas 19:00": date(2026, 10, 26),
        }
        for t, f in casos.items():
            self.assertEqual(fecha_limite(t, ref), f, t)

    def test_cita_del_plazo(self):
        f, cita = plazo("Bases. Período de Inscripción: del 11 de diciembre de 2026 al 7 de enero de 2027. Costo", date(2026, 12, 11))
        self.assertEqual(f, date(2027, 1, 7))
        self.assertTrue(cita.endswith("Período de Inscripción: del 11 de diciembre de 2026 al 7 de enero de 2027"), cita)

    def test_primera_fecha_limite_explicita(self):
        t = "Fecha límite de postulación 18/01/2027. Otras: Curso Preuniversitario Fecha límite postulación 05/02/2027"
        self.assertEqual(fecha_limite(t, date(2026, 12, 20)), date(2027, 1, 18))
        self.assertIsNone(fecha_limite("Se publicará las solicitudes aceptadas hasta el día viernes 18 de diciembre de 2026",
                                       date(2026, 12, 1)))
        self.assertIsNone(fecha_limite("acceso a la plataforma hasta el 12 de octubre", date(2026, 12, 24)))

    def test_materia(self):
        self.assertEqual(materia("para la provisión de Docente en la asignatura ESTADÍSTICA ll. Gestión 2027"), "Estadística II")
        self.assertEqual(materia("Docente de la materia Derecho Civil para la gestión"), "Derecho Civil")
        self.assertIsNone(materia("Convocatoria docente"))
        self.assertEqual(categoria("CONV. EXAMEN DE SUFICIENCIA – FCEFA"), "docentes")

    def test_titulos(self):
        self.assertFalse(es_firme("Becas y Oportunidades en el Extranjero"))
        self.assertFalse(es_firme("Expirado Prueba de Suficiencia Académica"))
        self.assertTrue(es_firme("CONV EXAMEN DE INGRESO DIRECTO"))
        self.assertTrue(es_vago("convocatorias (1) (2)") and es_vago("convocatoria 65"))
        self.assertFalse(es_vago("Convocatoria docentes medicina"))
        self.assertEqual(titulo_desde("UTO 2026. SE CONVOCA A CONCURSO DE MÉRITOS PARA DOCENTES. Bases"),
                         "Se convoca a concurso de méritos para docentes")

    def test_pulir(self):
        self.assertEqual(modelo.pulir("🔵 convocatoria 5 copy (1)"), "Convocatoria 5")

    def test_vieja(self):
        self.assertTrue(es_vieja("Convocatoria 2019", None, None))
        self.assertFalse(es_vieja(f"Convocatoria {hoy().year}", None, None))
        self.assertFalse(es_vieja("Convocatoria 2019", None, hoy()))


class Web(unittest.TestCase):
    def test_html(self):
        html = """<nav><a href="/m">Convocatoria docente en el menú 2026</a></nav><a href="/convocatorias">Convocatorias</a>
        <div><h3>Convocatoria a concurso de méritos docentes</h3><a href="/a/doc.pdf">Descargar</a></div>
        <a href="https://otro.com/x">Convocatoria docente en otro sitio web</a>
        <a href="/n/1">Aniversario de la universidad este lunes</a>
        <a href="https://www.facebook.com/sharer.php?u=x">f</a><a href="https://facebook.com/UXoficial/">f</a>
        <a href="https://www.facebook.com/profile.php?id=1000123">f</a><a href="https://nofacebook.com/malo">f</a>"""
        items, secciones, fb = web.leer_html(UNI, html, "https://www.ux.edu.bo/")
        self.assertEqual([(i["titulo"], i["url"]) for i in items],
                         [("Convocatoria a concurso de méritos docentes", "https://www.ux.edu.bo/a/doc.pdf")])
        self.assertEqual(secciones, ["https://www.ux.edu.bo/convocatorias"])
        self.assertEqual(fb, ["https://www.facebook.com/UXoficial", "https://www.facebook.com/1000123"])

    def test_nombre_de_archivo(self):
        a = BeautifulSoup('<a href="x"></a>', "html.parser").a
        self.assertEqual(web.titulo_enlace(a, "https://usfx.bo/D/25_convocatoria_docente.pdf"), "25 convocatoria docente")

    def test_noticias(self):
        xml = """<rss><channel>
        <item><title>Universidad X lanza convocatoria de becas - Diario</title><source url="a">Diario</source>
        <link>https://n/1</link><pubDate>Tue, 22 Dec 2026 10:00:00 GMT</pubDate></item>
        <item><title>Otra lanza convocatoria de becas - Diario</title><source url="a">Diario</source><link>l</link></item>
        </channel></rss>""".encode()
        items = web.noticias_rss(UNI, xml, ["Universidad X"])
        self.assertEqual([i["titulo"] for i in items], ["Universidad X lanza convocatoria de becas"])
        self.assertEqual(items[0]["publicada"], "2026-12-22")


class RespuestaFalsa:
    def __init__(self, content, tipo, url="https://ux.edu.bo/n"):
        self.content, self.headers, self.url = content, {"content-type": tipo}, url


@unittest.skipUnless(shutil.which("tesseract") and shutil.which("pdftoppm"), "falta tesseract o poppler")
class Documentos(unittest.TestCase):
    def afiche(self, formato):
        from PIL import Image, ImageDraw, ImageFont
        im = Image.new("RGB", (1000, 700), "#fff3c4")
        d, f = ImageDraw.Draw(im), ImageFont.load_default(44)
        for i, t in enumerate(("CONVOCATORIA 92", "Se convoca a concurso de meritos", "para docentes de Medicina.",
                               "Recepcion de documentos", "hasta el 15 de enero de 2027")):
            d.text((50, 60 + i * 110), t, fill="#17212b", font=f)
        b = io.BytesIO()
        im.save(b, formato)
        return b.getvalue()

    def test_afiche_y_pdf_escaneado(self):
        for formato in ("PNG", "PDF"):
            t = documentos.texto_de(self.afiche(formato))
            self.assertIn("docentes de Medicina", t, formato)
            self.assertEqual(fecha_limite(t, date(2026, 12, 20)), date(2027, 1, 15), formato)

    def test_word(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("word/document.xml", "<w:p><w:t>Curso</w:t></w:p><w:p><w:t>M&amp;A 2027</w:t></w:p>")
        self.assertEqual(documentos.texto_de(b.getvalue()), "Curso M&A 2027")

    def test_pagina_con_afiche_dentro(self):
        paginas = {"https://ux.edu.bo/n": RespuestaFalsa(
                       b'<header><img src="/logo.png"></header><main><h1>Aviso</h1><img src="/a/92-300x210.png"></main>', "text/html"),
                   "https://ux.edu.bo/a/92.png": RespuestaFalsa(self.afiche("PNG"), "image/png", "https://ux.edu.bo/a/92.png")}

        class Falsa:
            get = staticmethod(paginas.__getitem__)
        texto, afiche = web.leer_detalle(Falsa, {"url": "https://ux.edu.bo/n", "publicada": None})
        self.assertIn("docentes de Medicina", texto)
        self.assertEqual(afiche, "https://ux.edu.bo/a/92.png")


class Turno(unittest.TestCase):
    def test_un_solo_intento_por_turno(self):
        ahora = datetime.fromisoformat("2026-12-24T16:37:00+00:00")
        self.assertFalse(turno.toca("schedule", "2026-12-24T12:25:00-04:00", ahora))  # el de 12:07 ya corrió
        self.assertTrue(turno.toca("schedule", "2026-12-24T08:40:00-04:00", ahora))   # solo corrió el de la mañana
        self.assertTrue(turno.toca("workflow_dispatch", "2026-12-24T12:25:00-04:00", ahora))
        self.assertTrue(turno.toca("schedule", None, ahora))


class SitioCaido(unittest.TestCase):
    def test_reintenta_una_vez(self):
        intentos = []

        class Falsa:
            def get(self, url, **kw):
                intentos.append(url)
                raise web.requests.Timeout("lento")
        real, web.Web = web.Web, Falsa
        try:
            r = web.revisar({**UNI, "web": ["https://ux.edu.bo/"]}, {})
        finally:
            web.Web = real
        self.assertEqual(intentos.count("https://ux.edu.bo/"), 2)
        self.assertEqual([x["ok"] for x in r["salud"] if x["tipo"] == "web"], [False])


class Facebook(unittest.TestCase):
    def test_afiche_e_identidad(self):
        post = {"texto": "¡Buenos días!\nConvocatoria a auxiliares de docencia", "ocr": "Hasta el 15 de enero",
                "url": None, "imagen": None, "publicada": hoy()}
        c = facebook.a_convocatoria(UNI, "https://www.facebook.com/ux", post)
        self.assertEqual(c["titulo"], "Convocatoria a auxiliares de docencia")
        self.assertEqual(c["categoria"], "auxiliares")
        self.assertIn("Hasta el 15 de enero", c["resumen"])
        otra = facebook.a_convocatoria(UNI, "https://www.facebook.com/ux", {**post, "url": "https://x/posts/pfbid2"})
        self.assertEqual(c["id"], otra["id"])

    def test_descanso_de_paginas_con_sesion(self):
        def s(dias, fallas=3, error="Facebook pide iniciar sesión"):
            return {"fallas_seguidas": fallas, "error": error,
                    "revisado_en": (datetime.now(BOLIVIA) - timedelta(days=dias)).isoformat()}
        self.assertTrue(facebook.en_descanso(s(1)))
        self.assertFalse(facebook.en_descanso(s(8)))
        self.assertFalse(facebook.en_descanso(s(1, fallas=1)))
        self.assertFalse(facebook.en_descanso(s(1, error="Timeout")))
        self.assertFalse(facebook.en_descanso({}))

    def test_plugin(self):
        html = """<title>x</title><body><div>UX Oficial</div><div>226 mil seguidores</div>
        <div><a>UX Oficial</a><span>13h</span><div>Buenos días. <a>#Beca</a> comedor 2027: inscripciones abiertas</div>
        <img src="https://scontent.x/a.jpg" alt="Puede ser una imagen de texto que dice 'hasta el 9 de enero'"><span>16</span></div>
        <div><a>UX Oficial</a><span>Dec 16</span><div>Feliz aniversario</div></div></body>"""
        posts = facebook.leer_plugin(html)
        self.assertEqual([p["texto"] for p in posts],
                         ["Buenos días. #Beca comedor 2027: inscripciones abiertas", "Feliz aniversario"])
        self.assertEqual(posts[0]["imagen"], "https://scontent.x/a.jpg")
        c = facebook.a_convocatoria(UNI, "https://www.facebook.com/ux", posts[0])
        self.assertEqual(c["titulo"], "Beca comedor 2027: inscripciones abiertas")
        self.assertTrue(c["fecha_limite"].endswith("-01-09"))
        self.assertIsNone(facebook.a_convocatoria(UNI, "https://www.facebook.com/ux", posts[1]))

    def test_cuando(self):
        self.assertEqual(facebook.cuando("2d"), hoy() - timedelta(days=2))
        for t in ("16 dic", "Dec 16", "16 de diciembre de 2025"):
            self.assertEqual((facebook.cuando(t).month, facebook.cuando(t).day), (12, 16))
        self.assertIsNone(facebook.cuando("226 mil seguidores"))

class Combinar(unittest.TestCase):
    def fila(self, **k):
        base = dict(titulo="Convocatoria a concurso de méritos para docentes 01", url="https://ux.edu.bo/1",
                    origen="web", fuente="ux.edu.bo")
        return modelo.crear(UNI, **{**base, **k})

    def test_historial_y_duplicados(self):
        ayer = (datetime.now(BOLIVIA) - timedelta(days=2)).isoformat(timespec="seconds")
        ahora = datetime.now(BOLIVIA).isoformat(timespec="seconds")
        limite = hoy() + timedelta(days=5)
        a = self.fila(texto=f"hasta el {limite:%d/%m/%Y}")
        previas = combinar.unir([], [a], ayer)
        self.assertEqual((previas[0]["estado"], previas[0]["dias_restantes"]), ("abierta", 5))
        fb = self.fila(origen="facebook", url="https://www.facebook.com/ux/posts/1")
        filas = combinar.unir(previas, [self.fila(), fb], ahora)
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["primera_vez"], ayer)
        self.assertEqual(filas[0]["fecha_limite"], limite.isoformat())
        self.assertEqual(filas[0]["tambien_en"], [fb["url"]])
        self.assertFalse(filas[0]["nueva"])

    def test_afiche_suelto_se_une_a_su_nota(self):
        nota = self.fila(imagen="https://ux.edu.bo/92.png")
        suelto = self.fila(titulo="Convocatoria 92", url="https://ux.edu.bo/92.png")
        filas = combinar.unir([], [suelto, nota], datetime.now(BOLIVIA).isoformat(timespec="seconds"))
        self.assertEqual([f["id"] for f in filas], [nota["id"]])

    def test_salud(self):
        mala = modelo.salud(UNI, "f", "web", False, error="x")
        s = combinar.unir_salud(combinar.unir_salud([], [mala]), [mala])
        self.assertEqual(s[0]["fallas_seguidas"], 2)


if __name__ == "__main__":
    unittest.main()
