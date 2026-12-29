"""Metas 2027 · Etapa 2 (T4): página «Metas 2027» del menú principal (marcador mínimo).

Solo contiene el cascarón que la ventana principal necesita para cablear la página: título, aviso
«en construcción» y los métodos que ADA_Nova llama (`refrescar`, `actualizar_modo_facilitador`,
`update_theme`). La pantalla real (pestañas por rol, selectores, vistas) se construye en T5 en adelante.

Módulo ligero a propósito: solo PyQt5 (sin Supabase, red ni base de datos), porque ADA_Nova lo importa
de forma perezosa al crear la página y un fallo aquí no debe impedir que la app arranque.
"""
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget


class Metas2027Widget(QWidget):
    """Página «Metas 2027» (marcador). Rol y tema los fija la ventana principal."""

    def __init__(self, main_app=None, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self.is_dark_mode = getattr(main_app, "is_dark_mode", False) is True
        # Administrador = Modo Guerrero/Facilitador de ADA_Nova; se mantiene con actualizar_modo_facilitador.
        self.modo_guerrero_activo = getattr(main_app, "modo_guerrero_activo", False) is True
        self.refrescos = 0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 30, 30, 30)
        layout.setSpacing(8)

        self.lbl_titulo = QLabel("Metas 2027")
        self.lbl_titulo.setObjectName("Metas2027Titulo")
        self.lbl_construccion = QLabel("Esta sección está en construcción.")
        self.lbl_construccion.setObjectName("Metas2027Aviso")
        layout.addWidget(self.lbl_titulo)
        layout.addWidget(self.lbl_construccion)
        layout.addStretch(1)

        self.update_theme(self.is_dark_mode)

    def refrescar(self):
        """Se llama cada vez que la página se muestra (el contenido real llega en T5+)."""
        self.refrescos += 1

    def actualizar_modo_facilitador(self, activo: bool):
        """ADA_Nova avisa aquí al activar/desactivar el Modo Guerrero."""
        self.modo_guerrero_activo = activo is True

    def update_theme(self, is_dark: bool):
        """Colores del marcador según tema claro/oscuro (misma paleta que el Informe)."""
        self.is_dark_mode = bool(is_dark)
        texto = "#f8fafc" if self.is_dark_mode else "#0f172a"
        sub = "#94a3b8" if self.is_dark_mode else "#475569"
        self.setStyleSheet(
            f"QLabel#Metas2027Titulo {{ color: {texto}; font-size: 24px; font-weight: bold; }}"
            f"QLabel#Metas2027Aviso {{ color: {sub}; font-size: 14px; }}"
        )

    def showEvent(self, event):
        super().showEvent(event)
        self.refrescar()
