"""Metas 2027 Etapa 2 (L17, S14): prueba de estrés de la descarga en paralelo (`metas2027_datos`).

Compara `cargar_nacional` y `cargar_infoplaza` contra una referencia SECUENCIAL escrita aquí (no la del módulo)
sobre 200 planes aleatorios con semilla (retardos, errores devueltos y excepciones repartidos al azar): mismos
resultados, mismo primer error en el orden secuencial, misma excepción, y ningún hilo vivo al terminar. Más los casos
de borde: un error anterior gana a uno posterior que termina antes, una excepción se propaga y una lista vacía da [].

Sin red ni base real: un manager falso sigue el plan. Los retardos son de milisegundos (la prueba entera < 5 s).
"""
import random
import sys
import threading
import time
import unittest
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

import metas2027_datos as datos  # noqa: E402

CATALOGO = [
    {"numero": 1, "nombre": "Uno", "regional": "Panamá", "estado": "Activa"},
    {"numero": 2, "nombre": "Dos", "regional": "Chiriquí", "estado": "Activa"},
    {"numero": 3, "nombre": "Tres (cerrada)", "regional": "Colón", "estado": "Activa"},
]
FECHAS = (date(2026, 12, 28), date(2027, 2, 10), date(2027, 6, 1))     # 1, 2 y 3 períodos
SEMILLAS = 200
RETARDO_MAXIMO = 0.0006                                                # s por llamada


class FalloPlan(Exception):
    """Excepción que lanza el manager falso donde el plan lo indica."""


class ManagerPlan:
    """Doble del manager que sigue un plan: llave -> (retardo, tipo, mensaje); tipo «ok», «error» o «excepcion».

    Las filas devueltas dependen solo de la llave, así que dos ejecuciones con el mismo plan dan los mismos datos.
    `dormir=False` para la referencia secuencial (el retardo no cambia el resultado).
    """

    def __init__(self, plan, dormir=True):
        self.plan = plan
        self.dormir = dormir
        self.llamadas = 0
        self._candado = threading.Lock()

    def _paso(self, llave):
        retardo, tipo, mensaje = self.plan.get(llave, (0.0, "ok", ""))
        with self._candado:
            self.llamadas += 1
        if self.dormir and retardo:
            time.sleep(retardo)
        return tipo, mensaje

    def get_infoplazas_by_regional(self, regional="", force_refresh=False):
        tipo, mensaje = self._paso(("catalogo",))
        if tipo == "excepcion":
            raise FalloPlan(mensaje)
        if tipo == "error":
            return [], mensaje
        return [dict(i) for i in CATALOGO], None

    def get_registros_metas2027(self, clave, periodos, infoplaza_numero=None):
        periodo = tuple(periodos[0])
        tipo, mensaje = self._paso((clave, periodo))
        if tipo == "excepcion":
            raise FalloPlan(mensaje)
        if tipo == "error":
            return [], mensaje
        filas = []
        for numero in (1, 2, 3):
            if infoplaza_numero is not None and numero != infoplaza_numero:
                continue
            for orden in (1, 2):
                filas.append({"infoplaza_numero": numero, "anio": periodo[0], "cuatrimestre": periodo[1],
                              "orden": orden, "clave": clave, "mes": "Septiembre"})
        return filas, None


def plan_al_azar(semilla):
    """(plan, hoy, locales) de una semilla: cada llamada con retardo al azar y, a veces, un error o una excepción."""
    azar = random.Random(semilla)
    hoy = azar.choice(FECHAS)
    periodos = datos.periodos_hasta(hoy)
    llaves = [("catalogo",)] + [(c, p) for c in datos.CLAVES for p in periodos]
    plan = {}
    for llave in llaves:
        tipo = azar.choices(("ok", "error", "excepcion"), weights=(86, 9, 5))[0]
        plan[llave] = (azar.uniform(0, RETARDO_MAXIMO), tipo, f"{tipo}-{llave}")
    locales = {p: {"capacitaciones": [{"mes": "Octubre", "local": p}], "virtuales": [], "actividades": []}
               for p in periodos if azar.random() < 0.4}
    return plan, hoy, locales


# ---------------------------------------------------------------------------
# Referencias secuenciales (escritas aquí, no importadas del módulo)
# ---------------------------------------------------------------------------
def nacional_secuencial(hoy, manager):
    catalogo, err = datos.catalogo_infoplazas(manager)
    if err:
        return None, err
    periodos = datos.periodos_hasta(hoy)
    por_clave = {}
    for clave in datos.CLAVES:
        filas = []
        for periodo in periodos:
            parte, err = manager.get_registros_metas2027(clave, [periodo])
            if err:
                return None, err
            filas.extend(parte)
        por_clave[clave] = filas
    return datos.DatosNacionales(catalogo, datos.agrupar_por_infoplaza(por_clave), periodos), None


def infoplaza_secuencial(numero, hoy, locales, manager):
    resultado = {c: [] for c in datos.CLAVES}
    for periodo in datos.periodos_hasta(hoy):
        for clave in datos.CLAVES:
            if periodo in locales:
                resultado[clave].extend(locales[periodo].get(clave) or [])
                continue
            filas, err = manager.get_registros_metas2027(clave, [periodo], infoplaza_numero=numero)
            if err:
                return None, err
            resultado[clave].extend(filas)
    return resultado, None


def ejecutar(funcion):
    """('ok', valor) | ('excepcion', tipo, mensaje): lo observable de una llamada."""
    try:
        return ("ok", funcion())
    except FalloPlan as exc:
        return ("excepcion", type(exc).__name__, str(exc))


def clase(real):
    return "excepcion" if real[0] == "excepcion" else ("error" if real[1][1] else "ok")


class EstresTest(unittest.TestCase):
    def test_nacional_igual_a_la_referencia_secuencial_en_200_planes(self):
        hilos_antes = threading.active_count()
        vistos = {"ok": 0, "error": 0, "excepcion": 0}
        t0 = time.perf_counter()
        for semilla in range(SEMILLAS):
            plan, hoy, _ = plan_al_azar(semilla)
            esperado = ejecutar(lambda: nacional_secuencial(hoy, ManagerPlan(plan, dormir=False)))
            real = ejecutar(lambda: datos.cargar_nacional(hoy, ManagerPlan(plan)))
            self.assertEqual(real, esperado, f"semilla {semilla}")
            self.assertEqual(threading.active_count(), hilos_antes, f"hilos vivos tras la semilla {semilla}")
            vistos[clase(real)] += 1
        self.assertLess(time.perf_counter() - t0, 5.0)
        # la muestra tiene de las tres clases (si no, la prueba no compara nada interesante)
        self.assertTrue(all(n >= 10 for n in vistos.values()), vistos)

    def test_infoplaza_igual_a_la_referencia_secuencial_en_200_planes(self):
        hilos_antes = threading.active_count()
        vistos = {"ok": 0, "error": 0, "excepcion": 0}
        t0 = time.perf_counter()
        for semilla in range(SEMILLAS):
            plan, hoy, locales = plan_al_azar(1000 + semilla)
            numero = 1 + semilla % 3
            esperado = ejecutar(lambda: infoplaza_secuencial(numero, hoy, locales, ManagerPlan(plan, dormir=False)))
            real = ejecutar(lambda: datos.cargar_infoplaza(numero, hoy, locales, ManagerPlan(plan)))
            self.assertEqual(real, esperado, f"semilla {semilla}")
            self.assertEqual(threading.active_count(), hilos_antes, f"hilos vivos tras la semilla {semilla}")
            vistos[clase(real)] += 1
        self.assertLess(time.perf_counter() - t0, 5.0)
        self.assertTrue(all(n >= 10 for n in vistos.values()), vistos)

    def test_sin_fallos_hace_las_mismas_consultas_que_la_referencia(self):
        a, b = ManagerPlan({}), ManagerPlan({}, dormir=False)
        hoy = date(2027, 6, 1)
        self.assertEqual(datos.cargar_nacional(hoy, a), nacional_secuencial(hoy, b))
        self.assertEqual(a.llamadas, b.llamadas)
        self.assertEqual(a.llamadas, 10)                               # 1 catálogo + 3 tablas × 3 períodos


class OrdenDelErrorTest(unittest.TestCase):
    HOY = date(2027, 6, 1)             # períodos (2026, 3), (2027, 1), (2027, 2)

    def test_un_error_anterior_gana_a_uno_posterior_que_termina_antes(self):
        plan = {("capacitaciones", (2026, 3)): (0.05, "error", "anterior (lento)"),
                ("actividades", (2027, 2)): (0.0, "error", "posterior (rápido)")}
        resultado, err = datos.cargar_nacional(self.HOY, ManagerPlan(plan))
        self.assertIsNone(resultado)
        self.assertEqual(err, "anterior (lento)")

    def test_igual_en_cargar_infoplaza(self):
        plan = {("capacitaciones", (2026, 3)): (0.05, "error", "anterior (lento)"),
                ("actividades", (2027, 2)): (0.0, "error", "posterior (rápido)")}
        resultado, err = datos.cargar_infoplaza(1, self.HOY, manager=ManagerPlan(plan))
        self.assertIsNone(resultado)
        self.assertEqual(err, "anterior (lento)")

    def test_un_error_del_catalogo_gana_a_todos(self):
        plan = {("catalogo",): (0.05, "error", "catálogo"), ("capacitaciones", (2026, 3)): (0.0, "error", "tabla")}
        self.assertEqual(datos.cargar_nacional(self.HOY, ManagerPlan(plan)), (None, "catálogo"))

    def test_un_error_anterior_gana_a_una_excepcion_posterior_y_al_reves(self):
        plan = {("capacitaciones", (2026, 3)): (0.03, "error", "error primero"),
                ("virtuales", (2027, 1)): (0.0, "excepcion", "excepción después")}
        self.assertEqual(datos.cargar_nacional(self.HOY, ManagerPlan(plan)), (None, "error primero"))
        plan = {("capacitaciones", (2026, 3)): (0.03, "excepcion", "excepción primero"),
                ("virtuales", (2027, 1)): (0.0, "error", "error después")}
        with self.assertRaisesRegex(FalloPlan, "excepción primero"):
            datos.cargar_nacional(self.HOY, ManagerPlan(plan))

    def test_la_excepcion_se_propaga_sin_dejar_hilos(self):
        antes = threading.active_count()
        plan = {("actividades", (2027, 1)): (0.01, "excepcion", "se cortó")}
        with self.assertRaisesRegex(FalloPlan, "se cortó"):
            datos.cargar_nacional(self.HOY, ManagerPlan(plan))
        with self.assertRaisesRegex(FalloPlan, "se cortó"):
            datos.cargar_infoplaza(2, self.HOY, manager=ManagerPlan(plan))
        self.assertEqual(threading.active_count(), antes)

    def test_lista_vacia_da_lista_vacia(self):
        self.assertEqual(datos._descargar_en_paralelo([]), [])

    def test_sin_tareas_remotas_no_descarga_nada(self):
        periodos = datos.periodos_hasta(self.HOY)
        locales = {p: {"capacitaciones": [{"mes": "Octubre", "p": p}], "virtuales": [], "actividades": []}
                   for p in periodos}
        manager = ManagerPlan({})
        resultado, err = datos.cargar_infoplaza(1, self.HOY, locales, manager)
        self.assertIsNone(err)
        self.assertEqual(manager.llamadas, 0)
        self.assertEqual(len(resultado["capacitaciones"]), len(periodos))

    def test_devuelve_los_resultados_en_el_orden_de_las_tareas_hasta_el_primer_error(self):
        tareas = [lambda: ("a", None), lambda: (time.sleep(0.03) or "b", "falla b"), lambda: ("c", None)]
        self.assertEqual(datos._descargar_en_paralelo(tareas), [("a", None), ("b", "falla b")])


if __name__ == "__main__":
    unittest.main()
