"""Horarios escolares con persistencia intercambiable."""

from .dominio import Asignacion, Bloque, Docente, Grupo, JornadaConfig, ResultadoValidacion
from .repository import HorarioRepository
from .servicio import ServicioHorarios

__all__ = [
    "Asignacion",
    "Bloque",
    "Docente",
    "Grupo",
    "HorarioRepository",
    "JornadaConfig",
    "ResultadoValidacion",
    "ServicioHorarios",
]
