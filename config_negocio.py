"""Rutas y validación de config.ini (misma carpeta que el .exe o el proyecto, no el cwd)."""
import configparser
import os
import sys
import datetime


def directorio_datos_app():
    """Carpeta del ejecutable (frozen) o del proyecto (donde está este módulo)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


_env_cargado = False


def ruta_env():
    """Archivo .env junto al ejecutable o al proyecto (no subir a Git)."""
    return os.path.join(directorio_datos_app(), ".env")


def cargar_variables_entorno():
    """
    Carga claves desde .env en os.environ (una vez por proceso).
    Formato: CLAVE=valor  (# comentarios y líneas vacías ignoradas).
    """
    global _env_cargado
    if _env_cargado:
        return
    _env_cargado = True
    path = ruta_env()
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                    val = val[1:-1]
                if key:
                    os.environ[key] = val
    except OSError:
        pass


def obtener_database_url():
    """
    URI PostgreSQL para la app (cajas, sincronizador, vistas que usan rol cliente_pos).
    Variable de entorno: DATABASE_URL
    """
    cargar_variables_entorno()
    u = (os.environ.get("DATABASE_URL") or "").strip()
    if not u:
        raise RuntimeError(
            "Falta DATABASE_URL. Copia .env.example a .env en la carpeta de la aplicación "
            "y define la URI de PostgreSQL."
        )
    return u


def obtener_database_url_maestro():
    """
    URI PostgreSQL con permisos de administración (solo control_maestro).
    Variable: DATABASE_URL_MAESTRO. Si no existe, usa DATABASE_URL (puede fallar en DDL).
    """
    cargar_variables_entorno()
    u = (os.environ.get("DATABASE_URL_MAESTRO") or "").strip()
    if u:
        return u
    u = (os.environ.get("DATABASE_URL") or "").strip()
    if not u:
        raise RuntimeError(
            "Falta DATABASE_URL_MAESTRO o DATABASE_URL en .env para Control Maestro."
        )
    return u


def ruta_config_ini():
    return os.path.join(directorio_datos_app(), "config.ini")


def trace_onboarding(mensaje):
    """Siempre visible: stderr + onboarding_debug.log (el cwd no afecta la ruta)."""
    linea = f"{datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {mensaje}"
    try:
        sys.stderr.write(linea + "\n")
        sys.stderr.flush()
    except Exception:
        pass
    try:
        log_path = os.path.join(directorio_datos_app(), "onboarding_debug.log")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(linea + "\n")
    except Exception:
        pass


def uuid_negocio_en_config_valido():
    """
    True solo si existe [GENERAL] uuid_negocio con valor no vacío y distinto de NO_VINCULADO.
    """
    p = ruta_config_ini()
    if not os.path.exists(p):
        return False
    cfg = configparser.ConfigParser()
    try:
        cfg.read(p, encoding="utf-8")
    except Exception:
        cfg.read(p)
    try:
        raw = cfg.get("GENERAL", "uuid_negocio", fallback=None)
    except (configparser.NoSectionError, configparser.NoOptionError):
        return False
    if raw is None:
        return False
    s = str(raw).strip()
    if not s:
        return False
    return s.upper() != "NO_VINCULADO"


def ruta_db_local():
    """Misma carpeta que config.ini / ejecutable (evita cwd distinto)."""
    return os.path.join(directorio_datos_app(), "donde_palau.db")


def perfil_local_incompleto():
    """
    True si no hay ningún registro en perfil_negocio (falta nombre del local, datos de marca, etc.).
    Ante error de BD se considera incompleto para no dejar pasar en estado inconsistente.
    """
    import sqlite3

    db = ruta_db_local()
    if not os.path.exists(db):
        return True
    try:
        with sqlite3.connect(db, timeout=15) as cx:
            cur = cx.cursor()
            cur.execute("SELECT COUNT(*) FROM perfil_negocio")
            n = cur.fetchone()[0]
        return int(n or 0) == 0
    except Exception:
        return True


def onboarding_forzado_pendiente():
    """
    Doble candado: hace falta onboarding si no hay UUID válido en config O no hay perfil local en SQLite.
    """
    if not uuid_negocio_en_config_valido():
        return True
    if perfil_local_incompleto():
        return True
    return False


def ruta_icono_app_png():
    """Logo PNG (barra de título / iconphoto). Carpeta junto al .exe o al proyecto."""
    return os.path.join(directorio_datos_app(), "assets", "logo_app.png")


def ruta_icono_app_ico():
    """Opcional: mismo logo en .ico para iconbitmap en entornos donde PNG falle."""
    return os.path.join(directorio_datos_app(), "assets", "logo_app.ico")


def aplicar_icono_app(ventana_raiz):
    """
    Sustituye el icono por defecto de Tk por el logo D.INV.
    - Preferencia: assets/logo_app.ico (Windows barra de tareas con algunos temas).
    - Si no hay .ico: assets/logo_app.png con PhotoImage.
    iconphoto(True, img) aplica el PNG a la raíz y a los Toplevel hijos.
    Mantiene referencia en ventana_raiz._dinv_icon_photo para evitar recolección de basura.
    """
    import tkinter as tk

    ruta_ico = ruta_icono_app_ico()
    if os.path.isfile(ruta_ico):
        try:
            ventana_raiz.iconbitmap(ruta_ico)
            return
        except tk.TclError:
            pass

    ruta_png = ruta_icono_app_png()
    if not os.path.isfile(ruta_png):
        return
    try:
        img = tk.PhotoImage(master=ventana_raiz, file=ruta_png)
        ventana_raiz.iconphoto(True, img)
        ventana_raiz._dinv_icon_photo = img
    except tk.TclError:
        pass
