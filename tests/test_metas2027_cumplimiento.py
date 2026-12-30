"""Metas 2027 Etapa 2 (T6, S7/S8/S9): «Mi cumplimiento» y «Detalle por Infoplaza».

Qt offscreen, sin red ni base real: los hilos de carga son dobles de `test_metas2027_module` y «hoy» está
fijado en 10-dic-2026 (meses evaluados: sep, oct, nov, dic). Cada cifra que muestra la vista se compara con lo
que devuelve la API de T1 (`metas2027_evaluacion`) sobre los mismos registros.
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import date
from unittest.mock import MagicMock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QLabel  # noqa: E402

import metas2027_evaluacion as E  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import metas2027_reglas as R  # noqa: E402
import test_metas2027_module as base  # noqa: E402

TEC = R.CATEGORIAS_CAPACITACION[0]
OTRA = R.CATEGORIAS_CAPACITACION[-1]
ACT_CAT = R.CATEGORIAS_ACTIVIDAD[0]
HOY = base.HOY
COLORES = {"verde": "#10b981", "ambar": "#f59e0b", "rojo": "#ef4444"}


def cap(mes, tema="Taller", horas=3, imparte="Dinamizador", categoria=TEC, anio=2026, **extra):
    """Tecnología, 3 h, Dinamizador = 3 + 3 + 4 = 10 pts."""
    return {"anio": anio, "mes": mes, "categoria": categoria, "tema": tema, "horas": horas, "imparte": imparte, **extra}


def cap5(mes, tema="Charla", anio=2026):
    """Otras, 1 h, Institución aliada = 2 + 1 + 2 = 5 pts."""
    return cap(mes, tema, horas=1, imparte="Institución aliada", categoria=OTRA, anio=anio)


def cv(mes, curso="Curso", horas=60, participante="Dinamizador", categoria=TEC, anio=2026):
    """Tecnología, más de 50 h, Dinamizador = 2 + 3 + 2 = 7 pts."""
    return {"anio": anio, "mes": mes, "categoria": categoria, "curso": curso, "plataforma": "PruébaT",
            "horas": horas, "participante": participante}


def act(mes, actividad="Feria", horas=3, responsable="Dinamizador", anio=2026):
    """3 h, Dinamizador = 2 + 3 + 3 = 8 pts."""
    return {"anio": anio, "mes": mes, "categoria": ACT_CAT, "actividad": actividad, "horas": horas,
            "responsable": responsable}


def regs(caps=(), cvs=(), acts=()):
    return {"capacitaciones": list(caps), "virtuales": list(cvs), "actividades": list(acts)}


# sep 65.0 (máximo, verde) · oct sin registros · nov 35.0 + 2.6 + 12.0 = 49.6 (ámbar) · dic 17.5 + 2.6 + 15.0 = 35.1 (rojo)
REGISTROS = regs(
    caps=[cap("Septiembre")] * 3 + [cap("Noviembre", "Taller de Excel"), cap("Noviembre", "Taller de Word"),
          cap("Noviembre", "Taller de PowerPoint"), cap5("Diciembre", "Charla corta"),
          cap("Diciembre", "Programación básica")],
    cvs=[cv("Septiembre")] * 6 + [cv("Noviembre", "Curso de IA"), cv("Diciembre", "Curso de Python")],
    acts=[act("Septiembre")] * 2 + [act("Noviembre", "Charla"), act("Diciembre", "Feria del libro"), act("Diciembre", "Jornada de limpieza")])
OTRA_INFOPLAZA = regs(caps=[cap("Diciembre", "Taller de Boquete")] * 2, acts=[act("Diciembre")])


def evaluacion_con_total(decimas, anio=2026, mes=12):
    """EvaluacionMes con un total dado (para fijar los límites de las bandas)."""
    comp = tuple(E._compromiso_mes(clave, [], anio, mes) for clave in E.CLAVES_COMPROMISO)
    return E.EvaluacionMes(anio, mes, comp, E.PENDIENTES, decimas, False, 0, True)


def textos(widget):
    return [lbl.text() for lbl in widget.findChildren(QLabel)]


def texto_de(celda):
    return " ".join(lbl.text() for lbl in celda.findChildren(QLabel)) if not isinstance(celda, QLabel) else celda.text()


class VistaBase(base.Metas2027ShellBase):
    def abrir(self, registros=REGISTROS, guerrero=False, oscuro=False, **extra):
        w = self.crear(guerrero=guerrero, oscuro=oscuro, **extra)
        w.refrescar()
        if guerrero:
            w.seleccionar_pestana("ip")
            self.con_catalogo(w)
            self.assertTrue(self.infoplaza.instancias, "no se pidieron los datos de la Infoplaza")
        self.infoplaza.instancias[-1].entregar(registros, "")
        return w

    @staticmethod
    def vista(w, clave="mes"):
        return w.pagina(clave).cuerpo()

    def evaluacion(self, mes, registros=REGISTROS):
        return E.evaluar_mes(registros, 2026, mes, HOY)


class NumerosTest(VistaBase):
    def test_total_del_mes_a_un_decimal_con_el_nombre_del_mes(self):
        w = self.abrir()
        v = self.vista(w)
        e = self.evaluacion(12)
        self.assertEqual(e.total, 35.1)
        self.assertEqual(v.lbl_total.text(), "35.1 %")
        self.assertEqual(v.lbl_total.text(), f"{e.total:.1f} %")
        self.assertEqual(v.lbl_mes.text(), "Diciembre 2026")

    def test_ejemplo_de_la_propuesta_15_de_30_son_17_5(self):
        w = self.abrir(regs(caps=[cap("Diciembre"), cap5("Diciembre")]))
        t = self.vista(w).tarjetas["capacitaciones"]
        self.assertEqual(t.lbl_puntos.text(), "15 / 30 pts")
        self.assertEqual(t.lbl_pct.text(), "17.5 % de 35 %")
        self.assertEqual(t.lbl_estado.text(), "Faltan 15 pts")
        self.assertEqual(self.vista(w).lbl_total.text(), "17.5 %")
        self.assertEqual(t.barra.fraccion, 0.5)

    def test_cada_tarjeta_coincide_con_la_api_de_t1(self):
        w = self.abrir()
        v = self.vista(w)
        e = self.evaluacion(12)
        for c in e.compromisos:
            t = v.tarjetas[c.clave]
            self.assertEqual(t.lbl_nombre.text(), c.nombre)
            self.assertEqual(t.lbl_puntos.text(), f"{c.puntos} / {c.meta} pts")
            self.assertEqual(t.lbl_pct.text(), f"{c.pct:.1f} % de {c.valor} %")
            self.assertEqual(t.lbl_estado.text(), c.texto_estado)
            self.assertEqual(t.barra.fraccion, c.progreso)

    def test_puntos_sobre_la_meta_se_muestran_y_el_porcentaje_queda_en_su_valor(self):
        v = self.vista(self.abrir())
        t = v.tarjetas["actividades"]
        self.assertEqual(t.lbl_puntos.text(), "16 / 10 pts")
        self.assertEqual(t.lbl_pct.text(), "15.0 % de 15 %")
        self.assertEqual(t.lbl_estado.text(), "Meta superada (+6 pts)")
        self.assertEqual(t.barra.fraccion, 1.0)

    def test_meta_cumplida_exacta(self):
        w = self.abrir(regs(caps=[cap("Diciembre")] * 3))
        t = self.vista(w).tarjetas["capacitaciones"]
        self.assertEqual((t.lbl_puntos.text(), t.lbl_estado.text()), ("30 / 30 pts", "Meta cumplida"))
        self.assertEqual(t.lbl_pct.text(), "35.0 % de 35 %")

    def test_resumen_2x2_con_puntos_y_meses_al_maximo(self):
        v = self.vista(self.abrir())
        e = self.evaluacion(12)
        pares = [(t.text(), val.text()) for t, val in v.celdas_resumen]
        acum = E.acumulado(E.tira_mensual(REGISTROS, HOY))
        self.assertEqual(acum.meses_maximo, 1)
        self.assertEqual(pares, [
            ("Capacitaciones presenciales", f"{e.compromiso('capacitaciones').pct:.1f} / 35 %"),
            ("Cursos virtuales", f"{e.compromiso('virtuales').pct:.1f} / 15 %"),
            ("Actividades", f"{e.compromiso('actividades').pct:.1f} / 15 %"),
            ("Al máximo posible (65 %)", "1 de 4 meses")])

    def test_resumen_con_un_solo_mes_usa_singular(self):
        self.hoy = date(2026, 9, 15)
        v = self.vista(self.abrir())
        self.assertEqual(v.celdas_resumen[3][1].text(), "1 de 1 mes")

    def test_cambiar_el_mes_vuelve_a_pintar_con_la_api_de_t1(self):
        w = self.abrir()
        antes = self.vista(w)
        self.assertEqual(antes.lbl_total.text(), "35.1 %")
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 11)))
        v = self.vista(w)
        self.assertIsNot(v, antes)
        self.assertEqual(w.mes_seleccionado(), (2026, 11))
        self.assertEqual(v.lbl_total.text(), f"{self.evaluacion(11).total:.1f} %")
        self.assertEqual(v.lbl_total.text(), "49.6 %")
        self.assertEqual(v.lbl_mes.text(), "Noviembre 2026")
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 9)))
        self.assertEqual(self.vista(w).lbl_total.text(), "65.0 %")


class BandasYMarcaTest(VistaBase):
    def total_con(self, decimas, oscuro=False):
        w = self.abrir(oscuro=oscuro)
        original = E.evaluar_mes
        with patch.object(E, "evaluar_mes", lambda r, a, m, h: evaluacion_con_total(decimas, a, m)
                          if (a, m) == (2026, 12) else original(r, a, m, h)):
            w._render_actual()
        return self.vista(w)

    def test_bandas_en_los_limites_del_65_alcanzable(self):
        for decimas, banda in ((650, "verde"), (585, "verde"), (584, "ambar"), (390, "ambar"), (389, "rojo"), (0, "rojo")):
            v = self.total_con(decimas)
            self.assertEqual(v.lbl_total.property("banda"), banda, decimas)
            self.assertEqual(v.barra.banda, banda, decimas)
            self.assertIn(COLORES[banda], v.lbl_total.styleSheet(), decimas)
            self.assertEqual(v.barra.color.lower(), COLORES[banda], decimas)
            self.assertEqual(E.banda_decimas(decimas), banda)

    def test_la_barra_va_de_0_a_110_con_la_marca_en_el_65(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.barra.escala, 110)
        self.assertEqual(v.barra.marca, 65 / 110)
        self.assertAlmostEqual(v.barra.fraccion, 35.1 / 110)
        self.assertEqual(v.barra.toolTip(), "Total 35.1 % · máximo posible 65 % · escala de 0 a 110 %")
        self.assertEqual([l.text() for l in v.lbl_escala], ["0 %", "máximo posible 65 %", "110"])

    def test_el_maximo_llena_hasta_la_marca(self):
        w = self.abrir()
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 9)))
        v = self.vista(w)
        self.assertEqual(v.barra.fraccion, v.barra.marca)
        self.assertEqual(v.lbl_total.property("banda"), "verde")

    def test_las_bandas_son_las_mismas_en_ambos_temas(self):
        w = self.abrir(oscuro=False)
        claro = self.vista(w).lbl_total.styleSheet()
        w.update_theme(True)
        v = self.vista(w)
        self.assertEqual(v.lbl_total.property("banda"), "rojo")
        self.assertIn(COLORES["rojo"], v.lbl_total.styleSheet())
        self.assertEqual(claro, v.lbl_total.styleSheet())
        self.assertTrue(v.oscuro)


class PendientesTest(VistaBase):
    def test_tres_pendientes_solo_con_nombre_y_la_etiqueta(self):
        v = self.vista(self.abrir())
        self.assertEqual(list(v.tarjetas), ["capacitaciones", "virtuales", "actividades", "formacion", "redes", "desafio"])
        for p in E.PENDIENTES:
            t = v.tarjetas[p.clave]
            self.assertEqual(t.lbl_nombre.text(), p.nombre)
            self.assertEqual(t.lbl_pendiente.text(), "Pendiente de definir")
            self.assertEqual(t.lbl_pendiente.text(), E.TEXTO_PENDIENTE)
            self.assertIsNone(t.lbl_puntos)
            self.assertIsNone(t.lbl_pct)
            self.assertIsNone(t.barra)

    def test_los_pendientes_no_estan_en_el_resumen_ni_suman(self):
        v = self.vista(self.abrir())
        resumen = " ".join(t.text() + " " + val.text() for t, val in v.celdas_resumen)
        for p in E.PENDIENTES:
            self.assertNotIn(p.nombre, resumen)
        self.assertEqual(v.lbl_total.text(), f"{sum(self.evaluacion(12).compromiso(k).pct for k in E.CLAVES_COMPROMISO):.1f} %")

    def test_elegir_un_pendiente_muestra_solo_la_etiqueta_en_el_detalle(self):
        w = self.abrir()
        QTest.mouseClick(self.vista(w).tarjetas["redes"], Qt.LeftButton)
        v = self.vista(w)
        self.assertEqual(v.lbl_detalle_titulo.text(), "Detalle: Redes sociales")
        self.assertEqual(v.filas_detalle, [])
        self.assertEqual(v.lbl_pendiente_detalle.text(), "Pendiente de definir")
        self.assertIsNone(v.lbl_sin_mes)


class DetalleTest(VistaBase):
    def test_por_defecto_capacitaciones_ordenadas_por_puntos_de_mayor_a_menor(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_detalle_titulo.text(), "Detalle: Capacitaciones presenciales")
        d = E.detalle_compromiso(REGISTROS["capacitaciones"], "capacitaciones", 2026, 12)
        self.assertEqual([f.puntos for f in d.filas], [10, 5])
        filas = [[texto_de(c) for c in fila] for fila in v.filas_detalle]
        self.assertEqual(len(filas), 2)
        self.assertEqual([f[0] for f in filas], ["Programación básica", "Charla corta"])
        self.assertEqual(filas[0], ["Programación básica", f"{TEC} 3", "3 h 3", "Dinamizador 4", "10"])
        self.assertEqual(filas[1], ["Charla corta", f"{OTRA} 2", "1 h 1", "Institución aliada 2", "5"])

    def test_orden_por_puntos_aunque_se_hayan_cargado_al_reves(self):
        w = self.abrir(regs(caps=[cap5("Diciembre", "Chica"), cap("Diciembre", "Grande"), cap5("Diciembre", "Chica 2")]))
        filas = [texto_de(f[0]) for f in self.vista(w).filas_detalle]
        self.assertEqual(filas, ["Grande", "Chica", "Chica 2"])

    def test_encabezados_segun_el_compromiso(self):
        w = self.abrir()
        esperados = {"capacitaciones": ["Tema", "Categoría", "Duración", "Imparte", "Puntos"],
                     "virtuales": ["Curso / certificado", "Categoría", "Duración", "Participante", "Puntos"],
                     "actividades": ["Tema", "Categoría", "Duración", "Responsable", "Puntos"]}
        for clave, encabezados in esperados.items():
            QTest.mouseClick(self.vista(w).tarjetas[clave], Qt.LeftButton)
            self.assertEqual([lbl.text() for lbl in self.vista(w).encabezados_detalle], encabezados, clave)
            self.assertEqual(self.vista(w).lbl_detalle_titulo.text(), f"Detalle: {R.COMPROMISOS[clave].nombre}")

    def test_fila_total_acumulado_del_mes(self):
        w = self.abrir()
        v = self.vista(w)
        self.assertEqual(v.lbl_total_detalle.text(), "Total acumulado del mes")
        self.assertEqual(v.lbl_total_puntos.text(), "15 / 30")
        QTest.mouseClick(self.vista(w).tarjetas["actividades"], Qt.LeftButton)
        v = self.vista(w)
        self.assertEqual(v.lbl_total_puntos.text(), "16 / 10")
        self.assertEqual([texto_de(f[0]) for f in v.filas_detalle], ["Feria del libro", "Jornada de limpieza"])
        self.assertEqual(texto_de(v.filas_detalle[0][4]), "8")

    def test_sin_registros_en_el_mes(self):
        w = self.abrir(regs(caps=[cap("Diciembre")]))
        QTest.mouseClick(self.vista(w).tarjetas["virtuales"], Qt.LeftButton)
        v = self.vista(w)
        self.assertEqual(v.filas_detalle, [])
        self.assertEqual(v.lbl_vacio_detalle.text(), "Sin registros este mes.")
        self.assertIn("Estos registros salen de lo que el Dinamizador llena en el Informe Cuatrimestral.", textos(v))
        self.assertEqual(v.btn_informe.text(), "Ir al informe →")

    def test_registros_sin_mes_avisan_en_singular_y_plural(self):
        sin_mes = {"anio": 2026, "mes": "", "categoria": TEC, "tema": "Sin mes", "horas": 3, "imparte": "Dinamizador"}
        w = self.abrir(regs(caps=[cap("Diciembre"), sin_mes]))
        v = self.vista(w)
        self.assertEqual(v.lbl_sin_mes.text(), "1 registro sin mes: no suma")
        self.assertEqual(v.lbl_sin_mes.text(), E.aviso_sin_mes(1))
        self.assertEqual(v.lbl_total_puntos.text(), "10 / 30")          # no suma
        w = self.abrir(regs(caps=[cap("Diciembre"), sin_mes, dict(sin_mes), dict(sin_mes)]))
        self.assertEqual(self.vista(w).lbl_sin_mes.text(), "3 registros sin mes: no suman")

    def test_sin_registros_sin_mes_no_hay_aviso(self):
        self.assertIsNone(self.vista(self.abrir()).lbl_sin_mes)

    def test_el_aviso_sin_mes_acompana_al_detalle_vacio(self):
        sin_mes = {"anio": 2026, "mes": None, "categoria": TEC, "tema": "x", "horas": 3, "imparte": "Dinamizador"}
        w = self.abrir(regs(caps=[sin_mes]))
        v = self.vista(w)
        self.assertEqual(v.lbl_sin_mes.text(), "1 registro sin mes: no suma")

    def test_el_compromiso_elegido_se_conserva_al_cambiar_de_mes(self):
        w = self.abrir()
        QTest.mouseClick(self.vista(w).tarjetas["virtuales"], Qt.LeftButton)
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 11)))
        v = self.vista(w)
        self.assertEqual(v.lbl_detalle_titulo.text(), "Detalle: Cursos virtuales")
        self.assertEqual([texto_de(f[0]) for f in v.filas_detalle], ["Curso de IA"])
        self.assertTrue(v.tarjetas["virtuales"].seleccionada)
        self.assertFalse(v.tarjetas["capacitaciones"].seleccionada)

    def test_ir_al_informe_abre_la_pestana_correspondiente(self):
        informe = SimpleNamespace(tabs=MagicMock(), tab_capacitaciones="CAP", tab_cursos_virtuales="CV",
                                  tab_actividades="ACT")
        boton = MagicMock()
        sidebar = SimpleNamespace(btn_informe_cuatrimestral=boton)
        w = self.abrir(tab_informe_cuatrimestral=informe, sidebar=sidebar)
        for clave, destino in (("capacitaciones", "CAP"), ("virtuales", "CV"), ("actividades", "ACT")):
            QTest.mouseClick(self.vista(w).tarjetas[clave], Qt.LeftButton)
            informe.tabs.reset_mock()
            boton.reset_mock()
            self.vista(w).btn_informe.click()
            boton.click.assert_called_once_with()
            informe.tabs.setCurrentWidget.assert_called_once_with(destino)

    def test_ir_al_informe_sin_ventana_principal_no_falla(self):
        w = self.abrir()
        self.vista(w).btn_informe.click()


class EstadoVacioTest(VistaBase):
    def test_mes_sin_registros_muestra_el_texto_y_la_tira(self):
        w = self.abrir()
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 10)))
        v = self.vista(w)
        self.assertTrue(self.evaluacion(10).sin_registros)
        self.assertEqual(v.lbl_vacio.text(), "Octubre 2026 aún no tiene registros. Cada mes comienza desde cero puntos.")
        self.assertEqual(v.tarjetas, {})
        self.assertEqual(len(v.columnas_mes), 4)
        self.assertEqual(v.lbl_promedio.text(), "Promedio acumulado Sep 26 – Dic 26: 37.4 %")

    def test_con_registros_no_hay_texto_de_vacio(self):
        self.assertIsNone(self.vista(self.abrir()).lbl_vacio)

    def test_sin_ningun_registro_no_hay_chip_de_promedio(self):
        w = self.abrir(regs())
        v = self.vista(w)
        self.assertIsNone(v.lbl_promedio)
        self.assertEqual([c.lbl_valor.text() for c in v.columnas_mes], ["—"] * 4)
        self.assertEqual(v.lbl_vacio.text(), "Diciembre 2026 aún no tiene registros. Cada mes comienza desde cero puntos.")

    def test_registros_sin_mes_avisan_tambien_en_un_mes_vacio(self):
        sin_mes = {"anio": 2026, "mes": "", "categoria": TEC, "tema": "x", "horas": 3, "imparte": "Dinamizador"}
        v = self.vista(self.abrir(regs(caps=[sin_mes, dict(sin_mes)])))
        self.assertEqual(v.lbl_sin_mes.text(), "2 registros sin mes: no suman")


class TiraTest(VistaBase):
    def test_un_mes_por_columna_de_septiembre_al_mes_actual(self):
        v = self.vista(self.abrir())
        tira = E.tira_mensual(REGISTROS, HOY)
        self.assertEqual([c.lbl_etiqueta.text() for c in v.columnas_mes], ["Sep 26", "Oct 26", "Nov 26", "Dic 26"])
        self.assertEqual([c.clave for c in v.columnas_mes], [(2026, 9), (2026, 10), (2026, 11), (2026, 12)])
        self.assertEqual([c.lbl_valor.text() for c in v.columnas_mes],
                         [f"{e.total:.1f}%" if not e.sin_registros else "—" for e in tira])
        self.assertEqual([c.lbl_valor.text() for c in v.columnas_mes], ["65.0%", "—", "49.6%", "35.1%"])

    def test_altura_total_sobre_110_y_colores_por_banda(self):
        v = self.vista(self.abrir())
        sep, oct_, nov, dic = v.columnas_mes
        self.assertAlmostEqual(sep.fraccion, 65 / 110)
        self.assertAlmostEqual(dic.fraccion, 35.1 / 110)
        self.assertAlmostEqual(nov.fraccion, 49.6 / 110)
        self.assertEqual(oct_.fraccion, 0.03)
        self.assertEqual((sep.banda, nov.banda, dic.banda), ("verde", "ambar", "rojo"))
        self.assertEqual(sep.color.lower(), COLORES["verde"])
        self.assertEqual(nov.color.lower(), COLORES["ambar"])
        self.assertEqual(dic.color.lower(), COLORES["rojo"])
        self.assertIsNone(oct_.banda)
        self.assertNotIn(oct_.color.lower(), COLORES.values())

    def test_chip_de_promedio_acumulado_sep_a_mes_actual(self):
        v = self.vista(self.abrir())
        acum = E.acumulado(E.tira_mensual(REGISTROS, HOY))
        self.assertEqual(v.lbl_promedio.text(), f"Promedio acumulado Sep 26 – Dic 26: {acum.promedio:.1f} %")
        self.assertEqual(v.lbl_promedio.text(), "Promedio acumulado Sep 26 – Dic 26: 37.4 %")

    def test_el_promedio_no_depende_del_mes_elegido(self):
        w = self.abrir()
        chip = self.vista(w).lbl_promedio.text()
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 9)))
        self.assertEqual(self.vista(w).lbl_promedio.text(), chip)

    def test_titulo_con_el_nombre_de_la_infoplaza(self):
        w = self.abrir()
        self.con_catalogo(w)
        v = self.vista(w)
        self.assertEqual(v.lbl_tira_titulo.text(), "Cumplimiento mes a mes — El Carate")
        self.assertIn("(cada mes se evalúa de forma independiente sobre 100 %)", textos(v))

    def test_el_mes_elegido_esta_resaltado(self):
        w = self.abrir()
        self.assertEqual([c.seleccionada for c in self.vista(w).columnas_mes], [False, False, False, True])
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 11)))
        self.assertEqual([c.seleccionada for c in self.vista(w).columnas_mes], [False, False, True, False])

    def test_clic_en_un_mes_lo_elige_y_vuelve_a_pintar(self):
        w = self.abrir()
        QTest.mouseClick(self.vista(w).columnas_mes[0], Qt.LeftButton)
        self.assertEqual(w.mes_seleccionado(), (2026, 9))
        self.assertEqual(w.combo_mes.currentIndex(), 0)
        v = self.vista(w)
        self.assertEqual(v.lbl_total.text(), "65.0 %")
        self.assertTrue(v.columnas_mes[0].seleccionada)


class DetalleGuerreroTest(VistaBase):
    def test_mismo_contenido_para_la_infoplaza_elegida(self):
        w = self.abrir(guerrero=True)
        v = self.vista(w, "ip")
        self.assertIsNot(v, None)
        self.assertEqual(v.lbl_total.text(), "35.1 %")
        self.assertEqual(sorted(v.tarjetas), sorted(["capacitaciones", "virtuales", "actividades", "formacion", "redes", "desafio"]))
        self.assertEqual(v.lbl_tira_titulo.text(), "Cumplimiento mes a mes — El Carate")

    def test_cambiar_de_infoplaza_vuelve_a_pintar_con_sus_datos(self):
        w = self.abrir(guerrero=True)
        antes = self.vista(w, "ip")
        n = len(self.infoplaza.instancias)
        w.combo_infoplaza.setCurrentIndex(w.combo_infoplaza.findData(273))
        self.assertEqual(w.infoplaza_seleccionada(), 273)
        self.assertEqual(len(self.infoplaza.instancias), n + 1)
        self.assertEqual(w.estado_pestana("ip")[0], "cargando")
        self.infoplaza.instancias[-1].entregar(OTRA_INFOPLAZA, "")
        v = self.vista(w, "ip")
        self.assertIsNot(v, antes)
        e = E.evaluar_mes(OTRA_INFOPLAZA, 2026, 12, HOY)
        self.assertEqual(v.lbl_total.text(), f"{e.total:.1f} %")
        self.assertEqual(v.lbl_tira_titulo.text(), "Cumplimiento mes a mes — Boquete")
        self.assertEqual(v.tarjetas["capacitaciones"].lbl_puntos.text(), "20 / 30 pts")
        self.assertEqual([texto_de(f[0]) for f in v.filas_detalle], ["Taller de Boquete", "Taller de Boquete"])

    def test_el_mes_se_cambia_tambien_en_el_detalle_por_infoplaza(self):
        w = self.abrir(guerrero=True)
        w.combo_mes.setCurrentIndex(w._meses.index((2026, 9)))
        self.assertEqual(self.vista(w, "ip").lbl_total.text(), "65.0 %")

    def test_guerrero_no_ve_el_boton_al_informe_de_otra_infoplaza(self):
        w = self.abrir(guerrero=True)
        w.combo_infoplaza.setCurrentIndex(w.combo_infoplaza.findData(273))
        self.infoplaza.instancias[-1].entregar(OTRA_INFOPLAZA, "")
        self.assertIsNone(self.vista(w, "ip").btn_informe)

    def test_guerrero_ve_el_boton_si_mira_la_infoplaza_cargada(self):
        w = self.abrir(guerrero=True)
        self.assertEqual(w.infoplaza_seleccionada(), 613)
        self.assertEqual(self.vista(w, "ip").btn_informe.text(), "Ir al informe →")


class TemaYSoloLecturaTest(VistaBase):
    def test_cambiar_de_tema_repinta_la_vista_con_los_colores_del_tema(self):
        w = self.abrir(oscuro=False)
        claro = self.vista(w)
        self.assertFalse(claro.oscuro)
        self.assertEqual(claro.paleta, modulo.paleta(False))
        w.update_theme(True)
        oscuro = self.vista(w)
        self.assertIsNot(oscuro, claro)
        self.assertTrue(oscuro.oscuro)
        self.assertEqual(oscuro.paleta, modulo.paleta(True))
        self.assertNotEqual(w.styleSheet(), "")
        self.assertIn(modulo.paleta(True)["fondo_tarjeta"], w.styleSheet())
        self.assertEqual(oscuro.lbl_total.text(), claro.lbl_total.text())
        w.update_theme(False)
        self.assertFalse(self.vista(w).oscuro)
        self.assertEqual(self.vista(w).paleta, modulo.paleta(False))

    def test_la_vista_no_usa_nada_de_escritura(self):
        fuente = (RAIZ / "metas2027_module.py").read_text(encoding="utf-8")
        for prohibido in ("upsert", "requests", "urlopen", "post(", "patch(", "delete("):
            self.assertNotIn(prohibido, fuente)

    def test_un_dinamizador_sin_infoplaza_sigue_con_estado_vacio(self):
        w = self.crear(usuario=None)
        w.refrescar()
        self.assertEqual(w.estado_pestana("mes"), ("vacio", modulo.TEXTO_SIN_INFOPLAZA))

    def test_datos_parciales_no_rompen_la_vista(self):
        w = self.abrir({"capacitaciones": [{"mes": "Diciembre", "anio": 2026}]})
        v = self.vista(w)
        self.assertEqual(v.lbl_total.text(), f"{self.evaluacion(12, {'capacitaciones': [{'mes': 'Diciembre', 'anio': 2026}]}).total:.1f} %")
        self.assertEqual(len(v.filas_detalle), 1)


class PreservaTest(VistaBase):
    """PRESERVE: lo que T5 ya garantizaba de la pestaña sigue igual con la vista real."""

    def test_los_estados_de_carga_y_error_siguen_antes_de_la_vista(self):
        w = self.crear()
        w.refrescar()
        self.assertEqual(w.estado_pestana("mes")[0], "cargando")
        self.infoplaza.instancias[-1].entregar(None, "HTTP 503")
        self.assertEqual(w.estado_pestana("mes")[0], "error")
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(REGISTROS, "")
        self.assertEqual(w.estado_pestana("mes")[0], "contenido")

    def test_las_otras_pestanas_ya_no_son_marcadores(self):
        w = self.abrir()
        for clave in ("reglas",):                                        # «Histórico» lo llena T9, «Reglas y datos» T10
            w.seleccionar_pestana(clave)
            self.assertFalse(any("en construcción" in t.lower() for t in textos(w.pagina(clave))), clave)


if __name__ == "__main__":
    unittest.main()
