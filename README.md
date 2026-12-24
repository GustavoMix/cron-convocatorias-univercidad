# cron-convocatorias-univercidad

Junta las convocatorias de las universidades de Bolivia (docentes, auxiliares, becas, admisión, posgrado…)
desde sus webs, PDF, páginas de Facebook y noticias. Corre solo en GitHub Actions, tres veces al día (mañana, mediodía y noche; cada turno tiene intentos de respaldo porque GitHub a veces se salta horarios).

| Corrida | Hora de Bolivia | UTC |
|---|---|---|
| Mañana | 07:13 | 11:13 |
| Mediodía | 12:07 | 16:07 |
| Noche | 19:23 | 23:23 |

GitHub puede atrasar los crons algunos minutos. Para correrlo a mano: **Actions → Convocatorias universitarias → Run workflow**.

## Partes

1. **Web** (`convocatorias/web.py`): recorre cada sitio oficial, abre las notas, PDF y afiches nuevos para hallar de qué tratan
   y cuándo cierran (con OCR si son imágenes o escaneos, `convocatorias/documentos.py`),
   lee Google Noticias y descubre qué páginas de Facebook enlaza cada universidad.
2. **Facebook** (`convocatorias/facebook.py`): lee las publicaciones públicas con el recuadro oficial de Facebook para
   webs, incluido el texto que Facebook transcribe de los afiches. Sin login ni camuflaje: `fuentes.json` tiene
   páginas oficiales que se ven sin cuenta, y las que piden sesión descansan una semana antes de volver a mirarlas.
3. **Publicar** (`convocatorias/combinar.py`): une todo con el historial y quita duplicados.

Si una parte falla, las demás igual publican y no se pierde lo anterior.

## Archivos que genera

- `CONVOCATORIAS.md`: tabla para leer en GitHub.
- `convocatorias.json`: datos para la app. Campos útiles: `titulo`, `sigla`, `departamento`, `categoria`, `estado`
  (`abierta`, `cerrada`, `sin_fecha`), `fecha_limite`, `dias_restantes`, `nueva`, `url`, `imagen`, `origen`.
- `salud_fuentes.json`: qué fuentes responden y cuántas veces seguidas fallaron.

## Agregar una universidad o una página de Facebook

Solo se edita `fuentes.json`. Si `facebook` queda vacío, se usan las páginas que enlaza su web; si se escribe
alguna, se usan solo esas. Antes de anotar una, pruébala en Actions → «Probar fuentes»: dice si abre sin cuenta
y de cuándo es su última publicación.

## Probar en la computadora

```bash
# El OCR necesita además: tesseract-ocr, tesseract-ocr-spa y poppler-utils
pip install -r requirements.txt -r requirements-facebook.txt && playwright install chromium
python -m unittest discover -s tests
python -m convocatorias.web --solo UMSA
python -m convocatorias.facebook --url https://www.facebook.com/PAGINA
```
