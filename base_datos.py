import sqlite3
import os
import shutil
from contextlib import contextmanager
from datetime import datetime

# Centralizamos el nombre de la base de datos para no repetirlo
DB_NAME = "donde_palau.db"

# Tablas donde ALTER TABLE ADD COLUMN está permitido (evita inyección por nombres dinámicos)
_TABLAS_MIGRACION = frozenset({"productos", "ventas", "cierres", "registro_inflacion"})


@contextmanager
def obtener_conexion():
    """Conexión SQLite (timeout=15, WAL). Uso obligatorio: with obtener_conexion() as conexion:"""
    conexion = sqlite3.connect(DB_NAME, timeout=15)
    try:
        conexion.execute("PRAGMA journal_mode=WAL;")
        yield conexion
    finally:
        conexion.close()


def _tabla_existe(cursor, nombre_tabla):
    cursor.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=? LIMIT 1",
        (nombre_tabla,),
    )
    return cursor.fetchone() is not None


def _columnas_existentes(cursor, tabla):
    """Devuelve el conjunto de nombres de columna para una tabla (PRAGMA table_info)."""
    if tabla not in _TABLAS_MIGRACION:
        raise ValueError(f"Tabla no autorizada para migración: {tabla}")
    cursor.execute(f"PRAGMA table_info({tabla})")
    return {row[1] for row in cursor.fetchall()}


def _agregar_columna_si_falta(cursor, tabla, nombre_columna, definicion_sql):
    """
    Añade una columna solo si no existe. Sin DROP TABLE.
    Usa try/except sqlite3.OperationalError ante carreras o esquemas raros.
    definicion_sql: p.ej. 'INTEGER DEFAULT 1' o 'TEXT'
    """
    if tabla not in _TABLAS_MIGRACION:
        raise ValueError(f"Tabla no autorizada para migración: {tabla}")
    if not _tabla_existe(cursor, tabla):
        return
    try:
        cols = _columnas_existentes(cursor, tabla)
    except sqlite3.OperationalError:
        return
    if nombre_columna in cols:
        return
    print(f"🔧 Migración segura: agregando '{nombre_columna}' en {tabla} ({definicion_sql})...")
    try:
        cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre_columna} {definicion_sql}")
    except sqlite3.OperationalError as e:
        msg = str(e).lower()
        if "duplicate column" in msg or "already exists" in msg:
            return
        raise


def _asegurar_tabla_enlaces_cajas(cursor):
    """
    Regla 3: estructura final sin DROP — CREATE IF NOT EXISTS + columnas faltantes.
    Columnas: id_enlace, codigo_caja, codigo_unidad, cantidad_por_caja, sincronizado
    """
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS enlaces_cajas (
            id_enlace INTEGER PRIMARY KEY AUTOINCREMENT,
            codigo_caja TEXT,
            codigo_unidad TEXT,
            cantidad_por_caja REAL,
            sincronizado INTEGER DEFAULT 0
        )
        """
    )
    if not _tabla_existe(cursor, "enlaces_cajas"):
        return
    cursor.execute("PRAGMA table_info(enlaces_cajas)")
    cols = {row[1] for row in cursor.fetchall()}
    aditivas = [
        ("codigo_caja", "TEXT"),
        ("codigo_unidad", "TEXT"),
        ("cantidad_por_caja", "REAL DEFAULT 0"),
        ("sincronizado", "INTEGER DEFAULT 0"),
    ]
    for nombre_col, definicion in aditivas:
        if nombre_col in cols:
            continue
        print(f"🔧 Migración enlaces_cajas: agregando '{nombre_col}'...")
        try:
            cursor.execute(f"ALTER TABLE enlaces_cajas ADD COLUMN {nombre_col} {definicion}")
        except sqlite3.OperationalError as e:
            msg = str(e).lower()
            if "duplicate column" in msg or "already exists" in msg:
                continue
            raise


def ejecutar_migraciones_seguras(cursor):
    """
    Motor de migraciones v1.0 → SaaS (solo ALTER ADD; sin DROP de tablas de negocio).

    Regla 1 — ventas.activa: DEFAULT 1 obligatorio; si falta o era DEFAULT 0, el historial
    podría interpretarse como anulado.

    Regla 2 — sincronizado en tablas con mucho historial: al AÑADIR columna en BD vieja,
    usar DEFAULT 1 para filas heredadas (ya consideradas persistidas/local); las inserciones
    nuevas en código deben fijar sincronizado=0 cuando deban subir a la nube.

    Regla 3 — tablas nuevas / enlaces_cajas: ver _asegurar_tabla_enlaces_cajas e IF NOT EXISTS arriba.
    """
    # --- ventas: activa antes que sincronizado (orden relevante para lectura mental) ---
    _agregar_columna_si_falta(cursor, "ventas", "activa", "INTEGER DEFAULT 1")
    _agregar_columna_si_falta(cursor, "ventas", "uuid", "TEXT")
    _agregar_columna_si_falta(cursor, "ventas", "sincronizado", "INTEGER DEFAULT 1")

    # productos: es_granel / stock_delta no son flags de sync
    _agregar_columna_si_falta(cursor, "productos", "es_granel", "INTEGER DEFAULT 0")
    _agregar_columna_si_falta(cursor, "productos", "stock_delta", "REAL DEFAULT 0")
    _agregar_columna_si_falta(cursor, "productos", "sincronizado", "INTEGER DEFAULT 1")

    _agregar_columna_si_falta(cursor, "cierres", "uuid", "TEXT")
    _agregar_columna_si_falta(cursor, "cierres", "sincronizado", "INTEGER DEFAULT 1")

    # Historial de inflación: mismo criterio anti-saturación al migrar desde v1
    _agregar_columna_si_falta(cursor, "registro_inflacion", "sincronizado", "INTEGER DEFAULT 1")


def realizar_backup_db():
    try:
        if not os.path.exists("respaldos"):
            os.makedirs("respaldos")
        
        fecha_str = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        nombre_backup = f"respaldos/backup_{fecha_str}.db"
        
        if os.path.exists(DB_NAME):
            shutil.copy2(DB_NAME, nombre_backup)
            print(f"✅ Respaldo creado: {nombre_backup}")
            
            lista_backups = sorted(os.listdir("respaldos"))
            while len(lista_backups) > 10:
                os.remove(os.path.join("respaldos", lista_backups[0]))
                lista_backups.pop(0)
                
    except Exception as e:
        print(f"⚠️ No se pudo crear respaldo: {e}")

def inicializar_usuarios_db():
    with obtener_conexion() as conexion:
        cursor = conexion.cursor()

        # --- CREACIÓN DE TABLAS BÁSICAS (bases nuevas: numéricos como REAL donde aplica) ---
        cursor.execute('''CREATE TABLE IF NOT EXISTS perfil_negocio (uuid_negocio TEXT PRIMARY KEY, nickname TEXT UNIQUE, nombre TEXT, direccion TEXT, telefono TEXT, mensaje_boleta TEXT, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS usuarios (id_usuario INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT, username TEXT UNIQUE, password TEXT, rol TEXT)''')
        # Bases nuevas: filas nuevas con sincronizado=0 por defecto; migraciones ALTER usan DEFAULT 1 solo al añadir columna en BD heredada
        cursor.execute('''CREATE TABLE IF NOT EXISTS ventas (id_venta INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, total REAL, metodo_pago TEXT, sincronizado INTEGER DEFAULT 0, activa INTEGER DEFAULT 1, uuid TEXT)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS detalle_ventas (id_detalle INTEGER PRIMARY KEY AUTOINCREMENT, id_venta INTEGER, codigo_producto TEXT, cantidad REAL, precio_historico REAL, subtotal REAL)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS productos (codigo TEXT PRIMARY KEY, nombre TEXT, precio_venta REAL, precio_compra REAL, stock REAL, tipo TEXT, sincronizado INTEGER DEFAULT 0, es_granel INTEGER DEFAULT 0, stock_delta REAL DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS cierres (id_cierre INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, usuario TEXT, total_sistema REAL, total_real REAL, diferencia REAL, uuid TEXT, sincronizado INTEGER DEFAULT 0)''')

        # --- TABLAS DE OFERTAS Y PACKS ---
        cursor.execute('''CREATE TABLE IF NOT EXISTS ofertas (id_oferta INTEGER PRIMARY KEY AUTOINCREMENT, codigo_producto TEXT UNIQUE, cantidad_requerida REAL, precio_oferta REAL, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS ofertas_mixtas (id_mixta INTEGER PRIMARY KEY AUTOINCREMENT, tipo_producto TEXT UNIQUE, cantidad_requerida REAL, precio_oferta REAL, sincronizado INTEGER DEFAULT 0)''')

        _asegurar_tabla_enlaces_cajas(cursor)

        # --- TABLAS SECUNDARIAS (SaaS / operación) ---
        cursor.execute('''CREATE TABLE IF NOT EXISTS papelera_productos (codigo TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS registro_inflacion (id_registro INTEGER PRIMARY KEY AUTOINCREMENT, codigo_producto TEXT, fecha TEXT, costo_anterior REAL, costo_nuevo REAL, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS lista_compras (codigo_producto TEXT PRIMARY KEY, estado TEXT DEFAULT 'pendiente', sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS clientes_fiado (uuid_cliente TEXT PRIMARY KEY, nombre TEXT, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS registro_fiados (uuid_fiado TEXT PRIMARY KEY, uuid_cliente TEXT, monto REAL, fecha TEXT, uuid_venta TEXT, descripcion TEXT, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS papelera_clientes (uuid_cliente TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS papelera_fiados (uuid_fiado TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)''')
        
        cursor.execute('''CREATE TABLE IF NOT EXISTS cajas_red (
            hwid VARCHAR(255) PRIMARY KEY,
            uuid_negocio VARCHAR(255),
            fecha_reg VARCHAR(50)
        )''')

        # --- MOTOR DE MIGRACIONES SEGURAS (v1.0 → actual, sin perder historial) ---
        ejecutar_migraciones_seguras(cursor)

        # --- CATEGORÍAS ---
        cursor.execute('''CREATE TABLE IF NOT EXISTS categorias (nombre_lower TEXT PRIMARY KEY, nombre_display TEXT, sincronizado INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS papelera_categorias (nombre_lower TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)''')
        
        cursor.execute("SELECT DISTINCT tipo FROM productos WHERE tipo IS NOT NULL AND tipo != ''")
        tipos_existentes = [row[0] for row in cursor.fetchall()]
        categorias_base = ["General", "Bebida", "Lácteo", "Cecina", "Verdura", "Fruta", "Abarrote", "Congelado", "Limpieza", "Panadería", "Alcohol", "Mascotas"]
        todas_las_cat = list(set(tipos_existentes + categorias_base))
        for c in todas_las_cat:
            cursor.execute("INSERT OR IGNORE INTO categorias (nombre_lower, nombre_display, sincronizado) VALUES (?, ?, 0)", (c.lower(), c))

        conexion.commit()

def obtener_siguiente_folio(id_caja):
    """Obtiene el folio calculando el último ID, requiere que se le pase el ID_CAJA de la configuración"""
    with obtener_conexion() as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT MAX(id_venta) FROM ventas")
        resultado = cursor.fetchone()
        ultimo_id = resultado[0] if resultado and resultado[0] is not None else 0
    return f"{id_caja}-{ultimo_id + 1}"
