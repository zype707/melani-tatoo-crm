# Despliegue en producción en Render · ink_mels

Esta guía despliega el CRM de ink_mels con `render.yaml` en un plan de pago, en su versión de ahorro: **un solo web service** con disco, que hace también las tareas programadas, y una base de datos dentro de una instancia de Render Postgres que ya tienes.

¿Ya lo tienes desplegado con la versión anterior (web + 3 cron jobs + base de datos propia + disco de 5 GB)? Ve a [Pasar a la versión de ahorro](#pasar-a-la-versión-de-ahorro).

---

## Qué crea

| Recurso | Plan | Para qué |
|---|---|---|
| `ink-mels` (web) | `0.5c-512mb` | La aplicación, con un **disco de 1 GB** en `/var/data` (fotos, firmas, PDFs, copias) y el **planificador interno**, que hace lo que antes hacían los cron jobs |
| `ink-mels-comun` (grupo de variables) | — | `SECRET_KEY` y las variables comunes |
| *(no lo crea)* base de datos `estudio` | la de tu instancia | Una base de datos más dentro de tu instancia de Render Postgres |

**Coste** (render.com/pricing, diciembre de 2026; compruébalo antes): web 7 $/mes + disco 1 GB 0,25 $/mes = **7,25 $/mes** en un workspace Hobby (0 $/mes de cuota). La base de datos no suma nada mientras quepa en el almacenamiento que ya pagas en tu instancia.

Tareas del planificador (hora local de `TIME_ZONE`; no se mueven con el horario de verano):

| Tarea | Hora | Qué hace |
|---|---|---|
| `mantenimiento` | 3:30 | Copia de seguridad, limpieza de archivos y comprobación del disco |
| `bandeja` | 5:00 | Prepara «Mensajes de hoy» |
| `avisos` | minuto 5 de cada hora | «Resumen del día» de cada usuaria a la hora que eligió |

## Qué necesita la instancia de Postgres

- **De pago.** Las Free caducan a los 30 días: el CRM guarda consentimientos que la ley obliga a conservar.
- **En la misma región que el web service** (`virginia` en `render.yaml`). La red privada de Render es por región; si tu instancia está en otra, cambia `region` del web service antes de crearlo (no se puede cambiar después).
- **PostgreSQL 15 o superior** (lo exige Django 6.1). La migración crea la extensión `unaccent`, que el usuario de Render puede crear.
- **Una base de datos aparte para el CRM**, no la misma que usa la otra app: las tablas de Django (`auth_*`, `django_*`…) chocarían. Comparten RAM, conexiones (100) y almacenamiento; el CRM usa como mucho unas 10 conexiones.
- Ojo con la **recuperación a un momento dado (PITR)**: recupera la instancia entera, con todas sus bases de datos, en una instancia nueva. Para recuperar solo el CRM, recupera en una instancia nueva y copia de ella la base de datos `estudio`.

### Crear la base de datos del CRM

Desde la *Shell* de cualquier servicio de pago de la misma región (por ejemplo el de tu otra app), con la **Internal Database URL** de la instancia:

```bash
python -c "import psycopg; psycopg.connect('PEGA_AQUÍ_LA_INTERNAL_DATABASE_URL', autocommit=True).execute('CREATE DATABASE estudio')"
```

(Sin Python a mano: `psql "INTERNAL_URL" -c "CREATE DATABASE estudio"`.) Si responde `permission denied to create database`, la instancia es anterior a octubre de 2022: pide a soporte de Render que active «multiple databases».

La `DATABASE_URL` del CRM es esa misma URL **cambiando lo que va tras la última `/` por `estudio`**:
`postgresql://USUARIO:CLAVE@dpg-xxxx-a/estudio`.

---

## Despliegue nuevo, paso a paso

1. Crea la base de datos del CRM (arriba).
2. En Render: **New → Blueprint**, elige el repositorio y la rama, deja **Blueprint Path** vacío.
3. Rellena las variables que pide Render:

   | Variable | Qué poner |
   |---|---|
   | `DATABASE_URL` | La URL interna con `/estudio` al final (arriba) |
   | `SITE_URL` | `https://ink-mels.onrender.com` (o el nombre que asigne Render) o tu dominio propio. La necesitan los enlaces de los mensajes. |
   | `PROPIETARIA_USUARIO` | El usuario con el que entrarás, por ejemplo `ink_mels`. Sin espacios. |
   | `PROPIETARIA_PASSWORD` | Su contraseña (12 caracteres o más, que no se parezca al usuario). |
   | `OPENAI_API_KEY` | Opcional. Vacío = IA desactivada. |

4. **Apply.** En *Logs*:
   1. **Build** (`build.sh`): dependencias con Python 3.13 y `collectstatic`.
   2. **Pre-deploy:** `migrate`, `createcachetable`, `inicializar_estudio` y `crear_cuenta --desde-entorno` («Cuenta de la propietaria creada: …»).
   3. **Start:** Gunicorn con `gunicorn.conf.py` (2 workers × 4 hilos). Verás dos veces «Planificador interno en marcha: mantenimiento, bandeja, avisos» (uno por worker; cada tarea corre una sola vez igualmente).
5. Comprueba que `https://<tu-servicio>/salud/` responde `ok` y entra en `/acceso/`. Acepta cuando el navegador ofrezca guardar la contraseña: la sesión dura 30 días en ese dispositivo.

Valores de `render.yaml` que quizá quieras cambiar antes de crear nada:

| Campo | Valor | Notas |
|---|---|---|
| `region` | `virginia` | La de tu instancia de Postgres. No se puede cambiar tras crear el servicio. |
| `IDIOMA` | `es` | `en` si la interfaz debe abrirse en inglés por defecto. |
| `TIME_ZONE` | `America/New_York` | Zona horaria del estudio y de las tareas programadas. |
| `disk.sizeGB` | `1` | Se puede ampliar después, nunca reducir. |
| `IA_MODELO` | `gpt-6-luna` | Comprueba el ID vigente en la documentación de OpenAI. |

**Cuentas para ayudantes** (opcional), desde la Shell del web service:

```bash
read -s CLAVE && export CLAVE   # la contraseña no se ve ni queda en el historial
python manage.py crear_cuenta --usuario ayudante --nombre "Su Nombre" --rol ayudante --password-env CLAVE
unset CLAVE
```

### Dominio propio (opcional)

1. *ink-mels → Settings → Custom Domains*: añade el dominio y configura el DNS como indica Render.
2. Cambia `SITE_URL` al dominio nuevo. Después, abre *Avisos* en cada dispositivo y vuelve a activarlos (cada dominio tiene sus propias suscripciones).

Los enlaces ya enviados con la URL `.onrender.com` siguen funcionando.

### Primeros ajustes en la app

- **Ajustes → Marca y contacto**: logotipo, teléfono e Instagram.
- **Reservas y textos** y **Consentimiento**: revisa los textos de partida (idealmente con asesoría legal).
- **Solicitudes:** copia la dirección fija de reservas (`/reserva/`, `/es/reserva/` o `/en/reserva/`) y ponla en tu bio. El catálogo, igual, en **Flash**.
- **Avisos** (campanita): «Activar avisos aquí» en tu móvil y elige la hora del resumen del día. En iPhone, antes añade la app a la pantalla de inicio desde Safari.
- Si ya tienes clientas en una hoja de cálculo: **Clientes → Importar CSV** (antes, una copia en *Ajustes → Datos y seguridad*).

---

## Pasar a la versión de ahorro

Desde la versión anterior (`ink-mels` + `ink-mels-db` + 3 cron jobs + disco de 5 GB, unos 18–19 $/mes) a esta (7,25 $/mes, o 8,25 $/mes si conservas el disco de 5 GB). Nada se pierde: `SECRET_KEY` sigue en el mismo grupo, así que las sesiones, los enlaces ya enviados y las notificaciones siguen valiendo, y la URL del servicio no cambia.

**Antes (sin cortes):**

1. En la Shell de `ink-mels`, mira cuánto ocupa el disco: `du -sh /var/data/media /var/data/copias`.
2. Revisa los requisitos de tu instancia de Postgres y crea en ella la base de datos `estudio` ([arriba](#crear-la-base-de-datos-del-crm)). Puedes hacerlo desde la Shell de `ink-mels`, que está en la misma región.

**Ventana de mantenimiento** (15–20 min, fuera de horario; lo que se guarde en la app entre los pasos 5 y 7 se perdería):

3. **Suspende los 3 cron jobs**: en cada uno, *Settings → Suspend Cron Job*.
4. **Despliega esta versión del código** (push o merge a la rama conectada). El pre-deploy aplica la migración nueva (`nucleo.0008`) en la base de datos de siempre. No sincronices todavía el Blueprint. En *Logs* debe salir «Planificador interno en marcha».
5. **Copia de los datos**, en la Shell de `ink-mels`:
   ```bash
   python manage.py copia_seguridad --solo-datos
   ```
   Anota el nombre (`/var/data/copias/copia-datos-AAAAMMDD-HHMMSS.zip`). Por si acaso, descarga también una completa desde *Ajustes → Datos y seguridad → Crear copia ahora* y guárdala cifrada fuera de Render.
6. **Cambia `DATABASE_URL`**: *ink-mels → Environment*, pon la URL interna de tu instancia con `/estudio` al final y guarda. Render redespliega y el pre-deploy crea las tablas en la base de datos nueva.
7. **Restaura los datos** en la base de datos nueva, en la Shell:
   ```bash
   python manage.py restaurar_copia /var/data/copias/copia-datos-AAAAMMDD-HHMMSS.zip --sobrescribir --si
   ```
   Debe decir «Copia restaurada: N clientes y 0 archivos» (los archivos no se tocan: siguen en el disco). Entra en la app: tendrás que iniciar sesión otra vez, con la contraseña de siempre. Comprueba clientas, citas y que se ven las fotos.
8. **Sincroniza el Blueprint** con el `render.yaml` nuevo: *Blueprints → tu Blueprint → Manual Sync*. Antes de *Apply*, revisa la lista de cambios: no debe crear recursos nuevos. Si conservas el disco de 5 GB, pon antes `sizeGB: 5` en `render.yaml` (Render no puede reducirlo). Quitar un recurso del archivo no lo borra, así que los cron jobs y la base de datos antigua siguen ahí.
9. **Borra los 3 cron jobs** (*Settings → Delete Cron Job*).
10. **Borra la base de datos antigua** al cabo de unos días, cuando estés segura (se cobra por segundo: esperar cuesta céntimos). Antes, en su página *Recovery*, crea una exportación y descárgala.

A la mañana siguiente, comprueba que «Mensajes de hoy» está preparada y que en *Ajustes → Datos y seguridad* aparece una copia `copia-datos-…`.

### Opcional: pasar el disco de 5 GB a 1 GB

Ahorra 1 $/mes. Render no puede reducir un disco: hay que **borrarlo y crear otro**, y con él se va todo lo que tenía, así que hazlo solo si `du` dice que `/var/data/media` ocupa menos de unos 250 MB (en 1 GB deben caber los archivos, dos copias completas y margen). El comando `trasladar_archivos` guarda los archivos en la base de datos mientras tanto: no salen de Render en ningún momento.

1. Descarga una copia completa (*Ajustes → Crear copia ahora*) y guárdala fuera de Render. Comprueba que el zip se abre y tiene la carpeta `archivos/`.
2. Comprueba que tu instancia de Postgres tiene sitio libre para lo que ocupa `media` (*Metrics* de la instancia).
3. En la Shell de `ink-mels`:
   ```bash
   python manage.py trasladar_archivos guardar
   ```
   Debe decir «Guardados N archivos (X MB). En la base de datos: N archivos…».
4. *ink-mels → Disks*: borra el disco y añade uno nuevo con el **mismo nombre** (`archivos`), la **misma ruta** (`/var/data`) y **1 GB**. Render redespliega.
5. En la Shell, con el disco nuevo:
   ```bash
   python manage.py trasladar_archivos recuperar
   python manage.py copia_seguridad --completa
   ```
6. Comprueba en la app que se ven las fotos, las firmas y los PDF de consentimiento. Si todo está bien:
   ```bash
   python manage.py trasladar_archivos borrar
   ```
7. Deja `sizeGB: 1` en `render.yaml`.

---

## Operación

### Acceso

- **Olvidaste la contraseña:** desde la Shell, `python manage.py changepassword <usuario>`.
- **Añadir a alguien:** `crear_cuenta` desde la Shell (arriba).
- **Quitar a alguien:** desde la Shell, `python manage.py shell -c "from apps.cuentas.models import Usuario; Usuario.objects.filter(usuario='ayudante').update(is_active=False)"`.
- **Demasiados intentos fallidos:** el acceso se bloquea unos minutos por usuario e IP (`ACCESO_MAX_FALLOS_*`). Basta con esperar.

### Tareas programadas

- Cada ejecución queda en la tabla `nucleo_ejecucionprogramada` (tarea, periodo, si fue bien y su salida) y en *Logs* («Tarea bandeja (2026-12-09): ok»). Se guarda el último mes.
- Si el servicio estaba parado a la hora de una tarea (un despliegue), se hace en cuanto vuelve. Si falla, se reintenta a los 15 minutos, hasta 3 veces. Si falla la copia, la propietaria recibe un aviso.
- Lanzarlas a mano, desde la Shell: `python manage.py tareas_diarias`, `copia_seguridad`, `limpiar_archivos` o `enviar_avisos`.
- `PLANIFICADOR=0` en *Environment* lo apaga.

### Disco

- *Ajustes → Datos y seguridad* muestra cuánto ocupa. La propietaria recibe un aviso (una vez por semana) cuando pasa del 80 % (`DISCO_AVISO_PORCENTAJE`).
- Ampliarlo: *ink-mels → Disks → Size*. Sin cortes, pero no se puede volver atrás.
- Las fotos se guardan a 2560 px como máximo en JPEG: unos 0,5–1 MB cada una.

### Copias de seguridad

- **De la app:** cada noche una copia **de datos** (`copia-datos-…zip`, solo la base de datos; se guardan 14) y, una vez por semana, una **completa** (`copia-…zip`, con fotos, firmas y PDFs; se guardan 2). Si una completa no cabe, se hace la de datos y llega el aviso de disco. Se descargan en *Ajustes → Datos y seguridad* confirmando con tu contraseña; *Crear copia ahora* hace una completa.
- **Disco:** Render hace un snapshot diario y lo guarda 7 días (*Disk → Snapshots*).
- **Base de datos (Render):** recuperación a un momento dado y exportaciones lógicas desde *Recovery* de tu instancia.
- **Restaurar una copia de la app:** desde la Shell, `python manage.py restaurar_copia /var/data/copias/<archivo>.zip --sobrescribir`. Una copia de datos restaura la base de datos y deja los archivos del disco como están.
- Descarga una copia completa al mes y guárdala cifrada fuera de Render: las copias de la app viven en el mismo disco que los archivos.

### Despliegues

Cada push a la rama redespliega. Con disco hay unos segundos sin servicio porque Render para la instancia vieja antes de arrancar la nueva, y el servicio no puede escalar a varias instancias. Las migraciones se aplican solas en el pre-deploy. No hace falta sincronizar el Blueprint si `render.yaml` no cambia.

### Si tu Blueprint conserva los nombres antiguos (`tinta-*`)

Render identifica cada recurso por su nombre: si sincronizas con nombres nuevos, crearía recursos nuevos. En un despliegue que ya tiene datos, deja en `render.yaml` los nombres antiguos del servicio y del grupo de variables (la marca que ven las clientas sale de *Ajustes*, no del nombre del servicio).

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
| `SECRET_KEY` | grupo | generada; no la cambies (firma sesiones, enlaces y notificaciones) |
| `TAREAS_SECRETO` | grupo | generada; opcional, solo para disparar tareas desde fuera (`POST /interno/tareas/…`) |
| `IDIOMA` | grupo | `es` o `en`: idioma por defecto de la interfaz |
| `TIME_ZONE`, `REGION_TELEFONO`, `MONEDA`, `SIMBOLO_MONEDA` | grupo | `America/New_York`, `US`, `USD`, `$` |
| `IA_MODELO`, `IA_LIMITE_MENSUAL` | grupo | modelo de OpenAI y tope mensual |
| `PROXIES_DE_CONFIANZA` | grupo | `1` |
| `DATABASE_URL` | web | URL interna de tu instancia, con `/estudio` al final |
| `SITE_URL` | web | URL pública |
| `PROPIETARIA_USUARIO`, `PROPIETARIA_PASSWORD` | web | cuenta de la propietaria que crea el pre-deploy si no existe |
| `PROPIETARIA_NOMBRE` | web | opcional: nombre que muestra la app (si no, el usuario) |
| `SESION_HORAS` | web | opcional: duración de la sesión, `720` (30 días) por defecto |
| `MEDIA_ROOT`, `COPIAS_ROOT` | web | `/var/data/media`, `/var/data/copias` |
| `COPIAS_A_CONSERVAR`, `COPIAS_COMPLETAS_A_CONSERVAR` | web | opcionales: `14` copias de datos y `2` completas |
| `DISCO_AVISO_PORCENTAJE` | web | opcional: `80` |
| `PLANIFICADOR` | web | opcional: `0` apaga las tareas programadas |
| `OPENAI_API_KEY` | web | opcional |
| `VAPID_PRIVATE_KEY`, `VAPID_CONTACTO` | grupo | opcionales: clave propia de notificaciones push y contacto `mailto:` |

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| Nadie puede entrar | No hay ninguna cuenta: en los logs del pre-deploy aparece «No hay ninguna cuenta…». Define `PROPIETARIA_USUARIO` y `PROPIETARIA_PASSWORD` y redespliega, o usa `crear_cuenta` en la Shell. |
| El pre-deploy falla en `crear_cuenta` | `PROPIETARIA_PASSWORD` vacía, demasiado corta, demasiado común o parecida al usuario, o el usuario tiene espacios. El log dice cuál. |
| El pre-deploy falla en `migrate` con `could not connect` | `DATABASE_URL` mal puesta, o la instancia está en otra región (la URL interna solo funciona en la misma). |
| `database "estudio" does not exist` | Falta crear la base de datos del CRM en la instancia ([arriba](#crear-la-base-de-datos-del-crm)). |
| «Usuario o contraseña incorrectos» con la contraseña buena | Si la cambiaste en *Mi cuenta*, vale la nueva. Si no la recuerdas: `changepassword` en la Shell. |
| `ImproperlyConfigured: SECRET_KEY…` | Falta el grupo `ink-mels-comun` en el servicio. |
| No se prepara «Mensajes de hoy» o no llega el resumen | En *Logs*, busca «Planificador interno en marcha» y «Tarea … ERROR». Si no aparece el planificador: `PLANIFICADOR=0` en *Environment*, o el `startCommand` no lleva `-c gunicorn.conf.py`. El resumen solo se envía si hay algo pendiente, y como mucho 3 h después de la hora elegida. |
| Las tareas se hacen dos veces | Siguen activos los cron jobs de la versión anterior: bórralos. |
| Aviso «El disco del servidor se está llenando» | Amplía el disco en *Disks*. |
| No llegan las notificaciones | En *Avisos*, pulsa «Probar». Si dice que no se pudo: desactívalos y vuelve a activarlos en ese dispositivo; en iPhone, la app debe estar en la pantalla de inicio. |
| Los enlaces de los mensajes apuntan a otro sitio | `SITE_URL` mal puesta. |
| `DisallowedHost` | El dominio no coincide con `SITE_URL`; añade otros en `ALLOWED_HOSTS`. |
