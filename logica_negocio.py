import math
import sqlite3
from base_datos import obtener_conexion

def calcular_stock_real(cursor, codigo):
    cursor.execute("SELECT stock, tipo FROM productos WHERE codigo = ?", (codigo,))
    res = cursor.fetchone()
    if not res: return 0
    stock_fisico, tipo = res
    
    if tipo != 'Pack':
        return stock_fisico
        
    # Si es Pack, buscamos a sus hijos (y a los hijos de sus hijos)
    cursor.execute("SELECT codigo_unidad, cantidad_por_caja FROM enlaces_cajas WHERE codigo_caja = ?", (codigo,))
    hijos = cursor.fetchall()
    if not hijos: return 0
    
    max_cajas = 999999.0
    for cod_hijo, cant_necesaria in hijos:
        stock_hijo = calcular_stock_real(cursor, cod_hijo) # Recursividad
        cn = float(cant_necesaria) if cant_necesaria is not None else 0.0
        if cn > 0:
            max_cajas = min(max_cajas, math.floor(stock_hijo / cn + 1e-12))
        else:
            max_cajas = 0.0
    return max_cajas

def modificar_stock_recursivo(cursor, codigo, cantidad_a_modificar, lista_alertas=None):
    if lista_alertas is None: lista_alertas = []
    
    cursor.execute("SELECT nombre, tipo FROM productos WHERE codigo = ?", (codigo,))
    res = cursor.fetchone()
    if not res: return lista_alertas
    nombre_prod, tipo = res
    
    if tipo == 'Pack':
        cursor.execute("SELECT codigo_unidad, cantidad_por_caja FROM enlaces_cajas WHERE codigo_caja = ?", (codigo,))
        hijos = cursor.fetchall()
        for cod_hijo, cant_por_caja in hijos:
            modificar_stock_recursivo(cursor, cod_hijo, cantidad_a_modificar * cant_por_caja, lista_alertas)
    else:
        cursor.execute("UPDATE productos SET stock = stock + ?, stock_delta = stock_delta + ?, sincronizado = 0 WHERE codigo = ?", (cantidad_a_modificar, cantidad_a_modificar, codigo))
        
        if cantidad_a_modificar < 0:
            cursor.execute("SELECT stock FROM productos WHERE codigo = ?", (codigo,))
            nuevo_stock = cursor.fetchone()[0]
            if nuevo_stock <= 5:
                lista_alertas.append(f"{nombre_prod} (Quedan {nuevo_stock})")
                
    return lista_alertas

def obtener_stock_actual(nombre_producto):
    with obtener_conexion() as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT codigo FROM productos WHERE nombre = ?", (nombre_producto,))
        res = cursor.fetchone()
        if not res:
            return 0
            
        stock_final = calcular_stock_real(cursor, res[0])
        return stock_final

def calcular_subtotal_con_oferta(codigo_producto, cantidad, precio_unitario):
    """Ofertas por cantidad (tabla ofertas) no aplican a granel: cantidad fraccionada se cobra a precio unitario."""
    with obtener_conexion() as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT es_granel FROM productos WHERE codigo = ?", (codigo_producto,))
        prod = cursor.fetchone()
        es_granel = int(prod[0]) if prod and prod[0] is not None else 0

        cursor.execute("SELECT cantidad_requerida, precio_oferta FROM ofertas WHERE codigo_producto = ?", (codigo_producto,))
        oferta = cursor.fetchone()

    if not oferta or es_granel:
        return float(cantidad) * float(precio_unitario)

    cant_req = float(oferta[0]) if oferta[0] is not None else 0.0
    precio_of = float(oferta[1]) if oferta[1] is not None else 0.0
    if cant_req <= 0:
        return float(cantidad) * float(precio_unitario)

    c = float(cantidad)
    paquetes_oferta = math.floor(c / cant_req + 1e-12)
    unidades_sueltas = c - paquetes_oferta * cant_req
    return paquetes_oferta * precio_of + unidades_sueltas * float(precio_unitario)


def validar_stock_pack_para_venta(codigo_producto, cantidad_a_vender):
    """
    Comprueba stock de pack y componentes antes de grabar detalle_ventas.
    Retorna (True, None) o (False, mensaje_usuario).
    """
    if cantidad_a_vender <= 0:
        return True, None
    with obtener_conexion() as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT tipo, nombre FROM productos WHERE codigo = ?", (codigo_producto,))
        row = cursor.fetchone()
        if not row or row[0] != 'Pack':
            return True, None
        nombre_pack = row[1] or codigo_producto
        limite = calcular_stock_real(cursor, codigo_producto)
        if cantidad_a_vender > limite + 1e-9:
            return False, (
                f"Stock insuficiente del pack «{nombre_pack}»: hay {limite:.4g} cajas disponibles "
                f"y se intentan vender {cantidad_a_vender:.4g}."
            )
        cursor.execute(
            "SELECT codigo_unidad, cantidad_por_caja FROM enlaces_cajas WHERE codigo_caja = ?",
            (codigo_producto,),
        )
        enlaces = cursor.fetchall()
        if not enlaces:
            return False, f"El pack «{nombre_pack}» no tiene componentes enlazados en enlaces_cajas."

        for cod_hijo, cant_por in enlaces:
            cp = float(cant_por) if cant_por is not None else 0.0
            if cp <= 0:
                return False, f"Enlace inválido en pack «{nombre_pack}» (cantidad por caja ≤ 0)."
            necesita = float(cantidad_a_vender) * cp
            disponible = calcular_stock_real(cursor, cod_hijo)
            if necesita > disponible + 1e-9:
                cursor.execute("SELECT nombre FROM productos WHERE codigo = ?", (cod_hijo,))
                nr = cursor.fetchone()
                nh = nr[0] if nr else cod_hijo
                return False, (
                    f"Componente «{nh}»: para esta venta se requieren {necesita:.4g} unidades "
                    f"y hay {disponible:.4g} disponibles."
                )
    return True, None