"""Ejemplo autocontenido. No necesita servidor, variables ni archivos previos."""

from horarios.config import crear_repositorio
from horarios.ejemplo import demostrar


def main() -> None:
    repo = crear_repositorio({"DB_ENGINE": "sqlite", "SQLITE_PATH": ":memory:"})
    try:
        repo.inicializar()
        demostrar(repo)
    finally:
        repo.cerrar()


if __name__ == "__main__":
    main()
