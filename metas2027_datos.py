"""Metas 2027 Etapa 2 (T2): acceso de solo lectura a los datos de las vistas nacional / acumulado.

Sin UI. Entrega los datos con la forma que espera `metas2027_evaluacion` (T1):
  * registros por Infoplaza: ``{numero: {"capacitaciones": [...], "virtuales": [...], "actividades": [...]}}``
  * catálogo: ``[{"numero", "nombre", "regional", "cerrada"}]``

Solo lee. Supabase: únicamente GET (``CuatrimestralSupabaseManager.fetch_all`` / ``_request`` con GET), con
descarga paginada que rechaza resultados incompletos: ante cualquier error se devuelve ``(None, error)``,
nunca datos parciales. Datos locales: solo lectura de ``database_manager`` (D14).

Meses (D7/D8): de septiembre 2026 hasta el mes de «hoy» (que siempre se pasa de fuera); cada mes se
descarga con el cuatrimestre que lo contiene (1 = ene-abr, 2 = may-ago, 3 = sep-dic), igual que la tira de
meses de Etapa 1 (`metas2027_reglas.meses_evaluados` + `cuatrimestre_de_mes`).

API pública para la UI (T5-T8)
------------------------------
    periodos_hasta(hoy)                               -> [(año, cuatrimestre)]
    catalogo_infoplazas(manager=None)                 -> (lista, error)
    agrupar_por_infoplaza(registros_por_compromiso)   -> {numero: {compromiso: [registros]}}
    cargar_nacional(hoy, manager=None)                -> (DatosNacionales | None, error)
    cargar_infoplaza(numero, hoy, locales=None, manager=None) -> (registros | None, error)
    registros_locales(infoplaza_id, año, cuatrimestre, db=None) -> registros   (forma de T1, con `anio`)
    CargaNacionalThread(hoy, manager=None)            -> QThread; señal datos_listos(datos | None, error)
    CargaInfoplazaThread(numero, hoy, locales=None, manager=None)  -> ídem

Histórico 2025-26 (T3/T9, copia fija en Supabase; solo GET)
-----------------------------------------------------------
    HISTORICO_TABLA, HISTORICO_METAS, HISTORICO_MESES        constantes del cierre 2025-26
    cargar_historico(manager=None, infoplaza_numero=None)    -> (filas | None, error)
    CargaHistoricoThread(numero=None, manager=None)          -> QThread; señal datos_listos(filas | None, error)
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Dict, List, Mapping, NamedTuple, Optional, Tuple

from PyQt5.QtCore import QThread, pyqtSignal

import metas2027_evaluacion as evaluacion
import metas2027_reglas as reglas
from cuatrimestral_supabase_manager import TABLAS_METAS2027

Periodo = Tuple[int, int]      # (año, cuatrimestre)
CLAVES = tuple(TABLAS_METAS2027)       # capacitaciones, virtuales, actividades
MAX_HILOS_DESCARGA = 6         # descargas simultáneas (tablas × períodos + catálogo); pocas, para no saturar a Supabase


# ---------------------------------------------------------------------------
# Períodos
# ---------------------------------------------------------------------------
def periodos_hasta(hoy: date) -> List[Periodo]:
    """(año, cuatrimestre) que cubren septiembre 2026 .. mes de `hoy`, sin repetir y en orden."""
    periodos: List[Periodo] = []
    for anio, mes in reglas.meses_evaluados(hoy):
        par = (anio, reglas.cuatrimestre_de_mes(mes))
        if par not in periodos:
            periodos.append(par)
    return periodos


def _manager(manager=None):
    if manager is not None:
        return manager
    from cuatrimestral_supabase_manager import supabase_manager
    return supabase_manager


# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------
def catalogo_infoplazas(manager=None) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Catálogo de Infoplazas con `numero`, `nombre`, `regional` y `cerrada`.

    Usa `get_infoplazas_by_regional('')` (caché en memoria del manager). «Cerrada» se detecta con la misma
    regla del Consolidado Nacional (`export_consolidado_nacional.motivo_cierre`: estado o nombre con
    cerrad/inactiv/baja/definitiv).
    """
    from export_consolidado_nacional import motivo_cierre
    filas, err = _manager(manager).get_infoplazas_by_regional("")
    if err:
        return [], err
    catalogo = []
    for info in filas:
        catalogo.append({"numero": info.get("numero"), "nombre": info.get("nombre") or "",
                         "regional": info.get("regional") or "", "cerrada": bool(motivo_cierre(info))})
    return catalogo, None


# ---------------------------------------------------------------------------
# Agrupación
# ---------------------------------------------------------------------------
def _numero(valor: Any) -> Optional[int]:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def agrupar_por_infoplaza(registros: Mapping[str, List[Dict[str, Any]]]) -> Dict[int, Dict[str, List[Dict[str, Any]]]]:
    """Agrupa los registros por `infoplaza_numero` (int); cada Infoplaza con registros trae las tres claves.

    Las filas sin número de Infoplaza válido se omiten. Las Infoplazas sin registros no aparecen
    (T1 las trata como vacías).
    """
    grupos: Dict[int, Dict[str, List[Dict[str, Any]]]] = {}
    for clave in CLAVES:
        for fila in registros.get(clave) or []:
            numero = _numero(fila.get("infoplaza_numero"))
            if numero is None:
                continue
            grupo = grupos.setdefault(numero, {c: [] for c in CLAVES})
            grupo[clave].append(fila)
    return grupos


# ---------------------------------------------------------------------------
# Cargadores (red: Supabase, solo lectura)
# ---------------------------------------------------------------------------
@dataclass
class DatosNacionales:
    infoplazas: List[Dict[str, Any]]
    registros: Dict[int, Dict[str, List[Dict[str, Any]]]]
    periodos: List[Periodo] = field(default_factory=list)


def _descargar_en_paralelo(tareas: List[Any]) -> List[Tuple[Any, Optional[str]]]:
    """Ejecuta `tareas` (funciones sin argumentos que devuelven (datos, error)) a la vez.

    Devuelve los resultados EN EL ORDEN de `tareas` (no en el de llegada) hasta la primera con error: ese
    orden es el de la versión secuencial, así el error informado y las filas unidas son los mismos. Si una
    tarea falla, las que aún no empezaron se cancelan; una excepción se propaga como en la versión secuencial.
    Cada tarea es un GET independiente: el manager solo comparte estado de solo lectura (url, clave); su caché del
    catálogo (`_infoplazas_cache`) la toca únicamente la tarea del catálogo, que es una sola.
    """
    if not tareas:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_HILOS_DESCARGA, len(tareas)), thread_name_prefix="metas2027") as pool:
        futuros = [pool.submit(tarea) for tarea in tareas]
        resultados: List[Tuple[Any, Optional[str]]] = []
        try:
            for futuro in futuros:
                resultado = futuro.result()
                resultados.append(resultado)
                if resultado[1]:
                    break
        finally:
            for futuro in futuros:
                futuro.cancel()
    return resultados


def cargar_nacional(hoy: date, manager=None) -> Tuple[Optional[DatosNacionales], Optional[str]]:
    """Catálogo + registros de todas las Infoplazas de septiembre 2026 al mes de `hoy`.

    Bloqueante (pensado para correr en `CargaNacionalThread`). El catálogo y cada tabla × período se
    descargan a la vez (S14); el resultado es el mismo que descargándolos uno tras otro. Devuelve
    (None, error) si el catálogo o cualquier descarga falla o llega incompleta (el primer error en el orden
    catálogo, tabla, período); nunca datos parciales.
    """
    manager = _manager(manager)
    periodos = periodos_hasta(hoy)
    tareas = [lambda: catalogo_infoplazas(manager)]
    tareas += [lambda c=clave, p=periodo: manager.get_registros_metas2027(c, [p])
               for clave in CLAVES for periodo in periodos]
    resultados = _descargar_en_paralelo(tareas)
    for _, err in resultados:
        if err:
            return None, err
    catalogo = resultados[0][0]
    por_clave: Dict[str, List[Dict[str, Any]]] = {clave: [] for clave in CLAVES}
    siguientes = iter(resultados[1:])
    for clave in CLAVES:
        for _ in periodos:
            por_clave[clave].extend(next(siguientes)[0])
    return DatosNacionales(catalogo, agrupar_por_infoplaza(por_clave), periodos), None


def cargar_infoplaza(numero: int, hoy: date, locales: Optional[Mapping[Periodo, Mapping[str, List[Dict[str, Any]]]]] = None,
                     manager=None) -> Tuple[Optional[Dict[str, List[Dict[str, Any]]]], Optional[str]]:
    """Registros de una Infoplaza (forma de T1) de septiembre 2026 al mes de `hoy`.

    `locales`: ``{(año, cuatrimestre): registros_locales(...)}``; esos períodos salen de lo local (D14) y no se
    descargan; el resto, de Supabase. Devuelve (None, error) ante cualquier fallo.
    """
    manager = _manager(manager)
    locales = locales or {}
    remotos = [(clave, periodo) for periodo in periodos_hasta(hoy) if periodo not in locales for clave in CLAVES]
    resultados = _descargar_en_paralelo(
        [lambda c=clave, p=periodo: manager.get_registros_metas2027(c, [p], infoplaza_numero=numero)
         for clave, periodo in remotos])
    for _, err in resultados:
        if err:
            return None, err
    descargados = dict(zip(remotos, (filas for filas, _ in resultados)))
    resultado: Dict[str, List[Dict[str, Any]]] = {c: [] for c in CLAVES}
    for periodo in periodos_hasta(hoy):          # mismo orden que la versión secuencial: por período, cada tabla en el suyo
        for clave in CLAVES:
            if periodo in locales:
                resultado[clave].extend(locales[periodo].get(clave) or [])
            else:
                resultado[clave].extend(descargados[(clave, periodo)])
    return resultado, None


# ---------------------------------------------------------------------------
# Datos locales (D14)
# ---------------------------------------------------------------------------
_CAMPO_LOCAL = {"capacitaciones": "capacitaciones", "virtuales": "cursos_virtuales", "actividades": "otras_actividades"}


def registros_locales(infoplaza_id, anio: int, cuatrimestre: int, db=None) -> Dict[str, List[Dict[str, Any]]]:
    """Registros de la Infoplaza cargada, de las tablas locales, con la forma de T1 y `anio` puesto.

    Solo lee (`get_informe_cuatrimestral_local`). Los registros locales no siempre traen el año:
    `metas2027_evaluacion.con_anio` lo rellena (copias; no se muta lo leído).
    """
    if db is None:
        from database_manager import db as db_global
        db = db_global
    informe = db.get_informe_cuatrimestral_local(str(infoplaza_id), int(anio), int(cuatrimestre)) or {}
    return {clave: evaluacion.con_anio(informe.get(campo) or [], int(anio)) for clave, campo in _CAMPO_LOCAL.items()}


# ---------------------------------------------------------------------------
# Histórico 2025-26 (copia fija en Supabase; D9 «Google Sheets (ResultadoMetas)»)
# ---------------------------------------------------------------------------
HISTORICO_TABLA = "metas_historico_2025_2026"


class HistoricoMeta(NamedTuple):
    """Una meta del Acuerdo de Metas 2025-26, tal como cerró (columnas de «ResultadoMetas» / «Metas»)."""
    clave: str          # prefijo de las columnas `<clave>_valor` y `<clave>_logrado` en la tabla
    columna_hoja: str   # encabezado normalizado en «ResultadoMetas» y nombre en la hoja «Metas»
    nombre: str         # nombre visible (metas_config.ACTIVIDADES)
    peso: float         # puntos que vale (la hoja «Metas», columna Porcentaje)
    meta_total: float   # cantidad que cumple la meta (la hoja «Metas», columna Total)
    bonus: bool = False


# Orden de `metas_config.ACTIVIDADES`; pesos y totales congelados al cierre (ago 2026).
HISTORICO_METAS: Tuple[HistoricoMeta, ...] = (
    HistoricoMeta("pv_usuario", "P.V. USUARIO", "Plataformas Virtuales - Usuarios", 10, 100),
    HistoricoMeta("pv_dinamizador", "P.V. DINAMIZADOR", "Plataformas Virtuales - Dinamizador", 10, 20),
    HistoricoMeta("virtuales", "VIRTUALES", "Capacitaciones Internas Virtuales", 15, 50),
    HistoricoMeta("otras_capacit", "Otras CAPACIT.", "Capacitaciones Usuarios", 15, 20),
    HistoricoMeta("otras_actividades", "Otras Actividades", "Otras Actividades Usuarios", 10, 20),
    HistoricoMeta("rs_publicar", "RS-Publicar", "Redes Sociales - Publicaciones", 7.5, 150),
    HistoricoMeta("rs_compartir", "RS-Compartir", "Redes Sociales - Compartir", 7.5, 150),
    HistoricoMeta("mesas", "Mesas", "Mesas de Transformación", 15, 3),
    HistoricoMeta("buenas_acciones", "Buenas Acciones", "Día de las Buenas Acciones", 5, 1),
    HistoricoMeta("dia_internet", "DÍA DEL INTERNET", "Día del Internet", 5, 1),
    HistoricoMeta("bonus", "BONUS", "Especialidad (Bonus) ⭐", 10, 1, bonus=True),
)

# (sufijo de columna `reporte_<sufijo>`, encabezado en la hoja): meses del período nov 2025 - ago 2026.
HISTORICO_MESES: Tuple[Tuple[str, str], ...] = (
    ("2025_11", "Noviembre"), ("2025_12", "Diciembre"), ("2026_01", "Enero"), ("2026_02", "Febrero"),
    ("2026_03", "Marzo"), ("2026_04", "Abril"), ("2026_05", "Mayo"), ("2026_06", "Junio"),
    ("2026_07", "Julio"), ("2026_08", "Agosto"),
)


def cargar_historico(manager=None, infoplaza_numero=None) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """Filas de `metas_historico_2025_2026` (una por Infoplaza), ordenadas por número. Solo GET.

    Con `infoplaza_numero` trae solo esa Infoplaza (lista vacía si no estuvo en el cierre). Sin él, una
    tabla vacía es un error («falta importar»), no datos en blanco. Ante cualquier fallo o descarga
    incompleta devuelve (None, error), nunca datos parciales.
    """
    consulta = "select=*&order=infoplaza_numero.asc"
    if infoplaza_numero is not None:
        numero = _numero(infoplaza_numero)
        if numero is None:
            return None, f"{HISTORICO_TABLA}: número de Infoplaza inválido"
        consulta += f"&infoplaza_numero=eq.{numero}"
    filas, err = _manager(manager).fetch_all(HISTORICO_TABLA, consulta)
    if err:
        return None, err
    if not filas and infoplaza_numero is None:
        return None, f"{HISTORICO_TABLA}: la tabla está vacía (falta importar el histórico 2025-26)"
    return filas, None


# ---------------------------------------------------------------------------
# Hilos (la UI solo se conecta a la señal)
# ---------------------------------------------------------------------------
class _CargaThread(QThread):
    """Ejecuta una carga bloqueante fuera del hilo de la UI y emite (datos | None, error)."""
    datos_listos = pyqtSignal(object, str)

    def _cargar(self):
        raise NotImplementedError

    def run(self):
        resultado, error = None, ""
        try:
            resultado, err = self._cargar()
            if err or resultado is None:
                resultado, error = None, str(err or "sin datos")
        except Exception as exc:
            resultado, error = None, str(exc) or exc.__class__.__name__
        self.datos_listos.emit(resultado, error)


class CargaNacionalThread(_CargaThread):
    """Carga nacional (`cargar_nacional`) en segundo plano."""

    def __init__(self, hoy: date, manager=None, parent=None):
        super().__init__(parent)
        self.hoy = hoy
        self.manager = manager

    def _cargar(self):
        return cargar_nacional(self.hoy, self.manager)


class CargaInfoplazaThread(_CargaThread):
    """Carga de una Infoplaza (`cargar_infoplaza`) en segundo plano."""

    def __init__(self, numero: int, hoy: date, locales=None, manager=None, parent=None):
        super().__init__(parent)
        self.numero = numero
        self.hoy = hoy
        self.locales = locales
        self.manager = manager

    def _cargar(self):
        return cargar_infoplaza(self.numero, self.hoy, self.locales, self.manager)


class CargaHistoricoThread(_CargaThread):
    """Histórico 2025-26 (`cargar_historico`, solo GET) en segundo plano: una Infoplaza (`numero`) o todas (None).

    Una Infoplaza que no estuvo en el cierre entrega la lista vacía (no es un error).
    """

    def __init__(self, numero: Optional[int] = None, manager=None, parent=None):
        super().__init__(parent)
        self.numero = numero
        self.manager = manager

    def _cargar(self):
        return cargar_historico(self.manager, self.numero)
