import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from ui_componentes import aplicar_comportamiento_ventana_tactil, RoundedInput, RoundedButton
from logica_negocio import calcular_stock_real, modificar_stock_recursivo

def abrir_sumar_stock(ventana_padre, fn_teclado, fn_numpad):
    ventana_stock = tk.Toplevel(ventana_padre)
    ventana_stock.title("➕ Ingreso Rápido de Stock")
    
    aplicar_comportamiento_ventana_tactil(ventana_stock, 450, 390)
    ventana_stock.configure(bg="#f1f2f6")
    ventana_stock.attributes('-topmost', True)

    tk.Label(ventana_stock, text="📦 Sumar Stock a Producto", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=10)

    frame_form = tk.Frame(ventana_stock, bg="#f1f2f6", padx=30)
    frame_form.pack(fill=tk.BOTH, expand=True)

    tk.Label(frame_form, text="Código o Nombre del Producto:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6").pack(anchor="w", pady=(0, 2))
    
    frame_buscador = tk.Frame(frame_form, bg="#f1f2f6")
    frame_buscador.pack(fill=tk.X, pady=2)
    
    txt_codigo = RoundedInput(frame_buscador, width=390, height=35, radius=10, font=("Segoe UI", 14))
    txt_codigo.pack(fill=tk.X)
    # Inyectamos el teclado normal
    txt_codigo.bind("<Double-Button-1>", fn_teclado)

    frame_sug_flotante = tk.Frame(ventana_stock, bg="white", bd=1, relief="solid")
    scroll_sug = ttk.Scrollbar(frame_sug_flotante, orient="vertical")
    lista_sug_stock = tk.Listbox(frame_sug_flotante, font=("Segoe UI", 11), height=5, cursor="hand2", relief="flat", bg="#ffffff", yscrollcommand=scroll_sug.set)
    scroll_sug.config(command=lista_sug_stock.yview)
    scroll_sug.pack(side=tk.RIGHT, fill=tk.Y)
    lista_sug_stock.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    lbl_info = tk.Label(frame_form, text="Escanea o busca un producto...", font=("Segoe UI", 10, "italic"), bg="#f1f2f6", fg="#7f8c8d")
    lbl_info.pack(pady=5)

    tk.Label(frame_form, text="Cantidad a SUMAR (+):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w", pady=(2, 2))
    
    txt_cantidad = RoundedInput(frame_form, width=180, height=45, radius=15, font=("Segoe UI", 22, "bold"))
    txt_cantidad.pack(pady=2)
    txt_cantidad.entry.config(fg="#27ae60", justify="center", disabledbackground="#e9ecef", disabledforeground="#95a5a6", state="disabled", cursor="hand2")

    def buscar_producto_por_codigo(evento=None):
        codigo = txt_codigo.get().strip()
        if not codigo: return

        frame_sug_flotante.place_forget()

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre, tipo FROM productos WHERE codigo = ?", (codigo,))
            prod = cursor.fetchone()

        if prod:
            nombre_prod, tipo = prod
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion_stock:
                cursor_stock = conexion_stock.cursor()
                stock_real = calcular_stock_real(cursor_stock, codigo)

            if tipo == 'Pack':
                lbl_info.config(text=f"📦 {nombre_prod} (Pack)\nStock Actual: {stock_real} cajas", fg="#8e44ad", font=("Segoe UI", 11, "bold"))
            else:
                lbl_info.config(text=f"✅ {nombre_prod}\nStock Actual: {stock_real}", fg="#2980b9", font=("Segoe UI", 11, "bold"))
            
            txt_cantidad.entry.config(state="normal")
            txt_cantidad.focus_set()
        else:
            lbl_info.config(text="⚠️ Producto no encontrado.", fg="#c0392b", font=("Segoe UI", 10, "bold"))
            txt_cantidad.entry.config(state="disabled")

    def buscar_sugerencias_stock(evento):
        if evento.keysym in ['Up', 'Down', 'Left', 'Right', 'Return']: return
        texto = txt_codigo.get().strip().replace("'", "") 
        lista_sug_stock.delete(0, tk.END)
        
        if len(texto) >= 2:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                consulta = f"""
                    SELECT codigo, nombre FROM productos 
                    WHERE codigo LIKE '%{texto}%' OR nombre LIKE '%{texto}%'
                    ORDER BY CASE WHEN codigo = '{texto}' OR nombre = '{texto}' THEN 1 WHEN codigo LIKE '{texto}%' OR nombre LIKE '{texto}%' THEN 2 ELSE 3 END, nombre ASC LIMIT 20
                """
                cursor.execute(consulta)
                resultados = cursor.fetchall()
            if resultados:
                frame_sug_flotante.place(in_=frame_buscador, x=0, rely=1, relwidth=1)
                frame_sug_flotante.lift()
                for prod in resultados: lista_sug_stock.insert(tk.END, f"[{prod[0]}] {prod[1]}")
            else:
                frame_sug_flotante.place_forget()
        else:
            frame_sug_flotante.place_forget()

    def seleccionar_sugerencia_stock(evento):
        if not lista_sug_stock.curselection(): return
        texto = lista_sug_stock.get(lista_sug_stock.curselection()[0])
        cod = texto.split("]")[0].replace("[", "")
        txt_codigo.delete(0, tk.END)
        txt_codigo.insert(0, cod)
        frame_sug_flotante.place_forget()
        buscar_producto_por_codigo()

    txt_codigo.bind("<KeyRelease>", buscar_sugerencias_stock)
    lista_sug_stock.bind("<<ListboxSelect>>", seleccionar_sugerencia_stock)
    txt_codigo.bind("<Return>", buscar_producto_por_codigo)
    
    # Inyectamos el pad numérico
    txt_cantidad.bind("<ButtonRelease-1>", fn_numpad)

    def guardar_stock():
        codigo = txt_codigo.get().strip()
        cant_str = txt_cantidad.get().strip()
        if not codigo or not cant_str: return
        try: cant_a_sumar = float(cant_str)
        except: return

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre FROM productos WHERE codigo = ?", (codigo,))
            prod = cursor.fetchone()
            
            if prod:
                modificar_stock_recursivo(cursor, codigo, cant_a_sumar)
                conexion.commit()
                stock_nuevo_real = calcular_stock_real(cursor, codigo)
                messagebox.showinfo("Éxito", f"✅ Se sumaron {cant_a_sumar} a '{prod[0]}'.\nNuevo stock: {stock_nuevo_real}", parent=ventana_stock)
                
                txt_codigo.delete(0, tk.END)
                txt_cantidad.delete(0, tk.END)
                
                txt_cantidad.entry.config(state="disabled")
                lbl_info.config(text="Escanea o busca otro producto...", fg="#7f8c8d", font=("Segoe UI", 10, "italic"))
                txt_codigo.focus_set()

    RoundedButton(ventana_stock, width=390, height=40, radius=15, text="💾 SUMAR STOCK", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=guardar_stock).pack(pady=(10, 15))
    txt_codigo.focus_set()