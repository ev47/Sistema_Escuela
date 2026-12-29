"""Diferencias de dialecto y de los controladores. Sin reglas de horario."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime
from typing import Any

from .sql_repository import SQLRepository


class OracleRepository(SQLRepository):
    motor = "oracle"

    def __init__(self, conexion: Any):
        super().__init__(conexion)
        conexion.autocommit = False

    def _iniciar(self, escritura: bool) -> None:
        with self._conexion.cursor() as cur:
            cur.execute(
                "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
                if escritura
                else "SET TRANSACTION READ ONLY"
            )

    def _insertar_id(self, cur: Any, consulta: str, params: dict) -> int:
        if "p_errores" in params:
            import oracledb

            # Conservar las fracciones de segundo y aceptar informes largos.
            cur.setinputsizes(p_fecha=oracledb.DB_TYPE_TIMESTAMP, p_errores=oracledb.DB_TYPE_CLOB)
        salida = cur.var(int)
        cur.execute(consulta + " RETURNING id INTO :p_id_nuevo", {**params, "p_id_nuevo": salida})
        return int(salida.getvalue()[0])  # DML RETURNING devuelve una lista


class PostgreSQLRepository(SQLRepository):
    motor = "postgres"

    def __init__(self, conexion: Any):
        super().__init__(conexion)
        conexion.autocommit = False

    def _iniciar(self, escritura: bool) -> None:
        with self._conexion.cursor() as cur:
            cur.execute(
                "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
                if escritura
                else "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
            )

    def _sql(self, consulta: str) -> str:
        # Solo se traducen los marcadores internos :p_... del SQL fijo.
        return re.sub(r"(?<!:):(p_[a-z_]+)\b", r"%(\1)s", consulta)

    def _insertar_id(self, cur: Any, consulta: str, params: dict) -> int:
        cur.execute(consulta + " RETURNING id", params)
        return int(cur.fetchone()[0])


class SQLiteRepository(SQLRepository):
    motor = "sqlite"

    def __init__(self, conexion: sqlite3.Connection):
        if conexion.in_transaction:
            raise ValueError("Se necesita una conexión SQLite sin transacción activa.")
        super().__init__(conexion)
        # BEGIN explícito, también en Python 3.12 y posteriores.
        if hasattr(sqlite3, "LEGACY_TRANSACTION_CONTROL"):
            conexion.autocommit = sqlite3.LEGACY_TRANSACTION_CONTROL
        conexion.isolation_level = None
        conexion.execute("PRAGMA foreign_keys = ON").close()
        if conexion.execute("PRAGMA foreign_keys").fetchone() != (1,):
            raise RuntimeError("No se pudo activar la integridad referencial en SQLite.")

    def _iniciar(self, escritura: bool) -> None:
        self._conexion.execute("BEGIN IMMEDIATE" if escritura else "BEGIN").close()

    def bloquear_agendas(self, docentes: set[int], grupos: set[int]) -> None:
        # BEGIN IMMEDIATE reservó la escritura antes de leer los horarios.
        self._comprobar(escritura=True)

    def _insertar_id(self, cur: sqlite3.Cursor, consulta: str, params: dict) -> int:
        cur.execute(consulta, params)
        if cur.lastrowid is None:
            raise RuntimeError("SQLite no devolvió la identidad de la fila insertada.")
        return cur.lastrowid

    def _fecha_bd(self, fecha: datetime) -> str:
        return fecha.replace(tzinfo=None).isoformat(timespec="microseconds")
