"""Metas 2027 Etapa 2 (T7b, S14): descarga en paralelo y precarga nacional al activar el Modo Guerrero.

Todo simulado (sin red ni base real). Parte 1: `cargar_nacional` / `cargar_infoplaza` con un manager falso con
retardos: mismos datos que la versión secuencial, todo o nada, y de verdad en paralelo. Parte 2: la página
precarga lo nacional solo con Modo Guerrero activo, sin hilos duplicados y reutilizándolo al abrirla.
"""
import os
import sys
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtTest import QTest  # noqa: E402

import metas2027_datos as datos  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import test_metas2027_module as base  # noqa: E402

CATALOGO = [
    {"numero": 1, "nombre": "Uno", "regional": "Panamá", "estado": "Activa"},
    {"numero": 2, "nombre": "Dos", "regional": "Chiriquí", "estado": "Activa"},
    {"numero": 3, "nombre": "Tres (cerrada)", "regional": "Colón", "estado": "Activa"},
]
HOY_LARGO = date(2027, 6, 1)             # períodos (2026,3), (2027,1), (2027,2): 9 descargas + catálogo


class ManagerLento:
    """Doble del manager: GET con retardo, registra las llamadas y la máxima concurrencia observada."""

    def __init__(self, retardo=0.0, errores=None, excepciones=None):
        self.retardo = retardo
        self.errores = errores or {}            # (clave, año, cuatrimestre) -> mensaje
        self.excepciones = excepciones or {}    # (clave, año, cuatrimestre) -> excepción
        self.llamadas = []
        self.cat_llamadas = 0
        self._candado = threading.Lock()
        self._activas = 0
        self.max_activas = 0

    def _entrar(self):
        with self._candado:
            self._activas += 1
            self.max_activas = max(self.max_activas, self._activas)
        time.sleep(self.retardo)

    def _salir(self):
        with self._candado:
            self._activas -= 1

    def get_infoplazas_by_regional(self, regional="", force_refresh=False):
        self._entrar()
        try:
            self.cat_llamadas += 1
            return [dict(i) for i in CATALOGO], None
        finally:
            self._salir()

    def get_registros_metas2027(self, clave, periodos, infoplaza_numero=None):
        self._entrar()
        try:
            filas = []
            with self._candado:
                self.llamadas.append((clave, tuple(periodos), infoplaza_numero))
            for anio, cuat in periodos:
                if (clave, anio, cuat) in self.excepciones:
                    raise self.excepciones[(clave, anio, cuat)]
                if (clave, anio, cuat) in self.errores:
                    return [], self.errores[(clave, anio, cuat)]
                for numero in (1, 2, 3):
                    if infoplaza_numero is not None and numero != infoplaza_numero:
                        continue
                    for orden in (1, 2):
                        filas.append({"infoplaza_numero": numero, "anio": anio, "cuatrimestre": cuat,
                                      "orden": orden, "clave": clave, "mes": "Septiembre"})
            return filas, None
        finally:
            self._salir()


def nacional_secuencial(hoy, manager):
    """La versión secuencial de referencia (el algoritmo anterior de `cargar_nacional`)."""
    catalogo, err = datos.catalogo_infoplazas(manager)
    if err:
        return None, err
    periodos = datos.periodos_hasta(hoy)
    por_clave = {}
    for clave in datos.CLAVES:
        filas, err = manager.get_registros_metas2027(clave, periodos)
        if err:
            return None, err
        por_clave[clave] = filas
    return datos.DatosNacionales(catalogo, datos.agrupar_por_infoplaza(por_clave), periodos), None


def infoplaza_secuencial(numero, hoy, locales, manager):
    resultado = {c: [] for c in datos.CLAVES}
    for periodo in datos.periodos_hasta(hoy):
        if periodo in locales:
            for clave in datos.CLAVES:
                resultado[clave].extend(locales[periodo].get(clave) or [])
            continue
        for clave in datos.CLAVES:
            filas, err = manager.get_registros_metas2027(clave, [periodo], infoplaza_numero=numero)
            if err:
                return None, err
            resultado[clave].extend(filas)
    return resultado, None


class NacionalParaleloTest(unittest.TestCase):
    def test_mismos_datos_que_la_version_secuencial(self):
        esperado, err_e = nacional_secuencial(HOY_LARGO, ManagerLento())
        resultado, err = datos.cargar_nacional(HOY_LARGO, ManagerLento(retardo=0.02))
        self.assertIsNone(err)
        self.assertIsNone(err_e)
        self.assertEqual(resultado, esperado)
        self.assertEqual(resultado.periodos, [(2026, 3), (2027, 1), (2027, 2)])

    def test_el_orden_de_las_filas_no_depende_de_quien_termina_primero(self):
        class Invertido(ManagerLento):
            def get_registros_metas2027(self, clave, periodos, infoplaza_numero=None):
                # el período más temprano tarda más: termina el último
                time.sleep(0.08 if (2026, 3) in periodos else 0.0)
                return super().get_registros_metas2027(clave, periodos, infoplaza_numero)

        esperado, _ = nacional_secuencial(HOY_LARGO, ManagerLento())
        resultado, err = datos.cargar_nacional(HOY_LARGO, Invertido())
        self.assertIsNone(err)
        self.assertEqual(resultado, esperado)

    def test_mismas_consultas_que_la_secuencial_por_tabla_y_periodo(self):
        m = ManagerLento()
        datos.cargar_nacional(HOY_LARGO, m)
        pedidos = sorted(m.llamadas)
        self.assertEqual(pedidos, sorted((c, (p,), None) for c in datos.CLAVES
                                         for p in [(2026, 3), (2027, 1), (2027, 2)]))
        self.assertEqual(m.cat_llamadas, 1)

    def test_es_mas_rapida_y_hay_concurrencia(self):
        retardo = 0.1
        secuencial = (1 + 9) * retardo         # catálogo + 3 tablas × 3 períodos, una tras otra
        m = ManagerLento(retardo)
        t1 = time.perf_counter()
        resultado, err = datos.cargar_nacional(HOY_LARGO, m)
        paralelo = time.perf_counter() - t1
        self.assertIsNone(err)
        self.assertGreaterEqual(m.max_activas, 4)
        self.assertLessEqual(m.max_activas, datos.MAX_HILOS_DESCARGA)
        self.assertLess(paralelo, secuencial * 0.6, f"paralelo {paralelo:.2f}s vs secuencial {secuencial:.2f}s")

    def test_con_un_solo_periodo_tambien_descarga_las_tres_tablas_y_el_catalogo_a_la_vez(self):
        m = ManagerLento(0.1)
        t0 = time.perf_counter()
        resultado, err = datos.cargar_nacional(date(2026, 12, 28), m)
        self.assertIsNone(err)
        self.assertLess(time.perf_counter() - t0, 0.25)                # 4 × 0,1 s en serie serían 0,4 s
        self.assertEqual(m.max_activas, 4)

    def test_todo_o_nada_si_una_descarga_falla(self):
        m = ManagerLento(0.02, errores={("virtuales", 2027, 1): "informe_cursos_virtuales: descargadas 3 de 9 filas"})
        resultado, err = datos.cargar_nacional(HOY_LARGO, m)
        self.assertIsNone(resultado)
        self.assertEqual(err, "informe_cursos_virtuales: descargadas 3 de 9 filas")

    def test_con_varios_errores_informa_el_primero_en_el_orden_secuencial(self):
        m = ManagerLento(errores={("actividades", 2026, 3): "tercero", ("capacitaciones", 2027, 2): "segundo",
                                  ("capacitaciones", 2027, 1): "primero"})
        resultado, err = datos.cargar_nacional(HOY_LARGO, m)
        self.assertIsNone(resultado)
        self.assertEqual(err, "primero")

    def test_el_error_del_catalogo_manda_aunque_tambien_fallen_las_tablas(self):
        class SinCatalogo(ManagerLento):
            def get_infoplazas_by_regional(self, regional="", force_refresh=False):
                return [], "HTTP 503"

        resultado, err = datos.cargar_nacional(HOY_LARGO, SinCatalogo(errores={("virtuales", 2026, 3): "otro"}))
        self.assertIsNone(resultado)
        self.assertEqual(err, "HTTP 503")

    def test_una_excepcion_en_una_descarga_se_propaga_como_antes(self):
        m = ManagerLento(excepciones={("capacitaciones", 2027, 1): RuntimeError("se cortó")})
        with self.assertRaisesRegex(RuntimeError, "se cortó"):
            datos.cargar_nacional(HOY_LARGO, m)

    def test_el_hilo_convierte_el_fallo_en_error_sin_datos(self):
        salida = []
        hilo = datos.CargaNacionalThread(HOY_LARGO, ManagerLento(errores={("virtuales", 2027, 1): "falla"}))
        hilo.datos_listos.connect(lambda d, e: salida.append((d, e)))
        hilo.run()
        self.assertEqual(salida, [(None, "falla")])

    def test_antes_de_septiembre_no_descarga_tablas(self):
        m = ManagerLento()
        resultado, err = datos.cargar_nacional(date(2026, 8, 31), m)
        self.assertIsNone(err)
        self.assertEqual(resultado.registros, {})
        self.assertEqual(m.llamadas, [])

    def test_sin_hilos_vivos_al_terminar(self):
        antes = threading.active_count()
        datos.cargar_nacional(HOY_LARGO, ManagerLento(0.01))
        datos.cargar_nacional(HOY_LARGO, ManagerLento(0.01, errores={("virtuales", 2027, 1): "x"}))
        self.assertEqual(threading.active_count(), antes)

    def test_solo_get_con_el_manager_real(self):
        """El manager real: `fetch_all`/`_request` simulados registran métodos; solo GET y sin cuerpo."""
        from cuatrimestral_supabase_manager import CuatrimestralSupabaseManager
        manager = CuatrimestralSupabaseManager("https://example.invalid", "key")
        pedidos, consultas = [], []

        def fetch(tabla, consulta=""):
            consultas.append((tabla, consulta))
            return [], None

        def solicitud(endpoint, method="GET", data=None, prefer=None):
            pedidos.append((endpoint, method, data))
            return [dict(i) for i in CATALOGO], None

        with patch.object(manager, "fetch_all", side_effect=fetch), patch.object(manager, "_request", side_effect=solicitud):
            resultado, err = datos.cargar_nacional(HOY_LARGO, manager)
        self.assertIsNone(err)
        self.assertEqual(len(consultas), 9)
        self.assertEqual({m for _, m, _ in pedidos}, {"GET"})
        self.assertTrue(all(d is None for _, _, d in pedidos))
        self.assertTrue(all("select=*" not in q and "order=infoplaza_numero.asc,orden.asc" in q for _, q in consultas))


class InfoplazaParaleloTest(unittest.TestCase):
    LOCALES = {(2026, 3): {"capacitaciones": [{"mes": "Octubre", "local": True}], "virtuales": [], "actividades": []}}

    def test_mismos_datos_que_la_version_secuencial(self):
        esperado, _ = infoplaza_secuencial(2, HOY_LARGO, self.LOCALES, ManagerLento())
        resultado, err = datos.cargar_infoplaza(2, HOY_LARGO, self.LOCALES, ManagerLento(0.02))
        self.assertIsNone(err)
        self.assertEqual(resultado, esperado)
        self.assertEqual(resultado["capacitaciones"][0], {"mes": "Octubre", "local": True})

    def test_sin_locales_y_con_locales_solo_descarga_los_periodos_de_la_nube(self):
        m = ManagerLento()
        datos.cargar_infoplaza(2, HOY_LARGO, self.LOCALES, m)
        self.assertEqual(sorted(m.llamadas), sorted((c, (p,), 2) for c in datos.CLAVES for p in [(2027, 1), (2027, 2)]))
        m = ManagerLento()
        esperado, _ = infoplaza_secuencial(1, HOY_LARGO, {}, ManagerLento())
        resultado, _ = datos.cargar_infoplaza(1, HOY_LARGO, manager=m)
        self.assertEqual(resultado, esperado)
        self.assertEqual(len(m.llamadas), 9)

    def test_en_paralelo_y_mas_rapida(self):
        m = ManagerLento(0.1)
        t0 = time.perf_counter()
        resultado, err = datos.cargar_infoplaza(1, HOY_LARGO, manager=m)
        self.assertIsNone(err)
        self.assertLess(time.perf_counter() - t0, 9 * 0.1 * 0.6)
        self.assertGreaterEqual(m.max_activas, 4)
        self.assertLessEqual(m.max_activas, datos.MAX_HILOS_DESCARGA)

    def test_todo_o_nada(self):
        m = ManagerLento(0.02, errores={("actividades", 2027, 2): "informe_otras_actividades: error"})
        resultado, err = datos.cargar_infoplaza(1, HOY_LARGO, self.LOCALES, m)
        self.assertIsNone(resultado)
        self.assertEqual(err, "informe_otras_actividades: error")

    def test_primer_error_en_orden_secuencial(self):
        m = ManagerLento(errores={("virtuales", 2027, 2): "b", ("capacitaciones", 2027, 1): "a"})
        resultado, err = datos.cargar_infoplaza(1, HOY_LARGO, manager=m)
        self.assertIsNone(resultado)
        self.assertEqual(err, "a")


# ---------------------------------------------------------------------------
# Precarga nacional al activar el Modo Guerrero
# ---------------------------------------------------------------------------
class PrecargaTest(base.Metas2027ShellBase):
    def setUp(self):
        super().setUp()
        parche = patch.object(modulo, "PRECARGA_RETARDO_INICIO_MS", 20)
        parche.start()
        self.addCleanup(parche.stop)

    def esperar(self, ms=120):
        QTest.qWait(ms)

    def test_al_activar_el_modo_guerrero_se_inicia_la_carga_nacional(self):
        w = self.crear(guerrero=False)
        self.assertEqual(self.nacional.instancias, [])
        w.actualizar_modo_facilitador(True)
        self.esperar()
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertTrue(self.nacional.instancias[0].iniciado)
        self.assertFalse(w.isVisible())                       # la página ni siquiera se abrió

    def test_no_carga_si_el_modo_guerrero_esta_apagado(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(False)
        w.actualizar_modo_facilitador(False)
        self.esperar()
        self.assertEqual(self.nacional.instancias, [])

    def test_el_dinamizador_nunca_precarga_lo_nacional(self):
        w = self.crear(guerrero=False)
        self.esperar()
        w.refrescar()
        self.assertEqual(self.nacional.instancias, [])

    def test_sin_hilos_duplicados(self):
        w = self.crear(guerrero=False)
        for activo in (True, False, True, True):
            w.actualizar_modo_facilitador(activo)
        w.refrescar()
        w.refrescar()
        self.esperar()
        self.assertEqual(len(self.nacional.instancias), 1)

    def test_al_abrir_la_pagina_reutiliza_lo_precargado(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        self.nacional.instancias[0].entregar(SimpleNamespace(infoplazas=[dict(i) for i in base.CATALOGO],
                                                            registros={}, periodos=[]), "")
        self.reloj.t += modulo.VIGENCIA_REMOTO - 1
        w.refrescar()                                         # abrir la página
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertEqual(w.estado_pestana("nac")[0], "contenido")

    def test_pasada_la_vigencia_al_abrir_se_vuelve_a_pedir(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        self.nacional.instancias[0].entregar(SimpleNamespace(infoplazas=[dict(i) for i in base.CATALOGO],
                                                            registros={}, periodos=[]), "")
        self.reloj.t += modulo.VIGENCIA_REMOTO + 1
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 2)

    def test_abrir_mientras_precarga_no_lanza_otra(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        w.refrescar()
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertEqual(w.estado_pestana("nac")[0], "cargando")

    def test_reactivar_con_datos_vigentes_no_descarga_de_nuevo(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        self.nacional.instancias[0].entregar(SimpleNamespace(infoplazas=[], registros={}, periodos=[]), "")
        w.actualizar_modo_facilitador(False)
        w.actualizar_modo_facilitador(True)
        self.esperar()
        self.assertEqual(len(self.nacional.instancias), 1)

    def test_una_precarga_fallida_se_reintenta_al_reactivar(self):
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        self.nacional.instancias[0].entregar(None, "sin red")
        w.actualizar_modo_facilitador(False)
        w.actualizar_modo_facilitador(True)
        self.assertEqual(len(self.nacional.instancias), 2)

    def test_antes_de_septiembre_2026_no_hay_nada_que_cargar(self):
        self.hoy = date(2026, 8, 15)
        w = self.crear(guerrero=False)
        w.actualizar_modo_facilitador(True)
        self.esperar()
        self.assertEqual(self.nacional.instancias, [])

    # ----- arranque con el Modo Guerrero guardado en ON -----
    def test_arranque_con_guerrero_activo_no_carga_en_el_constructor(self):
        w = self.crear(guerrero=True)
        self.assertEqual(self.nacional.instancias, [])        # no frena el arranque
        self.assertTrue(w._timer_precarga.isActive())

    def test_arranque_con_guerrero_activo_precarga_despues_de_mostrar_la_ventana(self):
        w = self.crear(guerrero=True)
        w.actualizar_modo_facilitador(True)                   # ADA_Nova lo reafirma al arrancar
        self.assertEqual(self.nacional.instancias, [])
        self.esperar()
        self.assertEqual(len(self.nacional.instancias), 1)
        self.assertTrue(self.nacional.instancias[0].iniciado)

    def test_apagar_antes_de_que_venza_el_retardo_cancela_la_precarga(self):
        w = self.crear(guerrero=True)
        w.actualizar_modo_facilitador(False)
        self.esperar()
        self.assertEqual(self.nacional.instancias, [])
        self.assertFalse(w._timer_precarga.isActive())

    def test_abrir_antes_del_retardo_no_duplica(self):
        w = self.crear(guerrero=True)
        w.refrescar()                                         # abre la página: carga lo nacional ya
        self.esperar()
        self.assertEqual(len(self.nacional.instancias), 1)


if __name__ == "__main__":
    unittest.main()
