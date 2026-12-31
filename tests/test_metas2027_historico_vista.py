"""Metas 2027 Etapa 2 (T9, S12): vista de solo lectura «Histórico 2025–2026» para el Dinamizador y el Modo Guerrero.

Qt offscreen, sin red ni Supabase: el hilo de carga del histórico es un doble de `test_metas2027_module` (solo
registra que se pidió; cada prueba decide cuándo «llegan» las filas) y «hoy» está fijado en 10-dic-2026. Las
filas de prueba tienen la forma de la tabla `metas_historico_2025_2026` (T3) y las Infoplazas son inventadas.
(El lector `cargar_historico` y la exportación los prueba `test_metas2027_historico.py`; aquí se prueba la vista.)

Datos propios: 613 «El Carate» (Los Santos): 86.2 de 100 (ámbar), puesto 8 de 27, reportes Nov-Ago salvo Ene y Jul.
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

from PyQt5.QtCore import QObject, QPoint, Qt  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402
from PyQt5.QtWidgets import QLabel, QWidget  # noqa: E402

import metas2027_datos as D  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_module as base  # noqa: E402

VERDE, AMBAR, ROJO = modulo.COLORES_BANDA["verde"], modulo.COLORES_BANDA["ambar"], modulo.COLORES_BANDA["rojo"]
NOTA_CIERRE = ("🔒 Período 2025–2026 cerrado (nov 2025 – ago 2026). Solo lectura. Se conserva tal como cerró: mismas "
               "metas, mismos pesos y el resultado final. Queda guardado como una tabla estática en Supabase, para que "
               "siga disponible aunque la hoja de Google original deje de funcionar.")
NOTA_PUESTO = ("El puesto regional lo calcula la app a partir del avance final (los empates se ordenan por N.º); "
               "no es un ranking oficial.")
TEXTO_ELEGIR = "Seleccione una Infoplaza en el cuadro inferior."
NOMBRES_METAS = ["Plataformas Virtuales - Usuarios", "Plataformas Virtuales - Dinamizador",
                 "Capacitaciones Internas Virtuales", "Capacitaciones Usuarios", "Otras Actividades Usuarios",
                 "Redes Sociales - Publicaciones", "Redes Sociales - Compartir", "Mesas de Transformación",
                 "Día de las Buenas Acciones", "Día del Internet"]
PESOS = ["10 %", "10 %", "15 %", "15 %", "10 %", "7.5 %", "7.5 %", "15 %", "5 %", "5 %"]
MESES = ["Nov 25", "Dic 25", "Ene 26", "Feb 26", "Mar 26", "Abr 26", "May 26", "Jun 26", "Jul 26", "Ago 26"]
ENCABEZADOS = ["#", "ID", "Infoplaza", "Regional", "Provincia", "Progreso (%)", "Estado", "Meses Subidos", "Metas al 100%"]   # los del «Cuadro de Metas» (pedido 2026-12-30)
REGIONALES = ["Chiriquí", "Los Santos", "Panamá", "Veraguas"]


def fila(numero, nombre, regional, logrado=None, valores=None, reportes=(), puesto=1, total=1, avance=None):
    """Una fila de `metas_historico_2025_2026`; sin `avance` es la suma de los logrados a un decimal (como el cierre)."""
    f = {"infoplaza_numero": numero, "nombre_infoplaza": nombre, "regional": regional, "provincia_comarca": regional}
    for m in D.HISTORICO_METAS:
        f[f"{m.clave}_valor"] = (valores or {}).get(m.clave, 0)
        f[f"{m.clave}_logrado"] = (logrado or {}).get(m.clave, 0)
    for sufijo, _ in D.HISTORICO_MESES:
        f[f"reporte_{sufijo}"] = sufijo in reportes
    f["avance_final"] = avance if avance is not None else round(sum((logrado or {}).values()), 1)
    f["puesto_regional"], f["total_regional"] = puesto, total
    return f


LOGRADO_613 = {"pv_usuario": 9.2, "pv_dinamizador": 10, "virtuales": 13.5, "otras_capacit": 12, "otras_actividades": 8,
               "rs_publicar": 7.5, "rs_compartir": 6, "mesas": 10, "buenas_acciones": 5, "dia_internet": 5}
VALOR_613 = {"pv_usuario": 92, "pv_dinamizador": 20, "virtuales": 45, "otras_capacit": 16, "otras_actividades": 16,
             "rs_publicar": 150, "rs_compartir": 120, "mesas": 2, "buenas_acciones": 1, "dia_internet": 1}
REPORTES_613 = ("2025_11", "2025_12", "2026_02", "2026_03", "2026_04", "2026_05", "2026_06", "2026_08")


def propia(**extra):
    return fila(613, "El Carate", "Los Santos", LOGRADO_613, VALOR_613, REPORTES_613, puesto=8, total=27, **extra)


def nacional(n=431):
    """n Infoplazas con avances repetidos a propósito (empates por N.º) y 4 regionales."""
    filas = []
    for i in range(1, n + 1):
        avance = ((i * 37) % 111) + (0.5 if i % 3 == 0 else 0.0)
        filas.append(fila(i, f"Infoplaza {i:03d}", REGIONALES[i % 4], avance=avance, puesto=1 + i % 7, total=7))
    return filas


def esperado_orden(filas, regional="", texto=""):
    texto = texto.strip().casefold()
    elegidas = [f for f in filas if (not regional or f["regional"] == regional)
                and (not texto or texto in f["nombre_infoplaza"].casefold() or texto in str(f["infoplaza_numero"]))]
    return [f["infoplaza_numero"] for f in sorted(elegidas, key=lambda f: (-f["avance_final"], f["infoplaza_numero"]))]


class HistBase(base.Metas2027ShellBase):
    """`self.historico` (el hilo falso de `CargaHistoricoThread`) lo prepara `Metas2027ShellBase.setUp`."""

    def abrir_din(self, filas=None, oscuro=False, **extra):
        w = self.crear(oscuro=oscuro, **extra)
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar([propia()] if filas is None else filas, "")
        return w

    def abrir_gue(self, filas=None, oscuro=False):
        w = self.crear(guerrero=True, oscuro=oscuro)
        w.resize(1500, 1000)
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar(nacional() if filas is None else filas, "")
        return w

    @staticmethod
    def vista(w):
        return w.pagina("hist").cuerpo()

    @staticmethod
    def columna(v, c):
        return [v.celda(r, c)[0] for r in range(v.tabla.rowCount())]

    @staticmethod
    def clic(v, fila_, columna=0):
        y = v.tabla.rowViewportPosition(fila_) + 10
        x = v.tabla.columnViewportPosition(columna) + 6
        QTest.mouseClick(v.tabla.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(x, y))


# ---------------------------------------------------------------------------
# Carga en segundo plano y estados (S12 + S14)
# ---------------------------------------------------------------------------
class CargaTest(HistBase):
    def test_dinamizador_pide_solo_su_infoplaza_en_segundo_plano(self):
        w = self.crear()
        w.refrescar()
        self.assertEqual(self.historico.instancias, [])                 # «Mi cumplimiento» no pide el histórico
        w.seleccionar_pestana("hist")
        self.assertEqual(len(self.historico.instancias), 1)
        hilo = self.historico.instancias[0]
        self.assertTrue(hilo.iniciado)
        self.assertEqual(hilo.args[:1], (613,))
        self.assertEqual(w.estado_pestana("hist")[0], "cargando")
        self.assertEqual(w.estado_pestana("hist")[1], "Cargando el histórico 2025–2026…")

    def test_guerrero_pide_todas_las_filas(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.assertEqual(len(self.historico.instancias), 1)
        self.assertEqual(self.historico.instancias[0].args[:1], (None,))
        self.assertEqual(w.estado_pestana("hist")[0], "cargando")

    def test_al_llegar_se_pinta_la_vista_y_no_el_marcador(self):
        w = self.abrir_din()
        self.assertEqual(w.estado_pestana("hist")[0], "contenido")
        self.assertIsInstance(self.vista(w), modulo.VistaHistorico)
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("hist"))))

    def test_los_cambios_de_mes_y_de_pestana_no_vuelven_a_descargar(self):
        w = self.abrir_din()
        for i in range(w.combo_mes.count()):
            w.combo_mes.setCurrentIndex(i)
        w.seleccionar_pestana("mes")
        w.seleccionar_pestana("hist")
        w.refrescar()
        self.assertEqual(len(self.historico.instancias), 1)
        self.assertEqual(w.estado_pestana("hist")[0], "contenido")

    def test_lo_descargado_no_caduca_aunque_pase_el_tiempo_de_vigencia(self):
        """El histórico es una copia fija: a diferencia de lo nacional, no se vuelve a bajar al caducar la vigencia."""
        w = self.abrir_din()
        self.reloj.t += modulo.VIGENCIA_REMOTO * 100
        w.refrescar()
        w.seleccionar_pestana("reglas")
        w.seleccionar_pestana("hist")
        self.assertEqual(len(self.historico.instancias), 1)

    def test_no_depende_del_mes_ni_del_calendario(self):
        self.hoy = date(2026, 8, 20)                                    # antes del primer mes evaluado (sep 2026)
        w = self.crear()
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.assertEqual(len(self.historico.instancias), 1)
        self.historico.instancias[0].entregar([propia()], "")
        self.assertEqual(w.estado_pestana("hist")[0], "contenido")
        self.assertFalse(w.combo_mes.isVisibleTo(w))

    def test_error_con_reintentar(self):
        w = self.crear()
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar(None, "HTTP 503")
        estado, texto = w.estado_pestana("hist")
        self.assertEqual(estado, "error")
        self.assertIn("HTTP 503", texto)
        w.seleccionar_pestana("reglas")
        w.seleccionar_pestana("hist")
        self.assertEqual(len(self.historico.instancias), 1)             # cambiar de pestaña no reintenta solo
        w.pagina("hist").btn_reintentar.click()
        self.assertEqual(len(self.historico.instancias), 2)
        self.assertEqual(w.estado_pestana("hist")[0], "cargando")
        self.historico.instancias[-1].entregar([propia()], "")
        self.assertEqual(w.estado_pestana("hist")[0], "contenido")

    def test_dinamizador_sin_fila_en_el_cierre_es_vacio(self):
        w = self.crear()
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar([], "")
        estado, texto = w.estado_pestana("hist")
        self.assertEqual(estado, "vacio")
        self.assertEqual(texto, "Esta Infoplaza no tiene resultado en el cierre 2025–2026.")

    def test_dinamizador_sin_infoplaza_identificada_no_pide_nada(self):
        w = self.crear(usuario=None)
        w.refrescar()
        w.seleccionar_pestana("hist")
        self.assertEqual(w.estado_pestana("hist"), ("vacio", "No se pudo identificar la Infoplaza"))
        self.assertEqual(self.historico.instancias, [])

    def test_cambiar_de_rol_pide_lo_que_le_toca(self):
        w = self.abrir_din()
        w.actualizar_modo_facilitador(True)
        w.refrescar()                                                    # la página oculta pide sus datos al mostrarse
        self.assertEqual(w.pestana_actual(), "hist")
        self.assertEqual(w.estado_pestana("hist")[0], "cargando")
        self.assertEqual(self.historico.instancias[-1].args[:1], (None,))
        self.historico.instancias[-1].entregar(nacional(20), "")
        self.assertIsNotNone(self.vista(w).tabla)
        w.actualizar_modo_facilitador(False)
        self.assertEqual(w.estado_pestana("hist")[0], "contenido")      # lo propio ya estaba descargado
        self.assertIsNone(self.vista(w).tabla)
        self.assertEqual(len(self.historico.instancias), 2)

    def test_solo_la_pestana_historico_lo_descarga(self):
        w = self.abrir_gue(nacional(20))
        for clave in ("nac", "ip", "acu", "reglas"):
            w.seleccionar_pestana(clave)
        self.assertEqual(len(self.historico.instancias), 1)


# ---------------------------------------------------------------------------
# Dinamizador: su resultado
# ---------------------------------------------------------------------------
class DinamizadorTest(HistBase):
    def test_nota_de_periodo_cerrado_exacta(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_candado.text(), NOTA_CIERRE)

    def test_avance_final_a_un_decimal_y_en_su_banda(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_avance.text(), "86.2 %")
        self.assertEqual(v.lbl_avance_titulo.text(), "avance final")
        self.assertEqual(v.lbl_avance.property("banda"), "ambar")
        self.assertIn(AMBAR, v.lbl_avance.styleSheet())

    def test_bandas_del_avance_final_como_la_app_90_y_60_del_maximo_de_100(self):
        casos = [(110.0, "verde"), (100.0, "verde"), (90.0, "verde"), (89.9, "ambar"), (60.0, "ambar"),
                 (59.9, "rojo"), (0.0, "rojo")]
        colores = {"verde": VERDE, "ambar": AMBAR, "rojo": ROJO}
        for avance, banda in casos:
            w = self.abrir_din([propia(avance=avance)])
            v = self.vista(w)
            self.assertEqual(v.lbl_avance.property("banda"), banda, avance)
            self.assertIn(colores[banda], v.lbl_avance.styleSheet(), avance)
            self.assertEqual(v.lbl_avance.text(), f"{avance:.1f} %")

    def test_avance_final_se_toma_de_la_fila_aunque_sea_mayor_a_100(self):
        v = self.vista(self.abrir_din([propia(avance=110)]))
        self.assertEqual(v.lbl_avance.text(), "110.0 %")

    def test_reconocimiento_es_el_texto_fijo_segun_cierre(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_reconocimiento_titulo.text(), "Reconocimiento")
        self.assertEqual(v.lbl_reconocimiento_valor.text(), "Según cierre")

    def test_puesto_regional_n_de_total_con_la_nota_de_que_es_derivado(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_puesto_titulo.text(), "Puesto regional")
        self.assertEqual(v.lbl_puesto_valor.text(), "8 de 27")
        self.assertEqual(v.lbl_nota_puesto.text(), NOTA_PUESTO)

    def test_nombre_numero_y_regional_de_su_infoplaza(self):
        v = self.vista(self.abrir_din())
        self.assertEqual(v.lbl_infoplaza.text(), "El Carate · N.º 613 · Regional Los Santos")

    def test_diez_metas_en_orden_con_peso_cantidad_y_logrado(self):
        v = self.vista(self.abrir_din())
        claves = [m.clave for m in D.HISTORICO_METAS if not m.bonus]
        self.assertEqual(list(v.filas_metas)[:10], claves)
        self.assertEqual([v.filas_metas[c][0].text() for c in claves], NOMBRES_METAS)
        self.assertEqual([v.filas_metas[c][1].text() for c in claves], PESOS)
        self.assertEqual([v.filas_metas[c][3].text() for c in claves],
                         ["9.2 %", "10.0 %", "13.5 %", "12.0 %", "8.0 %", "7.5 %", "6.0 %", "10.0 %", "5.0 %", "5.0 %"])
        self.assertEqual([v.filas_metas[c][2].text() for c in claves],
                         ["92 / 100", "20 / 20", "45 / 50", "16 / 20", "16 / 20", "150 / 150", "120 / 150", "2 / 3",
                          "1 / 1", "1 / 1"])

    def test_barra_de_cada_meta_es_logrado_sobre_peso(self):
        v = self.vista(self.abrir_din())
        esperado = {"pv_usuario": 9.2 / 10, "pv_dinamizador": 1.0, "virtuales": 13.5 / 15, "otras_capacit": 12 / 15,
                    "otras_actividades": 0.8, "rs_publicar": 1.0, "rs_compartir": 6 / 7.5, "mesas": 10 / 15,
                    "buenas_acciones": 1.0, "dia_internet": 1.0}
        for clave, fraccion in esperado.items():
            self.assertAlmostEqual(v.filas_metas[clave][4].fraccion, fraccion, msg=clave)

    def test_el_bono_es_una_fila_extra_sin_peso(self):
        v = self.vista(self.abrir_din())
        nombre, peso, cantidad, logrado, _ = v.filas_metas["bonus"]
        self.assertEqual((nombre.text(), peso.text(), logrado.text()), ("Especialidad (Bonus) ⭐", "extra", "—"))
        self.assertEqual(cantidad.text(), "0 / 1")

    def test_el_bono_logrado_suma_al_avance_y_se_ve(self):
        logrado = dict(LOGRADO_613, bonus=10)
        f = fila(613, "El Carate", "Los Santos", logrado, dict(VALOR_613, bonus=1), REPORTES_613, puesto=2, total=27)
        v = self.vista(self.abrir_din([f]))
        self.assertEqual(v.lbl_avance.text(), "96.2 %")
        self.assertEqual(v.filas_metas["bonus"][3].text(), "+10.0 %")
        self.assertEqual(v.filas_metas["bonus"][2].text(), "1 / 1")

    def test_tira_de_reporte_por_mes_si_no(self):
        v = self.vista(self.abrir_din())
        self.assertEqual([m.text() for m, _ in v.reportes], MESES)
        self.assertEqual([r.text() for _, r in v.reportes],
                         ["Sí", "Sí", "No", "Sí", "Sí", "Sí", "Sí", "Sí", "No", "Sí"])
        self.assertEqual([r.property("reporte") for _, r in v.reportes],
                         ["si", "si", "no", "si", "si", "si", "si", "si", "no", "si"])

    def test_no_hay_grafico_de_avance_mensual_porque_la_fuente_no_lo_tiene(self):
        textos = cumpl.textos(self.abrir_din().pagina("hist"))
        self.assertFalse(any("Avance mensual" in t for t in textos), textos)

    def test_no_se_ve_la_tabla_nacional_ni_hay_filtros(self):
        v = self.vista(self.abrir_din())
        for atributo in ("tabla", "combo_regional", "buscador", "chip_congelado"):
            self.assertIsNone(getattr(v, atributo), atributo)
        self.assertFalse(any("Cuadro final nacional" in t for t in cumpl.textos(v)))

    def test_si_llegan_varias_filas_solo_se_muestra_la_propia(self):
        otra = fila(4, "Alanje", "Chiriquí", {"pv_usuario": 1}, puesto=1, total=3)
        v = self.vista(self.abrir_din([otra, propia()]))
        self.assertEqual(v.lbl_infoplaza.text(), "El Carate · N.º 613 · Regional Los Santos")
        self.assertFalse(any("Alanje" in t for t in cumpl.textos(v)))

    def test_mismo_contenido_en_tema_oscuro_y_se_repinta_al_cambiar_de_tema(self):
        w = self.abrir_din()
        antes = self.vista(w)
        w.update_theme(True)
        despues = self.vista(w)
        self.assertIsNot(antes, despues)
        self.assertTrue(despues.oscuro)
        self.assertEqual(despues.lbl_avance.text(), "86.2 %")
        self.assertEqual(len(self.historico.instancias), 1)

    def test_numeros_de_la_base_como_texto_o_decimal_tambien_se_leen(self):
        """PostgREST puede devolver NUMERIC como número o como texto; la vista acepta ambos."""
        f = propia()
        f["avance_final"] = "86.2"
        f["pv_usuario_logrado"] = "9.2000"
        f["pv_usuario_valor"] = "92.0"
        v = self.vista(self.abrir_din([f]))
        self.assertEqual(v.lbl_avance.text(), "86.2 %")
        self.assertEqual(v.filas_metas["pv_usuario"][3].text(), "9.2 %")
        self.assertEqual(v.filas_metas["pv_usuario"][2].text(), "92 / 100")


# ---------------------------------------------------------------------------
# Modo Guerrero: cuadro nacional
# ---------------------------------------------------------------------------
class GuerreroTablaTest(HistBase):
    def test_431_filas_en_una_tabla_sin_widgets_por_fila(self):
        v = self.vista(self.abrir_gue())
        self.assertEqual(v.tabla.rowCount(), 431)
        self.assertEqual(v.tabla.viewport().findChildren(QWidget), [])
        self.assertEqual(v.tabla.cellWidget(0, 0), None)

    def test_encabezados_y_titulo_con_chip_congelado(self):
        v = self.vista(self.abrir_gue())
        self.assertEqual([v.tabla.horizontalHeaderItem(c).text() for c in range(v.tabla.columnCount())], ENCABEZADOS)
        self.assertEqual(v.lbl_tabla_titulo.text(), "Cuadro final nacional 2025–2026")
        self.assertEqual(v.chip_congelado.text(), "congelado")

    def test_orden_por_avance_final_con_empate_por_numero(self):
        filas = nacional()
        v = self.vista(self.abrir_gue(filas))
        self.assertEqual(v.numeros, esperado_orden(filas))
        self.assertEqual(self.columna(v, 1), [str(n) for n in v.numeros])
        self.assertEqual(self.columna(v, 0)[:3] + self.columna(v, 0)[-1:], ["1", "2", "3", "431"])

    def test_celdas_de_una_fila(self):
        """Las celdas son las del Cuadro de Metas (el detalle está en `test_metas2027_historico_cuadro.py`)."""
        filas = [fila(7, "Alanje", "Chiriquí", avance=95.0, puesto=1, total=139),
                 fila(4, "Tonosí", "Los Santos", avance=95.0, puesto=2, total=104),
                 fila(9, "Soná", "Veraguas", avance=61.5, puesto=3, total=80),
                 fila(2, "Boquete", "Chiriquí", avance=12.0, puesto=40, total=139)]
        v = self.vista(self.abrir_gue(filas))
        self.assertEqual(v.numeros, [4, 7, 9, 2])                       # empate 95.0: 4 antes que 7
        self.assertEqual([v.celda(0, c)[0] for c in range(9)],
                         ["1", "4", "Tonosí", "Los Santos", "Los Santos", "95.0%", "EXCELENTE", "0/10", "0/10"])
        self.assertEqual(self.columna(v, 5), ["95.0%", "95.0%", "61.5%", "12.0%"])
        self.assertEqual(self.columna(v, 6), ["EXCELENTE", "EXCELENTE", "BUENO", "NECESITA ATENCION"])
        self.assertEqual(self.columna(v, 4), ["Los Santos", "Chiriquí", "Veraguas", "Chiriquí"])    # la provincia, no el puesto

    def test_sin_seleccion_el_resultado_muestra_guion_y_la_indicacion(self):
        v = self.vista(self.abrir_gue())
        self.assertIsNone(v.elegida)
        self.assertEqual(v.lbl_avance.text(), "—")
        self.assertEqual(v.lbl_puesto_valor.text(), "—")
        self.assertEqual(v.lbl_infoplaza.text(), TEXTO_ELEGIR)
        self.assertEqual(v.lbl_reconocimiento_valor.text(), "Según cierre")
        self.assertEqual([v.filas_metas[c][3].text() for c in list(v.filas_metas)[:10]], ["—"] * 10)
        self.assertEqual([r.text() for _, r in v.reportes], ["—"] * 10)

    def test_el_guerrero_ve_la_nota_del_puesto_y_la_de_periodo_cerrado(self):
        v = self.vista(self.abrir_gue())
        self.assertEqual(v.lbl_candado.text(), NOTA_CIERRE)
        self.assertEqual(v.lbl_nota_puesto.text(), NOTA_PUESTO)

    def test_la_vista_es_de_solo_lectura(self):
        from PyQt5.QtWidgets import QPushButton
        v = self.vista(self.abrir_gue(nacional(20)))
        self.assertEqual(v.tabla.editTriggers(), v.tabla.NoEditTriggers)
        self.assertEqual([b.text() for b in v.findChildren(QPushButton)], ["🧹 Limpiar", "📥 Exportar Metas a Excel"])   # nada edita ni escribe en la nube

    def test_pie_con_conteo_y_ayuda(self):
        v = self.vista(self.abrir_gue())
        self.assertEqual(v.lbl_conteo.text(), "Mostrando 431 de 431 infoplazas")
        self.assertEqual(v.lbl_hint.text(), "Clic en una fila para ver el resultado de esa Infoplaza.")

    def test_pintado_de_431_filas_es_fluido(self):
        w = self.crear(guerrero=True)
        w.resize(1500, 1000)
        w.refrescar()
        w.seleccionar_pestana("hist")
        t0 = time.perf_counter()
        self.historico.instancias[-1].entregar(nacional(), "")
        self.app.processEvents()
        self.assertLess(time.perf_counter() - t0, 3.0)
        v = self.vista(w)
        t0 = time.perf_counter()
        v.buscador.setText("1")
        self.app.processEvents()
        self.assertLess(time.perf_counter() - t0, 1.5)


class GuerreroFiltrosTest(HistBase):
    def test_regional_y_buscador(self):
        v = self.vista(self.abrir_gue())
        self.assertEqual(v.buscador.placeholderText(), "Nombre o # Infoplaza")
        self.assertEqual([v.combo_regional.itemText(i) for i in range(v.combo_regional.count())],
                         ["TODAS"] + sorted(REGIONALES))

    def test_filtrar_por_regional_conserva_el_orden_y_reenumera(self):
        filas = nacional()
        v = self.vista(self.abrir_gue(filas))
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Panamá"))
        esperado = esperado_orden(filas, "Panamá")
        self.assertEqual(v.numeros, esperado)
        self.assertEqual(v.tabla.rowCount(), len(esperado))
        self.assertEqual(self.columna(v, 0)[:3], ["1", "2", "3"])
        self.assertEqual(set(self.columna(v, 3)), {"Panamá"})
        self.assertEqual(v.lbl_conteo.text(), f"Mostrando {len(esperado)} de 431 infoplazas")

    def test_buscar_por_nombre_o_numero_sin_distinguir_mayusculas(self):
        filas = nacional()
        v = self.vista(self.abrir_gue(filas))
        v.buscador.setText("infoplaza 04")
        self.assertEqual(v.numeros, esperado_orden(filas, texto="infoplaza 04"))
        v.buscador.setText("  250 ")
        self.assertEqual(v.numeros, esperado_orden(filas, texto="250"))
        self.assertIn(250, v.numeros)
        v.buscador.setText("")
        self.assertEqual(len(v.numeros), 431)

    def test_regional_y_busqueda_se_combinan(self):
        filas = nacional()
        v = self.vista(self.abrir_gue(filas))
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Veraguas"))
        v.buscador.setText("9")
        self.assertEqual(v.numeros, esperado_orden(filas, "Veraguas", "9"))

    def test_sin_resultados(self):
        v = self.vista(self.abrir_gue())
        v.buscador.setText("zzz")
        self.assertEqual(v.tabla.rowCount(), 0)
        self.assertFalse(v.tabla.isVisibleTo(v))
        self.assertTrue(v.lbl_sin_resultados.isVisibleTo(v))
        self.assertEqual(v.lbl_sin_resultados.text(), "Sin resultados.")
        v.buscador.setText("")
        self.assertTrue(v.tabla.isVisibleTo(v))
        self.assertFalse(v.lbl_sin_resultados.isVisibleTo(v))

    def test_filtro_y_busqueda_viven_en_el_cascaron_y_sobreviven_a_los_repintados(self):
        w = self.abrir_gue()
        v = self.vista(w)
        v.combo_regional.setCurrentIndex(v.combo_regional.findData("Chiriquí"))
        v.buscador.setText("1")
        self.assertEqual((w._his_regional, w._his_busqueda), ("Chiriquí", "1"))
        esperado = v.numeros
        w.update_theme(True)                                             # repinta la vista
        nueva = self.vista(w)
        self.assertIsNot(nueva, v)
        self.assertEqual(nueva.combo_regional.currentData(), "Chiriquí")
        self.assertEqual(nueva.buscador.text(), "1")
        self.assertEqual(nueva.numeros, esperado)
        w.combo_mes.setCurrentIndex(0)                                   # cambiar de mes tampoco los pierde
        w.seleccionar_pestana("reglas")
        w.seleccionar_pestana("hist")
        self.assertEqual(self.vista(w).numeros, esperado)
        self.assertEqual(len(self.historico.instancias), 1)

    def test_regional_que_ya_no_existe_se_ignora(self):
        w = self.abrir_gue(nacional(20))
        w._his_regional = "Inventada"
        w.update_theme(False)
        v = self.vista(w)
        self.assertEqual(v.combo_regional.currentData(), "")
        self.assertEqual(v.tabla.rowCount(), 20)


class GuerreroSeleccionTest(HistBase):
    def test_clic_en_una_fila_muestra_el_resultado_de_esa_infoplaza_arriba(self):
        filas = nacional(40)
        filas[9] = fila(10, "El Carate", "Los Santos", LOGRADO_613, VALOR_613, REPORTES_613, puesto=8, total=27)
        w = self.abrir_gue(filas)
        v = self.vista(w)
        fila_ = v.numeros.index(10)
        self.clic(v, fila_)
        self.assertEqual(v.elegida, 10)
        self.assertEqual(w.pestana_actual(), "hist")                      # no cambia de pestaña
        self.assertEqual(v.lbl_avance.text(), "86.2 %")
        self.assertEqual(v.lbl_puesto_valor.text(), "8 de 27")
        self.assertEqual(v.lbl_infoplaza.text(), "El Carate · N.º 10 · Regional Los Santos")
        self.assertEqual(v.filas_metas["pv_usuario"][3].text(), "9.2 %")
        self.assertEqual([r.text() for _, r in v.reportes],
                         ["Sí", "Sí", "No", "Sí", "Sí", "Sí", "Sí", "Sí", "No", "Sí"])
        self.assertEqual(len(self.historico.instancias), 1)               # sin otra descarga

    def test_clic_en_cada_columna_elige_esa_fila(self):
        w = self.abrir_gue(nacional(30))
        v = self.vista(w)
        for columna in range(len(ENCABEZADOS)):
            self.clic(v, 2, columna)
            self.assertEqual(v.elegida, v.numeros[2], ENCABEZADOS[columna])
            self.clic(v, 3, columna)
            self.assertEqual(v.elegida, v.numeros[3], ENCABEZADOS[columna])

    def test_clic_tras_buscar_usa_la_fila_filtrada(self):
        filas = nacional()
        w = self.abrir_gue(filas)
        v = self.vista(w)
        v.buscador.setText("infoplaza 42")
        esperado = esperado_orden(filas, texto="infoplaza 42")
        self.clic(v, 1)
        self.assertEqual(v.elegida, esperado[1])

    def test_la_seleccion_vive_en_el_cascaron_y_sobrevive_a_repintados_y_cambios_de_pestana(self):
        w = self.abrir_gue(nacional(40))
        v = self.vista(w)
        self.clic(v, 4)
        elegida = v.numeros[4]
        self.assertEqual(w._his_numero, elegida)
        w.update_theme(True)
        nueva = self.vista(w)
        self.assertEqual(nueva.elegida, elegida)
        self.assertEqual(nueva.lbl_infoplaza.text().split(" · ")[1], f"N.º {elegida}")
        w.seleccionar_pestana("nac")
        w.seleccionar_pestana("hist")
        self.assertEqual(self.vista(w).elegida, elegida)

    def test_la_fila_elegida_queda_resaltada(self):
        w = self.abrir_gue(nacional(40))
        v = self.vista(w)
        self.assertEqual(v.delegado.fila_elegida, -1)
        self.clic(v, 4)
        self.assertEqual(v.delegado.fila_elegida, 4)
        v.buscador.setText("infoplaza 00")
        self.assertEqual(v.delegado.fila_elegida, v.numeros.index(v.elegida) if v.elegida in v.numeros else -1)

    def test_seleccion_que_ya_no_esta_en_los_datos_se_ignora(self):
        w = self.abrir_gue(nacional(20))
        w._his_numero = 9999
        w.update_theme(False)
        v = self.vista(w)
        self.assertIsNone(v.elegida)
        self.assertEqual(v.lbl_avance.text(), "—")

    def test_la_seleccion_del_guerrero_no_afecta_al_dinamizador(self):
        w = self.abrir_gue(nacional(40))
        self.clic(self.vista(w), 0)
        w.actualizar_modo_facilitador(False)
        w.refrescar()
        self.historico.instancias[-1].entregar([propia()], "")
        v = self.vista(w)
        self.assertEqual(v.lbl_infoplaza.text(), "El Carate · N.º 613 · Regional Los Santos")


# ---------------------------------------------------------------------------
# Hilo de carga real (sin red): GET de solo lectura con el lector T3
# ---------------------------------------------------------------------------
class ManagerFalso:
    """Solo `fetch_all`: cualquier otro método (una escritura, por ejemplo) falla con AttributeError."""

    def __init__(self, filas=None, error=None):
        self.consultas = []
        self._filas, self._error = filas or [], error

    def fetch_all(self, tabla, consulta):
        self.consultas.append((tabla, consulta))
        return (None, self._error) if self._error else (list(self._filas), None)


class HiloRealTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def correr(self, hilo):
        recibido = []
        hilo.datos_listos.connect(lambda datos, error: recibido.append((datos, error)))
        hilo.run()                                                       # síncrono: no se arranca el QThread
        return recibido

    def test_una_infoplaza_pide_solo_su_fila(self):
        manager = ManagerFalso([propia()])
        recibido = self.correr(D.CargaHistoricoThread(613, manager=manager))
        self.assertEqual(recibido, [([propia()], "")])
        self.assertEqual(manager.consultas, [(D.HISTORICO_TABLA, "select=*&order=infoplaza_numero.asc&infoplaza_numero=eq.613")])

    def test_sin_numero_pide_toda_la_tabla(self):
        manager = ManagerFalso(nacional(5))
        recibido = self.correr(D.CargaHistoricoThread(None, manager=manager))
        self.assertEqual(len(recibido[0][0]), 5)
        self.assertEqual(manager.consultas, [(D.HISTORICO_TABLA, "select=*&order=infoplaza_numero.asc")])

    def test_una_infoplaza_que_no_estuvo_en_el_cierre_entrega_lista_vacia_sin_error(self):
        recibido = self.correr(D.CargaHistoricoThread(613, manager=ManagerFalso([])))
        self.assertEqual(recibido, [([], "")])

    def test_error_de_red_o_tabla_vacia_se_informa_sin_datos(self):
        self.assertEqual(self.correr(D.CargaHistoricoThread(None, manager=ManagerFalso(error="HTTP 503"))),
                         [(None, "HTTP 503")])
        datos, error = self.correr(D.CargaHistoricoThread(None, manager=ManagerFalso([])))[0]
        self.assertIsNone(datos)
        self.assertIn("la tabla está vacía", error)


# ---------------------------------------------------------------------------
# Lo que no debe cambiar
# ---------------------------------------------------------------------------
class PreserveTest(HistBase):
    def test_pestanas_y_titulos_por_rol_no_cambian(self):
        self.assertEqual(self.nombres(self.crear()), base.DINAMIZADOR)
        self.assertEqual(self.nombres(self.crear(guerrero=True)), base.GUERRERO)

    def test_fuentes_de_las_otras_pestanas_no_cambian(self):
        w = self.crear(guerrero=True)
        self.assertEqual(w._fuentes_de("nac"), [("nacional",)])
        self.assertEqual(w._fuentes_de("acu"), [("nacional",)])
        self.assertEqual(w._fuentes_de("reglas"), [])
        d = self.crear()
        self.assertEqual(d._fuentes_de("mes"), [("infoplaza", 613)])
        self.assertEqual(d._fuentes_de("acu"), [("infoplaza", 613)])

    def test_las_otras_vistas_siguen_igual(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("nac")
        self.nacional.instancias[-1].entregar(SimpleNamespace(infoplazas=base.CATALOGO, registros={}, periodos=[]), "")
        self.assertIsInstance(w.pagina("nac").cuerpo(), modulo.VistaNacional)
        w.seleccionar_pestana("acu")
        self.assertIsInstance(w.pagina("acu").cuerpo(), modulo.VistaAcumulado)
        w.seleccionar_pestana("reglas")
        self.assertIsInstance(w.pagina("reglas").cuerpo(), modulo.VistaReglas)               # T10: ya no es un marcador
        self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("reglas"))))

    def test_mi_cumplimiento_y_su_carga_siguen_igual(self):
        w = self.crear()
        w.refrescar()
        self.assertEqual(len(self.infoplaza.instancias), 1)
        self.assertEqual(self.historico.instancias, [])
        self.infoplaza.instancias[0].entregar(base.REMOTO, "")
        self.assertIsInstance(w.pagina("mes").cuerpo(), modulo.VistaCumplimiento)

    def test_el_selector_de_mes_sigue_oculto_en_el_historico(self):
        w = self.crear()
        w.seleccionar_pestana("hist")
        self.assertFalse(w.combo_mes.isVisibleTo(w))
        self.assertFalse(w.combo_infoplaza.isVisibleTo(w))


if __name__ == "__main__":
    unittest.main()
