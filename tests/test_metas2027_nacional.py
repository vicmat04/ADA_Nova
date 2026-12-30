"""Metas 2027 Etapa 2 (T7, S10): «Vista nacional» (solo Modo Guerrero).

Qt offscreen, sin red ni base real: los hilos de carga son dobles de `test_metas2027_module` y «hoy» está
fijado en 10-dic-2026 (meses evaluados: sep, oct, nov, dic). Cada cifra que muestra la vista se compara con lo
que devuelve la API de T1 (`metas2027_evaluacion`: evaluar_infoplazas, resumen_nacional, ranking) sobre el
mismo catálogo y los mismos registros.

Catálogo de prueba (diciembre): 613 El Carate (65.0), 4 Alanje y 50 Tonosí (47.0, empate), 273 Boquete (35.3),
700 sin informe y 701 sin registros en diciembre (0.0), 99 cerrada (excluida aunque tenga 65.0).
"""
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import QPoint, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QLabel, QPushButton, QWidget  # noqa: E402

import metas2027_evaluacion as E  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_module as base  # noqa: E402
from test_metas2027_cumplimiento import act, cap, cv, regs  # noqa: E402

HOY = base.HOY
VERDE, AMBAR, ROJO = modulo.COLORES_BANDA["verde"], modulo.COLORES_BANDA["ambar"], modulo.COLORES_BANDA["rojo"]

CATALOGO = [
    {"numero": 613, "nombre": "El Carate", "regional": "Los Santos", "cerrada": False},
    {"numero": 273, "nombre": "Boquete", "regional": "Chiriquí", "cerrada": False},
    {"numero": 4, "nombre": "Alanje", "regional": "Chiriquí", "cerrada": False},
    {"numero": 50, "nombre": "Tonosí", "regional": "Los Santos", "cerrada": False},
    {"numero": 99, "nombre": "Antigua Cerrada", "regional": "Chiriquí", "cerrada": True},
    {"numero": 700, "nombre": "Sin Informe", "regional": "Veraguas", "cerrada": False},
    {"numero": 701, "nombre": "Soná Norte", "regional": "Veraguas", "cerrada": False},
]
# 613: dic 30 + 42 + 16 pts = 35.0 + 15.0 + 15.0 = 65.0 · nov 10 pts = 11.7
R613 = regs(caps=[cap("Diciembre")] * 3 + [cap("Noviembre")], cvs=[cv("Diciembre")] * 6, acts=[act("Diciembre")] * 2)
R273 = regs(caps=[cap("Diciembre")] * 2, acts=[act("Diciembre")])                  # 23.3 + 0 + 12.0 = 35.3
R4 = regs(caps=[cap("Diciembre")] * 3, acts=[act("Diciembre")])                    # 35.0 + 0 + 12.0 = 47.0
R50 = regs(caps=[cap("Diciembre")] * 3, acts=[act("Diciembre")])                   # empate con 4
R99 = regs(caps=[cap("Diciembre")] * 3, cvs=[cv("Diciembre")] * 6, acts=[act("Diciembre")] * 2)
R701 = regs(caps=[cap("Noviembre")] * 3)                                           # solo noviembre: 35.0
REGISTROS = {613: R613, 273: R273, 4: R4, 50: R50, 99: R99, 701: R701}              # 700 no tiene informe
ENCABEZADOS = ["#", "N.º", "Infoplaza", "Regional", "Presenc. /35", "Virtual /15", "Formac. /20", "Activ. /15",
               "Redes /15", "Desafío", "Total mes"]


def datos(catalogo=CATALOGO, registros=REGISTROS):
    return SimpleNamespace(infoplazas=[dict(i) for i in catalogo], registros=registros, periodos=[])


def filas_t1(mes=12, catalogo=CATALOGO, registros=REGISTROS):
    return E.evaluar_infoplazas(catalogo, registros, 2026, mes, HOY)


class NacionalBase(base.Metas2027ShellBase):
    def abrir(self, catalogo=CATALOGO, registros=REGISTROS, oscuro=False, mostrar=False):
        w = self.crear(guerrero=True, oscuro=oscuro)
        w.resize(1400, 900)
        if mostrar:
            w.show()                       # mostrar la página la refresca: se hace antes de que lleguen los datos
            self.app.processEvents()
        w.refrescar()
        self.nacional.instancias[-1].entregar(datos(catalogo, registros), "")
        return w

    @staticmethod
    def vista(w):
        return w.pagina("nac").cuerpo()

    @staticmethod
    def elegir_mes(w, mes):
        w.combo_mes.setCurrentIndex(w._meses.index((2026, mes)))

    @staticmethod
    def columna(v, c):
        return [v.celda(r, c)[0] for r in range(v.tabla.rowCount())]


class KpiTest(NacionalBase):
    def test_es_la_vista_nacional_y_no_el_marcador(self):
        w = self.abrir()
        self.assertEqual(w.estado_pestana("nac")[0], "contenido")
        self.assertIsInstance(self.vista(w), modulo.VistaNacional)
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("nac"))))

    def test_titulos_de_los_kpi(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.kpi_titulo["promedio"].text(), "Cumplimiento promedio nacional")
        self.assertEqual(v.kpi_titulo["maximo"].text(), "Al máximo posible (65 %)")
        self.assertEqual(v.kpi_titulo["bajo"].text(), "Por debajo de 39 %")
        self.assertEqual(v.kpi_titulo["sin_registros"].text(), "Sin registros en el mes")

    def test_los_kpi_son_los_de_resumen_nacional_de_t1(self):
        v = self.vista(self.abrir())
        r = E.resumen_nacional(filas_t1())
        self.assertEqual(r.n_infoplazas, 6)
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")
        self.assertEqual(v.kpi_valor["promedio"].text(), "32.4 %")      # (650 + 353 + 470 + 470 + 0 + 0) / 6 = 32.38
        self.assertEqual(v.kpi_valor["bajo"].text(), str(r.bajo))
        self.assertEqual(v.kpi_valor["bajo"].text(), "1")                # solo Boquete (35.3): las sin registros no cuentan
        self.assertEqual(v.kpi_valor["sin_registros"].text(), str(r.sin_registros))
        self.assertEqual(v.kpi_valor["sin_registros"].text(), "2")
        self.assertEqual(v.kpi_valor["maximo"].text(), "1")             # El Carate, 65.0

    def test_maximo_posible_cuenta_solo_las_que_llegan_a_65(self):
        registros = dict(REGISTROS)
        registros[273] = R613                                            # otra Infoplaza en 65.0
        v = self.vista(self.abrir(registros=registros))
        total = sum(f.evaluacion.total_decimas >= E.MAXIMO_DECIMAS for f in filas_t1(registros=registros))
        self.assertEqual(total, 2)
        self.assertEqual(v.kpi_valor["maximo"].text(), "2")

    def test_conteo_por_banda_con_los_cortes_de_t1(self):
        v = self.vista(self.abrir())
        r = E.resumen_nacional(filas_t1())
        self.assertEqual({b: int(l.text()) for b, l in v.conteo_bandas.items()}, r.conteo_bandas)
        self.assertEqual({b: int(l.text()) for b, l in v.conteo_bandas.items()}, {"verde": 1, "ambar": 2, "rojo": 3})
        self.assertIn("58.5", v.rango_banda["verde"].text())
        self.assertIn("39.0", v.rango_banda["ambar"].text())
        self.assertIn("39.0", v.rango_banda["rojo"].text())

    def test_el_promedio_se_colorea_con_su_banda(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.kpi_valor["promedio"].property("banda"), E.banda_decimas(324))
        self.assertIn(modulo.COLORES_BANDA["rojo"], v.kpi_valor["promedio"].styleSheet())

    def test_cerrada_no_cuenta_en_nada(self):
        v = self.vista(self.abrir())
        self.assertNotIn(99, v.numeros)
        self.assertEqual(sum(int(l.text()) for l in v.conteo_bandas.values()), 6)
        self.assertEqual(sum(f.n_infoplazas for f in v.resumen.por_regional), 6)

    def test_sin_informe_cuenta_cero_en_el_promedio(self):
        sin_los_vacios = [i for i in CATALOGO if i["numero"] not in (700, 701)]
        v = self.vista(self.abrir())
        v2 = self.vista(self.abrir(catalogo=sin_los_vacios))
        self.assertEqual(v.kpi_valor["promedio"].text(), "32.4 %")
        self.assertEqual(v2.kpi_valor["promedio"].text(), "48.6 %")       # (650 + 353 + 470 + 470) / 4 = 485.75 décimas → 48.6
        self.assertNotEqual(v.kpi_valor["promedio"].text(), v2.kpi_valor["promedio"].text())


class PromediosTest(NacionalBase):
    def test_promedio_por_regional_es_la_media_de_sus_infoplazas(self):
        v = self.vista(self.abrir())
        r = E.resumen_nacional(filas_t1())
        self.assertEqual([(n.text(), val.text()) for n, _, val in v.filas_regional],
                         [(p.regional, f"{p.promedio:.1f} %") for p in r.por_regional])
        self.assertEqual([(n.text(), val.text()) for n, _, val in v.filas_regional],
                         [("Los Santos", "56.0 %"), ("Chiriquí", "41.2 %"), ("Veraguas", "0.0 %")])   # (353 + 470) / 2 = 41.15 → 41.2

    def test_barra_regional_en_escala_0_110_y_color_de_banda(self):
        v = self.vista(self.abrir())
        for (nombre, barra, _), p in zip(v.filas_regional, E.resumen_nacional(filas_t1()).por_regional):
            self.assertAlmostEqual(barra.fraccion, p.promedio / 110)
            self.assertEqual(barra.color, modulo.COLORES_BANDA[E.banda_decimas(p.promedio_decimas)])

    def test_promedio_por_compromiso_es_la_media_de_los_porcentajes(self):
        v = self.vista(self.abrir())
        r = E.resumen_nacional(filas_t1())
        for clave, c in r.por_compromiso.items():
            nombre, barra, valor = v.filas_compromiso[clave]
            self.assertEqual(nombre.text(), c.nombre)
            self.assertEqual(valor.text(), f"{c.pct:.1f}/{c.valor}")
            self.assertAlmostEqual(barra.fraccion, c.pct / c.valor)
        self.assertEqual(v.filas_compromiso["capacitaciones"][2].text(), "21.4/35")     # (350 + 233 + 350 + 350) / 6 = 213.8 décimas
        self.assertEqual(v.filas_compromiso["virtuales"][2].text(), "2.5/15")           # 150 / 6
        self.assertEqual(v.filas_compromiso["actividades"][2].text(), "8.5/15")         # (150 + 120 + 120 + 120) / 6

    def test_compromisos_pendientes_listados_como_pendiente_de_definir(self):
        v = self.vista(self.abrir())
        self.assertEqual([n.text() for n, _ in v.chips_pendientes],
                         ["Formación continua del Dinamizador", "Redes sociales", "Desafío del mes"])
        self.assertTrue(all(c.text() == "Pendiente de definir" for _, c in v.chips_pendientes))


class RankingTest(NacionalBase):
    def test_encabezados_exactos_y_tooltip_de_los_pendientes(self):
        v = self.vista(self.abrir())
        t = v.tabla
        self.assertEqual([t.horizontalHeaderItem(c).text() for c in range(t.columnCount())], ENCABEZADOS)
        for c in (6, 8, 9):
            self.assertEqual(t.horizontalHeaderItem(c).toolTip(), "Pendiente de definir", ENCABEZADOS[c])
        for c in (0, 1, 2, 3, 4, 5, 7, 10):
            self.assertEqual(t.horizontalHeaderItem(c).toolTip(), "")

    def test_numero_en_su_propia_columna_justo_despues_del_puesto(self):
        v = self.vista(self.abrir())
        t = v.tabla
        self.assertEqual(t.columnCount(), 11)
        self.assertEqual([t.horizontalHeaderItem(c).text() for c in range(4)], ["#", "N.º", "Infoplaza", "Regional"])
        self.assertEqual(self.columna(v, 1), [str(n) for n in v.numeros])
        for r in range(t.rowCount()):
            self.assertIsNone(v.celda(r, 2)[1])                           # la celda de Infoplaza lleva solo el nombre
            self.assertNotIn("N.º", v.celda(r, 2)[0])

    def test_orden_de_las_columnas_del_ranking(self):
        v = self.vista(self.abrir())
        t = v.tabla
        self.assertEqual([t.horizontalHeaderItem(c).text() for c in range(t.columnCount())],
                         ["#", "N.º", "Infoplaza", "Regional", "Presenc. /35", "Virtual /15", "Formac. /20",
                          "Activ. /15", "Redes /15", "Desafío", "Total mes"])

    def test_titulo_con_el_mes(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_ranking_titulo.text(), "Ranking — Diciembre 2026")

    def test_orden_por_total_descendente_con_empate_por_numero(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.numeros, [613, 4, 50, 273, 700, 701])
        esperado = [p.fila.numero for p in E.ranking(filas_t1())]
        self.assertEqual(v.numeros, esperado)

    def test_puestos_seguidos_sin_compartir_el_empate(self):
        v = self.vista(self.abrir())
        self.assertEqual(self.columna(v, 0), ["1", "2", "3", "4", "5", "6"])
        self.assertEqual([v.celda(r, 4)[0] for r in (1, 2)], ["35.0", "35.0"])       # 4 y 50 empatan en 47.0
        self.assertEqual(v.celda(1, 10)[0], v.celda(2, 10)[0])

    def test_celdas_de_la_primera_fila(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.celda(0, 1)[:2], ("613", None))
        self.assertEqual(v.celda(0, 2)[:2], ("El Carate", None))     # el nombre solo: el N.º tiene su columna
        self.assertEqual(v.celda(0, 3)[0], "Los Santos")
        self.assertEqual(v.celda(0, 4)[:2], ("35.0", "30 pts"))
        self.assertEqual(v.celda(0, 5)[:2], ("15.0", "42 pts"))
        self.assertEqual(v.celda(0, 7)[:2], ("15.0", "16 pts"))
        self.assertEqual(v.celda(0, 10)[0], "65.0 %")

    def test_cada_celda_coincide_con_t1(self):
        v = self.vista(self.abrir())
        for r, puesto in enumerate(E.ranking(filas_t1())):
            e = puesto.fila.evaluacion
            self.assertEqual(v.celda(r, 0)[0], str(puesto.posicion))
            self.assertEqual(v.celda(r, 1)[:2], (str(puesto.fila.numero), None))
            self.assertEqual(v.celda(r, 2)[:2], (puesto.fila.nombre, None))
            self.assertEqual(v.celda(r, 3)[0], puesto.fila.regional)
            for columna, clave in ((4, "capacitaciones"), (5, "virtuales"), (7, "actividades")):
                c = e.compromiso(clave)
                self.assertEqual(v.celda(r, columna)[:2], (f"{c.pct:.1f}", f"{c.puntos} pts"), (r, clave))
            if not e.sin_registros:
                self.assertEqual(v.celda(r, 10)[0], f"{e.total:.1f} %")

    def test_pendientes_son_una_raya_en_cada_fila(self):
        v = self.vista(self.abrir())
        for columna in (6, 8, 9):
            self.assertEqual(set(self.columna(v, columna)), {"—"}, ENCABEZADOS[columna])
            self.assertIsNone(v.celda(0, columna)[1])

    def test_chip_de_total_con_el_color_de_su_banda(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.celda(0, 10)[2], VERDE)       # 65.0
        self.assertEqual(v.celda(1, 10)[2], AMBAR)       # 47.0
        self.assertEqual(v.celda(3, 10)[:3], ("35.3 %", None, ROJO))

    def test_sin_registros_es_un_chip_rojo(self):
        v = self.vista(self.abrir())
        for r in (4, 5):
            self.assertEqual(v.celda(r, 10), ("sin registros", None, ROJO))
        self.assertEqual(v.celda(4, 4)[:2], ("0.0", "0 pts"))

    def test_sin_informe_aparece_como_sin_registros_y_0_por_ciento(self):
        v = self.vista(self.abrir())
        fila = v.numeros.index(700)
        self.assertEqual(v.celda(fila, 1)[0], "700")
        self.assertEqual(v.celda(fila, 2)[:2], ("Sin Informe", None))
        self.assertEqual(v.celda(fila, 10)[0], "sin registros")
        self.assertEqual([v.celda(fila, c)[0] for c in (4, 5, 7)], ["0.0", "0.0", "0.0"])

    def test_cerrada_no_aparece_aunque_tenga_registros(self):
        v = self.vista(self.abrir())
        self.assertNotIn("Antigua Cerrada", self.columna(v, 2))
        self.assertEqual(v.tabla.rowCount(), 6)

    def test_columnas_numericas_a_la_derecha(self):
        v = self.vista(self.abrir())
        derecha = int(Qt.AlignRight | Qt.AlignVCenter)
        for c in range(4, 11):
            self.assertEqual(int(v.tabla.item(0, c).textAlignment()), derecha, ENCABEZADOS[c])
            self.assertEqual(int(v.tabla.horizontalHeaderItem(c).textAlignment()), derecha, ENCABEZADOS[c])

    def test_nota_de_clic_y_conteo(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_hint.text(), "Clic en una fila para abrir el detalle de esa Infoplaza.")
        self.assertEqual(v.lbl_conteo.text(), "6 de 6 Infoplazas")

    def test_sin_widgets_por_fila(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.tabla.viewport().findChildren(QWidget), [])
        self.assertIsNone(v.tabla.cellWidget(0, 10))


class FiltrosTest(NacionalBase):
    def test_opciones_del_filtro_regional(self):
        v = self.vista(self.abrir())
        opciones = [v.combo_regional.itemText(i) for i in range(v.combo_regional.count())]
        self.assertEqual(opciones, ["Todas las regionales", "Chiriquí", "Los Santos", "Veraguas"])
        self.assertEqual(v.combo_regional.currentIndex(), 0)

    def test_filtrar_por_regional_renumera_los_puestos(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        self.assertEqual(v.numeros, [4, 273])                            # sin la cerrada 99
        self.assertEqual(self.columna(v, 0), ["1", "2"])
        self.assertEqual(v.numeros, [p.fila.numero for p in E.ranking(filas_t1(), regional="Chiriquí")])
        self.assertEqual(v.lbl_conteo.text(), "2 de 6 Infoplazas")

    def test_filtrar_no_cambia_los_kpi_ni_los_promedios(self):
        v = self.vista(self.abrir())
        antes = (v.kpi_valor["promedio"].text(), [val.text() for _, _, val in v.filas_regional])
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        self.assertEqual((v.kpi_valor["promedio"].text(), [val.text() for _, _, val in v.filas_regional]), antes)

    def test_volver_a_todas_las_regionales(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        v.combo_regional.setCurrentIndex(0)
        self.assertEqual(len(v.numeros), 6)

    def test_buscar_por_nombre_sin_distinguir_mayusculas(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.buscador.placeholderText(), "Buscar Infoplaza o N.º")
        v.buscador.setText("CARATE")
        self.assertEqual(v.numeros, [613])
        self.assertEqual(self.columna(v, 0), ["1"])
        v.buscador.setText("on")                                         # «Soná Norte» y «Tonosí»: subcadena del nombre
        self.assertEqual(v.numeros, [p.fila.numero for p in E.ranking(filas_t1(), busqueda="on")])
        self.assertEqual(sorted(v.numeros), [50, 701])

    def test_buscar_por_numero(self):
        v = self.vista(self.abrir())
        v.buscador.setText("70")
        self.assertEqual(v.numeros, [700, 701])
        v.buscador.setText("613")
        self.assertEqual(v.numeros, [613])

    def test_regional_y_busqueda_se_combinan(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Los Santos"))
        v.buscador.setText("a")
        self.assertEqual(v.numeros, [p.fila.numero for p in E.ranking(filas_t1(), "Los Santos", "a")])
        v.buscador.setText("alanje")                                     # Alanje es de Chiriquí
        self.assertEqual(v.numeros, [])

    def test_sin_resultados(self):
        v = self.vista(self.abrir())
        v.buscador.setText("zzz")
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertEqual(v.lbl_sin_resultados.text(), "Sin resultados.")
        self.assertFalse(v.lbl_sin_resultados.isHidden())
        self.assertTrue(v.tabla.isHidden())
        v.buscador.setText("")
        self.assertTrue(v.lbl_sin_resultados.isHidden())
        self.assertFalse(v.tabla.isHidden())
        self.assertEqual(len(v.numeros), 6)

    def test_el_filtro_sobrevive_a_un_cambio_de_mes_y_de_tema(self):
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Los Santos"))
        v.buscador.setText("a")
        self.elegir_mes(w, 11)
        v2 = self.vista(w)
        self.assertIsNot(v2, v)
        self.assertEqual(v2.combo_regional.currentText(), "Los Santos")
        self.assertEqual(v2.buscador.text(), "a")
        w.update_theme(True)
        v3 = self.vista(w)
        self.assertEqual(v3.combo_regional.currentText(), "Los Santos")
        self.assertEqual(v3.buscador.text(), "a")
        self.assertEqual(v3.numeros, [p.fila.numero for p in E.ranking(filas_t1(11), "Los Santos", "a")])


class MesTest(NacionalBase):
    def test_cambiar_de_mes_vuelve_a_pintar_con_los_datos_de_ese_mes(self):
        w = self.abrir()
        self.elegir_mes(w, 11)
        v = self.vista(w)
        self.assertEqual(v.lbl_ranking_titulo.text(), "Ranking — Noviembre 2026")
        esperado = E.ranking(filas_t1(11))
        self.assertEqual(v.numeros, [p.fila.numero for p in esperado])
        self.assertEqual(v.numeros[:2], [701, 613])                      # 35.0 y 11.7
        r = E.resumen_nacional(filas_t1(11))
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")
        self.assertEqual(v.kpi_valor["sin_registros"].text(), str(r.sin_registros))
        self.assertEqual(r.sin_registros, 4)

    def test_mes_sin_registros_en_ninguna_infoplaza(self):
        w = self.abrir()
        self.elegir_mes(w, 10)
        v = self.vista(w)
        self.assertEqual(v.kpi_valor["sin_registros"].text(), "6")
        self.assertEqual(v.kpi_valor["promedio"].text(), "0.0 %")
        self.assertEqual(v.numeros, sorted(v.numeros))                   # todos en 0.0: desempate por N.º
        self.assertEqual(set(self.columna(v, 10)), {"sin registros"})

    def test_mes_que_aun_no_inicia(self):
        w = self.abrir()
        ctx = modulo.ContextoVista(clave="nac", hoy=HOY, mes=(2027, 1), es_guerrero=True, oscuro=False,
                                   paleta=modulo.paleta(False), nacional=datos(), catalogo=CATALOGO)
        v = modulo.VistaNacional(ctx)
        self.assertEqual(v.lbl_vacio.text(), "Enero 2027 aún no inicia.")
        self.assertIsNone(v.tabla)

    def test_sin_infoplazas_abiertas(self):
        todas_cerradas = [dict(i, cerrada=True) for i in CATALOGO]
        v = self.vista(self.abrir(catalogo=todas_cerradas))
        self.assertEqual(v.lbl_vacio.text(), "No hay Infoplazas abiertas en el catálogo.")
        self.assertIsNone(v.tabla)

    def test_datos_sin_registros_no_rompen(self):
        w = self.abrir(registros={})
        v = self.vista(w)
        self.assertEqual(v.kpi_valor["sin_registros"].text(), "6")
        self.assertEqual(v.tabla.rowCount(), 6)


class ClicEnFilaTest(NacionalBase):
    def abrir(self, **extra):
        return super().abrir(mostrar=True, **extra)

    def clic(self, w, v, fila):
        y = v.tabla.rowViewportPosition(fila) + 10
        QTest.mouseClick(v.tabla.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(60, y))

    def test_clic_abre_el_detalle_de_esa_infoplaza(self):
        w = self.abrir()
        v = self.vista(w)
        self.clic(w, v, 3)                                               # 273 Boquete
        self.assertEqual(v.numeros[3], 273)
        self.assertEqual(w.pestana_actual(), "ip")
        self.assertEqual(w.infoplaza_seleccionada(), 273)
        self.assertEqual(w.combo_infoplaza.currentData(), 273)
        self.assertIn("Boquete", w.combo_infoplaza.currentText())

    def test_el_detalle_pide_y_pinta_los_datos_de_esa_infoplaza(self):
        w = self.abrir()
        self.clic(w, self.vista(w), 1)                                   # 4 Alanje
        self.assertEqual(self.infoplaza.instancias[-1].args[0], 4)
        self.infoplaza.instancias[-1].entregar(R4, "")
        detalle = w.pagina("ip").cuerpo()
        self.assertIsInstance(detalle, modulo.VistaCumplimiento)
        self.assertEqual(detalle.lbl_total.text(), "47.0 %")
        self.assertIn("Alanje", detalle.lbl_tira_titulo.text())

    def test_el_clic_respeta_el_orden_filtrado(self):
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        self.clic(w, v, 1)
        self.assertEqual(w.infoplaza_seleccionada(), 701)

    def test_clic_en_la_celda_del_numero_abre_el_detalle(self):
        w = self.abrir()
        v = self.vista(w)
        y = v.tabla.rowViewportPosition(1) + 10
        x = v.tabla.columnViewportPosition(1) + 10
        QTest.mouseClick(v.tabla.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
        self.assertEqual(w.infoplaza_seleccionada(), 4)
        self.assertEqual(w.pestana_actual(), "ip")

    def test_clic_en_cada_columna_abre_el_detalle(self):
        """L17: un clic real en cualquiera de las 11 columnas de la fila abre esa Infoplaza."""
        w = self.abrir()
        for columna in range(len(ENCABEZADOS)):
            w.seleccionar_pestana("nac")
            self.app.processEvents()
            v = self.vista(w)
            y = v.tabla.rowViewportPosition(1) + 10
            x = v.tabla.columnViewportPosition(columna) + 6
            QTest.mouseClick(v.tabla.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, y))
            self.assertEqual(w.pestana_actual(), "ip", ENCABEZADOS[columna])
            self.assertEqual(w.infoplaza_seleccionada(), 4, ENCABEZADOS[columna])

    def test_clic_tras_buscar_usa_la_fila_filtrada(self):
        """L17: tras filtrar por búsqueda, la fila 0 de la tabla es la primera de las visibles, no la del ranking completo."""
        w = self.abrir()
        v = self.vista(w)
        v.buscador.setText("on")                                         # «Tonosí» (50) y «Soná Norte» (701)
        self.assertEqual(v.numeros, [50, 701])
        self.clic(w, v, 1)
        self.assertEqual(w.infoplaza_seleccionada(), 701)
        w.seleccionar_pestana("nac")
        v = self.vista(w)
        self.assertEqual(v.numeros, [50, 701])                           # la búsqueda se recuerda
        self.clic(w, v, 0)
        self.assertEqual(w.infoplaza_seleccionada(), 50)

    def test_clic_programatico_de_celda_tambien_abre(self):
        w = self.abrir()
        v = self.vista(w)
        v.tabla.cellClicked.emit(0, 2)
        self.assertEqual(w.infoplaza_seleccionada(), 613)
        self.assertEqual(w.pestana_actual(), "ip")

    def test_volver_a_la_vista_nacional_conserva_filtro_y_mes(self):
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.tabla.cellClicked.emit(0, 0)
        w.seleccionar_pestana("nac")
        v2 = self.vista(w)
        self.assertEqual(v2.combo_regional.currentText(), "Chiriquí")
        self.assertEqual(v2.numeros, [4, 273])


class ExportarTest(NacionalBase):
    def test_boton_exportar_presente_y_habilitado_con_datos(self):
        v = self.vista(self.abrir())
        self.assertIsInstance(v.btn_exportar, QPushButton)
        self.assertEqual(v.btn_exportar.text(), "📥 Exportar Excel")
        self.assertTrue(v.btn_exportar.isEnabled())                          # T11: con datos se puede exportar (ver test_metas2027_export)
        self.assertNotIn("T11", v.btn_exportar.toolTip())


class TemaTest(NacionalBase):
    def test_cambio_de_tema_vuelve_a_pintar_con_la_paleta_nueva(self):
        w = self.abrir()
        claro = self.vista(w)
        self.assertEqual(claro.paleta, modulo.paleta(False))
        self.assertEqual(claro.tabla.itemDelegate().paleta, modulo.paleta(False))
        w.update_theme(True)
        oscuro = self.vista(w)
        self.assertIsNot(oscuro, claro)
        self.assertEqual(oscuro.paleta, modulo.paleta(True))
        self.assertEqual(oscuro.tabla.itemDelegate().paleta, modulo.paleta(True))
        self.assertEqual(oscuro.numeros, claro.numeros)
        self.assertIn(modulo.paleta(True)["pestana"], w.styleSheet())

    def test_los_colores_de_banda_son_los_mismos_en_ambos_temas(self):
        w = self.abrir(oscuro=True)
        v = self.vista(w)
        self.assertEqual([v.celda(r, 10)[2] for r in (0, 1, 3)], [VERDE, AMBAR, ROJO])

    def test_la_hoja_de_estilo_cubre_buscador_y_tabla_en_ambos_temas(self):
        for oscuro in (False, True):
            hoja = modulo.hoja_de_estilo(modulo.paleta(oscuro))
            for regla in ("QLineEdit#M27Buscador", "QTableWidget#M27Ranking", "QLabel#M27KpiValor"):
                self.assertIn(regla, hoja)


class RendimientoTest(NacionalBase):
    @staticmethod
    def grande(n=430):
        regionales = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]
        catalogo = [{"numero": i, "nombre": f"Infoplaza {i:03d}", "regional": regionales[i % 4], "cerrada": i % 50 == 0}
                    for i in range(1, n + 1)]
        registros = {}
        for i in range(1, n + 1):
            if i % 3:
                registros[i] = regs(caps=[cap("Diciembre")] * (i % 5), cvs=[cv("Diciembre")] * (i % 3),
                                    acts=[act("Diciembre")] * (i % 4))
        return catalogo, registros

    def test_430_filas_se_pintan_y_filtran_rapido(self):
        catalogo, registros = self.grande()
        w = self.crear(guerrero=True)
        w.resize(1400, 900)
        w.refrescar()
        t0 = time.perf_counter()
        self.nacional.instancias[-1].entregar(datos(catalogo, registros), "")
        pintado = time.perf_counter() - t0
        v = self.vista(w)
        abiertas = [c for c in catalogo if not c["cerrada"]]
        self.assertEqual(v.tabla.rowCount(), len(abiertas))
        self.assertGreaterEqual(len(abiertas), 420)
        self.assertLess(pintado, 3.0, f"pintar la vista nacional tardó {pintado:.2f} s")
        t0 = time.perf_counter()
        v.buscador.setText("1")
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Panamá"))
        filtrado = time.perf_counter() - t0
        self.assertLess(filtrado, 2.0, f"filtrar tardó {filtrado:.2f} s")
        self.assertEqual(v.numeros, [p.fila.numero for p in E.ranking(
            E.evaluar_infoplazas(catalogo, registros, 2026, 12, HOY), "Panamá", "1")])

    def test_el_ranking_grande_sigue_el_orden_de_t1(self):
        catalogo, registros = self.grande()
        v = self.vista(self.abrir(catalogo, registros))
        esperado = [p.fila.numero for p in E.ranking(E.evaluar_infoplazas(catalogo, registros, 2026, 12, HOY))]
        self.assertEqual(v.numeros, esperado)
        self.assertEqual(self.columna(v, 0)[:3] + self.columna(v, 0)[-1:], ["1", "2", "3", str(len(esperado))])


class PreserveTest(NacionalBase):
    def test_las_otras_pestanas_guerrero_siguen_como_antes(self):
        w = self.abrir()
        self.assertEqual(self.nombres(w), base.GUERRERO)
        w.seleccionar_pestana("reglas")                                  # «Acumulado» (T8), «Histórico» (T9) y «Reglas y datos» (T10) ya están llenos
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("reglas"))))
        self.assertEqual(w.estado_pestana("nac")[0], "contenido")

    def test_el_dinamizador_no_ve_la_vista_nacional(self):
        w = self.crear()
        self.assertNotIn("nac", w.claves_pestanas())

    def test_el_selector_de_mes_sigue_visible_en_la_vista_nacional(self):
        w = self.abrir(mostrar=True)
        self.assertTrue(w.combo_mes.isVisible())
        self.assertFalse(w.combo_infoplaza.isVisible())

    def test_error_de_carga_se_sigue_mostrando_como_estado(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        self.nacional.instancias[-1].entregar(None, "sin red")
        estado, texto = w.estado_pestana("nac")
        self.assertEqual(estado, "error")
        self.assertIn("sin red", texto)

    def test_la_vista_no_pide_nada_a_la_nube(self):
        w = self.abrir()
        n_nacional, n_info = len(self.nacional.instancias), len(self.infoplaza.instancias)
        self.vista(w).combo_regional.setCurrentIndex(1)
        self.vista(w).buscador.setText("x")
        self.assertEqual((len(self.nacional.instancias), len(self.infoplaza.instancias)), (n_nacional, n_info))


if __name__ == "__main__":
    unittest.main()
