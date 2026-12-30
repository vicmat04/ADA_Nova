"""Metas 2027 Etapa 2 (T8, S11 + L11): «Acumulado» para el Modo Guerrero y para el Dinamizador.

Qt offscreen, sin red ni base real: los hilos de carga son dobles de `test_metas2027_module` y «hoy» está
fijado en 10-dic-2026 (meses evaluados: sep, oct, nov, dic). Cada cifra que muestra la vista se compara con lo
que devuelve la API de T1 (`metas2027_evaluacion`: acumulado_infoplazas, tira_mensual, acumulado, banda_decimas)
sobre el mismo catálogo y los mismos registros.

Catálogo de prueba (sep–dic): 613 El Carate (sep 65.0, oct sin registros, nov 35.0, dic 65.0 → 41.3, 2 meses al
máximo), 4 Alanje y 50 Tonosí (sep y nov 47.0 → 23.5, empate), 273 Boquete (sep y dic 35.3 → 17.7), 701 Soná Norte
(solo nov 35.0 → 8.8), 700 sin informe (0.0), 99 cerrada (excluida aunque tenga 65.0 todos los meses).
"""
import os
import sys
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import QPoint, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QPushButton, QWidget  # noqa: E402

import metas2027_evaluacion as E  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import metas2027_reglas as R  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_module as base  # noqa: E402
from test_metas2027_cumplimiento import act, cap, cv, regs  # noqa: E402

HOY = base.HOY
VERDE, AMBAR, ROJO = modulo.COLORES_BANDA["verde"], modulo.COLORES_BANDA["ambar"], modulo.COLORES_BANDA["rojo"]
NOTA = ("Progreso global de un rango de meses. Como cada mes se evalúa sobre 100 %, el acumulado es el promedio "
        "de los meses del rango (por ejemplo: 80 %, 100 % y 90 % dan 90 %).")

CATALOGO = [
    {"numero": 613, "nombre": "El Carate", "regional": "Los Santos", "cerrada": False},
    {"numero": 273, "nombre": "Boquete", "regional": "Chiriquí", "cerrada": False},
    {"numero": 4, "nombre": "Alanje", "regional": "Chiriquí", "cerrada": False},
    {"numero": 50, "nombre": "Tonosí", "regional": "Los Santos", "cerrada": False},
    {"numero": 99, "nombre": "Antigua Cerrada", "regional": "Chiriquí", "cerrada": True},
    {"numero": 700, "nombre": "Sin Informe", "regional": "Veraguas", "cerrada": False},
    {"numero": 701, "nombre": "Soná Norte", "regional": "Veraguas", "cerrada": False},
]


def _mes65(mes):
    """Un mes al máximo: 3 × 10 + 6 × 7 + 2 × 8 pts = 35.0 + 15.0 + 15.0 = 65.0."""
    return regs(caps=[cap(mes)] * 3, cvs=[cv(mes)] * 6, acts=[act(mes)] * 2)


def _juntar(*partes):
    return regs(caps=[r for p in partes for r in p["capacitaciones"]],
                cvs=[r for p in partes for r in p["virtuales"]],
                acts=[r for p in partes for r in p["actividades"]])


R613 = _juntar(_mes65("Septiembre"), regs(caps=[cap("Noviembre")] * 3), _mes65("Diciembre"))   # 65.0, —, 35.0, 65.0
R273 = _juntar(*(regs(caps=[cap(m)] * 2, acts=[act(m)]) for m in ("Septiembre", "Diciembre")))  # 35.3 y 35.3
R4 = _juntar(*(regs(caps=[cap(m)] * 3, acts=[act(m)]) for m in ("Septiembre", "Noviembre")))   # 47.0 y 47.0
R50 = _juntar(*(regs(caps=[cap(m)] * 3, acts=[act(m)]) for m in ("Septiembre", "Noviembre")))  # empate con 4
R99 = _juntar(*(_mes65(m) for m in ("Septiembre", "Octubre", "Noviembre", "Diciembre")))
R701 = regs(caps=[cap("Noviembre")] * 3)                                                         # solo noviembre: 35.0
REGISTROS = {613: R613, 273: R273, 4: R4, 50: R50, 99: R99, 701: R701}                           # 700 no tiene informe
ENCABEZADOS = ["#", "N.º", "Infoplaza", "Regional", "Sep 26", "Oct 26", "Nov 26", "Dic 26", "Meses al máximo (65 %)",
               "Promedio acumulado"]
ORDEN = [613, 4, 50, 273, 701, 700]


def datos(catalogo=CATALOGO, registros=REGISTROS):
    return SimpleNamespace(infoplazas=[dict(i) for i in catalogo], registros=registros, periodos=[])


def t1(desde=None, hasta=None, regional=None, catalogo=CATALOGO, registros=REGISTROS, hoy=HOY):
    return E.acumulado_infoplazas(catalogo, registros, hoy, desde, hasta, regional)


def mes_de(combo):
    """(año, mes) del selector (Qt devuelve la tupla como lista)."""
    return tuple(combo.currentData())


def elegir_mes(combo, mes):
    """Elige en el selector el ítem de ese (año, mes); `findData` no compara tuplas."""
    indices = [i for i in range(combo.count()) if tuple(combo.itemData(i)) == mes]
    assert indices, mes
    combo.setCurrentIndex(indices[0])


def txt(decimas):
    return f"{decimas // 10}.{decimas % 10}"


class AcuBase(base.Metas2027ShellBase):
    def abrir(self, catalogo=CATALOGO, registros=REGISTROS, oscuro=False, mostrar=False, hoy=None):
        if hoy is not None:
            self.hoy = hoy
        w = self.crear(guerrero=True, oscuro=oscuro)
        w.resize(1500, 1000)
        if mostrar:
            w.show()
            self.app.processEvents()
        w.refrescar()
        self.nacional.instancias[-1].entregar(datos(catalogo, registros), "")
        w.seleccionar_pestana("acu")
        return w

    @staticmethod
    def vista(w):
        return w.pagina("acu").cuerpo()

    @staticmethod
    def columna(v, c):
        return [v.celda(r, c)[0] for r in range(v.tabla.rowCount())]

    @staticmethod
    def elegir(combo, mes):
        elegir_mes(combo, mes)

    def sucesion(self, v):
        return [v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())]


# ---------------------------------------------------------------------------
# Modo Guerrero
# ---------------------------------------------------------------------------
class NumerosTest(AcuBase):
    def test_es_la_vista_acumulado_y_no_el_marcador(self):
        w = self.abrir()
        self.assertEqual(w.estado_pestana("acu")[0], "contenido")
        self.assertIsInstance(self.vista(w), modulo.VistaAcumulado)
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("acu"))))

    def test_nota_informativa_exacta(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_nota.text(), NOTA)

    def test_titulos_de_los_kpi(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.kpi_titulo["promedio"].text(), "Promedio nacional del rango")
        self.assertEqual(v.kpi_titulo["evaluadas"].text(), "Infoplazas evaluadas")
        self.assertEqual(v.kpi_titulo["maximo"].text(), "Al máximo posible (65 %)")
        self.assertEqual(v.kpi_titulo["bajo"].text(), "Por debajo de 39 %")
        self.assertEqual(v.kpi_titulo["sin_registros"].text(), "Sin registros en el rango")

    def test_los_kpi_son_los_de_acumulado_infoplazas_de_t1(self):
        v = self.vista(self.abrir())
        r = t1()
        self.assertEqual(r.n_infoplazas, 6)
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")
        self.assertEqual(v.kpi_valor["promedio"].text(), "19.1 %")       # (413 + 235 + 235 + 177 + 88 + 0) / 6 = 191.3
        self.assertEqual(v.kpi_valor["evaluadas"].text(), "6")
        self.assertEqual(v.kpi_valor["bajo"].text(), str(r.bajo))
        self.assertEqual(v.kpi_valor["bajo"].text(), "4")                # L19: all but El Carate (41.3 ≥ 39.0) and the one without records
        self.assertEqual(v.kpi_valor["maximo"].text(), "1")              # solo El Carate tuvo meses en 65.0
        self.assertEqual(v.kpi_valor["sin_registros"].text(), "1")       # 700

    def test_nota_del_kpi_de_evaluadas_con_los_meses_del_rango(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.kpi_nota["evaluadas"].text(), "4 meses: Sep 26 – Dic 26")

    def test_el_promedio_se_colorea_con_su_banda_y_lleva_barra(self):
        v = self.vista(self.abrir())
        banda = E.banda_decimas(t1().promedio_decimas)
        self.assertEqual(v.kpi_valor["promedio"].property("banda"), banda)
        self.assertIn(modulo.COLORES_BANDA[banda], v.kpi_valor["promedio"].styleSheet())
        self.assertAlmostEqual(v.barra_promedio.fraccion, t1().promedio / 110)
        self.assertEqual(v.barra_promedio.color, modulo.COLORES_BANDA[banda])

    def test_el_promedio_nacional_es_la_media_de_los_promedios_de_las_infoplazas(self):
        r = t1()
        self.assertEqual(r.promedio_decimas, E.media_decimas([f.acumulado.promedio_decimas for f in r.filas]))
        v = self.vista(self.abrir())
        self.assertEqual(v.resultado.promedio_decimas, r.promedio_decimas)

    def test_cerrada_no_cuenta_en_nada(self):
        v = self.vista(self.abrir())
        self.assertNotIn(99, v.numeros)
        self.assertNotIn("Antigua Cerrada", self.columna(v, 2))
        self.assertEqual(v.tabla.rowCount(), 6)


class TablaTest(AcuBase):
    def test_encabezados_exactos_con_una_columna_por_mes(self):
        v = self.vista(self.abrir())
        self.assertEqual(self.sucesion(v), ENCABEZADOS)
        self.assertEqual(v.tabla.horizontalHeaderItem(4).toolTip(), "Septiembre 2026")

    def test_numero_en_su_propia_columna(self):
        v = self.vista(self.abrir())
        self.assertEqual(self.columna(v, 1), [str(n) for n in v.numeros])
        for r in range(v.tabla.rowCount()):
            self.assertIsNone(v.celda(r, 2)[1])
            self.assertNotIn("N.º", v.celda(r, 2)[0])

    def test_orden_por_promedio_descendente_con_empate_por_numero(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.numeros, ORDEN)
        self.assertEqual(v.numeros, [f.numero for f in t1().filas])
        self.assertEqual(self.columna(v, 9)[1:3], ["23.5 %", "23.5 %"])      # 4 y 50 empatan: primero el N.º menor

    def test_puestos_seguidos(self):
        v = self.vista(self.abrir())
        self.assertEqual(self.columna(v, 0), ["1", "2", "3", "4", "5", "6"])

    def test_cada_celda_coincide_con_t1(self):
        v = self.vista(self.abrir())
        for r, f in enumerate(t1().filas):
            self.assertEqual(v.celda(r, 0)[0], str(r + 1))
            self.assertEqual(v.celda(r, 1)[0], str(f.numero))
            self.assertEqual(v.celda(r, 2)[0], f.nombre)
            self.assertEqual(v.celda(r, 3)[0], f.regional)
            for c, ev in enumerate(f.tira, 4):
                if ev.sin_registros:
                    self.assertEqual(v.celda(r, c)[0], "—")
                    self.assertIsNone(v.color(r, c))
                else:
                    self.assertEqual(v.celda(r, c)[0], f"{txt(ev.total_decimas)}%")
                    self.assertEqual(v.color(r, c), modulo.COLORES_BANDA[ev.banda])
            n = len(f.tira)
            self.assertEqual(v.celda(r, 4 + n)[0], f"{f.acumulado.meses_maximo} de {n}")
            self.assertEqual(v.celda(r, 5 + n)[0], f"{txt(f.acumulado.promedio_decimas)} %")
            self.assertEqual(v.celda(r, 5 + n)[2], modulo.COLORES_BANDA[E.banda_decimas(f.acumulado.promedio_decimas)])

    def test_celdas_de_el_carate(self):
        v = self.vista(self.abrir())
        self.assertEqual([v.celda(0, c)[0] for c in range(10)],
                         ["1", "613", "El Carate", "Los Santos", "65.0%", "—", "35.0%", "65.0%", "2 de 4", "41.3 %"])
        self.assertEqual([v.color(0, c) for c in (4, 5, 6, 7)], [VERDE, None, ROJO, VERDE])   # 35.0 < 39.0: rojo
        self.assertEqual(v.celda(0, 9)[2], AMBAR)                                               # 41.3 ≥ 39.0

    def test_mes_sin_registros_es_una_raya_y_cuenta_cero_en_el_promedio(self):
        v = self.vista(self.abrir())
        r = v.numeros.index(701)                       # solo noviembre: 35.0 / 4 meses = 8.8
        self.assertEqual([v.celda(r, c)[0] for c in range(4, 8)], ["—", "—", "35.0%", "—"])
        self.assertEqual(v.celda(r, 9)[0], "8.8 %")                      # 350 / 4 = 87.5 → 88 (mitad hacia arriba)
        self.assertEqual(v.celda(r, 8)[0], "0 de 4")

    def test_sin_informe_es_0_por_ciento_y_todos_los_meses_con_raya(self):
        v = self.vista(self.abrir())
        r = v.numeros.index(700)
        self.assertEqual([v.celda(r, c)[0] for c in range(4, 8)], ["—"] * 4)
        self.assertEqual(v.celda(r, 8)[0], "0 de 4")
        self.assertEqual(v.celda(r, 9)[:3], ("0.0 %", None, ROJO))

    def test_meses_al_maximo_cuenta_solo_los_de_65(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.celda(0, 8)[0], "2 de 4")                       # El Carate: sep y dic en 65.0, nov en 35.0
        self.assertEqual(v.celda(1, 8)[0], "0 de 4")                       # Alanje: 47.0 no es el máximo

    def test_columnas_numericas_a_la_derecha_y_encabezado_alineado(self):
        v = self.vista(self.abrir())
        derecha = int(Qt.AlignRight | Qt.AlignVCenter)
        for c in range(4, 10):
            self.assertEqual(int(v.tabla.item(0, c).textAlignment()), derecha, ENCABEZADOS[c])
            self.assertEqual(int(v.tabla.horizontalHeaderItem(c).textAlignment()), derecha, ENCABEZADOS[c])

    def test_titulo_pie_y_conteo(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_tabla_titulo.text(), "Acumulado por Infoplaza — Septiembre 2026 a Diciembre 2026")
        self.assertEqual(v.lbl_hint.text(), "Clic en una fila para abrir el detalle mes a mes de esa Infoplaza.")
        self.assertEqual(v.lbl_conteo.text(), "6 de 6 Infoplazas")

    def test_sin_widgets_por_fila(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.tabla.viewport().findChildren(QWidget), [])
        self.assertIsNone(v.tabla.cellWidget(0, 9))

    def test_el_registro_sin_anio_no_se_ubica_y_no_suma(self):
        registros = dict(REGISTROS)
        registros[701] = regs(caps=[dict(cap("Noviembre"), anio=None)] * 3)
        v = self.vista(self.abrir(registros=registros))
        r = v.numeros.index(701)
        self.assertEqual(v.celda(r, 9)[0], "0.0 %")


class RangoTest(AcuBase):
    def test_los_selectores_llegan_solo_hasta_el_mes_actual(self):
        v = self.vista(self.abrir())
        esperados = [E.etiqueta_mes(a, m, HOY) for a, m in E.meses_hasta(HOY)]
        self.assertEqual([v.combo_desde.itemText(i) for i in range(v.combo_desde.count())], esperados)
        self.assertEqual([v.combo_hasta.itemText(i) for i in range(v.combo_hasta.count())], esperados)
        self.assertEqual(esperados[0], "Septiembre 2026")
        self.assertEqual(esperados[-1], "Diciembre 2026 (en curso)")
        self.assertNotIn("Enero 2027", " ".join(esperados))

    def test_rotulos_del_rango(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_rango_titulo.text(), "Rango")
        self.assertEqual([l.text() for l in v.etiquetas_rango], ["Desde", "Hasta", "Regional"])

    def test_por_defecto_todo_el_rango_de_sep_2026_al_mes_actual(self):
        v = self.vista(self.abrir())
        self.assertEqual(mes_de(v.combo_desde), (2026, 9))
        self.assertEqual(mes_de(v.combo_hasta), (2026, 12))
        self.assertEqual((v.desde, v.hasta), ((2026, 9), (2026, 12)))
        self.assertEqual(v.meses, E.meses_hasta(HOY))

    def test_cambiar_hasta_recalcula_columnas_kpi_y_tabla_con_t1(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_hasta, (2026, 11))
        r = t1(hasta=(2026, 11))
        self.assertEqual(self.sucesion(v), ["#", "N.º", "Infoplaza", "Regional", "Sep 26", "Oct 26", "Nov 26",
                                           "Meses al máximo (65 %)", "Promedio acumulado"])
        self.assertEqual(v.numeros, [f.numero for f in r.filas])
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")
        self.assertEqual(v.kpi_nota["evaluadas"].text(), "3 meses: Sep 26 – Nov 26")
        self.assertEqual(v.lbl_tabla_titulo.text(), "Acumulado por Infoplaza — Septiembre 2026 a Noviembre 2026")
        for fila, f in enumerate(r.filas):
            self.assertEqual(v.celda(fila, 8)[0], f"{txt(f.acumulado.promedio_decimas)} %")
            self.assertEqual(v.celda(fila, 7)[0], f"{f.acumulado.meses_maximo} de 3")

    def test_cambiar_desde_recalcula(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 11))
        r = t1(desde=(2026, 11))
        self.assertEqual(self.sucesion(v)[4:6], ["Nov 26", "Dic 26"])
        self.assertEqual(v.numeros, [f.numero for f in r.filas])
        self.assertEqual(v.kpi_nota["evaluadas"].text(), "2 meses: Nov 26 – Dic 26")
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")

    def test_un_solo_mes(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 9))
        self.elegir(v.combo_hasta, (2026, 9))
        r = t1((2026, 9), (2026, 9))
        self.assertEqual(self.sucesion(v)[4], "Sep 26")
        self.assertEqual(v.kpi_nota["evaluadas"].text(), "1 mes: Sep 26")
        self.assertEqual(v.numeros, [f.numero for f in r.filas])
        self.assertEqual(v.celda(0, 5)[0], "1 de 1")                                            # El Carate (65.0)

    def test_desde_mayor_que_hasta_se_intercambian(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_hasta, (2026, 10))
        self.elegir(v.combo_desde, (2026, 12))                                                   # diciembre > octubre
        self.assertEqual(mes_de(v.combo_desde), (2026, 10))
        self.assertEqual(mes_de(v.combo_hasta), (2026, 12))
        self.assertEqual((v.desde, v.hasta), ((2026, 10), (2026, 12)))
        r = t1((2026, 12), (2026, 10))
        self.assertEqual(r.meses, [(2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual(self.sucesion(v)[4:7], ["Oct 26", "Nov 26", "Dic 26"])
        self.assertEqual(v.numeros, [f.numero for f in r.filas])

    def test_hasta_menor_que_desde_tambien_se_intercambian(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 11))
        self.elegir(v.combo_hasta, (2026, 9))
        self.assertEqual((mes_de(v.combo_desde), mes_de(v.combo_hasta)), ((2026, 9), (2026, 11)))
        self.assertEqual(v.resultado.meses, [(2026, 9), (2026, 10), (2026, 11)])

    def test_el_rango_sobrevive_a_un_cambio_de_mes_y_de_tema(self):
        w = self.abrir()
        v = self.vista(w)
        self.elegir(v.combo_desde, (2026, 10))
        self.elegir(v.combo_hasta, (2026, 11))
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 10)))
        v2 = self.vista(w)
        self.assertIsNot(v2, v)
        self.assertEqual((mes_de(v2.combo_desde), mes_de(v2.combo_hasta)), ((2026, 10), (2026, 11)))
        w.update_theme(True)
        v3 = self.vista(w)
        self.assertIsNot(v3, v2)
        self.assertEqual((v3.desde, v3.hasta), ((2026, 10), (2026, 11)))
        self.assertEqual(v3.numeros, [f.numero for f in t1((2026, 10), (2026, 11)).filas])

    def test_el_rango_se_recuerda_entre_pestanas(self):
        w = self.abrir()
        self.elegir(self.vista(w).combo_desde, (2026, 11))
        w.seleccionar_pestana("nac")
        w.seleccionar_pestana("acu")
        self.assertEqual(self.vista(w).desde, (2026, 11))

    def test_un_extremo_no_tocado_sigue_al_mes_actual_cuando_cambia_el_mes(self):
        w = self.abrir()
        self.elegir(self.vista(w).combo_desde, (2026, 10))                  # hasta queda en el extremo (por defecto)
        self.hoy = date(2027, 1, 12)                                         # entra enero
        w.refrescar()
        v = self.vista(w)
        self.assertEqual(v.hasta, (2027, 1))
        self.assertEqual(v.desde, (2026, 10))
        self.assertEqual(self.sucesion(v)[4:8], ["Oct 26", "Nov 26", "Dic 26", "Ene 27"])

    def test_un_rango_guardado_fuera_del_horizonte_se_ajusta(self):
        w = self.abrir()
        w._acu_desde, w._acu_hasta = (2025, 1), (2030, 1)
        w._render_actual()
        v = self.vista(w)
        self.assertEqual((v.desde, v.hasta), ((2026, 9), (2026, 12)))

    def test_el_mes_en_curso_lleva_su_marca_en_los_selectores(self):
        v = self.vista(self.abrir())
        self.assertIn("(en curso)", v.combo_hasta.currentText())


class FiltrosTest(AcuBase):
    def test_opciones_del_filtro_regional(self):
        v = self.vista(self.abrir())
        opciones = [v.combo_regional.itemText(i) for i in range(v.combo_regional.count())]
        self.assertEqual(opciones, ["Todas las regionales", "Chiriquí", "Los Santos", "Veraguas"])
        self.assertEqual(v.combo_regional.currentIndex(), 0)

    def test_filtrar_por_regional_recalcula_los_kpi_con_t1(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        r = t1(regional="Chiriquí")
        self.assertEqual(v.numeros, [f.numero for f in r.filas])
        self.assertEqual(v.numeros, [4, 273])                                # sin la cerrada 99
        self.assertEqual(v.kpi_titulo["promedio"].text(), "Promedio de Chiriquí del rango")
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")
        self.assertEqual(v.kpi_valor["promedio"].text(), "20.6 %")           # (235 + 177) / 2 = 206
        self.assertEqual(v.kpi_valor["evaluadas"].text(), "2")
        self.assertEqual(v.kpi_valor["bajo"].text(), str(r.bajo))
        self.assertEqual(self.columna(v, 0), ["1", "2"])
        self.assertEqual(v.lbl_conteo.text(), "2 de 2 Infoplazas")

    def test_volver_a_todas_las_regionales(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        v.combo_regional.setCurrentIndex(0)
        self.assertEqual(v.numeros, ORDEN)
        self.assertEqual(v.kpi_titulo["promedio"].text(), "Promedio nacional del rango")

    def test_buscar_por_nombre_sin_distinguir_mayusculas(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.buscador.placeholderText(), "Buscar Infoplaza o N.º")
        v.buscador.setText("CARATE")
        self.assertEqual(v.numeros, [613])
        self.assertEqual(self.columna(v, 0), ["1"])
        v.buscador.setText("on")                                             # «Soná Norte» y «Tonosí»
        self.assertEqual(v.numeros, [50, 701])
        self.assertEqual(self.columna(v, 0), ["1", "2"])

    def test_buscar_por_numero(self):
        v = self.vista(self.abrir())
        v.buscador.setText("70")
        self.assertEqual(v.numeros, [701, 700])
        v.buscador.setText("613")
        self.assertEqual(v.numeros, [613])

    def test_la_busqueda_no_cambia_los_kpi(self):
        v = self.vista(self.abrir())
        antes = {k: l.text() for k, l in v.kpi_valor.items()}
        v.buscador.setText("alanje")
        self.assertEqual({k: l.text() for k, l in v.kpi_valor.items()}, antes)
        self.assertEqual(v.lbl_conteo.text(), "1 de 6 Infoplazas")

    def test_regional_y_busqueda_se_combinan(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Los Santos"))
        v.buscador.setText("a")
        self.assertEqual(v.numeros, [613])                                   # Tonosí no tiene «a»
        v.buscador.setText("alanje")                                         # Alanje es de Chiriquí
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

    def test_el_filtro_regional_respeta_el_rango(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_hasta, (2026, 10))
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Los Santos"))
        r = t1(hasta=(2026, 10), regional="Los Santos")
        self.assertEqual(v.numeros, [f.numero for f in r.filas])
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{r.promedio:.1f} %")

    def test_cambiar_el_rango_conserva_regional_y_busqueda(self):
        v = self.vista(self.abrir())
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.buscador.setText("a")
        self.elegir(v.combo_hasta, (2026, 11))
        self.assertEqual(v.combo_regional.currentText(), "Chiriquí")
        self.assertEqual(v.buscador.text(), "a")
        self.assertEqual(v.numeros, [4])                                     # Boquete no tiene «a»

    def test_filtro_y_busqueda_sobreviven_a_un_cambio_de_mes_y_de_tema(self):
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Los Santos"))
        v.buscador.setText("a")
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 11)))
        v2 = self.vista(w)
        self.assertIsNot(v2, v)
        self.assertEqual((v2.combo_regional.currentText(), v2.buscador.text()), ("Los Santos", "a"))
        w.update_theme(True)
        v3 = self.vista(w)
        self.assertEqual((v3.combo_regional.currentText(), v3.buscador.text()), ("Los Santos", "a"))
        self.assertEqual(v3.numeros, [613])
        self.assertEqual(v3.numeros, [f.numero for f in t1(regional="Los Santos").filas if "a" in f.nombre.casefold()])

    def test_una_regional_guardada_que_ya_no_existe_vuelve_a_todas(self):
        w = self.abrir()
        w._acu_regional = "Colón"
        w._render_actual()
        v = self.vista(w)
        self.assertEqual(v.combo_regional.currentIndex(), 0)
        self.assertEqual(v.numeros, ORDEN)


class ClicEnFilaTest(AcuBase):
    def abrir(self, **extra):
        return super().abrir(mostrar=True, **extra)

    @staticmethod
    def clic(v, fila, columna=0):
        y = v.tabla.rowViewportPosition(fila) + 10
        x = v.tabla.columnViewportPosition(columna) + 6
        QTest.mouseClick(v.tabla.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, y))

    def test_clic_abre_el_detalle_de_esa_infoplaza(self):
        w = self.abrir()
        v = self.vista(w)
        self.clic(v, 3)                                                      # 273 Boquete
        self.assertEqual(v.numeros[3], 273)
        self.assertEqual(w.pestana_actual(), "ip")
        self.assertEqual(w.infoplaza_seleccionada(), 273)
        self.assertEqual(w.combo_infoplaza.currentData(), 273)
        self.assertIn("Boquete", w.combo_infoplaza.currentText())

    def test_clic_en_cada_columna_abre_el_detalle(self):
        w = self.abrir()
        v = self.vista(w)
        for columna in range(v.tabla.columnCount()):
            w.seleccionar_pestana("acu")
            self.app.processEvents()
            v = self.vista(w)
            self.clic(v, 1, columna)                                         # 4 Alanje
            self.assertEqual(w.pestana_actual(), "ip", columna)
            self.assertEqual(w.infoplaza_seleccionada(), 4, columna)

    def test_el_clic_respeta_el_orden_filtrado(self):
        w = self.abrir()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Veraguas"))
        self.clic(v, 1, 5)
        self.assertEqual(w.infoplaza_seleccionada(), 700)                    # ordenadas: 701 (8.8) y 700 (0.0)

    def test_el_clic_tras_una_busqueda_usa_la_fila_filtrada(self):
        w = self.abrir()
        v = self.vista(w)
        v.buscador.setText("o")                                              # Boquete, Tonosí, Soná Norte, Sin Informe...
        self.assertEqual(v.numeros, [50, 273, 701, 700])
        self.clic(v, 2, 9)
        self.assertEqual(w.infoplaza_seleccionada(), 701)

    def test_el_clic_tras_cambiar_el_rango_usa_la_fila_nueva(self):
        w = self.abrir()
        v = self.vista(w)
        self.elegir(v.combo_desde, (2026, 11))
        self.assertEqual(v.numeros[:3], [613, 4, 50])                        # 613: (35.0 + 65.0) / 2 = 50.0
        self.clic(v, 1, 3)
        self.assertEqual(w.infoplaza_seleccionada(), 4)

    def test_el_detalle_pide_y_pinta_los_datos_de_esa_infoplaza(self):
        w = self.abrir()
        self.clic(self.vista(w), 1)                                          # 4 Alanje
        self.assertEqual(self.infoplaza.instancias[-1].args[0], 4)
        self.infoplaza.instancias[-1].entregar(R4, "")
        detalle = w.pagina("ip").cuerpo()
        self.assertIsInstance(detalle, modulo.VistaCumplimiento)
        self.assertIn("Alanje", detalle.lbl_tira_titulo.text())

    def test_clic_programatico_de_celda_tambien_abre(self):
        w = self.abrir()
        v = self.vista(w)
        v.tabla.cellClicked.emit(0, 2)
        self.assertEqual(w.infoplaza_seleccionada(), 613)
        self.assertEqual(w.pestana_actual(), "ip")

    def test_volver_al_acumulado_conserva_rango_y_filtro(self):
        w = self.abrir()
        v = self.vista(w)
        self.elegir(v.combo_hasta, (2026, 11))
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Chiriquí"))
        v.tabla.cellClicked.emit(0, 0)
        w.seleccionar_pestana("acu")
        v2 = self.vista(w)
        self.assertEqual(v2.hasta, (2026, 11))
        self.assertEqual(v2.combo_regional.currentText(), "Chiriquí")
        self.assertEqual(v2.numeros, [4, 273])


class ExportarTest(AcuBase):
    def test_boton_exportar_presente_y_habilitado_con_datos(self):
        v = self.vista(self.abrir())
        self.assertIsInstance(v.btn_exportar, QPushButton)
        self.assertEqual(v.btn_exportar.text(), "📥 Exportar Excel")
        self.assertTrue(v.btn_exportar.isEnabled())                          # T11: con datos se puede exportar (ver test_metas2027_export)
        self.assertNotIn("T11", v.btn_exportar.toolTip())


class EstadosTest(AcuBase):
    def test_sin_infoplazas_abiertas(self):
        todas_cerradas = [dict(i, cerrada=True) for i in CATALOGO]
        v = self.vista(self.abrir(catalogo=todas_cerradas))
        self.assertEqual(v.resultado.n_infoplazas, 0)
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertEqual(v.lbl_sin_resultados.text(), "Sin resultados.")
        self.assertEqual(v.kpi_valor["promedio"].text(), "—")
        self.assertEqual(v.kpi_valor["evaluadas"].text(), "0")

    def test_datos_sin_registros_no_rompen(self):
        v = self.vista(self.abrir(registros={}))
        self.assertEqual(v.tabla.rowCount(), 6)
        self.assertEqual(v.kpi_valor["sin_registros"].text(), "6")
        self.assertEqual(v.kpi_valor["promedio"].text(), "0.0 %")

    def test_antes_de_septiembre_el_cascaron_muestra_el_estado_vacio_y_no_la_vista(self):
        w = self.crear(guerrero=True)
        self.hoy = date(2026, 8, 20)
        w.refrescar()
        w.seleccionar_pestana("acu")
        self.assertEqual(w.estado_pestana("acu")[0], "vacio")

    def test_la_vista_sin_meses_no_rompe(self):
        ctx = modulo.ContextoVista(clave="acu", hoy=date(2026, 8, 20), mes=None, es_guerrero=True, oscuro=False,
                                   paleta=modulo.paleta(False), nacional=datos(), catalogo=CATALOGO)
        v = modulo.VistaAcumulado(ctx)
        self.assertEqual(v.lbl_vacio.text(), modulo.TEXTO_SIN_INICIO)
        self.assertIsNone(v.tabla)


class TemaTest(AcuBase):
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
        v = self.vista(self.abrir(oscuro=True))
        self.assertEqual([v.color(0, c) for c in (4, 6, 7)], [VERDE, ROJO, VERDE])
        self.assertEqual(v.celda(0, 9)[2], AMBAR)

    def test_la_hoja_de_estilo_cubre_la_vista_en_ambos_temas(self):
        for oscuro in (False, True):
            hoja = modulo.hoja_de_estilo(modulo.paleta(oscuro))
            for regla in ("QLabel#M27NotaInfo", "QTableWidget#M27Ranking", "QLabel#M27KpiValor"):
                self.assertIn(regla, hoja)


class RendimientoTest(AcuBase):
    @staticmethod
    def grande(n=430):
        regionales = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]
        catalogo = [{"numero": i, "nombre": f"Infoplaza {i:03d}", "regional": regionales[i % 4], "cerrada": i % 50 == 0}
                    for i in range(1, n + 1)]
        registros = {}
        meses = [(2026, m) for m in range(9, 13)] + [(2027, m) for m in range(1, 9)]
        for i in range(1, n + 1):
            if i % 3 == 0:
                continue
            caps, cvs, acts = [], [], []
            for k, (anio, mes) in enumerate(meses):
                if (i + k) % 4 == 0:
                    continue
                nombre = R.MESES[mes - 1]
                caps += [cap(nombre, anio=anio)] * ((i + k) % 4)
                cvs += [cv(nombre, anio=anio)] * ((i + k) % 2)
                acts += [act(nombre, anio=anio)] * ((i + k) % 3)
            registros[i] = regs(caps, cvs, acts)
        return catalogo, registros

    def test_430_filas_por_12_meses_se_pintan_y_filtran_rapido(self):
        catalogo, registros = self.grande()
        hoy = date(2027, 8, 15)
        self.hoy = hoy
        w = self.crear(guerrero=True)
        w.resize(1500, 900)
        w.refrescar()
        self.nacional.instancias[-1].entregar(datos(catalogo, registros), "")
        t0 = time.perf_counter()
        w.seleccionar_pestana("acu")
        pintado = time.perf_counter() - t0
        v = self.vista(w)
        abiertas = [c for c in catalogo if not c["cerrada"]]
        self.assertEqual(v.tabla.rowCount(), len(abiertas))
        self.assertEqual(v.tabla.columnCount(), 4 + 12 + 2)
        self.assertGreaterEqual(len(abiertas), 420)
        self.assertLess(pintado, 3.0, f"pintar el acumulado tardó {pintado:.2f} s")
        t0 = time.perf_counter()
        v.buscador.setText("1")
        busqueda = time.perf_counter() - t0
        self.assertLess(busqueda, 1.0, f"buscar tardó {busqueda:.2f} s")
        t0 = time.perf_counter()
        v.combo_regional.setCurrentIndex(v.combo_regional.findText("Panamá"))
        v.combo_hasta.setCurrentIndex(v.combo_hasta.count() - 2)
        filtrado = time.perf_counter() - t0
        self.assertLess(filtrado, 3.0, f"filtrar y cambiar el rango tardó {filtrado:.2f} s")
        esperado = E.acumulado_infoplazas(catalogo, registros, hoy, (2026, 9), (2027, 7), "Panamá")
        self.assertEqual(v.numeros, [f.numero for f in esperado.filas if "1" in f.nombre or "1" in str(f.numero)])

    def test_el_orden_grande_sigue_el_de_t1(self):
        catalogo, registros = self.grande(120)
        hoy = date(2027, 8, 15)
        self.hoy = hoy
        v = self.vista(self.abrir(catalogo, registros))
        esperado = E.acumulado_infoplazas(catalogo, registros, hoy)
        self.assertEqual(v.numeros, [f.numero for f in esperado.filas])
        self.assertEqual(self.columna(v, 0)[:3], ["1", "2", "3"])


# ---------------------------------------------------------------------------
# Dinamizador (L11): solo su Infoplaza
# ---------------------------------------------------------------------------
class AcuPropioBase(base.Metas2027ShellBase):
    def abrir(self, registros=R613, oscuro=False, mostrar=False, **extra):
        w = self.crear(guerrero=False, oscuro=oscuro, **extra)
        w.resize(1300, 900)
        if mostrar:
            w.show()
            self.app.processEvents()
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(registros, "")
        self.catalogo.instancias[-1].entregar([dict(i) for i in CATALOGO], "")
        w.seleccionar_pestana("acu")
        return w

    @staticmethod
    def vista(w):
        return w.pagina("acu").cuerpo()

    @staticmethod
    def columna(v, c):
        return [v.celda(r, c)[0] for r in range(v.tabla.rowCount())]

    @staticmethod
    def elegir(combo, mes):
        elegir_mes(combo, mes)


class DinamizadorTest(AcuPropioBase):
    def test_es_la_variante_propia_y_no_el_marcador(self):
        w = self.abrir()
        self.assertEqual(w.estado_pestana("acu")[0], "contenido")
        v = self.vista(w)
        self.assertIsInstance(v, modulo.VistaAcumuladoPropio)
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("acu"))))

    def test_no_pide_datos_nacionales(self):
        w = self.abrir()
        self.assertEqual(self.nacional.instancias, [])
        self.assertEqual(w._fuentes_de("acu"), [("infoplaza", 613)])

    def test_selectores_de_rango_hasta_el_mes_actual(self):
        v = self.vista(self.abrir())
        esperados = [E.etiqueta_mes(a, m, HOY) for a, m in E.meses_hasta(HOY)]
        self.assertEqual([v.combo_desde.itemText(i) for i in range(v.combo_desde.count())], esperados)
        self.assertEqual([v.combo_hasta.itemText(i) for i in range(v.combo_hasta.count())], esperados)
        self.assertEqual((mes_de(v.combo_desde), mes_de(v.combo_hasta)), ((2026, 9), (2026, 12)))
        self.assertEqual([l.text() for l in v.etiquetas_rango], ["Desde", "Hasta"])

    def test_sin_regional_ni_buscador_ni_exportar(self):
        v = self.vista(self.abrir())
        self.assertIsNone(getattr(v, "combo_regional", None))
        self.assertIsNone(getattr(v, "buscador", None))
        self.assertIsNone(getattr(v, "btn_exportar", None))

    def test_nota_informativa(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_nota.text(), NOTA)

    def test_muestra_un_mes_por_fila_con_porcentaje_y_puntos_por_compromiso(self):
        v = self.vista(self.abrir())
        tira = E.tira_mensual(R613, HOY)
        self.assertEqual(self.columna(v, 0), ["Septiembre 2026", "Octubre 2026", "Noviembre 2026", "Diciembre 2026"])
        self.assertEqual([v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())],
                         ["Mes", "Capacitaciones /35", "Cursos virtuales /15", "Actividades /15", "Total mes"])
        for r, ev in enumerate(tira):
            for c, clave in enumerate(E.CLAVES_COMPROMISO, 1):
                comp = ev.compromiso(clave)
                self.assertEqual(v.celda(r, c)[:2], (txt(comp.decimas), f"{comp.puntos} pts"), (r, clave))
            if ev.sin_registros:
                self.assertEqual(v.celda(r, 4), ("sin registros", None, ROJO))
            else:
                self.assertEqual(v.celda(r, 4), (f"{txt(ev.total_decimas)} %", None, modulo.COLORES_BANDA[ev.banda]))
        self.assertEqual(v.celda(0, 4)[:3], ("65.0 %", None, VERDE))
        self.assertEqual(v.celda(0, 1)[:2], ("35.0", "30 pts"))
        self.assertEqual(v.celda(0, 2)[:2], ("15.0", "42 pts"))
        self.assertEqual(v.celda(2, 4)[:3], ("35.0 %", None, ROJO))

    def test_kpi_con_el_acumulado_de_t1(self):
        v = self.vista(self.abrir())
        a = E.acumulado(E.tira_mensual(R613, HOY))
        self.assertEqual(v.acumulado.promedio_decimas, a.promedio_decimas)
        self.assertEqual(v.kpi_titulo["promedio"].text(), "Promedio acumulado del rango")
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{a.promedio:.1f} %")
        self.assertEqual(v.kpi_valor["promedio"].text(), "41.3 %")                     # (650 + 0 + 350 + 650) / 4 = 41.25 → 41.3
        self.assertEqual(v.kpi_valor["promedio"].property("banda"), "ambar")
        self.assertEqual(v.kpi_titulo["maximo"].text(), "Al máximo posible (65 %)")
        self.assertEqual(v.kpi_valor["maximo"].text(), f"{a.meses_maximo} de {a.n_meses}")
        self.assertEqual(v.kpi_valor["maximo"].text(), "2 de 4")
        self.assertEqual(v.kpi_titulo["con_registros"].text(), "Meses con registros")
        self.assertEqual(v.kpi_valor["con_registros"].text(), f"{a.con_datos} de {a.n_meses}")
        self.assertEqual(v.kpi_nota["promedio"].text(), "4 meses: Sep 26 – Dic 26")

    def test_el_promedio_cuenta_cero_los_meses_sin_registros(self):
        v = self.vista(self.abrir(registros=R701))                                    # solo noviembre: 35.0 de 4 meses
        self.assertEqual(v.kpi_valor["promedio"].text(), "8.8 %")
        self.assertEqual(v.kpi_valor["con_registros"].text(), "1 de 4")
        self.assertEqual(self.columna(v, 0), ["Septiembre 2026", "Octubre 2026", "Noviembre 2026", "Diciembre 2026"])
        self.assertEqual([v.celda(r, 4)[0] for r in range(4)], ["sin registros", "sin registros", "35.0 %", "sin registros"])

    def test_cambiar_el_rango_recalcula(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 11))
        tira = E.tira_mensual(R613, HOY, desde=(2026, 11))
        self.assertEqual(self.columna(v, 0), ["Noviembre 2026", "Diciembre 2026"])
        self.assertEqual(v.kpi_valor["promedio"].text(), f"{E.acumulado(tira).promedio:.1f} %")
        self.assertEqual(v.kpi_valor["promedio"].text(), "50.0 %")
        self.assertEqual(v.kpi_nota["promedio"].text(), "2 meses: Nov 26 – Dic 26")
        self.assertEqual(v.kpi_valor["maximo"].text(), "1 de 2")

    def test_desde_mayor_que_hasta_se_intercambian(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_hasta, (2026, 10))
        self.elegir(v.combo_desde, (2026, 12))
        self.assertEqual((mes_de(v.combo_desde), mes_de(v.combo_hasta)), ((2026, 10), (2026, 12)))
        self.assertEqual(self.columna(v, 0), ["Octubre 2026", "Noviembre 2026", "Diciembre 2026"])

    def test_un_solo_mes(self):
        v = self.vista(self.abrir())
        self.elegir(v.combo_desde, (2026, 9))
        self.elegir(v.combo_hasta, (2026, 9))
        self.assertEqual(self.columna(v, 0), ["Septiembre 2026"])
        self.assertEqual(v.kpi_nota["promedio"].text(), "1 mes: Sep 26")
        self.assertEqual(v.kpi_valor["promedio"].text(), "65.0 %")

    def test_el_rango_se_conserva_al_cambiar_de_mes_o_de_tema(self):
        w = self.abrir()
        self.elegir(self.vista(w).combo_desde, (2026, 10))
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 10)))
        self.assertEqual(self.vista(w).desde, (2026, 10))
        w.update_theme(True)
        v = self.vista(w)
        self.assertEqual(v.desde, (2026, 10))
        self.assertEqual(v.paleta, modulo.paleta(True))
        self.assertEqual(v.tabla.itemDelegate().paleta, modulo.paleta(True))

    def test_solo_muestra_su_infoplaza(self):
        w = self.abrir(registros=R613)
        v = self.vista(w)
        textos = " ".join(cumpl.textos(v) + [v.tabla.item(r, c).text() for r in range(v.tabla.rowCount())
                                              for c in range(v.tabla.columnCount())])
        for ajeno in ("Boquete", "Alanje", "Tonosí", "Soná Norte", "Sin Informe", "Antigua Cerrada", "Chiriquí", "Veraguas"):
            self.assertNotIn(ajeno, textos)
        self.assertIn("El Carate", v.lbl_tabla_titulo.text())
        self.assertEqual(v.tabla.rowCount(), 4)

    def test_titulo_con_el_nombre_de_su_infoplaza_y_el_rango(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_tabla_titulo.text(), "Acumulado mes a mes — El Carate")
        self.assertEqual(v.lbl_rango_resumen.text(), "Septiembre 2026 a Diciembre 2026")

    def test_sin_nombre_aun_usa_el_numero(self):
        w = self.crear(guerrero=False)
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(R613, "")
        w.seleccionar_pestana("acu")                                                   # el catálogo no llegó
        self.assertEqual(self.vista(w).lbl_tabla_titulo.text(), "Acumulado mes a mes — N.º 613")

    def test_clic_en_una_fila_no_abre_nada(self):
        w = self.abrir(mostrar=True)
        v = self.vista(w)
        antes = w.infoplaza_seleccionada()
        v.tabla.cellClicked.emit(0, 0)
        self.assertEqual(w.pestana_actual(), "acu")
        self.assertEqual(w.infoplaza_seleccionada(), antes)
        self.assertIs(self.vista(w), v)                                      # ni siquiera se vuelve a pintar

    def test_sin_infoplaza_identificada_es_estado_vacio(self):
        w = self.crear(guerrero=False, usuario=None)
        w.refrescar()
        w.seleccionar_pestana("acu")
        self.assertEqual(w.estado_pestana("acu"), ("vacio", modulo.TEXTO_SIN_INFOPLAZA))

    def test_registros_vacios_dan_cero_por_ciento(self):
        v = self.vista(self.abrir(registros={"capacitaciones": [], "virtuales": [], "actividades": []}))
        self.assertEqual(v.kpi_valor["promedio"].text(), "0.0 %")
        self.assertEqual(v.kpi_valor["con_registros"].text(), "0 de 4")
        self.assertEqual(v.tabla.rowCount(), 4)

    def test_tema_oscuro_y_claro(self):
        for oscuro in (False, True):
            v = self.vista(self.abrir(oscuro=oscuro))
            self.assertEqual(v.paleta, modulo.paleta(oscuro))

    def test_sin_widgets_por_fila(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.tabla.viewport().findChildren(QWidget), [])


# ---------------------------------------------------------------------------
# Lo que no debe cambiar
# ---------------------------------------------------------------------------
class PreserveTest(AcuBase):
    def test_la_vista_nacional_sigue_igual(self):
        w = self.abrir()
        w.seleccionar_pestana("nac")
        self.assertIsInstance(w.pagina("nac").cuerpo(), modulo.VistaNacional)

    def test_reglas_ya_es_su_vista_y_no_un_marcador(self):               # «Histórico» lo llena T9, «Reglas y datos» T10
        w = self.abrir()
        w.seleccionar_pestana("reglas")
        self.assertIsInstance(w.pagina("reglas").cuerpo(), modulo.VistaReglas)
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("reglas"))))

    def test_pestanas_por_rol_y_fuentes_no_cambian(self):
        w = self.abrir()
        self.assertEqual(self.nombres(w), base.GUERRERO)
        self.assertEqual(w._fuentes_de("acu"), [("nacional",)])
        self.assertEqual(len(self.nacional.instancias), 1)                   # el acumulado reutiliza la carga nacional

    def test_cambiar_de_rol_reconstruye_las_dos_variantes(self):
        w = self.abrir()
        self.assertIsInstance(self.vista(w), modulo.VistaAcumulado)
        w.actualizar_modo_facilitador(False)
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(R613, "")
        w.seleccionar_pestana("acu")
        self.assertIsInstance(self.vista(w), modulo.VistaAcumuladoPropio)

    def test_el_modulo_sigue_sin_escribir_en_la_nube(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for prohibido in ("upsert", "POST", "PATCH", "DELETE", "requests", "urlopen"):
            self.assertNotIn(prohibido, fuente)


if __name__ == "__main__":
    unittest.main()
