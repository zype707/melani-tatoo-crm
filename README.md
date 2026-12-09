# ink_mels · CRM del estudio de tatuaje

CRM completo de **ink_mels**, el estudio de una tatuadora que trabaja sola. Cubre agenda, fichas de clientes, consentimientos firmados, mensajería, finanzas, catálogo flash y un asistente de IA.

El centro del producto son los **mensajes**. Cada día prepara el trabajo de mensajería: recordatorios, cuidados, retoques, cumpleaños, aniversarios del tatuaje, campañas y reactivaciones. La tatuadora los revisa, los edita si quiere y los envía con un toque por WhatsApp o SMS desde su móvil. **Nunca se envía nada automáticamente.**

| Escritorio | Móvil |
|---|---|
| ![Hoy](docs/capturas/escritorio-hoy.png) | ![Hoy en móvil](docs/capturas/movil-hoy.png) |
| ![Mensajes de hoy](docs/capturas/escritorio-mensajes.png) | ![Mensajes en móvil](docs/capturas/movil-mensajes.png) |

Más capturas en [`docs/capturas/`](docs/capturas/). Todos los datos que aparecen son ficticios y se generan con `seed_demo`.

---

## Índice

1. [Resumen](#1-resumen)
2. [Mapa de pantallas](#2-mapa-de-pantallas)
3. [Funcionalidades](#3-funcionalidades)
4. [Decisiones de diseño](#4-decisiones-de-diseño)
5. [Arquitectura](#5-arquitectura)
6. [Modelo de datos](#6-modelo-de-datos)
7. [Seguridad](#7-seguridad)
8. [Guía estética](#8-guía-estética)
9. [Instalación local](#9-instalación-local)
10. [Variables de entorno](#10-variables-de-entorno)
11. [Despliegue en Render paso a paso](#11-despliegue-en-render-paso-a-paso)
12. [Cuentas y acceso](#12-cuentas-y-acceso)
13. [Uso diario](#13-uso-diario)
14. [Tareas programadas](#14-tareas-programadas)
15. [Copias de seguridad y restauración](#15-copias-de-seguridad-y-restauración)
16. [Privacidad y protección de datos](#16-privacidad-y-protección-de-datos)
17. [Asistente de IA](#17-asistente-de-ia)
18. [Pruebas y calidad](#18-pruebas-y-calidad)
19. [Limitaciones conocidas](#19-limitaciones-conocidas)
20. [Hoja de ruta](#20-hoja-de-ruta)

---

## 1. Resumen

| | |
|---|---|
| **Para quién** | Una tatuadora autónoma en Orlando, Florida (EE. UU.). Interfaz bilingüe **español / inglés** (selector ES/EN). |
| **Stack** | Django 6.1 · PostgreSQL 17 · plantillas en servidor + HTMX 2 · CSS propio (sin Node ni build) |
| **Servidor** | Gunicorn + WhiteNoise, desplegado en Render (plan de pago) con Blueprint (`render.yaml`) |
| **Seguridad** | Acceso con usuario y contraseña (sin registro público), Argon2, bloqueo de accesos, CSP estricta sin scripts inline |
| **Integraciones** | Solo la API de OpenAI, para el asistente (opcional) |
| **Mensajes** | Enlaces `wa.me` y `sms:`, o copiar. Cada envío queda registrado. |
| **Ayuda** | Tutorial «Cómo usar» integrado, ayuda de cada pantalla (botón **?**), explicación de cada botón y lista de primeros pasos |
| **Calidad** | 366 pruebas (pytest), ruff sin avisos, contraste WCAG AA verificado por script |

## 2. Mapa de pantallas

```
Acceso (usuario + contraseña, la guarda el navegador)
│
├─ Hoy (panel)               resumen del día, avisos, gráficos de ingresos y citas, visitas a tus enlaces
│   └─ Visitas a tus enlaces entradas y personas únicas de reserva y catálogo, por periodo
├─ Agenda                    día · semana · mes · lista
│   ├─ Cita (detalle)        estado, pagos, señal, notas, enlace para la clienta, cierre de sesión
│   ├─ Nueva / editar cita
│   ├─ Lista de espera
│   └─ Horario y tipos       horario laboral, bloqueos y vacaciones, tipos de cita
├─ Mensajes
│   ├─ Hoy (bandeja)         vista previa editable · WhatsApp · SMS · Copiar · Posponer · Descartar · Marcar enviado
│   ├─ Historial
│   ├─ Campañas              segmento → recuento → envío escalonado por días
│   ├─ Fechas destacadas     reglas (fija, n-ésimo día, último, viernes 13, única)
│   ├─ Cuidados              secuencia día 1 · día 3 · semana 2 · retoque (~30 días)
│   └─ Plantillas            variables, vista previa en vivo
├─ Clientes
│   ├─ Importar CSV          subir → vista previa fila a fila → confirmar (solo propietaria)
│   ├─ Ficha                 contacto, salud, promociones, tatuajes, línea de tiempo, notas, consentimientos
│   ├─ Tatuaje               fotos (referencia / resultado / cicatrizado), sesiones, retoque · eliminar con todo
│   ├─ Consentimiento        modo quiosco: la clienta firma con el dedo → PDF
│   └─ Exportar · Anonimizar · Eliminar (resumen de lo que se borra → un clic)
├─ Solicitudes               bandeja de reservas públicas, triaje con IA, aprobar → convertir en cita
├─ Flash                     catálogo de diseños (disponible / reservado / vendido)
├─ Finanzas                  ingresos, gastos, balance mensual, CSV
├─ Asistente IA              búsqueda en lenguaje natural, ideas de retención
├─ Ajustes                   estudio, reservas, textos legales, retención, IA, datos y copias, auditoría
├─ Mi cuenta                 nombre, contraseña, enlace a tu panel de redes sociales, ayudas
└─ Cómo usar                 tutorial, primeros pasos, qué hace cada botón, preguntas frecuentes, glosario

Páginas públicas del estudio (dirección fija, estética de la landing):
  /reserva/      formulario de solicitud de reserva (idioma del navegador)
  /es/reserva/   … siempre en español        /en/reserva/   … siempre en inglés
  /catalogo/     catálogo flash público, opcional (idioma del navegador)
  /es/catalogo/  … siempre en español        /en/catalogo/  … siempre en inglés

Páginas personales (sin cuenta, con token; en el idioma de la clienta, ?lang=es|en para cambiarlo):
  /c/<token>/   la clienta confirma, cancela o pide cambiar su cita
  /d/<token>/   la clienta completa los datos que faltan en su ficha

Los enlaces antiguos /r/<token>/ y /f/<token>/ redirigen a las direcciones fijas.
```

En **móvil** hay una barra inferior (Hoy · Agenda · Mensajes · Clientes · Más) y el botón **?** arriba. En **escritorio** hay una barra lateral con **Ayuda** y **Cómo usar** abajo. Si guardaste el enlace de tus redes en *Mi cuenta*, sale en el menú (y como icono en la barra superior del móvil) y se abre en otra pestaña.

Atajos de teclado: <kbd>/</kbd> buscar · <kbd>n</kbd> nueva cita · <kbd>c</kbd> nuevo cliente · <kbd>h</kbd> Hoy · <kbd>a</kbd> agenda · <kbd>m</kbd> mensajes · <kbd>?</kbd> ayuda de la pantalla.

## 3. Funcionalidades

### Agenda
- **Vistas:** día, semana, mes y lista. La vista elegida se recuerda.
- **Tipos de cita** configurables, con duración, color y señal sugerida. Hay 4 de serie: Consulta, Sesión, Sesión larga y Retoque.
- **Estados:** solicitada, confirmada, realizada, cancelada y no-show.
- **Solapes imposibles:** los impide una restricción de exclusión de PostgreSQL (`tstzrange`), no solo la validación del formulario. Así se evitan también las carreras entre dos pestañas.
- **Horario laboral** con dos tramos por día, bloqueos (vacaciones, convenciones…) y aviso si una cita cae fuera de horario.
- **Señales y pagos** por cita, con devolución. Los métodos son efectivo, tarjeta, Zelle, Venmo, Cash App, PayPal, transferencia y otro.
- **Lista de espera:** al cancelar una cita, se sugieren las clientes de la lista que encajan con el hueco y se puede ofrecérselo con un mensaje ya preparado.
- **Enlace único por cita**, con caducidad. La clienta confirma, cancela o pide cambiar la fecha sin crear cuenta. Las peticiones de cambio aparecen como aviso en Hoy y en la agenda.
- **Cierre de sesión:** registra el pago, las notas y si el tatuaje queda terminado. Si el tipo de cita lo indica, arranca la secuencia de cuidados.

### Solicitudes de reserva
- Página pública con **dirección fija** (`/reserva/`, `/es/reserva/`, `/en/reserva/`): la versión sin idioma detecta el del navegador (si no es español ni inglés, inglés); las otras dos fijan el idioma, para enlazarlas desde la landing o el funnel o mandárselas a cada clienta en el suyo. Abrir o cerrar la agenda no cambia la dirección.
- Con la **estética de la landing** (monocromo «papel con tinta viva»: tarjetas bento sobre un fondo de tinta líquida WebGL que reacciona al cursor, al clic y al scroll; Inter Tight, UnifrakturMaguntia y JetBrains Mono), igual que el catálogo y las páginas de cita y datos. Respeta `prefers-reduced-motion`.
- Quien la rellena elige en qué idioma quiere que le escriban; su ficha nace con ese idioma.
- Imágenes de referencia (hasta 5 de 8 MB) y comprobación de edad.
- Protegida con honeypot, sello de tiempo firmado, límite por IP y límite global diario.
- La bandeja «Solicitudes» permite aprobar, convertir en cita, rechazar o marcar como spam. El spam se purga con sus imágenes.
- Al convertir una solicitud se crea o vincula la clienta (detecta duplicados por teléfono o email). El tatuaje se crea con las imágenes de referencia copiadas.
- Opcionalmente, un **triaje con IA** sugiere estilo, tamaño, sesiones, dudas que preguntar y prioridad.
- **Estadísticas de los enlaces** (*Visitas a tus enlaces*, `/visitas/`): entradas (cada vez que se abre la página) y **personas únicas** del enlace de reservas y del catálogo, por periodo (7, 30, 90 días o todo), con gráfico por días/semanas/meses, entradas por persona y cuántas acabaron enviando una solicitud. Resumen de 30 días en *Hoy*, en *Solicitudes* y en *Flash*.
  - Cada visitante se reconoce con una cookie propia y opaca (`ink_visitante`, 1 año). Si el navegador no guarda cookies, se usa una huella de IP + navegador con la clave secreta. En la base de datos solo queda una segunda huella (HMAC): ni la IP ni la cookie.
  - No cuentan la artista con la sesión iniciada (botón «Ver»), los robots ni las vistas previas de Instagram, WhatsApp, etc. Se guarda una fila por enlace, día y visitante (`VisitaEnlace`), así que la tabla crece poco.

### Clientes
- **Ficha:** datos de contacto con teléfono normalizado a E.164, fecha de nacimiento con edad mínima configurable, canal preferido (WhatsApp o SMS), **idioma preferido** (español o inglés; inglés por defecto), bloqueo de contacto, notas privadas y etiquetas libres.
- **Idioma por clienta:** decide en qué idioma se le preparan los mensajes y ve sus páginas (cita, datos, consentimiento). Se cambia en un clic desde la ficha (sus mensajes pendientes no editados se rehacen en el nuevo idioma), se filtra en la lista, se importa con la columna `idioma`/`language` y la propia clienta lo elige al pedir cita o al completar sus datos. En la ficha, «Sus enlaces» da la página de reservas y el catálogo ya en su idioma.
- **Consentimiento de marketing** con fecha y origen (presencial, formulario, verbal…), historial de cambios y baja con un clic. Al dar de baja, los mensajes promocionales pendientes se descartan.
- **Datos de salud:** alergias, medicación, anticoagulantes, diabetes, epilepsia, problemas cardíacos, embarazo o lactancia, piel y otros. Generan un aviso destacado en la ficha y en la cita.
- **Consentimiento informado digital:** modo quiosco a pantalla completa. La clienta revisa sus datos, responde el cuestionario de salud y firma con el dedo. Se genera un PDF con el texto exacto de la versión vigente, la firma y su huella SHA-256. Se registra quién firmó, cuándo y desde qué IP.
- **Tatuajes:** zona, estilo, tamaño, sesiones y precio. Las fotos se clasifican como referencia, resultado o cicatrizado. Se registra el retoque y la fecha de aniversario.
- **Línea de tiempo:** citas, pagos, mensajes, notas y consentimientos en un solo hilo.
- **Borrado sencillo** (papelera en la cabecera de la ficha y del tatuaje): una pantalla de confirmación enseña qué se va a borrar (tatuajes, fotos, citas pendientes, mensajes, solicitudes, consentimientos) y se borra con un clic, archivos incluidos (`apps/clientes/borrado.py`).
  - **Tatuaje:** se van sus fotos, sus sesiones en la agenda, sus mensajes (cuidados, recordatorios) y la solicitud de la que salió. La ficha y sus consentimientos no se tocan.
  - **Ficha (solo propietaria):** se va todo lo suyo, también los enlaces de sus citas y su nombre en la auditoría.
  - **Cobros:** por defecto se quedan en Finanzas sin nombre (las cuentas cuadran); una casilla los borra también.
  - **Consentimientos en plazo legal:** por defecto se guardan en una ficha oculta sin ningún otro dato y la tarea nocturna la borra al vencer el plazo; una casilla los borra ya (queda en la auditoría).
- **Derechos sobre los datos:**
  - Exportar la ficha completa en un zip con JSON, fotos y PDFs.
  - Anonimizar: borra los datos personales y conserva el historial (citas, importes) y los consentimientos retenidos por ley. Pide escribir el nombre completo.
  - Eliminar: el borrado sencillo de arriba.
- **Importación por lotes desde CSV** (*Clientes → Importar CSV*, solo propietaria), pensada para traer todas las clientas existentes antes de empezar:
  - Acepta lo que exportan Excel, Google Sheets, Numbers u otro CRM: UTF-8 (con o sin BOM) o Windows-1252, separador `,` `;` tabulador o `|` (se detecta solo) y títulos de columna en español o inglés, con o sin tildes (`Teléfono`, `phone`, `móvil`…). Hay una **plantilla descargable** en el idioma de la interfaz.
  - Columnas: `nombre` (o `nombre_completo`), `apellidos`, `telefono`, `email`, `instagram`, `fecha_nacimiento`, `canal_preferido`, `origen`, `etiquetas`, `notas`, `acepta_promociones`, `no_contactar` y `cliente_desde` (conserva la antigüedad).
  - **Ninguna columna es obligatoria y las celdas pueden ir vacías:** cada fila necesita, como mínimo, el nombre *o* un dato de contacto. Las fichas sin nombre se guardan como «Sin nombre · (407) 555-0123» (y los mensajes dicen «¡Hola!» en vez de «¡Hola {nombre}!»); las que no tienen contacto se guardan con un aviso. Solo da error una fila sin nombre ni contacto. Las filas sin nada en las columnas reconocidas se saltan.
  - **Plantilla vacía** (`nombre_completo,telefono`, botón «Plantilla vacía (nombre y teléfono)», también en `docs/plantilla-clientes-vacia.csv`) para quien solo tiene nombres y teléfonos, además de la plantilla completa con ejemplos. Con `nombre_completo`, «Ana López» se separa en nombre y apellidos (y los mensajes dicen «¡Hola Ana!»). Al reimportar con «completar», una ficha que entró sin nombre recibe el nombre del archivo nuevo.
  - **Nada se guarda sin confirmar:** primero se ve una vista previa fila a fila (nuevas, ya existentes y con errores, con el motivo). Las filas con error se descargan en un CSV para corregirlas y volver a subirlas.
  - **Sin duplicados:** quien ya existe (mismo teléfono normalizado o email) se omite o, si se elige, solo se completan sus datos vacíos. También se detectan repeticiones dentro del archivo.
  - **Consentimiento con origen:** un «sí» en `acepta_promociones` solo se registra si se indica cómo se obtuvo (queda en su historial); si no, se importan sin promociones.
  - Todo en una transacción (5.000 fichas en ~1 s), con etiqueta opcional para el lote y registro en la auditoría. Límites: 2 MB y 5.000 filas por archivo.
  - Al terminar, si hay fichas sin nombre o sin cumpleaños, ofrece crear una **campaña para pedirles sus datos** (ver abajo).
- **Completar datos (fichas incompletas):** cada clienta puede rellenar su propia ficha desde un **enlace personal** (`/d/<token>/`, 256 bits, caduca a los 60 días). La página solo pide lo que falta (nombre, apellidos, teléfono, email, Instagram, cumpleaños), deja elegir el canal y apuntarse o darse de baja de promociones (queda registrado con origen «Enlace para completar sus datos»). **Nunca sobrescribe** lo que ya está guardado, así un enlace reenviado no sirve para cambiar los datos de nadie. Al guardar se añade una nota a su historial y llega un aviso (ver *Notificaciones*). Se pide de tres formas:
  - botón **«Pedirle sus datos»** en la ficha (prepara el mensaje y abre WhatsApp/SMS);
  - **campaña** con los segmentos «Les faltan datos» (sin nombre o sin cumpleaños) o «Sin nombre» y la plantilla «Completa tus datos» (`{enlace_datos}`): **no es promocional**, así que llega también a quien no aceptó promociones, nunca a quien pidió «no contactar»;
  - **sugerencia diaria** en «Mensajes de hoy» (ver *Generadores diarios*).
  - Filtro «Datos incompletos» en Clientes y tarjeta «Fichas incompletas» en Hoy.

### Mensajería
- **Plantillas en español e inglés:** cada plantilla tiene un texto por idioma y a cada clienta le llega el suyo (si falta, el otro, y la bandeja lo marca). Las variables salen en su idioma: fechas, zona, cuidados, tipo de cita y `{enlace_reserva}` / `{enlace_catalogo}` con `/es/…` o `/en/…`.
- **Plantillas** con variables (`{nombre}`, `{fecha_cita}`, `{hora_cita}`, `{enlace_cita}`, `{enlace_reserva}`, `{enlace_catalogo}`, `{enlace_datos}`, `{tatuaje}`, `{aniversario}`, `{estudio}`, `{artista}`…). Las variables se validan, hay vista previa en vivo y una plantilla predeterminada por categoría. Vienen 22 plantillas de serie (la de «Completar datos» se crea también en estudios ya desplegados, en el pre-deploy). Si la clienta no tiene nombre, `{nombre}` desaparece limpiamente («¡Hola!»).
- **«Mensajes de hoy»:**
  - Bandeja diaria agrupada y filtrable por categoría, con prioridad.
  - Cada mensaje tiene vista previa editable y los botones WhatsApp, SMS/RCS, Copiar, Posponer, Descartar y Marcar enviado.
  - Al pulsar WhatsApp o SMS se abre la app con el texto ya escrito (el que esté en pantalla, aunque se haya editado). El envío queda registrado.
  - Se puede deshacer.
- **Generadores diarios:**
  - Recordatorios de cita (N días antes, configurable).
  - Cuidados: día 1, día 3 y semana 2.
  - Oferta de retoque a los ~30 días.
  - Cumpleaños y aniversarios del tatuaje.
  - Reactivación de clientes inactivos, con cupo diario.
  - **Peticiones de datos** (`generar_datos`): cada día sugiere escribir a unas pocas clientas con la ficha incompleta (Ajustes › Retención › «Peticiones de datos por día», 3 por defecto, 0 = desactivado). Primero las fichas sin nombre, luego las más antiguas; se salta a quien tiene una cita próxima y no repite con la misma clienta antes de 120 días.
  - Fechas destacadas y campañas.
- **Fechas destacadas** editables. Hay 9 de serie adaptadas a EE. UU.: Año Nuevo, San Valentín, Día de la Madre (2.º domingo de mayo), Día del Padre (3.er domingo de junio), Día Nacional del Tatuaje (17 de julio), Halloween, Acción de Gracias (4.º jueves de noviembre), Navidad y Viernes 13 (desactivado).
- **Segmentos automáticos:** inactivos, en riesgo, proyectos a medias, VIP, nuevos del mes, cumplen este mes, todos, **les faltan datos** y **sin nombre**.
- **Campañas escalonadas:** se elige el segmento, se ve el recuento en vivo y se reparte el envío en N mensajes por día hasta la fecha límite.
- **Respeto absoluto del consentimiento y del canal.** La comprobación se hace tres veces:
  - al **generar** el mensaje;
  - al **mostrarlo**: si la clienta retiró el permiso, desaparece de la bandeja;
  - al **enviarlo**: el servidor rechaza marcar como enviado un mensaje no permitido.

  Los promocionales solo van a clientes con consentimiento. Los de servicio (recordatorios, cuidados) no lo necesitan. Las clientes bloqueadas o anonimizadas nunca reciben nada.
- **Idempotencia:** cada mensaje tiene una clave única (`tipo:objeto:fecha`). Ejecutar la tarea diaria dos veces no duplica nada.

### Notificaciones
- **Avisos al momento** con notificaciones push estándar (Web Push con VAPID, cifradas de extremo a extremo) en Android, ordenador y iPhone/iPad (iOS 16.4+, con la app añadida a la pantalla de inicio):
  - **solicitud de reserva nueva** (nombre y resumen de la idea);
  - la clienta **confirma**, **cancela** (con recordatorio de que hay un hueco que ofrecer) o **pide cambiar** su cita desde su enlace;
  - una clienta **completa sus datos** desde su enlace;
  - **avisos del sistema** solo para la propietaria: la copia de seguridad nocturna falló, un generador de la bandeja falló o se alcanzó el límite mensual de IA.
- **Resumen del día** a la hora que elija cada usuaria (7:00–22:00): citas de hoy (y la primera), mensajes por enviar (cuántos para pedir datos y de reactivación), solicitudes nuevas y citas sin confirmar. Solo si hay algo. Lo envía cada hora la tarea «avisos» del planificador interno.
- **Centro de avisos** (campanita, `/notificaciones/`) con los últimos avisos y número de no vistos; ahí se activa cada dispositivo, se prueba, se eligen qué avisos llegan, la hora del resumen y **ocultar nombres en la pantalla de bloqueo**. Lista de dispositivos con opción de quitar.
- Sin configuración: la clave VAPID se deriva de `SECRET_KEY`. Las suscripciones caducadas (404/410) se borran solas; al cerrar sesión, el navegador se da de baja; si cambia la clave, los navegadores se vuelven a suscribir al abrir la app. Solo se aceptan servicios push conocidos (FCM, Mozilla, Apple, Windows). El envío nunca bloquea ni rompe la acción que lo provoca (va en un hilo aparte en la web).

### Panel, finanzas y catálogo
- **Hoy:**
  - Próxima cita, citas de hoy y de la semana, mensajes pendientes, solicitudes nuevas e ingresos del mes frente al mismo tramo del mes anterior.
  - Avisos de cambios pedidos.
  - Tasa de no-show y tasa de retorno.
  - Próximos cumpleaños y próxima fecha destacada.
  - «Tus enlaces · 30 días»: entradas y personas únicas del enlace de reservas y del catálogo.
  - Gráficos SVG propios.
- **Finanzas** (solo propietaria):
  - Ingresos (pagos de citas y ventas sueltas), gastos por categoría y balance mensual con gráfico de 12 meses.
  - Exportación CSV protegida contra inyección de fórmulas y auditada.
- **Flash:**
  - Catálogo con imagen, precio, tamaño, zona sugerida y estado (disponible, reservado o vendido). Los diseños pueden ser repetibles.
  - La página pública es opcional y tiene dirección fija (`/catalogo/`, `/es/catalogo/`, `/en/catalogo/`); publicarla u ocultarla no la cambia. Cada diseño puede tener título y descripción en inglés. Desde un diseño se puede pedir cita, lo que rellena la solicitud.

### Ayuda integrada
Pensada para que alguien sin experiencia pueda usar la app desde el primer día, sin manual aparte:
- **Cómo usar** (`/ayuda/`): tutorial por capítulos (lo básico, el día a día en 5 minutos, preparar el estudio, clientes e importación, agenda, mensajes, fidelización, reservas, consentimiento, flash, finanzas, IA y copias), con buscador, preguntas frecuentes, glosario y atajos. Los botones citados se dibujan igual que en pantalla para reconocerlos.
- **Primeros pasos:** lista de configuración inicial con progreso, en el tutorial y en *Hoy* hasta completarla u ocultarla. Lo que la app puede comprobar (clientes, primera cita, enlace de reservas, primer mensaje…) se marca solo; el resto se marca a mano.
- **Ayuda de cada pantalla:** el botón **?** (o la tecla <kbd>?</kbd>) abre un panel con qué hace cada botón de esa pantalla, consejos y atajos.
- **Explicación de cada botón** al pasar el ratón o llegar con el teclado (`data-ayuda`; también como descripción accesible para lectores de pantalla).
- **Pistas** cortas arriba de cada pantalla que se cierran con «Entendido» o se apagan todas desde *Mi cuenta*; se pueden volver a mostrar.
| Tutorial «Cómo usar» | Importación CSV (vista previa) | Ayuda de una pantalla |
|---|---|---|
| ![Tutorial](docs/capturas/escritorio-tutorial.png) | ![Importar clientes](docs/capturas/escritorio-importar.png) | ![Ayuda en móvil](docs/capturas/movil-ayuda.png) |

- Una sola fuente: `apps/nucleo/ayuda.py`. Las pruebas comprueban que las pantallas principales tienen ayuda, que los botones citados existen y que todo está traducido al inglés. La ayudante no ve lo que es solo de la propietaria.

### Extras
- **Dictado por voz** en las notas y los textos largos (Web Speech API del navegador, `es-US`).
- **Acceso directo a tus redes:** en *Mi cuenta* se guarda el enlace del panel de redes sociales (Meta Business Suite, Later, Metricool…) y un nombre opcional. Aparece en el menú lateral, en la barra superior del móvil y en «Más», y se abre en una pestaña nueva (`rel="noopener noreferrer"`). Solo se aceptan direcciones `http(s)`; cada cuenta tiene el suyo.
- **PWA instalable:** manifiesto, iconos, service worker y página sin conexión. El service worker **no** guarda en caché páginas con datos personales.
- **Exportación total** (zip con JSON y archivos) y **copias de seguridad** descargables. Ambas piden repetir la contraseña.
- **Registro de auditoría:** accesos, fallos, bloqueos, cambios de contraseña, exportaciones, borrados, anonimizaciones, acceso a documentos, cambios de ajustes, tareas y uso de IA.
- **Ajustes del estudio:** marca y logo, datos de contacto, reservas, edad mínima, textos legales (consentimiento con versionado, privacidad, política de señales, cuidados), retención y parámetros de mensajería y de IA.

## 4. Decisiones de diseño

| Decisión | Por qué |
|---|---|
| **Envío manual por enlaces `wa.me` / `sms:`** | Sin coste por mensaje, sin cuentas de empresa ni riesgo de bloqueo. Los mensajes salen de su número personal, con su voz. El canal está desacoplado en `apps/mensajeria/canales.py`, así que la API oficial de WhatsApp se puede añadir después sin tocar la bandeja. |
| **Plantillas de servidor + HTMX, sin build** | Una persona puede mantenerlo. Sin Node, sin bundler, sin dependencias de frontend salvo HTMX (servido desde el propio dominio). |
| **CSP sin `unsafe-inline` en scripts ni estilos** | Todo el JS vive en archivos estáticos y se activa con atributos `data-*`. Una inyección de HTML no puede ejecutar código. |
| **Una sola instancia con disco persistente** | Las fotos, firmas y PDFs son privados y no pueden ir a un CDN público. Para un estudio con una usuaria, un disco con snapshots diarios es más sencillo y barato que un almacenamiento de objetos. |
| **Planificador interno en vez de cron jobs** | Los cron jobs de Render no pueden montar el disco y cada uno cuesta como mínimo 1 $/mes. El web service ya está siempre encendido y tiene el disco: un hilo en cada worker de Gunicorn ejecuta las tareas a su hora, y una fila única por tarea y periodo en la base de datos garantiza que cada una corre una sola vez (ver §14). |
| **Tokens personales guardados como hash** | Si alguien leyera la base de datos, no podría reconstruir los enlaces de las clientas (cita, datos). La página de reservas y el catálogo no usan token: son públicos por diseño y tienen dirección fija, para ponerla una vez en la bio, la landing o el funnel. |
| **La IA propone, ella aprueba** | Ningún texto de la IA se envía ni se guarda solo. Siempre acaba en un campo editable. |
| **Interfaz bilingüe, contenido en el idioma de cada clienta** | Cada persona elige ES/EN para la interfaz (cookie). Cada clienta tiene su idioma en la ficha (`Cliente.idioma`, inglés por defecto; lo elige ella al pedir cita o al completar sus datos): sus mensajes, variables como `{fecha_cita}` o `{enlace_reserva}`, sus páginas de cita y de datos y el PDF de consentimiento salen en él, aunque quien los revisa use la interfaz en otro. Las plantillas y los textos del estudio (bienvenida, señas, cuidados, privacidad, consentimiento) se guardan en los dos idiomas (`campo` en español, `campo_en` en inglés); si falta uno se usa el otro. Las cadenas de la interfaz en español son los `msgid` y el inglés vive en `locale/en`. |
| **Edad mínima 18 por defecto** | En Florida, los menores de 16 no pueden tatuarse (salvo excepciones médicas) y los de 16–17 necesitan presencia y consentimiento notarial de un progenitor. Para simplificar y reducir riesgos, el valor por defecto es 18, configurable hasta un mínimo de 16. |

## 5. Arquitectura

```
estudio/            configuración (settings base/dev/test/prod, urls, wsgi, formatos)
apps/
  nucleo/           ajustes, auditoría, tokens, límites, imágenes, archivos privados, exportación,
                    copias, limpieza, gráficos SVG, PWA, endpoint de tareas, comandos de sistema
  cuentas/          usuaria, acceso con usuario y contraseña, bloqueo por intentos, crear_cuenta
  clientes/         ficha, salud, tatuajes, fotos, notas, consentimiento firmado, exportar/anonimizar
  agenda/           tipos, citas, horario, bloqueos, lista de espera, solicitudes públicas
  mensajeria/       plantillas, variables, canales, segmentos, generadores, bandeja, campañas
  finanzas/         pagos, gastos, resumen, CSV
  catalogo/         diseños flash y página pública
  ia/               proveedor OpenAI, privacidad (minimización), funciones, búsqueda → ORM
  panel/            pantalla «Hoy»
templates/          plantillas (parciales HTMX con {% partialdef %})
static/             css/app.css, js/ (sin build), vendor/htmx, fuentes autoalojadas, iconos SVG
scripts/            contraste.py (WCAG), generar_iconos.py, capturar.py (capturas de desarrollo)
```

- **Capa de canales** (`apps/mensajeria/canales.py`): `Canal` abstracto con `WhatsAppEnlace`, `SMSEnlace` y `Copia`, más un registro por clave (`whatsapp_link | sms_link | copia`). La bandeja pide `acciones_para(cliente, texto)` y pinta lo que reciba.
- **Servicios de dominio:** cada app tiene un `servicios.py` con la lógica. Las vistas son finas y las pruebas atacan los servicios directamente.
- **HTMX:** fragmentos con `{% partialdef %}` de Django 6. Los eventos `HX-Trigger` (`aviso`, `bandeja-cambio`) disparan los avisos y los contadores. Las peticiones HTMX sin sesión reciben `401` + `HX-Redirect`.
- **Formularios:** un renderizador propio (`apps/nucleo/formularios.py`) da un marcado accesible y uniforme: etiquetas, ayudas, errores con `aria-describedby`.
- **Idiomas:** i18n estándar de Django (`{% translate %}`, `gettext`, `ngettext`) con `i18n` como builtin de plantillas; JS con `gettext` del catálogo `/jsi18n/`. Selector en `templates/componentes/idioma.html`, ayuda de contenido en `apps/nucleo/idioma.py`, plantillas de partida en inglés en `apps/mensajeria/predeterminados_en.py` y `apps/nucleo/textos_en.py`.

## 6. Modelo de datos

```
Usuario ── IntentoAcceso · RegistroAuditoria · UsoIA

Cliente ─┬─ DatosSalud (1:1)
         ├─ EventoConsentimiento (historial de marketing)
         ├─ Etiqueta (M:N)
         ├─ NotaCliente ── (opcional) Cita
         ├─ ConsentimientoInformado (texto versionado, firma PNG, PDF, hash, conservar_hasta)
         ├─ Tatuaje ── FotoTatuaje
         ├─ Cita ─┬─ TipoCita
         │        ├─ Tatuaje (opcional)
         │        └─ Pago
         ├─ EntradaListaEspera
         └─ MensajePreparado ─┬─ Plantilla
                              ├─ Cita / Tatuaje / Campana (opcionales)
                              └─ clave única (idempotencia)

SolicitudReserva ── ImagenSolicitud ;  → Cliente, Tatuaje, Cita, DisenoFlash (opcionales)
Campana ── FechaDestacada ;  PasoCuidado ── Plantilla
HorarioLaboral · Bloqueo · Gasto · DisenoFlash
AjustesEstudio (singleton) · EnlacePublico (hash del token, propósito, caducidad, revocación, usos)
VisitaEnlace (propósito, día, huella del visitante, entradas; única por propósito + día + visitante)
```

Restricciones importantes:
- `cita_sin_solapes`: `EXCLUDE USING gist (tstzrange(inicio, fin) WITH &&)` para las citas activas.
- `MensajePreparado.clave` es única.
- `Campana` es única por (fecha destacada, año).
- El nombre de usuario (`Usuario.usuario`) es único sin distinguir mayúsculas.
- La búsqueda ignora tildes con la extensión `unaccent`.

## 7. Seguridad

**Acceso**
- **Usuario y contraseña**, con el `ModelBackend` estándar de Django. El formulario usa `autocomplete="username"` / `"current-password"` para que el gestor de contraseñas del navegador ofrezca guardarla y la rellene solo.
- **No hay registro público.** Las cuentas se crean por consola (`crear_cuenta`) o, en el despliegue, con `PROPIETARIA_USUARIO` y `PROPIETARIA_PASSWORD` (el pre-deploy crea esa cuenta si no existe y nunca la modifica después).
- Contraseñas con **Argon2**, mínimo 12 caracteres y validadores de Django (incluido el que rechaza contraseñas parecidas al usuario o al nombre).
- **Bloqueo de accesos:** 5 fallos por usuario + IP en 15 minutos, 20 por IP en una hora y 30 por usuario en una hora. Se registran todos los intentos.
- Cookies `Secure`, `HttpOnly` y `SameSite=Lax`. La sesión sobrevive al cierre del navegador y dura 30 días (`SESION_HORAS`); una cuenta desactivada pierde la sesión en la siguiente petición.
- Exportar todos los datos y descargar copias pide repetir la contraseña, aunque haya sesión abierta.
- En el formulario de acceso no se revela si un usuario existe.

**Cabeceras y navegador**
- **CSP estricta:** `default-src 'self'`, sin scripts ni estilos inline (solo atributos `style`), `object-src 'none'`, `base-uri 'none'`, `frame-ancestors 'none'` y `form-action 'self'`.
- HSTS de un año, redirección a HTTPS, `Referrer-Policy: same-origin`, `Permissions-Policy` restrictiva y `Cross-Origin-Resource-Policy`.
- Las páginas con sesión llevan `Cache-Control: private, no-store`.
- CSRF en todos los formularios y en HTMX (cabecera en el `<body>`).

**Páginas públicas**
- Tokens de 256 bits (`secrets.token_urlsafe(32)`), guardados como **hash SHA-256**, con caducidad, revocación y contador de usos. El formato se valida antes de consultar la base de datos.
  - Los enlaces de cita caducan 2 días después de la cita.
  - La página de reservas y el catálogo ya no usan token: tienen dirección fija. Los enlaces con token anteriores (`/r/…`, `/f/…`) redirigen a ella, así que nada de lo compartido se rompe.
- Límites por IP: reserva 5/hora (y 150/día en total), página de cita 20/hora, catálogo 120 cada 10 minutos. Las IPs se leen de `X-Forwarded-For` solo a través del número configurado de proxies de confianza.
- **Subidas estrictas:**
  - Tamaño máximo comprobado antes de leer el cuerpo (413).
  - Número máximo de imágenes.
  - Comprobación de *magic bytes* y verificación con Pillow.
  - Límite contra bombas de descompresión.
  - **Recodificación** a JPEG sin EXIF (sin GPS ni metadatos) y nombres aleatorios.

**Archivos privados**
- Fotos, firmas, imágenes de solicitudes y PDFs viven fuera de `static/`, en `MEDIA_ROOT` (el disco persistente).
- Solo se sirven a través de vistas que exigen sesión iniciada, con `Content-Disposition` y `X-Content-Type-Options: nosniff`.
- `MEDIA_URL` no está enrutada.
- La descarga de PDFs de consentimiento queda auditada.

**Producción**
- `DEBUG=False` y `SECRET_KEY` obligatoria de al menos 40 caracteres: el arranque falla si falta.
- `ALLOWED_HOSTS` se deriva de `SITE_URL` y del host de Render.
- Las páginas de error no filtran detalles.
- El endpoint interno `/interno/tareas/<nombre>/`:
  - solo acepta POST con `Authorization: Bearer <TAREAS_SECRETO>` (mínimo 32 caracteres, comparación en tiempo constante);
  - solo ejecuta tareas de una lista blanca;
  - tiene límite de peticiones.
- La copia de seguridad se escribe con permisos `600`. Exportar y descargar copias exige repetir la contraseña.

## 8. Guía estética

**Vidrio petróleo (glassmorphism).** Paneles translúcidos con desenfoque de fondo (`backdrop-filter`) sobre un fondo petróleo con resplandores aguamarina y menta y un grano muy fino. Cada superficie tiene un filo claro de 1 px, un brillo superior y una sombra suave. Los radios siguen la jerarquía: controles 10 px, miniaturas 14 px, paneles 20 px, diálogos y barra lateral 28 px, y píldoras para estados, chips e insignias. La barra lateral flota como un panel más.

**Paleta** (la de siempre; el vidrio es esa misma paleta con transparencia)

| Token | Hex | Uso |
|---|---|---|
| `--tinta` | `#01161b` | lo más profundo; texto sobre amarillo, hueso y coral |
| `--petroleo-950` | `#031f25` | campos de formulario (con transparencia) |
| `--petroleo-900` | `#062f38` | fondo principal |
| `--petroleo-800` | `#0b4250` | tinte del vidrio de paneles y tarjetas (`--vidrio`, 55 %) |
| `--petroleo-700` | `#12586a` | vidrio elevado: menús y diálogos |
| `--aguamarina` | `#2a8fa6` | solo resplandores del fondo |
| `--hueso` | `#f4f1e8` | texto principal, elemento seleccionado |
| `--niebla` | `#a8cbd2` | texto secundario |
| `--amarillo` | `#ffe500` | **único acento** |
| `--coral` | `#ffa596` | **solo acciones destructivas** (eliminar) |

Los tipos de cita usan seis tonos pastel (hueso, menta, cielo, lila, arena, rosa) con texto en tinta. El color nunca es la única pista: las citas pendientes llevan además borde discontinuo y la etiqueta «Por confirmar».

**Reglas del amarillo.** Es el único acento y solo se usa para:
1. la acción principal de cada pantalla (Nueva cita, WhatsApp, Guardar…), con un resplandor suave;
2. los datos críticos (mensajes por enviar, alertas de salud, avisos que requieren acción);
3. el indicador del elemento activo de la navegación y el foco del teclado.

Nunca se usa para decorar ni en el fondo. Si en una pantalla hay más de dos o tres cosas amarillas, sobra alguna.

**Tipografía** (autoalojada, licencia OFL)
- **Archivo** variable, pesos 700–800 y anchura casi normal (100–112 %) para los titulares, con interletraje cerrado.
- **Atkinson Hyperlegible** para el texto y las etiquetas, en minúscula normal (sin mayúsculas espaciadas).
- Las cifras usan numerales tabulares.

**Transparencia accesible.** Sin soporte de `backdrop-filter` las superficies pasan a ser casi opacas, y con `prefers-reduced-transparency` del todo opacas. Solo las superficies de primer nivel desenfocan (nunca vidrio dentro de vidrio), para no penalizar móviles modestos.

**Contraste WCAG AA.** Se verifica con `python scripts/contraste.py`, que además se ejecuta como prueba. Para el vidrio se comprueba la peor mezcla posible: el panel al 55 % sobre el resplandor aguamarina más intenso (`vidrio-claro`, `#114f5e`). Resultado actual:

| Texto | Fondo | Ratio | Mínimo |
|---|---|---|---|
| hueso | petróleo 900 | 12.64:1 | 4.5 |
| hueso | vidrio más claro | 8.07:1 | 4.5 |
| hueso | botón secundario en hover | 5.85:1 | 4.5 |
| niebla | petróleo 900 | 8.25:1 | 4.5 |
| niebla | vidrio más claro | 5.27:1 | 4.5 |
| tinta | amarillo | 14.54:1 | 4.5 |
| amarillo | vidrio más claro | 7.14:1 | 4.5 |
| coral | vidrio más claro | 4.81:1 | 4.5 |
| tinta | coral | 9.78:1 | 4.5 |
| borde translúcido de campo | petróleo 950 | 3.91:1 | 3.0 |

**Accesibilidad**
- HTML semántico, enlace «saltar al contenido» y foco visible (contorno amarillo).
- Diálogos nativos `<dialog>`, `aria-live` para los avisos y etiquetas en todos los campos.
- Zonas táctiles de al menos 44 px. Se respeta `prefers-reduced-motion`.
- Los gráficos SVG tienen título, leyenda, tooltips nativos y una tabla equivalente. Las series se distinguen por **relleno sólido frente a trama**, no solo por color.

### Páginas públicas: la estética de la landing

La página de reservas, el catálogo y las páginas de cita y datos no usan el estilo del CRM sino el de la landing de ink_mels (`templates/base_publica.html`, `static/css/publico.css`, `static/js/publico.js`):

- **Editorial monocromo**, sin color de acento: papel `#e7e7e4`, tarjetas `#f6f6f4` y `#0c0c0e`, grafito `#1c1c20`, texto secundario `#6a6a70` (el `#76767c` de la landing, un punto más oscuro para cumplir WCAG AA). Las fotos van en escala de grises (el color real se ve en «Ver en grande»).
- **Tipografía con roles fijos:** Inter Tight (300–500) para todo, titulares en 400 con interletrado −0.045em; UnifrakturMaguntia solo para el logo y una palabra clave de cada titular; JetBrains Mono 11 px en mayúsculas para etiquetas y datos.
- **Tarjetas bento** (máx. 1180 px, radio 14 px, separación 20 px) que alternan claras y negras y abren con una etiqueta mono con punto; nav en píldora negra translúcida; botones píldora con flecha ↗.
- **Fondo de tinta viva:** un canvas WebGL a media resolución (~30 fps, en pausa con la pestaña oculta) que se arremolina con el cursor, ondula al hacer clic y se desplaza con el scroll. Sin WebGL queda un fondo de manchas en CSS; con `prefers-reduced-motion`, un fotograma quieto y sin animaciones.
- Todo cumple la CSP estricta: sin estilos ni scripts en línea, fuentes autoalojadas.

## 9. Instalación local

Requisitos: Python 3.13 y PostgreSQL 16 o superior (necesita las extensiones `btree_gist` y `unaccent`, incluidas en el paquete *contrib* habitual).

```bash
# 1. Base de datos
createuser estudio --createdb -P          # contraseña: estudio (solo local)
createdb estudio -O estudio

# 2. Entorno
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env                       # revisa los valores; se leen del entorno
export $(grep -v '^#' .env | xargs)        # o usa direnv / tu IDE

# 3. Esquema y contenido inicial
python manage.py migrate
python manage.py createcachetable
python manage.py inicializar_estudio       # plantillas, cuidados, fechas, tipos, horario

# 4. Cuenta (la contraseña se pide sin mostrarla; o usa --password-env VARIABLE)
python manage.py crear_cuenta --usuario ink_mels --nombre "Tu Nombre"

# 5. (Opcional) datos ficticios para probar
python manage.py seed_demo                 # --limpiar para empezar de cero

python manage.py runserver
```

Abre http://localhost:8000 y entra con ese usuario y contraseña (deja que el navegador la guarde).

`seed_demo` rellena el estudio «ink_mels» con 40 clientes ficticios, todos con teléfonos `555-01XX`, el rango reservado para ficción. Añade 18 meses de historial, citas para las próximas 3 semanas, fotos generadas, pagos, gastos, solicitudes, flash, consentimientos firmados y la bandeja del día ya preparada. Con `DEBUG=False` se niega a ejecutarse salvo con `--forzar`.

## 10. Variables de entorno

| Variable | Obligatoria | Por defecto | Descripción |
|---|---|---|---|
| `DJANGO_SETTINGS_MODULE` | sí | `estudio.settings.dev` (manage.py) | `estudio.settings.prod` en producción |
| `SECRET_KEY` | en prod | — | ≥ 40 caracteres aleatorios. Render la genera sola. |
| `DATABASE_URL` | sí | `postgres://estudio:estudio@localhost:5432/estudio` | Conexión a PostgreSQL |
| `SITE_URL` | en prod | `RENDER_EXTERNAL_URL` o localhost | URL pública. Se usa en los enlaces de los mensajes y para autorizar el host. |
| `ALLOWED_HOSTS` | no | (se deriva de `SITE_URL`) | Hosts adicionales, separados por comas |
| `CSRF_TRUSTED_ORIGINS` | no | — | Solo si se accede desde otro origen |
| `TIME_ZONE` | no | `America/New_York` | Zona horaria del estudio (Orlando) |
| `REGION_TELEFONO` | no | `US` | Región para interpretar teléfonos sin prefijo |
| `MONEDA` / `SIMBOLO_MONEDA` | no | `USD` / `$` | |
| `MEDIA_ROOT` | en prod | `./media_privado` | Archivos privados. En Render: `/var/data/media`. |
| `COPIAS_ROOT` | no | `./copias` | Copias de seguridad. En Render: `/var/data/copias`. |
| `COPIAS_A_CONSERVAR` | no | `14` | Copias nocturnas «de datos» (solo la base de datos) que se guardan |
| `COPIAS_COMPLETAS_A_CONSERVAR` | no | `2` | Copias completas (datos + archivos, una por semana) que se guardan. Son las que ocupan. |
| `DISCO_AVISO_PORCENTAJE` | no | `80` | La propietaria recibe un aviso (una vez por semana) cuando el disco pasa de este porcentaje |
| `PLANIFICADOR` | no | `1` | `0` apaga el planificador interno (las tareas programadas) |
| `TAREAS_SECRETO` | no | — | ≥ 32 caracteres. Solo para disparar tareas desde fuera (`disparar_tarea`, `POST /interno/tareas/…`). Render la genera sola. |
| `PROXIES_DE_CONFIANZA` | no | `0` (dev) / `1` (prod) | Proxies delante de la app, para leer bien la IP |
| `SESION_HORAS` | no | `720` (30 días) | Duración de la sesión iniciada. Sobrevive al cierre del navegador. |
| `ACCESO_MAX_FALLOS_USUARIO_IP` / `_IP` / `_USUARIO` | no | `5` / `20` / `30` | Umbrales de bloqueo |
| `ACCESO_VENTANA_MINUTOS` | no | `15` | Ventana del bloqueo por usuario + IP |
| `SUBIDAS_MAX_MB` / `SUBIDAS_MAX_IMAGENES` | no | `8` / `5` | Límites de las subidas públicas |
| `HSTS_SEGUNDOS` | no | `31536000` | |
| `PROPIETARIA_USUARIO` / `PROPIETARIA_PASSWORD` | en el primer despliegue | vacío | Cuenta de la propietaria que crea `crear_cuenta --desde-entorno` (pre-deploy) si aún no existe. Nunca modifica una cuenta existente. |
| `PROPIETARIA_NOMBRE` | no | el usuario | Nombre que muestra la app para esa cuenta |
| `IDIOMA` | no | `es` | Idioma por defecto de la interfaz y de los nombres internos de las plantillas de partida: `es` o `en`. Lo que reciben las clientas va en el idioma de cada una (su ficha). |
| `OPENAI_API_KEY` | no | vacío | Sin clave, el asistente se desactiva y todo lo demás funciona igual |
| `IA_MODELO` | no | `gpt-6-luna` | Modelo de OpenAI. **Verifica el ID vigente** antes de desplegar (ver §17). |
| `IA_LIMITE_MENSUAL` | no | `300` | Peticiones de IA al mes (también ajustable en Ajustes, sin superar este tope) |
| `IA_TIMEOUT_SEGUNDOS` | no | `25` | |
| `VAPID_PRIVATE_KEY` | no | vacío (se deriva de `SECRET_KEY`) | Clave propia para las notificaciones push (PEM o base64url de 32 bytes). Si cambia, los navegadores se vuelven a suscribir solos. |
| `VAPID_CONTACTO` | no | `SITE_URL` | `mailto:…` o `https://…` para los servicios push (claim `sub`). |
| `NOTIFICACIONES_SEGUNDO_PLANO` | no | `true` | Envía los push en un hilo aparte para no hacer esperar a quien provoca el aviso. |

Ningún valor real va en el repositorio. `.env` está en `.gitignore`.

## 11. Despliegue en Render paso a paso

Todo se despliega en un plan de pago de Render con `render.yaml`. Guía detallada (incluido cómo pasar desde la versión anterior de cuatro servicios): [DEPLOY_RENDER_PAGO.md](DEPLOY_RENDER_PAGO.md). El Blueprint crea **un solo servicio**:

| Recurso | Plan | Para qué |
|---|---|---|
| `ink-mels` (web) | `0.5c-512mb` | La aplicación, con un **disco de 1 GB** en `/var/data`, y el planificador interno que hace las tareas programadas |
| `ink-mels-comun` (grupo de variables) | — | `SECRET_KEY` y el resto de variables compartidas |

La base de datos no la crea el Blueprint: el CRM usa **su propia base de datos dentro de una instancia de Render Postgres que ya tengas** (misma región, de pago, PostgreSQL 15 o superior). Coste orientativo: 7 $/mes del web service + 0,25 $/mes del disco.

**Pasos**

1. Sube el proyecto a un repositorio privado de GitHub o GitLab.
2. Crea la base de datos del CRM en tu instancia de Postgres (ver «Base de datos» abajo).
3. En Render: **New → Blueprint**, elige el repositorio y la rama. Render lee `render.yaml`.
4. Render pide los valores marcados como `sync: false`:
   - `DATABASE_URL`: la *Internal Database URL* de tu instancia, con `/estudio` al final en lugar del nombre de su base de datos.
   - `SITE_URL`: `https://ink-mels.onrender.com` (o el nombre que asigne Render) o tu dominio propio.
   - `PROPIETARIA_USUARIO` y `PROPIETARIA_PASSWORD`: el usuario y la contraseña con los que entrarás.
   - `OPENAI_API_KEY`. Puedes dejarlo vacío.
5. **Apply.** Render despliega el web service:
   - `build.sh` instala las dependencias con Python 3.13 (fijado en `.python-version`) y ejecuta `collectstatic`.
   - El pre-deploy aplica las migraciones, crea la tabla de caché, el contenido inicial y la cuenta de la propietaria.
   - Por último arranca Gunicorn con `gunicorn.conf.py`, que pone en marcha el planificador interno. `SECRET_KEY` se genera sola.
6. Si la URL final no coincide con la que pusiste, corrige `SITE_URL`.
7. Entra en `SITE_URL` con tu usuario y contraseña y deja que el navegador la guarde (ver §12).
8. **Dominio propio (opcional):** añádelo en *Settings → Custom Domains*, configura el DNS como indica Render y cambia `SITE_URL`. Los enlaces ya enviados con el dominio antiguo de Render siguen funcionando.
9. En *Logs* verás «Planificador interno en marcha» y, a su hora, «Tarea … ok» (ver §14).

**Cómo encaja el disco**
- Render hace un snapshot diario del disco y lo conserva 7 días. Se puede restaurar desde la página *Disk*.
- Un servicio con disco **no puede escalar** a varias instancias. En cada despliegue hay unos segundos sin servicio, porque Render para la instancia vieja antes de arrancar la nueva.
- El build y el pre-deploy **no** pueden acceder al disco (el pre-deploy solo toca la base de datos). Las tareas que lo necesitan (copia, limpieza) las hace el planificador, dentro del web service.
- El disco puede ampliarse en cualquier momento sin cortes, pero **no reducirse**. Empieza en 1 GB: la app avisa a la propietaria cuando pasa del 80 % y muestra el uso en *Ajustes › Datos y seguridad*.

**Base de datos**
- Una instancia de Render Postgres puede tener varias bases de datos. Crea la del CRM una vez, por ejemplo desde la *Shell* de cualquier servicio de la misma región: `python -c "import psycopg; psycopg.connect('URL_INTERNA', autocommit=True).execute('CREATE DATABASE estudio')"`.
- Así el CRM no comparte tablas con la otra aplicación (las de Django chocarían). Comparten la RAM, las conexiones (100) y el almacenamiento de la instancia.
- Las instancias de pago tienen **recuperación a un momento dado (PITR)**: 3 días en workspaces Hobby y 7 en Pro o superior. Ojo: recupera la instancia entera (todas sus bases de datos) en una instancia nueva.
- Desde la página *Recovery* se pueden crear exportaciones lógicas bajo demanda. Se guardan 7 días.
- Usa siempre la URL **interna**: no sale a internet y no hace falta abrir el acceso por IP.

**Comprobación de salud.** `/salud/` responde `ok` si la base de datos contesta. Va antes de la validación de host y de la redirección HTTPS para que la comprobación interna de Render funcione.

**Horario de las tareas.** En hora local (`TIME_ZONE`), así que no cambian con el horario de verano: mantenimiento a las 3:30, bandeja a las 5:00 y avisos en el minuto 5 de cada hora. Se cambian en `TAREAS` (`apps/nucleo/planificador.py`).

## 12. Cuentas y acceso

Se entra con **usuario y contraseña**. No hay registro, alta ni segundo factor.

- **Cuenta de la propietaria:** en Render la crea el pre-deploy con `PROPIETARIA_USUARIO` y `PROPIETARIA_PASSWORD`. Si la cuenta ya existe no la toca, así que la contraseña que cambies en *Mi cuenta* se respeta y puedes borrar `PROPIETARIA_PASSWORD` después del primer despliegue.
- **Desde la consola** (Shell de Render o local):

  ```bash
  read -s CLAVE && export CLAVE          # teclea la contraseña (no se ve ni queda en el historial)
  python manage.py crear_cuenta --usuario ink_mels --nombre "Mels" --password-env CLAVE
  unset CLAVE
  ```

- **Comodidad:** el formulario está preparado para el gestor de contraseñas del navegador (guarda y rellena solo), y la sesión dura 30 días en cada dispositivo aunque se cierre el navegador (`SESION_HORAS`).
- **Cambiar la contraseña:** en *Mi cuenta* (el navegador ofrece actualizar la guardada), o con `python manage.py changepassword <usuario>` desde la Shell si la olvidaste.
- **Cuenta de ayudante (opcional):** `crear_cuenta --rol ayudante` crea una cuenta sin acceso a Finanzas, Ajustes, copias y auditoría, ni a anonimizar o eliminar clientes.
- **Quitar el acceso a alguien:** desactiva su cuenta (`is_active=False`, ver [DEPLOY_RENDER_PAGO.md](DEPLOY_RENDER_PAGO.md#acceso)). Pierde la sesión en la siguiente petición.

## 13. Uso diario

> La guía completa está dentro de la app: **Cómo usar** en el menú y el botón **?** en cada pantalla.

0. **El primer día:** sigue la lista de *Primeros pasos* de *Hoy*. Si ya tenías clientas en una hoja de cálculo, ve a *Clientes → Importar CSV*, descarga la plantilla (o usa tu archivo tal cual), revisa la vista previa y confirma.
1. **Por la mañana, abre «Mensajes».** Revisa cada mensaje, ajusta el texto si quieres y pulsa **WhatsApp** o **SMS**. Se abre la app con el texto escrito. Envíalo y vuelve: el mensaje se marca como enviado. Si lo envías por otra vía, usa *Copiar* y después *Marcar enviado*. *Posponer* lo mueve a mañana y *Descartar* lo quita.
2. **«Hoy»** te da la siguiente cita, los avisos (cambios pedidos, citas por confirmar, solicitudes) y las cifras del mes.
3. **Antes de una sesión**, abre la cita:
   - las alertas de salud aparecen arriba;
   - el botón *Preparar resumen* (IA) resume a la clienta;
   - *Firmar consentimiento* abre el modo quiosco para que firme en la tablet o el móvil.
4. **Al terminar**, pulsa *Cerrar sesión*: pago, notas y si el tatuaje está terminado. La secuencia de cuidados arranca sola y los mensajes aparecerán en su día.
5. **Solicitudes nuevas:** revísalas en «Solicitudes» (el triaje IA ayuda). *Aprobar* prepara la respuesta y *Convertir* crea la clienta, el tatuaje y la cita.
6. **Campañas:** en *Mensajes → Campañas*, elige un segmento y una plantilla, revisa el recuento y reparte los envíos en varios días. Solo se incluyen las clientes con consentimiento de marketing.
7. **Comparte tu enlace de reservas:** en *Solicitudes* copia la dirección fija que prefieras (automática, `/es/reserva/` o `/en/reserva/`) y ponla en tu bio, tu landing o tu funnel. No caduca ni cambia; para dejar de recibir solicitudes, *Cerrar agenda*.

## 14. Tareas programadas

Las ejecuta el **planificador interno** (`apps/nucleo/planificador.py`): `gunicorn.conf.py` arranca un hilo en cada worker que cada minuto mira qué toca. Antes de ejecutar una tarea, la «reclama» creando su fila en `EjecucionProgramada` (tarea + periodo, únicos), así que corre **una sola vez** aunque haya varios workers. Si el servicio estaba parado a su hora (un despliegue), la tarea se hace al volver; si falla, se reintenta a los 15 minutos (hasta 3 veces). `PLANIFICADOR=0` lo apaga.

| Tarea del planificador | Hora (local) | Qué hace |
|---|---|---|
| `mantenimiento` | 3:30 | `copia_seguridad` y, después, `limpiar_archivos` y la comprobación del disco. Si la copia falla, avisa a la propietaria. |
| `bandeja` | 5:00 | `tareas_diarias` y borra el historial del planificador de más de 30 días. |
| `avisos` | cada hora, minuto 5 | `enviar_avisos`. |

Los comandos son **idempotentes**: si se ejecutan dos veces el mismo día, no duplican nada.

| Comando | Qué hace |
|---|---|
| `tareas_diarias` | Caduca los mensajes vencidos, descarta los que ya no están permitidos y genera recordatorios, cuidados, retoques, cumpleaños, aniversarios, reactivaciones (con cupo), fechas destacadas y tramos de campaña. Cierra las campañas terminadas. Limpia los enlaces caducados, las sesiones expiradas y los intentos de acceso antiguos. |
| `copia_seguridad` | Sin opciones: completa (datos + archivos) si la última tiene una semana, y si no, solo de datos. `--completa` / `--solo-datos` para forzar. Permisos `600`. Conserva 14 de datos y 2 completas. Si no cabe una completa, hace la de datos. |
| `limpiar_archivos` | Purga las solicitudes rechazadas o de spam con más de 30 días y sus imágenes. Marca los consentimientos cuyo plazo de retención ha vencido. Borra los archivos huérfanos con más de 24 horas. |
| `enviar_avisos` | Envía el «Resumen del día» a cada usuaria a la hora que eligió (una vez al día; se recupera hasta 3 h si la tarea falla) y, a las 4:00, borra los avisos de hace más de 120 días. |

En local:

```bash
python manage.py tareas_diarias                  # --fecha AAAA-MM-DD para simular otro día
python manage.py limpiar_archivos
python manage.py copia_seguridad                 # --completa | --solo-datos
```

Al final de la bandeja, **«Volver a revisar hoy»** ejecuta los generadores al momento (sin duplicar nada).

## 15. Copias de seguridad y restauración

**Tres capas:**
1. **PITR de Render Postgres** (3–7 días) para errores en la base de datos.
2. **Snapshots diarios del disco** de Render (7 días) para los archivos.
3. **Copias propias** en el disco: cada noche una **de datos** (`copia-datos-…zip`, solo la base de datos; se guardan 14) y una vez por semana una **completa** (`copia-…zip`, datos y archivos; se guardan 2). Así caben en un disco pequeño. Descárgalas desde *Ajustes → Datos y copias*, que pide repetir la contraseña; el botón *Crear copia ahora* hace una completa.

> Las capas 2 y 3 viven en Render. **Descarga una copia al mes** (o tras cambios importantes) y guárdala cifrada fuera de Render, por ejemplo en un disco externo o en una carpeta cifrada de tu nube. Contiene datos de salud.

**Restaurar una copia** (servidor nuevo o vuelta atrás):

```bash
# 1. Base de datos vacía con el esquema al día (en Render, el pre-deploy ya lo hace)
python manage.py migrate && python manage.py createcachetable

# 2. Sube el zip al servidor (o tenlo en local) y restaura
python manage.py restaurar_copia /ruta/copia-AAAAMMDD-HHMMSS.zip
#    --sobrescribir   si la base de datos ya tiene clientes
#    --si             sin confirmación interactiva
```

`restaurar_copia`:
- comprueba que el zip es válido y no contiene rutas peligrosas;
- vacía la base de datos y carga `datos.json` en una transacción (si falla, no cambia nada);
- adapta las copias anteriores al acceso por usuario (descarta el 2FA y usa como usuario lo que había antes de la @ del email);
- copia los archivos a `MEDIA_ROOT` (una copia de datos no trae archivos: restaura la base de datos y deja los archivos del disco como están).

Después se entra con el usuario y la contraseña que había en la copia. Este proceso se ha verificado de principio a fin: la copia del estudio de demostración restaurada en una base de datos nueva conserva el mismo número de clientes, citas, tatuajes, mensajes, consentimientos y archivos.

**Exportación de datos** (*Ajustes → Datos → Exportar todo*, o `python manage.py exportar_datos`). Es un zip legible con `LEEME.txt`, `datos.json` y `archivos/`. Sirve para llevarse sus datos a otro sistema. No incluye credenciales.

## 16. Privacidad y protección de datos

*Esto no es asesoramiento legal. Revisa los textos con un profesional de Florida antes de usarlos con clientes reales.*

- **Retención de registros.** La normativa de Florida sobre establecimientos de tatuaje (Florida Administrative Code, 64E-28) exige conservar los registros de las clientas, incluidos los consentimientos, durante **al menos 2 años**.
  - `retencion_consentimientos_anios` vale 2 por defecto. Cada consentimiento guarda su fecha `conservar_hasta`.
  - Al **eliminar** una ficha con consentimientos retenidos, por defecto esos consentimientos se conservan en una ficha oculta sin ningún otro dato; la tarea nocturna los borra (y la ficha) cuando vence el plazo. La propietaria puede borrarlos antes marcando una casilla, bajo su responsabilidad; queda en la auditoría.
  - Al **anonimizar**, se conservan igual hasta que vence el plazo.
- **Edad.** Mínimo 18 por defecto, configurable hasta 16 (ver §4). La comprobación se hace en la reserva pública, en la ficha y en el consentimiento.
- **Consentimiento de marketing:** con fecha y origen, historial completo y baja inmediata. Las felicitaciones de cumpleaños y fechas destacadas cuentan como promocionales.
- **Minimización hacia la IA** (ver §17). Nunca se envían datos de salud, documentos, firmas, imágenes, teléfonos, emails ni apellidos.
- **Texto de privacidad** editable en Ajustes. Se muestra en la reserva pública y en el consentimiento.
- **Derechos de las clientas:** exportar, anonimizar y eliminar desde su ficha. Quedan auditados.
- **Dictado por voz:** usa el reconocimiento de voz del navegador. En Chrome, el audio se procesa en los servidores de Google. No dictes datos de salud si eso te preocupa.
- **Modo quiosco:** la clienta firma en un dispositivo con tu sesión abierta. El quiosco ocupa toda la pantalla y solo muestra el formulario, pero **no** es un entorno aislado. No le dejes el dispositivo sin supervisión.
- **Estadísticas de enlaces:** las páginas públicas dejan una cookie propia y opaca (`ink_visitante`) para contar personas únicas. No lleva datos personales y en la base de datos solo se guarda una huella irreversible. Menciónalo en tu aviso de privacidad si lo necesitas.
- **Mensajes:** salen de tu WhatsApp o SMS personal. El CRM solo guarda el texto y la fecha de envío, no el contenido de las conversaciones.

## 17. Asistente de IA

Todo ocurre en el servidor. La clave nunca llega al navegador. **La IA propone y tú decides:** cada resultado aparece en un campo editable o como sugerencia, y nada se envía ni se guarda solo.

| Función | Dónde |
|---|---|
| Redactar un mensaje con tu voz (tono y ejemplos en Ajustes) | Mensaje nuevo, bandeja (*Reescribir*) |
| Triaje de solicitudes (estilo, tamaño, sesiones, preguntas, prioridad) | Detalle de solicitud |
| Resumen antes de la cita | Detalle de cita |
| Sugerencias de retención (a quién escribir y por qué) | Asistente IA |
| Búsqueda en lenguaje natural («clientas VIP que no vienen desde junio») | Asistente IA |
| Respuesta sugerida a una solicitud | Detalle de solicitud |

**Garantías**
- **Búsqueda sin SQL:** la IA devuelve un JSON con esquema estricto (filtros permitidos y valores validados), que se traduce a filtros del ORM. Si la IA no está disponible, un intérprete local entiende las búsquedas sencillas.
- **Privacidad:** se envía un perfil mínimo (nombre de pila, año desde el que es clienta, número de visitas, etiquetas, tatuajes por zona, estilo y año, y fechas de citas). Además, `redactar_pii` borra emails, teléfonos, URLs, @usuarios, números de tarjeta y SSN de cualquier texto libre. Las peticiones usan `store=false`.
- **Límites:** tope mensual de peticiones, tiempo máximo por petición, un reintento y límite de 20 por minuto. Los errores (sin clave, clave inválida, modelo inexistente, límite de OpenAI, red caída o respuesta mal formada) se muestran como mensajes claros y nunca rompen la pantalla.
- **Uso registrado** (función, éxito, duración, tokens) en el modelo `UsoIA` y en la auditoría. *Ajustes → IA* muestra el consumo del mes.
- **Modelo configurable** con `IA_MODELO`. Se usa la API Responses de OpenAI con salidas JSON estructuradas. **Antes de desplegar, confirma en platform.openai.com/docs/models que el ID del modelo es el vigente** y cámbialo si hace falta. No requiere tocar código.

## 18. Pruebas y calidad

```bash
pytest                    # 366 pruebas · ~20 s (usa PostgreSQL: crea una BD de pruebas)
ruff check . && ruff format --check .
python scripts/contraste.py
python manage.py check --deploy --settings=estudio.settings.prod   # con las variables de prod
```

Las pruebas cubren los caminos críticos:
- **Acceso:** usuario y contraseña, bloqueo por intentos, sesión persistente, `crear_cuenta` (también desde variables de entorno) y la migración de cuentas por email a cuentas por usuario.
- **Seguridad:** CSP y cabeceras, archivos privados, endpoint interno, tokens (caducidad, revocación, formato) y límites de peticiones.
- **Subidas:** bombas de descompresión, falsos tipos y EXIF.
- **Agenda:** solapes a nivel de base de datos.
- **Reservas públicas:** honeypot y sello de tiempo.
- **Clientes:** consentimiento firmado y PDF, anonimización y eliminación con retención, importación CSV (codificaciones, separadores, alias de columnas, fechas, duplicados, consentimiento, celdas vacías y flujo completo) y «Completar datos» (enlace que nunca sobrescribe, sugerencia diaria y campañas no promocionales).
- **Notificaciones:** clave VAPID, firma real con pywebpush (sin red), preferencias, privacidad, solo propietaria, suscripciones caducadas, eventos (solicitud, cita, ficha, sistema, IA), resumen a la hora de cada usuaria y validación de los servicios push.
- **Ayuda:** registro completo y traducido, panel por pantalla, pistas, preferencias y primeros pasos.
- **Mensajería:** consentimiento en las tres comprobaciones, idempotencia de cada generador, campañas escalonadas, canales y variables.
- **Finanzas:** CSV seguro.
- **IA:** con proveedor simulado, incluidas la privacidad y la validación de la búsqueda.
- **Datos:** copia y restauración completa, `seed_demo` y contraste.

`scripts/capturar.py` hace capturas de las pantallas con Playwright y Chrome, solo para desarrollo. Necesita `pip install playwright`.

## 19. Limitaciones conocidas

- **Una sola instancia y unos segundos de corte en cada despliegue**, por el disco persistente. Para un estudio con una usuaria no es un problema. Despliega fuera del horario de trabajo.
- **El envío es manual a propósito.** Si el móvil no tiene WhatsApp, el enlace `wa.me` abre WhatsApp Web. El formato `sms:` con cuerpo funciona en iOS y Android, pero algunas apps de SMS antiguas ignoran el texto: usa *Copiar*.
- **El dictado depende del navegador.** Funciona en Chrome, Edge y Safari, pero no en Firefox. En Chrome usa servidores de Google (ver §16).
- **El modo quiosco** usa tu sesión (ver §16).
- **El modelo de IA** debe verificarse antes de desplegar (ver §17). Sin clave, el asistente simplemente no aparece.
- **Las copias propias viven en el mismo disco** que los archivos: descarga una copia periódicamente.
- **Zona horaria única.** Todo el estudio funciona en `TIME_ZONE`.
- **Notificaciones en iPhone/iPad** solo con iOS 16.4 o posterior y con la app añadida a la pantalla de inicio desde Safari. Firefox para iOS y los navegadores con push desactivado (p. ej., Brave por defecto) no las reciben; el centro de avisos funciona igual.
- **Textos legales de ejemplo:** los textos de consentimiento y privacidad incluidos son una base razonable, no un documento revisado por un abogado.

## 20. Hoja de ruta

- **API oficial de WhatsApp Business:** añadir un `Canal` nuevo en `canales.py`. La clave `whatsapp_api` ya está reservada en el modelo y la bandeja no cambia.
- **Almacenamiento de objetos privado** (S3 o R2 con URLs firmadas) para quitar el disco y permitir despliegues sin corte y varias instancias.
- **Copia externa automática** (cifrada, a S3 o similar) además de la nocturna en el disco.
- **Varias artistas:** agenda por artista, comisiones y permisos por rol (el modelo `Usuario` ya tiene roles).
- **Recordatorio de señal pendiente** y enlaces de pago (Square o Stripe) como integración opcional.
- **Estadísticas por estilo y zona**, y estimación de duración por tamaño a partir del histórico.

---

**Licencias de terceros:** HTMX (BSD-2-Clause, en `static/vendor/`); Archivo, Atkinson Hyperlegible, Inter Tight, UnifrakturMaguntia y JetBrains Mono (SIL OFL 1.1, en `static/fuentes/`). Los iconos son propios.
