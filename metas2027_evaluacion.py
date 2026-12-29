"""Evaluación mensual de las Metas 2027 (Etapa 2, T1): cálculo puro.

Sin UI, sin base de datos y sin red: parte de diccionarios de registros (los mismos que usa el Informe
Cuatrimestral, más el año) y de una fecha «hoy» que siempre se pasa de fuera (nunca lee el reloj del sistema).
Reutiliza las reglas de Etapa 1 (`metas2027_reglas`): puntos por registro, `porcentaje`,
`COMPROMISOS`, `meses_evaluados`. Fuente: propuesta-metas-2027/PROPUESTA.md §2 y `evaluar` del mockup
(propuesta-metas-2027/index.html:252-268); decisiones D1-D8 y D13 de odd/tasks/metas-2027-etapa2.md.

Convenciones
------------
* Un «registro» es un dict con `mes` («Septiembre»…), `anio` (int) y los campos de Etapa 1
  (`categoria`, `horas`, `imparte` / `participante` / `responsable`, y `tema` / `curso` / `actividad`).
  Un registro sin mes válido, o con mes pero sin año, no se puede ubicar: no suma en ningún mes y se
  cuenta aparte (`sin_mes`, D6). `con_anio` rellena el año de los registros locales que no lo traen.
* Los registros de una Infoplaza van agrupados por compromiso: `{"capacitaciones": [...],
  "virtuales": [...], "actividades": [...]}` (las claves de `metas2027_reglas.COMPROMISOS`).
* Los porcentajes se calculan en décimas enteras (65.0 % = 650) para no acumular error de coma flotante.
* Máximo del mes con los tres compromisos vigentes: 35 + 15 + 15 = 65.0 % (S3). Formación continua,
  Redes sociales y Desafío del mes son «Pendiente de definir»: no aportan nada (S1).

Bandas de color (D1: se juzgan contra el 65 % alcanzable, mismas proporciones que el mockup
`col()`: ≥ 90 verde, ≥ 60 ámbar, resto rojo, `index.html:280`)
    verde  total ≥ 58.5  (90 % de 65)
    ámbar  total ≥ 39.0  (60 % de 65)
    rojo   total <  39.0
"""
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from math import floor
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import metas2027_reglas as R

CLAVES_COMPROMISO: Tuple[str, ...] = tuple(R.COMPROMISOS)

TEXTO_PENDIENTE = "Pendiente de definir"
AVISO_MAXIMO = "Se evalúan 3 de 5 compromisos: por ahora el máximo posible es 65 %"

MAXIMO_DECIMAS = sum(c.valor for c in R.COMPROMISOS.values()) * 10     # 650
MAXIMO = MAXIMO_DECIMAS / 10                                           # 65.0
UMBRAL_VERDE_DECIMAS = MAXIMO_DECIMAS * 90 // 100                      # 585
UMBRAL_AMBAR_DECIMAS = MAXIMO_DECIMAS * 60 // 100                      # 390
UMBRAL_VERDE = UMBRAL_VERDE_DECIMAS / 10                               # 58.5
UMBRAL_AMBAR = UMBRAL_AMBAR_DECIMAS / 10                               # 39.0
CIEN_DECIMAS = 1000

ABREVIATURAS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

Mes = Tuple[int, int]      # (año, mes 1-12)


# ---------------------------------------------------------------------------
# Compromisos pendientes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Pendiente:
    clave: str
    nombre: str
    texto: str = TEXTO_PENDIENTE


PENDIENTES: Tuple[Pendiente, ...] = (
    Pendiente("formacion", "Formación continua del Dinamizador"),
    Pendiente("redes", "Redes sociales"),
    Pendiente("desafio", "Desafío del mes"),
)


# ---------------------------------------------------------------------------
# Utilidades numéricas
# ---------------------------------------------------------------------------
def _redondear_mitad_arriba(valor: Fraction) -> int:
    return floor(valor + Fraction(1, 2))


def media_decimas(valores: Sequence[int]) -> Optional[int]:
    """Media de valores en décimas, a una décima y .05 hacia arriba; None si no hay valores."""
    valores = list(valores)
    if not valores:
        return None
    return _redondear_mitad_arriba(Fraction(sum(valores), len(valores)))


def _a_decimas(porcentaje) -> int:
    return round(porcentaje * 10)


def banda_decimas(total_decimas: int) -> str:
    """«verde» / «ambar» / «rojo» de un total en décimas, contra el 65 % alcanzable (D1)."""
    if total_decimas >= UMBRAL_VERDE_DECIMAS:
        return "verde"
    if total_decimas >= UMBRAL_AMBAR_DECIMAS:
        return "ambar"
    return "rojo"


def banda(total) -> str:
    """Banda de color de un % del mes (58.5 verde, 39.0 ámbar, menos rojo)."""
    return banda_decimas(_a_decimas(total))


def aviso_sin_mes(n: int) -> Optional[str]:
    """Aviso de registros que no suman por no tener mes (D6); None si no hay."""
    if n <= 0:
        return None
    return "1 registro sin mes: no suma" if n == 1 else f"{n} registros sin mes: no suman"


# ---------------------------------------------------------------------------
# Meses y etiquetas
# ---------------------------------------------------------------------------
def meses_hasta(hoy: date) -> List[Mes]:
    """Meses evaluados: septiembre 2026 hasta el mes de `hoy` (D8); vacío antes de septiembre 2026."""
    return R.meses_evaluados(hoy)


def mes_iniciado(anio: int, mes: int, hoy: date) -> bool:
    return (anio, mes) in meses_hasta(hoy)


def nombre_mes_anio(anio: int, mes: int) -> str:
    return f"{R.MESES[mes - 1]} {anio}"


def etiqueta_corta(anio: int, mes: int) -> str:
    """«Sep 26»."""
    return f"{ABREVIATURAS[mes - 1]} {str(anio)[-2:]}"


def etiqueta_mes(anio: int, mes: int, hoy: date) -> str:
    """«Diciembre 2026 (en curso)»; los meses posteriores a `hoy` llevan « (sin iniciar)»."""
    texto = nombre_mes_anio(anio, mes)
    if (anio, mes) == (hoy.year, hoy.month):
        return f"{texto} (en curso)"
    return f"{texto} (sin iniciar)" if (anio, mes) > (hoy.year, hoy.month) else texto


def _rango(hoy: date, desde: Optional[Mes], hasta: Optional[Mes]) -> List[Mes]:
    """Meses evaluados dentro de [desde, hasta]; si desde > hasta se intercambian (mockup :385)."""
    meses = meses_hasta(hoy)
    if desde is not None and hasta is not None and desde > hasta:
        desde, hasta = hasta, desde
    return [m for m in meses if (desde is None or m >= desde) and (hasta is None or m <= hasta)]


# ---------------------------------------------------------------------------
# Registros
# ---------------------------------------------------------------------------
def _entero(valor: Any) -> Optional[int]:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def con_anio(registros: Iterable[Dict[str, Any]], anio: int) -> List[Dict[str, Any]]:
    """Copias de los registros con `anio` puesto donde falta (los de la tabla local no lo traen)."""
    resultado = []
    for registro in registros:
        copia = dict(registro)
        if _entero(copia.get("anio")) is None:
            copia["anio"] = anio
        resultado.append(copia)
    return resultado


def _ubicar(registro: Mapping[str, Any]) -> Optional[Mes]:
    """(año, mes) del registro, o None si no tiene mes válido o no se sabe su año."""
    nombre = R.nombre_mes(registro.get("mes"))
    anio = _entero(registro.get("anio"))
    if nombre is None or anio is None:
        return None
    return anio, R.MESES.index(nombre) + 1


def _sin_mes_en_alcance(registro: Mapping[str, Any], anio: int, mes: int) -> bool:
    """Un registro sin ubicar avisa en el mes evaluado salvo que declare otro año o cuatrimestre."""
    anio_registro = _entero(registro.get("anio"))
    cuatrimestre = _entero(registro.get("cuatrimestre"))
    if anio_registro is not None and anio_registro != anio:
        return False
    return cuatrimestre is None or cuatrimestre == R.cuatrimestre_de_mes(mes)


def _desglose(clave: str, registro: Mapping[str, Any]) -> R.Puntos:
    categoria = R.normalizar_categoria(registro.get("categoria"))
    if clave == "capacitaciones":
        return R.puntos_capacitacion(categoria, registro.get("horas"), registro.get("imparte"))
    if clave == "virtuales":
        return R.puntos_curso_virtual(categoria, registro.get("horas"), registro.get("participante"))
    if clave == "actividades":
        return R.puntos_actividad(registro.get("horas"), registro.get("responsable"))
    raise KeyError(clave)


def puntos_registro(clave: str, registro: Mapping[str, Any]) -> int:
    """Puntos meta de un registro (igual que «Puntos meta» del Informe, con la categoría normalizada)."""
    return _desglose(clave, registro).total


# ---------------------------------------------------------------------------
# Evaluación de un mes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CompromisoMes:
    clave: str
    nombre: str
    meta: int
    valor: int
    puntos: int
    decimas: int           # % del compromiso en décimas (máximo valor × 10)
    n_registros: int       # registros ubicados en el mes
    sin_mes: int           # registros que no se pueden ubicar y no suman

    @property
    def pct(self) -> float:
        return self.decimas / 10

    @property
    def progreso(self) -> float:
        """0..1 para la barra: puntos / meta con tope en 1."""
        return min(max(self.puntos, 0) / self.meta, 1.0)

    @property
    def faltan(self) -> int:
        return max(0, self.meta - self.puntos)

    @property
    def excedente(self) -> int:
        return max(0, self.puntos - self.meta)

    @property
    def estado(self) -> str:
        """«falta» | «cumplida» | «superada»."""
        return "falta" if self.puntos < self.meta else "superada" if self.puntos > self.meta else "cumplida"

    @property
    def texto_estado(self) -> str:
        if self.estado == "falta":
            return f"Faltan {self.faltan} pts"
        return "Meta cumplida" if self.estado == "cumplida" else f"Meta superada (+{self.excedente} pts)"


@dataclass(frozen=True)
class EvaluacionMes:
    anio: int
    mes: int
    compromisos: Tuple[CompromisoMes, ...]
    pendientes: Tuple[Pendiente, ...]
    total_decimas: int
    sin_registros: bool    # ningún registro ubicado en el mes (D3: el mes cuenta 0 %)
    sin_mes: int           # registros sin mes: no suman (D6)
    actual: bool
    bono: float = 0.0      # Desafío pendiente de definir

    @property
    def nombre(self) -> str:
        return R.MESES[self.mes - 1]

    @property
    def total(self) -> float:
        return self.total_decimas / 10

    @property
    def maximo(self) -> float:
        return MAXIMO

    @property
    def banda(self) -> str:
        return banda_decimas(self.total_decimas)

    def compromiso(self, clave: str) -> CompromisoMes:
        for c in self.compromisos:
            if c.clave == clave:
                return c
        raise KeyError(clave)


def _compromiso_mes(clave: str, registros: Iterable[Mapping[str, Any]], anio: int, mes: int) -> CompromisoMes:
    comp = R.COMPROMISOS[clave]
    puntos = n_registros = sin_mes = 0
    for registro in registros or ():
        ubicacion = _ubicar(registro)
        if ubicacion is None:
            sin_mes += _sin_mes_en_alcance(registro, anio, mes)
        elif ubicacion == (anio, mes):
            n_registros += 1
            puntos += puntos_registro(clave, registro)
    decimas = _a_decimas(R.porcentaje(puntos, comp.meta, comp.valor))
    return CompromisoMes(clave, comp.nombre, comp.meta, comp.valor, puntos, decimas, n_registros, sin_mes)


def evaluar_mes(registros: Mapping[str, Iterable[Mapping[str, Any]]], anio: int, mes: int,
                hoy: date) -> Optional[EvaluacionMes]:
    """Evalúa un mes de una Infoplaza; None si el mes aún no inicia o es anterior a septiembre 2026 (D8)."""
    if not mes_iniciado(anio, mes, hoy):
        return None
    compromisos = tuple(_compromiso_mes(clave, registros.get(clave, ()), anio, mes) for clave in CLAVES_COMPROMISO)
    return EvaluacionMes(
        anio=anio, mes=mes, compromisos=compromisos, pendientes=PENDIENTES,
        total_decimas=sum(c.decimas for c in compromisos),
        sin_registros=not any(c.n_registros for c in compromisos),
        sin_mes=sum(c.sin_mes for c in compromisos),
        actual=(anio, mes) == (hoy.year, hoy.month))


def tira_mensual(registros: Mapping[str, Iterable[Mapping[str, Any]]], hoy: date,
                 desde: Optional[Mes] = None, hasta: Optional[Mes] = None) -> List[EvaluacionMes]:
    """Una evaluación por mes evaluado dentro del rango (por defecto sep 2026 → mes actual)."""
    return [evaluar_mes(registros, a, m, hoy) for a, m in _rango(hoy, desde, hasta)]


# ---------------------------------------------------------------------------
# Acumulado de una Infoplaza
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Acumulado:
    n_meses: int
    con_datos: int                      # meses con al menos un registro (para mostrar el chip de la tira)
    promedio_decimas: Optional[int]     # media de los totales de los meses evaluados (vacíos = 0, D3/D7)
    meses_100: int                      # meses con 100 % o más (hoy inalcanzable: máximo 65 %)
    meses_maximo: int                   # meses en el máximo alcanzable (65.0 %)
    desde: Optional[Mes]
    hasta: Optional[Mes]

    @property
    def promedio(self) -> Optional[float]:
        return None if self.promedio_decimas is None else self.promedio_decimas / 10


def acumulado(evaluaciones: Sequence[EvaluacionMes]) -> Acumulado:
    """Acumulado de un rango = promedio de los totales de sus meses (80, 100 y 90 dan 90)."""
    totales = [e.total_decimas for e in evaluaciones]
    return Acumulado(
        n_meses=len(totales),
        con_datos=sum(not e.sin_registros for e in evaluaciones),
        promedio_decimas=media_decimas(totales),
        meses_100=sum(t >= CIEN_DECIMAS for t in totales),
        meses_maximo=sum(t >= MAXIMO_DECIMAS for t in totales),
        desde=(evaluaciones[0].anio, evaluaciones[0].mes) if evaluaciones else None,
        hasta=(evaluaciones[-1].anio, evaluaciones[-1].mes) if evaluaciones else None)


# ---------------------------------------------------------------------------
# Detalle de un compromiso (S8)
# ---------------------------------------------------------------------------
_CAMPO_TEMA = {"capacitaciones": "tema", "virtuales": "curso", "actividades": "actividad"}
_CAMPO_QUIEN = {"capacitaciones": "imparte", "virtuales": "participante", "actividades": "responsable"}


@dataclass(frozen=True)
class FilaDetalle:
    tema: str
    categoria: str
    horas: Any
    quien: Optional[str]
    pts_categoria: int
    pts_duracion: int
    pts_quien: int
    puntos: int
    registro: Mapping[str, Any]


@dataclass(frozen=True)
class Detalle:
    clave: str
    nombre: str
    meta: int
    valor: int
    filas: List[FilaDetalle]
    total_puntos: int
    sin_mes: int


def detalle_compromiso(registros: Iterable[Mapping[str, Any]], clave: str, anio: int, mes: int) -> Detalle:
    """Filas del mes de un compromiso, de más a menos puntos (D5; los empates conservan el orden de carga)."""
    comp = R.COMPROMISOS[clave]
    filas: List[FilaDetalle] = []
    sin_mes = 0
    for registro in registros or ():
        ubicacion = _ubicar(registro)
        if ubicacion is None:
            sin_mes += _sin_mes_en_alcance(registro, anio, mes)
        elif ubicacion == (anio, mes):
            p = _desglose(clave, registro)
            filas.append(FilaDetalle(
                tema=str(registro.get(_CAMPO_TEMA[clave]) or "").strip(),
                categoria=R.normalizar_categoria(registro.get("categoria")),
                horas=registro.get("horas"), quien=registro.get(_CAMPO_QUIEN[clave]),
                pts_categoria=p.categoria, pts_duracion=p.duracion, pts_quien=p.quien, puntos=p.total,
                registro=registro))
    filas.sort(key=lambda f: -f.puntos)      # sort estable
    return Detalle(clave, comp.nombre, comp.meta, comp.valor, filas, sum(f.puntos for f in filas), sin_mes)


# ---------------------------------------------------------------------------
# Vista nacional: Infoplazas, promedios y ranking (S10)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilaMes:
    numero: int
    nombre: str
    regional: str
    evaluacion: EvaluacionMes


def _numero(info: Mapping[str, Any]) -> int:
    n = _entero(info.get("numero"))
    return n if n is not None else 10 ** 9


def _registros_de(registros_por_infoplaza: Mapping[Any, Any], numero: int) -> Mapping[str, Any]:
    for clave in (numero, str(numero)):
        if clave in registros_por_infoplaza:
            return registros_por_infoplaza[clave] or {}
    return {}


def _abiertas(infoplazas: Iterable[Mapping[str, Any]], regional: Optional[str] = None):
    """Infoplazas abiertas (las cerradas no cuentan, D3), opcionalmente de una regional."""
    return [i for i in infoplazas if not i.get("cerrada") and (not regional or i.get("regional") == regional)]


def evaluar_infoplazas(infoplazas: Iterable[Mapping[str, Any]],
                       registros_por_infoplaza: Mapping[Any, Mapping[str, Iterable[Mapping[str, Any]]]],
                       anio: int, mes: int, hoy: date) -> List[FilaMes]:
    """Un mes de todas las Infoplazas abiertas del catálogo; sin informe = sin registros = 0 % (D3).

    `infoplazas`: dicts con `numero`, `nombre`, `regional` y `cerrada` (bool). Lista vacía si el mes no inicia.
    """
    if not mes_iniciado(anio, mes, hoy):
        return []
    filas = []
    for info in _abiertas(infoplazas):
        numero = _numero(info)
        filas.append(FilaMes(numero, str(info.get("nombre") or ""), str(info.get("regional") or ""),
                             evaluar_mes(_registros_de(registros_por_infoplaza, numero), anio, mes, hoy)))
    return filas


@dataclass(frozen=True)
class PuestoRanking:
    posicion: int
    fila: FilaMes


def ranking(filas: Sequence[FilaMes], regional: Optional[str] = None,
            busqueda: Optional[str] = None) -> List[PuestoRanking]:
    """Total del mes de mayor a menor; empates por N.º ascendente; puestos seguidos tras filtrar (D4).

    `busqueda`: subcadena, sin distinguir mayúsculas, del nombre o del número.
    """
    texto = (busqueda or "").strip().casefold()
    elegidas = [f for f in filas
                if (not regional or f.regional == regional)
                and (not texto or texto in f.nombre.casefold() or texto in str(f.numero))]
    elegidas.sort(key=lambda f: (-f.evaluacion.total_decimas, f.numero))
    return [PuestoRanking(i, f) for i, f in enumerate(elegidas, 1)]


@dataclass(frozen=True)
class PromedioRegional:
    regional: str
    n_infoplazas: int
    promedio_decimas: int

    @property
    def promedio(self) -> float:
        return self.promedio_decimas / 10


@dataclass(frozen=True)
class PromedioCompromiso:
    clave: str
    nombre: str
    meta: int
    valor: int
    pct_decimas: int
    puntos_decimas: int

    @property
    def pct(self) -> float:
        return self.pct_decimas / 10

    @property
    def puntos(self) -> float:
        return self.puntos_decimas / 10


@dataclass(frozen=True)
class ResumenNacional:
    n_infoplazas: int
    promedio_decimas: Optional[int]
    por_regional: List[PromedioRegional]
    por_compromiso: Dict[str, PromedioCompromiso]
    en_100: int                      # total ≥ 100 % (inalcanzable hoy)
    bajo: int                        # banda roja, sin contar «sin registros»
    sin_registros: int
    conteo_bandas: Dict[str, int]    # todas las filas, «sin registros» incluidas

    @property
    def promedio(self) -> Optional[float]:
        return None if self.promedio_decimas is None else self.promedio_decimas / 10


def resumen_nacional(filas: Sequence[FilaMes], regional: Optional[str] = None) -> ResumenNacional:
    """Promedios (media de las Infoplazas, D2) y KPIs de un mes; `regional` limita el cálculo."""
    filas = [f for f in filas if not regional or f.regional == regional]
    evaluaciones = [f.evaluacion for f in filas]
    por_regional: Dict[str, List[int]] = {}
    for f in filas:
        por_regional.setdefault(f.regional, []).append(f.evaluacion.total_decimas)
    regionales = [PromedioRegional(nombre, len(v), media_decimas(v)) for nombre, v in por_regional.items()]
    regionales.sort(key=lambda r: (-r.promedio_decimas, r.regional))
    por_compromiso = {}
    for clave in CLAVES_COMPROMISO:
        comp = R.COMPROMISOS[clave]
        actuales = [e.compromiso(clave) for e in evaluaciones]
        por_compromiso[clave] = PromedioCompromiso(
            clave, comp.nombre, comp.meta, comp.valor,
            media_decimas([c.decimas for c in actuales]) or 0,
            media_decimas([c.puntos * 10 for c in actuales]) or 0)
    bandas = {"verde": 0, "ambar": 0, "rojo": 0}
    for e in evaluaciones:
        bandas[e.banda] += 1
    return ResumenNacional(
        n_infoplazas=len(filas),
        promedio_decimas=media_decimas([e.total_decimas for e in evaluaciones]),
        por_regional=regionales, por_compromiso=por_compromiso,
        en_100=sum(e.total_decimas >= CIEN_DECIMAS for e in evaluaciones),
        bajo=sum(e.banda == "rojo" and not e.sin_registros for e in evaluaciones),
        sin_registros=sum(e.sin_registros for e in evaluaciones),
        conteo_bandas=bandas)


# ---------------------------------------------------------------------------
# Acumulado nacional (S11)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FilaAcumulado:
    numero: int
    nombre: str
    regional: str
    tira: List[EvaluacionMes]
    acumulado: Acumulado


@dataclass(frozen=True)
class ResultadoAcumulado:
    meses: List[Mes]
    filas: List[FilaAcumulado]
    n_infoplazas: int
    promedio_decimas: Optional[int]
    con_100: int                     # promedio ≥ 100 % (inalcanzable hoy)
    bajo: int                        # promedio en banda roja, sin contar las que no tienen registros en el rango

    @property
    def promedio(self) -> Optional[float]:
        return None if self.promedio_decimas is None else self.promedio_decimas / 10


def acumulado_infoplazas(infoplazas: Iterable[Mapping[str, Any]],
                         registros_por_infoplaza: Mapping[Any, Mapping[str, Iterable[Mapping[str, Any]]]],
                         hoy: date, desde: Optional[Mes] = None, hasta: Optional[Mes] = None,
                         regional: Optional[str] = None) -> ResultadoAcumulado:
    """Acumulado por Infoplaza abierta sobre un rango de meses (por defecto sep 2026 → mes actual, D7).

    Ordenado por promedio descendente, empates por N.º. Sin meses evaluados no hay filas.
    """
    meses = _rango(hoy, desde, hasta)
    filas: List[FilaAcumulado] = []
    if meses:
        for info in _abiertas(infoplazas, regional):
            numero = _numero(info)
            registros = _registros_de(registros_por_infoplaza, numero)
            tira = [evaluar_mes(registros, a, m, hoy) for a, m in meses]
            filas.append(FilaAcumulado(numero, str(info.get("nombre") or ""), str(info.get("regional") or ""),
                                       tira, acumulado(tira)))
    filas.sort(key=lambda f: (-f.acumulado.promedio_decimas, f.numero))
    promedios = [f.acumulado.promedio_decimas for f in filas]
    return ResultadoAcumulado(
        meses=meses, filas=filas, n_infoplazas=len(filas), promedio_decimas=media_decimas(promedios),
        con_100=sum(p >= CIEN_DECIMAS for p in promedios),
        # Same rule as the national view (L19): Infoplazas with no records in the range are not «bajo».
        bajo=sum(banda_decimas(f.acumulado.promedio_decimas) == "rojo" and f.acumulado.con_datos > 0 for f in filas))
