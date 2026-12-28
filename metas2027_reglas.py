"""Reglas de puntaje de las Metas mensuales (desde septiembre 2026).

Fuente: propuesta-metas-2027/PROPUESTA.md (secciones 2 y 3), basada en
«Metas Mensuales Web.pdf». Módulo puro: sin UI ni base de datos.
"""
from dataclasses import dataclass
from typing import Optional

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
