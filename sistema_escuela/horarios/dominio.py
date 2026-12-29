"""Modelo semanal. Todos los intervalos son [inicio, fin) en minutos locales."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

MAX_MINUTOS_SEMANA = 36 * 60
RECESO_MIN = 20
TURNOS = ("MATUTINA", "VESPERTINA")


def hhmm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


def se_cruzan(inicio: int, fin: int, otro_inicio: int, otro_fin: int) -> bool:
    return inicio < otro_fin and otro_inicio < fin


@dataclass(frozen=True)
class Docente:
    nombre: str
    especialidades: frozenset[int]  # IDs de materias


@dataclass(frozen=True)
class Grupo:
    nombre: str
    jornada_id: int


@dataclass(frozen=True)
class JornadaConfig:
    turno: str
    inicio_min: int
    fin_min: int
    receso_inicio_min: int
    receso_min: int = RECESO_MIN

    def __post_init__(self) -> None:
        if self.turno not in TURNOS:
            raise ValueError(f"Turno desconocido. Usá uno de {TURNOS}.")
        tiempos = (self.inicio_min, self.fin_min, self.receso_inicio_min, self.receso_min)
        if not all(type(t) is int for t in tiempos):
            raise ValueError("Los minutos de jornada y receso deben ser enteros.")
        if self.receso_min != RECESO_MIN:
            raise ValueError(f"El receso debe durar {RECESO_MIN} minutos.")
        if not (
            0
            <= self.inicio_min
            < self.receso_inicio_min
            < self.receso_fin_min
            < self.fin_min
            <= 1440
        ):
            raise ValueError("El receso debe quedar dentro de la jornada y del día.")

    @property
    def receso_fin_min(self) -> int:
        return self.receso_inicio_min + self.receso_min


@dataclass(frozen=True)
class Bloque:
    jornada_id: int
    inicio_min: int
    fin_min: int

    @property
    def duracion(self) -> int:
        return self.fin_min - self.inicio_min

    def cruza(self, otro: Bloque) -> bool:
        return se_cruzan(self.inicio_min, self.fin_min, otro.inicio_min, otro.fin_min)

    def __str__(self) -> str:
        return f"{hhmm(self.inicio_min)}–{hhmm(self.fin_min)}"


@dataclass(frozen=True)
class Asignacion:
    docente_id: int
    materia_id: int
    grupo_id: int
    dia: int  # ISO, lunes=1 ... domingo=7
    bloque: Bloque

    def __post_init__(self) -> None:
        if not isinstance(self.bloque, Bloque):
            raise TypeError("La asignación requiere un bloque de jornada.")
        ids = (self.docente_id, self.materia_id, self.grupo_id, self.bloque.jornada_id)
        if not all(type(i) is int and 0 < i <= 9_999_999_999 for i in ids):
            raise ValueError("Los identificadores deben ser enteros positivos de hasta 10 dígitos.")


@dataclass(frozen=True)
class ResultadoValidacion:
    cantidad: int
    errores: tuple[str, ...]
    auditoria_id: int | None = None  # None en una consulta previa
    fecha_utc: datetime | None = None

    @property
    def aceptado(self) -> bool:
        return not self.errores


@dataclass(frozen=True)
class Horario:
    docentes: dict[int, Docente]
    materias: dict[int, str]
    grupos: dict[int, Grupo]
    jornadas: dict[int, JornadaConfig]
    bloques: frozenset[Bloque]
    asignaciones: tuple[Asignacion, ...]


def error_bloque(bloque: Bloque, jornada: JornadaConfig) -> str | None:
    ini, fin = bloque.inicio_min, bloque.fin_min
    if type(ini) is not int or type(fin) is not int or not 0 <= ini < fin <= 1440:
        return "Intervalo inválido. Se requieren minutos enteros y 0 ≤ inicio < fin ≤ 1440."
    if ini < jornada.inicio_min or fin > jornada.fin_min:
        return (
            f"{bloque} fuera de la jornada {jornada.turno} "
            f"({hhmm(jornada.inicio_min)}–{hhmm(jornada.fin_min)})."
        )
    if se_cruzan(ini, fin, jornada.receso_inicio_min, jornada.receso_fin_min):
        return (
            f"{bloque} invade el receso de {jornada.receso_min} minutos "
            f"({hhmm(jornada.receso_inicio_min)}–{hhmm(jornada.receso_fin_min)})."
        )
    return None


def validar(horario: Horario, lote: tuple[Asignacion, ...]) -> ResultadoValidacion:
    """Función pura. Compara contra lo guardado y contra las filas del propio lote."""
    if not lote:
        return ResultadoValidacion(0, ("El lote está vacío.",))

    carga: dict[int, int] = defaultdict(int)
    por_docente: dict[tuple[int, int], list[Bloque]] = defaultdict(list)
    por_grupo: dict[tuple[int, int], list[Bloque]] = defaultdict(list)
    errores: list[str] = []
    afectados: set[int] = set()

    def agregar(a: Asignacion) -> None:
        carga[a.docente_id] += a.bloque.duracion
        por_docente[a.docente_id, a.dia].append(a.bloque)
        por_grupo[a.grupo_id, a.dia].append(a.bloque)

    for previa in horario.asignaciones:
        agregar(previa)

    for fila, a in enumerate(lote, 1):
        prefijo = f"Fila {fila}. "
        b = a.bloque
        d = horario.docentes.get(a.docente_id)
        g = horario.grupos.get(a.grupo_id)
        j = horario.jornadas.get(b.jornada_id)
        problemas = []
        if type(a.dia) is not int or not 1 <= a.dia <= 7:
            problemas.append("El día debe ser un entero de 1 a 7.")
        if d is None:
            problemas.append(f"No existe el docente {a.docente_id}.")
        if a.materia_id not in horario.materias:
            problemas.append(f"No existe la materia {a.materia_id}.")
        elif d and a.materia_id not in d.especialidades:
            problemas.append(
                f"{d.nombre} no tiene la especialidad {horario.materias[a.materia_id]}."
            )
        if g is None:
            problemas.append(f"No existe el grupo {a.grupo_id}.")
        elif g.jornada_id != b.jornada_id:
            problemas.append(f"El bloque no corresponde a la jornada del grupo {g.nombre}.")
        if j is None:
            problemas.append(f"No existe la jornada {b.jornada_id}.")
        elif error := error_bloque(b, j):
            problemas.append(error)
        elif b not in horario.bloques:
            problemas.append(f"El bloque {b} no está configurado en {j.turno}.")
        if problemas:
            errores.extend(prefijo + p for p in problemas)
            continue

        agendas = (
            (f"docente {horario.docentes[a.docente_id].nombre}", por_docente[a.docente_id, a.dia]),
            (f"grupo {horario.grupos[a.grupo_id].nombre}", por_grupo[a.grupo_id, a.dia]),
        )
        for recurso, ocupados in agendas:
            otro = next((o for o in ocupados if b.cruza(o)), None)
            if otro is not None:
                errores.append(
                    f"{prefijo}Solapamiento del {recurso} el día {a.dia}. {b} se cruza con {otro}."
                )
        agregar(a)
        afectados.add(a.docente_id)

    for docente_id in sorted(afectados):
        if carga[docente_id] > MAX_MINUTOS_SEMANA:
            nombre = horario.docentes[docente_id].nombre
            horas, minutos = divmod(carga[docente_id], 60)
            errores.append(
                f"{nombre} acumularía {horas} h {minutos:02d} min. "
                f"El máximo semanal es de {MAX_MINUTOS_SEMANA // 60} h."
            )
    return ResultadoValidacion(len(lote), tuple(errores))
