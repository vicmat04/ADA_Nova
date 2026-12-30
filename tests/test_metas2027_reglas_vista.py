"""Metas 2027 Etapa 2 (T10, S13): vista de solo lectura «Reglas y datos» para el Dinamizador y el Modo Guerrero.

Qt offscreen, sin red ni Supabase: los hilos de carga son los dobles de `test_metas2027_module` (solo registran
que se pidieron) y «hoy» está fijado en 10-dic-2026. La vista no accede a datos: todo sale de las fuentes únicas
(`metas2027_reglas`, `metas2027_evaluacion`, `metas2027_datos`); por eso hay
pruebas que cambian un valor en la fuente y comprueban que la vista lo muestra (sin copias escritas a mano).
"""
import os
import sys
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt5.QtWidgets import QComboBox, QLabel, QLineEdit, QPushButton, QTableWidget  # noqa: E402

import metas2027_evaluacion as evaluacion  # noqa: E402
import metas2027_module as modulo  # noqa: E402
import metas2027_reglas as reglas  # noqa: E402
import test_metas2027_cumplimiento as cumpl  # noqa: E402
import test_metas2027_historico_vista as hist  # noqa: E402
import test_metas2027_module as base  # noqa: E402

NOTA = ("Se evalúa mes a mes desde septiembre 2026. Cada mes es independiente y vale 100 %: Capacitaciones 70 % + "
        "Actividades 30 % cuando estén definidos los 5 compromisos. Al iniciar un mes los puntos vuelven a cero.")
AVISO = "Se evalúan 3 de 5 compromisos: por ahora el máximo posible es 65 %"
ENCABEZADOS = ["Compromiso", "Valor", "Meta", "Cómo suma puntos", "De dónde sale", "Estado"]
ORDEN = ["capacitaciones", "virtuales", "formacion", "actividades", "redes", "desafio"]
COMO_SUMA = {
    "capacitaciones": "Categoría (Tecnología e IA o Tecnología 3 · otras 2) + Duración (1h 1 · 2h 2 · 3h+ 3) + "
                      "Imparte (aliada 2 · Dinamizador 4)",
    "virtuales": "Categoría (Tecnología e IA o Tecnología 2 · otras 1) + Duración (1–10h 1 · más de 10 a 50h 2 · "
                 "más de 50h 3) + Participante (usuario 1 · Dinamizador 2)",
    "actividades": "Categoría (siempre 2) + Duración (1h 1 · 2h 2 · 3h+ 3) + Responsable (aliada 2 · Dinamizador 3)",
}
ORIGEN = {"capacitaciones": "Informe → I. Capacitaciones", "virtuales": "Informe → Cursos Virtuales",
          "actividades": "Informe → II. Actividades"}
TABLAS = {"capacitaciones": "informe_capacitaciones", "virtuales": "informe_cursos_virtuales",
          "actividades": "informe_otras_actividades"}
QUIEN_VE_DINAMIZADOR = [      # el Dinamizador no ve ninguna mención al Modo Guerrero: solo lo que él ve
    ["", "Dinamizador"],
    ["Su Infoplaza, mes a mes", "✔"],
    ["Acumulado por rango de meses", "✔ (el suyo)"],
    ["Histórico 2025–2026", "✔ (el suyo)"],
]
QUIEN_VE = [
    ["", "Dinamizador", "Guerrero / Facilitador"],
    ["Su Infoplaza, mes a mes", "✔", "✔ (cualquiera)"],
    ["Ranking y promedios nacionales", "—", "✔"],
    ["Acumulado por rango de meses", "✔ (el suyo)", "✔ (todas)"],
    ["Histórico 2025–2026", "✔ (el suyo)", "✔ (todos)"],
]
REGLAS_CALCULO = [
    "El porcentaje es proporcional a los puntos (15 de 30 pts = 50 % del compromiso). Al pasar la meta sigue en "
    "100 % y se muestran igual los puntos acumulados.",
    "Los porcentajes se muestran con un decimal (7.5 % en lugar de 8 %).",
    "La duración se escribe en horas y no puede ser menor a 1.",
    "Participantes: sin mínimo exigido; el campo trae 5 por defecto.",
    "El acumulado de un rango es el promedio de sus meses.",
]
REGLAS_MESES = [
    "Se evalúa desde septiembre 2026, mes a mes, sin fecha de cierre.",
    "Un mes sin registros cuenta como 0 %.",
    "Los meses que aún no inician no se cuentan.",
    "Los registros sin mes no suman.",
]


class ReglasBase(base.Metas2027ShellBase):
    def abrir(self, guerrero=False, oscuro=False, **extra):
        w = self.crear(guerrero=guerrero, oscuro=oscuro, **extra)
        w.resize(1500, 1100)
        w.refrescar()
        w.seleccionar_pestana("reglas")
        return w

    @staticmethod
    def vista(w):
        return w.pagina("reglas").cuerpo()

    @staticmethod
    def celdas(v, clave):
        return [c.text() for c in v.filas[clave]]

    def sin_cargas(self):
        """Cuántas descargas de cada tipo se han pedido (nacional, infoplaza, catálogo, histórico)."""
        return [len(h.instancias) for h in (self.nacional, self.infoplaza, self.catalogo, self.historico)]


# ---------------------------------------------------------------------------
# La pestaña (S13, S5): ya no es un marcador, la ven los dos roles y no carga nada
# ---------------------------------------------------------------------------
class PestanaTest(ReglasBase):
    def test_es_la_vista_de_reglas_y_no_el_marcador_en_los_dos_roles(self):
        for guerrero in (False, True):
            w = self.abrir(guerrero=guerrero)
            self.assertEqual(w.pestana_actual(), "reglas")
            self.assertEqual(w.estado_pestana("reglas")[0], "contenido")
            self.assertIsInstance(self.vista(w), modulo.VistaReglas)
            self.assertFalse(any("en construcción" in t.lower() for t in cumpl.textos(w.pagina("reglas"))))

    def test_no_pide_ninguna_descarga(self):
        for guerrero in (False, True):
            w = self.crear(guerrero=guerrero)
            w.refrescar()
            antes = self.sin_cargas()
            w.seleccionar_pestana("reglas")
            self.assertEqual(self.sin_cargas(), antes)
            self.assertEqual(w._fuentes_de("reglas"), [])

    def test_se_ve_aunque_aun_no_haya_empezado_septiembre_2026(self):
        self.hoy = date(2026, 8, 20)
        for guerrero in (False, True):
            w = self.abrir(guerrero=guerrero)
            self.assertEqual(w.estado_pestana("reglas")[0], "contenido")
            self.assertIsInstance(self.vista(w), modulo.VistaReglas)

    def test_se_ve_aunque_el_dinamizador_no_tenga_infoplaza(self):
        w = self.abrir(usuario=None)
        self.assertEqual(w.estado_pestana("reglas")[0], "contenido")
        self.assertIsInstance(self.vista(w), modulo.VistaReglas)

    def test_es_de_solo_lectura(self):
        for guerrero in (False, True):
            v = self.vista(self.abrir(guerrero=guerrero))
            for tipo in (QPushButton, QLineEdit, QComboBox, QTableWidget):
                self.assertEqual(v.findChildren(tipo), [], tipo.__name__)

    def test_el_selector_de_mes_no_se_muestra_en_esta_pestana(self):
        w = self.abrir()
        self.assertFalse(w.combo_mes.isVisibleTo(w))

    def test_mismo_contenido_para_los_dos_roles_salvo_la_tarjeta_de_acceso(self):
        # La única diferencia es la tarjeta «Quién ve qué» (ver `test_quien_ve_que*`): el Dinamizador no ve el otro rol.
        def sin_tarjeta(v):
            tarjeta = v.lbl_titulo_quien.parentWidget()
            propios = {id(lbl) for lbl in tarjeta.findChildren(QLabel)}
            return [lbl.text() for lbl in v.findChildren(QLabel) if lbl.text() and id(lbl) not in propios]
        din = sin_tarjeta(self.vista(self.abrir(guerrero=False)))
        gue = sin_tarjeta(self.vista(self.abrir(guerrero=True)))
        self.assertTrue(din)
        self.assertEqual(din, gue)


# ---------------------------------------------------------------------------
# Contenido (S13): nota, tabla, tarjetas
# ---------------------------------------------------------------------------
class ContenidoTest(ReglasBase):
    def test_nota_inicial(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_nota.text(), NOTA)

    def test_aviso_del_maximo_posible_sin_reescalar(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_aviso_maximo.text(), AVISO)

    def test_encabezados_de_la_tabla(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.encabezados, ENCABEZADOS)
        self.assertEqual(v.lbl_titulo_tabla.text(), "Reglas y de dónde sale cada dato")

    def test_seis_filas_en_el_orden_del_mockup(self):
        v = self.vista(self.abrir())
        self.assertEqual(list(v.filas), ORDEN)

    def test_filas_activas(self):
        v = self.vista(self.abrir())
        esperado = {"capacitaciones": ("Capacitaciones presenciales", "35 %", "30 pts"),
                    "virtuales": ("Cursos virtuales", "15 %", "40 pts"),
                    "actividades": ("Actividades", "15 %", "10 pts")}
        for clave, (nombre, valor, meta) in esperado.items():
            c = self.celdas(v, clave)
            self.assertEqual(c[:3], [nombre, valor, meta], clave)
            self.assertEqual(c[3], COMO_SUMA[clave], clave)
            self.assertEqual(c[4], ORIGEN[clave], clave)
            self.assertEqual(c[5], "Automático", clave)

    def test_filas_pendientes_solo_dicen_pendiente_de_definir(self):
        v = self.vista(self.abrir())
        nombres = {"formacion": "Formación continua del Dinamizador", "redes": "Redes sociales", "desafio": "Desafío del mes"}
        for clave, nombre in nombres.items():
            self.assertEqual(self.celdas(v, clave), [nombre, "—", "—", "—", "—", "Pendiente de definir"], clave)

    def test_estado_de_cada_fila_tiene_su_chip(self):
        v = self.vista(self.abrir())
        for clave in ("capacitaciones", "virtuales", "actividades"):
            self.assertEqual(v.filas[clave][5].property("estado"), "ok", clave)
        for clave in ("formacion", "redes", "desafio"):
            self.assertEqual(v.filas[clave][5].property("estado"), "pendiente", clave)

    def test_ningun_compromiso_pendiente_trae_puntos_ni_porcentaje(self):
        v = self.vista(self.abrir())
        for clave in ("formacion", "redes", "desafio"):
            self.assertNotRegex(" ".join(self.celdas(v, clave)), r"\d")

    def test_quien_ve_que_guerrero_completo(self):
        v = self.vista(self.abrir(guerrero=True))
        self.assertEqual(v.lbl_titulo_quien.text(), "Quién ve qué")
        self.assertEqual(v.quien_ve, QUIEN_VE)
        self.assertFalse(any("esafío" in c for fila in v.quien_ve for c in fila))

    def test_quien_ve_que_dinamizador_solo_lo_que_ve(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_titulo_quien.text(), "Qué ve el Dinamizador")
        self.assertEqual(v.quien_ve, QUIEN_VE_DINAMIZADOR)
        self.assertFalse(any("esafío" in c for fila in v.quien_ve for c in fila))

    def test_reglas_de_calculo_aplicadas(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_titulo_calculo.text(), "Reglas de cálculo aplicadas")
        self.assertEqual([lbl.text() for lbl in v.lbl_reglas_calculo], REGLAS_CALCULO)

    def test_reglas_de_calculo_no_traen_lo_que_no_aplica(self):
        v = self.vista(self.abrir())
        todo = " ".join(lbl.text() for lbl in v.lbl_reglas_calculo).lower()
        for ajeno in ("reel", "formación", "desafío", "facilitador", "asistencia"):
            self.assertNotIn(ajeno, todo)

    def test_como_se_evalua_cada_mes(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_titulo_meses.text(), "Cómo se evalúa cada mes")
        self.assertEqual([lbl.text() for lbl in v.lbl_reglas_meses], REGLAS_MESES)

    def test_bandas_de_color_de_t1(self):
        v = self.vista(self.abrir())
        self.assertEqual({k: lbl.text() for k, lbl in v.chips_banda.items()},
                         {"verde": "Verde ≥ 58.5 %", "ambar": "Ámbar ≥ 39.0 %", "rojo": "Rojo < 39.0 %"})
        for banda, lbl in v.chips_banda.items():
            self.assertIn(modulo.COLORES_BANDA[banda], lbl.styleSheet())

    def test_de_donde_salen_los_datos(self):
        v = self.vista(self.abrir())
        self.assertEqual(v.lbl_titulo_datos.text(), "De dónde salen los datos")
        for clave, tabla in TABLAS.items():
            nombre, destino = v.fuentes[clave]
            self.assertEqual(nombre.text(), reglas.COMPROMISOS[clave].nombre)
            self.assertEqual(destino.text(), f"Supabase · {tabla}")
        nombre, destino = v.fuentes["historico"]
        self.assertEqual(nombre.text(), "Histórico 2025–2026 (Nov 25 – Ago 26)")
        self.assertEqual(destino.text(), "Supabase · metas_historico_2025_2026 · copia fija, solo lectura")

    def test_no_dice_nada_que_no_este_en_s13(self):
        v = self.vista(self.abrir())
        todo = " ".join(cumpl.textos(v)).lower()
        for ajeno in ("reel", "validar evidencia", "tope mensual", "110", "google"):
            self.assertNotIn(ajeno, todo)


# ---------------------------------------------------------------------------
# Sin copias escritas a mano: cambiar la fuente cambia lo que muestra la vista
# ---------------------------------------------------------------------------
class FuenteUnicaTest(ReglasBase):
    def test_cambiar_un_compromiso_en_metas2027_reglas_cambia_la_tabla(self):
        nuevo = dict(reglas.COMPROMISOS)
        nuevo["capacitaciones"] = reglas.Compromiso("Capacitaciones X", 31, 36)
        nuevo["virtuales"] = reglas.Compromiso("Cursos X", 41, 16)
        with patch.object(reglas, "COMPROMISOS", nuevo):
            v = self.vista(self.abrir())
        self.assertEqual(self.celdas(v, "capacitaciones")[:3], ["Capacitaciones X", "36 %", "31 pts"])
        self.assertEqual(self.celdas(v, "virtuales")[:3], ["Cursos X", "16 %", "41 pts"])
        self.assertEqual(self.celdas(v, "actividades")[:3], ["Actividades", "15 %", "10 pts"])
        self.assertEqual(v.fuentes["capacitaciones"][0].text(), "Capacitaciones X")
        self.assertIn("15.5 de 31 pts", v.lbl_reglas_calculo[0].text())             # el ejemplo sigue a la meta

    def test_cambiar_los_puntos_por_registro_cambia_el_como_suma(self):
        real = reglas.puntos_capacitacion

        def otra(categoria, horas, imparte):
            p = real(categoria, horas, imparte)
            return reglas.Puntos(p.categoria + 10, p.duracion, p.quien)
        with patch.object(reglas, "puntos_capacitacion", otra):
            v = self.vista(self.abrir())
        self.assertIn("Categoría (Tecnología e IA o Tecnología 13 · otras 12)", self.celdas(v, "capacitaciones")[3])
        self.assertEqual(self.celdas(v, "virtuales")[3], COMO_SUMA["virtuales"])

    def test_cambiar_los_puntos_del_responsable_cambia_el_texto(self):
        real = reglas.puntos_actividad

        def otra(horas, responsable):
            p = real(horas, responsable)
            return reglas.Puntos(p.categoria, p.duracion, 9 if responsable == "Dinamizador" else p.quien)
        with patch.object(reglas, "puntos_actividad", otra):
            v = self.vista(self.abrir())
        self.assertIn("Responsable (aliada 2 · Dinamizador 9)", self.celdas(v, "actividades")[3])

    def test_cambiar_las_bandas_de_t1_cambia_las_etiquetas(self):
        with patch.object(evaluacion, "UMBRAL_VERDE", 70.0), patch.object(evaluacion, "UMBRAL_AMBAR", 44.5):
            v = self.vista(self.abrir())
        self.assertEqual({k: lbl.text() for k, lbl in v.chips_banda.items()},
                         {"verde": "Verde ≥ 70.0 %", "ambar": "Ámbar ≥ 44.5 %", "rojo": "Rojo < 44.5 %"})

    def test_cambiar_el_aviso_del_maximo_de_t1_cambia_el_aviso(self):
        nuevo = "Se evalúan 4 de 5 compromisos: por ahora el máximo posible es 80 %"
        with patch.object(evaluacion, "AVISO_MAXIMO", nuevo):
            v = self.vista(self.abrir())
        self.assertEqual(v.lbl_aviso_maximo.text(), nuevo)

    def test_cambiar_los_pendientes_de_t1_cambia_las_filas_pendientes(self):
        nuevos = (evaluacion.Pendiente("formacion", "Formación X"), evaluacion.Pendiente("redes", "Redes X", "Por ver"))
        with patch.object(evaluacion, "PENDIENTES", nuevos):
            v = self.vista(self.abrir())
        self.assertEqual(list(v.filas), ["capacitaciones", "virtuales", "formacion", "actividades", "redes"])
        self.assertEqual(self.celdas(v, "formacion")[::5], ["Formación X", "Pendiente de definir"])
        self.assertEqual(self.celdas(v, "redes")[::5], ["Redes X", "Por ver"])

    def test_cambiar_horas_minimas_y_participantes_por_defecto(self):
        with patch.object(reglas, "HORAS_MINIMAS", 2), patch.object(reglas, "PARTICIPANTES_POR_DEFECTO", 8):
            v = self.vista(self.abrir())
        textos = [lbl.text() for lbl in v.lbl_reglas_calculo]
        self.assertIn("La duración se escribe en horas y no puede ser menor a 2.", textos)
        self.assertIn("Participantes: sin mínimo exigido; el campo trae 8 por defecto.", textos)

    def test_cambiar_el_inicio_del_periodo_cambia_la_nota_y_la_regla_de_meses(self):
        with patch.object(reglas, "INICIO_MES", 10):
            v = self.vista(self.abrir())
        self.assertEqual(v.lbl_nota.text(), NOTA.replace("septiembre", "octubre"))
        self.assertEqual(v.lbl_reglas_meses[0].text(), "Se evalúa desde octubre 2026, mes a mes, sin fecha de cierre.")

    def test_cambiar_las_tablas_de_supabase_cambia_las_fuentes(self):
        import metas2027_datos as datos
        nuevas = dict(datos.TABLAS_METAS2027)
        nuevas["virtuales"] = "otra_tabla_virtual"
        with patch.object(datos, "TABLAS_METAS2027", nuevas):
            v = self.vista(self.abrir())
        self.assertEqual(v.fuentes["virtuales"][1].text(), "Supabase · otra_tabla_virtual")
        self.assertEqual(v.fuentes["capacitaciones"][1].text(), "Supabase · informe_capacitaciones")

    def test_cambiar_la_tabla_del_historico_cambia_la_fuente(self):
        import metas2027_datos as datos
        with patch.object(datos, "HISTORICO_TABLA", "historico_otro"):
            v = self.vista(self.abrir())
        self.assertEqual(v.fuentes["historico"][1].text(), "Supabase · historico_otro · copia fija, solo lectura")


# ---------------------------------------------------------------------------
# Tema y re-pintado (S14)
# ---------------------------------------------------------------------------
class TemaTest(ReglasBase):
    def test_oscuro_y_claro_usan_la_paleta_del_tema(self):
        for oscuro in (False, True):
            w = self.abrir(oscuro=oscuro)
            v = self.vista(w)
            self.assertEqual(v.oscuro, oscuro)
            self.assertEqual(v.paleta, modulo.paleta(oscuro))
            css = w.styleSheet()
            for nombre in ("M27ChipEstado", "M27Cuadricula", "M27Vineta"):
                self.assertIn(nombre, css)
            self.assertIn(modulo.paleta(oscuro)["fondo_tarjeta"], css)

    def test_el_texto_usa_el_color_del_tema(self):
        for oscuro in (False, True):
            w = self.abrir(oscuro=oscuro)
            p = modulo.paleta(oscuro)
            self.assertIn(f"QLabel#M27Vineta {{ color: {p['texto']}", w.styleSheet())

    def test_cambiar_de_tema_con_la_pestana_abierta_vuelve_a_pintarla(self):
        w = self.abrir()
        self.assertFalse(self.vista(w).oscuro)
        w.update_theme(True)
        self.assertIsInstance(self.vista(w), modulo.VistaReglas)
        self.assertTrue(self.vista(w).oscuro)

    def test_sobrevive_al_cambio_de_rol(self):
        w = self.abrir()
        w.actualizar_modo_facilitador(True)
        self.assertEqual(w.pestana_actual(), "reglas")
        self.assertIsInstance(self.vista(w), modulo.VistaReglas)
        w.actualizar_modo_facilitador(False)
        self.assertIsInstance(self.vista(w), modulo.VistaReglas)


# ---------------------------------------------------------------------------
# PRESERVE: lo que ya existía sigue igual
# ---------------------------------------------------------------------------
class PreserveTest(ReglasBase):
    def test_pestanas_por_rol_siguen_igual(self):
        self.assertEqual(self.nombres(self.crear()), base.DINAMIZADOR)
        self.assertEqual(self.nombres(self.crear(guerrero=True)), base.GUERRERO)

    def test_las_otras_pestanas_del_guerrero_siguen_pintando_sus_vistas(self):
        w = self.crear(guerrero=True)
        w.refrescar()
        w.seleccionar_pestana("nac")
        self.nacional.instancias[-1].entregar(SimpleNamespace(infoplazas=base.CATALOGO, registros={}, periodos=[]), "")
        self.assertIsInstance(w.pagina("nac").cuerpo(), modulo.VistaNacional)
        w.seleccionar_pestana("acu")
        self.assertIsInstance(w.pagina("acu").cuerpo(), modulo.VistaAcumulado)
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar(hist.nacional(5), "")
        self.assertIsInstance(w.pagina("hist").cuerpo(), modulo.VistaHistorico)

    def test_las_pestanas_del_dinamizador_siguen_pintando_sus_vistas(self):
        w = self.crear()
        w.refrescar()
        self.infoplaza.instancias[-1].entregar(base.REMOTO, "")
        self.assertIsInstance(w.pagina("mes").cuerpo(), modulo.VistaCumplimiento)
        w.seleccionar_pestana("acu")
        self.assertIsInstance(w.pagina("acu").cuerpo(), modulo.VistaAcumuladoPropio)
        w.seleccionar_pestana("hist")
        self.historico.instancias[-1].entregar([hist.propia()], "")
        self.assertIsInstance(w.pagina("hist").cuerpo(), modulo.VistaHistorico)

    def test_ir_y_volver_de_reglas_no_pide_descargas(self):
        w = self.crear()
        w.refrescar()
        w.seleccionar_pestana("mes")
        antes = self.sin_cargas()
        w.seleccionar_pestana("reglas")
        w.seleccionar_pestana("mes")
        self.assertEqual(self.sin_cargas(), antes)

    def test_el_aviso_del_encabezado_sigue_igual(self):
        w = self.abrir()
        self.assertEqual(w.lbl_aviso.text(), evaluacion.AVISO_MAXIMO)


if __name__ == "__main__":
    unittest.main()
