import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedButton
from logica_negocio import modificar_stock_recursivo

def abrir_gestor_packs(ventana_padre, fn_teclado, fn_numpad, codigo_editar=None):
    ventana_pack = tk.Toplevel(ventana_padre)
    titulo_ventana = "📦 Configurar Caja / Pack" if not codigo_editar else "✏️ Editar Caja / Pack"
    ventana_pack.title(titulo_ventana)
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_pack, 650, 700)
    ventana_pack.configure(bg="#f1f2f6")
    ventana_pack.attributes('-topmost', True)

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_pack, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        lienzo = ascensor.frame_interior
    else:
        lienzo = tk.Frame(ventana_pack, bg="#f1f2f6")
        lienzo.pack(fill=tk.BOTH, expand=True)
        ascensor = None

    contenido_pack = [] 

    tk.Label(lienzo, text=titulo_ventana, font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=5)

    # --- DATOS CAJA ---
    frame_caja = tk.Frame(lienzo, bg="#ffffff", bd=1, relief="solid")
    frame_caja.pack(fill=tk.X, padx=20, pady=2) 
    tk.Label(frame_caja, text="1. Datos de la Caja / Pack", font=("Segoe UI", 11, "bold"), bg="#2c3e50", fg="white").pack(fill=tk.X)
    
    f_int_caja = tk.Frame(frame_caja, bg="white", padx=10, pady=5)
    f_int_caja.pack(fill=tk.X)

    tk.Label(f_int_caja, text="Código Barras:", bg="white").grid(row=0, column=0, sticky="w")
    txt_cod_caja = tk.Entry(f_int_caja, font=("Arial", 11), bg="#f8f9fa")
    txt_cod_caja.grid(row=0, column=1, pady=1, sticky="ew")
    txt_cod_caja.bind("<Double-Button-1>", fn_teclado)

    tk.Label(f_int_caja, text="Nombre Pack:", bg="white").grid(row=1, column=0, sticky="w")
    txt_nom_caja = tk.Entry(f_int_caja, font=("Arial", 11), bg="#f8f9fa")
    txt_nom_caja.grid(row=1, column=1, pady=1, sticky="ew")

    tk.Label(f_int_caja, text="Precio Venta ($):", bg="white").grid(row=2, column=0, sticky="w")
    txt_precio_caja = tk.Entry(f_int_caja, font=("Arial", 11), bg="#f8f9fa")
    txt_precio_caja.grid(row=2, column=1, pady=1, sticky="ew")
    txt_precio_caja.bind("<Double-Button-1>", fn_teclado)

    # --- CONTENIDO HIJOS ---
    frame_hijos = tk.Frame(lienzo, bg="#ffffff", bd=1, relief="solid")
    frame_hijos.pack(fill=tk.BOTH, expand=True, padx=20, pady=2)
    tk.Label(frame_hijos, text="2. Contenido (Unidades)", font=("Segoe UI", 11, "bold"), bg="#2c3e50", fg="white").pack(fill=tk.X)

    f_int_hijos = tk.Frame(frame_hijos, bg="white", padx=10, pady=5)
    f_int_hijos.pack(fill=tk.X)

    tk.Label(f_int_hijos, text="Buscar Unidad:", bg="white", font=("Arial", 10, "bold")).grid(row=0, column=0, sticky="w")
    txt_cod_hijo = tk.Entry(f_int_hijos, font=("Arial", 11), width=18, bg="#f8f9fa")
    txt_cod_hijo.grid(row=1, column=0, padx=2)
    txt_cod_hijo.bind("<Double-Button-1>", fn_teclado)

    tk.Label(f_int_hijos, text="Cant:", bg="white", font=("Arial", 10, "bold")).grid(row=0, column=1, sticky="w")
    txt_cant_hijo = tk.Entry(f_int_hijos, font=("Arial", 11), width=6, justify="center", bg="#f8f9fa")
    txt_cant_hijo.grid(row=1, column=1, padx=2)
    txt_cant_hijo.bind("<ButtonRelease-1>", fn_numpad)

    frame_sug_hijo = tk.Frame(lienzo, bg="white", bd=1, relief="solid")
    scroll_hijo = ttk.Scrollbar(frame_sug_hijo, orient="vertical")
    lista_sug_hijo = tk.Listbox(frame_sug_hijo, font=("Arial", 10), height=4, cursor="hand2", yscrollcommand=scroll_hijo.set, relief="flat")
    scroll_hijo.config(command=lista_sug_hijo.yview)
    scroll_hijo.pack(side=tk.RIGHT, fill=tk.Y)
    lista_sug_hijo.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def buscar_sug_hijo(evento):
        if evento.keysym in ['Up', 'Down', 'Left', 'Right', 'Return']: return
        texto = txt_cod_hijo.get().strip().replace("'", "")
        lista_sug_hijo.delete(0, tk.END)
        
        if len(texto) >= 2:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                consulta = f"""
                    SELECT codigo, nombre FROM productos 
                    WHERE (codigo LIKE '%{texto}%' OR nombre LIKE '%{texto}%') AND tipo != 'Pack' 
                    ORDER BY 
                        CASE 
                            WHEN codigo = '{texto}' OR nombre = '{texto}' THEN 1 
                            WHEN codigo LIKE '{texto}%' OR nombre LIKE '{texto}%' THEN 2 
                            ELSE 3 
                        END, 
                        nombre ASC 
                    LIMIT 20
                """
                cursor.execute(consulta)
                res = cursor.fetchall()
            
            if res:
                frame_sug_hijo.place(in_=txt_cod_hijo, x=0, rely=1, relwidth=1.8)
                frame_sug_hijo.lift()
                for p in res: 
                    lista_sug_hijo.insert(tk.END, f"[{p[0]}] {p[1]}")
            else:
                frame_sug_hijo.place_forget()
        else:
            frame_sug_hijo.place_forget()

    def select_sug_hijo(evento):
        if not lista_sug_hijo.curselection(): return
        texto = lista_sug_hijo.get(lista_sug_hijo.curselection()[0])
        cod = texto.split("]")[0].replace("[", "")
        txt_cod_hijo.delete(0, tk.END)
        txt_cod_hijo.insert(0, cod)
        frame_sug_hijo.place_forget()
        txt_cant_hijo.focus_set()

    def enter_hijo(evento):
        frame_sug_hijo.place_forget()
        txt_cant_hijo.focus_set()

    txt_cod_hijo.bind("<KeyRelease>", buscar_sug_hijo)
    lista_sug_hijo.bind("<<ListboxSelect>>", select_sug_hijo)
    txt_cod_hijo.bind("<Return>", enter_hijo) 

    lista_contenido = tk.Listbox(frame_hijos, font=("Arial", 11), height=5, relief="flat", bg="#f8f9fa")
    lista_contenido.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

    def agregar_al_listado():
        cod = txt_cod_hijo.get().strip()
        cant = txt_cant_hijo.get().strip()
        if not cod: return
        if not cant: cant = "1"
        try:
            cant_val = float(cant)
        except ValueError:
            messagebox.showerror("Error", "La cantidad debe ser un número.", parent=ventana_pack)
            return
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre FROM productos WHERE codigo = ?", (cod,))
            res = cursor.fetchone()
            
            if res:
                cod_padre = txt_cod_caja.get().strip()
                if cod == cod_padre:
                    messagebox.showwarning("Error", "No puedes meter una caja dentro de sí misma.", parent=ventana_pack)
                    return
                
                def tiene_bucle(cursor_db, cod_hijo_revisar, cod_padre_objetivo):
                    if cod_hijo_revisar == cod_padre_objetivo: return True
                    cursor_db.execute("SELECT codigo_unidad FROM enlaces_cajas WHERE codigo_caja = ?", (cod_hijo_revisar,))
                    for (nieto,) in cursor_db.fetchall():
                        if tiene_bucle(cursor_db, nieto, cod_padre_objetivo): return True
                    return False

                if cod_padre and tiene_bucle(cursor, cod, cod_padre):
                    messagebox.showerror("Error Crítico", f"Bucle infinito detectado:\nLa caja '{res[0]}' ya contiene a esta misma caja en su interior.", parent=ventana_pack)
                    return
                
                existe = False
                for i, item in enumerate(contenido_pack):
                    if item["codigo"] == cod:
                        item["cantidad"] += cant_val
                        lista_contenido.delete(i) 
                        lista_contenido.insert(i, f"✔️ {item['cantidad']} x {res[0]} ({cod})") 
                        existe = True
                        break
                if not existe:
                    contenido_pack.append({"codigo": cod, "cantidad": cant_val, "nombre": res[0]})
                    lista_contenido.insert(tk.END, f"✔️ {cant_val} x {res[0]} ({cod})")
                    
                txt_cod_hijo.delete(0, tk.END)
                txt_cant_hijo.delete(0, tk.END)
                txt_cod_hijo.focus_set()
                
            else:
                messagebox.showerror("Error", f"El código '{cod}' no existe.", parent=ventana_pack)

    def quitar_del_listado():
        seleccion = lista_contenido.curselection()
        if not seleccion: return
        index = seleccion[0]
        lista_contenido.delete(index)
        contenido_pack.pop(index)

    tk.Button(f_int_hijos, text="➕ Añadir", bg="#3498db", fg="white", font=("Arial", 10, "bold"), bd=0, command=agregar_al_listado).grid(row=1, column=2, padx=2)
    tk.Button(f_int_hijos, text="🗑️ Quitar", bg="#e74c3c", fg="white", font=("Arial", 10, "bold"), bd=0, command=quitar_del_listado).grid(row=1, column=3, padx=2)

    if codigo_editar:
        txt_cod_caja.insert(0, codigo_editar)
        txt_cod_caja.config(state="disabled")
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre, precio_venta FROM productos WHERE codigo = ?", (codigo_editar,))
            datos = cursor.fetchone()
            if datos:
                txt_nom_caja.insert(0, datos[0])
                txt_precio_caja.insert(0, str(int(datos[1])))
            cursor.execute("SELECT e.codigo_unidad, e.cantidad_por_caja, p.nombre FROM enlaces_cajas e JOIN productos p ON e.codigo_unidad = p.codigo WHERE e.codigo_caja = ?", (codigo_editar,))
            for h_cod, h_cant, h_nom in cursor.fetchall():
                contenido_pack.append({"codigo": h_cod, "cantidad": h_cant, "nombre": h_nom})
                lista_contenido.insert(tk.END, f"✔️ {h_cant} x {h_nom} ({h_cod})")

    frame_stock = tk.Frame(lienzo, bg="#ffffff", bd=1, relief="solid")
    frame_stock.pack(fill=tk.X, padx=20, pady=2)
    tk.Label(frame_stock, text="3. Ingreso Stock (Opcional)", font=("Segoe UI", 11, "bold"), bg="#2c3e50", fg="white").pack(fill=tk.X)
    txt_stock_compra = tk.Entry(frame_stock, font=("Arial", 14), justify="center", bg="#f8f9fa", bd=0)
    txt_stock_compra.pack(fill=tk.X, pady=5, padx=20)
    txt_stock_compra.bind("<ButtonRelease-1>", fn_numpad)

    def guardar_todo():
        c_caja = txt_cod_caja.get() if not codigo_editar else codigo_editar
        n_caja = txt_nom_caja.get()
        p_caja = txt_precio_caja.get()
        if not c_caja or not n_caja or not p_caja: return
        if not contenido_pack: return

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("INSERT INTO productos (codigo, nombre, precio_venta, precio_compra, stock, tipo, sincronizado, es_granel) VALUES (?, ?, ?, 0, 0, 'Pack', 0, 0) ON CONFLICT(codigo) DO UPDATE SET nombre=excluded.nombre, precio_venta=excluded.precio_venta, tipo='Pack', sincronizado=0", (c_caja, n_caja, float(p_caja)))
            cursor.execute("DELETE FROM enlaces_cajas WHERE codigo_caja = ?", (c_caja,))
            for item in contenido_pack:
                cursor.execute("INSERT INTO enlaces_cajas (codigo_caja, codigo_unidad, cantidad_por_caja, sincronizado) VALUES (?, ?, ?, 0)", (c_caja, item["codigo"], item["cantidad"]))
            try:
                stock_val = float(txt_stock_compra.get())
                if stock_val > 0:
                    modificar_stock_recursivo(cursor, c_caja, stock_val)
            except ValueError:
                pass
            conexion.commit()
        messagebox.showinfo("Éxito", "✅ Caja Mixta Guardada.", parent=ventana_pack)
        ventana_pack.destroy()

    frame_botones = tk.Frame(lienzo, bg="#f1f2f6")
    frame_botones.pack(side=tk.BOTTOM, fill=tk.X, padx=20, pady=10)
    
    if codigo_editar:
        def eliminar_pack():
            if messagebox.askyesno("⚠️ PELIGRO", "¿Eliminar este pack?", parent=ventana_pack):
                with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                    cursor = conexion.cursor()
                    cursor.execute("INSERT OR REPLACE INTO papelera_productos (codigo, sincronizado) VALUES (?, 0)", (codigo_editar,))
                    cursor.execute("DELETE FROM productos WHERE codigo = ?", (codigo_editar,))
                    cursor.execute("DELETE FROM enlaces_cajas WHERE codigo_caja = ?", (codigo_editar,))
                    conexion.commit()
                ventana_pack.destroy()
        RoundedButton(frame_botones, width=120, height=40, radius=15, text="🗑️ BORRAR", color_bg="#c0392b", color_active="#e74c3c", font=("Segoe UI", 10, "bold"), command=eliminar_pack).pack(side=tk.LEFT)
    
    RoundedButton(frame_botones, width=280, height=40, radius=15, text="💾 GUARDAR", color_bg="#2ecc71", color_active="#27ae60", font=("Segoe UI", 11, "bold"), command=guardar_todo).pack(side=tk.RIGHT, padx=10)

    if ascensor:
        ascensor.aplicar_a_hijos(lienzo)