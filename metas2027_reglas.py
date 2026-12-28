"""Reglas de puntaje de las Metas mensuales (desde septiembre 2026).

Fuente: propuesta-metas-2027/PROPUESTA.md (secciones 2 y 3), basada en
«Metas Mensuales Web.pdf». Módulo puro: sin UI ni base de datos.
"""
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from math import floor
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# Primer período con reglas 2027: cuatrimestre 3 (septiembre a diciembre) de 2026.
INICIO_ANIO = 2026
INICIO_CUATRIMESTRE = 3

CATEGORIAS_CAPACITACION = [
    "Tecnología e Inteligencia Artificial (IA)",
    "Tecnología",
    "Idiomas",
    "Artes y Manualidades",
    "Emprendimiento y Desarrollo Laboral",
    "Apoyo y Refuerzo Escolar",
    "Formación Ciudadana y Comunitaria",
    "Belleza y Cuidado Personal",
    "Desarrollo Personal y Valores",
    "Otras",
]

CATEGORIAS_ACTIVIDAD = [
    "Cultural y Artística",
    "Voluntariado y Servicio Comunitario",
    "Cívica y Ciudadana",
    "Recreativa y de Convivencia",
    "Conmemorativa y Efemérides",
    "Salud y Bienestar",
    "Ambiental y Ecológica",
    "Institucional y Gubernamental",
    "Deportiva y Vida Activa",
    "Feria, Exposición y Emprendimiento Comunitario",
    "Promoción y Participación Comunitaria",
    "Otras",
]

# Solo estas dos categorías dan el puntaje alto.
CATEGORIAS_TECNOLOGIA = set(CATEGORIAS_CAPACITACION[:2])

IMPARTE_OPCIONES = ["Dinamizador", "Institución aliada"]
RESPONSABLE_OPCIONES = ["Dinamizador", "Institución aliada"]
PARTICIPANTE_VIRTUAL_OPCIONES = ["Usuario de la Infoplaza", "Dinamizador"]

PLATAFORMAS_VIRTUALES = [
    "PruébaT",
    "Capacítate para el Empleo",
    "Habilidades Gratis",
    "Tu Balboa con Sentido",
    "Academia Coca-Cola",
    "Otra plataforma",
]

HORAS_MINIMAS = 1
PARTICIPANTES_POR_DEFECTO = 5


@dataclass(frozen=True)
class Puntos:
    categoria: int
    duracion: int
    quien: int

    @property
    def total(self) -> int:
        return self.categoria + self.duracion + self.quien


def usa_reglas_2027(anio: int, cuatrimestre: int) -> bool:
    """True si el período se registra con las reglas y categorías nuevas."""
    return (int(anio), int(cuatrimestre)) >= (INICIO_ANIO, INICIO_CUATRIMESTRE)


def es_categoria_vigente(tipo: str, nombre: str) -> bool:
    """True si `nombre` es una categoría oficial 2027 del `tipo` dado."""
    lista = CATEGORIAS_CAPACITACION if tipo == "CAPACITACION" else CATEGORIAS_ACTIVIDAD
    return nombre in lista


def normalizar_categoria(valor) -> str:
    """Categoría como la guarda el Informe: las oficiales 2027 tal cual; el resto, Mayúscula Inicial por palabra.

    Misma regla que `cuatrimestral_supabase_manager._formatear_categoria` (sin leer credenciales ni
    tocar la red); sin ella «tecnología» y «Tecnología» puntuarían distinto.
    """
    texto = str(valor).strip() if valor else ""
    if texto in CATEGORIAS_CAPACITACION or texto in CATEGORIAS_ACTIVIDAD:
        return texto
    return " ".join(palabra.capitalize() for palabra in texto.split())


def horas_validas(horas) -> bool:
    try:
        return horas is not None and float(horas) >= HORAS_MINIMAS
    except (TypeError, ValueError):
        return False


def _horas(horas) -> float:
    try:
        return float(horas or 0)
    except (TypeError, ValueError):
        return 0.0


def _duracion_presencial(horas) -> int:
    h = _horas(horas)
    return 3 if h >= 3 else 2 if h >= 2 else 1 if h >= 1 else 0


def _duracion_virtual(horas) -> int:
    h = _horas(horas)
    return 3 if h > 50 else 2 if h > 10 else 1 if h >= 1 else 0


def puntos_capacitacion(categoria: str, horas, imparte: Optional[str]) -> Puntos:
    return Puntos(
        categoria=3 if categoria in CATEGORIAS_TECNOLOGIA else 2,
        duracion=_duracion_presencial(horas),
        quien={"Dinamizador": 4, "Institución aliada": 2}.get(imparte, 0),
    )


def puntos_curso_virtual(categoria: str, horas, participante: Optional[str]) -> Puntos:
    return Puntos(
        categoria=2 if categoria in CATEGORIAS_TECNOLOGIA else 1,
        duracion=_duracion_virtual(horas),
        quien={"Dinamizador": 2, "Usuario de la Infoplaza": 1}.get(participante, 0),
    )


def puntos_actividad(horas, responsable: Optional[str]) -> Puntos:
    return Puntos(
        categoria=2,
        duracion=_duracion_presencial(horas),
        quien={"Dinamizador": 3, "Institución aliada": 2}.get(responsable, 0),
    )


def desglose(p: Puntos, etiqueta_quien: str) -> str:
    """Texto del tooltip: 'categoría 3 + duración 2 + imparte 4 = 9 pts'."""
    return (f"categoría {p.categoria} + duración {p.duracion} + "
            f"{etiqueta_quien} {p.quien} = {p.total} pts")


# ---------------------------------------------------------------------------
# Resumen mensual por compromiso (tira de meses del Informe Cuatrimestral)
# Fuente: propuesta-metas-2027/index.html (COMP y `evaluar`).
# ---------------------------------------------------------------------------
MESES = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto",
         "Septiembre", "Octubre", "Noviembre", "Diciembre"]
INICIO_MES = 9  # la tira arranca en septiembre de INICIO_ANIO


@dataclass(frozen=True)
class Compromiso:
    nombre: str
    meta: int      # puntos del mes que cumplen el compromiso
    valor: int     # % que aporta el compromiso al cumplirse la meta


COMPROMISOS: Dict[str, Compromiso] = {
    "capacitaciones": Compromiso("Capacitaciones presenciales", 30, 35),
    "virtuales": Compromiso("Cursos virtuales", 40, 15),
    "actividades": Compromiso("Actividades", 10, 15),
}


def porcentaje(puntos, meta: int, valor: int) -> float:
    """% del compromiso: proporcional a los puntos, con un decimal y tope en `valor`.

    Redondea .05 hacia arriba como el mockup (Math.round) y sin error de coma flotante.
    """
    exacto = Fraction(min(max(puntos, 0), meta)) * valor / meta
    return floor(exacto * 10 + Fraction(1, 2)) / 10


def meses_evaluados(hoy: date) -> List[Tuple[int, int]]:
    """(año, mes) desde septiembre 2026 hasta el mes de `hoy`; vacío antes de septiembre 2026."""
    meses = []
    anio, mes = INICIO_ANIO, INICIO_MES
    while (anio, mes) <= (hoy.year, hoy.month):
        meses.append((anio, mes))
        anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    return meses


def cuatrimestre_de_mes(mes: int) -> int:
    """1 = enero a abril, 2 = mayo a agosto, 3 = septiembre a diciembre."""
    return (int(mes) - 1) // 4 + 1


def nombre_mes(valor) -> Optional[str]:
    """Nombre canónico del mes («octubre » -> «Octubre»); None si falta o no es un mes."""
    texto = str(valor).strip().casefold() if valor is not None else ""
    return next((m for m in MESES if m.casefold() == texto), None)


def puntos_por_mes(registros: Iterable[dict], puntos: Callable[[dict], int]) -> Dict[str, int]:
    """Suma de puntos por mes; los registros sin mes (o con un mes inválido) no cuentan."""
    por_mes: Dict[str, int] = {}
    for registro in registros:
        mes = nombre_mes(registro.get("mes"))
        if mes:
            por_mes[mes] = por_mes.get(mes, 0) + puntos(registro)
    return por_mes


@dataclass(frozen=True)
class TarjetaMes:
    anio: int
    mes: int
    nombre: str
    actual: bool
    estado: str          # ok | vacio | sin_datos | cargando
    linea_puntos: str
    linea_pct: str
    progreso: float      # 0..1 para la barra


_TEXTO_ESTADO = {"vacio": "sin registros", "sin_datos": "sin datos", "cargando": "cargando…"}


def tarjeta_mes(anio: int, mes: int, compromiso: str, estado: str, puntos: Optional[int],
                hoy: date) -> TarjetaMes:
    """Contenido de la tarjeta de un mes; `puntos` solo importa cuando `estado` es «ok»."""
    comp = COMPROMISOS[compromiso]
    actual = (anio, mes) == (hoy.year, hoy.month)
    if estado == "ok":
        pts = int(puntos or 0)
        return TarjetaMes(anio, mes, MESES[mes - 1], actual, estado,
                          f"{pts} / {comp.meta} pts",
                          f"{porcentaje(pts, comp.meta, comp.valor):.1f} % de {comp.valor} %",
                          min(max(pts, 0) / comp.meta, 1.0))
    return TarjetaMes(anio, mes, MESES[mes - 1], actual, estado, "—", _TEXTO_ESTADO[estado], 0.0)
