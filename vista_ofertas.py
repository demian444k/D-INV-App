import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedInput, RoundedButton

def abrir_ventana_ofertas(ventana_padre, fn_teclado):
    ventana_oferta = tk.Toplevel(ventana_padre)
    ventana_oferta.title("🏷️ Gestión de Ofertas")
    
    aplicar_comportamiento_ventana_tactil(ventana_oferta, 450, 420)
    ventana_oferta.configure(bg="#f1f2f6")
    ventana_oferta.grab_set() 
    
    tk.Label(ventana_oferta, text="🏷️ Promoción Individual", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 5))
    tk.Label(ventana_oferta, text="Código o Nombre del Producto:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(pady=(5, 2))
    
    frame_buscador = tk.Frame(ventana_oferta, bg="#f1f2f6")
    frame_buscador.pack(fill=tk.X, padx=40)
    
    entry_codigo = RoundedInput(frame_buscador, width=370, height=35, radius=10, font=("Segoe UI", 14))
    entry_codigo.pack(fill=tk.X)
    entry_codigo.bind("<Double-Button-1>", fn_teclado)

    lista_sug_oferta = tk.Listbox(ventana_oferta, font=("Segoe UI", 12), height=4, cursor="hand2", bg="#f8f9fa", fg="#2c3e50", selectbackground="#2980b9", selectforeground="white", bd=1, relief="solid")

    lbl_info_precios = tk.Label(ventana_oferta, text="Escribe un producto para ver sus precios...", font=("Segoe UI", 10, "italic"), bg="#f1f2f6", fg="#7f8c8d", pady=5)
    lbl_info_precios.pack()

    ttk.Separator(ventana_oferta, orient="horizontal").pack(fill=tk.X, padx=20, pady=5)
    
    frame_datos = tk.Frame(ventana_oferta, bg="#f1f2f6")
    frame_datos.pack(fill=tk.X, padx=40, pady=0)

    tk.Label(frame_datos, text="Cantidad para Activar (Ej: 5):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(5, 2))
    entry_cantidad = RoundedInput(frame_datos, width=370, height=35, radius=10, font=("Segoe UI", 14))
    entry_cantidad.pack(fill=tk.X)
    entry_cantidad.bind("<Double-Button-1>", fn_teclado)
    
    tk.Label(frame_datos, text="Precio Total de Oferta (Ej: 1000):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(10, 2))
    entry_precio = RoundedInput(frame_datos, width=370, height=35, radius=10, font=("Segoe UI", 14))
    entry_precio.pack(fill=tk.X)
    entry_precio.bind("<Double-Button-1>", fn_teclado)

    def actualizar_info_producto(codigo):
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT precio_compra, precio_venta, nombre FROM productos WHERE codigo = ?", (codigo,))
            datos = cursor.fetchone()
            cursor.execute("SELECT cantidad_requerida, precio_oferta FROM ofertas WHERE codigo_producto = ?", (codigo,))
            oferta_existente = cursor.fetchone()
        
        entry_cantidad.delete(0, tk.END)
        entry_precio.delete(0, tk.END)
        
        if datos:
            costo = datos[0] if datos[0] else 0
            venta = datos[1] if datos[1] else 0
            nombre_prod = datos[2]
            
            if oferta_existente:
                entry_cantidad.insert(0, str(oferta_existente[0]))
                entry_precio.insert(0, str(int(oferta_existente[1])))
                lbl_info_precios.config(text=f"📦 {nombre_prod}\n💰 Costo: ${costo:,.0f} | 🏷️ Normal: ${venta:,.0f}\n✅ ¡OFERTA ACTIVA!", fg="#27ae60", font=("Segoe UI", 11, "bold"))
            else:
                lbl_info_precios.config(text=f"📦 {nombre_prod}\n💰 Costo: ${costo:,.0f} | 🏷️ Normal: ${venta:,.0f}", fg="#2980b9", font=("Segoe UI", 11, "bold"))
        else:
            lbl_info_precios.config(text="⚠️ Producto no encontrado", fg="#c0392b", font=("Segoe UI", 10, "bold"))

    def buscar_sugerencias_oferta(evento):
        texto = entry_codigo.get().strip().replace("'", "")
        lista_sug_oferta.delete(0, tk.END)
        
        if len(texto) >= 2:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                consulta = f"""
                    SELECT codigo, nombre FROM productos 
                    WHERE codigo LIKE '%{texto}%' OR nombre LIKE '%{texto}%'
                    ORDER BY CASE WHEN codigo = '{texto}' OR nombre = '{texto}' THEN 1 WHEN codigo LIKE '{texto}%' OR nombre LIKE '{texto}%' THEN 2 ELSE 3 END, nombre ASC LIMIT 40
                """
                cursor.execute(consulta)
                resultados = cursor.fetchall()

            if resultados:
                lista_sug_oferta.place(in_=frame_buscador, x=0, rely=1, relwidth=1)
                lista_sug_oferta.lift()
                for prod in resultados: lista_sug_oferta.insert(tk.END, f"[{prod[0]}] {prod[1]}")
            else:
                lista_sug_oferta.place_forget()
        else:
            lista_sug_oferta.place_forget()

    def seleccionar_sugerencia_oferta(evento):
        seleccion = lista_sug_oferta.curselection()
        if not seleccion: return
        texto_seleccionado = lista_sug_oferta.get(seleccion[0])
        codigo_limpio = texto_seleccionado.split("]")[0].replace("[", "")
        entry_codigo.delete(0, tk.END)
        entry_codigo.insert(0, codigo_limpio)
        lista_sug_oferta.place_forget()
        actualizar_info_producto(codigo_limpio)
        entry_cantidad.focus_set() 

    def al_escanear_enter(evento):
        codigo = entry_codigo.get().strip()
        actualizar_info_producto(codigo)
        entry_cantidad.focus_set()
        lista_sug_oferta.place_forget()

    entry_codigo.bind("<KeyRelease>", buscar_sugerencias_oferta)
    lista_sug_oferta.bind("<<ListboxSelect>>", seleccionar_sugerencia_oferta)
    entry_codigo.bind("<Return>", al_escanear_enter) 

    def guardar_oferta():
        codigo = entry_codigo.get().strip()
        try:
            cant = int(entry_cantidad.get())
            precio = float(entry_precio.get())
        except ValueError:
            messagebox.showerror("Error", "Cantidad y Precio deben ser números.", parent=ventana_oferta)
            return
            
        if not codigo or cant <= 0 or precio <= 0:
            messagebox.showerror("Error", "Completa todos los datos.", parent=ventana_oferta)
            return
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre FROM productos WHERE codigo = ?", (codigo,))
            prod = cursor.fetchone()
            if not prod:
                messagebox.showerror("Error", "Ese código no existe.", parent=ventana_oferta)
                return
            cursor.execute("""
                INSERT INTO ofertas (codigo_producto, cantidad_requerida, precio_oferta, sincronizado) 
                VALUES (?, ?, ?, 0)
                ON CONFLICT(codigo_producto) DO UPDATE SET cantidad_requerida=excluded.cantidad_requerida, precio_oferta=excluded.precio_oferta, sincronizado=0
            """, (codigo, cant, precio))
            conexion.commit()
        messagebox.showinfo("Éxito", f"✅ Oferta guardada para: {prod[0]}\nLlevando {cant} por ${precio:,.0f}", parent=ventana_oferta)
        ventana_oferta.destroy()

    def borrar_oferta():
        codigo = entry_codigo.get().strip()
        if not codigo: return
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("CREATE TABLE IF NOT EXISTS papelera_ofertas (codigo_producto TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
            cursor.execute("INSERT OR REPLACE INTO papelera_ofertas (codigo_producto, sincronizado) VALUES (?, 0)", (codigo,))
            cursor.execute("DELETE FROM ofertas WHERE codigo_producto = ?", (codigo,))
            conexion.commit()
        messagebox.showinfo("Borrado", "🗑️ Oferta eliminada.", parent=ventana_oferta)
        ventana_oferta.destroy()

    frame_botones = tk.Frame(ventana_oferta, bg="#f1f2f6")
    frame_botones.pack(side=tk.TOP, pady=(15, 10), fill=tk.X, padx=40)
    RoundedButton(frame_botones, width=120, height=35, radius=10, text="🗑️ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#c0392b", color_active="#e74c3c", command=borrar_oferta).pack(side=tk.LEFT)
    RoundedButton(frame_botones, width=230, height=35, radius=10, text="💾 GUARDAR OFERTA", font=("Segoe UI", 11, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=guardar_oferta).pack(side=tk.RIGHT)

def abrir_ventana_ofertas_mixtas(ventana_padre, fn_teclado, fn_combobox):
    ventana_mixta = tk.Toplevel(ventana_padre)
    ventana_mixta.title("🛍️ Ofertas por Categoría")
    
    aplicar_comportamiento_ventana_tactil(ventana_mixta, 450, 420)
    ventana_mixta.configure(bg="#f1f2f6")
    ventana_mixta.grab_set()
    
    tk.Label(ventana_mixta, text="🛍️ Promo por Categoría", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 5))
    tk.Label(ventana_mixta, text="Categoría / Clase:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(pady=(5, 2))
    
    cmb_tipo_mixta = ttk.Combobox(ventana_mixta, font=("Segoe UI", 14))
    cmb_tipo_mixta.pack(fill=tk.X, padx=40)
    fn_combobox(cmb_tipo_mixta, ventana_mixta)
    cmb_tipo_mixta.bind("<Double-Button-1>", fn_teclado)
    
    lbl_estado_mixta = tk.Label(ventana_mixta, text="Selecciona una clase para ver si tiene oferta...", font=("Segoe UI", 10, "italic"), bg="#f1f2f6", fg="#7f8c8d")
    lbl_estado_mixta.pack(pady=5)
    ttk.Separator(ventana_mixta, orient="horizontal").pack(fill=tk.X, padx=20, pady=5)
    
    frame_datos = tk.Frame(ventana_mixta, bg="#f1f2f6")
    frame_datos.pack(fill=tk.X, padx=40, pady=0)

    tk.Label(frame_datos, text="Cantidad TOTAL para Activar (Ej: 5):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(5, 2))
    entry_cantidad = RoundedInput(frame_datos, width=370, height=35, radius=10, font=("Segoe UI", 14))
    entry_cantidad.pack(fill=tk.X)
    entry_cantidad.bind("<Double-Button-1>", fn_teclado)
    
    tk.Label(frame_datos, text="Precio Oferta por el Grupo (Ej: 1000):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(10, 2))
    entry_precio = RoundedInput(frame_datos, width=370, height=35, radius=10, font=("Segoe UI", 14))
    entry_precio.pack(fill=tk.X)
    entry_precio.bind("<Double-Button-1>", fn_teclado)
    
    def buscar_oferta_mixta(evento=None):
        tipo_seleccionado = cmb_tipo_mixta.get().strip()
        entry_cantidad.delete(0, tk.END)
        entry_precio.delete(0, tk.END)
        
        if not tipo_seleccionado:
            lbl_estado_mixta.config(text="Escribe o selecciona una clase.", fg="#7f8c8d")
            return
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT cantidad_requerida, precio_oferta FROM ofertas_mixtas WHERE tipo_producto = ?", (tipo_seleccionado,))
            oferta = cursor.fetchone()
        
        if oferta:
            entry_cantidad.insert(0, str(oferta[0]))
            entry_precio.insert(0, str(int(oferta[1])))
            lbl_estado_mixta.config(text="✅ ¡Oferta activa encontrada! Puedes editarla.", fg="#27ae60", font=("Segoe UI", 10, "bold"))
        else:
            lbl_estado_mixta.config(text="(Sin oferta activa para esta clase)", fg="#2980b9", font=("Segoe UI", 10))

    cmb_tipo_mixta.bind("<<ComboboxSelected>>", buscar_oferta_mixta)
    cmb_tipo_mixta.bind("<FocusOut>", buscar_oferta_mixta) 
    cmb_tipo_mixta.bind("<Return>", buscar_oferta_mixta)   
    
    def guardar_mixta():
        tipo = cmb_tipo_mixta.get().strip()
        try:
            cant = int(entry_cantidad.get())
            precio = float(entry_precio.get())
        except ValueError:
            messagebox.showerror("Error", "Deben ser números.", parent=ventana_mixta)
            return
            
        if not tipo or cant <= 0 or precio <= 0:
            messagebox.showerror("Error", "Completa todos los datos.", parent=ventana_mixta)
            return
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                INSERT INTO ofertas_mixtas (tipo_producto, cantidad_requerida, precio_oferta, sincronizado) 
                VALUES (?, ?, ?, 0)
                ON CONFLICT(tipo_producto) DO UPDATE SET cantidad_requerida=excluded.cantidad_requerida, precio_oferta=excluded.precio_oferta, sincronizado=0
            """, (tipo, cant, precio))
            conexion.commit()
        messagebox.showinfo("Éxito", f"✅ Oferta mixta guardada para la clase:\n{tipo}", parent=ventana_mixta)
        ventana_mixta.destroy()

    def borrar_mixta():
        tipo = cmb_tipo_mixta.get().strip()
        if not tipo: return
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("CREATE TABLE IF NOT EXISTS papelera_mixtas (tipo_producto TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
            cursor.execute("INSERT OR REPLACE INTO papelera_mixtas (tipo_producto, sincronizado) VALUES (?, 0)", (tipo,))
            cursor.execute("DELETE FROM ofertas_mixtas WHERE tipo_producto = ?", (tipo,))
            conexion.commit()
        messagebox.showinfo("Borrado", "🗑️ Oferta mixta eliminada.", parent=ventana_mixta)
        cmb_tipo_mixta.set("")
        buscar_oferta_mixta()

    frame_botones = tk.Frame(ventana_mixta, bg="#f1f2f6")
    frame_botones.pack(side=tk.TOP, pady=(15, 10), fill=tk.X, padx=40)
    RoundedButton(frame_botones, width=120, height=35, radius=10, text="🗑️ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#c0392b", color_active="#e74c3c", command=borrar_mixta).pack(side=tk.LEFT)
    RoundedButton(frame_botones, width=230, height=35, radius=10, text="💾 GUARDAR OFERTA", font=("Segoe UI", 11, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=guardar_mixta).pack(side=tk.RIGHT)

def ver_ofertas_activas(ventana_padre):
    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("📋 Promociones Vigentes")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 650, 480)
    ventana_base.configure(bg="#f1f2f6")
    ventana_base.attributes('-topmost', True)

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_lista_ofertas = ascensor.frame_interior 
    else:
        ventana_lista_ofertas = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_lista_ofertas.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    tk.Label(ventana_lista_ofertas, text="📋 Listado de Promociones Vigentes", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 5))

    notebook = ttk.Notebook(ventana_lista_ofertas)
    notebook.pack(fill=tk.BOTH, expand=True, padx=20, pady=(5, 10))

    tab_indiv = tk.Frame(notebook, bg="white")
    notebook.add(tab_indiv, text="🛒 Ofertas por Producto")

    frame_btn_indiv = tk.Frame(tab_indiv, bg="white")
    frame_btn_indiv.pack(side=tk.BOTTOM, fill=tk.X, pady=10, padx=10)

    cols_indiv = ("codigo", "producto", "cantidad", "precio")
    tabla_indiv = ttk.Treeview(tab_indiv, columns=cols_indiv, show="headings")
    tabla_indiv.heading("codigo", text="Código")
    tabla_indiv.heading("producto", text="Producto")
    tabla_indiv.heading("cantidad", text="Llevas")
    tabla_indiv.heading("precio", text="Por ($)")
    
    tabla_indiv.column("codigo", width=90, anchor="center")
    tabla_indiv.column("producto", width=280, anchor="w")
    tabla_indiv.column("cantidad", width=80, anchor="center")
    tabla_indiv.column("precio", width=100, anchor="e")
    tabla_indiv.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(10, 0))

    def cargar_indiv():
        for item in tabla_indiv.get_children(): tabla_indiv.delete(item)
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                SELECT o.codigo_producto, p.nombre, o.cantidad_requerida, o.precio_oferta 
                FROM ofertas o JOIN productos p ON o.codigo_producto = p.codigo
            """)
            for fila in cursor.fetchall():
                tabla_indiv.insert("", tk.END, values=(fila[0], fila[1], fila[2], f"${fila[3]:,.0f}"))

    def eliminar_indiv():
        seleccion = tabla_indiv.selection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona una oferta.", parent=ventana_lista_ofertas)
            return
        codigo = tabla_indiv.item(seleccion[0], "values")[0]
        if messagebox.askyesno("Confirmar", f"¿Estás seguro de eliminar la oferta del producto '{codigo}'?", parent=ventana_lista_ofertas):
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("CREATE TABLE IF NOT EXISTS papelera_ofertas (codigo_producto TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
                cursor.execute("INSERT OR REPLACE INTO papelera_ofertas (codigo_producto, sincronizado) VALUES (?, 0)", (codigo,))
                cursor.execute("DELETE FROM ofertas WHERE codigo_producto = ?", (codigo,))
                conexion.commit()
            cargar_indiv()

    RoundedButton(frame_btn_indiv, width=250, height=35, radius=10, text="🗑️ ELIMINAR OFERTA", font=("Segoe UI", 10, "bold"), color_bg="#e74c3c", color_active="#c0392b", command=eliminar_indiv).pack(anchor="e")

    tab_mixta = tk.Frame(notebook, bg="white")
    notebook.add(tab_mixta, text="🛍️ Ofertas por Categoría")

    frame_btn_mixta = tk.Frame(tab_mixta, bg="white")
    frame_btn_mixta.pack(side=tk.BOTTOM, fill=tk.X, pady=10, padx=10)

    cols_mixta = ("clase", "cantidad", "precio")
    tabla_mixta = ttk.Treeview(tab_mixta, columns=cols_mixta, show="headings")
    tabla_mixta.heading("clase", text="Categoría")
    tabla_mixta.heading("cantidad", text="Llevas")
    tabla_mixta.heading("precio", text="Por ($)")
    
    tabla_mixta.column("clase", width=300, anchor="w")
    tabla_mixta.column("cantidad", width=100, anchor="center")
    tabla_mixta.column("precio", width=120, anchor="e")
    tabla_mixta.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=(10, 0))

    def cargar_mixtas():
        for item in tabla_mixta.get_children(): tabla_mixta.delete(item)
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT tipo_producto, cantidad_requerida, precio_oferta FROM ofertas_mixtas")
            for fila in cursor.fetchall():
                tabla_mixta.insert("", tk.END, values=(fila[0], fila[1], f"${fila[2]:,.0f}"))

    def eliminar_mixta():
        seleccion = tabla_mixta.selection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona una oferta.", parent=ventana_lista_ofertas)
            return
        clase = tabla_mixta.item(seleccion[0], "values")[0]
        if messagebox.askyesno("Confirmar", f"¿Eliminar la oferta para la clase '{clase}'?", parent=ventana_lista_ofertas):
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("CREATE TABLE IF NOT EXISTS papelera_mixtas (tipo_producto TEXT PRIMARY KEY, sincronizado INTEGER DEFAULT 0)")
                cursor.execute("INSERT OR REPLACE INTO papelera_mixtas (tipo_producto, sincronizado) VALUES (?, 0)", (clase,))
                cursor.execute("DELETE FROM ofertas_mixtas WHERE tipo_producto = ?", (clase,))
                conexion.commit()
            cargar_mixtas()

    RoundedButton(frame_btn_mixta, width=250, height=35, radius=10, text="🗑️ ELIMINAR OFERTA", font=("Segoe UI", 10, "bold"), color_bg="#e74c3c", color_active="#c0392b", command=eliminar_mixta).pack(anchor="e")

    cargar_indiv()
    cargar_mixtas()
    
    frame_cerrar = tk.Frame(ventana_lista_ofertas, bg="#f1f2f6")
    frame_cerrar.pack(fill=tk.X, padx=20, pady=(0, 15))
    RoundedButton(frame_cerrar, width=610, height=40, radius=12, text="CERRAR VENTANA", font=("Segoe UI", 11, "bold"), color_bg="#95a5a6", color_active="#7f8c8d", command=ventana_base.destroy).pack()

    if ascensor:
        ascensor.aplicar_a_hijos(ventana_lista_ofertas)