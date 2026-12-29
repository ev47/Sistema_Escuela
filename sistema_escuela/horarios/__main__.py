"""Interfaz de terminal para ejecutar y verificar la misma API en cualquier motor."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import crear_repositorio
from .dominio import Asignacion, Bloque
from .ejemplo import demostrar
from .repository import HorarioRepository
from .servicio import ServicioHorarios


def leer_lote(ruta: Path) -> tuple[Asignacion, ...]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    if not isinstance(datos, list):
        raise TypeError("El archivo debe contener una lista de asignaciones.")
    lote = []
    for numero, fila in enumerate(datos, 1):
        if not isinstance(fila, dict):
            raise TypeError(f"Se esperaba un objeto JSON en la fila {numero}.")
        try:
            campos = dict(fila)
            bloque = Bloque(**campos.pop("bloque"))
            lote.append(Asignacion(**campos, bloque=bloque))
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"Formato incorrecto en la fila {numero}. {exc}") from exc
    return tuple(lote)


def mostrar(repo: HorarioRepository) -> None:
    with repo.transaccion(escritura=False):
        docentes = repo.listar_docentes()
        grupos = repo.listar_grupos()
        materias = repo.listar_materias()
        for i, d in docentes.items():
            print(f"Docente {i} · {d.nombre} · materias {sorted(d.especialidades)}")
        for i, m in materias.items():
            print(f"Materia {i} · {m}")
        for i, g in grupos.items():
            print(f"Grupo {i} · {g.nombre} · jornada {g.jornada_id}")
        for i, j in repo.listar_jornadas().items():
            print(
                f"Jornada {i} · {j.turno} · minutos {j.inicio_min} a {j.fin_min} · "
                f"receso {j.receso_inicio_min} a {j.receso_fin_min}"
            )
        for b in sorted(
            repo.listar_bloques(), key=lambda x: (x.jornada_id, x.inicio_min, x.fin_min)
        ):
            print(f"Bloque {b.jornada_id} · {b} · minutos {b.inicio_min} a {b.fin_min}")
        for a in sorted(repo.listar_asignaciones(), key=lambda x: (x.dia, x.bloque.inicio_min)):
            print(
                f"Día {a.dia} · {a.bloque} · {grupos[a.grupo_id].nombre} · "
                f"{materias[a.materia_id]} · {docentes[a.docente_id].nombre}"
            )
        for v in repo.listar_validaciones():
            estado = "aceptado" if v.aceptado else "rechazado"
            print(f"Lote {v.auditoria_id} · {v.fecha_utc} · {estado} · {v.cantidad} propuestas")
            for e in v.errores:
                print(f"  · {e}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Gestión de horarios escolares")
    acciones = parser.add_subparsers(dest="accion", required=True)
    acciones.add_parser("inicializar", help="Instalar el esquema una vez en una base vacía")
    acciones.add_parser("demo", help="Cargar datos ficticios en tablas vacías y probar dos lotes")
    acciones.add_parser("ver", help="Consultar catálogos, horario y auditorías")
    for accion in ("validar", "guardar"):
        acciones.add_parser(accion, help=f"{accion.capitalize()} un lote JSON").add_argument(
            "archivo", type=Path
        )
    args = parser.parse_args()
    repo = crear_repositorio()
    try:
        if args.accion == "inicializar":
            repo.inicializar()
            print(f"Esquema instalado en {repo.motor}.")
        elif args.accion == "demo":
            demostrar(repo)
        elif args.accion == "ver":
            mostrar(repo)
        else:
            lote = leer_lote(args.archivo)
            servicio = ServicioHorarios(repo)
            resultado = (
                servicio.guardar_lote(lote)
                if args.accion == "guardar"
                else servicio.validar_lote(lote)
            )
            if resultado.auditoria_id is not None:
                print(f"Auditoría {resultado.auditoria_id}.")
            if not resultado.aceptado:
                print("Lote rechazado. No se insertaron clases.")
                for e in resultado.errores:
                    print(f"  · {e}")
                return 1
            print("Lote guardado." if args.accion == "guardar" else "Lote válido, sin guardar.")
        return 0
    finally:
        repo.cerrar()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, TypeError, OSError, ImportError) as error:
        raise SystemExit(str(error)) from None
