import sqlite3
import decimal
sqlite3.register_adapter(decimal.Decimal, float)
import psycopg2
import psycopg2.extensions
from psycopg2.pool import SimpleConnectionPool
import time
import configparser
import os
import socket
from contextlib import contextmanager
from datetime import datetime

import registro_errores
from config_negocio import cargar_variables_entorno, obtener_database_url

# =================================================================
# 🛡️ ESCUDO DEFINITIVO ANTI-CARACTERES RAROS (UTF-8 BOMB)
# =================================================================
def dec_seguro(valor, cursor):
    if valor is None: return None
    if isinstance(valor, str): return valor
    return valor.decode('utf-8', 'replace')

T_TEXTO = psycopg2.extensions.new_type((25, 1042, 1043), 'T_TEXTO', dec_seguro)
psycopg2.extensions.register_type(T_TEXTO)

mi_computador = socket.gethostname()
cargar_variables_entorno()
try:
    DB_URI = obtener_database_url()
except RuntimeError:
    DB_URI = ""

# Variables globales que se recargarán dinámicamente
config = configparser.ConfigParser()
ID_CAJA_LOCAL = 1
UUID_NEGOCIO = "NO_VINCULADO"
NUBE_POOL = None
MAX_CONEXIONES_NUBE = 4
TS_CANDIDATAS = ("fecha_actualizacion", "fecha_modificacion", "updated_at", "updated_on")

def recargar_configuracion():
    global ID_CAJA_LOCAL, UUID_NEGOCIO
    if os.path.exists('config.ini'):
        config.read('config.ini')
        try:
            ID_CAJA_LOCAL = int(config.get('GENERAL', 'id_caja', fallback="1"))
            UUID_NEGOCIO = config.get('GENERAL', 'uuid_negocio', fallback="NO_VINCULADO")
        except Exception as e:
            try:
                registro_errores.registrar_error(f"[sincronizador] recargar_configuracion: {e}", exc_info=True)
            except Exception:
                pass

recargar_configuracion()

def backup_forzado_inicial():
    if not os.path.exists("respaldos"): os.makedirs("respaldos")
    fecha = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    origen = "donde_palau.db"
    destino = f"respaldos/antes_de_sincronizar_{fecha}.db"
    if os.path.exists(origen):
        import shutil
        shutil.copy2(origen, destino)
        log(f"💾 Respaldo creado: {destino}")

@contextmanager
def conexion_local():
    """Conexión SQLite con timeout=15, WAL y UTF-8 seguro; se cierra al salir (incluso con error)."""
    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        conexion.execute("PRAGMA journal_mode=WAL;")
        conexion.text_factory = lambda b: b.decode("utf-8", "replace")
        yield conexion

def conectar_nube():
    global NUBE_POOL
    if NUBE_POOL is None:
        NUBE_POOL = SimpleConnectionPool(
            minconn=1,
            maxconn=MAX_CONEXIONES_NUBE,
            dsn=DB_URI,
        )
    conexion = NUBE_POOL.getconn()
    conexion.set_client_encoding("UTF8")
    return conexion


def devolver_conexion_nube(conexion):
    global NUBE_POOL
    if conexion is None:
        return
    if NUBE_POOL is not None:
        NUBE_POOL.putconn(conexion)
    else:
        conexion.close()


@contextmanager
def conexion_nube_context():
    conn = None
    try:
        conn = conectar_nube()
        yield conn
    finally:
        devolver_conexion_nube(conn)


def asegurar_tabla_estado_sync():
    with conexion_local() as local:
        cursor = local.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS estado_sync_nube (
                clave TEXT PRIMARY KEY,
                ultima_fecha_sync TEXT
            )
            """
        )
        local.commit()


def obtener_ultima_fecha_sync(clave):
    with conexion_local() as local:
        cursor = local.cursor()
        cursor.execute("SELECT ultima_fecha_sync FROM estado_sync_nube WHERE clave = ?", (clave,))
        fila = cursor.fetchone()
        return fila[0] if fila and fila[0] else "1970-01-01 00:00:00"


def guardar_ultima_fecha_sync(clave, fecha_iso):
    if not fecha_iso:
        return
    with conexion_local() as local:
        cursor = local.cursor()
        cursor.execute(
            """
            INSERT INTO estado_sync_nube (clave, ultima_fecha_sync)
            VALUES (?, ?)
            ON CONFLICT(clave) DO UPDATE SET ultima_fecha_sync = excluded.ultima_fecha_sync
            """,
            (clave, fecha_iso),
        )
        local.commit()


def resolver_columna_timestamp(cursor_nube, tabla):
    for col in TS_CANDIDATAS:
        cursor_nube.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_name = %s AND column_name = %s
            LIMIT 1
            """,
            (tabla, col),
        )
        if cursor_nube.fetchone():
            return col
    return None


def obtener_max_timestamp_nube(cursor_nube, tabla, columna_ts):
    if not columna_ts:
        return None
    cursor_nube.execute(
        f"SELECT MAX({columna_ts}) FROM {tabla} WHERE uuid_negocio = %s",
        (UUID_NEGOCIO,),
    )
    fila = cursor_nube.fetchone()
    return fila[0] if fila and fila[0] else None


def _to_iso_str(valor_ts):
    if valor_ts is None:
        return None
    if hasattr(valor_ts, "isoformat"):
        return valor_ts.isoformat(sep=" ")
    return str(valor_ts)

def log(mensaje):
    hora = datetime.now().strftime("[%H:%M:%S]")
    msg = f"{hora} {mensaje}"
    try:
        print(msg)
    except Exception as e:
        try:
            registro_errores.registrar_error(f"[sincronizador] log/print: {e}", exc_info=True)
        except Exception:
            pass
    try:
        with open("registro_sincronizacion.txt", "a", encoding="utf-8", errors="replace") as f:
            f.write(msg + "\n")
    except Exception as e:
        try:
            registro_errores.registrar_error(f"[sincronizador] log/archivo registro_sincronizacion.txt: {e}", exc_info=True)
        except Exception:
            pass


def _err_log(mensaje, exc_info=False):
    """Registra fallos del sincronizador en errores_pos.log (producción sin consola)."""
    try:
        registro_errores.registrar_error(f"[sincronizador] {mensaje}", exc_info=exc_info)
    except Exception:
        pass


# --- 0. NUBE (sin DDL desde el cliente) ---
# El esquema PostgreSQL lo crea control_maestro.inicializar_bd() con un rol con permisos DDL.
# El usuario cliente_pos solo tiene CRUD: cualquier CREATE/ALTER aquí fallaría con "permission denied for schema public".


def preparar_nube():
    """No-op: no ejecutar DDL contra PostgreSQL desde la caja ni el sincronizador."""
    log("☁️ Nube: DDL omitido (esquema debe existir vía Control Maestro).")

# --- REVISIÓN DE SALUD LOCAL ---
def asegurar_estructura_local():
    try:
        with conexion_local() as local:
            cursor = local.cursor()
            
            # Todas las tablas que necesitan la columna de sincronización
            tablas = [
                "productos", "ofertas", "ofertas_mixtas", "enlaces_cajas", 
                "lista_compras", "clientes_fiado", "registro_fiados", "categorias"
            ]
            
            for tabla in tablas:
                try:
                    # Intenta añadir la columna. Si ya existe, falla en silencio y sigue.
                    # Le ponemos DEFAULT 1 porque en un PC nuevo bajará todo de la nube (ya sincronizado)
                    cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN sincronizado NUMERIC DEFAULT 1")
                except Exception:
                    pass 
                    
            local.commit()
        log("🛡️ Estructura de base de datos local verificada y blindada.")
    except Exception as e:
        log(f"❌ Error en asegurar_estructura_local: {e}")
        _err_log(f"asegurar_estructura_local: {e}", exc_info=True)

# --- 1. SUBIR VENTAS ---
def subir_ventas():
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT id_venta, fecha, total, metodo_pago, activa, uuid FROM ventas WHERE sincronizado = 0")
            ventas = cursor_local.fetchall()
            
            if ventas:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                for v in ventas:
                    try:
                        id_local = v[0]
                        uuid_v = v[5]
                        
                        cursor_nube.execute("""
                            INSERT INTO ventas (uuid_negocio, uuid, fecha, total, metodo_pago, activa, id_caja_origen)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (uuid_negocio, uuid) DO UPDATE SET activa = EXCLUDED.activa;
                        """, (UUID_NEGOCIO, uuid_v, v[1], v[2], v[3], v[4], ID_CAJA_LOCAL))
                        
                        cursor_local.execute("SELECT codigo_producto, cantidad, precio_historico, subtotal FROM detalle_ventas WHERE id_venta = ?", (id_local,))
                        detalles = cursor_local.fetchall()
                        
                        cursor_nube.execute("DELETE FROM detalle_ventas WHERE uuid_negocio = %s AND uuid_venta = %s", (UUID_NEGOCIO, uuid_v))
                        for d in detalles:
                            cursor_nube.execute("""
                                INSERT INTO detalle_ventas (uuid_negocio, uuid_venta, codigo_producto, cantidad, precio_historico, subtotal)
                                VALUES (%s, %s, %s, %s, %s, %s)
                            """, (UUID_NEGOCIO, uuid_v, d[0], d[1], d[2], d[3]))
                        
                        cursor_local.execute("UPDATE ventas SET sincronizado = 1 WHERE id_venta = ?", (id_local,))
                        log(f"⬆️ Venta subida: {uuid_v}")
                    except Exception as e_ind:
                        log(f"⚠️ Error individual en Venta {v[0]}: {e_ind}")
                        _err_log(f"subir_ventas venta id={v[0]} / PostgreSQL: {e_ind}", exc_info=True)
                        nube.rollback()

                nube.commit()
            local.commit()
    except Exception as e:
        log(f"❌ Error masivo subiendo ventas: {e}")
        _err_log(f"subir_ventas masivo / PostgreSQL: {e}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

# --- 2. SUBIR PRODUCTOS ---
def subir_productos():
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT codigo, nombre, precio_venta, precio_compra, stock, tipo, es_granel, stock_delta FROM productos WHERE sincronizado = 0")
            prods = cursor_local.fetchall()
            
            if prods:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                for p in prods:
                    try:
                        delta = float(p[7]) if p[7] is not None else 0.0
                        cursor_nube.execute("""
                            INSERT INTO productos (uuid_negocio, codigo, nombre, precio_venta, precio_compra, stock, tipo, es_granel, sincronizado)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)
                            ON CONFLICT (uuid_negocio, codigo) DO UPDATE 
                            SET nombre = EXCLUDED.nombre, precio_venta = EXCLUDED.precio_venta, precio_compra = EXCLUDED.precio_compra,
                                stock = productos.stock + %s, tipo = EXCLUDED.tipo, es_granel = EXCLUDED.es_granel;
                        """, (UUID_NEGOCIO, p[0], p[1], p[2], p[3], p[4], p[5], p[6], delta)) 
                        
                        cursor_local.execute("UPDATE productos SET sincronizado = 1, stock_delta = 0 WHERE codigo = ?", (p[0],))
                        log(f"⬆️ Producto {p[0]} actualizado (Delta {delta})")
                    except Exception as e_ind:
                        log(f"⚠️ Error individual en Producto {p[0]}: {e_ind}")
                        _err_log(f"subir_productos codigo={p[0]} / PostgreSQL: {e_ind}", exc_info=True)
                        nube.rollback()
                nube.commit()
            local.commit()
    except Exception as e:
        log(f"❌ Error masivo subiendo productos: {e}")
        _err_log(f"subir_productos masivo / PostgreSQL: {e}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

# --- 3. BAJAR PRODUCTOS ---
def bajar_productos():
    try:
        with conexion_nube_context() as nube:
            cursor_nube = nube.cursor()
            col_ts = resolver_columna_timestamp(cursor_nube, "productos")
            ultima_local = obtener_ultima_fecha_sync("productos")
            max_nube = obtener_max_timestamp_nube(cursor_nube, "productos", col_ts)

            if col_ts and max_nube and _to_iso_str(max_nube) <= ultima_local:
                return

            if col_ts:
                cursor_nube.execute(
                    f"""
                    SELECT codigo, nombre, precio_venta, precio_compra, stock, tipo, es_granel, {col_ts}
                    FROM productos
                    WHERE uuid_negocio = %s AND {col_ts} > %s
                    """,
                    (UUID_NEGOCIO, ultima_local),
                )
            else:
                cursor_nube.execute(
                    "SELECT codigo, nombre, precio_venta, precio_compra, stock, tipo, es_granel, NULL FROM productos WHERE uuid_negocio = %s",
                    (UUID_NEGOCIO,),
                )
            productos_nube = cursor_nube.fetchall()

        if len(productos_nube) == 0:
            if col_ts and max_nube:
                guardar_ultima_fecha_sync("productos", _to_iso_str(max_nube))
            return

        max_visto = None
        with conexion_local() as local:
            cursor_local = local.cursor()
            for p_nube in productos_nube:
                try:
                    cod, nom, pv, pc, st, tip, gra, ts_nube = p_nube
                    pv, pc, st = float(pv or 0), float(pc or 0), float(st or 0)
                    if ts_nube:
                        ts_iso = _to_iso_str(ts_nube)
                        if max_visto is None or ts_iso > max_visto:
                            max_visto = ts_iso

                    cursor_local.execute(
                        "SELECT stock, precio_venta, sincronizado, nombre, precio_compra, tipo, es_granel FROM productos WHERE codigo = ?",
                        (cod,),
                    )
                    local_prod = cursor_local.fetchone()

                    if local_prod:
                        if local_prod[2] == 1:
                            cursor_local.execute(
                                "UPDATE productos SET nombre=?, precio_venta=?, precio_compra=?, stock=?, tipo=?, es_granel=?, sincronizado=1 WHERE codigo=?",
                                (nom, pv, pc, st, tip, gra, cod),
                            )
                    else:
                        cursor_local.execute(
                            "INSERT INTO productos (codigo, nombre, precio_venta, precio_compra, stock, tipo, es_granel, sincronizado) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                            (cod, nom, pv, pc, st, tip, gra),
                        )
                except Exception as e_ins:
                    log(f"⚠️ Error espejo en actualización {p_nube[0]}: {e_ins}")
                    _err_log(f"bajar_productos actualización {p_nube[0]}: {e_ins}", exc_info=True)
            local.commit()

        if col_ts:
            guardar_ultima_fecha_sync("productos", max_visto or _to_iso_str(max_nube))
    except Exception as e:
        log(f"❌ Error masivo bajando productos: {e}")
        _err_log(f"bajar_productos masivo: {e}", exc_info=True)

# --- 4. SUBIR ELIMINACIONES MASIVAS ---
def subir_eliminaciones():
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            
            tablas = [("papelera_productos", "productos", "codigo"), ("papelera_ofertas", "ofertas", "codigo_producto"), 
                      ("papelera_mixtas", "ofertas_mixtas", "tipo_producto"), ("papelera_clientes", "clientes_fiado", "uuid_cliente"),
                      ("papelera_fiados", "registro_fiados", "uuid_fiado"), ("papelera_categorias", "categorias", "nombre_lower")]
            
            for tabla_local, tabla_nube, columna in tablas:
                cursor_local.execute(f"CREATE TABLE IF NOT EXISTS {tabla_local} ({columna} TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
                cursor_local.execute(f"SELECT {columna} FROM {tabla_local} WHERE sincronizado = 0")
                items = cursor_local.fetchall()
                
                if items:
                    if not nube:
                        nube = conectar_nube()
                        cursor_nube = nube.cursor()
                    for (id_borrar,) in items:
                        try:
                            # Si estamos borrando un producto, matamos sus enlaces para que no queden fantasmas
                            if tabla_nube == "productos":
                                cursor_nube.execute("DELETE FROM enlaces_cajas WHERE uuid_negocio = %s AND codigo_caja = %s", (UUID_NEGOCIO, id_borrar))

                            cursor_nube.execute(f"DELETE FROM {tabla_nube} WHERE uuid_negocio = %s AND {columna} = %s", (UUID_NEGOCIO, id_borrar))
                            cursor_local.execute(f"UPDATE {tabla_local} SET sincronizado = 1 WHERE {columna} = ?", (id_borrar,))
                            log(f"🗑️ Eliminado de la red: {tabla_nube} -> {id_borrar}")
                        except Exception as e_ind:
                            log(f"⚠️ Error borrando {id_borrar}: {e_ind}")
                            _err_log(f"subir_eliminaciones {tabla_nube} id={id_borrar} / PostgreSQL: {e_ind}", exc_info=True)
                            nube.rollback()
            
            if nube:
                nube.commit()
            local.commit()
    except Exception as e:
        log(f"❌ Error masivo subiendo eliminaciones: {e}")
        _err_log(f"subir_eliminaciones masivo / PostgreSQL: {e}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

# --- 5. OTRAS SINCRONIZACIONES RESTANTES ---
def subir_cierres():
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT id_cierre, fecha, usuario, total_sistema, total_real, diferencia, uuid FROM cierres WHERE sincronizado = 0")
            pendientes = cursor_local.fetchall()
            if not pendientes: return

            nube = conectar_nube()
            cursor_nube = nube.cursor()
            for c in pendientes:
                try:
                    cursor_nube.execute("""
                        INSERT INTO cierres (uuid_negocio, uuid, fecha, usuario, total_sistema, total_real, diferencia, id_caja_origen)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (uuid_negocio, uuid) DO NOTHING;
                    """, (UUID_NEGOCIO, c[6], c[1], c[2], c[3], c[4], c[5], ID_CAJA_LOCAL))
                    cursor_local.execute("UPDATE cierres SET sincronizado = 1 WHERE id_cierre = ?", (c[0],))
                    log(f"⬆️ Cierre subido: {c[1]}")
                except Exception as e:
                    nube.rollback()
                    _err_log(f"subir_cierres fila cierre: {e}", exc_info=True)
            nube.commit()
            local.commit()
    except Exception as e:
        _err_log(f"subir_cierres masivo: {e}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

def sincronizar_enlaces():
    # ======== FASE 1: SUBIR ========
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT codigo_caja, codigo_unidad, cantidad_por_caja FROM enlaces_cajas WHERE sincronizado = 0")
            enlaces_subir = cursor_local.fetchall()
            
            if enlaces_subir:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                
                cajas_a_actualizar = set([e[0] for e in enlaces_subir])
                for caja in cajas_a_actualizar:
                    try:
                        cursor_nube.execute("DELETE FROM enlaces_cajas WHERE uuid_negocio = %s AND codigo_caja = %s", (UUID_NEGOCIO, caja))
                    except Exception as e:
                        nube.rollback()
                        _err_log(f"sincronizar_enlaces fase1 DELETE caja={caja}: {e}", exc_info=True)
                
                for enl in enlaces_subir:
                    try:
                        cant_segura = float(enl[2]) if enl[2] is not None else 0.0
                        cursor_nube.execute("""
                            INSERT INTO enlaces_cajas (uuid_negocio, codigo_caja, codigo_unidad, cantidad_por_caja)
                            VALUES (%s, %s, %s, %s)
                        """, (UUID_NEGOCIO, enl[0], enl[1], cant_segura))
                        cursor_local.execute("UPDATE enlaces_cajas SET sincronizado = 1 WHERE codigo_caja = ?", (enl[0],))
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_enlaces fase1 INSERT enlace {enl[0]}: {exc}", exc_info=True)
                nube.commit()
            local.commit()
    except Exception as e:
        _err_log(f"sincronizar_enlaces fase1 masivo: {e}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

    # ======== FASE 2: BAJAR ========
    try:
        with conexion_nube_context() as nube2:
            cursor_nube = nube2.cursor()
            col_ts = resolver_columna_timestamp(cursor_nube, "enlaces_cajas")
            ultima_local = obtener_ultima_fecha_sync("enlaces_cajas")
            max_nube = obtener_max_timestamp_nube(cursor_nube, "enlaces_cajas", col_ts)
            if col_ts and max_nube and _to_iso_str(max_nube) <= ultima_local:
                return

            if col_ts:
                cursor_nube.execute(
                    f"""
                    SELECT codigo_caja, codigo_unidad, cantidad_por_caja, {col_ts}
                    FROM enlaces_cajas
                    WHERE uuid_negocio = %s AND {col_ts} > %s
                    """,
                    (UUID_NEGOCIO, ultima_local),
                )
            else:
                cursor_nube.execute(
                    "SELECT codigo_caja, codigo_unidad, cantidad_por_caja, NULL FROM enlaces_cajas WHERE uuid_negocio = %s",
                    (UUID_NEGOCIO,),
                )
            enlaces_nube = cursor_nube.fetchall()

        with conexion_local() as local2:
            cursor_local2 = local2.cursor()
            max_visto = None
            for e_nube in enlaces_nube:
                try:
                    cant_descargada = float(e_nube[2]) if e_nube[2] is not None else 0.0
                    if e_nube[3]:
                        ts_iso = _to_iso_str(e_nube[3])
                        if max_visto is None or ts_iso > max_visto:
                            max_visto = ts_iso
                    cursor_local2.execute(
                        "DELETE FROM enlaces_cajas WHERE codigo_caja = ? AND codigo_unidad = ?",
                        (e_nube[0], e_nube[1]),
                    )
                    cursor_local2.execute(
                        "INSERT INTO enlaces_cajas (codigo_caja, codigo_unidad, cantidad_por_caja, sincronizado) VALUES (?, ?, ?, 1)",
                        (e_nube[0], e_nube[1], cant_descargada),
                    )
                except Exception as e:
                    _err_log(f"sincronizar_enlaces fase2 INSERT enlace {e_nube[0]}: {e}", exc_info=True)
            local2.commit()
        if col_ts and max_nube:
            guardar_ultima_fecha_sync("enlaces_cajas", max_visto or _to_iso_str(max_nube))
    except Exception as e:
        _err_log(f"sincronizar_enlaces fase2 masivo: {e}", exc_info=True)

def sincronizar_ofertas():
    # ======== FASE 1: SUBIR ========
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT codigo_producto, cantidad_requerida, precio_oferta FROM ofertas WHERE sincronizado = 0")
            ofertas_subir = cursor_local.fetchall()
            cursor_local.execute("SELECT tipo_producto, cantidad_requerida, precio_oferta FROM ofertas_mixtas WHERE sincronizado = 0")
            mixtas_subir = cursor_local.fetchall()
            
            if ofertas_subir or mixtas_subir:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                for o in ofertas_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO ofertas (uuid_negocio, codigo_producto, cantidad_requerida, precio_oferta)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (uuid_negocio, codigo_producto) DO UPDATE 
                            SET cantidad_requerida = EXCLUDED.cantidad_requerida, precio_oferta = EXCLUDED.precio_oferta;
                        """, (UUID_NEGOCIO, o[0], o[1], o[2]))
                        cursor_local.execute("UPDATE ofertas SET sincronizado = 1 WHERE codigo_producto = ?", (o[0],))
                        log(f"⬆️ Oferta subida: {o[0]}")
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_ofertas fase1 oferta {o[0]}: {exc}", exc_info=True)

                for m in mixtas_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO ofertas_mixtas (uuid_negocio, tipo_producto, cantidad_requerida, precio_oferta)
                            VALUES (%s, %s, %s, %s)
                            ON CONFLICT (uuid_negocio, tipo_producto) DO UPDATE 
                            SET cantidad_requerida = EXCLUDED.cantidad_requerida, precio_oferta = EXCLUDED.precio_oferta;
                        """, (UUID_NEGOCIO, m[0], m[1], m[2]))
                        cursor_local.execute("UPDATE ofertas_mixtas SET sincronizado = 1 WHERE tipo_producto = ?", (m[0],))
                        log(f"⬆️ Oferta Mixta subida: {m[0]}")
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_ofertas fase1 mixta {m[0]}: {exc}", exc_info=True)

                nube.commit()
            local.commit()
    except Exception as exc:
        _err_log(f"sincronizar_ofertas fase1 masivo: {exc}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

    # ======== FASE 2: BAJAR ========
    try:
        with conexion_nube_context() as nube2:
            cursor_nube = nube2.cursor()

            col_ts_of = resolver_columna_timestamp(cursor_nube, "ofertas")
            col_ts_mx = resolver_columna_timestamp(cursor_nube, "ofertas_mixtas")
            ult_of = obtener_ultima_fecha_sync("ofertas")
            ult_mx = obtener_ultima_fecha_sync("ofertas_mixtas")
            max_of = obtener_max_timestamp_nube(cursor_nube, "ofertas", col_ts_of)
            max_mx = obtener_max_timestamp_nube(cursor_nube, "ofertas_mixtas", col_ts_mx)

            if col_ts_of and max_of and _to_iso_str(max_of) <= ult_of:
                ofertas_nube = []
            elif col_ts_of:
                cursor_nube.execute(
                    f"""
                    SELECT codigo_producto, cantidad_requerida, precio_oferta, {col_ts_of}
                    FROM ofertas
                    WHERE uuid_negocio = %s AND {col_ts_of} > %s
                    """,
                    (UUID_NEGOCIO, ult_of),
                )
                ofertas_nube = cursor_nube.fetchall()
            else:
                cursor_nube.execute("SELECT codigo_producto, cantidad_requerida, precio_oferta, NULL FROM ofertas WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
                ofertas_nube = cursor_nube.fetchall()

            if col_ts_mx and max_mx and _to_iso_str(max_mx) <= ult_mx:
                mixtas_nube = []
            elif col_ts_mx:
                cursor_nube.execute(
                    f"""
                    SELECT tipo_producto, cantidad_requerida, precio_oferta, {col_ts_mx}
                    FROM ofertas_mixtas
                    WHERE uuid_negocio = %s AND {col_ts_mx} > %s
                    """,
                    (UUID_NEGOCIO, ult_mx),
                )
                mixtas_nube = cursor_nube.fetchall()
            else:
                cursor_nube.execute("SELECT tipo_producto, cantidad_requerida, precio_oferta, NULL FROM ofertas_mixtas WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
                mixtas_nube = cursor_nube.fetchall()

        with conexion_local() as local2:
            cursor_local2 = local2.cursor()
            max_of_visto = None
            max_mx_visto = None

            for o_nube in ofertas_nube:
                try:
                    cursor_local2.execute(
                        """
                        INSERT INTO ofertas (codigo_producto, cantidad_requerida, precio_oferta, sincronizado)
                        VALUES (?, ?, ?, 1)
                        ON CONFLICT(codigo_producto) DO UPDATE SET
                            cantidad_requerida = excluded.cantidad_requerida,
                            precio_oferta = excluded.precio_oferta,
                            sincronizado = 1
                        """,
                        (o_nube[0], o_nube[1], float(o_nube[2] or 0)),
                    )
                    if o_nube[3]:
                        ts_iso = _to_iso_str(o_nube[3])
                        if max_of_visto is None or ts_iso > max_of_visto:
                            max_of_visto = ts_iso
                except Exception as exc:
                    _err_log(f"sincronizar_ofertas fase2 INSERT oferta {o_nube[0]}: {exc}", exc_info=True)

            for m_nube in mixtas_nube:
                try:
                    cursor_local2.execute(
                        """
                        INSERT INTO ofertas_mixtas (tipo_producto, cantidad_requerida, precio_oferta, sincronizado)
                        VALUES (?, ?, ?, 1)
                        ON CONFLICT(tipo_producto) DO UPDATE SET
                            cantidad_requerida = excluded.cantidad_requerida,
                            precio_oferta = excluded.precio_oferta,
                            sincronizado = 1
                        """,
                        (m_nube[0], m_nube[1], float(m_nube[2] or 0)),
                    )
                    if m_nube[3]:
                        ts_iso = _to_iso_str(m_nube[3])
                        if max_mx_visto is None or ts_iso > max_mx_visto:
                            max_mx_visto = ts_iso
                except Exception as exc:
                    _err_log(f"sincronizar_ofertas fase2 INSERT mixta {m_nube[0]}: {exc}", exc_info=True)

            local2.commit()
        if col_ts_of and max_of:
            guardar_ultima_fecha_sync("ofertas", max_of_visto or _to_iso_str(max_of))
        if col_ts_mx and max_mx:
            guardar_ultima_fecha_sync("ofertas_mixtas", max_mx_visto or _to_iso_str(max_mx))
    except Exception as exc:
        _err_log(f"sincronizar_ofertas fase2 masivo: {exc}", exc_info=True)

def sincronizar_lista_compras():
    # SUBIR
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT codigo_producto, estado FROM lista_compras WHERE sincronizado = 0")
            items_subir = cursor_local.fetchall()

            if items_subir:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                for item in items_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO lista_compras (uuid_negocio, codigo_producto, estado, sincronizado)
                            VALUES (%s, %s, %s, 1)
                            ON CONFLICT (uuid_negocio, codigo_producto) DO UPDATE SET estado = EXCLUDED.estado, sincronizado = 1;
                        """, (UUID_NEGOCIO, item[0], item[1]))
                        cursor_local.execute("UPDATE lista_compras SET sincronizado = 1 WHERE codigo_producto = ?", (item[0],))
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_lista_compras subir producto={item[0]}: {exc}", exc_info=True)
                nube.commit()
            local.commit()
    except Exception as exc:
        _err_log(f"sincronizar_lista_compras subir masivo: {exc}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

    # BAJAR
    try:
        with conexion_nube_context() as nube2:
            cursor_nube = nube2.cursor()
            col_ts = resolver_columna_timestamp(cursor_nube, "lista_compras")
            ultima_local = obtener_ultima_fecha_sync("lista_compras")
            max_nube = obtener_max_timestamp_nube(cursor_nube, "lista_compras", col_ts)
            if col_ts and max_nube and _to_iso_str(max_nube) <= ultima_local:
                return

            if col_ts:
                cursor_nube.execute(
                    f"""
                    SELECT codigo_producto, estado, {col_ts}
                    FROM lista_compras
                    WHERE uuid_negocio = %s AND {col_ts} > %s
                    """,
                    (UUID_NEGOCIO, ultima_local),
                )
            else:
                cursor_nube.execute("SELECT codigo_producto, estado, NULL FROM lista_compras WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
            items_nube = cursor_nube.fetchall()

        with conexion_local() as local2:
            cursor_local2 = local2.cursor()
            max_visto = None
            for item_nube in items_nube:
                try:
                    cursor_local2.execute(
                        "INSERT OR REPLACE INTO lista_compras (codigo_producto, estado, sincronizado) VALUES (?, ?, 1)",
                        (item_nube[0], item_nube[1]),
                    )
                    if item_nube[2]:
                        ts_iso = _to_iso_str(item_nube[2])
                        if max_visto is None or ts_iso > max_visto:
                            max_visto = ts_iso
                except Exception as exc:
                    _err_log(f"sincronizar_lista_compras bajar producto={item_nube[0]}: {exc}", exc_info=True)
            local2.commit()
        if col_ts and max_nube:
            guardar_ultima_fecha_sync("lista_compras", max_visto or _to_iso_str(max_nube))
    except Exception as exc:
        _err_log(f"sincronizar_lista_compras bajar masivo: {exc}", exc_info=True)

def sincronizar_fiados():
    # SUBIR
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT uuid_cliente, nombre FROM clientes_fiado WHERE sincronizado = 0")
            clientes_subir = cursor_local.fetchall()
            cursor_local.execute("SELECT uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion FROM registro_fiados WHERE sincronizado = 0")
            registros_subir = cursor_local.fetchall()

            if clientes_subir or registros_subir:
                nube = conectar_nube()
                cursor_nube = nube.cursor()

                for c in clientes_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO clientes_fiado (uuid_negocio, uuid_cliente, nombre, sincronizado)
                            VALUES (%s, %s, %s, 1)
                            ON CONFLICT (uuid_negocio, uuid_cliente) DO UPDATE SET nombre = EXCLUDED.nombre, sincronizado = 1;
                        """, (UUID_NEGOCIO, c[0], c[1]))
                        cursor_local.execute("UPDATE clientes_fiado SET sincronizado = 1 WHERE uuid_cliente = ?", (c[0],))
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_fiados subir cliente {c[0]}: {exc}", exc_info=True)

                for r in registros_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO registro_fiados (uuid_negocio, uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, sincronizado)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, 1)
                            ON CONFLICT (uuid_negocio, uuid_fiado) DO UPDATE 
                            SET monto = EXCLUDED.monto, fecha = EXCLUDED.fecha, descripcion = EXCLUDED.descripcion, sincronizado = 1;
                        """, (UUID_NEGOCIO, r[0], r[1], r[2], r[3], r[4], r[5]))
                        cursor_local.execute("UPDATE registro_fiados SET sincronizado = 1 WHERE uuid_fiado = ?", (r[0],))
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_fiados subir registro {r[0]}: {exc}", exc_info=True)
                nube.commit()
            local.commit()
    except Exception as exc:
        _err_log(f"sincronizar_fiados subir masivo: {exc}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

    # BAJAR
    try:
        with conexion_nube_context() as nube2:
            cursor_nube = nube2.cursor()
            col_ts_clientes = resolver_columna_timestamp(cursor_nube, "clientes_fiado")
            col_ts_registros = resolver_columna_timestamp(cursor_nube, "registro_fiados")
            ult_cli = obtener_ultima_fecha_sync("clientes_fiado")
            ult_reg = obtener_ultima_fecha_sync("registro_fiados")
            max_cli = obtener_max_timestamp_nube(cursor_nube, "clientes_fiado", col_ts_clientes)
            max_reg = obtener_max_timestamp_nube(cursor_nube, "registro_fiados", col_ts_registros)

            if col_ts_clientes and max_cli and _to_iso_str(max_cli) <= ult_cli:
                clientes_nube = []
            elif col_ts_clientes:
                cursor_nube.execute(
                    f"""
                    SELECT uuid_cliente, nombre, {col_ts_clientes}
                    FROM clientes_fiado
                    WHERE uuid_negocio = %s AND {col_ts_clientes} > %s
                    """,
                    (UUID_NEGOCIO, ult_cli),
                )
                clientes_nube = cursor_nube.fetchall()
            else:
                cursor_nube.execute("SELECT uuid_cliente, nombre, NULL FROM clientes_fiado WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
                clientes_nube = cursor_nube.fetchall()

            if col_ts_registros and max_reg and _to_iso_str(max_reg) <= ult_reg:
                registros_nube = []
            elif col_ts_registros:
                cursor_nube.execute(
                    f"""
                    SELECT uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, {col_ts_registros}
                    FROM registro_fiados
                    WHERE uuid_negocio = %s AND {col_ts_registros} > %s
                    """,
                    (UUID_NEGOCIO, ult_reg),
                )
                registros_nube = cursor_nube.fetchall()
            else:
                cursor_nube.execute("SELECT uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, NULL FROM registro_fiados WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
                registros_nube = cursor_nube.fetchall()

        with conexion_local() as local2:
            cursor_local2 = local2.cursor()
            max_cli_visto = None
            max_reg_visto = None

            for c in clientes_nube:
                cursor_local2.execute("INSERT OR REPLACE INTO clientes_fiado (uuid_cliente, nombre, sincronizado) VALUES (?, ?, 1)", (c[0], c[1]))
                if c[2]:
                    ts_iso = _to_iso_str(c[2])
                    if max_cli_visto is None or ts_iso > max_cli_visto:
                        max_cli_visto = ts_iso
            
            for r in registros_nube:
                monto_float = float(r[2]) if r[2] is not None else 0.0
                cursor_local2.execute("INSERT OR REPLACE INTO registro_fiados (uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, sincronizado) VALUES (?, ?, ?, ?, ?, ?, 1)", (r[0], r[1], monto_float, r[3], r[4], r[5]))
                if r[6]:
                    ts_iso = _to_iso_str(r[6])
                    if max_reg_visto is None or ts_iso > max_reg_visto:
                        max_reg_visto = ts_iso

            local2.commit()
        if col_ts_clientes and max_cli:
            guardar_ultima_fecha_sync("clientes_fiado", max_cli_visto or _to_iso_str(max_cli))
        if col_ts_registros and max_reg:
            guardar_ultima_fecha_sync("registro_fiados", max_reg_visto or _to_iso_str(max_reg))
    except Exception as exc:
        _err_log(f"sincronizar_fiados bajar masivo: {exc}", exc_info=True)

def sincronizar_categorias():
    # SUBIR
    nube = None
    try:
        with conexion_local() as local:
            cursor_local = local.cursor()
            cursor_local.execute("SELECT nombre_lower, nombre_display FROM categorias WHERE sincronizado = 0")
            categorias_subir = cursor_local.fetchall()

            if categorias_subir:
                nube = conectar_nube()
                cursor_nube = nube.cursor()
                for c in categorias_subir:
                    try:
                        cursor_nube.execute("""
                            INSERT INTO categorias (uuid_negocio, nombre_lower, nombre_display)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (uuid_negocio, nombre_lower) DO UPDATE SET nombre_display = EXCLUDED.nombre_display;
                        """, (UUID_NEGOCIO, c[0], c[1]))
                        cursor_local.execute("UPDATE categorias SET sincronizado = 1 WHERE nombre_lower = ?", (c[0],))
                    except Exception as exc:
                        nube.rollback()
                        _err_log(f"sincronizar_categorias subir {c[0]}: {exc}", exc_info=True)
                nube.commit()
            local.commit()
    except Exception as exc:
        _err_log(f"sincronizar_categorias subir masivo: {exc}", exc_info=True)
    finally:
        if nube is not None:
            devolver_conexion_nube(nube)

    # BAJAR
    try:
        with conexion_nube_context() as nube2:
            cursor_nube = nube2.cursor()
            col_ts = resolver_columna_timestamp(cursor_nube, "categorias")
            ultima_local = obtener_ultima_fecha_sync("categorias")
            max_nube = obtener_max_timestamp_nube(cursor_nube, "categorias", col_ts)
            if col_ts and max_nube and _to_iso_str(max_nube) <= ultima_local:
                return

            if col_ts:
                cursor_nube.execute(
                    f"""
                    SELECT nombre_lower, nombre_display, {col_ts}
                    FROM categorias
                    WHERE uuid_negocio = %s AND {col_ts} > %s
                    """,
                    (UUID_NEGOCIO, ultima_local),
                )
            else:
                cursor_nube.execute("SELECT nombre_lower, nombre_display, NULL FROM categorias WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
            categorias_nube = cursor_nube.fetchall()

        with conexion_local() as local2:
            cursor_local2 = local2.cursor()
            max_visto = None

            for c_nube in categorias_nube:
                cursor_local2.execute("INSERT OR REPLACE INTO categorias (nombre_lower, nombre_display, sincronizado) VALUES (?, ?, 1)", (c_nube[0], c_nube[1]))
                if c_nube[2]:
                    ts_iso = _to_iso_str(c_nube[2])
                    if max_visto is None or ts_iso > max_visto:
                        max_visto = ts_iso

            local2.commit()
        if col_ts and max_nube:
            guardar_ultima_fecha_sync("categorias", max_visto or _to_iso_str(max_nube))
    except Exception as exc:
        _err_log(f"sincronizar_categorias bajar masivo: {exc}", exc_info=True)

# --- BUCLE PRINCIPAL CON CENTINELA DURMIENTE ---
if __name__ == "__main__":
    registro_errores.inicializar_registro_errores()
    print("🚀 D.INV — Sincronizador multi-tenant (SaaS) iniciado")
    backup_forzado_inicial()
    asegurar_estructura_local()
    asegurar_tabla_estado_sync()
    while True:
        recargar_configuracion()
        
        if UUID_NEGOCIO == "NO_VINCULADO":
            log("🔒 MODO LOCAL: Sin licencia activa. Durmiendo 30 seg...")
            time.sleep(30)
            continue 
        
        # 🟢 VERIFICACIÓN DE ESTADO EN LA NUBE
        try:
            nube = conectar_nube()
            cursor = nube.cursor()
            cursor.execute("SELECT estado FROM licencias WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
            res = cursor.fetchone()
            devolver_conexion_nube(nube)

            if res and res[0] == 0:
                log("⛔ LICENCIA SUSPENDIDA: Sincronización bloqueada por el administrador.")
                time.sleep(60) # Duerme más tiempo si está suspendida
                continue
        except Exception as e:
            log(f"⚠️ Error verificando estado de licencia: {e}")
            _err_log(f"verificación licencia / PostgreSQL: {e}", exc_info=True)
            # Si no hay internet, el sincronizador simplemente fallará en los pasos siguientes,
            # pero permitimos que siga intentando por si es solo un micro-corte.
        # 🟢 MODO CLOUD
        log(f"📡 Conectado a nube bajo perfil: {UUID_NEGOCIO[:8]}...")
        try:
            preparar_nube()
            
            subir_productos()
            subir_ventas()
            subir_cierres()
            subir_eliminaciones()
            bajar_productos() 
            
            sincronizar_enlaces()
            sincronizar_ofertas()
            sincronizar_lista_compras()
            sincronizar_fiados()
            sincronizar_categorias()
            
        except Exception as e:
            log(f"Error General en el Bucle: {e}")
            _err_log(f"bucle principal sincronización: {e}", exc_info=True)

        time.sleep(15)