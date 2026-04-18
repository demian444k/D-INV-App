import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from datetime import datetime
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedInput, RoundedButton

def abrir_gestor_categorias(ventana_padre, fn_teclado, fn_obtener_cats):
    ventana_cat = tk.Toplevel(ventana_padre)
    ventana_cat.title("⚙️ Administrar Categorías")
    aplicar_comportamiento_ventana_tactil(ventana_cat, 550, 330) 
    ventana_cat.configure(bg="#f1f2f6")
    
    ventana_cat.transient(ventana_padre)
    ventana_cat.attributes('-topmost', True)
    ventana_cat.grab_set()
    ventana_cat.focus_force()

    tk.Label(ventana_cat, text="⚙️ Administrar Categorías", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(10, 0))
    
    frame_superior = tk.Frame(ventana_cat, bg="#f1f2f6")
    frame_superior.pack(fill=tk.X, padx=20, pady=5)

    frame_sel = tk.Frame(frame_superior, bg="#f1f2f6")
    frame_sel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
    tk.Label(frame_sel, text="1. Selecciona una categoría:", bg="#f1f2f6", font=("Segoe UI", 11, "bold"), fg="#34495e").pack(anchor="w")
    
    lista_cats = fn_obtener_cats()
    if "General" in lista_cats:
        lista_cats.remove("General")
        
    cmb_cat = ttk.Combobox(frame_sel, values=lista_cats, font=("Segoe UI", 14), state="readonly")
    if lista_cats: 
        cmb_cat.current(0)
    cmb_cat.pack(fill=tk.X, pady=2)

    frame_edit = tk.Frame(frame_superior, bg="#f1f2f6")
    frame_edit.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=(10, 0))
    tk.Label(frame_edit, text="✏️ Cambiar Nombre a:", bg="#f1f2f6", font=("Segoe UI", 11, "bold"), fg="#34495e").pack(anchor="w")
    
    txt_nuevo_nombre = RoundedInput(frame_edit, width=220, height=35, radius=10, font=("Segoe UI", 14))
    txt_nuevo_nombre.pack(fill=tk.X, pady=2)
    txt_nuevo_nombre.bind("<Double-Button-1>", fn_teclado)

    def copiar_al_input(event):
        txt_nuevo_nombre.delete(0, tk.END)
        txt_nuevo_nombre.insert(0, cmb_cat.get())
    cmb_cat.bind("<<ComboboxSelected>>", copiar_al_input)
    if lista_cats:
        txt_nuevo_nombre.insert(0, cmb_cat.get())

    def ejecutar_renombre():
        cat_antigua = cmb_cat.get()
        cat_nueva = txt_nuevo_nombre.get().strip().replace("'", "")
        
        if not cat_antigua: return
        if not cat_nueva:
            messagebox.showwarning("Error", "El nuevo nombre no puede estar vacío.", parent=ventana_cat)
            return
        if cat_nueva.lower() == "general":
            messagebox.showwarning("Error", "La categoría 'General' es del sistema y no se puede modificar.", parent=ventana_cat)
            return

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            cursor.execute("SELECT nombre_lower FROM categorias WHERE nombre_lower = ?", (cat_nueva.lower(),))
            if cursor.fetchone() and cat_nueva.lower() != cat_antigua.lower():
                messagebox.showerror("Error", f"La categoría '{cat_nueva}' ya existe.", parent=ventana_cat)
                return

            resp = messagebox.askyesno("Confirmar", f"¿Renombrar '{cat_antigua}' a '{cat_nueva}'?\n\nSe actualizarán automáticamente todos los productos y promociones asociadas.", parent=ventana_cat)
            if not resp:
                return

            try:
                cursor.execute("INSERT INTO categorias (nombre_lower, nombre_display, sincronizado) VALUES (?, ?, 0)", (cat_nueva.lower(), cat_nueva))
            except sqlite3.IntegrityError:
                cursor.execute("UPDATE categorias SET nombre_display = ?, sincronizado = 0 WHERE nombre_lower = ?", (cat_nueva, cat_nueva.lower()))

            cursor.execute("UPDATE productos SET tipo = ?, sincronizado = 0 WHERE tipo = ?", (cat_nueva, cat_antigua))
            prods_afectados = cursor.rowcount

            cursor.execute("UPDATE ofertas_mixtas SET tipo_producto = ?, sincronizado = 0 WHERE tipo_producto = ?", (cat_nueva, cat_antigua))
            
            if cat_antigua.lower() != cat_nueva.lower():
                cursor.execute("INSERT OR REPLACE INTO papelera_categorias (nombre_lower, sincronizado) VALUES (?, 0)", (cat_antigua.lower(),))
                cursor.execute("DELETE FROM categorias WHERE nombre_lower = ?", (cat_antigua.lower(),))

            conexion.commit()
        
        messagebox.showinfo("Éxito", f"✅ Categoría actualizada a '{cat_nueva}'.\n{prods_afectados} productos reasignados.", parent=ventana_cat)
        ventana_cat.destroy()

    RoundedButton(frame_edit, width=220, height=35, radius=10, text="💾 GUARDAR", font=("Segoe UI", 10, "bold"), color_bg="#3498db", color_active="#2980b9", command=ejecutar_renombre).pack(pady=(5, 0), fill=tk.X)

    ttk.Separator(ventana_cat, orient="horizontal").pack(fill=tk.X, padx=20, pady=5)

    frame_del = tk.Frame(ventana_cat, bg="#f1f2f6")
    frame_del.pack(fill=tk.X, padx=20, pady=0)
    
    tk.Label(frame_del, text="⚠️ Opción Destructiva:", bg="#f1f2f6", font=("Segoe UI", 10, "bold"), fg="#e74c3c").pack(anchor="w")
    tk.Label(frame_del, text="Los productos pasarán a 'General' y perderán sus ofertas.", bg="#f1f2f6", font=("Segoe UI", 9, "italic"), fg="#7f8c8d", justify=tk.LEFT).pack(anchor="w", pady=(0, 5))

    def ejecutar_borrado():
        cat_a_borrar = cmb_cat.get()
        if not cat_a_borrar: return
            
        resp = messagebox.askyesno("Confirmar Eliminación", f"¿Estás seguro de ELIMINAR '{cat_a_borrar}'?\nEsto afectará a todas las cajas de la red.", parent=ventana_cat)
        if not resp: return

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            cursor.execute("UPDATE productos SET tipo = 'General', sincronizado = 0 WHERE tipo = ?", (cat_a_borrar,))
            productos_afectados = cursor.rowcount
            
            nombre_lower = cat_a_borrar.lower()
            cursor.execute("INSERT OR REPLACE INTO papelera_categorias (nombre_lower, sincronizado) VALUES (?, 0)", (nombre_lower,))
            cursor.execute("DELETE FROM categorias WHERE nombre_lower = ?", (nombre_lower,))
            
            cursor.execute("CREATE TABLE IF NOT EXISTS papelera_mixtas (tipo_producto TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
            cursor.execute("INSERT OR REPLACE INTO papelera_mixtas (tipo_producto, sincronizado) VALUES (?, 0)", (cat_a_borrar,))
            cursor.execute("DELETE FROM ofertas_mixtas WHERE tipo_producto = ?", (cat_a_borrar,))
            
            conexion.commit()
        
        messagebox.showinfo("Éxito", f"✅ Categoría '{cat_a_borrar}' eliminada.\n{productos_afectados} productos movidos a 'General'.", parent=ventana_cat)
        ventana_cat.destroy()

    RoundedButton(frame_del, width=500, height=35, radius=10, text="🗑️ ELIMINAR CATEGORÍA", font=("Segoe UI", 10, "bold"), color_bg="#c0392b", color_active="#e74c3c", command=ejecutar_borrado).pack(pady=0)


def crear_nuevo_producto(ventana_padre, fn_teclado, fn_combo): 
    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("Nuevo Producto")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 450, 490) 
    ventana_base.configure(bg="#f1f2f6")
    ventana_base.transient(ventana_padre)      
    ventana_base.attributes('-topmost', True) 
    ventana_base.grab_set()              
    ventana_base.focus_force()           

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_prod = ascensor.frame_interior 
    else:
        ventana_prod = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_prod.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    tk.Label(ventana_prod, text="📦 Registrar Producto", font=("Segoe UI", 15, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=5)

    frame_form = tk.Frame(ventana_prod, bg="#f1f2f6", padx=25)
    frame_form.pack(fill=tk.X)

    def crear_campo(titulo):
        lbl = tk.Label(frame_form, text=titulo, font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#34495e", anchor="w")
        lbl.pack(fill=tk.X, pady=(0, 0))
        
        entry = RoundedInput(frame_form, width=400, height=30, radius=8, font=("Segoe UI", 11))
        entry.pack(fill=tk.X, pady=(0, 5))
        entry.bind("<Double-Button-1>", fn_teclado) 
        return entry, lbl

    txt_codigo, _ = crear_campo("Código de Barras")
    txt_nombre, _ = crear_campo("Nombre del Producto")
    
    tk.Label(frame_form, text="Tipo / Categoría", font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#34495e", anchor="w").pack(fill=tk.X, pady=(0, 0))
    cmb_tipo = ttk.Combobox(frame_form, font=("Segoe UI", 11)) 
    cmb_tipo.pack(fill=tk.X, pady=(0, 5))
    fn_combo(cmb_tipo, ventana_base) 

    var_granel = tk.IntVar()
    
    def actualizar_labels():
        if var_granel.get() == 1:
            lbl_costo.config(text="💰 Costo TOTAL del Saco/Paquete ($)")
            lbl_precio.config(text="🏷️ Precio de Venta (por Kilo)")
            lbl_stock.config(text="⚖️ Contenido Total (Kilos del saco)")
        else:
            lbl_costo.config(text="💰 Costo Unitario (Compra)")
            lbl_precio.config(text="🏷️ Precio de Venta (Unitario)")
            lbl_stock.config(text="📦 Stock Inicial (Unidades)")

    chk_granel = tk.Checkbutton(frame_form, text="⚖️ Es Venta a Granel (Saco/Kilos)", variable=var_granel, font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#e67e22", command=actualizar_labels)
    chk_granel.pack(fill=tk.X, pady=0) 

    txt_costo, lbl_costo = crear_campo("💰 Costo Unitario (Compra)")
    txt_precio, lbl_precio = crear_campo("🏷️ Precio de Venta (Unitario)")
    txt_stock, lbl_stock = crear_campo("📦 Stock Inicial (Unidades)")

    txt_codigo.focus()

    def guardar_en_bd():
        if not cmb_tipo.validar(): return 
        codigo = txt_codigo.get().strip()
        nombre = txt_nombre.get().strip()
        tipo = cmb_tipo.get()
        costo_str = txt_costo.get().strip()
        precio_str = txt_precio.get().strip()
        stock_str = txt_stock.get().strip()
        es_granel = var_granel.get()

        if not codigo or not nombre or not precio_str:
            messagebox.showwarning("Faltan Datos", "Código, Nombre y Precio son obligatorios.", parent=ventana_base)
            return

        try:
            precio = float(precio_str)
            stock = float(stock_str) if stock_str else 0
            costo_ingresado = float(costo_str) if costo_str else 0
            
            if es_granel == 1 and stock > 0:
                costo_final = costo_ingresado / stock
            else:
                costo_final = costo_ingresado

            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                
                try:
                    cursor.execute("""
                        INSERT INTO productos (codigo, nombre, precio_venta, precio_compra, stock, tipo, sincronizado, es_granel, stock_delta)
                        VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """, (codigo, nombre, precio, costo_final, stock, tipo, es_granel, stock))
                    
                    conexion.commit()
                    messagebox.showinfo("Éxito", f"✅ Producto guardado.\nCosto: ${costo_final:,.0f}", parent=ventana_base)
                    
                    txt_codigo.delete(0, tk.END)
                    txt_nombre.delete(0, tk.END)
                    txt_costo.delete(0, tk.END)
                    txt_precio.delete(0, tk.END)
                    txt_stock.delete(0, tk.END)
                    cmb_tipo.current(0)
                    var_granel.set(0)
                    actualizar_labels() 
                    
                    ventana_base.focus()
                    aplicar_comportamiento_ventana_tactil(ventana_base, 450, 490)
                    txt_codigo.focus() 
                    
                except sqlite3.IntegrityError:
                    messagebox.showerror("Error", f"⛔ El código '{codigo}' ya existe.", parent=ventana_base)

        except ValueError:
            messagebox.showerror("Error", "Los precios y stock deben ser números.", parent=ventana_base)

    frame_botones = tk.Frame(ventana_prod, bg="#f1f2f6")
    frame_botones.pack(fill=tk.X, padx=25, pady=(15, 20))
    
    RoundedButton(frame_botones, width=400, height=35, radius=10, text="💾 GUARDAR PRODUCTO", font=("Segoe UI", 11, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=guardar_en_bd).pack()
    
    if ascensor:
        ascensor.aplicar_a_hijos(ventana_prod)
        
    return ventana_base


def buscar_producto_para_editar(ventana_padre, fn_teclado, fn_abrir_editor):
    ventana_buscar = tk.Toplevel(ventana_padre)
    ventana_buscar.title("Modificar Producto")
    aplicar_comportamiento_ventana_tactil(ventana_buscar, 500, 500) 
    ventana_buscar.configure(bg="#f1f2f6")
    ventana_buscar.attributes('-topmost', True)

    tk.Label(ventana_buscar, text="🔍 Buscar para Modificar", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=10)
    
    frame_busqueda = tk.Frame(ventana_buscar, bg="#f1f2f6", padx=20)
    frame_busqueda.pack(fill=tk.X)
    
    entrada_busqueda = RoundedInput(frame_busqueda, width=440, height=35, radius=10, font=("Segoe UI", 14))
    entrada_busqueda.pack(pady=5, fill=tk.X)
    entrada_busqueda.bind("<Double-Button-1>", fn_teclado)
    entrada_busqueda.focus()

    frame_lista = tk.Frame(ventana_buscar, bg="white", bd=1, relief="solid")
    frame_lista.pack(pady=5, padx=20, fill=tk.BOTH, expand=True)
    scroll_res = ttk.Scrollbar(frame_lista, orient="vertical")
    
    lista_resultados = tk.Listbox(frame_lista, font=("Segoe UI", 12), height=10, cursor="hand2", relief="flat", bg="#ffffff", yscrollcommand=scroll_res.set)
    scroll_res.config(command=lista_resultados.yview)
    scroll_res.pack(side=tk.RIGHT, fill=tk.Y)
    lista_resultados.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def buscar_en_tiempo_real(evento):
        if evento.keysym in ['Up', 'Down', 'Left', 'Right', 'Return']: return
        texto = entrada_busqueda.get().strip().replace("'", "") 
        lista_resultados.delete(0, tk.END)
        
        if len(texto) >= 2: 
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                consulta = f"""
                    SELECT codigo, nombre FROM productos 
                    WHERE codigo LIKE '%{texto}%' OR nombre LIKE '%{texto}%'
                    ORDER BY CASE WHEN codigo = '{texto}' OR nombre = '{texto}' THEN 1 WHEN codigo LIKE '{texto}%' OR nombre LIKE '{texto}%' THEN 2 ELSE 3 END, nombre ASC LIMIT 40
                """
                cursor.execute(consulta)
                for prod in cursor.fetchall(): 
                    lista_resultados.insert(tk.END, f"[{prod[0]}] {prod[1]}")

    def seleccionar_para_editar(evento):
        if not lista_resultados.curselection(): return
        texto = lista_resultados.get(lista_resultados.curselection()[0])
        codigo_elegido = texto.split("]")[0].replace("[", "")
        ventana_buscar.destroy() 
        fn_abrir_editor(codigo_elegido) 

    def al_dar_enter(evento):
        texto = entrada_busqueda.get().strip()
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT codigo FROM productos WHERE codigo = ?", (texto,))
            res = cursor.fetchone()
        
        if res:
            ventana_buscar.destroy()
            fn_abrir_editor(res[0])
        elif lista_resultados.size() > 0: 
            texto_lista = lista_resultados.get(0)
            codigo_elegido = texto_lista.split("]")[0].replace("[", "")
            ventana_buscar.destroy()
            fn_abrir_editor(codigo_elegido)

    entrada_busqueda.bind("<KeyRelease>", buscar_en_tiempo_real)
    lista_resultados.bind("<<ListboxSelect>>", seleccionar_para_editar)
    entrada_busqueda.bind("<Return>", al_dar_enter)


def abrir_editor_producto(ventana_padre, fn_teclado, fn_combo, fn_abrir_packs, codigo_original):
    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT codigo, nombre, precio_compra, precio_venta, stock, tipo, es_granel FROM productos WHERE codigo = ?", (codigo_original,))
        datos = cursor.fetchone()

    if not datos:
        messagebox.showerror("Error", "No se encontró el producto.", parent=ventana_padre)
        return

    cod_actual, nom_actual, cost_actual, prec_actual, stock_actual, tipo_actual, granel_actual = datos

    if tipo_actual == 'Pack':
        fn_abrir_packs(codigo_original)
        return

    if not tipo_actual: tipo_actual = "General"
    if granel_actual is None: granel_actual = 0

    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("Editar Producto")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 450, 520) 
    ventana_base.configure(bg="#f1f2f6")
    ventana_base.transient(ventana_padre)      
    ventana_base.attributes('-topmost', True)
    ventana_base.grab_set()              
    ventana_base.focus_force()           

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_edit = ascensor.frame_interior 
    else:
        ventana_edit = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_edit.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    tk.Label(ventana_edit, text="✏️ Editar Producto", font=("Segoe UI", 15, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=5)

    frame_form = tk.Frame(ventana_edit, bg="#f1f2f6", padx=25)
    frame_form.pack(fill=tk.X)

    def crear_campo(titulo, valor_inicial):
        lbl = tk.Label(frame_form, text=titulo, font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#34495e", anchor="w")
        lbl.pack(fill=tk.X, pady=(0, 0)) 
        
        entry = RoundedInput(frame_form, width=400, height=30, radius=8, font=("Segoe UI", 11))
        entry.insert(0, str(valor_inicial)) 
        entry.pack(fill=tk.X, pady=(0, 5)) 
        entry.bind("<Double-Button-1>", fn_teclado)
        return entry, lbl

    txt_codigo, _ = crear_campo("Código de Barras", cod_actual)
    txt_nombre, _ = crear_campo("Nombre del Producto", nom_actual)

    tk.Label(frame_form, text="Tipo / Categoría", font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#34495e", anchor="w").pack(fill=tk.X, pady=(0, 0))
    cmb_tipo = ttk.Combobox(frame_form, font=("Segoe UI", 11)) 
    cmb_tipo.pack(fill=tk.X, pady=(0, 5))
    fn_combo(cmb_tipo, ventana_base) 
    cmb_tipo.set(tipo_actual) 

    var_granel = tk.IntVar(value=granel_actual)

    def actualizar_labels():
        if var_granel.get() == 1:
            lbl_costo.config(text="💰 Costo TOTAL (Kilos abajo)")
            lbl_stock.config(text="⚖️ Stock Actual (Kilos)")
        else:
            lbl_costo.config(text="💰 Costo Unitario (Compra)")
            lbl_stock.config(text="📦 Stock Actual (Unidades)")

    chk_granel = tk.Checkbutton(frame_form, text="⚖️ Venta a Granel (Saco/Kilos)", variable=var_granel, font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#e67e22", command=actualizar_labels)
    chk_granel.pack(fill=tk.X, pady=0)

    costo_inicial = cost_actual if cost_actual else 0
    stock_inicial = stock_actual if stock_actual else 0
    if granel_actual == 1: costo_inicial = costo_inicial * stock_inicial

    txt_costo, lbl_costo = crear_campo("💰 Costo Unitario", costo_inicial)
    txt_precio, _ = crear_campo("🏷️ Precio Venta", prec_actual)
    txt_stock, lbl_stock = crear_campo("📦 Stock Actual", stock_inicial)

    actualizar_labels()

    def eliminar_producto():
        if messagebox.askyesno("⚠️ PELIGRO", f"¿Estás seguro de eliminar '{nom_actual}'?", parent=ventana_base):
            try:
                with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                    cursor = conexion.cursor()
                    cursor.execute("CREATE TABLE IF NOT EXISTS papelera_productos (codigo TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
                    cursor.execute("INSERT OR REPLACE INTO papelera_productos (codigo, sincronizado) VALUES (?, 0)", (codigo_original,))
                    cursor.execute("DELETE FROM productos WHERE codigo = ?", (codigo_original,))
                    conexion.commit()
                messagebox.showinfo("Eliminado", "🗑️ Producto eliminado correctamente.", parent=ventana_base)
                ventana_base.destroy()
            except Exception as e:
                messagebox.showerror("Error", f"No se pudo eliminar: {e}", parent=ventana_base)

    def guardar_cambios():
        if not cmb_tipo.validar(): return
        nuevo_codigo = txt_codigo.get().strip()
        nuevo_nombre = txt_nombre.get().strip()
        nuevo_tipo = cmb_tipo.get()
        nuevo_granel = var_granel.get()
        try:
            nuevo_precio = float(txt_precio.get())
            nuevo_stock = float(txt_stock.get())
            costo_ingresado = float(txt_costo.get())
            costo_final = costo_ingresado / nuevo_stock if (nuevo_granel == 1 and nuevo_stock > 0) else costo_ingresado

            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                
                if costo_final != cost_actual:
                    fecha_hoy = datetime.now().strftime("%Y-%m-%d")
                    cursor.execute("INSERT INTO registro_inflacion (codigo_producto, fecha, costo_anterior, costo_nuevo) VALUES (?, ?, ?, ?)", (codigo_original, fecha_hoy, cost_actual, costo_final))

                cursor.execute("SELECT stock FROM productos WHERE codigo = ?", (codigo_original,))
                res_stock = cursor.fetchone()
                stock_anterior = float(res_stock[0]) if res_stock and res_stock[0] is not None else 0.0
                delta_calculado = nuevo_stock - stock_anterior

                cursor.execute("""
                    UPDATE productos 
                    SET codigo=?, nombre=?, precio_compra=?, precio_venta=?, stock=?, tipo=?, es_granel=?, sincronizado=0, stock_delta = stock_delta + ?
                    WHERE codigo=?
                """, (nuevo_codigo, nuevo_nombre, costo_final, nuevo_precio, nuevo_stock, nuevo_tipo, nuevo_granel, delta_calculado, codigo_original))
                conexion.commit()
            messagebox.showinfo("Éxito", "✅ Producto actualizado.", parent=ventana_base)
            ventana_base.destroy()
        except ValueError:
            messagebox.showerror("Error", "Revisa que los precios y stock sean números.", parent=ventana_base)
        except sqlite3.IntegrityError:
             messagebox.showerror("Error", "El nuevo código ya está siendo usado.", parent=ventana_base)

    frame_botones = tk.Frame(ventana_edit, bg="#f1f2f6")
    frame_botones.pack(fill=tk.X, padx=25, pady=(15, 20)) 

    RoundedButton(frame_botones, width=120, height=35, radius=10, text="🗑️ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#c0392b", color_active="#e74c3c", command=eliminar_producto).pack(side=tk.LEFT)
    RoundedButton(frame_botones, width=260, height=35, radius=10, text="💾 GUARDAR", font=("Segoe UI", 11, "bold"), color_bg="#f39c12", color_active="#e67e22", command=guardar_cambios).pack(side=tk.RIGHT)

    if ascensor:
        ascensor.aplicar_a_hijos(ventana_edit)