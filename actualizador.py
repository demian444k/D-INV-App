"""
Actualización remota vía GitHub Releases (API pública).
Descarga el instalador .exe (p. ej. Inno Setup) desde los Assets del último release y lo ejecuta.
La aplicación debe cerrarse enseguida para evitar «archivo en uso» durante la instalación.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request

# --- Repositorio de releases (instalador .exe publicado como Asset) ---
GITHUB_OWNER = "demian444k"
GITHUB_REPO = "D-INV-App"

API_RELEASES_LATEST = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"


def _directorio_app() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _normalizar_version_tag(tag: str) -> tuple[int, ...]:
    """Convierte 'v1.2.3' o '1.2.3-beta' en tupla numérica para comparar."""
    s = (tag or "").strip().lstrip("v").lstrip("V")
    if not s:
        return (0,)
    partes: list[int] = []
    for trozo in s.split("."):
        num = re.match(r"^(\d+)", trozo)
        partes.append(int(num.group(1)) if num else 0)
    while len(partes) < 3:
        partes.append(0)
    return tuple(partes[:8])


def _request_json(url: str) -> dict | None:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "D.INV-Updater",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None


def obtener_release_latest() -> dict | None:
    """Respuesta JSON de /releases/latest o None si falla."""
    return _request_json(API_RELEASES_LATEST)


def _primer_asset_exe(data: dict) -> tuple[str | None, str | None]:
    """
    Primer archivo en assets cuyo nombre termina en .exe (instalador Inno Setup u otro).
    Devuelve (browser_download_url, nombre_archivo) o (None, None).
    """
    for a in data.get("assets") or []:
        nombre = (a.get("name") or "").strip()
        if not nombre.lower().endswith(".exe"):
            continue
        url = (a.get("browser_download_url") or "").strip()
        if url:
            return url, nombre
    return None, None


def hay_actualizacion_disponible(version_local: str) -> tuple[bool, dict | None, str]:
    """
    Compara version_local con tag_name del último release.
    Devuelve (hay_nueva, payload_api, mensaje_error_o_vacio).
    """
    data = obtener_release_latest()
    if not data:
        return False, None, "No se pudo contactar GitHub o el repositorio no existe."
    tag = data.get("tag_name") or data.get("name") or ""
    remoto = _normalizar_version_tag(tag)
    local = _normalizar_version_tag(version_local)
    if remoto <= local:
        return False, data, ""
    return True, data, ""


def _descargar_binario(url: str, destino: str) -> bool:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "D.INV-Updater",
            "Accept": "application/octet-stream",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            with open(destino, "wb") as out:
                shutil.copyfileobj(resp, out)
        return True
    except (urllib.error.URLError, OSError, TimeoutError):
        return False


def _ruta_temporal_instalador(nombre_asset: str) -> str:
    """Ruta en el directorio temporal del sistema (nombre seguro)."""
    base = tempfile.gettempdir()
    seguro = re.sub(r"[^\w\.\-]", "_", nombre_asset) or "D_INV_Setup.exe"
    if not seguro.lower().endswith(".exe"):
        seguro += ".exe"
    return os.path.join(base, f"dinv_update_{seguro}")


def _lanzar_instalador(ruta_exe: str) -> None:
    """Windows: asocia el .exe al instalador; en otros SO intenta ejecutable directo."""
    ruta_exe = os.path.abspath(ruta_exe)
    if sys.platform == "win32":
        os.startfile(ruta_exe)
    else:
        os.chmod(ruta_exe, 0o755)
        import subprocess

        subprocess.Popen([ruta_exe], close_fds=True)


def flujo_actualizar_completo(version_local: str) -> tuple[bool, str]:
    """
    Si hay versión nueva: descarga el primer .exe de los Assets, lo guarda en %TEMP%,
    lo ejecuta con os.startfile (Windows) y la app debe cerrarse al instante después.
    """
    ok, data, err = hay_actualizacion_disponible(version_local)
    if not data:
        return False, err or "Sin datos del release."
    if not ok:
        return False, "Ya tienes la última versión publicada."

    url_exe, nombre_asset = _primer_asset_exe(data)
    if not url_exe or not nombre_asset:
        return (
            False,
            "El último release no incluye ningún instalador .exe en Assets. "
            "Sube el instalador generado con Inno Setup como adjunto del release.",
        )

    ruta_local = _ruta_temporal_instalador(nombre_asset)
    try:
        if os.path.isfile(ruta_local):
            try:
                os.remove(ruta_local)
            except OSError:
                pass
    except OSError:
        pass

    if not _descargar_binario(url_exe, ruta_local):
        return False, "Falló la descarga del instalador. Revisa tu conexión e inténtalo de nuevo."

    try:
        _lanzar_instalador(ruta_local)
    except OSError as e:
        return False, f"No se pudo iniciar el instalador: {e}"

    return True, ""


def consultar_solo_novedades(version_local: str) -> tuple[bool, str, str, str]:
    """
    Para la UI: (hay_actualización, tag_remoto, notas, error).
    """
    data = obtener_release_latest()
    if not data:
        return False, "", "", "No se pudo contactar GitHub."
    tag = (data.get("tag_name") or data.get("name") or "").strip()
    remoto = _normalizar_version_tag(tag)
    local = _normalizar_version_tag(version_local)
    body = (data.get("body") or "").strip() or "Sin notas de la versión."
    if remoto <= local:
        return False, tag, body, ""
    return True, tag, body, ""
