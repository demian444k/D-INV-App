import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from datetime import datetime
import uuid
from ui_componentes import aplicar_comportamiento_ventana_tactil, ContenedorDeslizable, RoundedInput, RoundedButton

def ver_resumen_dia(ventana_padre):
    hoy = datetime.now().strftime("%Y-%m-%d")

    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT total, metodo_pago FROM ventas WHERE fecha LIKE ? AND activa = 1", (f"{hoy}%",))
        ventas_hoy = cursor.fetchall()

    total_dia = 0
    total_efectivo = 0
    total_tarjeta = 0
    total_transf = 0
    cantidad_ventas = len(ventas_hoy)

    for venta in ventas_hoy:
        monto = venta[0] if venta[0] else 0
        metodo = venta[1]
        total_dia += monto
        
        # ⚡ Agrupa los fiados en su respectiva columna de pago
        if metodo == "Efectivo" or metodo == "Pago Fiado (Efectivo)" or metodo == "Pago Fiado": 
            total_efectivo += monto
        elif metodo == "Tarjeta" or metodo == "Pago Fiado (Tarjeta)": 
            total_tarjeta += monto
        elif metodo == "Transferencia" or metodo == "Pago Fiado (Transferencia)": 
            total_transf += monto

    ventana_res = tk.Toplevel(ventana_padre)
    ventana_res.title("Resumen del Día")
    aplicar_comportamiento_ventana_tactil(ventana_res, 400, 500)
    ventana_res.configure(bg="white")
    ventana_res.attributes('-topmost', True)

    tk.Label(ventana_res, text=f"📊 Ventas del {hoy}", font=("Arial", 16, "bold"), bg="white", fg="#2c3e50").pack(pady=20)
    tk.Label(ventana_res, text="TOTAL VENDIDO", font=("Arial", 12), bg="white", fg="gray").pack()
    tk.Label(ventana_res, text=f"${total_dia:,.0f}", font=("Arial", 36, "bold"), bg="white", fg="#27ae60").pack(pady=5)
    
    ttk.Separator(ventana_res, orient="horizontal").pack(fill=tk.X, padx=40, pady=15)

    frame_det = tk.Frame(ventana_res, bg="white")
    frame_det.pack(fill=tk.X, padx=40)

    def fila_resumen(icono, titulo, valor):
        f = tk.Frame(frame_det, bg="white")
        f.pack(fill=tk.X, pady=5)
        tk.Label(f, text=icono, font=("Arial", 14), bg="white").pack(side=tk.LEFT)
        tk.Label(f, text=titulo, font=("Arial", 12), bg="white").pack(side=tk.LEFT, padx=10)
        tk.Label(f, text=f"${valor:,.0f}", font=("Arial", 12, "bold"), bg="white").pack(side=tk.RIGHT)

    fila_resumen("💵", "Efectivo", total_efectivo)
    fila_resumen("💳", "Tarjeta", total_tarjeta)
    fila_resumen("📱", "Transferencia", total_transf)

    ttk.Separator(ventana_res, orient="horizontal").pack(fill=tk.X, padx=40, pady=15)
    tk.Label(ventana_res, text=f"Total Transacciones: {cantidad_ventas}", font=("Arial", 10), bg="white", fg="gray").pack()
    tk.Button(ventana_res, text="CERRAR", bg="#e74c3c", fg="white", font=("Arial", 12, "bold"), command=ventana_res.destroy).pack(side=tk.BOTTOM, fill=tk.X, pady=20, padx=20)


def ver_historial_cierres(ventana_padre):
    ventana_h_cierres = tk.Toplevel(ventana_padre)
    ventana_h_cierres.title("Historial de Cierres de Caja")
    aplicar_comportamiento_ventana_tactil(ventana_h_cierres, 800, 600)
    ventana_h_cierres.configure(bg="#ecf0f1")
    ventana_h_cierres.attributes('-topmost', True)
    
    tk.Label(ventana_h_cierres, text="📒 Registro de Cierres de Caja", font=("Arial", 18, "bold"), bg="#ecf0f1", fg="#2c3e50").pack(pady=15)

    frame_tabla = tk.Frame(ventana_h_cierres)
    frame_tabla.pack(expand=True, fill=tk.BOTH, padx=20, pady=10)
    
    cols = ("fecha", "usuario", "sistema", "real", "diferencia", "estado")
    tabla_cierres = ttk.Treeview(frame_tabla, columns=cols, show="headings")
    
    tabla_cierres.heading("fecha", text="Fecha / Hora")
    tabla_cierres.heading("usuario", text="Cajero")
    tabla_cierres.heading("sistema", text="Esperado (Sistema)")
    tabla_cierres.heading("real", text="Real (Efectivo)")
    tabla_cierres.heading("diferencia", text="Diferencia")
    tabla_cierres.heading("estado", text="Estado")
    
    tabla_cierres.column("fecha", width=180, anchor="center")
    tabla_cierres.column("usuario", width=150, anchor="center")
    tabla_cierres.column("sistema", width=120, anchor="e")
    tabla_cierres.column("real", width=120, anchor="e")
    tabla_cierres.column("diferencia", width=120, anchor="e")
    tabla_cierres.column("estado", width=150, anchor="center")
    
    scrollbar_y = ttk.Scrollbar(frame_tabla, orient="vertical", command=tabla_cierres.yview)
    tabla_cierres.configure(yscrollcommand=scrollbar_y.set)
    scrollbar_y.pack(side=tk.RIGHT, fill=tk.Y)
    tabla_cierres.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    
    tabla_cierres.tag_configure("perfecto", foreground="green") 
    tabla_cierres.tag_configure("falta", foreground="red")      
    tabla_cierres.tag_configure("sobra", foreground="blue")     

    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT fecha, usuario, total_sistema, total_real, diferencia FROM cierres ORDER BY id_cierre DESC")
        datos = cursor.fetchall()
    
    for fila in datos:
        fecha = fila[0]
        user = fila[1]
        t_sis = fila[2]
        t_real = fila[3]
        dif = fila[4]
        
        if dif == 0:
            estado = "✅ OK"
            tag = "perfecto"
        elif dif < 0:
            estado = "🚨 FALTA"
            tag = "falta"
        else:
            estado = "⚠️ SOBRA"
            tag = "sobra"
            
        tabla_cierres.insert("", tk.END, values=(fecha, user, f"${t_sis:,.0f}", f"${t_real:,.0f}", f"${dif:,.0f}", estado), tags=(tag,))

    tk.Button(ventana_h_cierres, text="CERRAR INFORME", bg="#e74c3c", fg="white", font=("Arial", 12, "bold"), command=ventana_h_cierres.destroy).pack(fill=tk.X, pady=10, padx=20)


def abrir_cierre_caja(ventana_padre, fn_numpad, nombre_usuario):
    hoy = datetime.now().strftime("%Y-%m-%d")
    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT total, metodo_pago FROM ventas WHERE fecha LIKE ? AND activa = 1", (f"{hoy}%",))
        ventas_hoy = cursor.fetchall()
    
    t_efectivo = t_tarjeta = t_transf = t_fiado = t_pago_fiado = 0
    for v in ventas_hoy:
        monto = v[0]
        metodo = v[1]
        
        if metodo == "Efectivo": t_efectivo += monto
        elif metodo == "Tarjeta" or metodo == "Pago Fiado (Tarjeta)": t_tarjeta += monto
        elif metodo == "Transferencia" or metodo == "Pago Fiado (Transferencia)": t_transf += monto
        elif metodo == "Fiado": t_fiado += monto
        elif metodo == "Pago Fiado (Efectivo)" or metodo == "Pago Fiado": t_pago_fiado += monto 

    total_esperado_caja = t_efectivo + t_pago_fiado
    
    ventana_base = tk.Toplevel(ventana_padre)
    ventana_base.title("Cierre de Caja")
    
    es_tablet = aplicar_comportamiento_ventana_tactil(ventana_base, 500, 525)
    ventana_base.configure(bg="#f1f2f6")
    ventana_base.transient(ventana_padre)
    ventana_base.grab_set()
    ventana_base.attributes('-topmost', True)

    if es_tablet:
        ascensor = ContenedorDeslizable(ventana_base, bg_color="#f1f2f6")
        ascensor.pack(fill=tk.BOTH, expand=True)
        ventana_cierre = ascensor.frame_interior 
    else:
        ventana_cierre = tk.Frame(ventana_base, bg="#f1f2f6")
        ventana_cierre.pack(fill=tk.BOTH, expand=True)
        ascensor = None
    
    tk.Label(ventana_cierre, text="💰 Arqueo Detallado de Caja", font=("Arial", 18, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=15)
    
    frame_resumen = tk.Frame(ventana_cierre, bg="white", bd=0, highlightbackground="#bdc3c7", highlightthickness=1)
    frame_resumen.pack(fill=tk.X, padx=30, pady=5)
    
    def fila(padre, texto, valor, color="#2c3e50", negrita=False):
        f = tk.Frame(padre, bg="white")
        f.pack(fill=tk.X, padx=15, pady=4)
        fnt = ("Arial", 12, "bold") if negrita else ("Arial", 12)
        tk.Label(f, text=texto, font=fnt, bg="white", fg=color).pack(side=tk.LEFT)
        tk.Label(f, text=f"${valor:,.0f}", font=fnt, bg="white", fg=color).pack(side=tk.RIGHT)

    fila(frame_resumen, "💳 Tarjetas (Transbank):", t_tarjeta)
    fila(frame_resumen, "📱 Transferencias:", t_transf)
    fila(frame_resumen, "📖 Mercadería Fiada hoy:", t_fiado, "#e67e22")
    ttk.Separator(frame_resumen, orient="horizontal").pack(fill=tk.X, padx=10, pady=5)
    fila(frame_resumen, "💵 Efectivo Ventas:", t_efectivo, "#27ae60")
    fila(frame_resumen, "💵 Abonos de Fiados (Efec):", t_pago_fiado, "#27ae60")
    
    tk.Label(ventana_cierre, text="Efectivo Esperado en Gaveta:", font=("Arial", 12, "bold"), bg="#f1f2f6").pack(pady=(15,0))
    tk.Label(ventana_cierre, text=f"${total_esperado_caja:,.0f}", font=("Arial", 30, "bold"), bg="#f1f2f6", fg="#2980b9").pack()
    
    tk.Label(ventana_cierre, text="¿Cuánto efectivo contaste realmente?", font=("Arial", 12, "bold"), bg="#f1f2f6").pack(pady=(15,5))
    
    entry_real = RoundedInput(ventana_cierre, width=250, height=50, radius=20, font=("Arial", 24, "bold"))
    entry_real.pack()
    entry_real.bind("<Double-Button-1>", fn_numpad)
    entry_real.focus()

    def guardar_cierre():
        valor_str = entry_real.get()
        if not valor_str.isdigit():
            messagebox.showwarning("Error", "Ingresa un número válido", parent=ventana_base)
            return
            
        total_real = float(valor_str)
        diferencia = total_real - total_esperado_caja
        
        fecha_hora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cierre_uuid = str(uuid.uuid4())
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                INSERT INTO cierres (fecha, usuario, total_sistema, total_real, diferencia, uuid, sincronizado)
                VALUES (?, ?, ?, ?, ?, ?, 0)
            """, (fecha_hora, nombre_usuario, total_esperado_caja, total_real, diferencia, cierre_uuid))
            conexion.commit()
        
        estado = "✅ CUADRADO PERFECTO"
        if diferencia > 0: estado = f"⚠️ SOBRAN ${diferencia:,.0f}"
        elif diferencia < 0: estado = f"🚨 FALTAN ${abs(diferencia):,.0f}"
            
        messagebox.showinfo("Cierre Guardado", f"Resultado: {estado}\n\nEl cierre se ha registrado exitosamente.", parent=ventana_base)
        ventana_base.destroy()

    tk.Frame(ventana_cierre, bg="#f1f2f6", height=20).pack()
    btn_guardar = RoundedButton(ventana_cierre, width=300, height=50, radius=25, text="🔒 CERRAR CAJA AHORA", color_bg="#c0392b", color_active="#e74c3c", command=guardar_cierre)
    btn_guardar.pack()

    if ascensor:
        ascensor.aplicar_a_hijos(ventana_cierre)