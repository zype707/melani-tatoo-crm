# CLAUDE.md · ink_mels CRM

CRM Django de **ink_mels**, estudio de tatuaje en Orlando (FL). Interfaz bilingüe es/en; código, comentarios y commits en **español**.

## Stack
Django 6.1 · PostgreSQL 17 (obligatorio: `btree_gist`, `unaccent`, restricciones de exclusión) · plantillas + HTMX 2 · CSS propio sin build · Gunicorn + WhiteNoise · Render.

## Comandos
```bash
python -m pytest -q                      # ~20 s, necesita Postgres local (estudio/estudio@localhost/estudio)
python -m pytest -q apps/cuentas -k login # una app / un test
ruff check . && ruff format .            # lint + formato (line-length 120)
python manage.py runserver               # settings dev por defecto
python scripts/i18n.py extraer           # makemessages + lista lo que falta traducir
python scripts/i18n.py aplicar f.tsv     # "msgid<TAB>English" (plural "uno||varios") y compila .mo
python scripts/i18n.py buscar "texto"    # ver una traducción sin abrir el .po
```
Settings: `estudio.settings.{dev,test,prod}`; pytest usa `test`. Todo lo variable viene de env (`estudio/settings/base.py`).

## Mapa
```
estudio/settings/   base.py (env, i18n, CSP, auth), prod.py, test.py
apps/<app>/         models · forms · views (finas) · servicios.py (lógica, lo que testean) · urls · tests/
  cuentas/          usuario + contraseña (ModelBackend), bloqueo por intentos, crear_cuenta [--desde-entorno]
  nucleo/           ajustes, auditoría, tokens, imágenes, archivos privados, idioma.py, templatetags/ui.py,
                    ayuda.py (tutorial /ayuda/, ayuda de cada pantalla, primeros pasos), views_ayuda.py,
                    visitas.py (entradas y personas únicas de los enlaces públicos; @contar_visita),
                    planificador.py (tareas programadas dentro de Gunicorn: sustituye a los cron jobs),
                    exportacion.py (copias: de datos cada noche, completa semanal; aviso de disco lleno)
  mensajeria/       plantillas, variables.py, generadores (bandeja diaria), canales, predeterminados(_en).py
                    (CATEGORIAS_NUEVAS: su plantilla de partida se crea también en estudios ya desplegados)
  notificaciones/   avisos (centro /notificaciones/ + Web Push VAPID derivada de SECRET_KEY): servicios.notificar(),
                    textos.py (se generan al mostrar, en el idioma de quien lee), tarea horaria enviar_avisos
  agenda/ clientes/ finanzas/ catalogo/ ia/ panel/   (clientes/importacion.py: importación CSV;
                    clientes/borrado.py: borrado de ficha/tatuaje con resumen; clientes/datos.py + views_datos.py:
                    enlace /d/<token>/ para que la clienta complete su ficha; panel: /visitas/)
templates/          parciales HTMX con {% partialdef %}; componentes/ (campo, vacio, idioma…)
static/js/          sin build, enganchado por data-*; textos con gettext()
locale/en/          django.po (msgid = español) + .mo compilados (se commitean: Render no tiene gettext)
render.yaml         producción en Render: 1 web service (disco 1 GB + pre-deploy); BD en una instancia ya existente
gunicorn.conf.py    workers/hilos y arranque del planificador interno en cada worker
```

## Reglas que rompen cosas si se olvidan
- **i18n**: todo texto visible va traducido. Plantillas: `{% translate %}` / `{% blocktranslate %}` (i18n es builtin, no hace falta `{% load %}`). Plurales con `{% blocktranslate count n=… %}…{% plural %}…` o `ngettext`, nunca `|pluralize` dentro de una frase. Fechas: `date:"SHORT_DATE_FORMAT"` o `date:_("j M")`.
- Python: `gettext as _` dentro de funciones; **`gettext_lazy` a nivel de módulo/clase** (choices, labels, dicts constantes). No uses `_` como variable desechable (usa `_x`). Nada de f-strings dentro de `_()`: `_("Hola %(nombre)s") % {...}`. `str()` antes de `", ".join()` de lazies. No pongas lazy en `default=` de modelos.
- **Contenido para clientas** (mensajes, variables, páginas de cita y datos, PDF de consentimiento) va en el idioma de **cada clienta** (`Cliente.idioma`, inglés por defecto), no en el de la interfaz: envuelve con `apps.nucleo.idioma.para(cliente)`. Los textos que escribe el estudio van en pares `campo` (español) + `campo_en` (inglés) y se leen con `idioma.texto(obj, "campo", codigo)` (o el filtro `|en_idioma:"campo"`), que usa el otro si falta. `idioma.contenido()` (idioma del estudio, `IDIOMA`) queda solo para notas internas.
- **Páginas públicas fijas** (`apps/nucleo/enlaces.py`): `/reserva/` y `/catalogo/` detectan el idioma y redirigen a `/es/…` o `/en/…` (decorador `idioma_en_url`). No usan token; los enlaces antiguos `/r/…` y `/f/…` redirigen. Usan `base_publica.html` + `static/css/publico.css` + `static/js/publico.js` (estética de la landing: monocromo, Inter Tight / UnifrakturMaguntia / JetBrains Mono, fondo de tinta WebGL); nunca `app.css`. Las páginas sencillas del CRM (acceso, sin conexión) usan `base_sencilla.html`.
- Tras cambiar textos: `python scripts/i18n.py extraer`, traduce lo pendiente, `aplicar`, y commitea `.po` y `.mo`.
- **CSP estricta**: cero JS/CSS inline (solo atributos `style`). Comportamiento nuevo → `static/js/app.js` con `data-*`.
- **Acceso**: todo es privado salvo vistas con `@vista_publica`. Usuario + contraseña, sin registro público ni 2FA: las cuentas se crean con `crear_cuenta` (o `PROPIETARIA_USUARIO`/`PROPIETARIA_PASSWORD` en el pre-deploy). Sesión de 30 días (`SESION_HORAS`). Acciones sensibles: `@solo_propietaria`; exportar/descargar copias pide la contraseña.
- Archivos privados en `MEDIA_ROOT`, servidos solo por vistas autenticadas; nunca bajo `static/`.
- Mensajes: nunca se envía nada solo; la idempotencia depende de `MensajePreparado.clave`.
- `Cliente.nombre` puede estar vacío (fichas importadas solo con el teléfono): para mostrar usa `nombre_corto` / `nombre_completo` (devuelven «Sin nombre · teléfono»); para textos dirigidos a la clienta, `nombre` / `nombre_real` (vacíos) y `variables.limpiar_huecos()`.
- **Tareas programadas**: nada de cron jobs (1 $/mes cada uno). Una tarea nueva → `TAREAS` en
  `apps/nucleo/planificador.py` (hora local); debe ser idempotente. Corre una vez por periodo gracias a
  `EjecucionProgramada` (única por tarea + clave).
- Avisos: un evento importante nuevo → `apps.notificaciones.servicios.notificar(tipo, datos, url=..., clave=...)` (nunca lanza) y su texto en `notificaciones/textos.py`. En comandos/cron, `difundir(..., en_segundo_plano=False)`.
- Migraciones: `python manage.py makemigrations --check` debe decir "No changes".
- **Ayuda**: toda pantalla o botón nuevo se documenta en `apps/nucleo/ayuda.py` (pantalla por nombre de vista, `BOTONES`, capítulos) y los botones no evidentes llevan `data-ayuda="{% translate "…" %}"` (tooltip + descripción accesible). En los textos de ayuda, `[[clave]]` dibuja el botón de `BOTONES` y `**texto**` va en negrita. `test_ayuda.py` exige que esté todo traducido.
- La ayuda (pistas, panel, tutorial) no usa el amarillo salvo en las muestras de botones principales: el acento es solo para acciones clave y datos críticos.
- **Estética vidrio** (`static/css/app.css`): usa los tokens (`--vidrio*`, `--velo*`, `--filo*`, `--r-*`), nunca colores sueltos. Solo las superficies de primer nivel llevan `backdrop-filter` (sin vidrio dentro de vidrio). Coral solo para borrar. Cualquier color nuevo de texto o fondo va a `scripts/contraste.py`.
- **Borrar** siempre pasa por una pantalla de confirmación con resumen (`borrado.py`); los archivos se borran con `borrar_archivo`.

## Ahorro de contexto
- No leas `locale/**/*.po` (≈6000 líneas): usa `scripts/i18n.py`.
- `README.md` es largo (20 secciones): busca el encabezado con grep y lee solo esa sección.
- Ignora `static/vendor/`, `static/fuentes/`, `static/img/*.png`, `docs/capturas/`, `*/migrations/`, `staticfiles/`.
- Para entender una app empieza por su `servicios.py` y sus tests; las vistas son finas.
- Despliegue: `DEPLOY_RENDER_PAGO.md` (un solo web service de pago en Render; incluye la migración desde 4 servicios).
