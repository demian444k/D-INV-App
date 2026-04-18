import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
import sqlite3
import configparser
import os
import uuid
import random
import psycopg2
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedInput, RoundedButton
from config_negocio import onboarding_forzado_pendiente, ruta_config_ini, ruta_db_local

def abrir_gestor_usuarios(ventana_padre, fn_teclado, usuario_actual):
    if usuario_actual['rol'] != 'admin':
        messagebox.showerror("Acceso Denegado", "Solo el administrador puede gestionar usuarios.", parent=ventana_padre)
        return

    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("👥 Gestión de Usuarios")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 900, 550)
    ventana_base.configure(bg="#f1f2f6")
    
    ventana_base.transient(ventana_padre)
    ventana_base.attributes('-topmost', True)
    ventana_base.grab_set()
    ventana_base.focus_force()

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_usu = ascensor.frame_interior 
    else:
        ventana_usu = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_usu.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    tk.Label(ventana_usu, text="👥 Gestión de Usuarios y Cajeros", font=("Arial", 18, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=10)

    frame_principal = tk.Frame(ventana_usu, bg="#f1f2f6")
    frame_principal.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

    # --- PANEL IZQUIERDO: LISTADO ---
    frame_izq = tk.Frame(frame_principal, bg="#f1f2f6")
    frame_izq.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

    cols = ("id", "nombre", "usuario", "password", "rol")
    tabla_usu = ttk.Treeview(frame_izq, columns=cols, show="headings", height=10)
    tabla_usu.heading("id", text="ID")
    tabla_usu.heading("nombre", text="Nombre Real")
    tabla_usu.heading("usuario", text="Usuario (Login)")
    tabla_usu.heading("password", text="Clave")
    tabla_usu.heading("rol", text="Permisos")
    
    tabla_usu.column("id", width=40, anchor="center")
    tabla_usu.column("nombre", width=150, anchor="w")
    tabla_usu.column("usuario", width=120, anchor="center")
    tabla_usu.column("password", width=80, anchor="center")
    tabla_usu.column("rol", width=100, anchor="center")
    tabla_usu.pack(fill=tk.BOTH, expand=True)

    # --- PANEL DERECHO: FORMULARIO ---
    frame_der = tk.LabelFrame(frame_principal, text="Datos del Perfil", font=("Arial", 12, "bold"), bg="#f1f2f6", padx=15, pady=10)
    frame_der.pack(side=tk.RIGHT, fill=tk.Y)

    def crear_campo(padre, texto):
        tk.Label(padre, text=texto, font=("Arial", 12), bg="#f1f2f6").pack(anchor="w", pady=(5,0))
        entry = tk.Entry(padre, font=("Arial", 14))
        entry.pack(fill=tk.X, pady=2)
        entry.bind("<Double-Button-1>", fn_teclado)
        return entry

    id_seleccionado = tk.StringVar(value="")

    txt_nombre = crear_campo(frame_der, "Nombre (Ej: Juan Pérez):")
    txt_user = crear_campo(frame_der, "Usuario (Ej: jperez):")
    txt_pass = crear_campo(frame_der, "Contraseña:")
    
    tk.Label(frame_der, text="Nivel de Acceso:", font=("Arial", 12), bg="#f1f2f6").pack(anchor="w", pady=(5,0))
    cmb_rol = ttk.Combobox(frame_der, values=["admin", "cajero"], font=("Arial", 14), state="readonly")
    cmb_rol.pack(fill=tk.X, pady=2)

    def cargar_usuarios():
        for item in tabla_usu.get_children(): tabla_usu.delete(item)
        with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT id_usuario, nombre, username, password, rol FROM usuarios")
            for u in cursor.fetchall():
                tabla_usu.insert("", tk.END, values=(u[0], u[1], u[2], u[3], u[4]))

    def limpiar_formulario():
        id_seleccionado.set("")
        txt_nombre.delete(0, tk.END)
        txt_user.delete(0, tk.END)
        txt_pass.delete(0, tk.END)
        cmb_rol.set("")
        if tabla_usu.selection():
            tabla_usu.selection_remove(tabla_usu.selection())

    def seleccionar_usuario(event):
        seleccion = tabla_usu.selection()
        if seleccion:
            valores = tabla_usu.item(seleccion[0], "values")
            limpiar_formulario()
            id_seleccionado.set(valores[0])
            txt_nombre.insert(0, valores[1])
            txt_user.insert(0, valores[2])
            txt_pass.insert(0, valores[3])
            cmb_rol.set(valores[4])

    tabla_usu.bind("<<TreeviewSelect>>", seleccionar_usuario)

    def guardar_usuario():
        n = txt_nombre.get().strip()
        u = txt_user.get().strip()
        p = txt_pass.get().strip()
        r = cmb_rol.get().strip()
        i = id_seleccionado.get()

        if not n or not u or not p or not r:
            messagebox.showwarning("Faltan datos", "Por favor completa todos los campos.", parent=ventana_base)
            return

        try:
            with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
                cursor = conexion.cursor()
                if i == "": # Usuario nuevo
                    cursor.execute("INSERT INTO usuarios (nombre, username, password, rol) VALUES (?, ?, ?, ?)", (n, u, p, r))
                    msg = "✅ Usuario creado con éxito."
                else: # Editando
                    cursor.execute("UPDATE usuarios SET nombre=?, username=?, password=?, rol=? WHERE id_usuario=?", (n, u, p, r, i))
                    msg = "✅ Perfil actualizado."
                
                conexion.commit()
            messagebox.showinfo("Éxito", msg, parent=ventana_base)
            limpiar_formulario()
            cargar_usuarios()
        except sqlite3.IntegrityError:
            messagebox.showerror("Error", f"El usuario de login '{u}' ya está ocupado. Elige otro.", parent=ventana_base)

    def eliminar_usuario():
        i = id_seleccionado.get()
        if not i:
            messagebox.showwarning("Selección", "Selecciona un usuario de la lista para eliminarlo.", parent=ventana_base)
            return
            
        if txt_user.get() == "admin":
            messagebox.showerror("Error", "No puedes eliminar al administrador principal del sistema.", parent=ventana_base)
            return

        resp = messagebox.askyesno("Confirmar", f"¿Seguro que deseas eliminar a '{txt_nombre.get()}'? Ya no podrá entrar al sistema.", parent=ventana_base)
        if resp:
            with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("DELETE FROM usuarios WHERE id_usuario=?", (i,))
                conexion.commit()
            messagebox.showinfo("Eliminado", "🗑️ Usuario eliminado correctamente.", parent=ventana_base)
            limpiar_formulario()
            cargar_usuarios()

    frame_btn = tk.Frame(frame_der, bg="#f1f2f6")
    frame_btn.pack(fill=tk.X, pady=15)
    
    tk.Button(frame_btn, text="🧹 Nuevo", bg="#95a5a6", fg="white", font=("Arial", 10, "bold"), command=limpiar_formulario).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
    tk.Button(frame_btn, text="🗑️ Borrar", bg="#e74c3c", fg="white", font=("Arial", 10, "bold"), command=eliminar_usuario).pack(side=tk.LEFT, expand=True, fill=tk.X, padx=2)
    tk.Button(frame_der, text="💾 GUARDAR PERFIL", bg="#2ecc71", fg="white", font=("Arial", 12, "bold"), command=guardar_usuario).pack(fill=tk.X, pady=5)

    cargar_usuarios()
    if ascensor:
        ascensor.aplicar_a_hijos(ventana_usu)


def abrir_configuracion_local(
    ventana_padre,
    fn_teclado,
    usuario_actual,
    db_uri,
    fn_actualizar_header,
    fn_reiniciar,
    onboarding_forzado=False,
    fn_abortar_onboarding=None,
    fn_post_guardar_vinculo=None,
):
    if (usuario_actual.get("rol") or "").strip().lower() != "admin":
        messagebox.showerror("Acceso Denegado", "Solo el administrador puede cambiar los datos del local.", parent=ventana_padre)
        return

    _ini = ruta_config_ini()
    config = configparser.ConfigParser()
    try:
        config.read(_ini, encoding="utf-8")
    except Exception:
        config.read(_ini)

    ventana_conf = tk.Toplevel(ventana_padre)
    ventana_conf.title("🏢 Perfil del Negocio" + (" — Activación obligatoria" if onboarding_forzado else ""))
    aplicar_comportamiento_ventana_tactil(ventana_conf, 850, 450)
    ventana_conf.configure(bg="#f1f2f6")
    
    ventana_conf.transient(ventana_padre)
    ventana_conf.attributes('-topmost', True)
    ventana_conf.grab_set()
    ventana_conf.focus_force()

    if onboarding_forzado:
        def _protocolo_cierre_onboarding():
            if fn_abortar_onboarding and messagebox.askyesno(
                "Cerrar programa",
                "¿Cerrar D.INV?\nSe detendrá el sincronizador en segundo plano.",
                parent=ventana_conf,
            ):
                fn_abortar_onboarding()
                return
            ventana_conf.lift()
            ventana_conf.attributes("-topmost", True)
            ventana_conf.focus_force()

        ventana_conf.protocol("WM_DELETE_WINDOW", _protocolo_cierre_onboarding)

    tk.Label(ventana_conf, text="🏢 Perfil del Negocio", font=("Segoe UI", 18, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 2))
    tk.Label(ventana_conf, text="Estos datos conectan tu caja con la Nube", font=("Segoe UI", 10, "italic"), bg="#f1f2f6", fg="#7f8c8d").pack(pady=(0, 15))

    contenedor = tk.Frame(ventana_conf, bg="#f1f2f6")
    contenedor.pack(fill=tk.BOTH, expand=True, padx=20)

    frame_form = tk.Frame(contenedor, bg="#f1f2f6")
    frame_form.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 15))

    frame_btn = tk.Frame(contenedor, bg="#f1f2f6")
    frame_btn.pack(side=tk.RIGHT, fill=tk.Y, padx=(15, 0), pady=10)

    with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT uuid_negocio, nickname, nombre, direccion, telefono, mensaje_boleta FROM perfil_negocio LIMIT 1")
        perfil = cursor.fetchone()

    if perfil:
        u_neg, nick_act, nom_act, dir_act, tel_act, msg_act = perfil
    else:
        u_neg = config.get('GENERAL', 'uuid_negocio', fallback=str(uuid.uuid4()))
        nick_act = config.get('GENERAL', 'nickname', fallback="")
        nom_act = config.get('GENERAL', 'nombre_sucursal', fallback="Mi Negocio")
        dir_act = config.get('GENERAL', 'direccion', fallback="")
        tel_act = config.get('GENERAL', 'telefono', fallback="")
        msg_act = config.get('GENERAL', 'mensaje_boleta', fallback="¡Gracias por su compra!")

    def crear_campo(titulo, valor_inicial, desactivado=False):
        tk.Label(frame_form, text=titulo, font=("Segoe UI", 10, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(2, 2))
        entry = RoundedInput(frame_form, width=400, height=35, radius=10, font=("Segoe UI", 12))
        entry.insert(0, valor_inicial)
        entry.pack(fill=tk.X, pady=(0, 5))
        if desactivado:
            entry.entry.config(state="disabled", disabledbackground="#e9ecef", disabledforeground="#7f8c8d")
        else:
            entry.bind("<Double-Button-1>", fn_teclado)
        return entry

    txt_nick = crear_campo("🌐 Nickname (ID Único en la Nube):", nick_act, desactivado=bool(nick_act))
    if not nick_act:
        tk.Label(frame_form, text="⚠️ Letras minúsculas, sin espacios (Ej: minimarket_juan)", font=("Segoe UI", 8), bg="#f1f2f6", fg="#e67e22").pack(anchor="w")

    txt_nombre = crear_campo("🏢 Nombre Público del Local:", nom_act)
    txt_direccion = crear_campo("📍 Dirección / Sucursal:", dir_act)
    txt_telefono = crear_campo("📱 Teléfono (Opcional):", tel_act)
    txt_mensaje = crear_campo("📄 Mensaje en la Boleta:", msg_act)

    def guardar_configuracion():
        n = txt_nombre.get().strip()
        d = txt_direccion.get().strip()
        t = txt_telefono.get().strip()
        m = txt_mensaje.get().strip()
        nk = txt_nick.get().strip().lower().replace(" ", "")

        if not n or not nk:
            messagebox.showwarning("Faltan Datos", "El Nombre del Local y el Nickname son obligatorios.", parent=ventana_conf)
            return

        with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
            cursor = conexion.cursor()

            if perfil: 
                cursor.execute("""
                    UPDATE perfil_negocio
                    SET nombre=?, direccion=?, telefono=?, mensaje_boleta=?, sincronizado=0
                    WHERE uuid_negocio=?
                """, (n, d, t, m, u_neg))
            else: 
                cursor.execute("""
                    INSERT INTO perfil_negocio (uuid_negocio, nickname, nombre, direccion, telefono, mensaje_boleta, sincronizado)
                    VALUES (?, ?, ?, ?, ?, ?, 0)
                """, (u_neg, nk, n, d, t, m))

            conexion.commit()

        if not config.has_section('GENERAL'): config.add_section('GENERAL')
        config.set('GENERAL', 'nombre_sucursal', n)
        config.set('GENERAL', 'direccion', d)
        config.set('GENERAL', 'telefono', t)
        config.set('GENERAL', 'mensaje_boleta', m)
        config.set('GENERAL', 'nickname', nk)
        config.set('GENERAL', 'uuid_negocio', u_neg)
        
        with open(_ini, "w", encoding="utf-8") as configfile:
            config.write(configfile)

        if fn_post_guardar_vinculo:
            try:
                fn_post_guardar_vinculo()
            except Exception:
                pass

        fn_actualizar_header()

        messagebox.showinfo("Éxito", f"✅ Perfil actualizado.\nTu ID de red es: {nk}", parent=ventana_conf)
        ventana_conf.destroy()

    def generar_pin_vinculacion():
        if not nick_act or not u_neg:
            messagebox.showwarning("Aviso", "Primero debes guardar tu Perfil de Negocio antes de vincular cajas.", parent=ventana_conf)
            return
            
        try:
            conexion_pg = psycopg2.connect(db_uri)
            cursor_pg = conexion_pg.cursor()

            cursor_pg.execute("SELECT estado FROM licencias WHERE uuid_negocio = %s", (u_neg,))
            est = cursor_pg.fetchone()
            if est and est[0] == 0:
                messagebox.showerror("Acceso Denegado", "Tu licencia está SUSPENDIDA.\nNo puedes vincular nuevas cajas.", parent=ventana_conf)
                conexion_pg.close()
                return
            
            cursor_pg.execute("SELECT limite_cajas FROM licencias WHERE uuid_negocio = %s", (u_neg,))
            res_limite = cursor_pg.fetchone()
            if res_limite:
                limite = res_limite[0]
                cursor_pg.execute("SELECT COUNT(*) FROM cajas_red WHERE uuid_negocio = %s", (u_neg,))
                usadas = cursor_pg.fetchone()[0]
                
                if usadas >= limite:
                    messagebox.showerror("Límite Alcanzado", f"Tu licencia solo permite {int(limite)} caja(s).\nNo puedes vincular más equipos.", parent=ventana_conf)
                    conexion_pg.close()
                    return
            
            pin = str(random.randint(100000, 999999))
            # DDL en la nube solo desde control_maestro.py (usuario cliente_pos: CRUD)
            cursor_pg.execute("DELETE FROM tokens_vinculacion WHERE uuid_negocio = %s", (u_neg,)) 
            cursor_pg.execute("INSERT INTO tokens_vinculacion (pin, uuid_negocio, nickname) VALUES (%s, %s, %s)", (pin, u_neg, nick_act))
            conexion_pg.commit()
            conexion_pg.close()
            
            messagebox.showinfo("PIN Generado", f"Tu PIN de vinculación es:\n\n{pin}\n\nIngrésalo en la nueva caja. Este código es de un solo uso.", parent=ventana_conf)
        except Exception as e:
            messagebox.showerror("Error de Red", f"No se pudo conectar a la Nube:\n{e}", parent=ventana_conf)

    def cambiar_licencia_sistema():
        respuesta = messagebox.askyesno("Cambiar Licencia", "¿Estás seguro que deseas ingresar una nueva licencia?\nEsto cerrará el programa.", parent=ventana_conf)
        if respuesta:
            config.set('GENERAL', 'uuid_negocio', 'NO_VINCULADO')
            config.set('GENERAL', 'plan_actual', 'Ninguno')
            with open(_ini, "w", encoding="utf-8") as f:
                config.write(f)
            
            messagebox.showinfo("Reinicio", "El sistema se cerrará. Ábrelo nuevamente para ingresar tu nueva llave.", parent=ventana_conf)
            fn_reiniciar()

    def importar_db_antigua():
        ruta_vieja = filedialog.askopenfilename(
            title="Seleccionar Base de Datos Antigua",
            filetypes=[("Archivos de Base de Datos", "*.db"), ("Todos los archivos", "*.*")],
            parent=ventana_conf
        )
        
        if not ruta_vieja: return
            
        respuesta = messagebox.askyesno("Confirmar Importación", "⚠️ ¿Estás seguro de importar los datos de esta base antigua?\n\nTodos los productos y ofertas se fusionarán con los actuales y se subirán a la Nube SaaS.", parent=ventana_conf)
        if not respuesta: return

        try:
            with sqlite3.connect(ruta_vieja, timeout=15) as vieja:
                c_vieja = vieja.cursor()
                with sqlite3.connect(ruta_db_local(), timeout=15) as nueva:
                    c_nueva = nueva.cursor()

                    c_vieja.execute("SELECT codigo, nombre, precio_venta, precio_compra, stock, tipo FROM productos")
                    for p in c_vieja.fetchall():
                        c_nueva.execute("""
                            INSERT OR IGNORE INTO productos 
                            (codigo, nombre, precio_venta, precio_compra, stock, tipo, sincronizado, es_granel, stock_delta) 
                            VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?)
                        """, (p[0], p[1], p[2], p[3], p[4], p[5], p[4]))

                    c_vieja.execute("SELECT codigo_producto, cantidad_requerida, precio_oferta FROM ofertas")
                    for o in c_vieja.fetchall():
                        c_nueva.execute("INSERT OR IGNORE INTO ofertas (codigo_producto, cantidad_requerida, precio_oferta, sincronizado) VALUES (?, ?, ?, 0)", (o[0], o[1], o[2]))

                    c_vieja.execute("SELECT tipo_producto, cantidad_requerida, precio_oferta FROM ofertas_mixtas")
                    for m in c_vieja.fetchall():
                        c_nueva.execute("INSERT OR IGNORE INTO ofertas_mixtas (tipo_producto, cantidad_requerida, precio_oferta, sincronizado) VALUES (?, ?, ?, 0)", (m[0], m[1], m[2]))

                    c_vieja.execute("SELECT codigo_caja, codigo_unidad, cantidad_por_caja FROM enlaces_cajas")
                    for e in c_vieja.fetchall():
                        c_nueva.execute("INSERT OR IGNORE INTO enlaces_cajas (codigo_caja, codigo_unidad, cantidad_por_caja, sincronizado) VALUES (?, ?, ?, 0)", (e[0], e[1], e[2]))

                    nueva.commit()
            messagebox.showinfo("Éxito", "🎉 ¡Migración Completada!\n\nLos datos han sido inyectados.\nEl sincronizador comenzará a subirlos a la nube en breve.", parent=ventana_conf)
        except Exception as e:
            messagebox.showerror("Error", f"Fallo al intentar importar la base de datos:\n{e}", parent=ventana_conf)

    tk.Label(frame_btn, bg="#f1f2f6").pack(expand=True)
    RoundedButton(frame_btn, width=280, height=45, radius=12, text="💾 GUARDAR PERFIL", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=guardar_configuracion).pack(pady=(0, 15))

    if onboarding_forzado and fn_abortar_onboarding:
        def _salir_onboarding():
            if messagebox.askyesno(
                "Salir del programa",
                "¿Desea cerrar D.INV?\nLa activación del negocio sigue pendiente.",
                parent=ventana_conf,
            ):
                fn_abortar_onboarding()

        RoundedButton(
            frame_btn,
            width=280,
            height=40,
            radius=12,
            text="🚪 Salir del programa",
            font=("Segoe UI", 10, "bold"),
            color_bg="#95a5a6",
            color_active="#7f8c8d",
            command=_salir_onboarding,
        ).pack(pady=(0, 15))
    if nick_act: 
        RoundedButton(frame_btn, width=280, height=40, radius=12, text="🔗 GENERAR PIN DE CAJA", font=("Segoe UI", 10, "bold"), color_bg="#9b59b6", color_active="#8e44ad", command=generar_pin_vinculacion).pack(pady=(0, 15))
    RoundedButton(frame_btn, width=280, height=40, radius=12, text="📥 IMPORTAR BD ANTIGUA", font=("Segoe UI", 10, "bold"), color_bg="#34495e", color_active="#2c3e50", command=importar_db_antigua).pack(pady=(0, 15))
    RoundedButton(frame_btn, width=280, height=40, radius=12, text="🔑 CAMBIAR LICENCIA", font=("Segoe UI", 10, "bold"), color_bg="#e67e22", color_active="#d35400", command=cambiar_licencia_sistema).pack(pady=(0, 15))
    tk.Label(frame_btn, bg="#f1f2f6").pack(expand=True)