"""
Módulo de Interfaz de Usuario para Informe Cuatrimestral
=========================================================
Proporciona la interfaz gráfica completa en PySide6 para que los Dinamizadores
de las Infoplazas alimenten y consulten sus informes cuatrimestrales.
Sombra, responsive, soporte para Modo Claro / Oscuro, cálculo de rendimiento,
sincronización con Supabase y respaldo/restauración cloud post-formateo.
"""

import atexit
import os
import sys
import re
import tempfile
import time
import traceback
from dataclasses import dataclass
from datetime import date, datetime
from math import ceil, floor
from pathlib import Path
from typing import Dict, List, Any, Optional

from PyQt5.QtCore import Qt, pyqtSignal, QThread, QTimer, QUrl, QSize, QPoint, QRect
from PyQt5.QtGui import (QColor, QFont, QFontMetrics, QDesktopServices, QKeySequence, QPainter, QPixmap,
                         QPolygon)
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
    QSpinBox, QDoubleSpinBox, QCheckBox, QTabWidget, QGroupBox, QMessageBox, QFrame,
    QSplitter, QScrollArea, QFileDialog, QSizePolicy, QDialog, QProgressBar, QAbstractItemView,
    QGridLayout, QToolButton, QStyledItemDelegate, QStyle, QStyleOptionViewItem
)

from database_manager import db
from cuatrimestral_supabase_manager import supabase_manager, format_title_case, _formatear_categoria
import metas2027_reglas
from infoplazas_tab_module import InfoplazasTabWidget
from regionales_tab_module import RegionalesTabWidget


DEFAULT_SERVICIOS = [
    "Impresiones a color y blanco y negro",
    "Copias a color y blanco y negro",
    "Capacitaciones presenciales y en línea",
    "Trámites en línea, becas, Panamá Solidario, entre otras",
    "Scanner",
    "Levantamiento de texto"
]

MESES_CUATRIMESTRE = {
    1: ["Enero", "Febrero", "Marzo", "Abril"],
    2: ["Mayo", "Junio", "Julio", "Agosto"],
    3: ["Septiembre", "Octubre", "Noviembre", "Diciembre"]
}

# ---------------------------------------------------------------------------
# Capacitaciones · Metas 2027 (desde septiembre 2026): ayudantes puros
# ---------------------------------------------------------------------------
MSG_IMPARTE_OBLIGATORIO = "Por favor seleccione quién imparte la capacitación (Dinamizador o Institución aliada)."
MSG_HORAS_MINIMAS = "La duración se escribe como número, en horas, y no se acepta menos de 1 hora."
TEXTO_IMPARTE_FALTANTE = "Falta completar"
SUFIJO_CATEGORIA_ANTERIOR = " (categoría anterior)"
TOOLTIP_CATEGORIA_ANTERIOR = ("Categoría anterior a septiembre 2026. Haga doble clic para editar "
                              "el registro y elegir una categoría oficial.")
TOOLTIP_IMPARTE_FALTANTE = "Falta indicar quién imparte. Haga doble clic para editar el registro y completarlo."
VIGENTE_DESDE_OFICIAL = "2026-09"

# Rol de Qt donde cada fila guarda el valor real (la celda puede mostrar texto marcado).
ROL_CATEGORIA_REAL = Qt.UserRole
ROL_IMPARTE_REAL = Qt.UserRole + 1


def columnas_capacitaciones(usa_2027: bool) -> List[tuple]:
    """Columnas (clave, encabezado) de la tabla de capacitaciones según el período."""
    cols = [("mes", "Mes"), ("categoria", "Categoría"), ("tema", "Tema / Capacitación")]
    if usa_2027:
        cols.append(("imparte", "Imparte"))
    cols += [("participantes", "Participantes"), ("horas", "Horas")]
    if usa_2027:
        cols.append(("puntos", "Puntos meta"))
    cols += [("observaciones", "Observaciones"), ("accion", "Acción")]
    return cols


def categorias_capacitacion_para_periodo(categorias: List[Dict[str, Any]], usa_2027: bool) -> List[Dict[str, Any]]:
    """Categorías activas que ofrece el combo: oficiales (vigente_desde 2026-09) en 2027, antiguas si no."""
    resultado = []
    for c in categorias:
        if not c.get('activo', True):
            continue
        oficial = str(c.get('vigente_desde') or '').strip() == VIGENTE_DESDE_OFICIAL
        if oficial == usa_2027:
            resultado.append(c)
    return resultado


def es_categoria_anterior(categoria: Any, tipo: str = "CAPACITACION") -> bool:
    """True si la categoría no es una de las oficiales de su tipo (10 de capacitación, 12 de actividad)."""
    return not metas2027_reglas.es_categoria_vigente(tipo, str(categoria or "").strip())


def etiqueta_categoria_tabla(categoria: str, usa_2027: bool, tipo: str = "CAPACITACION") -> str:
    """Texto de la celda de categoría: en 2027 marca las categorías anteriores."""
    if usa_2027 and es_categoria_anterior(categoria, tipo):
        return f"{categoria}{SUFIJO_CATEGORIA_ANTERIOR}"
    return categoria


def texto_o_falta(valor: Any) -> str:
    """Texto de una celda de campo nuevo: el valor, o «Falta completar» si el registro no lo trae."""
    texto = str(valor).strip() if valor is not None else ""
    return texto or TEXTO_IMPARTE_FALTANTE


def texto_imparte(imparte: Any) -> str:
    return texto_o_falta(imparte)


def puntos_meta_capacitacion(cap: Dict[str, Any]) -> tuple:
    """(total, tooltip) de puntos meta de un registro; imparte faltante suma 0."""
    p = metas2027_reglas.puntos_capacitacion(
        str(cap.get('categoria') or '').strip(), cap.get('horas'), cap.get('imparte'))
    return p.total, metas2027_reglas.desglose(p, "imparte")


def validar_capacitacion_2027(imparte: Optional[str], horas: Any) -> Optional[str]:
    """Mensaje de error de los campos nuevos (Imparte obligatorio, mínimo 1 hora) o None si es válido."""
    if imparte not in metas2027_reglas.IMPARTE_OPCIONES:
        return MSG_IMPARTE_OBLIGATORIO
    if not metas2027_reglas.horas_validas(horas):
        return MSG_HORAS_MINIMAS
    return None


# ---------------------------------------------------------------------------
# Actividades · Metas 2027 (desde septiembre 2026): ayudantes puros
# ---------------------------------------------------------------------------
MSG_RESPONSABLE_OBLIGATORIO = "Por favor seleccione el responsable de la actividad (Dinamizador o Institución aliada)."
MSG_MES_OBLIGATORIO = "Por favor seleccione el mes de la actividad."
TOOLTIP_CAMPO_ACTIVIDAD_FALTANTE = "Falta completar este dato. Haga doble clic para editar el registro y completarlo."

# Valores reales de cada fila de la tabla de actividades (la celda puede mostrar «Falta completar»
# o la categoría marcada, y en períodos anteriores esas columnas ni existen). Van en la celda de categoría.
ROL_ACT_MES_REAL = Qt.UserRole + 2
ROL_ACT_HORAS_REAL = Qt.UserRole + 3
ROL_ACT_RESPONSABLE_REAL = Qt.UserRole + 4


def columnas_actividades(usa_2027: bool) -> List[tuple]:
    """Columnas (clave, encabezado) de la tabla de actividades según el período."""
    cols = []
    if usa_2027:
        cols.append(("mes", "Mes"))
    cols += [("categoria", "Categoría"), ("actividad", "Otras Actividades / Eventos")]
    if usa_2027:
        cols.append(("responsable", "Responsable"))
    # 2027: same short header as Capacitaciones (the long one was clipped); earlier periods unchanged (S9)
    cols.append(("participantes", "Participantes" if usa_2027 else "Total Participantes"))
    if usa_2027:
        cols += [("horas", "Duración (horas)"), ("puntos", "Puntos meta")]
    cols += [("observaciones", "Observaciones"), ("accion", "Acción")]
    return cols


def categorias_actividad_para_periodo(categorias: List[Dict[str, Any]], usa_2027: bool) -> List[Dict[str, Any]]:
    """Categorías de actividad que ofrece el combo: oficiales en 2027, antiguas en períodos anteriores."""
    return categorias_capacitacion_para_periodo(categorias, usa_2027)


def texto_horas_actividad(horas: Any) -> str:
    """Texto de la celda de duración: el número, o «Falta completar» si el registro no la trae."""
    try:
        return str(float(horas))
    except (TypeError, ValueError):
        return TEXTO_IMPARTE_FALTANTE


def campos_nuevos_actividad(act: Dict[str, Any]) -> tuple:
    """(mes, horas, responsable) de un registro, normalizados; lo que falta queda en None."""
    mes = format_title_case(act.get('mes')) or None
    try:
        horas = float(act.get('horas'))
    except (TypeError, ValueError):
        horas = None
    responsable = str(act.get('responsable') or '').strip() or None
    return mes, horas, responsable


def puntos_meta_actividad(act: Dict[str, Any]) -> tuple:
    """(total, tooltip) de puntos meta de un registro; lo que falte suma 0."""
    p = metas2027_reglas.puntos_actividad(act.get('horas'), act.get('responsable'))
    return p.total, metas2027_reglas.desglose(p, "responsable")


def validar_actividad_2027(responsable: Optional[str], horas: Any) -> Optional[str]:
    """Mensaje de error de los campos nuevos (Responsable obligatorio, mínimo 1 hora) o None si es válido."""
    if responsable not in metas2027_reglas.RESPONSABLE_OPCIONES:
        return MSG_RESPONSABLE_OBLIGATORIO
    if not metas2027_reglas.horas_validas(horas):
        return MSG_HORAS_MINIMAS
    return None


# ---------------------------------------------------------------------------
# Cursos Virtuales · Metas 2027 (desde septiembre 2026): ayudantes puros
# ---------------------------------------------------------------------------
MSG_CV_MES = "Por favor seleccione el mes del curso."
MSG_CV_CATEGORIA = "Por favor seleccione la categoría del curso."
MSG_CV_CURSO = "Ingrese el nombre del curso."
MSG_CV_PLATAFORMA = "Por favor seleccione la plataforma del curso."
MSG_CV_PARTICIPANTE = "Por favor seleccione quién completó el curso (Usuario de la Infoplaza o Dinamizador)."
TITULO_TAB_CURSOS_VIRTUALES = "Cursos Virtuales"
AVISO_SOLO_LECTURA = "Informe cerrado: los informes anteriores a septiembre 2026 son de solo lectura."

TEXTO_CANCELAR_EDICION = "CANCELAR"

# Registro completo de cada fila (incluye observaciones, que no tienen columna); va en la celda de mes.
ROL_CV_REGISTRO = Qt.UserRole + 5

# Celda que pide completar un dato («Falta completar» o categoría anterior): la dibuja DelegadoFaltaCompletar
ROL_FALTA = Qt.UserRole + 6


def columnas_cursos_virtuales() -> List[tuple]:
    """Columnas (clave, encabezado) de la tabla de cursos virtuales."""
    return [("mes", "Mes"), ("categoria", "Categoría"), ("curso", "Curso"),
            ("plataforma", "Plataforma"), ("participante", "Participante"),
            ("horas", "Horas"), ("puntos", "Puntos meta"), ("accion", "Acción")]


def puntos_meta_curso_virtual(cv: Dict[str, Any]) -> tuple:
    """(total, tooltip) de puntos meta de un curso virtual; lo que falte suma 0."""
    p = metas2027_reglas.puntos_curso_virtual(
        str(cv.get('categoria') or '').strip(), cv.get('horas'), cv.get('participante'))
    return p.total, metas2027_reglas.desglose(p, "participante")


def validar_curso_virtual(mes: Optional[str], categoria: Optional[str], curso: Optional[str],
                          plataforma: Optional[str], horas: Any, participante: Optional[str]) -> Optional[str]:
    """Mensaje del primer dato faltante o inválido de un curso virtual, o None si es válido."""
    if not mes:
        return MSG_CV_MES
    if not categoria or not metas2027_reglas.es_categoria_vigente("CAPACITACION", categoria):
        return MSG_CV_CATEGORIA
    if not (curso or "").strip():
        return MSG_CV_CURSO
    if plataforma not in metas2027_reglas.PLATAFORMAS_VIRTUALES:
        return MSG_CV_PLATAFORMA
    if not metas2027_reglas.horas_validas(horas):
        return MSG_HORAS_MINIMAS
    if participante not in metas2027_reglas.PARTICIPANTE_VIRTUAL_OPCIONES:
        return MSG_CV_PARTICIPANTE
    return None


def auto_determinar_cuatrimestre() -> tuple:
    """
    Retorna (año, cuatrimestre_sugerido) según la fecha actual del sistema:
    - Febrero a Junio (meses 2..6) -> C1 (Enero a abril) del año actual
    - Julio a Octubre (meses 7..10) -> C2 (Mayo a agosto) del año actual
    - Noviembre a Enero (meses 11, 12, 1) -> C3 (Septiembre a diciembre)
    """
    now = datetime.now()
    month = now.month
    year = now.year

    if 2 <= month <= 6:
        return year, 1
    elif 7 <= month <= 10:
        return year, 2
    elif month in (11, 12):
        return year, 3
    else:  # Enero (month == 1)
        return year - 1, 3


class InformeCuatrimestralPreloaderThread(QThread):
    """Hilo para precargar los datos del informe cuatrimestral y catálogo maestro en segundo plano al iniciar la app."""
    datos_cargados = pyqtSignal(dict)

    def __init__(self, infoplaza_id: str, anio: int, cuatrimestre: int, parent=None):
        super().__init__(parent)
        self.infoplaza_id = infoplaza_id
        self.anio = anio
        self.cuatrimestre = cuatrimestre

    def run(self):
        try:
            # 1. Precarga transparente en memoria RAM del catálogo maestro y sincronización de categorías
            try:
                supabase_manager.get_infoplazas_by_regional("")
                supabase_manager.sincronizar_catalogo_categorias()
            except Exception as e_supa:
                print(f"[PRELOAD_THREAD_WARN] Error precargando Supabase en background: {e_supa}")

            if not self.infoplaza_id:
                return
            data_local = db.get_informe_cuatrimestral_local(
                infoplaza_id=self.infoplaza_id,
                anio=self.anio,
                cuatrimestre=self.cuatrimestre
            )
            self.datos_cargados.emit(data_local or {})
        except Exception as e:
            print(f"[PRELOAD_THREAD_WARN] Error precargando informe cuatrimestral: {e}")


class InformeCuatrimestralSyncThread(QThread):
    """Hilo secundario para realizar la sincronización cloud con Supabase en segundo plano sin congelar la UI."""
    def __init__(self, infoplaza_id: str, anio: int, cuatrimestre: int, header_data: dict, caps: list, srvs: list, acts: list,
                 parent=None, cvs: Optional[list] = None):
        super().__init__(parent)
        self.infoplaza_id = infoplaza_id
        self.anio = anio
        self.cuatrimestre = cuatrimestre
        self.header_data = header_data
        self.caps = caps
        self.srvs = srvs
        self.acts = acts
        # None (períodos antes de septiembre 2026) deja intactos los cursos virtuales en la nube
        self.cvs = cvs

    def run(self):
        try:
            if not self.infoplaza_id:
                return
            num = int(self.infoplaza_id)
            # push_informe_full actualiza el catálogo solo si este es el período más reciente.
            supabase_manager.push_informe_full(
                infoplaza_numero=num,
                anio=self.anio,
                cuatrimestre=self.cuatrimestre,
                header_data=self.header_data,
                capacitaciones=self.caps,
                servicios=self.srvs,
                otras_actividades=self.acts,
                cursos_virtuales=self.cvs
            )
        except Exception as e:
            print(f"[BG_SYNC_WARN] Error sincronizando en segundo plano con Supabase: {e}")


def _ancho_texto(textos, px: int = 13, negrita: bool = False) -> int:
    """Ancho en píxeles del más ancho de `textos` con la tipografía de la aplicación a `px` píxeles."""
    fuente = QFont(QApplication.font())
    fuente.setPixelSize(px)
    fuente.setBold(negrita)
    metricas = QFontMetrics(fuente)
    return max(metricas.horizontalAdvance(t) for t in textos)


def ancho_columna_mes() -> int:
    """Ancho de la columna «Mes» de las tablas: cabe «Falta completar» y el mes más largo con el relleno de la celda."""
    return (_ancho_texto(list(metas2027_reglas.MESES) + [TEXTO_IMPARTE_FALTANTE], px=14) + 16 + 14
            + DelegadoFaltaCompletar.ancho_marca())


def ancho_columna_falta(minimo: int) -> int:
    """Ancho de una columna fija de horas: el que ya tenía, o el que pide «Falta completar» (con su punto)."""
    return max(minimo, _ancho_texto([TEXTO_IMPARTE_FALTANTE], px=14) + 16 + 14 + DelegadoFaltaCompletar.ancho_marca())


def hoy_actual() -> date:
    """Fecha de hoy; los tests la reemplazan para que la tira de meses sea determinista."""
    return date.today()


class InformeCuatrimestralTiraMesesThread(QThread):
    """Consulta a Supabase, en segundo plano, el informe de otro cuatrimestre para la tira de meses."""
    datos_listos = pyqtSignal(str, int, int, object, str)  # infoplaza, año, cuatrimestre, datos (o None), error

    def __init__(self, infoplaza_id: str, anio: int, cuatrimestre: int, parent=None):
        super().__init__(parent)
        self.infoplaza_id = infoplaza_id
        self.anio = anio
        self.cuatrimestre = cuatrimestre

    def run(self):
        datos, error = None, ""
        try:
            datos, err = supabase_manager.pull_informe_full(
                infoplaza_numero=int(self.infoplaza_id), anio=self.anio, cuatrimestre=self.cuatrimestre)
            if err or not datos:
                datos, error = None, str(err or "sin datos")
        except Exception as e:
            datos, error = None, str(e) or e.__class__.__name__
        self.datos_listos.emit(str(self.infoplaza_id), self.anio, self.cuatrimestre, datos, error)


def _analizar_itemname_cargado():
    """`analizar_itemname` del módulo principal ya cargado (`__main__` o `ADA_Nova`).

    `from ADA_Nova import ...` vuelve a ejecutar ADA_Nova.py como un segundo módulo (en el exe, con TeeLogger y
    faulthandler) y retiene el cerrojo de importación varios segundos: solo se usa si ninguno de los dos lo tiene.
    """
    for nombre in ("__main__", "ADA_Nova"):
        funcion = getattr(sys.modules.get(nombre), "analizar_itemname", None)
        if callable(funcion):
            return funcion
    from ADA_Nova import analizar_itemname
    return analizar_itemname


_SIN_PRECALCULAR = object()   # «nadie calculó aún las visitas»: se leen de SQLite como siempre

# Los hilos de refresco no son hijos del widget: si el widget se destruye con la descarga en curso, el QThread
# sigue vivo (en este conjunto) hasta terminar; destruir un QThread que corre aborta el proceso.
_HILOS_REFRESCO_VIVOS = set()


def _liberar_hilo_refresco(hilo):
    _HILOS_REFRESCO_VIVOS.discard(hilo)
    hilo.deleteLater()


ESPERA_HILOS_REFRESCO_MS = 15000   # límite total de la espera al salir (mismo patrón que `metas2027_module._esperar_hilos`)


def _esperar_hilos_refresco(limite_ms: int = ESPERA_HILOS_REFRESCO_MS) -> None:
    """Al salir del intérprete espera (como mucho `limite_ms` en total) a los hilos de refresco que sigan corriendo.

    Destruir un QThread que corre aborta el proceso; si una descarga sigue colgada pasado el límite, se sale igual.
    """
    fin = time.monotonic() + limite_ms / 1000.0
    for hilo in list(_HILOS_REFRESCO_VIVOS):
        try:
            if hilo.isRunning():
                restante = int((fin - time.monotonic()) * 1000)
                if restante <= 0:
                    break
                hilo.wait(restante)
        except RuntimeError:        # el objeto C++ ya no existe
            pass


_ESPERA_AL_SALIR_REGISTRADA = False


def _registrar_espera_al_salir(registrar=atexit.register) -> None:
    global _ESPERA_AL_SALIR_REGISTRADA
    registrar(_esperar_hilos_refresco)
    _ESPERA_AL_SALIR_REGISTRADA = True


_registrar_espera_al_salir()


def traer_datos_informe(infoplaza_id, anio: int, cuatrimestre: int, forzar_nube: bool, info_actual) -> Dict[str, Any]:
    """Toda la E/S (Supabase + SQLite) que necesita cargar un informe; no toca ningún widget.

    Corre en el hilo de la interfaz (`cargar_informe_actual`) o en `InformeCuatrimestralRefreshThread`
    (`refresh_infoplaza`). Devuelve lo que el widget aplica: `data_local` (cabecera y tablas), `sin_conexion`
    (la descarga falló: se usan los datos locales), `info_maestra` (catálogo de la Infoplaza) y `pc_previo`.
    """
    data_local: Dict[str, Any] = {}
    sin_conexion = False
    if forzar_nube:
        data_cloud = None
        err_cloud = None
        try:
            num = int(infoplaza_id)
            data_cloud, err_cloud = supabase_manager.pull_informe_full(
                infoplaza_numero=num, anio=anio, cuatrimestre=cuatrimestre)
        except Exception as e_net:
            err_cloud = str(e_net)

        if data_cloud and not err_cloud:
            c_hdr = data_cloud.get('header') or {}
            c_caps = data_cloud.get('capacitaciones', [])
            c_srvs = data_cloud.get('servicios', [])
            c_acts = data_cloud.get('otras_actividades', [])
            c_cvs = data_cloud.get('cursos_virtuales')

            # Limpiar e insertar en SQLite local ÚNICAMENTE lo descargado de Supabase
            db.save_informe_cuatrimestral_local(
                infoplaza_id=infoplaza_id, anio=anio, cuatrimestre=cuatrimestre,
                header_data=c_hdr, capacitaciones=c_caps, servicios=c_srvs,
                otras_actividades=c_acts, cursos_virtuales=c_cvs
            )
            data_local = {
                "header": c_hdr,
                "capacitaciones": c_caps,
                "servicios": c_srvs,
                "otras_actividades": c_acts,
                "cursos_virtuales": c_cvs or []
            }
        else:
            # MODO OFFLINE: sin conexión a Supabase, usar datos locales
            # NOTA: NO se borra el cache local — contiene los datos de Access
            sin_conexion = True
            data_local = db.get_informe_cuatrimestral_local(
                infoplaza_id=infoplaza_id, anio=anio, cuatrimestre=cuatrimestre)
    else:
        data_local = db.get_informe_cuatrimestral_local(
            infoplaza_id=infoplaza_id, anio=anio, cuatrimestre=cuatrimestre)

    header = data_local.get('header')

    # Catálogo Maestro de la Infoplaza (Supabase) si aún no se tiene
    info_maestra = info_actual
    if not info_maestra and infoplaza_id:
        try:
            info_maestra, _ = supabase_manager.get_infoplaza(int(infoplaza_id))
        except Exception:
            pass

    # PC del período: si este período aún no tiene su número propio, el último real de un período anterior
    pc_previo = None
    if not (header and header.get('cant_computadoras')):
        try:
            pc_previo = supabase_manager.get_ultimo_pc_registrado(int(infoplaza_id), anio, cuatrimestre)
        except Exception:
            pc_previo = None

    return {"data_local": data_local, "sin_conexion": sin_conexion,
            "info_maestra": info_maestra, "pc_previo": pc_previo}


class InformeCuatrimestralRefreshThread(QThread):
    """Hace en segundo plano la E/S de `refresh_infoplaza`: Infoplaza del catálogo + informe (nube o local).

    El resultado se aplica en el hilo de la interfaz (señal `datos_listos`); este hilo no toca widgets.
    """
    datos_listos = pyqtSignal(str, int, int, object)  # infoplaza, año, cuatrimestre, resultado (dict)

    def __init__(self, infoplaza_id: str, anio: int, cuatrimestre: int, parent=None, visitas=None):
        super().__init__(parent)
        self.infoplaza_id = infoplaza_id
        self.anio = anio
        self.cuatrimestre = cuatrimestre
        # función(año) -> DataFrame de visitas | None (SQLite + pandas); se calcula aquí y no en el hilo de la UI
        self.visitas = visitas

    def run(self):
        info = None
        try:
            try:
                encontrada, err = supabase_manager.get_infoplaza(int(self.infoplaza_id))
                if encontrada and not err:
                    info = encontrada
            except Exception:
                pass
            resultado = traer_datos_informe(self.infoplaza_id, self.anio, self.cuatrimestre, True, info)
            resultado["info"] = info
            if self.visitas is not None:
                resultado["df_visitas"] = self.visitas(self.anio)
        except Exception as e:
            traceback.print_exc()
            resultado = {"error": str(e) or e.__class__.__name__, "info": info}
        self.datos_listos.emit(str(self.infoplaza_id), self.anio, self.cuatrimestre, resultado)


# ---------------------------------------------------------------------------
# Barra compacta (T10, S12): totales, aviso, meta e indicadores por mes
# ---------------------------------------------------------------------------
TEXTO_AVISO_INCOMPLETOS = "⚠ Registros sin completar: complétalos para que sumen"
TEXTO_MOSTRAR_TODOS = "✕ Mostrar todos"
CLAVES_PESTANA = ("capacitaciones", "actividades", "virtuales")
FILTRO_INCOMPLETOS = ("incompletos",)

_NOMBRES_TOTALES = {"capacitaciones": ("capacitación", "capacitaciones"),
                    "actividades": ("actividad", "actividades"),
                    "virtuales": ("curso", "cursos")}


def _numero(valor, por_defecto: Optional[float] = 0.0) -> Optional[float]:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return por_defecto


def formato_horas(horas: float) -> str:
    """Horas con un decimal como máximo y sin «.0» si son enteras (69, 6.5)."""
    redondeado = floor(float(horas) * 10 + 0.5) / 10
    return str(int(redondeado)) if redondeado == int(redondeado) else str(redondeado)


def partes_totales(clave: str, registros: List[Dict[str, Any]]) -> List[tuple]:
    """[(número, etiqueta)] de los totales de la barra: «31 capacitaciones · 78 participantes · 69 h».

    Las horas suman solo los registros que traen duración; los cursos virtuales no llevan participantes.
    """
    cantidad = len(registros)
    singular, plural = _NOMBRES_TOTALES[clave]
    partes = [(str(cantidad), singular if cantidad == 1 else plural)]
    if clave != "virtuales":
        partes.append((str(sum(int(_numero(r.get("participantes"))) for r in registros)), "participantes"))
    partes.append((formato_horas(sum(_numero(r.get("horas")) for r in registros)), "h"))
    return partes


def texto_meta_barra(clave: str) -> str:
    comp = metas2027_reglas.COMPROMISOS[clave]
    return f"Meta: {comp.meta} pts/mes = {comp.valor} %"


def registro_incompleto(clave: str, registro: Dict[str, Any]) -> bool:
    """True si al registro le falta un dato que la tabla marca «Falta completar» o no trae mes.

    Una categoría anterior no cuenta: el registro suma sus puntos igual.
    """
    if metas2027_reglas.nombre_mes(registro.get("mes")) is None:
        return True

    def vacio(campo: str) -> bool:
        return not str(registro.get(campo) or "").strip()

    sin_horas = _numero(registro.get("horas"), None) is None
    if clave == "capacitaciones":
        return vacio("imparte")
    if clave == "actividades":
        return vacio("responsable") or sin_horas
    return vacio("plataforma") or vacio("participante") or sin_horas


@dataclass(frozen=True)
class IndicadorMes:
    """Un mes de la barra: puntos contra la meta del compromiso y si se puede usar como filtro."""
    anio: int
    mes: int
    nombre: str
    abreviatura: str
    actual: bool
    estado: str             # ok | vacio
    puntos: Optional[int]
    meta: int
    progreso: float         # 0..1 para la barra fina
    filtrable: bool
    porcentaje: str = ""

    @property
    def cumplida(self) -> bool:
        return self.estado == "ok" and self.puntos is not None and self.puntos >= self.meta

    @property
    def texto_puntos(self) -> str:
        return f"{self.puntos}/{self.meta}" if self.estado == "ok" else "sin registros"

    @property
    def tooltip(self) -> str:
        if self.estado != "ok":
            base = f"{self.nombre}: sin registros"
        else:
            base = f"{self.nombre}: {self.puntos} de {self.meta} pts"
            base += " · meta cumplida" if self.cumplida else f" · {self.porcentaje}"
        return base + (" — clic para ver solo este mes" if self.filtrable
                       else " — es de otro cuatrimestre: ábrelo para filtrarlo")


def indicador_mes(anio: int, mes: int, clave: str, estado: str, puntos: Optional[int],
                  hoy: date, filtrable: bool) -> IndicadorMes:
    comp = metas2027_reglas.COMPROMISOS[clave]
    nombre = metas2027_reglas.MESES[mes - 1]
    actual = (anio, mes) == (hoy.year, hoy.month)
    if estado != "ok":
        return IndicadorMes(anio, mes, nombre, nombre[:3], actual, "vacio", None, comp.meta, 0.0, filtrable)
    pts = int(puntos or 0)
    pct = f"{metas2027_reglas.porcentaje(pts, comp.meta, comp.valor):.1f} % de {comp.valor} %"
    return IndicadorMes(anio, mes, nombre, nombre[:3], actual, "ok", pts, comp.meta,
                        min(max(pts, 0) / comp.meta, 1.0), filtrable, pct)


def _paleta(dark: bool) -> Dict[str, str]:
    """Colores de la barra compacta y su chip de filtro en cada tema."""
    if dark:
        return dict(barra="#243247", borde="#334155", texto="#f8fafc", mute="#94a3b8", cian="#38bdf8",
                    ok="#34d399", aviso="#fbbf24", pista="#3b4b66", actual_bg="#0f2f45", sel_bg="#123a55",
                    hover_bg="#1b2a45", hover_borde="#3b4e72", aviso_hover="#2e2714", aviso_hover_borde="#6b5520",
                    aviso_on="#3a2f12", tag_texto="#06283b")
    return dict(barra="#f1f5f9", borde="#cbd5e1", texto="#0f172a", mute="#475569", cian="#0284c7",
                ok="#059669", aviso="#b45309", pista="#cbd5e1", actual_bg="#e0f2fe", sel_bg="#bae6fd",
                hover_bg="#e2e8f0", hover_borde="#94a3b8", aviso_hover="#fef3c7", aviso_hover_borde="#fcd34d",
                aviso_on="#fde68a", tag_texto="#ffffff")


def _ruta_flecha(direccion: str, color: str) -> Optional[str]:
    """PNG de una flecha (arriba/abajo) del color dado para los selectores numéricos; None si no se puede crear.

    Qt no dibuja bien las flechas de un QSpinBox con borde propio, así que se generan una sola vez en la
    carpeta temporal del sistema y el estilo las usa con `image: url(...)`.
    """
    try:
        ruta = Path(tempfile.gettempdir()) / "ada_nova_ui" / f"flecha_{direccion}_{color.lstrip('#')}.png"
        if not ruta.exists():
            ruta.parent.mkdir(parents=True, exist_ok=True)
            pixmap = QPixmap(12, 8)
            pixmap.fill(Qt.transparent)
            pintor = QPainter(pixmap)
            pintor.setRenderHint(QPainter.Antialiasing)
            pintor.setPen(Qt.NoPen)
            pintor.setBrush(QColor(color))
            puntos = ([QPoint(1, 6), QPoint(11, 6), QPoint(6, 1)] if direccion == "arriba"
                      else [QPoint(1, 2), QPoint(11, 2), QPoint(6, 7)])
            pintor.drawPolygon(QPolygon(puntos))
            pintor.end()
            if not pixmap.save(str(ruta)):
                return None
        return ruta.as_posix()
    except Exception:
        return None


def estilo_flecha_combo(color: str) -> str:
    """Flecha ▾ de los QComboBox con borde propio; vacío si no hay imagen (queda el estilo nativo)."""
    abajo = _ruta_flecha("abajo", color)
    if not abajo:
        return ""
    return f"""
        QComboBox {{ padding-right: 30px; }}
        QComboBox::drop-down {{ subcontrol-origin: padding; subcontrol-position: center right; width: 28px;
                               border: none; background: transparent; }}
        QComboBox::down-arrow {{ image: url({abajo}); width: 12px; height: 8px; }}
    """


def estilo_flechas_spin(color: str, borde: str) -> str:
    """Estilo de los botones ▲▼ de QSpinBox/QDoubleSpinBox; vacío si no hay imágenes (queda el estilo nativo)."""
    arriba, abajo = _ruta_flecha("arriba", color), _ruta_flecha("abajo", color)
    if not arriba or not abajo:
        return ""
    return f"""
        QSpinBox, QDoubleSpinBox {{ padding-right: 30px; }}
        QSpinBox::up-button, QDoubleSpinBox::up-button {{
            subcontrol-origin: border; subcontrol-position: top right; width: 26px;
            border: none; border-left: 1px solid {borde}; border-top-right-radius: 7px; background: transparent;
        }}
        QSpinBox::down-button, QDoubleSpinBox::down-button {{
            subcontrol-origin: border; subcontrol-position: bottom right; width: 26px;
            border: none; border-left: 1px solid {borde}; border-bottom-right-radius: 7px; background: transparent;
        }}
        QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
        QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover {{ background: rgba(148, 163, 184, 0.25); }}
        QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url({arriba}); width: 12px; height: 8px; }}
        QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url({abajo}); width: 12px; height: 8px; }}
    """


def color_falta_completar(oscuro: bool) -> QColor:
    """Ámbar de aviso de las celdas «Falta completar» (el de las maquetas); en claro, uno más oscuro que cumple AA."""
    return QColor("#fbbf24") if oscuro else QColor("#b45309")


class DelegadoFaltaCompletar(QStyledItemDelegate):
    """Dibuja en ámbar, con un punto ● delante, las celdas marcadas con ROL_FALTA; el resto, como siempre.

    Causa de que el color no se viera: la hoja de estilos de las tablas fija `QTableWidget::item { color }`, que
    en Qt pisa el `setForeground` de cada celda. Aquí el color se resuelve al pintar según el tema vigente
    (`oscuro`), así que también sigue los cambios de tema sin volver a dibujar las tablas.
    """

    PADDING_X = 8        # el de `QTableWidget::item { padding: 6px 8px }`
    PX_MARCA = 9         # tamaño del punto, como en las maquetas
    SEPARACION = 4

    def __init__(self, parent=None):
        super().__init__(parent)
        self.oscuro = False

    @classmethod
    def ancho_marca(cls, fuente: Optional[QFont] = None) -> int:
        """Ancho que ocupa el punto con su separación."""
        marca = QFont(fuente or QApplication.font())
        marca.setPixelSize(cls.PX_MARCA)
        return QFontMetrics(marca).horizontalAdvance("●") + cls.SEPARACION

    def sizeHint(self, option, index):
        tam = super().sizeHint(option, index)
        if index.data(ROL_FALTA):
            tam.setWidth(tam.width() + self.ancho_marca(option.font))
        return tam

    def paint(self, painter, option, index):
        if not index.data(ROL_FALTA):
            super().paint(painter, option, index)
            return
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        texto = opt.text
        opt.text = ""
        widget = opt.widget
        estilo = widget.style() if widget is not None else QApplication.style()
        estilo.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)   # fondo, selección y filete de la fila

        rect = opt.rect.adjusted(self.PADDING_X, 0, -self.PADDING_X, 0)
        fuente = QFont(opt.font)
        metricas = QFontMetrics(fuente)
        ancho_marca = self.ancho_marca(fuente)
        texto = metricas.elidedText(texto, Qt.ElideRight, max(rect.width() - ancho_marca, 0))
        total = ancho_marca + metricas.horizontalAdvance(texto)
        alineacion = int(opt.displayAlignment)
        if alineacion & Qt.AlignHCenter:
            x = rect.left() + max((rect.width() - total) // 2, 0)
        elif alineacion & Qt.AlignRight:
            x = rect.right() - total + 1
        else:
            x = rect.left()
        painter.save()
        painter.setPen(color_falta_completar(self.oscuro))
        marca = QFont(fuente)
        marca.setPixelSize(self.PX_MARCA)
        painter.setFont(marca)
        painter.drawText(QRect(x, rect.top(), ancho_marca, rect.height()), Qt.AlignLeft | Qt.AlignVCenter, "●")
        painter.setFont(fuente)
        painter.drawText(QRect(x + ancho_marca, rect.top(), rect.right() - x - ancho_marca + 1, rect.height()),
                         Qt.AlignLeft | Qt.AlignVCenter, texto)
        painter.restore()


class SpinHorasEnteras(QDoubleSpinBox):
    """Horas de los formularios: las flechas suben y bajan de 1 en 1, sin decimales.

    Con `usar_minimo_uno(True)` (reglas 2027) las flechas no bajan de 1 h y 0 se muestra «—» (sin duración:
    hay que escribirla). Un valor ya guardado con fracción (1.5) se conserva tal cual al editar el registro
    y pasa al entero siguiente o anterior recién al tocar las flechas: nunca se redondea sin avisar.
    """

    def __init__(self, parent=None, maximo: int = 500):
        super().__init__(parent)
        self._minimo_uno = False
        self.setDecimals(0)
        self.setRange(0, maximo)
        self.setSingleStep(1)

    def usar_minimo_uno(self, activo: bool):
        self._minimo_uno = bool(activo)
        self.setSpecialValueText("—" if activo else "")
        self.setSuffix(" h" if activo else "")

    def setValue(self, valor):
        valor = _numero(valor)
        tiene_fraccion = abs(valor - round(valor)) > 1e-9
        decimales = 1 if tiene_fraccion else 0
        if self.decimals() != decimales:
            self.setDecimals(decimales)
        super().setValue(valor)

    def stepBy(self, pasos: int):
        actual = self.value()
        if abs(actual - round(actual)) > 1e-9:
            # de 1.5: «subir» es 2 y «bajar» es 1 (el entero más cercano en esa dirección)
            base = ceil(actual) if pasos > 0 else floor(actual)
            destino = base + (pasos - 1 if pasos > 0 else pasos + 1)
        else:
            destino = actual + pasos
        if self._minimo_uno and pasos < 0 and actual >= 1:
            destino = max(destino, 1)
        self.setValue(max(destino, 0))


class TarjetaMesWidget(QFrame):
    """Indicador compacto de un mes en la barra: abreviatura, puntos/meta, ✓ si cumple y barra fina."""
    clicked = pyqtSignal(int, int)      # año, mes
    ANCHO = (128, 148)
    ANCHO_ACTUAL = (190, 210)

    def __init__(self, parent=None, is_dark=False):
        super().__init__(parent)
        self.setObjectName("TarjetaMes")
        self._dark = is_dark
        self._indicador = None
        self._pulsado = False
        self._atenuada = False
        self.seleccionada = False
        self.setFocusPolicy(Qt.StrongFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 7)
        lay.setSpacing(4)
        fila = QHBoxLayout()
        fila.setSpacing(6)
        self.lbl_mes = QLabel()
        self.lbl_puntos = QLabel()
        self.lbl_ok = QLabel("✓")
        self.chip_actual = QLabel("mes actual")
        self.lbl_ok.setVisible(False)
        self.chip_actual.setVisible(False)
        fila.addWidget(self.lbl_mes)
        fila.addWidget(self.lbl_puntos)
        fila.addStretch(1)
        fila.addWidget(self.lbl_ok)
        fila.addWidget(self.chip_actual)
        self.barra = QProgressBar()
        self.barra.setRange(0, 1000)
        self.barra.setTextVisible(False)
        self.barra.setFixedHeight(4)
        lay.addLayout(fila)
        lay.addWidget(self.barra)
        self._aplicar_estilo()

    def actualizar(self, indicador: IndicadorMes):
        self._indicador = indicador
        self.lbl_mes.setText(indicador.abreviatura)
        self.lbl_puntos.setText(indicador.texto_puntos)
        self.lbl_ok.setVisible(indicador.cumplida)
        self.chip_actual.setVisible(indicador.actual)
        self.barra.setValue(int(round(indicador.progreso * 1000)))
        minimo, maximo = self.ANCHO_ACTUAL if indicador.actual else self.ANCHO
        self.setMinimumWidth(minimo)
        self.setMaximumWidth(maximo)
        self.setToolTip(indicador.tooltip)
        self.setCursor(Qt.PointingHandCursor if indicador.filtrable else Qt.ArrowCursor)
        self._aplicar_estilo()

    @property
    def indicador(self) -> Optional[IndicadorMes]:
        return self._indicador

    def set_filtro(self, seleccionada: bool, atenuada: bool):
        if (seleccionada, atenuada) != (self.seleccionada, self._atenuada):
            self.seleccionada, self._atenuada = seleccionada, atenuada
            self._aplicar_estilo()

    def set_dark(self, dark: bool):
        if dark != self._dark:
            self._dark = dark
            self._aplicar_estilo()

    def click(self):
        if self._indicador is not None and self._indicador.filtrable:
            self.clicked.emit(self._indicador.anio, self._indicador.mes)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pulsado = True
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        pulsado, self._pulsado = self._pulsado, False
        if pulsado and event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.click()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.InsertParagraphSeparator) or event.text() in ("\r", "\n", " "):
            self.click()
        else:
            super().keyPressEvent(event)

    def _aplicar_estilo(self):
        c = _paleta(self._dark)
        ind = self._indicador
        actual = bool(ind and ind.actual)
        vacio = bool(ind and ind.estado != "ok")
        if self.seleccionada:
            fondo, borde, grosor = c["sel_bg"], c["cian"], 2
        elif actual:
            fondo, borde, grosor = c["actual_bg"], c["cian"], 1
        else:
            fondo, borde, grosor = "transparent", "transparent", 1
        hover = (f"QFrame#TarjetaMes:hover {{ background-color: {c['hover_bg']}; border-color: {c['hover_borde']}; }}"
                 if ind is not None and ind.filtrable and not (self.seleccionada or actual) else "")
        texto = c["mute"] if (vacio or self._atenuada) else c["texto"]
        barra_color = c["ok"] if (ind is not None and ind.cumplida) else c["cian"]
        ajuste = grosor - 1
        self.layout().setContentsMargins(10 - ajuste, 6 - ajuste, 10 - ajuste, 7 - ajuste)
        self.setStyleSheet(f"""
            QFrame#TarjetaMes {{ background-color: {fondo}; border: {grosor}px solid {borde}; border-radius: 8px; }}
            {hover}
            QFrame#TarjetaMes QLabel {{ background: transparent; border: none; }}
            QFrame#TarjetaMes QProgressBar {{ background: {c['pista']}; border: none; border-radius: 2px; }}
            QFrame#TarjetaMes QProgressBar::chunk {{ background: {barra_color}; border-radius: 2px; }}
        """)
        self.lbl_mes.setStyleSheet(f"color: {texto}; font-size: 14px; font-weight: 600;")
        self.lbl_puntos.setStyleSheet(f"color: {c['mute']}; font-size: 13px;")
        self.lbl_ok.setStyleSheet(f"color: {c['ok']}; font-size: 14px; font-weight: 800;")
        self.chip_actual.setStyleSheet(
            f"background: {c['cian']}; color: {c['tag_texto']}; font-size: 12px; font-weight: bold; "
            "border-radius: 9px; padding: 0px 7px;")


class TiraMesesWidget(QFrame):
    """Barra compacta de cada pestaña (Metas 2027): totales, aviso de registros sin completar, meta y meses.

    Los meses son botones de filtro (`mes_clicado`) y el aviso también (`aviso_clicado`). Si no cabe en una
    fila, los totales y el aviso quedan arriba y la meta con los meses pasan a una segunda fila.
    Se ven 4 meses a la vez (el último es el mes actual); con más, las flechas ‹ › los recorren.
    """
    VISIBLES = 4
    ESPACIO = 8
    ALTO = 52
    ALTO_DOS_FILAS = 96
    SEPARACION = 18
    MARGEN_X = (18, 12)

    mes_clicado = pyqtSignal(int, int)
    aviso_clicado = pyqtSignal()

    def __init__(self, parent=None, is_dark=False):
        super().__init__(parent)
        self.setObjectName("TiraMeses")
        self._dark = is_dark
        self._claves = []
        self._tarjetas = []
        self._desde = 0
        self._partes = []
        self._completo = True
        self._hay_incompletos = False
        self.dos_filas = False
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setFixedHeight(self.ALTO)
        self.setMinimumWidth(480)

        self.lbl_totales = QLabel()
        self.lbl_totales.setTextFormat(Qt.RichText)
        self.btn_aviso = QPushButton(TEXTO_AVISO_INCOMPLETOS)
        self.btn_aviso.setObjectName("AvisoIncompletos")
        self.btn_aviso.setCheckable(True)
        self.btn_aviso.setCursor(Qt.PointingHandCursor)
        self.btn_aviso.setToolTip("Clic para ver solo los registros que faltan completar")
        self.btn_aviso.setVisible(False)
        self.btn_aviso.clicked.connect(lambda _=False: self.aviso_clicado.emit())
        self.lbl_meta = QLabel()

        self.caja_meses = QWidget()
        self.caja_meses.setObjectName("CajaMeses")
        self._fila_meses = QHBoxLayout(self.caja_meses)
        self._fila_meses.setContentsMargins(0, 0, 0, 0)
        self._fila_meses.setSpacing(self.ESPACIO)
        self.btn_anterior = QToolButton()
        self.btn_anterior.setText("‹")
        self.btn_anterior.setToolTip("Meses anteriores")
        self.btn_siguiente = QToolButton()
        self.btn_siguiente.setText("›")
        self.btn_siguiente.setToolTip("Meses siguientes")
        for boton, paso in ((self.btn_anterior, -1), (self.btn_siguiente, 1)):
            boton.setCursor(Qt.PointingHandCursor)
            boton.setAutoRaise(True)
            boton.setVisible(False)
            boton.clicked.connect(lambda _=False, p=paso: self._desplazar(p))
        self._fila_meses.addWidget(self.btn_anterior)
        self._fila_meses.addWidget(self.btn_siguiente)

        self._columna = QVBoxLayout(self)
        self._columna.setSpacing(4)
        self._fila_a = QHBoxLayout()
        self._fila_b = QHBoxLayout()
        for fila in (self._fila_a, self._fila_b):
            fila.setContentsMargins(0, 0, 0, 0)
            fila.setSpacing(self.SEPARACION)
            self._columna.addLayout(fila)
        self._componer()
        self._aplicar_estilo()

    # --- contenido ---

    def tarjetas(self) -> list:
        return list(self._tarjetas)

    def totales_texto(self) -> str:
        return " · ".join(f"{numero} {etiqueta}" for numero, etiqueta in self._partes)

    def set_totales(self, partes: List[tuple], tooltip: str = ""):
        self._partes = list(partes)
        self.lbl_totales.setToolTip(tooltip)
        self._pintar_totales()
        self._ajustar()

    def set_meta(self, texto: str):
        self.lbl_meta.setText(texto)
        self._ajustar()

    def set_incompletos(self, hay: bool):
        """Muestra el aviso de registros sin completar (el texto es siempre el mismo)."""
        self._hay_incompletos = bool(hay)
        self.btn_aviso.setVisible(self._hay_incompletos and self._completo)
        self._ajustar()

    def set_resumen_completo(self, completo: bool):
        """Con False (informes anteriores a septiembre 2026) solo quedan los totales."""
        self._completo = bool(completo)
        self.btn_aviso.setVisible(self._hay_incompletos and self._completo)
        self.lbl_meta.setVisible(self._completo)
        self.caja_meses.setVisible(self._completo)
        self._ajustar()

    def set_filtro(self, filtro):
        """Marca el mes elegido (los demás se atenúan) o el aviso, según el filtro activo."""
        mes = filtro if (filtro and filtro[0] == "mes") else None
        for w in self._tarjetas:
            ind = w.indicador
            elegido = mes is not None and ind is not None and (ind.anio, ind.mes) == (mes[1], mes[2])
            w.set_filtro(elegido, mes is not None and not elegido)
        self.btn_aviso.setChecked(filtro == FILTRO_INCOMPLETOS)

    def set_indicadores(self, indicadores: List[IndicadorMes]):
        claves = [(i.anio, i.mes) for i in indicadores]
        if claves != self._claves:
            for w in self._tarjetas:
                self._fila_meses.removeWidget(w)
                w.setParent(None)
                w.deleteLater()
            self._tarjetas = []
            for _ in indicadores:
                w = TarjetaMesWidget(self.caja_meses, self._dark)
                w.clicked.connect(self.mes_clicado.emit)
                self._tarjetas.append(w)
            for pos, w in enumerate(self._tarjetas):
                self._fila_meses.insertWidget(1 + pos, w)
            self._claves = claves
            self._desde = max(0, len(indicadores) - self.VISIBLES)   # abre en el mes actual (el último)
        for w, ind in zip(self._tarjetas, indicadores):
            w.actualizar(ind)
        self._mostrar_ventana()
        self._ajustar()

    def _desplazar(self, paso: int):
        self._desde = min(max(self._desde + paso, 0), max(0, len(self._tarjetas) - self.VISIBLES))
        self._mostrar_ventana()
        self._ajustar()

    def _mostrar_ventana(self):
        n = len(self._tarjetas)
        for pos, w in enumerate(self._tarjetas):
            w.setVisible(self._desde <= pos < self._desde + self.VISIBLES)
        self.btn_anterior.setVisible(n > self.VISIBLES)
        self.btn_siguiente.setVisible(n > self.VISIBLES)
        self.btn_anterior.setEnabled(self._desde > 0)
        self.btn_siguiente.setEnabled(self._desde < n - self.VISIBLES)

    # --- disposición ---

    def _componer(self):
        """Una fila con todo, o dos: totales y aviso arriba; meta y meses abajo, a la derecha."""
        for fila in (self._fila_a, self._fila_b):
            while fila.count():
                fila.takeAt(0)
        self._fila_a.addWidget(self.lbl_totales, 0, Qt.AlignVCenter)
        self._fila_a.addWidget(self.btn_aviso, 0, Qt.AlignVCenter)
        self._fila_a.addStretch(1)
        destino = self._fila_b if self.dos_filas else self._fila_a
        if self.dos_filas:
            destino.addStretch(1)
        destino.addWidget(self.lbl_meta, 0, Qt.AlignVCenter)
        destino.addWidget(self.caja_meses, 0, Qt.AlignVCenter)
        margen_v = 6 if self.dos_filas else 0
        self._columna.setContentsMargins(self.MARGEN_X[0], margen_v, self.MARGEN_X[1], margen_v)
        self.setFixedHeight(self.ALTO_DOS_FILAS if self.dos_filas else self.ALTO)

    def _ancho_necesario(self) -> int:
        """Ancho que pide la barra en una sola fila (los meses en su ancho mínimo, que luego crecen)."""
        pedidos = [self.lbl_totales.sizeHint().width()]
        if not self.btn_aviso.isHidden():
            pedidos.append(self.btn_aviso.sizeHint().width())
        if self._completo:
            pedidos.append(self.lbl_meta.sizeHint().width())
            visibles = [w for w in self._tarjetas if not w.isHidden()]
            if visibles:
                ancho = sum(w.minimumWidth() for w in visibles) + self.ESPACIO * (len(visibles) - 1)
                if len(self._tarjetas) > self.VISIBLES:
                    ancho += 2 * (self.btn_anterior.sizeHint().width() + self.ESPACIO)
                pedidos.append(ancho)
        return sum(pedidos) + self.SEPARACION * (len(pedidos) - 1) + sum(self.MARGEN_X)

    def _ajustar(self):
        dos = self._completo and self.width() > 0 and self.width() < self._ancho_necesario()
        if dos != self.dos_filas:
            self.dos_filas = dos
            self._componer()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._ajustar()

    def minimumSizeHint(self):
        return QSize(self.minimumWidth(), self.height())

    # --- tema ---

    def set_dark(self, dark: bool):
        self._dark = dark
        for w in self._tarjetas:
            w.set_dark(dark)
        self._aplicar_estilo()
        self._pintar_totales()

    def _pintar_totales(self):
        c = _paleta(self._dark)
        sep = f'<span style="color:{c["mute"]}"> · </span>'
        self.lbl_totales.setText(sep.join(
            f'<span style="color:{c["cian"]}; font-size:21px; font-weight:700">{numero}</span> {etiqueta}'
            for numero, etiqueta in self._partes))

    def _aplicar_estilo(self):
        c = _paleta(self._dark)
        self.setStyleSheet(f"QFrame#TiraMeses {{ background-color: {c['barra']}; border: 1px solid {c['borde']}; "
                           "border-radius: 10px; }")
        self.lbl_totales.setStyleSheet(f"color: {c['mute']}; font-size: 14px; background: transparent; border: none;")
        self.lbl_meta.setStyleSheet(f"color: {c['mute']}; font-size: 13px; background: transparent; border: none;")
        self.caja_meses.setStyleSheet("QWidget#CajaMeses { background: transparent; border: none; }")
        self.btn_aviso.setStyleSheet(f"""
            QPushButton#AvisoIncompletos {{ color: {c['aviso']}; font-size: 14px; font-weight: 600;
                background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 3px 9px; }}
            QPushButton#AvisoIncompletos:hover {{ background-color: {c['aviso_hover']}; border-color: {c['aviso_hover_borde']}; }}
            QPushButton#AvisoIncompletos:checked {{ background-color: {c['aviso_on']}; border-color: {c['aviso']}; }}
        """)
        flecha = (f"QToolButton {{ color: {c['cian']}; font-size: 18px; font-weight: bold; border: none; "
                  f"background: transparent; padding: 0px 4px; }} QToolButton:disabled {{ color: {c['pista']}; }}")
        self.btn_anterior.setStyleSheet(flecha)
        self.btn_siguiente.setStyleSheet(flecha)


class ChipFiltroWidget(QWidget):
    """Línea bajo el formulario mientras hay un filtro: qué se muestra, cuántos registros y «✕ Mostrar todos»."""

    def __init__(self, parent=None, is_dark=False):
        super().__init__(parent)
        self._dark = is_dark
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 0)
        lay.setSpacing(10)
        self.lbl_texto = QLabel()
        self.btn_limpiar = QPushButton(TEXTO_MOSTRAR_TODOS)
        self.btn_limpiar.setCursor(Qt.PointingHandCursor)
        lay.addWidget(self.lbl_texto)
        lay.addWidget(self.btn_limpiar)
        lay.addStretch(1)
        self.setVisible(False)
        self.set_dark(is_dark)

    def set_texto(self, texto: str):
        self.lbl_texto.setText(texto)

    def set_dark(self, dark: bool):
        self._dark = dark
        c = _paleta(dark)
        self.setStyleSheet(f"""
            QLabel {{ color: {c['mute']}; font-size: 14px; background: transparent; }}
            QPushButton {{ background: transparent; color: {c['cian']}; border: 1px solid {c['hover_borde']};
                border-radius: 13px; padding: 2px 12px; font-size: 13px; }}
            QPushButton:hover {{ border-color: {c['cian']}; }}
        """)


def aplicar_estilo_checkbox_srv(chk: QCheckBox, is_dark: bool):
    """Aplica la estilización visual estricta para los checkboxes de la tabla de servicios."""
    border_color = "#475569" if is_dark else "#94a3b8"
    bg_unchecked = "#1e293b" if is_dark else "#ffffff"
    bg_hover = "#334155" if is_dark else "#f0f9ff"

    chk.setStyleSheet(f"""
        QCheckBox {{
            spacing: 0px;
            background: transparent;
        }}
        QCheckBox::indicator {{
            width: 18px;
            height: 18px;
            border-radius: 4px;
        }}
        QCheckBox::indicator:unchecked {{
            background-color: {bg_unchecked} !important;
            border: 2px solid {border_color} !important;
        }}
        QCheckBox::indicator:unchecked:hover {{
            border-color: #0284c7 !important;
            background-color: {bg_hover} !important;
        }}
        QCheckBox::indicator:checked {{
            background-color: #0284c7 !important;
            border: 2px solid #0284c7 !important;
            image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='3.5' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'%3E%3C/polyline%3E%3C/svg%3E");
        }}
        QCheckBox::indicator:checked:hover {{
            background-color: #0369a1 !important;
            border-color: #0369a1 !important;
        }}
    """)


class NuevoServicioDialog(QDialog):
    """Diálogo estilizado para agregar/editar un servicio personalizado (Soporta Modo Oscuro/Claro)."""
    def __init__(self, parent=None, is_dark_mode=False, nombre_inicial="", obs_inicial="", es_edicion=False):
        super().__init__(parent)
        self.is_dark_mode = is_dark_mode
        self.es_edicion = es_edicion
        self.servicio_nombre = nombre_inicial
        self.servicio_obs = obs_inicial
        
        self.setWindowTitle("Editar Servicio Personalizado" if self.es_edicion else "Agregar Nuevo Servicio")
        self.setFixedSize(460, 300)
        self.setModal(True)
        
        if self.is_dark_mode:
            bg_dialog = "#0f172a"
            border_dialog = "#334155"
            text_color = "#f8fafc"
            subtext_color = "#94a3b8"
            input_bg = "#1e293b"
            input_border = "#475569"
            btn_cancel_bg = "#334155"
            btn_cancel_text = "#f8fafc"
            btn_cancel_hover = "#475569"
        else:
            bg_dialog = "#ffffff"
            border_dialog = "#cbd5e1"
            text_color = "#0f172a"
            subtext_color = "#64748b"
            input_bg = "#f8fafc"
            input_border = "#cbd5e1"
            btn_cancel_bg = "#f1f5f9"
            btn_cancel_text = "#334155"
            btn_cancel_hover = "#e2e8f0"
            
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_dialog};
                border: 1.5px solid {border_dialog};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
            }}
            QLineEdit {{
                background-color: {input_bg};
                color: {text_color};
                border: 1.5px solid {input_border};
                border-radius: 8px;
                padding: 8px 12px;
                font-size: 13px;
                font-weight: 500;
            }}
            QLineEdit:focus {{
                border-color: #0284c7;
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(10)
        
        # Header / Título
        title_box = QHBoxLayout()
        icon_lbl = QLabel("✏️" if self.es_edicion else "✨")
        icon_lbl.setStyleSheet("font-size: 22px;")
        
        lbl_title = QLabel(f"<b>{'Editar Servicio Personalizado' if self.es_edicion else 'Agregar Servicio Personalizado'}</b>")
        lbl_title.setStyleSheet(f"font-size: 16px; color: {text_color};")
        title_box.addWidget(icon_lbl)
        title_box.addWidget(lbl_title)
        title_box.addStretch()
        layout.addLayout(title_box)
        
        # Subtítulo descriptivo
        lbl_desc = QLabel("Modificá el nombre u observaciones del servicio personalizado:" if self.es_edicion else "Ingresá el nombre y observaciones del nuevo servicio ofrecido:")
        lbl_desc.setStyleSheet(f"font-size: 12px; color: {subtext_color};")
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)
        
        # Campo Nombre del servicio
        self.txt_nombre = QLineEdit()
        self.txt_nombre.setPlaceholderText("Nombre: Ej. Mantenimiento Preventivo de PCs / Asesoría Virtual")
        if nombre_inicial:
            self.txt_nombre.setText(nombre_inicial)
        self.txt_nombre.editingFinished.connect(lambda: self.txt_nombre.setText(format_title_case(self.txt_nombre.text())))
        layout.addWidget(self.txt_nombre)

        # Campo Observaciones del servicio
        self.txt_obs = QLineEdit()
        self.txt_obs.setPlaceholderText("Observaciones (opcional): Ej. Atención los fines de semana")
        if obs_inicial:
            self.txt_obs.setText(obs_inicial)
        self.txt_obs.editingFinished.connect(lambda: self.txt_obs.setText(format_title_case(self.txt_obs.text())))
        layout.addWidget(self.txt_obs)
        
        layout.addSpacing(6)
        
        # Botones de Acción
        btn_box = QHBoxLayout()
        btn_box.setSpacing(12)
        btn_box.addStretch()
        
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_cancel_bg};
                color: {btn_cancel_text};
                font-weight: 600;
                font-size: 13px;
                padding: 8px 18px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{
                background-color: {btn_cancel_hover};
            }}
        """)
        self.btn_cancel.clicked.connect(self.reject)
        
        btn_text = "✔ Guardar Cambios" if self.es_edicion else "➕ Agregar Servicio"
        self.btn_accept = QPushButton(btn_text)
        self.btn_accept.setCursor(Qt.PointingHandCursor)
        self.btn_accept.setStyleSheet("""
            QPushButton {
                background-color: #0284c7;
                color: #ffffff;
                font-weight: 700;
                font-size: 13px;
                padding: 8px 20px;
                border-radius: 8px;
                border: none;
            }
            QPushButton:hover {
                background-color: #0369a1;
            }
            QPushButton:pressed {
                background-color: #075985;
            }
        """)
        self.btn_accept.clicked.connect(self.on_accept)
        
        btn_box.addWidget(self.btn_cancel)
        btn_box.addWidget(self.btn_accept)
        layout.addLayout(btn_box)

    def on_accept(self):
        text = self.txt_nombre.text().strip()
        obs = self.txt_obs.text().strip()
        if text:
            self.servicio_nombre = format_title_case(text)
            self.servicio_obs = format_title_case(obs)
            self.accept()
        else:
            self.txt_nombre.setFocus()


class ConfirmarPcsDialog(QDialog):
    """Diálogo estilizado para confirmar la cantidad de computadoras antes de emitir el PDF (Modo Oscuro/Claro)."""
    def __init__(self, pcs_actuales=6, parent=None, is_dark_mode=False):
        super().__init__(parent)
        self.is_dark_mode = is_dark_mode
        self.pcs_confirmadas = pcs_actuales
        
        self.setWindowTitle("Confirmar Equipos de la Infoplaza")
        self.setFixedSize(490, 300)
        self.setModal(True)
        
        if self.is_dark_mode:
            bg_dialog = "#0f172a"
            border_dialog = "#334155"
            text_color = "#f8fafc"
            subtext_color = "#94a3b8"
            card_bg = "#1e293b"
            card_border = "#334155"
            badge_bg = "#0369a1"
            badge_text = "#e0f2fe"
            btn_cancel_bg = "#334155"
            btn_cancel_text = "#f8fafc"
            btn_cancel_hover = "#475569"
        else:
            bg_dialog = "#ffffff"
            border_dialog = "#cbd5e1"
            text_color = "#0f172a"
            subtext_color = "#64748b"
            card_bg = "#f8fafc"
            card_border = "#cbd5e1"
            badge_bg = "#e0f2fe"
            badge_text = "#0369a1"
            btn_cancel_bg = "#f1f5f9"
            btn_cancel_text = "#334155"
            btn_cancel_hover = "#e2e8f0"
            
        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_dialog};
                border: 1.5px solid {border_dialog};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
            }}
            QSpinBox {{
                background-color: {card_bg};
                color: {text_color};
                border: 1.5px solid {card_border};
                border-radius: 8px;
                padding: 6px 12px;
                font-size: 15px;
                font-weight: bold;
            }}
            QSpinBox:focus {{
                border-color: #0284c7;
            }}
        """)
        
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        
        # Header / Título
        title_box = QHBoxLayout()
        icon_lbl = QLabel("🖥️")
        icon_lbl.setStyleSheet("font-size: 24px;")
        
        lbl_title = QLabel("<b>Confirmar Cantidad de Computadoras</b>")
        lbl_title.setStyleSheet(f"font-size: 16px; color: {text_color};")
        title_box.addWidget(icon_lbl)
        title_box.addWidget(lbl_title)
        title_box.addStretch()
        layout.addLayout(title_box)
        
        # Explicación de la importancia del 30%
        lbl_desc = QLabel(
            "<b>¡Atención!</b> La cantidad de computadoras operativas define la Meta Mensual "
            "(48 visitas por equipo) y es la base fundamental para el cálculo de la tasa del <b>30% de cumplimiento</b>."
        )
        lbl_desc.setStyleSheet(f"font-size: 12px; color: {subtext_color}; line-height: 1.4;")
        lbl_desc.setWordWrap(True)
        layout.addWidget(lbl_desc)
        
        # Tarjeta de selección de PCs y Meta Live
        card = QFrame()
        card.setStyleSheet(f"background-color: {card_bg}; border: 1px solid {card_border}; border-radius: 10px; padding: 10px;")
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        
        lbl_spin_txt = QLabel("<b>Equipos PCs:</b>")
        lbl_spin_txt.setStyleSheet("font-size: 13px;")
        
        self.spin_pcs = QSpinBox()
        self.spin_pcs.setRange(1, 100)
        self.spin_pcs.setValue(pcs_actuales)
        self.spin_pcs.valueChanged.connect(self._actualizar_badge)
        
        self.lbl_badge_meta = QLabel()
        self.lbl_badge_meta.setAlignment(Qt.AlignCenter)
        self.lbl_badge_meta.setStyleSheet(f"background-color: {badge_bg}; color: {badge_text}; font-weight: bold; font-size: 12px; padding: 6px 12px; border-radius: 6px;")
        self._actualizar_badge(pcs_actuales)
        
        card_layout.addWidget(lbl_spin_txt)
        card_layout.addWidget(self.spin_pcs)
        card_layout.addSpacing(10)
        card_layout.addWidget(self.lbl_badge_meta)
        
        layout.addWidget(card)
        
        layout.addSpacing(4)
        
        # Botones
        btn_box = QHBoxLayout()
        btn_box.setSpacing(12)
        btn_box.addStretch()
        
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_cancel_bg};
                color: {btn_cancel_text};
                font-weight: 600;
                font-size: 13px;
                padding: 8px 18px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton:hover {{
                background-color: {btn_cancel_hover};
            }}
        """)
        self.btn_cancel.clicked.connect(self.reject)
        
        self.btn_confirm = QPushButton("📄 Confirmar y Generar PDF")
        self.btn_confirm.setCursor(Qt.PointingHandCursor)
        self.btn_confirm.setStyleSheet("""
            QPushButton {
                background-color: #059669;
                color: #ffffff;
                font-weight: 700;
                font-size: 13px;
                padding: 8px 20px;
                border-radius: 8px;
                border: none;
            }
            QPushButton:hover {
                background-color: #047857;
            }
            QPushButton:pressed {
                background-color: #065f46;
            }
        """)
        self.btn_confirm.clicked.connect(self.on_confirm)
        
        btn_box.addWidget(self.btn_cancel)
        btn_box.addWidget(self.btn_confirm)
        layout.addLayout(btn_box)

    def _actualizar_badge(self, val):
        meta = val * 48
        self.lbl_badge_meta.setText(f"Meta Mensual: {meta:,} visitas")
    def on_confirm(self):
        self.pcs_confirmadas = self.spin_pcs.value()
        self.accept()

    def obtener_pcs(self) -> int:
        return self.pcs_confirmadas


class PdfExitoDialog(QDialog):
    """Diálogo modal moderno de confirmación de exportación de PDF con soporte para tema Claro/Oscuro y aviso de Anexos."""
    def __init__(self, ruta_pdf: str, parent=None, is_dark_mode=False):
        super().__init__(parent)
        self.ruta_pdf = ruta_pdf
        self.is_dark_mode = is_dark_mode

        self.setWindowTitle("Informe PDF Exportado con Éxito")
        self.setMinimumSize(680, 480)
        self.setModal(True)

        if self.is_dark_mode:
            bg_dialog = "#0f172a"
            border_dialog = "#334155"
            text_color = "#f8fafc"
            subtext_color = "#94a3b8"
            path_bg = "#1e293b"
            path_border = "#334155"
            banner_bg = "rgba(245, 158, 11, 0.10)"
            banner_border = "#f59e0b"
            banner_title_color = "#fbbf24"
            banner_text_color = "#cbd5e1"
            btn_sec_bg = "#1e293b"
            btn_sec_fg = "#f8fafc"
            btn_sec_border = "#334155"
            btn_sec_hover = "#334155"
        else:
            bg_dialog = "#ffffff"
            border_dialog = "#cbd5e1"
            text_color = "#0f172a"
            subtext_color = "#475569"
            path_bg = "#f8fafc"
            path_border = "#cbd5e1"
            banner_bg = "#fffbeb"
            banner_border = "#f59e0b"
            banner_title_color = "#b45309"
            banner_text_color = "#78350f"
            btn_sec_bg = "#f1f5f9"
            btn_sec_fg = "#334155"
            btn_sec_border = "#cbd5e1"
            btn_sec_hover = "#e2e8f0"

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_dialog};
                border: 1.5px solid {border_dialog};
                border-radius: 12px;
            }}
            QLabel {{
                color: {text_color};
                border: none;
                background: transparent;
            }}
            QPushButton {{
                font-size: 13px;
                font-weight: bold;
                padding: 8px 22px;
                border-radius: 6px;
                min-height: 32px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 26, 28, 26)
        layout.setSpacing(20)

        # 1. Encabezado de Éxito con Ícono Destacado
        header_layout = QHBoxLayout()
        header_layout.setSpacing(14)
        lbl_icon = QLabel("📄")
        lbl_icon.setStyleSheet("font-size: 38px; border: none;")
        
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        lbl_title = QLabel("¡Informe Cuatrimestral Generado con Éxito!")
        lbl_title.setStyleSheet(f"font-size: 19px; font-weight: bold; color: {text_color}; border: none;")
        lbl_subtitle = QLabel("El archivo PDF fue generado y guardado con éxito.")
        lbl_subtitle.setStyleSheet(f"font-size: 14px; font-weight: 500; color: {subtext_color}; border: none;")
        title_box.addWidget(lbl_title)
        title_box.addWidget(lbl_subtitle)

        header_layout.addWidget(lbl_icon)
        header_layout.addLayout(title_box)
        header_layout.addStretch()

        layout.addLayout(header_layout)

        # 2. Caja estilizada con la Ruta de Guardado
        path_frame = QFrame()
        path_frame.setObjectName("PathFrame")
        path_frame.setStyleSheet(f"""
            QFrame#PathFrame {{
                background-color: {path_bg};
                border: 1px solid {path_border};
                border-radius: 8px;
            }}
        """)
        path_layout = QVBoxLayout(path_frame)
        path_layout.setContentsMargins(14, 12, 14, 12)
        path_layout.setSpacing(6)

        lbl_path_title = QLabel("📍 RUTA DE EXPORTACIÓN DEL DOCUMENTO:")
        lbl_path_title.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {subtext_color}; border: none;")
        
        lbl_path_val = QLabel(self.ruta_pdf)
        lbl_path_val.setWordWrap(True)
        lbl_path_val.setStyleSheet(f"font-size: 12px; font-family: 'Consolas', 'Segoe UI', monospace; color: {text_color}; border: none;")
        
        path_layout.addWidget(lbl_path_title)
        path_layout.addWidget(lbl_path_val)

        layout.addWidget(path_frame)

        # 3. Anuncio / Recordatorio Visual de Anexos Físicos
        banner_frame = QFrame()
        banner_frame.setObjectName("BannerFrame")
        banner_frame.setStyleSheet(f"""
            QFrame#BannerFrame {{
                background-color: {banner_bg};
                border: 1.5px solid {banner_border};
                border-radius: 10px;
            }}
        """)
        banner_layout = QVBoxLayout(banner_frame)
        banner_layout.setContentsMargins(16, 14, 16, 14)
        banner_layout.setSpacing(8)

        lbl_banner_head = QLabel("📌 RECORDATORIO IMPORTANTE PARA ANEXOS FÍSICOS:")
        lbl_banner_head.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {banner_title_color}; border: none;")

        text_anexos = (
            f"Una vez impreso este informe, recuerda adjuntar lo siguiente:<br>"
            f"&nbsp;&nbsp;• <b>Listas de asistencia</b> de las capacitaciones o talleres realizados.<br>"
            f"&nbsp;&nbsp;• <b>Evidencias fotográficas</b> de las capacitaciones y otras actividades relevantes, máximo 2 por actividad.<br>"
            f"&nbsp;&nbsp;• Cualquier otra evidencia que consideres."
        )
        lbl_banner_body = QLabel()
        lbl_banner_body.setTextFormat(Qt.RichText)
        lbl_banner_body.setText(text_anexos)
        lbl_banner_body.setWordWrap(True)
        lbl_banner_body.setStyleSheet(f"font-size: 13px; color: {banner_text_color}; border: none;")

        banner_layout.addWidget(lbl_banner_head)
        banner_layout.addWidget(lbl_banner_body)

        layout.addWidget(banner_frame)

        # 4. Botones de Acción
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(12)

        btn_open_folder = QPushButton("📁 Abrir Carpeta")
        btn_open_folder.setCursor(Qt.PointingHandCursor)
        btn_open_folder.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {btn_sec_fg};
                border: 1px solid {btn_sec_border};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
            }}
        """)
        btn_open_folder.clicked.connect(self.abrir_carpeta)

        btn_open_pdf = QPushButton("📖 Abrir PDF")
        btn_open_pdf.setCursor(Qt.PointingHandCursor)
        btn_open_pdf.setStyleSheet("""
            QPushButton {
                background-color: #059669;
                color: white;
                border: 1px solid #059669;
            }
            QPushButton:hover {
                background-color: #047857;
                border-color: #047857;
            }
        """)
        btn_open_pdf.clicked.connect(self.abrir_pdf)

        btn_close = QPushButton("Entendido")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.setStyleSheet(f"""
            QPushButton {{
                background-color: {btn_sec_bg};
                color: {btn_sec_fg};
                border: 1px solid {btn_sec_border};
            }}
            QPushButton:hover {{
                background-color: {btn_sec_hover};
            }}
        """)
        btn_close.clicked.connect(self.accept)

        btn_layout.addWidget(btn_open_folder)
        btn_layout.addWidget(btn_open_pdf)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_close)

        layout.addLayout(btn_layout)

    def abrir_pdf(self):
        if os.path.exists(self.ruta_pdf):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.ruta_pdf))

    def abrir_carpeta(self):
        folder = os.path.dirname(self.ruta_pdf)
        if os.path.exists(folder):
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


class _CatalogoSyncWorker(QThread):
    """Worker en background: sincroniza el catálogo con Supabase (fuente de verdad) sin bloquear la UI."""
    sync_done = pyqtSignal()

    def run(self):
        try:
            supabase_manager.sincronizar_catalogo_categorias()
        except Exception as e:
            print(f"[CATALOGO_SYNC] Error en sync background: {e}")
        self.sync_done.emit()


class _GuardarCategoriaBatchWorker(QThread):
    """Worker en background para enviar el catálogo de categorías reordenado a Supabase sin congelar la UI."""
    def __init__(self, categorias):
        super().__init__()
        self.categorias = categorias

    def run(self):
        for c in self.categorias:
            try:
                supabase_manager.guardar_categoria_catalogo(c)
            except Exception as e:
                print(f"[CATALOGO_SYNC] Error enviando categoría a Supabase: {e}")


class CatalogoCategoriasDialog(QDialog):
    """
    Modal amplio para administrar el catálogo de categorías de Capacitaciones y Actividades.
    Permite a los Facilitadores (Modo Guerrero) agregar, editar o deshabilitar categorías
    sincronizando directamente con Supabase y el almacenamiento SQLite local.
    """
    def __init__(self, parent=None, is_dark_mode=False, tipo_inicial='CAPACITACION'):
        super().__init__(parent)
        self.parent_module = parent
        self.is_dark_mode = is_dark_mode
        self.tipo_inicial = tipo_inicial
        self.setWindowTitle("⚙️ Gestión del Catálogo de Categorías — Modo Facilitador")
        self.resize(980, 640)
        self.editing_id_cap = None
        self.editing_id_act = None

        self._setup_ui()
        self.cargar_datos()

    def _setup_ui(self):

        is_dark = self.is_dark_mode
        bg_color = "#0f172a" if is_dark else "#f8fafc"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        card_bg = "#1e293b" if is_dark else "#ffffff"
        border_color = "#334155" if is_dark else "#cbd5e1"
        selection_bg = "rgba(2, 132, 199, 0.25)" if is_dark else "#e0f2fe"
        selection_fg = "#38bdf8" if is_dark else "#0369a1"
        table_grid = border_color
        table_bg = card_bg
        text_main = text_color
        header_bg = "#1e293b" if is_dark else "#e2e8f0"

        self.setStyleSheet(f"""
            QDialog {{
                background-color: {bg_color};
                color: {text_color};
                font-family: 'Segoe UI', system-ui, sans-serif;
            }}
            QTabWidget::pane {{
                border: 1px solid {border_color};
                border-radius: 8px;
                background: {card_bg};
            }}
            QTabBar::tab {{
                background: {"#1e293b" if self.is_dark_mode else "#e2e8f0"};
                color: {text_color};
                padding: 10px 20px;
                font-weight: bold;
                font-size: 13px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                margin-right: 4px;
                min-width: 240px;
            }}

            QTabBar::tab:selected {{
                background: #0284c7;
                color: white;
            }}
            QGroupBox {{
                background-color: {card_bg};
                border: 1px solid {border_color};
                border-radius: 8px;
                margin-top: 10px;
                font-weight: bold;
                color: {text_color};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }}
            QLineEdit, QSpinBox {{
                padding: 6px 10px;
                border-radius: 4px;
                border: 1px solid {border_color};
                background: {"#0f172a" if self.is_dark_mode else "#ffffff"};
                color: {text_color};
                font-size: 13px;
            }}
            QTableWidget {{
                background-color: {table_bg};
                border: 1px solid {border_color};
                gridline-color: {table_grid};
                color: {text_main};
                border-radius: 6px;
                font-size: 13px;
            }}
            QHeaderView::section {{
                background-color: {header_bg};
                color: {text_main};
                font-weight: bold;
                padding: 8px 12px;
                border: none;
                border-bottom: 2px solid {border_color};
            }}
            QTableWidget::item {{
                padding: 6px 8px;
                color: {text_main};
                border-bottom: 1px solid {table_grid};
            }}
            QTableWidget::item:selected {{
                background-color: {selection_bg};
                color: {selection_fg};
            }}
            QTableWidget::item:focus {{
                background-color: {selection_bg};
                outline: none;
            }}
            QTableWidget QLineEdit {{
                background-color: {"#0f172a" if is_dark else "#ffffff"};
                color: {text_main};
                border: 2px solid #0284c7;
                border-radius: 4px;
                margin: 0px;
                padding: 4px 6px;
                font-size: 13px;
                selection-background-color: #0284c7;
                selection-color: #ffffff;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 15, 15, 15)
        layout.setSpacing(10)

        # Header Info
        header_lbl = QLabel("<b>Catálogo Maestro de Categorías de Infoplazas (Modo Facilitador)</b><br><i>Edita y administra el catálogo oficial. Los cambios se sincronizan en Supabase y SQLite local.</i>")
        header_lbl.setWordWrap(True)
        layout.addWidget(header_lbl)

        # Tabs Widget
        self.tabs = QTabWidget()
        
        # Tab 1: Capacitaciones
        self.tab_cap = self._crear_tab_gestion("CAPACITACION")
        self.tabs.addTab(self.tab_cap, "🎓 Categorías de Capacitaciones")

        # Tab 2: Actividades
        self.tab_act = self._crear_tab_gestion("ACTIVIDAD")
        self.tabs.addTab(self.tab_act, "🏛️ Categorías de Otras Actividades")

        if self.tipo_inicial == "ACTIVIDAD":
            self.tabs.setCurrentIndex(1)
        else:
            self.tabs.setCurrentIndex(0)

        layout.addWidget(self.tabs)

        # Botón Cerrar
        btn_close = QPushButton("Cerrar")
        btn_close.setStyleSheet("background-color: #64748b; color: white; font-weight: bold; padding: 8px 24px; border-radius: 4px; font-size: 13px;")
        btn_close.setCursor(Qt.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        
        b_box = QHBoxLayout()
        b_box.addStretch()
        b_box.addWidget(btn_close)
        layout.addLayout(b_box)

    def _crear_tab_gestion(self, tipo: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 10, 10, 10)
        l.setSpacing(10)

        table = QTableWidget()
        table.setColumnCount(5)
        table.setHorizontalHeaderLabels(["Orden", "Categoría / Nombre", "Descripción / Alcance", "Estado", "Acción"])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        table.setColumnWidth(0, 65)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        table.setColumnWidth(3, 85)
        table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        table.setColumnWidth(4, 200)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(42)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.cellDoubleClicked.connect(lambda row, col, t=tipo: self._on_cell_double_clicked(t, row))

        l.addWidget(table)

        # Form para Crear / Editar (Estructurado en 2 filas limpias)
        gbox = QGroupBox(f"➕ Agregar / Editar Categoría ({'Capacitaciones' if tipo == 'CAPACITACION' else 'Actividades'})")
        gbox_layout = QVBoxLayout(gbox)
        gbox_layout.setContentsMargins(12, 12, 12, 12)
        gbox_layout.setSpacing(10)

        row1 = QHBoxLayout()
        spin_orden = QSpinBox()
        spin_orden.setRange(1, 99)
        spin_orden.setValue(1)
        spin_orden.setFixedWidth(65)

        txt_nom = QLineEdit()
        txt_nom.setPlaceholderText("Ej. Computación Básica / Ferias y Exposiciones")

        chk_act = QCheckBox("Categoría Activa")
        chk_act.setChecked(True)

        row1.addWidget(QLabel("Orden:"))
        row1.addWidget(spin_orden)
        row1.addSpacing(10)
        row1.addWidget(QLabel("Nombre:"))
        row1.addWidget(txt_nom, 1)
        row1.addSpacing(10)
        row1.addWidget(chk_act)

        row2 = QHBoxLayout()
        txt_desc = QLineEdit()
        txt_desc.setPlaceholderText("Descripción o ejemplos de lo que abarca esta categoría...")

        btn_save = QPushButton("💾 Guardar Categoría")
        btn_save.setStyleSheet("background-color: #10b981; color: white; font-weight: bold; padding: 7px 18px; border-radius: 4px; font-size: 13px;")
        btn_save.setCursor(Qt.PointingHandCursor)

        row2.addWidget(QLabel("Descripción:"))
        row2.addWidget(txt_desc, 1)
        row2.addSpacing(10)
        row2.addWidget(btn_save)

        gbox_layout.addLayout(row1)
        gbox_layout.addLayout(row2)

        l.addWidget(gbox)

        if tipo == "CAPACITACION":
            self.table_cap_cat = table
            self.spin_cap_orden = spin_orden
            self.txt_cap_nom = txt_nom
            self.txt_cap_desc = txt_desc
            self.chk_cap_act = chk_act
            self.btn_cap_save = btn_save
            btn_save.clicked.connect(lambda: self._guardar_categoria("CAPACITACION"))
        else:
            self.table_act_cat = table
            self.spin_act_orden = spin_orden
            self.txt_act_nom = txt_nom
            self.txt_act_desc = txt_desc
            self.chk_act_act = chk_act
            self.btn_act_save = btn_save
            btn_save.clicked.connect(lambda: self._guardar_categoria("ACTIVIDAD"))

        return w

    def _on_cell_double_clicked(self, tipo: str, row: int):
        cats = db.get_catalogo_categorias_local(tipo)
        if 0 <= row < len(cats):
            self._preparar_edicion(tipo, cats[row])

    def cargar_datos(self):
        # 1. Carga inmediata desde SQLite local — UI responde sin esperar red
        cats_cap = db.get_catalogo_categorias_local("CAPACITACION")
        cats_act = db.get_catalogo_categorias_local("ACTIVIDAD")
        self._render_tabla("CAPACITACION", cats_cap)
        self._render_tabla("ACTIVIDAD", cats_act)

        if self.editing_id_cap is None:
            self.spin_cap_orden.setValue(self._next_orden("CAPACITACION"))
        if self.editing_id_act is None:
            self.spin_act_orden.setValue(self._next_orden("ACTIVIDAD"))

        if self.parent_module and hasattr(self.parent_module, 'cargar_catalogos_categorias'):
            self.parent_module.cargar_catalogos_categorias()

        # 2. Supabase es la fuente de verdad: sync en background, sin congelar la UI
        self._sync_worker = _CatalogoSyncWorker()
        self._sync_worker.sync_done.connect(self._on_sync_done)
        self._sync_worker.start()

    def _on_sync_done(self):
        """Refresca la tabla cuando el sync con Supabase termina en background."""
        cats_cap = db.get_catalogo_categorias_local("CAPACITACION")
        cats_act = db.get_catalogo_categorias_local("ACTIVIDAD")
        self._render_tabla("CAPACITACION", cats_cap)
        self._render_tabla("ACTIVIDAD", cats_act)

        if self.editing_id_cap is None:
            self.spin_cap_orden.setValue(self._next_orden("CAPACITACION"))
        if self.editing_id_act is None:
            self.spin_act_orden.setValue(self._next_orden("ACTIVIDAD"))

        if self.parent_module and hasattr(self.parent_module, 'cargar_catalogos_categorias'):
            self.parent_module.cargar_catalogos_categorias()

    def _render_tabla(self, tipo: str, categorias: List[Dict[str, Any]]):
        table = self.table_cap_cat if tipo == "CAPACITACION" else self.table_act_cat
        table.setRowCount(0)

        for c in categorias:
            row = table.rowCount()
            table.insertRow(row)

            cid = c.get('id')
            orden = c.get('orden', 0)
            nombre = c.get('nombre', '')
            desc = c.get('descripcion') or ''
            activo = bool(c.get('activo', True))

            item_ord = QTableWidgetItem(str(orden))
            item_nom = QTableWidgetItem(nombre)
            item_desc = QTableWidgetItem(desc)
            item_est = QTableWidgetItem("Activo" if activo else "Inactivo")

            item_ord.setTextAlignment(Qt.AlignCenter)
            item_est.setTextAlignment(Qt.AlignCenter)

            if self.is_dark_mode:
                item_ord.setForeground(QColor("#38bdf8"))
                item_nom.setForeground(QColor("#f8fafc"))
                item_desc.setForeground(QColor("#cbd5e1"))
                item_est.setForeground(QColor("#34d399") if activo else QColor("#f87171"))
            else:
                item_ord.setForeground(QColor("#0284c7"))
                item_nom.setForeground(QColor("#0f172a"))
                item_desc.setForeground(QColor("#475569"))
                item_est.setForeground(QColor("#059669") if activo else QColor("#dc2626"))

            tooltip = f"📝 {desc}" if desc.strip() else "Sin descripción"

            item_ord.setToolTip(tooltip)
            item_nom.setToolTip(tooltip)
            item_desc.setToolTip(tooltip)
            item_est.setToolTip(tooltip)

            table.setItem(row, 0, item_ord)
            table.setItem(row, 1, item_nom)
            table.setItem(row, 2, item_desc)
            table.setItem(row, 3, item_est)

            btn_edit = QPushButton("✏️ Editar")
            btn_edit.setCursor(Qt.PointingHandCursor)
            btn_edit.setFixedHeight(28)
            btn_edit.setFixedWidth(85)
            btn_edit.setStyleSheet("""
                QPushButton {
                    background-color: #0284c7;
                    color: #ffffff;
                    font-weight: bold;
                    font-size: 12px;
                    border: none;
                    border-radius: 4px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #0369a1;
                }
            """)
            btn_edit.clicked.connect(lambda _, item_cat=c, t=tipo: self._preparar_edicion(t, item_cat))

            btn_del = QPushButton("🗑️ Eliminar")
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setFixedHeight(28)
            btn_del.setFixedWidth(90)
            btn_del.setStyleSheet("""
                QPushButton {
                    background-color: #dc2626;
                    color: #ffffff;
                    font-weight: bold;
                    font-size: 12px;
                    border: none;
                    border-radius: 4px;
                    padding: 0px;
                }
                QPushButton:hover {
                    background-color: #b91c1c;
                }
            """)
            btn_del.clicked.connect(lambda _, item_cat=c, t=tipo: self._eliminar_categoria(t, item_cat))

            btn_box = QWidget()
            bl = QHBoxLayout(btn_box)
            bl.setContentsMargins(2, 0, 2, 0)
            bl.setSpacing(4)
            bl.setAlignment(Qt.AlignCenter)
            bl.addWidget(btn_edit)
            bl.addWidget(btn_del)

            table.setCellWidget(row, 4, btn_box)



    def _next_orden(self, tipo: str) -> int:
        """Devuelve el número de orden por defecto para una nueva categoría."""
        cats = db.get_catalogo_categorias_local(tipo)
        if not cats:
            return 1
        otra_cat = next((c for c in cats if str(c.get('nombre', '')).strip().lower().startswith('otra')), None)
        if otra_cat:
            return int(otra_cat.get('orden', len(cats)))
        return len(cats) + 1

    def _reset_form(self, tipo: str):
        """Limpia el formulario y fija el orden al siguiente disponible."""
        next_ord = self._next_orden(tipo)
        if tipo == "CAPACITACION":
            self.editing_id_cap = None
            self.txt_cap_nom.clear()
            self.txt_cap_desc.clear()
            self.spin_cap_orden.setValue(next_ord)
            self.chk_cap_act.setChecked(True)
            self.btn_cap_save.setText("💾 Guardar Categoría")
        else:
            self.editing_id_act = None
            self.txt_act_nom.clear()
            self.txt_act_desc.clear()
            self.spin_act_orden.setValue(next_ord)
            self.chk_act_act.setChecked(True)
            self.btn_act_save.setText("💾 Guardar Categoría")

    def _preparar_edicion(self, tipo: str, cat: Dict[str, Any]):
        if tipo == "CAPACITACION":
            self.editing_id_cap = cat.get('id')
            self.spin_cap_orden.setValue(int(cat.get('orden', 1)))
            self.txt_cap_nom.setText(cat.get('nombre', ''))
            self.txt_cap_desc.setText(cat.get('descripcion') or '')
            self.chk_cap_act.setChecked(bool(cat.get('activo', True)))
            self.btn_cap_save.setText("💾 Guardar Cambios")
        else:
            self.editing_id_act = cat.get('id')
            self.spin_act_orden.setValue(int(cat.get('orden', 1)))
            self.txt_act_nom.setText(cat.get('nombre', ''))
            self.txt_act_desc.setText(cat.get('descripcion') or '')
            self.chk_act_act.setChecked(bool(cat.get('activo', True)))
            self.btn_act_save.setText("💾 Guardar Cambios")

    def _eliminar_categoria(self, tipo: str, cat: Dict[str, Any]):
        nombre = cat.get('nombre', '')
        if not nombre:
            return

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Confirmar eliminación")
        msg_box.setText(f"¿Estás seguro de que deseas eliminar la categoría:\n\n'{nombre}'?\n\nEsta acción no se puede deshacer.")
        msg_box.setIcon(QMessageBox.Question)
        btn_si = msg_box.addButton("Sí, eliminar", QMessageBox.YesRole)
        btn_no = msg_box.addButton("Cancelar", QMessageBox.NoRole)
        msg_box.setDefaultButton(btn_no)
        msg_box.exec_()

        if msg_box.clickedButton() != btn_si:
            return

        cid = cat.get('id')

        # 1. Eliminar primero en Supabase por (tipo, nombre)
        ok_cloud, err_cloud = supabase_manager.eliminar_categoria_catalogo(tipo, nombre)
        if err_cloud:
            print(f"[CATALOGO_WARN] No se pudo eliminar en Supabase: {err_cloud}")

        # 2. Eliminar en SQLite local por (tipo, nombre)
        try:
            conn = db.get_connection()
            try:
                conn.execute("DELETE FROM catalogo_categorias WHERE tipo = ? AND nombre = ?", (tipo, nombre))
                conn.commit()
            finally:
                conn.close()
            db.normalizar_ordenes_categorias_local(tipo)
        except Exception as e:
            print(f"[DB_LOCAL] Error eliminando categoría ({tipo}, {nombre}): {e}")

        # Resetear form si estaba editando esa misma categoría
        if tipo == "CAPACITACION" and self.editing_id_cap == cid:
            self._reset_form("CAPACITACION")
        elif tipo == "ACTIVIDAD" and self.editing_id_act == cid:
            self._reset_form("ACTIVIDAD")

        self.cargar_datos()
        QMessageBox.information(self, "Eliminado", f"Categoría '{nombre}' eliminada correctamente.")


    def _guardar_categoria(self, tipo: str):
        if tipo == "CAPACITACION":
            cid = self.editing_id_cap
            nom = format_title_case(self.txt_cap_nom.text())
            desc = format_title_case(self.txt_cap_desc.text())
            orden = self.spin_cap_orden.value()
            activo = self.chk_cap_act.isChecked()
        else:
            cid = self.editing_id_act
            nom = format_title_case(self.txt_act_nom.text())
            desc = format_title_case(self.txt_act_desc.text())
            orden = self.spin_act_orden.value()
            activo = self.chk_act_act.isChecked()

        if not nom:
            QMessageBox.warning(self, "Atención", "Por favor ingrese el nombre de la categoría.")
            return

        cat_data = {
            "id": cid,
            "tipo": tipo,
            "nombre": nom,
            "descripcion": desc,
            "orden": orden,
            "activo": activo
        }

        # 1. Guardar instantáneamente en SQLite Local con reordenamiento correlativo
        db.save_categoria_con_reordenamiento_local(cat_data)

        # 2. Refrescar la UI e interfaz de inmediato (respuesta al instante para el usuario)
        self.cargar_datos()
        self._reset_form(tipo)

        # 3. Disparar sincronización a Supabase en segundo plano sin congelar la ventana
        cats_reordenadas = db.get_catalogo_categorias_local(tipo)
        self._save_batch_worker = _GuardarCategoriaBatchWorker(cats_reordenadas)
        self._save_batch_worker.start()

        QMessageBox.information(self, "Éxito", f"Categoría '{nom}' guardada correctamente.")


class InformeCuatrimestralWidget(QWidget):

    """Pestaña principal para el Informe Cuatrimestral."""
    
    pdf_requested = pyqtSignal(dict)  # Emite datos para generar el PDF

    def __init__(self, main_app=None, parent=None):
        super().__init__(parent)
        self.main_app = main_app
        self.infoplaza_id = None
        self.infoplaza_info = {}
        self.is_dark_mode = getattr(main_app, 'is_dark_mode', False) if main_app else False
        # Administrador = Modo Guerrero/Facilitador de ADA_Nova (S10); ADA_Nova lo actualiza con actualizar_modo_facilitador
        self.modo_guerrero_activo = getattr(main_app, 'modo_guerrero_activo', False) is True
        self._solo_lectura_listo = False

        # Determinar cuatrimestre sugerido por la fecha actual
        def_year, def_cuat = auto_determinar_cuatrimestre()
        self.current_anio = def_year
        self.current_cuatrimestre = def_cuat

        # Debounce timer para guardar en segundo plano sin lag al manipular la UI
        self.debounce_sync_timer = QTimer(self)
        self.debounce_sync_timer.setSingleShot(True)
        self.debounce_sync_timer.timeout.connect(self._ejecutar_sincronizacion_background)
        self.sync_thread = None

        # Tira de meses (Metas 2027): datos de otros cuatrimestres y consultas en curso
        self._tiras = {}
        self._tira_cache = {}       # (infoplaza, anio, cuatrimestre) -> {clave de tira: registros}
        self._tira_pendientes = set()
        self._tira_hilos = []
        # refresh_infoplaza en segundo plano: hilos vivos, uno en curso y «pedido repetido» (gana el último)
        self._refresco_hilos = []
        self._refresco_activo = False
        self._refresco_repetir = False
        self._visitas_precalculadas = _SIN_PRECALCULAR
        self._chips = {}            # clave de pestaña -> línea «Filtrado por…  ✕ Mostrar todos»
        self._filtros = {clave: None for clave in CLAVES_PESTANA}   # None | ("mes", año, mes) | FILTRO_INCOMPLETOS

        # Pinta las celdas «Falta completar» de las tres tablas (ámbar, según el tema)
        self._delegado_falta = DelegadoFaltaCompletar(self)
        self._delegado_falta.oscuro = self.is_dark_mode

        self.init_ui()
        self.cargar_datos_infoplaza()
        self.update_theme(self.is_dark_mode)

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        # ---------------------------------------------------------------------
        # 1. ENCABEZADO Y CONTROLES SUPERIORES (Unificados con Parámetros de Reporte)
        # ---------------------------------------------------------------------
        self.header_card = QFrame()
        self.header_card.setObjectName("HeaderCard")
        
        header_layout = QHBoxLayout(self.header_card)
        header_layout.setContentsMargins(10, 10, 10, 10)
        header_layout.setSpacing(10)

        # Izquierda: nombre de la Infoplaza (la ubicación va solo en su tooltip). El aviso de «cargar la base»
        # solo aparece mientras no hay Infoplaza.
        title_box = QHBoxLayout()
        title_box.setSpacing(10)
        self.lbl_titulo = QLabel("📋 Informe Cuatrimestral de Infoplazas")
        self.lbl_titulo.setStyleSheet("font-size: 18px; font-weight: bold;")
        self.lbl_infoplaza_info = QLabel("")
        self.lbl_infoplaza_info.setVisible(False)
        title_box.addWidget(self.lbl_titulo)
        title_box.addWidget(self.lbl_infoplaza_info)
        header_layout.addLayout(title_box, 1)   # lo que sobra queda a la izquierda: los controles van a la derecha

        # Selector de Año (SpinBox con restricción de Diciembre)
        self.lbl_anio = QLabel("Año")

        now = datetime.now()
        current_y = now.year
        current_m = now.month
        max_y = current_y + (1 if current_m == 12 else 0)

        self.spin_anio = QSpinBox()
        self.spin_anio.setRange(2020, max_y)
        self.spin_anio.setValue(min(self.current_anio, max_y))
        self.spin_anio.setObjectName("HighlightSpinBox")
        self.spin_anio.setFixedWidth(90)   # 4 dígitos + relleno + flechas
        self.spin_anio.valueChanged.connect(self.on_periodo_changed)

        # Selector de Cuatrimestre
        self.lbl_cuat = QLabel("Cuatrimestre")
        self.combo_cuat = QComboBox()
        self.combo_cuat.addItem("Enero a abril", 1)
        self.combo_cuat.addItem("Mayo a agosto", 2)
        self.combo_cuat.addItem("Septiembre a diciembre", 3)
        self.combo_cuat.setCurrentIndex(self.current_cuatrimestre - 1)
        self.combo_cuat.currentIndexChanged.connect(self.on_periodo_changed)

        # Selector de Computadoras (PCs) - Sincronizado en espejo con el Dashboard
        self.lbl_pcs = QLabel("Computadoras")
        self.spin_pcs = QSpinBox()
        self.spin_pcs.setRange(1, 100)
        self.spin_pcs.setObjectName("HighlightSpinBox")
        self.spin_pcs.setFixedWidth(80)    # hasta 3 dígitos + relleno + flechas
        initial_pcs = 6
        if self.main_app and hasattr(self.main_app, 'spin_computadoras'):
            initial_pcs = self.main_app.spin_computadoras.value()
        self.spin_pcs.setValue(initial_pcs)
        self.spin_pcs.valueChanged.connect(self.on_pcs_changed)

        # Badge de Meta Mensual (idéntico al Dashboard)
        self.lbl_meta_badge = QLabel(f"Meta Mensual: {initial_pcs * 48}")
        self.lbl_meta_badge.setAlignment(Qt.AlignCenter)

        # Cada etiqueta va a la izquierda de su control, en la misma fila
        for etiqueta, control in ((self.lbl_anio, self.spin_anio), (self.lbl_cuat, self.combo_cuat),
                                  (self.lbl_pcs, self.spin_pcs)):
            control.setFixedHeight(self.ALTO_CAMPO)
            par = QHBoxLayout()
            par.setSpacing(5)
            par.addWidget(etiqueta)
            par.addWidget(control)
            header_layout.addLayout(par)
        self.lbl_meta_badge.setFixedHeight(self.ALTO_CAMPO)
        header_layout.addWidget(self.lbl_meta_badge)

        # Botón de Acción Principal (GENERAR INFORME - Estilo Botones Dashboard)
        self.btn_pdf = QPushButton("📄 GENERAR INFORME")
        self.btn_pdf.setFixedHeight(self.ALTO_CAMPO)
        self.btn_pdf.setCursor(Qt.PointingHandCursor)
        self.btn_pdf.clicked.connect(self.emitir_pdf)

        header_layout.addWidget(self.btn_pdf)

        # Checkbox MODO DE PRUEBA — solo visible en modo guerrero/facilitador
        self.chk_modo_prueba = QCheckBox("🧪 MODO DE PRUEBA")
        self.chk_modo_prueba.setVisible(False)
        self.chk_modo_prueba.setToolTip(
            "Modo de capacitación: podés explorar y editar libremente.\n"
            "Ningún cambio se guardará en local ni en la nube.\n"
            "Al desactivar, se restaura el estado real del informe."
        )
        self.chk_modo_prueba.toggled.connect(self._on_modo_prueba_toggled)
        header_layout.addWidget(self.chk_modo_prueba)

        main_layout.addWidget(self.header_card)

        # Aviso de informe cerrado (S10): visible solo cuando el período es de solo lectura
        self.lbl_solo_lectura = QLabel(AVISO_SOLO_LECTURA)
        self.lbl_solo_lectura.setWordWrap(True)
        self.lbl_solo_lectura.setStyleSheet(
            "background-color: #fef3c7; color: #92400e; border: 1px solid #f59e0b; "
            "border-radius: 6px; padding: 6px 12px; font-weight: bold; font-size: 12px;")
        self.lbl_solo_lectura.setVisible(False)
        main_layout.addWidget(self.lbl_solo_lectura)
        self.actualizar_encabezado_titulo()

        # ---------------------------------------------------------------------
        # 2. SECCIONES CON PESTAÑAS (TABS)
        # ---------------------------------------------------------------------
        self.tabs = QTabWidget()
        # Un QTabBar mide cada pestaña con SU fuente, no con la de la hoja de estilos (`QTabBar::tab { font }`),
        # que solo se aplica al dibujar: con la fuente normal el ancho reservado queda corto para el texto en
        # negrita y el borde de la pestaña recorta la primera letra («I. Capacitaciones»). Se le da la misma fuente.
        fuente_pestanas = QFont(self.tabs.tabBar().font())
        fuente_pestanas.setPixelSize(13)
        fuente_pestanas.setBold(True)
        self.tabs.tabBar().setFont(fuente_pestanas)
        self.tabs.tabBar().setElideMode(Qt.ElideNone)

        # Pestaña 1: Capacitaciones y Cursos
        self.tab_capacitaciones = self._crear_tab_capacitaciones()
        self.tabs.addTab(self.tab_capacitaciones, "I. Capacitaciones")
        self.tabs.setTabToolTip(0, "I. Capacitaciones y Cursos")

        # Pestaña 2: Otras Actividades
        self.tab_actividades = self._crear_tab_actividades()
        self.tabs.addTab(self.tab_actividades, "II. Actividades")
        self.tabs.setTabToolTip(1, "II. Otras Actividades")

        # Pestaña nueva (Metas 2027): Cursos Virtuales, visible solo desde septiembre 2026
        self.tab_cursos_virtuales = self._crear_tab_cursos_virtuales()
        idx_cv = self.tabs.addTab(self.tab_cursos_virtuales, TITULO_TAB_CURSOS_VIRTUALES)
        self.tabs.setTabToolTip(idx_cv, "Cursos completados en plataformas virtuales")
        self.tabs.setTabVisible(idx_cv, self._periodo_usa_reglas_2027())

        # Pestaña 3: Servicios Brindados
        self.tab_servicios = self._crear_tab_servicios()
        idx = self.tabs.addTab(self.tab_servicios, "III. Servicios")
        self.tabs.setTabToolTip(idx, "III. Servicios Brindados")

        # Pestaña 4: Estadística y Cumplimiento
        self.tab_rendimiento = self._crear_tab_rendimiento()
        idx = self.tabs.addTab(self.tab_rendimiento, "IV. Estadísticas")
        self.tabs.setTabToolTip(idx, "IV. Estadística y Cumplimiento")

        # Pestaña 5: Firma y Observaciones
        self.tab_firmas = self._crear_tab_firmas()
        idx = self.tabs.addTab(self.tab_firmas, "V. Firmas y Obs.")
        self.tabs.setTabToolTip(idx, "V. Firma y Observaciones")

        # Pestaña 6: Catálogo Maestro de Infoplazas (Se oculta por defecto, se muestra en Modo Guerrero)
        self.tab_infoplazas = InfoplazasTabWidget(self)

        # Pestaña 7: Consolidado y Comparativa Inter-Regional (Se oculta por defecto, se muestra en Modo Guerrero)
        self.tab_regionales = RegionalesTabWidget(self)

        main_layout.addWidget(self.tabs)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self._solo_lectura_listo = True
        self._aplicar_modo_solo_lectura()
        self.cargar_catalogos_categorias()
        QTimer.singleShot(200, self.iniciar_precarga_background)

    def cargar_catalogos_categorias(self):
        """Carga las opciones de los combos de categorías desde la base de datos local SQLite."""

        caps_cats = db.get_catalogo_categorias_local("CAPACITACION")
        acts_cats = db.get_catalogo_categorias_local("ACTIVIDAD")

        # 1. Combo Capacitaciones
        if hasattr(self, 'combo_cap_categoria'):
            curr_text = self.combo_cap_categoria.currentText()
            self.combo_cap_categoria.blockSignals(True)
            self.combo_cap_categoria.clear()
            self.combo_cap_categoria.addItem("-- Seleccionar Categoría --")
            for c in categorias_capacitacion_para_periodo(caps_cats, self._periodo_usa_reglas_2027()):
                nombre = c.get('nombre', '')
                desc   = (c.get('descripcion') or '').strip()
                self.combo_cap_categoria.addItem(nombre)
                idx = self.combo_cap_categoria.count() - 1
                self.combo_cap_categoria.setItemData(
                    idx,
                    f"📝 {desc}" if desc else "Sin descripción",
                    Qt.ToolTipRole
                )
            idx = self.combo_cap_categoria.findText(curr_text)
            if idx >= 0:
                self.combo_cap_categoria.setCurrentIndex(idx)
            else:
                self.combo_cap_categoria.setCurrentIndex(0)
            self.combo_cap_categoria.blockSignals(False)

        # 2. Combo Actividades
        if hasattr(self, 'combo_act_categoria'):
            curr_text = self.combo_act_categoria.currentText()
            self.combo_act_categoria.blockSignals(True)
            self.combo_act_categoria.clear()
            self.combo_act_categoria.addItem("-- Seleccionar Categoría --")
            for c in categorias_actividad_para_periodo(acts_cats, self._periodo_usa_reglas_2027()):
                nombre = c.get('nombre', '')
                desc   = (c.get('descripcion') or '').strip()
                self.combo_act_categoria.addItem(nombre)
                idx = self.combo_act_categoria.count() - 1
                self.combo_act_categoria.setItemData(
                    idx,
                    f"📝 {desc}" if desc else "Sin descripción",
                    Qt.ToolTipRole
                )
            idx = self.combo_act_categoria.findText(curr_text)
            if idx >= 0:
                self.combo_act_categoria.setCurrentIndex(idx)
            else:
                self.combo_act_categoria.setCurrentIndex(0)
            self.combo_act_categoria.blockSignals(False)

    def abrir_gestion_catalogo(self, tipo='CAPACITACION'):
        """Abre el diálogo amplio modal para gestionar categorías (Modo Facilitador)."""
        dlg = CatalogoCategoriasDialog(parent=self, is_dark_mode=getattr(self, 'is_dark_mode', False), tipo_inicial=tipo)
        dlg.exec_()
        self.cargar_catalogos_categorias()

    def actualizar_modo_facilitador(self, activo: bool):
        """Actualiza la visibilidad de herramientas exclusivas para facilitadores."""
        self.modo_guerrero_activo = activo
        self._aplicar_modo_solo_lectura()
        if hasattr(self, 'btn_gestion_cat_cap'):
            self.btn_gestion_cat_cap.setVisible(activo)
        if hasattr(self, 'btn_gestion_cat_act'):
            self.btn_gestion_cat_act.setVisible(activo)

        # Mostrar/ocultar checkbox de MODO DE PRUEBA
        if hasattr(self, 'chk_modo_prueba'):
            self.chk_modo_prueba.setVisible(activo)
            if not activo and self.chk_modo_prueba.isChecked():
                # Al salir del modo facilitador, desactivar modo prueba y restaurar
                self.chk_modo_prueba.setChecked(False)
            
        # Controlar la visibilidad de la pestaña Infoplazas
        if hasattr(self, 'tab_infoplazas'):
            if activo:
                if self.tabs.indexOf(self.tab_infoplazas) == -1:
                    idx_info = self.tabs.addTab(self.tab_infoplazas, "Infoplazas")
                    self.tabs.setTabToolTip(idx_info, "Catálogo Maestro de Infoplazas")
                    if self.main_app and hasattr(self.main_app, 'carpeta_raiz'):
                        self.tab_infoplazas.set_regional_from_path(self.main_app.carpeta_raiz)
            else:
                idx = self.tabs.indexOf(self.tab_infoplazas)
                if idx != -1:
                    self.tabs.removeTab(idx)

        # Controlar la visibilidad de la pestaña Avance Nacional (Consolidado)
        if hasattr(self, 'tab_regionales'):
            if activo:
                if self.tabs.indexOf(self.tab_regionales) == -1:
                    idx_reg = self.tabs.addTab(self.tab_regionales, "Avance Nacional")
                    self.tabs.setTabToolTip(idx_reg, "Consolidado y Comparativa Inter-Regional de Entregas")
            else:
                idx_reg = self.tabs.indexOf(self.tab_regionales)
                if idx_reg != -1:
                    self.tabs.removeTab(idx_reg)

    def _on_modo_prueba_toggled(self, activo: bool):
        """Al desactivar MODO DE PRUEBA, restaura el estado real desde la BD local (Opción A)."""
        if not activo:
            self._limpiar_interfaz_completa()
            self.cargar_informe_actual()

    # =========================================================================
    # CONSTRUCCIÓN DE PESTAÑAS
    # =========================================================================


    def _crear_tab_firmas(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(15)

        self.group_firmas = QGroupBox("✍️ Configuración de Asociado y Dinamizador (para la firma del Informe)")
        firmas_layout = QVBoxLayout(self.group_firmas)

        form_grid = QHBoxLayout()

        # Asociado
        box_asoc = QVBoxLayout()
        self.lbl_asoc_nom = QLabel("<b>Nombre del Asociado:</b>")
        box_asoc.addWidget(self.lbl_asoc_nom)
        self.txt_asociado_nombre = QLineEdit()
        self.txt_asociado_nombre.setPlaceholderText("Ej. Nombre y Apellido del Asociado")
        self.txt_asociado_nombre.editingFinished.connect(self._capitalizar_asociado_nombre)
        box_asoc.addWidget(self.txt_asociado_nombre)

        self.lbl_asoc_ced = QLabel("<b>Cédula del Asociado:</b>")
        box_asoc.addWidget(self.lbl_asoc_ced)
        self.txt_asociado_cedula = QLineEdit()
        self.txt_asociado_cedula.setPlaceholderText("Ej. 8-123-4567")
        box_asoc.addWidget(self.txt_asociado_cedula)

        self.lbl_firmas_note = QLabel("<i>Nota: Si deja estos campos vacíos, el reporte PDF imprimirá automáticamente las líneas de firma en blanco para llenar a mano.</i>")
        self.lbl_firmas_note.setStyleSheet("font-size: 11px;")
        self.lbl_firmas_note.setWordWrap(True)
        box_asoc.addSpacing(6)
        box_asoc.addWidget(self.lbl_firmas_note)

        # Dinamizador
        box_dinam = QVBoxLayout()
        self.lbl_dinam_nom = QLabel("<b>Nombre del Dinamizador:</b>")
        box_dinam.addWidget(self.lbl_dinam_nom)
        self.txt_dinamizador_nombre = QLineEdit()
        self.txt_dinamizador_nombre.setPlaceholderText("Ej. Nombre y Apellido del Dinamizador")
        self.txt_dinamizador_nombre.editingFinished.connect(self._capitalizar_dinamizador_nombre)
        box_dinam.addWidget(self.txt_dinamizador_nombre)

        self.lbl_dinam_ced = QLabel("<b>Cédula del Dinamizador:</b>")
        box_dinam.addWidget(self.lbl_dinam_ced)
        self.txt_dinamizador_cedula = QLineEdit()
        self.txt_dinamizador_cedula.setPlaceholderText("Ej. 7-123-4567")
        box_dinam.addWidget(self.txt_dinamizador_cedula)

        # Botón de Actualizar Información de Firma y Observaciones
        self.btn_actualizar_firmas_obs = QPushButton("🔄 Actualizar Información")
        self.btn_actualizar_firmas_obs.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; font-size: 13px; padding: 8px 16px; border-radius: 6px; margin-top: 6px;")
        self.btn_actualizar_firmas_obs.setCursor(Qt.PointingHandCursor)
        self.btn_actualizar_firmas_obs.clicked.connect(self.actualizar_informacion_firmas)
        box_dinam.addWidget(self.btn_actualizar_firmas_obs)

        form_grid.addLayout(box_asoc)
        form_grid.addSpacing(30)
        form_grid.addLayout(box_dinam)

        firmas_layout.addLayout(form_grid)
        layout.addWidget(self.group_firmas)

        # Observaciones Generales
        self.group_obs = QGroupBox("📝 Observaciones Generales del Cuatrimestre")
        group_obs_layout = QVBoxLayout(self.group_obs)

        self.txt_obs_generales = QTextEdit()
        self.txt_obs_generales.setPlaceholderText("Observaciones o notas adicionales del Dinamizador para este cuatrimestre...")
        self.txt_obs_generales.textChanged.connect(self._capitalizar_obs_generales_live)

        group_obs_layout.addWidget(self.txt_obs_generales)
        layout.addWidget(self.group_obs)

        # Recordatorio de Anexos
        self.banner_anexos = QFrame()
        banner_layout = QHBoxLayout(self.banner_anexos)
        self.lbl_anexos_note = QLabel("📷 <b>RECORDATORIO DE ANEXOS:</b> La sección de Anexos (fotografías de eventos, listas de asistencia o certificados con sus respectivos pies de foto) debe ser adjuntada manualmente por el Dinamizador al informe impreso o digital final.")
        self.lbl_anexos_note.setStyleSheet("font-size: 12px;")
        self.lbl_anexos_note.setWordWrap(True)
        banner_layout.addWidget(self.lbl_anexos_note)

        layout.addWidget(self.banner_anexos)
        return widget

    def _capitalizar_asociado_nombre(self):
        self.txt_asociado_nombre.setText(format_title_case(self.txt_asociado_nombre.text()))

    def _capitalizar_dinamizador_nombre(self):
        self.txt_dinamizador_nombre.setText(format_title_case(self.txt_dinamizador_nombre.text()))

    # --- Formularios de dos filas (T10, S12) ---

    ANCHO_AGREGAR = 250
    ALTO_CAMPO = 38
    PADDING_BOTON = 16      # a cada lado del texto de CANCELAR / ACTUALIZAR
    HOLGURA_BOTON = 40      # aire extra: en Windows real el texto se dibuja más ancho que la medida (L23)
    MIN_CANCELAR = 160
    MIN_ACTUALIZAR = 200
    SEPARACION_BOTONES = 6
    TEXTO_ACTUALIZAR = "✔ ACTUALIZAR"

    @classmethod
    def _ancho_boton(cls, texto: str, px: int) -> int:
        """Ancho que necesita un botón de la celda AGREGAR: texto en negrita fuerte, relleno y borde de 2 px."""
        fuente = QFont(QApplication.font())
        fuente.setPixelSize(px)
        fuente.setWeight(QFont.ExtraBold)
        return QFontMetrics(fuente).horizontalAdvance(texto) + 2 * cls.PADDING_BOTON + 4

    @classmethod
    def _anchos_edicion(cls) -> tuple:
        """(ancho de CANCELAR, ancho de ACTUALIZAR, ancho de la celda en modo edición)."""
        cancelar = max(cls.MIN_CANCELAR, cls._ancho_boton(TEXTO_CANCELAR_EDICION, 14) + cls.HOLGURA_BOTON)
        actualizar = max(cls.MIN_ACTUALIZAR, cls._ancho_boton(cls.TEXTO_ACTUALIZAR, 15) + cls.HOLGURA_BOTON)
        return cancelar, actualizar, max(cls.ANCHO_AGREGAR, cancelar + cls.SEPARACION_BOTONES + actualizar)

    def _campo_formulario(self, etiqueta: QLabel, campo: QWidget, ancho: Optional[int] = None,
                          extra: Optional[QWidget] = None) -> QWidget:
        """Celda del formulario: etiqueta encima del campo (y un botón opcional a su derecha)."""
        celda = QWidget()
        col = QVBoxLayout(celda)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        col.addWidget(etiqueta)
        campo.setFixedHeight(self.ALTO_CAMPO)
        if isinstance(campo, QComboBox):
            # el ancho lo da la celda, no el texto más largo: así el formulario cabe en ventanas angostas
            campo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            campo.setMinimumContentsLength(8)
        if extra is None:
            col.addWidget(campo)
        else:
            extra.setFixedSize(self.ALTO_CAMPO, self.ALTO_CAMPO)
            fila = QHBoxLayout()
            fila.setSpacing(6)
            fila.addWidget(campo, 1)
            fila.addWidget(extra)
            col.addLayout(fila)
        if ancho:
            celda.setFixedWidth(ancho)
        else:
            celda.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        return celda

    def _celda_agregar(self, boton_agregar: QPushButton, boton_cancelar: QPushButton) -> QWidget:
        """Celda de AGREGAR (mismo ancho en las tres pestañas).

        Al editar aparece «CANCELAR» y la celda se ensancha lo justo para que ambos botones se lean completos
        (`_estilo_boton_agregar`); la fila cede ese ancho al campo que se estira (Observaciones, Plataforma…).
        """
        celda = QWidget()
        fila = QHBoxLayout(celda)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(self.SEPARACION_BOTONES)
        for boton in (boton_cancelar, boton_agregar):
            boton.setFixedHeight(self.ALTO_CAMPO)
        ancho_cancelar, ancho_actualizar, _ = self._anchos_edicion()
        boton_cancelar.setFixedWidth(ancho_cancelar)
        boton_agregar.setMinimumWidth(min(ancho_actualizar, self.ANCHO_AGREGAR))
        fila.addWidget(boton_cancelar)
        fila.addWidget(boton_agregar, 1)
        celda.setFixedWidth(self.ANCHO_AGREGAR)
        boton_agregar.celda_agregar = celda
        return celda

    @staticmethod
    def _fila_formulario(celdas: List[tuple]) -> QHBoxLayout:
        """Fila del formulario: (celda, estiramiento); lo que no estira queda con su ancho fijo."""
        fila = QHBoxLayout()
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(14)
        for celda, estira in celdas:
            fila.addWidget(celda, estira, Qt.AlignBottom)
        return fila

    def _crear_caja_formulario(self, filas: List[QHBoxLayout]) -> QGroupBox:
        """Caja del formulario, sin título, con sus filas."""
        caja = QGroupBox()
        caja.setObjectName("FormBox")
        caja.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay = QVBoxLayout(caja)
        lay.setContentsMargins(16, 12, 16, 14)
        lay.setSpacing(10)
        for fila in filas:
            lay.addLayout(fila)
        return caja

    def _estilo_boton_agregar(self, boton: QPushButton, color: str, editando: bool):
        """AGREGAR / ACTUALIZAR de las tres pestañas: mismo tamaño y tipografía, cada una con su color."""
        boton.setText(self.TEXTO_ACTUALIZAR if editando else "＋ AGREGAR")
        celda = getattr(boton, "celda_agregar", None)
        if celda is not None:
            celda.setFixedWidth(self._anchos_edicion()[2] if editando else self.ANCHO_AGREGAR)
        fondo = "#f59e0b" if editando else color
        boton.setStyleSheet(
            f"QPushButton {{ background-color: {fondo}; color: white; font-weight: 800; font-size: 15px; "
            "border: 2px solid transparent; border-radius: 8px; }}"
            "QPushButton:hover { border-color: rgba(255, 255, 255, 0.45); }"
            "QPushButton:disabled { background-color: #64748b; color: #cbd5e1; }")

    @staticmethod
    def _estilo_boton_cancelar(boton: QPushButton):
        boton.setStyleSheet(
            "QPushButton { background-color: #64748b; color: white; font-weight: 800; font-size: 14px; "
            "border: 2px solid transparent; border-radius: 8px; }"
            "QPushButton:hover { border-color: rgba(255, 255, 255, 0.45); }")

    def _crear_tab_capacitaciones(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        self.tira_capacitaciones = self._crear_tira("capacitaciones")
        layout.addWidget(self.tira_capacitaciones)

        self.combo_cap_mes = QComboBox()
        self.combo_cap_categoria = QComboBox()

        self.btn_gestion_cat_cap = QPushButton("⚙️")
        self.btn_gestion_cat_cap.setToolTip("Gestionar Catálogo de Categorías (Modo Facilitador)")
        self.btn_gestion_cat_cap.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; padding: 4px 8px; border-radius: 6px;")
        self.btn_gestion_cat_cap.setCursor(Qt.PointingHandCursor)
        self.btn_gestion_cat_cap.clicked.connect(lambda: self.abrir_gestion_catalogo("CAPACITACION"))
        self.btn_gestion_cat_cap.setVisible(getattr(self, 'modo_guerrero_activo', False))

        self.combo_cap_tema = QLineEdit()
        self.combo_cap_tema.setPlaceholderText("Nombre del taller o capacitación")
        self.combo_cap_tema.editingFinished.connect(lambda: self.combo_cap_tema.setText(format_title_case(self.combo_cap_tema.text())))

        self.spin_cap_part = QSpinBox()
        self.spin_cap_part.setRange(0, 5000)
        self.spin_cap_part.setValue(5)
        self.spin_cap_part.setSuffix(" pers.")

        # Imparte (Metas 2027): solo visible en períodos desde septiembre 2026
        self.combo_cap_imparte = QComboBox()
        self.combo_cap_imparte.addItem("Seleccione…")
        for opcion in metas2027_reglas.IMPARTE_OPCIONES:
            self.combo_cap_imparte.addItem(opcion)

        # Horas: de 1 en 1 (enteras); desde septiembre 2026 no bajan de 1 h
        self.spin_cap_horas = SpinHorasEnteras()
        self.spin_cap_horas.setValue(2)

        self.txt_cap_obs = QTextEdit()
        self.txt_cap_obs.setPlaceholderText("Observaciones (opcional): qué se hizo, quién participó…")
        self.txt_cap_obs.setTabChangesFocus(True)
        self.txt_cap_obs.document().setDocumentMargin(0)
        self.txt_cap_obs.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.btn_add_cap = QPushButton()
        self.btn_add_cap.setCursor(Qt.PointingHandCursor)
        self.btn_add_cap.clicked.connect(self.agregar_capacitacion)
        self._estilo_boton_agregar(self.btn_add_cap, "#10b981", editando=False)

        self.btn_cancelar_edit_cap = QPushButton(TEXTO_CANCELAR_EDICION)
        self._estilo_boton_cancelar(self.btn_cancelar_edit_cap)
        self.btn_cancelar_edit_cap.setCursor(Qt.PointingHandCursor)
        self.btn_cancelar_edit_cap.clicked.connect(self._cancelar_edicion_cap)
        self.btn_cancelar_edit_cap.setVisible(False)

        self.lbl_cap_mes = QLabel("Mes")
        self.lbl_cap_cat = QLabel("Categoría")
        self.lbl_cap_tema = QLabel("Tema")
        self.lbl_cap_imparte = QLabel("Imparte")
        self.lbl_cap_part = QLabel("Participantes")
        self.lbl_cap_hrs = QLabel("Horas")
        self.lbl_cap_obs = QLabel("Observaciones")

        self._cel_cap_imparte = self._campo_formulario(self.lbl_cap_imparte, self.combo_cap_imparte, ancho=250)
        self.form_box_cap = self._crear_caja_formulario([
            self._fila_formulario([
                (self._campo_formulario(self.lbl_cap_mes, self.combo_cap_mes, ancho=190), 0),
                (self._campo_formulario(self.lbl_cap_cat, self.combo_cap_categoria, ancho=350,
                                        extra=self.btn_gestion_cat_cap), 0),
                (self._campo_formulario(self.lbl_cap_tema, self.combo_cap_tema), 1),
                (self._cel_cap_imparte, 0)]),
            self._fila_formulario([
                (self._campo_formulario(self.lbl_cap_part, self.spin_cap_part, ancho=190), 0),
                (self._campo_formulario(self.lbl_cap_hrs, self.spin_cap_horas, ancho=150), 0),
                (self._campo_formulario(self.lbl_cap_obs, self.txt_cap_obs), 1),
                (self._celda_agregar(self.btn_add_cap, self.btn_cancelar_edit_cap), 0)])])
        layout.addWidget(self.form_box_cap)
        layout.addWidget(self._chips["capacitaciones"])

        # Tabla de Capacitaciones
        self.table_cap = QTableWidget()
        self.table_cap.setItemDelegate(self._delegado_falta)
        self._cap_cols = {}
        self._cap_usa_2027 = None
        self._configurar_tabla_cap(self._periodo_usa_reglas_2027())
        self.table_cap.verticalHeader().setVisible(False)
        self.table_cap.verticalHeader().setDefaultSectionSize(40)
        self.table_cap.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_cap.itemChanged.connect(self._on_table_cap_item_changed)
        self.table_cap.doubleClicked.connect(self._on_table_cap_double_clicked)

        self.edit_row_cap_idx = None
        self._aplicar_formulario_cap(self._periodo_usa_reglas_2027())

        layout.addWidget(self.table_cap)
        return widget

    # --- Capacitaciones: modo por período (Metas 2027) ---

    # --- Tira de meses (Metas 2027) ---

    _TIRA_NUBE = {"capacitaciones": "capacitaciones", "actividades": "otras_actividades",
                  "virtuales": "cursos_virtuales"}

    def _crear_tira(self, clave: str) -> "TiraMesesWidget":
        tira = TiraMesesWidget(is_dark=self.is_dark_mode)
        tira.mes_clicado.connect(lambda anio, mes, c=clave: self._on_mes_clicado(c, anio, mes))
        tira.aviso_clicado.connect(lambda c=clave: self._on_aviso_clicado(c))
        chip = ChipFiltroWidget(is_dark=self.is_dark_mode)
        chip.btn_limpiar.clicked.connect(lambda _=False, c=clave: self._limpiar_filtro(c))
        self._tiras[clave] = tira
        self._chips[clave] = chip
        tira.set_meta(texto_meta_barra(clave))
        tira.setVisible(self._periodo_usa_reglas_2027() or clave == "capacitaciones")
        return tira

    def _registros_vivos(self, clave: str) -> List[Dict[str, Any]]:
        obtener = {"capacitaciones": self.obtener_capacitaciones_de_tabla,
                   "actividades": self.obtener_actividades_de_tabla,
                   "virtuales": self.obtener_cursos_virtuales_de_tabla}[clave]
        return obtener()

    def _tabla_de(self, clave: str) -> QTableWidget:
        return {"capacitaciones": self.table_cap, "actividades": self.table_act, "virtuales": self.table_cv}[clave]

    @staticmethod
    def _puntos_de_registro(clave: str, registro: Dict[str, Any]) -> int:
        registro = dict(registro)
        registro["categoria"] = _formatear_categoria(registro.get("categoria"))
        funcion = {"capacitaciones": puntos_meta_capacitacion, "actividades": puntos_meta_actividad,
                   "virtuales": puntos_meta_curso_virtual}[clave]
        return funcion(registro)[0]

    def _actualizar_tiras(self, solicitar: bool = False):
        """Recalcula las tres barras según el período; `solicitar` consulta otros cuatrimestres."""
        if solicitar and self._periodo_usa_reglas_2027():
            self._solicitar_otros_cuatrimestres()
        for clave in self._tiras:
            self._refrescar_tira(clave)

    def _refrescar_tira(self, clave: str):
        """Recalcula una barra: el cuatrimestre cargado sale de la tabla; los demás, de lo bajado de Supabase."""
        tira = self._tiras.get(clave)
        if tira is None or not hasattr(self, '_cv_cols'):
            return
        usa_2027 = self._periodo_usa_reglas_2027()
        vivos = self._registros_vivos(clave)
        if not usa_2027:
            tira.set_indicadores([])
            self._actualizar_vista(clave, vivos)
            return
        if self.infoplaza_id:
            # lo que se ve en las tablas es lo más reciente del período cargado: sirve si se navega a otro período
            entrada = self._tira_cache.setdefault(self._clave_cache(self.current_anio, self.current_cuatrimestre), {})
            entrada[clave] = [dict(r) for r in vivos]
        hoy = hoy_actual()
        periodo = (self.current_anio, self.current_cuatrimestre)
        por_mes_vivo = metas2027_reglas.puntos_por_mes(vivos, lambda r: self._puntos_de_registro(clave, r))
        indicadores = []
        for anio, mes in metas2027_reglas.meses_evaluados(hoy):
            cuat = metas2027_reglas.cuatrimestre_de_mes(mes)
            nombre = metas2027_reglas.MESES[mes - 1]
            if (anio, cuat) == periodo:
                estado, puntos = self._estado_mes(por_mes_vivo, nombre)
            else:
                llave = self._clave_cache(anio, cuat)
                registros = self._tira_cache.get(llave, {}).get(clave)
                if registros is not None:
                    por_mes = metas2027_reglas.puntos_por_mes(registros, lambda r: self._puntos_de_registro(clave, r))
                    estado, puntos = self._estado_mes(por_mes, nombre)
                else:
                    # aún no baja (o no se pudo consultar): se ve como un mes sin registros, como en el mockup
                    estado, puntos = "vacio", None
            indicadores.append(indicador_mes(anio, mes, clave, estado, puntos, hoy,
                                             filtrable=(anio, cuat) == periodo))
        tira.set_indicadores(indicadores)
        self._actualizar_vista(clave, vivos)

    # --- Filtros de la barra (T10, S12e/f): ocultan filas, no las quitan, así los índices no cambian ---

    def _coincide_filtro(self, filtro, registro: Dict[str, Any], incompleto: bool) -> bool:
        if filtro is None:
            return True
        if filtro == FILTRO_INCOMPLETOS:
            return incompleto
        return metas2027_reglas.nombre_mes(registro.get("mes")) == metas2027_reglas.MESES[filtro[2] - 1]

    def _filtro_vigente(self, clave: str, incompletos: List[bool]):
        """El filtro de la pestaña si todavía tiene sentido; si no, lo quita."""
        filtro = self._filtros.get(clave)
        if filtro == FILTRO_INCOMPLETOS and not any(incompletos):
            filtro = None
        elif filtro is not None and filtro != FILTRO_INCOMPLETOS and (
                (filtro[1], metas2027_reglas.cuatrimestre_de_mes(filtro[2])) !=
                (self.current_anio, self.current_cuatrimestre)):
            filtro = None
        self._filtros[clave] = filtro
        return filtro

    def _actualizar_vista(self, clave: str, vivos: Optional[List[Dict[str, Any]]] = None):
        """Aplica el filtro de la pestaña a las filas y deja barra y chip al día con lo que se ve."""
        tira = self._tiras.get(clave)
        if tira is None or not hasattr(self, '_cv_cols'):
            return
        tabla = self._tabla_de(clave)
        chip = self._chips[clave]
        if vivos is None:
            vivos = self._registros_vivos(clave)
        usa_2027 = self._periodo_usa_reglas_2027()
        # antes de septiembre 2026 solo Capacitaciones conserva sus totales (antes eran las tarjetas KPI)
        tira.setVisible(usa_2027 or clave == "capacitaciones")
        tira.set_resumen_completo(usa_2027)
        if not usa_2027:
            self._filtros[clave] = None
            for fila in range(tabla.rowCount()):
                tabla.setRowHidden(fila, False)
            tira.set_incompletos(False)
            tira.set_filtro(None)
            chip.setVisible(False)
            tira.set_totales(partes_totales(clave, vivos), self._tooltip_totales(clave))
            return
        incompletos = [registro_incompleto(clave, r) for r in vivos]
        filtro = self._filtro_vigente(clave, incompletos)
        coincide = [self._coincide_filtro(filtro, r, inc) for r, inc in zip(vivos, incompletos)]
        if len(coincide) == tabla.rowCount():
            for fila, visible in enumerate(coincide):
                tabla.setRowHidden(fila, not visible)
        # el filtro por mes cambia los totales; el de registros sin completar no los toca
        base = [r for r, ok in zip(vivos, coincide) if ok] if (filtro and filtro != FILTRO_INCOMPLETOS) else vivos
        tira.set_totales(partes_totales(clave, base), self._tooltip_totales(clave))
        tira.set_incompletos(any(incompletos))
        tira.set_filtro(filtro)
        if filtro is None:
            chip.setVisible(False)
            return
        n = sum(coincide)
        cuenta = f"{n} registro" + ("" if n == 1 else "s")
        if filtro == FILTRO_INCOMPLETOS:
            chip.set_texto(f"Mostrando registros sin completar · {cuenta}")
        else:
            chip.set_texto(f"Filtrado por mes: {metas2027_reglas.MESES[filtro[2] - 1]} · "
                           + (cuenta if n else "sin registros este mes"))
        chip.setVisible(True)

    @staticmethod
    def _tooltip_totales(clave: str) -> str:
        return "Las horas suman solo los registros con duración cargada" if clave == "actividades" else ""

    def _on_mes_clicado(self, clave: str, anio: int, mes: int):
        nuevo = ("mes", anio, mes)
        self._filtros[clave] = None if self._filtros.get(clave) == nuevo else nuevo
        self._actualizar_vista(clave)

    def _on_aviso_clicado(self, clave: str):
        self._filtros[clave] = None if self._filtros.get(clave) == FILTRO_INCOMPLETOS else FILTRO_INCOMPLETOS
        self._actualizar_vista(clave)

    def _limpiar_filtro(self, clave: str):
        self._filtros[clave] = None
        self._actualizar_vista(clave)

    def _limpiar_filtros(self):
        """Quita los filtros de las tres pestañas (al cambiar de pestaña, de período o de informe)."""
        for clave in CLAVES_PESTANA:
            if self._filtros.get(clave) is not None:
                self._filtros[clave] = None
                self._actualizar_vista(clave)

    def _ajustar_filtro_tras_guardar(self, clave: str, registro: Dict[str, Any]):
        """Un registro recién guardado que el filtro por mes ocultaría quita el filtro: así no «desaparece»."""
        filtro = self._filtros.get(clave)
        if filtro is not None and filtro != FILTRO_INCOMPLETOS and not self._coincide_filtro(filtro, registro, False):
            self._filtros[clave] = None

    @staticmethod
    def _estado_mes(por_mes: Dict[str, int], nombre: str) -> tuple:
        return ("ok", por_mes[nombre]) if nombre in por_mes else ("vacio", None)

    def _clave_cache(self, anio: int, cuatrimestre: int) -> tuple:
        return (str(self.infoplaza_id) if self.infoplaza_id else None, anio, cuatrimestre)

    def _solicitar_otros_cuatrimestres(self):
        """Pide a Supabase, en segundo plano, los cuatrimestres de la tira que aún no se tienen (uno por consulta)."""
        if not self.infoplaza_id:
            return
        periodo = (self.current_anio, self.current_cuatrimestre)
        pedidos = []
        for anio, mes in metas2027_reglas.meses_evaluados(hoy_actual()):
            par = (anio, metas2027_reglas.cuatrimestre_de_mes(mes))
            if par != periodo and par not in pedidos:
                pedidos.append(par)
        for anio, cuat in pedidos:
            llave = self._clave_cache(anio, cuat)
            entrada = self._tira_cache.get(llave, {})
            if llave in self._tira_pendientes or all(clave in entrada for clave in self._TIRA_NUBE):
                continue
            self._tira_pendientes.add(llave)
            hilo = InformeCuatrimestralTiraMesesThread(str(self.infoplaza_id), anio, cuat, parent=self)
            hilo.datos_listos.connect(self._on_tira_datos)
            self._tira_hilos.append(hilo)
            hilo.start()

    def _on_tira_datos(self, infoplaza: str, anio: int, cuatrimestre: int, datos, error: str):
        llave = (infoplaza, anio, cuatrimestre)
        self._tira_pendientes.discard(llave)
        self._tira_hilos = [h for h in self._tira_hilos
                            if (h.infoplaza_id, h.anio, h.cuatrimestre) != llave]
        if not error and datos:
            entrada = self._tira_cache.setdefault(llave, {})
            for clave, campo in self._TIRA_NUBE.items():
                # lo que ya viene de las tablas es más reciente que lo bajado: no se pisa
                entrada.setdefault(clave, list(datos.get(campo) or []))
        if str(self.infoplaza_id or "") == infoplaza:
            self._actualizar_tiras()


    def _periodo_usa_reglas_2027(self) -> bool:
        return metas2027_reglas.usa_reglas_2027(self.current_anio, self.current_cuatrimestre)

    # --- Informes anteriores a septiembre 2026: solo lectura para no administradores (S10) ---

    def _es_administrador(self) -> bool:
        """Administrador = Modo Guerrero/Facilitador activo (ADA_Nova.toggle_guerrero_mode)."""
        return bool(getattr(self, 'modo_guerrero_activo', False))

    def _periodo_solo_lectura(self) -> bool:
        """True si el período cargado es anterior a septiembre 2026 y el usuario no es administrador."""
        return not self._periodo_usa_reglas_2027() and not self._es_administrador()

    def _rechazar_si_solo_lectura(self) -> bool:
        """Punto de control de agregar/editar/eliminar: True (sin diálogo) si el informe está cerrado."""
        return self._periodo_solo_lectura()

    def _bloquear_celdas(self, tabla, bloqueado: bool):
        """Habilita o deshabilita los widgets (acciones, casillas) de las celdas de una tabla."""
        for fila in range(tabla.rowCount()):
            for col in range(tabla.columnCount()):
                celda = tabla.cellWidget(fila, col)
                if celda is not None:
                    celda.setEnabled(not bloqueado)

    def _aplicar_modo_solo_lectura(self):
        """Habilita o bloquea formularios, acciones y aviso según período y rol; la navegación y el PDF no se tocan."""
        if not getattr(self, '_solo_lectura_listo', False):
            return
        bloqueado = self._periodo_solo_lectura()
        if bloqueado:
            if getattr(self, 'edit_row_cap_idx', None) is not None:
                self._cancelar_edicion_cap()
            if getattr(self, 'edit_row_act_idx', None) is not None:
                self._cancelar_edicion_act()
            if getattr(self, 'edit_row_cv_idx', None) is not None:
                self._cancelar_edicion_cv()
        for widget in (self.form_box_cap, self.form_box_act, self.form_box_cv, self.btn_add_srv,
                       self.group_firmas, self.group_obs):
            widget.setEnabled(not bloqueado)
        self.lbl_solo_lectura.setVisible(bloqueado)
        for tabla in (self.table_cap, self.table_act, self.table_cv, self.table_srv):
            self._bloquear_celdas(tabla, bloqueado)
        self.table_srv.setEditTriggers(
            QAbstractItemView.NoEditTriggers if bloqueado else QAbstractItemView.DoubleClicked
            | QAbstractItemView.EditKeyPressed | QAbstractItemView.AnyKeyPressed)

    def _col_cap(self, clave: str) -> Optional[int]:
        """Índice de columna de la tabla de capacitaciones para `clave` (None si no existe en este período)."""
        return self._cap_cols.get(clave)

    def _configurar_tabla_cap(self, usa_2027: bool):
        """Define columnas y anchos de la tabla de capacitaciones; hasta agosto 2026 son las 7 de siempre."""
        columnas = columnas_capacitaciones(usa_2027)
        self._cap_usa_2027 = usa_2027
        self._cap_cols = {clave: i for i, (clave, _) in enumerate(columnas)}
        self.table_cap.setColumnCount(len(columnas))
        self.table_cap.setHorizontalHeaderLabels([titulo for _, titulo in columnas])
        header = self.table_cap.horizontalHeader()
        modos = {
            "mes": (QHeaderView.Fixed, ancho_columna_mes()), "categoria": (QHeaderView.ResizeToContents, None),
            "tema": (QHeaderView.Stretch, None), "imparte": (QHeaderView.ResizeToContents, None),
            "participantes": (QHeaderView.Fixed, 110), "horas": (QHeaderView.Fixed, 75),
            "puntos": (QHeaderView.Fixed, 105), "observaciones": (QHeaderView.Stretch, None),
            "accion": (QHeaderView.Fixed, 125),
        }
        for clave, idx in self._cap_cols.items():
            modo, ancho = modos[clave]
            header.setSectionResizeMode(idx, modo)
            if ancho:
                self.table_cap.setColumnWidth(idx, ancho)

    def _aplicar_formulario_cap(self, usa_2027: bool):
        """Muestra u oculta «Imparte» y ajusta el campo de horas según el período."""
        self.lbl_cap_imparte.setVisible(usa_2027)
        self.combo_cap_imparte.setVisible(usa_2027)
        self._cel_cap_imparte.setVisible(usa_2027)
        self.combo_cap_imparte.setCurrentIndex(0)
        # horas enteras; desde septiembre 2026 las flechas no bajan de 1 h
        self.spin_cap_horas.usar_minimo_uno(usa_2027)
        self.spin_cap_horas.setToolTip("Duración en horas enteras (mínimo 1)" if usa_2027 else "")
        self.spin_cap_horas.setValue(2)

    def _on_periodo_capacitaciones(self):
        """Al cambiar el período: cancela ediciones y ajusta columnas, formulario y categorías."""
        usa_2027 = self._periodo_usa_reglas_2027()
        if getattr(self, 'edit_row_cap_idx', None) is not None:
            self._cancelar_edicion_cap()
        if usa_2027 != self._cap_usa_2027:
            self._updating_table_cap = True
            try:
                self.table_cap.setRowCount(0)
                self._configurar_tabla_cap(usa_2027)
            finally:
                self._updating_table_cap = False
            self._aplicar_formulario_cap(usa_2027)
        self.cargar_catalogos_categorias()

    def _crear_tab_servicios(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        top_bar = QHBoxLayout()
        self.lbl_srv_info = QLabel("<b>Servicios brindados en la Infoplaza (marcar los que aplican y agregar observaciones):</b>")
        top_bar.addWidget(self.lbl_srv_info)
        top_bar.addStretch()

        self.btn_add_srv = QPushButton("➕ Agregar Servicio Personalizado")
        self.btn_add_srv.setStyleSheet("background-color: #0284c7; color: white; font-weight: bold; font-size: 14px; padding: 7px 14px; border-radius: 6px;")
        self.btn_add_srv.setCursor(Qt.PointingHandCursor)
        self.btn_add_srv.clicked.connect(self.agregar_servicio_personalizado)
        top_bar.addWidget(self.btn_add_srv)

        layout.addLayout(top_bar)

        self.table_srv = QTableWidget()
        self.table_srv.setColumnCount(5)
        self.table_srv.setHorizontalHeaderLabels(["Ofrecido", "Tipo de Servicio", "Observaciones", "Origen", "Acción"])
        self.table_srv.horizontalHeader().setSectionResizeMode(0, QHeaderView.Fixed)
        self.table_srv.setColumnWidth(0, 85)
        self.table_srv.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table_srv.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table_srv.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table_srv.setColumnWidth(3, 140)
        self.table_srv.horizontalHeader().setSectionResizeMode(4, QHeaderView.Fixed)
        self.table_srv.setColumnWidth(4, 125)
        self.table_srv.verticalHeader().setVisible(False)
        self.table_srv.verticalHeader().setDefaultSectionSize(40)
        self.table_srv.itemChanged.connect(self._on_table_srv_item_changed)
        self.table_srv.doubleClicked.connect(self._on_table_srv_double_clicked)

        layout.addWidget(self.table_srv)
        return widget

    def _crear_tab_actividades(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        self.tira_actividades = self._crear_tira("actividades")
        layout.addWidget(self.tira_actividades)

        self.combo_act_mes = QComboBox()
        self.combo_act_categoria = QComboBox()

        self.btn_gestion_cat_act = QPushButton("⚙️")
        self.btn_gestion_cat_act.setToolTip("Gestionar Catálogo de Categorías (Modo Facilitador)")
        self.btn_gestion_cat_act.setStyleSheet("background-color: #8b5cf6; color: white; font-weight: bold; padding: 4px 8px; border-radius: 6px;")
        self.btn_gestion_cat_act.setCursor(Qt.PointingHandCursor)
        self.btn_gestion_cat_act.clicked.connect(lambda: self.abrir_gestion_catalogo("ACTIVIDAD"))
        self.btn_gestion_cat_act.setVisible(getattr(self, 'modo_guerrero_activo', False))

        self.txt_act_nombre = QLineEdit()
        self.txt_act_nombre.setPlaceholderText("Nombre de la actividad o evento")
        self.txt_act_nombre.editingFinished.connect(lambda: self.txt_act_nombre.setText(format_title_case(self.txt_act_nombre.text())))

        self.spin_act_part = QSpinBox()
        self.spin_act_part.setRange(0, 99999)
        self.spin_act_part.setValue(0)
        self.spin_act_part.setSuffix(" pers.")
        self.spin_act_part.setToolTip("Total de participantes (opcional)")

        # Responsable y Duración (Metas 2027): solo visibles en períodos desde septiembre 2026
        self.combo_act_responsable = QComboBox()
        self.combo_act_responsable.addItem("Seleccione…")
        for opcion in metas2027_reglas.RESPONSABLE_OPCIONES:
            self.combo_act_responsable.addItem(opcion)

        self.spin_act_horas = SpinHorasEnteras()
        self.spin_act_horas.usar_minimo_uno(True)
        self.spin_act_horas.setValue(self.HORAS_POR_DEFECTO_ACT)
        self.spin_act_horas.setToolTip("Duración en horas enteras (mínimo 1)")

        self.txt_act_obs = QLineEdit()
        self.txt_act_obs.setPlaceholderText("Observaciones (opcional): qué se hizo, quién participó…")
        self.txt_act_obs.editingFinished.connect(lambda: self.txt_act_obs.setText(format_title_case(self.txt_act_obs.text())))

        self.btn_add_act = QPushButton()
        self.btn_add_act.setCursor(Qt.PointingHandCursor)
        self.btn_add_act.clicked.connect(self.agregar_actividad)
        self._estilo_boton_agregar(self.btn_add_act, "#8b5cf6", editando=False)

        self.btn_cancelar_edit_act = QPushButton(TEXTO_CANCELAR_EDICION)
        self._estilo_boton_cancelar(self.btn_cancelar_edit_act)
        self.btn_cancelar_edit_act.setCursor(Qt.PointingHandCursor)
        self.btn_cancelar_edit_act.clicked.connect(self._cancelar_edicion_act)
        self.btn_cancelar_edit_act.setVisible(False)

        self.lbl_act_mes = QLabel("Mes")
        self.lbl_act_cat = QLabel("Categoría")
        self.lbl_act_nom = QLabel("Actividad")
        self.lbl_act_responsable = QLabel("Responsable")
        self.lbl_act_part = QLabel("Participantes")
        self.lbl_act_horas = QLabel("Duración (horas)")
        self.lbl_act_obs = QLabel("Observaciones")

        # Mes, Responsable y Duración solo existen desde septiembre 2026 (ver _aplicar_formulario_act)
        self._cel_act_mes = self._campo_formulario(self.lbl_act_mes, self.combo_act_mes, ancho=190)
        self._cel_act_responsable = self._campo_formulario(self.lbl_act_responsable, self.combo_act_responsable, ancho=250)
        self._cel_act_horas = self._campo_formulario(self.lbl_act_horas, self.spin_act_horas, ancho=150)
        self.form_box_act = self._crear_caja_formulario([
            self._fila_formulario([
                (self._cel_act_mes, 0),
                (self._campo_formulario(self.lbl_act_cat, self.combo_act_categoria, ancho=350,
                                        extra=self.btn_gestion_cat_act), 0),
                (self._campo_formulario(self.lbl_act_nom, self.txt_act_nombre), 1),
                (self._cel_act_responsable, 0)]),
            self._fila_formulario([
                (self._campo_formulario(self.lbl_act_part, self.spin_act_part, ancho=190), 0),
                (self._cel_act_horas, 0),
                (self._campo_formulario(self.lbl_act_obs, self.txt_act_obs), 1),
                (self._celda_agregar(self.btn_add_act, self.btn_cancelar_edit_act), 0)])])
        # lo que antes era el rótulo de la pestaña ahora acompaña al formulario
        self.form_box_act.setToolTip("Otras actividades realizadas en la Infoplaza: reuniones, tardes de cine, "
                                     "ferias, giras médicas, etc. No capacitaciones ni cursos.")
        layout.addWidget(self.form_box_act)
        layout.addWidget(self._chips["actividades"])

        self.table_act = QTableWidget()
        self.table_act.setItemDelegate(self._delegado_falta)
        self._act_cols = {}
        self._act_usa_2027 = None
        self._configurar_tabla_act(self._periodo_usa_reglas_2027())
        self.table_act.verticalHeader().setVisible(False)
        self.table_act.verticalHeader().setDefaultSectionSize(40)
        self.table_act.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_act.itemChanged.connect(self._on_table_act_item_changed)
        self.table_act.doubleClicked.connect(self._on_table_act_double_clicked)

        self.edit_row_act_idx = None
        self._llenar_combo_meses_act()
        self._aplicar_formulario_act(self._periodo_usa_reglas_2027())

        layout.addWidget(self.table_act)
        return widget

    # --- Actividades: modo por período (Metas 2027) ---

    HORAS_POR_DEFECTO_ACT = 1

    def _col_act(self, clave: str) -> Optional[int]:
        """Índice de columna de la tabla de actividades para `clave` (None si no existe en este período)."""
        return self._act_cols.get(clave)

    def _participantes_por_defecto_act(self) -> int:
        """Participantes que trae el formulario: 5 desde septiembre 2026, 0 como siempre antes."""
        return metas2027_reglas.PARTICIPANTES_POR_DEFECTO if self._periodo_usa_reglas_2027() else 0

    def _llenar_combo_meses_act(self):
        """Meses del cuatrimestre seleccionado en el combo de actividades."""
        self.combo_act_mes.clear()
        for m in MESES_CUATRIMESTRE.get(self.current_cuatrimestre, []):
            self.combo_act_mes.addItem(m)

    def _configurar_tabla_act(self, usa_2027: bool):
        """Define columnas y anchos de la tabla de actividades; hasta agosto 2026 son las 5 de siempre."""
        columnas = columnas_actividades(usa_2027)
        self._act_usa_2027 = usa_2027
        self._act_cols = {clave: i for i, (clave, _) in enumerate(columnas)}
        self.table_act.setColumnCount(len(columnas))
        self.table_act.setHorizontalHeaderLabels([titulo for _, titulo in columnas])
        header = self.table_act.horizontalHeader()
        modos = {
            "mes": (QHeaderView.Fixed, ancho_columna_mes()), "categoria": (QHeaderView.ResizeToContents, None),
            "actividad": (QHeaderView.Stretch, None), "responsable": (QHeaderView.ResizeToContents, None),
            "participantes": (QHeaderView.Fixed, 140), "horas": (QHeaderView.Fixed, ancho_columna_falta(130)),
            "puntos": (QHeaderView.Fixed, 105), "observaciones": (QHeaderView.Stretch, None),
            "accion": (QHeaderView.Fixed, 125),
        }
        for clave, idx in self._act_cols.items():
            modo, ancho = modos[clave]
            header.setSectionResizeMode(idx, modo)
            if ancho:
                self.table_act.setColumnWidth(idx, ancho)

    def _restablecer_formulario_act(self):
        """Deja el formulario de actividades en blanco, con los valores por defecto del período."""
        self.combo_act_categoria.setCurrentIndex(0)
        self.txt_act_nombre.clear()
        self.spin_act_part.setValue(self._participantes_por_defecto_act())
        self.txt_act_obs.clear()
        self.combo_act_responsable.setCurrentIndex(0)
        self.spin_act_horas.setValue(self.HORAS_POR_DEFECTO_ACT)
        if self.combo_act_mes.currentIndex() < 0 and self.combo_act_mes.count():
            self.combo_act_mes.setCurrentIndex(0)

    def _aplicar_formulario_act(self, usa_2027: bool):
        """Muestra u oculta Mes, Responsable y Duración según el período y restablece el formulario."""
        for widget in (self.lbl_act_mes, self.combo_act_mes, self.lbl_act_responsable,
                       self.combo_act_responsable, self.lbl_act_horas, self.spin_act_horas,
                       self._cel_act_mes, self._cel_act_responsable, self._cel_act_horas):
            widget.setVisible(usa_2027)
        self._restablecer_formulario_act()

    def _on_periodo_actividades(self):
        """Al cambiar el período: cancela ediciones y ajusta columnas y formulario.

        Las categorías las recarga `_on_periodo_capacitaciones` (cargar_catalogos_categorias llena ambos combos).
        """
        usa_2027 = self._periodo_usa_reglas_2027()
        if getattr(self, 'edit_row_act_idx', None) is not None:
            self._cancelar_edicion_act()
        if usa_2027 != self._act_usa_2027:
            self._updating_table_act = True
            try:
                self.table_act.setRowCount(0)
                self._configurar_tabla_act(usa_2027)
            finally:
                self._updating_table_act = False
        self._aplicar_formulario_act(usa_2027)


    # --- Cursos Virtuales (Metas 2027) ---

    COLOR_CV = "#0ea5e9"
    COLOR_CV_HOVER = "#0284c7"

    def _crear_tab_cursos_virtuales(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setSpacing(10)

        self.tira_cursos_virtuales = self._crear_tira("virtuales")
        layout.addWidget(self.tira_cursos_virtuales)

        self.combo_cv_mes = QComboBox()

        self.combo_cv_categoria = QComboBox()
        self.combo_cv_categoria.addItem("-- Seleccionar Categoría --")
        for nombre in metas2027_reglas.CATEGORIAS_CAPACITACION:
            self.combo_cv_categoria.addItem(nombre)

        self.txt_cv_curso = QLineEdit()
        self.txt_cv_curso.setPlaceholderText("Nombre del curso completado")
        self.txt_cv_curso.editingFinished.connect(lambda: self.txt_cv_curso.setText(format_title_case(self.txt_cv_curso.text())))

        self.combo_cv_plataforma = QComboBox()
        self.combo_cv_plataforma.addItem("Seleccione…")
        for nombre in metas2027_reglas.PLATAFORMAS_VIRTUALES:
            self.combo_cv_plataforma.addItem(nombre)

        self.spin_cv_horas = SpinHorasEnteras(maximo=1000)
        self.spin_cv_horas.usar_minimo_uno(True)
        self.spin_cv_horas.setToolTip("Horas del curso, enteras (mínimo 1)")

        self.combo_cv_participante = QComboBox()
        self.combo_cv_participante.addItem("Seleccione…")
        for opcion in metas2027_reglas.PARTICIPANTE_VIRTUAL_OPCIONES:
            self.combo_cv_participante.addItem(opcion)
        self.combo_cv_participante.setToolTip("Quién completó el curso")

        self.btn_add_cv = QPushButton()
        self.btn_add_cv.setCursor(Qt.PointingHandCursor)
        self.btn_add_cv.clicked.connect(self.agregar_curso_virtual)

        self.btn_cancelar_edit_cv = QPushButton(TEXTO_CANCELAR_EDICION)
        self._estilo_boton_cancelar(self.btn_cancelar_edit_cv)
        self.btn_cancelar_edit_cv.setCursor(Qt.PointingHandCursor)
        self.btn_cancelar_edit_cv.clicked.connect(self._cancelar_edicion_cv)
        self.btn_cancelar_edit_cv.setVisible(False)

        self.lbl_cv_mes = QLabel("Mes")
        self.lbl_cv_cat = QLabel("Categoría")
        self.lbl_cv_curso = QLabel("Curso")
        self.lbl_cv_plat = QLabel("Plataforma")
        self.lbl_cv_horas = QLabel("Horas")
        self.lbl_cv_part = QLabel("Participante")

        self.form_box_cv = self._crear_caja_formulario([
            self._fila_formulario([
                (self._campo_formulario(self.lbl_cv_mes, self.combo_cv_mes, ancho=190), 0),
                (self._campo_formulario(self.lbl_cv_cat, self.combo_cv_categoria, ancho=350), 0),
                (self._campo_formulario(self.lbl_cv_curso, self.txt_cv_curso), 1)]),
            self._fila_formulario([
                (self._campo_formulario(self.lbl_cv_plat, self.combo_cv_plataforma), 1),
                (self._campo_formulario(self.lbl_cv_horas, self.spin_cv_horas, ancho=150), 0),
                (self._campo_formulario(self.lbl_cv_part, self.combo_cv_participante), 1),
                (self._celda_agregar(self.btn_add_cv, self.btn_cancelar_edit_cv), 0)])])
        self.form_box_cv.setToolTip("Cursos Virtuales: cada curso completado en una plataforma virtual por un "
                                    "usuario de la Infoplaza o por el Dinamizador (sin certificado por ahora).")
        layout.addWidget(self.form_box_cv)
        layout.addWidget(self._chips["virtuales"])

        self.table_cv = QTableWidget()
        self.table_cv.setItemDelegate(self._delegado_falta)
        columnas = columnas_cursos_virtuales()
        self._cv_cols = {clave: i for i, (clave, _) in enumerate(columnas)}
        self.table_cv.setColumnCount(len(columnas))
        self.table_cv.setHorizontalHeaderLabels([titulo for _, titulo in columnas])
        header = self.table_cv.horizontalHeader()
        modos = {
            "mes": (QHeaderView.Fixed, ancho_columna_mes()), "categoria": (QHeaderView.ResizeToContents, None),
            "curso": (QHeaderView.Stretch, None), "plataforma": (QHeaderView.ResizeToContents, None),
            "participante": (QHeaderView.ResizeToContents, None),
            "horas": (QHeaderView.Fixed, ancho_columna_falta(80)),
            "puntos": (QHeaderView.Fixed, 105), "accion": (QHeaderView.Fixed, 125),
        }
        for clave, idx in self._cv_cols.items():
            modo, ancho = modos[clave]
            header.setSectionResizeMode(idx, modo)
            if ancho:
                self.table_cv.setColumnWidth(idx, ancho)
        self.table_cv.verticalHeader().setVisible(False)
        self.table_cv.verticalHeader().setDefaultSectionSize(40)
        self.table_cv.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table_cv.doubleClicked.connect(self._on_table_cv_double_clicked)
        layout.addWidget(self.table_cv)

        self.edit_row_cv_idx = None
        self._estilo_boton_agregar_cv(editando=False)
        self._llenar_combo_meses_cv()
        self._restablecer_formulario_cv()
        return widget

    def _estilo_boton_agregar_cv(self, editando: bool):
        self._estilo_boton_agregar(self.btn_add_cv, self.COLOR_CV, editando)

    def _llenar_combo_meses_cv(self):
        """Meses del cuatrimestre seleccionado en el combo de cursos virtuales."""
        self.combo_cv_mes.clear()
        for m in MESES_CUATRIMESTRE.get(self.current_cuatrimestre, []):
            self.combo_cv_mes.addItem(m)

    def _restablecer_formulario_cv(self):
        """Deja el formulario de cursos virtuales en blanco (el mes se conserva)."""
        self.combo_cv_categoria.setCurrentIndex(0)
        self.txt_cv_curso.clear()
        self.combo_cv_plataforma.setCurrentIndex(0)
        self.spin_cv_horas.setValue(metas2027_reglas.HORAS_MINIMAS)
        self.combo_cv_participante.setCurrentIndex(0)
        if self.combo_cv_mes.currentIndex() < 0 and self.combo_cv_mes.count():
            self.combo_cv_mes.setCurrentIndex(0)

    def _on_periodo_cursos_virtuales(self):
        """Al cambiar el período: cancela la edición, vacía la tabla y muestra la pestaña solo desde septiembre 2026."""
        if getattr(self, 'edit_row_cv_idx', None) is not None:
            self._cancelar_edicion_cv()
        self.table_cv.setRowCount(0)
        self._llenar_combo_meses_cv()
        self._restablecer_formulario_cv()
        self.tabs.setTabVisible(self.tabs.indexOf(self.tab_cursos_virtuales), self._periodo_usa_reglas_2027())

    def _recopilar_cursos_virtuales(self) -> Optional[List[Dict[str, Any]]]:
        """Cursos a guardar; None antes de septiembre 2026 para no tocar lo que haya guardado."""
        if not self._periodo_usa_reglas_2027():
            return None
        return self.obtener_cursos_virtuales_de_tabla()

    def render_cursos_virtuales_tabla(self, cursos: List[Dict[str, Any]]):
        col = self._cv_cols
        color_normal = QColor("#f8fafc") if self.is_dark_mode else QColor("#0f172a")
        color_aviso = QColor("#fbbf24") if self.is_dark_mode else QColor("#b45309")
        self.table_cv.setRowCount(0)
        for cv in cursos:
            try:
                horas = float(cv.get('horas'))
            except (TypeError, ValueError):
                horas = None
            registro = {
                "mes": format_title_case(cv.get('mes')) or None,
                "categoria": _formatear_categoria(cv.get('categoria', '')),
                "curso": format_title_case(cv.get('curso', '')),
                "plataforma": str(cv.get('plataforma') or '').strip() or None,
                "horas": horas,
                "participante": str(cv.get('participante') or '').strip() or None,
                "observaciones": format_title_case(cv.get('observaciones') or ''),
            }
            row = self.table_cv.rowCount()
            self.table_cv.insertRow(row)
            total_pts, desglose_pts = puntos_meta_curso_virtual(registro)
            textos = {
                "mes": texto_o_falta(registro["mes"]),
                "categoria": etiqueta_categoria_tabla(registro["categoria"], True),
                "curso": registro["curso"],
                "plataforma": texto_o_falta(registro["plataforma"]),
                "participante": texto_o_falta(registro["participante"]),
                "horas": texto_horas_actividad(horas),
                "puntos": str(total_pts),
            }
            for clave, texto in textos.items():
                item = QTableWidgetItem(texto)
                falta = texto == TEXTO_IMPARTE_FALTANTE or (clave == "categoria" and es_categoria_anterior(registro["categoria"]))
                item.setForeground(color_aviso if falta else color_normal)
                item.setData(ROL_FALTA, True if falta else None)
                if registro["observaciones"]:
                    item.setToolTip(f"Obs: {registro['observaciones']}")
                if falta:
                    item.setToolTip(TOOLTIP_CATEGORIA_ANTERIOR if clave == "categoria" else TOOLTIP_CAMPO_ACTIVIDAD_FALTANTE)
                if clave in ("horas", "puntos"):
                    item.setTextAlignment(Qt.AlignCenter)
                if clave == "puntos":
                    item.setForeground(QColor("#38bdf8") if self.is_dark_mode else QColor("#0284c7"))
                    fuente = item.font()
                    fuente.setBold(True)
                    item.setFont(fuente)
                    item.setToolTip(desglose_pts)
                if clave == "mes":
                    item.setData(ROL_CV_REGISTRO, registro)
                self.table_cv.setItem(row, col[clave], item)

            btn_edit = QPushButton("Edit")
            btn_edit.setToolTip("Editar este curso virtual")
            btn_edit.setCursor(Qt.PointingHandCursor)
            btn_edit.setStyleSheet(f"""
                QPushButton {{ background-color: {self.COLOR_CV}; color: white; font-weight: bold; font-size: 11px;
                              border: none; border-radius: 4px; padding: 3px 8px; }}
                QPushButton:hover {{ background-color: {self.COLOR_CV_HOVER}; }}
            """)
            btn_edit.clicked.connect(lambda _, r=row: self._on_table_cv_double_clicked(self.table_cv.model().index(r, col["curso"])))

            btn_del = QPushButton("✕")
            btn_del.setToolTip("Eliminar este curso virtual")
            btn_del.setCursor(Qt.PointingHandCursor)
            btn_del.setStyleSheet(f"""
                QPushButton {{ background-color: transparent; color: {"#64748b" if self.is_dark_mode else "#94a3b8"};
                              font-weight: bold; font-size: 14px; border: none; border-radius: 4px; padding: 2px 8px; }}
                QPushButton:hover {{ background-color: {"#3b1118" if self.is_dark_mode else "#fee2e2"};
                                    color: {"#f87171" if self.is_dark_mode else "#dc2626"}; }}
            """)
            btn_del.clicked.connect(lambda _, r=row: self.eliminar_curso_virtual(r))

            btn_container = QWidget()
            btn_layout = QHBoxLayout(btn_container)
            btn_layout.setContentsMargins(0, 0, 0, 0)
            btn_layout.setAlignment(Qt.AlignCenter)
            btn_layout.setSpacing(4)
            btn_layout.addWidget(btn_edit)
            btn_layout.addWidget(btn_del)
            self.table_cv.setCellWidget(row, col["accion"], btn_container)
        self._bloquear_celdas(self.table_cv, self._periodo_solo_lectura())
        self._refrescar_tira("virtuales")

    def obtener_cursos_virtuales_de_tabla(self) -> List[Dict[str, Any]]:
        """Registros reales de la tabla (guardados en la celda de mes al renderizar)."""
        cursos = []
        for r in range(self.table_cv.rowCount()):
            item = self.table_cv.item(r, self._cv_cols["mes"])
            registro = item.data(ROL_CV_REGISTRO) if item is not None else None
            if registro:
                cursos.append(dict(registro))
        return cursos

    def agregar_curso_virtual(self):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return
        mes = self.combo_cv_mes.currentText() if self.combo_cv_mes.currentIndex() >= 0 else None
        categoria = self.combo_cv_categoria.currentText() if self.combo_cv_categoria.currentIndex() > 0 else None
        curso = format_title_case(self.txt_cv_curso.text())
        plataforma = self.combo_cv_plataforma.currentText() if self.combo_cv_plataforma.currentIndex() > 0 else None
        horas = float(self.spin_cv_horas.value())
        participante = self.combo_cv_participante.currentText() if self.combo_cv_participante.currentIndex() > 0 else None

        error = validar_curso_virtual(mes, categoria, curso, plataforma, horas, participante)
        if error:
            QMessageBox.warning(self, "Datos incompletos", error)
            return

        cursos = self.obtener_cursos_virtuales_de_tabla()
        fila = self.edit_row_cv_idx
        observaciones = cursos[fila].get("observaciones", "") if fila is not None and 0 <= fila < len(cursos) else ""
        nuevo = {"mes": mes, "categoria": categoria, "curso": curso, "plataforma": plataforma,
                 "horas": horas, "participante": participante, "observaciones": observaciones}
        self._ajustar_filtro_tras_guardar("virtuales", nuevo)
        if fila is not None and 0 <= fila < len(cursos):
            cursos[fila] = nuevo
        else:
            cursos.append(nuevo)
        if fila is not None:
            self._cancelar_edicion_cv()

        self.render_cursos_virtuales_tabla(cursos)
        self._restablecer_formulario_cv()
        self.auto_sync_guardar_local_y_cloud()

    def _on_table_cv_double_clicked(self, index):
        if self._rechazar_si_solo_lectura():
            return
        row = index.row()
        cursos = self.obtener_cursos_virtuales_de_tabla()
        if not 0 <= row < len(cursos):
            return
        cv = cursos[row]
        self.combo_cv_mes.setCurrentIndex(self.combo_cv_mes.findText(str(cv.get("mes") or ""), Qt.MatchFixedString))
        idx_cat = self.combo_cv_categoria.findText(str(cv.get("categoria") or ""), Qt.MatchFixedString)
        self.combo_cv_categoria.setCurrentIndex(max(idx_cat, 0))
        self.txt_cv_curso.setText(cv.get("curso", ""))
        idx_plat = self.combo_cv_plataforma.findText(str(cv.get("plataforma") or ""), Qt.MatchFixedString)
        self.combo_cv_plataforma.setCurrentIndex(max(idx_plat, 0))
        self.spin_cv_horas.setValue(float(cv["horas"]) if cv.get("horas") is not None else 0)
        idx_part = self.combo_cv_participante.findText(str(cv.get("participante") or ""), Qt.MatchFixedString)
        self.combo_cv_participante.setCurrentIndex(max(idx_part, 0))

        self.edit_row_cv_idx = row
        self._estilo_boton_agregar_cv(editando=True)
        self.btn_cancelar_edit_cv.setVisible(True)
        self.txt_cv_curso.setFocus()

    def _cancelar_edicion_cv(self):
        self.edit_row_cv_idx = None
        self._estilo_boton_agregar_cv(editando=False)
        self.btn_cancelar_edit_cv.setVisible(False)
        self._restablecer_formulario_cv()

    def eliminar_curso_virtual(self, row_idx: int):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return
        cursos = self.obtener_cursos_virtuales_de_tabla()
        if 0 <= row_idx < len(cursos):
            nombre = cursos[row_idx].get('curso') or 'este curso'
            if self._confirmar_eliminacion("Confirmar eliminación", f"¿Estás seguro de que deseas eliminar el curso virtual:\n\n'{nombre}'?"):
                if self.edit_row_cv_idx is not None:
                    self._cancelar_edicion_cv()
                cursos.pop(row_idx)
                self.render_cursos_virtuales_tabla(cursos)
                self.auto_sync_guardar_local_y_cloud()

    def _crear_tab_rendimiento(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("background: transparent; border: none;")

        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(15)

        # 1. Tarjetas de KPIs Superiores (Hombres, Mujeres, Total Visitas)
        self.kpi_layout = QHBoxLayout()
        self.kpi_layout.setSpacing(15)

        self.kpi_hombres = self._crear_kpi_card("Masculino", "0", "Visitas en el cuatrimestre")
        self.kpi_mujeres = self._crear_kpi_card("Femenino", "0", "Visitas en el cuatrimestre")
        self.kpi_total_visitas = self._crear_kpi_card("TOTAL VISITAS", "0", "Acumulado cuatrimestral")
        self.kpi_cumplimiento = self._crear_kpi_card("Cumplimiento 30%", "0.00%", "💻 0 PCs (Meta 30%: 0)")

        self.kpi_layout.addWidget(self.kpi_hombres)
        self.kpi_layout.addWidget(self.kpi_mujeres)
        self.kpi_layout.addWidget(self.kpi_total_visitas)
        self.kpi_layout.addWidget(self.kpi_cumplimiento)

        layout.addLayout(self.kpi_layout)

        # 2. Cuadro Estadístico de Visitas por Mes
        self.group_visitas_mes = QGroupBox("📅 Resumen de Visitas por Mes")
        self.group_visitas_mes.setObjectName("GroupTable")
        group_visitas_layout = QVBoxLayout(self.group_visitas_mes)
        group_visitas_layout.setContentsMargins(12, 6, 12, 12)

        self.table_visitas_mes = QTableWidget()
        cols_visitas = [
            "MES", "Masculino", "Femenino", "Primaria", "Secundaria", 
            "Universitarios", "Docentes", "Tercera Edad", "Público General", "TOTAL USUARIOS"
        ]
        self.table_visitas_mes.setColumnCount(len(cols_visitas))
        self.table_visitas_mes.setHorizontalHeaderLabels(cols_visitas)
        self.table_visitas_mes.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_visitas_mes.verticalHeader().setVisible(False)
        self.table_visitas_mes.verticalHeader().setDefaultSectionSize(40)
        self.table_visitas_mes.setMinimumHeight(255)
        self.table_visitas_mes.setEditTriggers(QTableWidget.NoEditTriggers)

        group_visitas_layout.addWidget(self.table_visitas_mes)
        layout.addWidget(self.group_visitas_mes)

        # 3. Estadística y Cumplimiento Mensual
        self.group_rend = QGroupBox("📊 Estadística y Cumplimiento Mensual")
        self.group_rend.setObjectName("GroupTable")
        group_rend_layout = QVBoxLayout(self.group_rend)
        group_rend_layout.setContentsMargins(12, 10, 12, 12)

        self.lbl_rendimiento_subtitulo = QLabel("Rendimiento Mensual vs Meta, según <span style='background-color: #0369a1; color: #ffffff; padding: 3px 9px; border-radius: 6px; font-weight: bold;'>💻 6 computadoras</span> para usuarios en la Infoplaza:")
        self.lbl_rendimiento_subtitulo.setTextFormat(Qt.RichText)
        self.lbl_rendimiento_subtitulo.setStyleSheet("font-size: 14px; font-weight: bold; margin-bottom: 6px;")
        group_rend_layout.addWidget(self.lbl_rendimiento_subtitulo)

        self.table_rendimiento = QTableWidget()
        self.table_rendimiento.setColumnCount(5)
        self.table_rendimiento.setHorizontalHeaderLabels(["MES", "Visitas Logradas", "Meta del Mes", "% Cumplimiento", "Estado"])
        self.table_rendimiento.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table_rendimiento.verticalHeader().setVisible(False)
        self.table_rendimiento.verticalHeader().setDefaultSectionSize(40)
        self.table_rendimiento.setMinimumHeight(255)
        self.table_rendimiento.setEditTriggers(QTableWidget.NoEditTriggers)

        group_rend_layout.addWidget(self.table_rendimiento)
        layout.addWidget(self.group_rend)

        scroll.setWidget(widget)
        return scroll

    def _capitalizar_obs_generales_live(self):
        pass  # Evitar mover el cursor mientras escribe en QTextEdit

    def _crear_kpi_card(self, titulo: str, valor: str, subtitulo: str) -> QFrame:
        card = QFrame()
        card.setObjectName("KpiCard")
        l = QVBoxLayout(card)
        l.setContentsMargins(14, 12, 14, 12)
        l.setSpacing(4)

        lbl_t = QLabel(titulo)
        lbl_t.setStyleSheet("font-size: 14px; font-weight: bold;")
        lbl_v = QLabel(valor)
        lbl_v.setStyleSheet("color: #0284c7; font-size: 26px; font-weight: bold;")
        lbl_s = QLabel(subtitulo)
        lbl_s.setStyleSheet("font-size: 14px; font-weight: 600;")

        l.addWidget(lbl_t)
        l.addWidget(lbl_v)
        l.addWidget(lbl_s)

        card.lbl_t = lbl_t
        card.lbl_val = lbl_v
        card.lbl_sub = lbl_s
        return card

    def update_theme(self, is_dark: bool):
        """Actualiza todos los colores, tablas, cards y fuentes dinámicamente según Modo Claro/Oscuro."""
        self.is_dark_mode = is_dark

        # Paleta de colores
        bg_card = "#1e293b" if is_dark else "#ffffff"
        border_card = "#334155" if is_dark else "#cbd5e1"
        text_main = "#f8fafc" if is_dark else "#0f172a"
        text_sub = "#94a3b8" if is_dark else "#475569"
        input_bg = "#0f172a" if is_dark else "#ffffff"
        input_fg = "#f8fafc" if is_dark else "#1e293b"
        input_border = "#334155" if is_dark else "#cbd5e1"
        table_bg = "#0f172a" if is_dark else "#ffffff"
        table_header_bg = "#1e293b" if is_dark else "#f1f5f9"
        table_header_fg = "#38bdf8" if is_dark else "#0284c7"
        table_grid = "#334155" if is_dark else "#e2e8f0"
        
        # 1. Header Card
        if hasattr(self, 'header_card'):
            self.header_card.setStyleSheet(f"""
                QFrame#HeaderCard {{
                    background-color: {bg_card};
                    border: 1px solid {border_card};
                    border-radius: 10px;
                    padding: 0px;
                }}
            """)
        self.actualizar_encabezado_titulo()
        
        # Controles del encabezado: letra de 14 px y 38 px de alto, como los campos de los formularios
        form_borde = "#5b6f8f" if is_dark else "#94a3b8"
        flecha_spin = "#a3b3ca" if is_dark else "#475569"
        style_filtro = f"""
            QSpinBox, QComboBox {{
                font-size: 14px;
                font-weight: 600;
                padding: 0px 12px;
                border: 1px solid {form_borde};
                border-radius: 8px;
                background-color: {input_bg};
                color: {input_fg};
            }}
            QSpinBox:focus, QComboBox:focus {{ border: 1px solid {"#7dd3fc" if is_dark else "#0284c7"}; }}
            {estilo_flechas_spin(flecha_spin, form_borde)}
            {estilo_flecha_combo(flecha_spin)}
            QSpinBox {{ padding-right: 4px; }}   /* los botones ya restan su ancho al texto: sin doble reserva */
        """
        self.spin_anio.setStyleSheet(style_filtro)
        self.combo_cuat.setStyleSheet(style_filtro)
        self.spin_pcs.setStyleSheet(style_filtro)
        estilo_etiqueta = f"font-weight: 600; font-size: 14px; color: {text_main}; background: transparent;"
        self.lbl_anio.setStyleSheet(estilo_etiqueta)
        self.lbl_cuat.setStyleSheet(estilo_etiqueta)
        self.lbl_pcs.setStyleSheet(estilo_etiqueta)

        if hasattr(self, 'lbl_meta_badge'):
            badge_bg = "rgba(2, 132, 199, 0.15)" if is_dark else "#e0f2fe"
            badge_border = "#38bdf8" if is_dark else "#7dd3fc"
            badge_fg = "#38bdf8" if is_dark else "#0284c7"
            self.lbl_meta_badge.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {badge_fg}; background-color: {badge_bg}; padding: 0px 10px; border-radius: 8px; border: 1px solid {badge_border};")

        if hasattr(self, 'chk_modo_prueba'):
            self.chk_modo_prueba.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {text_main};")

        if hasattr(self, 'btn_pdf'):
            self.btn_pdf.setStyleSheet("""
                QPushButton {
                    background-color: #059669; 
                    color: white; 
                    font-weight: 700; 
                    padding: 0px 16px; 
                    border-radius: 8px; 
                    font-size: 14px;
                    border: 1px solid #059669;
                }
                QPushButton:hover {
                    background-color: #047857;
                    border-color: #047857;
                }
                QPushButton:pressed {
                    background-color: #065f46;
                    border-color: #065f46;
                }
            """)

        # 2. Pestañas (QTabBar)
        tab_bg_unselected = "#0f172a" if is_dark else "#f8fafc"
        tab_bg_selected = "#1e293b" if is_dark else "#ffffff"
        tab_text_selected = "#38bdf8" if is_dark else "#0284c7"
        tab_border = "#334155" if is_dark else "#cbd5e1"
        self.tabs.setStyleSheet(f"""
            QTabWidget::pane {{
                border: 1px solid {tab_border};
                background: {bg_card};
                border-radius: 8px;
            }}
            QTabBar::tab {{
                font-size: 13px;
                font-weight: bold;
                padding: 7px 14px;
                background-color: {tab_bg_unselected};
                color: {text_sub};
                border: 1px solid {tab_border};
                border-bottom: none;
                border-top-left-radius: 8px;
                border-top-right-radius: 8px;
                margin-right: 3px;
            }}
            QTabBar::tab:selected {{
                background-color: {tab_bg_selected};
                color: {tab_text_selected};
                border-bottom: 3px solid #0284c7;
            }}
            QTabBar::tab:hover:!selected {{
                background-color: {tab_bg_selected};
                color: {text_main};
            }}
        """)

        # 3. Colores de las tarjetas KPI de Estadísticas
        val_color = "#38bdf8" if is_dark else "#0284c7"
        sub_color = "#cbd5e1" if is_dark else "#334155"

        # 4. GroupBoxes
        group_style = f"""
            QGroupBox {{
                font-weight: bold;
                font-size: 15px;
                color: {text_main};
                border: 1px solid {border_card};
                border-radius: 8px;
                margin-top: 22px;
                padding-top: 24px;
                background-color: {bg_card};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 14px;
                padding: 4px 16px;
                background-color: {bg_card};
                color: {text_main};
            }}
            QGroupBox#GroupTable {{
                font-weight: bold;
                font-size: 15px;
                color: {text_main};
                border: 1px solid {border_card};
                border-radius: 8px;
                margin-top: 16px;
                padding-top: 6px;
                background-color: {bg_card};
            }}
            QGroupBox#GroupTable::title {{
                subcontrol-origin: margin;
                subcontrol-position: top left;
                left: 14px;
                padding: 4px 16px;
                background-color: {bg_card};
                color: {text_main};
            }}
        """
        for g in [getattr(self, 'group_pcs', None), getattr(self, 'group_firmas', None), 
                  getattr(self, 'group_obs', None), getattr(self, 'group_rend', None),
                  getattr(self, 'group_visitas_mes', None)]:
            if g: g.setStyleSheet(group_style)

        # Cajas de los formularios de I., II. y Cursos Virtuales: sin título, mismo estilo en las tres
        form_style = f"""
            QGroupBox#FormBox {{
                background-color: {"#243247" if is_dark else "#f1f5f9"};
                border: 1px solid {border_card};
                border-radius: 10px;
                margin: 0px;
                padding: 0px;
            }}
        """
        for g in [getattr(self, 'form_box_cap', None), getattr(self, 'form_box_act', None),
                  getattr(self, 'form_box_cv', None)]:
            if g: g.setStyleSheet(form_style)

        # 5. Form Field Labels
        lbl_style = f"color: {text_main}; font-size: 13px;"
        if hasattr(self, 'lbl_srv_info'):
            self.lbl_srv_info.setStyleSheet(f"color: {text_main}; font-size: 14px;")
        for lbl in [getattr(self, 'lbl_asoc_nom', None), getattr(self, 'lbl_asoc_ced', None),
                    getattr(self, 'lbl_dinam_nom', None), getattr(self, 'lbl_dinam_ced', None)]:
            if lbl: lbl.setStyleSheet(lbl_style)

        # Etiquetas de los formularios (van encima de cada campo)
        lbl_form_style = f"color: {'#cdd8ea' if is_dark else '#334155'}; font-size: 13px; font-weight: 600; background: transparent;"
        for nombre in ('lbl_cap_mes', 'lbl_cap_cat', 'lbl_cap_tema', 'lbl_cap_imparte', 'lbl_cap_part', 'lbl_cap_hrs',
                       'lbl_cap_obs', 'lbl_act_mes', 'lbl_act_cat', 'lbl_act_nom', 'lbl_act_responsable',
                       'lbl_act_part', 'lbl_act_horas', 'lbl_act_obs', 'lbl_cv_mes', 'lbl_cv_cat', 'lbl_cv_curso',
                       'lbl_cv_plat', 'lbl_cv_horas', 'lbl_cv_part'):
            lbl = getattr(self, nombre, None)
            if lbl: lbl.setStyleSheet(lbl_form_style)

        if hasattr(self, 'lbl_firmas_note'):
            self.lbl_firmas_note.setStyleSheet(f"color: {text_sub}; font-size: 12px;")

        # Inputs Text / Spin / Combo
        input_style = f"""
            QLineEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
                background-color: {input_bg};
                color: {input_fg};
                border: 1px solid {input_border};
                border-radius: 6px;
                padding: 6px 10px;
                font-size: 13px;
            }}
            QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
                border: 1px solid #0284c7;
            }}
        """
        for inp in [getattr(self, 'txt_asociado_nombre', None), getattr(self, 'txt_asociado_cedula', None),
                    getattr(self, 'txt_dinamizador_nombre', None), getattr(self, 'txt_dinamizador_cedula', None),
                    getattr(self, 'txt_obs_generales', None)]:
            if inp: inp.setStyleSheet(input_style)

        # Campos de los formularios de I., II. y Cursos Virtuales: letra de 15 px y 38 px de alto
        form_borde = "#5b6f8f" if is_dark else "#94a3b8"
        flecha_spin = "#a3b3ca" if is_dark else "#475569"
        form_input_style = f"""
            QLineEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
                background-color: {input_bg};
                color: {input_fg};
                border: 1px solid {form_borde};
                border-radius: 8px;
                padding: 0px 12px;
                font-size: 15px;
            }}
            QTextEdit {{ padding: 7px 12px; }}
            QComboBox {{ font-weight: 600; }}
            {estilo_flechas_spin(flecha_spin, form_borde)}
            {estilo_flecha_combo(flecha_spin)}
            QLineEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
                border: 1px solid {"#7dd3fc" if is_dark else "#0284c7"};
            }}
        """
        for nombre in ('combo_cap_mes', 'combo_cap_categoria', 'combo_cap_tema', 'combo_cap_imparte', 'spin_cap_part',
                       'spin_cap_horas', 'txt_cap_obs', 'combo_act_mes', 'combo_act_categoria', 'txt_act_nombre',
                       'combo_act_responsable', 'spin_act_part', 'spin_act_horas', 'txt_act_obs', 'combo_cv_mes',
                       'combo_cv_categoria', 'txt_cv_curso', 'combo_cv_plataforma', 'spin_cv_horas',
                       'combo_cv_participante'):
            inp = getattr(self, nombre, None)
            if inp: inp.setStyleSheet(form_input_style)

        # 6. Tablas
        selection_bg = "rgba(2, 132, 199, 0.2)" if is_dark else "#e0f2fe"
        selection_fg = "#f8fafc" if is_dark else "#0369a1"

        table_style = f"""
            QTableWidget {{
                background-color: {table_bg};
                color: {text_main};
                gridline-color: {table_grid};
                border: 1px solid {border_card};
                border-radius: 6px;
                font-size: 14px;
            }}
            QHeaderView::section {{
                background-color: {table_header_bg};
                color: {table_header_fg};
                padding: 8px 12px;
                font-size: 14px;
                font-weight: bold;
                border: none;
                border-bottom: 2px solid {border_card};
            }}
            QTableWidget::item {{
                padding: 6px 8px;
                color: {text_main};
                border-bottom: 1px solid {table_grid};
            }}
            QTableWidget::item:selected {{
                background-color: {selection_bg};
                color: {selection_fg};
            }}
            QTableWidget::item:focus {{
                background-color: {selection_bg};
                outline: none;
            }}
            QTableWidget QLineEdit {{
                background-color: {input_bg};
                color: {input_fg};
                border: 2px solid #0284c7;
                border-radius: 4px;
                margin: -6px -8px;
                padding: 4px 6px;
                font-size: 14px;
                selection-background-color: #0284c7;
                selection-color: #ffffff;
            }}
        """
        for tbl in [self.table_cap, self.table_srv, self.table_act, getattr(self, 'table_cv', None), self.table_rendimiento, getattr(self, 'table_visitas_mes', None)]:
            if tbl:
                tbl.setStyleSheet(table_style)
                tbl.verticalHeader().setVisible(False)
                tbl.verticalHeader().setDefaultSectionSize(40)

        # «Falta completar»: el delegado resuelve el ámbar al pintar, así que basta con avisarle del tema
        self._delegado_falta.oscuro = is_dark
        for tbl in (self.table_cap, self.table_act, getattr(self, 'table_cv', None)):
            if tbl:
                tbl.viewport().update()

        # Re-aplicar estilización visual a los CheckBoxes de Servicios
        if hasattr(self, 'table_srv') and self.table_srv:
            for r in range(self.table_srv.rowCount()):
                cell_chk = self.table_srv.cellWidget(r, 0)
                chk = cell_chk.findChild(QCheckBox) if cell_chk else None
                if chk:
                    aplicar_estilo_checkbox_srv(chk, is_dark)

        # Estilo de Tarjetas KPI
        kpi_card_style = f"""
            QFrame#KpiCard {{
                background-color: {bg_card};
                border: 1.5px solid {border_card};
                border-radius: 10px;
                padding: 12px 14px;
            }}
        """
        for card in [getattr(self, 'kpi_hombres', None), getattr(self, 'kpi_mujeres', None), getattr(self, 'kpi_total_visitas', None), getattr(self, 'kpi_cumplimiento', None)]:
            if card:
                card.setStyleSheet(kpi_card_style)
                if hasattr(card, 'lbl_t'): card.lbl_t.setStyleSheet(f"font-size: 14px; font-weight: bold; color: {text_main};")
                if hasattr(card, 'lbl_val') and card != getattr(self, 'kpi_cumplimiento', None):
                    card.lbl_val.setStyleSheet(f"font-size: 26px; font-weight: bold; color: {val_color};")
                if hasattr(card, 'lbl_sub'): card.lbl_sub.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {sub_color};")

        # Subtítulo del rendimiento mensual (sin color propio quedaba oscuro sobre el fondo oscuro)
        if hasattr(self, 'lbl_rendimiento_subtitulo'):
            self.lbl_rendimiento_subtitulo.setStyleSheet(
                f"font-size: 14px; font-weight: bold; color: {text_main}; margin-bottom: 6px;")

        # 7. Banner de Anexos
        if hasattr(self, 'banner_anexos'):
            banner_bg = "rgba(245, 158, 11, 0.1)" if is_dark else "#fffbeb"
            self.banner_anexos.setStyleSheet(f"""
                QFrame {{
                    background-color: {banner_bg};
                    border: 1px solid #f59e0b;
                    border-radius: 8px;
                    padding: 10px;
                }}
            """)
        if hasattr(self, 'lbl_anexos_note'):
            self.lbl_anexos_note.setStyleSheet(f"font-size: 12px; color: {text_main};")

        for tira in getattr(self, '_tiras', {}).values():
            tira.set_dark(is_dark)
        for chip in getattr(self, '_chips', {}).values():
            chip.set_dark(is_dark)

        # Refrescar tablas y sub-módulos
        self.actualizar_cuadro_visitas()
        self.actualizar_tarjeta_rendimiento()
        if hasattr(self, 'tab_infoplazas') and self.tab_infoplazas:
            self.tab_infoplazas.update_theme(is_dark)
        if hasattr(self, 'tab_regionales') and self.tab_regionales:
            self.tab_regionales.update_theme(is_dark)

    # =========================================================================
    # LÓGICA DE CARGA, EVENTOS Y NAVEGACIÓN
    # =========================================================================

    def cargar_datos_infoplaza(self):
        """
        Extrae el número de Infoplaza usando la misma jerarquía que el Dashboard:
          1. current_username (ya resuelto por ADA_Nova desde Access)
          2. Fallback: caché SQLite local — registros_ventas_cache, igual que UserLoaderThread
        """
        username = None

        # --- PRIMARIO: variable ya resuelta por el hilo de Access ---
        if hasattr(self.main_app, 'current_username') and self.main_app.current_username:
            estados_invalidos = ["Esperando Sincronización...", "Cargando...", "Sin datos", "Error", "--"]
            if not any(e in self.main_app.current_username for e in estados_invalidos):
                username = self.main_app.current_username

        # --- FALLBACK: misma consulta SQL que UserLoaderThread usa cuando Access no responde ---
        if not username:
            try:
                rows = db.execute_query(
                    "SELECT username FROM registros_ventas_cache ORDER BY datetime DESC LIMIT 1"
                )
                if rows:
                    candidate = str(rows[0]['username']).strip()
                    if candidate and candidate not in ["Esperando Sincronización...", "ERROR_LOAD", ""]:
                        username = candidate
            except Exception:
                pass

        # --- Extraer el número numérico del username (ej: "273@infoplazas.org.pa" → "273") ---
        if username:
            match = re.match(r'^(\d+)', username)
            if match:
                self.infoplaza_id = match.group(1)

        if not self.infoplaza_id:
            self.infoplaza_id = None  # No asumir número; se mostrará vacío en la UI

        self.actualizar_combo_meses()
        
        # Intentar obtener info de Supabase
        if not self.infoplaza_id:
            self.actualizar_encabezado_titulo()
            self.cargar_informe_actual()
            return

        try:
            num = int(self.infoplaza_id)
            info, err = supabase_manager.get_infoplaza(num)
            if info:
                self.infoplaza_info = info
                if info.get('cant_computadoras'):
                    self.spin_pcs.setValue(int(info.get('cant_computadoras')))
                if info.get('asociado_nombre'):
                    self.txt_asociado_nombre.setText(format_title_case(info.get('asociado_nombre')))
                if info.get('asociado_cedula'):
                    self.txt_asociado_cedula.setText(str(info.get('asociado_cedula')).strip().upper())
                if info.get('dinamizador_nombre'):
                    self.txt_dinamizador_nombre.setText(format_title_case(info.get('dinamizador_nombre')))
                if info.get('dinamizador_cedula'):
                    self.txt_dinamizador_cedula.setText(str(info.get('dinamizador_cedula')).strip().upper())
        except Exception as e:
            pass

        self.actualizar_encabezado_titulo()
        self.cargar_informe_actual()

    def actualizar_combo_meses(self):
        """Actualiza el combo de meses según el cuatrimestre seleccionado."""
        self.combo_cap_mes.clear()
        meses = MESES_CUATRIMESTRE.get(self.current_cuatrimestre, [])
        for m in meses:
            self.combo_cap_mes.addItem(m)
        if hasattr(self, 'combo_act_mes'):
            self._llenar_combo_meses_act()

    def actualizar_encabezado_titulo(self):
        """Actualiza el nombre de la Infoplaza del encabezado: «613 - El Carate»; la ubicación va en su tooltip."""
        is_dark = getattr(self, 'is_dark_mode', False)
        text_main = "#f8fafc" if is_dark else "#0f172a"
        text_sub = "#94a3b8" if is_dark else "#64748b"

        num = self.infoplaza_id or ""
        nombre = ""
        ubicacion = ""

        if self.infoplaza_info and isinstance(self.infoplaza_info, dict):
            num = str(self.infoplaza_info.get('numero') or num)
            nombre = self.infoplaza_info.get('nombre') or ''
            dist = self.infoplaza_info.get('distrito') or ''
            prov = self.infoplaza_info.get('provincia') or ''
            ubicacion = ", ".join(parte for parte in (dist, prov) if parte)

        if num and nombre:
            linea_1_main = f"{num} - {nombre}"
        elif num:
            linea_1_main = f"Infoplaza #{num}"
        elif nombre:
            linea_1_main = nombre
        else:
            linea_1_main = "Catálogo Infoplazas"

        if hasattr(self, 'lbl_titulo'):
            self.lbl_titulo.setText(
                f'<span style="font-size: 18px; font-weight: bold; color: {text_main};">{linea_1_main}</span>')
            self.lbl_titulo.setToolTip(ubicacion)

        # Sin Infoplaza cargada se conserva la indicación de siempre, al lado del nombre
        if hasattr(self, 'lbl_infoplaza_info'):
            self.lbl_infoplaza_info.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {text_sub};")
            self.lbl_infoplaza_info.setText("(Carga primero la base de datos)")
            self.lbl_infoplaza_info.setVisible(not self.infoplaza_id)

    def on_periodo_changed(self):
        """Se activa al cambiar Año o Cuatrimestre."""
        self.current_anio = self.spin_anio.value()
        self.current_cuatrimestre = self.combo_cuat.currentData()
        for clave in CLAVES_PESTANA:
            self._filtros[clave] = None
        self._on_periodo_actividades()
        self._on_periodo_cursos_virtuales()
        self._on_periodo_capacitaciones()
        self.actualizar_combo_meses()
        self.actualizar_encabezado_titulo()
        self.cargar_informe_actual()
        self._aplicar_modo_solo_lectura()
        self._actualizar_tiras()
        if hasattr(self, 'tab_infoplazas') and self.tab_infoplazas:
            self.tab_infoplazas._on_periodo_changed()
        if hasattr(self, 'tab_regionales') and self.tab_regionales:
            self.tab_regionales._on_periodo_changed()

    def on_pcs_changed(self, value: int):
        """Sincroniza la cantidad de computadoras con el Dashboard principal en tiempo real (espejo) con respuesta instantánea."""
        # 1. Actualización instantánea del badge Meta Mensual (0ms)
        if hasattr(self, 'lbl_meta_badge'):
            self.lbl_meta_badge.setText(f"Meta Mensual: {value * 48}")

        # 2. Actualización instantánea del rendimiento cuatrimestral
        self.actualizar_tarjeta_rendimiento()

        # 3. Sincronizar en espejo con el Dashboard principal sin bucles
        if self.main_app and hasattr(self.main_app, 'spin_computadoras') and self.main_app.spin_computadoras:
            if self.main_app.spin_computadoras.value() != value:
                self.main_app.spin_computadoras.blockSignals(True)
                self.main_app.spin_computadoras.setValue(value)
                self.main_app.spin_computadoras.blockSignals(False)
                if hasattr(self.main_app, 'actualizar_meta'):
                    self.main_app.actualizar_meta()

        # 4. Guardar en SQLite local y sincronizar a Supabase en segundo plano
        self.auto_sync_guardar_local_y_cloud()

    def _limpiar_interfaz_completa(self):
        """Limpia a blanco todos los campos del formulario, tablas e indicadores antes de cargar una nueva Infoplaza."""
        self._updating_table_cap = True
        self._updating_table_srv = True
        self._updating_table_act = True
        try:
            if hasattr(self, 'spin_pcs'): self.spin_pcs.setValue(6)
            if hasattr(self, 'txt_asociado_nombre'): self.txt_asociado_nombre.clear()
            if hasattr(self, 'txt_asociado_cedula'): self.txt_asociado_cedula.clear()
            if hasattr(self, 'txt_dinamizador_nombre'): self.txt_dinamizador_nombre.clear()
            if hasattr(self, 'txt_dinamizador_cedula'): self.txt_dinamizador_cedula.clear()
            if hasattr(self, 'txt_obs_generales'): self.txt_obs_generales.clear()

            if hasattr(self, 'combo_cap_tema'): self.combo_cap_tema.clear()
            if hasattr(self, 'txt_cap_obs'): self.txt_cap_obs.clear()
            if hasattr(self, 'txt_act_nombre'): self.txt_act_nombre.clear()
            if hasattr(self, 'txt_act_obs'): self.txt_act_obs.clear()
            if hasattr(self, 'spin_act_part'): self.spin_act_part.setValue(self._participantes_por_defecto_act())

            if hasattr(self, 'table_cap'): self.table_cap.setRowCount(0)
            if hasattr(self, 'table_srv'): self.table_srv.setRowCount(0)
            if hasattr(self, 'table_act'): self.table_act.setRowCount(0)
            if hasattr(self, 'table_cv'): self.table_cv.setRowCount(0)
            if hasattr(self, 'table_visitas_mes'): self.table_visitas_mes.setRowCount(0)
            if hasattr(self, 'table_rendimiento'): self.table_rendimiento.setRowCount(0)

            if hasattr(self, 'kpi_hombres') and self.kpi_hombres and hasattr(self.kpi_hombres, 'lbl_val'): self.kpi_hombres.lbl_val.setText("0")
            if hasattr(self, 'kpi_mujeres') and self.kpi_mujeres and hasattr(self.kpi_mujeres, 'lbl_val'): self.kpi_mujeres.lbl_val.setText("0")
            if hasattr(self, 'kpi_total_visitas') and self.kpi_total_visitas and hasattr(self.kpi_total_visitas, 'lbl_val'): self.kpi_total_visitas.lbl_val.setText("0")
            if hasattr(self, 'kpi_cumplimiento') and self.kpi_cumplimiento and hasattr(self.kpi_cumplimiento, 'lbl_val'): self.kpi_cumplimiento.lbl_val.setText("0.00%")
        finally:
            self._updating_table_cap = False
            self._updating_table_srv = False
            self._updating_table_act = False
        # las tablas quedaron vacías: sin filtros y con las barras en cero
        for clave in CLAVES_PESTANA:
            self._filtros[clave] = None
            self._actualizar_vista(clave, [])

    def refresh_infoplaza(self):
        """
        Llamado desde ADA_Nova._on_user_loaded cuando el hilo de Access termina
        o cuando la BD activa cambia. Resetea la UI a blanco y fuerza la descarga desde Supabase (testigo) y Access.

        La descarga corre en un QThread (`InformeCuatrimestralRefreshThread`): esta llamada vuelve enseguida y el
        resultado se aplica en el hilo de la interfaz. Si ya hay un refresco en curso, el último pedido gana.
        """
        if self._refresco_activo:
            self._refresco_repetir = True
            return
        self._iniciar_refresco()

    def _iniciar_refresco(self):
        self.infoplaza_id = None
        self.infoplaza_info = {}
        self._resolver_infoplaza_id()

        if not self.infoplaza_id:
            # un repetido que ya no encuentra Infoplaza: nada se está cargando, las subidas no quedan bloqueadas
            self._is_pulling_from_cloud = False
            self.actualizar_encabezado_titulo()
            self._limpiar_interfaz_completa()
            return

        # al dejar la página en blanco, spin_pcs -> on_pcs_changed recalcularía el rendimiento: no hay nada que
        # leer todavía (las visitas llegan con el resultado), así que no se relee SQLite en la interfaz
        self._visitas_precalculadas = None
        try:
            self._preparar_carga_informe()
        finally:
            self._visitas_precalculadas = _SIN_PRECALCULAR
        self.actualizar_encabezado_titulo()
        if hasattr(self, 'lbl_infoplaza_info'):
            self.lbl_infoplaza_info.setText("(Cargando informe…)")
            self.lbl_infoplaza_info.setVisible(True)

        hilo = InformeCuatrimestralRefreshThread(
            str(self.infoplaza_id), self.current_anio, self.current_cuatrimestre,
            visitas=self._obtener_dataframe_visitas)
        _HILOS_REFRESCO_VIVOS.add(hilo)
        hilo.datos_listos.connect(self._on_refresco_listo)
        hilo.finished.connect(self._on_refresco_hilo_terminado_de(hilo))
        hilo.finished.connect(lambda h=hilo: _liberar_hilo_refresco(h))
        self._refresco_activo = True
        self._refresco_hilos.append(hilo)
        hilo.start()

    def _on_refresco_listo(self, infoplaza: str, anio: int, cuatrimestre: int, resultado):
        """Aplica en el hilo de la interfaz lo que trajo el hilo; un resultado viejo se descarta y se vuelve a pedir."""
        self._refresco_activo = False
        repetir, self._refresco_repetir = self._refresco_repetir, False
        vigente = (not repetir and str(self.infoplaza_id or "") == infoplaza
                   and (self.current_anio, self.current_cuatrimestre) == (anio, cuatrimestre))
        if not vigente:
            # otro pedido (u otro período) llegó mientras tanto: el último gana
            self._iniciar_refresco()
            return
        try:
            if resultado.get("info"):
                self.infoplaza_info = resultado["info"]
            # también tras un error: el encabezado queda como con la carga síncrona (nombre, sin «Cargando»)
            self.actualizar_encabezado_titulo()
            if resultado.get("error"):
                print(f"[INFORME_REFRESH_WARN] Error cargando el informe en segundo plano: {resultado['error']}")
                return
            self._aplicar_datos_informe(resultado)
        except Exception:
            traceback.print_exc()
        finally:
            # LIBERAR BANDERA DE BLOQUEO DE SUBIDAS
            self._is_pulling_from_cloud = False

    def _on_refresco_hilo_terminado_de(self, hilo):
        def terminado():
            if hilo in self._refresco_hilos:
                self._refresco_hilos.remove(hilo)
        return terminado

    def esperar_refresco(self, timeout_ms: int = 30000) -> bool:
        """Espera (procesando eventos) a que no quede ningún refresco en curso; True si terminó a tiempo.

        Sirve para cerrar ordenadamente y para las pruebas: un QThread no puede destruirse mientras corre.
        """
        limite = time.monotonic() + timeout_ms / 1000.0
        while self._refresco_activo or self._refresco_hilos:
            for hilo in list(self._refresco_hilos):
                hilo.wait(20)
            QApplication.processEvents()
            if time.monotonic() > limite:
                return False
        return True

    def _resolver_infoplaza_id(self):
        """
        Extrae el número de Infoplaza usando la misma jerarquía que el Dashboard:
          1. current_username (ya resuelto por ADA_Nova desde Access)
          2. Fallback: caché SQLite local — registros_ventas_cache, igual que UserLoaderThread
        """
        username = None

        if hasattr(self.main_app, 'current_username') and self.main_app.current_username:
            estados_invalidos = ["Esperando Sincronización...", "Cargando...", "Sin datos", "Error", "--"]
            if not any(e in self.main_app.current_username for e in estados_invalidos):
                username = self.main_app.current_username

        if not username:
            try:
                rows = db.execute_query(
                    "SELECT username FROM registros_ventas_cache ORDER BY datetime DESC LIMIT 1"
                )
                if rows:
                    candidate = str(rows[0]['username']).strip()
                    if candidate and candidate not in ["Esperando Sincronización...", "ERROR_LOAD", ""]:
                        username = candidate
            except Exception:
                pass

        if username:
            match = re.search(r'(\d+)', username)
            if match:
                self.infoplaza_id = match.group(1)

        if not self.infoplaza_id:
            self.infoplaza_id = None

        self.actualizar_combo_meses()

    def cargar_datos_infoplaza(self, force_cloud_pull: bool = False):
        """Carga síncrona (en el hilo de la interfaz): resuelve la Infoplaza, su catálogo y el informe actual."""
        self._resolver_infoplaza_id()

        if not self.infoplaza_id:
            self.actualizar_encabezado_titulo()
            self._limpiar_interfaz_completa()
            return

        try:
            num = int(self.infoplaza_id)
            info, err = supabase_manager.get_infoplaza(num)
            if info and not err:
                self.infoplaza_info = info
        except Exception:
            pass

        self.actualizar_encabezado_titulo()
        self.cargar_informe_actual(force_cloud_pull=force_cloud_pull)

    def _preparar_carga_informe(self):
        """Antes de cargar un informe: bloquea las subidas a Supabase, envía lo pendiente y deja la UI en blanco."""
        # 1. BLOQUEAR ABSOLUTAMENTE CUALQUIER PUSH A SUPABASE MIENTRAS DURE LA DESCARGA/CONMUTACIÓN
        self._is_pulling_from_cloud = True
        # Una edición aún no enviada se sube ahora a SU período antes de cambiar de informe
        if self.debounce_sync_timer.isActive():
            self.debounce_sync_timer.stop()
            self._ejecutar_sincronizacion_background()
        self._limpiar_interfaz_completa()

    def cargar_informe_actual(self, force_cloud_pull: bool = False):
        """Carga datos desde Supabase (si force_cloud_pull=True por cambio de BD) o desde SQLite local."""
        if not self.infoplaza_id:
            return

        self._preparar_carga_informe()

        try:
            datos = traer_datos_informe(self.infoplaza_id, self.current_anio, self.current_cuatrimestre,
                                        force_cloud_pull, getattr(self, 'infoplaza_info', None))
            self._aplicar_datos_informe(datos)
        finally:
            # LIBERAR BANDERA DE BLOQUEO DE SUBIDAS
            self._is_pulling_from_cloud = False

    def _aplicar_datos_informe(self, datos: Dict[str, Any]):
        """Pinta en la interfaz lo que devolvió `traer_datos_informe` (siempre en el hilo de la interfaz)."""
        # las visitas ya vienen calculadas del hilo: las llamadas anidadas (spin_pcs -> on_pcs_changed -> rendimiento)
        # y las dos tablas de visitas las reutilizan en vez de releer SQLite y recorrer pandas en la interfaz
        self._visitas_precalculadas = datos.get("df_visitas", _SIN_PRECALCULAR)
        try:
            self._pintar_informe(datos)
        finally:
            self._visitas_precalculadas = _SIN_PRECALCULAR

    def _pintar_informe(self, datos: Dict[str, Any]):
        if datos.get("sin_conexion"):
            # Notificar al usuario solo UNA vez por sesión (evitar dialog duplicado)
            if not getattr(self, '_offline_notificado', False):
                self._offline_notificado = True
                QMessageBox.information(
                    self,
                    "Modo Sin Conexión",
                    "⚠️ No hay conexión con la base de datos central.\n\n"
                    "Se trabajará con los datos locales disponibles.\n"
                    "Los cambios se sincronizarán cuando se recupere la conexión."
                )

        data_local = datos["data_local"]
        header = data_local.get('header')
        caps = data_local.get('capacitaciones', [])
        srvs = data_local.get('servicios', [])
        acts = data_local.get('otras_actividades', [])

        # 1. Pestaña Firma y Observaciones
        if header:
            if header.get('cant_computadoras'): self.spin_pcs.setValue(header.get('cant_computadoras'))
            if header.get('asociado_nombre'): self.txt_asociado_nombre.setText(format_title_case(header.get('asociado_nombre')))
            if header.get('asociado_cedula'): self.txt_asociado_cedula.setText(str(header.get('asociado_cedula')).strip().upper())
            if header.get('dinamizador_nombre'): self.txt_dinamizador_nombre.setText(format_title_case(header.get('dinamizador_nombre')))
            if header.get('dinamizador_cedula'): self.txt_dinamizador_cedula.setText(str(header.get('dinamizador_cedula')).strip().upper())
            self.txt_obs_generales.setText(format_title_case(header.get('observaciones_generales', '')))

        # Fallback al Catálogo Maestro de la Infoplaza (Supabase) si los campos están vacíos
        info_maestra = datos.get("info_maestra")
        if info_maestra and not getattr(self, 'infoplaza_info', None):
            self.infoplaza_info = info_maestra

        if info_maestra:
            if not self.txt_asociado_nombre.text().strip() and info_maestra.get('asociado_nombre'):
                self.txt_asociado_nombre.setText(format_title_case(info_maestra.get('asociado_nombre')))
            if not self.txt_asociado_cedula.text().strip() and info_maestra.get('asociado_cedula'):
                self.txt_asociado_cedula.setText(str(info_maestra.get('asociado_cedula')).strip().upper())
            if not self.txt_dinamizador_nombre.text().strip() and info_maestra.get('dinamizador_nombre'):
                self.txt_dinamizador_nombre.setText(format_title_case(info_maestra.get('dinamizador_nombre')))
            if not self.txt_dinamizador_cedula.text().strip() and info_maestra.get('dinamizador_cedula'):
                self.txt_dinamizador_cedula.setText(str(info_maestra.get('dinamizador_cedula')).strip().upper())

        # PC del período: si este período aún no tiene su número propio, arrancar con el
        # último número real registrado en un período anterior; el catálogo es el respaldo.
        if not (header and header.get('cant_computadoras')):
            pc_previo = datos.get("pc_previo")
            if pc_previo:
                self.spin_pcs.setValue(pc_previo)
            elif info_maestra and info_maestra.get('cant_computadoras'):
                try:
                    self.spin_pcs.setValue(int(info_maestra.get('cant_computadoras')))
                except Exception:
                    pass

        # 2. Pestaña Capacitaciones
        self.render_capacitaciones_tabla(caps)

        # 3. Pestaña Servicios
        if not srvs:
            srvs = [{"servicio_nombre": s_name, "ofrecido": True, "es_personalizado": False, "observaciones": ""} for s_name in DEFAULT_SERVICIOS]
        self.render_servicios_tabla(srvs)

        # 4. Pestaña Otras Actividades
        self.render_actividades_tabla(acts)

        # Cursos Virtuales (Metas 2027)
        if self._periodo_usa_reglas_2027():
            self.render_cursos_virtuales_tabla(data_local.get('cursos_virtuales') or [])

        # Tira de meses (Metas 2027): al cargar el informe se piden los otros cuatrimestres
        self._actualizar_tiras(solicitar=True)

        # 5. Pestaña Estadística y Cumplimiento (Recalcular con la nueva BD de Access)
        self.actualizar_cuadro_visitas()
        self.actualizar_tarjeta_rendimiento()

    # =========================================================================
    # RENDERIZADO Y OPERACIONES DE TABLAS
    # =========================================================================

    def _confirmar_eliminacion(self, titulo: str, mensaje: str) -> bool:
        """Muestra una ventana de confirmación adaptada al tema claro/oscuro actual."""
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(f"A.D.A. - {titulo}")
        msg_box.setText(mensaje)
        msg_box.setIcon(QMessageBox.Question)
        
        btn_si = msg_box.addButton("Sí, eliminar", QMessageBox.YesRole)
        btn_no = msg_box.addButton("Cancelar", QMessageBox.NoRole)
        msg_box.setDefaultButton(btn_no)

        is_dark = getattr(self, 'is_dark_mode', True)
        bg_color = "#0f172a" if is_dark else "#ffffff"
        text_color = "#f8fafc" if is_dark else "#0f172a"
        btn_bg = "#1e293b" if is_dark else "#f1f5f9"
        btn_fg = "#f8fafc" if is_dark else "#0f172a"
        btn_border = "#475569" if is_dark else "#cbd5e1"

        msg_box.setStyleSheet(f"""
            QMessageBox {{
                background-color: {bg_color};
                color: {text_color};
            }}
            QMessageBox QLabel {{
                color: {text_color};
                font-size: 13px;
                font-weight: 500;
            }}
            QPushButton {{
                background-color: {btn_bg};
                color: {btn_fg};
                border: 1px solid {btn_border};
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: bold;
                min-width: 90px;
            }}
            QPushButton:hover {{
                background-color: #0284c7;
                color: white;
                border-color: #0284c7;
            }}
        """)
        btn_si.setStyleSheet("""
            QPushButton {
                background-color: #dc2626;
                color: white;
                border: 1px solid #b91c1c;
                border-radius: 6px;
                padding: 6px 14px;
                font-size: 12px;
                font-weight: bold;
                min-width: 90px;
            }
            QPushButton:hover {
                background-color: #b91c1c;
                color: white;
            }
        """)

        msg_box.exec_()
        return msg_box.clickedButton() == btn_si

    def render_capacitaciones_tabla(self, capacitaciones: List[Dict[str, Any]]):
        self._updating_table_cap = True
        self.table_cap.blockSignals(True)
        try:
            usa_2027 = self._periodo_usa_reglas_2027()
            if usa_2027 != self._cap_usa_2027:
                self._configurar_tabla_cap(usa_2027)
                self._aplicar_formulario_cap(usa_2027)
            col = self._cap_cols
            self.table_cap.setRowCount(0)
            color_aviso = QColor("#fbbf24") if self.is_dark_mode else QColor("#b45309")

            for cap in capacitaciones:
                row = self.table_cap.rowCount()
                self.table_cap.insertRow(row)

                m = format_title_case(cap.get('mes', ''))
                c = _formatear_categoria(cap.get('categoria', '')) if usa_2027 else format_title_case(cap.get('categoria', ''))
                t = format_title_case(cap.get('tema', ''))
                p = int(cap.get('participantes', 0))
                h = float(cap.get('horas', 0))
                o = format_title_case(cap.get('observaciones', ''))

                imparte_real = str(cap.get('imparte')).strip() if cap.get('imparte') else None

                item_m = QTableWidgetItem(m)
                item_c = QTableWidgetItem(etiqueta_categoria_tabla(c, usa_2027))
                item_t = QTableWidgetItem(t)
                item_p = QTableWidgetItem(str(p))
                item_h = QTableWidgetItem(str(h))
                item_o = QTableWidgetItem(o)

                # Valores reales de la fila: la celda puede mostrar texto marcado («categoría anterior»)
                # y «Imparte» viaja aunque el período no tenga esa columna.
                item_c.setData(ROL_CATEGORIA_REAL, c)
                item_m.setData(ROL_IMPARTE_REAL, imparte_real)

                item_p.setTextAlignment(Qt.AlignCenter)
                item_h.setTextAlignment(Qt.AlignCenter)

                if self.is_dark_mode:
                    item_m.setForeground(QColor("#f8fafc"))
                    item_c.setForeground(QColor("#38bdf8"))
                    item_t.setForeground(QColor("#f8fafc"))
                    item_p.setForeground(QColor("#38bdf8"))
                    item_h.setForeground(QColor("#38bdf8"))
                    item_o.setForeground(QColor("#cbd5e1"))
                else:
                    item_m.setForeground(QColor("#0f172a"))
                    item_c.setForeground(QColor("#0284c7"))
                    item_t.setForeground(QColor("#0f172a"))
                    item_p.setForeground(QColor("#0284c7"))
                    item_h.setForeground(QColor("#0284c7"))
                    item_o.setForeground(QColor("#475569"))

                tip_cap = "Doble clic en la celda para editar este campo especifico"
                item_m.setToolTip(tip_cap)
                item_c.setToolTip(tip_cap)
                item_t.setToolTip(tip_cap)
                item_p.setToolTip(tip_cap)
                item_h.setToolTip(tip_cap)
                item_o.setToolTip(tip_cap)

                self.table_cap.setItem(row, col["mes"], item_m)
                self.table_cap.setItem(row, col["categoria"], item_c)
                self.table_cap.setItem(row, col["tema"], item_t)
                self.table_cap.setItem(row, col["participantes"], item_p)
                self.table_cap.setItem(row, col["horas"], item_h)
                self.table_cap.setItem(row, col["observaciones"], item_o)

                if usa_2027:
                    item_i = QTableWidgetItem(texto_imparte(imparte_real))
                    item_i.setForeground(QColor("#f8fafc") if self.is_dark_mode else QColor("#0f172a"))
                    item_i.setToolTip(tip_cap)
                    if imparte_real is None:
                        item_i.setForeground(color_aviso)
                        item_i.setData(ROL_FALTA, True)
                        item_i.setToolTip(TOOLTIP_IMPARTE_FALTANTE)
                    total_pts, desglose_pts = puntos_meta_capacitacion(
                        {"categoria": c, "horas": h, "imparte": imparte_real})
                    item_pts = QTableWidgetItem(str(total_pts))
                    item_pts.setTextAlignment(Qt.AlignCenter)
                    item_pts.setForeground(QColor("#38bdf8") if self.is_dark_mode else QColor("#0284c7"))
                    fuente_pts = item_pts.font()
                    fuente_pts.setBold(True)
                    item_pts.setFont(fuente_pts)
                    item_pts.setToolTip(desglose_pts)
                    self.table_cap.setItem(row, col["imparte"], item_i)
                    self.table_cap.setItem(row, col["puntos"], item_pts)
                    if es_categoria_anterior(c):
                        item_c.setForeground(color_aviso)
                        item_c.setData(ROL_FALTA, True)
                        item_c.setToolTip(TOOLTIP_CATEGORIA_ANTERIOR)

                # Botón Edit
                btn_edit = QPushButton("Edit")
                btn_edit.setToolTip("Editar esta capacitación")
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {"#0284c7" if self.is_dark_mode else "#0284c7"};
                        color: white;
                        font-weight: bold;
                        font-size: 11px;
                        border: none;
                        border-radius: 4px;
                        padding: 3px 8px;
                    }}
                    QPushButton:hover {{
                        background-color: {"#0369a1" if self.is_dark_mode else "#0369a1"};
                    }}
                """)
                btn_edit.clicked.connect(lambda _, r=row: self._on_table_cap_double_clicked(self.table_cap.model().index(r, self._cap_cols["tema"])))

                # Botón de Eliminar (Sutil e intuitivo)
                btn_del = QPushButton("✕")
                btn_del.setToolTip("Eliminar esta capacitación")
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        color: {"#64748b" if self.is_dark_mode else "#94a3b8"};
                        font-weight: bold;
                        font-size: 14px;
                        border: none;
                        border-radius: 4px;
                        padding: 2px 8px;
                    }}
                    QPushButton:hover {{
                        background-color: {"#3b1118" if self.is_dark_mode else "#fee2e2"};
                        color: {"#f87171" if self.is_dark_mode else "#dc2626"};
                    }}
                """)
                btn_del.clicked.connect(lambda _, r=row: self.eliminar_capacitacion(r))

                btn_container = QWidget()
                btn_layout = QHBoxLayout(btn_container)
                btn_layout.setContentsMargins(0, 0, 0, 0)
                btn_layout.setAlignment(Qt.AlignCenter)
                btn_layout.setSpacing(4)
                btn_layout.addWidget(btn_edit)
                btn_layout.addWidget(btn_del)

                self.table_cap.setCellWidget(row, col["accion"], btn_container)

        finally:
            self.table_cap.blockSignals(False)
            self._updating_table_cap = False
        self._bloquear_celdas(self.table_cap, self._periodo_solo_lectura())
        self._refrescar_tira("capacitaciones")

    def _on_table_cap_item_changed(self, item: QTableWidgetItem):
        if getattr(self, '_updating_table_cap', False):
            return
        
        col = item.column()
        text = item.text().strip()

        self._updating_table_cap = True
        try:
            c_part = self._col_cap("participantes")
            c_hrs = self._col_cap("horas")
            if col in (self._col_cap("mes"), self._col_cap("tema"), self._col_cap("observaciones")) or (
                    col == self._col_cap("categoria") and not self._cap_usa_2027):
                formatted = format_title_case(text)
                if formatted != text:
                    item.setText(formatted)
            elif col == c_part:  # Participantes
                try:
                    val = int(text)
                    if val < 0: val = 0
                    item.setText(str(val))
                except ValueError:
                    item.setText("0")
            elif col == c_hrs:  # Horas
                try:
                    val = float(text)
                    if val < 0: val = 0.0
                    item.setText(f"{val:.1f}")
                except ValueError:
                    item.setText("0.0")

            # Recalcular los totales de la barra
            self._refrescar_tira("capacitaciones")

            self.auto_sync_guardar_local_y_cloud()
        finally:
            self._updating_table_cap = False

    def _verificar_descarga_en_curso(self) -> bool:
        """Verifica si hay una descarga o conmutación inicial activa desde Supabase."""
        if getattr(self, '_is_pulling_from_cloud', False):
            QMessageBox.information(
                self,
                "Sincronización en Curso",
                "ℹ️ Espere un momento, sincronizando con base de datos central."
            )
            return True
        return False

    def agregar_capacitacion(self):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return

        cat_idx = self.combo_cap_categoria.currentIndex()
        cat = self.combo_cap_categoria.currentText().strip()
        if cat_idx <= 0 or not cat or cat == "-- Seleccionar Categoría --":
            QMessageBox.warning(self, "Selección Obligatoria", "Por favor seleccione una categoría obligatoria para la capacitación.")
            return

        tema = format_title_case(self.combo_cap_tema.text())
        if not tema:
            QMessageBox.warning(self, "Atención", "Por favor ingrese el tema de la capacitación.")
            return

        mes = self.combo_cap_mes.currentText()
        part = self.spin_cap_part.value()
        usa_2027 = self._periodo_usa_reglas_2027()
        imparte = None
        if usa_2027:
            # Metas 2027: «Imparte» obligatorio y duración mínima de 1 hora
            imparte = self.combo_cap_imparte.currentText() if self.combo_cap_imparte.currentIndex() > 0 else None
            error = validar_capacitacion_2027(imparte, self.spin_cap_horas.value())
            if error:
                QMessageBox.warning(self, "Datos incompletos", error)
                return
            horas = float(self.spin_cap_horas.value())
        else:
            horas = int(self.spin_cap_horas.value())
        obs = format_title_case(self.txt_cap_obs.toPlainText().strip() if hasattr(self.txt_cap_obs, 'toPlainText') else self.txt_cap_obs.text().strip())

        caps = self.obtener_capacitaciones_de_tabla()
        
        nuevo_dato = {
            "mes": mes,
            "categoria": cat,
            "tema": tema,
            "participantes": part,
            "horas": horas,
            "observaciones": obs,
            "imparte": imparte
        }
        if not usa_2027 and getattr(self, 'edit_row_cap_idx', None) is not None:
            # Períodos anteriores no muestran «Imparte»: se conserva el valor que ya tuviera el registro.
            fila = self.edit_row_cap_idx
            if 0 <= fila < len(caps):
                nuevo_dato["imparte"] = caps[fila].get("imparte")
        self._ajustar_filtro_tras_guardar("capacitaciones", nuevo_dato)

        if getattr(self, 'edit_row_cap_idx', None) is not None:
            # Modo actualización
            row = self.edit_row_cap_idx
            if 0 <= row < len(caps):
                caps[row] = nuevo_dato
            self.edit_row_cap_idx = None
            self._estilo_boton_agregar(self.btn_add_cap, "#10b981", editando=False)
            self.btn_cancelar_edit_cap.setVisible(False)
        else:
            # Modo agregar
            caps.append(nuevo_dato)

        meses_orden = {
            "enero": 1, "febrero": 2, "marzo": 3, "abril": 4,
            "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
            "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12
        }
        caps.sort(key=lambda x: meses_orden.get(str(x.get("mes", "")).strip().lower(), 99))

        self.render_capacitaciones_tabla(caps)

        self.combo_cap_categoria.setCurrentIndex(0)
        self.combo_cap_imparte.setCurrentIndex(0)
        self.combo_cap_tema.clear()
        self.spin_cap_part.setValue(5)
        self.txt_cap_obs.clear()
        self.auto_sync_guardar_local_y_cloud()

    def _on_table_cap_double_clicked(self, index):
        if self._rechazar_si_solo_lectura():
            return
        row = index.row()
        caps = self.obtener_capacitaciones_de_tabla()
        if 0 <= row < len(caps):
            cap = caps[row]

            # Mes
            mes = cap.get("mes", "")
            idx = self.combo_cap_mes.findText(mes, Qt.MatchFixedString | Qt.MatchCaseSensitive)
            if idx < 0:
                idx = self.combo_cap_mes.findText(mes, Qt.MatchFixedString)
            if idx >= 0:
                self.combo_cap_mes.setCurrentIndex(idx)

            # Categoría
            cat = cap.get("categoria", "")
            idx = self.combo_cap_categoria.findText(cat, Qt.MatchFixedString | Qt.MatchCaseSensitive)
            if idx < 0:
                idx = self.combo_cap_categoria.findText(cat, Qt.MatchFixedString)
            if idx >= 0:
                self.combo_cap_categoria.setCurrentIndex(idx)
            elif self._periodo_usa_reglas_2027():
                # Categoría anterior (no oficial): hay que elegir una nueva
                self.combo_cap_categoria.setCurrentIndex(0)

            # Imparte (solo períodos 2027): si falta, queda en el texto guía para obligar a completarlo
            if self._periodo_usa_reglas_2027():
                idx_imp = self.combo_cap_imparte.findText(str(cap.get("imparte") or ""), Qt.MatchFixedString)
                self.combo_cap_imparte.setCurrentIndex(idx_imp if idx_imp > 0 else 0)

            # Resto de campos
            self.combo_cap_tema.setText(cap.get("tema", ""))
            self.spin_cap_part.setValue(int(cap.get("participantes", 0)))
            if self._periodo_usa_reglas_2027():
                self.spin_cap_horas.setValue(float(cap.get("horas", 0)))
            else:
                self.spin_cap_horas.setValue(int(float(cap.get("horas", 0))))
            self.txt_cap_obs.setText(cap.get("observaciones", ""))

            # Cambiar a modo edición
            self.edit_row_cap_idx = row
            self._estilo_boton_agregar(self.btn_add_cap, "#10b981", editando=True)
            self.btn_cancelar_edit_cap.setVisible(True)

            # Scroll al formulario y foco específico al campo donde se hizo doble clic
            col = index.column() if hasattr(index, 'column') else self._col_cap("tema")
            clave = next((k for k, i in self._cap_cols.items() if i == col), "tema")
            if clave == "mes":
                self.combo_cap_mes.setFocus()
            elif clave == "categoria":
                self.combo_cap_categoria.setFocus()
            elif clave == "tema":
                self.combo_cap_tema.setFocus()
                if hasattr(self.combo_cap_tema, 'selectAll'):
                    self.combo_cap_tema.selectAll()
            elif clave == "imparte":
                self.combo_cap_imparte.setFocus()
            elif clave == "participantes":
                self.spin_cap_part.setFocus()
                self.spin_cap_part.selectAll()
            elif clave == "horas":
                self.spin_cap_horas.setFocus()
                self.spin_cap_horas.selectAll()
            elif clave == "observaciones":
                self.txt_cap_obs.setFocus()
                self.txt_cap_obs.selectAll()
            else:
                self.combo_cap_tema.setFocus()

    def _cancelar_edicion_cap(self):
        """Cancela el modo edición y vuelve al modo agregar."""
        self.edit_row_cap_idx = None
        self._estilo_boton_agregar(self.btn_add_cap, "#10b981", editando=False)
        self.btn_cancelar_edit_cap.setVisible(False)
        self.combo_cap_categoria.setCurrentIndex(0)
        self.combo_cap_imparte.setCurrentIndex(0)
        self.combo_cap_tema.clear()
        self.txt_cap_obs.clear()


    def _on_tab_changed(self, index: int):
        """Al cambiar de pestaña, cancela silenciosamente cualquier edición activa y sincroniza catálogo si corresponde."""
        idx_cap = self.tabs.indexOf(self.tab_capacitaciones)
        idx_act = self.tabs.indexOf(self.tab_actividades)

        # Los filtros de la barra se borran al cambiar de pestaña: al volver se muestra todo
        self._limpiar_filtros()

        # Si salimos de la pestaña de Capacitaciones y hay edición activa → cancelar
        if index != idx_cap and getattr(self, 'edit_row_cap_idx', None) is not None:
            self._cancelar_edicion_cap()

        # Si salimos de la pestaña de Actividades y hay edición activa → cancelar
        if index != idx_act and getattr(self, 'edit_row_act_idx', None) is not None:
            self._cancelar_edicion_act()

        if (index != self.tabs.indexOf(self.tab_cursos_virtuales)
                and getattr(self, 'edit_row_cv_idx', None) is not None):
            self._cancelar_edicion_cv()

        # Si entramos a la pestaña de Catálogo de Infoplazas → sincronizar período actual
        if hasattr(self, 'tab_infoplazas') and self.tab_infoplazas and index == self.tabs.indexOf(self.tab_infoplazas):
            self.tab_infoplazas._on_periodo_changed()

        # Si entramos a la pestaña de Consolidado Regional → sincronizar período actual
        if hasattr(self, 'tab_regionales') and self.tab_regionales and index == self.tabs.indexOf(self.tab_regionales):
            self.tab_regionales._on_periodo_changed()


    def eliminar_capacitacion(self, row_idx: int):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return

        caps = self.obtener_capacitaciones_de_tabla()
        if 0 <= row_idx < len(caps):
            tema = caps[row_idx].get('tema', 'esta actividad')
            if self._confirmar_eliminacion("Confirmar eliminación", f"¿Estás seguro de que deseas eliminar la actividad de capacitación:\n\n'{tema}'?"):
                caps.pop(row_idx)
                self.render_capacitaciones_tabla(caps)
                self.auto_sync_guardar_local_y_cloud()

    def obtener_capacitaciones_de_tabla(self) -> List[Dict[str, Any]]:
        """Lee la tabla por clave de columna (los índices cambian entre períodos) y devuelve los datos reales."""
        usa_2027 = self._cap_usa_2027
        col = self._cap_cols
        caps = []
        for r in range(self.table_cap.rowCount()):
            def texto(clave):
                it = self.table_cap.item(r, col[clave])
                return it.text() if it else ""
            it_cat = self.table_cap.item(r, col["categoria"])
            it_mes = self.table_cap.item(r, col["mes"])
            cat_real = it_cat.data(ROL_CATEGORIA_REAL) if it_cat is not None else None
            cat = cat_real if cat_real is not None else texto("categoria")
            imparte = it_mes.data(ROL_IMPARTE_REAL) if it_mes is not None else None
            part = int(texto("participantes")) if self.table_cap.item(r, col["participantes"]) else 0
            hrs = float(texto("horas")) if self.table_cap.item(r, col["horas"]) else 0.0
            caps.append({
                "mes": format_title_case(texto("mes")),
                "categoria": _formatear_categoria(cat) if usa_2027 else format_title_case(cat),
                "tema": format_title_case(texto("tema")),
                "participantes": part,
                "horas": hrs,
                "observaciones": format_title_case(texto("observaciones")),
                "imparte": imparte or None
            })
        return caps


    # --- SERVICIOS ---

    def render_servicios_tabla(self, servicios_guardados: List[Dict[str, Any]]):
        self._updating_table_srv = True
        self.table_srv.blockSignals(True)
        try:
            self.table_srv.setRowCount(0)
            
            def norm_str(s: str) -> str:
                return re.sub(r'\s+', ' ', str(s or '')).strip().lower()

            default_norm_map = {norm_str(d): d for d in DEFAULT_SERVICIOS}

            # Mapear servicios guardados por nombre normalizado (deduplicando)
            srv_map = {}
            custom_saved = []
            seen_custom = set()

            for s in servicios_guardados:
                n_raw = s.get('servicio_nombre', '')
                n_norm = norm_str(n_raw)
                if n_norm in default_norm_map:
                    if n_norm not in srv_map:
                        item_copy = dict(s)
                        item_copy['servicio_nombre'] = default_norm_map[n_norm]
                        item_copy['es_personalizado'] = False
                        srv_map[n_norm] = item_copy
                else:
                    if n_norm not in seen_custom and n_norm != "":
                        seen_custom.add(n_norm)
                        item_copy = dict(s)
                        item_copy['es_personalizado'] = True
                        custom_saved.append(item_copy)

            # 1. Asegurar lista recurrente base (6 items exactos)
            lista_render = []
            for default_name in DEFAULT_SERVICIOS:
                n_norm = norm_str(default_name)
                if n_norm in srv_map:
                    lista_render.append(srv_map[n_norm])
                else:
                    lista_render.append({
                        "servicio_nombre": default_name,
                        "ofrecido": True,
                        "es_personalizado": False,
                        "observaciones": ""
                    })

            # 2. Agregar personalizados adicionales únicos
            lista_render.extend(custom_saved)

            for srv in lista_render:
                row = self.table_srv.rowCount()
                self.table_srv.insertRow(row)

                chk = QCheckBox()
                chk.blockSignals(True)
                chk.setChecked(bool(srv.get('ofrecido', True)))
                chk.blockSignals(False)
                chk.setCursor(Qt.PointingHandCursor)
                chk.setToolTip("Marcar si el servicio fue ofrecido en el cuatrimestre")

                is_dark = self.is_dark_mode
                if self.main_app and hasattr(self.main_app, 'is_dark_mode'):
                    is_dark = self.main_app.is_dark_mode

                aplicar_estilo_checkbox_srv(chk, is_dark)
                chk.stateChanged.connect(lambda _: self._on_servicio_checkbox_changed())

                raw_nom = srv.get('servicio_nombre', '')
                norm_nom = norm_str(raw_nom)
                is_custom = srv.get('es_personalizado', False)
                if norm_nom in default_norm_map:
                    nombre = default_norm_map[norm_nom]
                    is_custom = False
                else:
                    nombre = format_title_case(raw_nom)

                obs = format_title_case(srv.get('observaciones', ''))
                es_custom_str = "Personalizado ➕" if is_custom else "Recurrente Base 🔄"

                cell_chk = QWidget()
                l_chk = QHBoxLayout(cell_chk)
                l_chk.addWidget(chk)
                l_chk.setAlignment(Qt.AlignCenter)
                l_chk.setContentsMargins(0, 0, 0, 0)

                self.table_srv.setCellWidget(row, 0, cell_chk)
                
                item_nom = QTableWidgetItem(nombre)
                item_obs = QTableWidgetItem(obs)
                item_orig = QTableWidgetItem(es_custom_str)

                if not is_custom:
                    item_nom.setFlags(item_nom.flags() & ~Qt.ItemIsEditable)
                    item_orig.setFlags(item_orig.flags() & ~Qt.ItemIsEditable)
                else:
                    item_orig.setFlags(item_orig.flags() & ~Qt.ItemIsEditable)

                if self.is_dark_mode:
                    item_nom.setForeground(QColor("#f8fafc"))
                    item_obs.setForeground(QColor("#cbd5e1"))
                    item_orig.setForeground(QColor("#38bdf8") if is_custom else QColor("#94a3b8"))
                else:
                    item_nom.setForeground(QColor("#0f172a"))
                    item_obs.setForeground(QColor("#475569"))
                    item_orig.setForeground(QColor("#0284c7") if is_custom else QColor("#64748b"))

                tip_srv = "Doble clic en la celda o presionar Edit para modificar"
                item_nom.setToolTip(tip_srv)
                item_obs.setToolTip(tip_srv)

                self.table_srv.setItem(row, 1, item_nom)
                self.table_srv.setItem(row, 2, item_obs)
                self.table_srv.setItem(row, 3, item_orig)

                # Columna 4: Acción (Botón Edit para todos, + Eliminar para personalizados)
                btn_edit = QPushButton("Edit")
                btn_edit.setToolTip("Editar este servicio")
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {"#0284c7" if self.is_dark_mode else "#0284c7"};
                        color: white;
                        font-weight: bold;
                        font-size: 11px;
                        border: none;
                        border-radius: 4px;
                        padding: 3px 8px;
                    }}
                    QPushButton:hover {{
                        background-color: {"#0369a1" if self.is_dark_mode else "#0369a1"};
                    }}
                """)
                btn_edit.clicked.connect(lambda _, r=row: self._on_table_srv_double_clicked(self.table_srv.model().index(r, 2)))

                btn_container = QWidget()
                btn_layout = QHBoxLayout(btn_container)
                btn_layout.setContentsMargins(0, 0, 0, 0)
                btn_layout.setAlignment(Qt.AlignCenter)
                btn_layout.setSpacing(4)
                btn_layout.addWidget(btn_edit)

                if is_custom:
                    btn_del = QPushButton("✕")
                    btn_del.setToolTip("Eliminar servicio personalizado")
                    btn_del.setCursor(Qt.PointingHandCursor)
                    btn_del.setStyleSheet(f"""
                        QPushButton {{
                            background-color: transparent;
                            color: {"#64748b" if self.is_dark_mode else "#94a3b8"};
                            font-weight: bold;
                            font-size: 14px;
                            border: none;
                            border-radius: 4px;
                            padding: 2px 8px;
                        }}
                        QPushButton:hover {{
                            background-color: {"#3b1118" if self.is_dark_mode else "#fee2e2"};
                            color: {"#f87171" if self.is_dark_mode else "#dc2626"};
                        }}
                    """)
                    btn_del.clicked.connect(lambda _, r=row: self.eliminar_servicio(r))
                    btn_layout.addWidget(btn_del)

                self.table_srv.setCellWidget(row, 4, btn_container)
        finally:
            self.table_srv.blockSignals(False)
            self._updating_table_srv = False
        self._bloquear_celdas(self.table_srv, self._periodo_solo_lectura())

    def _on_table_srv_double_clicked(self, index):
        if self._rechazar_si_solo_lectura():
            return
        row = index.row()
        col = index.column() if hasattr(index, 'column') else 2
        srvs = self.obtener_servicios_de_tabla()
        if 0 <= row < len(srvs):
            srv = srvs[row]
            is_custom = srv.get('es_personalizado', False)

            if is_custom:
                # Servicio personalizado: abrir modal de edición
                nombre_act = srv.get('servicio_nombre', '')
                obs_act = srv.get('observaciones', '')
                dlg = NuevoServicioDialog(
                    parent=self, 
                    is_dark_mode=getattr(self, 'is_dark_mode', False),
                    nombre_inicial=nombre_act,
                    obs_inicial=obs_act,
                    es_edicion=True
                )
                if dlg.exec_() == QDialog.Accepted and dlg.servicio_nombre:
                    srvs[row]['servicio_nombre'] = dlg.servicio_nombre
                    srvs[row]['observaciones'] = dlg.servicio_obs
                    self.render_servicios_tabla(srvs)
                    self.auto_sync_guardar_local_y_cloud()
            else:
                # Servicio base: editar in-situ en la tabla (observaciones)
                item_target = self.table_srv.item(row, 2)
                if item_target and (item_target.flags() & Qt.ItemIsEditable):
                    self.table_srv.editItem(item_target)

    def _on_servicio_checkbox_changed(self):
        """Disparado al marcar o desmarcar un checkbox de servicio en la tabla."""
        if getattr(self, '_updating_table_srv', False):
            return
        self.auto_sync_guardar_local_y_cloud()

    def _on_table_srv_item_changed(self, item: QTableWidgetItem):
        if getattr(self, '_updating_table_srv', False):
            return

        col = item.column()
        text = item.text().strip()

        self._updating_table_srv = True
        try:
            if col in (1, 2):  # Tipo de Servicio, Observaciones
                formatted = format_title_case(text)
                if formatted != text:
                    item.setText(formatted)
            self.auto_sync_guardar_local_y_cloud()
        finally:
            self._updating_table_srv = False

    def eliminar_servicio(self, row_idx: int):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return
        srvs = self.obtener_servicios_de_tabla()
        if 0 <= row_idx < len(srvs):
            nombre = srvs[row_idx].get('servicio_nombre', 'este servicio')
            if self._confirmar_eliminacion("Confirmar eliminación", f"¿Estás seguro de que deseas eliminar el servicio personalizado:\n\n'{nombre}'?"):
                srvs.pop(row_idx)
                self.render_servicios_tabla(srvs)
                self.auto_sync_guardar_local_y_cloud()

    def agregar_servicio_personalizado(self):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return
        def norm_str(s: str) -> str:
            return re.sub(r'\s+', ' ', str(s or '')).strip().lower()
        dlg = NuevoServicioDialog(parent=self, is_dark_mode=getattr(self, 'is_dark_mode', False))
        if dlg.exec_() == QDialog.Accepted and dlg.servicio_nombre:
            nombre = dlg.servicio_nombre
            obs = getattr(dlg, 'servicio_obs', '')
            srvs = self.obtener_servicios_de_tabla()
            if not any(norm_str(s.get('servicio_nombre', '')) == norm_str(nombre) for s in srvs):
                srvs.append({
                    "servicio_nombre": nombre,
                    "ofrecido": True,
                    "es_personalizado": True,
                    "observaciones": obs
                })
                self.render_servicios_tabla(srvs)
                self.auto_sync_guardar_local_y_cloud()

    def obtener_servicios_de_tabla(self) -> List[Dict[str, Any]]:
        def norm_str(s: str) -> str:
            return re.sub(r'\s+', ' ', str(s or '')).strip().lower()
        default_norm_map = {norm_str(d): d for d in DEFAULT_SERVICIOS}

        srvs = []
        for r in range(self.table_srv.rowCount()):
            cell_chk = self.table_srv.cellWidget(r, 0)
            chk = cell_chk.findChild(QCheckBox) if cell_chk else None
            ofrecido = chk.isChecked() if chk else True

            nombre = self.table_srv.item(r, 1).text() if self.table_srv.item(r, 1) else ""
            obs = self.table_srv.item(r, 2).text() if self.table_srv.item(r, 2) else ""
            tipo_str = self.table_srv.item(r, 3).text() if self.table_srv.item(r, 3) else ""

            norm_name = norm_str(nombre)
            if norm_name in default_norm_map:
                srv_name = default_norm_map[norm_name]
                is_custom = False
            else:
                srv_name = format_title_case(nombre)
                is_custom = ("Personalizado" in tipo_str)

            srvs.append({
                "servicio_nombre": srv_name,
                "ofrecido": ofrecido,
                "es_personalizado": is_custom,
                "observaciones": format_title_case(obs)
            })
        return srvs

    # --- OTRAS ACTIVIDADES ---

    def render_actividades_tabla(self, actividades: List[Dict[str, Any]]):
        self._updating_table_act = True
        self.table_act.blockSignals(True)
        try:
            usa_2027 = self._periodo_usa_reglas_2027()
            if usa_2027 != self._act_usa_2027:
                self._configurar_tabla_act(usa_2027)
                self._aplicar_formulario_act(usa_2027)
            col = self._act_cols
            color_aviso = QColor("#fbbf24") if self.is_dark_mode else QColor("#b45309")
            self.table_act.setRowCount(0)
            for act in actividades:
                row = self.table_act.rowCount()
                self.table_act.insertRow(row)

                cat = _formatear_categoria(act.get('categoria', '')) if usa_2027 else format_title_case(act.get('categoria', ''))
                nom = format_title_case(act.get('actividad', ''))
                part_val = act.get('participantes', 0)
                try:
                    part_int = int(part_val or 0)
                except (ValueError, TypeError):
                    part_int = 0
                part_str = str(part_int) if part_int > 0 else ""
                obs = format_title_case(act.get('observaciones', ''))
                # Campos nuevos: viajan en la fila aunque el período no tenga esas columnas
                mes, horas, responsable = campos_nuevos_actividad(act)

                item_cat = QTableWidgetItem(etiqueta_categoria_tabla(cat, usa_2027, "ACTIVIDAD"))
                item_nom = QTableWidgetItem(nom)
                item_part = QTableWidgetItem(part_str)
                item_obs = QTableWidgetItem(obs)

                # Valores reales de la fila: la celda puede mostrar texto marcado («categoría anterior»,
                # «Falta completar»)
                item_cat.setData(ROL_CATEGORIA_REAL, cat)
                item_cat.setData(ROL_ACT_MES_REAL, mes)
                item_cat.setData(ROL_ACT_HORAS_REAL, horas)
                item_cat.setData(ROL_ACT_RESPONSABLE_REAL, responsable)

                item_part.setTextAlignment(Qt.AlignCenter)

                if self.is_dark_mode:
                    item_cat.setForeground(QColor("#a78bfa"))
                    item_nom.setForeground(QColor("#f8fafc"))
                    item_part.setForeground(QColor("#38bdf8") if part_int > 0 else QColor("#94a3b8"))
                    item_obs.setForeground(QColor("#cbd5e1"))
                else:
                    item_cat.setForeground(QColor("#7c3aed"))
                    item_nom.setForeground(QColor("#0f172a"))
                    item_part.setForeground(QColor("#0284c7") if part_int > 0 else QColor("#64748b"))
                    item_obs.setForeground(QColor("#475569"))

                tip_act = "Doble clic en la celda para editar este campo especifico"
                item_cat.setToolTip(tip_act)
                item_nom.setToolTip(tip_act)
                item_part.setToolTip(tip_act)
                item_obs.setToolTip(tip_act)

                self.table_act.setItem(row, col["categoria"], item_cat)
                self.table_act.setItem(row, col["actividad"], item_nom)
                self.table_act.setItem(row, col["participantes"], item_part)
                self.table_act.setItem(row, col["observaciones"], item_obs)

                if usa_2027:
                    color_normal = QColor("#f8fafc") if self.is_dark_mode else QColor("#0f172a")

                    def celda_texto(texto, falta, centrada=False):
                        item = QTableWidgetItem(texto)
                        item.setForeground(color_aviso if falta else color_normal)
                        item.setData(ROL_FALTA, True if falta else None)
                        item.setToolTip(TOOLTIP_CAMPO_ACTIVIDAD_FALTANTE if falta else tip_act)
                        if centrada:
                            item.setTextAlignment(Qt.AlignCenter)
                        return item

                    self.table_act.setItem(row, col["mes"], celda_texto(texto_o_falta(mes), mes is None))
                    self.table_act.setItem(row, col["responsable"], celda_texto(texto_o_falta(responsable), responsable is None))
                    self.table_act.setItem(row, col["horas"], celda_texto(texto_horas_actividad(horas), horas is None, centrada=True))
                    total_pts, desglose_pts = puntos_meta_actividad({"horas": horas, "responsable": responsable})
                    item_pts = QTableWidgetItem(str(total_pts))
                    item_pts.setTextAlignment(Qt.AlignCenter)
                    item_pts.setForeground(QColor("#38bdf8") if self.is_dark_mode else QColor("#0284c7"))
                    fuente_pts = item_pts.font()
                    fuente_pts.setBold(True)
                    item_pts.setFont(fuente_pts)
                    item_pts.setToolTip(desglose_pts)
                    self.table_act.setItem(row, col["puntos"], item_pts)
                    if es_categoria_anterior(cat, "ACTIVIDAD"):
                        item_cat.setForeground(color_aviso)
                        item_cat.setData(ROL_FALTA, True)
                        item_cat.setToolTip(TOOLTIP_CATEGORIA_ANTERIOR)

                # Botón Edit
                btn_edit = QPushButton("Edit")
                btn_edit.setToolTip("Editar esta actividad especial")
                btn_edit.setCursor(Qt.PointingHandCursor)
                btn_edit.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {"#8b5cf6" if self.is_dark_mode else "#8b5cf6"};
                        color: white;
                        font-weight: bold;
                        font-size: 11px;
                        border: none;
                        border-radius: 4px;
                        padding: 3px 8px;
                    }}
                    QPushButton:hover {{
                        background-color: {"#7c3aed" if self.is_dark_mode else "#7c3aed"};
                    }}
                """)
                btn_edit.clicked.connect(lambda _, r=row: self._on_table_act_double_clicked(self.table_act.model().index(r, self._act_cols["actividad"])))

                # Botón Eliminar
                btn_del = QPushButton("✕")
                btn_del.setToolTip("Eliminar esta actividad especial")
                btn_del.setCursor(Qt.PointingHandCursor)
                btn_del.setStyleSheet(f"""
                    QPushButton {{
                        background-color: transparent;
                        color: {"#64748b" if self.is_dark_mode else "#94a3b8"};
                        font-weight: bold;
                        font-size: 14px;
                        border: none;
                        border-radius: 4px;
                        padding: 2px 8px;
                    }}
                    QPushButton:hover {{
                        background-color: {"#3b1118" if self.is_dark_mode else "#fee2e2"};
                        color: {"#f87171" if self.is_dark_mode else "#dc2626"};
                    }}
                """)
                btn_del.clicked.connect(lambda _, r=row: self.eliminar_actividad(r))

                btn_container = QWidget()
                btn_layout = QHBoxLayout(btn_container)
                btn_layout.setContentsMargins(0, 0, 0, 0)
                btn_layout.setAlignment(Qt.AlignCenter)
                btn_layout.setSpacing(4)
                btn_layout.addWidget(btn_edit)
                btn_layout.addWidget(btn_del)

                self.table_act.setCellWidget(row, col["accion"], btn_container)
        finally:
            self.table_act.blockSignals(False)
            self._updating_table_act = False
        self._bloquear_celdas(self.table_act, self._periodo_solo_lectura())
        self._refrescar_tira("actividades")

    def _on_table_act_item_changed(self, item: QTableWidgetItem):
        if getattr(self, '_updating_table_act', False):
            return

        col = item.column()
        text = item.text().strip()

        self._updating_table_act = True
        try:
            if col == self._col_act("participantes"):  # Total Participantes
                val = re.sub(r'[^\d]', '', text)
                if val != text:
                    item.setText(val)
            elif col in (self._col_act("actividad"), self._col_act("observaciones")) or (
                    col == self._col_act("categoria") and not self._act_usa_2027):
                formatted = format_title_case(text)
                if formatted != text:
                    item.setText(formatted)
            self.auto_sync_guardar_local_y_cloud()
        finally:
            self._updating_table_act = False

    def agregar_actividad(self):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return

        cat_idx = self.combo_act_categoria.currentIndex()
        cat = self.combo_act_categoria.currentText().strip()
        if cat_idx <= 0 or not cat or cat == "-- Seleccionar Categoría --":
            QMessageBox.warning(self, "Selección Obligatoria", "Por favor seleccione una categoría obligatoria para la actividad.")
            return

        nom = format_title_case(self.txt_act_nombre.text())
        if not nom:
            QMessageBox.warning(self, "Atención", "Ingrese el nombre de la actividad.")
            return

        usa_2027 = self._periodo_usa_reglas_2027()
        mes = horas = responsable = None
        if usa_2027:
            # Metas 2027: mes, «Responsable» obligatorio y duración mínima de 1 hora
            if self.combo_act_mes.currentIndex() < 0:
                QMessageBox.warning(self, "Datos incompletos", MSG_MES_OBLIGATORIO)
                return
            responsable = self.combo_act_responsable.currentText() if self.combo_act_responsable.currentIndex() > 0 else None
            error = validar_actividad_2027(responsable, self.spin_act_horas.value())
            if error:
                QMessageBox.warning(self, "Datos incompletos", error)
                return
            mes = self.combo_act_mes.currentText()
            horas = float(self.spin_act_horas.value())

        part = self.spin_act_part.value() if hasattr(self, 'spin_act_part') else 0
        obs = format_title_case(self.txt_act_obs.text())
        acts = self.obtener_actividades_de_tabla()

        if not usa_2027 and getattr(self, 'edit_row_act_idx', None) is not None:
            # Períodos anteriores no muestran los campos nuevos: se conservan los que ya tuviera el registro.
            fila = self.edit_row_act_idx
            if 0 <= fila < len(acts):
                mes, horas, responsable = campos_nuevos_actividad(acts[fila])

        nuevo_dato = {
            "categoria": cat, 
            "actividad": nom, 
            "participantes": part, 
            "observaciones": obs,
            "mes": mes,
            "horas": horas,
            "responsable": responsable
        }
        self._ajustar_filtro_tras_guardar("actividades", nuevo_dato)

        if getattr(self, 'edit_row_act_idx', None) is not None:
            row = self.edit_row_act_idx
            if 0 <= row < len(acts):
                acts[row] = nuevo_dato
            self.edit_row_act_idx = None
            self._estilo_boton_agregar(self.btn_add_act, "#8b5cf6", editando=False)
            self.btn_cancelar_edit_act.setVisible(False)
        else:
            acts.append(nuevo_dato)

        self.render_actividades_tabla(acts)

        self._restablecer_formulario_act()
        self.auto_sync_guardar_local_y_cloud()

    def _on_table_act_double_clicked(self, index):
        if self._rechazar_si_solo_lectura():
            return
        row = index.row()
        acts = self.obtener_actividades_de_tabla()
        if 0 <= row < len(acts):
            act = acts[row]
            usa_2027 = self._periodo_usa_reglas_2027()

            # Categoría
            cat = act.get("categoria", "")
            idx = self.combo_act_categoria.findText(cat, Qt.MatchFixedString | Qt.MatchCaseSensitive)
            if idx < 0:
                idx = self.combo_act_categoria.findText(cat, Qt.MatchFixedString)
            if idx >= 0:
                self.combo_act_categoria.setCurrentIndex(idx)
            elif usa_2027:
                # Categoría anterior (no oficial): hay que elegir una nueva
                self.combo_act_categoria.setCurrentIndex(0)

            self.txt_act_nombre.setText(act.get("actividad", ""))

            if hasattr(self, 'spin_act_part'):
                self.spin_act_part.setValue(int(act.get("participantes", 0)))

            self.txt_act_obs.setText(act.get("observaciones", ""))

            # Campos nuevos (solo períodos 2027): lo que falte queda sin elegir para obligar a completarlo
            if usa_2027:
                idx_mes = self.combo_act_mes.findText(str(act.get("mes") or ""), Qt.MatchFixedString)
                self.combo_act_mes.setCurrentIndex(idx_mes)  # -1 si el registro no trae mes
                idx_resp = self.combo_act_responsable.findText(str(act.get("responsable") or ""), Qt.MatchFixedString)
                self.combo_act_responsable.setCurrentIndex(idx_resp if idx_resp > 0 else 0)
                horas = act.get("horas")
                self.spin_act_horas.setValue(float(horas) if horas is not None else 0)

            # Cambiar a modo edición
            self.edit_row_act_idx = row
            self._estilo_boton_agregar(self.btn_add_act, "#8b5cf6", editando=True)
            self.btn_cancelar_edit_act.setVisible(True)
            # Foco específico al campo donde se hizo doble clic
            col = index.column() if hasattr(index, 'column') else self._col_act("actividad")
            clave = next((k for k, i in self._act_cols.items() if i == col), "actividad")
            if clave == "mes":
                self.combo_act_mes.setFocus()
            elif clave == "categoria":
                self.combo_act_categoria.setFocus()
            elif clave == "actividad":
                self.txt_act_nombre.setFocus()
                self.txt_act_nombre.selectAll()
            elif clave == "responsable":
                self.combo_act_responsable.setFocus()
            elif clave == "participantes":
                if hasattr(self, 'spin_act_part'):
                    self.spin_act_part.setFocus()
                    self.spin_act_part.selectAll()
            elif clave == "horas":
                self.spin_act_horas.setFocus()
                self.spin_act_horas.selectAll()
            elif clave == "observaciones":
                self.txt_act_obs.setFocus()
                self.txt_act_obs.selectAll()
            else:
                self.txt_act_nombre.setFocus()

    def _cancelar_edicion_act(self):
        """Cancela el modo edición y vuelve al modo agregar."""
        self.edit_row_act_idx = None
        self._estilo_boton_agregar(self.btn_add_act, "#8b5cf6", editando=False)
        self.btn_cancelar_edit_act.setVisible(False)
        self._restablecer_formulario_act()

    def eliminar_actividad(self, row_idx: int):
        if self._rechazar_si_solo_lectura():
            return
        if self._verificar_descarga_en_curso():
            return
        acts = self.obtener_actividades_de_tabla()
        if 0 <= row_idx < len(acts):
            nombre = acts[row_idx].get('actividad', 'esta actividad')
            if self._confirmar_eliminacion("Confirmar eliminación", f"¿Estás seguro de que deseas eliminar la actividad especial:\n\n'{nombre}'?"):
                acts.pop(row_idx)
                self.render_actividades_tabla(acts)
                self.auto_sync_guardar_local_y_cloud()

    def obtener_actividades_de_tabla(self) -> List[Dict[str, Any]]:
        """Lee la tabla por clave de columna (los índices cambian entre períodos) y devuelve los datos reales."""
        usa_2027 = self._act_usa_2027
        col = self._act_cols
        acts = []
        for r in range(self.table_act.rowCount()):
            def texto(clave):
                it = self.table_act.item(r, col[clave])
                return it.text() if it else ""
            it_cat = self.table_act.item(r, col["categoria"])
            cat_real = it_cat.data(ROL_CATEGORIA_REAL) if (usa_2027 and it_cat is not None) else None
            cat = cat_real if cat_real is not None else texto("categoria")
            nom = texto("actividad")
            part_str = texto("participantes")
            obs = texto("observaciones")
            mes = it_cat.data(ROL_ACT_MES_REAL) if it_cat is not None else None
            horas = it_cat.data(ROL_ACT_HORAS_REAL) if it_cat is not None else None
            responsable = it_cat.data(ROL_ACT_RESPONSABLE_REAL) if it_cat is not None else None

            try:
                part = int(re.sub(r'[^\d]', '', part_str) or 0)
            except Exception:
                part = 0

            acts.append({
                "categoria": _formatear_categoria(cat) if usa_2027 else format_title_case(cat),
                "actividad": format_title_case(nom),
                "participantes": part,
                "observaciones": format_title_case(obs),
                "mes": mes or None,
                "horas": float(horas) if horas is not None else None,
                "responsable": responsable or None
            })
        return acts


    # --- PRECARGA Y ESTADÍSTICA DE VISITAS ---

    def iniciar_precarga_background(self):
        """Inicia la precarga silenciosa de datos en segundo plano y precalienta el catálogo de Infoplazas."""
        if not self.infoplaza_id:
            self.cargar_datos_infoplaza()
        
        self.preloader_thread = InformeCuatrimestralPreloaderThread(
            infoplaza_id=self.infoplaza_id or "",
            anio=self.current_anio,
            cuatrimestre=self.current_cuatrimestre,
            parent=self
        )
        self.preloader_thread.datos_cargados.connect(self._on_precarga_completada)
        self.preloader_thread.start()

    def _on_precarga_completada(self, data_local: dict):
        """Aplica los datos precargados en el hilo principal sin bloqueos."""
        # con un refresco en curso la página está en blanco «cargando» y su resultado es más reciente
        if data_local and not self._refresco_activo:
            header = data_local.get('header')
            caps = data_local.get('capacitaciones', [])
            srvs = data_local.get('servicios', [])
            acts = data_local.get('otras_actividades', [])

            if header:
                self.spin_pcs.setValue(header.get('cant_computadoras', 6))
                if header.get('asociado_nombre'): self.txt_asociado_nombre.setText(format_title_case(header.get('asociado_nombre')))
                if header.get('asociado_cedula'): self.txt_asociado_cedula.setText(header.get('asociado_cedula'))
                if header.get('dinamizador_nombre'): self.txt_dinamizador_nombre.setText(format_title_case(header.get('dinamizador_nombre')))
                if header.get('dinamizador_cedula'): self.txt_dinamizador_cedula.setText(header.get('dinamizador_cedula'))
                self.txt_obs_generales.setText(format_title_case(header.get('observaciones_generales', '')))

            if caps: self.render_capacitaciones_tabla(caps)
            if srvs: self.render_servicios_tabla(srvs)
            if acts: self.render_actividades_tabla(acts)
            cvs = data_local.get('cursos_virtuales') or []
            if cvs and self._periodo_usa_reglas_2027(): self.render_cursos_virtuales_tabla(cvs)

        self.actualizar_cuadro_visitas()
        self.actualizar_tarjeta_rendimiento()
        # Recargar los catálogos en caso de que el hilo en background haya traído nuevas categorías
        self.cargar_catalogos_categorias()

    def _obtener_dataframe_visitas(self, anio: Optional[int] = None) -> Optional[Any]:
        """
        Obtiene el DataFrame de visitas del año del cuatrimestre actual (o `anio`):
        1. Intenta desde `self.main_app.data` si contiene registros.
        2. Si no, consulta la caché SQLite local `registros_ventas_cache` directamente.
        Mientras se aplica un refresco en segundo plano devuelve lo que el hilo ya calculó.
        """
        if self._visitas_precalculadas is not _SIN_PRECALCULAR and anio is None:
            return self._visitas_precalculadas
        if anio is None:
            anio = self.current_anio
        try:
            import pandas as pd
            conn = db.get_connection()
            query = """
                SELECT datetime as DATETIME, username as USERNAME, itemname as ITEMNAME 
                FROM registros_ventas_cache
                ORDER BY datetime DESC
            """
            df_cache = pd.read_sql_query(query, conn)
            conn.close()

            if df_cache is not None and not df_cache.empty:
                df = df_cache
            elif hasattr(self.main_app, 'data') and self.main_app.data is not None and not self.main_app.data.empty:
                df = self.main_app.data.copy()
            else:
                df = None

            if df is not None and not df.empty and 'DATETIME' in df.columns:
                if not pd.api.types.is_datetime64_any_dtype(df['DATETIME']):
                    df['DATETIME'] = pd.to_datetime(df['DATETIME'], errors='coerce')
                
                df_cuat = df[df['DATETIME'].dt.year == anio].copy()
                if not df_cuat.empty and ('SEXO' not in df_cuat.columns or 'TIPO U' not in df_cuat.columns) and 'ITEMNAME' in df_cuat.columns:
                    try:
                        df_cuat = _analizar_itemname_cargado()(df_cuat)
                    except Exception:
                        pass
                return df_cuat
        except Exception as e:
            print(f"[DATA_LOAD_WARN] Error obteniendo data de visitas: {e}")
        return None

    def actualizar_cuadro_visitas(self):
        """Calcula y muestra la tabla de visitas por mes y los KPIs superiores para el cuatrimestre actual."""
        if not hasattr(self, 'table_visitas_mes'):
            return

        meses = MESES_CUATRIMESTRE.get(self.current_cuatrimestre, [])
        cols = ["MES", "Masculino", "Femenino", "Primaria", "Secundaria", "Universitarios", "Docentes", "Tercera Edad", "Público General", "TOTAL USUARIOS"]
        self.table_visitas_mes.setRowCount(0)

        df_cuat = self._obtener_dataframe_visitas()

        mes_map_es = {
            "January": "Enero", "February": "Febrero", "March": "Marzo", "April": "Abril",
            "May": "Mayo", "June": "Junio", "July": "Julio", "August": "Agosto",
            "September": "Septiembre", "October": "Octubre", "November": "Noviembre", "December": "Diciembre"
        }

        categorias = {'P': 'Primaria', 'S': 'Secundaria', 'U': 'Universitarios', 'D': 'Docentes', 'TE': 'Tercera Edad', 'PG': 'Público General'}
        totales_cols = {col: 0 for col in cols if col != "MES"}

        for m in meses:
            row_vals = {col: 0 for col in cols if col != "MES"}
            row_vals["MES"] = m

            if df_cuat is not None and not df_cuat.empty:
                df_m = df_cuat[df_cuat['DATETIME'].dt.strftime('%B').map(mes_map_es) == m]
                if not df_m.empty:
                    if 'SEXO' in df_m.columns:
                        row_vals["Masculino"] = int((df_m['SEXO'] == 'M').sum())
                        row_vals["Femenino"] = int((df_m['SEXO'] == 'F').sum())
                    if 'TIPO U' in df_m.columns:
                        for k, v in categorias.items():
                            row_vals[v] = int((df_m['TIPO U'] == k).sum())
                    
                    row_vals["TOTAL USUARIOS"] = sum(row_vals[v] for v in categorias.values())
                    if row_vals["TOTAL USUARIOS"] == 0 and len(df_m) > 0:
                        row_vals["TOTAL USUARIOS"] = len(df_m)

            for c in row_vals:
                if c != "MES":
                    totales_cols[c] += row_vals[c]

            r_idx = self.table_visitas_mes.rowCount()
            self.table_visitas_mes.insertRow(r_idx)
            for c_idx, col_name in enumerate(cols):
                val = row_vals[col_name]
                disp = str(val) if col_name == "MES" else f"{val:,}"
                item = QTableWidgetItem(disp)
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if col_name != "MES":
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                else:
                    item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)

                if self.is_dark_mode:
                    item.setForeground(QColor("#f8fafc" if col_name == "MES" else "#cbd5e1"))
                else:
                    item.setForeground(QColor("#0f172a" if col_name == "MES" else "#334155"))
                self.table_visitas_mes.setItem(r_idx, c_idx, item)

        # Fila TOTAL
        r_tot = self.table_visitas_mes.rowCount()
        self.table_visitas_mes.insertRow(r_tot)
        totales_cols["MES"] = "TOTAL"

        for c_idx, col_name in enumerate(cols):
            val = totales_cols[col_name]
            disp = str(val) if col_name == "MES" else f"{val:,}"
            item = QTableWidgetItem(disp)
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            font = item.font()
            font.setBold(True)
            item.setFont(font)
            if col_name != "MES":
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            else:
                item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)

            bg_total = QColor("#1e293b") if self.is_dark_mode else QColor("#1e293b")
            fg_total = QColor("#ffffff")

            item.setBackground(bg_total)
            item.setForeground(fg_total)

            self.table_visitas_mes.setItem(r_tot, c_idx, item)

        # Actualizar Tarjetas KPI Superiores
        tot_masc = totales_cols["Masculino"]
        tot_fem = totales_cols["Femenino"]
        tot_visitas_gen = totales_cols["TOTAL USUARIOS"]

        if hasattr(self, 'kpi_hombres') and self.kpi_hombres:
            self.kpi_hombres.lbl_val.setText(f"{tot_masc:,}")
        if hasattr(self, 'kpi_mujeres') and self.kpi_mujeres:
            self.kpi_mujeres.lbl_val.setText(f"{tot_fem:,}")
        if hasattr(self, 'kpi_total_visitas') and self.kpi_total_visitas:
            self.kpi_total_visitas.lbl_val.setText(f"{tot_visitas_gen:,}")

    # --- RENDIMIENTO Y CUMPLIMIENTO ---

    def actualizar_tarjeta_rendimiento(self):
        """Calcula el rendimiento mensual según las computadoras y visitas del cuatrimestre usando la fórmula nativa del Dashboard."""
        pcs = self.spin_pcs.value()
        meta_mensual = pcs * 48

        if hasattr(self, 'lbl_rendimiento_subtitulo'):
            bg_badge = "#0369a1" if self.is_dark_mode else "#0284c7"
            self.lbl_rendimiento_subtitulo.setText(
                f"Rendimiento Mensual vs Meta, según "
                f"<span style='background-color: {bg_badge}; color: #ffffff; padding: 3px 9px; border-radius: 6px; font-weight: bold;'>💻 {pcs} computadoras</span> "
                f"para usuarios en la Infoplaza:"
            )

        meses = MESES_CUATRIMESTRE.get(self.current_cuatrimestre, [])
        self.table_rendimiento.setRowCount(0)

        df_cuat = self._obtener_dataframe_visitas()
        mes_map_es = {
            "January": "Enero", "February": "Febrero", "March": "Marzo", "April": "Abril",
            "May": "Mayo", "June": "Junio", "July": "Julio", "August": "Agosto",
            "September": "Septiembre", "October": "Octubre", "November": "Noviembre", "December": "Diciembre"
        }

        tot_visitas = 0
        tot_meta = 0

        for m in meses:
            row = self.table_rendimiento.rowCount()
            self.table_rendimiento.insertRow(row)

            visitas = 0
            if df_cuat is not None and not df_cuat.empty:
                df_m = df_cuat[df_cuat['DATETIME'].dt.strftime('%B').map(mes_map_es) == m]
                visitas = len(df_m)

            tot_visitas += visitas
            tot_meta += meta_mensual

            # Regla de negocio nativa del Dashboard: Porcentaje = (Visitas * 30) / Meta
            pct = (visitas * 30.0) / meta_mensual if meta_mensual > 0 else 0.0

            if pct >= 30:
                obs_text = "✅ Cumple"
                col_code = "#10b981" if self.is_dark_mode else "#27ae60"
            elif pct >= 20:
                obs_text = "⚠️ Parcial"
                col_code = "#f59e0b" if self.is_dark_mode else "#f39c12"
            else:
                obs_text = "❌ No cumple"
                col_code = "#ef4444" if self.is_dark_mode else "#c0392b"

            item_m = QTableWidgetItem(m)
            item_vis = QTableWidgetItem(f"{visitas:,}")
            item_meta = QTableWidgetItem(f"{meta_mensual:,}")
            item_pct = QTableWidgetItem(f"{pct:.2f}%")
            item_est = QTableWidgetItem(obs_text)

            item_m.setTextAlignment(Qt.AlignCenter)
            item_vis.setTextAlignment(Qt.AlignCenter)
            item_meta.setTextAlignment(Qt.AlignCenter)
            item_pct.setTextAlignment(Qt.AlignCenter)
            item_est.setTextAlignment(Qt.AlignCenter)

            for it in (item_m, item_vis, item_meta, item_pct, item_est):
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)

            if self.is_dark_mode:
                item_m.setForeground(QColor("#f8fafc"))
                item_vis.setForeground(QColor("#cbd5e1"))
                item_meta.setForeground(QColor("#cbd5e1"))
                item_pct.setForeground(QColor(col_code))
                item_est.setForeground(QColor(col_code))
            else:
                item_m.setForeground(QColor("#0f172a"))
                item_vis.setForeground(QColor("#334155"))
                item_meta.setForeground(QColor("#334155"))
                item_pct.setForeground(QColor(col_code))
                item_est.setForeground(QColor(col_code))

            self.table_rendimiento.setItem(row, 0, item_m)
            self.table_rendimiento.setItem(row, 1, item_vis)
            self.table_rendimiento.setItem(row, 2, item_meta)
            self.table_rendimiento.setItem(row, 3, item_pct)
            self.table_rendimiento.setItem(row, 4, item_est)

        # Fila Final: TOTAL CUATRIMESTRE
        tot_row = self.table_rendimiento.rowCount()
        self.table_rendimiento.insertRow(tot_row)

        tot_pct = (tot_visitas / tot_meta) * 30.0 if tot_meta > 0 else 0.0

        if tot_pct >= 30:
            tot_obs_text = "✅ CUMPLE"
            tot_col_code = "#10b981" if self.is_dark_mode else "#27ae60"
        elif tot_pct >= 20:
            tot_obs_text = "⚠️ PARCIAL"
            tot_col_code = "#f59e0b" if self.is_dark_mode else "#f39c12"
        else:
            tot_obs_text = "❌ NO CUMPLE"
            tot_col_code = "#ef4444" if self.is_dark_mode else "#c0392b"

        item_tot_m = QTableWidgetItem("TOTAL CUATRIMESTRE")
        item_tot_vis = QTableWidgetItem(f"{tot_visitas:,}")
        item_tot_meta = QTableWidgetItem(f"{tot_meta:,}")
        item_tot_pct = QTableWidgetItem(f"{tot_pct:.2f}%")
        item_tot_est = QTableWidgetItem(tot_obs_text)

        font_bold = QFont()
        font_bold.setBold(True)

        for it in (item_tot_m, item_tot_vis, item_tot_meta, item_tot_pct, item_tot_est):
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            it.setFont(font_bold)
            it.setTextAlignment(Qt.AlignCenter)

        bg_total = QColor("#1e293b") if self.is_dark_mode else QColor("#e2e8f0")
        fg_total = QColor("#38bdf8") if self.is_dark_mode else QColor("#0f172a")

        for it in (item_tot_m, item_tot_vis, item_tot_meta):
            it.setBackground(bg_total)
            it.setForeground(fg_total)

        item_tot_pct.setBackground(bg_total)
        item_tot_pct.setForeground(QColor(tot_col_code))

        item_tot_est.setBackground(bg_total)
        item_tot_est.setForeground(QColor(tot_col_code))

        self.table_rendimiento.setItem(tot_row, 0, item_tot_m)
        self.table_rendimiento.setItem(tot_row, 1, item_tot_vis)
        self.table_rendimiento.setItem(tot_row, 2, item_tot_meta)
        self.table_rendimiento.setItem(tot_row, 3, item_tot_pct)
        self.table_rendimiento.setItem(tot_row, 4, item_tot_est)

        # Actualizar Tarjeta KPI de Cumplimiento (30%) y PCs
        if hasattr(self, 'kpi_cumplimiento') and self.kpi_cumplimiento:
            self.kpi_cumplimiento.lbl_val.setText(f"{tot_pct:.2f}%")
            self.kpi_cumplimiento.lbl_sub.setText(f"💻 {pcs} PCs (Meta 30%: {tot_meta:,})")
            self.kpi_cumplimiento.lbl_val.setStyleSheet(f"font-size: 26px; font-weight: bold; color: {tot_col_code};")

    # =========================================================================
    # ACCIONES: GUARDAR, SINCRONIZAR, RESTAURAR Y EMITIR PDF
    # =========================================================================

    def _recopilar_payload_completo(self) -> tuple:
        header_data = {
            "cant_computadoras": self.spin_pcs.value(),
            "asociado_nombre": format_title_case(self.txt_asociado_nombre.text()),
            "asociado_cedula": self.txt_asociado_cedula.text().strip().upper(),
            "dinamizador_nombre": format_title_case(self.txt_dinamizador_nombre.text()),
            "dinamizador_cedula": self.txt_dinamizador_cedula.text().strip().upper(),
            "observaciones_generales": format_title_case(self.txt_obs_generales.toPlainText())
        }
        caps = self.obtener_capacitaciones_de_tabla()
        srvs = self.obtener_servicios_de_tabla()
        acts = self.obtener_actividades_de_tabla()

        return header_data, caps, srvs, acts

    def auto_sync_guardar_local_y_cloud(self, silent: bool = True):
        """Guarda instantáneamente en SQLite local (0ms UI lag) y envía a Supabase en hilo secundario."""
        if not self.infoplaza_id:
            return

        if getattr(self, '_is_pulling_from_cloud', False):
            return

        # S10: informe anterior a septiembre 2026 sin ser administrador: no se guarda ni se envía nada
        if self._periodo_solo_lectura():
            return

        # 🧪 MODO DE PRUEBA: bloquear todo guardado (local y cloud)
        if getattr(self, 'chk_modo_prueba', None) and self.chk_modo_prueba.isChecked():
            return

        hdr, caps, srvs, acts = self._recopilar_payload_completo()
        cvs = self._recopilar_cursos_virtuales()

        # 1. Guardar localmente en SQLite al instante (~1ms)
        try:
            db.save_informe_cuatrimestral_local(
                infoplaza_id=self.infoplaza_id,
                anio=self.current_anio,
                cuatrimestre=self.current_cuatrimestre,
                header_data=hdr,
                capacitaciones=caps,
                servicios=srvs,
                otras_actividades=acts,
                cursos_virtuales=cvs
            )
        except Exception as e:
            print(f"[LOCAL_SAVE_WARN] Error guardando local: {e}")

        # 2. Programar la sincronización cloud en segundo plano
        self._pending_sync_payload = (hdr, caps, srvs, acts, cvs)
        # Destino fijado al guardar: el envío diferido no depende del período o rol posteriores
        self._pending_sync_destino = (self.infoplaza_id, self.current_anio, self.current_cuatrimestre)
        self.debounce_sync_timer.stop()
        self.debounce_sync_timer.setInterval(200 if silent else 0)
        self.debounce_sync_timer.start()

    def _ejecutar_sincronizacion_background(self):
        """Ejecuta la sincronización HTTP a Supabase en un QThread dedicado sin bloquear la interfaz."""
        if not hasattr(self, '_pending_sync_payload') or not self._pending_sync_payload:
            return

        # S10 ya se aplicó al guardar (auto_sync_guardar_local_y_cloud): solo hay carga pendiente
        # si el informe era editable en ese momento, así que se envía al período donde se editó.
        hdr, caps, srvs, acts, cvs = self._pending_sync_payload
        infoplaza_id, anio, cuatrimestre = getattr(self, '_pending_sync_destino', None) or (
            self.infoplaza_id, self.current_anio, self.current_cuatrimestre)
        self._pending_sync_payload = None
        self._pending_sync_destino = None

        # Reutilizar o lanzar hilo secundario sin congelar UI
        if hasattr(self, 'sync_thread') and self.sync_thread and self.sync_thread.isRunning():
            self.sync_thread.wait(100)

        self.sync_thread = InformeCuatrimestralSyncThread(
            infoplaza_id=infoplaza_id,
            anio=anio,
            cuatrimestre=cuatrimestre,
            header_data=hdr,
            caps=caps,
            srvs=srvs,
            acts=acts,
            parent=self,
            cvs=cvs
        )
        self.sync_thread.start()

    def actualizar_informacion_firmas(self):
        """Acción del botón 'Actualizar Información' en la Pestaña 5."""
        if not self.infoplaza_id:
            QMessageBox.warning(self, "Atención", "No se ha detectado el número de Infoplaza.")
            return

        self.auto_sync_guardar_local_y_cloud(silent=False)
        QMessageBox.information(
            self,
            "Información Actualizada",
            "✅ La información de la Infoplaza, firmantes y observaciones se ha guardado localmente y sincronizado con Supabase."
        )

    def emitir_pdf(self):
        """Construye y emite el informe cuatrimestral en formato PDF."""
        # 1. Validación previa obligatoria: Confirmar cantidad de PCs (fundamental para el 30%)
        pcs_actuales = self.spin_pcs.value() if hasattr(self, 'spin_pcs') else 6
        dlg = ConfirmarPcsDialog(
            pcs_actuales=pcs_actuales,
            parent=self,
            is_dark_mode=getattr(self, 'is_dark_mode', False)
        )
        if dlg.exec_() != QDialog.Accepted:
            return  # Cancelado por el usuario

        # Actualizar PCs en la UI si el usuario ajustó la cantidad en el modal
        nuevas_pcs = dlg.obtener_pcs()
        if hasattr(self, 'spin_pcs') and nuevas_pcs != self.spin_pcs.value():
            self.spin_pcs.setValue(nuevas_pcs)
            self.actualizar_tarjeta_rendimiento()

        # Asegurar guardado automático previo
        self.auto_sync_guardar_local_y_cloud(silent=True)

        hdr, caps, srvs, acts = self._recopilar_payload_completo()

        # Recopilar KPIs de la UI
        kpis_cuatrimestre = {
            "masculino": self.kpi_hombres.lbl_val.text() if hasattr(self, 'kpi_hombres') and self.kpi_hombres else "0",
            "femenino": self.kpi_mujeres.lbl_val.text() if hasattr(self, 'kpi_mujeres') and self.kpi_mujeres else "0",
            "total_visitas": self.kpi_total_visitas.lbl_val.text() if hasattr(self, 'kpi_total_visitas') and self.kpi_total_visitas else "0",
            "cumplimiento_pct": self.kpi_cumplimiento.lbl_val.text() if hasattr(self, 'kpi_cumplimiento') and self.kpi_cumplimiento else "0.00%",
            "cumplimiento_sub": self.kpi_cumplimiento.lbl_sub.text() if hasattr(self, 'kpi_cumplimiento') and self.kpi_cumplimiento else ""
        }

        # Recopilar tabla de visitas por mes
        cols_visitas = ["mes", "masculino", "femenino", "primaria", "secundaria", "universitarios", "docentes", "tercera_edad", "publico_general", "total_usuarios"]
        visitas_mes = []
        if hasattr(self, 'table_visitas_mes'):
            for r in range(self.table_visitas_mes.rowCount()):
                row_dict = {}
                for c_idx, col_key in enumerate(cols_visitas):
                    item = self.table_visitas_mes.item(r, c_idx)
                    row_dict[col_key] = item.text() if item else ("0" if col_key != "mes" else "")
                visitas_mes.append(row_dict)

        # Recopilar estadísticas de rendimiento de la tabla (5 columnas)
        rendimiento = []
        for r in range(self.table_rendimiento.rowCount()):
            mes = self.table_rendimiento.item(r, 0).text() if self.table_rendimiento.item(r, 0) else ""
            visitas = self.table_rendimiento.item(r, 1).text() if self.table_rendimiento.item(r, 1) else "0"
            meta = self.table_rendimiento.item(r, 2).text() if self.table_rendimiento.item(r, 2) else "0"
            pct = self.table_rendimiento.item(r, 3).text() if self.table_rendimiento.item(r, 3) else "0%"
            estado = self.table_rendimiento.item(r, 4).text() if self.table_rendimiento.item(r, 4) else ""
            rendimiento.append({
                "mes": mes,
                "visitas": visitas,
                "meta": meta,
                "porcentaje": pct,
                "estado": estado
            })

        # Recopilar totales de capacitaciones
        def _safe_int(v):
            try: return int(v)
            except: return 0

        def _safe_float(v):
            try: return float(v)
            except: return 0.0

        tot_caps = len(caps)
        tot_part = sum(_safe_int(c.get('participantes', 0)) for c in caps)
        tot_hrs = sum(_safe_float(c.get('horas', 0)) for c in caps)

        now_dt = datetime.now()
        fecha_generacion_str = now_dt.strftime("%d/%m/%Y a las %I:%M %p")

        payload_pdf = {
            "infoplaza_id": self.infoplaza_id,
            "infoplaza_info": self.infoplaza_info,
            "anio": self.current_anio,
            "cuatrimestre": self.current_cuatrimestre,
            "header": hdr,
            "fecha_generacion": fecha_generacion_str,
            "capacitaciones": caps,
            "totales_capacitaciones": {
                "total_actividades": tot_caps,
                "total_participantes": tot_part,
                "total_horas": tot_hrs
            },
            "servicios": srvs,
            "otras_actividades": acts,
            "kpis_cuatrimestre": kpis_cuatrimestre,
            "visitas_mes": visitas_mes,
            "rendimiento": rendimiento
        }

        # Invocar la generación de PDF de forma redundante (vía main_app o vía señal Qt)
        if hasattr(self.main_app, 'generar_pdf_cuatrimestral') and callable(getattr(self.main_app, 'generar_pdf_cuatrimestral')):
            self.main_app.generar_pdf_cuatrimestral(payload_pdf)
        else:
            self.pdf_requested.emit(payload_pdf)
