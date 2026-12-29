"""Metas 2027 · Etapa 2 (T5): cascarón de la pantalla «Metas 2027» (S5, S6, S14).

Qué hace este módulo
--------------------
* Encabezado: título, subtítulo (la Infoplaza cargada o «Modo Guerrero · todas las Infoplazas»), el aviso
  del máximo posible (D1) y los selectores: mes (pestañas «Mi cumplimiento», «Vista nacional» y «Detalle
  por Infoplaza») e Infoplaza (solo «Detalle por Infoplaza»).
* Pestañas según el rol (S5): Dinamizador «Mi cumplimiento», «Histórico 2025–2026», «Reglas y datos»;
  Modo Guerrero/Facilitador «Vista nacional», «Detalle por Infoplaza», «Acumulado», «Histórico 2025–2026»,
  «Reglas y datos». Al cambiar de rol se reconstruyen y, si la pestaña actual ya no existe, se va a la primera.
* Carga de datos en segundo plano con los hilos de `metas2027_datos` (T2): lo propio (Infoplaza cargada) lee
  del cuatrimestre local (D14) y baja el resto de Supabase; cualquier otra Infoplaza y lo nacional, solo de
  Supabase. La UI nunca espera: cada pestaña muestra cargando / vacío / error (con «Reintentar») o su vista.
* Solo lee. Nada de este módulo escribe en la nube.

Cómo se enchufan T6-T10
-----------------------
Cada pestaña tiene un método `_render_*` que recibe un `ContextoVista` y devuelve el `QWidget` que será el
cuerpo de la pestaña (el cascarón lo coloca, reemplaza el anterior y vuelve a llamarlo al cambiar mes,
Infoplaza, datos o tema). Hoy devuelven un marcador «en construcción»:

    _render_mi_cumplimiento(ctx)      T6 (rol Dinamizador)      ctx.registros = registros de la Infoplaza
    _render_detalle_infoplaza(ctx)    T6 (rol Guerrero)         ídem, de la Infoplaza elegida
    _render_vista_nacional(ctx)       T7                        ctx.nacional = DatosNacionales
    _render_acumulado(ctx)            T8                        ídem
    _render_historico(ctx)            T9 (carga con `cargar_historico`, no la hace el cascarón)
    _render_reglas(ctx)               T10

API pública para las vistas: `mes_seleccionado()`, `infoplaza_seleccionada()`, `abrir_detalle_infoplaza(n)`,
`seleccionar_pestana(clave)`, `claves_pestanas()`, `pestana_actual()`, `estado_pestana(clave)`.

Módulo ligero a propósito: solo PyQt5 y las reglas puras. `metas2027_datos` (que trae el cliente de la nube)
se importa de forma perezosa al pedir datos: un fallo ahí se ve como un error en la pestaña y no impide que
ADA_Nova arranque.
"""
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from datetime import date
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt5.QtCore import QObject, QPoint, Qt, QThread, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QFont, QPainter, QPixmap, QPolygon
from PyQt5.QtWidgets import (
    QComboBox, QCompleter, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy,
    QStackedLayout, QTabWidget, QVBoxLayout, QWidget)

import metas2027_evaluacion as evaluacion
import metas2027_reglas as reglas

VIGENCIA_REMOTO = 300.0     # s: lo bajado de la nube (nacional / otra Infoplaza) se reutiliza al volver a mostrar la página
ALTO_CONTROL = 38

TITULOS_PESTANA = {
    "nac": "Vista nacional",
    "ip": "Detalle por Infoplaza",
    "mes": "Mi cumplimiento",
    "acu": "Acumulado",
    "hist": "Histórico 2025–2026",
    "reglas": "Reglas y datos",
}
PESTANAS_DINAMIZADOR = ("mes", "acu", "hist", "reglas")  # L11: Acumulado also for the Dinamizador
PESTANAS_GUERRERO = ("nac", "ip", "acu", "hist", "reglas")
PESTANAS_CON_MES = ("mes", "nac", "ip")          # S6: dónde se muestra el selector de mes
RENDERIZADORES = {
    "mes": "_render_mi_cumplimiento",
    "ip": "_render_detalle_infoplaza",
    "nac": "_render_vista_nacional",
    "acu": "_render_acumulado",
    "hist": "_render_historico",
    "reglas": "_render_reglas",
}
TEXTO_SIN_INFOPLAZA = "No se pudo identificar la Infoplaza"
TEXTO_SIN_INICIO = "Metas 2027 se evalúa desde septiembre 2026."
TEXTO_GUERRERO = "Modo Guerrero · todas las Infoplazas"
_ESTADOS_INVALIDOS = ("Esperando Sincronización...", "Cargando...", "Sin datos", "Error", "--")


def hoy_actual() -> date:
    """Fecha de hoy; los tests la reemplazan para que los meses sean deterministas."""
    return date.today()


def _reloj() -> float:
    """Reloj monotónico (s); los tests lo reemplazan para probar la vigencia de lo descargado."""
    return time.monotonic()


def _datos():
    """`metas2027_datos` (T2), importado al pedir datos; los tests lo reemplazan por un doble."""
    import metas2027_datos
    return metas2027_datos


def _entero(valor: Any) -> Optional[int]:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Paleta (la del Informe Cuatrimestral: barra compacta, tipografía 14-15 px, controles de 38 px)
# ---------------------------------------------------------------------------
def paleta(oscuro: bool) -> Dict[str, str]:
    if oscuro:
        return dict(fondo_tarjeta="#1e293b", borde="#334155", texto="#f8fafc", mute="#94a3b8", cian="#38bdf8",
                    campo="#0f172a", borde_campo="#475569", pestana="#0f172a", pestana_hover="#1b2a45",
                    aviso="#fbbf24", aviso_fondo="#2e2714", aviso_borde="#6b5520", error="#f87171",
                    error_fondo="#3a1d1d", ok="#34d399", seleccion="#123a55", boton="#0f9d6e", boton_texto="#ffffff")
    return dict(fondo_tarjeta="#ffffff", borde="#cbd5e1", texto="#0f172a", mute="#475569", cian="#0284c7",
                campo="#ffffff", borde_campo="#94a3b8", pestana="#f1f5f9", pestana_hover="#e2e8f0",
                aviso="#b45309", aviso_fondo="#fef3c7", aviso_borde="#fcd34d", error="#b91c1c",
                error_fondo="#fee2e2", ok="#059669", seleccion="#bae6fd", boton="#059669", boton_texto="#ffffff")


def hoja_de_estilo(p: Dict[str, str]) -> str:
    return f"""
    QFrame#M27Barra {{ background: {p['fondo_tarjeta']}; border: 1px solid {p['borde']}; border-radius: 12px; }}
    QFrame#M27Barra QLabel {{ background: transparent; }}
    QLabel#M27Titulo {{ color: {p['texto']}; font-size: 20px; font-weight: bold; }}
    QLabel#M27Subtitulo {{ color: {p['cian']}; font-size: 14px; font-weight: bold; }}
    QLabel#M27Etiqueta {{ color: {p['mute']}; font-size: 12px; font-weight: bold; }}
    QLabel#M27Aviso {{ color: {p['aviso']}; background: {p['aviso_fondo']}; border: 1px solid {p['aviso_borde']};
        border-radius: 8px; padding: 7px 14px; font-size: 14px; font-weight: 600; }}
    QComboBox {{ background: {p['campo']}; color: {p['texto']}; border: 1px solid {p['borde_campo']};
        border-radius: 8px; padding: 0 12px; font-size: 14px; font-weight: 600; min-height: {ALTO_CONTROL - 2}px; }}
    QComboBox QAbstractItemView {{ background: {p['campo']}; color: {p['texto']};
        selection-background-color: {p['seleccion']}; selection-color: {p['texto']}; font-size: 14px; }}
    QTabWidget::pane {{ border: 1px solid {p['borde']}; background: {p['fondo_tarjeta']};
        border-radius: 12px; border-top-left-radius: 0; top: -1px; }}
    QTabBar::tab {{ font-size: 14px; font-weight: bold; padding: 8px 16px; margin-right: 4px;
        background: {p['pestana']}; color: {p['mute']}; border: 1px solid {p['borde']}; border-bottom: none;
        border-top-left-radius: 8px; border-top-right-radius: 8px; }}
    QTabBar::tab:selected {{ background: {p['fondo_tarjeta']}; color: {p['cian']}; border-bottom: 3px solid {p['cian']}; }}
    QTabBar::tab:hover:!selected {{ background: {p['pestana_hover']}; color: {p['texto']}; }}
    QWidget#M27Pagina {{ background: transparent; }}
    QLabel#M27EstadoTexto {{ color: {p['mute']}; font-size: 15px; }}
    QLabel#M27EstadoError {{ color: {p['error']}; background: {p['error_fondo']}; border-radius: 8px;
        padding: 10px 16px; font-size: 15px; font-weight: 600; }}
    QProgressBar#M27Progreso {{ background: {p['pestana']}; border: none; border-radius: 3px; max-height: 6px; min-width: 260px; }}
    QProgressBar#M27Progreso::chunk {{ background: {p['cian']}; border-radius: 3px; }}
    QPushButton#M27Reintentar {{ background: {p['boton']}; color: {p['boton_texto']}; border: none; border-radius: 8px;
        padding: 0 20px; font-size: 14px; font-weight: bold; min-height: {ALTO_CONTROL}px; }}
    QLabel#M27MarcadorTitulo {{ color: {p['texto']}; font-size: 17px; font-weight: bold; background: transparent; }}
    QLabel#M27MarcadorTexto {{ color: {p['mute']}; font-size: 14px; background: transparent; }}
    QLabel#M27MarcadorDatos {{ color: {p['cian']}; font-size: 14px; font-weight: 600; background: transparent; }}
    """


def _ruta_flecha(color: str) -> Optional[str]:
    """PNG de una flecha ▾ del color dado para los selectores con borde propio; None si no se puede crear.

    Con un `QComboBox` de borde propio Qt no dibuja bien su flecha: se genera una vez en la carpeta temporal
    del sistema (igual que el Informe) y el estilo la usa con `image: url(...)`.
    """
    try:
        ruta = Path(tempfile.gettempdir()) / "ada_nova_ui" / f"flecha_abajo_{color.lstrip('#')}.png"
        if not ruta.exists():
            ruta.parent.mkdir(parents=True, exist_ok=True)
            pixmap = QPixmap(12, 8)
            pixmap.fill(Qt.transparent)
            pintor = QPainter(pixmap)
            pintor.setRenderHint(QPainter.Antialiasing)
            pintor.setPen(Qt.NoPen)
            pintor.setBrush(QColor(color))
            pintor.drawPolygon(QPolygon([QPoint(1, 2), QPoint(11, 2), QPoint(6, 7)]))
            pintor.end()
            if not pixmap.save(str(ruta)):
                return None
        return ruta.as_posix()
    except Exception:
        return None


def estilo_flecha_combo(color: str) -> str:
    abajo = _ruta_flecha(color)
    if not abajo:
        return ""
    return f"""
    QComboBox {{ padding-right: 30px; }}
    QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px;
        border: none; background: transparent; }}
    QComboBox::down-arrow {{ image: url({abajo}); width: 12px; height: 8px; }}
    """


# ---------------------------------------------------------------------------
# Contexto que recibe cada vista
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ContextoVista:
    """Todo lo que T6-T10 necesitan para pintar una pestaña (solo lectura)."""
    clave: str                                  # «mes», «ip», «nac», «acu», «hist» o «reglas»
    hoy: date
    mes: Optional[Tuple[int, int]]              # (año, mes) elegido; None si aún no hay meses evaluados
    es_guerrero: bool
    oscuro: bool
    paleta: Dict[str, str]
    infoplaza: Optional[Dict[str, Any]] = None  # {"numero", "nombre", "regional"} (nombre/regional vacíos hasta que baje el catálogo)
    registros: Optional[Dict[str, List[Dict[str, Any]]]] = None   # forma de T1 de esa Infoplaza (sep 2026 → hoy)
    nacional: Optional[Any] = None              # `metas2027_datos.DatosNacionales`
    catalogo: Sequence[Dict[str, Any]] = ()     # [{"numero", "nombre", "regional", "cerrada"}]


# ---------------------------------------------------------------------------
# Hilos y fuentes de datos
# ---------------------------------------------------------------------------
class CatalogoThread(QThread):
    """Catálogo de Infoplazas (nombre y regional) en segundo plano; emite (lista | None, error)."""
    datos_listos = pyqtSignal(object, str)

    def run(self):
        try:
            lista, error = _datos().catalogo_infoplazas()
            if error:
                self.datos_listos.emit(None, str(error))
            else:
                self.datos_listos.emit(list(lista), "")
        except Exception as exc:
            self.datos_listos.emit(None, str(exc) or exc.__class__.__name__)


class _Receptor(QObject):
    """Recibe la señal de un hilo en el hilo de la UI y la pasa a una función."""

    def __init__(self, funcion, parent=None):
        super().__init__(parent)
        self._funcion = funcion

    @pyqtSlot(object, str)
    def recibir(self, datos, error):
        self._funcion(datos, error)


class _Fuente:
    """Estado de una descarga: idle | cargando | listo | error, con su hilo mientras corre."""

    def __init__(self):
        self.estado = "idle"
        self.datos = None
        self.error = ""
        self.hilo = None
        self.receptor = None
        self.momento = 0.0


# ---------------------------------------------------------------------------
# Página de una pestaña: estados (cargando / vacío / error) o el cuerpo que pinta la vista
# ---------------------------------------------------------------------------
class _PaginaPestana(QWidget):
    reintentar_solicitado = pyqtSignal(str)

    def __init__(self, clave: str, parent=None):
        super().__init__(parent)
        self.setObjectName("M27Pagina")
        self.clave = clave
        self.estado = "cargando"
        self.texto = ""
        self._cuerpo: Optional[QWidget] = None

        self._apilado = QStackedLayout(self)
        self._apilado.setContentsMargins(0, 0, 0, 0)

        panel = QWidget()
        caja = QVBoxLayout(panel)
        caja.setContentsMargins(24, 24, 24, 24)
        caja.setSpacing(14)
        caja.addStretch(2)
        self.lbl_estado = QLabel()
        self.lbl_estado.setAlignment(Qt.AlignCenter)
        self.lbl_estado.setWordWrap(True)
        self.lbl_estado.setFixedWidth(620)     # ancho fijo: un QLabel con salto de línea centrado no calcula bien su alto
        self.progreso = QProgressBar()
        self.progreso.setObjectName("M27Progreso")
        self.progreso.setRange(0, 0)
        self.progreso.setTextVisible(False)
        self.btn_reintentar = QPushButton("Reintentar")
        self.btn_reintentar.setObjectName("M27Reintentar")
        self.btn_reintentar.setCursor(Qt.PointingHandCursor)
        self.btn_reintentar.clicked.connect(lambda: self.reintentar_solicitado.emit(self.clave))
        caja.addWidget(self.lbl_estado, 0, Qt.AlignCenter)
        caja.addWidget(self.progreso, 0, Qt.AlignCenter)
        caja.addWidget(self.btn_reintentar, 0, Qt.AlignCenter)
        caja.addStretch(3)
        self._apilado.addWidget(panel)

        self._contenedor = QWidget()
        self._caja_cuerpo = QVBoxLayout(self._contenedor)
        self._caja_cuerpo.setContentsMargins(0, 0, 0, 0)
        self._apilado.addWidget(self._contenedor)
        self.mostrar_estado("cargando", "Cargando…")

    def mostrar_estado(self, estado: str, texto: str):
        self.estado, self.texto = estado, texto
        self.lbl_estado.setText(texto)
        self.lbl_estado.setObjectName("M27EstadoError" if estado == "error" else "M27EstadoTexto")
        self.lbl_estado.style().unpolish(self.lbl_estado)
        self.lbl_estado.style().polish(self.lbl_estado)
        self.progreso.setVisible(estado == "cargando")
        self.btn_reintentar.setVisible(estado == "error")
        self._apilado.setCurrentIndex(0)

    def mostrar_contenido(self, cuerpo: QWidget):
        anterior = self._cuerpo
        if anterior is not None and anterior is not cuerpo:
            self._caja_cuerpo.removeWidget(anterior)
            anterior.setParent(None)
            anterior.deleteLater()
        self._cuerpo = cuerpo
        self._caja_cuerpo.addWidget(cuerpo)
        self.estado, self.texto = "contenido", ""
        self._apilado.setCurrentIndex(1)

    def cuerpo(self) -> Optional[QWidget]:
        return self._cuerpo


# ---------------------------------------------------------------------------
# Widget principal
# ---------------------------------------------------------------------------
class Metas2027Widget(QWidget):
    """Página «Metas 2027». El rol y el tema los fija la ventana principal (como en el Informe)."""

    def __init__(self, main_app=None, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self.is_dark_mode = getattr(main_app, "is_dark_mode", False) is True
        # Administrador = Modo Guerrero/Facilitador de ADA_Nova; se mantiene con actualizar_modo_facilitador.
        self.modo_guerrero_activo = getattr(main_app, "modo_guerrero_activo", False) is True
        self.refrescos = 0
        self._hoy = hoy_actual()
        self._meses: List[Tuple[int, int]] = []
        self._mes_sel: Optional[Tuple[int, int]] = None
        self._mes_en_curso: Optional[Tuple[int, int]] = None
        self._infoplaza_sel: Optional[int] = None
        self._fuentes: Dict[Tuple, _Fuente] = {}
        self._paginas: Dict[str, _PaginaPestana] = {}

        self._construir()
        self._reconstruir_meses()
        self._reconstruir_pestanas()
        self._actualizar_encabezado()
        self.update_theme(self.is_dark_mode)

    # ----- construcción -----
    def _construir(self):
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(18, 12, 18, 14)
        raiz.setSpacing(8)

        self.barra = QFrame()
        self.barra.setObjectName("M27Barra")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(16, 10, 16, 10)
        fila.setSpacing(18)
        titulos = QVBoxLayout()
        titulos.setSpacing(3)
        self.lbl_titulo = QLabel("Metas 2027")
        self.lbl_titulo.setObjectName("M27Titulo")
        self.lbl_subtitulo = QLabel()
        self.lbl_subtitulo.setObjectName("M27Subtitulo")
        titulos.addWidget(self.lbl_titulo)
        titulos.addWidget(self.lbl_subtitulo)
        fila.addLayout(titulos)
        fila.addStretch(1)

        self.combo_infoplaza = QComboBox()
        self.combo_infoplaza.setEditable(True)
        self.combo_infoplaza.setInsertPolicy(QComboBox.NoInsert)
        self.combo_infoplaza.setMinimumWidth(340)
        completador = QCompleter(self.combo_infoplaza.model(), self.combo_infoplaza)
        completador.setCaseSensitivity(Qt.CaseInsensitive)
        completador.setFilterMode(Qt.MatchContains)
        self.combo_infoplaza.setCompleter(completador)
        self.combo_infoplaza.currentIndexChanged.connect(self._al_elegir_infoplaza)
        self.caja_infoplaza = self._con_etiqueta("INFOPLAZA", self.combo_infoplaza)
        fila.addWidget(self.caja_infoplaza)

        self.combo_mes = QComboBox()
        self.combo_mes.setMinimumWidth(210)
        self.combo_mes.currentIndexChanged.connect(self._al_elegir_mes)
        self.caja_mes = self._con_etiqueta("MES", self.combo_mes)
        fila.addWidget(self.caja_mes)
        raiz.addWidget(self.barra)

        fila_aviso = QHBoxLayout()
        self.lbl_aviso = QLabel(evaluacion.AVISO_MAXIMO)
        self.lbl_aviso.setObjectName("M27Aviso")
        fila_aviso.addWidget(self.lbl_aviso)
        fila_aviso.addStretch(1)
        raiz.addLayout(fila_aviso)

        self.tabs = QTabWidget()
        # Un QTabBar mide cada pestaña con SU fuente, no con la de la hoja de estilos: sin esto el texto en
        # negrita recorta su primera letra (mismo arreglo que el Informe).
        fuente_pestanas = QFont(self.tabs.tabBar().font())
        fuente_pestanas.setPixelSize(14)
        fuente_pestanas.setBold(True)
        self.tabs.tabBar().setFont(fuente_pestanas)
        self.tabs.tabBar().setElideMode(Qt.ElideNone)
        self.tabs.currentChanged.connect(self._al_cambiar_pestana)
        raiz.addWidget(self.tabs, 1)

        for clave in TITULOS_PESTANA:
            pagina = _PaginaPestana(clave)
            pagina.reintentar_solicitado.connect(self._reintentar)
            self._paginas[clave] = pagina

    @staticmethod
    def _con_etiqueta(texto: str, combo: QComboBox) -> QWidget:
        caja = QWidget()
        fila = QHBoxLayout(caja)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(8)
        etiqueta = QLabel(texto)
        etiqueta.setObjectName("M27Etiqueta")
        combo.setFixedHeight(ALTO_CONTROL)
        fila.addWidget(etiqueta)
        fila.addWidget(combo)
        return caja

    # ----- API que usa ADA_Nova -----
    def refrescar(self):
        """Se llama cada vez que la página se muestra: actualiza meses y pide los datos que hagan falta."""
        self.refrescos += 1
        self._hoy = hoy_actual()
        self._reconstruir_meses()
        self._actualizar_encabezado()
        self._cargar_pestana_actual("refresco")
        self._render_actual()

    def actualizar_modo_facilitador(self, activo: bool):
        """ADA_Nova avisa aquí al activar/desactivar el Modo Guerrero: se reconstruyen las pestañas (S5)."""
        nuevo = activo is True
        cambio = nuevo != self.modo_guerrero_activo
        self.modo_guerrero_activo = nuevo
        if not cambio:
            return
        self._reconstruir_pestanas()
        self._actualizar_encabezado()
        if self.isVisible():
            self._cargar_pestana_actual()
        self._render_actual()

    def update_theme(self, is_dark: bool):
        """Colores de toda la página según tema claro/oscuro (misma paleta que el Informe)."""
        self.is_dark_mode = bool(is_dark)
        p = paleta(self.is_dark_mode)
        self.setStyleSheet(hoja_de_estilo(p) + estilo_flecha_combo(p['mute']))
        self._render_actual()

    def showEvent(self, event):
        super().showEvent(event)
        self.refrescar()

    # ----- API para las vistas -----
    def claves_pestanas(self) -> List[str]:
        return [self.tabs.widget(i).clave for i in range(self.tabs.count())]

    def pestana_actual(self) -> Optional[str]:
        pagina = self.tabs.currentWidget()
        return pagina.clave if pagina is not None else None

    def seleccionar_pestana(self, clave: str):
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).clave == clave:
                self.tabs.setCurrentIndex(i)
                return

    def pagina(self, clave: str) -> _PaginaPestana:
        return self._paginas[clave]

    def estado_pestana(self, clave: str) -> Tuple[str, str]:
        """(«cargando» | «vacio» | «error» | «contenido», texto del estado) de una pestaña."""
        pagina = self._paginas[clave]
        return pagina.estado, pagina.texto

    def mes_seleccionado(self) -> Optional[Tuple[int, int]]:
        return self._mes_sel

    def infoplaza_seleccionada(self) -> Optional[int]:
        return self._infoplaza_sel

    def abrir_detalle_infoplaza(self, numero: int):
        """Abre «Detalle por Infoplaza» con esa Infoplaza (clic en una fila de la vista nacional / acumulado)."""
        numero = _entero(numero)
        if numero is None:
            return
        self._infoplaza_sel = numero
        self._sincronizar_selector_infoplaza()
        self.seleccionar_pestana("ip")
        self._actualizar_vista()

    # ----- Infoplaza cargada en la app -----
    def _infoplaza_id(self) -> Optional[str]:
        """Número de la Infoplaza cargada, como la resuelve el Informe: usuario de la app y, si no, la del Informe."""
        usuario = getattr(self.main_app, "current_username", None)
        if isinstance(usuario, str) and usuario and not any(e in usuario for e in _ESTADOS_INVALIDOS):
            coincide = re.match(r"^(\d+)", usuario)
            if coincide:
                return coincide.group(1)
        del_informe = getattr(getattr(self.main_app, "tab_informe_cuatrimestral", None), "infoplaza_id", None)
        if isinstance(del_informe, (str, int)) and re.fullmatch(r"\d+", str(del_informe).strip()):
            return str(del_informe).strip()
        return None

    def _numero_propio(self) -> Optional[int]:
        return _entero(self._infoplaza_id())

    def _info(self, numero: Optional[int]) -> Optional[Dict[str, Any]]:
        """{"numero", "nombre", "regional"} de una Infoplaza (nombre y regional vacíos si el catálogo aún no baja)."""
        if numero is None:
            return None
        for info in self._catalogo():
            if _entero(info.get("numero")) == numero:
                return {"numero": numero, "nombre": info.get("nombre") or "", "regional": info.get("regional") or ""}
        return {"numero": numero, "nombre": "", "regional": ""}

    def _catalogo(self) -> List[Dict[str, Any]]:
        fuente = self._fuentes.get(("catalogo",))
        return list(fuente.datos) if fuente is not None and fuente.estado == "listo" and fuente.datos else []

    # ----- encabezado -----
    def _texto_subtitulo(self) -> str:
        if self.modo_guerrero_activo:
            return TEXTO_GUERRERO
        numero = self._numero_propio()
        if numero is None:
            return "Infoplaza no identificada"
        info = self._info(numero)
        partes = [info["nombre"]] if info["nombre"] else []
        partes.append(f"N.º {numero}")
        if info["regional"]:
            partes.append(f"Regional {info['regional']}")
        return " · ".join(partes)

    def _actualizar_encabezado(self):
        self.lbl_subtitulo.setText(self._texto_subtitulo())
        self._sincronizar_selector_infoplaza()
        self._actualizar_selectores_visibles()

    def _actualizar_selectores_visibles(self):
        clave = self.pestana_actual()
        self.caja_mes.setVisible(clave in PESTANAS_CON_MES)
        self.caja_infoplaza.setVisible(clave == "ip")

    # ----- meses (D8: hasta el mes actual) -----
    def _reconstruir_meses(self):
        hoy = self._hoy
        self._meses = evaluacion.meses_hasta(hoy)
        en_curso = (hoy.year, hoy.month) if (hoy.year, hoy.month) in self._meses else None
        cambio_de_mes = en_curso != self._mes_en_curso
        self._mes_en_curso = en_curso
        if self._mes_sel not in self._meses or cambio_de_mes:
            self._mes_sel = en_curso
        self.combo_mes.blockSignals(True)
        self.combo_mes.clear()
        for anio, mes in self._meses:
            self.combo_mes.addItem(evaluacion.etiqueta_mes(anio, mes, hoy), (anio, mes))
        if self._mes_sel is not None:
            self.combo_mes.setCurrentIndex(self._meses.index(self._mes_sel))
        self.combo_mes.blockSignals(False)

    def _al_elegir_mes(self, indice: int):
        elegido = self.combo_mes.itemData(indice)
        if elegido is None:
            return
        self._mes_sel = tuple(elegido)
        self._render_actual()

    # ----- selector de Infoplaza (solo «Detalle por Infoplaza») -----
    def _sincronizar_selector_infoplaza(self):
        catalogo = []
        for info in self._catalogo():
            numero = _entero(info.get("numero"))
            if numero is not None:
                nombre = info.get("nombre") or f"Infoplaza {numero}"
                regional = info.get("regional") or ""
                catalogo.append((nombre.casefold(), numero, f"{nombre} — {regional}" if regional else nombre))
        catalogo.sort()
        numeros = [n for _, n, _ in catalogo]
        if self._infoplaza_sel not in numeros:
            propio = self._numero_propio()
            self._infoplaza_sel = propio if propio in numeros else (numeros[0] if numeros else None)
        combo = self.combo_infoplaza
        combo.blockSignals(True)
        combo.clear()
        for _, numero, etiqueta in catalogo:
            combo.addItem(etiqueta, numero)
        if self._infoplaza_sel is not None:
            combo.setCurrentIndex(numeros.index(self._infoplaza_sel))
        combo.blockSignals(False)

    def _al_elegir_infoplaza(self, indice: int):
        numero = _entero(self.combo_infoplaza.itemData(indice))
        if numero is None:
            return
        self._infoplaza_sel = numero
        self._actualizar_vista()

    # ----- pestañas por rol (S5) -----
    def _reconstruir_pestanas(self):
        previa = self.pestana_actual()
        claves = PESTANAS_GUERRERO if self.modo_guerrero_activo else PESTANAS_DINAMIZADOR
        self.tabs.blockSignals(True)
        while self.tabs.count():
            self.tabs.removeTab(0)
        for clave in claves:
            self.tabs.addTab(self._paginas[clave], TITULOS_PESTANA[clave])
        self.tabs.setCurrentIndex(claves.index(previa) if previa in claves else 0)
        self.tabs.blockSignals(False)
        self._actualizar_selectores_visibles()

    def _al_cambiar_pestana(self, _indice: int):
        self._actualizar_selectores_visibles()
        self._actualizar_vista()

    def _actualizar_vista(self):
        """Pide lo que falte para la pestaña actual y la pinta."""
        self._cargar_pestana_actual()
        self._render_actual()

    # ----- fuentes de datos -----
    def _fuentes_de(self, clave: str) -> List[Tuple]:
        """Fuentes de las que depende el cuerpo de una pestaña."""
        if clave == "acu" and not self.modo_guerrero_activo:
            clave = "mes"  # the Dinamizador's Acumulado covers only its own Infoplaza
        if clave in ("nac", "acu"):
            return [("nacional",)]
        if clave == "mes":
            numero = self._numero_propio()
            return [("infoplaza", numero)] if numero is not None else []
        if clave == "ip":
            fuentes: List[Tuple] = [("catalogo",)]
            if self._infoplaza_sel is not None:
                fuentes.append(("infoplaza", self._infoplaza_sel))
            return fuentes
        return []

    def _fuentes_a_cargar(self, clave: str) -> List[Tuple]:
        fuentes = self._fuentes_de(clave)
        # El nombre y la regional del subtítulo del Dinamizador salen del catálogo.
        if not self.modo_guerrero_activo and self._numero_propio() is not None and ("catalogo",) not in fuentes:
            fuentes.append(("catalogo",))
        return fuentes if self._meses else []

    def _cargar_pestana_actual(self, modo: str = "pestana"):
        clave = self.pestana_actual()
        if clave is None:
            return
        for llave in self._fuentes_a_cargar(clave):
            self._cargar(llave, modo)

    def _reintentar(self, clave: str):
        self._cargar_pestana_actual("reintento")
        self._render_actual()

    def _es_propia(self, llave: Tuple) -> bool:
        return llave[0] == "infoplaza" and llave[1] == self._numero_propio()

    def _hay_que_cargar(self, llave: Tuple, fuente: _Fuente, modo: str) -> bool:
        """Modos: «pestana» (solo lo que nunca se pidió), «reintento» (también lo que falló) y «refresco»
        (al mostrar la página: además lo propio y lo remoto caducado)."""
        if fuente.hilo is not None:
            return False                                     # ya hay una descarga en curso: no se duplica
        if fuente.estado == "idle":
            return True
        if fuente.estado == "error":
            return modo != "pestana"                         # cambiar de pestaña no reintenta solo un error
        if modo != "refresco":
            return False
        if llave[0] == "catalogo":
            return False
        if self._es_propia(llave):
            return True                                      # puede haber ediciones nuevas en el Informe
        return _reloj() - fuente.momento > VIGENCIA_REMOTO

    def _locales_de(self, numero: int):
        """{(año, cuatrimestre): registros locales} solo para la Infoplaza cargada (D14); None para las demás."""
        if numero != self._numero_propio():
            return None
        try:
            periodo = self._periodo_local()
            if periodo is None:
                return None
            return {periodo: _datos().registros_locales(numero, *periodo)}
        except Exception:
            return None                                      # sin lectura local: ese período baja de la nube

    def _periodo_local(self) -> Optional[Tuple[int, int]]:
        """Cuatrimestre que sale de las tablas locales: el que muestra el Informe si está en rango; si no, el del mes actual."""
        periodos: List[Tuple[int, int]] = []
        for anio, mes in self._meses:
            par = (anio, reglas.cuatrimestre_de_mes(mes))
            if par not in periodos:
                periodos.append(par)
        informe = getattr(self.main_app, "tab_informe_cuatrimestral", None)
        elegido = (getattr(informe, "current_anio", None), getattr(informe, "current_cuatrimestre", None))
        if elegido in periodos:
            return elegido
        return periodos[-1] if periodos else None

    def _crear_hilo(self, llave: Tuple):
        if llave[0] == "catalogo":
            return CatalogoThread(parent=self)
        datos = _datos()
        if llave[0] == "nacional":
            return datos.CargaNacionalThread(self._hoy, parent=self)
        return datos.CargaInfoplazaThread(llave[1], self._hoy, self._locales_de(llave[1]), parent=self)

    def _cargar(self, llave: Tuple, modo: str = "pestana"):
        fuente = self._fuentes.setdefault(llave, _Fuente())
        if not self._hay_que_cargar(llave, fuente, modo):
            return
        try:
            hilo = self._crear_hilo(llave)
            receptor = _Receptor(lambda datos, error, l=llave, h=hilo: self._al_llegar(l, h, datos, error), self)
            hilo.datos_listos.connect(receptor.recibir)
            terminado = getattr(hilo, "finished", None)
            if terminado is not None:
                terminado.connect(hilo.deleteLater)
        except Exception as exc:
            fuente.estado, fuente.datos, fuente.error = "error", None, str(exc) or exc.__class__.__name__
            return
        if fuente.estado != "listo":
            fuente.estado = "cargando"                       # con datos previos se siguen viendo mientras llegan los nuevos
        fuente.hilo, fuente.receptor = hilo, receptor
        hilo.start()

    def _al_llegar(self, llave: Tuple, hilo, datos, error: str):
        fuente = self._fuentes.get(llave)
        if fuente is None or fuente.hilo is not hilo:
            return
        fuente.hilo = fuente.receptor = None
        if error or datos is None:
            fuente.estado, fuente.datos, fuente.error = "error", None, error or "sin datos"
        else:
            fuente.estado, fuente.datos, fuente.error, fuente.momento = "listo", datos, "", _reloj()
        self._despues_de_llegar(llave)

    def _despues_de_llegar(self, llegada: Tuple):
        llave = llegada
        # Lo nacional ya trae el catálogo: sirve para el subtítulo y el selector sin otra descarga.
        if llave == ("nacional",):
            fuente = self._fuentes[llave]
            infoplazas = getattr(fuente.datos, "infoplazas", None) if fuente.estado == "listo" else None
            catalogo = self._fuentes.setdefault(("catalogo",), _Fuente())
            if infoplazas and catalogo.estado != "listo" and catalogo.hilo is None:
                catalogo.estado, catalogo.datos, catalogo.error, catalogo.momento = "listo", list(infoplazas), "", _reloj()
                llave = ("catalogo",)
        if llave == ("catalogo",):
            self._actualizar_encabezado()
            if self.pestana_actual() == "ip":
                self._cargar_pestana_actual()                # ya se sabe qué Infoplaza mostrar
                self._render_actual()
                return
        if llegada in self._fuentes_de(self.pestana_actual() or ""):
            self._render_actual()

    # ----- estados y pintado -----
    def _estado_de(self, fuente: Optional[_Fuente], texto_cargando: str) -> Optional[Tuple[str, str]]:
        """(«cargando» | «error», texto) o None si la fuente ya está lista."""
        if fuente is None or fuente.estado in ("idle", "cargando"):
            return "cargando", texto_cargando
        if fuente.estado == "error":
            return "error", f"No se pudieron cargar los datos: {fuente.error}"
        return None

    def _calcular(self, clave: str) -> Tuple[str, str, Optional[ContextoVista]]:
        """(estado, texto, contexto): `contexto` solo cuando hay algo que pintar."""
        propio = self._numero_propio()
        base = dict(clave=clave, hoy=self._hoy, mes=self._mes_sel, es_guerrero=self.modo_guerrero_activo,
                    oscuro=self.is_dark_mode, paleta=paleta(self.is_dark_mode))
        if clave == "reglas":
            return "contenido", "", ContextoVista(**base)
        if clave == "hist":
            if not self.modo_guerrero_activo and propio is None:
                return "vacio", TEXTO_SIN_INFOPLAZA, None
            return "contenido", "", ContextoVista(**base, infoplaza=None if self.modo_guerrero_activo else self._info(propio))
        if not self._meses:
            return "vacio", TEXTO_SIN_INICIO, None
        fuentes = self._fuentes
        if clave == "acu" and not self.modo_guerrero_activo:
            clave = "mes"  # same data as Mi cumplimiento; the tab keeps its own render hook
        if clave in ("nac", "acu"):
            pendiente = self._estado_de(fuentes.get(("nacional",)), "Cargando datos nacionales…")
            if pendiente:
                return (*pendiente, None)
            nacional = fuentes[("nacional",)].datos
            return "contenido", "", ContextoVista(**base, nacional=nacional, catalogo=getattr(nacional, "infoplazas", ()) or ())
        if clave == "mes":
            if propio is None:
                return "vacio", TEXTO_SIN_INFOPLAZA, None
            numero = propio
        else:  # «ip»
            pendiente = self._estado_de(fuentes.get(("catalogo",)), "Cargando el catálogo de Infoplazas…")
            if pendiente:
                return (*pendiente, None)
            if self._infoplaza_sel is None:
                return "vacio", "No hay Infoplazas en el catálogo.", None
            numero = self._infoplaza_sel
        pendiente = self._estado_de(fuentes.get(("infoplaza", numero)), "Cargando datos de Metas 2027…")
        if pendiente:
            return (*pendiente, None)
        return "contenido", "", ContextoVista(**base, infoplaza=self._info(numero),
                                              registros=fuentes[("infoplaza", numero)].datos, catalogo=self._catalogo())

    def _render_actual(self):
        clave = self.pestana_actual()
        if clave is None:
            return
        estado, texto, contexto = self._calcular(clave)
        pagina = self._paginas[clave]
        if estado == "contenido":
            pagina.mostrar_contenido(getattr(self, RENDERIZADORES[clave])(contexto))
        else:
            pagina.mostrar_estado(estado, texto)

    # ----- vistas (T6-T10 las reemplazan; hoy devuelven un marcador) -----
    def _marcador(self, ctx: ContextoVista, resumen: str = "") -> QWidget:
        cuerpo = QWidget()
        caja = QVBoxLayout(cuerpo)
        caja.setContentsMargins(24, 22, 24, 22)
        caja.setSpacing(8)
        titulo = QLabel(TITULOS_PESTANA[ctx.clave])
        titulo.setObjectName("M27MarcadorTitulo")
        texto = QLabel("Esta vista está en construcción.")
        texto.setObjectName("M27MarcadorTexto")
        caja.addWidget(titulo)
        caja.addWidget(texto)
        if resumen:
            datos = QLabel(resumen)
            datos.setObjectName("M27MarcadorDatos")
            datos.setWordWrap(True)
            caja.addWidget(datos)
        caja.addStretch(1)
        return cuerpo

    @staticmethod
    def _resumen_infoplaza(ctx: ContextoVista) -> str:
        info = ctx.infoplaza or {}
        nombre = f"{info.get('nombre')} · " if info.get("nombre") else ""
        registros = ctx.registros or {}
        mes = evaluacion.nombre_mes_anio(*ctx.mes) if ctx.mes else ""
        return (f"{nombre}N.º {info.get('numero')} · {mes} · datos cargados: "
                f"{len(registros.get('capacitaciones', []))} capacitaciones, "
                f"{len(registros.get('virtuales', []))} cursos virtuales, "
                f"{len(registros.get('actividades', []))} actividades")

    @staticmethod
    def _resumen_nacional(ctx: ContextoVista) -> str:
        registros = getattr(ctx.nacional, "registros", {}) or {}
        mes = evaluacion.nombre_mes_anio(*ctx.mes) if ctx.mes else ""
        return f"{mes} · datos cargados: {len(ctx.catalogo)} Infoplazas en el catálogo, {len(registros)} con registros"

    def _render_mi_cumplimiento(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx, self._resumen_infoplaza(ctx))

    def _render_detalle_infoplaza(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx, self._resumen_infoplaza(ctx))

    def _render_vista_nacional(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx, self._resumen_nacional(ctx))

    def _render_acumulado(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx, self._resumen_nacional(ctx))

    def _render_historico(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx)

    def _render_reglas(self, ctx: ContextoVista) -> QWidget:
        return self._marcador(ctx)
