"""Exportación completa y copias de seguridad.

- Exportación: datos de negocio (JSON) + archivos, SIN credenciales (hashes de
  contraseñas). Es lo que la tatuadora descarga para llevarse sus datos.
- Copia de seguridad: todo lo necesario para restaurar (incluye cuentas),
  guardada en el disco persistente con rotación. Para que quepa en un disco pequeño:
  cada noche, una copia «de datos» (solo la base de datos, pesa poco) y, una vez por
  semana, una «completa» (datos + fotos, firmas y PDFs), de la que se guardan muy pocas.
  Las fotos ya están en el disco, y Render hace además un snapshot diario del disco.
"""

import os
import shutil
import zipfile
from datetime import timedelta
from itertools import chain
from pathlib import Path

from django.apps import apps
from django.conf import settings
from django.core import serializers
from django.utils import timezone

APPS_NEGOCIO = ["nucleo", "clientes", "agenda", "mensajeria", "finanzas", "catalogo", "ia"]
# Las ejecuciones del planificador son internas: ni se exportan ni se restauran.
EXCLUIR_COPIA = {"nucleo.ejecucionprogramada"}
EXCLUIR_EXPORTACION = {"nucleo.enlacepublico", *EXCLUIR_COPIA}
# La copia incluye además los avisos y los dispositivos suscritos (al restaurar con la misma SECRET_KEY,
# las notificaciones siguen llegando); la exportación para la tatuadora no los necesita.
APPS_COPIA = ["cuentas", *APPS_NEGOCIO, "notificaciones"]

LEEME = """Exportación de {estudio} · {fecha}

datos.json   Todos los registros en formato JSON de Django (clientes, citas, tatuajes,
             mensajes, pagos, gastos, plantillas, consentimientos…).
archivos/    Fotos, imágenes de referencia, firmas y PDFs de consentimiento.

Contiene datos personales y de salud: guárdalo cifrado y no lo compartas.
"""


def _modelos(etiquetas_app, excluir=()):
    for etiqueta in etiquetas_app:
        try:
            config = apps.get_app_config(etiqueta)
        except LookupError:
            continue
        for modelo in config.get_models():
            if modelo._meta.label_lower not in excluir:
                yield modelo


def _serializar(etiquetas_app, excluir=()) -> str:
    objetos = chain.from_iterable(m._default_manager.order_by("pk") for m in _modelos(etiquetas_app, excluir))
    return serializers.serialize("json", objetos, indent=1)


def _archivos():
    raiz = Path(settings.MEDIA_ROOT)
    if not raiz.exists():
        return
    for ruta in raiz.rglob("*"):
        if ruta.is_file():
            yield ruta, ruta.relative_to(raiz).as_posix()


def _meter_archivos(z: zipfile.ZipFile, prefijo: str = "archivos/") -> int:
    """Añade los archivos privados al zip. Si alguno desaparece mientras tanto (se borró), se salta."""
    n = 0
    for ruta, relativa in _archivos():
        try:
            z.write(ruta, f"{prefijo}{relativa}")
        except FileNotFoundError:
            continue
        n += 1
    return n


def exportar(destino: Path, incluir_archivos: bool = True) -> dict:
    from .models import AjustesEstudio

    n = 0
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("LEEME.txt", LEEME.format(estudio=AjustesEstudio.obtener().nombre, fecha=timezone.now().isoformat()))
        z.writestr("datos.json", _serializar(APPS_NEGOCIO, EXCLUIR_EXPORTACION))
        if incluir_archivos:
            n = _meter_archivos(z)
    return {"archivos": n, "bytes": destino.stat().st_size}


# Completas: copia-AAAAMMDD-HHMMSS.zip (el nombre de siempre). De datos: copia-datos-AAAAMMDD-HHMMSS.zip.
PATRON_COMPLETAS = "copia-[0-9]*.zip"
PATRON_DATOS = "copia-datos-*.zip"
DIAS_ENTRE_COMPLETAS = 7


class SinEspacio(OSError):
    """No cabe una copia completa en el disco."""


def _carpeta_copias() -> Path:
    carpeta = Path(settings.COPIAS_ROOT)
    carpeta.mkdir(parents=True, exist_ok=True)
    os.chmod(carpeta, 0o700)
    return carpeta


def _por_fecha(carpeta: Path, patron: str) -> list[Path]:
    return sorted(carpeta.glob(patron), key=lambda p: (p.stat().st_mtime, p.name))


def _rotar(carpeta: Path, patron: str, conservar: int) -> None:
    copias = _por_fecha(carpeta, patron)
    for vieja in copias[: max(0, len(copias) - conservar)]:
        vieja.unlink(missing_ok=True)


def _bytes_archivos() -> int:
    total = 0
    for ruta, _relativa in _archivos():
        try:
            total += ruta.stat().st_size
        except FileNotFoundError:
            continue
    return total


def toca_completa(carpeta: Path | None = None) -> bool:
    """Una completa por semana: toca si la última tiene 7 días o más (o si no hay ninguna)."""
    completas = _por_fecha(carpeta or _carpeta_copias(), PATRON_COMPLETAS)
    if not completas:
        return True
    ultima = timezone.datetime.fromtimestamp(completas[-1].stat().st_mtime, tz=timezone.get_current_timezone())
    return timezone.now() - ultima >= timedelta(days=DIAS_ENTRE_COMPLETAS) - timedelta(hours=2)


def copia_de_seguridad(completa: bool | None = None) -> Path:
    """Crea una copia en COPIAS_ROOT y rota las antiguas.

    completa=True: datos + archivos. completa=False: solo datos. None (la tarea nocturna): completa
    si toca (`toca_completa`) y cabe en el disco; si no, de datos.
    """
    carpeta = _carpeta_copias()
    automatica = completa is None
    if automatica:
        completa = toca_completa(carpeta)
    if completa:
        conservar = max(1, settings.COPIAS_COMPLETAS_A_CONSERVAR)
        # Antes de crear, se deja sitio: así el disco nunca tiene que alojar una completa de más.
        _rotar(carpeta, PATRON_COMPLETAS, conservar - 1)
        necesario = int(_bytes_archivos() * 1.05) + 20 * 1024 * 1024
        if shutil.disk_usage(carpeta).free < necesario:
            if not automatica:
                raise SinEspacio("No hay espacio en el disco para una copia completa.")
            completa = False  # la de datos cabe seguro; el aviso de disco lleno sale en la limpieza
    prefijo = "copia" if completa else "copia-datos"
    marca = f"{prefijo}-{timezone.localtime():%Y%m%d-%H%M%S}"
    destino, n = carpeta / f"{marca}.zip", 2
    while destino.exists():  # dos copias en el mismo segundo: no se pisan
        destino, n = carpeta / f"{marca}-{n}.zip", n + 1
    try:
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("datos.json", _serializar(APPS_COPIA, EXCLUIR_COPIA))
            if completa:
                _meter_archivos(z)
    except BaseException:
        destino.unlink(missing_ok=True)  # una copia a medias (p. ej. disco lleno) no sirve y ocupa sitio
        raise
    os.chmod(destino, 0o600)
    if completa:
        _rotar(carpeta, PATRON_COMPLETAS, max(1, settings.COPIAS_COMPLETAS_A_CONSERVAR))
    else:
        _rotar(carpeta, PATRON_DATOS, settings.COPIAS_A_CONSERVAR)
    return destino


def listar_copias() -> list[dict]:
    carpeta = Path(settings.COPIAS_ROOT)
    if not carpeta.exists():
        return []
    return [
        {
            "nombre": p.name,
            "bytes": p.stat().st_size,
            "fecha": timezone.datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.get_current_timezone()),
            "completa": not p.name.startswith("copia-datos-"),
        }
        for p in reversed(_por_fecha(carpeta, "copia-*.zip"))
    ]


# --- Disco --------------------------------------------------------------------------------------


def estado_disco() -> dict:
    """Uso del disco donde viven las copias y los archivos (en Render, el disco persistente)."""
    uso = shutil.disk_usage(_carpeta_copias())
    return {"usado": uso.used, "total": uso.total, "porcentaje": round(uso.used * 100 / uso.total) if uso.total else 0}


def comprobar_disco() -> int:
    """Avisa a la propietaria (una vez por semana como mucho) si el disco pasa de DISCO_AVISO_PORCENTAJE."""
    estado = estado_disco()
    if estado["porcentaje"] >= settings.DISCO_AVISO_PORCENTAJE:
        from apps.notificaciones import servicios as notificaciones

        hoy = timezone.localdate()
        notificaciones.notificar(
            "sistema",
            {"evento": "disco", "detalle": f"{estado['porcentaje']} %"},
            url="/ajustes/?seccion=datos",
            clave=f"disco:{hoy.isocalendar().year}-{hoy.isocalendar().week}",
            solo_propietaria=True,
        )
    return estado["porcentaje"]
