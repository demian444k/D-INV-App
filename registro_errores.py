"""
Registro persistente de errores para D.INV (POS) en producción (.exe sin consola).
Escribe en errores_pos.log: fecha/hora, archivo, línea y mensaje (y traceback si exc_info).
"""
import logging
import os
import sys

_logger = None


def _directorio_base():
    """Carpeta del ejecutable (frozen) o del proyecto."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def inicializar_registro_errores():
    """Idempotente: prepara el logger y el archivo errores_pos.log."""
    global _logger
    if _logger is not None:
        return _logger

    log_path = os.path.join(_directorio_base(), "errores_pos.log")
    _logger = logging.getLogger("dinv.errores_pos")
    _logger.setLevel(logging.DEBUG)
    _logger.handlers.clear()

    handler = logging.FileHandler(log_path, encoding="utf-8")
    handler.setLevel(logging.ERROR)
    # El origen (archivo:línea del llamador) va dentro del mensaje para reflejar el .py real (p. ej. pantalla_caja).
    handler.setFormatter(
        logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    _logger.addHandler(handler)
    _logger.propagate = False
    return _logger


def registrar_error(mensaje, exc_info=False):
    """
    Registra un ERROR en errores_pos.log.
    exc_info=True solo dentro de un bloque except (incluye traceback).
    El campo filename/lineno del registro apunta a quien llama a registrar_error.
    """
    import inspect

    lg = inicializar_registro_errores()
    frame = inspect.currentframe().f_back
    if frame is not None:
        origen = f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}"
        texto = f"{origen} | {mensaje}"
    else:
        texto = mensaje
    lg.error(texto, exc_info=exc_info)
