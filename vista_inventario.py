import tkinter as tk
from tkinter import ttk
import sqlite3
from ui_componentes import aplicar_comportamiento_ventana_tactil
from logica_negocio import obtener_stock_actual

# Recibimos la 'ventana_padre' y la 'funcion_teclado' desde tu archivo principal
def ver_lista_productos(ventana_padre, funcion_teclado):
    ventana_lista = tk.Toplevel(ventana_padre)
    ventana_lista.title("Inventario de Productos")
    aplicar_comportamiento_ventana_tactil(ventana_lista, 950, 600)
    ventana_lista.configure(bg="#ecf0f1")
    ventana_lista.attributes('-topmost', True)

    frame_top = tk.Frame(ventana_lista, bg="#2c3e50", pady=10)
    frame_top.pack(fill=tk.X)
    
    tk.Label(frame_top, text="📦 INVENTARIO", font=("Arial", 16, "bold"), fg="white", bg="#2c3e50").pack(side=tk.LEFT, padx=20)
    
    txt_buscar = tk.Entry(frame_top, font=("Arial", 14), width=30)
    txt_buscar.pack(side=tk.RIGHT, padx=20)
    # Aquí usamos la función del teclado que nos pasaron
    txt_buscar.bind("<Double-Button-1>", funcion_teclado) 
    txt_buscar.focus_set() 
    tk.Label(frame_top, text="🔍 Buscar (Nombre o Código):", font=("Arial", 12), fg="white", bg="#2c3e50").pack(side=tk.RIGHT)

    frame_tabla = tk.Frame(ventana_lista)
    frame_tabla.pack(expand=True, fill=tk.BOTH, padx=10, pady=10)

    scrollbar_y = ttk.Scrollbar(frame_tabla, orient="vertical")
    scrollbar_x = ttk.Scrollbar(frame_tabla, orient="horizontal")

    cols = ("codigo", "nombre", "tipo", "cantidad", "p_compra", "p_venta")
    tabla_prod = ttk.Treeview(frame_tabla, columns=cols, show="headings", 
                              yscrollcommand=scrollbar_y.set, xscrollcommand=scrollbar_x.set)
    
    scrollbar_y.config(command=tabla_prod.yview)
    scrollbar_x.config(command=tabla_prod.xview)

    tabla_prod.heading("codigo", text="Código")
    tabla_prod.heading("nombre", text="Nombre Producto")
    tabla_prod.heading("tipo", text="Tipo / Categoría")
    tabla_prod.heading("cantidad", text="Stock")
    tabla_prod.heading("p_compra", text="P. Compra")
    tabla_prod.heading("p_venta", text="P. Venta")
    
    tabla_prod.column("codigo", width=130, anchor="center", minwidth=100)
    tabla_prod.column("nombre", width=350, anchor="w", minwidth=200)
    tabla_prod.column("tipo", width=120, anchor="center", minwidth=100)
    tabla_prod.column("cantidad", width=80, anchor="center", minwidth=60)
    tabla_prod.column("p_compra", width=100, anchor="e", minwidth=80)
    tabla_prod.column("p_venta", width=100, anchor="e", minwidth=80)
    
    scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)
    scrollbar_x.pack(side=tk.BOTTOM, fill=tk.X)
    tabla_prod.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def cargar_datos(filtro=""):
        for item in tabla_prod.get_children():
            tabla_prod.delete(item)
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            if filtro:
                consulta = f"""
                    SELECT codigo, nombre, tipo, stock, precio_compra, precio_venta 
                    FROM productos 
                    WHERE nombre LIKE '%{filtro}%' OR tipo LIKE '%{filtro}%' OR codigo LIKE '%{filtro}%'
                    ORDER BY 
                        CASE 
                            WHEN codigo = '{filtro}' OR nombre = '{filtro}' THEN 1 
                            WHEN codigo LIKE '{filtro}%' OR nombre LIKE '{filtro}%' THEN 2 
                            ELSE 3 
                        END, 
                        nombre ASC
                """
            else:
                consulta = "SELECT codigo, nombre, tipo, stock, precio_compra, precio_venta FROM productos ORDER BY nombre ASC"
                
            cursor.execute(consulta)
            productos = cursor.fetchall()
        
        tabla_prod.tag_configure('par', background='#f8f9fa')
        tabla_prod.tag_configure('impar', background='#ffffff')
        
        for i, p in enumerate(productos):
            codigo_prod = p[0]
            nombre_prod = p[1]
            tipo_texto = p[2] if p[2] else "General"
            
            if tipo_texto == 'Pack':
                stock = obtener_stock_actual(nombre_prod)
            else:
                stock = p[3]
                
            p_compra = f"${p[4]:,.0f}" if p[4] is not None else "$0"
            p_venta = f"${p[5]:,.0f}" if p[5] is not None else "$0"
            
            etiqueta = 'par' if i % 2 == 0 else 'impar'
            tabla_prod.insert("", tk.END, values=(codigo_prod, nombre_prod, tipo_texto, stock, p_compra, p_venta), tags=(etiqueta,))

    cargar_datos()
    
    txt_buscar.bind("<KeyRelease>", lambda event: cargar_datos(txt_buscar.get()))
    txt_buscar.bind("<Return>", lambda event: cargar_datos(txt_buscar.get()))
   
    def auto_refrescar(event):
        if event.widget == ventana_lista:
            cargar_datos(txt_buscar.get())
            
    ventana_lista.bind("<FocusIn>", auto_refrescar)
    
    tk.Button(ventana_lista, text="CERRAR INVENTARIO", bg="#e74c3c", fg="white", font=("Arial", 12, "bold"), 
              command=ventana_lista.destroy).pack(fill=tk.X, pady=10, padx=20)