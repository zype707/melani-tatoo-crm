# Despliegue en producción en Render · ink_mels

Esta guía despliega el CRM de ink_mels con `render.yaml` en un plan de pago: datos persistentes, disco privado para fotos y consentimientos, copias de seguridad y tareas programadas.

---

## Qué crea

| Recurso | Plan | Para qué |
|---|---|---|
| `ink-mels` (web) | `0.5c-512mb` | La aplicación, con un **disco de 5 GB** en `/var/data` (fotos, firmas, PDFs, copias) |
| `ink-mels-db` (PostgreSQL 17) | `0.1c-256mb` | Base de datos sin acceso desde internet, con recuperación a un momento dado |
| `ink-mels-bandeja-diaria` (cron) | por uso | Prepara «Mensajes de hoy» cada mañana (10:00 UTC) |
| `ink-mels-mantenimiento` (cron) | por uso | Copia de seguridad y limpieza de archivos cada noche (8:30 UTC) |
| `ink-mels-avisos` (cron) | por uso | Cada hora (minuto 5): envía el «Resumen del día» a cada usuaria a la hora que eligió |
| `ink-mels-comun` (grupo de variables) | — | Variables compartidas por los cuatro servicios |

**Coste orientativo** (precios publicados en render.com/pricing en noviembre de 2026, compruébalos antes): web 7 $/mes + base de datos 6 $/mes + almacenamiento de la base de datos (0,30 $/GB) + disco de 5 GB (1,25 $/mes) + cron jobs (céntimos al mes; se cobran por segundo de ejecución). Unos **15 $/mes** en un workspace Hobby (0 $/mes de cuota).

## Qué aporta el plan de pago

- El disco persistente guarda los archivos privados (consentimientos firmados que la ley obliga a conservar).
- El pre-deploy aplica las migraciones y crea la cuenta de la propietaria antes de cambiar de versión.
- Las bases de datos de pago no caducan y tienen recuperación a un momento dado (3 días en Hobby, 7 en Pro).
- Los cron jobs preparan la bandeja, hacen las copias y envían el resumen del día aunque nadie entre.
- La Shell permite crear cuentas, cambiar contraseñas o restaurar copias.

---

## Antes de empezar

- El repositorio en GitHub o GitLab (privado recomendado).
- Una cuenta de Render con método de pago.
- El **usuario** y la **contraseña** con los que entrará la propietaria (contraseña de 12 caracteres o más).
- Decide el idioma por defecto de la interfaz (`IDIOMA`, `es` o `en`). Las plantillas de partida se crean una sola vez, en el primer despliegue, con su texto en español y en inglés: a cada clienta le llega el de su idioma.
- Opcional: clave de API de OpenAI y un dominio propio.

## Paso a paso

### 1. Revisa `render.yaml`

Valores que quizá quieras cambiar antes de crear nada (algunos no se pueden cambiar después):

| Campo | Valor por defecto | Notas |
|---|---|---|
| `region` | `virginia` | La más cercana a Florida. No se puede cambiar tras crear el recurso. |
| `IDIOMA` (grupo `ink-mels-comun`) | `es` | `en` si la interfaz debe abrirse en inglés por defecto. No cambia lo que reciben las clientas (cada una tiene su idioma). |
| `TIME_ZONE` | `America/New_York` | Zona horaria del estudio. |
| `schedule` de los cron | `0 10 * * *`, `30 8 * * *` y `5 * * * *` | En UTC. El de avisos corre cada hora: la hora del resumen la elige cada usuaria en la app. |
| `disk.sizeGB` | `5` | Se puede ampliar después, nunca reducir. |
| `IA_MODELO` | `gpt-6-luna` | Comprueba el ID vigente en la documentación de OpenAI. |

### 2. Crea el Blueprint

1. En Render: **New → Blueprint**.
2. Elige el repositorio y la rama.
3. Deja **Blueprint Path** vacío (o escribe `render.yaml`).

### 3. Rellena las variables que pide Render

| Variable | Dónde | Qué poner |
|---|---|---|
| `SITE_URL` | en los **cuatro** servicios | La misma URL en todos, por ejemplo `https://ink-mels.onrender.com`, o tu dominio propio. La necesitan los enlaces de los mensajes y los cron. |
| `PROPIETARIA_USUARIO` | web | El usuario con el que entrarás, por ejemplo `ink_mels`. Sin espacios; no distingue mayúsculas. |
| `PROPIETARIA_PASSWORD` | web | Su contraseña (12 caracteres o más, que no se parezca al usuario). |
| `OPENAI_API_KEY` | web | Opcional. Vacío = IA desactivada. |

Se generan solas: `SECRET_KEY` y `TAREAS_SECRETO` (en el grupo, compartidas). Las notificaciones push no necesitan ninguna variable: su clave (VAPID) se deriva de `SECRET_KEY`.

Pulsa **Apply**.

### 4. Primer despliegue

Render crea la base de datos, el disco y los servicios. En **Logs** del web service:

1. **Build** (`build.sh`): instala dependencias con Python 3.13 (`.python-version`) y ejecuta `collectstatic`. Las traducciones ya vienen compiladas en `locale/`.
2. **Pre-deploy:** `migrate`, `createcachetable`, `inicializar_estudio` (plantillas, cuidados, fechas destacadas, tipos de cita y horario, con los textos para clientas en español e inglés) y `crear_cuenta --desde-entorno`, que crea la cuenta de la propietaria y muestra «Cuenta de la propietaria creada: …».
3. **Start:** Gunicorn con 2 workers y 4 hilos.

Comprueba que `https://<tu-servicio>/salud/` responde `ok`. Si la URL final no coincide con la que pusiste, corrige `SITE_URL` en los cuatro servicios.

### 5. Entra

Abre `https://<tu-servicio>/acceso/`, escribe el usuario y la contraseña y acepta cuando el navegador ofrezca **guardar la contraseña**. A partir de ahí se rellena sola, y la sesión dura 30 días en ese dispositivo aunque cierres el navegador (`SESION_HORAS`).

No hay registro ni alta: la cuenta ya existe desde el pre-deploy. `PROPIETARIA_PASSWORD` solo se usa para crearla; si cambias la contraseña en *Mi cuenta*, la variable deja de importar (puedes borrarla de *Environment*: el pre-deploy no la vuelve a pedir mientras la cuenta exista).

**Cuentas para ayudantes** (opcional), desde la Shell del web service:

```bash
read -s CLAVE && export CLAVE   # la contraseña no se ve ni queda en el historial
python manage.py crear_cuenta --usuario ayudante --nombre "Su Nombre" --rol ayudante --password-env CLAVE
unset CLAVE
```

Las ayudantes no ven finanzas, ajustes ni exportaciones.

### 6. Comprueba los cron jobs

En cada cron: **Trigger Run** y revisa sus **Logs**.

- `ink-mels-bandeja-diaria` debe terminar con «Bandeja del día preparada».
- `ink-mels-mantenimiento` llama al web service (`POST /interno/tareas/…` con `TAREAS_SECRETO`) porque los cron no pueden montar el disco. Debe mostrar `copia_seguridad: …` y `limpiar_archivos: …`. Si la copia falla, la propietaria recibe un aviso.
- `ink-mels-avisos` debe mostrar `Resúmenes enviados: N · avisos antiguos borrados: N` (0 es normal si nadie ha activado los avisos o aún no es su hora).

### 7. Dominio propio (opcional)

1. *ink-mels → Settings → Custom Domains*: añade el dominio.
2. Configura el DNS como indica Render y espera al certificado.
3. Cambia `SITE_URL` al dominio nuevo en los **cuatro** servicios. Después, abre *Avisos* en cada dispositivo y vuelve a activarlos (cada dominio tiene sus propias suscripciones).

Los enlaces ya enviados con la URL `.onrender.com` siguen funcionando.

### 8. Primeros ajustes en la app

- **Ajustes → Marca y contacto**: el estudio ya se llama **ink_mels**; añade el logotipo, el teléfono y el Instagram.
- **Reservas y textos** y **Consentimiento**: revisa los textos de partida (idealmente con asesoría legal).
- **Solicitudes:** copia la dirección fija de reservas (`/reserva/`, `/es/reserva/` o `/en/reserva/`) y ponla en tu bio, tu landing o tu funnel. El catálogo, igual, en **Flash** (`/catalogo/`…).
- Idioma: cada persona cambia la interfaz con **ES / EN**. Cada clienta tiene su idioma en la ficha (inglés por defecto) y sus mensajes y páginas salen en él.
- **Avisos** (campanita): pulsa «Activar avisos aquí» en tu móvil para recibir las solicitudes y los cambios de cita al momento, y elige la hora del resumen del día. En iPhone, antes añade la app a la pantalla de inicio desde Safari (Compartir › «Añadir a pantalla de inicio») y entra desde ese icono.
- **Cómo usar** (en el menú) tiene el tutorial completo y la lista de *Primeros pasos*. Si ya tienes clientas en una hoja de cálculo, impórtalas en **Clientes → Importar CSV** antes de empezar (haz antes una copia en *Ajustes → Datos y seguridad*). Si solo tienes nombres y teléfonos, usa «Plantilla vacía (nombre y teléfono)»: las celdas pueden ir vacías y después puedes pedirles sus datos con una campaña.

---

## Operación

### Acceso

- **Olvidaste la contraseña:** desde la Shell, `python manage.py changepassword <usuario>`.
- **Añadir a alguien:** `crear_cuenta` desde la Shell (paso 5).
- **Quitar a alguien:** desde la Shell, `python manage.py shell -c "from apps.cuentas.models import Usuario; Usuario.objects.filter(usuario='ayudante').update(is_active=False)"`. Una cuenta desactivada no puede entrar y su sesión deja de valer.
- **Demasiados intentos fallidos:** el acceso se bloquea unos minutos por usuario e IP (`ACCESO_MAX_FALLOS_*`). Basta con esperar.

### Copias de seguridad

- **Archivos y base de datos (app):** copia nocturna en `/var/data/copias` (se guardan 14). Se descargan en *Ajustes → Datos y seguridad* confirmando con tu contraseña.
- **Disco:** Render hace un snapshot diario y lo guarda 7 días (*Disk → Snapshots*).
- **Base de datos (Render):** recuperación a un momento dado y exportaciones lógicas desde *Recovery*.
- **Restaurar una copia de la app:** desde la Shell, `python manage.py restaurar_copia /var/data/copias/<archivo>.zip --sobrescribir`. Las copias anteriores al acceso por usuario también se restauran (cada cuenta recibe como usuario lo que había antes de la @ de su email).

### Despliegues

Cada push a la rama redespliega. Con disco hay unos segundos sin servicio porque Render para la instancia vieja antes de arrancar la nueva, y el servicio no puede escalar a varias instancias.

Las actualizaciones que traen migraciones (por ejemplo, la de la ayuda en pantalla y la importación CSV: `cuentas.0003` y `nucleo.0004`) se aplican solas en el **pre-deploy** (`migrate`). No hace falta sincronizar el Blueprint cuando `render.yaml` no cambia: basta con hacer push a la rama conectada (o *Manual Deploy → Deploy latest commit* si el auto-deploy está apagado). Si sincronizas el Blueprint igualmente, no se crea ni se modifica nada.

### Actualizar a la versión con notificaciones y «Completar datos»

Esta versión **sí cambia `render.yaml`**: añade el cron `ink-mels-avisos`. El resto de recursos no cambia.

1. Haz push a la rama conectada. El web service se redespliega solo y el **pre-deploy** aplica las migraciones nuevas (`clientes.0003`, `mensajeria.0002`, `nucleo.0006` y `notificaciones.0001`); `inicializar_estudio` crea la plantilla «Completa tus datos» si aún no tienes ninguna de esa categoría (no toca tus plantillas).
2. En Render: *Blueprints → tu Blueprint → **Manual Sync*** (o espera a la sincronización automática). Render mostrará **un recurso nuevo**, `ink-mels-avisos`, y pedirá su `SITE_URL`: pon **la misma URL** que en los otros servicios. Pulsa *Apply*.
3. No hay variables nuevas obligatorias: la clave de las notificaciones se deriva de `SECRET_KEY` (grupo `ink-mels-comun`, que el cron nuevo ya recibe).
4. En el cron nuevo, **Trigger Run** y comprueba en *Logs* que termina con `Resúmenes enviados: …`.
5. En la app: abre **Avisos** en tu móvil y pulsa «Activar avisos aquí». Revisa en *Ajustes → Retención* cuántas peticiones de datos quieres al día (3 por defecto; 0 las desactiva).

Si en tu Blueprint los recursos conservan los nombres antiguos (`tinta-*`), cambia también en `render.yaml` el nombre de la base de datos (`fromDatabase.name`) y del grupo (`fromGroup`) del cron nuevo para que apunten a los tuyos.

### Si ya tenías el CRM desplegado con la versión anterior

- **Nombres del Blueprint:** antes los recursos se llamaban `tinta-*`. Render identifica cada recurso por su nombre, así que si sincronizas el Blueprint con los nombres nuevos (`ink-mels-*`) los trataría como recursos nuevos, con una base de datos vacía. En un despliegue que ya tiene datos, deja en `render.yaml` los nombres antiguos (la marca que ven las clientas sale de *Ajustes*, no del nombre del servicio).
- **Cuentas:** la migración convierte cada cuenta al acceso por usuario: el usuario es lo que había antes de la @ del email (`vale@…` → `vale`) y la contraseña no cambia. El 2FA y los códigos de recuperación desaparecen.
- **Variables:** borra `CORREOS_PERMITIDOS` y `CODIGO_ALTA` de *Environment*; ya no se usan.
- **Nombre del estudio:** si seguía con el nombre de partida («Mi estudio»), pasa a **ink_mels**. Si lo habías cambiado, cámbialo en *Ajustes → Marca y contacto*.

### Traducciones

Si cambias textos de la interfaz, regenera y compila el catálogo en local antes de subir (Render no tiene las herramientas de gettext):

```bash
python scripts/i18n.py extraer          # makemessages + lista lo que falta traducir
python scripts/i18n.py aplicar f.tsv    # "msgid<TAB>English" y compila los .mo
```

---

## Variables de entorno de producción

| Variable | Dónde | Valor |
|---|---|---|
| `DJANGO_SETTINGS_MODULE` | grupo | `estudio.settings.prod` |
| `SECRET_KEY` | grupo | generada |
| `TAREAS_SECRETO` | grupo | generada (cron → web) |
| `IDIOMA` | grupo | `es` o `en`: idioma por defecto de la interfaz |
| `TIME_ZONE`, `REGION_TELEFONO`, `MONEDA`, `SIMBOLO_MONEDA` | grupo | `America/New_York`, `US`, `USD`, `$` |
| `IA_MODELO`, `IA_LIMITE_MENSUAL` | grupo | modelo de OpenAI y tope mensual |
| `PROXIES_DE_CONFIANZA` | grupo | `1` |
| `DATABASE_URL` | los cuatro | desde `ink-mels-db` |
| `SITE_URL` | los cuatro | URL pública |
| `PROPIETARIA_USUARIO`, `PROPIETARIA_PASSWORD` | web | cuenta de la propietaria que crea el pre-deploy si no existe |
| `PROPIETARIA_NOMBRE` | web | opcional: nombre que muestra la app (si no, el usuario) |
| `SESION_HORAS` | web | opcional: duración de la sesión, `720` (30 días) por defecto |
| `MEDIA_ROOT`, `COPIAS_ROOT` | web | `/var/data/media`, `/var/data/copias` |
| `OPENAI_API_KEY` | web | opcional |
| `VAPID_PRIVATE_KEY`, `VAPID_CONTACTO` | grupo | opcionales: clave propia de notificaciones push y contacto `mailto:` (por defecto se deriva de `SECRET_KEY` y se usa `SITE_URL`). Si los pones, que sea en el grupo, para que la web y el cron firmen con la misma clave. |

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| Nadie puede entrar | No hay ninguna cuenta: en los logs del pre-deploy aparece «No hay ninguna cuenta…». Define `PROPIETARIA_USUARIO` y `PROPIETARIA_PASSWORD` y redespliega, o usa `crear_cuenta` en la Shell. |
| El pre-deploy falla en `crear_cuenta` | `PROPIETARIA_PASSWORD` vacía, demasiado corta, demasiado común o parecida al usuario, o el usuario tiene espacios. El log dice cuál. |
| «Usuario o contraseña incorrectos» con la contraseña buena | Si la cambiaste en *Mi cuenta*, vale la nueva, no la de `PROPIETARIA_PASSWORD`. Si no la recuerdas: `changepassword` en la Shell. |
| `ImproperlyConfigured: SECRET_KEY…` | Falta el grupo `ink-mels-comun` en el servicio. |
| Los enlaces de los mensajes apuntan a otro sitio | `SITE_URL` no coincide en los cuatro servicios. |
| No llegan las notificaciones | En *Avisos*, pulsa «Probar». Si dice que no se pudo: desactívalos y vuelve a activarlos en ese dispositivo; revisa que el navegador no las tenga bloqueadas; en iPhone, la app debe estar en la pantalla de inicio. Si cambiaste `SECRET_KEY`, los dispositivos se vuelven a suscribir solos al abrir la app. |
| No llega el resumen del día | El cron `ink-mels-avisos` no existe (sincroniza el Blueprint) o falla (mira sus *Logs*). Solo se envía si hay algo pendiente, y como mucho 3 h después de la hora elegida. |
| «Las notificaciones push no están disponibles en el servidor» | `VAPID_PRIVATE_KEY` está mal pegada. Bórrala para usar la clave derivada de `SECRET_KEY`. |
| El cron de mantenimiento da 403 o 404 | `TAREAS_SECRETO` distinto entre servicios (debe venir del grupo) o `SITE_URL` mal puesta. |
| `DisallowedHost` | El dominio no coincide con `SITE_URL`; añade otros en `ALLOWED_HOSTS`. |
