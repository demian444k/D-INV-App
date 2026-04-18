import threading
import hashlib
import math
import socket
import atexit
import tkinter as tk
import os
from tkinter import ttk, messagebox 
import sqlite3 
from datetime import datetime
from fpdf import FPDF
import configparser
import uuid
import shutil 
import subprocess # Para abrir otros programas
import sys        # Para detectar si es .exe o .py
import psycopg2   
import random
import subprocess     
from tkcalendar import DateEntry
from tkinter import filedialog
from ui_componentes import RoundedInput, RoundedButton, ContenedorDeslizable, aplicar_comportamiento_ventana_tactil
from base_datos import inicializar_usuarios_db, realizar_backup_db, obtener_siguiente_folio
from registro_errores import inicializar_registro_errores, registrar_error
from logica_negocio import (
    calcular_subtotal_con_oferta,
    calcular_stock_real,
    modificar_stock_recursivo,
    obtener_stock_actual,
    validar_stock_pack_para_venta,
)
from vista_inventario import ver_lista_productos
from vista_sumar_stock import abrir_sumar_stock
from vista_fiados import abrir_gestor_fiados
from vista_packs import abrir_gestor_packs
from vista_reportes import abrir_ventana_reportes
from vista_ofertas import abrir_ventana_ofertas, abrir_ventana_ofertas_mixtas, ver_ofertas_activas
from vista_productos import abrir_gestor_categorias, crear_nuevo_producto, buscar_producto_para_editar, abrir_editor_producto
from vista_finanzas import ver_resumen_dia, ver_historial_cierres, abrir_cierre_caja
from vista_configuracion import abrir_gestor_usuarios, abrir_configuracion_local
from config_negocio import (
    aplicar_icono_app,
    cargar_variables_entorno,
    obtener_database_url,
    uuid_negocio_en_config_valido,
    ruta_config_ini,
    ruta_db_local,
    trace_onboarding,
    onboarding_forzado_pendiente,
    perfil_local_incompleto,
)
from version import __version__

INI_PATH = ruta_config_ini()

inicializar_registro_errores()

inicializar_usuarios_db()

def obtener_hwid():
    try:
        return subprocess.check_output('wmic csproduct get uuid').decode().split('\n')[1].strip()
    except:
        return "HWID-ERROR"
# --- LECTURA DE LICENCIA LOCAL ---
def obtener_uuid_negocio():
    cfg = configparser.ConfigParser()
    if os.path.exists(INI_PATH):
        try:
            cfg.read(INI_PATH, encoding="utf-8")
        except Exception:
            cfg.read(INI_PATH)
        if cfg.has_section("GENERAL"):
            return cfg.get("GENERAL", "uuid_negocio", fallback="NO_VINCULADO")
    return "NO_VINCULADO"


UUID_NEGOCIO = obtener_uuid_negocio()

# ⚡ PostgreSQL (nube): URI en .env → DATABASE_URL (no commitear .env)
mi_computador = socket.gethostname()
cargar_variables_entorno()
try:
    DB_URI = obtener_database_url()
except RuntimeError:
    DB_URI = ""

# --- CARGAR CONFIGURACIÓN (misma carpeta que el script/exe; no depende del cwd) ---
config = configparser.ConfigParser()
try:
    config.read(INI_PATH, encoding="utf-8")
except Exception:
    config.read(INI_PATH)
if not config.has_section("GENERAL"):
    config.add_section("GENERAL")

# Usamos .get() con 'fallback' (respaldo). Si alguien borra el dato, usa el valor por defecto sin explotar.
ID_CAJA = config.get("GENERAL", "id_caja", fallback="1")
NOMBRE_SUCURSAL = config.get("GENERAL", "nombre_sucursal", fallback="D.INV")

config.set("GENERAL", "id_caja", str(ID_CAJA))
config.set("GENERAL", "nombre_sucursal", str(NOMBRE_SUCURSAL))

with open(INI_PATH, "w", encoding="utf-8") as configfile:
    config.write(configfile)

USUARIO_ACTUAL = None 
frame_carrito = None
frame_inf = None
proceso_sincronizador = None
TOTAL_CARRITO = 0
_cierre_total_en_curso = False


def _matar_sincronizador_completo():
    """Termina el subproceso del sincronizador y limpia procesos huérfanos en Windows."""
    global proceso_sincronizador
    p = proceso_sincronizador
    if p is not None:
        try:
            p.terminate()
        except Exception:
            pass
        try:
            p.wait(timeout=2)
        except Exception:
            pass
        try:
            if p.poll() is None:
                p.kill()
        except Exception:
            pass
        try:
            p.wait(timeout=2)
        except Exception:
            pass
        if sys.platform == "win32" and getattr(p, "pid", None):
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(p.pid)],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
            except Exception:
                pass
    proceso_sincronizador = None
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/f", "/im", "sincronizador.exe"],
                capture_output=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except Exception:
            pass


def _atexit_matar_sincronizador_solo():
    """atexit: solo mata el sincronizador (sin Tkinter ni os._exit)."""
    try:
        _matar_sincronizador_completo()
    except Exception:
        pass


def cerrar_aplicacion_total(*args, **kwargs):
    """
    Cierre atómico: sincronizador, ventana principal y salida forzada del intérprete.
    Acepta argumentos extra por WM_DELETE_WINDOW u otros bindings.
    """
    global _cierre_total_en_curso
    if _cierre_total_en_curso:
        try:
            os._exit(0)
        except Exception:
            sys.exit(0)
        return
    _cierre_total_en_curso = True
    _matar_sincronizador_completo()
    try:
        root = globals().get("ventana")
        if root is not None:
            try:
                root.quit()
            except Exception:
                pass
            try:
                root.destroy()
            except Exception:
                pass
    except Exception:
        pass
    try:
        os._exit(0)
    except Exception:
        sys.exit(0)


atexit.register(_atexit_matar_sincronizador_solo)


# ==========================================
# FUNCIONES AUXILIARES Y LÓGICA
# ==========================================

def iniciar_sincronizador_automatico():
    global proceso_sincronizador

    _matar_sincronizador_completo()

    # Detectamos si estamos corriendo como ejecutable (.exe) o script (.py)
    if getattr(sys, 'frozen', False):
        # Si es EXE, buscamos "sincronizador.exe" en la misma carpeta
        ruta_programa = os.path.join(os.path.dirname(sys.executable), "sincronizador.exe")
        es_exe = True
    else:
        # Si es Python, buscamos "sincronizador.py"
        ruta_programa = "sincronizador.py"
        es_exe = False

    try:
        if es_exe:
            # En modo EXE, usamos CREATE_NO_WINDOW para que no salga la pantalla negra
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            proceso_sincronizador = subprocess.Popen([ruta_programa], startupinfo=startupinfo)
        else:
            # En modo Python normal
            proceso_sincronizador = subprocess.Popen(["python", ruta_programa], shell=True)
            
        print("📡 D.INV: sincronizador iniciado en segundo plano.")
    except Exception as e:
        messagebox.showerror("Error", f"No se pudo iniciar el sincronizador: {e}")

# --- GESTIÓN DE BOLETAS PDF ---
def limpiar_boletas_antiguas():
    folder = "boletas"
    if not os.path.exists(folder):
        os.makedirs(folder)
        return

    # Calculamos la fecha límite (hace 30 días)
    limite = datetime.now().timestamp() - (30 * 24 * 60 * 60)

    print("🧹 Verificando boletas antiguas...")
    for archivo in os.listdir(folder):
        ruta_completa = os.path.join(folder, archivo)
        # Si es un archivo PDF y es más viejo que el límite
        if archivo.endswith(".pdf") and os.path.getctime(ruta_completa) < limite:
            try:
                os.remove(ruta_completa)
                print(f"🗑️ Boleta eliminada por antigüedad: {archivo}")
            except Exception as e:
                registrar_error(f"[limpiar_boletas_antiguas] Error borrando {archivo}: {e}", exc_info=True)

def generar_boleta_pdf(id_venta, fecha, items, total, metodo):
    if not os.path.exists("boletas"):
        os.makedirs("boletas")

    altura_estimada = 100 + (len(items) * 10)
    pdf = FPDF('P', 'mm', (80, altura_estimada))
    pdf.add_page()
    
    # --- CABECERA ---
    # Leemos los datos en vivo del archivo de configuración
    nom_local = config.get('GENERAL', 'nombre_sucursal', fallback="Mi Negocio")
    dir_local = config.get('GENERAL', 'direccion', fallback="")
    tel_local = config.get('GENERAL', 'telefono', fallback="")
    
    pdf.set_font("Helvetica", 'B', 12)
    pdf.cell(60, 5, txt=nom_local.upper(), ln=1, align='C')
    pdf.set_font("Helvetica", size=8)
    
    if dir_local:
        pdf.cell(60, 4, txt=dir_local, ln=1, align='C')
    if tel_local:
        pdf.cell(60, 4, txt=f"Tel: {tel_local}", ln=1, align='C')
    pdf.ln(2)
    
    # --- DATOS VENTA ---
    pdf.cell(60, 4, txt=f"Folio: {ID_CAJA}-{id_venta}", ln=1, align='L')
    pdf.cell(60, 4, txt=f"Fecha: {fecha}", ln=1, align='L')
    pdf.cell(60, 4, txt=f"Pago: {metodo}", ln=1, align='L')
    pdf.ln(2)
    pdf.cell(60, 0, txt="", border="T", ln=1) # Línea separadora
    pdf.ln(2)

    # --- PRODUCTOS ---
    pdf.set_font("Helvetica", 'B', 7)
    pdf.cell(8, 4, txt="Cant", ln=0, align='L')
    pdf.cell(32, 4, txt="Producto", ln=0, align='L')
    pdf.cell(20, 4, txt="Total", ln=1, align='R')
    pdf.set_font("Helvetica", size=7)
    
    suma_items = 0
    for item in items:
        cant = item[0]
        # ⚡ ESCUDO PDF: Borramos los emojis para que no quiebre la impresora
        nom_seguro = item[1].replace("🎁 ", "").replace("⭐ ", "")
        sub = item[2]
        suma_items += sub
        
        cant_str = f"{int(cant)}" if cant % 1 == 0 else f"{cant:.3f}"
        nom_corto = (nom_seguro[:18] + '..') if len(nom_seguro) > 18 else nom_seguro
        
        pdf.cell(8, 4, txt=cant_str, ln=0, align='L')
        pdf.cell(32, 4, txt=nom_corto, ln=0, align='L')
        pdf.cell(20, 4, txt=f"${sub:,.0f}", ln=1, align='R')

    # --- NUEVO: MOSTRAR EL AHORRO EN LA BOLETA ---
    descuento = suma_items - total
    if descuento > 0:
        pdf.set_font("Helvetica", 'B', 7)
        pdf.cell(40, 4, txt="Ahorro por Promociones", ln=0, align='R')
        pdf.cell(20, 4, txt=f"-${descuento:,.0f}", ln=1, align='R')
        pdf.set_font("Helvetica", size=7)

    pdf.ln(2)
    pdf.cell(60, 0, txt="", border="T", ln=1)
    pdf.ln(2)

    # --- TOTAL ---
    pdf.set_font("Helvetica", 'B', 12)
    pdf.cell(30, 6, txt="TOTAL", ln=0, align='R')
    pdf.cell(30, 6, txt=f"${total:,.0f}", ln=1, align='R')
    
    # --- PIE DE PÁGINA ---
    msg_boleta = config.get('GENERAL', 'mensaje_boleta', fallback="¡Gracias por su compra!")
    
    pdf.ln(4)
    pdf.set_font("Helvetica", size=7)
    pdf.cell(60, 4, txt=msg_boleta, ln=1, align='C')
    
    # --- GUARDAR ---
    nombre_archivo = f"boletas/boleta_{ID_CAJA}_{id_venta}.pdf"
    pdf.output(nombre_archivo)
    
    try:
        os.startfile(nombre_archivo)
    except:
        pass

def abrir_teclado(evento):
    try:
        os.startfile("osk.exe") 
        
        widget = evento.widget
        toplevel = widget.winfo_toplevel()
        
        if isinstance(toplevel, tk.Toplevel):
            toplevel.update_idletasks()
            y_pantalla = widget.winfo_rooty()
            pantalla_h = toplevel.winfo_screenheight()
            
            # 🚀 SENSOR MÁS SENSIBLE: Si el campo de texto NO está bien arriba, obliga a subir la ventana
            if y_pantalla > (pantalla_h * 0.25): 
                desplazamiento = y_pantalla - (pantalla_h * 0.15) 
                nuevo_y = int(toplevel.winfo_y() - desplazamiento)
                
                # Rescatamos el ancho y alto originales de la memoria que le tatuamos
                ancho = getattr(toplevel, 'ancho_fijo', toplevel.winfo_width())
                alto = getattr(toplevel, 'alto_fijo', toplevel.winfo_height())
                
                toplevel.geometry(f"{ancho}x{alto}+{toplevel.winfo_x()}+{nuevo_y}")
                
    except Exception as e:
        registrar_error(f"[abrir_teclado] No se pudo abrir el teclado: {e}", exc_info=True)

def detector_global_pistola(evento):
    widget_actual = ventana.focus_get()
    if isinstance(widget_actual, tk.Entry):
        return
    if evento.char and evento.char.isprintable():
        caja_busqueda.focus_set()
        caja_busqueda.insert(tk.END, evento.char)
        return "break"

# =========================================================
# 🧠 MOTOR RECURSIVO PARA PACKS ANIDADOS Y STOCK (NUEVO)
# =========================================================

def obtener_categorias_actualizadas():

    try:
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre_display FROM categorias ORDER BY nombre_display ASC")
            categorias = [row[0] for row in cursor.fetchall()]
        return categorias if categorias else ["General"]
    except Exception:
        return ["General"]

def hacer_combobox_inteligente(cmb, ventana_padre):
    def refrescar_lista():
        cmb['values'] = obtener_categorias_actualizadas()
        
    refrescar_lista()

    # 1. Creamos una lista flotante independiente que NO roba el foco
    frame_sug = tk.Frame(cmb.master, bg="white", bd=1, relief="solid")
    lista_sug = tk.Listbox(frame_sug, font=("Segoe UI", 12), height=4, cursor="hand2", 
                           bg="#f8f9fa", fg="#2c3e50", selectbackground="#2980b9", selectforeground="white")
    lista_sug.pack(fill=tk.BOTH, expand=True)

    def al_teclear(event):
        # Ignoramos teclas de navegación para que puedas moverte tranquilo
        if event.keysym in ['Up', 'Down', 'Left', 'Right', 'Return', 'Escape', 'Tab']: return
        
        texto = cmb.get().strip().lower()
        todas = obtener_categorias_actualizadas()
        lista_sug.delete(0, tk.END)
        
        # Si hay texto, mostramos la lista flotante
        if texto:
            filtradas = [c for c in todas if texto in c.lower()]
            if filtradas:
                # La colocamos geométricamente justo debajo de la caja de texto
                frame_sug.place(x=cmb.winfo_x(), y=cmb.winfo_y() + cmb.winfo_height(), width=cmb.winfo_width())
                frame_sug.lift()
                for f in filtradas:
                    lista_sug.insert(tk.END, f)
            else:
                frame_sug.place_forget()
        else:
            frame_sug.place_forget()

    def seleccionar_sugerencia(event=None):
        if not lista_sug.curselection(): return
        seleccion = lista_sug.get(lista_sug.curselection()[0])
        cmb.set(seleccion)
        cmb.icursor(tk.END)
        frame_sug.place_forget()
        cmb.focus_set() # Te devolvemos el teclado automáticamente

    def navegar_lista(event):
        # Si presionas la flecha "Abajo" mientras buscas, bajas a la lista sin usar el mouse
        if frame_sug.winfo_ismapped():
            lista_sug.focus_set()
            lista_sug.selection_set(0)
            return "break" # Bloquea el menú nativo molesto del Combobox

    def ocultar_al_perder_foco(event):
        # Pequeña pausa para que el clic alcance a registrarse si tocaste la lista flotante
        def verificar_foco_seguro():
            try:
                # Intentamos ver dónde está el foco
                if ventana_padre.focus_get() != lista_sug:
                    frame_sug.place_forget()
            except KeyError:
                # Si Tkinter tira el error 'popdown', simplemente ocultamos la sugerencia y no crasheamos
                frame_sug.place_forget()

        ventana_padre.after(150, verificar_foco_seguro)

    def validar_categoria(event=None):
        frame_sug.place_forget()
        texto = cmb.get().strip()
        if not texto: 
            cmb.set("General") # Forzamos a que diga General
            return True
        todas = obtener_categorias_actualizadas()
        for cat in todas:
            if cat.lower() == texto.lower():
                cmb.set(cat)
                return True 

        respuesta = messagebox.askyesno("Nueva Categoría", f"La categoría '{texto}' no existe.\n¿Deseas crearla y compartirla en la red?", parent=ventana_padre)
        if respuesta:
            try:
                with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                    cursor = conexion.cursor()
                    cursor.execute("INSERT INTO categorias (nombre_lower, nombre_display, sincronizado) VALUES (?, ?, 0)", (texto.lower(), texto))
                    conexion.commit()
            except sqlite3.IntegrityError:
                pass
            refrescar_lista()
            return True
        else:
            cmb.set("")
            return False

    def seleccionar_todo(event=None):
        # Selecciona todo el texto al hacer clic, para que la primera letra lo borre
        cmb.select_range(0, tk.END)
        cmb.icursor(tk.END)

    # --- CONECTAMOS TODOS LOS CABLES ---
    cmb.bind('<KeyRelease>', al_teclear)
    cmb.bind('<Down>', navegar_lista)
    cmb.bind('<Return>', lambda e: validar_categoria())
    cmb.bind('<FocusOut>', ocultar_al_perder_foco)
    cmb.bind('<FocusIn>', lambda e: cmb.after(10, seleccionar_todo))
    
    lista_sug.bind('<<ListboxSelect>>', seleccionar_sugerencia)
    lista_sug.bind('<Return>', seleccionar_sugerencia)

    # Dejamos la validación pegada al objeto para revisarla antes de guardar productos
    cmb.validar = validar_categoria

limpiar_boletas_antiguas()
iniciar_sincronizador_automatico()
# ==========================================
# GESTIÓN DE MENÚ Y SESIÓN
# ==========================================
menu_visible = False
def cerrar_menu_si_fuera(event):
    global menu_visible
    if menu_visible:
        # Calculamos dónde termina la zona principal y empieza el menú (70% de la pantalla)
        limite_menu = ventana.winfo_width() * 0.7
        # Si el clic fue en la parte izquierda (fuera del menú), lo cerramos
        if event.x_root < limite_menu:
            toggle_menu()

def toggle_menu(event=None):
    global menu_visible
    if menu_visible:
        frame_menu.place_forget()
        menu_visible = False
        # Apagamos el sensor de clics para no gastar memoria
        ventana.unbind("<Button-1>") 
    else:
        construir_botones_menu() 
        frame_menu.place(relx=0.7, y=80, relwidth=0.3, relheight=1)
        frame_menu.lift() 
        menu_visible = True
        
        # Le damos una fracción de segundo antes de prender el sensor para evitar que se cierre de inmediato
        ventana.after(100, lambda: ventana.bind("<Button-1>", cerrar_menu_si_fuera))

def actualizar_interfaz_usuario():
    # Actualiza el nombre y foto en el menú lateral
    if USUARIO_ACTUAL:
        lbl_nombre.config(text=USUARIO_ACTUAL['nombre'])
        lbl_rol_texto = "Administrador" if USUARIO_ACTUAL['rol'] == 'admin' else "Cajero"
        lbl_rol_display.config(text=lbl_rol_texto)

def cerrar_sesion():
    global USUARIO_ACTUAL
    respuesta = messagebox.askyesno("Cerrar Sesión", "¿Quieres cambiar de usuario?")
    if respuesta:
        USUARIO_ACTUAL = None
        toggle_menu() 
        ventana.withdraw() # Ocultar ventana principal
        mostrar_login() # Mostrar login de nuevo

def lanzar_buscar_actualizaciones():
    """GitHub Releases: compara versión; si hay .exe en Assets, descarga y lanza el instalador (Inno Setup)."""
    toggle_menu()
    import actualizador

    def worker():
        hay, tag, body, err = actualizador.consultar_solo_novedades(__version__)

        def ui():
            if err and not hay:
                messagebox.showerror("Actualizaciones", err, parent=ventana)
                return
            if not hay:
                messagebox.showinfo(
                    "Actualizaciones",
                    "Ya tienes la última versión publicada.",
                    parent=ventana,
                )
                return
            nota = body[:1500] + ("…" if len(body) > 1500 else "")
            if not messagebox.askyesno(
                "Actualización disponible",
                f"Nueva versión: {tag}\n\n{nota}\n\n"
                "Se descargará el instalador (.exe) y D.INV se cerrará enseguida para poder actualizar.\n\n"
                "¿Continuar?",
                parent=ventana,
            ):
                return

            def instalar():
                ok, msg = actualizador.flujo_actualizar_completo(__version__)

                def fin():
                    if not ok:
                        messagebox.showerror("Error", msg, parent=ventana)
                        return
                    cerrar_aplicacion_total()

                ventana.after(0, fin)

            threading.Thread(target=instalar, daemon=True).start()

        ventana.after(0, ui)

    threading.Thread(target=worker, daemon=True).start()

def construir_botones_menu():
    for widget in frame_menu_botones.winfo_children():
        widget.destroy()

    rol = USUARIO_ACTUAL['rol'] if USUARIO_ACTUAL else "cajero"
    
    # 1. Lienzo y barra con fondo oscuro moderno
    canvas = tk.Canvas(frame_menu_botones, bg="#2c3e50", highlightthickness=0)
    scrollbar = tk.Scrollbar(frame_menu_botones, orient="vertical", command=canvas.yview, width=30) 
    
    scrollable_frame = tk.Frame(canvas, bg="#2c3e50")
    id_ventana_canvas = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")

    def configurar_canvas(event): canvas.itemconfig(id_ventana_canvas, width=event.width)
    def actualizar_scrollregion(event): canvas.configure(scrollregion=canvas.bbox("all"))

    canvas.bind("<Configure>", configurar_canvas)
    scrollable_frame.bind("<Configure>", actualizar_scrollregion) 
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")

    # --- LÓGICA TÁCTIL INTELIGENTE ---
    estado_scroll = {"y_inicial": 0, "movido": False}
    def iniciar_scroll(event):
        canvas.scan_mark(event.x_root, event.y_root)
        estado_scroll["y_inicial"] = event.y_root
        estado_scroll["movido"] = False
    def arrastrar_scroll(event):
        canvas.scan_dragto(event.x_root, event.y_root, gain=1)
        if abs(event.y_root - estado_scroll["y_inicial"]) > 15:
            estado_scroll["movido"] = True

    canvas.bind("<ButtonPress-1>", iniciar_scroll)
    canvas.bind("<B1-Motion>", arrastrar_scroll)
    scrollable_frame.bind("<ButtonPress-1>", iniciar_scroll)
    scrollable_frame.bind("<B1-Motion>", arrastrar_scroll)

    # --- CONSTRUCTOR DE BOTONES ESTILIZADOS ---
    def crear_boton(texto, comando, color_bg="#34495e", color_fg="white", extra_font=("Segoe UI", 12, "bold"), es_titulo=False):
        if es_titulo:
            # Título de Sección (Fondo ultra oscuro, letra amarilla/dorada)
            btn = tk.Label(scrollable_frame, text=texto, bg="#1a252f", fg="#f1c40f", font=extra_font, anchor="w", padx=15, pady=8)
            btn.pack(fill=tk.X, pady=(15, 0)) # Margen superior para separar secciones
        else:
            # Botones interactivos (Con márgenes laterales para que parezcan tarjetas)
            btn = tk.Button(scrollable_frame, text=texto, font=extra_font, bg=color_bg, fg=color_fg, activebackground="#1abc9c", activeforeground="white", bd=0, anchor="w", padx=15, pady=8, cursor="hand2")
            btn.pack(fill=tk.X, pady=2, padx=10) 
            
            def al_soltar_dedo(event, cmd=comando):
                if not estado_scroll["movido"] and cmd:
                    cmd()
                        
            btn.bind("<ButtonRelease-1>", al_soltar_dedo)
        
        btn.bind("<ButtonPress-1>", iniciar_scroll)
        btn.bind("<B1-Motion>", arrastrar_scroll)

    # =========================================================
    # 🎯 ESTRUCTURA JERÁRQUICA DEL MENÚ
    # =========================================================

    # --- SECCIÓN 1: OPERACIONES DIARIAS (Para Todos) ---
    crear_boton("🛒 CAJA Y OPERACIONES", None, es_titulo=True)
    # Creamos un pequeño lanzador para pasarle la ventana base y el teclado
    def lanzar_lista_productos():
        toggle_menu() # Ocultamos el menú
        ver_lista_productos(ventana, abrir_teclado) # Abrimos la vista externa
    crear_boton("🔍 Consultar Precios / Lista", lanzar_lista_productos, color_bg="#2980b9")
        
    def lanzar_cierre_caja():
         toggle_menu()
         nombre = USUARIO_ACTUAL['nombre'] if USUARIO_ACTUAL else "Desconocido"
         abrir_cierre_caja(ventana, abrir_pad_numerico_simple, nombre)
    crear_boton("🔒 Realizar Cierre de Caja", lanzar_cierre_caja, color_bg="#27ae60")
    
    if rol == 'admin':
        def lanzar_gestor_fiados():
            toggle_menu()
            abrir_gestor_fiados(ventana, abrir_teclado)

        crear_boton("📖 Cuaderno de Fiados", lanzar_gestor_fiados, color_bg="#e67e22")
        
        crear_boton("❌ Anular Última Venta", cancelar_ultima_venta, color_bg="#e74c3c") # Rojo Peligro

        # --- SECCIÓN 2: INVENTARIO (Lo más usado primero) ---
        crear_boton("📦 GESTIÓN DE INVENTARIO", None, es_titulo=True)

        def lanzar_gestor_packs():
            toggle_menu()
            abrir_gestor_packs(ventana, abrir_teclado, abrir_pad_numerico_simple)

        crear_boton("📦 Ingresar Caja / Pack Mixto", lanzar_gestor_packs, color_bg="#16a085")

        def lanzar_sumar_stock():
            toggle_menu() 
            abrir_sumar_stock(ventana, abrir_teclado, abrir_pad_numerico_simple)

        crear_boton("⚡ Ingreso Rápido de Stock", lanzar_sumar_stock, color_bg="#2ecc71", color_fg="black")

        crear_boton("🛒 Lista de Compra (Alerta)", ver_lista_compra, color_bg="#3498db")

        # --- NUEVOS LANZADORES DE PRODUCTOS ---
        def lanzar_crear_producto():
            toggle_menu()
            crear_nuevo_producto(ventana, abrir_teclado, hacer_combobox_inteligente)

        def lanzar_gestor_packs_con_codigo(codigo):
            abrir_gestor_packs(ventana, abrir_teclado, abrir_pad_numerico_simple, codigo)

        def lanzar_editor_producto(codigo):
            abrir_editor_producto(ventana, abrir_teclado, hacer_combobox_inteligente, lanzar_gestor_packs_con_codigo, codigo)

        def lanzar_buscar_editar():
            toggle_menu()
            buscar_producto_para_editar(ventana, abrir_teclado, lanzar_editor_producto)

        def lanzar_categorias():
            toggle_menu()
            abrir_gestor_categorias(ventana, abrir_teclado, obtener_categorias_actualizadas)

        crear_boton("➕ Crear Nuevo Producto", lanzar_crear_producto)
        crear_boton("✏️ Modificar Producto", lanzar_buscar_editar) 
        crear_boton("🧹 Limpiar Categorías", lanzar_categorias)

        # --- SECCIÓN 3: MARKETING ---
        crear_boton("🏷️ PROMOCIONES Y OFERTAS", None, es_titulo=True)

        def lanzar_ofertas_activas():
            toggle_menu()
            ver_ofertas_activas(ventana)

        def lanzar_oferta_indiv():
            toggle_menu()
            abrir_ventana_ofertas(ventana, abrir_teclado)

        def lanzar_oferta_mixta():
            toggle_menu()
            abrir_ventana_ofertas_mixtas(ventana, abrir_teclado, hacer_combobox_inteligente)

        crear_boton("📋 Ver Ofertas Activas", lanzar_ofertas_activas, color_bg="#8e44ad")
        crear_boton("🏷️ Oferta (1 Producto)", lanzar_oferta_indiv)
        crear_boton("🛍️ Oferta (Por Categoría)", lanzar_oferta_mixta)
        # --- SECCIÓN 4: FINANZAS ---
        crear_boton("📊 REPORTES Y FINANZAS", None, es_titulo=True)
        # Reemplaza los botones de Resumen e Historial de Cierres por estos lanzadores:
        def lanzar_resumen_dia():
            toggle_menu()
            ver_resumen_dia(ventana)

        def lanzar_historial_cierres():
            toggle_menu()
            ver_historial_cierres(ventana)

        crear_boton("📈 Resumen del día (Caja)", lanzar_resumen_dia, color_bg="#2980b9")
        crear_boton("📜 Historial Completo Ventas", ver_historial_ventas) # Este asumo que no lo tocamos aún
        crear_boton("📒 Ver Historial Cierres", lanzar_historial_cierres)
        crear_boton("📄 Reporte Mensual PDF", generar_pdf_mensual)
        def lanzar_reportes():
            toggle_menu() # Aquí cerramos el menú
            abrir_ventana_reportes(ventana) # Aquí llamamos a tu diseño original

        crear_boton("📊 Historial de Ventas / Reportes", lanzar_reportes, color_bg="#9b59b6")
        
        # --- SECCIÓN 5: SISTEMA ---
        crear_boton("⚙️ CONFIGURACIÓN", None, es_titulo=True)

        def lanzar_gestor_usuarios():
            toggle_menu()
            abrir_gestor_usuarios(ventana, abrir_teclado, USUARIO_ACTUAL)

        def actualizar_nombre_header(nuevo_nombre=None):
            actualizar_nombre_header_global(nuevo_nombre)

        def reiniciar_app():
            reiniciar_app_global()

        def lanzar_configuracion():
            toggle_menu()
            # Inyectamos el Teclado, el Usuario, la Conexión a la Nube (DB_URI) y las funciones de acción global
            abrir_configuracion_local(ventana, abrir_teclado, USUARIO_ACTUAL, DB_URI, actualizar_nombre_header, reiniciar_app)

        if rol == 'admin':
            crear_boton("👥 Gestión de Usuarios", lanzar_gestor_usuarios)
            crear_boton("🏢 Datos del Local (Marca)", lanzar_configuracion)

        crear_boton("🔄 Buscar Actualizaciones", lanzar_buscar_actualizaciones, color_bg="#16a085")

    # --- SECCIÓN 6: SALIDA ---
    ttk.Separator(scrollable_frame, orient="horizontal").pack(fill=tk.X, padx=20, pady=15)
    crear_boton("🔄 Cambiar Usuario", cerrar_sesion, color_bg="#f39c12", color_fg="white") # Amarillo/Naranja
    crear_boton("CERRAR PROGRAMA", cerrar_aplicacion, color_bg="#c0392b", color_fg="white") # Rojo Oscuro

    tk.Label(scrollable_frame, text="", bg="#2c3e50", height=2).pack()

# ==========================================
# FUNCIONES DE NEGOCIO (VENTAS, PRODUCTOS, REPORTES)
# ==========================================

def cerrar_aplicacion():
    # 1. Verificamos si la tabla del carrito ya existe (es decir, si ya pasamos el login)
    if tabla is not None:
        items = tabla.get_children()
        if items:
            respuesta = messagebox.askyesno("⚠️ Cuidado", "Tienes productos en el carrito sin cobrar.\n¿Realmente quieres cerrar?")
            if not respuesta:
                return # Si dice que NO, cancelamos el cierre y el sincronizador sigue vivo
        else:
            respuesta = messagebox.askyesno("Cerrar Caja", "¿Deseas cerrar el sistema y salir?")
            if not respuesta:
                return # Si dice que NO, cancelamos el cierre
    # Si 'tabla' es None, significa que estamos en el Login. Cerramos directo sin preguntar.

    # 2. Cierre total (sincronizador + ventana + os._exit)
    cerrar_aplicacion_total()

def cancelar_ultima_venta():
    if USUARIO_ACTUAL['rol'] != 'admin':
        messagebox.showerror("Acceso Denegado", "Solo el administrador puede anular ventas.")
        return

    respuesta = messagebox.askyesno("Confirmar Anulación", "⚠️ ¿Deseas ANULAR la última venta registrada?\nEl stock será devuelto, pero la venta quedará en el historial como 'Anulada'.")
    
    if respuesta:
        try:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("SELECT id_venta, uuid, metodo_pago FROM ventas WHERE activa = 1 ORDER BY id_venta DESC LIMIT 1")
                resultado = cursor.fetchone()

                if not resultado:
                    messagebox.showwarning("Error", "No hay ventas activas recientes para anular.")
                else:
                    ultimo_id = resultado[0]
                    uuid_venta = resultado[1]
                    metodo = resultado[2]

                    # ⚡ ARREGLO COMPATIBILIDAD: Detecta cualquier tipo de pago de fiado
                    if "Pago Fiado" in metodo:
                        messagebox.showerror("Operación Denegada", "La última transacción fue un 'Abono de Fiado'.\nNo se puede anular automáticamente porque fusionó deudas anteriores.")
                    else:
                        # 1. Devolvemos el stock usando el Motor Recursivo
                        cursor.execute("SELECT codigo_producto, cantidad FROM detalle_ventas WHERE id_venta = ?", (ultimo_id,))
                        items_a_devolver = cursor.fetchall()
                        for cod, cant in items_a_devolver:
                            modificar_stock_recursivo(cursor, cod, cant) # Pasamos la cantidad en positivo para sumar

                        # 2. Marcamos como ANULADA (activa = 0) y SIN SINCRONIZAR
                        cursor.execute("UPDATE ventas SET activa = 0, sincronizado = 0 WHERE id_venta = ?", (ultimo_id,))
                        
                        # 3. LÓGICA DE FIADOS
                        if metodo == "Fiado":
                            cursor.execute("SELECT uuid_fiado FROM registro_fiados WHERE uuid_venta = ?", (uuid_venta,))
                            fiados_a_borrar = cursor.fetchall()
                            
                            for f in fiados_a_borrar:
                                uuid_f = f[0]
                                cursor.execute("INSERT OR REPLACE INTO papelera_fiados (uuid_fiado, sincronizado) VALUES (?, 0)", (uuid_f,))
                                cursor.execute("DELETE FROM registro_fiados WHERE uuid_fiado = ?", (uuid_f,))

                        conexion.commit()
                        messagebox.showinfo("Éxito", f"✅ La venta folio {ID_CAJA}-{ultimo_id} ha sido ANULADA correctamente.")
        except Exception as e:
            messagebox.showerror("Error", f"Falló la anulación: {e}")
        finally:
            toggle_menu()
            
# --------------------------------------------------------
# 📖 MÓDULO DE SELECCIÓN DE FIADO PARA LA VENTANA DE PAGO
# --------------------------------------------------------
def abrir_selector_fiado(ventana_pago, lbl_estado, btn_confirmar, var_metodo, var_cliente_uuid, radios_pago):
    ventana_sel = tk.Toplevel(ventana_pago)
    ventana_sel.title("Seleccionar Cliente")
    aplicar_comportamiento_ventana_tactil(ventana_sel, 600, 550)
    ventana_sel.configure(bg="#f1f2f6")
    
    ventana_sel.transient(ventana_pago)
    ventana_sel.attributes('-topmost', True)
    ventana_sel.grab_set()
    ventana_sel.focus_force()

    tk.Label(ventana_sel, text="📖 ¿A quién le vas a fiar?", font=("Arial", 18, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=10)

    frame_busq = tk.Frame(ventana_sel, bg="#f1f2f6")
    frame_busq.pack(fill=tk.X, padx=20, pady=5)
    tk.Label(frame_busq, text="🔍", font=("Arial", 16), bg="#f1f2f6").pack(side=tk.LEFT)
    
    txt_buscar = tk.Entry(frame_busq, font=("Arial", 16))
    txt_buscar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
    txt_buscar.bind("<Double-Button-1>", abrir_teclado)

    lista = tk.Listbox(ventana_sel, font=("Arial", 18), selectbackground="#f1c40f", selectforeground="black", height=8)
    lista.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

    def cargar_lista(event=None):
        filtro = txt_buscar.get().strip().lower()
        lista.delete(0, tk.END)
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            cursor.execute("""
                SELECT c.uuid_cliente, c.nombre, COUNT(r.uuid_fiado) as frec 
                FROM clientes_fiado c 
                LEFT JOIN registro_fiados r ON c.uuid_cliente = r.uuid_cliente 
                GROUP BY c.uuid_cliente 
                ORDER BY frec DESC, c.nombre ASC
            """)
            for fila in cursor.fetchall():
                if filtro in fila[1].lower():
                    lista.insert(tk.END, f"{fila[1]} | {fila[0]}")

    txt_buscar.bind("<KeyRelease>", cargar_lista)
    cargar_lista()

    def seleccionar():
        seleccion = lista.curselection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona un cliente primero", parent=ventana_sel)
            return
            
        texto = lista.get(seleccion[0])
        nombre, uuid_c = texto.split(" | ")
        
        var_cliente_uuid.set(uuid_c)
        var_metodo.set("Fiado")
        
        lbl_estado.config(text=f"📖 FIANDO A:\n{nombre.upper()}", fg="#d35400", font=("Arial", 16, "bold"))
        btn_confirmar.config(bg="#f1c40f", fg="black", text="✅ CONFIRMAR FIADO")
        
        # --- LA MAGIA DEL BLOQUEO ---
        # Apagamos los botones de Efectivo, Tarjeta y Transferencia
        for rb in radios_pago:
            rb.config(state=tk.DISABLED)
            
        ventana_sel.destroy()

    tk.Button(ventana_sel, text="SELECCIONAR", font=("Arial", 16, "bold"), bg="#2ecc71", fg="white", command=seleccionar).pack(fill=tk.X, padx=20, pady=15)

def generar_pdf_mensual():
    toggle_menu() 
    mes_actual = datetime.now().strftime("%Y-%m")
    nombre_mes = datetime.now().strftime("%B %Y")
    
    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        
        # 1. Total ingresos
        cursor.execute("SELECT total FROM ventas WHERE fecha LIKE ? AND activa = 1", (f"{mes_actual}%",))
        ventas_mes = cursor.fetchall()
        total_ingresos = sum(v[0] for v in ventas_mes)
        
        # 2. Estadísticas de productos y Ganancia Neta Real
        cursor.execute(f"""
            SELECT p.nombre, SUM(d.cantidad) as total_cantidad, 
                   SUM(d.subtotal - (p.precio_compra * d.cantidad)) as ganancia_neta,
                   p.precio_compra
            FROM detalle_ventas d
            JOIN ventas v ON d.id_venta = v.id_venta
            JOIN productos p ON d.codigo_producto = p.codigo
            WHERE v.fecha LIKE '{mes_actual}%' AND v.activa = 1
            GROUP BY d.codigo_producto
        """)
        stats_productos = cursor.fetchall()
        
        # 3. Radar de Inflación (Productos que subieron de precio de compra este mes)
        cursor.execute(f"""
            SELECT p.nombre, r.costo_anterior, r.costo_nuevo
            FROM registro_inflacion r
            JOIN productos p ON r.codigo_producto = p.codigo
            WHERE r.fecha LIKE '{mes_actual}%' AND r.costo_nuevo > r.costo_anterior
            GROUP BY p.codigo
        """)
        alertas_inflacion = cursor.fetchall()
    
    if not stats_productos:
        messagebox.showinfo("Aviso", "No hay ventas registradas este mes para generar el reporte.")
        return

    # Cálculos Matemáticos
    total_ganancia_neta = sum(p[2] for p in stats_productos)
    mas_vendidos = sorted(stats_productos, key=lambda x: x[1], reverse=True)
    mas_rentables = sorted(stats_productos, key=lambda x: x[2], reverse=True)

    pdf = FPDF()
    pdf.add_page()
    
    # Título Principal
    pdf.set_font("Arial", 'B', 18)
    pdf.set_text_color(44, 62, 80)
    pdf.cell(190, 10, txt=f"ESTADO DE RESULTADOS: {nombre_mes.upper()}", ln=True, align='C')
    pdf.set_font("Arial", 'I', 10)
    pdf.cell(190, 5, txt=f"Generado el: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ln=True, align='C')
    pdf.ln(10)

    # --- RESUMEN FINANCIERO ---
    pdf.set_font("Arial", 'B', 14)
    pdf.set_fill_color(52, 73, 94)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(190, 8, txt=" 1. RESUMEN FINANCIERO DEL MES", border=0, ln=True, fill=True)
    pdf.ln(3)
    
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Arial", size=12)
    pdf.cell(95, 8, txt="Total Ingresos Brutos (Ventas):", border=0)
    pdf.set_font("Arial", 'B', 14)
    pdf.set_text_color(41, 128, 185) # Azul
    pdf.cell(95, 8, txt=f"${total_ingresos:,.0f}", border=0, ln=True, align='R')
    
    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Arial", size=12)
    pdf.cell(95, 8, txt="Ganancia Neta Pura (Utilidad):", border=0)
    pdf.set_font("Arial", 'B', 14)
    pdf.set_text_color(39, 174, 96) # Verde
    pdf.cell(95, 8, txt=f"${total_ganancia_neta:,.0f}", border=0, ln=True, align='R')
    pdf.ln(10)

    # --- RANKING DE PRODUCTOS ---
    pdf.set_font("Arial", 'B', 14)
    pdf.set_fill_color(52, 73, 94)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(190, 8, txt=" 2. RENDIMIENTO DE PRODUCTOS", border=0, ln=True, fill=True)
    pdf.ln(3)

    pdf.set_text_color(0, 0, 0)
    pdf.set_font("Arial", 'B', 10)
    pdf.cell(10, 8, "#", border="B")
    pdf.cell(80, 8, "Producto Estrella (Mas Vendido)", border="B")
    pdf.cell(30, 8, "Unidades", border="B", align='C')
    pdf.cell(70, 8, "Ganancia Generada", border="B", align='R')
    pdf.ln()

    pdf.set_font("Arial", size=10)
    for i, p in enumerate(mas_vendidos[:5], 1): 
        pdf.cell(10, 8, str(i))
        pdf.cell(80, 8, str(p[0][:35])) # Corta nombres largos
        pdf.cell(30, 8, str(p[1]), align='C')
        pdf.set_text_color(39, 174, 96)
        pdf.cell(70, 8, f"${p[2]:,.0f}", align='R')
        pdf.set_text_color(0, 0, 0)
        pdf.ln()
    pdf.ln(10)

    # --- RADAR DE INFLACIÓN ---
    pdf.set_font("Arial", 'B', 14)
    pdf.set_fill_color(192, 57, 43) # Rojo Alerta
    pdf.set_text_color(255, 255, 255)
    pdf.cell(190, 8, txt=" 3. RADAR DE INFLACION (ALERTA DE COSTOS)", border=0, ln=True, fill=True)
    pdf.ln(3)
    
    pdf.set_text_color(0, 0, 0)
    if not alertas_inflacion:
        pdf.set_font("Arial", 'I', 12)
        pdf.cell(190, 10, txt="No se registraron aumentos en el costo de la mercaderia este mes.", ln=True, align='C')
    else:
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(80, 8, "Producto Afectado", border="B")
        pdf.cell(35, 8, "Costo Anterior", border="B", align='C')
        pdf.cell(35, 8, "Costo Nuevo", border="B", align='C')
        pdf.cell(40, 8, "Variacion", border="B", align='R')
        pdf.ln()
        
        pdf.set_font("Arial", size=10)
        for prod in alertas_inflacion:
            nombre_inf = prod[0][:30]
            costo_v = prod[1]
            costo_n = prod[2]
            # Evitar división por cero
            variacion_pct = ((costo_n - costo_v) / costo_v * 100) if costo_v > 0 else 100
            
            pdf.cell(80, 8, nombre_inf)
            pdf.cell(35, 8, f"${costo_v:,.0f}", align='C')
            pdf.set_text_color(192, 57, 43) # Rojo
            pdf.cell(35, 8, f"${costo_n:,.0f}", align='C')
            pdf.set_font("Arial", 'B', 10)
            pdf.cell(40, 8, f"+{variacion_pct:.1f}%", align='R')
            pdf.set_text_color(0, 0, 0)
            pdf.set_font("Arial", size=10)
            pdf.ln()
            
    # Mensaje final
    pdf.ln(15)
    pdf.set_font("Arial", 'I', 9)
    pdf.set_text_color(127, 140, 141)
    pdf.cell(190, 5, txt="Módulo Analítico - D.INV", ln=True, align='C')

    nombre_archivo = f"Estado_Resultados_{mes_actual}.pdf"
    pdf.output(nombre_archivo)
    
    try:
        os.startfile(nombre_archivo)
    except:
        pass

def ver_lista_compra():
    toggle_menu() 

    ventana_compra = tk.Toplevel(ventana)
    ventana_compra.title("🛒 Lista de Compra Inteligente")
    # 📏 Ventana más ancha para alojar los dos paneles cómodamente
    aplicar_comportamiento_ventana_tactil(ventana_compra, 1050, 600)
    ventana_compra.configure(bg="#f1f2f6")
    ventana_compra.attributes('-topmost', True)

    lbl_titulo_compra = tk.Label(ventana_compra, text="🛒 Gestión Compartida de Compras", font=("Segoe UI", 18, "bold"), bg="#f1f2f6", fg="#2c3e50")
    lbl_titulo_compra.pack(pady=(15, 5))

    frame_principal = tk.Frame(ventana_compra, bg="#f1f2f6")
    frame_principal.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)
    frame_principal.grid_rowconfigure(0, weight=1)
    frame_principal.grid_columnconfigure(0, weight=1)
    frame_principal.grid_columnconfigure(1, weight=1)

    # ========================================================
    # --- PANEL IZQUIERDO: SUGERENCIAS POR BAJO STOCK ---
    # ========================================================
    frame_izq = tk.LabelFrame(frame_principal, text=" ⚠️ Sugerencias por Bajo Stock ", font=("Segoe UI", 12, "bold"), bg="#ffffff", fg="#e67e22", bd=1, relief="solid")
    frame_izq.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    frame_izq.grid_columnconfigure(0, weight=1)
    frame_izq.grid_rowconfigure(1, weight=1)

    frame_filtro = tk.Frame(frame_izq, bg="#ffffff")
    frame_filtro.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
    
    tk.Label(frame_filtro, text="Stock menor o igual a:", font=("Segoe UI", 11, "bold"), bg="#ffffff", fg="#34495e").pack(side=tk.LEFT)
    entry_limite = RoundedInput(frame_filtro, width=60, height=30, radius=8, font=("Segoe UI", 12))
    entry_limite.pack(side=tk.LEFT, padx=5)
    entry_limite.insert(0, "10")
    entry_limite.bind("<Double-Button-1>", abrir_teclado)

    # Área central scrolleable (no empuja los botones fuera de la pantalla)
    frame_tabla_izq = tk.Frame(frame_izq, bg="#ffffff")
    frame_tabla_izq.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 5))
    frame_tabla_izq.grid_columnconfigure(0, weight=1)
    frame_tabla_izq.grid_rowconfigure(0, weight=1)

    scroll_izq = ttk.Scrollbar(frame_tabla_izq, orient="vertical")
    cols_sug = ("stock", "nombre", "codigo")
    tabla_sug = ttk.Treeview(
        frame_tabla_izq,
        columns=cols_sug,
        show="headings",
        height=10,
        yscrollcommand=scroll_izq.set,
    )
    scroll_izq.config(command=tabla_sug.yview)
    
    tabla_sug.heading("stock", text="Stock")
    tabla_sug.heading("nombre", text="Producto sugerido")
    tabla_sug.column("stock", width=80, anchor="center")
    tabla_sug.column("nombre", width=250, anchor="w")
    tabla_sug.column("codigo", width=0, stretch=tk.NO) # Oculto
    
    tabla_sug.grid(row=0, column=0, sticky="nsew")
    scroll_izq.grid(row=0, column=1, sticky="ns")
    
    tabla_sug.tag_configure("critico", foreground="#c0392b")
    tabla_sug.tag_configure("normal", foreground="#2c3e50")

    def recargar_sugerencias():
        limite = entry_limite.get()
        if not limite.isdigit(): return
        lim = int(limite)
        tabla_sug.delete(*tabla_sug.get_children())
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT codigo, nombre, stock FROM productos WHERE stock <= ? ORDER BY stock ASC", (lim,))
            for p in cursor.fetchall():
                tag = "critico" if p[2] <= 3 else "normal"
                tabla_sug.insert("", tk.END, values=(p[2], p[1], p[0]), tags=(tag,))

    RoundedButton(frame_filtro, width=80, height=30, radius=8, text="🔍 VER", color_bg="#3498db", color_active="#2980b9", font=("Segoe UI", 10, "bold"), command=recargar_sugerencias).pack(side=tk.LEFT, padx=5)

    def pasar_a_lista():
        seleccion = tabla_sug.selection()
        if not seleccion: return
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            for item in seleccion:
                valores = tabla_sug.item(item, "values")
                codigo = valores[2]
                
                # MAGIA: Insertar o actualizar en lista_compras para que suba a la nube
                cursor.execute("SELECT estado FROM lista_compras WHERE codigo_producto = ?", (codigo,))
                existe = cursor.fetchone()
                if existe:
                    if existe[0] not in ('pendiente', 'en_carrito'):
                        cursor.execute("UPDATE lista_compras SET estado = 'pendiente', sincronizado = 0 WHERE codigo_producto = ?", (codigo,))
                else:
                    cursor.execute("INSERT INTO lista_compras (codigo_producto, estado, sincronizado) VALUES (?, 'pendiente', 0)", (codigo,))
            
            conexion.commit()
        cargar_lista_compartida() # Refresca el panel derecho en vivo
        
        # Mover la selección al siguiente elemento automáticamente para agilidad
        siguiente = tabla_sug.next(seleccion[-1])
        if siguiente:
            tabla_sug.selection_set(siguiente)
            tabla_sug.focus(siguiente)

    btn_subir_lista = RoundedButton(
        frame_izq,
        width=120,
        height=40,
        radius=12,
        text="Subir",
        color_bg="#27ae60",
        color_active="#2ecc71",
        font=("Segoe UI", 11, "bold"),
        command=pasar_a_lista,
    )
    btn_subir_lista.grid(row=2, column=0, sticky="ew", padx=10, pady=(5, 10))
    
    tabla_sug.bind("<Double-Button-1>", lambda e: pasar_a_lista())
    tabla_sug.bind("<Return>", lambda e: pasar_a_lista())


    # ========================================================
    # --- PANEL DERECHO: LISTA COMPARTIDA (WEB/CELULAR) ---
    # ========================================================
    frame_der = tk.LabelFrame(frame_principal, text=" ☁️ Lista Compartida (En vivo) ", font=("Segoe UI", 12, "bold"), bg="#ffffff", fg="#2980b9", bd=1, relief="solid")
    frame_der.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
    frame_der.grid_columnconfigure(0, weight=1)
    frame_der.grid_rowconfigure(0, weight=1)

    frame_tabla_der = tk.Frame(frame_der, bg="#ffffff")
    frame_tabla_der.grid(row=0, column=0, sticky="nsew", padx=10, pady=(15, 5))
    frame_tabla_der.grid_columnconfigure(0, weight=1)
    frame_tabla_der.grid_rowconfigure(0, weight=1)

    scroll_der = ttk.Scrollbar(frame_tabla_der, orient="vertical")
    cols_lista = ("estado", "nombre", "codigo")
    tabla_lista = ttk.Treeview(
        frame_tabla_der,
        columns=cols_lista,
        show="headings",
        height=12,
        selectmode="extended",
        takefocus=1,
        yscrollcommand=scroll_der.set,
    )
    scroll_der.config(command=tabla_lista.yview)

    tabla_lista.heading("estado", text="Est.")
    tabla_lista.heading("nombre", text="Producto en la lista")
    tabla_lista.column("estado", width=60, anchor="center")
    tabla_lista.column("nombre", width=300, anchor="w")
    tabla_lista.column("codigo", width=0, stretch=tk.NO)
    
    tabla_lista.grid(row=0, column=0, sticky="nsew")
    scroll_der.grid(row=0, column=1, sticky="ns")
    
    tabla_lista.tag_configure("pendiente", foreground="#2c3e50")
    tabla_lista.tag_configure("en_carrito", foreground="#27ae60")

    def cargar_lista_compartida():
        codigos_a_resel = set()
        for iid in tabla_lista.selection():
            vals = tabla_lista.item(iid, "values")
            if vals and len(vals) >= 3:
                codigos_a_resel.add(vals[2])
        tabla_lista.delete(*tabla_lista.get_children())
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                SELECT l.codigo_producto, p.nombre, l.estado 
                FROM lista_compras l
                JOIN productos p ON l.codigo_producto = p.codigo
                WHERE l.estado IN ('pendiente', 'en_carrito')
            """)
            for row in cursor.fetchall():
                icono = "🛒" if row[2] == 'en_carrito' else "📝"
                iid = tabla_lista.insert("", tk.END, values=(icono, row[1], row[0]), tags=(row[2],))
                if codigos_a_resel and row[0] in codigos_a_resel:
                    tabla_lista.selection_add(iid)

    def quitar_de_lista():
        seleccion = tabla_lista.selection()
        if not seleccion: return
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            for item in seleccion:
                codigo = tabla_lista.item(item, "values")[2]
                # Lo marcamos removido y le avisamos al sincronizador para que lo borre de tu celular
                cursor.execute("UPDATE lista_compras SET estado = 'removido', sincronizado = 0 WHERE codigo_producto = ?", (codigo,))
            conexion.commit()
        cargar_lista_compartida()

    def generar_pdf_compra_seleccion():
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                SELECT p.stock, p.nombre, p.tipo, p.precio_compra 
                FROM lista_compras l
                JOIN productos p ON l.codigo_producto = p.codigo
                WHERE l.estado IN ('pendiente', 'en_carrito')
            """)
            items_imprimir = cursor.fetchall()

        if not items_imprimir:
            messagebox.showwarning("Vacío", "La lista compartida está vacía.", parent=ventana_compra)
            return
        
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        
        pdf.set_font("Arial", 'B', 16)
        pdf.cell(200, 10, txt="Orden de Compra Compartida", ln=True, align='C')
        pdf.ln(10)
        
        pdf.set_font("Arial", 'B', 10)
        pdf.cell(20, 10, "Stock", 1)
        pdf.cell(80, 10, "Producto", 1)
        pdf.cell(40, 10, "Categoria", 1)
        pdf.cell(30, 10, "Costo Ref.", 1)
        pdf.ln()
        
        pdf.set_font("Arial", size=10)
        for item in items_imprimir:
            c_stock = item[0]
            c_nom = item[1][:35]
            c_tipo = item[2] if item[2] else "General"
            c_costo = f"${item[3]:,.0f}" if item[3] else "$0"

            pdf.cell(20, 10, str(c_stock), 1)
            pdf.cell(80, 10, c_nom, 1)
            pdf.cell(40, 10, c_tipo, 1)
            pdf.cell(30, 10, c_costo, 1)
            pdf.ln()
            
        nombre = "Pedido_Compartido.pdf"
        pdf.output(nombre)
        try:
            os.startfile(nombre)
        except Exception as e:
            registrar_error(f"[generar_pdf_compra_seleccion] os.startfile: {e}", exc_info=True)

    frame_acciones = tk.Frame(frame_der, bg="#ffffff")
    frame_acciones.grid(row=1, column=0, sticky="ew", padx=10, pady=(5, 10))
    
    RoundedButton(frame_acciones, width=150, height=40, radius=12, text="🗑️ QUITAR", color_bg="#e74c3c", color_active="#c0392b", font=("Segoe UI", 10, "bold"), command=quitar_de_lista).pack(side=tk.LEFT, padx=5)
    RoundedButton(frame_acciones, width=180, height=40, radius=12, text="📄 IMPRIMIR PDF", color_bg="#8e44ad", color_active="#9b59b6", font=("Segoe UI", 10, "bold"), command=generar_pdf_compra_seleccion).pack(side=tk.RIGHT, padx=5)

    # Iniciar datos
    recargar_sugerencias()
    cargar_lista_compartida()

    _poll_lista_id = [None]

    def _poll_lista_compartida():
        """Refresco periódico mientras la ventana está abierta (sincronizador actualiza SQLite en segundo plano)."""
        try:
            if not ventana_compra.winfo_exists():
                return
            cargar_lista_compartida()
        except tk.TclError:
            return
        _poll_lista_id[0] = ventana_compra.after(3500, _poll_lista_compartida)

    _poll_lista_id[0] = ventana_compra.after(3500, _poll_lista_compartida)

    def refrescar_en_vivo(event):
        if event.widget == ventana_compra:
            cargar_lista_compartida()

    ventana_compra.bind("<FocusIn>", refrescar_en_vivo)

    def _cerrar_lista_compra():
        if _poll_lista_id[0] is not None:
            try:
                ventana_compra.after_cancel(_poll_lista_id[0])
            except tk.TclError:
                pass
            _poll_lista_id[0] = None
        ventana_compra.destroy()

    ventana_compra.protocol("WM_DELETE_WINDOW", _cerrar_lista_compra)

    tabla_lista.bind("<Double-Button-1>", lambda e: quitar_de_lista())
# --- FUNCIÓN ESPECIAL: CALCULAR KILOS POR DINERO ---
def pedir_monto_granel(precio_kilo, nombre_prod):
    ventana_monto = tk.Toplevel(ventana)
    ventana_monto.title(f"Venta a Granel: {nombre_prod}")
    ventana_monto.configure(bg="#f1f2f6")
    ventana_monto.attributes('-topmost', True)

    # 🧠 Consultamos al Cerebro antes de dibujar
    pantalla_w = ventana_monto.winfo_screenwidth()
    pantalla_h = ventana_monto.winfo_screenheight()
    es_tablet = (pantalla_w < 1024) or (pantalla_h < 768)

    if es_tablet:
        aplicar_comportamiento_ventana_tactil(ventana_monto, 600, 320) # 📏 Modo Acostado
    else:
        aplicar_comportamiento_ventana_tactil(ventana_monto, 300, 430) # 📏 Modo Vertical

    tk.Label(ventana_monto, text=f"Precio por Kilo: ${precio_kilo:,.0f}", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#7f8c8d").pack(pady=(10, 0))
    tk.Label(ventana_monto, text="¿Cuánto dinero ($) lleva?", font=("Segoe UI", 14, "bold"), bg="#f1f2f6", fg="#2c3e50").pack()

    frame_disp = tk.Frame(ventana_monto, bg="#f1f2f6")
    frame_disp.pack(pady=5)
    display = RoundedInput(frame_disp, width=250, height=50, radius=12, font=("Segoe UI", 22, "bold"))
    display.pack()
    display.focus()
    display.entry.config(justify="center")

    variable_retorno = {"cantidad": None} 

    def tocar_tecla(tecla):
        if tecla == "C": display.delete(0, tk.END)
        elif tecla == "⬅": display.delete(len(display.get())-1, tk.END)
        elif tecla == "." and "." in display.get(): return
        else: display.insert(tk.END, tecla)

    frame_botones = tk.Frame(ventana_monto, bg="#f1f2f6")
    frame_botones.pack(expand=True)
    
    # 🧠 ESTRUCTURA DINÁMICA
    if es_tablet:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', '0', '.', 'C']
        max_cols = 6
    else:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', 'C', '0', '.']
        max_cols = 3

    r, c = 0, 0
    for b in botones:
        color_fondo = "#e74c3c" if b == 'C' else "#34495e"
        color_activo = "#c0392b" if b == 'C' else "#2c3e50"
        ancho_btn = 85 if es_tablet else 75 # Botones más anchos en modo tablet
        
        btn = RoundedButton(frame_botones, width=ancho_btn, height=50, radius=12, text=b, font=("Segoe UI", 18, "bold"), color_bg=color_fondo, color_active=color_activo, command=lambda x=b: tocar_tecla(x))
        btn.grid(row=r, column=c, padx=4, pady=4)
        c += 1
        if c >= max_cols: 
            c, r = 0, r + 1

    def confirmar():
        entrada = display.get()
        try:
            dinero = float(entrada)
            if dinero > 0:
                kilos = dinero / precio_kilo
                variable_retorno["cantidad"] = kilos
                ventana_monto.destroy()
            else:
                messagebox.showwarning("Error", "Ingrese un monto válido", parent=ventana_monto)
        except ValueError:
             messagebox.showwarning("Error", "Ingrese un número válido", parent=ventana_monto)

    frame_acciones = tk.Frame(ventana_monto, bg="#f1f2f6")
    frame_acciones.pack(fill=tk.X, padx=15, pady=(5, 15))
    
    RoundedButton(frame_acciones, width=100, height=50, radius=12, text="⬅ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#e67e22", color_active="#d35400", command=lambda: tocar_tecla("⬅")).pack(side=tk.LEFT, padx=(0, 5))
    RoundedButton(frame_acciones, width=150, height=50, radius=12, text="✅ ACEPTAR", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=confirmar).pack(side=tk.RIGHT, padx=(5, 0))
    
    ventana_monto.bind("<Return>", lambda event: confirmar())
    ventana.wait_window(ventana_monto) 
    return variable_retorno["cantidad"]

def escanear_producto(evento):
    codigo = caja_busqueda.get()
    
    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT nombre, precio_venta, stock, es_granel, tipo FROM productos WHERE codigo = ?", (codigo,))
        producto_encontrado = cursor.fetchone()

    if producto_encontrado:
        nombre = producto_encontrado[0]
        precio = producto_encontrado[1]
        stock_db = producto_encontrado[2]
        es_prod_granel = producto_encontrado[3] 
        tipo_prod = producto_encontrado[4]

        if tipo_prod == 'Pack':
            stock_db = obtener_stock_actual(nombre)

        if stock_db <= 0:
            messagebox.showwarning("Stock Agotado", f"No queda stock suficiente de '{nombre}'.")
            caja_busqueda.delete(0, tk.END)
            return
            
        cantidad_a_agregar = 1 
        es_granel_venta = False

        if es_prod_granel == 1:
            es_granel_venta = True
            kilos_calculados = pedir_monto_granel(precio, nombre)
            
            if kilos_calculados is None: 
                caja_busqueda.delete(0, tk.END)
                return
            
            cantidad_a_agregar = kilos_calculados
            if cantidad_a_agregar > stock_db:
                 messagebox.showwarning("Stock Insuficiente", f"Solo tienes {stock_db:.3f} kg. Estás vendiendo {cantidad_a_agregar:.3f} kg.")
                 caja_busqueda.delete(0, tk.END)
                 return

        # --- AGREGAR AL CARRITO (BÚSQUEDA SEGURA POR CÓDIGO) ---
        producto_ya_existe = False 
        filas = tabla.get_children() 
        
        for fila in filas:
            codigo_en_fila = tabla.item(fila, "tags")[0] # ⚡ BUSCAMOS POR CÓDIGO, NO POR NOMBRE
            if codigo_en_fila == codigo:
                producto_ya_existe = True
                
                valores = tabla.item(fila, "values")
                cantidad_actual_carrito = float(valores[3]) 
                nombre_limpio = valores[4].replace("🎁 ", "").replace("⭐ ", "") # Limpiamos emojis
                
                if cantidad_actual_carrito + cantidad_a_agregar > stock_db:
                    messagebox.showwarning("Stock Insuficiente", f"Límite alcanzado ({stock_db} un/kg).")
                else:
                    nueva_cantidad = cantidad_actual_carrito + cantidad_a_agregar
                    nuevo_subtotal = calcular_subtotal_con_oferta(codigo, nueva_cantidad, precio)
                    
                    fmt_cant = f"{nueva_cantidad:.3f}" if es_granel_venta else f"{int(nueva_cantidad)}"
                    tabla.item(fila, values=("❌", " (-)", " (+)", fmt_cant, nombre_limpio, f"${precio:,.0f}", f"${nuevo_subtotal:,.0f}"), tags=(codigo,))
                break 
        
        if not producto_ya_existe:
            subtotal = calcular_subtotal_con_oferta(codigo, cantidad_a_agregar, precio)
            fmt_cant = f"{cantidad_a_agregar:.3f}" if es_granel_venta else f"{int(cantidad_a_agregar)}"
            tabla.insert("", tk.END, values=("❌", " (-)", " (+)", fmt_cant, nombre, f"${precio:,.0f}", f"${subtotal:,.0f}"), tags=(codigo,))

        actualizar_total()
    else:
        respuesta = messagebox.askyesno("Producto no encontrado", f"El código '{codigo}' no existe.\n¿Quieres crearlo ahora?")
        if respuesta:
            crear_nuevo_producto()

    caja_busqueda.delete(0, tk.END)
    try:
        frame_sugerencias.place_forget()
    except Exception as e:
        registrar_error(f"[escanear_producto] place_forget sugerencias: {e}", exc_info=True)

def actualizar_total():
    global TOTAL_CARRITO
    filas = tabla.get_children()
    
    if not filas:
        TOTAL_CARRITO = 0
        lbl_total.config(text="TOTAL: $0", fg="#27ae60")
        return

    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        
        cursor.execute("SELECT tipo_producto, cantidad_requerida, precio_oferta FROM ofertas_mixtas")
        ofertas_mixtas = {m[0]: {"cant": m[1], "precio": m[2]} for m in cursor.fetchall()}
        
        carrito_por_clase = {}
        subtotal_puro = 0 
        
        for fila in filas:
            valores = tabla.item(fila, "values")
            cant = float(valores[3])
            nombre_limpio = valores[4].replace("🎁 ", "").replace("⭐ ", "") 
            precio_unit = float(valores[5].replace("$", "").replace(",", ""))
            codigo_prod = tabla.item(fila, "tags")[0]

            subtotal_puro += cant * precio_unit
            
            # ⚡ ARREGLO: Rescatamos si es Granel desde la BD
            cursor.execute("SELECT tipo, es_granel FROM productos WHERE codigo = ?", (codigo_prod,))
            res = cursor.fetchone()
            tipo = res[0] if (res and res[0]) else "General"
            es_granel_flag = res[1] if (res and len(res) > 1 and res[1] is not None) else 0
            
            if tipo not in carrito_por_clase:
                carrito_por_clase[tipo] = []
            
            carrito_por_clase[tipo].append({
                "nombre": nombre_limpio, 
                "cant": cant, 
                "precio_unit": precio_unit, 
                "codigo": codigo_prod,
                "fila": fila,
                "valores": valores,
                "es_granel": es_granel_flag # Lo guardamos en la memoria temporal
            })
        
    gran_total_con_descuentos = 0
    
    for tipo, items in carrito_por_clase.items():
        if tipo in ofertas_mixtas:
            # ⚡ ESCUDO: Separamos los productos pesados de los productos por unidad
            items_enteros = [i for i in items if i["es_granel"] == 0]
            items_granel = [i for i in items if i["es_granel"] == 1]
            
            promo = ofertas_mixtas[tipo]
            cant_req = promo["cant"]
            precio_promo = promo["precio"]
            
            # La matemática mixta ahora solo usa productos que no se pueden fraccionar
            cant_total_clase = sum([i["cant"] for i in items_enteros])
            
            cant_req_f = float(cant_req) if cant_req is not None else 0.0
            if cant_req_f > 0 and cant_total_clase >= cant_req_f:
                paquetes = math.floor(cant_total_clase / cant_req_f + 1e-12)
                sueltos = cant_total_clase - paquetes * cant_req_f
                total_clase = paquetes * precio_promo
                
                if sueltos > 0:
                    unidades = []
                    for i in items_enteros:
                        n_unid = max(0, int(math.floor(float(i["cant"]) + 1e-12)))
                        for _ in range(n_unid):
                            unidades.append(i["precio_unit"])
                    unidades.sort(reverse=True) 
                    sueltos_int = max(0, int(math.floor(sueltos + 1e-12)))
                    if len(unidades) >= sueltos_int and sueltos_int > 0:
                        precios_sueltos = unidades[-sueltos_int:]
                        total_clase += sum(precios_sueltos)
                    else:
                        total_clase += sueltos * items_enteros[0]["precio_unit"]
                        
                gran_total_con_descuentos += total_clase

                for i in items_enteros:
                    val = i["valores"]
                    nombre_visual = f"🎁 {i['nombre']}"
                    tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], nombre_visual, val[5], val[6]), tags=(i["codigo"],))
            else:
                for i in items_enteros:
                    sub_indiv = calcular_subtotal_con_oferta(i["codigo"], i["cant"], i["precio_unit"])
                    gran_total_con_descuentos += sub_indiv
                    val = i["valores"]
                    if sub_indiv < (i["cant"] * i["precio_unit"]):
                        nombre_visual = f"⭐ {i['nombre']}"
                        tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], nombre_visual, val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))
                    else:
                        tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], i["nombre"], val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))

            # ⚡ PROCESAMOS EL GRANEL (Lo cobra exacto, respetando sus propias ofertas si tiene)
            for i in items_granel:
                sub_indiv = calcular_subtotal_con_oferta(i["codigo"], i["cant"], i["precio_unit"])
                gran_total_con_descuentos += sub_indiv
                val = i["valores"]
                if sub_indiv < (i["cant"] * i["precio_unit"]):
                    nombre_visual = f"⭐ {i['nombre']}"
                    tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], nombre_visual, val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))
                else:
                    tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], i["nombre"], val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))
                    
        else:
            for i in items:
                sub_indiv = calcular_subtotal_con_oferta(i["codigo"], i["cant"], i["precio_unit"])
                gran_total_con_descuentos += sub_indiv
                val = i["valores"]
                if sub_indiv < (i["cant"] * i["precio_unit"]):
                    nombre_visual = f"⭐ {i['nombre']}"
                    tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], nombre_visual, val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))
                else:
                    tabla.item(i["fila"], values=(val[0], val[1], val[2], val[3], i["nombre"], val[5], f"${sub_indiv:,.0f}"), tags=(i["codigo"],))
                
    TOTAL_CARRITO = gran_total_con_descuentos
    ahorro = subtotal_puro - gran_total_con_descuentos
    
    if ahorro > 0:
        lbl_total.config(text=f"TOTAL: ${gran_total_con_descuentos:,.0f}   (Ahorro: ${ahorro:,.0f})", fg="#e67e22")
    else:
        lbl_total.config(text=f"TOTAL: ${gran_total_con_descuentos:,.0f}", fg="#27ae60")

def cancelar_venta():
    filas = tabla.get_children()
    if not filas: return 
    for fila in filas:
        tabla.delete(fila)
    actualizar_total()
    caja_busqueda.focus_set() 

def abrir_ventana_cobro():
    filas = tabla.get_children()
    if not filas:
        messagebox.showwarning("Alerta", "El carrito está vacío")
        return

    global TOTAL_CARRITO
    total_venta = TOTAL_CARRITO
    folio_visual = obtener_siguiente_folio(ID_CAJA)
    
    ventana_pago = tk.Toplevel(ventana)
    ventana_pago.title("Procesar Pago")
    aplicar_comportamiento_ventana_tactil(ventana_pago, 500, 550) 
    ventana_pago.attributes('-topmost', True) 
    ventana_pago.configure(bg="white")

    tk.Label(ventana_pago, text=f"Boleta N° {folio_visual}", font=("Arial", 14), bg="white", fg="gray").pack(pady=10)
    tk.Label(ventana_pago, text=f"Total a Pagar", font=("Arial", 16), bg="white").pack()
    tk.Label(ventana_pago, text=f"${total_venta:,.0f}", font=("Arial", 40, "bold"), bg="white", fg="#2c3e50").pack(pady=5)

    lbl_estado = tk.Label(ventana_pago, text="", font=("Arial", 14, "bold"), bg="white")
    lbl_estado.pack(pady=2)
    
    metodo_seleccionado = tk.StringVar(value="Efectivo")
    var_cliente_uuid = tk.StringVar(value="") 

    frame_opciones = tk.Frame(ventana_pago, bg="white")
    frame_opciones.pack(pady=5, fill=tk.X, padx=50)
    estilo_radio = {"font": ("Arial", 18), "bg": "white", "activebackground": "white", "cursor": "hand2"}

    rb_efectivo = tk.Radiobutton(frame_opciones, text="💵 Efectivo", variable=metodo_seleccionado, value="Efectivo", **estilo_radio)
    rb_efectivo.pack(anchor="w", pady=5)
    rb_tarjeta = tk.Radiobutton(frame_opciones, text="💳 Tarjeta", variable=metodo_seleccionado, value="Tarjeta", **estilo_radio)
    rb_tarjeta.pack(anchor="w", pady=5)
    rb_transf = tk.Radiobutton(frame_opciones, text="📱 Transferencia", variable=metodo_seleccionado, value="Transferencia", **estilo_radio)
    rb_transf.pack(anchor="w", pady=5)

    radios_pago = (rb_efectivo, rb_tarjeta, rb_transf)

    frame_btns = tk.Frame(ventana_pago, bg="white")
    frame_btns.pack(side=tk.BOTTOM, fill=tk.X, pady=20, padx=20)
    
    btn_cancelar = tk.Button(frame_btns, text="CANCELAR", font=("Arial", 14), bg="#e74c3c", fg="white", command=ventana_pago.destroy)
    btn_cancelar.pack(side=tk.LEFT, ipadx=20, ipady=10)
    
    btn_confirmar = tk.Button(frame_btns, text="✅ CONFIRMAR", font=("Arial", 14, "bold"), bg="#2ecc71", fg="white")
    btn_confirmar.pack(side=tk.RIGHT, ipadx=20, ipady=10)

    btn_fiar = tk.Button(ventana_pago, text="📖 FIAR A CLIENTE", font=("Arial", 14, "bold"), bg="#3498db", fg="white", 
                         command=lambda: abrir_selector_fiado(ventana_pago, lbl_estado, btn_confirmar, metodo_seleccionado, var_cliente_uuid, radios_pago))
    btn_fiar.pack(pady=10)

    def finalizar_venta():
        # --- NUEVO: Bloqueamos el botón inmediatamente para evitar doble clic ---
        btn_confirmar.config(state=tk.DISABLED, text="⏳ PROCESANDO...")
        ventana_pago.update()
        
        metodo = metodo_seleccionado.get()
        cliente_uuid = var_cliente_uuid.get()
        fecha_actual = datetime.now().strftime("%Y-%m-%d %H:%M:%S") 
        
        if metodo == "Fiado" and not cliente_uuid:
            messagebox.showerror("Error", "⚠️ Debes seleccionar un cliente para poder fiar la venta.", parent=ventana_pago)
            btn_confirmar.config(state=tk.NORMAL, text="✅ CONFIRMAR") # Restauramos el botón si hay error
            return

        for fila_pre in filas:
            valores_pre = tabla.item(fila_pre, "values")
            cant_pre = float(valores_pre[3])
            codigo_pre = tabla.item(fila_pre, "tags")[0]
            ok_pack, msg_pack = validar_stock_pack_para_venta(codigo_pre, cant_pre)
            if not ok_pack:
                messagebox.showerror("Stock de pack", msg_pack, parent=ventana_pago)
                btn_confirmar.config(state=tk.NORMAL, text="✅ CONFIRMAR")
                return

        folio_uuid = str(uuid.uuid4())
        productos_bajos_stock = []

        try:
            with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
                cursor = conexion.cursor()
                cursor.execute("""
                    INSERT INTO ventas (fecha, total, metodo_pago, sincronizado, activa, uuid) 
                    VALUES (?, ?, ?, 0, 1, ?)
                """, (fecha_actual, total_venta, metodo, folio_uuid))
                
                id_venta_generado = cursor.lastrowid

                if metodo == "Fiado":
                    uuid_fiado = str(uuid.uuid4())
                    cursor.execute("""
                        INSERT INTO registro_fiados (uuid_fiado, uuid_cliente, monto, fecha, uuid_venta, descripcion, sincronizado)
                        VALUES (?, ?, ?, ?, ?, ?, 0)
                    """, (uuid_fiado, cliente_uuid, total_venta, fecha_actual, folio_uuid, "Fiado en caja"))

                for fila in filas:
                    valores = tabla.item(fila, "values")
                    cantidad = float(valores[3])
                    nombre_prod = valores[4] 
                    precio_hist = float(valores[5].replace("$", "").replace(",", ""))
                    subtotal_prod = float(valores[6].replace("$", "").replace(",", ""))

                    # ⚡ EL CAMBIO MÁGICO: Adiós a la búsqueda SQL, hola al Tag instantáneo
                    codigo_prod = tabla.item(fila, "tags")[0]

                    cursor.execute("INSERT INTO detalle_ventas (id_venta, codigo_producto, cantidad, precio_historico, subtotal) VALUES (?, ?, ?, ?, ?)", 
                                   (id_venta_generado, codigo_prod, cantidad, precio_hist, subtotal_prod))
                    
                    # Descontar stock
                    alertas = modificar_stock_recursivo(cursor, codigo_prod, -cantidad)
                    productos_bajos_stock.extend(alertas)

                conexion.commit() 
            
            # Recolectar items para el PDF
            items_para_pdf = []
            for fila in filas:
                val = tabla.item(fila, "values")
                c_clean = float(val[3])
                n_clean = val[4]
                s_clean = float(val[6].replace("$", "").replace(",", ""))
                items_para_pdf.append((c_clean, n_clean, s_clean))
            
            # --- NUEVO ORDEN DE ACCIONES (SÚPER RÁPIDO) ---
            # 1. Cerramos la ventana de cobro AL INSTANTE
            ventana_pago.destroy() 
            
            # 2. Limpiamos la caja registradora para el siguiente cliente
            cancelar_venta() 
            caja_busqueda.focus_set() 
            
            # 3. Avisamos si hay bajo stock
            if productos_bajos_stock:
                lista_msg = "\n".join(set(productos_bajos_stock))
                messagebox.showwarning("⚠️ Alerta de Stock Bajo", f"Atención, los siguientes productos tienen poco stock:\n\n{lista_msg}")

            # 4. Generamos el PDF al final, para que no congele la ventana
            #generar_boleta_pdf(id_venta_generado, fecha_actual, items_para_pdf, total_venta, metodo)

        except Exception as e:
            registrar_error(f"[finalizar_venta] Error al procesar venta: {e}", exc_info=True)
            # Si ocurre un error grave, mostramos la alerta en pantalla
            try:
                messagebox.showerror("Error al procesar", f"Ocurrió un error en la base de datos:\n{e}", parent=ventana_pago)
                btn_confirmar.config(state=tk.NORMAL, text="✅ CONFIRMAR")
            except Exception as ex:
                registrar_error(f"[finalizar_venta] messagebox/botón tras error: {ex}", exc_info=True)

    btn_confirmar.config(command=finalizar_venta)

def seleccionar_sugerencia(evento):
    seleccion = lista_sugerencias.curselection()
    if not seleccion: return 
    texto_seleccionado = lista_sugerencias.get(seleccion[0])
    codigo = texto_seleccionado.split("]")[0].replace("[", "")
    
    caja_busqueda.delete(0, tk.END)
    caja_busqueda.insert(0, codigo)
    escanear_producto(None) 
    
    frame_sugerencias.place_forget() # Ocultamos el contenedor principal
    caja_busqueda.focus_set()

def buscar_sugerencias(evento):
    # Ignoramos teclas de flechas para que no recargue la base de datos al navegar
    if evento.keysym in ['Up', 'Down', 'Left', 'Right', 'Return']:
        return

    texto = caja_busqueda.get().strip().replace("'", "") # ⚡ Escudo Anti-Comillas
    lista_sugerencias.delete(0, tk.END) 
    
    # Ahora activa la inteligencia desde los 2 caracteres
    if len(texto) >= 2:
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            
            # LÓGICA DE JERARQUÍA ESTRICTA
            consulta = f"""
                SELECT codigo, nombre FROM productos 
                WHERE codigo LIKE '%{texto}%' OR nombre LIKE '%{texto}%'
                ORDER BY 
                    CASE 
                        WHEN codigo = '{texto}' OR nombre = '{texto}' THEN 1
                        WHEN codigo LIKE '{texto}%' OR nombre LIKE '{texto}%' THEN 2
                        ELSE 3
                    END,
                    nombre ASC
                LIMIT 40
            """
            cursor.execute(consulta)
            resultados = cursor.fetchall()

        if resultados:
            x_caja = caja_busqueda.winfo_x()
            y_caja = header.winfo_height()
            ancho = caja_busqueda.winfo_width()
            
            # Mostramos el marco completo (con su scrollbar)
            frame_sugerencias.place(x=x_caja, y=y_caja, width=ancho) 
            frame_sugerencias.lift()
            
            for prod in resultados:
                lista_sugerencias.insert(tk.END, f"[{prod[0]}] {prod[1]}")
        else:
            frame_sugerencias.place_forget()
    else:
        frame_sugerencias.place_forget()

def abrir_teclado_numerico(fila_id, cantidad_actual, precio, nombre, codigo_prod, es_granel):
    stock_real = obtener_stock_actual(nombre)

    numpad = tk.Toplevel(ventana)
    numpad.title("Cantidad")
    numpad.configure(bg="#f1f2f6")
    numpad.attributes('-topmost', True)
    
    pantalla_w = numpad.winfo_screenwidth()
    pantalla_h = numpad.winfo_screenheight()
    es_tablet = (pantalla_w < 1024) or (pantalla_h < 768)

    if es_tablet:
        aplicar_comportamiento_ventana_tactil(numpad, 600, 300) # 📏 Modo Acostado
    else:
        aplicar_comportamiento_ventana_tactil(numpad, 300, 430) # 📏 Modo Vertical
    
    txt_unidad = "Kilos (Ej: 1.5)" if es_granel else "Unidades"
    tk.Label(numpad, text=f"Ingrese cantidad en {txt_unidad}:", font=("Segoe UI", 11, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(10, 5))

    frame_disp = tk.Frame(numpad, bg="#f1f2f6")
    frame_disp.pack(pady=5)
    display = RoundedInput(frame_disp, width=250, height=50, radius=12, font=("Segoe UI", 22, "bold"))
    display.pack()
    display.insert(0, f"{cantidad_actual:.3f}" if es_granel else str(int(cantidad_actual))) 
    display.entry.select_range(0, tk.END) 
    display.focus() 
    display.entry.config(justify="center")

    def tocar_tecla(tecla):
        if tecla == "C": display.delete(0, tk.END)
        elif tecla == "⬅": display.delete(len(display.get())-1, tk.END)
        elif tecla == "." and "." in display.get(): return 
        else: display.insert(tk.END, tecla)

    frame_botones = tk.Frame(numpad, bg="#f1f2f6")
    frame_botones.pack(expand=True)
    
    # 🧠 ESTRUCTURA DINÁMICA
    if es_tablet:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', '0', '.', 'C']
        max_cols = 6
    else:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', 'C', '0', '.']
        max_cols = 3

    r, c = 0, 0
    for b in botones:
        color_fondo = "#e74c3c" if b == 'C' else "#34495e"
        color_activo = "#c0392b" if b == 'C' else "#2c3e50"
        ancho_btn = 85 if es_tablet else 75
        
        btn = RoundedButton(frame_botones, width=ancho_btn, height=50, radius=12, text=b, font=("Segoe UI", 18, "bold"), color_bg=color_fondo, color_active=color_activo, command=lambda x=b: tocar_tecla(x))
        btn.grid(row=r, column=c, padx=4, pady=4)
        c += 1
        if c >= max_cols: 
            c, r = 0, r + 1

    def confirmar():
        nueva = display.get()
        try:
            cant = float(nueva)
            if cant <= 0: return
            
            if not es_granel and not float(nueva).is_integer():
                messagebox.showwarning("Error", "Este producto no se puede vender en fracciones.", parent=numpad)
                return
            
            if not es_granel: cant = int(cant)
            
            if cant > stock_real:
                messagebox.showwarning("Stock Insuficiente", f"Solo tienes {stock_real} en inventario.", parent=numpad)
                return 
            
            nuevo_subtotal = calcular_subtotal_con_oferta(codigo_prod, cant, precio)
            fmt_cant = f"{cant:.3f}" if es_granel else f"{int(cant)}"
            
            tabla.item(fila_id, values=("❌", " (-)", " (+)", fmt_cant, nombre, f"${precio:,.0f}", f"${nuevo_subtotal:,.0f}"), tags=(codigo_prod,))
            actualizar_total()
            
            numpad.destroy()
            caja_busqueda.focus_set()
        except ValueError:
            messagebox.showerror("Error", "Ingrese un número válido.", parent=numpad)

    frame_acciones = tk.Frame(numpad, bg="#f1f2f6")
    frame_acciones.pack(fill=tk.X, padx=15, pady=(5, 15))
    
    RoundedButton(frame_acciones, width=100, height=50, radius=12, text="⬅ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#e67e22", color_active="#d35400", command=lambda: tocar_tecla("⬅")).pack(side=tk.LEFT, padx=(0, 5))
    RoundedButton(frame_acciones, width=150, height=50, radius=12, text="✅ ACEPTAR", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=confirmar).pack(side=tk.RIGHT, padx=(5, 0))

    numpad.bind("<Return>", lambda event: confirmar())

def abrir_pad_numerico_simple(event):
    caja_texto = event.widget
    numpad = tk.Toplevel(ventana)
    numpad.title("Teclado Numérico")
    numpad.configure(bg="#f1f2f6")
    numpad.attributes('-topmost', True)
    numpad.transient(ventana)
    numpad.grab_set()
    numpad.focus_force()
    
    pantalla_w = numpad.winfo_screenwidth()
    pantalla_h = numpad.winfo_screenheight()
    es_tablet = (pantalla_w < 1024) or (pantalla_h < 768)

    if es_tablet:
        aplicar_comportamiento_ventana_tactil(numpad, 600, 280) # 📏 Modo Acostado
    else:
        aplicar_comportamiento_ventana_tactil(numpad, 300, 410) # 📏 Modo Vertical
    
    tk.Label(numpad, text="🔢 Ingresar Valor", font=("Segoe UI", 14, "bold"), bg="#f1f2f6", fg="#2c3e50").pack(pady=(10, 5))
    
    frame_disp = tk.Frame(numpad, bg="#f1f2f6")
    frame_disp.pack(pady=5)
    display = RoundedInput(frame_disp, width=250, height=50, radius=12, font=("Segoe UI", 22, "bold"))
    display.pack()
    display.insert(0, caja_texto.get()) 
    display.entry.select_range(0, tk.END) 
    display.focus() 
    display.entry.config(justify="center")

    def tocar_tecla(tecla):
        if tecla == "C": display.delete(0, tk.END)
        elif tecla == "⬅": display.delete(len(display.get())-1, tk.END)
        elif tecla == "." and "." in display.get(): return
        else: display.insert(tk.END, tecla)

    frame_botones = tk.Frame(numpad, bg="#f1f2f6")
    frame_botones.pack(expand=True)
    
    # 🧠 ESTRUCTURA DINÁMICA
    if es_tablet:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', '0', '.', 'C']
        max_cols = 6
    else:
        botones = ['7', '8', '9', '4', '5', '6', '1', '2', '3', 'C', '0', '.']
        max_cols = 3

    r, c = 0, 0
    for b in botones:
        color_fondo = "#e74c3c" if b == 'C' else "#34495e"
        color_activo = "#c0392b" if b == 'C' else "#2c3e50"
        ancho_btn = 85 if es_tablet else 75
        
        btn = RoundedButton(frame_botones, width=ancho_btn, height=50, radius=12, text=b, font=("Segoe UI", 18, "bold"), color_bg=color_fondo, color_active=color_activo, command=lambda x=b: tocar_tecla(x))
        btn.grid(row=r, column=c, padx=4, pady=4)
        c += 1
        if c >= max_cols: 
            c, r = 0, r + 1

    def confirmar():
        nueva = display.get()
        caja_texto.config(state="normal")
        caja_texto.delete(0, tk.END)
        caja_texto.insert(0, nueva)
        numpad.destroy()

    frame_acciones = tk.Frame(numpad, bg="#f1f2f6")
    frame_acciones.pack(fill=tk.X, padx=15, pady=(5, 15))
    
    RoundedButton(frame_acciones, width=100, height=50, radius=12, text="⬅ BORRAR", font=("Segoe UI", 10, "bold"), color_bg="#e67e22", color_active="#d35400", command=lambda: tocar_tecla("⬅")).pack(side=tk.LEFT, padx=(0, 5))
    RoundedButton(frame_acciones, width=150, height=50, radius=12, text="✅ ACEPTAR", font=("Segoe UI", 12, "bold"), color_bg="#2ecc71", color_active="#27ae60", command=confirmar).pack(side=tk.RIGHT, padx=(5, 0))

    numpad.bind("<Return>", lambda event: confirmar())

def manejar_clic_carrito(evento):
    col = tabla.identify_column(evento.x) 
    fila = tabla.identify_row(evento.y)       
    if not fila: 
        caja_busqueda.focus_set()
        return 

    valores = tabla.item(fila, "values")
    # ⚡ LIMPIAMOS EL NOMBRE ANTES DE TRABAJAR CON ÉL
    nombre_limpio = valores[4].replace("🎁 ", "").replace("⭐ ", "")
    cant = float(valores[3])
    precio = float(valores[5].replace("$", "").replace(",", ""))
    codigo_prod = tabla.item(fila, "tags")[0]

    with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT es_granel FROM productos WHERE codigo = ?", (codigo_prod,))
        res = cursor.fetchone()
    
    es_granel_prod = res[0] if res else 0

    if col == "#1": # X (Eliminar)
        tabla.delete(fila)
        actualizar_total()
    elif col == "#2": # - (Restar)
        resta = 0.5 if es_granel_prod else 1
        if cant > resta:
            nueva_cant = cant - resta
            nuevo_subtotal = calcular_subtotal_con_oferta(codigo_prod, nueva_cant, precio)
            fmt_cant = f"{nueva_cant:.3f}" if es_granel_prod else f"{int(nueva_cant)}"
            tabla.item(fila, values=("❌", " (-)", " (+)", fmt_cant, nombre_limpio, f"${precio:,.0f}", f"${nuevo_subtotal:,.0f}"), tags=(codigo_prod,))
            actualizar_total()
        else:
            tabla.delete(fila)
            actualizar_total()
    elif col == "#3": # + (Sumar)
        stock_real = obtener_stock_actual(nombre_limpio) 
        suma = 0.5 if es_granel_prod else 1
        if cant + suma > stock_real:
            messagebox.showwarning("Stock Insuficiente", f"Límite alcanzado ({stock_real}).")
        else:
            nueva_cant = cant + suma
            nuevo_subtotal = calcular_subtotal_con_oferta(codigo_prod, nueva_cant, precio)
            fmt_cant = f"{nueva_cant:.3f}" if es_granel_prod else f"{int(nueva_cant)}"
            tabla.item(fila, values=("❌", " (-)", " (+)", fmt_cant, nombre_limpio, f"${precio:,.0f}", f"${nuevo_subtotal:,.0f}"), tags=(codigo_prod,))
            actualizar_total()
    elif col == "#4": # Num (Abrir Teclado)
        abrir_teclado_numerico(fila, cant, precio, nombre_limpio, codigo_prod, es_granel_prod) 
    
    caja_busqueda.focus_set()

def ver_historial_ventas():
    toggle_menu() 
    ventana_hist = tk.Toplevel(ventana)
    ventana_hist.title("Historial de Ventas")
    
    # 🧠 EL CEREBRO DETECTA EL ANCHO MÁXIMO
    pantalla_w = ventana_hist.winfo_screenwidth()
    ancho_seguro = 1000 if pantalla_w > 1000 else (pantalla_w - 40)
    
    aplicar_comportamiento_ventana_tactil(ventana_hist, ancho_seguro, 650)
    ventana_hist.configure(bg="#ecf0f1")
    
    # ESTO EVITA QUE SE PIERDA ATRÁS
    ventana_hist.transient(ventana)
    ventana_hist.grab_set()
    ventana_hist.focus_force()

    # ... (El resto de tu código de historial queda exactamente igual) ...

    frame_izq = tk.Frame(ventana_hist, bg="white")
    frame_izq.place(relx=0, rely=0, relwidth=0.55, relheight=1) # Le damos más espacio a las boletas (55%)
    
    tk.Label(frame_izq, text="📋 Listado de Boletas", font=("Arial", 16, "bold"), bg="white", fg="#2c3e50").pack(pady=10)

    # Frame contenedor para los scrolls
    f_tabla_v = tk.Frame(frame_izq)
    f_tabla_v.pack(expand=True, fill=tk.BOTH, padx=10, pady=10)
    
    scroll_v_y = ttk.Scrollbar(f_tabla_v, orient="vertical")
    scroll_v_x = ttk.Scrollbar(f_tabla_v, orient="horizontal")

    cols_v = ("folio", "fecha", "total", "metodo")
    tabla_ventas = ttk.Treeview(f_tabla_v, columns=cols_v, show="headings", yscrollcommand=scroll_v_y.set, xscrollcommand=scroll_v_x.set)
    scroll_v_y.config(command=tabla_ventas.yview)
    scroll_v_x.config(command=tabla_ventas.xview)

    tabla_ventas.heading("folio", text="Folio")
    tabla_ventas.heading("fecha", text="Fecha Completa")
    tabla_ventas.heading("total", text="Total")
    tabla_ventas.heading("metodo", text="Pago")
    
    # ANCHOS ARREGLADOS
    tabla_ventas.column("folio", width=80, anchor="center")
    tabla_ventas.column("fecha", width=200, anchor="center") # Más ancha para que quepa la hora
    tabla_ventas.column("total", width=100, anchor="e")
    tabla_ventas.column("metodo", width=120, anchor="center")
    
    scroll_v_y.pack(side=tk.RIGHT, fill=tk.Y)
    scroll_v_x.pack(side=tk.BOTTOM, fill=tk.X)
    tabla_ventas.pack(side=tk.LEFT, expand=True, fill=tk.BOTH)

    frame_der = tk.Frame(ventana_hist, bg="#ecf0f1")
    frame_der.place(relx=0.55, rely=0, relwidth=0.45, relheight=1)

    tk.Label(frame_der, text="🛒 Detalle de Productos", font=("Arial", 16, "bold"), bg="#ecf0f1", fg="#2c3e50").pack(pady=10)

    f_tabla_d = tk.Frame(frame_der)
    f_tabla_d.pack(expand=True, fill=tk.BOTH, padx=10, pady=10)
    
    scroll_d_y = ttk.Scrollbar(f_tabla_d, orient="vertical")
    cols_d = ("cant", "producto", "subtotal")
    tabla_detalle = ttk.Treeview(f_tabla_d, columns=cols_d, show="headings", yscrollcommand=scroll_d_y.set)
    scroll_d_y.config(command=tabla_detalle.yview)

    tabla_detalle.heading("cant", text="Cant.")
    tabla_detalle.heading("producto", text="Producto")
    tabla_detalle.heading("subtotal", text="Subtotal")
    
    tabla_detalle.column("cant", width=50, anchor="center")
    tabla_detalle.column("producto", width=200, anchor="w")
    tabla_detalle.column("subtotal", width=100, anchor="e")
    
    scroll_d_y.pack(side=tk.RIGHT, fill=tk.Y)
    tabla_detalle.pack(side=tk.LEFT, expand=True, fill=tk.BOTH)

    def reimprimir_boleta_pdf():
        seleccion = tabla_ventas.selection()
        if not seleccion:
            messagebox.showwarning("Aviso", "Selecciona una venta de la lista izquierda primero.", parent=ventana_hist)
            return

        item_id = seleccion[0]
        id_venta_real = tabla_ventas.item(item_id, "tags")[0]

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT fecha, total, metodo_pago, activa FROM ventas WHERE id_venta = ?", (id_venta_real,))
            venta_datos = cursor.fetchone()

            if not venta_datos:
                return

            fecha_v, total_v, metodo_v, activa = venta_datos
            if activa == 0:
                messagebox.showerror("Error", "No se puede imprimir una boleta de una venta ANULADA.", parent=ventana_hist)
                return

            cursor.execute("""
                SELECT d.cantidad, p.nombre, d.subtotal 
                FROM detalle_ventas d
                JOIN productos p ON d.codigo_producto = p.codigo
                WHERE d.id_venta = ?
            """, (id_venta_real,))
            detalles = cursor.fetchall()
        generar_boleta_pdf(id_venta_real, fecha_v, detalles, total_v, metodo_v)

    # Botón PDF estilizado y con espacio para respirar
    tk.Frame(frame_der, bg="#ecf0f1", height=10).pack()
    btn_pdf = RoundedButton(frame_der, width=250, height=50, radius=20, text="📄 GENERAR BOLETA PDF", color_bg="#3498db", color_active="#2980b9", command=reimprimir_boleta_pdf)
    btn_pdf.pack(pady=10)

    def cargar_ventas():
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT id_venta, fecha, total, metodo_pago, activa FROM ventas ORDER BY id_venta DESC")
            ventas = cursor.fetchall()

        tabla_ventas.tag_configure('par', background='#f8f9fa')
        tabla_ventas.tag_configure('impar', background='#ffffff')

        for i, v in enumerate(ventas):
            f_id = f"{ID_CAJA}-{v[0]}" 
            f_total = f"${v[2]:,.0f}" if v[2] else "$0"
            f_fecha = v[1] if v[1] else "--"
            f_metodo = v[3] if v[3] else "--"
            es_activa = v[4]

            if es_activa == 0:
                f_metodo = "⛔ ANULADA"
                f_total = "($0)" 
            elif "Pago Fiado" in f_metodo:
                # ⚡ MAGIA VISUAL: Ocultamos el método en la tabla para que se vea limpio
                f_metodo = "Pago Fiado"
                
            etiqueta = 'par' if i % 2 == 0 else 'impar'
            tabla_ventas.insert("", tk.END, values=(f_id, f_fecha, f_total, f_metodo), tags=(v[0], etiqueta))

    def al_seleccionar_venta(event):
        seleccion = tabla_ventas.selection()
        if not seleccion: return
        for item in tabla_detalle.get_children(): tabla_detalle.delete(item)

        item_id = seleccion[0]
        id_venta_real = tabla_ventas.item(item_id, "tags")[0]

        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("""
                SELECT p.nombre, d.cantidad, d.subtotal 
                FROM detalle_ventas d
                JOIN productos p ON d.codigo_producto = p.codigo
                WHERE d.id_venta = ?
            """, (id_venta_real,))
            detalles = cursor.fetchall()

        tabla_detalle.tag_configure('par', background='#f8f9fa')
        tabla_detalle.tag_configure('impar', background='#ffffff')
        
        for i, d in enumerate(detalles):
            f_sub = f"${d[2]:,.0f}" if d[2] else "$0"
            etiqueta = 'par' if i % 2 == 0 else 'impar'
            tabla_detalle.insert("", tk.END, values=(d[1], d[0], f_sub), tags=(etiqueta,))

    tabla_ventas.bind("<<TreeviewSelect>>", al_seleccionar_venta)
    cargar_ventas()

# ==========================================
# GESTIÓN DE INTERFAZ (UI) PRINCIPAL Y LOGIN
# ==========================================

# Variables globales de UI para poder acceder a ellas desde otras funciones
tabla = None
lbl_total = None


def actualizar_nombre_header_global(nuevo_nombre=None):
    """
    Sincroniza el título del header con perfil_negocio.nombre (fuente de verdad para la marca en pantalla).
    Prioridad: nombre en BD > nuevo_nombre (p. ej. recién guardado) > nombre del usuario > D.INV.
    Actualiza NOMBRE_SUCURSAL y config.ini para boletas y demás lecturas de config.
    """
    global NOMBRE_SUCURSAL, config
    nombre_final = None
    try:
        with sqlite3.connect(ruta_db_local(), timeout=15) as cx:
            cur = cx.cursor()
            cur.execute("SELECT nombre FROM perfil_negocio LIMIT 1")
            row = cur.fetchone()
            if row and row[0] is not None and str(row[0]).strip():
                nombre_final = str(row[0]).strip()
    except Exception as e:
        registrar_error(f"[actualizar_nombre_header_global] lectura perfil_negocio: {e}", exc_info=True)
    if not nombre_final and nuevo_nombre is not None:
        s = str(nuevo_nombre).strip()
        if s:
            nombre_final = s
    if not nombre_final:
        try:
            if USUARIO_ACTUAL and USUARIO_ACTUAL.get("nombre"):
                nombre_final = str(USUARIO_ACTUAL["nombre"]).strip()
        except Exception:
            pass
    if not nombre_final:
        nombre_final = "D.INV"

    NOMBRE_SUCURSAL = nombre_final
    try:
        if not config.has_section("GENERAL"):
            config.add_section("GENERAL")
        config.set("GENERAL", "nombre_sucursal", nombre_final)
        with open(INI_PATH, "w", encoding="utf-8") as f:
            config.write(f)
    except Exception as e:
        registrar_error(f"[actualizar_nombre_header_global] config.ini: {e}", exc_info=True)

    try:
        for widget in header.winfo_children():
            if isinstance(widget, tk.Label) and widget.cget("font") == "Arial 24 bold":
                widget.config(text=nombre_final)
                break
    except Exception:
        pass


def reiniciar_app_global():
    ventana.quit()


def _refrescar_uuid_negocio_global():
    global UUID_NEGOCIO
    UUID_NEGOCIO = obtener_uuid_negocio()
    actualizar_nombre_header_global()


def _refrescar_post_onboarding():
    """Tras guardar perfil en onboarding: UUID en memoria + ping de red (evita semáforo colgado)."""
    _refrescar_uuid_negocio_global()
    fn = globals().get("verificar_servidor")
    if callable(fn):
        try:
            fn()
        except Exception as e:
            registrar_error(f"[_refrescar_post_onboarding] verificar_servidor: {e}", exc_info=True)


def _salir_a_login_onboarding_pendiente():
    """Tras detectar falta de vinculación, fuerza nuevo login (p. ej. cajero sin permiso de config)."""
    global USUARIO_ACTUAL, menu_visible
    USUARIO_ACTUAL = None
    menu_visible = False
    try:
        frame_menu.place_forget()
    except Exception:
        pass
    ventana.withdraw()
    mostrar_login()


def _secuencia_onboarding_y_bloqueo_plan3():
    """
    Primero el onboarding si falta UUID (evita que mostrar_bloqueo_plan3 retire la ventana principal
    antes de tiempo y deje el Toplevel de config invisible / sin padre útil).
    """
    trace_onboarding(
        f"secuencia ini={INI_PATH} cwd={os.getcwd()} "
        f"uuid_ok={uuid_negocio_en_config_valido()} perfil_incompleto={perfil_local_incompleto()} "
        f"onboarding_pendiente={onboarding_forzado_pendiente()} user={USUARIO_ACTUAL!r}"
    )
    try:
        if onboarding_forzado_pendiente():
            trace_onboarding("secuencia -> onboarding forzado (UUID y/o perfil_negocio)")
            _ejecutar_onboarding_forzado_tras_arranque()
            return
        estado_local = config.get("GENERAL", "estado_licencia", fallback="activa")
        plan_local = config.get("GENERAL", "plan_actual", fallback="Ninguno").upper()
        if estado_local == "suspendida" and ("3" in plan_local or "FULL" in plan_local):
            trace_onboarding("secuencia -> bloqueo Plan 3")
            mostrar_bloqueo_plan3()
    except Exception as e:
        import traceback
        trace_onboarding(f"EXC secuencia: {e}\n{traceback.format_exc()}")
        registrar_error(f"[_secuencia_onboarding_y_bloqueo_plan3] {e}", exc_info=True)
        try:
            messagebox.showerror("Error arranque", f"{e}", parent=ventana)
        except Exception:
            pass


def _ejecutar_onboarding_forzado_tras_arranque():
    try:
        trace_onboarding("_ejecutar: entrada")
        pend = onboarding_forzado_pendiente()
        trace_onboarding(
            f"_ejecutar: uuid_ok={uuid_negocio_en_config_valido()} "
            f"perfil_incompleto={perfil_local_incompleto()} pendiente={pend}"
        )
        if not pend:
            trace_onboarding("_ejecutar: fin (UUID y perfil local en regla)")
            return
        if not USUARIO_ACTUAL:
            trace_onboarding("_ejecutar: fin (USUARIO_ACTUAL es None)")
            return
        rol = (USUARIO_ACTUAL.get("rol") or "").strip().lower()
        trace_onboarding(f"_ejecutar: rol normalizado={rol!r}")
        if rol != "admin":
            trace_onboarding("_ejecutar: no es admin -> aviso y vuelta al login")
            messagebox.showwarning(
                "Activación pendiente",
                "Falta licencia (UUID) en la configuración y/o datos del local en la base de datos.\n"
                "Inicie sesión con un usuario administrador para abrir Datos del Local y completar la activación.",
                parent=ventana,
            )
            _salir_a_login_onboarding_pendiente()
            return
        trace_onboarding("_ejecutar: abriendo abrir_configuracion_local(...)")
        ventana.update_idletasks()
        ventana.lift()
        ventana.focus_force()
        abrir_configuracion_local(
            ventana,
            abrir_teclado,
            USUARIO_ACTUAL,
            DB_URI,
            actualizar_nombre_header_global,
            reiniciar_app_global,
            onboarding_forzado=True,
            fn_abortar_onboarding=cerrar_aplicacion_total,
            fn_post_guardar_vinculo=_refrescar_post_onboarding,
        )
        trace_onboarding("_ejecutar: abrir_configuracion_local() retornó (modal construida)")
    except Exception as e:
        import traceback
        tb = traceback.format_exc()
        trace_onboarding(f"_ejecutar EXC: {e}\n{tb}")
        registrar_error(f"[_ejecutar_onboarding_forzado_tras_arranque] {e}", exc_info=True)
        try:
            messagebox.showerror("Error Onboarding", f"Fallo al abrir config:\n{e}", parent=ventana)
        except Exception:
            pass


def cargar_interfaz_principal():
    global tabla, lbl_total, frame_carrito, frame_inf
    
    # 1. LIMPIEZA
    if frame_carrito is not None:
        frame_carrito.destroy()
    if frame_inf is not None:
        frame_inf.destroy()
    
    # 2. HEADER (Arriba) — layout en grid para que el carrito no empuje el footer fuera de vista
    try:
        header.pack_forget()
    except tk.TclError:
        pass
    try:
        header.grid_forget()
    except tk.TclError:
        pass
    header.grid(row=0, column=0, sticky="ew")
    ventana.grid_columnconfigure(0, weight=1)
    ventana.grid_rowconfigure(1, weight=1)
    ventana.grid_rowconfigure(2, weight=0)
    
    # --- 3. FOOTER / BOTONES DE COBRO (Moderno y Minimalista) ---
    frame_inf = tk.Frame(ventana, bg="#ecf0f1", height=130)
    frame_inf.grid(row=2, column=0, sticky="ew", pady=(0, 10))
    
    # Tarjeta blanca para el Total (Borde verde esmeralda para combinar con el dinero)
    frame_total = tk.Frame(frame_inf, bg="white", highlightbackground="#2ecc71", highlightthickness=2, bd=0)
    frame_total.pack(side=tk.LEFT, padx=30, pady=20)
    
    lbl_total = tk.Label(frame_total, text="TOTAL: $0", font=("Segoe UI", 36, "bold"), bg="white", fg="#27ae60", padx=25, pady=10)
    lbl_total.pack()

    # Botones Pro (Sin bordes por la actualización de clase)
    btn_cobrar = RoundedButton(frame_inf, width=250, height=70, radius=30, 
                               text="💰 COBRAR", font=("Segoe UI", 22, "bold"), 
                               color_bg="#2ecc71", color_fg="white", color_active="#27ae60", 
                               command=abrir_ventana_cobro)
    btn_cobrar.pack(side=tk.RIGHT, padx=20, pady=25)
    
    
    btn_cancelar = RoundedButton(frame_inf, width=190, height=55, radius=25, 
                                 text="🗑️ CANCELAR ", font=("Segoe UI", 15, "bold"), 
                                 color_bg="#e74c3c", color_fg="white", color_active="#c0392b", 
                                 command=cancelar_venta)
    btn_cancelar.pack(side=tk.RIGHT, padx=10, pady=32)

    # --- 4. CARRITO (Solo fila central; scroll interno; no crece más allá del hueco disponible) ---
    frame_carrito = tk.Frame(ventana, bg="white")
    frame_carrito.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
    frame_carrito.grid_columnconfigure(0, weight=1)
    frame_carrito.grid_rowconfigure(0, weight=1)

    estilo = ttk.Style()

    scrollbar_carrito = tk.Scrollbar(frame_carrito, orient="vertical", width=30)
    
    cols = ("eliminar", "menos", "mas", "cantidad", "producto", "precio", "subtotal")
    tabla = ttk.Treeview(
        frame_carrito,
        columns=cols,
        show="headings",
        style="Carrito.Treeview",
        height=14,
        yscrollcommand=scrollbar_carrito.set,
    )
    scrollbar_carrito.config(command=tabla.yview)
    
    tabla.heading("eliminar", text=" ❌ ")
    tabla.heading("menos", text=" ➖ ")
    tabla.heading("mas", text=" ➕ ")
    tabla.heading("cantidad", text="Cant.")
    tabla.heading("producto", text="Producto")
    tabla.heading("precio", text="Precio")
    tabla.heading("subtotal", text="Subtotal")

    tabla.column("eliminar", width=60, anchor="center")
    tabla.column("menos", width=60, anchor="center")
    tabla.column("mas", width=60, anchor="center")
    tabla.column("cantidad", width=80, anchor="center")
    tabla.column("producto", width=400, anchor="w")
    tabla.column("precio", width=120, anchor="e")
    tabla.column("subtotal", width=120, anchor="e")

    tabla.grid(row=0, column=0, sticky="nsew")
    scrollbar_carrito.grid(row=0, column=1, sticky="ns")

    # --- MAGIA TÁCTIL PARA EL CARRITO ---
    estado_scroll_tabla = {"y_inicial": 0, "movido": False}

    def iniciar_scroll_tabla(event):
        estado_scroll_tabla["y_inicial"] = event.y_root
        estado_scroll_tabla["movido"] = False

    def arrastrar_scroll_tabla(event):
        delta_y = event.y_root - estado_scroll_tabla["y_inicial"]
        if abs(delta_y) > 15: 
            estado_scroll_tabla["movido"] = True
            if delta_y > 0:
                tabla.yview_scroll(-1, "units")
            else:
                tabla.yview_scroll(1, "units")
            estado_scroll_tabla["y_inicial"] = event.y_root

    tabla.bind("<ButtonPress-1>", iniciar_scroll_tabla)
    tabla.bind("<B1-Motion>", arrastrar_scroll_tabla)

    def clic_inteligente_carrito(evento):
        if not estado_scroll_tabla["movido"]:
            manejar_clic_carrito(evento)

    tabla.bind("<ButtonRelease-1>", clic_inteligente_carrito)

    # 5. ACTUALIZAR UI AL FINAL
    actualizar_interfaz_usuario() 
    ventana.deiconify() 
    caja_busqueda.delete(0, tk.END) 
    caja_busqueda.focus_set()

    # 👇 6. Onboarding forzado y bloqueo Plan 3 (diferidos: primero UUID, luego bloqueo; ver _secuencia_onboarding_y_bloqueo_plan3)
    ventana.after(300, _secuencia_onboarding_y_bloqueo_plan3)

    actualizar_nombre_header_global()

def verificar_vinculacion():
    # 1. Revisamos si esta caja ya tiene dueño
    with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT nickname FROM perfil_negocio LIMIT 1")
        perfil = cursor.fetchone()

    nick_config = config.get('GENERAL', 'nickname', fallback="")

    # Si ya tiene un perfil guardado, no hacemos nada y dejamos que siga al login
    if (perfil and perfil[0]) or nick_config:
        return

    # 2. Asistente inicial: menú + pantalla PIN con "Volver" (sin simpledialog)
    win_setup = tk.Toplevel(ventana)
    win_setup.title("Configuración Inicial")
    aplicar_comportamiento_ventana_tactil(win_setup, 520, 480)
    win_setup.configure(bg="#2c3e50")
    win_setup.attributes('-topmost', True)
    win_setup.grab_set()
    win_setup.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)

    cont = tk.Frame(win_setup, bg="#2c3e50")
    cont.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

    frame_menu = tk.Frame(cont, bg="#2c3e50")
    frame_pin = tk.Frame(cont, bg="#2c3e50")

    def mostrar_menu_inicial():
        frame_pin.pack_forget()
        frame_menu.pack(fill=tk.BOTH, expand=True)

    def mostrar_vista_pin():
        frame_menu.pack_forget()
        frame_pin.pack(fill=tk.BOTH, expand=True)
        txt_pin.delete(0, tk.END)
        txt_pin.focus_set()

    tk.Label(frame_menu, text="🚀 BIENVENIDO", font=("Segoe UI", 24, "bold"), bg="#2c3e50", fg="white").pack(pady=(10, 5))
    tk.Label(
        frame_menu,
        text="¿Cómo deseas configurar esta caja?\n(Licencia nueva en la otra ventana o vincular caja secundaria con PIN)",
        font=("Segoe UI", 11),
        bg="#2c3e50",
        fg="#bdc3c7",
        justify=tk.CENTER,
    ).pack(pady=(0, 20))

    def configurar_nuevo():
        win_setup.destroy()

    tk.Label(frame_pin, text="PIN de 6 dígitos", font=("Segoe UI", 14, "bold"), bg="#2c3e50", fg="white").pack(pady=(10, 5))
    tk.Label(
        frame_pin,
        text="Ingresa el PIN temporal generado en la Caja Principal:",
        font=("Segoe UI", 10),
        bg="#2c3e50",
        fg="#bdc3c7",
        wraplength=440,
        justify=tk.CENTER,
    ).pack(pady=(0, 12))

    txt_pin = RoundedInput(frame_pin, width=320, height=48, radius=12, font=("Courier", 18, "bold"))
    txt_pin.pack(pady=8)

    def confirmar_pin_vinculo():
        pin = txt_pin.get().strip()
        if not pin or not pin.isdigit() or len(pin) != 6:
            messagebox.showwarning("PIN", "Ingrese un PIN de exactamente 6 dígitos.", parent=win_setup)
            return

        try:
            conexion_pg = psycopg2.connect(DB_URI)
            cursor_pg = conexion_pg.cursor()
            cursor_pg.execute("SELECT uuid_negocio, nickname FROM tokens_vinculacion WHERE pin = %s", (pin,))
            resultado = cursor_pg.fetchone()

            if resultado:
                uuid_nube, nick_nube = resultado[0], resultado[1]

                hwid_local = obtener_hwid()
                fecha_hoy = datetime.now().strftime("%Y-%m-%d")
                cursor_pg.execute(
                    "INSERT INTO cajas_red (hwid, uuid_negocio, fecha_reg) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                    (hwid_local, uuid_nube, fecha_hoy),
                )

                with sqlite3.connect(ruta_db_local(), timeout=15) as conexion_sq:
                    cur_sq = conexion_sq.cursor()
                    cur_sq.execute("DELETE FROM perfil_negocio")
                    cur_sq.execute(
                        "INSERT INTO perfil_negocio (uuid_negocio, nickname, nombre, sincronizado) VALUES (?, ?, 'Local Vinculado', 0)",
                        (uuid_nube, nick_nube),
                    )
                    conexion_sq.commit()

                cursor_pg.execute("SELECT plan FROM licencias WHERE uuid_negocio = %s", (uuid_nube,))
                fila_plan = cursor_pg.fetchone()
                plan_lic = str(fila_plan[0]) if fila_plan and fila_plan[0] is not None else "Ninguno"

                if not config.has_section("GENERAL"):
                    config.add_section("GENERAL")
                config.set("GENERAL", "nickname", nick_nube)
                config.set("GENERAL", "uuid_negocio", uuid_nube)
                config.set("GENERAL", "id_caja", str(random.randint(2, 99)))
                config.set("GENERAL", "plan_actual", plan_lic)
                with open(INI_PATH, "w", encoding="utf-8") as configfile:
                    config.write(configfile)

                global UUID_NEGOCIO
                UUID_NEGOCIO = uuid_nube

                cursor_pg.execute("DELETE FROM tokens_vinculacion WHERE pin = %s", (pin,))
                conexion_pg.commit()
                conexion_pg.close()

                messagebox.showinfo("Éxito", f"✅ ¡Caja secundaria vinculada a '{nick_nube}'!", parent=win_setup)
                win_setup.destroy()
            else:
                conexion_pg.close()
                messagebox.showerror("Error", "❌ PIN incorrecto o expirado.", parent=win_setup)
        except Exception as e:
            messagebox.showerror("Error de Red", f"No se pudo conectar a la Nube:\n{e}", parent=win_setup)

    txt_pin.bind("<Return>", lambda e: confirmar_pin_vinculo())

    def vincular_existente():
        mostrar_vista_pin()

    def volver_atras_pin():
        mostrar_menu_inicial()

    RoundedButton(
        frame_menu,
        width=400,
        height=50,
        radius=20,
        text="🔗 VINCULAR A UN LOCAL EXISTENTE (PIN)",
        font=("Segoe UI", 11, "bold"),
        color_bg="#3498db",
        color_active="#2980b9",
        command=vincular_existente,
    ).pack(pady=10)
    RoundedButton(
        frame_menu,
        width=400,
        height=50,
        radius=20,
        text="🏢 SOY UN LOCAL NUEVO (CAJA 1)",
        font=("Segoe UI", 11, "bold"),
        color_bg="#27ae60",
        color_active="#2ecc71",
        command=configurar_nuevo,
    ).pack(pady=10)

    RoundedButton(
        frame_pin,
        width=360,
        height=48,
        radius=18,
        text="✅ CONFIRMAR PIN",
        font=("Segoe UI", 12, "bold"),
        color_bg="#27ae60",
        color_active="#2ecc71",
        command=confirmar_pin_vinculo,
    ).pack(pady=(16, 8))
    RoundedButton(
        frame_pin,
        width=360,
        height=44,
        radius=18,
        text="⬅️ Volver atrás",
        font=("Segoe UI", 11, "bold"),
        color_bg="#7f8c8d",
        color_active="#95a5a6",
        command=volver_atras_pin,
    ).pack(pady=6)

    mostrar_menu_inicial()
    ventana.wait_window(win_setup)

def mostrar_pantalla_activacion():
    # Ventana de bloqueo
    win_act = tk.Toplevel(ventana)
    win_act.title("Activación Requerida")
    
    # 🧠 El cerebro centra la ventana automáticamente (450x480 para que quepa el HWID)
    aplicar_comportamiento_ventana_tactil(win_act, 450, 480)
    win_act.configure(bg="#1a252f")
    win_act.attributes('-topmost', True)
    win_act.grab_set()
    win_act.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)

    tk.Label(win_act, text="🚀 ACTIVACIÓN", font=("Segoe UI", 22, "bold"), bg="#1a252f", fg="#3498db").pack(pady=(20, 5))
    
    # --- ⚡ RESTAURADO: MOSTRAR EL HWID AL CLIENTE ---
    hwid_local = obtener_hwid()
    
    frame_hwid = tk.Frame(win_act, bg="#1a252f")
    frame_hwid.pack(pady=10, fill=tk.X, padx=40)
    
    tk.Label(frame_hwid, text="Tu Código de Equipo (Para Licencias Offline):", font=("Segoe UI", 10), bg="#1a252f", fg="#bdc3c7").pack(anchor="w")
    
    # Nuevo contenedor para agrupar el texto y el botón
    frame_copiar = tk.Frame(frame_hwid, bg="#1a252f")
    frame_copiar.pack(fill=tk.X, pady=5)
    
    # 1. Creamos la caja normal con letra un poco más pequeña
    txt_hwid_display = tk.Entry(frame_copiar, font=("Courier", 11, "bold"), bg="#2c3e50", fg="#f1c40f", justify="center", bd=0)
    txt_hwid_display.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=8)
    
    # 2. Insertamos el código
    txt_hwid_display.insert(0, hwid_local)
    
    # 3. ⚡ LA MAGIA: Bloqueamos la edición, pero mantenemos la "barrita" viva para navegar
    vcmd = (win_act.register(lambda P: False), '%P')
    txt_hwid_display.config(validate="key", validatecommand=vcmd)

    def copiar_hwid():
        win_act.clipboard_clear()
        win_act.clipboard_append(hwid_local)
        messagebox.showinfo("Copiado", "¡Código de equipo copiado al portapapeles!", parent=win_act)

    # Botón elegante al lado del código
    tk.Button(frame_copiar, text="📋 Copiar", font=("Segoe UI", 10, "bold"), bg="#95a5a6", fg="white", bd=0, cursor="hand2", command=copiar_hwid).pack(side=tk.RIGHT, padx=(10, 0), ipady=5, ipadx=10)
    # ---------------------------------------------
    # ---------------------------------------------

    tk.Label(win_act, text="Ingresa tu código SaaS o Local:", font=("Segoe UI", 11), bg="#1a252f", fg="white").pack(pady=(15, 5))

    # Campo para el código de activación (formato nube, p. ej. DPALAU-XXXX-XXXX)
    txt_codigo = RoundedInput(win_act, width=370, height=45, radius=10, font=("Courier", 14, "bold"))
    txt_codigo.pack(pady=5)
    txt_codigo.bind("<Double-Button-1>", abrir_teclado)

    def validar_activacion():
        global UUID_NEGOCIO
        codigo = txt_codigo.get().strip()
        if not codigo: return

        # 1. INTENTO OFFLINE
        llave_esperada = hashlib.sha256((hwid_local + "DamianPOS_UltraSecret_2026").encode()).hexdigest()[:16].upper()
        formato_esperado = f"{llave_esperada[:4]}-{llave_esperada[4:8]}-{llave_esperada[8:12]}-{llave_esperada[12:16]}"

        if codigo == formato_esperado:
            u_neg = f"OFFLINE-{hwid_local[:8]}"
            config.set('GENERAL', 'uuid_negocio', u_neg)
            config.set('GENERAL', 'plan_actual', "Plan 1 (Local)")
            with open(INI_PATH, "w", encoding="utf-8") as f:
                config.write(f)
            UUID_NEGOCIO = u_neg
            messagebox.showinfo("Éxito", "¡Activación Offline Exitosa!", parent=win_act)
            win_act.destroy()
            mostrar_login()
            return

        # 2. INTENTO SAAS CON LÍMITE DE CAJAS
        try:
            conn = psycopg2.connect(DB_URI)
            cursor = conn.cursor()
            # DDL en la nube solo desde control_maestro.py (usuario cliente_pos: CRUD)

            cursor.execute("SELECT uuid_negocio, plan, estado, limite_cajas FROM licencias WHERE codigo_activacion = %s", (codigo,))
            resultado = cursor.fetchone()

            if resultado:
                u_neg, plan, estado, limite = resultado
                if estado == 1:
                    cursor.execute("SELECT COUNT(*) FROM cajas_red WHERE uuid_negocio = %s", (u_neg,))
                    cajas_usadas = cursor.fetchone()[0]

                    if cajas_usadas > 0:
                        messagebox.showerror(
                            "Activación no disponible",
                            "Esta licencia ya fue utilizada por la Caja Principal para crear el local. Para conectar esta caja secundaria, retrocede, usa la opción 'Vincular a un local existente' e ingresa el PIN temporal.",
                            parent=win_act,
                        )
                        conn.close()
                        return

                    cursor.execute("SELECT hwid FROM cajas_red WHERE hwid = %s", (hwid_local,))
                    ya_registrado = cursor.fetchone()
                    
                    if not ya_registrado and cajas_usadas >= limite:
                        messagebox.showerror("Límite Alcanzado", f"Esta licencia permite un máximo de {int(limite)} caja(s).\nYa están todas en uso.", parent=win_act)
                        conn.close()
                        return
                    
                    fecha_hoy = datetime.now().strftime("%Y-%m-%d")
                    cursor.execute("INSERT INTO cajas_red (hwid, uuid_negocio, fecha_reg) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (hwid_local, u_neg, fecha_hoy))
                    conn.commit()

                    config.set('GENERAL', 'uuid_negocio', u_neg)
                    config.set('GENERAL', 'plan_actual', str(plan))
                    with open(INI_PATH, "w", encoding="utf-8") as f:
                        config.write(f)

                    UUID_NEGOCIO = u_neg
                    messagebox.showinfo("Éxito", f"¡Caja Activada!\nCupos usados: {int(cajas_usadas) + (0 if ya_registrado else 1)}/{int(limite)}", parent=win_act)
                    win_act.destroy()
                    mostrar_login()
                else:
                    messagebox.showerror("Error", "Esta licencia está suspendida.", parent=win_act)
            else:
                messagebox.showerror("Error", "El código no existe en nuestro sistema.", parent=win_act)
            conn.close()
        except Exception as e:
            messagebox.showerror("Error de Red", f"No se pudo conectar a la nube:\n{e}", parent=win_act)

    RoundedButton(win_act, width=370, height=50, radius=15, text="ACTIVAR CAJA", color_bg="#27ae60", command=validar_activacion).pack(pady=20)
    
def crear_primer_admin():
    win_admin = tk.Toplevel(ventana)
    win_admin.title("Seguridad - Crear Administrador")
    
    # 📏 Redujimos la altura de 500 a 440 para que quede más compacta
    aplicar_comportamiento_ventana_tactil(win_admin, 450, 440)
    win_admin.configure(bg="#1a252f")
    win_admin.attributes('-topmost', True)
    win_admin.grab_set()
    win_admin.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)

    tk.Label(win_admin, text="🛡️ SEGURIDAD", font=("Segoe UI", 24, "bold"), bg="#1a252f", fg="#f1c40f").pack(pady=(20, 5))
    tk.Label(win_admin, text="Crea la cuenta maestra del local", font=("Segoe UI", 12), bg="#1a252f", fg="#bdc3c7").pack(pady=(0, 20))

    frame_form = tk.Frame(win_admin, bg="#1a252f")
    # ⚡ ARREGLO: Quitamos el "expand=True" para que no empuje el botón al fondo
    frame_form.pack(fill=tk.X, padx=40)

    tk.Label(frame_form, text="Nombre Real:", font=("Segoe UI", 10, "bold"), bg="#1a252f", fg="white").pack(anchor="w")
    txt_nombre = RoundedInput(frame_form, width=370, height=40, radius=10, font=("Segoe UI", 12))
    txt_nombre.pack(pady=(0, 10))
    txt_nombre.bind("<Double-Button-1>", abrir_teclado)

    tk.Label(frame_form, text="Usuario (Para iniciar sesión):", font=("Segoe UI", 10, "bold"), bg="#1a252f", fg="white").pack(anchor="w")
    txt_user = RoundedInput(frame_form, width=370, height=40, radius=10, font=("Segoe UI", 12))
    txt_user.pack(pady=(0, 10))
    txt_user.bind("<Double-Button-1>", abrir_teclado)

    tk.Label(frame_form, text="Contraseña Segura:", font=("Segoe UI", 10, "bold"), bg="#1a252f", fg="white").pack(anchor="w")
    txt_pass = RoundedInput(frame_form, width=370, height=40, radius=10, font=("Segoe UI", 12), is_password=True)
    txt_pass.pack(pady=(0, 15))
    txt_pass.bind("<Double-Button-1>", abrir_teclado)

    def guardar_admin():
        n = txt_nombre.get().strip()
        u = txt_user.get().strip()
        p = txt_pass.get().strip()
        if not n or not u or not p:
            messagebox.showwarning("Error", "Completa todos los campos", parent=win_admin)
            return
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("INSERT INTO usuarios (nombre, username, password, rol) VALUES (?, ?, ?, 'admin')", (n, u, p))
            conexion.commit()
        
        messagebox.showinfo("Éxito", "✅ Administrador creado con éxito.\nGuarde bien su contraseña.", parent=win_admin)
        win_admin.destroy()
        mostrar_login()

    # ⚡ ARREGLO: Agregamos un pady=(10, 20) para que tenga un margen perfecto
    RoundedButton(win_admin, width=370, height=45, radius=15, text="💾 GUARDAR Y CONTINUAR", color_bg="#2ecc71", color_active="#27ae60", font=("Segoe UI", 12, "bold"), command=guardar_admin).pack(pady=(10, 20))
    
def mostrar_login():
    global USUARIO_ACTUAL, UUID_NEGOCIO
    UUID_NEGOCIO = obtener_uuid_negocio()

    # --- Máquina de estados: usuarios -> licencia -> login (memoria en config.ini + BD) ---
    with sqlite3.connect(ruta_db_local(), timeout=15) as conexion:
        cursor = conexion.cursor()
        cursor.execute("SELECT COUNT(*) FROM usuarios")
        hay_usuarios = cursor.fetchone()[0]

    if hay_usuarios == 0:
        nick_vinculada = config.get("GENERAL", "nickname", fallback="").strip()
        if nick_vinculada:
            if not getattr(mostrar_login, "_aviso_sync_usuarios", False):
                print("D.INV: sincronizando perfiles de usuario desde la nube...")
                mostrar_login._aviso_sync_usuarios = True
            ventana.after(3000, mostrar_login)
            return
        if uuid_negocio_en_config_valido():
            crear_primer_admin()
            return
        mostrar_pantalla_activacion()
        return

    if UUID_NEGOCIO == "NO_VINCULADO" or not uuid_negocio_en_config_valido():
        mostrar_pantalla_activacion()
        return

    login_win = tk.Toplevel(ventana)
    login_win.title("Inicio de Sesión - D.INV")
    login_win.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)

    # Mantenemos tus configuraciones vitales
    login_win.attributes('-topmost', True)
    login_win.overrideredirect(True) 
    login_win.configure(bg="#1a1a1a") # Fondo base oscuro
    
    anchura, altura = 400, 520
    
    # 🚀 AQUÍ CONECTAMOS EL LOGIN AL CHASIS INTELIGENTE (ASCENSOR)
    aplicar_comportamiento_ventana_tactil(login_win, anchura, altura)

    # --- DISEÑO REDONDEADO DE LA VENTANA ---
    canvas_fondo = tk.Canvas(login_win, width=anchura, height=altura, bg="#1a1a1a", highlightthickness=0)
    canvas_fondo.pack(fill=tk.BOTH, expand=True)
    

    def draw_r_rect(canvas, x1, y1, x2, y2, r, **kwargs):
        points = [x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y1+r, x2, y2-r, x2, y2-r, x2, y2, x2-r, y2, x2-r, y2, x1+r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y2-r, x1, y1+r, x1, y1+r, x1, y1]
        return canvas.create_polygon(points, **kwargs, smooth=True)

    # Dibujamos el cuadro principal (Cambiamos radius=20 por simplemente 20)
    draw_r_rect(canvas_fondo, 5, 5, anchura-5, altura-5, 20, fill="#2c3e50", outline="#34495e", width=2)

    # --- CONTENEDOR DE TUS ELEMENTOS ---
    frame_campos = tk.Frame(login_win, bg="#2c3e50")
    frame_campos.place(relx=0.5, rely=0.5, anchor=tk.CENTER, width=350, height=480)

    tk.Label(frame_campos, text="🔐", font=("Arial", 60), bg="#2c3e50", fg="white").pack(pady=(10, 20))
    tk.Label(frame_campos, text="INICIAR SESIÓN", font=("Arial", 20, "bold"), bg="#2c3e50", fg="white").pack(pady=5)

    tk.Label(frame_campos, text="Usuario:", font=("Arial", 12), bg="#2c3e50", fg="white").pack(anchor="w", padx=10)
    
    # Implementamos los campos redondeados
    entry_user = RoundedInput(frame_campos, width=330, height=45, radius=15)
    entry_user.pack(pady=5)
    entry_user.bind("<Double-Button-1>", abrir_teclado) 
    entry_user.focus()

    tk.Label(frame_campos, text="Contraseña:", font=("Arial", 12), bg="#2c3e50", fg="white").pack(anchor="w", padx=10, pady=(10,0))
    entry_pass = RoundedInput(frame_campos, width=330, height=45, radius=15, is_password=True)
    entry_pass.pack(pady=5)
    entry_pass.bind("<Double-Button-1>", abrir_teclado) 

    # --- TU LÓGICA INTACTA ---
    def verificar(event=None):
        u = entry_user.get()
        p = entry_pass.get()
        
        with sqlite3.connect("donde_palau.db", timeout=15) as conexion:
            cursor = conexion.cursor()
            cursor.execute("SELECT nombre, rol FROM usuarios WHERE username = ? AND password = ?", (u, p))
            usuario = cursor.fetchone()

        if usuario:
            global USUARIO_ACTUAL
            USUARIO_ACTUAL = {"nombre": usuario[0], "rol": usuario[1]}
            
            messagebox.showinfo("Bienvenido", f"Hola, {usuario[0]}", parent=login_win)
            
            try:
                login_win.destroy()
                ventana.update() 
            except Exception as e:
                registrar_error(f"[mostrar_login] destroy/update: {e}", exc_info=True)
            
            cargar_interfaz_principal()
            
            ventana.attributes('-topmost', True)  
            ventana.attributes('-topmost', False) 
            ventana.focus_force()                 
        else:
            messagebox.showerror("Error", "Usuario o contraseña incorrectos", parent=login_win)
            entry_pass.delete(0, tk.END)

    def salir():
        cerrar_aplicacion_total()

    # Espaciador
    tk.Frame(frame_campos, bg="#2c3e50", height=15).pack()

    # Botones con estilo moderno (sin borde)
 
    # 1. BOTÓN ENTRAR (Verde, grande, más corto que los textos, redondeado)
    # Tus cuadros de texto son ancho 330. Este lo haremos ancho 300.
    btn_entrar = RoundedButton(frame_campos, width=300, height=50, radius=25,
                                text="ENTRAR AL SISTEMA", font=("Arial", 14, "bold"),
                                color_bg="#27ae60", color_fg="white", color_active="#2ecc71",
                                command=verificar)
    btn_entrar.pack(pady=10) # Centrado automático por pack()

    # 2. BOTÓN SALIR (Rojo, más pequeño que el verde, redondeado)
    # Lo haremos ancho 220 para que se vea sutil.
    btn_salir = RoundedButton(frame_campos, width=220, height=40, radius=20,
                                text="SALIR", font=("Arial", 12, "bold"),
                                color_bg="#c0392b", color_fg="white", color_active="#e74c3c",
                                command=salir)
    btn_salir.pack(pady=5) # Centrado automático por pack()
    # ---------------------------------------------------------

    entry_pass.bind('<Return>', verificar)
    entry_user.bind('<Return>', verificar)

# ==========================================
# 🏁 INICIO DE LA APLICACIÓN (MAIN)
# ==========================================

if __name__ == "__main__":
    ventana = tk.Tk()
    ventana.title(f"D.INV - Gestión de Inventario  v{__version__}")
    aplicar_icono_app(ventana)

    # ==========================================
    # 🎨 ESTILO GLOBAL MODERNO PARA TODAS LAS TABLAS
    # ==========================================
    estilo = ttk.Style()
    estilo.theme_use("clam") 
    
    estilo.configure("Treeview", 
                     background="#ffffff",
                     foreground="#2c3e50",
                     rowheight=45,          
                     fieldbackground="#ffffff",
                     font=("Segoe UI", 12),
                     borderwidth=0)
    
    estilo.map('Treeview', background=[('selected', '#2980b9')])
    
    estilo.configure("Treeview.Heading", 
                     background="#34495e", 
                     foreground="white", 
                     font=("Segoe UI", 13, "bold"),
                     padding=10,
                     relief="flat")
    estilo.map("Treeview.Heading", background=[('active', '#2c3e50')])

    ventana.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)
    
    ventana.attributes('-fullscreen', True)
    ventana.bind("<Escape>", lambda event: ventana.attributes('-fullscreen', False))
    ventana.withdraw() 

    # --- HEADER ---
    header = tk.Frame(ventana, bg="#2c3e50", height=80) 
    tk.Label(header, text=NOMBRE_SUCURSAL, font=("Arial", 24, "bold"), fg="white", bg="#2c3e50").pack(side=tk.LEFT, padx=20, pady=15)

    lbl_semaforo = tk.Label(header, text="⚪ Buscando servidor...", font=("Arial", 12, "bold"), bg="#2c3e50", fg="#bdc3c7")
    lbl_semaforo.pack(side=tk.LEFT, padx=10, pady=25)

    def mostrar_bloqueo_plan3():
        ventana.withdraw() 
        win_bloqueo = tk.Toplevel()
        win_bloqueo.title("Acceso Denegado")
        aplicar_comportamiento_ventana_tactil(win_bloqueo, 600, 350)
        win_bloqueo.configure(bg="#c0392b") 
        win_bloqueo.attributes('-topmost', True)
        win_bloqueo.overrideredirect(True) 
        win_bloqueo.grab_set()
        win_bloqueo.focus_force()
        win_bloqueo.protocol("WM_DELETE_WINDOW", cerrar_aplicacion_total)

        tk.Label(win_bloqueo, text="⛔ ACCESO BLOQUEADO", font=("Segoe UI", 24, "bold"), bg="#c0392b", fg="white").pack(pady=(40, 10))
        
        mensaje = "Lo sentimos, para poder seguir usando la aplicación\npor favor regularice su deuda mensual\no compre una licencia permanente."
        tk.Label(win_bloqueo, text=mensaje, font=("Segoe UI", 14), bg="#c0392b", fg="#ecf0f1", justify="center").pack(pady=10)

        def salida_forzosa():
            cerrar_aplicacion_total()

        RoundedButton(win_bloqueo, width=250, height=50, radius=15, text="ACEPTAR", font=("Segoe UI", 14, "bold"), color_bg="#f39c12", color_active="#e67e22", command=salida_forzosa).pack(pady=30)

    def verificar_servidor():
        def tarea_ping():
            global proceso_sincronizador
            mi_computador = socket.gethostname()
            host_a_buscar = "localhost" if mi_computador == "DESKTOP-UO0RTGB" else "34.176.144.62"
            
            try:
                socket.create_connection((host_a_buscar, 5432), timeout=2)
                
                if UUID_NEGOCIO == "NO_VINCULADO":
                    ventana.after(0, lambda: lbl_semaforo.config(text="🟢 Nube Conectada", fg="#2ecc71"))
                else:
                    conn = psycopg2.connect(DB_URI)
                    cur = conn.cursor()
                    # AHORA LEEMOS LA FECHA DE VENCIMIENTO TAMBIÉN
                    cur.execute("SELECT estado, plan, fecha_vencimiento FROM licencias WHERE uuid_negocio = %s", (UUID_NEGOCIO,))
                    res = cur.fetchone()
                    conn.close()

                    fecha_hoy = datetime.now().strftime("%Y-%m-%d")

                    # 1. KILL SWITCH (Si borras la licencia del maestro)
                    if res is None:
                        ventana.after(0, mostrar_bloqueo_plan3)
                        return

                    estado_bd = res[0]
                    plan_actual = str(res[1]).upper()
                    fecha_venc = res[2]

                    # 2. EVALUACIÓN DE DEUDA
                    debe_restringirse = (estado_bd == 0) or (fecha_venc < fecha_hoy)

                    if debe_restringirse: 
                        if not config.has_section('GENERAL'): config.add_section('GENERAL')
                        config.set('GENERAL', 'estado_licencia', 'suspendida')
                        with open(INI_PATH, "w", encoding="utf-8") as f:
                            config.write(f)

                        # CASTIGO SEGÚN PLAN
                        if "3" in plan_actual or "FULL" in plan_actual:
                            ventana.after(0, mostrar_bloqueo_plan3)
                            return 
                        else:
                            # PLAN 2 HÍBRIDO (Se corta el sincronizador y se pone naranja)
                            ventana.after(0, lambda: lbl_semaforo.config(text="🟠 SIN NUBE (Pago Pendiente)", fg="#e67e22"))

                            if proceso_sincronizador:
                                try:
                                    proceso_sincronizador.terminate()
                                    proceso_sincronizador = None
                                except: pass
                    else:
                        # CLIENTE AL DÍA
                        if not config.has_section('GENERAL'): config.add_section('GENERAL')
                        config.set('GENERAL', 'estado_licencia', 'activa')
                        with open(INI_PATH, "w", encoding="utf-8") as f:
                            config.write(f)
                        ventana.after(0, lambda: lbl_semaforo.config(text="🟢 Nube Conectada", fg="#2ecc71"))

                        # Si pagó y el sincronizador estaba apagado, lo volvemos a prender
                        if not proceso_sincronizador:
                            ventana.after(0, iniciar_sincronizador_automatico)

            except Exception:
                try: ventana.after(0, lambda: lbl_semaforo.config(text="🔴 OFFLINE", fg="#e74c3c"))
                except: pass
            
            try: ventana.after(15000, verificar_servidor)
            except: pass
            
        threading.Thread(target=tarea_ping, daemon=True).start()
        
    ventana.after(1500, verificar_servidor)

    # --- BOTON MENU ---
    btn_menu = tk.Button(header, text="☰", font=("Segoe UI", 24), bg="#2c3e50", fg="white", 
                         activebackground="#34495e", activeforeground="#f1c40f", 
                         bd=0, cursor="hand2", command=toggle_menu)
    btn_menu.pack(side=tk.RIGHT, padx=20, pady=15)
    tk.Label(
        header,
        text=f"v{__version__}",
        font=("Segoe UI", 10),
        bg="#2c3e50",
        fg="#7f8c8d",
    ).pack(side=tk.RIGHT, padx=(0, 6), pady=25)

    # --- 1. BARRA DE BÚSQUEDA ---
    caja_busqueda = RoundedInput(header, width=450, height=45, radius=20, font=("Segoe UI", 16))
    caja_busqueda.pack(side=tk.TOP, pady=20)
    caja_busqueda.bind("<Double-Button-1>", abrir_teclado) 
    caja_busqueda.bind("<Return>", escanear_producto)
    caja_busqueda.bind("<KeyRelease>", buscar_sugerencias)
    
    caja_busqueda.bind("<Down>", lambda e: lista_sugerencias.focus_set() if frame_sugerencias.winfo_ismapped() else None)
    ventana.bind("<Key>", detector_global_pistola)

    # --- 2. CONTENEDOR DE SUGERENCIAS ---
    frame_sugerencias = tk.Frame(ventana, bg="white", bd=2, relief="groove")
    scrollbar_sug = ttk.Scrollbar(frame_sugerencias, orient="vertical")
    
    lista_sugerencias = tk.Listbox(frame_sugerencias, font=("Segoe UI", 14), height=7, 
                                   cursor="hand2", bg="#f8f9fa", fg="#2c3e50",
                                   selectbackground="#2980b9", selectforeground="white",
                                   yscrollcommand=scrollbar_sug.set, bd=0, highlightthickness=0)
    
    scrollbar_sug.config(command=lista_sugerencias.yview)
    scrollbar_sug.pack(side=tk.RIGHT, fill=tk.Y)
    lista_sugerencias.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    lista_sugerencias.bind("<<ListboxSelect>>", seleccionar_sugerencia)
    lista_sugerencias.bind("<Return>", seleccionar_sugerencia) 

    # --- MENÚ LATERAL ---
    frame_menu = tk.Frame(ventana, bg="#34495e") 
    frame_perfil = tk.Frame(frame_menu, bg="#34495e", pady=20)
    frame_perfil.pack(fill=tk.X)
    lbl_foto = tk.Label(frame_perfil, text="👤", font=("Arial", 50), bg="#34495e", fg="white")
    lbl_foto.pack()
    lbl_nombre = tk.Label(frame_perfil, text="Usuario", font=("Arial", 18, "bold"), bg="#34495e", fg="white")
    lbl_nombre.pack(pady=5)
    lbl_rol_display = tk.Label(frame_perfil, text="Rol", font=("Arial", 10), bg="#34495e", fg="#95a5a6")
    lbl_rol_display.pack()
    ttk.Separator(frame_menu, orient="horizontal").pack(fill=tk.X, padx=20, pady=10)
    frame_menu_botones = tk.Frame(frame_menu, bg="#34495e")
    frame_menu_botones.pack(fill=tk.BOTH, expand=True)
    tk.Button(frame_menu, text="➡️ Ocultar Menú", command=toggle_menu, font=("Arial", 12), bg="#95a5a6", fg="white").pack(side=tk.BOTTOM, fill=tk.X, pady=20, padx=20)

    verificar_vinculacion()
    ventana.after(200, mostrar_login)
    ventana.mainloop()