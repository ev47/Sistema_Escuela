"""Consultas compartidas por los tres adaptadores DB-API 2.0."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .dominio import (
    Asignacion,
    Bloque,
    Docente,
    Grupo,
    JornadaConfig,
    ResultadoValidacion,
    error_bloque,
)

SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _nombre(valor: str) -> str:
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= 120:
        raise ValueError("Se requiere un nombre de 1 a 120 caracteres.")
    return valor.strip()


class SQLRepository(ABC):
    """Una conexión por instancia. Los valores siempre viajan como parámetros."""

    motor: str

    def __init__(self, conexion: Any):
        self._conexion = conexion
        self._activa = False
        self._escritura = False

    def cerrar(self) -> None:
        self._conexion.close()

    @abstractmethod
    def _iniciar(self, escritura: bool) -> None:
        """Aplica el modo de transacción del adaptador."""

    @contextmanager
    def transaccion(self, *, escritura: bool = True) -> Iterator[None]:
        if self._activa:
            raise RuntimeError("Se intentó abrir una transacción anidada.")
        self._activa = True
        self._escritura = escritura
        try:
            self._iniciar(escritura)
            yield
            self._conexion.commit()
        except BaseException:
            self._conexion.rollback()
            raise
        finally:
            self._activa = self._escritura = False

    def _comprobar(self, *, escritura: bool = False) -> None:
        if not self._activa:
            raise RuntimeError("Abrí una transacción antes de usar el repositorio.")
        if escritura and not self._escritura:
            raise RuntimeError("Esta transacción es de solo lectura.")

    def inicializar(self) -> None:
        """Instalación única, separada del DML. Los scripts solo contienen SQL simple."""
        archivo = SQL_DIR / f"{self.motor}.sql"
        lineas = archivo.read_text(encoding="utf-8").splitlines()
        script = "\n".join(linea for linea in lineas if not linea.lstrip().startswith("--"))
        with self.transaccion(), closing(self._conexion.cursor()) as cur:
            for sentencia in script.split(";"):
                if sentencia.strip():
                    cur.execute(sentencia.strip())

    def _sql(self, consulta: str) -> str:
        return consulta

    def _filas(self, consulta: str, **params: Any) -> list[tuple]:
        self._comprobar()
        with closing(self._conexion.cursor()) as cur:
            if params:
                cur.execute(self._sql(consulta), params)
            else:
                cur.execute(consulta)
            return cur.fetchall()

    def _escribir(self, consulta: str, **params: Any) -> None:
        self._comprobar(escritura=True)
        with closing(self._conexion.cursor()) as cur:
            cur.execute(self._sql(consulta), params)

    def _crear(self, consulta: str, **params: Any) -> int:
        self._comprobar(escritura=True)
        with closing(self._conexion.cursor()) as cur:
            return self._insertar_id(cur, self._sql(consulta), params)

    @abstractmethod
    def _insertar_id(self, cur: Any, consulta: str, params: dict) -> int:
        """Devuelve la identidad creada en el mismo INSERT."""

    def bloquear_agendas(self, docentes: set[int], grupos: set[int]) -> None:
        # Orden global de toma de locks. Tras esperar, otra sentencia en READ
        # COMMITTED ve las asignaciones que confirmó el escritor anterior.
        self._comprobar(escritura=True)
        for identificador in sorted(docentes):
            self._filas("SELECT id FROM docentes WHERE id = :p_id FOR UPDATE", p_id=identificador)
        for identificador in sorted(grupos):
            self._filas("SELECT id FROM grupos WHERE id = :p_id FOR UPDATE", p_id=identificador)

    def crear_materia(self, nombre: str) -> int:
        return self._crear(
            "INSERT INTO materias (nombre) VALUES (:p_nombre)", p_nombre=_nombre(nombre)
        )

    def listar_materias(self) -> dict[int, str]:
        return dict(self._filas("SELECT id, nombre FROM materias ORDER BY id"))

    def crear_docente(self, nombre: str, especialidades: Iterable[int]) -> int:
        docente_id = self._crear(
            "INSERT INTO docentes (nombre) VALUES (:p_nombre)", p_nombre=_nombre(nombre)
        )
        for materia_id in sorted(set(especialidades)):
            self.agregar_especialidad(docente_id, materia_id)
        return docente_id

    def agregar_especialidad(self, docente_id: int, materia_id: int) -> None:
        self._escribir(
            "INSERT INTO especialidades_docente (docente_id, materia_id) "
            "VALUES (:p_docente, :p_materia)",
            p_docente=docente_id,
            p_materia=materia_id,
        )

    def listar_docentes(self) -> dict[int, Docente]:
        filas = self._filas(
            "SELECT d.id, d.nombre, e.materia_id FROM docentes d "
            "LEFT JOIN especialidades_docente e ON e.docente_id = d.id ORDER BY d.id"
        )
        nombres: dict[int, str] = {}
        materias: dict[int, set[int]] = defaultdict(set)
        for clave, nombre, materia in filas:
            nombres[clave] = nombre
            if materia is not None:
                materias[clave].add(materia)
        return {k: Docente(n, frozenset(materias[k])) for k, n in nombres.items()}

    def crear_grupo(self, grupo: Grupo) -> int:
        return self._crear(
            "INSERT INTO grupos (nombre, jornada_id) VALUES (:p_nombre, :p_jornada)",
            p_nombre=_nombre(grupo.nombre),
            p_jornada=grupo.jornada_id,
        )

    def listar_grupos(self) -> dict[int, Grupo]:
        filas = self._filas("SELECT id, nombre, jornada_id FROM grupos ORDER BY id")
        return {i: Grupo(n, j) for i, n, j in filas}

    def crear_jornada(self, config: JornadaConfig) -> int:
        return self._crear(
            "INSERT INTO jornadas_config (turno, inicio_min, fin_min, receso_inicio_min, receso_min) "
            "VALUES (:p_turno, :p_inicio, :p_fin, :p_receso, :p_duracion)",
            p_turno=config.turno,
            p_inicio=config.inicio_min,
            p_fin=config.fin_min,
            p_receso=config.receso_inicio_min,
            p_duracion=config.receso_min,
        )

    def listar_jornadas(self) -> dict[int, JornadaConfig]:
        filas = self._filas(
            "SELECT id, turno, inicio_min, fin_min, receso_inicio_min, receso_min "
            "FROM jornadas_config ORDER BY id"
        )
        return {clave: JornadaConfig(*datos) for clave, *datos in filas}

    def crear_bloque(self, bloque: Bloque) -> None:
        self._comprobar(escritura=True)
        jornada = self.listar_jornadas().get(bloque.jornada_id)
        if jornada is None:
            raise ValueError(f"No existe la jornada {bloque.jornada_id}.")
        if error := error_bloque(bloque, jornada):
            raise ValueError(error)
        self._escribir(
            "INSERT INTO bloques_jornada (jornada_id, inicio_min, fin_min) "
            "VALUES (:p_jornada, :p_inicio, :p_fin)",
            p_jornada=bloque.jornada_id,
            p_inicio=bloque.inicio_min,
            p_fin=bloque.fin_min,
        )

    def listar_bloques(self) -> frozenset[Bloque]:
        filas = self._filas("SELECT jornada_id, inicio_min, fin_min FROM bloques_jornada")
        return frozenset(Bloque(*f) for f in filas)

    def insertar_asignaciones(self, lote: tuple[Asignacion, ...], auditoria_id: int) -> None:
        self._comprobar(escritura=True)
        if not lote:
            return
        consulta = (
            "INSERT INTO asignaciones (docente_id, materia_id, grupo_id, jornada_id, "
            "dia, inicio_min, fin_min, auditoria_id) VALUES "
            "(:p_docente, :p_materia, :p_grupo, :p_jornada, :p_dia, :p_inicio, :p_fin, :p_aud)"
        )
        params = [
            {
                "p_docente": a.docente_id,
                "p_materia": a.materia_id,
                "p_grupo": a.grupo_id,
                "p_jornada": a.bloque.jornada_id,
                "p_dia": a.dia,
                "p_inicio": a.bloque.inicio_min,
                "p_fin": a.bloque.fin_min,
                "p_aud": auditoria_id,
            }
            for a in lote
        ]
        with closing(self._conexion.cursor()) as cur:
            cur.executemany(self._sql(consulta), params)

    def listar_asignaciones(self, auditoria_id: int | None = None) -> tuple[Asignacion, ...]:
        sql = (
            "SELECT docente_id, materia_id, grupo_id, dia, jornada_id, inicio_min, fin_min "
            "FROM asignaciones"
        )
        params = {}
        if auditoria_id is not None:
            sql += " WHERE auditoria_id = :p_aud"
            params["p_aud"] = auditoria_id
        filas = self._filas(sql + " ORDER BY id", **params)
        return tuple(
            Asignacion(d, m, g, dia, Bloque(j, ini, fin)) for d, m, g, dia, j, ini, fin in filas
        )

    def _fecha_bd(self, fecha: datetime) -> datetime | str:
        return fecha.replace(tzinfo=None)  # TIMESTAMP sin zona, normalizado a UTC

    def registrar_validacion(self, resultado: ResultadoValidacion) -> ResultadoValidacion:
        ahora = datetime.now(timezone.utc)
        clave = self._crear(
            "INSERT INTO auditoria_validaciones (fecha_utc, estado, cantidad, errores_json) "
            "VALUES (:p_fecha, :p_estado, :p_cantidad, :p_errores)",
            p_fecha=self._fecha_bd(ahora),
            p_estado="ACEPTADO" if resultado.aceptado else "RECHAZADO",
            p_cantidad=resultado.cantidad,
            p_errores=json.dumps(resultado.errores, ensure_ascii=False),
        )
        return replace(resultado, auditoria_id=clave, fecha_utc=ahora)

    def listar_validaciones(self) -> tuple[ResultadoValidacion, ...]:
        self._comprobar()
        resultados = []
        with closing(self._conexion.cursor()) as cur:
            cur.execute(
                "SELECT id, fecha_utc, estado, cantidad, errores_json "
                "FROM auditoria_validaciones ORDER BY id"
            )
            for clave, fecha, estado, n, detalle in cur:
                if isinstance(fecha, str):
                    fecha = datetime.fromisoformat(fecha)
                if hasattr(detalle, "read"):  # Oracle CLOB dentro de la conexión
                    detalle = detalle.read()
                errores = tuple(json.loads(detalle))
                if (estado == "ACEPTADO") != (not errores):
                    raise ValueError(f"Estado incoherente en la auditoría {clave}.")
                resultados.append(
                    ResultadoValidacion(n, errores, clave, fecha.replace(tzinfo=timezone.utc))
                )
        return tuple(resultados)
