"""Punto de composición. Solo importa el driver del motor elegido."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Mapping

from .adaptadores import OracleRepository, PostgreSQLRepository, SQLiteRepository
from .sql_repository import SQLRepository


def crear_repositorio(entorno: Mapping[str, str] | None = None) -> SQLRepository:
    env = os.environ if entorno is None else entorno
    motor = env.get("DB_ENGINE", "oracle").strip().lower()

    def requerida(clave: str) -> str:
        valor = env.get(clave)
        if not valor or not valor.strip():
            raise ValueError(f"Falta definir {clave} para {motor}.")
        return valor

    if motor == "oracle":
        usuario = requerida("ORACLE_USER")
        clave = requerida("ORACLE_PASSWORD")
        dsn = requerida("ORACLE_DSN")
        import oracledb

        return OracleRepository(oracledb.connect(user=usuario, password=clave, dsn=dsn))

    if motor == "postgres":
        host = requerida("PGHOST")
        base = requerida("PGDATABASE")
        usuario = requerida("PGUSER")
        clave = requerida("PGPASSWORD")
        import psycopg

        return PostgreSQLRepository(
            psycopg.connect(
                host=host, dbname=base, user=usuario, password=clave, port=env.get("PGPORT") or None
            )
        )

    if motor == "sqlite":
        ruta = env.get("SQLITE_PATH", "horarios.sqlite3")
        if not ruta.strip():
            raise ValueError("SQLITE_PATH no puede estar vacío.")
        return SQLiteRepository(sqlite3.connect(ruta, timeout=15, isolation_level=None))

    raise ValueError("DB_ENGINE debe ser oracle, postgres o sqlite.")
