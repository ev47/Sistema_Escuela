"""Datos ficticios para una base de pruebas previamente inicializada."""

from .dominio import Asignacion, Bloque, Grupo, JornadaConfig
from .repository import HorarioRepository
from .servicio import ServicioHorarios


def cargar_ejemplo(repo: HorarioRepository) -> tuple[Asignacion, ...]:
    with repo.transaccion():
        if (
            repo.listar_jornadas()
            or repo.listar_materias()
            or repo.listar_docentes()
            or repo.listar_validaciones()
        ):
            raise ValueError("La demostración requiere las tablas vacías.")
        manana = repo.crear_jornada(JornadaConfig("MATUTINA", 420, 720, 540))
        tarde = repo.crear_jornada(JornadaConfig("VESPERTINA", 780, 1080, 900))
        matematicas = repo.crear_materia("Matemáticas")
        ingles = repo.crear_materia("Inglés")
        ana = repo.crear_docente("Ana Ruiz", [matematicas])
        luis = repo.crear_docente("Luis Díaz", [ingles])
        septimo = repo.crear_grupo(Grupo("7A", manana))
        octavo = repo.crear_grupo(Grupo("8B", tarde))
        for j, base in ((manana, 420), (tarde, 780)):
            for desplazamiento in (0, 60, 140, 200):
                inicio = base + desplazamiento
                repo.crear_bloque(Bloque(j, inicio, inicio + 60))
    return (
        Asignacion(ana, matematicas, septimo, 1, Bloque(manana, 420, 480)),
        Asignacion(luis, ingles, septimo, 1, Bloque(manana, 480, 540)),
        Asignacion(ana, matematicas, octavo, 1, Bloque(tarde, 780, 840)),
    )


def demostrar(repo: HorarioRepository) -> None:
    lote = cargar_ejemplo(repo)
    servicio = ServicioHorarios(repo)
    ok = servicio.guardar_lote(lote)
    if not ok.aceptado:
        raise RuntimeError(ok.errores)
    print(f"Lote {ok.auditoria_id} aceptado. Se guardaron {ok.cantidad} clases.")
    a = lote[0]
    interrumpe = Asignacion(
        a.docente_id, a.materia_id, a.grupo_id, 2, Bloque(a.bloque.jornada_id, 510, 570)
    )
    rechazo = servicio.guardar_lote([a, interrumpe])
    if rechazo.aceptado:
        raise RuntimeError("El ejemplo inválido debió rechazarse.")
    print(f"Lote {rechazo.auditoria_id} rechazado. No se guardaron clases.")
    for mensaje in rechazo.errores:
        print(f"  · {mensaje}")
    with repo.transaccion(escritura=False):
        print(
            f"Total persistido: {len(repo.listar_asignaciones())} clases, "
            f"{len(repo.listar_validaciones())} auditorías."
        )
