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
* Solo lee. Nada de este módulo escribe en la nube. Lo único que escribe es el .xlsx que el usuario pide con
  «📥 Exportar Excel» (T11, `metas2027_export`, en la carpeta que elija en «Guardar como»).

Cómo se enchufan las vistas (T6-T10)
------------------------------------
Cada pestaña tiene un método `_render_*` que recibe un `ContextoVista` y devuelve el `QWidget` que será el
cuerpo de la pestaña (el cascarón lo coloca, reemplaza el anterior y vuelve a llamarlo al cambiar mes,
Infoplaza, datos o tema). T6, T7, T8, T9 y T10 ya están hechas (`_marcador` queda como último recurso):

    _render_mi_cumplimiento(ctx)      T6 (rol Dinamizador)      ctx.registros = registros de la Infoplaza
    _render_detalle_infoplaza(ctx)    T6 (rol Guerrero)         ídem, de la Infoplaza elegida
                                      Ambas devuelven `VistaCumplimiento` (S7/S8/S9): solo calcula con la API
                                      de `metas2027_evaluacion` sobre `ctx.registros`; no accede a datos.
    _render_vista_nacional(ctx)       T7 (rol Guerrero)        ctx.nacional = DatosNacionales
                                      Devuelve `VistaNacional` (S10): KPI, promedios y ranking (tabla con delegado,
                                      sin widgets por fila); solo calcula con la API de `metas2027_evaluacion`.
    _render_acumulado(ctx)            T8 (S11 + L11)            Guerrero: ctx.nacional → `VistaAcumulado` (rango Desde/Hasta, regional,
                                      KPI y una fila por Infoplaza con un valor por mes); Dinamizador: ctx.registros
                                      → `VistaAcumuladoPropio` (solo su Infoplaza, un mes por fila). Solo calculan
                                      con `acumulado_infoplazas` / `tira_mensual` / `acumulado` de T1.
    _render_historico(ctx)            T9 (S12)  ctx.historico = filas de `metas_historico_2025_2026` (Dinamizador: la suya;
                                      Guerrero: todas) → `VistaHistorico` (resultado de una Infoplaza + cuadro nacional que es el
                                      «Cuadro de Metas» calculado con la copia fija: filtros Regional / Provincia / Buscar, clic en
                                      una fila y «Exportar Metas a Excel»). Se baja una sola vez con `CargaHistoricoThread` (copia
                                      fija: no caduca ni depende del mes).
    _render_reglas(ctx)               T10 (S13)  sin datos ni descargas → `VistaReglas` (solo lectura, igual para los dos roles): tabla
                                      «Reglas y de dónde sale cada dato», «Quién ve qué», «Reglas de cálculo aplicadas», «Cómo se
                                      evalúa cada mes» (con las bandas de color) y «De dónde salen los datos»; todo leído de las
                                      fuentes únicas (`metas2027_reglas`, `metas2027_evaluacion`, `metas2027_datos`) al pintar.

API pública para las vistas: `mes_seleccionado()`, `infoplaza_seleccionada()`, `abrir_detalle_infoplaza(n)`,
`seleccionar_pestana(clave)`, `claves_pestanas()`, `pestana_actual()`, `estado_pestana(clave)`.

Módulo ligero a propósito: solo PyQt5 y las reglas puras. `metas2027_datos` (que trae el cliente de la nube)
se importa de forma perezosa al pedir datos: un fallo ahí se ve como un error en la pestaña y no impide que
ADA_Nova arranque.
"""
import atexit
import re
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt5.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QThread, QTimer, QUrl, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QFontMetrics, QPainter, QPixmap, QPolygon
from PyQt5.QtWidgets import (
    QAbstractItemView, QComboBox, QCompleter, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedLayout, QStyledItemDelegate, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

import metas2027_evaluacion as evaluacion
import metas2027_export as exportacion
import metas2027_reglas as reglas

PRECARGA_RETARDO_INICIO_MS = 3000   # ms: con el Modo Guerrero ya activo al arrancar, la precarga espera a que la ventana esté lista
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


def ahora_actual() -> datetime:
    """Fecha y hora de ahora (la lleva el nombre del archivo del cuadro final); los tests la reemplazan."""
    return datetime.now()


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
                    error_fondo="#3a1d1d", ok="#34d399", seleccion="#123a55", boton="#0f9d6e", boton_texto="#ffffff",
                    interior="#162033", pista="#334155", chip="#334155", fila="#27364d")
    return dict(fondo_tarjeta="#ffffff", borde="#cbd5e1", texto="#0f172a", mute="#475569", cian="#0284c7",
                campo="#ffffff", borde_campo="#94a3b8", pestana="#f1f5f9", pestana_hover="#e2e8f0",
                aviso="#b45309", aviso_fondo="#fef3c7", aviso_borde="#fcd34d", error="#b91c1c",
                error_fondo="#fee2e2", ok="#059669", seleccion="#bae6fd", boton="#059669", boton_texto="#ffffff",
                interior="#f8fafc", pista="#e2e8f0", chip="#e2e8f0", fila="#e2e8f0")


# Colores de las bandas de T1 (verde ≥ 58.5, ámbar ≥ 39.0, rojo debajo; D1). Los del mockup (--ok, --warn, --bad),
# iguales en ambos temas: se leen bien sobre fondo claro y oscuro.
COLORES_BANDA = {"verde": "#10b981", "ambar": "#f59e0b", "rojo": "#ef4444"}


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
    {hoja_de_estilo_cumplimiento(p)}
    {hoja_de_estilo_nacional(p)}
    {hoja_de_estilo_acumulado(p)}
    {hoja_de_estilo_historico(p)}
    {hoja_de_estilo_reglas(p)}
    """


def hoja_de_estilo_reglas(p: Dict[str, str]) -> str:
    """Reglas de «Reglas y datos» (T10): cuadrícula de la tabla, viñetas y chip de estado de cada compromiso."""
    return f"""
    QWidget#M27Cuadricula {{ background: transparent; }}
    QLabel#M27Vineta {{ color: {p['texto']}; font-size: 14px; background: transparent; }}
    QLabel#M27ChipEstado[estado="ok"] {{ color: #ffffff; background: {COLORES_BANDA['verde']}; border-radius: 9px;
        padding: 3px 12px; font-size: 13px; font-weight: bold; }}
    QLabel#M27ChipEstado[estado="pendiente"] {{ color: {p['aviso']}; background: {p['aviso_fondo']};
        border: 1px solid {p['aviso_borde']}; border-radius: 9px; padding: 2px 11px; font-size: 13px; font-weight: 600; }}
    """


def hoja_de_estilo_historico(p: Dict[str, str]) -> str:
    """Reglas de «Histórico 2025–2026» (T9): Infoplaza elegida y chips Sí/No de los reportes mensuales."""
    return f"""
    QLabel#M27HistInfoplaza {{ color: {p['cian']}; font-size: 14px; font-weight: 600; }}
    QLabel#M27ReporteMes {{ color: {p['mute']}; font-size: 12px; }}
    QLabel#M27ChipCongelado[tipo="congelado"] {{ color: {p['cian']}; background: {p['seleccion']}; border-radius: 8px;
        padding: 1px 9px; font-size: 12px; font-weight: bold; }}
    QLabel#M27ReporteChip[reporte="si"] {{ color: #ffffff; background: {COLORES_BANDA['verde']}; border-radius: 9px;
        padding: 3px 12px; font-size: 13px; font-weight: bold; }}
    QLabel#M27ReporteChip[reporte="no"] {{ color: {p['mute']}; background: {p['chip']}; border-radius: 9px;
        padding: 3px 12px; font-size: 13px; font-weight: bold; }}
    QLabel#M27ReporteChip[reporte="na"] {{ color: {p['mute']}; background: transparent; border-radius: 9px;
        padding: 3px 12px; font-size: 13px; }}
    QLabel#M27FiltroEtiqueta {{ color: {p['texto']}; font-size: 14px; font-weight: 600; background: transparent; }}
    QPushButton#M27ExportarCuadro {{ background: #27ae60; color: #ffffff; border: none; border-radius: 8px;
        padding: 0 16px; font-size: 14px; font-weight: bold; min-height: {ALTO_CONTROL - 2}px; }}
    QPushButton#M27ExportarCuadro:hover {{ background: #2ecc71; }}
    QPushButton#M27ExportarCuadro:disabled {{ background: {p['pestana']}; color: {p['mute']}; }}
    QPushButton#M27Limpiar {{ background: transparent; color: #e53e3e; border: 1px solid #e53e3e; border-radius: 8px;
        padding: 0 12px; font-size: 14px; font-weight: bold; min-height: {ALTO_CONTROL - 2}px; }}
    QPushButton#M27Limpiar:hover {{ background: {p['seleccion']}; }}
    """


def hoja_de_estilo_acumulado(p: Dict[str, str]) -> str:
    """Reglas de «Acumulado» (T8): nota informativa del rango."""
    return f"""
    QLabel#M27NotaInfo {{ color: {p['texto']}; background: {p['seleccion']}; border: 1px solid {p['cian']};
        border-radius: 8px; padding: 8px 14px; font-size: 14px; }}
    """


def hoja_de_estilo_nacional(p: Dict[str, str]) -> str:
    """Reglas de «Vista nacional» (T7): tarjetas de KPI, buscador y tabla del ranking."""
    return f"""
    QLabel#M27KpiValor {{ color: {p['texto']}; font-size: 30px; font-weight: bold; }}
    QLabel#M27KpiTitulo {{ color: {p['texto']}; font-size: 14px; font-weight: 600; }}
    QLabel#M27KpiNota {{ color: {p['mute']}; font-size: 12px; }}
    QLabel#M27BandaConteo {{ color: {p['texto']}; font-size: 15px; font-weight: bold; }}
    QLabel#M27BandaRango {{ color: {p['mute']}; font-size: 13px; }}
    QLabel#M27BarraNombre {{ color: {p['texto']}; font-size: 14px; }}
    QLabel#M27BarraValor {{ color: {p['texto']}; font-size: 14px; font-weight: bold; }}
    QLineEdit#M27Buscador {{ background: {p['campo']}; color: {p['texto']}; border: 1px solid {p['borde_campo']};
        border-radius: 8px; padding: 0 12px; font-size: 14px; }}
    QLineEdit#M27Buscador:focus {{ border-color: {p['cian']}; }}
    QPushButton#M27Exportar {{ background: {p['campo']}; color: {p['texto']}; border: 1px solid {p['borde_campo']};
        border-radius: 8px; padding: 0 16px; font-size: 14px; font-weight: bold; min-height: {ALTO_CONTROL - 2}px; }}
    QPushButton#M27Exportar:disabled {{ color: {p['mute']}; border-color: {p['borde']}; }}
    QTableWidget#M27Ranking {{ background: transparent; border: none; outline: 0; }}
    QTableWidget#M27Ranking QHeaderView {{ background: transparent; }}
    QTableWidget#M27Ranking QHeaderView::section {{ background: {p['pestana']}; color: {p['mute']}; border: none;
        border-bottom: 1px solid {p['borde']}; padding: 0 8px; font-size: 13px; font-weight: bold; }}
    """


def hoja_de_estilo_cumplimiento(p: Dict[str, str]) -> str:
    """Reglas de «Mi cumplimiento» / «Detalle por Infoplaza» (T6): tarjetas compactas, letra de 13-15 px."""
    return f"""
    QScrollArea#M27Scroll {{ background: transparent; border: none; }}
    QWidget#M27ScrollInterior {{ background: transparent; }}
    QScrollArea#M27Scroll QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollArea#M27Scroll QScrollBar::handle:vertical {{ background: {p['borde_campo']}; border-radius: 4px; min-height: 30px; }}
    QScrollArea#M27Scroll QScrollBar::add-line:vertical, QScrollArea#M27Scroll QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollArea#M27Scroll QScrollBar::add-page:vertical, QScrollArea#M27Scroll QScrollBar::sub-page:vertical {{ background: transparent; }}
    QFrame#M27Tarjeta {{ background: {p['interior']}; border: 1px solid {p['borde']}; border-radius: 12px; }}
    QFrame#M27Tarjeta QLabel, QFrame#M27Compromiso QLabel, QFrame#M27Mini QLabel, QFrame#M27Columna QLabel
        {{ background: transparent; }}
    QFrame#M27Compromiso {{ background: {p['fondo_tarjeta']}; border: 1px solid {p['borde']}; border-radius: 12px; }}
    QFrame#M27Compromiso:hover {{ border-color: {p['cian']}; }}
    QFrame#M27Compromiso[sel="true"] {{ background: {p['seleccion']}; border: 2px solid {p['cian']}; }}
    QFrame#M27Mini {{ background: {p['fondo_tarjeta']}; border: none; border-radius: 8px; }}
    QFrame#M27Columna {{ background: transparent; border: 1px solid transparent; border-radius: 8px; }}
    QFrame#M27Columna:hover {{ border-color: {p['borde']}; }}
    QFrame#M27Columna[sel="true"] {{ background: {p['seleccion']}; border-color: {p['cian']}; }}
    QFrame#M27Linea {{ background: {p['fila']}; border: none; max-height: 1px; min-height: 1px; }}
    QLabel#M27Total {{ font-size: 36px; font-weight: bold; }}
    QLabel#M27TotalMes {{ color: {p['mute']}; font-size: 14px; font-weight: 600; }}
    QLabel#M27Escala {{ color: {p['mute']}; font-size: 11px; }}
    QLabel#M27MiniTitulo {{ color: {p['mute']}; font-size: 12px; }}
    QLabel#M27MiniValor {{ color: {p['texto']}; font-size: 15px; font-weight: bold; }}
    QLabel#M27CompNombre {{ color: {p['mute']}; font-size: 13px; font-weight: 600; }}
    QLabel#M27CompPuntos {{ color: {p['texto']}; font-size: 19px; font-weight: bold; }}
    QLabel#M27CompPct {{ color: {p['texto']}; font-size: 13px; }}
    QLabel#M27CompEstado {{ color: {p['mute']}; font-size: 13px; }}
    QLabel#M27CompEstado[meta="true"] {{ color: {p['ok']}; font-weight: 600; }}
    QLabel#M27Chip {{ color: {p['texto']}; background: {p['chip']}; border-radius: 8px; padding: 1px 7px;
        font-size: 12px; font-weight: bold; }}
    QLabel#M27ChipPendiente {{ color: {p['aviso']}; background: {p['aviso_fondo']}; border: 1px solid {p['aviso_borde']};
        border-radius: 8px; padding: 2px 9px; font-size: 13px; font-weight: 600; }}
    QLabel#M27ChipPromedio {{ color: {p['cian']}; background: {p['seleccion']}; border-radius: 10px; padding: 3px 12px;
        font-size: 14px; font-weight: 600; }}
    QLabel#M27AvisoSinMes {{ color: {p['aviso']}; background: {p['aviso_fondo']}; border: 1px solid {p['aviso_borde']};
        border-radius: 8px; padding: 5px 12px; font-size: 14px; font-weight: 600; }}
    QLabel#M27TarjetaTitulo {{ color: {p['texto']}; font-size: 16px; font-weight: bold; }}
    QLabel#M27TarjetaNota {{ color: {p['mute']}; font-size: 13px; }}
    QLabel#M27Encabezado {{ color: {p['mute']}; font-size: 13px; font-weight: bold; }}
    QLabel#M27Celda {{ color: {p['texto']}; font-size: 14px; }}
    QLabel#M27CeldaPuntos {{ color: {p['texto']}; font-size: 15px; font-weight: bold; }}
    QLabel#M27Vacio {{ color: {p['mute']}; font-size: 15px; }}
    QLabel#M27ColumnaValor {{ color: {p['texto']}; font-size: 12px; font-weight: 600; }}
    QLabel#M27ColumnaEtiqueta {{ color: {p['mute']}; font-size: 12px; }}
    QFrame#M27Columna[sel="true"] QLabel#M27ColumnaEtiqueta {{ color: {p['cian']}; font-weight: bold; }}
    QPushButton#M27Enlace {{ color: {p['cian']}; background: transparent; border: none; font-size: 14px;
        font-weight: bold; padding: 2px 6px; }}
    QPushButton#M27Enlace:hover {{ text-decoration: underline; }}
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
    historico: Optional[List[Dict[str, Any]]] = None   # filas de `metas_historico_2025_2026` (la propia, o todas en Modo Guerrero)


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


# Hilos de descarga en curso. Un QThread hijo del widget se destruye con él: si el widget se cierra o se libera mientras la
# descarga sigue, Qt aborta el proceso («QThread: Destroyed while thread is still running»). Por eso los hilos no son
# hijos del widget: este conjunto los mantiene vivos hasta que terminan (el resultado de uno huérfano se descarta, porque
# su `_Receptor` sí muere con el widget) y `_esperar_hilos` los espera al salir del intérprete.
_HILOS_VIVOS: set = set()
ESPERA_HILOS_MS = 15000


class _Liberador(QObject):
    """Vive en el hilo de la UI: suelta la referencia de un hilo ya terminado (nunca desde el propio hilo)."""

    @pyqtSlot()
    def liberar(self):
        hilo = self.sender()
        if isinstance(hilo, QThread):
            hilo.wait()                  # ya emitió `finished`: la espera es inmediata y garantiza que dejó de correr
            _HILOS_VIVOS.discard(hilo)


_liberador: Optional[_Liberador] = None


def _retener_hilo(hilo) -> None:
    """Mantiene `hilo` (un QThread real) referenciado hasta que termine; los dobles de prueba no son QThread."""
    global _liberador
    if not isinstance(hilo, QThread):
        return
    if _liberador is None:
        _liberador = _Liberador()
    _HILOS_VIVOS.add(hilo)
    hilo.finished.connect(_liberador.liberar)


def _esperar_hilos() -> None:
    for hilo in list(_HILOS_VIVOS):
        try:
            if hilo.isRunning():
                hilo.wait(ESPERA_HILOS_MS)
        except RuntimeError:        # el objeto C++ ya no existe
            pass
    _HILOS_VIVOS.clear()


atexit.register(_esperar_hilos)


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
# «Mi cumplimiento» / «Detalle por Infoplaza» (T6, S7-S9)
# ---------------------------------------------------------------------------
ESCALA_BARRA = 110                       # la barra va de 0 a 110 %
ALTO_COLUMNA = 92                        # px de la zona de barras de la tira mes a mes
ANCHO_BARRA_MES = 84                     # px máximos de cada barra de la tira
COMPROMISOS_ACTIVOS = tuple(evaluacion.CLAVES_COMPROMISO)
COMPROMISOS_TARJETAS = COMPROMISOS_ACTIVOS + tuple(p.clave for p in evaluacion.PENDIENTES)
_ENCABEZADO_QUIEN = {"capacitaciones": "Imparte", "virtuales": "Participante", "actividades": "Responsable"}
_ETIQUETA_QUIEN = {"capacitaciones": "imparte", "virtuales": "participante", "actividades": "responsable"}
_TEMA_ENCABEZADO = {"capacitaciones": "Tema", "virtuales": "Curso / certificado", "actividades": "Tema"}


def decimas_texto(decimas: int) -> str:
    """Un % en décimas con un decimal siempre («175» → «17.5»; D13)."""
    return f"{decimas // 10}.{decimas % 10}"


def _horas_texto(horas: Any) -> str:
    try:
        valor = float(horas)
    except (TypeError, ValueError):
        return "—"
    return str(int(valor)) if valor == int(valor) else f"{valor:g}"


def _etiqueta(texto: str, nombre: str, alineacion=Qt.AlignLeft | Qt.AlignVCenter, ajustar: bool = False) -> QLabel:
    lbl = QLabel(texto)
    lbl.setObjectName(nombre)
    lbl.setAlignment(alineacion)
    lbl.setWordWrap(ajustar)
    return lbl


def _tarjeta() -> Tuple[QFrame, QVBoxLayout]:
    marco = QFrame()
    marco.setObjectName("M27Tarjeta")
    caja = QVBoxLayout(marco)
    caja.setContentsMargins(16, 12, 16, 14)
    caja.setSpacing(8)
    return marco, caja


class _Clicable(QFrame):
    """Marco que avisa con `clicked` al pulsar con el botón izquierdo."""
    clicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.seleccionada = False

    def mousePressEvent(self, evento):
        if evento.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(evento)

    def marcar(self, activo: bool):
        self.seleccionada = bool(activo)
        self.setProperty("sel", "true" if activo else "false")


class BarraProgreso(QWidget):
    """Barra horizontal de 0 a 1 (puntos / meta de un compromiso)."""

    def __init__(self, fraccion: float, color: str, pista: str, parent=None):
        super().__init__(parent)
        self.fraccion, self.color, self.pista = fraccion, color, pista
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setPen(Qt.NoPen)
        pintor.setBrush(QColor(self.pista))
        pintor.drawRoundedRect(0, 0, self.width(), self.height(), 4, 4)
        if self.fraccion > 0:
            pintor.setBrush(QColor(self.color))
            pintor.drawRoundedRect(0, 0, max(self.height(), round(self.width() * self.fraccion)), self.height(), 4, 4)
        pintor.end()


class BarraMeta(QWidget):
    """Barra del total del mes, de 0 a 110 %, con una marca en el máximo alcanzable (65 %, D1)."""

    def __init__(self, total: float, banda: str, color: str, pista: str, color_marca: str, parent=None):
        super().__init__(parent)
        self.escala = ESCALA_BARRA
        self.fraccion = total / ESCALA_BARRA
        self.marca = evaluacion.MAXIMO / ESCALA_BARRA
        self.banda, self.color, self.pista, self.color_marca = banda, color, pista, color_marca
        self.setFixedHeight(18)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setPen(Qt.NoPen)
        alto, ancho = 10, self.width()
        y = (self.height() - alto) // 2
        pintor.setBrush(QColor(self.pista))
        pintor.drawRoundedRect(0, y, ancho, alto, 5, 5)
        if self.fraccion > 0:
            pintor.setBrush(QColor(self.color))
            pintor.drawRoundedRect(0, y, max(alto, round(ancho * self.fraccion)), alto, 5, 5)
        pintor.setBrush(QColor(self.color_marca))
        pintor.drawRect(round(ancho * self.marca) - 1, 0, 2, self.height())
        pintor.end()


class EscalaMeta(QWidget):
    """La barra del total con su escala debajo: «0 %», «máximo posible 65 %» (bajo la marca) y «110»."""

    def __init__(self, barra: BarraMeta, parent=None):
        super().__init__(parent)
        self.barra = barra
        barra.setParent(self)
        self.lbl_escala = [_etiqueta("0 %", "M27Escala"),
                           _etiqueta(f"máximo posible {int(evaluacion.MAXIMO)} %", "M27Escala"),
                           _etiqueta(str(ESCALA_BARRA), "M27Escala")]
        for lbl in self.lbl_escala:
            lbl.setParent(self)
        self.setFixedHeight(40)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        ancho = self.width()
        self.barra.setGeometry(0, 0, ancho, self.barra.height())
        cero, marca, tope = self.lbl_escala
        for lbl in self.lbl_escala:
            lbl.adjustSize()
        y = self.barra.height() + 3
        cero.move(0, y)
        tope.move(max(0, ancho - tope.width()), y)
        centro = round(ancho * self.barra.marca)
        x = min(max(centro - marca.width() // 2, cero.width() + 6), max(0, tope.x() - marca.width() - 6))
        marca.move(x, y)


class _BarraVertical(QWidget):
    """Barra de una columna de la tira mes a mes."""

    def __init__(self, alto: int, color: str, parent=None):
        super().__init__(parent)
        self.color = color
        self.setFixedHeight(alto)
        self.setMaximumWidth(ANCHO_BARRA_MES)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(ANCHO_BARRA_MES, self.height())

    def paintEvent(self, _evento):
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.Antialiasing)
        pintor.setPen(Qt.NoPen)
        pintor.setBrush(QColor(self.color))
        pintor.drawRoundedRect(0, 0, self.width(), self.height() + 6, 4, 4)   # solo se ven las esquinas de arriba
        pintor.end()


class TarjetaCompromiso(_Clicable):
    """Tarjeta de un compromiso: puntos / meta, progreso, % de su valor y lo que falta; o «Pendiente de definir»."""

    def __init__(self, clave: str, nombre: str, comp: Optional[Any], paleta_: Dict[str, str], parent=None):
        super().__init__(parent)
        self.setObjectName("M27Compromiso")
        self.clave = clave
        self.lbl_puntos = self.lbl_pct = self.barra = self.lbl_estado = self.lbl_pendiente = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(12, 10, 12, 10)
        caja.setSpacing(4)
        self.lbl_nombre = _etiqueta(nombre, "M27CompNombre", ajustar=True)
        caja.addWidget(self.lbl_nombre)
        if comp is None:
            self.lbl_pendiente = _etiqueta(evaluacion.TEXTO_PENDIENTE, "M27ChipPendiente")
            caja.addWidget(self.lbl_pendiente, 0, Qt.AlignLeft)
            caja.addStretch(1)
        else:
            self.lbl_nombre.setMinimumHeight(34)
            self.lbl_puntos = _etiqueta(f"{comp.puntos} / {comp.meta} pts", "M27CompPuntos")
            self.barra = BarraProgreso(comp.progreso, COLORES_BANDA["verde"] if comp.estado != "falta" else paleta_["cian"],
                                       paleta_["pista"])
            self.lbl_pct = _etiqueta(f"{decimas_texto(comp.decimas)} % de {comp.valor} %", "M27CompPct")
            self.lbl_estado = _etiqueta(comp.texto_estado, "M27CompEstado", ajustar=True)
            self.lbl_estado.setProperty("meta", "true" if comp.estado != "falta" else "false")
            caja.addWidget(self.lbl_puntos)
            caja.addWidget(self.barra)
            caja.addWidget(self.lbl_pct)
            caja.addWidget(self.lbl_estado)
            caja.addStretch(1)
        self.marcar(False)


class ColumnaMes(_Clicable):
    """Una columna de la tira mes a mes: % arriba, barra de altura total/110 y «Sep 26» debajo."""

    def __init__(self, ev: Any, paleta_: Dict[str, str], parent=None):
        super().__init__(parent)
        self.setObjectName("M27Columna")
        self.clave = (ev.anio, ev.mes)
        con_datos = not ev.sin_registros
        self.banda = ev.banda if con_datos else None
        self.color = COLORES_BANDA[self.banda] if con_datos else paleta_["pista"]
        self.fraccion = max(0.03, ev.total / ESCALA_BARRA) if con_datos else 0.03
        caja = QVBoxLayout(self)
        caja.setContentsMargins(2, 4, 2, 4)
        caja.setSpacing(2)
        caja.addStretch(1)
        self.lbl_valor = _etiqueta(f"{decimas_texto(ev.total_decimas)}%" if con_datos else "—", "M27ColumnaValor",
                                   Qt.AlignHCenter | Qt.AlignBottom)
        self.barra = _BarraVertical(max(3, round(self.fraccion * ALTO_COLUMNA)), self.color)
        self.lbl_etiqueta = _etiqueta(evaluacion.etiqueta_corta(ev.anio, ev.mes), "M27ColumnaEtiqueta", Qt.AlignHCenter)
        caja.addWidget(self.lbl_valor)
        caja.addWidget(self.barra, 0, Qt.AlignHCenter)
        caja.addWidget(self.lbl_etiqueta)
        self.setFixedHeight(ALTO_COLUMNA + 52)
        self.marcar(False)


class VistaCumplimiento(QScrollArea):
    """Cuerpo de «Mi cumplimiento» (Dinamizador) y «Detalle por Infoplaza» (Guerrero): el mismo contenido (S7-S9).

    Solo calcula con la API de `metas2027_evaluacion` sobre `ctx.registros`; no accede a datos ni a la nube.
    Las acciones salen por callbacks: elegir mes (clic en la tira), elegir compromiso (clic en una tarjeta) e
    ir al Informe.
    """

    def __init__(self, ctx: "ContextoVista", compromiso: str = "capacitaciones", al_elegir_mes=None,
                 al_elegir_compromiso=None, al_ir_al_informe=None, puede_ir_al_informe: bool = True, parent=None):
        super().__init__(parent)
        self.setObjectName("M27Scroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.oscuro = ctx.oscuro
        self.paleta = ctx.paleta
        self.compromiso = compromiso if compromiso in COMPROMISOS_TARJETAS else COMPROMISOS_ACTIVOS[0]
        self._cb_mes = al_elegir_mes or (lambda anio, mes: None)
        self._cb_compromiso = al_elegir_compromiso or (lambda clave: None)
        self._cb_informe = al_ir_al_informe or (lambda clave: None)
        self._puede_ir_al_informe = puede_ir_al_informe
        # Atributos que las pruebas y las capturas leen
        self.ev = None
        self.lbl_total = self.lbl_mes = self.barra = self.lbl_vacio = self.lbl_sin_mes = None
        self.lbl_escala: List[QLabel] = []
        self.celdas_resumen: List[Tuple[QLabel, QLabel]] = []
        self.tarjetas: Dict[str, TarjetaCompromiso] = {}
        self.lbl_detalle_titulo = self.lbl_pendiente_detalle = self.lbl_vacio_detalle = None
        self.encabezados_detalle: List[QLabel] = []
        self.filas_detalle: List[List[QWidget]] = []
        self.lbl_total_detalle = self.lbl_total_puntos = self.btn_informe = None
        self.columnas_mes: List[ColumnaMes] = []
        self.lbl_tira_titulo = self.lbl_promedio = None

        registros = ctx.registros or {}
        self.tira = evaluacion.tira_mensual(registros, ctx.hoy)
        self.acumulado = evaluacion.acumulado(self.tira)
        if ctx.mes:
            self.ev = evaluacion.evaluar_mes(registros, ctx.mes[0], ctx.mes[1], ctx.hoy)

        interior = QWidget()
        interior.setObjectName("M27ScrollInterior")
        self._raiz = QVBoxLayout(interior)
        self._raiz.setContentsMargins(14, 14, 14, 14)
        self._raiz.setSpacing(12)
        if self.ev is None or self.ev.sin_registros:
            self._construir_vacio(ctx)
        else:
            self._construir_fila_superior(ctx)
            self._raiz.addWidget(self._construir_detalle(ctx, registros))
        self._raiz.addWidget(self._construir_tira(ctx))
        self._raiz.addStretch(1)
        self.setWidget(interior)
        self.viewport().setAutoFillBackground(False)

    # ----- estado vacío (S7) -----
    def _construir_vacio(self, ctx):
        marco, caja = _tarjeta()
        mes = evaluacion.nombre_mes_anio(*ctx.mes) if ctx.mes else ""
        self.lbl_vacio = _etiqueta(f"{mes} aún no tiene registros. Cada mes comienza desde cero puntos.", "M27Vacio",
                                   ajustar=True)
        caja.addWidget(self.lbl_vacio)
        aviso = evaluacion.aviso_sin_mes(self.ev.sin_mes) if self.ev is not None else None
        if aviso:
            self.lbl_sin_mes = _etiqueta(aviso, "M27AvisoSinMes")
            caja.addWidget(self.lbl_sin_mes, 0, Qt.AlignLeft)
        self._raiz.addWidget(marco)

    # ----- fila superior: total del mes + tarjetas de compromisos (S7 bloque 2) -----
    def _construir_fila_superior(self, ctx):
        fila = QHBoxLayout()
        fila.setSpacing(12)
        fila.addWidget(self._construir_total(ctx), 0)
        fila.addWidget(self._construir_tarjetas(ctx), 1)
        self._raiz.addLayout(fila)

    def _construir_total(self, ctx) -> QWidget:
        ev, p = self.ev, ctx.paleta
        marco, caja = _tarjeta()
        marco.setFixedWidth(360)
        caja.setSpacing(10)
        encabezado = QHBoxLayout()
        encabezado.setSpacing(10)
        self.lbl_total = _etiqueta(f"{decimas_texto(ev.total_decimas)} %", "M27Total", Qt.AlignLeft | Qt.AlignBottom)
        self.lbl_total.setProperty("banda", ev.banda)
        self.lbl_total.setStyleSheet(f"color: {COLORES_BANDA[ev.banda]};")
        self.lbl_mes = _etiqueta(evaluacion.nombre_mes_anio(ev.anio, ev.mes), "M27TotalMes", Qt.AlignLeft | Qt.AlignBottom)
        encabezado.addWidget(self.lbl_total)
        encabezado.addWidget(self.lbl_mes)
        encabezado.addStretch(1)
        caja.addLayout(encabezado)

        self.barra = BarraMeta(ev.total, ev.banda, COLORES_BANDA[ev.banda], p["pista"], p["texto"])
        self.barra.setToolTip(f"Total {decimas_texto(ev.total_decimas)} % · máximo posible {int(evaluacion.MAXIMO)} % "
                              f"· escala de 0 a {ESCALA_BARRA} %")
        escala = EscalaMeta(self.barra)
        self.lbl_escala = escala.lbl_escala
        caja.addWidget(escala)

        cuadricula = QGridLayout()
        cuadricula.setSpacing(6)
        celdas = [(c.nombre, f"{decimas_texto(c.decimas)} / {c.valor} %") for c in ev.compromisos]
        n, maximo = self.acumulado.n_meses, self.acumulado.meses_maximo
        celdas.append((f"Al máximo posible ({int(evaluacion.MAXIMO)} %)", f"{maximo} de {n} {'mes' if n == 1 else 'meses'}"))
        for i, (titulo, valor) in enumerate(celdas):
            celda = QFrame()
            celda.setObjectName("M27Mini")
            interno = QVBoxLayout(celda)
            interno.setContentsMargins(4, 6, 4, 7)
            interno.setSpacing(1)
            lbl_t = _etiqueta(titulo, "M27MiniTitulo", Qt.AlignCenter, ajustar=True)
            lbl_v = _etiqueta(valor, "M27MiniValor", Qt.AlignCenter)
            interno.addWidget(lbl_t)
            interno.addWidget(lbl_v)
            cuadricula.addWidget(celda, i // 2, i % 2)
            self.celdas_resumen.append((lbl_t, lbl_v))
        cuadricula.setColumnStretch(0, 1)
        cuadricula.setColumnStretch(1, 1)
        caja.addLayout(cuadricula)
        caja.addStretch(1)
        return marco

    def _construir_tarjetas(self, ctx) -> QWidget:
        contenedor = QWidget()
        cuadricula = QGridLayout(contenedor)
        cuadricula.setContentsMargins(0, 0, 0, 0)
        cuadricula.setSpacing(10)
        for i, comp in enumerate(self.ev.compromisos):
            self._agregar_tarjeta(cuadricula, comp.clave, comp.nombre, comp, i, 0, ctx)
        for i, pendiente in enumerate(self.ev.pendientes):
            self._agregar_tarjeta(cuadricula, pendiente.clave, pendiente.nombre, None, i, 1, ctx)
        for columna in range(3):
            cuadricula.setColumnStretch(columna, 1)
        cuadricula.setRowStretch(0, 3)
        cuadricula.setRowStretch(1, 2)
        return contenedor

    def _agregar_tarjeta(self, cuadricula, clave, nombre, comp, columna, fila, ctx):
        tarjeta = TarjetaCompromiso(clave, nombre, comp, ctx.paleta)
        tarjeta.marcar(clave == self.compromiso)
        tarjeta.clicked.connect(lambda c=clave: self._cb_compromiso(c))
        self.tarjetas[clave] = tarjeta
        cuadricula.addWidget(tarjeta, fila, columna)

    # ----- detalle del compromiso (S8) -----
    def _construir_detalle(self, ctx, registros) -> QWidget:
        marco, caja = _tarjeta()
        nombre = self.tarjetas[self.compromiso].lbl_nombre.text()
        self.lbl_detalle_titulo = _etiqueta(f"Detalle: {nombre}", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_detalle_titulo)
        if self.compromiso not in COMPROMISOS_ACTIVOS:
            self.lbl_pendiente_detalle = _etiqueta(evaluacion.TEXTO_PENDIENTE, "M27ChipPendiente")
            caja.addWidget(self.lbl_pendiente_detalle, 0, Qt.AlignLeft)
            return marco
        clave = self.compromiso
        d = evaluacion.detalle_compromiso(registros.get(clave) or (), clave, self.ev.anio, self.ev.mes)
        aviso = evaluacion.aviso_sin_mes(d.sin_mes)
        if aviso:
            self.lbl_sin_mes = _etiqueta(aviso, "M27AvisoSinMes")
            caja.addWidget(self.lbl_sin_mes, 0, Qt.AlignLeft)
        if d.filas:
            caja.addLayout(self._construir_tabla(d))
        else:
            self.lbl_vacio_detalle = _etiqueta("Sin registros este mes.", "M27Vacio")
            caja.addWidget(self.lbl_vacio_detalle)
        pie = QHBoxLayout()
        pie.addWidget(_etiqueta("Estos registros salen de lo que el Dinamizador llena en el Informe Cuatrimestral.",
                                "M27TarjetaNota"))
        if self._puede_ir_al_informe:
            self.btn_informe = QPushButton("Ir al informe →")
            self.btn_informe.setObjectName("M27Enlace")
            self.btn_informe.setCursor(Qt.PointingHandCursor)
            self.btn_informe.clicked.connect(lambda _=False, c=clave: self._cb_informe(c))
            pie.addWidget(self.btn_informe)
        pie.addStretch(1)
        caja.addLayout(pie)
        return marco

    def _construir_tabla(self, d) -> QGridLayout:
        clave = d.clave
        tabla = QGridLayout()
        tabla.setHorizontalSpacing(14)
        tabla.setVerticalSpacing(6)
        izquierda, centro = Qt.AlignLeft | Qt.AlignVCenter, Qt.AlignHCenter | Qt.AlignVCenter
        encabezados = [(_TEMA_ENCABEZADO[clave], izquierda), ("Categoría", izquierda), ("Duración", centro),
                       (_ENCABEZADO_QUIEN[clave], izquierda), ("Puntos", centro)]
        for i, (texto, alineacion) in enumerate(encabezados):
            lbl = _etiqueta(texto, "M27Encabezado", alineacion)
            self.encabezados_detalle.append(lbl)
            tabla.addWidget(lbl, 0, i)
        fila_n = 1
        for fila in d.filas:
            tabla.addWidget(self._linea(), fila_n, 0, 1, 5)
            fila_n += 1
            horas = _horas_texto(fila.horas)
            tooltip = reglas.desglose(reglas.Puntos(fila.pts_categoria, fila.pts_duracion, fila.pts_quien), _ETIQUETA_QUIEN[clave])
            celdas = [
                _etiqueta(fila.tema or "—", "M27Celda", ajustar=True),
                self._con_chip(fila.categoria or "—", fila.pts_categoria, False),
                self._con_chip(f"{horas} h" if horas != "—" else horas, fila.pts_duracion, True),
                self._con_chip(fila.quien or "—", fila.pts_quien, False),
                _etiqueta(str(fila.puntos), "M27CeldaPuntos", centro),
            ]
            for i, celda in enumerate(celdas):
                celda.setToolTip(tooltip)
                tabla.addWidget(celda, fila_n, i, Qt.AlignVCenter)
            self.filas_detalle.append(celdas)
            fila_n += 1
        tabla.addWidget(self._linea(), fila_n, 0, 1, 5)
        self.lbl_total_detalle = _etiqueta("Total acumulado del mes", "M27TarjetaNota", Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_total_puntos = _etiqueta(f"{d.total_puntos} / {d.meta}", "M27CeldaPuntos", centro)
        tabla.addWidget(self.lbl_total_detalle, fila_n + 1, 0, 1, 4)
        tabla.addWidget(self.lbl_total_puntos, fila_n + 1, 4)
        for columna, peso in enumerate((4, 4, 2, 3, 2)):
            tabla.setColumnStretch(columna, peso)
        return tabla

    @staticmethod
    def _linea() -> QFrame:
        linea = QFrame()
        linea.setObjectName("M27Linea")
        linea.setFixedHeight(1)
        return linea

    @staticmethod
    def _con_chip(texto: str, puntos: int, centrado: bool) -> QWidget:
        celda = QWidget()
        fila = QHBoxLayout(celda)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(6)
        if centrado:
            fila.addStretch(1)
        fila.addWidget(_etiqueta(texto, "M27Celda", ajustar=True))
        fila.addWidget(_etiqueta(str(puntos), "M27Chip"))
        fila.addStretch(1)
        return celda

    # ----- tira mes a mes (S9) -----
    def _construir_tira(self, ctx) -> QWidget:
        marco, caja = _tarjeta()
        info = ctx.infoplaza or {}
        nombre = info.get("nombre") or (f"N.º {info.get('numero')}" if info.get("numero") is not None else "")
        titulo = QHBoxLayout()
        titulo.setSpacing(10)
        self.lbl_tira_titulo = _etiqueta(f"Cumplimiento mes a mes — {nombre}".rstrip(" —"), "M27TarjetaTitulo")
        titulo.addWidget(self.lbl_tira_titulo)
        titulo.addWidget(_etiqueta("(cada mes se evalúa de forma independiente sobre 100 %)", "M27TarjetaNota"))
        titulo.addStretch(1)
        acum = self.acumulado
        if acum.con_datos > 0 and acum.promedio_decimas is not None:
            self.lbl_promedio = _etiqueta(
                f"Promedio acumulado {evaluacion.etiqueta_corta(*acum.desde)} – {evaluacion.etiqueta_corta(*acum.hasta)}: "
                f"{decimas_texto(acum.promedio_decimas)} %", "M27ChipPromedio")
            titulo.addWidget(self.lbl_promedio)
        caja.addLayout(titulo)
        columnas = QHBoxLayout()
        columnas.setSpacing(6)
        for ev in self.tira:
            columna = ColumnaMes(ev, ctx.paleta)
            columna.marcar(ctx.mes == (ev.anio, ev.mes))
            columna.clicked.connect(lambda a=ev.anio, m=ev.mes: self._cb_mes(a, m))
            self.columnas_mes.append(columna)
            columnas.addWidget(columna, 1)
        caja.addLayout(columnas)
        return marco


# ---------------------------------------------------------------------------
# «Vista nacional» (T7, S10)
# ---------------------------------------------------------------------------
ALTO_FILA = 46                           # px de cada fila del ranking (dos líneas: valor y puntos / nombre y N.º)
ALTO_ENCABEZADO = 36
ROL_SUB = Qt.UserRole + 1                # segunda línea de la celda («30 pts», «N.º 613»)
ROL_CHIP = Qt.UserRole + 2               # color de fondo del chip que se pinta en lugar del texto
ROL_NEGRITA = Qt.UserRole + 3
ROL_APAGADO = Qt.UserRole + 4
ROL_COLOR = Qt.UserRole + 5              # color del texto (el de la banda en las celdas de «Acumulado»)
ROL_PROGRESO = Qt.UserRole + 6           # progreso (0-110) de la celda «Progreso (%)» del cuadro final: texto + barra
ROL_ORDEN = Qt.UserRole + 7              # clave de orden de la celda del cuadro final (número, o texto sin acentos)
TEXTO_TODAS_REGIONALES = "Todas las regionales"
TEXTO_SIN_REGISTROS = "sin registros"
TEXTO_EXPORTAR = "📥 Exportar Excel"
TOOLTIP_EXPORTAR = "Guarda en Excel la tabla tal como se ve, con el filtro y la búsqueda actuales"
TOOLTIP_EXPORTAR_VACIO = "No hay filas para exportar"
TOOLTIP_EXPORTAR_CUADRO = "Guarda en Excel el cuadro como en «Cuadro de Metas», con los filtros actuales"
TITULO_EXPORTAR = "Exportar a Excel"
FILTRO_EXCEL = "Excel (*.xlsx)"


def _exportar_excel(padre, nombre_defecto: str, construir_tabla) -> Optional[str]:
    """Pide dónde guardar (diálogo «Guardar como», nombre por defecto) y escribe la tabla; avisa del resultado.

    Cancelar no escribe ni avisa. Un fallo (carpeta inexistente, archivo abierto en Excel, …) sale como mensaje de
    error y no rompe la vista. Solo escribe el archivo elegido: no hay red ni nube. Devuelve la ruta o None.
    """
    ruta, _ = QFileDialog.getSaveFileName(padre, TITULO_EXPORTAR, nombre_defecto, FILTRO_EXCEL)
    if not ruta:
        return None
    if not ruta.lower().endswith(".xlsx"):
        ruta += ".xlsx"
    try:
        exportacion.guardar_excel(construir_tabla(), ruta)
    except Exception as error:                     # noqa: BLE001 - cualquier fallo de disco / libro se muestra al usuario
        QMessageBox.critical(padre, "Error", f"Fallo al exportar: {error}")
        return None
    QMessageBox.information(padre, "Éxito", f"Exportación a Excel completada:\n{ruta}")
    return ruta


def _exportar_como_el_cuadro(padre, nombre_defecto: str, construir_tabla) -> Optional[str]:
    """«Exportar Metas a Excel» tal como lo hace el Cuadro de Metas (`MetasTableView.exportar_excel`): diálogo «Guardar
    Excel» (filtro «Excel Files (*.xlsx)»), aviso «Archivo guardado exitosamente en:», la pregunta «¿Desea abrir el
    archivo ahora?» (si responde «Sí, abrir», el sistema abre el archivo) y «Error al exportar: …» ante un fallo.
    Cancelar no escribe ni avisa. Solo escribe el archivo elegido. Devuelve la ruta o None."""
    ruta, _ = QFileDialog.getSaveFileName(padre, "Guardar Excel", nombre_defecto, "Excel Files (*.xlsx)")
    if not ruta:
        return None
    if not ruta.lower().endswith(".xlsx"):
        ruta += ".xlsx"
    try:
        exportacion.guardar_excel_cuadro(construir_tabla(), ruta)
        QMessageBox.information(padre, "Exportar", f"Archivo guardado exitosamente en:\n{ruta}")
        pregunta = QMessageBox(padre)
        pregunta.setWindowTitle("Abrir Archivo")
        pregunta.setText("¿Desea abrir el archivo ahora?")
        pregunta.setIcon(QMessageBox.Question)
        btn_si = pregunta.addButton("Sí, abrir", QMessageBox.YesRole)
        pregunta.addButton("No", QMessageBox.NoRole)
        pregunta.setDefaultButton(btn_si)
        pregunta.exec_()
        if pregunta.clickedButton() == btn_si:
            QDesktopServices.openUrl(QUrl.fromLocalFile(ruta))
    except Exception as error:                     # noqa: BLE001 - cualquier fallo de disco / libro se muestra al usuario
        QMessageBox.critical(padre, "Error", f"Error al exportar: {error}")
        return None
    return ruta


def _encabezados(tabla: QTableWidget) -> List[str]:
    return [tabla.horizontalHeaderItem(c).text() for c in range(tabla.columnCount())]
COL_NUMERO, COL_NOMBRE, COL_REGIONAL = 1, 2, 3
COL_PENDIENTES = (6, 8, 9)               # Formac., Redes y Desafío: «—» (D12)
COL_TOTAL = 10
COL_COMPROMISO = {"capacitaciones": 4, "virtuales": 5, "actividades": 7}
# (encabezado, ancho en px (0 = el resto), a la derecha, tooltip). Los pendientes llevan su texto en el encabezado (D12).
COLUMNAS_RANKING = (
    ("#", 48, False, ""),
    ("N.º", 64, False, ""),
    ("Infoplaza", 0, False, ""),
    ("Regional", 120, False, ""),
    (f"Presenc. /{reglas.COMPROMISOS['capacitaciones'].valor}", 100, True, ""),
    (f"Virtual /{reglas.COMPROMISOS['virtuales'].valor}", 92, True, ""),
    ("Formac. /20", 92, True, evaluacion.TEXTO_PENDIENTE),
    (f"Activ. /{reglas.COMPROMISOS['actividades'].valor}", 92, True, ""),
    ("Redes /15", 92, True, evaluacion.TEXTO_PENDIENTE),
    ("Desafío", 84, True, evaluacion.TEXTO_PENDIENTE),
    ("Total mes", 130, True, ""),
)
_IZQUIERDA = int(Qt.AlignLeft | Qt.AlignVCenter)
_DERECHA = int(Qt.AlignRight | Qt.AlignVCenter)


class _DelegadoRanking(QStyledItemDelegate):
    """Pinta las celdas del ranking (texto y segunda línea, o un chip) sin un widget por celda: 430 filas fluidas."""

    def __init__(self, paleta_: Dict[str, str], parent=None):
        super().__init__(parent)
        self.paleta = paleta_
        self.fila_resaltada = -1
        self.fila_elegida = -1                   # «Histórico»: la Infoplaza cuyo resultado se ve arriba

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), ALTO_FILA)

    @staticmethod
    def _fuente(base: QFont, px: int, negrita: bool = False) -> QFont:
        fuente = QFont(base)
        fuente.setPixelSize(px)
        fuente.setBold(negrita)
        return fuente

    def paint(self, pintor, option, index):
        p, rect = self.paleta, option.rect
        pintor.save()
        pintor.setRenderHint(QPainter.Antialiasing)
        if index.row() in (self.fila_resaltada, self.fila_elegida):
            pintor.fillRect(rect, QColor(p["seleccion"]))
        pintor.setPen(QColor(p["fila"]))
        pintor.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        alineacion = index.data(Qt.TextAlignmentRole)
        alineacion = int(alineacion) if alineacion is not None else _IZQUIERDA
        interior = rect.adjusted(8, 0, -8, 0)
        texto = index.data(Qt.DisplayRole) or ""
        chip, sub = index.data(ROL_CHIP), index.data(ROL_SUB)
        if chip:
            fuente = self._fuente(option.font, 12, True)
            ancho = QFontMetrics(fuente).horizontalAdvance(texto) + 22
            marco = QRect(0, 0, ancho, 22)
            marco.moveTo(interior.right() - ancho + 1 if alineacion & Qt.AlignRight else interior.left(),
                         rect.center().y() - 11)
            pintor.setPen(Qt.NoPen)
            pintor.setBrush(QColor(chip))
            pintor.drawRoundedRect(marco, 11, 11)
            pintor.setFont(fuente)
            pintor.setPen(QColor("#0f172a"))
            pintor.drawText(marco, Qt.AlignCenter, texto)
        else:
            color = index.data(ROL_COLOR) or (p["mute"] if index.data(ROL_APAGADO) else p["texto"])
            fuente = self._fuente(option.font, 14, bool(index.data(ROL_NEGRITA)))
            pintor.setFont(fuente)
            pintor.setPen(QColor(color))
            principal = QFontMetrics(fuente).elidedText(texto, Qt.ElideRight, interior.width())
            if sub:
                pintor.drawText(QRect(interior.left(), rect.top() + 6, interior.width(), 20), alineacion, principal)
                chica = self._fuente(option.font, 12)
                pintor.setFont(chica)
                pintor.setPen(QColor(p["mute"]))
                pintor.drawText(QRect(interior.left(), rect.top() + 25, interior.width(), 16), alineacion,
                                QFontMetrics(chica).elidedText(sub, Qt.ElideRight, interior.width()))
            else:
                pintor.drawText(interior, alineacion, principal)
        pintor.restore()


class _DelegadoCuadro(_DelegadoRanking):
    """`_DelegadoRanking` más la celda «Progreso (%)» del Cuadro de Metas (`ProgressDelegate`): el % en negrita con el
    color del estado y, a su lado, una barra de 10 px que se llena hasta el 100 % (110 % también llena). Mismas medidas
    y colores de pista que el Cuadro (#4D4D4D oscuro, #edf2f7 claro); sin widgets por celda."""
    MARGEN, ANCHO_TEXTO, SEPARACION, ALTO_BARRA = 10, 55, 10, 10

    def __init__(self, paleta_: Dict[str, str], oscuro: bool = False, parent=None):
        super().__init__(paleta_, parent)
        self.oscuro = oscuro

    @staticmethod
    def fraccion_barra(progreso: float) -> float:
        """Parte de la barra que se llena: el progreso hasta el 100 % (lo que pase de 100 no la desborda)."""
        return min(100.0, progreso) / 100.0

    def paint(self, pintor, option, index):
        progreso = index.data(ROL_PROGRESO)
        if progreso is None:
            super().paint(pintor, option, index)
            return
        rect = option.rect
        pintor.save()
        pintor.setRenderHint(QPainter.Antialiasing)
        if index.row() in (self.fila_resaltada, self.fila_elegida):
            pintor.fillRect(rect, QColor(self.paleta["seleccion"]))
        pintor.setPen(QColor(self.paleta["fila"]))
        pintor.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())
        color = QColor(index.data(ROL_COLOR) or self.paleta["cian"])
        pintor.setFont(self._fuente(option.font, 13, True))
        pintor.setPen(color)
        pintor.drawText(QRect(rect.left() + self.MARGEN, rect.top(), self.ANCHO_TEXTO, rect.height()),
                        Qt.AlignVCenter | Qt.AlignLeft, f"{progreso:.1f}%")
        desplazamiento = self.MARGEN + self.ANCHO_TEXTO + self.SEPARACION
        ancho = rect.width() - desplazamiento - self.MARGEN
        if ancho > 0:
            x, y = rect.left() + desplazamiento, rect.top() + (rect.height() - self.ALTO_BARRA) // 2
            pintor.setPen(Qt.NoPen)
            pintor.setBrush(QColor("#4D4D4D" if self.oscuro else "#edf2f7"))
            pintor.drawRoundedRect(QRect(x, y, ancho, self.ALTO_BARRA), 5, 5)
            lleno = int(ancho * self.fraccion_barra(progreso))
            if lleno > 0:
                pintor.setBrush(color)
                pintor.drawRoundedRect(QRect(x, y, lleno, self.ALTO_BARRA), 5, 5)
        pintor.restore()


class VistaNacional(QScrollArea):
    """Cuerpo de «Vista nacional» (Guerrero, S10): KPI, promedios por regional y por compromiso, y el ranking.

    Solo calcula con la API de `metas2027_evaluacion` (`evaluar_infoplazas`, `resumen_nacional`, `ranking`,
    `banda_decimas`) sobre `ctx.nacional` (catálogo + registros por Infoplaza); no accede a datos ni a la nube.
    Las abiertas del catálogo cuentan todas y una sin informe vale 0 % (D3); las cerradas no cuentan.
    El filtro regional y la búsqueda solo afectan a la tabla (los KPI y promedios son nacionales). Las acciones
    salen por callbacks: recordar el filtro y abrir una Infoplaza (clic en su fila).
    """

    def __init__(self, ctx: "ContextoVista", regional: str = "", busqueda: str = "", al_filtrar=None,
                 al_abrir_infoplaza=None, parent=None):
        super().__init__(parent)
        self.setObjectName("M27Scroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.oscuro = ctx.oscuro
        self.paleta = ctx.paleta
        self._cb_filtrar = al_filtrar or (lambda regional, busqueda: None)
        self._cb_abrir = al_abrir_infoplaza or (lambda numero: None)
        # Atributos que las pruebas y las capturas leen
        self.kpi_valor: Dict[str, QLabel] = {}
        self.kpi_titulo: Dict[str, QLabel] = {}
        self.conteo_bandas: Dict[str, QLabel] = {}
        self.rango_banda: Dict[str, QLabel] = {}
        self.filas_regional: List[Tuple[QLabel, BarraProgreso, QLabel]] = []
        self.filas_compromiso: Dict[str, Tuple[QLabel, BarraProgreso, QLabel]] = {}
        self.chips_pendientes: List[Tuple[QLabel, QLabel]] = []
        self.lbl_vacio = self.lbl_ranking_titulo = self.lbl_sin_resultados = self.lbl_hint = self.lbl_conteo = None
        self.combo_regional = self.buscador = self.btn_exportar = self.tabla = self.delegado = None
        self.numeros: List[int] = []
        self.resumen = None
        self.filas: List[Any] = []
        self._puestos: List[Any] = []              # el ranking que la tabla muestra ahora (lo que se exporta)
        self._mes = ctx.mes
        self._regional, self._busqueda = regional or "", busqueda or ""

        nacional = ctx.nacional
        catalogo = getattr(nacional, "infoplazas", None) or ctx.catalogo or []
        registros = getattr(nacional, "registros", None) or {}
        if ctx.mes:
            self.filas = evaluacion.evaluar_infoplazas(catalogo, registros, ctx.mes[0], ctx.mes[1], ctx.hoy)

        interior = QWidget()
        interior.setObjectName("M27ScrollInterior")
        self._raiz = QVBoxLayout(interior)
        self._raiz.setContentsMargins(14, 14, 14, 14)
        self._raiz.setSpacing(12)
        if not self.filas:
            self._construir_vacio(ctx)
        else:
            self.resumen = evaluacion.resumen_nacional(self.filas)
            self._raiz.addLayout(self._construir_kpi())
            fila = QHBoxLayout()
            fila.setSpacing(12)
            fila.addWidget(self._construir_regionales(), 1)
            fila.addWidget(self._construir_compromisos(), 1)
            self._raiz.addLayout(fila)
            self._raiz.addWidget(self._construir_ranking(ctx))
        self._raiz.addStretch(1)
        self.setWidget(interior)
        self.viewport().setAutoFillBackground(False)

    # ----- estados vacíos -----
    def _construir_vacio(self, ctx):
        marco, caja = _tarjeta()
        if ctx.mes is None:
            texto = TEXTO_SIN_INICIO
        elif not evaluacion.mes_iniciado(ctx.mes[0], ctx.mes[1], ctx.hoy):
            texto = f"{evaluacion.nombre_mes_anio(*ctx.mes)} aún no inicia."
        else:
            texto = "No hay Infoplazas abiertas en el catálogo."
        self.lbl_vacio = _etiqueta(texto, "M27Vacio", ajustar=True)
        caja.addWidget(self.lbl_vacio)
        self._raiz.addWidget(marco)

    # ----- KPI (S10 a) -----
    def _kpi(self, clave: str, titulo: str, valor: str, nota: str, color: Optional[str] = None) -> QWidget:
        marco, caja = _tarjeta()
        caja.setSpacing(2)
        lbl_valor = _etiqueta(valor, "M27KpiValor")
        if color:
            lbl_valor.setStyleSheet(f"color: {color};")
        lbl_titulo = _etiqueta(titulo, "M27KpiTitulo", ajustar=True)
        caja.addWidget(lbl_valor)
        caja.addWidget(lbl_titulo)
        caja.addWidget(_etiqueta(nota, "M27KpiNota", ajustar=True))
        caja.addStretch(1)
        self.kpi_valor[clave], self.kpi_titulo[clave] = lbl_valor, lbl_titulo
        return marco

    def _construir_kpi(self) -> QHBoxLayout:
        r = self.resumen
        maximo = sum(f.evaluacion.total_decimas >= evaluacion.MAXIMO_DECIMAS for f in self.filas)
        banda_promedio = evaluacion.banda_decimas(r.promedio_decimas)
        fila = QHBoxLayout()
        fila.setSpacing(12)
        tarjetas = [
            self._kpi("promedio", "Cumplimiento promedio nacional", f"{decimas_texto(r.promedio_decimas)} %",
                      f"{r.n_infoplazas} Infoplazas abiertas · sin informe = 0 %", COLORES_BANDA[banda_promedio]),
            self._kpi("maximo", f"Al máximo posible ({int(evaluacion.MAXIMO)} %)", str(maximo),
                      f"con un total de {evaluacion.MAXIMO:.1f} %", COLORES_BANDA["verde"] if maximo else None),
            self._kpi("bajo", f"Por debajo de {evaluacion.UMBRAL_AMBAR:.0f} %", str(r.bajo),
                      "sin contar las que no tienen registros", COLORES_BANDA["rojo"] if r.bajo else None),
            self._kpi("sin_registros", "Sin registros en el mes", str(r.sin_registros), "cuentan 0 % en el promedio"),
            self._construir_bandas(),
        ]
        self.kpi_valor["promedio"].setProperty("banda", banda_promedio)
        for tarjeta in tarjetas:
            fila.addWidget(tarjeta, 1)
        return fila

    def _construir_bandas(self) -> QWidget:
        marco, caja = _tarjeta()
        caja.setSpacing(4)
        caja.addWidget(_etiqueta("Infoplazas por banda", "M27KpiTitulo"))
        rangos = {"verde": f"≥ {evaluacion.UMBRAL_VERDE:.1f} %",
                  "ambar": f"{evaluacion.UMBRAL_AMBAR:.1f} – {evaluacion.UMBRAL_VERDE - 0.1:.1f} %",
                  "rojo": f"< {evaluacion.UMBRAL_AMBAR:.1f} %"}
        for banda_, texto in rangos.items():
            fila = QHBoxLayout()
            fila.setSpacing(8)
            punto = _etiqueta("●", "M27BandaRango")
            punto.setStyleSheet(f"color: {COLORES_BANDA[banda_]};")
            conteo = _etiqueta(str(self.resumen.conteo_bandas[banda_]), "M27BandaConteo")
            conteo.setMinimumWidth(34)
            rango = _etiqueta(texto, "M27BandaRango")
            fila.addWidget(punto)
            fila.addWidget(conteo)
            fila.addWidget(rango)
            fila.addStretch(1)
            caja.addLayout(fila)
            self.conteo_bandas[banda_], self.rango_banda[banda_] = conteo, rango
        caja.addStretch(1)
        return marco

    # ----- promedios (S10 b) -----
    def _fila_barra(self, cuadricula: QGridLayout, fila: int, nombre: str, fraccion: float, color: str, valor: str,
                    tooltip: str = ""):
        lbl_nombre = _etiqueta(nombre, "M27BarraNombre")
        lbl_nombre.setMinimumWidth(150)
        barra = BarraProgreso(min(max(fraccion, 0.0), 1.0), color, self.paleta["pista"])
        lbl_valor = _etiqueta(valor, "M27BarraValor", Qt.AlignRight | Qt.AlignVCenter)
        lbl_valor.setMinimumWidth(70)
        if tooltip:
            for w in (lbl_nombre, barra, lbl_valor):
                w.setToolTip(tooltip)
        cuadricula.addWidget(lbl_nombre, fila, 0)
        cuadricula.addWidget(barra, fila, 1)
        cuadricula.addWidget(lbl_valor, fila, 2)
        return lbl_nombre, barra, lbl_valor

    def _construir_regionales(self) -> QWidget:
        marco, caja = _tarjeta()
        caja.addWidget(_etiqueta("Promedio por Regional", "M27TarjetaTitulo"))
        cuadricula = QGridLayout()
        cuadricula.setHorizontalSpacing(12)
        cuadricula.setVerticalSpacing(9)
        cuadricula.setColumnStretch(1, 1)
        for i, reg in enumerate(self.resumen.por_regional):
            color = COLORES_BANDA[evaluacion.banda_decimas(reg.promedio_decimas)]
            self.filas_regional.append(self._fila_barra(
                cuadricula, i, reg.regional or "—", reg.promedio / ESCALA_BARRA, color,
                f"{decimas_texto(reg.promedio_decimas)} %",
                f"{reg.n_infoplazas} Infoplaza{'' if reg.n_infoplazas == 1 else 's'} abiertas"))
        caja.addLayout(cuadricula)
        caja.addStretch(1)
        return marco

    def _construir_compromisos(self) -> QWidget:
        marco, caja = _tarjeta()
        caja.addWidget(_etiqueta("Promedio nacional por compromiso", "M27TarjetaTitulo"))
        cuadricula = QGridLayout()
        cuadricula.setHorizontalSpacing(12)
        cuadricula.setVerticalSpacing(9)
        cuadricula.setColumnStretch(1, 1)
        fila = 0
        for clave, c in self.resumen.por_compromiso.items():
            self.filas_compromiso[clave] = self._fila_barra(
                cuadricula, fila, c.nombre, c.pct_decimas / (c.valor * 10), self.paleta["cian"],
                f"{decimas_texto(c.pct_decimas)}/{c.valor}", "Media de las Infoplazas abiertas")
            fila += 1
        for pendiente in evaluacion.PENDIENTES:
            nombre = _etiqueta(pendiente.nombre, "M27BarraNombre")
            nombre.setMinimumWidth(150)
            chip = _etiqueta(pendiente.texto, "M27ChipPendiente")
            cuadricula.addWidget(nombre, fila, 0)
            cuadricula.addWidget(chip, fila, 1, 1, 2, Qt.AlignLeft)
            self.chips_pendientes.append((nombre, chip))
            fila += 1
        caja.addLayout(cuadricula)
        caja.addStretch(1)
        return marco

    # ----- ranking (S10 c) -----
    def _construir_ranking(self, ctx) -> QWidget:
        marco, caja = _tarjeta()
        cabecera = QHBoxLayout()
        cabecera.setSpacing(10)
        self.lbl_ranking_titulo = _etiqueta(f"Ranking — {evaluacion.nombre_mes_anio(*ctx.mes)}", "M27TarjetaTitulo")
        cabecera.addWidget(self.lbl_ranking_titulo)
        cabecera.addStretch(1)

        self.combo_regional = QComboBox()
        self.combo_regional.setFixedHeight(ALTO_CONTROL)
        self.combo_regional.setMinimumWidth(200)
        self.combo_regional.addItem(TEXTO_TODAS_REGIONALES, "")
        for regional in sorted({f.regional for f in self.filas if f.regional}, key=str.casefold):
            self.combo_regional.addItem(regional, regional)
        indice = self.combo_regional.findData(self._regional)
        self.combo_regional.setCurrentIndex(max(indice, 0))
        self._regional = self.combo_regional.currentData() or ""
        self.buscador = QLineEdit()
        self.buscador.setObjectName("M27Buscador")
        self.buscador.setPlaceholderText("Buscar Infoplaza o N.º")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.setFixedHeight(ALTO_CONTROL)
        self.buscador.setMinimumWidth(240)
        self.buscador.setText(self._busqueda)
        self.btn_exportar = QPushButton(TEXTO_EXPORTAR)
        self.btn_exportar.setObjectName("M27Exportar")
        self.btn_exportar.clicked.connect(self._exportar)
        cabecera.addWidget(self.combo_regional)
        cabecera.addWidget(self.buscador)
        cabecera.addWidget(self.btn_exportar)
        caja.addLayout(cabecera)

        self.tabla = self._crear_tabla()
        caja.addWidget(self.tabla)
        self.lbl_sin_resultados = _etiqueta("Sin resultados.", "M27Vacio")
        caja.addWidget(self.lbl_sin_resultados)
        pie = QHBoxLayout()
        self.lbl_hint = _etiqueta("Clic en una fila para abrir el detalle de esa Infoplaza.", "M27TarjetaNota")
        self.lbl_conteo = _etiqueta("", "M27TarjetaNota", Qt.AlignRight | Qt.AlignVCenter)
        pie.addWidget(self.lbl_hint)
        pie.addStretch(1)
        pie.addWidget(self.lbl_conteo)
        caja.addLayout(pie)

        self._llenar()
        self.combo_regional.currentIndexChanged.connect(self._al_filtrar)
        self.buscador.textChanged.connect(self._al_filtrar)
        return marco

    def _crear_tabla(self) -> QTableWidget:
        tabla = QTableWidget(0, len(COLUMNAS_RANKING))
        tabla.setObjectName("M27Ranking")
        tabla.setHorizontalHeaderLabels([c[0] for c in COLUMNAS_RANKING])
        tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tabla.setSelectionMode(QAbstractItemView.NoSelection)
        tabla.setFocusPolicy(Qt.NoFocus)
        tabla.setShowGrid(False)
        tabla.setMouseTracking(True)
        tabla.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)       # la página entera se desplaza, no la tabla
        tabla.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        tabla.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        tabla.verticalHeader().setVisible(False)
        tabla.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
        encabezado = tabla.horizontalHeader()
        encabezado.setFixedHeight(ALTO_ENCABEZADO)
        encabezado.setHighlightSections(False)
        encabezado.setSectionsClickable(False)
        encabezado.setStretchLastSection(False)
        for c, (_, ancho, derecha, tooltip) in enumerate(COLUMNAS_RANKING):
            if ancho:
                encabezado.setSectionResizeMode(c, QHeaderView.Fixed)
                encabezado.resizeSection(c, ancho)
            else:
                encabezado.setSectionResizeMode(c, QHeaderView.Stretch)
            item = tabla.horizontalHeaderItem(c)
            item.setTextAlignment(_DERECHA if derecha else _IZQUIERDA)
            if tooltip:
                item.setToolTip(tooltip)
        self.delegado = _DelegadoRanking(self.paleta, tabla)
        tabla.setItemDelegate(self.delegado)
        tabla.viewport().setCursor(Qt.PointingHandCursor)
        tabla.viewport().installEventFilter(self)
        tabla.entered.connect(self._al_entrar_en_fila)
        tabla.cellClicked.connect(self._al_clic_en_fila)
        return tabla

    @staticmethod
    def _item(texto: str, derecha: bool = False, sub: Optional[str] = None, chip: Optional[str] = None,
              negrita: bool = False, apagado: bool = False, color: Optional[str] = None) -> QTableWidgetItem:
        item = QTableWidgetItem(texto)
        item.setFlags(Qt.ItemIsEnabled)
        item.setTextAlignment(_DERECHA if derecha else _IZQUIERDA)
        if sub:
            item.setData(ROL_SUB, sub)
        if chip:
            item.setData(ROL_CHIP, chip)
        if negrita:
            item.setData(ROL_NEGRITA, True)
        if apagado:
            item.setData(ROL_APAGADO, True)
        if color:
            item.setData(ROL_COLOR, color)
        return item

    def _llenar(self):
        """Vuelve a pintar la tabla con el filtro y la búsqueda actuales (`evaluacion.ranking`, puestos seguidos, D4)."""
        puestos = self._puestos = evaluacion.ranking(self.filas, self._regional or None, self._busqueda)
        tabla = self.tabla
        tabla.setUpdatesEnabled(False)
        tabla.clearContents()
        tabla.setRowCount(len(puestos))
        self.numeros = []
        for r, puesto in enumerate(puestos):
            fila, e = puesto.fila, puesto.fila.evaluacion
            self.numeros.append(fila.numero)
            tabla.setItem(r, 0, self._item(str(puesto.posicion), apagado=True))
            tabla.setItem(r, COL_NUMERO, self._item(str(fila.numero), apagado=True))
            tabla.setItem(r, COL_NOMBRE, self._item(fila.nombre or f"Infoplaza {fila.numero}", negrita=True))
            tabla.setItem(r, COL_REGIONAL, self._item(fila.regional or "—"))
            for clave, columna in COL_COMPROMISO.items():
                c = e.compromiso(clave)
                tabla.setItem(r, columna, self._item(decimas_texto(c.decimas), True, sub=f"{c.puntos} pts"))
            for columna in COL_PENDIENTES:
                tabla.setItem(r, columna, self._item("—", True, apagado=True))
            if e.sin_registros:
                total = self._item(TEXTO_SIN_REGISTROS, True, chip=COLORES_BANDA["rojo"])
            else:
                total = self._item(f"{decimas_texto(e.total_decimas)} %", True, chip=COLORES_BANDA[e.banda])
            tabla.setItem(r, COL_TOTAL, total)
        tabla.setFixedHeight(ALTO_ENCABEZADO + ALTO_FILA * len(puestos) + 2)
        tabla.setUpdatesEnabled(True)
        total_filas = len(self.filas)
        self.lbl_conteo.setText(f"{len(puestos)} de {total_filas} Infoplaza{'' if total_filas == 1 else 's'}")
        tabla.setVisible(bool(puestos))
        self.lbl_sin_resultados.setVisible(not puestos)
        self.btn_exportar.setEnabled(bool(puestos))
        self.btn_exportar.setToolTip(TOOLTIP_EXPORTAR if puestos else TOOLTIP_EXPORTAR_VACIO)

    def _exportar(self, *_):
        """«📥 Exportar Excel» (D11): las filas visibles del ranking (regional y búsqueda aplicadas), con los mismos encabezados."""
        nombre = exportacion.nombre_archivo_nacional(*self._mes)
        _exportar_excel(self, nombre, lambda: exportacion.tabla_nacional(self._puestos, _encabezados(self.tabla)))

    def celda(self, fila: int, columna: int) -> Tuple[str, Optional[str], Optional[str]]:
        """(texto, segunda línea, color del chip) de una celda del ranking; lo que no tiene es None."""
        item = self.tabla.item(fila, columna)
        return item.text(), item.data(ROL_SUB) or None, item.data(ROL_CHIP) or None

    # ----- interacción -----
    def _al_filtrar(self, *_):
        self._regional = self.combo_regional.currentData() or ""
        self._busqueda = self.buscador.text()
        self._llenar()
        self._cb_filtrar(self._regional, self._busqueda)

    def _al_entrar_en_fila(self, indice):
        self.delegado.fila_resaltada = indice.row()
        self.tabla.viewport().update()

    def eventFilter(self, objeto, evento):
        if self.tabla is not None and objeto is self.tabla.viewport() and evento.type() == QEvent.Leave:
            self.delegado.fila_resaltada = -1
            self.tabla.viewport().update()
        return super().eventFilter(objeto, evento)

    def _al_clic_en_fila(self, fila: int, _columna: int):
        if 0 <= fila < len(self.numeros):
            self._cb_abrir(self.numeros[fila])


# ---------------------------------------------------------------------------
# «Acumulado» (T8, S11 + L11)
# ---------------------------------------------------------------------------
TEXTO_NOTA_ACUMULADO = ("Progreso global de un rango de meses. Como cada mes se evalúa sobre 100 %, el acumulado es el "
                        "promedio de los meses del rango (por ejemplo: 80 %, 100 % y 90 % dan 90 %).")
ANCHO_MES_TABLA = 62                     # px de cada columna de mes
ANCHO_MINIMO_NOMBRE = 190                # px mínimos de la columna «Infoplaza» (con 12 meses la página se desplaza)
COL_MESES_INICIO = 3                     # «Regional»: a partir de la columna siguiente van los meses del rango
_NOMBRE_CORTO = {"capacitaciones": "Capacitaciones", "virtuales": "Cursos virtuales", "actividades": "Actividades"}


def _meses_texto(meses: Sequence[Tuple[int, int]]) -> str:
    """«4 meses: Sep 26 – Dic 26»; un solo mes: «1 mes: Sep 26»."""
    if not meses:
        return "0 meses"
    if len(meses) == 1:
        return f"1 mes: {evaluacion.etiqueta_corta(*meses[0])}"
    return f"{len(meses)} meses: {evaluacion.etiqueta_corta(*meses[0])} – {evaluacion.etiqueta_corta(*meses[-1])}"


def _nueva_tabla(columnas, paleta_: Dict[str, str], delegado=None) -> Tuple[QTableWidget, "_DelegadoRanking"]:
    """Tabla de solo lectura pintada por `_DelegadoRanking` (sin widgets por celda); columnas (texto, ancho, derecha, tooltip).

    `delegado`: función `tabla -> delegado` para usar otro delegado (el cuadro final del Histórico pinta la barra)."""
    tabla = QTableWidget(0, len(columnas))
    tabla.setObjectName("M27Ranking")
    tabla.setHorizontalHeaderLabels([c[0] for c in columnas])
    tabla.setEditTriggers(QAbstractItemView.NoEditTriggers)
    tabla.setSelectionMode(QAbstractItemView.NoSelection)
    tabla.setFocusPolicy(Qt.NoFocus)
    tabla.setShowGrid(False)
    tabla.setMouseTracking(True)
    tabla.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)       # la página entera se desplaza, no la tabla
    tabla.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    tabla.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    tabla.verticalHeader().setVisible(False)
    tabla.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
    tabla.verticalHeader().setDefaultSectionSize(ALTO_FILA)
    encabezado = tabla.horizontalHeader()
    encabezado.setFixedHeight(ALTO_ENCABEZADO)
    encabezado.setHighlightSections(False)
    encabezado.setSectionsClickable(False)
    encabezado.setStretchLastSection(False)
    for c, (_, ancho, derecha, tooltip) in enumerate(columnas):
        if ancho:
            encabezado.setSectionResizeMode(c, QHeaderView.Fixed)
            encabezado.resizeSection(c, ancho)
        else:
            encabezado.setSectionResizeMode(c, QHeaderView.Stretch)
        item = tabla.horizontalHeaderItem(c)
        item.setTextAlignment(_DERECHA if derecha else _IZQUIERDA)
        if tooltip:
            item.setToolTip(tooltip)
    tabla.setMinimumWidth(sum(c[1] for c in columnas) + ANCHO_MINIMO_NOMBRE)
    delegado = delegado(tabla) if delegado else _DelegadoRanking(paleta_, tabla)
    tabla.setItemDelegate(delegado)
    return tabla, delegado


class _VistaRango(QScrollArea):
    """Base de «Acumulado»: nota, tarjeta «Rango» (Desde / Hasta) y los resultados que cada variante pinta debajo.

    El rango se limita a los meses evaluados (septiembre 2026 → mes actual, D7/D8) y, por defecto, es todo. Si
    «Desde» queda después de «Hasta» se intercambian (mockup `:385`). Cambiar el rango, o la regional, vuelve a
    calcular y a pintar solo los resultados; los selectores y el buscador se conservan. Cada cambio sale por
    `al_cambiar(desde, hasta, regional, busqueda)` para que el cascarón lo recuerde entre pintados.
    """

    def __init__(self, ctx: "ContextoVista", desde=None, hasta=None, regional: str = "", busqueda: str = "",
                 al_cambiar=None, parent=None):
        super().__init__(parent)
        self.setObjectName("M27Scroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.oscuro = ctx.oscuro
        self.paleta = ctx.paleta
        self.hoy = ctx.hoy
        self._cb_cambiar = al_cambiar or (lambda desde, hasta, regional, busqueda: None)
        # Atributos que las pruebas y las capturas leen
        self.meses: List[Tuple[int, int]] = evaluacion.meses_hasta(ctx.hoy)
        self.desde, self.hasta = self._ajustar(desde, hasta)
        self.kpi_valor: Dict[str, QLabel] = {}
        self.kpi_titulo: Dict[str, QLabel] = {}
        self.kpi_nota: Dict[str, QLabel] = {}
        self.barra_promedio = None
        self.lbl_nota = self.lbl_vacio = self.lbl_rango_titulo = self.lbl_tabla_titulo = None
        self.lbl_sin_resultados = self.lbl_hint = self.lbl_conteo = None
        self.combo_desde = self.combo_hasta = self.combo_regional = self.buscador = self.btn_exportar = None
        self.tabla = self.delegado = None
        self.etiquetas_rango: List[QLabel] = []
        self.numeros: List[int] = []
        self._regional, self._busqueda = regional or "", busqueda or ""
        self._resultados: Optional[QWidget] = None
        self._preparar(ctx)

        interior = QWidget()
        interior.setObjectName("M27ScrollInterior")
        self._raiz = QVBoxLayout(interior)
        self._raiz.setContentsMargins(14, 14, 14, 14)
        self._raiz.setSpacing(12)
        if not self.meses:
            marco, caja = _tarjeta()
            self.lbl_vacio = _etiqueta(TEXTO_SIN_INICIO, "M27Vacio", ajustar=True)
            caja.addWidget(self.lbl_vacio)
            self._raiz.addWidget(marco)
        else:
            self.lbl_nota = _etiqueta(TEXTO_NOTA_ACUMULADO, "M27NotaInfo", ajustar=True)
            self._raiz.addWidget(self.lbl_nota)
            self._raiz.addWidget(self._construir_rango())
            self._contenedor = QWidget()
            self._caja_resultados = QVBoxLayout(self._contenedor)
            self._caja_resultados.setContentsMargins(0, 0, 0, 0)
            self._caja_resultados.setSpacing(12)
            self._raiz.addWidget(self._contenedor)
            self._reconstruir()
        self._raiz.addStretch(1)
        self.setWidget(interior)
        self.viewport().setAutoFillBackground(False)

    # ----- a cargo de cada variante -----
    def _preparar(self, ctx):
        """Datos propios de la variante antes de construir (p. ej. la lista de regionales)."""

    def _controles_extra(self, fila: QHBoxLayout):
        """Controles que van a la derecha de «Hasta» en la tarjeta «Rango»."""

    def _construir_resultados(self) -> QWidget:
        raise NotImplementedError

    # ----- rango -----
    def _ajustar(self, desde, hasta):
        """(desde, hasta) dentro de los meses evaluados y en orden; por defecto todo el rango (D7)."""
        if not self.meses:
            return None, None
        primero, ultimo = self.meses[0], self.meses[-1]
        d = primero if desde is None else min(max(tuple(desde), primero), ultimo)
        h = ultimo if hasta is None else min(max(tuple(hasta), primero), ultimo)
        return (h, d) if d > h else (d, h)

    def _combo_mes(self, actual: Tuple[int, int]) -> QComboBox:
        combo = QComboBox()
        combo.setFixedHeight(ALTO_CONTROL)
        combo.setMinimumWidth(210)
        for anio, mes in self.meses:
            combo.addItem(evaluacion.etiqueta_mes(anio, mes, self.hoy), (anio, mes))
        combo.setCurrentIndex(self.meses.index(actual))
        return combo

    def _construir_rango(self) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_rango_titulo = _etiqueta("Rango", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_rango_titulo)
        fila = QHBoxLayout()
        fila.setSpacing(10)
        self.combo_desde = self._combo_mes(self.desde)
        self.combo_hasta = self._combo_mes(self.hasta)
        for texto, combo in (("Desde", self.combo_desde), ("Hasta", self.combo_hasta)):
            etiqueta = _etiqueta(texto, "M27Etiqueta")
            self.etiquetas_rango.append(etiqueta)
            fila.addWidget(etiqueta)
            fila.addWidget(combo)
        self._controles_extra(fila)
        fila.addStretch(1)
        caja.addLayout(fila)
        self.combo_desde.currentIndexChanged.connect(self._al_cambiar_rango)
        self.combo_hasta.currentIndexChanged.connect(self._al_cambiar_rango)
        return marco

    def _al_cambiar_rango(self, *_):
        if self.combo_desde.currentData() is None or self.combo_hasta.currentData() is None:
            return
        desde, hasta = self._ajustar(self.combo_desde.currentData(), self.combo_hasta.currentData())
        for combo, mes in ((self.combo_desde, desde), (self.combo_hasta, hasta)):
            if tuple(combo.currentData()) != mes:            # intercambiados: los selectores muestran el rango real
                combo.blockSignals(True)
                combo.setCurrentIndex(self.meses.index(mes))
                combo.blockSignals(False)
        if (desde, hasta) == (self.desde, self.hasta):
            return
        self.desde, self.hasta = desde, hasta
        self._reconstruir()
        self._notificar()

    def _notificar(self):
        self._cb_cambiar(self.desde, self.hasta, self._regional, self._busqueda)

    # ----- resultados -----
    def _reconstruir(self):
        """Vuelve a calcular y pintar KPI y tabla del rango actual."""
        if self._resultados is not None:
            self._caja_resultados.removeWidget(self._resultados)
            self._resultados.setParent(None)
            self._resultados.deleteLater()
        self._resultados = self._construir_resultados()
        self._caja_resultados.addWidget(self._resultados)

    def _kpi(self, clave: str, titulo: str, valor: str, nota: str, color: Optional[str] = None, barra=None) -> QWidget:
        marco, caja = _tarjeta()
        caja.setSpacing(2)
        lbl_valor = _etiqueta(valor, "M27KpiValor")
        if color:
            lbl_valor.setStyleSheet(f"color: {color};")
        lbl_titulo = _etiqueta(titulo, "M27KpiTitulo", ajustar=True)
        lbl_nota = _etiqueta(nota, "M27KpiNota", ajustar=True)
        caja.addWidget(lbl_valor)
        caja.addWidget(lbl_titulo)
        if barra is not None:
            caja.addWidget(barra)
        caja.addWidget(lbl_nota)
        caja.addStretch(1)
        self.kpi_valor[clave], self.kpi_titulo[clave], self.kpi_nota[clave] = lbl_valor, lbl_titulo, lbl_nota
        return marco

    @staticmethod
    def _fila_kpi(tarjetas: Sequence[QWidget]) -> QWidget:
        contenedor = QWidget()
        fila = QHBoxLayout(contenedor)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(12)
        for tarjeta in tarjetas:
            fila.addWidget(tarjeta, 1)
        return contenedor

    def _kpi_promedio(self, titulo: str, promedio_decimas: Optional[int], nota: str) -> QWidget:
        """KPI del promedio del rango: valor coloreado con su banda y una barra de 0 a 110 %."""
        if promedio_decimas is None:
            self.barra_promedio = BarraProgreso(0.0, self.paleta["pista"], self.paleta["pista"])
            return self._kpi("promedio", titulo, "—", nota, barra=self.barra_promedio)
        banda = evaluacion.banda_decimas(promedio_decimas)
        self.barra_promedio = BarraProgreso(min(promedio_decimas / 10 / ESCALA_BARRA, 1.0), COLORES_BANDA[banda],
                                            self.paleta["pista"])
        tarjeta = self._kpi("promedio", titulo, f"{decimas_texto(promedio_decimas)} %", nota, COLORES_BANDA[banda],
                            self.barra_promedio)
        self.kpi_valor["promedio"].setProperty("banda", banda)
        return tarjeta

    def celda(self, fila: int, columna: int) -> Tuple[str, Optional[str], Optional[str]]:
        """(texto, segunda línea, color del chip) de una celda; lo que no tiene es None."""
        item = self.tabla.item(fila, columna)
        return item.text(), item.data(ROL_SUB) or None, item.data(ROL_CHIP) or None

    def color(self, fila: int, columna: int) -> Optional[str]:
        """Color del texto de una celda (el de su banda) o None."""
        return self.tabla.item(fila, columna).data(ROL_COLOR) or None


class VistaAcumulado(_VistaRango):
    """«Acumulado» del Modo Guerrero (S11): promedio de los meses del rango por Infoplaza, con KPI nacionales.

    Solo calcula con `evaluacion.acumulado_infoplazas` (T1) sobre `ctx.nacional`; no accede a datos ni a la nube.
    Las abiertas del catálogo cuentan todas y un mes sin registros vale 0 % (D3); las cerradas no cuentan. La
    regional limita los KPI y la tabla; la búsqueda (nombre o N.º) solo la tabla. Orden y desempate: T1 (D4).
    """

    def __init__(self, ctx: "ContextoVista", desde=None, hasta=None, regional: str = "", busqueda: str = "",
                 al_cambiar=None, al_abrir_infoplaza=None, parent=None):
        self._cb_abrir = al_abrir_infoplaza or (lambda numero: None)
        self.resultado = None
        self.filas: List[Any] = []
        self._visibles: List[Any] = []             # las filas que la tabla muestra ahora (lo que se exporta)
        super().__init__(ctx, desde, hasta, regional, busqueda, al_cambiar, parent)

    def _preparar(self, ctx):
        nacional = ctx.nacional
        self._catalogo = getattr(nacional, "infoplazas", None) or ctx.catalogo or []
        self._registros = getattr(nacional, "registros", None) or {}
        regionales = {str(i.get("regional") or "") for i in self._catalogo if not i.get("cerrada")}
        self.regionales = sorted((r for r in regionales if r), key=str.casefold)
        if self._regional not in self.regionales:
            self._regional = ""

    def _controles_extra(self, fila: QHBoxLayout):
        self.combo_regional = QComboBox()
        self.combo_regional.setFixedHeight(ALTO_CONTROL)
        self.combo_regional.setMinimumWidth(200)
        self.combo_regional.addItem(TEXTO_TODAS_REGIONALES, "")
        for regional in self.regionales:
            self.combo_regional.addItem(regional, regional)
        self.combo_regional.setCurrentIndex(max(self.combo_regional.findData(self._regional), 0))
        etiqueta = _etiqueta("Regional", "M27Etiqueta")
        self.etiquetas_rango.append(etiqueta)
        fila.addWidget(etiqueta)
        fila.addWidget(self.combo_regional)
        fila.addStretch(1)
        self.btn_exportar = QPushButton(TEXTO_EXPORTAR)
        self.btn_exportar.setObjectName("M27Exportar")
        self.btn_exportar.clicked.connect(self._exportar)
        fila.addWidget(self.btn_exportar)
        self.combo_regional.currentIndexChanged.connect(self._al_cambiar_regional)

    def _al_cambiar_regional(self, *_):
        self._regional = self.combo_regional.currentData() or ""
        self._reconstruir()
        self._notificar()

    # ----- resultados -----
    def _construir_resultados(self) -> QWidget:
        r = self.resultado = evaluacion.acumulado_infoplazas(
            self._catalogo, self._registros, self.hoy, self.desde, self.hasta, self._regional or None)
        self.filas = r.filas
        contenedor = QWidget()
        caja = QVBoxLayout(contenedor)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(12)
        caja.addWidget(self._construir_kpi(r))
        caja.addWidget(self._construir_tabla_tarjeta(r))
        return contenedor

    def _construir_kpi(self, r) -> QWidget:
        maximo = sum(f.acumulado.meses_maximo >= 1 for f in r.filas)
        sin_registros = sum(f.acumulado.con_datos == 0 for f in r.filas)
        alcance = f"Promedio de {self._regional} del rango" if self._regional else "Promedio nacional del rango"
        n = r.n_infoplazas
        return self._fila_kpi([
            self._kpi_promedio(alcance, r.promedio_decimas,
                               f"media de {n} Infoplaza{'' if n == 1 else 's'}"),
            self._kpi("evaluadas", "Infoplazas evaluadas", str(n), _meses_texto(r.meses)),
            self._kpi("maximo", f"Al máximo posible ({int(evaluacion.MAXIMO)} %)", str(maximo),
                      f"con al menos un mes en {evaluacion.MAXIMO:.1f} %", COLORES_BANDA["verde"] if maximo else None),
            self._kpi("bajo", f"Por debajo de {evaluacion.UMBRAL_AMBAR:.0f} %", str(r.bajo),
                      "promedio del rango · sin contar las que no tienen registros", COLORES_BANDA["rojo"] if r.bajo else None),
            self._kpi("sin_registros", "Sin registros en el rango", str(sin_registros),
                      "ningún mes del rango · cuentan 0 %"),
        ])

    def _construir_tabla_tarjeta(self, r) -> QWidget:
        marco, caja = _tarjeta()
        cabecera = QHBoxLayout()
        cabecera.setSpacing(10)
        titulo = "Acumulado por Infoplaza"
        if r.meses:
            titulo += f" — {evaluacion.nombre_mes_anio(*r.meses[0])} a {evaluacion.nombre_mes_anio(*r.meses[-1])}"
        self.lbl_tabla_titulo = _etiqueta(titulo, "M27TarjetaTitulo")
        cabecera.addWidget(self.lbl_tabla_titulo)
        cabecera.addStretch(1)
        self.buscador = QLineEdit()
        self.buscador.setObjectName("M27Buscador")
        self.buscador.setPlaceholderText("Buscar Infoplaza o N.º")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.setFixedHeight(ALTO_CONTROL)
        self.buscador.setMinimumWidth(240)
        self.buscador.setText(self._busqueda)
        cabecera.addWidget(self.buscador)
        caja.addLayout(cabecera)

        columnas = [("#", 48, False, ""), ("N.º", 64, False, ""), ("Infoplaza", 0, False, ""), ("Regional", 120, False, "")]
        columnas += [(evaluacion.etiqueta_corta(a, m), ANCHO_MES_TABLA, True, evaluacion.nombre_mes_anio(a, m))
                     for a, m in r.meses]
        columnas += [(f"Meses al máximo ({int(evaluacion.MAXIMO)} %)", 168, True, ""),
                     ("Promedio acumulado", 150, True, "")]
        self.tabla, self.delegado = _nueva_tabla(columnas, self.paleta)
        self.tabla.viewport().setCursor(Qt.PointingHandCursor)
        self.tabla.viewport().installEventFilter(self)
        self.tabla.entered.connect(self._al_entrar_en_fila)
        self.tabla.cellClicked.connect(self._al_clic_en_fila)
        caja.addWidget(self.tabla)
        self.lbl_sin_resultados = _etiqueta("Sin resultados.", "M27Vacio")
        caja.addWidget(self.lbl_sin_resultados)
        pie = QHBoxLayout()
        self.lbl_hint = _etiqueta("Clic en una fila para abrir el detalle mes a mes de esa Infoplaza.", "M27TarjetaNota")
        self.lbl_conteo = _etiqueta("", "M27TarjetaNota", Qt.AlignRight | Qt.AlignVCenter)
        pie.addWidget(self.lbl_hint)
        pie.addStretch(1)
        pie.addWidget(self.lbl_conteo)
        caja.addLayout(pie)
        self._llenar(r)
        self.buscador.textChanged.connect(self._al_buscar)
        return marco

    def _filtradas(self) -> List[Any]:
        texto = self._busqueda.strip().casefold()
        return [f for f in self.filas if not texto or texto in f.nombre.casefold() or texto in str(f.numero)]

    def _llenar(self, r=None):
        """Pinta las filas de T1 que cumplen la búsqueda; el puesto es la posición tras filtrar (D4)."""
        r = r or self.resultado
        visibles = self._filtradas()
        n_meses = len(r.meses)
        tabla = self.tabla
        tabla.setUpdatesEnabled(False)
        tabla.clearContents()
        tabla.setRowCount(len(visibles))
        self.numeros = []
        for fila, f in enumerate(visibles):
            self.numeros.append(f.numero)
            tabla.setItem(fila, 0, VistaNacional._item(str(fila + 1), apagado=True))
            tabla.setItem(fila, 1, VistaNacional._item(str(f.numero), apagado=True))
            tabla.setItem(fila, 2, VistaNacional._item(f.nombre or f"Infoplaza {f.numero}", negrita=True))
            tabla.setItem(fila, COL_MESES_INICIO, VistaNacional._item(f.regional or "—"))
            for k, ev in enumerate(f.tira):
                columna = COL_MESES_INICIO + 1 + k
                if ev.sin_registros:
                    tabla.setItem(fila, columna, VistaNacional._item("—", True, apagado=True))
                else:
                    tabla.setItem(fila, columna, VistaNacional._item(f"{decimas_texto(ev.total_decimas)}%", True,
                                                                     negrita=True, color=COLORES_BANDA[ev.banda]))
            a = f.acumulado
            tabla.setItem(fila, COL_MESES_INICIO + 1 + n_meses,
                          VistaNacional._item(f"{a.meses_maximo} de {a.n_meses}", True))
            tabla.setItem(fila, COL_MESES_INICIO + 2 + n_meses,
                          VistaNacional._item(f"{decimas_texto(a.promedio_decimas)} %", True,
                                              chip=COLORES_BANDA[evaluacion.banda_decimas(a.promedio_decimas)]))
        tabla.setFixedHeight(ALTO_ENCABEZADO + ALTO_FILA * len(visibles) + 2)
        tabla.setUpdatesEnabled(True)
        total = len(self.filas)
        self.lbl_conteo.setText(f"{len(visibles)} de {total} Infoplaza{'' if total == 1 else 's'}")
        tabla.setVisible(bool(visibles))
        self.lbl_sin_resultados.setVisible(not visibles)
        self._visibles = visibles
        self.btn_exportar.setEnabled(bool(visibles))
        self.btn_exportar.setToolTip(TOOLTIP_EXPORTAR if visibles else TOOLTIP_EXPORTAR_VACIO)

    def _exportar(self, *_):
        """«📥 Exportar Excel» (D11): las filas visibles (regional y búsqueda aplicadas) con las columnas del rango."""
        nombre = exportacion.nombre_archivo_acumulado(self.desde, self.hasta, self._regional)
        _exportar_excel(self, nombre, lambda: exportacion.tabla_acumulado(self._visibles, _encabezados(self.tabla)))

    # ----- interacción -----
    def _al_buscar(self, texto: str):
        self._busqueda = texto
        self._llenar()
        self._notificar()

    def _al_entrar_en_fila(self, indice):
        self.delegado.fila_resaltada = indice.row()
        self.tabla.viewport().update()

    def eventFilter(self, objeto, evento):
        if self.tabla is not None and objeto is self.tabla.viewport() and evento.type() == QEvent.Leave:
            self.delegado.fila_resaltada = -1
            self.tabla.viewport().update()
        return super().eventFilter(objeto, evento)

    def _al_clic_en_fila(self, fila: int, _columna: int):
        if 0 <= fila < len(self.numeros):
            self._cb_abrir(self.numeros[fila])


class VistaAcumuladoPropio(_VistaRango):
    """«Acumulado» del Dinamizador (L11): solo su Infoplaza, un mes por fila, sin datos nacionales.

    Solo calcula con `evaluacion.tira_mensual` y `evaluacion.acumulado` (T1) sobre `ctx.registros`. Cada fila
    trae el total del mes (banda de color o «sin registros») y el % y los puntos de cada compromiso; los KPI
    resumen el promedio del rango (mes sin registros = 0 %, D3), los meses al máximo y los meses con registros.
    """

    def __init__(self, ctx: "ContextoVista", desde=None, hasta=None, al_cambiar=None, parent=None):
        self.tira: List[Any] = []
        self.acumulado = None
        self.lbl_rango_resumen = None
        super().__init__(ctx, desde, hasta, "", "", al_cambiar, parent)

    def _preparar(self, ctx):
        self._registros = ctx.registros or {}
        info = ctx.infoplaza or {}
        self._nombre = info.get("nombre") or (f"N.º {info.get('numero')}" if info.get("numero") is not None else "")

    def _construir_resultados(self) -> QWidget:
        self.tira = evaluacion.tira_mensual(self._registros, self.hoy, self.desde, self.hasta)
        a = self.acumulado = evaluacion.acumulado(self.tira)
        meses = [(e.anio, e.mes) for e in self.tira]
        contenedor = QWidget()
        caja = QVBoxLayout(contenedor)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(12)
        caja.addWidget(self._fila_kpi([
            self._kpi_promedio("Promedio acumulado del rango", a.promedio_decimas, _meses_texto(meses)),
            self._kpi("maximo", f"Al máximo posible ({int(evaluacion.MAXIMO)} %)", f"{a.meses_maximo} de {a.n_meses}",
                      f"meses con {evaluacion.MAXIMO:.1f} %", COLORES_BANDA["verde"] if a.meses_maximo else None),
            self._kpi("con_registros", "Meses con registros", f"{a.con_datos} de {a.n_meses}",
                      "los meses sin registros cuentan 0 %"),
        ]))
        caja.addWidget(self._construir_tabla_tarjeta(meses))
        return contenedor

    def _construir_tabla_tarjeta(self, meses) -> QWidget:
        marco, caja = _tarjeta()
        cabecera = QHBoxLayout()
        cabecera.setSpacing(10)
        self.lbl_tabla_titulo = _etiqueta(f"Acumulado mes a mes — {self._nombre}".rstrip(" —"), "M27TarjetaTitulo")
        cabecera.addWidget(self.lbl_tabla_titulo)
        if meses:
            self.lbl_rango_resumen = _etiqueta(
                f"{evaluacion.nombre_mes_anio(*meses[0])} a {evaluacion.nombre_mes_anio(*meses[-1])}", "M27TarjetaNota")
            cabecera.addWidget(self.lbl_rango_resumen)
        cabecera.addStretch(1)
        caja.addLayout(cabecera)
        columnas = [("Mes", 0, False, "")]
        columnas += [(f"{_NOMBRE_CORTO[clave]} /{reglas.COMPROMISOS[clave].valor}", 150, True, "")
                     for clave in evaluacion.CLAVES_COMPROMISO]
        columnas.append(("Total mes", 150, True, ""))
        self.tabla, self.delegado = _nueva_tabla(columnas, self.paleta)
        self.tabla.setMinimumWidth(0)
        caja.addWidget(self.tabla)
        self._llenar()
        return marco

    def _llenar(self):
        tabla = self.tabla
        tabla.setUpdatesEnabled(False)
        tabla.setRowCount(len(self.tira))
        for fila, ev in enumerate(self.tira):
            tabla.setItem(fila, 0, VistaNacional._item(evaluacion.nombre_mes_anio(ev.anio, ev.mes), negrita=True,
                                                       sub="en curso" if ev.actual else None))
            for columna, clave in enumerate(evaluacion.CLAVES_COMPROMISO, 1):
                c = ev.compromiso(clave)
                tabla.setItem(fila, columna, VistaNacional._item(decimas_texto(c.decimas), True, sub=f"{c.puntos} pts"))
            if ev.sin_registros:
                total = VistaNacional._item(TEXTO_SIN_REGISTROS, True, chip=COLORES_BANDA["rojo"])
            else:
                total = VistaNacional._item(f"{decimas_texto(ev.total_decimas)} %", True, chip=COLORES_BANDA[ev.banda])
            tabla.setItem(fila, 4, total)
        tabla.setFixedHeight(ALTO_ENCABEZADO + ALTO_FILA * len(self.tira) + 2)
        tabla.setUpdatesEnabled(True)


# ---------------------------------------------------------------------------
# «Histórico 2025–2026» (T9, S12): resultado final del período cerrado nov 2025 – ago 2026, solo lectura
# ---------------------------------------------------------------------------
TEXTO_PERIODO_CERRADO = ("🔒 Período 2025–2026 cerrado (nov 2025 – ago 2026). Solo lectura. Se conserva tal como cerró: "
                         "mismas metas, mismos pesos y el resultado final. Queda guardado como una tabla estática en "
                         "Supabase, para que siga disponible aunque la hoja de Google original deje de funcionar.")
TEXTO_NOTA_PUESTO = ("El puesto regional lo calcula la app a partir del avance final (los empates se ordenan por N.º); "
                     "no es un ranking oficial.")
TEXTO_ELEGIR_INFOPLAZA = "Seleccione una Infoplaza en el cuadro inferior."
TEXTO_SIN_CIERRE = "Esta Infoplaza no tiene resultado en el cierre 2025–2026."
TEXTO_HISTORICO_VACIO = "El histórico 2025–2026 no tiene datos."
TEXTO_CARGANDO_HISTORICO = "Cargando el histórico 2025–2026…"
TEXTO_RECONOCIMIENTO = "Según cierre"
TEXTO_BONO = "Especialidad (Bonus) ⭐"
UMBRAL_VERDE_HISTORICO = 900             # décimas: ≥ 90 % de 100 es verde, ≥ 60 % ámbar (misma regla 90 / 60 que la app; el máximo del cierre es 100)
UMBRAL_AMBAR_HISTORICO = 600
# Cuadro final nacional: las columnas, etiquetas y orden del «Cuadro de Metas» (`MetasTableView`), pedido del 2026-12-30.
# La primera («#») es el número de fila que el Cuadro muestra en el encabezado vertical; el «Puesto regional» ya no va
# en la tabla (sigue en la tarjeta de la Infoplaza de arriba). Los dos tooltips son los del Cuadro, sin la referencia a un
# botón «Ver metas» que aquí no existe (un clic en la fila muestra el resultado arriba).
COLUMNAS_HISTORICO = (
    ("#", 44, False, ""),
    ("ID", 54, False, ""),
    ("Infoplaza", 0, False, ""),
    ("Regional", 100, False, ""),
    ("Provincia", 120, False, ""),
    ("Progreso (%)", 190, False, ""),
    ("Estado", 160, False, ""),
    ("Meses Subidos", 120, False, "Muestra la cantidad de meses que el dinamizador ha subido.\nPara ver más detalles haga clic en la fila."),
    ("Metas al 100%", 120, False, "Indica cuántas metas ha cumplido la infoplaza al 100%.\nPara ver más detalles haga clic en la fila."),
)
(COL_HIST_NUMERO, COL_HIST_NOMBRE, COL_HIST_REGIONAL, COL_HIST_PROVINCIA, COL_HIST_PROGRESO, COL_HIST_ESTADO,
 COL_HIST_MESES, COL_HIST_METAS) = 1, 2, 3, 4, 5, 6, 7, 8
TEXTO_TODAS = "TODAS"                                  # primera opción de los filtros Regional / Provincia del Cuadro
TEXTO_EXPORTAR_CUADRO = "📥 Exportar Metas a Excel"


def banda_historico_decimas(avance_decimas: int) -> str:
    """Banda del avance final del cierre (décimas de un máximo de 100): verde ≥ 90, ámbar ≥ 60, rojo debajo."""
    if avance_decimas >= UMBRAL_VERDE_HISTORICO:
        return "verde"
    if avance_decimas >= UMBRAL_AMBAR_HISTORICO:
        return "ambar"
    return "rojo"


def _decimal(valor: Any) -> float:
    """Número de una celda de la tabla (PostgREST devuelve NUMERIC como número o como texto); vacío = 0."""
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _cantidad_texto(valor: float) -> str:
    return str(int(valor)) if valor == int(valor) else f"{valor:g}"


@dataclass(frozen=True)
class MetaHistorica:
    """Una meta del Acuerdo 2025–2026 de una Infoplaza: cantidad lograda, puntos logrados y lo que vale."""
    clave: str
    nombre: str
    peso: float
    meta_total: float
    bonus: bool
    valor: float
    logrado: float

    @property
    def fraccion(self) -> float:
        return min(self.logrado / self.peso, 1.0) if self.peso > 0 and self.logrado > 0 else 0.0


@dataclass(frozen=True)
class ResultadoHistorico:
    numero: int
    nombre: str
    regional: str
    metas: Tuple[MetaHistorica, ...]          # las 10 metas en el orden del Acuerdo y, al final, el bono
    avance_decimas: int
    puesto: int
    total_regional: int
    reportes: Tuple[Tuple[str, bool], ...]    # («Nov 25», subió el reporte) de nov 2025 a ago 2026
    cuadro: Any = None                        # `metas2027_datos.FilaCuadro`: provincia, Estado, Meses Subidos, Metas al 100%

    @property
    def avance(self) -> float:
        return self.avance_decimas / 10

    @property
    def banda(self) -> str:
        return banda_historico_decimas(self.avance_decimas)


def resultado_historico(fila: Dict[str, Any]) -> ResultadoHistorico:
    """Resultado de una fila de `metas_historico_2025_2026`; el avance final y el puesto son los guardados al cierre."""
    from metas2027_datos import HISTORICO_MESES, HISTORICO_METAS, fila_cuadro      # constantes y reglas del cierre (T3)
    metas = tuple(MetaHistorica(m.clave, m.nombre, m.peso, m.meta_total, m.bonus, _decimal(fila.get(f"{m.clave}_valor")),
                                _decimal(fila.get(f"{m.clave}_logrado")))
                  for m in sorted(HISTORICO_METAS, key=lambda m: m.bonus))
    reportes = tuple((evaluacion.etiqueta_corta(*(int(x) for x in sufijo.split("_"))), bool(fila.get(f"reporte_{sufijo}")))
                     for sufijo, _ in HISTORICO_MESES)
    return ResultadoHistorico(_entero(fila.get("infoplaza_numero")) or 0, str(fila.get("nombre_infoplaza") or ""),
                              str(fila.get("regional") or ""), metas, round(_decimal(fila.get("avance_final")) * 10),
                              _entero(fila.get("puesto_regional")) or 0, _entero(fila.get("total_regional")) or 0, reportes,
                              fila_cuadro(fila))


def _clave_texto(texto: str) -> str:
    """Clave para ordenar texto: sin acentos ni mayúsculas («Penonomé» junto a «Penonome»)."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").casefold()


class _ItemCuadro(QTableWidgetItem):
    """Celda del cuadro final: al ordenar por encabezado se compara por `ROL_ORDEN` (ID, Progreso, «n/10» como número),
    no por el texto mostrado."""

    def __lt__(self, otro):
        a, b = self.data(ROL_ORDEN), otro.data(ROL_ORDEN)
        if a is None or b is None:
            return super().__lt__(otro)
        return a < b


class VistaHistorico(QScrollArea):
    """Cuerpo de «Histórico 2025–2026» (S12, solo lectura) para el Dinamizador y el Modo Guerrero.

    Solo pinta lo que trae `ctx.historico` (filas de `metas_historico_2025_2026`); no accede a datos ni a la nube.
    Arriba, el resultado de UNA Infoplaza: avance final (con su banda), «Reconocimiento — Según cierre», puesto
    regional (derivado por la app, no oficial), las 10 metas con su peso, cantidad y puntos logrados (más la fila del
    bono) y los reportes Sí/No de cada mes. La fuente no tiene la serie mensual del avance, así que no hay gráfico.
    El Dinamizador ve solo la suya. El Guerrero ve además el cuadro final nacional, que es el «Cuadro de Metas» de
    siempre calculado con la copia fija (mismas columnas, Estado, barra, «n/10», orden, filtros Regional / Provincia /
    Buscar, pie «Mostrando n de 431 infoplazas» y «Exportar Metas a Excel»); la tabla la pinta un delegado, sin un widget
    por fila. Un clic en una fila elige esa Infoplaza y su resultado se muestra arriba, sin salir de la pestaña. La
    elegida y los filtros salen por `al_cambiar(numero, regional, busqueda, provincia)` para que el cascarón los
    recuerde entre pintados.
    """

    def __init__(self, ctx: "ContextoVista", numero: Optional[int] = None, regional: str = "", busqueda: str = "",
                 al_cambiar=None, parent=None, provincia: str = ""):
        super().__init__(parent)
        self.setObjectName("M27Scroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.oscuro = ctx.oscuro
        self.paleta = ctx.paleta
        self.es_guerrero = ctx.es_guerrero
        self._cb_cambiar = al_cambiar or (lambda numero, regional, busqueda, provincia="": None)
        # Atributos que las pruebas y las capturas leen
        self.resultados: Dict[int, ResultadoHistorico] = {}
        self.orden: List[ResultadoHistorico] = []
        self.numeros: List[int] = []
        self.elegida: Optional[int] = None
        self.lbl_candado = self.lbl_avance = self.lbl_avance_titulo = self.lbl_infoplaza = self.lbl_nota_puesto = None
        self.lbl_reconocimiento_titulo = self.lbl_reconocimiento_valor = None
        self.lbl_puesto_titulo = self.lbl_puesto_valor = None
        self.filas_metas: Dict[str, Tuple[QLabel, QLabel, QLabel, QLabel, BarraProgreso]] = {}
        self.reportes: List[Tuple[QLabel, QLabel]] = []
        self.lbl_tabla_titulo = self.chip_congelado = self.combo_regional = self.combo_provincia = self.buscador = None
        self.btn_limpiar = self.btn_exportar = None
        self.lbl_sin_resultados = self.lbl_hint = self.lbl_conteo = self.tabla = self.delegado = None
        self._regional, self._busqueda, self._provincia = regional or "", busqueda or "", provincia or ""

        for fila in ctx.historico or []:
            r = resultado_historico(fila)
            self.resultados[r.numero] = r
        if ctx.es_guerrero:
            self.elegida = numero if numero in self.resultados else None
        else:
            propio = _entero((ctx.infoplaza or {}).get("numero"))
            self.elegida = propio if propio in self.resultados else None

        interior = QWidget()
        interior.setObjectName("M27ScrollInterior")
        self._raiz = QVBoxLayout(interior)
        self._raiz.setContentsMargins(14, 14, 14, 14)
        self._raiz.setSpacing(12)
        self.lbl_candado = _etiqueta(TEXTO_PERIODO_CERRADO, "M27NotaInfo", ajustar=True)
        self._raiz.addWidget(self.lbl_candado)
        self._detalle: Optional[QWidget] = None
        self._caja_detalle = QVBoxLayout()
        self._caja_detalle.setContentsMargins(0, 0, 0, 0)
        self._raiz.addLayout(self._caja_detalle)
        if ctx.es_guerrero:
            self._raiz.addWidget(self._construir_cuadro_nacional())
        self._reconstruir_detalle()
        self._raiz.addStretch(1)
        self.setWidget(interior)
        self.viewport().setAutoFillBackground(False)

    # ----- resultado de una Infoplaza -----
    def _reconstruir_detalle(self):
        anterior = self._detalle
        if anterior is not None:
            self._caja_detalle.removeWidget(anterior)
            anterior.setParent(None)
            anterior.deleteLater()
        self._detalle = self._construir_detalle(self.resultados.get(self.elegida) if self.elegida is not None else None)
        self._caja_detalle.addWidget(self._detalle)

    def _construir_detalle(self, r: Optional[ResultadoHistorico]) -> QWidget:
        contenedor = QWidget()
        caja = QVBoxLayout(contenedor)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(12)
        fila = QHBoxLayout()
        fila.setSpacing(12)
        fila.addWidget(self._construir_resumen(r), 2)
        fila.addWidget(self._construir_metas(r), 3)
        caja.addLayout(fila)
        caja.addWidget(self._construir_reportes(r))
        return contenedor

    def _construir_resumen(self, r: Optional[ResultadoHistorico]) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_avance = _etiqueta("—" if r is None else f"{decimas_texto(r.avance_decimas)} %", "M27Total",
                                    Qt.AlignLeft | Qt.AlignBottom)
        if r is not None:
            self.lbl_avance.setProperty("banda", r.banda)
            self.lbl_avance.setStyleSheet(f"color: {COLORES_BANDA[r.banda]};")
        else:
            self.lbl_avance.setStyleSheet(f"color: {self.paleta['mute']};")
        self.lbl_avance_titulo = _etiqueta("avance final", "M27TotalMes", Qt.AlignLeft | Qt.AlignVCenter)
        encabezado = QHBoxLayout()
        encabezado.setSpacing(10)
        encabezado.addWidget(self.lbl_avance)
        encabezado.addWidget(self.lbl_avance_titulo, 0, Qt.AlignBottom)
        encabezado.addStretch(1)
        caja.addLayout(encabezado)
        datos = QHBoxLayout()
        datos.setSpacing(24)
        self.lbl_reconocimiento_titulo = _etiqueta("Reconocimiento", "M27MiniTitulo")
        self.lbl_reconocimiento_valor = _etiqueta(TEXTO_RECONOCIMIENTO, "M27MiniValor")
        self.lbl_puesto_titulo = _etiqueta("Puesto regional", "M27MiniTitulo")
        self.lbl_puesto_valor = _etiqueta("—" if r is None else f"{r.puesto} de {r.total_regional}", "M27MiniValor")
        for titulo, valor in ((self.lbl_reconocimiento_titulo, self.lbl_reconocimiento_valor),
                              (self.lbl_puesto_titulo, self.lbl_puesto_valor)):
            columna = QVBoxLayout()
            columna.setSpacing(1)
            columna.addWidget(titulo)
            columna.addWidget(valor)
            datos.addLayout(columna)
        datos.addStretch(1)
        caja.addLayout(datos)
        texto = TEXTO_ELEGIR_INFOPLAZA if r is None else " · ".join(
            [r.nombre or f"Infoplaza {r.numero}", f"N.º {r.numero}"] + ([f"Regional {r.regional}"] if r.regional else []))
        self.lbl_infoplaza = _etiqueta(texto, "M27HistInfoplaza", ajustar=True)
        self.lbl_nota_puesto = _etiqueta(TEXTO_NOTA_PUESTO, "M27TarjetaNota", ajustar=True)
        caja.addWidget(self.lbl_infoplaza)
        caja.addWidget(self.lbl_nota_puesto)
        caja.addStretch(1)
        return marco

    def _construir_metas(self, r: Optional[ResultadoHistorico]) -> QWidget:
        from metas2027_datos import HISTORICO_METAS
        marco, caja = _tarjeta()
        caja.addWidget(_etiqueta("Acuerdo de Metas 2025–2026 — resultado final por meta", "M27TarjetaTitulo"))
        cuadricula = QGridLayout()
        cuadricula.setHorizontalSpacing(14)
        cuadricula.setVerticalSpacing(7)
        cuadricula.setColumnStretch(0, 1)
        cuadricula.setColumnStretch(4, 1)
        for c, (texto, derecha) in enumerate((("Meta", False), ("Peso", True), ("Cantidad", True), ("Logrado", True), ("", False))):
            cuadricula.addWidget(_etiqueta(texto, "M27Encabezado", Qt.AlignRight | Qt.AlignVCenter if derecha else Qt.AlignLeft | Qt.AlignVCenter), 0, c)
        self.filas_metas = {}
        por_clave = {m.clave: m for m in r.metas} if r is not None else {}
        for i, base_ in enumerate(sorted(HISTORICO_METAS, key=lambda m: m.bonus), 1):
            m = por_clave.get(base_.clave)
            nombre = _etiqueta(TEXTO_BONO if base_.bonus else base_.nombre, "M27Celda")
            peso = _etiqueta("extra" if base_.bonus else f"{_cantidad_texto(base_.peso)} %", "M27Celda", Qt.AlignRight | Qt.AlignVCenter)
            cantidad = _etiqueta("—" if m is None else f"{_cantidad_texto(m.valor)} / {_cantidad_texto(base_.meta_total)}",
                                 "M27Celda", Qt.AlignRight | Qt.AlignVCenter)
            if m is None or (base_.bonus and m.logrado <= 0):
                logrado_texto = "—"
            else:
                logrado_texto = f"{'+' if base_.bonus else ''}{m.logrado:.1f} %"
            logrado = _etiqueta(logrado_texto, "M27CeldaPuntos", Qt.AlignRight | Qt.AlignVCenter)
            completa = m is not None and m.fraccion >= 1.0
            barra = BarraProgreso(0.0 if m is None else m.fraccion,
                                  COLORES_BANDA["verde"] if completa else self.paleta["cian"], self.paleta["pista"])
            if m is not None:
                logrado.setToolTip(f"{m.logrado:.2f} de {_cantidad_texto(base_.peso)} puntos")
            for c, w in enumerate((nombre, peso, cantidad, logrado)):
                cuadricula.addWidget(w, i, c)
            cuadricula.addWidget(barra, i, 4)
            self.filas_metas[base_.clave] = (nombre, peso, cantidad, logrado, barra)
        caja.addLayout(cuadricula)
        caja.addStretch(1)
        return marco

    def _construir_reportes(self, r: Optional[ResultadoHistorico]) -> QWidget:
        from metas2027_datos import HISTORICO_MESES
        marco, caja = _tarjeta()
        cabecera = QHBoxLayout()
        cabecera.setSpacing(10)
        cabecera.addWidget(_etiqueta("Reportes por mes del período", "M27TarjetaTitulo"))
        cabecera.addWidget(_etiqueta("Sí = la Infoplaza subió su reporte ese mes", "M27TarjetaNota"))
        cabecera.addStretch(1)
        caja.addLayout(cabecera)
        tira = QHBoxLayout()
        tira.setSpacing(8)
        self.reportes = []
        for k, (sufijo, _) in enumerate(HISTORICO_MESES):
            etiqueta_mes = evaluacion.etiqueta_corta(*(int(x) for x in sufijo.split("_")))
            if r is None:
                texto, estado = "—", "na"
            else:
                texto, estado = ("Sí", "si") if r.reportes[k][1] else ("No", "no")
            mes = _etiqueta(etiqueta_mes, "M27ReporteMes", Qt.AlignHCenter)
            chip = _etiqueta(texto, "M27ReporteChip", Qt.AlignHCenter | Qt.AlignVCenter)
            chip.setProperty("reporte", estado)
            columna = QVBoxLayout()
            columna.setSpacing(4)
            columna.addWidget(mes)
            columna.addWidget(chip, 0, Qt.AlignHCenter)
            tira.addLayout(columna, 1)
            self.reportes.append((mes, chip))
        caja.addLayout(tira)
        return marco

    # ----- cuadro final nacional (solo Guerrero) -----
    def _construir_cuadro_nacional(self) -> QWidget:
        marco, caja = _tarjeta()
        cabecera = QHBoxLayout()
        cabecera.setSpacing(10)
        self.lbl_tabla_titulo = _etiqueta("Cuadro final nacional 2025–2026", "M27TarjetaTitulo")
        self.chip_congelado = _etiqueta("congelado", "M27ChipCongelado")
        self.chip_congelado.setProperty("tipo", "congelado")       # con la propiedad gana a la regla «QFrame#M27Tarjeta QLabel» (fondo transparente)
        cabecera.addWidget(self.lbl_tabla_titulo)
        cabecera.addWidget(self.chip_congelado)
        cabecera.addStretch(1)
        caja.addLayout(cabecera)

        # Filtros del Cuadro de Metas: «Regional:» [TODAS], «Provincia:» [TODAS], «Buscar:» [Nombre o # Infoplaza], «🧹 Limpiar»
        filtros = QHBoxLayout()
        filtros.setSpacing(10)
        self.combo_regional = QComboBox()
        self.combo_regional.setFixedHeight(ALTO_CONTROL)
        self.combo_regional.setMinimumWidth(180)
        self.combo_regional.addItem(TEXTO_TODAS, "")
        for regional in sorted({r.regional for r in self.resultados.values() if r.regional}):
            self.combo_regional.addItem(regional, regional)
        self.combo_regional.setCurrentIndex(max(self.combo_regional.findData(self._regional), 0))
        self._regional = self.combo_regional.currentData() or ""
        self.combo_provincia = QComboBox()
        self.combo_provincia.setFixedHeight(ALTO_CONTROL)
        self.combo_provincia.setMinimumWidth(180)
        self._llenar_provincias(self._provincia)
        self.buscador = QLineEdit()
        self.buscador.setObjectName("M27Buscador")
        self.buscador.setPlaceholderText("Nombre o # Infoplaza")
        self.buscador.setClearButtonEnabled(True)
        self.buscador.setFixedHeight(ALTO_CONTROL)
        self.buscador.setFixedWidth(220)
        self.buscador.setText(self._busqueda)
        self.btn_limpiar = QPushButton("🧹 Limpiar")
        self.btn_limpiar.setObjectName("M27Limpiar")
        self.btn_limpiar.setCursor(Qt.PointingHandCursor)
        self.btn_limpiar.clicked.connect(self._limpiar_filtros)
        self.btn_exportar = QPushButton(TEXTO_EXPORTAR_CUADRO)
        self.btn_exportar.setObjectName("M27ExportarCuadro")
        self.btn_exportar.setCursor(Qt.PointingHandCursor)
        self.btn_exportar.clicked.connect(self._exportar)
        for etiqueta, control in (("Regional:", self.combo_regional), ("Provincia:", self.combo_provincia),
                                  ("Buscar:", self.buscador)):
            filtros.addWidget(_etiqueta(etiqueta, "M27FiltroEtiqueta"))
            filtros.addWidget(control)
        filtros.addWidget(self.btn_limpiar)
        filtros.addStretch(1)
        filtros.addWidget(self.btn_exportar)
        caja.addLayout(filtros)

        self.tabla, self.delegado = _nueva_tabla(COLUMNAS_HISTORICO, self.paleta,
                                                 lambda tabla: _DelegadoCuadro(self.paleta, self.oscuro, tabla))
        self.tabla.setMinimumWidth(0)
        self.tabla.viewport().setCursor(Qt.PointingHandCursor)
        self.tabla.viewport().installEventFilter(self)
        self.tabla.entered.connect(self._al_entrar_en_fila)
        self.tabla.cellClicked.connect(self._al_clic_en_fila)
        self.tabla.model().layoutChanged.connect(self._tras_ordenar)       # el orden por encabezado mueve las filas
        caja.addWidget(self.tabla)
        self.lbl_sin_resultados = _etiqueta("Sin resultados.", "M27Vacio")
        caja.addWidget(self.lbl_sin_resultados)
        pie = QHBoxLayout()
        self.lbl_hint = _etiqueta("Clic en una fila para ver el resultado de esa Infoplaza.", "M27TarjetaNota")
        self.lbl_conteo = _etiqueta("", "M27TarjetaNota", Qt.AlignRight | Qt.AlignVCenter)
        pie.addWidget(self.lbl_hint)
        pie.addStretch(1)
        pie.addWidget(self.lbl_conteo)
        caja.addLayout(pie)
        self._llenar()
        self.combo_regional.currentIndexChanged.connect(self._al_cambiar_regional)
        self.combo_provincia.currentIndexChanged.connect(self._al_filtrar)
        self.buscador.textChanged.connect(self._al_filtrar)
        return marco

    def _llenar_provincias(self, elegida: str = ""):
        """Provincias de la regional elegida (todas con «TODAS»); conserva `elegida` si sigue existiendo, como el Cuadro."""
        provincias = sorted({r.cuadro.provincia for r in self.resultados.values()
                             if r.cuadro.provincia and (not self._regional or r.regional == self._regional)})
        combo = self.combo_provincia
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(TEXTO_TODAS, "")
        for provincia in provincias:
            combo.addItem(provincia, provincia)
        combo.setCurrentIndex(max(combo.findData(elegida), 0))
        self._provincia = combo.currentData() or ""
        combo.blockSignals(False)

    def _filtradas(self) -> List[ResultadoHistorico]:
        """Progreso de mayor a menor, empates por N.º (D4); Regional, Provincia y Buscar (nombre o # Infoplaza) se combinan."""
        texto = self._busqueda.lower().strip()
        elegidas = [r for r in self.resultados.values()
                    if (not self._regional or r.regional == self._regional)
                    and (not self._provincia or r.cuadro.provincia == self._provincia)
                    and (not texto or texto in r.nombre.lower() or texto in str(r.numero))]
        elegidas.sort(key=lambda r: (-r.avance_decimas, r.numero))
        return elegidas

    def _llenar(self):
        """Vuelve a pintar la tabla con el filtro y la búsqueda actuales; el # es la posición tras filtrar."""
        self.orden = visibles = self._filtradas()
        tabla = self.tabla
        tabla.setUpdatesEnabled(False)
        tabla.setSortingEnabled(False)                 # se llena en el orden por defecto y luego se activa el orden por encabezado
        tabla.clearContents()
        tabla.setRowCount(len(visibles))
        self.numeros = []
        for fila, r in enumerate(visibles):
            self.numeros.append(r.numero)
            c = r.cuadro
            tabla.setItem(fila, 0, self._celda(str(fila + 1), apagado=True, orden=fila))
            tabla.setItem(fila, COL_HIST_NUMERO, self._celda(str(r.numero), centrada=True, orden=r.numero))
            nombre = self._celda(r.nombre or f"Infoplaza {r.numero}", orden=_clave_texto(r.nombre or f"Infoplaza {r.numero}"))
            nombre.setToolTip(nombre.text())
            tabla.setItem(fila, COL_HIST_NOMBRE, nombre)
            regional = r.regional or "S/R"
            tabla.setItem(fila, COL_HIST_REGIONAL, self._celda(regional, orden=_clave_texto(regional)))
            provincia = c.provincia or "S/P"
            tabla.setItem(fila, COL_HIST_PROVINCIA, self._celda(provincia, orden=_clave_texto(provincia)))
            progreso = self._celda(f"{c.avance:.1f}%", orden=c.avance_decimas)
            progreso.setData(ROL_PROGRESO, c.avance)
            progreso.setData(ROL_COLOR, c.color)
            tabla.setItem(fila, COL_HIST_PROGRESO, progreso)
            tabla.setItem(fila, COL_HIST_ESTADO, self._celda(c.estado_texto, centrada=True, color=c.color,
                                                             orden=_clave_texto(c.estado_texto)))
            tabla.setItem(fila, COL_HIST_MESES, self._celda(f"{c.meses_subidos}/{c.meses_total}", centrada=True,
                                                            orden=c.meses_subidos))
            tabla.setItem(fila, COL_HIST_METAS, self._celda(f"{c.metas_completas}/{c.metas_total}", centrada=True,
                                                            orden=c.metas_completas))
        tabla.setFixedHeight(ALTO_ENCABEZADO + ALTO_FILA * len(visibles) + 2)
        # Como `rebuild_table` del Cuadro: cada vez que cambia lo visible vuelve el orden por Progreso (%) descendente
        # (las filas ya entraron en ese orden, con los empates por N.º; el orden es estable); el encabezado queda clicable.
        encabezado = tabla.horizontalHeader()
        encabezado.blockSignals(True)
        encabezado.setSortIndicator(COL_HIST_PROGRESO, Qt.DescendingOrder)
        encabezado.blockSignals(False)
        tabla.setSortingEnabled(True)
        encabezado.setSectionsClickable(True)
        tabla.setUpdatesEnabled(True)
        self.lbl_conteo.setText(f"Mostrando {len(visibles)} de {len(self.resultados)} infoplazas")
        tabla.setVisible(bool(visibles))
        self.lbl_sin_resultados.setVisible(not visibles)
        self.btn_exportar.setEnabled(bool(visibles))
        self.btn_exportar.setToolTip(TOOLTIP_EXPORTAR_CUADRO if visibles else TOOLTIP_EXPORTAR_VACIO)
        self.btn_limpiar.setVisible(bool(self._regional or self._provincia or self._busqueda.strip()))
        self._tras_ordenar()

    @staticmethod
    def _celda(texto: str, centrada: bool = False, color: Optional[str] = None, apagado: bool = False,
               orden: Any = None) -> QTableWidgetItem:
        """Celda del cuadro: ID, Estado y contadores centrados, el resto a la izquierda, como en el Cuadro de Metas.
        `orden` es la clave con la que se ordena al hacer clic en el encabezado."""
        item = _ItemCuadro(texto)
        item.setFlags(Qt.ItemIsEnabled)
        item.setTextAlignment(int(Qt.AlignCenter) if centrada else _IZQUIERDA)
        if color:
            item.setData(ROL_COLOR, color)
        if apagado:
            item.setData(ROL_APAGADO, True)
        if orden is not None:
            item.setData(ROL_ORDEN, orden)
        return item

    def _tras_ordenar(self, *_):
        """Después de llenar o de ordenar por encabezado: `numeros` / `orden` siguen a las filas, el «#» vuelve a ser 1..n
        (la posición, como el encabezado vertical del Cuadro) y la fila elegida se sigue marcando."""
        tabla = self.tabla
        numeros = []
        for fila in range(tabla.rowCount()):
            item = tabla.item(fila, COL_HIST_NUMERO)
            if item is None:
                return                                   # a medias (se está llenando)
            numeros.append(int(item.text()))
        self.numeros = numeros
        self.orden = [self.resultados[n] for n in numeros]
        modelo = tabla.model()
        modelo.blockSignals(True)                         # renumerar no debe volver a ordenar
        for fila in range(len(numeros)):
            tabla.item(fila, 0).setText(str(fila + 1))
        modelo.blockSignals(False)
        self.delegado.fila_resaltada = -1
        self._marcar_elegida()

    def celda(self, fila: int, columna: int) -> Tuple[str, Optional[str], Optional[str]]:
        """(texto, segunda línea, color del chip) de una celda de la tabla; lo que no tiene es None."""
        item = self.tabla.item(fila, columna)
        return item.text(), item.data(ROL_SUB) or None, item.data(ROL_CHIP) or None

    def _marcar_elegida(self):
        self.delegado.fila_elegida = self.numeros.index(self.elegida) if self.elegida in self.numeros else -1
        self.tabla.viewport().update()

    # ----- interacción -----
    def seleccionar(self, numero: int):
        """Muestra arriba el resultado de esa Infoplaza (clic en su fila) y lleva la vista al inicio."""
        if numero not in self.resultados:
            return
        self.elegida = numero
        self._reconstruir_detalle()
        self._marcar_elegida()
        self.verticalScrollBar().setValue(0)
        self._cb_cambiar(self.elegida, self._regional, self._busqueda, self._provincia)

    def _al_cambiar_regional(self, *_):
        """Cambiar la regional rehace las provincias (conserva la elegida si sigue ahí) y vuelve a filtrar."""
        self._regional = self.combo_regional.currentData() or ""
        self._llenar_provincias(self._provincia)
        self._al_filtrar()

    def _al_filtrar(self, *_):
        self._regional = self.combo_regional.currentData() or ""
        self._provincia = self.combo_provincia.currentData() or ""
        self._busqueda = self.buscador.text()
        self._llenar()
        self._cb_cambiar(self.elegida, self._regional, self._busqueda, self._provincia)

    def _limpiar_filtros(self, *_):
        """«🧹 Limpiar»: Regional, Provincia y Buscar vuelven a su estado inicial (`clear_filters` del Cuadro)."""
        self.combo_regional.blockSignals(True)
        self.combo_regional.setCurrentIndex(0)
        self.combo_regional.blockSignals(False)
        self.buscador.blockSignals(True)
        self.buscador.clear()
        self.buscador.blockSignals(False)
        self._regional, self._busqueda = "", ""
        self._llenar_provincias("")
        self._al_filtrar()

    def _exportar(self, *_):
        """«📥 Exportar Metas a Excel»: el libro del Cuadro con las filas filtradas, en el orden de los datos (por N.º,
        no el del clic en el encabezado), con los mismos diálogos y avisos que el Cuadro de Metas."""
        if not self.numeros:                              # el botón está deshabilitado; por si se llamara de otra forma
            QMessageBox.information(self, "Exportar", "No hay datos para exportar.")
            return
        filas = sorted((self.resultados[n].cuadro for n in self.numeros), key=lambda f: f.numero)
        _exportar_como_el_cuadro(self, exportacion.nombre_archivo_cuadro(ahora_actual()),
                                 lambda: exportacion.tabla_cuadro(filas))

    def _al_entrar_en_fila(self, indice):
        self.delegado.fila_resaltada = indice.row()
        self.tabla.viewport().update()

    def eventFilter(self, objeto, evento):
        if self.tabla is not None and objeto is self.tabla.viewport() and evento.type() == QEvent.Leave:
            self.delegado.fila_resaltada = -1
            self.tabla.viewport().update()
        return super().eventFilter(objeto, evento)

    def _al_clic_en_fila(self, fila: int, _columna: int):
        """Elige la Infoplaza de la fila clicada leyendo su N.º de la propia fila (correcto aunque se haya ordenado)."""
        item = self.tabla.item(fila, COL_HIST_NUMERO)
        if item is not None:
            self.seleccionar(int(item.text()))


# ---------------------------------------------------------------------------
# «Reglas y datos» (T10, S13)
# ---------------------------------------------------------------------------
ENCABEZADOS_REGLAS = ("Compromiso", "Valor", "Meta", "Cómo suma puntos", "De dónde sale", "Estado")
# Orden de las filas = el del mockup (`index.html:458-463`) / PROPUESTA §2; una clave nueva en las fuentes va al final.
ORDEN_FILAS_REGLAS = ("capacitaciones", "virtuales", "formacion", "actividades", "redes", "desafio")
# Pestaña del Informe de donde sale cada compromiso (mockup `:458-461`).
ORIGEN_INFORME = {"capacitaciones": "Informe → I. Capacitaciones", "virtuales": "Informe → Cursos Virtuales",
                  "actividades": "Informe → II. Actividades"}
GUION_SIN_ACCESO = "—"
QUIEN_VE_QUE = (        # mockup `:468-472`, sin las filas del Desafío (fuera de esta etapa)
    ("", "Dinamizador", "Guerrero / Facilitador"),
    ("Su Infoplaza, mes a mes", "✔", "✔ (cualquiera)"),
    ("Ranking y promedios nacionales", "—", "✔"),
    ("Acumulado por rango de meses", "✔ (el suyo)", "✔ (todas)"),
    ("Histórico 2025–2026", "✔ (el suyo)", "✔ (todos)"),
)
TITULO_QUIEN_VE = "Quién ve qué"
TITULO_QUE_VE_DINAMIZADOR = "Qué ve el Dinamizador"


def quien_ve_que(es_guerrero: bool) -> List[List[str]]:
    """Filas de la tarjeta «Quién ve qué». El Modo Guerrero es de uso exclusivo de los facilitadores: la interfaz del
    Dinamizador no lo menciona, así que a él solo se le muestra lo que ve (columna «Dinamizador», sin las filas que no
    ve, marcadas con «—»). Con el Modo Guerrero activo, la tabla completa de `QUIEN_VE_QUE`."""
    if es_guerrero:
        return [list(f) for f in QUIEN_VE_QUE]
    return [[f[0], f[1]] for f in QUIEN_VE_QUE if f[1] != GUION_SIN_ACCESO]


BLOQUE_CAPACITACIONES, BLOQUE_ACTIVIDADES = 70, 30      # S13 / mockup `:464`: reparto del 100 % con los cinco compromisos
GUION = "—"
_DINAMIZADOR, _ALIADA = "Dinamizador", "Institución aliada"
_USUARIO_VIRTUAL = "Usuario de la Infoplaza"


def _periodo_inicio_texto() -> str:
    """«septiembre 2026»: el primer mes que se evalúa, tal como lo fija `metas2027_reglas`."""
    return f"{reglas.MESES[reglas.INICIO_MES - 1].lower()} {reglas.INICIO_ANIO}"


def _numero_texto(valor: float) -> str:
    return f"{valor:g}"


def como_suma_puntos(clave: str) -> str:
    """«Cómo suma puntos» de un compromiso, con los puntos que de verdad da cada `puntos_*` de `metas2027_reglas`.

    Se prueba la función con un registro de cada tramo (categoría, horas, quien) y se lee el puntaje que devuelve: si
    cambia la regla, cambia el texto. Los tramos de horas (1 h, 2 h, 3 h o más; hasta 10, hasta 50, más de 50) son los
    del mockup (`index.html:458-461`).
    """
    tecnologia = sorted(reglas.CATEGORIAS_TECNOLOGIA)[0]
    otra = "Otras"
    if clave == "capacitaciones":
        f = reglas.puntos_capacitacion
        categoria = (f(tecnologia, 1, None).categoria, f(otra, 1, None).categoria)
        duracion = [f(otra, h, None).duracion for h in (1, 2, 3)]
        quien = (f(otra, 1, _ALIADA).quien, f(otra, 1, _DINAMIZADOR).quien)
        return (f"Categoría (Tecnología e IA o Tecnología {categoria[0]} · otras {categoria[1]}) + "
                f"Duración (1h {duracion[0]} · 2h {duracion[1]} · 3h+ {duracion[2]}) + "
                f"Imparte (aliada {quien[0]} · Dinamizador {quien[1]})")
    if clave == "virtuales":
        f = reglas.puntos_curso_virtual
        categoria = (f(tecnologia, 1, None).categoria, f(otra, 1, None).categoria)
        duracion = [f(otra, h, None).duracion for h in (1, 11, 51)]
        quien = (f(otra, 1, _USUARIO_VIRTUAL).quien, f(otra, 1, _DINAMIZADOR).quien)
        return (f"Categoría (Tecnología e IA o Tecnología {categoria[0]} · otras {categoria[1]}) + "
                f"Duración (1–10h {duracion[0]} · más de 10 a 50h {duracion[1]} · más de 50h {duracion[2]}) + "
                f"Participante (usuario {quien[0]} · Dinamizador {quien[1]})")
    f = reglas.puntos_actividad
    duracion = [f(h, None).duracion for h in (1, 2, 3)]
    quien = (f(1, _ALIADA).quien, f(1, _DINAMIZADOR).quien)
    return (f"Categoría (siempre {f(1, None).categoria}) + "
            f"Duración (1h {duracion[0]} · 2h {duracion[1]} · 3h+ {duracion[2]}) + "
            f"Responsable (aliada {quien[0]} · Dinamizador {quien[1]})")


class VistaReglas(QScrollArea):
    """Cuerpo de «Reglas y datos» (S13, solo lectura; igual para el Dinamizador y el Modo Guerrero salvo la tarjeta de
    acceso: el Dinamizador no ve ninguna mención al Modo Guerrero, ver `quien_ve_que`).

    No accede a datos ni a la nube y no pide ninguna descarga: todo se lee de las fuentes únicas en el momento de
    pintar (nada se copia a mano): compromisos, metas y valores de `metas2027_reglas.COMPROMISOS`; puntos por registro
    de las funciones `puntos_*` (ver `como_suma_puntos`); pendientes, bandas de color y aviso del máximo de
    `metas2027_evaluacion`; tablas de `metas2027_datos` (`TABLAS_METAS2027` de los compromisos y `HISTORICO_TABLA`).
    Los textos que no son un valor de esas fuentes son los de S13 / el mockup (`index.html:456-482`).
    """

    def __init__(self, ctx: "ContextoVista", parent=None):
        super().__init__(parent)
        self.setObjectName("M27Scroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.oscuro = ctx.oscuro
        self.paleta = ctx.paleta
        # Atributos que las pruebas y las capturas leen
        self.encabezados: List[str] = list(ENCABEZADOS_REGLAS)
        self.filas: Dict[str, Tuple[QLabel, ...]] = {}
        self.quien_ve: List[List[str]] = quien_ve_que(ctx.es_guerrero)
        self.es_guerrero = ctx.es_guerrero
        self.lbl_reglas_calculo: List[QLabel] = []
        self.lbl_reglas_meses: List[QLabel] = []
        self.chips_banda: Dict[str, QLabel] = {}
        self.fuentes: Dict[str, Tuple[QLabel, QLabel]] = {}

        interior = QWidget()
        interior.setObjectName("M27ScrollInterior")
        raiz = QVBoxLayout(interior)
        raiz.setContentsMargins(14, 14, 14, 14)
        raiz.setSpacing(12)
        self.lbl_nota = _etiqueta(
            f"Se evalúa mes a mes desde {_periodo_inicio_texto()}. Cada mes es independiente y vale 100 %: "
            f"Capacitaciones {BLOQUE_CAPACITACIONES} % + Actividades {BLOQUE_ACTIVIDADES} % "
            "cuando estén definidos los 5 compromisos. Al iniciar un mes los puntos vuelven a cero.", "M27NotaInfo", ajustar=True)
        self.lbl_aviso_maximo = _etiqueta(evaluacion.AVISO_MAXIMO, "M27Aviso", ajustar=True)   # va en «Cómo se evalúa cada mes»
        raiz.addWidget(self.lbl_nota)
        raiz.addWidget(self._construir_tabla())
        cuadricula = QGridLayout()
        cuadricula.setHorizontalSpacing(12)
        cuadricula.setVerticalSpacing(12)
        cuadricula.setColumnStretch(0, 1)
        cuadricula.setColumnStretch(1, 1)
        cuadricula.addWidget(self._construir_quien_ve(), 0, 0)
        cuadricula.addWidget(self._construir_calculo(), 0, 1)
        cuadricula.addWidget(self._construir_meses(), 1, 0)
        cuadricula.addWidget(self._construir_datos(), 1, 1)
        raiz.addLayout(cuadricula)
        raiz.addStretch(1)
        self.setWidget(interior)
        self.viewport().setAutoFillBackground(False)

    # ----- piezas -----
    @staticmethod
    def _vinetas(caja: QVBoxLayout, textos: Sequence[str]) -> List[QLabel]:
        etiquetas = []
        for texto in textos:
            fila = QHBoxLayout()
            fila.setSpacing(8)
            fila.addWidget(_etiqueta("•", "M27Vineta", Qt.AlignLeft | Qt.AlignTop), 0, Qt.AlignTop)
            lbl = _etiqueta(texto, "M27Vineta", Qt.AlignLeft | Qt.AlignTop, ajustar=True)
            fila.addWidget(lbl, 1)
            caja.addLayout(fila)
            etiquetas.append(lbl)
        return etiquetas

    @staticmethod
    def _separador() -> QFrame:
        linea = QFrame()
        linea.setObjectName("M27Linea")
        return linea

    def _construir_tabla(self) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_titulo_tabla = _etiqueta("Reglas y de dónde sale cada dato", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_titulo_tabla)
        contenedor = QWidget()
        contenedor.setObjectName("M27Cuadricula")
        rejilla = QGridLayout(contenedor)
        rejilla.setContentsMargins(0, 0, 0, 0)
        rejilla.setHorizontalSpacing(14)
        rejilla.setVerticalSpacing(8)
        for c, estiramiento in enumerate((3, 1, 1, 8, 4, 3)):
            rejilla.setColumnStretch(c, estiramiento)
        for c, texto in enumerate(self.encabezados):
            rejilla.addWidget(_etiqueta(texto, "M27Encabezado"), 0, c)
        pendientes = {p.clave: p for p in evaluacion.PENDIENTES}
        claves = list(reglas.COMPROMISOS) + list(pendientes)
        orden = [k for k in ORDEN_FILAS_REGLAS if k in claves] + [k for k in claves if k not in ORDEN_FILAS_REGLAS]
        for i, clave in enumerate(orden):
            r = 1 + 2 * i
            rejilla.addWidget(self._separador(), r, 0, 1, len(self.encabezados))
            if clave in reglas.COMPROMISOS:
                comp = reglas.COMPROMISOS[clave]
                celdas = [comp.nombre, f"{comp.valor} %", f"{comp.meta} pts", como_suma_puntos(clave),
                          ORIGEN_INFORME.get(clave, GUION), "Automático"]
                estado = "ok"
            else:
                p = pendientes[clave]
                celdas = [p.nombre, GUION, GUION, GUION, GUION, p.texto]
                estado = "pendiente"
            etiquetas = []
            for c, texto in enumerate(celdas):
                if c == 5:
                    lbl = _etiqueta(texto, "M27ChipEstado", Qt.AlignLeft | Qt.AlignVCenter)
                    lbl.setProperty("estado", estado)
                    rejilla.addWidget(lbl, r + 1, c, Qt.AlignLeft | Qt.AlignVCenter)
                else:
                    lbl = _etiqueta(texto, "M27CeldaPuntos" if c == 0 else "M27Celda", Qt.AlignLeft | Qt.AlignVCenter,
                                    ajustar=True)
                    rejilla.addWidget(lbl, r + 1, c)
                etiquetas.append(lbl)
            self.filas[clave] = tuple(etiquetas)
        caja.addWidget(contenedor)
        return marco

    def _construir_quien_ve(self) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_titulo_quien = _etiqueta(TITULO_QUIEN_VE if self.es_guerrero else TITULO_QUE_VE_DINAMIZADOR,
                                          "M27TarjetaTitulo")
        caja.addWidget(self.lbl_titulo_quien)
        contenedor = QWidget()
        contenedor.setObjectName("M27Cuadricula")
        rejilla = QGridLayout(contenedor)
        rejilla.setContentsMargins(0, 0, 0, 0)
        rejilla.setHorizontalSpacing(14)
        rejilla.setVerticalSpacing(7)
        rejilla.setColumnStretch(0, 3)
        rejilla.setColumnStretch(1, 2)
        if self.es_guerrero:
            rejilla.setColumnStretch(2, 2)
        for r, fila in enumerate(self.quien_ve):
            for c, texto in enumerate(fila):
                nombre = "M27Encabezado" if r == 0 else "M27Celda"
                rejilla.addWidget(_etiqueta(texto, nombre, Qt.AlignLeft | Qt.AlignVCenter, ajustar=True), r, c)
        caja.addWidget(contenedor)
        caja.addStretch(1)
        return marco

    def _construir_calculo(self) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_titulo_calculo = _etiqueta("Reglas de cálculo aplicadas", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_titulo_calculo)
        primero = next(iter(reglas.COMPROMISOS.values()))
        textos = [
            f"El porcentaje es proporcional a los puntos ({_numero_texto(primero.meta / 2)} de {primero.meta} pts = 50 % "
            "del compromiso). Al pasar la meta sigue en 100 % y se muestran igual los puntos acumulados.",
            "Los porcentajes se muestran con un decimal (7.5 % en lugar de 8 %).",
            f"La duración se escribe en horas y no puede ser menor a {reglas.HORAS_MINIMAS}.",
            f"Participantes: sin mínimo exigido; el campo trae {reglas.PARTICIPANTES_POR_DEFECTO} por defecto.",
            "El acumulado de un rango es el promedio de sus meses.",
        ]
        self.lbl_reglas_calculo = self._vinetas(caja, textos)
        caja.addStretch(1)
        return marco

    def _construir_meses(self) -> QWidget:
        marco, caja = _tarjeta()
        self.lbl_titulo_meses = _etiqueta("Cómo se evalúa cada mes", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_titulo_meses)
        textos = [
            f"Se evalúa desde {_periodo_inicio_texto()}, mes a mes, sin fecha de cierre.",
            "Un mes sin registros cuenta como 0 %.",
            "Los meses que aún no inician no se cuentan.",
            "Los registros sin mes no suman.",
        ]
        self.lbl_reglas_meses = self._vinetas(caja, textos)
        caja.addSpacing(4)
        caja.addWidget(_etiqueta("Colores del total del mes", "M27Encabezado"))
        fila = QHBoxLayout()
        fila.setSpacing(8)
        simbolos = (("verde", "Verde ≥", evaluacion.UMBRAL_VERDE), ("ambar", "Ámbar ≥", evaluacion.UMBRAL_AMBAR),
                    ("rojo", "Rojo <", evaluacion.UMBRAL_AMBAR))
        for banda, prefijo, umbral in simbolos:
            chip = _etiqueta(f"{prefijo} {umbral:.1f} %", "M27ChipBanda", Qt.AlignCenter)
            chip.setStyleSheet(f"background: {COLORES_BANDA[banda]}; color: #0f172a; border-radius: 9px; "
                               "padding: 3px 12px; font-size: 13px; font-weight: bold;")
            fila.addWidget(chip)
            self.chips_banda[banda] = chip
        fila.addStretch(1)
        caja.addLayout(fila)
        caja.addWidget(self.lbl_aviso_maximo)
        caja.addStretch(1)
        return marco

    def _construir_datos(self) -> QWidget:
        import metas2027_datos as datos          # reexporta TABLAS_METAS2027 (el módulo de la nube no se importa aquí: M27 es ligero)
        marco, caja = _tarjeta()
        self.lbl_titulo_datos = _etiqueta("De dónde salen los datos", "M27TarjetaTitulo")
        caja.addWidget(self.lbl_titulo_datos)
        rejilla = QGridLayout()
        rejilla.setHorizontalSpacing(14)
        rejilla.setVerticalSpacing(8)
        rejilla.setColumnStretch(0, 1)
        rejilla.setColumnStretch(1, 2)
        filas = [(clave, reglas.COMPROMISOS[clave].nombre, f"Supabase · {datos.TABLAS_METAS2027.get(clave, GUION)}")
                 for clave in reglas.COMPROMISOS]
        meses = datos.HISTORICO_MESES
        periodo = " – ".join(evaluacion.etiqueta_corta(*(int(x) for x in meses[i][0].split("_"))) for i in (0, -1))
        filas.append(("historico", f"{TITULOS_PESTANA['hist']} ({periodo})",
                      f"Supabase · {datos.HISTORICO_TABLA} · copia fija, solo lectura"))
        for r, (clave, nombre, destino) in enumerate(filas):
            lbl_nombre = _etiqueta(nombre, "M27CeldaPuntos", ajustar=True)
            lbl_destino = _etiqueta(destino, "M27Celda", ajustar=True)
            rejilla.addWidget(lbl_nombre, r, 0)
            rejilla.addWidget(lbl_destino, r, 1)
            self.fuentes[clave] = (lbl_nombre, lbl_destino)
        caja.addLayout(rejilla)
        caja.addStretch(1)
        return marco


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
        self._comp_sel = COMPROMISOS_ACTIVOS[0]     # compromiso cuyo detalle se ve en «Mi cumplimiento» (S7)
        self._nac_regional = ""                      # filtro regional y búsqueda del ranking de «Vista nacional» (S10)
        self._nac_busqueda = ""
        self._acu_desde: Optional[Tuple[int, int]] = None    # rango, regional y búsqueda de «Acumulado» (S11); None = todo el rango
        self._acu_hasta: Optional[Tuple[int, int]] = None
        self._acu_regional = ""
        self._acu_busqueda = ""
        self._his_numero: Optional[int] = None       # Infoplaza elegida, filtro regional y búsqueda de «Histórico 2025–2026» (S12)
        self._his_regional = ""
        self._his_provincia = ""
        self._his_busqueda = ""
        self._fuentes: Dict[Tuple, _Fuente] = {}
        self._paginas: Dict[str, _PaginaPestana] = {}
        # Precarga de lo nacional con el Modo Guerrero activo (S14): un solo temporizador, sin hilos duplicados.
        self._timer_precarga = QTimer(self)
        self._timer_precarga.setSingleShot(True)
        self._timer_precarga.timeout.connect(self._precargar_nacional)

        self._construir()
        self._reconstruir_meses()
        self._reconstruir_pestanas()
        self._actualizar_encabezado()
        self.update_theme(self.is_dark_mode)
        if self.modo_guerrero_activo:
            self._programar_precarga()               # Modo Guerrero guardado como activo: precarga tras mostrarse la ventana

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
        if not nuevo:
            self._timer_precarga.stop()              # apagado: ninguna precarga pendiente
        if not cambio:
            if nuevo:
                self._programar_precarga()           # reafirmado (p. ej. al arrancar): precarga diferida
            return
        if nuevo:
            self._precargar_nacional("refresco")     # recién activado: arranca ya (iniciar el hilo no bloquea la UI)
        self._reconstruir_pestanas()
        self._actualizar_encabezado()
        if self.isVisible():
            self._cargar_pestana_actual()
        self._render_actual()

    def _programar_precarga(self):
        """Con el Modo Guerrero ya activo (arranque): precarga lo nacional un rato después, sin frenar la ventana."""
        if not self._timer_precarga.isActive():
            self._timer_precarga.start(PRECARGA_RETARDO_INICIO_MS)

    def _precargar_nacional(self, modo: str = "pestana"):
        """Baja los datos nacionales en segundo plano para que «Vista nacional» esté lista al abrir la página.

        Solo con el Modo Guerrero activo y meses por evaluar. `_cargar` no duplica una descarga en curso y
        respeta la vigencia: lo vigente se reutiliza; «refresco» además repite un fallo o lo caducado.
        """
        if not self.modo_guerrero_activo or not self._meses:
            return
        self._cargar(("nacional",), modo)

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
        if clave == "hist":
            # El histórico no depende del mes: el Guerrero baja todas las filas; el Dinamizador, solo la suya.
            if self.modo_guerrero_activo:
                return [("historico",)]
            numero = self._numero_propio()
            return [("historico", numero)] if numero is not None else []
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
        return fuentes if (self._meses or clave == "hist") else []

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
        if llave[0] in ("catalogo", "historico"):
            return False                                     # el histórico es una copia fija: no caduca ni se vuelve a bajar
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
        # Sin padre: el hilo no debe morir con el widget mientras descarga (ver `_HILOS_VIVOS`).
        if llave[0] == "catalogo":
            return CatalogoThread()
        datos = _datos()
        if llave[0] == "historico":
            return datos.CargaHistoricoThread(llave[1] if len(llave) > 1 else None, parent=None)
        if llave[0] == "nacional":
            return datos.CargaNacionalThread(self._hoy, parent=None)
        return datos.CargaInfoplazaThread(llave[1], self._hoy, self._locales_de(llave[1]), parent=None)

    def _cargar(self, llave: Tuple, modo: str = "pestana"):
        fuente = self._fuentes.setdefault(llave, _Fuente())
        if not self._hay_que_cargar(llave, fuente, modo):
            return
        try:
            hilo = self._crear_hilo(llave)
            _retener_hilo(hilo)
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
            self._render_actual()                            # el nombre y la regional llegan a la vista (título de la tira)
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
            llave = ("historico",) if self.modo_guerrero_activo else ("historico", propio)
            pendiente = self._estado_de(self._fuentes.get(llave), TEXTO_CARGANDO_HISTORICO)
            if pendiente:
                return (*pendiente, None)
            filas = list(self._fuentes[llave].datos or [])
            if self.modo_guerrero_activo:
                return ("contenido", "", ContextoVista(**base, historico=filas)) if filas else ("vacio", TEXTO_HISTORICO_VACIO, None)
            if not any(_entero(f.get("infoplaza_numero")) == propio for f in filas):
                return "vacio", TEXTO_SIN_CIERRE, None
            return "contenido", "", ContextoVista(**base, infoplaza=self._info(propio), historico=filas)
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

    def _render_mi_cumplimiento(self, ctx: ContextoVista) -> QWidget:
        return self._vista_cumplimiento(ctx)

    def _render_detalle_infoplaza(self, ctx: ContextoVista) -> QWidget:
        return self._vista_cumplimiento(ctx)

    def _vista_cumplimiento(self, ctx: ContextoVista) -> QWidget:
        """«Mi cumplimiento» y «Detalle por Infoplaza» son la misma vista, de la Infoplaza del contexto (S7)."""
        numero = _entero((ctx.infoplaza or {}).get("numero"))
        # El Informe muestra la Infoplaza cargada: el atajo solo tiene sentido si es la que se está viendo.
        puede_ir = not ctx.es_guerrero or numero == self._numero_propio()
        return VistaCumplimiento(ctx, self._comp_sel, al_elegir_mes=self._elegir_mes_desde_vista,
                                 al_elegir_compromiso=self._elegir_compromiso, al_ir_al_informe=self._ir_al_informe,
                                 puede_ir_al_informe=puede_ir)

    def _elegir_mes_desde_vista(self, anio: int, mes: int):
        """Clic en un mes de la tira: lo elige en el selector del encabezado (que vuelve a pintar)."""
        if (anio, mes) in self._meses:
            self.combo_mes.setCurrentIndex(self._meses.index((anio, mes)))

    def _elegir_compromiso(self, clave: str):
        if clave in COMPROMISOS_TARJETAS and clave != self._comp_sel:
            self._comp_sel = clave
            self._render_actual()

    def _ir_al_informe(self, clave: str):
        """«Ir al informe →»: abre el Informe Cuatrimestral en la pestaña del compromiso (si la ventana principal la tiene)."""
        informe = getattr(self.main_app, "tab_informe_cuatrimestral", None)
        if informe is None:
            return
        try:
            boton = getattr(getattr(self.main_app, "sidebar", None), "btn_informe_cuatrimestral", None)
            if boton is not None:
                boton.click()
            destino = getattr(informe, {"capacitaciones": "tab_capacitaciones", "virtuales": "tab_cursos_virtuales",
                                        "actividades": "tab_actividades"}.get(clave, ""), None)
            if destino is not None:
                informe.tabs.setCurrentWidget(destino)
        except Exception:
            pass                                             # el atajo es una comodidad: nunca debe romper la pantalla

    def _render_vista_nacional(self, ctx: ContextoVista) -> QWidget:
        """«Vista nacional» (T7, S10): el filtro regional y la búsqueda se recuerdan aquí entre pintados."""
        return VistaNacional(ctx, self._nac_regional, self._nac_busqueda, al_filtrar=self._recordar_filtro_nacional,
                             al_abrir_infoplaza=self.abrir_detalle_infoplaza)

    def _recordar_filtro_nacional(self, regional: str, busqueda: str):
        """La vista filtra su tabla sin volver a pintarse (no pierde el foco del buscador); aquí solo se guarda."""
        self._nac_regional, self._nac_busqueda = regional or "", busqueda or ""

    def _render_acumulado(self, ctx: ContextoVista) -> QWidget:
        """«Acumulado» (T8, S11 + L11): Guerrero ve todas las Infoplazas; el Dinamizador solo la suya (sus registros)."""
        if ctx.es_guerrero:
            return VistaAcumulado(ctx, self._acu_desde, self._acu_hasta, self._acu_regional, self._acu_busqueda,
                                  al_cambiar=self._recordar_acumulado, al_abrir_infoplaza=self.abrir_detalle_infoplaza)
        return VistaAcumuladoPropio(ctx, self._acu_desde, self._acu_hasta, al_cambiar=self._recordar_acumulado)

    def _recordar_acumulado(self, desde, hasta, regional: str, busqueda: str):
        """La vista recalcula sola al cambiar el rango o la regional; aquí solo se guarda para los siguientes pintados.

        Un extremo en el límite (septiembre 2026 / el mes actual) se guarda como «sin tocar» (None): sigue al mes
        actual cuando entra un mes nuevo, en lugar de quedarse fijo en el que había.
        """
        meses = self._meses
        self._acu_desde = None if not meses or desde == meses[0] else desde
        self._acu_hasta = None if not meses or hasta == meses[-1] else hasta
        self._acu_regional, self._acu_busqueda = regional or "", busqueda or ""

    def _render_historico(self, ctx: ContextoVista) -> QWidget:
        """«Histórico 2025–2026» (T9, S12): la elegida, el filtro regional y la búsqueda se recuerdan aquí entre pintados."""
        return VistaHistorico(ctx, self._his_numero, self._his_regional, self._his_busqueda,
                              al_cambiar=self._recordar_historico, provincia=self._his_provincia)

    def _recordar_historico(self, numero, regional: str, busqueda: str, provincia: str = ""):
        """La vista filtra y cambia de Infoplaza sin volver a pintarse (conserva el foco del buscador); aquí solo se guarda."""
        self._his_numero = _entero(numero)
        self._his_regional, self._his_busqueda, self._his_provincia = regional or "", busqueda or "", provincia or ""

    def _render_reglas(self, ctx: ContextoVista) -> QWidget:
        """«Reglas y datos» (T10, S13): solo lectura, sin datos propios ni descargas; igual para los dos roles."""
        return VistaReglas(ctx)
