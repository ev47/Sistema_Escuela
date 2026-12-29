"""Prueba voluntaria con el motor configurado. Requiere las tablas instaladas y vacías.

Conserva el catálogo de ejemplo, tres clases y dos auditorías para facilitar su inspección.
No ejecuta DDL ni borra datos. Se ejecuta con python -m tests.verificar_motor.
"""

from dataclasses import replace

from horarios import ResultadoValidacion, ServicioHorarios
from horarios.config import crear_repositorio
from horarios.ejemplo import cargar_ejemplo


def comprobar(condicion: bool, mensaje: str) -> None:
    if not condicion:
        raise AssertionError(mensaje)


def main() -> None:
    repo = crear_repositorio()
    try:
        lote = cargar_ejemplo(repo)
        servicio = ServicioHorarios(repo)
        aceptado = servicio.guardar_lote(lote)
        comprobar(aceptado.aceptado, str(aceptado.errores))
        rechazado = servicio.guardar_lote([lote[0]])
        comprobar(not rechazado.aceptado, "Se aceptó una clase repetida.")

        # Forzar la segunda fila duplicada por debajo del servicio para probar
        # la restricción UNIQUE del motor y el rollback del lote completo.
        nueva = replace(lote[0], dia=2)
        try:
            with repo.transaccion():
                r = repo.registrar_validacion(ResultadoValidacion(2, ()))
                if r.auditoria_id is None:
                    raise AssertionError("La inserción no devolvió el ID de auditoría.")
                repo.insertar_asignaciones((nueva, nueva), r.auditoria_id)
                raise AssertionError("La BD permitió la duplicidad de horario.")
        except Exception as exc:
            if repo.motor == "oracle":
                duplicada = getattr(exc.args[0], "code", None) == 1  # ORA-00001
            elif repo.motor == "postgres":
                duplicada = getattr(exc, "sqlstate", None) == "23505"
            else:
                duplicada = "UNIQUE constraint failed" in str(exc)
            if not duplicada:
                raise

        with repo.transaccion(escritura=False):
            comprobar(repo.listar_asignaciones() == lote, "Se guardó una fila parcial.")
            comprobar(
                repo.listar_validaciones() == (aceptado, rechazado),
                "Las auditorías devueltas difieren de las confirmadas.",
            )
        print(f"{repo.motor} · prueba correcta · 3 clases · 2 auditorías · rollback comprobado")
    finally:
        repo.cerrar()


if __name__ == "__main__":
    main()
