"""Metas 2027 · Etapa 2 (T11, S10, S11, D11-D13): libro Excel de «Vista nacional» y de «Acumulado».

Módulo puro, sin Qt ni red: recibe las filas que la vista ya calculó con la API de `metas2027_evaluacion` (T1) y los
encabezados de la tabla que se ve, arma una `TablaExcel` y la guarda como .xlsx con openpyxl (el mismo motor que usan
las otras exportaciones de la app; no se agrega ninguna dependencia).

Reglas del libro (D11-D13):
* Las mismas columnas, en el mismo orden y las mismas filas que la tabla de la pantalla (ya filtradas por regional y
  búsqueda). La única diferencia: la celda de un compromiso muestra «% / puntos» en dos líneas y en el Excel los
  puntos van en su propia columna «… pts» a la derecha del %, para no perderlos.
* Porcentajes como números con un decimal y el símbolo (formato `0.0" %"`, valor en unidades de %: la celda guarda 35.0 y
  se ve «35.0 %»); puntos, puestos y N.º como enteros (formato `0`). Un mes sin registros en «Acumulado» y los compromisos pendientes de definir (D12) son «—»;
  el total de una Infoplaza sin registros dice «sin registros», como la tabla.
* Sin filas de título ni metadatos: encabezado en la fila 1 (negrita, inmovilizado) y los datos debajo.
* openpyxl se importa solo al guardar, así que armar la tabla no necesita nada pesado.
"""
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

import metas2027_evaluacion as evaluacion
import metas2027_reglas as reglas

RAYA = "—"
TEXTO_SIN_REGISTROS = "sin registros"
FORMATO_PORCENTAJE = '0.0" %"'
FORMATO_ENTERO = "0"
HOJA_NACIONAL = "Vista nacional"
HOJA_ACUMULADO = "Acumulado"
HOJA_CUADRO = "Metas"                           # la hoja del «Cuadro de Metas» (`MetasTableView.exportar_excel`)
FORMATO_CUADRO_PROGRESO = "0.00%"               # el que el Cuadro pone a «Progreso (%)» (la celda guarda la fracción)
ENCABEZADOS_CUADRO = ("ID", "Infoplaza", "Regional", "Provincia", "Progreso (%)", "Estado", "Meses Subidos", "Total Meses",
                      "Metas al 100%", "Total Metas")

# Posiciones de las columnas de la tabla de «Vista nacional» (S10, L15): #, N.º, Infoplaza, Regional, Presenc., Virtual,
# Formac., Activ., Redes, Desafío, Total mes.
_NAC_COMPROMISOS = (("capacitaciones", 4), ("virtuales", 5), ("actividades", 7))
_NAC_PENDIENTES = (6, 8, 9)
_NAC_TOTAL = 10


@dataclass(frozen=True)
class TablaExcel:
    """Una hoja lista para guardar: encabezados, filas (valores ya tipados) y el formato numérico de cada columna."""
    hoja: str
    encabezados: Tuple[str, ...]
    filas: Tuple[Tuple[Any, ...], ...]
    formatos: Tuple[Optional[str], ...]                 # un formato por columna (None = general)
    comentarios: Dict[int, str] = field(default_factory=dict)    # índice de columna (0) → nota del encabezado


# ---------------------------------------------------------------------------
# Nombres de archivo (D11)
# ---------------------------------------------------------------------------
def _mes_anio(mes: Tuple[int, int]) -> str:
    anio, numero = mes
    return f"{reglas.MESES[numero - 1]}_{anio}"


def nombre_archivo_nacional(anio: int, mes: int) -> str:
    """«Metas2027_Diciembre_2026.xlsx» (D11: Metas2027_{mes}_{año})."""
    return f"Metas2027_{_mes_anio((anio, mes))}.xlsx"


def _para_nombre_de_archivo(texto: str) -> str:
    """«Chiriquí» → «Chiriqui», «Los Santos» → «Los_Santos»: sin acentos, solo letras y números, espacios como «_»."""
    sin_acentos = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9]+", "_", sin_acentos).strip("_")


def nombre_archivo_acumulado(desde: Tuple[int, int], hasta: Tuple[int, int], regional: Optional[str] = None) -> str:
    """«Metas2027_Acumulado_Septiembre_2026_a_Diciembre_2026.xlsx»; con un solo mes, «Metas2027_Acumulado_Noviembre_2026.xlsx».

    Con un filtro regional activo la regional va tras «Acumulado» («Metas2027_Acumulado_Chiriqui_Septiembre_2026_a_…»);
    sin filtro («Todas las regionales», vacío) no se agrega nada.
    """
    desde, hasta = tuple(desde), tuple(hasta)
    parte_regional = _para_nombre_de_archivo(regional or "")
    prefijo = f"Metas2027_Acumulado_{parte_regional}_" if parte_regional else "Metas2027_Acumulado_"
    if desde == hasta:
        return f"{prefijo}{_mes_anio(desde)}.xlsx"
    return f"{prefijo}{_mes_anio(desde)}_a_{_mes_anio(hasta)}.xlsx"


def nombre_archivo_cuadro(ahora: datetime) -> str:
    """«Metas_ADA_2025_2026_20261230_1507.xlsx»: el patrón `Metas_ADA_{AAAAMMDD_HHMM}` del Cuadro de Metas más el período."""
    return f"Metas_ADA_2025_2026_{ahora.strftime('%Y%m%d_%H%M')}.xlsx"


# ---------------------------------------------------------------------------
# Tablas
# ---------------------------------------------------------------------------
def _pct(decimas: int) -> float:
    return round(decimas / 10, 1)


def _nombre(fila) -> str:
    return fila.nombre or f"Infoplaza {fila.numero}"


def tabla_nacional(puestos: Sequence[Any], encabezados: Sequence[str]) -> TablaExcel:
    """Hoja de «Vista nacional» con las filas del ranking visible (`evaluacion.ranking`, ya filtrado).

    `encabezados` son los de la tabla de la pantalla (11, S10); a cada compromiso evaluado se le suma su columna «pts».
    """
    if len(encabezados) != 11:
        raise ValueError(f"la tabla de «Vista nacional» tiene 11 columnas, no {len(encabezados)}")
    activos = dict(_NAC_COMPROMISOS)
    cabecera, formatos, comentarios = [], [], {}
    for c, titulo in enumerate(encabezados):
        if c in (0, 1):
            formato = FORMATO_ENTERO
        elif c in activos.values() or c == _NAC_TOTAL:
            formato = FORMATO_PORCENTAJE
        else:
            formato = None                       # Infoplaza, Regional y los pendientes («—»)
        if c in _NAC_PENDIENTES:
            comentarios[len(cabecera)] = evaluacion.TEXTO_PENDIENTE
        cabecera.append(titulo)
        formatos.append(formato)
        if c in activos.values():
            cabecera.append(f"{titulo.split(' /')[0]} pts")
            formatos.append(FORMATO_ENTERO)
    filas = []
    for puesto in puestos:
        fila = puesto.fila
        e = fila.evaluacion
        valores = [puesto.posicion, fila.numero, _nombre(fila), fila.regional or RAYA]
        for clave in ("capacitaciones", "virtuales"):
            c = e.compromiso(clave)
            valores += [_pct(c.decimas), int(c.puntos)]
        valores.append(RAYA)                                               # Formac.: pendiente (D12)
        c = e.compromiso("actividades")
        valores += [_pct(c.decimas), int(c.puntos)]
        valores += [RAYA, RAYA]                                            # Redes y Desafío: pendientes (D12)
        valores.append(TEXTO_SIN_REGISTROS if e.sin_registros else _pct(e.total_decimas))
        filas.append(tuple(valores))
    return TablaExcel(HOJA_NACIONAL, tuple(cabecera), tuple(filas), tuple(formatos), comentarios)


def tabla_acumulado(filas_acumulado: Sequence[Any], encabezados: Sequence[str]) -> TablaExcel:
    """Hoja de «Acumulado» con las `FilaAcumulado` visibles (T1, ya filtradas por regional y búsqueda).

    `encabezados` son los de la tabla de la pantalla: «#», «N.º», «Infoplaza», «Regional», un mes por columna,
    «Meses al máximo (65 %)» y «Promedio acumulado».
    """
    n_meses = len(encabezados) - 6
    if n_meses < 0:
        raise ValueError("faltan columnas en la tabla de «Acumulado»")
    formatos = ([FORMATO_ENTERO, FORMATO_ENTERO, None, None] + [FORMATO_PORCENTAJE] * n_meses
                + [None, FORMATO_PORCENTAJE])
    filas = []
    for i, f in enumerate(filas_acumulado, 1):
        valores = [i, f.numero, _nombre(f), f.regional or RAYA]
        for ev in f.tira:
            valores.append(RAYA if ev.sin_registros else _pct(ev.total_decimas))
        a = f.acumulado
        valores += [f"{a.meses_maximo} de {a.n_meses}", _pct(a.promedio_decimas)]
        filas.append(tuple(valores))
    return TablaExcel(HOJA_ACUMULADO, tuple(encabezados), tuple(filas), tuple(formatos))


def tabla_cuadro(filas: Sequence[Any]) -> TablaExcel:
    """Hoja «Metas» del cuadro final 2025–2026: el mismo libro que exporta el Cuadro de Metas, desde lo congelado.

    `filas` son `metas2027_datos.FilaCuadro` (ya filtradas), en el orden en que se exportan: el Cuadro exporta sus
    filas en el orden de los datos, no en el de la pantalla. Columnas: ID, Infoplaza, Regional, Provincia,
    «Progreso (%)» (fracción con formato `0.00%`), Estado, Meses Subidos, Total Meses, Metas al 100%, Total Metas y,
    a continuación, las columnas de la hoja de origen (los 10 meses «Sí»/«No» y la cantidad de cada meta y del bonus).
    No lleva ningún dato de personas. Sin filas solo quedan las diez columnas base (la vista no deja exportar así).
    """
    columnas_hoja = tuple(h for h, _ in filas[0].reportes + filas[0].cantidades) if filas else ()
    encabezados = ENCABEZADOS_CUADRO + columnas_hoja
    formatos = tuple(FORMATO_CUADRO_PROGRESO if h == "Progreso (%)" else None for h in encabezados)
    registros = []
    for f in filas:
        base = (f.numero, f.nombre, f.regional, f.provincia, round(f.avance_decimas / 1000, 6), f.estado_texto,
                f.meses_subidos, f.meses_total, f.metas_completas, f.metas_total)
        registros.append(base + tuple(v for _, v in f.reportes) + tuple(v for _, v in f.cantidades))
    return TablaExcel(HOJA_CUADRO, encabezados, tuple(registros), formatos)


# ---------------------------------------------------------------------------
# Guardado
# ---------------------------------------------------------------------------
def guardar_excel_cuadro(tabla: TablaExcel, ruta) -> Path:
    """Escribe la hoja del cuadro final tal como la deja el Cuadro de Metas real (pandas + openpyxl): encabezado simple
    (sin negrita, relleno ni alineación), sin panel inmovilizado ni anchos de columna; solo el formato `0.00%` de «Progreso (%)»."""
    from openpyxl import Workbook

    libro = Workbook()
    hoja = libro.active
    hoja.title = tabla.hoja
    hoja.append(list(tabla.encabezados))
    for fila in tabla.filas:
        hoja.append(list(fila))
    for c, formato in enumerate(tabla.formatos, 1):
        if formato is None:
            continue
        for r in range(2, hoja.max_row + 1):
            hoja.cell(r, c).number_format = formato
    ruta = Path(ruta)
    libro.save(str(ruta))
    return ruta


def guardar_excel(tabla: TablaExcel, ruta) -> Path:
    """Escribe la hoja en `ruta` (.xlsx) y devuelve la ruta; si falla, la excepción llega a quien llama."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    libro = Workbook()
    hoja = libro.active
    hoja.title = tabla.hoja
    hoja.append(list(tabla.encabezados))
    for fila in tabla.filas:
        hoja.append(list(fila))
    relleno = PatternFill("solid", fgColor="E2E8F0")
    for c, celda in enumerate(hoja[1]):
        celda.font = Font(bold=True)
        celda.fill = relleno
        numerica = tabla.formatos[c] is not None
        celda.alignment = Alignment(horizontal="right" if numerica else "left", vertical="center", wrap_text=True)
        if c in tabla.comentarios:
            celda.comment = Comment(tabla.comentarios[c], "ADA Nova")
    for c, formato in enumerate(tabla.formatos, 1):
        ancho = max([len(str(tabla.encabezados[c - 1]))] + [len(str(f[c - 1])) for f in tabla.filas]) + 3
        hoja.column_dimensions[get_column_letter(c)].width = min(max(ancho, 6), 48)
        if formato is None:
            continue
        for r in range(2, hoja.max_row + 1):
            celda = hoja.cell(r, c)
            if isinstance(celda.value, (int, float)):
                celda.number_format = formato
            celda.alignment = Alignment(horizontal="right")
    hoja.freeze_panes = "A2"
    ruta = Path(ruta)
    libro.save(str(ruta))
    return ruta
