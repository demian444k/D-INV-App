import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
import sqlite3
import uuid
from datetime import datetime
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedInput, RoundedButton

# Recibimos la ventana principal y el teclado
def abrir_gestor_fiados(ventana_padre, fn_teclado):
    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("📖 Cuaderno de Fiados")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 900, 650)
    ventana_base.configure(bg="#f1f2f6")
    
    ventana_base.transient(ventana_padre)
    ventana_base.attributes('-topmost', True)
    ventana_base.grab_set()
    ventana_base.focus_force()

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_fiados = ascensor.frame_interior 
    else:
        ventana_fiados = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_fiados.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    # --- LAYOUT PRINCIPAL ---
    frame_izq = tk.Frame(ventana_fiados, bg="#f1f2f6", width=300)
    frame_izq.pack(side=tk.LEFT, fill=tk.Y, padx=15, pady=15)
    
    frame_der = tk.Frame(ventana_fiados, bg="#ffffff", relief="flat", bd=0, highlightbackground="#bdc3c7", highlightthickness=1)
    frame_der.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=15, pady=15)

    # ================= PANEL IZQUIERDO: CLIENTES =================
    tk.Label(frame_izq, text="👥 Clientes", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(0, 5))
    
    frame_buscador = tk.Frame(frame_izq, bg="#f1f2f6")
    frame_buscador.pack(fill=tk.X, pady=5)
    
    txt_buscar_cliente = RoundedInput(frame_buscador, width=260, height=35, radius=10, font=("Segoe UI", 12))
    txt_buscar_cliente.pack(fill=tk.X)
    # INYECTAMOS EL TECLADO AQUÍ
    txt_buscar_cliente.bind("<Double-Button-1>", fn_teclado)

    lista_clientes = tk.Listbox(frame_izq, font=("Segoe UI", 13), selectbackground="#3498db", relief="flat", bd=1, highlightthickness=1, highlightcolor="#bdc3c7")
    lista_clientes.pack(fill=tk.BOTH, expand=True, pady=10)

    cliente_seleccionado_uuid = tk.StringVar()
    cliente_seleccionado_nombre = tk.StringVar()

    memoria_uuids = []

    def cargar_clientes(event=None):
        filtro = txt_buscar_cliente.get().strip().lower()
        lista_clientes.delete(0, tk.END)
        memoria_uuids.clear() 
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT uuid_cliente, nombre FROM clientes_fiado ORDER BY nombre ASC")
            for fila in cursor.fetchall():
                if filtro in fila[1].lower():
                    lista_clientes.insert(tk.END, f"👤 {fila[1]}")
                    memoria_uuids.append(fila[0])

    txt_buscar_cliente.bind("<KeyRelease>", cargar_clientes)

    def crear_cliente():
        nuevo_nombre = simpledialog.askstring("Nuevo Cliente", "Nombre del cliente:", parent=ventana_base)
        if nuevo_nombre:
            nuevo_uuid = str(uuid.uuid4())
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("INSERT INTO clientes_fiado (uuid_cliente, nombre, sincronizado) VALUES (?, ?, 0)", (nuevo_uuid, nuevo_nombre))
                conexion.commit()
            cargar_clientes()

    RoundedButton(frame_izq, width=260, height=40, radius=12, text="➕ NUEVO CLIENTE", font=("Segoe UI", 11, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=crear_cliente).pack(fill=tk.X, pady=5)

    # ================= PANEL DERECHO: DETALLES Y DEUDAS =================
    lbl_nombre_der = tk.Label(frame_der, text="Selecciona un cliente", font=("Segoe UI", 18, "bold"), bg="#ffffff", fg="#2c3e50")
    lbl_nombre_der.pack(pady=10)
    
    lbl_total_deuda = tk.Label(frame_der, text="Deuda Total: $0", font=("Segoe UI", 24, "bold"), bg="#ffffff", fg="#e74c3c")
    lbl_total_deuda.pack(pady=5)

    columnas_deudas = ("monto", "fecha", "desc", "uuid_venta")
    tabla_deudas = ttk.Treeview(frame_der, columns=columnas_deudas, show="headings", height=8)
    tabla_deudas.heading("monto", text="Monto")
    tabla_deudas.heading("fecha", text="Fecha")
    tabla_deudas.heading("desc", text="Descripción")
    tabla_deudas.column("monto", width=100, anchor="center")
    tabla_deudas.column("fecha", width=150, anchor="center")
    tabla_deudas.column("desc", width=250)
    tabla_deudas.pack(fill=tk.BOTH, expand=True, padx=15, pady=5)

    frame_acciones = tk.Frame(frame_der, bg="#ffffff")
    frame_acciones.pack(fill=tk.X, padx=15, pady=15)

    def ver_detalle_venta():
        seleccion = tabla_deudas.selection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona una deuda de la lista para ver el detalle.", parent=ventana_base)
            return
        uuid_venta = tabla_deudas.item(seleccion[0], "values")[3]
        if uuid_venta == "N/A" or not uuid_venta:
            messagebox.showinfo("Detalle", "Esta deuda no tiene un detalle de productos.", parent=ventana_base)
            return
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                SELECT dv.cantidad, p.nombre, dv.subtotal 
                FROM detalle_ventas dv
                JOIN ventas v ON dv.id_venta = v.id_venta
                JOIN productos p ON dv.codigo_producto = p.codigo
                WHERE v.uuid = ?
            """, (uuid_venta,))
            productos = cursor.fetchall()
        
        if productos:
            detalle_str = "Compró:\n\n"
            for p in productos:
                detalle_str += f"- {p[0]}x {p[1]} (${p[2]:,.0f})\n"
            messagebox.showinfo("Detalle de Venta", detalle_str, parent=ventana_base)
        else:
            messagebox.showinfo("Detalle", "No se encontraron los productos.", parent=ventana_base)

    def realizar_pago():
        u_cliente = cliente_seleccionado_uuid.get()
        if not u_cliente: return
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT SUM(monto) FROM registro_fiados WHERE uuid_cliente = ?", (u_cliente,))
            res = cursor.fetchone()
        
        total_deuda = float(res[0]) if res and res[0] else 0.0

        if total_deuda <= 0:
            messagebox.showinfo("Aviso", "Este cliente no tiene deudas pendientes.", parent=ventana_base)
            return 

        # --- VENTANA PERSONALIZADA PARA EL PAGO ---
        ventana_pago_fiado = tk.Toplevel(ventana_base)
        ventana_pago_fiado.title("Opciones de Pago")
        aplicar_comportamiento_ventana_tactil(ventana_pago_fiado, 420, 420)
        ventana_pago_fiado.configure(bg="#f1f2f6")
        
        ventana_pago_fiado.transient(ventana_base)
        ventana_pago_fiado.attributes('-topmost', True)
        ventana_pago_fiado.grab_set()
        ventana_pago_fiado.focus_force()

        tk.Label(ventana_pago_fiado, text="💰 ¿Cuánto abonará?", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 5))
        tk.Label(ventana_pago_fiado, text=f"Deuda Total: ${total_deuda:,.0f}", font=("Segoe UI", 20, "bold"), bg="#f1f2f6", fg="#e74c3c").pack(pady=5)

        frame_metodo = tk.Frame(ventana_pago_fiado, bg="#f1f2f6")
        frame_metodo.pack(fill=tk.X, padx=40, pady=(0, 10))
        tk.Label(frame_metodo, text="💳 Método de Pago:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w")
        
        cmb_metodo = ttk.Combobox(frame_metodo, values=["Efectivo", "Tarjeta", "Transferencia"], font=("Segoe UI", 14), state="readonly")
        cmb_metodo.current(0) 
        cmb_metodo.pack(fill=tk.X, pady=5)

        def ejecutar_pago_final(monto_pago, es_total, metodo_pago):
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                
                fecha_pago = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                uuid_pago = str(uuid.uuid4())
                
                metodo_guardar = f"Pago Fiado ({metodo_pago})"
                
                cursor.execute("""
                    INSERT INTO ventas (fecha, total, metodo_pago, sincronizado, activa, uuid)
                    VALUES (?, ?, ?, 0, 1, ?)
                """, (fecha_pago, monto_pago, metodo_guardar, uuid_pago))
                
                cursor.execute("SELECT uuid_fiado FROM registro_fiados WHERE uuid_cliente = ?", (u_cliente,))
                viejos = cursor.fetchall()
                for v in viejos:
                    cursor.execute("INSERT OR REPLACE INTO papelera_fiados (uuid_fiado, sincronizado) VALUES (?, 0)", (v[0],))
                cursor.execute("DELETE FROM registro_fiados WHERE uuid_cliente = ?", (u_cliente,))
                
                if not es_total:
                    saldo_restante = total_deuda - monto_pago
                    uuid_saldo = str(uuid.uuid4())
                    cursor.execute("""
                        INSERT INTO registro_fiados (uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, sincronizado)
                        VALUES (?, ?, ?, ?, ?, ?, 0)
                    """, (uuid_saldo, u_cliente, saldo_restante, fecha_pago, "N/A", f"Abonó ${monto_pago:,.0f} - {metodo_guardar}"))

                conexion.commit()
            messagebox.showinfo("Éxito", f"✅ Pago de ${monto_pago:,.0f} registrado.", parent=ventana_base)
            cargar_deudas_cliente(u_cliente)
            ventana_pago_fiado.destroy()

        def pagar_total():
            metodo_elegido = cmb_metodo.get()
            ejecutar_pago_final(total_deuda, True, metodo_elegido)

        def pagar_otro():
            frame_botones.pack_forget()
            frame_otro = tk.Frame(ventana_pago_fiado, bg="#f1f2f6")
            frame_otro.pack(pady=0, fill=tk.X, padx=40)
            
            tk.Label(frame_otro, text="Ingresa el monto a pagar:", font=("Segoe UI", 12, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w")
            
            txt_monto = RoundedInput(frame_otro, width=340, height=45, radius=15, font=("Segoe UI", 18))
            txt_monto.pack(pady=5)
            # INYECTAMOS EL TECLADO AQUÍ
            txt_monto.bind("<Double-Button-1>", fn_teclado) 
            txt_monto.focus()
            
            def confirmar_otro():
                metodo_elegido = cmb_metodo.get()
                try:
                    monto_ingresado = float(txt_monto.get().strip())
                    if monto_ingresado <= 0:
                        messagebox.showerror("Error", "El monto debe ser mayor a $0", parent=ventana_pago_fiado)
                        return
                    if monto_ingresado >= total_deuda:
                        ejecutar_pago_final(total_deuda, True, metodo_elegido)
                    else:
                        ejecutar_pago_final(monto_ingresado, False, metodo_elegido)
                except ValueError:
                    messagebox.showerror("Error", "Por favor ingresa solo números.", parent=ventana_pago_fiado)

            RoundedButton(frame_otro, width=340, height=40, radius=12, text="✅ CONFIRMAR PAGO", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=confirmar_otro).pack(pady=5)

        frame_botones = tk.Frame(ventana_pago_fiado, bg="#f1f2f6")
        frame_botones.pack(pady=5, fill=tk.X, padx=40)

        RoundedButton(frame_botones, width=340, height=45, radius=15, text="PAGAR TOTALIDAD", font=("Segoe UI", 12, "bold"), color_bg="#f39c12", color_active="#e67e22", command=pagar_total).pack(pady=5)
        RoundedButton(frame_botones, width=340, height=45, radius=15, text="OTRO MONTO", font=("Segoe UI", 12, "bold"), color_bg="#3498db", color_active="#2980b9", command=pagar_otro).pack(pady=5)


    def eliminar_cliente():
        u_cliente = cliente_seleccionado_uuid.get()
        if not u_cliente: return
        resp = messagebox.askyesno("Eliminar", "¿Seguro que quieres borrar a este cliente? Se borrará su historial.", parent=ventana_base)
        if resp:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                
                cursor.execute("SELECT uuid_fiado FROM registro_fiados WHERE uuid_cliente = ?", (u_cliente,))
                for (u_fiado,) in cursor.fetchall():
                    cursor.execute("INSERT OR REPLACE INTO papelera_fiados (uuid_fiado, sincronizado) VALUES (?, 0)", (u_fiado,))
                
                cursor.execute("INSERT OR REPLACE INTO papelera_clientes (uuid_cliente, sincronizado) VALUES (?, 0)", (u_cliente,))
                cursor.execute("DELETE FROM clientes_fiado WHERE uuid_cliente = ?", (u_cliente,))
                cursor.execute("DELETE FROM registro_fiados WHERE uuid_cliente = ?", (u_cliente,))
                
                conexion.commit()
            cliente_seleccionado_uuid.set("")
            lbl_nombre_der.config(text="Selecciona un cliente")
            lbl_total_deuda.config(text="Deuda Total: $0")
            tabla_deudas.delete(*tabla_deudas.get_children())
            cargar_clientes()

    RoundedButton(frame_acciones, width=120, height=40, radius=12, text="🔍 DETALLE", font=("Segoe UI", 10, "bold"), color_bg="#3498db", color_active="#2980b9", command=ver_detalle_venta).pack(side=tk.LEFT, padx=5)
    RoundedButton(frame_acciones, width=120, height=40, radius=12, text="🗑️ ELIMINAR", font=("Segoe UI", 10, "bold"), color_bg="#e74c3c", color_active="#c0392b", command=eliminar_cliente).pack(side=tk.LEFT, padx=5)
    RoundedButton(frame_acciones, width=220, height=40, radius=12, text="💰 PAGAR DEUDA", font=("Segoe UI", 12, "bold"), color_bg="#f39c12", color_active="#e67e22", command=realizar_pago).pack(side=tk.RIGHT, padx=5)

    def cargar_deudas_cliente(uuid_c):
        tabla_deudas.delete(*tabla_deudas.get_children())
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT monto, fecha, descripcion, uuid_venta FROM registro_fiados WHERE uuid_cliente = ? ORDER BY fecha DESC", (uuid_c,))
            total = 0
            for d in cursor.fetchall():
                total += d[0]
                tabla_deudas.insert("", tk.END, values=(f"${d[0]:,.0f}", d[1], d[2], d[3]))
        lbl_total_deuda.config(text=f"Deuda Total: ${total:,.0f}")

    def on_select_cliente(event):
        seleccion = lista_clientes.curselection()
        if seleccion:
            idx = seleccion[0]
            nombre_sucio = lista_clientes.get(idx)
            nombre_limpio = nombre_sucio.replace("👤 ", "")
            
            uuid_c = memoria_uuids[idx]
            
            cliente_seleccionado_nombre.set(nombre_limpio)
            cliente_seleccionado_uuid.set(uuid_c)
            lbl_nombre_der.config(text=nombre_limpio)
            cargar_deudas_cliente(uuid_c)

    lista_clientes.bind("<<ListboxSelect>>", on_select_cliente)
    cargar_clientes()

    if ascensor:
        ascensor.aplicar_a_hijos(ventana_fiados)