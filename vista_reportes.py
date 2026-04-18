import tkinter as tk
from tkinter import ttk
import sqlite3
from datetime import datetime
from tkcalendar import DateEntry
from ui_componentes import aplicar_comportamiento_ventana_tactil, RoundedButton

# Recibimos ventana_padre desde el archivo principal
def abrir_ventana_reportes(ventana_padre):
    ventana_rep = tk.Toplevel(ventana_padre)
    ventana_rep.title("📊 Historial y Reportes")
    aplicar_comportamiento_ventana_tactil(ventana_rep, 650, 550)
    ventana_rep.configure(bg="#f1f2f6")
    #ventana_rep.grab_set()
    
    # --- CABECERA ---
    tk.Label(ventana_rep, text="📊 Historial de Ventas y Cierres", font=("Segoe UI", 16, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(15, 5))
    
    # --- BUSCADOR SUPERIOR ---
    frame_busqueda = tk.Frame(ventana_rep, bg="#f1f2f6")
    frame_busqueda.pack(fill=tk.X, padx=30, pady=5)
    
    tk.Label(frame_busqueda, text="📅 Fecha (DD/MM/YYYY):", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(side=tk.LEFT, padx=(0, 10))
    
    # --- EL NUEVO CALENDARIO ESTILO WEB ---
    entry_fecha = DateEntry(frame_busqueda, width=12, 
                            background='#3498db',           # Color de la cabecera (Azul moderno)
                            foreground='white',             # Texto cabecera
                            borderwidth=0, 
                            font=("Segoe UI", 14),
                            headersbackground='#2c3e50',    # Color días de la semana (Naval)
                            headersforeground='white',
                            selectbackground='#2ecc71',     # Color al seleccionar un día (Verde)
                            selectforeground='white',
                            normalbackground='#ffffff',     # Fondo de los días
                            normalforeground='#2c3e50',     # Texto de los días
                            weekendbackground='#ffffff',    # Fondo fines de semana
                            weekendforeground='#e74c3c',    # Texto fines de semana (Rojo)
                            date_pattern='dd/mm/yyyy',      # Formato exacto que necesita tu buscador
                            cursor="hand2")
    entry_fecha.pack(side=tk.LEFT, pady=2)
    
    # ⚡ PARCHE NIVEL 2: Cirugía profunda al comportamiento de tkcalendar
    metodo_original = entry_fecha.drop_down
    def drop_down_inmortal(*args, **kwargs):
        # 1. Dejamos que el calendario se abra normalmente
        metodo_original(*args, **kwargs)
        # 2. Inmediatamente detectamos su ventana flotante y le arrancamos el evento de auto-cierre
        if hasattr(entry_fecha, '_top_cal') and entry_fecha._top_cal:
            entry_fecha._top_cal.unbind("<FocusOut>")

    # Sobrescribimos la función original por la nuestra
    entry_fecha.drop_down = drop_down_inmortal
    
    # NUEVO: Esto hace que al tocar un número del calendario, busque automáticamente
    entry_fecha.bind("<<DateEntrySelected>>", lambda e: buscar_datos())# --- CONTENEDOR DE RESULTADOS ---
    
    frame_resultados = tk.Frame(ventana_rep, bg="#f1f2f6")
    frame_resultados.pack(fill=tk.BOTH, expand=True, padx=30, pady=10)
    
    # 1. Tarjeta de Cierre de Caja
    frame_cierre = tk.LabelFrame(frame_resultados, text=" Resumen del Cierre de Caja ", font=("Segoe UI", 11, "bold"), bg="#ffffff", fg="#34495e", bd=1, relief="solid")
    frame_cierre.pack(fill=tk.X, pady=(0, 15))
    
    lbl_cierre_info = tk.Label(frame_cierre, text="Presiona buscar para ver los datos del día...", font=("Segoe UI", 11), bg="#ffffff", fg="#7f8c8d", justify=tk.CENTER, pady=10)
    lbl_cierre_info.pack(fill=tk.X)

    # 2. Tabla de Ventas
    tk.Label(frame_resultados, text="🧾 Detalle de Ventas del Día:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#34495e").pack(anchor="w")
    
    columnas = ("ID", "Hora", "Total", "Pago")
    tabla_ventas = ttk.Treeview(frame_resultados, columns=columnas, show="headings", height=10)
    tabla_ventas.heading("ID", text="N° Venta")
    tabla_ventas.heading("Hora", text="Hora")
    tabla_ventas.heading("Total", text="Total")
    tabla_ventas.heading("Pago", text="Método")
    
    tabla_ventas.column("ID", width=80, anchor=tk.CENTER)
    tabla_ventas.column("Hora", width=120, anchor=tk.CENTER)
    tabla_ventas.column("Total", width=120, anchor=tk.CENTER)
    tabla_ventas.column("Pago", width=120, anchor=tk.CENTER)
    
    scrollbar = ttk.Scrollbar(frame_resultados, orient=tk.VERTICAL, command=tabla_ventas.yview)
    tabla_ventas.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    tabla_ventas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    # --- LÓGICA DE BÚSQUEDA ---
    def buscar_datos():
        fecha_buscada = entry_fecha.get().strip()
        if not fecha_buscada: return
        
        # ⚡ EL ARREGLO: Convertimos la fecha visual (DD/MM/YYYY) al formato de la Base de Datos (YYYY-MM-DD)
        try:
            fecha_db = datetime.strptime(fecha_buscada, "%d/%m/%Y").strftime("%Y-%m-%d")
        except ValueError:
            lbl_cierre_info.config(text="⚠️ Formato incorrecto. Usa DD/MM/YYYY (Ej: 21/03/2026)", fg="#e74c3c")
            return
            
        for item in tabla_ventas.get_children():
            tabla_ventas.delete(item)
            
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            # 1. Buscar Cierre de Caja de ese día (Usando la fecha convertida)
            cursor.execute("SELECT usuario, total_sistema, total_real, diferencia FROM cierres WHERE fecha LIKE ? ORDER BY id_cierre DESC LIMIT 1", (f"{fecha_db}%",))
            cierre = cursor.fetchone()
            
            if cierre:
                user, t_sis, t_real, dif = cierre
                color_dif = "#27ae60" if dif >= 0 else "#e74c3c"
                estado = "✅ CUADRADO/SOBRANTE" if dif >= 0 else "❌ FALTANTE"
                texto_cierre = f"👤 Cajero: {user}   |   💻 Esperado: ${t_sis:,.0f}   |   💵 Dinero Real: ${t_real:,.0f}\n⚖️ Diferencia: ${dif:,.0f} ({estado})"
                lbl_cierre_info.config(text=texto_cierre, fg=color_dif, font=("Segoe UI", 12, "bold"))
            else:
                lbl_cierre_info.config(text="⚠️ La caja no se cerró este día o no hay registros.", fg="#e67e22", font=("Segoe UI", 11, "bold"))
                
            # 2. Buscar todas las ventas de ese día (Usando la fecha convertida)
            cursor.execute("SELECT id_venta, fecha, total, metodo_pago FROM ventas WHERE fecha LIKE ? AND activa = 1 ORDER BY id_venta DESC", (f"{fecha_db}%",))
            ventas = cursor.fetchall()
        
        tabla_ventas.tag_configure('par', background='#f8f9fa')
        tabla_ventas.tag_configure('impar', background='#ffffff')
        
        for i, v in enumerate(ventas):
            id_v = v[0]
            # Extraemos solo la hora limpia
            hora = v[1].split(" ")[1] if len(v[1].split(" ")) > 1 else v[1]
            total_v = v[2]
            pago = v[3]
            
            # ⚡ MAGIA VISUAL
            if "Pago Fiado" in pago:
                pago = "Pago Fiado"
            
            tag = 'par' if i % 2 == 0 else 'impar'
            tabla_ventas.insert("", tk.END, values=(id_v, hora, f"${total_v:,.0f}", pago), tags=(tag,))

    RoundedButton(frame_busqueda, width=120, height=35, radius=10, text="🔍 BUSCAR", font=("Segoe UI", 10, "bold"), color_bg="#3498db", color_active="#2980b9", command=buscar_datos).pack(side=tk.LEFT, padx=15)
    
    # Cargamos el día actual automáticamente al abrir la ventana
    buscar_datos()