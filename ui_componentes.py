import tkinter as tk
from tkinter import ttk

class RoundedInput(tk.Canvas):
    def __init__(self, parent, width, height, radius=15, color_bg="#ecf0f1", color_border="#bdc3c7", is_password=False, font=("Arial", 16)):
        super().__init__(parent, width=width, height=height, bg=parent['bg'], highlightthickness=0)
        self.width = width
        self.height = height
        self.radius = radius
        
        self.draw_rounded_rect(2, 2, width-1, height-1, radius, fill="#1a252f") 
        self.draw_rounded_rect(0, 0, width-2, height-2, radius, fill=color_bg, outline=color_border)
        
        show_char = "*" if is_password else ""
        self.entry = tk.Entry(self, bd=0, highlightthickness=0, bg=color_bg, fg="#2c3e50", font=font, show=show_char, justify="center")
        self.create_window(width/2, height/2, window=self.entry, width=width-(radius*2))

    def draw_rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        points = [x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y1+r, x2, y2-r, x2, y2-r, x2, y2, x2-r, y2, x2-r, y2, x1+r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y2-r, x1, y1+r, x1, y1+r, x1, y1]
        return self.create_polygon(points, **kwargs, smooth=True)

    def get(self): return self.entry.get()
    def delete(self, start, end): self.entry.delete(start, end)
    def insert(self, index, string): self.entry.insert(index, string)
    def focus(self): self.entry.focus() 
    def focus_set(self): self.entry.focus_set() 
    def bind(self, *args, **kwargs): self.entry.bind(*args, **kwargs)

class RoundedButton(tk.Canvas):
    def __init__(self, parent, width, height, radius=15, text="", font=("Arial", 12, "bold"), color_bg="#95a5a6", color_fg="white", color_active="#7f8c8d", command=None):
        super().__init__(parent, width=width, height=height, bg=parent['bg'], highlightthickness=0)
        self.width = width
        self.height = height
        self.radius = radius
        self.color_bg = color_bg
        self.color_active = color_active
        self.command = command
        
        self.draw_rounded_rect(2, 2, width-3, height-3, radius, fill="#bdc3c7") 
        self.rect = self.draw_rounded_rect(0, 0, width-4, height-4, radius, fill=color_bg, outline=color_bg)
        self.text_obj = self.create_text(width/2, height/2, text=text, font=font, fill="white", anchor="center")
        
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)

    def draw_rounded_rect(self, x1, y1, x2, y2, r, **kwargs):
        points = [x1+r, y1, x1+r, y1, x2-r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y1+r, x2, y2-r, x2, y2-r, x2, y2, x2-r, y2, x2-r, y2, x1+r, y2, x1+r, y2, x1, y2, x1, y2-r, x1, y2-r, x1, y1+r, x1, y1+r, x1, y1]
        return self.create_polygon(points, **kwargs, smooth=True)

    def _on_press(self, event):
        self.itemconfig(self.rect, fill=self.color_active)
        self.update()

    def _on_release(self, event):
        self.itemconfig(self.rect, fill=self.color_bg)
        toplevel = self.winfo_toplevel()
        if getattr(toplevel, "_scroll_movido", False):
            return 
        if self.command:
            self.command()

    def _on_enter(self, event):
        self.config(cursor="hand2")

    def _on_leave(self, event):
        self.config(cursor="")

class ContenedorDeslizable(tk.Frame):
    """Canvas + Scrollbar vertical; usar solo cuando aplicar_comportamiento_ventana_tactil devuelve True."""
    def __init__(self, parent, bg_color="#f1f2f6"):
        super().__init__(parent, bg=bg_color)
        self.canvas = tk.Canvas(self, bg=bg_color, highlightthickness=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.frame_interior = tk.Frame(self.canvas, bg=bg_color)

        self.id_ventana = self.canvas.create_window((0, 0), window=self.frame_interior, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.frame_interior.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(self.id_ventana, width=e.width))

        self.y_inicial = 0

    def hacer_tactil(self, widget):
        widget.bind("<ButtonPress-1>", self.iniciar_scroll, add="+")
        widget.bind("<B1-Motion>", self.arrastrar_scroll, add="+")

    def iniciar_scroll(self, event):
        self.canvas.scan_mark(event.x_root, event.y_root)
        self.y_inicial = event.y_root
        self.winfo_toplevel()._scroll_movido = False 

    def arrastrar_scroll(self, event):
        self.canvas.scan_dragto(event.x_root, event.y_root, gain=1)
        if abs(event.y_root - self.y_inicial) > 15:
            self.winfo_toplevel()._scroll_movido = True 

    def aplicar_a_hijos(self, widget):
        self.hacer_tactil(widget)
        for child in widget.winfo_children():
            if not isinstance(child, (tk.Entry, ttk.Combobox, tk.Listbox)):
                self.aplicar_a_hijos(child)

# Altura descontada (barra de tareas Windows, etc.): si el alto pedido supera esto, activar scroll vertical
MARGEN_INFERIOR_PANTALLA = 80


def aplicar_comportamiento_ventana_tactil(toplevel, ancho, alto):
    """
    Centra y ajusta el tamaño de un Toplevel.

    Returns:
        bool: True si conviene usar ContenedorDeslizable (Canvas + Scrollbar) porque el alto
              solicitado es mayor que el área útil vertical (winfo_screenheight() - 80px).
              False si la ventana cabe completa: usar un Frame normal sin barra de desplazamiento.
    """
    pantalla_w = toplevel.winfo_screenwidth()
    pantalla_h = toplevel.winfo_screenheight()
    alto_disponible = pantalla_h - MARGEN_INFERIOR_PANTALLA

    requiere_scroll = alto > alto_disponible

    # Ancho: no desbordar horizontalmente
    margen_lateral = 40
    ancho_seguro = min(ancho, max(100, pantalla_w - margen_lateral))

    if requiere_scroll:
        # La ventana ocupa a lo alto el área útil; el contenido extra se desplaza dentro del Canvas
        alto_seguro = max(200, alto_disponible)
    else:
        alto_seguro = alto

    x_c = max(0, (pantalla_w // 2) - (ancho_seguro // 2))
    y_c = max(30, (pantalla_h // 2) - (alto_seguro // 2))

    toplevel.ancho_fijo = ancho_seguro
    toplevel.alto_fijo = alto_seguro
    toplevel.centro_x = x_c
    toplevel.centro_y = y_c
    toplevel.requiere_scroll_vertical = requiere_scroll

    toplevel.geometry(f"{ancho_seguro}x{alto_seguro}+{x_c}+{y_c}")

    def restaurar_centro(evento=None):
        try:
            toplevel.geometry(f"{toplevel.ancho_fijo}x{toplevel.alto_fijo}+{toplevel.centro_x}+{toplevel.centro_y}")
            toplevel.focus()
        except Exception:
            pass

    def clic_fondo(evento):
        widget = evento.widget
        if getattr(widget, "winfo_toplevel", lambda: None)() != toplevel:
            return
        # No recentrar al tocar tablas/listas/scroll: si no, el Treeview no mantiene selección (clics táctiles).
        if isinstance(
            widget,
            (tk.Entry, ttk.Combobox, ttk.Treeview, tk.Listbox, ttk.Scrollbar),
        ):
            return
        restaurar_centro()

    toplevel.bind("<ButtonPress-1>", clic_fondo)
    toplevel.bind("<Return>", restaurar_centro)

    return requiere_scroll