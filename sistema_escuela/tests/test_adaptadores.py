"""Pruebas de configuración y del contrato DB-API de Oracle sin requerir un servidor."""

from __future__ import annotations

import re
import secrets
import sqlite3
import sys
import unittest
from unittest.mock import MagicMock, patch

from horarios import Asignacion, Bloque, ResultadoValidacion
from horarios.adaptadores import OracleRepository, PostgreSQLRepository, SQLiteRepository
from horarios.config import crear_repositorio


class ConfiguracionTest(unittest.TestCase):
    def test_oracle_es_predeterminado_y_no_hay_credenciales_implicitas(self):
        with self.assertRaisesRegex(ValueError, "ORACLE_USER"):
            crear_repositorio({})
        with self.assertRaisesRegex(ValueError, "ORACLE_PASSWORD"):
            crear_repositorio({"ORACLE_USER": "solo-prueba"})
        with self.assertRaisesRegex(ValueError, "PGHOST"):
            crear_repositorio({"DB_ENGINE": "postgres"})
        with self.assertRaisesRegex(ValueError, "DB_ENGINE"):
            crear_repositorio({"DB_ENGINE": "otro"})

    def test_fabrica_oracle_transmite_parametros_sin_interpolarlos(self):
        driver = MagicMock()
        env = {k: secrets.token_hex(12) for k in ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN")}
        with patch.dict(sys.modules, {"oracledb": driver}):
            repo = crear_repositorio(env)
        self.assertIsInstance(repo, OracleRepository)
        driver.connect.assert_called_once_with(
            user=env["ORACLE_USER"], password=env["ORACLE_PASSWORD"], dsn=env["ORACLE_DSN"]
        )
        self.assertIs(driver.connect.return_value.autocommit, False)

    def test_postgres_marcadores_y_retorno(self):
        conexion = MagicMock()
        repo = PostgreSQLRepository(conexion)
        cursor = conexion.cursor.return_value
        cursor.fetchone.return_value = (7,)
        with repo.transaccion():
            self.assertEqual(repo.crear_materia("Inglés"), 7)
        cursor.execute.assert_called_with(
            "INSERT INTO materias (nombre) VALUES (%(p_nombre)s) RETURNING id",
            {"p_nombre": "Inglés"},
        )

    def test_fks_y_checks_sqlite_sin_servicio(self):
        conexion = sqlite3.connect(":memory:")
        self.addCleanup(conexion.close)
        repo = SQLiteRepository(conexion)
        repo.inicializar()
        for inicio, duracion in ((540, 19), (540, 21), (710, 20)):
            with (
                self.subTest(inicio=inicio, duracion=duracion),
                self.assertRaises(sqlite3.IntegrityError),
            ):
                with repo.transaccion():
                    conexion.execute(
                        "INSERT INTO jornadas_config "
                        "(turno, inicio_min, fin_min, receso_inicio_min, receso_min) "
                        "VALUES ('MATUTINA', 420, 720, ?, ?)",
                        (inicio, duracion),
                    )
        self.assertEqual(conexion.execute("PRAGMA foreign_keys").fetchone(), (1,))
        self.assertEqual(conexion.execute("PRAGMA foreign_key_check").fetchall(), [])


class OracleContratoTest(unittest.TestCase):
    def setUp(self):
        self.conexion = MagicMock()
        self.cur = self.conexion.cursor.return_value
        self.cur.__enter__.return_value = self.cur
        self.cur.var.return_value.getvalue.return_value = [15]
        self.repo = OracleRepository(self.conexion)
        self.a = Asignacion(11, 12, 13, 1, Bloque(14, 420, 480))

    def test_oracle_returning_y_valor_fuera_del_sql(self):
        nombre = "L'italiano"
        with self.repo.transaccion():
            self.assertEqual(self.repo.crear_materia(nombre), 15)
        sql, binds = self.cur.execute.call_args.args
        self.assertNotIn(nombre, sql)
        self.assertIn("RETURNING id INTO :p_id_nuevo", sql)
        self.assertEqual(binds["p_nombre"], nombre)
        self.assertIs(binds["p_id_nuevo"], self.cur.var.return_value)
        self.assertEqual(set(re.findall(r":(p_\w+)", sql)), set(binds))
        self.conexion.commit.assert_called_once()
        self.conexion.rollback.assert_not_called()

    def test_oracle_bloqueos_ordenados_antes_de_escribir(self):
        with self.repo.transaccion():
            self.repo.bloquear_agendas({11, 7}, {13, 5})
            self.repo.insertar_asignaciones((self.a,), 15)
        lecturas = [llamada.args for llamada in self.cur.execute.call_args_list]
        self.assertIn("READ COMMITTED", lecturas[0][0])
        self.assertTrue(all("FOR UPDATE" in fila[0] for fila in lecturas[1:]))
        self.assertEqual([b["p_id"] for _, b in lecturas[1:]], [7, 11, 5, 13])
        sql, filas = self.cur.executemany.call_args.args
        self.assertEqual(set(re.findall(r":(p_\w+)", sql)), set(filas[0]))
        self.assertEqual(filas[0]["p_aud"], 15)
        self.assertEqual(filas[0]["p_inicio"], 420)

    def test_oracle_error_de_lote_hace_rollback(self):
        self.cur.executemany.side_effect = RuntimeError("Fallo de escritura simulado")
        with self.assertRaises(RuntimeError), self.repo.transaccion():
            self.repo.insertar_asignaciones((self.a,), 15)
        self.conexion.rollback.assert_called_once()
        self.conexion.commit.assert_not_called()

    def test_oracle_clob_y_fecha(self):
        driver = MagicMock()
        with patch.dict(sys.modules, {"oracledb": driver}), self.repo.transaccion():
            resultado = self.repo.registrar_validacion(ResultadoValidacion(1, ("Día inválido",)))
        self.cur.setinputsizes.assert_called_once_with(
            p_fecha=driver.DB_TYPE_TIMESTAMP, p_errores=driver.DB_TYPE_CLOB
        )
        params = self.cur.execute.call_args.args[1]
        clob = MagicMock()
        clob.read.return_value = params["p_errores"]
        self.cur.__iter__.return_value = [(15, params["p_fecha"], "RECHAZADO", 1, clob)]
        with self.repo.transaccion(escritura=False):
            self.assertEqual(self.repo.listar_validaciones(), (resultado,))
        clob.read.assert_called_once()
