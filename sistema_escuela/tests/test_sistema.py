"""Contrato compartido. SQLite por defecto. PostgreSQL usa un esquema temporal propio."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from horarios import (
    Asignacion,
    Bloque,
    Grupo,
    JornadaConfig,
    ResultadoValidacion,
    ServicioHorarios,
)
from horarios.config import crear_repositorio
from horarios.ejemplo import cargar_ejemplo


class SistemaTest(unittest.TestCase):
    def setUp(self):
        if os.environ.get("PRUEBAS_POSTGRES") == "1":
            import psycopg
            from psycopg import sql

            self.env = dict(os.environ, DB_ENGINE="postgres")
            self.integridad = psycopg.IntegrityError
            # Crear y retirar exclusivamente el esquema aleatorio de la prueba.
            esquema = "test_horarios_" + uuid.uuid4().hex
            admin = psycopg.connect(autocommit=True)
            self.addCleanup(admin.close)
            nombre = sql.Identifier(esquema)
            admin.execute(sql.SQL("CREATE SCHEMA {}").format(nombre))
            self.addCleanup(admin.execute, sql.SQL("DROP SCHEMA {} CASCADE").format(nombre))
            opciones = patch.dict(os.environ, {"PGOPTIONS": f"-c search_path={esquema}"})
            opciones.start()
            self.addCleanup(opciones.stop)
        else:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.env = {"DB_ENGINE": "sqlite", "SQLITE_PATH": str(Path(tmp.name) / "test.db")}
            self.integridad = sqlite3.IntegrityError

        self.repo = crear_repositorio(self.env)
        self.addCleanup(self.repo.cerrar)
        self.repo.inicializar()
        self.servicio = ServicioHorarios(self.repo)
        self.primera, self.segunda, self.tarde = cargar_ejemplo(self.repo)
        self.manana = self.primera.bloque.jornada_id
        with self.repo.transaccion():
            self.otro = self.repo.crear_grupo(Grupo("7B", self.manana))
            self.parcial = Bloque(self.manana, 450, 510)
            self.repo.crear_bloque(self.parcial)
            self.repo.crear_bloque(Bloque(self.manana, 420, 450))

    def leer(self):
        with self.repo.transaccion(escritura=False):
            return self.repo.listar_asignaciones(), self.repo.listar_validaciones()

    def test_ida_y_vuelta_y_visibilidad_entre_conexiones(self):
        lote = (self.primera, self.segunda, self.tarde)
        res = self.servicio.guardar_lote(iter(lote))
        self.assertTrue(res.aceptado)
        otro = crear_repositorio(self.env)
        self.addCleanup(otro.cerrar)
        with otro.transaccion(escritura=False):
            self.assertEqual(otro.listar_asignaciones(res.auditoria_id), lote)
            self.assertEqual(otro.listar_validaciones(), (res,))
            self.assertEqual(len(otro.listar_docentes()), 2)
            self.assertEqual(len(otro.listar_materias()), 2)
            self.assertEqual(len(otro.listar_grupos()), 3)
            self.assertEqual(len(otro.listar_jornadas()), 2)
            self.assertEqual(len(otro.listar_bloques()), 10)
            self.assertEqual(otro.listar_asignaciones(99999), ())

    def test_nombre_con_comillas_y_docente_sin_especialidades(self):
        nombre = "D'Ávila & 'SELECT'"
        with self.repo.transaccion():
            d = self.repo.crear_docente(nombre, [])
            self.assertEqual(self.repo.listar_docentes()[d].especialidades, frozenset())
            self.repo.agregar_especialidad(d, self.primera.materia_id)
            self.assertEqual(self.repo.listar_docentes()[d].nombre, nombre)
        self.assertTrue(self.servicio.guardar_lote([replace(self.primera, docente_id=d)]).aceptado)

    def test_previsualizar_no_modifica_ni_reserva(self):
        self.assertTrue(self.servicio.validar_lote([self.primera]).aceptado)
        self.assertFalse(self.servicio.validar_lote([self.primera] * 2).aceptado)
        self.assertEqual(self.leer(), ((), ()))
        self.assertTrue(self.servicio.guardar_lote([self.primera]).aceptado)
        self.assertFalse(self.servicio.guardar_lote([self.primera]).aceptado)

    def test_lote_vacio_y_rechazo_auditado_sin_clases(self):
        vacio = self.servicio.guardar_lote([])
        duplicada = self.servicio.guardar_lote([self.primera] * 2)
        self.assertFalse(vacio.aceptado)
        self.assertFalse(duplicada.aceptado)
        self.assertEqual(self.leer(), ((), (vacio, duplicada)))

    def test_solapamiento_parcial_docente_en_otro_grupo(self):
        self.servicio.guardar_lote([self.primera])
        propuesta = replace(self.primera, grupo_id=self.otro, bloque=self.parcial)
        r = self.servicio.guardar_lote([self.tarde, propuesta])
        self.assertEqual(len(r.errores), 1)
        self.assertIn("docente", r.errores[0])
        self.assertEqual(self.leer()[0], (self.primera,))

    def test_solapamiento_parcial_grupo_entre_filas(self):
        otra = replace(self.segunda, bloque=self.parcial)
        r = self.servicio.guardar_lote([self.primera, otra])
        self.assertEqual(len(r.errores), 1)
        self.assertIn("grupo", r.errores[0])
        self.assertEqual(self.leer()[0], ())

    def test_adyacencia_receso_y_otro_dia(self):
        desde_fin = replace(self.primera, bloque=Bloque(self.manana, 560, 620))
        r = self.servicio.guardar_lote(
            [self.primera, self.segunda, desde_fin, replace(self.primera, dia=2)]
        )
        self.assertTrue(r.aceptado, r.errores)
        for ini, fin in ((539, 540 + 1), (540, 560), (559, 620), (510, 610)):
            b = Bloque(self.manana, ini, fin)
            with self.subTest(ini=ini, fin=fin):
                r = self.servicio.guardar_lote([replace(self.primera, dia=3, bloque=b)])
                self.assertIn("receso de 20", r.errores[0])
                with self.assertRaisesRegex(ValueError, "receso"):
                    with self.repo.transaccion():
                        self.repo.crear_bloque(b)

    def test_materia_jornada_ventanas_y_referencias(self):
        for cambios, texto in [
            ({"materia_id": self.segunda.materia_id}, "especialidad"),
            ({"grupo_id": self.tarde.grupo_id}, "jornada del grupo"),
            ({"dia": 0}, "día"),
            ({"dia": 8}, "día"),
            ({"docente_id": 99999}, "No existe el docente"),
            ({"materia_id": 99999}, "No existe la materia"),
            ({"grupo_id": 99999}, "No existe el grupo"),
            ({"bloque": Bloque(self.manana, 419, 480)}, "fuera de la jornada"),
            ({"bloque": Bloque(self.manana, 680, 721)}, "fuera de la jornada"),
            ({"bloque": Bloque(self.manana, 420, 420)}, "inválido"),
            ({"bloque": Bloque(self.manana, 430, 435)}, "no está configurado"),
            ({"bloque": Bloque(99999, 430, 435)}, "No existe la jornada"),
        ]:
            with self.subTest(cambios=cambios):
                r = self.servicio.validar_lote([replace(self.primera, **cambios)])
                self.assertIn(texto, " ".join(r.errores))

    def test_36_h_exactas_en_dos_jornadas_y_un_minuto_de_exceso(self):
        with self.repo.transaccion():
            bloques = sorted(
                [b for b in self.repo.listar_bloques() if b.duracion == 60 and b != self.parcial],
                key=lambda b: b.inicio_min,
            )
            extra = Bloque(self.manana, 680, 681)
            self.repo.crear_bloque(extra)
        clases = [
            replace(self.primera if b.jornada_id == self.manana else self.tarde, dia=dia, bloque=b)
            for dia in range(1, 6)
            for b in bloques
        ]
        self.assertEqual(len(clases), 40)
        self.assertTrue(self.servicio.guardar_lote(clases[:32]).aceptado)
        self.assertTrue(self.servicio.guardar_lote(clases[32:36]).aceptado)
        rechazo = self.servicio.guardar_lote([replace(self.primera, dia=5, bloque=extra)])
        self.assertIn("36 h 01 min", rechazo.errores[0])
        self.assertEqual(len(self.leer()[0]), 36)

    def test_rollback_real_por_fallo_de_la_segunda_insercion(self):
        original = self.repo.insertar_asignaciones

        def forzar_duplicado(lote, auditoria_id):
            # Después de la validación se fuerza una colisión real de UNIQUE en BD.
            original((lote[0], lote[0]), auditoria_id)

        with patch.object(self.repo, "insertar_asignaciones", forzar_duplicado):
            with self.assertRaises(self.integridad):
                self.servicio.guardar_lote([self.primera, self.segunda])
        self.assertEqual(self.leer(), ((), ()))
        self.assertTrue(self.servicio.guardar_lote([self.primera]).aceptado)

    def test_restricciones_en_bd_incluso_sin_servicio(self):
        self.servicio.guardar_lote([self.primera])
        for caso, propuesta in [
            (
                "docente",
                replace(self.primera, grupo_id=self.otro, bloque=Bloque(self.manana, 420, 450)),
            ),
            ("grupo", replace(self.segunda, bloque=self.primera.bloque)),
            ("especialidad", replace(self.segunda, materia_id=self.primera.materia_id)),
            ("dia", replace(self.segunda, dia=9)),
            ("bloque", replace(self.segunda, bloque=Bloque(self.manana, 480, 539))),
            ("grupo-jornada", replace(self.tarde, grupo_id=self.primera.grupo_id)),
        ]:
            with self.subTest(caso=caso), self.assertRaises(self.integridad):
                with self.repo.transaccion():
                    audit = self.repo.registrar_validacion(ResultadoValidacion(1, ()))
                    self.repo.insertar_asignaciones((propuesta,), audit.auditoria_id)
        clases, auditorias = self.leer()
        self.assertEqual(clases, (self.primera,))
        self.assertEqual(len(auditorias), 1)

    def test_concurrencia_dos_inicios_distintos_un_docente(self):
        self._concurrencia(replace(self.primera, grupo_id=self.otro, bloque=self.parcial))

    def test_concurrencia_dos_inicios_distintos_un_grupo(self):
        self._concurrencia(replace(self.segunda, bloque=self.parcial))

    def _concurrencia(self, competidora: Asignacion):
        salida = Barrier(2, timeout=10)

        def escribir(a):
            repo = crear_repositorio(self.env)
            try:
                salida.wait()
                return ServicioHorarios(repo).guardar_lote([a])
            finally:
                repo.cerrar()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(escribir, [self.primera, competidora]))
        self.assertEqual(sum(r.aceptado for r in resultados), 1)
        self.assertIn("Solapamiento", str(resultados))
        clases, auditorias = self.leer()
        self.assertEqual((len(clases), len(auditorias)), (1, 2))

    def test_lectura_y_limites_de_transaccion(self):
        with self.assertRaises(RuntimeError):
            self.repo.listar_materias()
        with self.repo.transaccion(escritura=False):
            with self.assertRaises(RuntimeError):
                self.repo.crear_materia("Prueba")
            with self.assertRaises(RuntimeError):
                with self.repo.transaccion():
                    pass

    def test_errores_de_auditoria_largos_y_unicode(self):
        resultado = self.servicio.guardar_lote([replace(self.primera, dia=8)] * 1000)
        self.assertGreater(len(str(resultado.errores)), 32767)
        self.assertEqual(self.leer(), ((), (resultado,)))

    def test_receso_y_ventana_invalidos_en_python(self):
        with self.assertRaisesRegex(ValueError, "20 minutos"):
            JornadaConfig("MATUTINA", 420, 720, 540, 10)
        with self.assertRaisesRegex(ValueError, "dentro"):
            JornadaConfig("VESPERTINA", 780, 1080, 1070)
