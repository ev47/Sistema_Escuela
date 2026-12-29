"""Casos de uso comunes a todos los motores."""

from __future__ import annotations

from collections.abc import Iterable

from .dominio import Asignacion, Horario, ResultadoValidacion, validar
from .repository import HorarioRepository


class ServicioHorarios:
    def __init__(self, repo: HorarioRepository):
        self.repo = repo

    def _leer_horario(self) -> Horario:
        return Horario(
            docentes=self.repo.listar_docentes(),
            materias=self.repo.listar_materias(),
            grupos=self.repo.listar_grupos(),
            jornadas=self.repo.listar_jornadas(),
            bloques=self.repo.listar_bloques(),
            asignaciones=self.repo.listar_asignaciones(),
        )

    def validar_lote(self, propuestas: Iterable[Asignacion]) -> ResultadoValidacion:
        """Vista previa sin cambios. Guardar siempre vuelve a validar bajo bloqueo."""
        lote = tuple(propuestas)
        with self.repo.transaccion(escritura=False):
            return validar(self._leer_horario(), lote)

    def guardar_lote(self, propuestas: Iterable[Asignacion]) -> ResultadoValidacion:
        lote = tuple(propuestas)
        with self.repo.transaccion():
            self.repo.bloquear_agendas({a.docente_id for a in lote}, {a.grupo_id for a in lote})
            resultado = validar(self._leer_horario(), lote)
            auditado = self.repo.registrar_validacion(resultado)
            if auditado.aceptado:
                if auditado.auditoria_id is None:
                    raise RuntimeError("La auditoría no devolvió un identificador.")
                self.repo.insertar_asignaciones(lote, auditado.auditoria_id)
            # Un rechazo de negocio confirma solo su motivo. Un fallo de BD
            # propaga la excepción y revierte TODO, incluida la auditoría.
        return auditado
