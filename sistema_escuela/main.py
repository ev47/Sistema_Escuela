"""Sistema Escuela. Ejecute python main.py junto a la carpeta horarios/.

El menú dirige la interacción. El repositorio gestiona la conexión y
ServicioHorarios conserva todas las reglas de validación y guardado.
"""

from __future__ import annotations
from dotenv import load_dotenv 

import json
import os
import sys
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timedelta
from getpass import getpass
from io import BytesIO
from pathlib import Path

from horarios import (
    Asignacion,
    Bloque,
    Grupo,
    HorarioRepository,
    JornadaConfig,
    ServicioHorarios
)

from horarios.config import crear_repositorio

from horarios.dominio import (
    MAX_MINUTOS_SEMANA,
    TURNOS,
    Horario,
    hhmm
)


DIAS = dict(
    enumerate(
        (
            "Lunes",
            "Martes",
            "Miércoles",
            "Jueves",
            "Viernes",
        ),
        1
    )
)

RAIZ = Path(__file__).resolve().parent
load_dotenv(RAIZ / ".env")

# ============================================================
# CONEXIÓN A LA BASE DE DATOS
# ============================================================

def conectar():

    entorno = dict(os.environ)

    motor = entorno.get(
        "DB_ENGINE",
        "oracle"
    ).strip().lower()

    if motor == "oracle":

        if not entorno.get("ORACLE_DSN", "").strip():
            entorno["ORACLE_DSN"] = "127.0.0.1:1523/FREEPDB1"

        if not entorno.get("ORACLE_USER", "").strip():
            entorno["ORACLE_USER"] = input(
                "Usuario de Oracle > "
            ).strip()

        if not entorno.get("ORACLE_PASSWORD"):
            entorno["ORACLE_PASSWORD"] = getpass(
                "Contraseña de Oracle > "
            )

    elif motor == "postgres":

        for clave, campo in (
            ("PGHOST", "Servidor"),
            ("PGDATABASE", "Base"),
            ("PGUSER", "Usuario")
        ):

            if not entorno.get(clave):
                entorno[clave] = input(
                    f"{campo} de PostgreSQL > "
                ).strip()

        if not entorno.get("PGPASSWORD"):
            entorno["PGPASSWORD"] = getpass(
                "Contraseña de PostgreSQL > "
            )

    elif motor == "sqlite":

        ruta = entorno.get(
            "SQLITE_PATH",
            "horarios.sqlite3"
        )

        if ruta != ":memory:" and not Path(ruta).is_file():
            raise ValueError(
                f"No se encontró la base SQLite en {ruta}. "
                "Revise SQLITE_PATH."
            )

    repo = crear_repositorio(entorno)

    try:

        if (
            motor == "sqlite"
            and entorno.get("SQLITE_PATH") == ":memory:"
        ):
            repo.inicializar()

        with repo.transaccion(escritura=False):
            clases = len(repo.listar_asignaciones())

        print(
            f"Conexión activa · {motor.upper()} · "
            f"{clases} clases guardadas"
        )

        return repo

    except BaseException:
        repo.cerrar()
        raise


def leer_horario(repo: HorarioRepository) -> Horario:

    with repo.transaccion(escritura=False):

        return Horario(
            docentes=repo.listar_docentes(),
            materias=repo.listar_materias(),
            grupos=repo.listar_grupos(),
            jornadas=repo.listar_jornadas(),
            bloques=repo.listar_bloques(),
            asignaciones=repo.listar_asignaciones()
        )


# ============================================================
# MANEJO DE ERRORES
# ============================================================

def mensaje_error(error):

    if isinstance(error, ModuleNotFoundError):

        paquete = {
            "psycopg": '"psycopg[binary]"'
        }.get(error.name, error.name)

        return (
            "Falta una dependencia. Ejecute en la terminal\n"
            f"python -m pip install {paquete}"
        )

    if isinstance(error, FileNotFoundError):
        return f"No se encontró el archivo {error.filename}."

    if isinstance(error, FileExistsError):
        return (
            "Ese archivo ya existe. "
            "Elija otro nombre para conservar el anterior."
        )

    texto = (
        str(error).splitlines()[0]
        if str(error)
        else type(error).__name__
    )

    if "ORA-01017" in texto:
        return (
            "Oracle rechazó las credenciales. "
            "Revise el usuario, la clave y el servicio."
        )

    if "ORA-00942" in texto or "no such table" in texto:
        return (
            "Faltan tablas o permisos. "
            "Compruebe el esquema y la conexión elegidos."
        )

    if any(
        x in texto.lower()
        for x in (
            "ora-00001",
            "unique constraint",
            "duplicate key"
        )
    ):
        return (
            "Ese registro ya existe. "
            "Revise los datos antes de volver a intentarlo."
        )

    return texto


# ============================================================
# UTILIDADES GENERALES DE CONSOLA
# ============================================================

class Cancelar(Exception):
    """Regresa al menú actual sin modificar los datos."""


def titulo(texto):

    print("\n" + "═" * 64)
    print(texto)
    print("═" * 64)


def tabla(encabezados, filas):

    datos = [
        tuple(str(x) for x in fila)
        for fila in filas
    ]

    if not datos:
        print("Sin registros.")
        return

    anchos = [
        max(len(x) for x in col)
        for col in zip(
            encabezados,
            *datos,
            strict=True
        )
    ]

    def imprimir(fila):

        print(
            "  ".join(
                x.ljust(n)
                for x, n in zip(
                    fila,
                    anchos,
                    strict=True
                )
            ).rstrip()
        )

    imprimir(encabezados)

    print("  ".join("─" * n for n in anchos))

    for fila in datos:
        imprimir(fila)


def confirmar(pregunta):

    respuesta = input(
        f"{pregunta} [s/N] > "
    ).strip().lower()

    return respuesta in {"s", "si", "sí"}


def pedir(campo):

    valor = input(f"{campo} > ").strip()

    if valor == "0":
        raise Cancelar

    return valor


def nombre(campo):

    while True:

        texto = pedir(campo)

        if 1 <= len(texto) <= 120 and texto.isprintable():
            return texto

        print(
            "Escriba entre 1 y 120 caracteres. "
            "Use 0 para cancelar."
        )


def elegir(campo, opciones):

    if not opciones:
        raise ValueError(
            f"Sin opciones para «{campo}». "
            "Revise los catálogos."
        )

    print(f"\n{campo}")

    for clave, etiqueta in sorted(opciones.items()):
        print(f"  {clave}. {etiqueta}")

    while True:

        valor = pedir(
            "Seleccione un número (0 para cancelar)"
        )

        if (
            valor.isdecimal()
            and len(valor) <= 10
            and int(valor) in opciones
        ):
            return int(valor)

        print("Seleccione uno de los números de la lista.")


def leer_hora(campo, final=False):

    while True:

        texto = pedir(f"{campo} (HH:MM)")

        if final and texto == "24:00":
            return 1440

        h, _, m = texto.partition(":")

        if (
            1 <= len(h) <= 2
            and len(m) == 2
            and h.isdecimal()
            and m.isdecimal()
        ):

            if int(h) < 24 and int(m) < 60:
                return 60 * int(h) + int(m)

        print(
            "Ingrese una hora como 07:30. "
            "Use 0 para cancelar."
        )


# ============================================================
# FORMATO DE HORARIOS
# ============================================================

def etiqueta_jornada(j):

    return (
        f"{j.turno} · "
        f"{hhmm(j.inicio_min)}–{hhmm(j.fin_min)} · "
        f"receso {hhmm(j.receso_inicio_min)}–"
        f"{hhmm(j.receso_fin_min)}"
    )


def opciones_grupos(h):

    return {
        i: f"{g.nombre} · {h.jornadas[g.jornada_id].turno}"
        for i, g in h.grupos.items()
    }


def opciones_docentes(h):

    return {
        i: f"{d.nombre} · " + (
            ", ".join(
                h.materias[m]
                for m in sorted(d.especialidades)
            )
            or "Sin especialidad"
        )
        for i, d in h.docentes.items()
    }


def ordenar(clases):

    return sorted(
        clases,
        key=lambda a: (
            a.dia,
            a.bloque.inicio_min,
            a.grupo_id,
            a.docente_id
        )
    )


def detalle(h, clase):

    return (
        DIAS[clase.dia],
        str(clase.bloque),
        h.grupos[clase.grupo_id].nombre,
        h.materias[clase.materia_id],
        h.docentes[clase.docente_id].nombre
    )


def carga_docentes(h):

    minutos = Counter()

    for a in h.asignaciones:
        minutos[a.docente_id] += a.bloque.duracion

    for i, docente in sorted(h.docentes.items()):

        yield (
            i,
            docente.nombre,
            minutos[i],
            MAX_MINUTOS_SEMANA - minutos[i]
        )


# ============================================================
# MANEJO DE ARCHIVOS JSON
# ============================================================

def leer_json(ruta):

    datos = json.loads(
        ruta.read_text(encoding="utf-8-sig")
    )

    if not isinstance(datos, list):
        raise ValueError(
            "El JSON debe contener una lista de clases."
        )

    lote = []

    for numero, fila in enumerate(datos, 1):

        try:

            if not isinstance(fila, dict):
                raise TypeError("Se esperaba un objeto.")

            campos = fila.copy()

            bloque = Bloque(
                **campos.pop("bloque")
            )

            clase = Asignacion(
                bloque=bloque,
                **campos
            )

            if any(
                type(n) is not int
                for n in (
                    clase.dia,
                    bloque.inicio_min,
                    bloque.fin_min
                )
            ):
                raise ValueError(
                    "Día y minutos deben ser enteros."
                )

        except (KeyError, TypeError, ValueError) as error:

            raise ValueError(
                f"Revise la fila {numero} del JSON. {error}"
            ) from error

        lote.append(clase)

    return lote


def guardar_archivo(
    datos: bytes,
    prefijo: str,
    extension: str
):

    sugerido = (
        f"{prefijo}_"
        f"{datetime.now():%Y%m%d_%H%M%S}"
        f"{extension}"
    )

    entrada = pedir(
        f"Nombre de archivo "
        f"[Enter para {sugerido}, 0 para cancelar]"
    ) or sugerido

    if (
        Path(entrada).name != entrada
        or entrada in {".", ".."}
    ):
        raise ValueError(
            "Escriba solo el nombre del archivo, sin carpetas."
        )

    if not entrada.lower().endswith(extension):
        entrada += extension

    carpeta = RAIZ / "exportaciones"

    carpeta.mkdir(exist_ok=True)

    destino = carpeta / entrada

    with destino.open("xb") as archivo:
        archivo.write(datos)

    print(f"Archivo creado en {destino}")


# ============================================================
# EXPORTACIÓN A EXCEL
# ============================================================

def libro_excel(h: Horario) -> bytes:

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    libro = Workbook()

    libro.remove(libro.active)

    libro.properties.creator = "Sistema Escuela"

    def hoja(nombre, resumen, columnas, filas, formatos):

        ws = libro.create_sheet(nombre)

        ws.sheet_view.showGridLines = False

        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.sheet_properties.tabColor = "087F79"

        ws.page_setup.orientation = "landscape"
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0

        ws.freeze_panes = "A5"
        ws.print_title_rows = "1:4"

        ultima = get_column_letter(len(columnas))

        for n, (texto, color, alto) in enumerate(
            [
                (nombre, "15334C", 32),
                (resumen, "087F79", 23)
            ],
            1
        ):

            ws.merge_cells(f"A{n}:{ultima}{n}")

            celda = ws.cell(n, 1, texto)

            celda.font = Font(
                name="Calibri",
                color="FFFFFF",
                size=15 if n == 1 else 11,
                bold=True
            )

            celda.fill = PatternFill(
                "solid",
                fgColor=color
            )

            celda.alignment = Alignment(
                vertical="center",
                indent=1
            )

            ws.row_dimensions[n].height = alto

        for c, (etiqueta, ancho) in enumerate(columnas, 1):

            ws.column_dimensions[
                get_column_letter(c)
            ].width = ancho

            celda = ws.cell(4, c, etiqueta)

            celda.font = Font(
                bold=True,
                color="FFFFFF"
            )

            celda.fill = PatternFill(
                "solid",
                fgColor="275675"
            )

            celda.alignment = Alignment(
                vertical="center",
                indent=1
            )

        ws.row_dimensions[4].height = 24

        for n, fila in enumerate(filas, 5):

            lineas = 1

            for c, valor in enumerate(fila, 1):

                celda = ws.cell(n, c, valor)

                if isinstance(valor, str):

                    celda.data_type = "s"

                    lineas = max(
                        lineas,
                        1 + len(valor) // (
                            columnas[c - 1][1] - 4
                        )
                    )

                celda.font = Font(color="15334C")

                celda.fill = PatternFill(
                    "solid",
                    fgColor="EBF5F5" if n % 2 else "FFFFFF"
                )

                celda.alignment = Alignment(
                    vertical="center",
                    wrap_text=True,
                    indent=1
                )

                if c in formatos:

                    formato = formatos[c]

                    if formato == "hh:mm" and valor == 1:
                        formato = "[h]:mm"

                    celda.number_format = formato

            ws.row_dimensions[n].height = min(
                400,
                21 * lineas
            )

        ws.auto_filter.ref = (
            f"A4:{ultima}{ws.max_row}"
        )

        ws.print_area = (
            f"A1:{ultima}{ws.max_row}"
        )

    clases = ordenar(h.asignaciones)

    # Hoja 1. Horario semanal

    hoja(
        "Horario semanal",

        (
            f"Sistema Escuela   /   "
            f"{len(clases)} clases guardadas   /   "
            f"{len(h.grupos)} grupos"
        ),

        [
            ("Día", 16),
            ("Inicio", 13),
            ("Fin", 13),
            ("Grupo", 14),
            ("Jornada", 18),
            ("Materia", 25),
            ("Docente", 28)
        ],

        (
            (
                DIAS[a.dia],
                a.bloque.inicio_min / 1440,
                a.bloque.fin_min / 1440,
                h.grupos[a.grupo_id].nombre,
                h.jornadas[a.bloque.jornada_id].turno,
                h.materias[a.materia_id],
                h.docentes[a.docente_id].nombre
            )
            for a in clases
        ),

        {
            2: "hh:mm",
            3: "hh:mm"
        }
    )

    # Hoja 2. Carga docente

    hoja(
        "Carga docente",

        (
            f"{len(h.docentes)} docentes   /   "
            f"Máximo semanal de "
            f"{hhmm(MAX_MINUTOS_SEMANA)} horas"
        ),

        [
            ("ID", 10),
            ("Docente", 33),
            ("Asignado", 18),
            ("Disponible", 18)
        ],

        (
            (
                i,
                nom,
                timedelta(minutes=usado),
                timedelta(minutes=libre)
            )
            for i, nom, usado, libre in carga_docentes(h)
        ),

        {
            3: "[h]:mm",
            4: "[h]:mm"
        }
    )

    # Hoja 3. Jornadas

    hoja(
        "Jornadas",

        "Ventanas de clase y recesos configurados",

        [
            ("Turno", 20),
            ("Inicio", 14),
            ("Fin", 14),
            ("Inicio receso", 20),
            ("Fin receso", 18)
        ],

        (
            (
                j.turno,
                j.inicio_min / 1440,
                j.fin_min / 1440,
                j.receso_inicio_min / 1440,
                j.receso_fin_min / 1440
            )
            for _, j in sorted(h.jornadas.items())
        ),

        {
            2: "hh:mm",
            3: "hh:mm",
            4: "hh:mm",
            5: "hh:mm"
        }
    )

    salida = BytesIO()

    libro.save(salida)

    return salida.getvalue()


# ============================================================
# CLASE PRINCIPAL DEL SISTEMA
# ============================================================

class SistemaEscuelaConsola:

    def __init__(self, repo: HorarioRepository):

        self.repo = repo
        self.servicio = ServicioHorarios(repo)

        self.borrador: list[Asignacion] = []


    # ========================================================
    # CONTROL GENERAL DE MENÚS
    # ========================================================


    # ========================================================
    # INTERFAZ GRÁFICA ASIGNADOC
    # ========================================================

    # ============================================================
    # 4.1 A - AUTENTICACION INSTITUCIONAL
    # ============================================================

    @staticmethod
    def generar_hash_clave(clave):

        import hashlib
        import secrets

        if (
            not isinstance(clave, str)
            or not 15 <= len(clave) <= 128
        ):
            raise ValueError(
                "La contraseña debe tener entre 15 y 128 caracteres."
            )

        sal = secrets.token_bytes(16)

        digest = hashlib.pbkdf2_hmac(
            "sha256",
            clave.encode("utf-8"),
            sal,
            600000
        )

        return f"pbkdf2_sha256$600000${sal.hex()}${digest.hex()}"


    @staticmethod
    def verificar_hash_clave(clave, almacenado):

        import hashlib
        import hmac

        valido = False
        sal = bytes(16)
        esperado = bytes(32)

        if isinstance(almacenado, str):

            try:

                algoritmo, rondas, sal_hex, digest_hex = (
                    almacenado.split("$")
                )

                s = bytes.fromhex(sal_hex)
                d = bytes.fromhex(digest_hex)

                if (
                    algoritmo == "pbkdf2_sha256"
                    and rondas == "600000"
                    and len(s) == 16
                    and len(d) == 32
                ):
                    sal = s
                    esperado = d
                    valido = True

            except ValueError:
                pass

        if (
            not isinstance(clave, str)
            or not 1 <= len(clave) <= 128
        ):
            clave = ""
            valido = False

        calculado = hashlib.pbkdf2_hmac(
            "sha256",
            clave.encode("utf-8"),
            sal,
            600000
        )

        iguales = hmac.compare_digest(
            calculado,
            esperado
        )

        return valido and iguales


    # ============================================================
    # AUTENTICACION CONTRA ORACLE
    # ============================================================

    def autenticar_usuario(self, usuario, clave):

        import re

        usuario = str(usuario).strip().casefold()

        if not re.fullmatch(
            r"[a-z0-9._@-]{3,64}",
            usuario
        ):

            self.verificar_hash_clave(clave, None)
            self.auditoria_independiente("ACCESO", "LOGIN", "DENEGADO")
            return None

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=True):

            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT id,
                           usuario,
                           nombre,
                           rol,
                           clave_hash,
                           estado, debe_cambiar_clave, version_sesion,
                           CASE
                               WHEN bloqueado_hasta > SYSTIMESTAMP
                               THEN 1
                               ELSE 0
                           END,
                           CASE
                               WHEN bloqueado_hasta IS NOT NULL
                               AND bloqueado_hasta <= SYSTIMESTAMP
                               THEN 0
                               ELSE NVL(intentos_fallidos, 0)
                           END
                    FROM usuarios_sistema
                    WHERE usuario = :u
                    FOR UPDATE
                """, u=usuario)

                fila = cur.fetchone()

                if fila is None:

                    self.verificar_hash_clave(clave, None)
                    self.registrar_auditoria_seguridad(cur, "ACCESO", "LOGIN", "DENEGADO")
                    return None

                (
                    i,
                    u,
                    nombre,
                    rol,
                    almacenado,
                    estado, debe_cambiar, version_sesion, bloqueado,
                    fallos
                ) = fila

                if estado != "ACTIVO" or bloqueado:

                    self.verificar_hash_clave(clave, None)

                    self.registrar_auditoria_seguridad(
                        cur, "ACCESO", "CUENTA_NO_HABILITADA",
                        "DENEGADO", objetivo=i
                    )
                    return None

                if not self.verificar_hash_clave(
                    clave,
                    almacenado
                ):

                    fallos = min(int(fallos) + 1, 5)

                    cur.execute("""
                        UPDATE usuarios_sistema
                        SET intentos_fallidos = :f,
                            bloqueado_hasta = CASE
                                WHEN :f >= 5
                                THEN SYSTIMESTAMP
                                    + NUMTODSINTERVAL(10, 'MINUTE')
                                ELSE NULL
                            END
                        WHERE id = :i
                    """, f=fallos, i=i)

                    self.registrar_auditoria_seguridad(
                        cur, "ACCESO", "LOGIN", "DENEGADO",
                        objetivo=i
                    )
                    return None

                cur.execute("""
                    UPDATE usuarios_sistema
                    SET intentos_fallidos = 0,
                        bloqueado_hasta = NULL,
                        ultimo_acceso = SYSTIMESTAMP
                    WHERE id = :i
                """, i=i)

                self.registrar_auditoria_seguridad(
                    cur, "ACCESO", "CREDENCIAL_VERIFICADA",
                    "OK", actor=i, objetivo=i
                )

        # No conservar la contraseña o su hash en la sesión.

        return dict(
            id=int(i),
            usuario=u,
            nombre=nombre,
            rol=rol, debe_cambiar_clave=bool(debe_cambiar), version_sesion=int(version_sesion)
        )


    # ============================================================
    # CONTROL INICIAL DE SESION
    # ============================================================

    def habilitar_sesion_inicial(self, principal):

        previo = getattr(self, "_sesion_usuario", None)

        if not principal or principal.get("debe_cambiar_clave", True):
            return False

        if previo and (
            previo["id"] != principal["id"]
            or previo["rol"] != principal["rol"]
        ):
            self._sesion_usuario = None
            return False

        self._sesion_usuario = dict(principal)

        try:
            conexion = self.conexion_academica()

            with self.repo.transaccion(escritura=True):

                with conexion.cursor() as cur:

                    p = self.sesion_rbac_cursor(
                        cur, bloquear=True
                    )

                    self.registrar_auditoria_seguridad(
                        cur, "ACCESO", "SESION_HABILITADA",
                        "OK", actor=p["id"], objetivo=p["id"]
                    )

            self._sesion_usuario = p

            return True

        except Exception:
            self._sesion_usuario = None
            return False


    def iniciar_sesion_consola(self):

        from getpass import getpass

        self._sesion_usuario = None

        print("AsignaDoc · Inicio de sesión institucional")

        for _ in range(5):

            usuario = input(
                "Usuario (Enter = salir): "
            ).strip()

            if not usuario:
                return False

            clave = getpass("Contraseña: ")

            try:

                principal = self.autenticar_usuario(
                    usuario,
                    clave
                )
                if principal and principal.get("debe_cambiar_clave"):
                    principal = self.cambio_clave_ingreso_consola(principal, clave)

            except Exception:

                print(
                    "Autenticación no disponible. "
                    "Revise la migración Oracle."
                )

                return False

            finally:

                clave = None

            if self.habilitar_sesion_inicial(principal):

                print("Sesión iniciada.")
                return True

            print(
                "Credenciales inválidas o perfil no habilitado."
            )

        return False


    # ============================================================
    # PANTALLA DE INICIO DE SESION
    # ============================================================

    def iniciar_sesion_visual(self):

        from tkinter import IntVar

        self._sesion_usuario = None

        ctk = self.ctk

        resultado = IntVar(
            master=self.ventana,
            value=0
        )

        panel = ctk.CTkFrame(
            self.ventana,
            fg_color="#FFFFFF",
            corner_radius=16
        )

        panel.place(
            relx=0.5,
            rely=0.5,
            anchor="center"
        )

        ctk.CTkLabel(
            panel,
            text="AsignaDoc",
            font=("Arial", 32, "bold"),
            text_color=self.colores["texto"]
        ).pack(
            pady=(26, 6),
            padx=40
        )

        ctk.CTkLabel(
            panel,
            text="Instituto Técnico Primero de Mayo",
            font=("Arial", 16),
            text_color=self.colores["gris"]
        ).pack(
            padx=30,
            pady=(0, 6)
        )

        ctk.CTkLabel(
            panel,
            text="Inicio de sesión institucional"
        ).pack(
            pady=(0, 18)
        )

        usuario = ctk.CTkEntry(
            panel,
            width=340,
            placeholder_text="Usuario"
        )

        usuario.pack(
            padx=35,
            pady=8
        )

        clave = ctk.CTkEntry(
            panel,
            width=340,
            placeholder_text="Contraseña",
            show="*"
        )

        clave.pack(
            padx=35,
            pady=8
        )

        estado = ctk.CTkLabel(
            panel,
            text="",
            wraplength=340,
            justify="left"
        )

        estado.pack(
            padx=35,
            pady=8
        )

        def entrar(_=None):

            if boton.cget("state") == "disabled":
                return

            boton.configure(state="disabled")

            estado.configure(
                text="Verificando credenciales..."
            )

            self.ventana.update_idletasks()

            secreto = clave.get()
            clave.delete(0, "end")

            try:

                principal = self.autenticar_usuario(
                    usuario.get(),
                    secreto
                )
                if principal and principal.get("debe_cambiar_clave"):
                    principal = self.cambio_clave_ingreso_visual(principal, secreto)

                if self.habilitar_sesion_inicial(principal):

                    resultado.set(1)

                else:

                    estado.configure(
                        text="Credenciales inválidas "
                             "o perfil no habilitado."
                    )

            except Exception:

                estado.configure(
                    text="Autenticación no disponible. "
                         "Revise la migración Oracle."
                )

            finally:

                secreto = None

                boton.configure(state="normal")

        boton = ctk.CTkButton(
            panel,
            text="Iniciar sesión",
            width=340,
            fg_color=self.colores["verde"],
            command=entrar
        )

        boton.pack(
            padx=35,
            pady=8
        )

        ctk.CTkButton(
            panel,
            text="Salir",
            width=340,
            fg_color="transparent",
            text_color=self.colores["texto"],
            command=lambda: resultado.set(-1)
        ).pack(
            pady=(0, 24)
        )

        usuario.bind("<Return>", entrar)
        clave.bind("<Return>", entrar)

        self.ventana.protocol(
            "WM_DELETE_WINDOW",
            lambda: resultado.set(-1)
        )

        usuario.focus_set()

        try:

            self.ventana.wait_variable(resultado)

            return resultado.get() == 1

        finally:

            panel.destroy()

            self.ventana.protocol(
                "WM_DELETE_WINDOW",
                self.cerrar_interfaz
            )

    def iniciar_interfaz(self):

        import customtkinter as ctk
        from tkinter import messagebox

        self.ctk = ctk
        self.messagebox = messagebox

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("green")

        self.colores = {
            "fondo": "#F4F7F8",
            "menu": "#15334C",
            "verde": "#087F79",
            "blanco": "#FFFFFF",
            "texto": "#15334C",
            "gris": "#64748B",
            "borde": "#DCE5E8"
        }

        self.ventana = ctk.CTk()
        self.ventana.title("AsignaDoc | Sistema Escuela")
        self.ventana.geometry("1400x850")
        self.ventana.minsize(1050, 650)
        self.ventana.configure(fg_color=self.colores["fondo"])

        self.ventana.grid_columnconfigure(1, weight=1)
        self.ventana.grid_rowconfigure(0, weight=1)

        self.ventana.protocol(
            "WM_DELETE_WINDOW",
            self.cerrar_interfaz
        )

        if not self.iniciar_sesion_visual():
            self.ventana.destroy()
            return

        if self._sesion_usuario["rol"] not in (
            "ADMINISTRADOR", "JEFE_HORARIOS"
        ):
            self.iniciar_consulta_rbac_visual()
            return
        self.crear_menu_visual()

        self.ctk.CTkLabel(
            self.sidebar,
            text="Sesión: " + self._sesion_usuario["nombre"],
            text_color="#FFFFFF",
            wraplength=225
        ).pack(side="bottom", padx=12, pady=5)

        self.area = ctk.CTkScrollableFrame(
            self.ventana,
            fg_color=self.colores["fondo"],
            corner_radius=0
        )

        self.area.grid(
            row=0,
            column=1,
            sticky="nsew"
        )

        menu_original = self.menu
        self.menu = self.menu_visual

        try:
            self.panel_principal_visual()
            self.ventana.mainloop()
        finally:
            self.menu = menu_original


    def crear_menu_visual(self):

        ctk = self.ctk

        self.sidebar = ctk.CTkFrame(
            self.ventana,
            width=260,
            corner_radius=0,
            fg_color=self.colores["menu"]
        )

        self.sidebar.grid(
            row=0,
            column=0,
            sticky="nsew"
        )

        self.sidebar.grid_propagate(False)

        ctk.CTkLabel(
            self.sidebar,
            text="AsignaDoc",
            font=("Arial", 32, "bold"),
            text_color="#FFFFFF"
        ).pack(pady=(35, 5))

        ctk.CTkLabel(
            self.sidebar,
            text="SISTEMA ESCUELA",
            font=("Arial", 12, "bold"),
            text_color="#A9C8D5"
        ).pack(pady=(0, 20))

        try:

            nombre = self.leer_configuracion_institucional()["nombre"]

        except Exception:

            nombre = "Configuración institucional pendiente"

        self.etiqueta_institucion = ctk.CTkLabel(
            self.sidebar,
            text=nombre,
            font=("Arial", 15),
            text_color="#FFFFFF",
            wraplength=225
        )

        self.etiqueta_institucion.pack(
            pady=(0, 30)
        )

        opciones = [
            ("Panel principal", self.panel_principal_visual),
            ("Carga académica", self.carga_academica_visual),
            ("Horarios y carga docente", self.menu_horarios),
            ("Programación de clases", self.menu_clases),
            ("Docentes y materias", self.menu_docentes),
            ("Grupos y jornadas", self.menu_grupos),
            ("Historial de validaciones", self.menu_historial),
            ("PDF, Excel y JSON", self.menu_archivos)
        ]
        opciones.append(
            ("Cambiar mi contraseña", self.cambiar_mi_clave_visual)
        )

        if (getattr(self, "_sesion_usuario", None) or {}).get("rol") == "ADMINISTRADOR":

            opciones.append(
                ("Usuarios institucionales", self.gestion_usuarios_visual)
            )

            opciones.append(
                ("Auditoría institucional", self.auditoria_seguridad_visual)
            )

        for texto, accion in opciones:

            ctk.CTkButton(
                self.sidebar,
                text=texto,
                command=lambda a=accion: self.ejecutar_administracion_autorizada(a),
                height=45,
                anchor="w",
                corner_radius=8,
                fg_color="transparent",
                hover_color=self.colores["verde"],
                text_color="#FFFFFF",
                font=("Arial", 14)
            ).pack(
                fill="x",
                padx=15,
                pady=4
            )

        ctk.CTkButton(
            self.sidebar,
            text="Cerrar sistema",
            command=self.cerrar_interfaz,
            fg_color="#B94B4B",
            hover_color="#963737",
            height=40
        ).pack(
            side="bottom",
            fill="x",
            padx=20,
            pady=20
        )

        self.estado_conexion = ctk.CTkLabel(
            self.sidebar,
            text="Sistema Escuela",
            font=("Arial", 13, "bold"),
            text_color="#7EE2A8"
        )

        self.estado_conexion.pack(
            side="bottom",
            pady=10
        )


    def limpiar_area_visual(self):

        for elemento in self.area.winfo_children():
            elemento.destroy()


    def encabezado_visual(self, titulo, descripcion):

        ctk = self.ctk

        self.limpiar_area_visual()

        ctk.CTkLabel(
            self.area,
            text=titulo,
            font=("Arial", 30, "bold"),
            text_color=self.colores["texto"]
        ).pack(
            anchor="w",
            padx=25,
            pady=(25, 5)
        )

        ctk.CTkLabel(
            self.area,
            text=descripcion,
            font=("Arial", 14),
            text_color=self.colores["gris"]
        ).pack(
            anchor="w",
            padx=25,
            pady=(0, 25)
        )


    def tarjeta_visual(self, padre, titulo, valor, columna):

        ctk = self.ctk

        tarjeta = ctk.CTkFrame(
            padre,
            fg_color="#FFFFFF",
            corner_radius=12,
            border_width=1,
            border_color=self.colores["borde"]
        )

        tarjeta.grid(
            row=0,
            column=columna,
            sticky="nsew",
            padx=7,
            pady=10
        )

        ctk.CTkLabel(
            tarjeta,
            text=titulo,
            font=("Arial", 14),
            text_color=self.colores["gris"]
        ).pack(pady=(20, 5))

        ctk.CTkLabel(
            tarjeta,
            text=str(valor),
            font=("Arial", 36, "bold"),
            text_color=self.colores["verde"]
        ).pack(pady=(0, 20))



    def panel_principal_visual(self):

        if not self.permitir_gestion_academica():
            return
        from collections import defaultdict

        ctk = self.ctk

        self.encabezado_visual(
            "Panel principal",
            "Resumen general de la gestión académica"
        )

        try:

            anio = self.anio_activo_institucional()
            datos = self.leer_carga_academica_bd(anio)

            self.estado_conexion.configure(
                text="● Sistema activo",
                text_color="#7EE2A8"
            )

        except Exception as error:

            self.estado_conexion.configure(
                text="● Sistema no disponible",
                text_color="#FF9999"
            )

            self.messagebox.showerror(
                "Error de lectura",
                str(error),
                parent=self.ventana
            )

            return

        # ====================================================
        # INDICADORES ACADEMICOS REALES
        # ====================================================

        docentes = {
            x["docente"].casefold()
            for x in datos
        }

        materias = {
            x["materia_clave"]
            for x in datos
        }

        total_registros = len(datos)

        total_horas = sum(
            x["horas"] for x in datos
        )

        tarjetas = ctk.CTkFrame(
            self.area,
            fg_color="transparent"
        )

        tarjetas.pack(fill="x", padx=18)

        for columna in range(4):

            tarjetas.grid_columnconfigure(
                columna,
                weight=1
            )

        self.tarjeta_visual(
            tarjetas,
            "Docentes / referencias",
            len(docentes),
            0
        )

        self.tarjeta_visual(
            tarjetas,
            "Asignaturas",
            len(materias),
            1
        )

        self.tarjeta_visual(
            tarjetas,
            "Registros académicos",
            total_registros,
            2
        )

        self.tarjeta_visual(
            tarjetas,
            "Horas clase",
            total_horas,
            3
        )

        # ====================================================
        # CARGA SEMANAL POR DOCENTE
        # ====================================================

        ctk.CTkLabel(
            self.area,
            text="Carga académica docente",
            font=("Arial", 22, "bold"),
            text_color=self.colores["texto"]
        ).pack(
            anchor="w",
            padx=25,
            pady=(25, 10)
        )

        resumen = defaultdict(
            lambda: [0, 0]
        )

        nombres = {}

        for dato in datos:

            clave = dato["docente"].casefold()

            nombres.setdefault(
                clave,
                dato["docente"]
            )

            jornada = dato["jornada"].upper()

            if jornada == "MATUTINA":

                resumen[clave][0] += dato["horas"]

            elif jornada == "VESPERTINA":

                resumen[clave][1] += dato["horas"]

        filas = []

        for clave, horas in sorted(resumen.items()):

            matutina, vespertina = horas

            total = matutina + vespertina

            filas.append((
                nombres[clave],
                matutina,
                vespertina,
                total
            ))

        if datos:

            self.tabla_visual(
                (
                    "Docente / referencia",
                    "Matutina",
                    "Vespertina",
                    "Total semanal"
                ),
                filas
            )

        else:

            ctk.CTkLabel(
                self.area,
                text="Todavía no existe carga académica importada.",
                font=("Arial", 15)
            ).pack(pady=30)

        # ====================================================
        # INFORMACION DEL PERIODO
        # ====================================================

        ctk.CTkLabel(
            self.area,
            text=f"Periodo académico {anio} | Carga semanal requerida",
            font=("Arial", 13),
            text_color=self.colores["gris"]
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )

        ctk.CTkLabel(
            self.area,
            text=f"Borrador: {len(self.borrador)} clases pendientes",
            font=("Arial", 14),
            text_color=self.colores["gris"]
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )

        ctk.CTkButton(
            self.area,
            text="Actualizar información",
            command=self.panel_principal_visual,
            fg_color=self.colores["verde"],
            height=40
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )

        ctk.CTkButton(
            self.area,
            text="Consultar carga académica",
            command=self.carga_academica_visual,
            fg_color=self.colores["verde"],
            height=40
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )


    def tabla_visual(self, columnas, filas):

        from tkinter import ttk

        ctk = self.ctk

        marco = ctk.CTkFrame(
            self.area,
            fg_color="#FFFFFF",
            corner_radius=10
        )

        marco.pack(
            fill="x",
            padx=25,
            pady=10
        )

        estilo = ttk.Style(self.ventana)
        estilo.theme_use("clam")

        estilo.configure(
            "AsignaDoc.Treeview",
            background="#FFFFFF",
            foreground="#15334C",
            fieldbackground="#FFFFFF",
            rowheight=36,
            font=("Arial", 12)
        )

        estilo.configure(
            "AsignaDoc.Treeview.Heading",
            background="#15334C",
            foreground="#FFFFFF",
            font=("Arial", 12, "bold")
        )

        estilo.map(
            "AsignaDoc.Treeview",
            background=[("selected", "#087F79")],
            foreground=[("selected", "#FFFFFF")]
        )

        datos = [
            tuple(str(x) for x in fila)
            for fila in filas
        ]

        import unicodedata

        def normalizar(valor):
            return "".join(c for c in unicodedata.normalize("NFD", valor.casefold())
                           if not unicodedata.combining(c))

        barra = ctk.CTkFrame(marco, fg_color="transparent")
        barra.pack(fill="x", padx=10, pady=10)
        buscador = ctk.CTkEntry(
            barra,
            placeholder_text="Buscar en la tabla..."
        )

        buscador.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(barra, text="Limpiar búsqueda",
                      command=lambda: limpiar_busqueda(),
                      fg_color=self.colores["verde"]).pack(side="left", padx=5)
        contador = ctk.CTkLabel(barra, text="")
        contador.pack(side="right", padx=8)

        contenedor = ctk.CTkFrame(
            marco,
            fg_color="#FFFFFF"
        )

        contenedor.pack(fill="both", expand=True)

        tabla_grafica = ttk.Treeview(
            contenedor,
            columns=columnas,
            show="headings",
            style="AsignaDoc.Treeview",
            height=12
        )

        for columna in columnas:

            tabla_grafica.heading(
                columna,
                text=columna
            )

            tabla_grafica.column(
                columna,
                width=180,
                anchor="w",
                stretch=True
            )

        tabla_grafica.tag_configure(
            "par",
            background="#FFFFFF"
        )

        tabla_grafica.tag_configure(
            "impar",
            background="#EBF5F5"
        )

        def cargar_filas(evento=None):

            filtro = normalizar(buscador.get().strip())

            tabla_grafica.delete(
                *tabla_grafica.get_children()
            )

            visibles = [
                fila for fila in datos
                if filtro in normalizar(" ".join(fila))
            ]

            for numero, fila in enumerate(visibles):

                tabla_grafica.insert(
                    "",
                    "end",
                    values=fila,
                    tags=(
                        "par" if numero % 2 == 0
                        else "impar",
                    )
                )

            contador.configure(text=f"{len(visibles)} de {len(datos)} filas")
            tabla_grafica.yview_moveto(0)

        def limpiar_busqueda():
            buscador.delete(0, "end")
            cargar_filas()
            tabla_grafica.xview_moveto(0)

        buscador.bind("<KeyRelease>", cargar_filas)

        vertical = ttk.Scrollbar(
            contenedor,
            orient="vertical",
            command=tabla_grafica.yview
        )

        horizontal = ttk.Scrollbar(
            contenedor,
            orient="horizontal",
            command=tabla_grafica.xview
        )

        tabla_grafica.configure(
            yscrollcommand=vertical.set,
            xscrollcommand=horizontal.set
        )

        horizontal.pack(side="bottom", fill="x")
        vertical.pack(side="right", fill="y")

        tabla_grafica.pack(
            fill="both",
            expand=True
        )

        cargar_filas()


    def menu_visual(self, encabezado, acciones, principal=False):

        ctk = self.ctk

        self.encabezado_visual(
            encabezado,
            "Seleccione la operación que desea realizar"
        )

        panel = ctk.CTkFrame(
            self.area,
            fg_color="#FFFFFF",
            corner_radius=12
        )

        panel.pack(
            fill="x",
            padx=25,
            pady=10
        )

        for texto, accion in acciones:

            ctk.CTkButton(
                panel,
                text=texto,
                command=lambda t=texto, a=accion:
                    self.ejecutar_visual(t, a),
                height=48,
                anchor="w",
                fg_color=self.colores["verde"],
                hover_color="#056660",
                font=("Arial", 14)
            ).pack(
                fill="x",
                padx=20,
                pady=8
            )


    def mostrar_resultado_visual(self, texto):

        if not texto.strip():
            return

        caja = self.ctk.CTkTextbox(
            self.area,
            height=150,
            fg_color="#FFFFFF",
            text_color="#15334C",
            font=("Arial", 14),
            wrap="word",
            border_width=1,
            border_color="#DCE5E8"
        )

        caja.pack(
            fill="x",
            padx=25,
            pady=10
        )

        caja.insert("1.0", texto)
        caja.configure(state="disabled")


    def ejecutar_visual(self, titulo_accion, accion):

        if not self.permitir_gestion_academica():
            return
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from io import StringIO
        from tkinter import simpledialog

        ctk = self.ctk

        self.encabezado_visual(
            titulo_accion,
            "Sistema de gestión académica"
        )

        salida = StringIO()

        def mostrar_salida():

            texto = salida.getvalue()

            salida.seek(0)
            salida.truncate(0)

            self.mostrar_resultado_visual(texto)

        def entrada_visual(pregunta=""):

            contexto = salida.getvalue()

            mostrar_salida()

            mensaje = (
                contexto[-3000:] + "\\n\\n" + pregunta
                if contexto.strip()
                else pregunta
            )

            respuesta = simpledialog.askstring(
                "AsignaDoc",
                mensaje,
                parent=self.ventana
            )

            if respuesta is None:
                raise Cancelar

            return respuesta

        def confirmar_visual(pregunta):

            mostrar_salida()

            return self.messagebox.askyesno(
                "Confirmar operación",
                pregunta,
                parent=self.ventana
            )

        def elegir_visual(campo, opciones):

            mostrar_salida()

            if not opciones:
                raise ValueError(f"No hay opciones para {campo}.")

            ventana = ctk.CTkToplevel(self.ventana)
            ventana.title(campo)
            ventana.geometry("650x500")
            ventana.transient(self.ventana)

            resultado = {"valor": None}

            ctk.CTkLabel(
                ventana,
                text=campo,
                font=("Arial", 22, "bold")
            ).pack(pady=15)

            buscador = ctk.CTkEntry(
                ventana,
                placeholder_text="Buscar..."
            )

            buscador.pack(
                fill="x",
                padx=20,
                pady=5
            )

            lista = ctk.CTkScrollableFrame(ventana)

            lista.pack(
                fill="both",
                expand=True,
                padx=20,
                pady=10
            )

            def seleccionar(clave):

                resultado["valor"] = clave
                ventana.destroy()

            def cargar_opciones(evento=None):

                for elemento in lista.winfo_children():
                    elemento.destroy()

                filtro = buscador.get().lower().strip()

                for clave, etiqueta in sorted(opciones.items()):

                    texto = f"{clave} · {etiqueta}"

                    if filtro not in texto.lower():
                        continue

                    ctk.CTkButton(
                        lista,
                        text=texto,
                        anchor="w",
                        height=40,
                        fg_color=self.colores["verde"],
                        command=lambda c=clave: seleccionar(c)
                    ).pack(
                        fill="x",
                        padx=5,
                        pady=4
                    )

            buscador.bind("<KeyRelease>", cargar_opciones)

            cargar_opciones()

            ctk.CTkButton(
                ventana,
                text="Cancelar",
                fg_color="#B94B4B",
                command=ventana.destroy
            ).pack(pady=15)

            ventana.wait_visibility()
            ventana.grab_set()

            self.ventana.wait_window(ventana)

            if resultado["valor"] is None:
                raise Cancelar

            return resultado["valor"]

        def mostrar_tabla(columnas, filas):

            mostrar_salida()

            self.tabla_visual(columnas, filas)

        try:

            with redirect_stdout(salida):

                with patch(
                    "builtins.input",
                    entrada_visual
                ), patch.dict(
                    globals(),
                    {
                        "tabla": mostrar_tabla,
                        "elegir": elegir_visual,
                        "confirmar": confirmar_visual
                    }
                ):

                    accion()

        except Cancelar:

            self.mostrar_resultado_visual(
                "Operación cancelada."
            )

        except Exception as error:

            self.messagebox.showerror(
                "Error de operación",
                mensaje_error(error),
                parent=self.ventana
            )

        finally:

            mostrar_salida()

        ctk.CTkButton(
            self.area,
            text="Volver al panel principal",
            command=self.panel_principal_visual,
            fg_color=self.colores["verde"],
            height=40
        ).pack(
            anchor="w",
            padx=25,
            pady=20
        )


    def cerrar_interfaz(self):

        if self.borrador:

            respuesta = self.messagebox.askyesno(
                "Clases pendientes",
                (
                    f"Tienes {len(self.borrador)} "
                    "clases sin guardar. "
                    "¿Deseas salir y descartarlas?"
                ),
                parent=self.ventana
            )

            if not respuesta:
                return

        self.ventana.destroy()



    # ========================================================
    # CARGA ACADEMICA - ASIGNADOC
    # ========================================================

    def leer_excel_academico(self, archivo):

        from openpyxl import load_workbook

        libro = load_workbook(
            archivo,
            read_only=True,
            data_only=True
        )

        try:

            hoja = libro["Sheet1"]

            encabezados = next(
                hoja.iter_rows(
                    min_row=4,
                    max_row=4,
                    max_col=9,
                    values_only=True
                )
            )

            esperados = (
                "no",
                "docente",
                "espacio curricular",
                "horas",
                "grado",
                "modalidad",
                "sección",
                "jornada",
                "area"
            )

            actuales = tuple(
                str(x or "").strip().casefold()
                for x in encabezados
            )

            if actuales != esperados:

                raise ValueError(
                    "El Excel no tiene la estructura académica esperada."
                )

            datos = []

            for numero, fila in enumerate(
                hoja.iter_rows(
                    min_row=5,
                    max_col=9,
                    values_only=True
                ),
                start=5
            ):

                if not any(
                    x is not None for x in fila
                ):
                    continue

                referencia, docente, materia, horas, grado, modalidad, seccion, jornada, area = fila

                if not docente or not materia:

                    raise ValueError(
                        f"Información incompleta en la fila {numero}."
                    )

                if isinstance(horas, bool) or not isinstance(horas, (int, float)):

                    raise ValueError(
                        f"Horas inválidas en la fila {numero}."
                    )

                if horas <= 0 or horas != int(horas):

                    raise ValueError(
                        f"Horas inválidas en la fila {numero}."
                    )

                turno = str(jornada or "").strip().title()

                if turno not in ("Matutina", "Vespertina"):

                    raise ValueError(
                        f"Jornada inválida en la fila {numero}."
                    )

                datos.append({
                    "fila": numero,
                    "referencia": referencia,
                    "docente": str(docente).strip(),
                    "materia": str(materia).strip(),
                    "horas": int(horas),
                    "grado": str(grado or "").strip(),
                    "modalidad": str(modalidad or "").strip(),
                    "seccion": str(seccion or "").strip(),
                    "jornada": turno,
                    "area": str(area or "").strip()
                })

            if not datos:

                raise ValueError(
                    "El archivo no contiene cargas académicas."
                )

            return datos

        finally:

            libro.close()



    # ========================================================
    # INTEGRACION ACADEMICA CON ORACLE
    # ========================================================

    def conexion_academica(self):

        import oracledb

        # Reutilizar la conexión existente del repositorio.
        for objeto in vars(self.repo).values():

            if isinstance(objeto, oracledb.Connection):
                return objeto

        raise RuntimeError(
            "No se encontró la conexión Oracle del repositorio."
        )


    def guardar_carga_academica(self, archivo, datos, anio_esperado=None):

        import hashlib
        from pathlib import Path

        archivo = Path(archivo)

        if not datos:
            raise ValueError(
                "El archivo no contiene registros académicos."
            )

        huella = hashlib.sha256(
            archivo.read_bytes()
        ).hexdigest()

        # Validar todos los registros antes de escribir.
        for dato in datos:

            fila = dato["fila"]

            try:
                grado = int(dato["grado"])
            except (ValueError, TypeError):
                raise ValueError(
                    f"Grado inválido en la fila {fila}."
                )

            if grado not in range(7, 13):
                raise ValueError(
                    f"Grado fuera del rango permitido en fila {fila}."
                )

            for campo in (
                "docente",
                "materia",
                "modalidad",
                "seccion"
            ):

                if not str(dato.get(campo) or "").strip():

                    raise ValueError(
                        f"Campo {campo} vacío en fila {fila}."
                    )

            if dato["horas"] <= 0:

                raise ValueError(
                    f"Horas inválidas en fila {fila}."
                )

            if dato["jornada"].upper() not in (
                "MATUTINA",
                "VESPERTINA"
            ):

                raise ValueError(
                    f"Jornada inválida en fila {fila}."
                )

        conexion = self.conexion_academica()

        with self.transaccion_academica_auditada("IMPORTAR_CARGA") as evento:

            with conexion.cursor() as cursor:

                # Buscar y bloquear el periodo académico.
                cursor.execute(
                    """
                    SELECT id
                    FROM periodos_academicos
                    WHERE anio = :anio
                    AND estado = 'ACTIVO'
                    FOR UPDATE
                    """,
                    anio=self.anio_activo_institucional(cursor, esperado=anio_esperado)
                )

                periodo = cursor.fetchone()

                if periodo is None:

                    raise ValueError(
                        "El periodo académico activo ya no está disponible."
                    )

                periodo_id = periodo[0]

                # Evitar archivos duplicados.
                cursor.execute(
                    """
                    SELECT id, estado
                    FROM importaciones_excel
                    WHERE periodo_id = :periodo
                    AND huella_archivo = :huella
                    """,
                    periodo=periodo_id,
                    huella=huella
                )

                existente = cursor.fetchone()

                if existente:

                    if existente[1] == "IMPORTADO":

                        raise ValueError(
                            "Este archivo ya es la carga académica actual."
                        )

                    raise ValueError(
                        "Este archivo ya existe en el historial."
                    )

                # Registrar la importación.
                cursor.execute(
                    """
                    INSERT INTO importaciones_excel (
                        periodo_id,
                        nombre_archivo,
                        huella_archivo,
                        cantidad_registros,
                        estado
                    )
                    VALUES (
                        :periodo,
                        :nombre,
                        :huella,
                        :cantidad,
                        'PENDIENTE'
                    )
                    """,
                    periodo=periodo_id,
                    nombre=archivo.name,
                    huella=huella,
                    cantidad=len(datos)
                )

                cursor.execute(
                    """
                    SELECT id
                    FROM importaciones_excel
                    WHERE periodo_id = :periodo
                    AND huella_archivo = :huella
                    """,
                    periodo=periodo_id,
                    huella=huella
                )

                importacion_id = cursor.fetchone()[0]

                # Obtener modalidades existentes.
                cursor.execute(
                    """
                    SELECT id, nombre
                    FROM modalidades
                    """
                )

                modalidades = {
                    nombre: identificador
                    for identificador, nombre
                    in cursor.fetchall()
                }

                registros = []

                for dato in datos:

                    modalidad = dato["modalidad"].strip()

                    if modalidad not in modalidades:

                        cursor.execute(
                            """
                            INSERT INTO modalidades (
                                nombre,
                                estado
                            )
                            VALUES (
                                :nombre,
                                'ACTIVO'
                            )
                            """,
                            nombre=modalidad
                        )

                        cursor.execute(
                            """
                            SELECT id
                            FROM modalidades
                            WHERE nombre = :nombre
                            """,
                            nombre=modalidad
                        )

                        modalidades[modalidad] = (
                            cursor.fetchone()[0]
                        )

                    referencia = dato.get("referencia")

                    registros.append({

                        "importacion": importacion_id,

                        "fila": dato["fila"],

                        "referencia": (
                            str(referencia)
                            if referencia is not None
                            else None
                        ),

                        "docente": dato["docente"].strip(),

                        "materia": dato["materia"].strip(),

                        "horas": int(dato["horas"]),

                        "grado": int(dato["grado"]),

                        "modalidad": modalidades[modalidad],

                        "seccion": dato["seccion"].strip(),

                        "jornada": dato["jornada"].upper(),

                        "area": dato.get("area") or None

                    })

                # Insertar todos los registros académicos.
                cursor.executemany(
                    """
                    INSERT INTO carga_academica (
                        importacion_id,
                        fila_excel,
                        referencia_excel,
                        nombre_docente,
                        espacio_curricular,
                        horas_clase,
                        grado,
                        modalidad_id,
                        seccion,
                        jornada,
                        area
                    )
                    VALUES (
                        :importacion,
                        :fila,
                        :referencia,
                        :docente,
                        :materia,
                        :horas,
                        :grado,
                        :modalidad,
                        :seccion,
                        :jornada,
                        :area
                    )
                    """,
                    registros
                )

                # Verificar la integridad de la importación.
                cursor.execute(
                    """
                    SELECT COUNT(*),
                           NVL(SUM(horas_clase), 0)
                    FROM carga_academica
                    WHERE importacion_id = :id
                    """,
                    id=importacion_id
                )

                cantidad, horas = cursor.fetchone()

                if cantidad != len(datos):

                    raise RuntimeError(
                        "La cantidad de registros no coincide."
                    )

                if horas != sum(x["horas"] for x in datos):

                    raise RuntimeError(
                        "El total de horas no coincide."
                    )

                # Conservar las importaciones anteriores.
                cursor.execute(
                    """
                    UPDATE importaciones_excel
                    SET estado = 'REEMPLAZADO'
                    WHERE periodo_id = :periodo
                    AND estado = 'IMPORTADO'
                    """,
                    periodo=periodo_id
                )

                # Activar la nueva carga académica.
                cursor.execute(
                    """
                    UPDATE importaciones_excel
                    SET estado = 'IMPORTADO'
                    WHERE id = :id
                    """,
                    id=importacion_id
                )

            evento["objetivo"] = importacion_id
            evento["periodo"] = periodo_id

        return len(datos)


    def leer_carga_academica_bd(self, anio=None):
        conexion = self.conexion_academica()
        with self.repo.transaccion(escritura=False):
            with conexion.cursor() as cursor:
                cursor.execute("""
                    SELECT v.fila_excel, v.referencia_excel, v.nombre_docente,
                           v.espacio_curricular, v.horas_clase, v.grado,
                           v.modalidad, v.seccion, v.jornada, v.area,
                           v.materia_id, m.nombre
                    FROM vw_carga_academica v
                    LEFT JOIN materias m ON m.id = v.materia_id
                    WHERE v.anio = :anio
                    ORDER BY v.fila_excel
                """, anio=self.anio_activo_institucional(cursor, esperado=anio))
                filas = cursor.fetchall()

        return [{
            "fila": f[0], "referencia": f[1], "docente": f[2],
            "materia_original": f[3], "materia": f[11] or f[3],
            "materia_id": f[10] if f[11] is not None else None,
            "materia_clave": ("ID", f[10]) if f[10] is not None and f[11] is not None
                             else ("ORIGEN", " ".join(f[3].split()).casefold()),
            "horas": int(f[4]), "grado": str(f[5]), "modalidad": f[6],
            "seccion": f[7], "jornada": f[8].strip().title(), "area": f[9] or ""
        } for f in filas]


    def importar_excel_academico(self):

        from tkinter import filedialog

        archivo = filedialog.askopenfilename(
            title="Seleccionar archivo académico",
            filetypes=[
                ("Archivos Excel", "*.xlsx")
            ],
            parent=self.ventana
        )

        if not archivo:
            return

        try:

            anio = self.anio_activo_institucional()
            datos = self.leer_excel_academico(archivo)

            docentes = len({
                x["docente"].casefold()
                for x in datos
            })

            materias = len({
                x["materia"].casefold()
                for x in datos
            })

            horas = sum(
                x["horas"] for x in datos
            )

            respuesta = self.messagebox.askyesno(
                "Confirmar importación académica",
                (
                    f"Periodo académico: {anio}\\n\\n"
                    f"Docentes / referencias: {docentes}\\n"
                    f"Asignaturas: {materias}\\n"
                    f"Registros: {len(datos)}\\n"
                    f"Horas clase: {horas}\\n\\n"
                    "Esta operación actualizará la carga académica "
                    "vigente y conservará las importaciones anteriores.\\n\\n"
                    "¿Deseas continuar?"
                ),
                parent=self.ventana
            )

            if not respuesta:
                return

            cantidad = self.guardar_carga_academica(
                archivo,
                datos,
                anio_esperado=anio
            )

            self.messagebox.showinfo(
                "Importación completada",
                (
                    f"Se guardaron {cantidad} registros "
                    "académicos correctamente.\\n\\n"
                    "La información ya está almacenada "
                    "en el sistema."
                ),
                parent=self.ventana
            )

            self.carga_academica_visual()

        except Exception as error:

            self.messagebox.showerror(
                "Error de importación",
                str(error),
                parent=self.ventana
            )


    def carga_academica_visual(self):

        if not self.permitir_gestion_academica():
            return
        from pathlib import Path
        from collections import defaultdict

        ctk = self.ctk

        self.encabezado_visual(
            "Carga académica",
            "Distribución semanal de docentes y espacios curriculares"
        )

        ctk.CTkButton(
            self.area,
            text="Importar o actualizar Excel",
            command=self.importar_excel_academico,
            height=42,
            fg_color=self.colores["verde"]
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )


        try:

            anio = self.anio_activo_institucional()
            datos = self.leer_carga_academica_bd(anio)

        except Exception as error:

            self.messagebox.showerror(
                "Error de lectura",
                str(error),
                parent=self.ventana
            )

            return

        if not datos:

            ctk.CTkLabel(
                self.area,
                text=(
                    "Todavía no se ha importado "
                    f"la carga académica del periodo {anio}."
                ),
                font=("Arial", 15)
            ).pack(pady=30)

            return

        docentes = {
            x["docente"].casefold()
            for x in datos
        }

        materias = {
            x["materia_clave"]
            for x in datos
        }

        total_horas = sum(
            x["horas"] for x in datos
        )

        tarjetas = ctk.CTkFrame(
            self.area,
            fg_color="transparent"
        )

        tarjetas.pack(
            fill="x",
            padx=18,
            pady=10
        )

        for i in range(4):

            tarjetas.grid_columnconfigure(
                i,
                weight=1
            )

        self.tarjeta_visual(
            tarjetas,
            "Docentes / referencias",
            len(docentes),
            0
        )

        self.tarjeta_visual(
            tarjetas,
            "Asignaturas",
            len(materias),
            1
        )

        self.tarjeta_visual(
            tarjetas,
            "Registros",
            len(datos),
            2
        )

        self.tarjeta_visual(
            tarjetas,
            "Horas docentes",
            total_horas,
            3
        )

        ctk.CTkLabel(
            self.area, text=f"Indicadores globales del periodo {anio}",
            text_color=self.colores["gris"]
        ).pack(anchor="w", padx=25)
        filtros = ctk.CTkFrame(
            self.area,
            fg_color="#FFFFFF"
        )

        filtros.pack(
            fill="x",
            padx=25,
            pady=15
        )

        ctk.CTkLabel(
            filtros,
            text="Jornada",
            font=("Arial", 14, "bold")
        ).pack(
            side="left",
            padx=15,
            pady=15
        )

        jornada = ctk.StringVar(
            value="Todas"
        )

        ctk.CTkLabel(
            filtros,
            text="Vista",
            font=("Arial", 14, "bold")
        ).pack(
            side="right",
            padx=15
        )

        vista = ctk.StringVar(
            value="Por asignatura"
        )

        alcance = ctk.CTkLabel(self.area, text="")
        alcance.pack(anchor="w", padx=25)
        contenedor = ctk.CTkFrame(
            self.area,
            fg_color="transparent"
        )

        contenedor.pack(
            fill="both",
            expand=True
        )

        def actualizar(*args):

            for widget in contenedor.winfo_children():

                widget.destroy()

            seleccion = jornada.get()

            registros = [
                x for x in datos
                if seleccion == "Todas"
                or x["jornada"] == seleccion
            ]

            alcance.configure(text=(
                f"Jornada: {seleccion} | {len(registros)} registros | "
                f"{sum(x['horas'] for x in registros)} horas docentes"
            ))
            area_original = self.area

            self.area = contenedor

            try:

                if vista.get() == "Por docente":

                    resumen = defaultdict(
                        lambda: [0, 0]
                    )

                    nombres = {}

                    for x in registros:

                        clave = x["docente"].casefold()

                        nombres.setdefault(
                            clave,
                            x["docente"]
                        )

                        indice = (
                            0 if x["jornada"] == "Matutina"
                            else 1
                        )

                        resumen[clave][indice] += x["horas"]

                    filas = []

                    for clave, horas in sorted(
                        resumen.items()
                    ):

                        matutina, vespertina = horas

                        total = matutina + vespertina

                        filas.append((
                            nombres[clave],
                            matutina if seleccion != "Vespertina" else "—",
                            vespertina if seleccion != "Matutina" else "—",
                            total
                        ))

                    self.tabla_visual(
                        (
                            "Docente",
                            "Matutina",
                            "Vespertina",
                            "Total semanal" if seleccion == "Todas" else "Total del filtro"
                        ),
                        filas
                    )

                else:

                    filas = [

                        (
                            x["docente"],
                            x["materia"],
                            x["horas"],
                            x["grado"],
                            x["modalidad"],
                            x["seccion"],
                            x["jornada"],
                            x["area"]
                        )

                        for x in registros
                    ]

                    self.tabla_visual(
                        (
                            "Docente",
                            "Asignatura",
                            "Horas",
                            "Grado",
                            "Modalidad",
                            "Sección",
                            "Jornada",
                            "Área"
                        ),
                        filas
                    )

            finally:

                self.area = area_original

        ctk.CTkOptionMenu(
            filtros,
            values=[
                "Todas",
                "Matutina",
                "Vespertina"
            ],
            variable=jornada,
            command=actualizar,
            fg_color=self.colores["verde"]
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkOptionMenu(
            filtros,
            values=[
                "Por asignatura",
                "Por docente"
            ],
            variable=vista,
            command=actualizar,
            fg_color=self.colores["verde"]
        ).pack(
            side="right",
            padx=10
        )

        def limpiar_filtros():
            jornada.set("Todas")
            vista.set("Por asignatura")
            actualizar()

        ctk.CTkButton(filtros, text="Limpiar filtros",
                      command=limpiar_filtros,
                      fg_color=self.colores["verde"]).pack(side="left", padx=10)
        actualizar()

        ctk.CTkLabel(
            self.area,
            text="Carga semanal requerida. No representa clases calendarizadas.",
            font=("Arial", 13),
            text_color=self.colores["gris"]
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )


    def menu(
        self,
        encabezado,
        acciones,
        principal=False
    ):

        while True:

            titulo(encabezado)

            if self.borrador:
                print(
                    f"Borrador · "
                    f"{len(self.borrador)} clases sin guardar\n"
                )

            for n, (texto, _) in enumerate(acciones, 1):
                print(f"  {n}. {texto}")

            print(
                "  0. Salir"
                if principal
                else "  0. Regresar"
            )

            opcion = input(
                "\nSeleccione una opción > "
            ).strip()

            if opcion == "0":

                if (
                    principal
                    and self.borrador
                    and not confirmar(
                        "¿Salir y descartar el borrador?"
                    )
                ):
                    continue

                return

            if opcion not in {
                str(i)
                for i in range(1, len(acciones) + 1)
            }:

                print("Opción inválida.")
                continue

            texto, accion = acciones[int(opcion) - 1]

            try:

                if principal:
                    if not self.permitir_gestion_academica():
                        return
                    accion()
                    continue

                titulo(texto)

                if not self.permitir_gestion_academica():
                    return
                accion()

            except Cancelar:

                print("Operación cancelada.")
                continue

            except (EOFError, KeyboardInterrupt):
                raise

            except Exception as error:

                print(
                    "No se completó la operación. "
                    f"{mensaje_error(error)}"
                )

            input("\nPresione Enter para continuar...")


    # ========================================================
    # MENÚ PRINCIPAL
    # ========================================================

    def menu_principal(self):

        self.menu(
            "SISTEMA ESCUELA   /   MENÚ PRINCIPAL",

            [
                (
                    "Consultar horarios y horas por docente",
                    self.menu_horarios
                ),
                (
                    "Programar clases y revisar el borrador",
                    self.menu_clases
                ),
                (
                    "Docentes y materias",
                    self.menu_docentes
                ),
                (
                    "Grupos, jornadas y bloques",
                    self.menu_grupos
                ),
                (
                    "Historial de validaciones",
                    self.menu_historial
                ),
                (
                    "Excel y archivos JSON",
                    self.menu_archivos
                )
            ],

            principal=True
        )


    # ========================================================
    # 1. CONSULTAR HORARIOS
    # ========================================================

    def menu_horarios(self):

        self.menu(
            "HORARIOS GUARDADOS",

            [
                ("Editar horario manualmente", self.editar_horario_visual),
                ("Deshacer última edición manual", self.deshacer_edicion_motor_visual),
                ("Guardar propuesta en Oracle", self.guardar_propuesta_oracle),
                ("Historial de propuestas guardadas", self.historial_propuestas_oracle),
                ("Cuadrícula semanal de propuestas", self.cuadricula_horario_visual),
                ("Depurar y optimizar horario", self.optimizar_horario_visual),
                ("Generar horario automático", self.generar_horario_visual),
                ("Consultar propuesta generada", self.ver_propuesta_motor),
                ("Diagnóstico del motor", self.diagnostico_motor_visual),
                (
                    "Ver horario semanal oficial",
                    self.ver_horario
                ),
                (
                    "Consultar carga académica por docente",
                    self.ver_carga
                )
            ]
        )


    def previsualizar_movimientos_motor(
        self,
        entrada,
        filas,
        cambios
    ):

        import copy

        nuevas = copy.deepcopy(filas)

        indice = {
            (f["demanda_id"], f["bloque_id"]): f
            for f in nuevas
        }

        errores = []

        F = entrada["franjas"]

        # =========================================
        # 1. PREPARAR MOVIMIENTOS SIN ALTERAR ORIGINAL
        # =========================================

        for k, c in cambios.items():

            f = indice.get(k)

            if f is None:

                errores.append(
                    f"Bloque {k} inexistente."
                )

                continue

            j = f["jornada_id"]
            h = f["duracion"]

            dia = c["dia"]
            n = c["franja_inicio"]

            if (
                dia not in DIAS
                or not 1 <= n <= 8
                or n + h - 1 > 8
                or any(
                    (j, s) not in F
                    for s in range(n, n + h)
                )
            ):

                errores.append(
                    f"Bloque {k}: "
                    "destino fuera de su jornada."
                )

                continue

            f.update(
                dia=dia,
                franja_inicio=n,
                inicio_min=F[j, n][0],
                fin_min=F[j, n + h - 1][1],
                espacio_ids=tuple(c["espacio_ids"])
            )

        if errores:

            return nuevas, errores

        # Reutilizar el validador ya incorporado.

        errores = self.validar_propuesta_motor(
            entrada,
            nuevas
        )

        nuevas.sort(
            key=lambda f: (
                f["dia"],
                f["inicio_min"],
                f["grupo_id"]
            )
        )

        return nuevas, errores


    def editar_horario_visual(self, bloque_inicial=None, movimientos_iniciales=None, propuesta_esperada=None):

        if not self.permitir_gestion_academica():
            return
        from tkinter import StringVar, BooleanVar
        from datetime import datetime
        import unicodedata

        if not hasattr(self, "area"):

            print(
                "El editor requiere la interfaz gráfica."
            )

            return

        if getattr(self, "_motor_en_curso", False):

            print("Espere a que finalice el motor.")

            return

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            not propuesta
            or not propuesta[1].get("filas")
            or propuesta[1]["estado"] not in (
                "FEASIBLE",
                "OPTIMAL",
                "VALIDADO_MANUAL"
            )
        ):

            print(
                "Primero genere o cargue "
                "una propuesta válida."
            )

            return

        entrada, base = propuesta

        filas = base["filas"]

        indice = {
            (f["demanda_id"], f["bloque_id"]): f
            for f in filas
        }

        F, G, D, E, M = (
            entrada[k]
            for k in (
                "franjas",
                "grupos",
                "docentes",
                "espacios",
                "materias"
            )
        )

        # Entrada opcional desde la cuadrícula.

        pendientes = {}

        try:

            if (
                propuesta_esperada is not None
                and propuesta_esperada is not propuesta
            ):
                raise ValueError(
                    "La propuesta cambió. Actualice la cuadrícula."
                )

            if (
                bloque_inicial is not None
                and bloque_inicial not in indice
            ):
                raise ValueError(
                    "El bloque seleccionado ya no existe."
                )

            if movimientos_iniciales is not None:

                if not isinstance(movimientos_iniciales, dict):
                    raise ValueError(
                        "Formato de movimientos incorrecto."
                    )

                for k, c in movimientos_iniciales.items():

                    if k not in indice or not isinstance(c, dict):
                        raise ValueError(
                            "Movimiento de bloque desconocido."
                        )

                    f = indice[k]

                    dia = c["dia"]
                    n = c["franja_inicio"]

                    espacios = tuple(c["espacio_ids"])

                    j = f["jornada_id"]
                    h = f["duracion"]

                    if (
                        dia not in DIAS
                        or type(n) is not int
                        or not 1 <= n <= 8
                        or n + h - 1 > 8
                        or any(
                            (j, s) not in F
                            for s in range(n, n + h)
                        )
                    ):
                        raise ValueError(
                            "El bloque no cabe en el destino."
                        )

                    candidatos = entrada["demandas"][
                        k[0]
                    ]["bloques"][k[1]]["espacios"]

                    if (
                        len(espacios) != len(candidatos)
                        or any(
                            e not in opciones or e not in E
                            for e, opciones in zip(
                                espacios, candidatos
                            )
                        )
                    ):
                        raise ValueError(
                            "Espacios incompatibles con el bloque."
                        )

                    if (
                        dia,
                        n,
                        espacios
                    ) != (
                        f["dia"],
                        f["franja_inicio"],
                        tuple(f["espacio_ids"])
                    ):
                        pendientes[k] = dict(
                            dia=dia,
                            franja_inicio=n,
                            espacio_ids=espacios
                        )

        except (ValueError, KeyError, TypeError) as error:

            self.messagebox.showwarning(
                "Movimiento inicial",
                str(error),
                parent=self.ventana
            )

            return
        seleccion = {}

        ctk = self.ctk

        # =========================================
        # 2. VENTANA DEL EDITOR MANUAL
        # =========================================

        ventana = ctk.CTkToplevel(
            self.ventana
        )

        ventana.title(
            "AsignaDoc · Editor manual"
        )

        ventana.geometry("920x720")
        ventana.transient(self.ventana)

        area = ctk.CTkScrollableFrame(
            ventana,
            fg_color="#FFFFFF"
        )

        area.pack(
            fill="both",
            expand=True,
            padx=12,
            pady=12
        )

        def rotulo(texto):

            ctk.CTkLabel(
                area,
                text=texto,
                text_color=self.colores["texto"]
            ).pack(
                anchor="w",
                padx=14,
                pady=(8, 3)
            )

        def opcion(var, values, command=None):

            w = ctk.CTkOptionMenu(
                area,
                variable=var,
                values=values,
                command=command,
                fg_color=self.colores["verde"]
            )

            w.pack(
                fill="x",
                padx=14,
                pady=3
            )

            return w

        def boton(texto, command):

            w = ctk.CTkButton(
                area,
                text=texto,
                command=command,
                fg_color=self.colores["verde"]
            )

            w.pack(
                fill="x",
                padx=14,
                pady=4
            )

            return w

        def normal(t):

            return "".join(
                c for c in unicodedata.normalize(
                    "NFKD",
                    str(t).casefold()
                )
                if not unicodedata.combining(c)
            )

        def hora(m):

            return (
                f"{int(m) // 60:02d}:"
                f"{int(m) % 60:02d}"
            )

        def materia(m):

            return M.get(
                m,
                f"Materia ID {m}"
            )

        def descripcion(k, f):

            return (
                f"{G[f['grupo_id']]['nombre']} · "
                f"{DIAS[f['dia']]} "
                f"{hora(f['inicio_min'])}–"
                f"{hora(f['fin_min'])} · "
                + " / ".join(
                    materia(m)
                    for m in f["materia_ids"]
                )
                + f" · ID {k[0]}/{k[1]}"
            )

        rotulo(
            "Editor de bloques completos · cambios en borrador"
        )

        rotulo("Filtrar sección")

        grupos = {
            "Todas las secciones": None
        }

        grupos.update({
            f"{g['nombre']} · {g['turno']} · ID {i}": i
            for i, g in G.items()
        })

        grupo_var = StringVar(
            master=ventana,
            value="Todas las secciones"
        )

        grupo_selector = opcion(
            grupo_var,
            list(grupos)
        )

        buscar = ctk.CTkEntry(
            area,
            placeholder_text=(
                "Buscar grupo, docente, asignatura o día"
            )
        )

        buscar.pack(
            fill="x",
            padx=14,
            pady=6
        )

        rotulo("Bloque a modificar")

        bloque_var = StringVar(
            master=ventana,
            value="Seleccione"
        )

        bloque_selector = opcion(
            bloque_var,
            ["Seleccione"]
        )

        detalle = ctk.CTkLabel(
            area,
            text="",
            wraplength=760,
            justify="left",
            text_color=self.colores["texto"]
        )

        detalle.pack(
            fill="x",
            padx=14,
            pady=6
        )

        dia_var = StringVar(
            master=ventana,
            value=DIAS[min(DIAS)]
        )

        franja_var = StringVar(
            master=ventana,
            value="Seleccione"
        )

        rotulo("Día de destino")

        opcion(
            dia_var,
            list(DIAS.values())
        )

        rotulo("Primera franja del bloque")

        franja_selector = opcion(
            franja_var,
            ["Seleccione"]
        )

        recursos_panel = ctk.CTkFrame(
            area,
            fg_color="#F4F7F9"
        )

        recursos_panel.pack(
            fill="x",
            padx=14,
            pady=6
        )

        roles = []
        mapa_franjas = {}
        mapa_bloques = {}

        alerta = BooleanVar(
            master=ventana,
            value=True
        )

        # =========================================
        # 3. REPORTE DE VALIDACIÓN
        # =========================================

        def refrescar_reporte(
            errores=None,
            extra=""
        ):

            if errores is None:

                _, errores = self.previsualizar_movimientos_motor(
                    entrada,
                    filas,
                    pendientes
                )

            textos = [
                f"Movimientos preparados: {len(pendientes)}"
            ]

            for k, c in pendientes.items():

                f = indice[k]

                textos.append(
                    f"{descripcion(k, f)} → "
                    f"{DIAS[c['dia']]} · "
                    f"franja {c['franja_inicio']}"
                )

                textos.append(
                    "Espacios: "
                    + " / ".join(
                        E[e]["nombre"]
                        for e in c["espacio_ids"]
                    )
                )

            textos.append("")

            if extra:

                textos.append(extra)

            if errores:

                textos.append(
                    f"Bloqueantes: {len(errores)}"
                )

                textos.extend(errores)

            elif pendientes:

                textos.append(
                    "VALIDADO: el conjunto conserva "
                    "todas las restricciones."
                )

            else:

                textos.append(
                    "Sin movimientos. Puede preparar "
                    "varios antes de aplicar."
                )

            reporte.configure(
                state="normal"
            )

            reporte.delete(
                "1.0",
                "end"
            )

            reporte.insert(
                "1.0",
                chr(10).join(textos)
            )

            reporte.configure(
                state="disabled"
            )

            aplicar_btn.configure(
                state=(
                    "normal"
                    if pendientes and not errores
                    else "disabled"
                )
            )

        # =========================================
        # 4. SELECCIÓN DE BLOQUES Y ESPACIOS
        # =========================================

        def cargar_bloque(_=None):

            roles.clear()
            mapa_franjas.clear()
            seleccion.clear()

            for w in recursos_panel.winfo_children():

                w.destroy()

            k = mapa_bloques.get(
                bloque_var.get()
            )

            if k is None:

                detalle.configure(
                    text="No hay bloques que coincidan."
                )

                franja_selector.configure(
                    values=["Seleccione"]
                )

                franja_var.set("Seleccione")

                return

            f = indice[k]

            c = pendientes.get(k, f)

            seleccion["k"] = k

            dia_var.set(
                DIAS[c["dia"]]
            )

            j = f["jornada_id"]
            h = f["duracion"]

            for n in range(1, 10 - h):

                if all(
                    (j, s) in F
                    for s in range(n, n + h)
                ):

                    etiqueta = (
                        f"Franja {n} · "
                        f"{hora(F[j, n][0])}–"
                        f"{hora(F[j, n + h - 1][1])}"
                    )

                    mapa_franjas[etiqueta] = n

            franja_selector.configure(
                values=(
                    list(mapa_franjas)
                    or ["Seleccione"]
                )
            )

            franja_var.set(
                next(
                    (
                        t for t, n in mapa_franjas.items()
                        if n == c["franja_inicio"]
                    ),
                    "Seleccione"
                )
            )

            detalle.configure(
                text=(
                    f"{h} horas · {f['regla']} · "
                    + " / ".join(
                        D[d]["nombre"]
                        for d in f["docente_ids"]
                    )
                )
            )

            bl = entrada["demandas"][
                k[0]
            ]["bloques"][k[1]]

            for rol, candidatos in enumerate(
                bl["espacios"]
            ):

                mapa = {
                    f"{E[e]['nombre']} · ID {e}": e
                    for e in candidatos
                }

                var = StringVar(
                    master=ventana,
                    value=next(
                        (
                            t for t, e in mapa.items()
                            if e == c["espacio_ids"][rol]
                        ),
                        "Seleccione"
                    )
                )

                ctk.CTkLabel(
                    recursos_panel,
                    text=(
                        f"{materia(f['materia_ids'][rol])} · "
                        f"{D[f['docente_ids'][rol]]['nombre']}"
                    ),
                    text_color=self.colores["texto"],
                    wraplength=760
                ).pack(
                    anchor="w",
                    padx=12,
                    pady=(8, 3)
                )

                ctk.CTkOptionMenu(
                    recursos_panel,
                    variable=var,
                    values=list(mapa) or ["Seleccione"],
                    fg_color=self.colores["verde"]
                ).pack(
                    fill="x",
                    padx=12,
                    pady=4
                )

                roles.append(
                    (var, mapa)
                )

        def actualizar_bloques(_=None):

            anterior = mapa_bloques.get(bloque_var.get()) or bloque_inicial

            mapa_bloques.clear()

            gid = grupos[
                grupo_var.get()
            ]

            termino = normal(
                buscar.get()
            )

            for k, f in sorted(
                indice.items(),
                key=lambda p: (
                    G[p[1]["grupo_id"]]["nombre"],
                    p[1]["dia"],
                    p[1]["inicio_min"]
                )
            ):

                etiqueta = descripcion(k, f)

                contenido = (
                    etiqueta
                    + " "
                    + " ".join(
                        D[d]["nombre"]
                        for d in f["docente_ids"]
                    )
                )

                if (
                    (gid is None or f["grupo_id"] == gid)
                    and termino in normal(contenido)
                ):

                    mapa_bloques[etiqueta] = k

            valores = list(mapa_bloques)

            bloque_selector.configure(
                values=valores or ["Sin coincidencias"]
            )

            bloque_var.set(
                next(
                    (
                        t for t, k in mapa_bloques.items()
                        if k == anterior
                    ),
                    valores[0]
                    if valores
                    else "Sin coincidencias"
                )
            )

            cargar_bloque()

        # =========================================
        # 5. PREPARAR O RETIRAR MOVIMIENTOS
        # =========================================

        def preparar():

            k = seleccion.get("k")

            if (
                k is None
                or franja_var.get() not in mapa_franjas
            ):

                self.messagebox.showwarning(
                    "Movimiento",
                    "Seleccione bloque y franja.",
                    parent=ventana
                )

                return

            if any(
                var.get() not in mapa
                for var, mapa in roles
            ):

                self.messagebox.showwarning(
                    "Movimiento",
                    "Seleccione todos los espacios.",
                    parent=ventana
                )

                return

            dia = next(
                d for d, t in DIAS.items()
                if t == dia_var.get()
            )

            c = dict(
                dia=dia,
                franja_inicio=mapa_franjas[
                    franja_var.get()
                ],
                espacio_ids=tuple(
                    mapa[var.get()]
                    for var, mapa in roles
                )
            )

            f = indice[k]

            if (
                c["dia"],
                c["franja_inicio"],
                c["espacio_ids"]
            ) == (
                f["dia"],
                f["franja_inicio"],
                tuple(f["espacio_ids"])
            ):

                pendientes.pop(k, None)

            else:

                pendientes[k] = c

            refrescar_reporte()

        def quitar():

            pendientes.pop(
                seleccion.get("k"),
                None
            )

            cargar_bloque()
            refrescar_reporte()

        def cancelar_pendientes():

            pendientes.clear()

            cargar_bloque()
            refrescar_reporte()

        def cerrar():

            if pendientes and not self.messagebox.askyesno(
                "Cambios sin aplicar",
                "¿Descartar los movimientos preparados?",
                parent=ventana
            ):

                return

            ventana.destroy()

        # =========================================
        # 6. APLICAR SOLAMENTE MOVIMIENTOS VÁLIDOS
        # =========================================

        def aplicar():

            if (
                getattr(self, "_propuesta_motor", None)
                is not propuesta
                or getattr(self, "_motor_en_curso", False)
            ):

                self.messagebox.showwarning(
                    "Propuesta modificada",
                    "Vuelva a abrir el editor.",
                    parent=ventana
                )

                return

            nuevas, errores = self.previsualizar_movimientos_motor(
                entrada,
                filas,
                pendientes
            )

            if errores or not pendientes:

                refrescar_reporte(errores)

                return

            if not self.messagebox.askyesno(
                "Aplicar lote",
                "¿Confirmar el conjunto de movimientos validados?",
                parent=ventana
            ):

                return

            try:

                actual = self.preparar_entrada_motor(
                    entrada["anio"]
                )

                if (
                    actual["errores"]
                    or self.huella_entrada_motor(actual)
                    != self.huella_entrada_motor(entrada)
                ):

                    refrescar_reporte(
                        actual["errores"]
                        or [
                            "La configuración académica cambió. "
                            "Genere una propuesta nueva."
                        ]
                    )

                    return

            except Exception as error:

                self.messagebox.showerror(
                    "Validación Oracle",
                    str(error),
                    parent=ventana
                )

                return

            # Recalcular las alertas de transición.

            avisos = list(
                actual["alertas"]
            )

            turnos_ocupados = set()

            for f in nuevas:

                j = f["jornada_id"]

                for d in f["docente_ids"]:

                    for n in range(
                        f["franja_inicio"],
                        f["franja_inicio"] + f["duracion"]
                    ):

                        turnos_ocupados.add(
                            (
                                d,
                                f["dia"],
                                F[j, n][2],
                                n
                            )
                        )

            if alerta.get():

                for d, dia, t, n in sorted(turnos_ocupados):

                    if (
                        t == "MATUTINA"
                        and n == 8
                        and (
                            d,
                            dia,
                            "VESPERTINA",
                            1
                        ) in turnos_ocupados
                    ):

                        avisos.append(
                            f"{D[d]['nombre']} · "
                            f"{DIAS[dia]}: "
                            "8ª matutina y 1ª vespertina."
                        )

            # Registrar el historial de movimientos.

            cambios_log = []

            for k, c in pendientes.items():

                f = indice[k]

                cambios_log.append(
                    dict(
                        demanda_id=k[0],
                        bloque_id=k[1],
                        anterior=dict(
                            dia=f["dia"],
                            franja_inicio=f["franja_inicio"],
                            espacio_ids=list(f["espacio_ids"])
                        ),
                        nuevo=dict(c)
                    )
                )

            nueva = dict(base)

            # Una edición manual no conserva
            # la certificación matemática anterior.

            for k in (
                "almacenado_id",
                "version",
                "objetivo",
                "cota",
                "comparacion"
            ):

                nueva.pop(k, None)

            nueva.update(
                estado="VALIDADO_MANUAL",
                modo="MANUAL",
                filas=nuevas,
                errores=[],
                alertas=avisos,
                segundos=0
            )

            nueva["ediciones_manuales"] = list(
                base.get("ediciones_manuales", [])
            ) + [
                dict(
                    fecha=datetime.now().astimezone().isoformat(
                        timespec="seconds"
                    ),
                    estado_anterior=base["estado"],
                    movimientos=cambios_log
                )
            ]

            if base.get("almacenado_id") is not None:

                nueva["version_origen"] = dict(
                    id=base["almacenado_id"],
                    version=base["version"]
                )

            historial = getattr(
                self,
                "_historial_edicion_motor",
                []
            )

            if (
                not historial
                or historial[-1][0] is not base
            ):

                historial = []

            historial.append(
                (nueva, propuesta)
            )

            self._historial_edicion_motor = historial

            self._propuesta_motor = (
                entrada,
                nueva
            )

            pendientes.clear()

            self.messagebox.showinfo(
                "Cambios aplicados",
                "Horario validado manualmente. "
                "No se ha guardado ni publicado en Oracle.",
                parent=ventana
            )

            ventana.destroy()

        # =========================================
        # 7. CONTROLES FINALES DEL EDITOR
        # =========================================

        boton(
            "Preparar movimiento y validar",
            preparar
        )

        boton(
            "Quitar movimiento del bloque seleccionado",
            quitar
        )

        boton(
            "Limpiar todos los movimientos pendientes",
            cancelar_pendientes
        )

        ctk.CTkCheckBox(
            area,
            text="Alertar transición entre jornadas",
            variable=alerta
        ).pack(
            anchor="w",
            padx=14,
            pady=6
        )

        reporte = ctk.CTkTextbox(
            area,
            height=220,
            wrap="word"
        )

        reporte.pack(
            fill="both",
            padx=14,
            pady=8
        )

        aplicar_btn = boton(
            "Aplicar conjunto de movimientos",
            aplicar
        )

        boton(
            "Cerrar editor",
            cerrar
        )

        grupo_selector.configure(
            command=actualizar_bloques
        )

        bloque_selector.configure(
            command=cargar_bloque
        )

        buscar.bind(
            "<KeyRelease>",
            actualizar_bloques
        )

        ventana.protocol(
            "WM_DELETE_WINDOW",
            cerrar
        )

        actualizar_bloques()
        refrescar_reporte()

        ventana.wait_visibility()
        ventana.grab_set()

        self.ventana.wait_window(ventana)


    def deshacer_edicion_motor_visual(self):

        if not self.permitir_gestion_academica():
            return
        if getattr(self, "_motor_en_curso", False):

            print("Espere a que finalice el motor.")

            return

        historial = getattr(
            self,
            "_historial_edicion_motor",
            []
        )

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            not historial
            or not propuesta
            or historial[-1][0] is not propuesta[1]
        ):

            print(
                "No hay una edición reciente "
                "que pueda deshacerse."
            )

            return

        if not confirmar(
            "¿Deshacer el último lote manual en memoria? "
            "Las versiones guardadas en Oracle no se eliminarán."
        ):

            return

        _, anterior = historial.pop()

        self._propuesta_motor = anterior

        print(
            "Último lote deshecho. "
            "Consulte la propuesta o cuadrícula."
        )


    def json_canonico_motor(self, objeto):

        import json
        from decimal import Decimal

        def convertir(x):

            if (
                isinstance(x, Decimal)
                and x.is_finite()
                and x == x.to_integral_value()
            ):

                return int(x)

            raise TypeError(
                f"Valor no serializable: {type(x).__name__}"
            )

        return json.dumps(
            objeto,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
            default=convertir
        )


    def instantanea_motor(self, entrada):

        resultado = {
            k: entrada[k]
            for k in (
                "anio",
                "periodo_id",
                "registros",
                "demandas",
                "alertas"
            )
        }

        resultado["formato"] = 1

        for k in (
            "grupos",
            "docentes",
            "espacios",
            "materias",
            "horas_grupo",
            "horas_docente"
        ):

            resultado[k] = sorted(
                entrada.get(k, {}).items()
            )

        resultado["franjas"] = [
            [j, n, *v]
            for (j, n), v
            in sorted(entrada["franjas"].items())
        ]

        resultado["disponibilidad"] = [
            [*k, v]
            for k, v
            in sorted(entrada["disponibilidad"].items())
        ]

        return resultado


    def restaurar_entrada_motor(self, datos):

        if datos.get("formato") != 1:

            raise ValueError(
                "Formato histórico no compatible."
            )

        r = {
            k: datos[k]
            for k in (
                "anio",
                "periodo_id",
                "registros",
                "demandas",
                "alertas"
            )
        }

        r["errores"] = []

        for k in (
            "grupos",
            "docentes",
            "espacios",
            "materias",
            "horas_grupo",
            "horas_docente"
        ):

            r[k] = {
                int(i): v
                for i, v in datos[k]
            }

        r["franjas"] = {
            (j, n): (ini, fin, t)
            for j, n, ini, fin, t
            in datos["franjas"]
        }

        r["disponibilidad"] = {
            (d, j, dia, n): v
            for d, j, dia, n, v
            in datos["disponibilidad"]
        }

        return r


    def huella_entrada_motor(self, entrada):

        import hashlib

        base = self.instantanea_motor(entrada)

        base.pop("materias", None)
        base.pop("alertas", None)

        base["demandas"] = sorted(
            [
                dict(
                    d,
                    bloques=[
                        dict(
                            b,
                            espacios=[
                                sorted(c)
                                for c in b["espacios"]
                            ]
                        )
                        for b in d["bloques"]
                    ]
                )
                for d in entrada["demandas"]
            ],
            key=self.json_canonico_motor
        )

        return hashlib.sha256(
            self.json_canonico_motor(base).encode("utf-8")
        ).hexdigest()


    def validar_propuesta_motor(self, entrada, filas):

        from collections import defaultdict, Counter

        errores = list(
            entrada.get("errores", [])
        )

        esperados = {
            (i, b): (d, bl)
            for i, d in enumerate(entrada["demandas"])
            for b, bl in enumerate(d["bloques"])
        }

        vistos = set()

        ocup_g = defaultdict(set)
        ocup_d = defaultdict(set)
        recursos = defaultdict(list)

        visitas = Counter()

        horas_g = Counter()
        horas_d = Counter()

        F = entrada["franjas"]

        # =========================================
        # 1. VALIDACIÓN INDEPENDIENTE DE BLOQUES
        # =========================================

        for f in filas:

            k = (
                f["demanda_id"],
                f["bloque_id"]
            )

            if k in vistos or k not in esperados:

                errores.append(
                    f"Bloque duplicado o inexistente: {k}"
                )

                continue

            vistos.add(k)

            demanda, bl = esperados[k]

            g, j, dia, n, h = (
                f[x]
                for x in (
                    "grupo_id",
                    "jornada_id",
                    "dia",
                    "franja_inicio",
                    "duracion"
                )
            )

            docentes = tuple(f["docente_ids"])
            materias = tuple(f["materia_ids"])
            espacios = tuple(f["espacio_ids"])

            if (
                g != demanda["grupo_id"]
                or j != demanda["jornada_id"]
                or h != bl["duracion"]
                or f["regla"] != demanda["regla"]
                or docentes != tuple(demanda["docente_ids"])
                or materias != tuple(demanda["materia_ids"])
                or len(espacios) != len(bl["espacios"])
                or len(set(espacios)) != len(espacios)
                or len(set(docentes)) != len(docentes)
                or len(materias) != len(docentes)
                or len(docentes) != len(espacios)
                or any(
                    e not in c
                    for e, c in zip(
                        espacios,
                        bl["espacios"]
                    )
                )
            ):

                errores.append(
                    f"Bloque {k}: no coincide con la demanda."
                )

                continue

            if (
                dia not in DIAS
                or not 1 <= n <= 8
                or h <= 0
                or n + h - 1 > 8
            ):

                errores.append(
                    f"Bloque {k}: día o franja inválidos."
                )

                continue

            slots = range(n, n + h)

            if any(
                (j, s) not in F
                for s in slots
            ):

                errores.append(
                    f"Bloque {k}: franjas inexistentes."
                )

                continue

            ini = F[j, n][0]
            fin = F[j, n + h - 1][1]

            if (ini, fin) != (
                f["inicio_min"],
                f["fin_min"]
            ):

                errores.append(
                    f"Bloque {k}: minutos inconsistentes."
                )

                continue

            if not all(
                entrada["disponibilidad"].get(
                    (d, j, dia, s),
                    False
                )
                for d in docentes
                for s in slots
            ):

                errores.append(
                    f"Bloque {k}: docente no disponible."
                )

            ocup_g[g, j, dia].update(slots)

            horas_g[g] += h
            visitas[k[0], dia] += 1

            for d in docentes:

                horas_d[d] += h
                ocup_d[d, j, dia].update(slots)

            intervalo = (
                (dia - 1) * 1440 + ini,
                (dia - 1) * 1440 + fin
            )

            for recurso in [
                ("G", g),
                *[("D", d) for d in docentes],
                *[("E", e) for e in espacios]
            ]:

                recursos[recurso].append(intervalo)

        # =========================================
        # 2. DETECTAR CHOQUES Y CARGAS INCORRECTAS
        # =========================================

        if vistos != esperados.keys():

            errores.append(
                "La propuesta no contiene exactamente "
                "todos los bloques requeridos."
            )

        for recurso, intervalos in recursos.items():

            orden = sorted(intervalos)

            if any(
                a[1] > b[0]
                for a, b in zip(
                    orden,
                    orden[1:]
                )
            ):

                errores.append(
                    f"Choque de recurso: {recurso}."
                )

        if (
            dict(horas_g) != entrada["horas_grupo"]
            or dict(horas_d) != entrada["horas_docente"]
        ):

            errores.append(
                "Las horas no coinciden "
                "con la carga académica."
            )

        # =========================================
        # 3. RESTRICCIONES ESTUDIANTILES
        # =========================================

        for g, info in entrada["grupos"].items():

            j = info["jornada_id"]

            if horas_g[g] > 40:

                errores.append(
                    f"Grupo {g}: excede 40 horas."
                )

            for dia in DIAS:

                s = ocup_g[g, j, dia]

                if (
                    not s
                    or len(s) > 8
                    or s != set(
                        range(1, len(s) + 1)
                    )
                ):

                    errores.append(
                        f"Grupo {g}, día {dia}: "
                        "inicio o continuidad inválidos."
                    )

        # =========================================
        # 4. RESTRICCIONES CONTRACTUALES
        # =========================================

        for d, h in horas_d.items():

            c = entrada["docentes"][d]

            if (
                h > c["horas_pagadas"]
                and not c["permitir_sobrecarga"]
            ):

                errores.append(
                    f"Docente {d}: "
                    "sobrecarga no autorizada."
                )

        for (d, j, dia), s in ocup_d.items():

            if entrada["docentes"][d]["tipo"] == "EXCLUSIVO":

                t = F[j, 1][2]

                requerido = (
                    set(range(9 - len(s), 9))
                    if t == "MATUTINA"
                    else set(range(1, len(s) + 1))
                )

                if s != requerido:

                    errores.append(
                        f"Docente {d}, día {dia}: "
                        "exclusividad incumplida."
                    )

        for (i, dia), cantidad in visitas.items():

            if (
                entrada["demandas"][i]["regla"] in (
                    "REGULAR",
                    "LABORATORIO"
                )
                and cantidad > 1
            ):

                errores.append(
                    f"Demanda {i}: más de un bloque "
                    f"en el día {dia}."
                )

        return errores


    def verificar_tablas_horario(self, cur):

        requeridas = {

            "HORARIOS_GENERADOS": {
                "ID",
                "PERIODO_ID",
                "VERSION",
                "ESTADO",
                "ESTADO_SOLVER",
                "FECHA_CREACION",
                "HUELLA_ENTRADA",
                "HUELLA_PROPUESTA",
                "INSTANTANEA_JSON",
                "RESUMEN_JSON"
            },

            "HORARIO_BLOQUES": {
                "ID",
                "HORARIO_ID",
                "DEMANDA_INDICE",
                "BLOQUE_INDICE",
                "GRUPO_ID",
                "JORNADA_ID",
                "DIA",
                "FRANJA_INICIO",
                "DURACION",
                "INICIO_MIN",
                "FIN_MIN",
                "REGLA"
            },

            "HORARIO_RECURSOS": {
                "BLOQUE_ID",
                "ORDEN",
                "MATERIA_ID",
                "DOCENTE_ID",
                "ESPACIO_ID"
            }

        }

        cur.execute("""
            SELECT table_name, column_name
            FROM user_tab_columns
            WHERE table_name IN (
                'HORARIOS_GENERADOS',
                'HORARIO_BLOQUES',
                'HORARIO_RECURSOS'
            )
        """)

        existentes = set(cur.fetchall())

        faltan = [
            f"{t}.{c}"
            for t, cols in requeridas.items()
            for c in sorted(cols)
            if (t, c) not in existentes
        ]

        if faltan:

            print(
                "Almacenamiento pendiente "
                "de habilitar en Oracle."
            )

            print(
                "Columnas pendientes: "
                + ", ".join(faltan)
            )

            return False

        return True


    def guardar_propuesta_oracle(self):

        if not self.permitir_gestion_academica():
            return
        import hashlib
        import oracledb

        if getattr(self, "_motor_en_curso", False):

            print(
                "Espere a que finalice el motor."
            )

            return

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            not propuesta
            or propuesta[1]["estado"] not in ("FEASIBLE","OPTIMAL","VALIDADO_MANUAL")
            or not propuesta[1]["filas"]
        ):

            print(
                "Primero genere o cargue "
                "una propuesta válida."
            )

            return

        entrada, res = propuesta

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                if not self.verificar_tablas_horario(cur):

                    return

        if not confirmar(
            "¿Guardar la propuesta como "
            "versión de borrador en Oracle?"
        ):

            print("Operación cancelada.")

            return

        # =========================================
        # 5. COMPROBAR QUE LA CARGA SIGUE VIGENTE
        # =========================================

        actual = self.preparar_entrada_motor(
            entrada["anio"]
        )

        if actual["errores"]:

            tabla(
                ("Diagnóstico bloqueante",),
                [(e,) for e in actual["errores"]]
            )

            return

        huella = self.huella_entrada_motor(
            entrada
        )

        if self.huella_entrada_motor(actual) != huella:

            print(
                "Los datos académicos cambiaron. "
                "Genere una nueva propuesta antes de guardar."
            )

            return

        filas = sorted(
            res["filas"],
            key=lambda f: (
                f["demanda_id"],
                f["bloque_id"]
            )
        )

        errores = self.validar_propuesta_motor(
            entrada,
            filas
        )

        if errores:

            tabla(
                ("Error bloqueante",),
                [(e,) for e in errores]
            )

            return

        # =========================================
        # 6. GUARDADO TRANSACCIONAL EN ORACLE
        # =========================================

        with self.transaccion_academica_auditada("GUARDAR_VERSION", periodo=entrada["periodo_id"]) as evento:

            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT id
                    FROM periodos_academicos
                    WHERE id = :p
                    AND estado = 'ACTIVO'
                    FOR UPDATE
                """, p=entrada["periodo_id"])

                if cur.fetchone() is None:

                    raise RuntimeError(
                        "Periodo académico no activo."
                    )

                cur.execute(
                    "SELECT id, nombre FROM materias"
                )

                nombres = dict(cur.fetchall())

                usados = {
                    m
                    for f in filas
                    for m in f["materia_ids"]
                }

                guardar = dict(entrada)

                guardar["materias"] = {
                    m: nombres[m]
                    for m in usados
                }

                instantanea = self.instantanea_motor(
                    guardar
                )

                datos_json = self.json_canonico_motor(
                    instantanea
                )

                huella_propuesta = hashlib.sha256(
                    self.json_canonico_motor({
                        "entrada": instantanea,
                        "filas": filas
                    }).encode("utf-8")
                ).hexdigest()

                # Evitar guardados duplicados.

                cur.execute("""
                    SELECT id, version, estado
                    FROM horarios_generados
                    WHERE periodo_id = :p
                    AND huella_propuesta = :h
                """,
                    p=entrada["periodo_id"],
                    h=huella_propuesta
                )

                existente = cur.fetchone()

                if existente:

                    identificador, version, estado = existente

                    if estado != "BORRADOR":

                        raise RuntimeError(
                            "La versión existente "
                            "no es un borrador."
                        )

                else:

                    # Generar la siguiente versión.

                    cur.execute("""
                        SELECT NVL(MAX(version), 0) + 1
                        FROM horarios_generados
                        WHERE periodo_id = :p
                    """, p=entrada["periodo_id"])

                    version = cur.fetchone()[0]

                    resumen = {
                        k: v
                        for k, v in res.items()
                        if k not in (
                            "filas",
                            "almacenado_id",
                            "version"
                        )
                    }

                    with conexion.cursor() as c:

                        c.setinputsizes(
                            instantanea=oracledb.DB_TYPE_CLOB,
                            resumen=oracledb.DB_TYPE_CLOB
                        )

                        c.execute("""
                            INSERT INTO horarios_generados (
                                periodo_id,
                                version,
                                estado,
                                estado_solver,
                                huella_entrada,
                                huella_propuesta,
                                instantanea_json,
                                resumen_json
                            )
                            VALUES (
                                :p,
                                :v,
                                'BORRADOR',
                                :e,
                                :hu,
                                :hp,
                                :instantanea,
                                :resumen
                            )
                        """,
                            p=entrada["periodo_id"],
                            v=version,
                            e=(None if res["estado"]=="VALIDADO_MANUAL" else res["estado"]),
                            hu=huella,
                            hp=huella_propuesta,
                            instantanea=datos_json,
                            resumen=self.json_canonico_motor(
                                resumen
                            )
                        )

                    cur.execute("""
                        SELECT id
                        FROM horarios_generados
                        WHERE periodo_id = :p
                        AND version = :v
                    """,
                        p=entrada["periodo_id"],
                        v=version
                    )

                    identificador = cur.fetchone()[0]

                    # =================================
                    # 7. REGISTRAR BLOQUES ACADÉMICOS
                    # =================================

                    bloques = [
                        dict(
                            horario=identificador,
                            di=f["demanda_id"],
                            bi=f["bloque_id"],
                            g=f["grupo_id"],
                            j=f["jornada_id"],
                            dia=f["dia"],
                            n=f["franja_inicio"],
                            h=f["duracion"],
                            ini=f["inicio_min"],
                            fin=f["fin_min"],
                            regla=f["regla"]
                        )
                        for f in filas
                    ]

                    cur.executemany("""
                        INSERT INTO horario_bloques (
                            horario_id,
                            demanda_indice,
                            bloque_indice,
                            grupo_id,
                            jornada_id,
                            dia,
                            franja_inicio,
                            duracion,
                            inicio_min,
                            fin_min,
                            regla
                        )
                        VALUES (
                            :horario,
                            :di,
                            :bi,
                            :g,
                            :j,
                            :dia,
                            :n,
                            :h,
                            :ini,
                            :fin,
                            :regla
                        )
                    """, bloques)

                    cur.execute("""
                        SELECT id,
                               demanda_indice,
                               bloque_indice
                        FROM horario_bloques
                        WHERE horario_id = :h
                    """, h=identificador)

                    ids = {
                        (di, bi): i
                        for i, di, bi in cur.fetchall()
                    }

                    if len(ids) != len(filas):

                        raise RuntimeError(
                            "Cantidad de bloques "
                            "insertados incorrecta."
                        )

                    # =================================
                    # 8. REGISTRAR RECURSOS SIMULTÁNEOS
                    # =================================

                    recursos = []

                    for f in filas:

                        for orden, (m, d, e) in enumerate(
                            zip(
                                f["materia_ids"],
                                f["docente_ids"],
                                f["espacio_ids"]
                            ),
                            1
                        ):

                            recursos.append(
                                dict(
                                    b=ids[
                                        f["demanda_id"],
                                        f["bloque_id"]
                                    ],
                                    o=orden,
                                    m=m,
                                    d=d,
                                    e=e
                                )
                            )

                    cur.executemany("""
                        INSERT INTO horario_recursos (
                            bloque_id,
                            orden,
                            materia_id,
                            docente_id,
                            espacio_id
                        )
                        VALUES (
                            :b,
                            :o,
                            :m,
                            :d,
                            :e
                        )
                    """, recursos)

            evento["objetivo"] = identificador

            if existente:
                evento["resultado"] = "SIN_CAMBIO"

        res.update(
            almacenado_id=identificador,
            version=version
        )

        self._propuesta_motor = (
            guardar,
            res
        )

        print(
            f"Borrador versión {version} "
            f"· ID {identificador}."
        )

        print(
            "Ya existía la misma propuesta."
            if existente
            else "Guardado confirmado en Oracle."
        )


    def historial_propuestas_oracle(self):

        if not self.permitir_gestion_academica():
            return
        import json
        import hashlib

        if getattr(self, "_motor_en_curso", False):

            print(
                "Espere a que finalice el motor."
            )

            return

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                if not self.verificar_tablas_horario(cur):

                    return

                cur.execute("""
                    SELECT h.id,
                           p.anio,
                           h.version,
                           h.fecha_creacion,
                           NVL(h.estado_solver,'VALIDADO_MANUAL'),
                           (
                               SELECT COUNT(*)
                               FROM horario_bloques b
                               WHERE b.horario_id = h.id
                           )
                    FROM horarios_generados h
                    JOIN periodos_academicos p
                        ON p.id = h.periodo_id
                    WHERE h.estado = 'BORRADOR'
                    ORDER BY p.anio DESC,
                             h.version DESC
                """)

                registros = cur.fetchall()

        if not registros:

            print("No hay borradores guardados.")

            return

        tabla(
            (
                "ID",
                "Año",
                "Versión",
                "Fecha",
                "Solver",
                "Bloques"
            ),
            registros
        )

        elegido = input(
            "ID del borrador que desea cargar "
            "(Enter = cancelar): "
        ).strip()

        if not elegido:

            return

        if (
            not elegido.isdigit()
            or int(elegido) not in {
                r[0] for r in registros
            }
        ):

            print("ID no válido.")

            return

        anterior = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            anterior
            and anterior[1].get("filas")
            and not anterior[1].get("almacenado_id")
        ):

            if not confirmar(
                "Existe una propuesta en memoria "
                "sin guardar. ¿Reemplazarla?"
            ):

                return

        identificador = int(elegido)

        # =========================================
        # 9. RECUPERAR VERSIÓN HISTÓRICA
        # =========================================

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT periodo_id,
                           version,
                           estado_solver,
                           huella_entrada,
                           huella_propuesta,
                           instantanea_json,
                           resumen_json
                    FROM horarios_generados
                    WHERE id = :i
                    AND estado = 'BORRADOR'
                """, i=identificador)

                cab = cur.fetchone()

                if cab is None:

                    print("Borrador ya no disponible.")

                    return

                (
                    periodo,
                    version,
                    estado,
                    hu,
                    hp,
                    instantanea,
                    resumen
                ) = cab

                def leer_clob(x):

                    return json.loads(
                        x.read()
                        if hasattr(x, "read")
                        else x
                    )

                snap = leer_clob(instantanea)

                res = leer_clob(resumen)
                if estado is None:
                    if res.get("estado")!="VALIDADO_MANUAL" or res.get("modo")!="MANUAL":
                        raise RuntimeError("Origen manual histórico incorrecto.")
                    estado="VALIDADO_MANUAL"
                elif res.get("estado")!=estado:
                    raise RuntimeError("Estado histórico inconsistente.")

                cur.execute("""
                    SELECT b.demanda_indice,
                           b.bloque_indice,
                           b.grupo_id,
                           b.jornada_id,
                           b.dia,
                           b.franja_inicio,
                           b.duracion,
                           b.inicio_min,
                           b.fin_min,
                           b.regla,
                           r.orden,
                           r.materia_id,
                           r.docente_id,
                           r.espacio_id
                    FROM horario_bloques b
                    LEFT JOIN horario_recursos r
                        ON r.bloque_id = b.id
                    WHERE b.horario_id = :h
                    ORDER BY b.demanda_indice,
                             b.bloque_indice,
                             r.orden
                """, h=identificador)

                agrupados = {}

                for fila in cur.fetchall():

                    (
                        di,
                        bi,
                        g,
                        j,
                        dia,
                        n,
                        h,
                        ini,
                        fin,
                        regla,
                        o,
                        m,
                        d,
                        e
                    ) = fila

                    f = agrupados.setdefault(
                        (di, bi),
                        dict(
                            demanda_id=di,
                            bloque_id=bi,
                            grupo_id=g,
                            jornada_id=j,
                            dia=dia,
                            franja_inicio=n,
                            duracion=h,
                            inicio_min=ini,
                            fin_min=fin,
                            regla=regla,
                            materia_ids=[],
                            docente_ids=[],
                            espacio_ids=[]
                        )
                    )

                    if (
                        o != len(f["materia_ids"]) + 1
                        or None in (m, d, e)
                    ):

                        raise RuntimeError(
                            "Orden o recursos históricos incorrectos."
                        )

                    f["materia_ids"].append(m)
                    f["docente_ids"].append(d)
                    f["espacio_ids"].append(e)

        filas = [
            agrupados[k]
            for k in sorted(agrupados)
        ]

        entrada = self.restaurar_entrada_motor(snap)

        # =========================================
        # 10. COMPROBAR INTEGRIDAD HISTÓRICA
        # =========================================

        comprobacion = hashlib.sha256(
            self.json_canonico_motor(
                {
                    "entrada": snap,
                    "filas": filas
                }
            ).encode("utf-8")
        ).hexdigest()

        if (
            entrada["periodo_id"] != periodo
            or self.huella_entrada_motor(entrada) != hu
            or comprobacion != hp
            or estado not in ("FEASIBLE","OPTIMAL","VALIDADO_MANUAL")
        ):

            print(
                "La integridad del borrador "
                "no pudo verificarse."
            )

            return

        errores = self.validar_propuesta_motor(
            entrada,
            filas
        )

        if errores:

            tabla(
                ("Error histórico",),
                [(e,) for e in errores]
            )

            return

        res.update(
            estado=estado,
            filas=filas,
            errores=[],
            almacenado_id=identificador,
            version=version
        )

        self._propuesta_motor = (
            entrada,
            res
        )

        print(
            f"Borrador versión {version} "
            f"· ID {identificador} cargado."
        )

        print(
            "Datos históricos: no equivalen "
            "necesariamente a la configuración actual."
        )

        print(
            "Puede consultar la cuadrícula semanal "
            "desde el menú de horarios."
        )


    # ============================================================
    # 3.3 - REVISION Y PUBLICACION DE HORARIOS
    # ============================================================

    def leer_version_publicacion(
        self,
        cur,
        identificador,
        bloquear=False
    ):

        import json
        import hashlib

        sql = """
            SELECT periodo_id,
                   version,
                   estado,
                   estado_solver,
                   huella_entrada,
                   huella_propuesta,
                   instantanea_json,
                   resumen_json
            FROM horarios_generados
            WHERE id = :i
        """

        cur.execute(
            sql + (" FOR UPDATE" if bloquear else ""),
            i=identificador
        )

        cab = cur.fetchone()

        if cab is None:
            raise RuntimeError("Versión inexistente.")

        (
            periodo,
            version,
            estado,
            solver,
            hu,
            hp,
            snap,
            resumen
        ) = cab

        def leer(x):
            return json.loads(
                x.read() if hasattr(x, "read") else x
            )

        snap = leer(snap)
        resumen = leer(resumen)

        if solver is None:

            if (
                resumen.get("estado") != "VALIDADO_MANUAL"
                or resumen.get("modo") != "MANUAL"
            ):
                raise RuntimeError(
                    "Origen manual inconsistente."
                )

        elif (
            solver not in ("FEASIBLE", "OPTIMAL")
            or resumen.get("estado") != solver
        ):
            raise RuntimeError(
                "Estado del motor inconsistente."
            )

        cur.execute("""
            SELECT b.demanda_indice,
                   b.bloque_indice,
                   b.grupo_id,
                   b.jornada_id,
                   b.dia,
                   b.franja_inicio,
                   b.duracion,
                   b.inicio_min,
                   b.fin_min,
                   b.regla,
                   r.orden,
                   r.materia_id,
                   r.docente_id,
                   r.espacio_id
            FROM horario_bloques b
            LEFT JOIN horario_recursos r
                ON r.bloque_id = b.id
            WHERE b.horario_id = :h
            ORDER BY b.demanda_indice,
                     b.bloque_indice,
                     r.orden
        """, h=identificador)

        bloques = {}

        for (
            di, bi, g, j, dia, n, h,
            ini, fin, regla, o, m, d, e
        ) in cur.fetchall():

            f = bloques.setdefault(
                (di, bi),
                dict(
                    demanda_id=di,
                    bloque_id=bi,
                    grupo_id=g,
                    jornada_id=j,
                    dia=dia,
                    franja_inicio=n,
                    duracion=h,
                    inicio_min=ini,
                    fin_min=fin,
                    regla=regla,
                    materia_ids=[],
                    docente_ids=[],
                    espacio_ids=[]
                )
            )

            if (
                o != len(f["materia_ids"]) + 1
                or None in (m, d, e)
            ):
                raise RuntimeError(
                    "Recursos históricos inconsistentes."
                )

            f["materia_ids"].append(m)
            f["docente_ids"].append(d)
            f["espacio_ids"].append(e)

        filas = [
            bloques[k]
            for k in sorted(bloques)
        ]

        entrada = self.restaurar_entrada_motor(snap)

        calculada = hashlib.sha256(
            self.json_canonico_motor({
                "entrada": snap,
                "filas": filas
            }).encode("utf-8")
        ).hexdigest()

        if (
            not filas
            or entrada["periodo_id"] != periodo
            or self.huella_entrada_motor(entrada) != hu
            or calculada != hp
        ):
            raise RuntimeError(
                "La integridad de la versión no pudo verificarse."
            )

        return dict(
            id=identificador,
            periodo_id=periodo,
            version=version,
            estado=estado,
            huella_entrada=hu,
            huella_propuesta=hp,
            entrada=entrada,
            filas=filas
        )


    def revisar_version_publicacion(self, identificador):

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                v = self.leer_version_publicacion(
                    cur,
                    identificador
                )

        errores = list(
            self.validar_propuesta_motor(
                v["entrada"],
                v["filas"]
            )
        )

        actual = self.preparar_entrada_motor(
            v["entrada"]["anio"]
        )

        errores.extend(actual["errores"])

        if (
            not actual["errores"]
            and self.huella_entrada_motor(actual)
            != v["huella_entrada"]
        ):
            errores.append(
                "La configuración académica actual "
                "difiere de esta versión."
            )

        return v, errores


    def cambiar_estado_horario(
        self,
        identificador,
        esperado,
        destino,
        observacion=""
    ):

        acciones = {
            ("BORRADOR", "EN_REVISION"):
                "SOLICITAR_REVISION",

            ("EN_REVISION", "APROBADO"):
                "APROBAR_HORARIO",

            ("EN_REVISION", "RECHAZADO"):
                "RECHAZAR_HORARIO",

            ("APROBADO", "PUBLICADO"):
                "PUBLICAR_HORARIO"
        }

        permiso = acciones.get((esperado, destino))

        if permiso is None:
            raise RuntimeError(
                "Transición de estado no permitida."
            )

        # Integración futura con usuarios y permisos RBAC.
        # Sin autorización comprobada, denegar la operación.

        autorizar = getattr(
            self,
            "autorizar_accion_horario",
            None
        )

        actor = (
            autorizar(permiso)
            if callable(autorizar)
            else None
        )

        if type(actor) is not int or actor <= 0:
            raise PermissionError(
                "Acceso no autorizado. "
                "Falta habilitar usuarios y permisos."
            )

        observacion = str(observacion).strip()

        if len(observacion) > 500:
            raise ValueError(
                "Observación: máximo 500 caracteres."
            )

        if destino == "RECHAZADO" and not observacion:
            raise ValueError(
                "Indique el motivo del rechazo."
            )

        if getattr(self, "_motor_en_curso", False):
            raise RuntimeError(
                "Espere a que finalice el motor."
            )

        comprobar = getattr(
            self,
            "validar_vigencia_publicacion_bloqueada",
            None
        )

        if destino != "RECHAZADO" and not callable(comprobar):
            raise RuntimeError(
                "Falta integrar la validación de vigencia "
                "bajo bloqueo Oracle."
            )

        # Revisar la versión antes de actualizar estados.

        if destino == "RECHAZADO":

            conexion = self.conexion_academica()

            with self.repo.transaccion(escritura=False):

                with conexion.cursor() as cur:

                    revision = self.leer_version_publicacion(
                        cur,
                        identificador
                    )

        else:

            revision, errores = self.revisar_version_publicacion(
                identificador
            )

            if errores:
                raise RuntimeError("\n".join(errores))

        conexion = self.conexion_academica()

        with self.transaccion_sensible("TRANSICION_HORARIO"):

            with conexion.cursor() as cur:

                self.comprobar_publicacion_autorizada(cur, actor, permiso)

                # Bloquear el periodo académico.

                cur.execute("""
                    SELECT id
                    FROM periodos_academicos
                    WHERE id = :p
                    AND estado = 'ACTIVO'
                    FOR UPDATE
                """, p=revision["periodo_id"])

                if cur.fetchone() is None:
                    raise RuntimeError(
                        "Periodo académico no activo."
                    )

                v = self.leer_version_publicacion(
                    cur,
                    identificador,
                    bloquear=True
                )

                if (
                    v["estado"] != esperado
                    or v["periodo_id"] != revision["periodo_id"]
                    or v["huella_propuesta"]
                        != revision["huella_propuesta"]
                ):
                    raise RuntimeError(
                        "La versión cambió. "
                        "Actualice y vuelva a revisar."
                    )

                # Revalidación definitiva dentro de Oracle.

                if destino != "RECHAZADO":

                    errores = comprobar(cur, v)

                    if not isinstance(errores, (list, tuple)):
                        raise RuntimeError(
                            "Validación transaccional no disponible."
                        )

                    if errores:
                        raise RuntimeError(
                            "\n".join(map(str, errores))
                        )

                # Tabla prevista para la migración de auditoría.

                cur.execute("""
                    SELECT horario_id,
                           actor_id,
                           estado_anterior,
                           estado_nuevo,
                           observacion,
                           fecha_evento
                    FROM horario_eventos
                    WHERE 1 = 0
                """)

                def registrar(hid, anterior, nuevo, motivo):

                    cur.execute("""
                        UPDATE horarios_generados
                        SET estado = :nuevo
                        WHERE id = :i
                        AND estado = :anterior
                    """,
                        nuevo=nuevo,
                        i=hid,
                        anterior=anterior
                    )

                    if cur.rowcount != 1:
                        raise RuntimeError(
                            "Cambio de estado concurrente."
                        )

                    cur.execute("""
                        INSERT INTO horario_eventos (
                            horario_id,
                            actor_id,
                            estado_anterior,
                            estado_nuevo,
                            observacion,
                            fecha_evento
                        )
                        VALUES (
                            :h,
                            :a,
                            :ant,
                            :n,
                            :o,
                            SYSTIMESTAMP
                        )
                    """,
                        h=hid,
                        a=actor,
                        ant=anterior,
                        n=nuevo,
                        o=motivo or None
                    )

                # Mantener una sola publicación oficial por periodo.

                if destino == "PUBLICADO":

                    cur.execute("""
                        SELECT id
                        FROM horarios_generados
                        WHERE periodo_id = :p
                        AND estado = 'PUBLICADO'
                        FOR UPDATE
                    """, p=v["periodo_id"])

                    anteriores = cur.fetchall()

                    if len(anteriores) > 1:
                        raise RuntimeError(
                            "Ya existen múltiples publicaciones oficiales."
                        )

                    for (anterior_id,) in anteriores:

                        registrar(
                            anterior_id,
                            "PUBLICADO",
                            "HISTORICO",
                            f"Sustituido por versión {v['version']}."
                        )

                registrar(
                    identificador,
                    esperado,
                    destino,
                    observacion
                )

        return destino


    # ============================================================
    # INTERFAZ DE REVISION Y PUBLICACION
    # ============================================================

    def publicacion_horarios_visual(self):

        if not self.permitir_gestion_academica():
            return
        from tkinter import StringVar

        ctk = self.ctk

        ventana = ctk.CTkToplevel(self.ventana)

        ventana.title(
            "AsignaDoc · Revisión y publicación"
        )

        ventana.geometry("960x700")
        ventana.transient(self.ventana)

        cuerpo = ctk.CTkFrame(ventana)

        cuerpo.pack(
            fill="both",
            expand=True,
            padx=16,
            pady=16
        )

        ctk.CTkLabel(
            cuerpo,
            text="Versiones de horarios",
            font=("Arial", 22, "bold")
        ).pack(
            anchor="w",
            padx=12,
            pady=8
        )

        autorizado = callable(
            getattr(
                self,
                "autorizar_accion_horario",
                None
            )
        )

        vigencia = callable(
            getattr(
                self,
                "validar_vigencia_publicacion_bloqueada",
                None
            )
        )

        ctk.CTkLabel(
            cuerpo,
            wraplength=850,
            justify="left",
            text=(
                "Las transiciones requieren autorización "
                "institucional y auditoría Oracle."
                if autorizado else
                "Modo consulta: aprobación y publicación "
                "bloqueadas hasta habilitar usuarios y permisos."
            )
        ).pack(anchor="w", padx=12, pady=6)

        mapa = {}

        seleccion = StringVar(
            master=ventana,
            value="Seleccione"
        )

        selector = ctk.CTkOptionMenu(
            cuerpo,
            values=["Seleccione"],
            variable=seleccion
        )

        selector.pack(fill="x", padx=12, pady=8)

        reporte = ctk.CTkTextbox(
            cuerpo,
            height=250,
            wrap="word"
        )

        reporte.pack(
            fill="both",
            expand=True,
            padx=12,
            pady=8
        )

        reporte.configure(state="disabled")

        observacion = ctk.CTkEntry(
            cuerpo,
            placeholder_text="Observación / motivo de rechazo"
        )

        observacion.pack(
            fill="x",
            padx=12,
            pady=6
        )

        def mostrar(texto):

            reporte.configure(state="normal")
            reporte.delete("1.0", "end")
            reporte.insert("1.0", texto)
            reporte.configure(state="disabled")

        def elegir():
            return mapa.get(seleccion.get())

        destinos = {
            "EN_REVISION": (
                "BORRADOR",
                "Solicitar revisión"
            ),
            "APROBADO": (
                "EN_REVISION",
                "Aprobar"
            ),
            "RECHAZADO": (
                "EN_REVISION",
                "Rechazar"
            ),
            "PUBLICADO": (
                "APROBADO",
                "Publicar oficialmente"
            )
        }

        botones = {}

        def actualizar_botones(_=None):

            fila = elegir()

            for destino, boton in botones.items():

                boton.configure(
                    state="normal" if (
                        autorizado
                        and (vigencia or destino == "RECHAZADO")
                        and fila
                        and fila[3] == destinos[destino][0]
                    ) else "disabled"
                )

        def recargar():

            anterior = elegir()
            mapa.clear()

            try:

                conexion = self.conexion_academica()

                with self.repo.transaccion(escritura=False):

                    with conexion.cursor() as cur:

                        cur.execute("""
                            SELECT h.id,
                                   p.anio,
                                   h.version,
                                   h.estado
                            FROM horarios_generados h
                            JOIN periodos_academicos p
                                ON p.id = h.periodo_id
                            ORDER BY p.anio DESC,
                                     h.version DESC
                        """)

                        for fila in cur.fetchall():

                            i, anio, version, estado = fila

                            mapa[
                                f"{anio} · v{version} · "
                                f"{estado} · ID {i}"
                            ] = fila

            except Exception as error:

                mostrar(
                    "No se pudieron consultar las versiones: "
                    + str(error)
                )

            else:

                mostrar(
                    "Seleccione una versión y "
                    "pulse Revisar integridad."
                )

            valores = list(mapa) or ["Sin versiones"]

            selector.configure(values=valores)

            seleccion.set(
                next(
                    (
                        k for k, f in mapa.items()
                        if anterior and f[0] == anterior[0]
                    ),
                    valores[0]
                )
            )

            actualizar_botones()

        def revisar():

            fila = elegir()

            if not fila:
                return

            try:

                v, errores = self.revisar_version_publicacion(
                    fila[0]
                )

                lineas = [
                    f"Versión {v['version']} · {v['estado']}",
                    f"Bloques: {len(v['filas'])}",
                    f"Horas de sección: "
                    f"{sum(f['duracion'] for f in v['filas'])}",
                    "Integridad de la versión: verificada."
                ]

                if errores:

                    lineas += [
                        "",
                        "No apta para nueva publicación:"
                    ] + errores

                else:

                    lineas += [
                        "",
                        "Validación académica vigente: correcta.",
                        "La revisión técnica no equivale "
                        "a aprobación institucional."
                    ]

                mostrar("\n".join(lineas))

            except Exception as error:

                mostrar(
                    "No se pudo completar la revisión: "
                    + str(error)
                )

        def transicion(destino):

            fila = elegir()

            if not fila:
                return

            if not self.messagebox.askyesno(
                "Confirmar transición",
                f"¿Cambiar versión {fila[2]} de "
                f"{fila[3]} a {destino}?",
                parent=ventana
            ):
                return

            try:

                self.cambiar_estado_horario(
                    fila[0],
                    fila[3],
                    destino,
                    observacion.get()
                )

            except Exception as error:

                self.messagebox.showerror(
                    "Operación no realizada",
                    str(error),
                    parent=ventana
                )

                return

            observacion.delete(0, "end")

            recargar()

            mostrar(
                f"Estado confirmado en Oracle: {destino}."
            )

        acciones = ctk.CTkFrame(
            cuerpo,
            fg_color="transparent"
        )

        acciones.pack(fill="x", padx=12, pady=6)

        ctk.CTkButton(
            acciones,
            text="Revisar integridad",
            command=revisar
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            acciones,
            text="Actualizar",
            command=recargar
        ).pack(side="left", padx=4)

        flujo = ctk.CTkFrame(
            cuerpo,
            fg_color="transparent"
        )

        flujo.pack(fill="x", padx=12, pady=6)

        for destino, (_, titulo) in destinos.items():

            boton = ctk.CTkButton(
                flujo,
                text=titulo,
                command=lambda d=destino: transicion(d)
            )

            boton.pack(side="left", padx=4)

            botones[destino] = boton

        selector.configure(
            command=actualizar_botones
        )

        ctk.CTkButton(
            cuerpo,
            text="Cerrar",
            command=ventana.destroy
        ).pack(pady=8)

        recargar()

    def cuadricula_horario_visual(self):

        if not self.permitir_gestion_academica():
            return
        from tkinter import StringVar, BooleanVar
        import unicodedata

        if not hasattr(self, "area"):

            print(
                "La cuadrícula requiere "
                "la interfaz gráfica."
            )

            return

        self.encabezado_visual(
            "Cuadrícula semanal",
            "Consulta de la propuesta generada · sin publicar"
        )

        self.ctk.CTkButton(
            self.area,
            text="Revisión y publicación de horarios",
            command=self.publicacion_horarios_visual,
            fg_color=self.colores["verde"]
        ).pack(anchor="w", padx=25, pady=(0, 8))

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            not propuesta
            or not propuesta[1].get("filas")
            or propuesta[1]["estado"] not in ("FEASIBLE","OPTIMAL","VALIDADO_MANUAL")
        ):

            self.mostrar_resultado_visual(
                "Primero debe generarse "
                "una propuesta válida."
            )

            return

        entrada, res = propuesta

        F, G, D, E, M = (
            entrada[k]
            for k in (
                "franjas",
                "grupos",
                "docentes",
                "espacios",
                "materias"
            )
        )

        datos = res["filas"]

        ctk = self.ctk

        colores_tipo = {
            "REGULAR": "#E5F2F3",
            "LABORATORIO": "#E7ECFC",
            "TALLER": "#FFF0D7",
            "MODULO_DOBLE": "#E5F4E8"
        }

        modos = (
            "Secciones",
            "Docentes",
            "Aulas y talleres",
            "Resumen por jornada"
        )

        turnos = {
            j: f[2]
            for (j, n), f in F.items()
        }

        turnos_op = {
            "Todas las jornadas": None
        }

        turnos_op.update({
            f"{t.title()} · ID {j}": j
            for j, t in sorted(turnos.items())
        })

        opciones = {

            "Secciones": {
                f"{v['nombre']} · {v['turno']} · ID {i}": i
                for i, v in G.items()
            },

            "Docentes": {
                f"{v['nombre']} · ID {i}": i
                for i, v in D.items()
            },

            "Aulas y talleres": {
                f"{v['nombre']} · ID {i}": i
                for i, v in E.items()
            },

            "Resumen por jornada": {
                "Todos los grupos": None
            }

        }

        def normal(x):

            return "".join(
                c for c in unicodedata.normalize(
                    "NFKD",
                    str(x).casefold()
                )
                if not unicodedata.combining(c)
            )

        def recortar(x, n=45):

            x = str(x)

            return (
                x if len(x) <= n
                else x[:n - 1] + "…"
            )

        def materia(i):

            return M.get(
                i,
                f"Materia ID {i}"
            )

        def hora(m):

            return (
                f"{int(m) // 60:02d}:"
                f"{int(m) % 60:02d}"
            )

        # =========================================
        # 1. CONTROLES Y FILTROS SUPERIORES
        # =========================================

        controles = ctk.CTkFrame(
            self.area,
            fg_color="#FFFFFF",
            corner_radius=12
        )

        controles.pack(
            fill="x",
            padx=25,
            pady=(0, 12)
        )

        controles.grid_columnconfigure(0, weight=1)
        controles.grid_columnconfigure(1, weight=1)
        controles.grid_columnconfigure(2, weight=2)

        modo = StringVar(value=modos[0])
        entidad = StringVar(value="")
        turno = StringVar(value="Todas las jornadas")

        def rotulo(texto, columna):

            ctk.CTkLabel(
                controles,
                text=texto,
                text_color=self.colores["texto"]
            ).grid(
                row=0,
                column=columna,
                sticky="w",
                padx=12,
                pady=(12, 3)
            )

        rotulo("Consultar por", 0)
        rotulo("Jornada", 1)
        rotulo("Docente, sección o espacio", 2)

        tipo_selector = ctk.CTkOptionMenu(
            controles,
            variable=modo,
            values=list(modos),
            fg_color=self.colores["verde"]
        )

        tipo_selector.grid(
            row=1,
            column=0,
            sticky="ew",
            padx=12,
            pady=4
        )

        turno_selector = ctk.CTkOptionMenu(
            controles,
            variable=turno,
            values=list(turnos_op),
            fg_color=self.colores["verde"]
        )

        turno_selector.grid(
            row=1,
            column=1,
            sticky="ew",
            padx=12,
            pady=4
        )

        selector = ctk.CTkOptionMenu(
            controles,
            variable=entidad,
            values=["Seleccione"],
            fg_color=self.colores["verde"]
        )

        selector.grid(
            row=1,
            column=2,
            sticky="ew",
            padx=12,
            pady=4
        )

        buscador = ctk.CTkEntry(
            controles,
            placeholder_text="Buscar por nombre o ID"
        )

        buscador.grid(
            row=2,
            column=2,
            sticky="ew",
            padx=12,
            pady=(4, 12)
        )

        panel = ctk.CTkFrame(
            self.area,
            fg_color="transparent"
        )

        panel.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=10
        )

        # =========================================
        # 2. BUSCADORES DINÁMICOS
        # =========================================

        def actualizar_opciones(_=None):

            mapa = opciones[modo.get()]

            termino = (
                normal(buscador.get())
                if modo.get() != modos[3]
                else ""
            )

            valores = sorted(
                (
                    k for k in mapa
                    if termino in normal(k)
                ),
                key=str.casefold
            )

            selector.configure(
                values=valores or ["Sin coincidencias"]
            )

            if entidad.get() not in valores:

                entidad.set(
                    valores[0]
                    if valores
                    else "Sin coincidencias"
                )

        def cambiar_modo(_=None):

            buscador.configure(state="normal")
            buscador.delete(0, "end")

            es_resumen = modo.get() == modos[3]

            buscador.configure(
                state="disabled"
                if es_resumen
                else "normal"
            )

            selector.configure(
                state="disabled"
                if es_resumen
                else "normal"
            )

            actualizar_opciones()
            dibujar()

        # =========================================
        # 3. DETALLE COMPLETO DE UNA ASIGNACIÓN
        # =========================================

        def detalle(actividades):

            ventana = ctk.CTkToplevel(
                self.ventana
            )

            ventana.title("Detalle de asignación")
            ventana.geometry("740x520")
            ventana.transient(self.ventana)

            texto = ctk.CTkTextbox(
                ventana,
                wrap="word",
                font=("Arial", 14)
            )

            texto.pack(
                fill="both",
                expand=True,
                padx=15,
                pady=15
            )

            lineas = []

            for f in actividades:

                g = G[f["grupo_id"]]

                lineas.append(
                    f"{DIAS[f['dia']]} · "
                    f"{g['nombre']} · {g['turno']}"
                )

                lineas.append(
                    f"{hora(f['inicio_min'])} - "
                    f"{hora(f['fin_min'])} | "
                    f"{f['duracion']} horas clase | "
                    f"{f['regla']}"
                )

                for m, d, e in zip(
                    f["materia_ids"],
                    f["docente_ids"],
                    f["espacio_ids"]
                ):

                    lineas.append(
                        f"Asignatura: {materia(m)}"
                    )

                    lineas.append(
                        f"Docente: {D[d]['nombre']}"
                    )

                    lineas.append(
                        f"Espacio: {E[e]['nombre']}"
                    )

                lineas.append("-" * 48)

            texto.insert(
                "1.0",
                chr(10).join(lineas)
            )

            texto.configure(state="disabled")

            ctk.CTkButton(
                ventana,
                text="Cerrar",
                command=ventana.destroy,
                fg_color=self.colores["verde"]
            ).pack(pady=(0, 12))

        # =========================================
        # 4. FILTRAR PROPUESTAS REALES
        # =========================================

        def filtrar():

            m = modo.get()
            clave = entidad.get()

            if clave not in opciones[m]:

                return None, []

            i = opciones[m][clave]

            if m == modos[0]:

                filas = [
                    f for f in datos
                    if f["grupo_id"] == i
                ]

            elif m == modos[1]:

                filas = [
                    f for f in datos
                    if i in f["docente_ids"]
                ]

            elif m == modos[2]:

                filas = [
                    f for f in datos
                    if i in f["espacio_ids"]
                ]

            else:

                filas = list(datos)

            j = turnos_op.get(turno.get())

            if j is not None:

                filas = [
                    f for f in filas
                    if f["jornada_id"] == j
                ]

            return i, filas

        # =========================================
        # 5. INFORMACIÓN DE CADA CELDA
        # =========================================

        def contenido(f, i, n):

            m = modo.get()

            grupo = G[f["grupo_id"]]["nombre"]

            doble = (
                f["regla"] == "MODULO_DOBLE"
            )

            rol = 0

            if m == modos[1]:

                rol = f["docente_ids"].index(i)

            elif m == modos[2]:

                rol = f["espacio_ids"].index(i)

            asunto = materia(
                f["materia_ids"][rol]
            )

            if doble and m == modos[0]:

                asunto = "Módulos básicos dobles"

            if n != f["franja_inicio"]:

                return (
                    "↳ "
                    + recortar(asunto, 36)
                    + chr(10)
                    + "Continuación del bloque"
                )

            if m == modos[0]:

                if doble:

                    lineas = [
                        asunto,
                        *(
                            recortar(
                                D[d]["nombre"],
                                30
                            )
                            for d in f["docente_ids"]
                        ),
                        "2 talleres simultáneos"
                    ]

                else:

                    lineas = [
                        recortar(asunto),
                        recortar(
                            D[f["docente_ids"][0]]["nombre"],
                            34
                        ),
                        recortar(
                            E[f["espacio_ids"][0]]["nombre"],
                            30
                        )
                    ]

            elif m == modos[1]:

                lineas = [
                    recortar(asunto),
                    recortar(grupo, 34),
                    recortar(
                        E[f["espacio_ids"][rol]]["nombre"],
                        30
                    )
                ]

            else:

                lineas = [
                    recortar(asunto),
                    recortar(grupo, 34),
                    recortar(
                        D[f["docente_ids"][rol]]["nombre"],
                        30
                    )
                ]

            if f["duracion"] > 1:

                lineas.append(
                    f"Bloque de {f['duracion']} h"
                )

            return chr(10).join(lineas)

        # =========================================
        # 6. CONSTRUIR CUADRÍCULA SEMANAL
        # =========================================

        def dibujar(_=None):
            if modo.get() == modos[3]:

                modo_edicion.set(False)
                casilla_edicion.configure(state="disabled")

            else:

                casilla_edicion.configure(state="normal")

            vista_renderizada["clave"] = vista_actual()

            if (
                origen["vista"] != vista_actual()
                or not modo_edicion.get()
            ):
                origen.update(fila=None, vista=None)

            f_origen = origen["fila"]

            if modo_edicion.get() and f_origen is not None:

                estado_edicion.configure(
                    text=(
                        f"Origen: {G[f_origen['grupo_id']]['nombre']} · "
                        f"{DIAS[f_origen['dia']]} · "
                        f"franja {f_origen['franja_inicio']} · "
                        f"{f_origen['duracion']} h. "
                        "Seleccione la primera franja de destino."
                    )
                )

            elif modo_edicion.get():

                estado_edicion.configure(
                    text="Seleccione el bloque de origen."
                )

            else:

                estado_edicion.configure(
                    text="Modo consulta: seleccione una clase para ver su detalle."
                )


            for w in panel.winfo_children():

                w.destroy()

            i, filas = filtrar()

            if entidad.get() not in opciones[modo.get()]:

                ctk.CTkLabel(
                    panel,
                    text="No hay coincidencias para la búsqueda."
                ).pack(pady=20)

                return

            j_elegida = turnos_op.get(
                turno.get()
            )

            resumen = (
                modo.get() == modos[3]
            )

            if j_elegida is not None:

                jornadas = [j_elegida]

            elif modo.get() == modos[0]:

                jornadas = [
                    G[i]["jornada_id"]
                ]

            elif resumen:

                jornadas = sorted(turnos)

            else:

                jornadas = sorted({
                    f["jornada_id"]
                    for f in filas
                }) or sorted(turnos)

            total = sum(
                f["duracion"]
                for f in filas
            )

            unidades = (
                "horas de grupo"
                if resumen or modo.get() == modos[0]
                else (
                    "horas docentes"
                    if modo.get() == modos[1]
                    else "horas de uso"
                )
            )

            ctk.CTkLabel(
                panel,
                text=(
                    f"Periodo {entrada['anio']} · "
                    f"{total} {unidades} · "
                    f"{len(filas)} bloques · "
                    f"{res['estado']}"
                ),
                font=("Arial", 15, "bold"),
                text_color=self.colores["texto"]
            ).pack(
                anchor="w",
                pady=(0, 8)
            )

            ctk.CTkLabel(
                panel,
                text=("Seleccione origen y destino para editar." if modo_edicion.get() else "Seleccioná una clase para ver el detalle completo."),
                text_color=self.colores["gris"]
            ).pack(
                anchor="w",
                pady=(0, 8)
            )

            # Leyenda de colores.

            leyenda = ctk.CTkFrame(
                panel,
                fg_color="transparent"
            )

            leyenda.pack(
                fill="x",
                pady=(0, 12)
            )

            for regla, color in colores_tipo.items():

                ctk.CTkLabel(
                    leyenda,
                    text=regla.replace("_", " ").title(),
                    fg_color=color,
                    corner_radius=5,
                    text_color="#15334C",
                    padx=8,
                    pady=4
                ).pack(
                    side="left",
                    padx=(0, 6)
                )

            for j in jornadas:

                ctk.CTkLabel(
                    panel,
                    text=turnos[j].title(),
                    font=("Arial", 21, "bold"),
                    text_color=self.colores["texto"]
                ).pack(
                    anchor="w",
                    pady=(12, 8)
                )

                grilla = ctk.CTkFrame(
                    panel,
                    fg_color="#FFFFFF",
                    corner_radius=8
                )

                grilla.pack(
                    fill="x",
                    pady=(0, 15)
                )

                grilla.grid_columnconfigure(
                    0,
                    minsize=100
                )

                for col in range(1, 6):

                    grilla.grid_columnconfigure(
                        col,
                        weight=1,
                        uniform="dia"
                    )

                for col, t in enumerate([
                    "Franja",
                    *[DIAS[d] for d in sorted(DIAS)]
                ]):

                    ctk.CTkLabel(
                        grilla,
                        text=t,
                        fg_color=self.colores["menu"],
                        text_color="#FFFFFF",
                        height=36,
                        font=("Arial", 13, "bold")
                    ).grid(
                        row=0,
                        column=col,
                        sticky="nsew",
                        padx=2,
                        pady=2
                    )

                por_slot = {}

                for f in filas:

                    if f["jornada_id"] != j:

                        continue

                    for n in range(
                        f["franja_inicio"],
                        f["franja_inicio"] + f["duracion"]
                    ):

                        por_slot.setdefault(
                            (f["dia"], n),
                            []
                        ).append(f)

                fila = 1
                previo = None

                for n in sorted(
                    n for jj, n in F
                    if jj == j
                ):

                    ini, fin, _ = F[j, n]

                    # Receso dinámico según Oracle.

                    if previo is not None and ini > previo:

                        ctk.CTkLabel(
                            grilla,
                            text=(
                                "Receso / pausa · "
                                f"{hora(previo)} - {hora(ini)}"
                            ),
                            fg_color="#EDF1F5",
                            text_color="#506174",
                            height=28
                        ).grid(
                            row=fila,
                            column=0,
                            columnspan=6,
                            sticky="ew",
                            padx=2,
                            pady=2
                        )

                        fila += 1

                    ctk.CTkLabel(
                        grilla,
                        text=(
                            f"{n}ª"
                            + chr(10)
                            + f"{hora(ini)} - {hora(fin)}"
                        ),
                        fg_color="#F4F7FA",
                        text_color=self.colores["texto"],
                        font=("Arial", 12, "bold"),
                        height=70
                    ).grid(
                        row=fila,
                        column=0,
                        sticky="nsew",
                        padx=2,
                        pady=2
                    )

                    for col, dia in enumerate(
                        sorted(DIAS),
                        1
                    ):

                        actividades = por_slot.get(
                            (dia, n),
                            []
                        )

                        if not actividades:

                            txt = "Libre"
                            color = "#F4F7FA"

                        elif resumen:

                            docentes = {
                                d
                                for f in actividades
                                for d in f["docente_ids"]
                            }

                            espacios = {
                                e
                                for f in actividades
                                for e in f["espacio_ids"]
                            }

                            txt = (
                                f"{len(actividades)} clases"
                                + chr(10)
                                + f"{len(docentes)} docentes"
                                + chr(10)
                                + f"{len(espacios)} espacios"
                            )

                            color = "#E5F2F3"

                        elif len(actividades) > 1:

                            txt = "Revisar: choque en propuesta"
                            color = "#FDE2E2"

                        else:

                            f = actividades[0]

                            txt = contenido(
                                f,
                                i,
                                n
                            )

                            color = colores_tipo.get(
                                f["regla"],
                                "#E5F2F3"
                            )

                        if (
                            modo_edicion.get()
                            and origen["fila"] is not None
                            and any(
                                clave_bloque(a) == clave_bloque(origen["fila"])
                                for a in actividades
                            )
                        ):
                            color = "#B5E4D8"

                        celda = ctk.CTkFrame(
                            grilla,
                            fg_color=color,
                            corner_radius=5
                        )

                        celda.grid(
                            row=fila,
                            column=col,
                            sticky="nsew",
                            padx=2,
                            pady=2
                        )

                        ancho = max(
                            90,
                            min(
                                210,
                                (
                                    self.ventana.winfo_width()
                                    - 435
                                ) // 5
                            )
                        )

                        etiqueta = ctk.CTkLabel(
                            celda,
                            text=txt,
                            wraplength=ancho,
                            justify="left",
                            anchor="w",
                            text_color="#15334C",
                            font=("Arial", 12)
                        )

                        etiqueta.pack(
                            fill="both",
                            expand=True,
                            padx=8,
                            pady=8
                        )

                        accion = (
                            lambda evento, jj=j, dd=dia, nn=n, aa=tuple(actividades):
                            clic_celda(jj, dd, nn, aa)
                        )
                        celda.bind("<Button-1>", accion)
                        etiqueta.bind("<Button-1>", accion)

                    previo = fin
                    fila += 1

        modo_edicion = BooleanVar(
            master=self.ventana,
            value=False
        )

        origen = {
            "fila": None,
            "vista": None
        }

        vista_renderizada = {"clave": None}

        def vista_actual():
            return modo.get(), entidad.get(), turno.get()

        def clave_bloque(f):
            return f["demanda_id"], f["bloque_id"]

        def cancelar_origen(redibujar=True):

            origen.update(fila=None, vista=None)

            if redibujar:
                dibujar()

        def clic_celda(j, dia, n, actividades):

            nonlocal propuesta, res, datos

            if getattr(self, "_propuesta_motor", None) is not propuesta:

                self.messagebox.showwarning(
                    "Propuesta actualizada",
                    "La cuadrícula cambió. Se actualizará.",
                    parent=self.ventana
                )

                self.cuadricula_horario_visual()
                return

            if vista_actual() != vista_renderizada["clave"]:
                dibujar()
                return

            if not modo_edicion.get() or modo.get() == modos[3]:

                if actividades:
                    detalle(actividades)

                return

            if getattr(self, "_motor_en_curso", False):

                self.messagebox.showwarning(
                    "Motor en ejecución",
                    "Espere a que finalice el cálculo.",
                    parent=self.ventana
                )

                return

            # Seleccionar bloque de origen.

            if origen["fila"] is None:

                if len(actividades) != 1:

                    estado_edicion.configure(
                        text="Seleccione una celda con un único bloque."
                    )

                    return

                origen.update(
                    fila=actividades[0],
                    vista=vista_actual()
                )

                dibujar()
                return

            # Seleccionar destino.

            f = origen["fila"]
            k = clave_bloque(f)
            h = f["duracion"]

            if j != f["jornada_id"]:

                estado_edicion.configure(
                    text="El destino debe estar en la misma jornada."
                )

                return

            if (
                not 1 <= n <= 8
                or n + h - 1 > 8
                or any(
                    (j, s) not in F
                    for s in range(n, n + h)
                )
            ):

                estado_edicion.configure(
                    text="El bloque completo no cabe en el destino."
                )

                return

            if (dia, n) == (f["dia"], f["franja_inicio"]):

                estado_edicion.configure(
                    text="Ese es el origen. Seleccione otro destino."
                )

                return

            movimientos = {
                k: dict(
                    dia=dia,
                    franja_inicio=n,
                    espacio_ids=tuple(f["espacio_ids"])
                )
            }

            # Examinar todas las franjas del destino.

            _, visibles = filtrar()

            ocupantes = {
                clave_bloque(b): b
                for b in visibles
                if clave_bloque(b) != k
                and b["jornada_id"] == j
                and b["dia"] == dia
                and b["franja_inicio"] < n + h
                and n < b["franja_inicio"] + b["duracion"]
            }

            # Intercambio de bloques completos.

            if len(ocupantes) == 1:

                kb, b = next(iter(ocupantes.items()))

                if (
                    b["duracion"] == h
                    and b["franja_inicio"] == n
                ):

                    respuesta = self.messagebox.askyesnocancel(
                        "Intercambiar bloques",
                        "El destino contiene otro bloque del mismo tamaño. "
                        "¿Preparar un intercambio? "
                        "Sí: intercambiar. "
                        "No: preparar solo el movimiento.",
                        parent=self.ventana
                    )

                    if respuesta is None:
                        return

                    if respuesta:

                        movimientos[kb] = dict(
                            dia=f["dia"],
                            franja_inicio=f["franja_inicio"],
                            espacio_ids=tuple(b["espacio_ids"])
                        )

            # Reutilizar el editor y validador existentes.

            cancelar_origen(False)

            self.editar_horario_visual(
                bloque_inicial=k,
                movimientos_iniciales=movimientos,
                propuesta_esperada=propuesta
            )

            # Actualizar la propuesta sin perder los filtros.

            nueva = getattr(self, "_propuesta_motor", None)

            if nueva is not propuesta:

                if not nueva or nueva[0] is not entrada:

                    self.cuadricula_horario_visual()
                    return

                propuesta = nueva
                res = nueva[1]
                datos = res["filas"]

            dibujar()


        casilla_edicion = ctk.CTkCheckBox(
            controles,
            text="Modo edición: origen y destino",
            variable=modo_edicion,
            command=cancelar_origen
        )

        casilla_edicion.grid(
            row=3,
            column=0,
            columnspan=2,
            sticky="w",
            padx=12,
            pady=6
        )

        ctk.CTkButton(
            controles,
            text="Cancelar selección",
            command=cancelar_origen,
            fg_color=self.colores["verde"]
        ).grid(
            row=3,
            column=2,
            sticky="ew",
            padx=12,
            pady=6
        )

        estado_edicion = ctk.CTkLabel(
            controles,
            text="",
            wraplength=630,
            justify="left",
            text_color=self.colores["texto"]
        )

        estado_edicion.grid(
            row=4,
            column=0,
            columnspan=3,
            sticky="w",
            padx=12,
            pady=(0, 10)
        )

        tipo_selector.configure(
            command=cambiar_modo
        )

        turno_selector.configure(
            command=dibujar
        )

        selector.configure(
            command=dibujar
        )

        buscador.bind(
            "<KeyRelease>",
            actualizar_opciones
        )

        ctk.CTkButton(
            controles,
            text="Consultar horario",
            command=dibujar,
            fg_color=self.colores["verde"]
        ).grid(
            row=2,
            column=0,
            columnspan=2,
            sticky="ew",
            padx=12,
            pady=(4, 12)
        )

        actualizar_opciones()
        dibujar()


    def medir_calidad_motor(self, entrada, propuesta):

        from collections import defaultdict

        ocup = defaultdict(set)

        for f in propuesta["filas"]:

            for d in f["docente_ids"]:

                if entrada["docentes"][d]["tipo"] == "REGULAR":

                    ocup[
                        d,
                        f["jornada_id"],
                        f["dia"]
                    ].update(
                        range(
                            f["franja_inicio"],
                            f["franja_inicio"] + f["duracion"]
                        )
                    )

        detalle = defaultdict(int)
        prioridad = 0

        for (d, j, dia), slots in ocup.items():

            detalle[d] += (
                max(slots)
                - min(slots)
                + 1
                - len(slots)
            )

            prioridad += sum(
                n - 1 for n in slots
            )

        return dict(
            huecos=sum(detalle.values()),
            prioridad=prioridad,
            jornadas=len(ocup),
            detalle=dict(detalle)
        )


    def objetivo_optimizacion_motor(
        self,
        modelo,
        entrada,
        ocup_doc,
        sesiones,
        prioridad,
        propuesta_base
    ):

        if (
            propuesta_base is None
            or not propuesta_base.get("filas")
        ):

            raise ValueError(
                "La optimización requiere "
                "una propuesta completa."
            )

        base = {
            (
                f["demanda_id"],
                f["bloque_id"]
            ): f
            for f in propuesta_base["filas"]
        }

        if (
            len(base) != len(sesiones)
            or len(base) != len(propuesta_base["filas"])
        ):

            raise ValueError(
                "La propuesta no corresponde "
                "a la carga actual."
            )

        # =========================================
        # 1. DETECTAR HORAS PUENTE DOCENTES
        # =========================================

        huecos = []

        for d, j, dia in sorted({
            (d, j, di)
            for d, j, di, n in ocup_doc
        }):

            if entrada["docentes"][d]["tipo"] != "REGULAR":
                continue

            oc = [
                ocup_doc[d, j, dia, n]
                for n in range(1, 9)
            ]

            for k in range(1, 7):

                antes = modelo.NewBoolVar(
                    f"antes_{d}_{j}_{dia}_{k}"
                )

                despues = modelo.NewBoolVar(
                    f"despues_{d}_{j}_{dia}_{k}"
                )

                gap = modelo.NewBoolVar(
                    f"puente_{d}_{j}_{dia}_{k}"
                )

                modelo.AddMaxEquality(
                    antes,
                    oc[:k]
                )

                modelo.AddMaxEquality(
                    despues,
                    oc[k + 1:]
                )

                modelo.Add(gap <= antes)
                modelo.Add(gap <= despues)
                modelo.Add(gap <= 1 - oc[k])

                modelo.Add(
                    gap >= antes + despues - oc[k] - 1
                )

                huecos.append(gap)

        # =========================================
        # 2. APROVECHAR EL HORARIO ANTERIOR
        # =========================================

        movimientos = []

        for (
            i,
            b,
            demanda,
            h,
            opciones,
            elecciones
        ) in sesiones:

            f = base.get((i, b))

            if (
                f is None
                or len(f["espacio_ids"]) != len(elecciones)
            ):

                raise ValueError(
                    "Propuesta anterior desactualizada."
                )

            elegida = None

            for x, dia, n, ini, fin in opciones:

                coincide = int(
                    (dia, n)
                    == (f["dia"], f["franja_inicio"])
                )

                modelo.AddHint(x, coincide)

                if coincide:

                    elegida = x

            if elegida is None:

                raise ValueError(
                    "La franja anterior "
                    "ya no está disponible."
                )

            movimientos.append(
                1 - elegida
            )

            # Conservar espacios siempre que sea posible.

            for rol, variables in enumerate(elecciones):

                anterior = None

                for e, p in variables:

                    coincide = int(
                        e == f["espacio_ids"][rol]
                    )

                    modelo.AddHint(p, coincide)

                    if coincide:

                        anterior = p

                if anterior is None:

                    raise ValueError(
                        "El espacio anterior "
                        "ya no está disponible."
                    )

                movimientos.append(
                    1 - anterior
                )

        # =========================================
        # 3. OBJETIVO MATEMÁTICO JERÁRQUICO
        # =========================================

        peso_prioridad = (
            len(movimientos) + 1
        )

        peso_huecos = (
            7 * sum(
                entrada["horas_docente"].values()
            ) + 1
        ) * peso_prioridad

        costo = (
            peso_huecos * sum(huecos)
            + peso_prioridad * sum(prioridad)
            + sum(movimientos)
        )

        anterior = self.medir_calidad_motor(
            entrada,
            propuesta_base
        )

        # No aceptar un costo peor que el inicial.

        modelo.Add(
            costo
            <= anterior["huecos"] * peso_huecos
            + anterior["prioridad"] * peso_prioridad
        )

        modelo.Minimize(costo)


    def optimizar_horario_visual(self):

        if not self.permitir_gestion_academica():
            return
        import threading
        from queue import Queue, Empty

        if getattr(self, "_motor_en_curso", False):

            print(
                "Ya existe una generación "
                "u optimización en ejecución."
            )

            return

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if (
            not propuesta
            or not propuesta[1].get("filas")
            or propuesta[1]["estado"] not in ("FEASIBLE","OPTIMAL","VALIDADO_MANUAL")
        ):

            print(
                "Primero genere una propuesta "
                "válida de horario."
            )

            return

        entrada_anterior, base = propuesta

        # =========================================
        # 4. COMPROBAR DATOS REALES DE ORACLE
        # =========================================

        actual = self.preparar_entrada_motor(
            entrada_anterior["anio"]
        )

        if actual["errores"]:

            tabla(
                ("Diagnóstico bloqueante",),
                [
                    (e,)
                    for e in actual["errores"]
                ]
            )

            return

        def firmas(r):

            return sorted(
                (
                    d["grupo_id"],
                    d["jornada_id"],
                    d["regla"],
                    tuple(d["materia_ids"]),
                    tuple(d["docente_ids"]),
                    tuple(
                        (
                            b["duracion"],
                            tuple(
                                tuple(sorted(c))
                                for c in b["espacios"]
                            )
                        )
                        for b in d["bloques"]
                    )
                )
                for d in r["demandas"]
            )

        claves = (
            "anio",
            "periodo_id",
            "grupos",
            "docentes",
            "franjas",
            "espacios",
            "disponibilidad",
            "registros",
            "horas_grupo",
            "horas_docente"
        )

        if (
            any(
                actual[k] != entrada_anterior[k]
                for k in claves
            )
            or firmas(actual) != firmas(entrada_anterior)
        ):

            print(
                "Los datos académicos cambiaron. "
                "Genere una propuesta nueva "
                "antes de optimizar."
            )

            return

        entrada = dict(entrada_anterior)

        entrada["alertas"] = list(
            actual["alertas"]
        )

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute(
                    "SELECT id, nombre FROM materias"
                )

                entrada["materias"] = dict(
                    cur.fetchall()
                )

        tiempo = input(
            "Tiempo máximo de optimización "
            "(Enter = 180 segundos): "
        ).strip()

        if tiempo and (
            not tiempo.isdigit()
            or not 10 <= int(tiempo) <= 900
        ):

            print("Tiempo inválido.")

            return

        alerta = input(
            "Alertar transición entre jornadas (S/n): "
        ).strip().casefold()

        if alerta not in ("", "s", "n"):

            print("Respuesta inválida.")

            return

        segundos = int(tiempo) if tiempo else 180

        inicial = self.medir_calidad_motor(
            entrada,
            base
        )

        def resolver():

            try:

                return self.resolver_horario_motor(
                    entrada,
                    segundos,
                    alerta != "n",
                    optimizar=True,
                    propuesta_base=base
                )

            except Exception as error:

                return dict(
                    estado="ERROR",
                    errores=[str(error)],
                    filas=[],
                    alertas=[],
                    segundos=0
                )

        # =========================================
        # 5. COMPARAR CALIDAD ANTES Y DESPUÉS
        # =========================================

        def finalizar(nueva):

            self._motor_en_curso = False

            if (
                nueva["estado"] not in (
                    "FEASIBLE",
                    "OPTIMAL"
                )
                or nueva["errores"]
                or not nueva["filas"]
            ):

                mensaje = (
                    f"Optimización: {nueva['estado']}. "
                    "Se conserva la propuesta anterior. "
                    + "; ".join(nueva["errores"])
                )

                self._ultimo_aviso_optimizacion = (
                    id(base),
                    mensaje
                )

                return mensaje

            final = self.medir_calidad_motor(
                entrada,
                nueva
            )

            if (
                final["huecos"],
                final["prioridad"]
            ) > (
                inicial["huecos"],
                inicial["prioridad"]
            ):

                mensaje = (
                    "No se obtuvo una mejora aceptable. "
                    "Se conserva la propuesta anterior."
                )

                self._ultimo_aviso_optimizacion = (
                    id(base),
                    mensaje
                )

                return mensaje

            anterior = {
                (
                    f["demanda_id"],
                    f["bloque_id"]
                ): f
                for f in base["filas"]
            }

            cambios_horario = 0
            cambios_espacio = 0

            for f in nueva["filas"]:

                a = anterior[
                    f["demanda_id"],
                    f["bloque_id"]
                ]

                cambios_horario += (
                    a["dia"],
                    a["franja_inicio"]
                ) != (
                    f["dia"],
                    f["franja_inicio"]
                )

                cambios_espacio += sum(
                    e != v
                    for e, v in zip(
                        a["espacio_ids"],
                        f["espacio_ids"]
                    )
                )

            nueva["comparacion"] = [
                (
                    "Horas puente de docentes regulares",
                    inicial["huecos"],
                    final["huecos"]
                ),
                (
                    "Penalización de prioridad temprana",
                    inicial["prioridad"],
                    final["prioridad"]
                ),
                (
                    "Jornadas-docente activas (regulares)",
                    inicial["jornadas"],
                    final["jornadas"]
                ),
                (
                    "Bloques reubicados",
                    0,
                    cambios_horario
                ),
                (
                    "Espacios reasignados",
                    0,
                    cambios_espacio
                )
            ]

            if base.get("ediciones_manuales"):
                nueva["ediciones_manuales"]=list(base["ediciones_manuales"])
            if base.get("almacenado_id") is not None:
                nueva["version_origen"]=dict(id=base["almacenado_id"],version=base["version"])
            self._propuesta_motor = (
                entrada,
                nueva
            )

            mensaje = (
                f"Optimización: {nueva['estado']}. "
                f"Horas puente: {inicial['huecos']} "
                f"→ {final['huecos']}."
            )

            self._ultimo_aviso_optimizacion = (
                id(nueva),
                mensaje
            )

            return mensaje

        if not hasattr(self, "area"):

            print(finalizar(resolver()))

            self.ver_propuesta_motor()

            return

        # =========================================
        # 6. OPTIMIZACIÓN EN SEGUNDO PLANO
        # =========================================

        self._motor_en_curso = True

        etiqueta = self.ctk.CTkLabel(
            self.area,
            text=(
                "Optimizando · horas puente iniciales: "
                f"{inicial['huecos']}"
            ),
            text_color=self.colores["verde"],
            wraplength=750
        )

        etiqueta.pack(
            anchor="w",
            padx=25,
            pady=12
        )

        cola = Queue()

        def trabajo():

            cola.put(resolver())

        def consultar():

            try:

                res = cola.get_nowait()

            except Empty:

                self.ventana.after(
                    300,
                    consultar
                )

                return

            mensaje = finalizar(res)

            if etiqueta.winfo_exists():

                etiqueta.configure(
                    text=mensaje
                )

                self.ctk.CTkButton(
                    self.area,
                    text="Consultar propuesta y calidad",
                    command=self.ver_propuesta_motor,
                    fg_color=self.colores["verde"]
                ).pack(
                    anchor="w",
                    padx=25,
                    pady=10
                )

        threading.Thread(
            target=trabajo,
            daemon=True
        ).start()

        self.ventana.after(
            300,
            consultar
        )


    def resolver_horario_motor(
        self,
        r,
        segundos=120,
        alertar_transicion=True, *, optimizar=False, propuesta_base=None
    ):

        from collections import defaultdict, Counter
        import os
        from ortools.sat.python import cp_model

        salida = dict(
            estado="DATOS_INVALIDOS",
            filas=[],
            errores=list(r["errores"]),
            alertas=list(r["alertas"]),
            segundos=0
        )

        if salida["errores"]:
            return salida

        if not r["demandas"]:
            salida["errores"].append(
                "No existen demandas académicas."
            )
            return salida

        if not 10 <= segundos <= 900:
            raise ValueError(
                "Seleccione entre 10 y 900 segundos."
            )

        F, D, G, A, E = (
            r[k]
            for k in (
                "franjas",
                "docentes",
                "grupos",
                "disponibilidad",
                "espacios"
            )
        )

        dias = sorted(DIAS)

        modelo = cp_model.CpModel()

        horizonte = max(dias) * 1440

        recursos = defaultdict(list)
        cobertura_g = defaultdict(list)
        cobertura_d = defaultdict(list)

        pares_doc = set()
        sesiones = []

        # =========================================
        # 1. VARIABLES DEL MODELO MATEMÁTICO
        # =========================================

        for i, demanda in enumerate(r["demandas"]):

            g = demanda["grupo_id"]
            j = demanda["jornada_id"]
            docentes = demanda["docente_ids"]

            if F[j, 1][2] not in (
                "MATUTINA",
                "VESPERTINA"
            ):
                salida["errores"].append(
                    f"Jornada {j}: turno inválido."
                )
                return salida

            por_dia = defaultdict(list)
            anteriores = {}

            for b, bloque in enumerate(
                demanda["bloques"]
            ):

                h = bloque["duracion"]
                tag = f"{i}_{b}"

                opciones = []

                # =================================
                # 2. DISPONIBILIDAD DOCENTE
                # =================================

                for dia in dias:

                    for n in range(1, 10 - h):

                        slots = range(n, n + h)

                        if not all(
                            (j, k) in F
                            for k in slots
                        ):
                            continue

                        if not all(
                            A.get(
                                (d, j, dia, k),
                                False
                            )
                            for d in docentes
                            for k in slots
                        ):
                            continue

                        ini = (
                            (dia - 1) * 1440
                            + F[j, n][0]
                        )

                        fin = (
                            (dia - 1) * 1440
                            + F[j, n + h - 1][1]
                        )

                        x = modelo.NewBoolVar(
                            f"x_{tag}_{dia}_{n}"
                        )

                        opciones.append(
                            (x, dia, n, ini, fin)
                        )

                        por_dia[dia].append(x)

                        for k in slots:

                            cobertura_g[
                                g, j, dia, k
                            ].append(x)

                            for d in docentes:

                                cobertura_d[
                                    d, j, dia, k
                                ].append(x)

                                pares_doc.add((d, j))

                if not opciones:

                    salida["errores"].append(
                        f"Grupo {g}, materia(s) "
                        f"{demanda['materia_ids']}: "
                        "no hay disponibilidad conjunta "
                        f"para un bloque de {h} horas."
                    )

                    salida["estado"] = "SIN_CANDIDATOS"

                    return salida

                modelo.AddExactlyOne([
                    x for x, *_ in opciones
                ])

                inicio = modelo.NewIntVar(
                    0,
                    horizonte,
                    f"ini_{tag}"
                )

                fin = modelo.NewIntVar(
                    0,
                    horizonte,
                    f"fin_{tag}"
                )

                duracion = modelo.NewIntVar(
                    1,
                    1440,
                    f"dur_{tag}"
                )

                modelo.Add(
                    inicio == sum(
                        x * s
                        for x, _, _, s, _ in opciones
                    )
                )

                modelo.Add(
                    fin == sum(
                        x * e
                        for x, _, _, _, e in opciones
                    )
                )

                intervalo = modelo.NewIntervalVar(
                    inicio,
                    duracion,
                    fin,
                    f"clase_{tag}"
                )

                recursos["G", g].append(intervalo)

                for d in docentes:
                    recursos["D", d].append(intervalo)

                # =================================
                # 3. ASIGNACIÓN DE AULAS Y TALLERES
                # =================================

                elecciones = []

                for rol, candidatos in enumerate(
                    bloque["espacios"]
                ):

                    variables = []

                    for e in sorted(set(candidatos)):

                        if e not in E:
                            continue

                        p = modelo.NewBoolVar(
                            f"esp_{tag}_{rol}_{e}"
                        )

                        opt = modelo.NewOptionalIntervalVar(
                            inicio,
                            duracion,
                            fin,
                            p,
                            f"uso_{tag}_{rol}_{e}"
                        )

                        recursos["E", e].append(opt)

                        variables.append((e, p))

                    if not variables:

                        salida["estado"] = "SIN_CANDIDATOS"

                        salida["errores"].append(
                            f"Grupo {g}: bloque sin "
                            "espacio activo."
                        )

                        return salida

                    modelo.AddExactlyOne([
                        p for _, p in variables
                    ])

                    elecciones.append(variables)

                # Reducir combinaciones equivalentes.

                firma = (
                    h,
                    tuple(
                        tuple(sorted(set(c)))
                        for c in bloque["espacios"]
                    )
                )

                if firma in anteriores:

                    modelo.Add(
                        anteriores[firma] < inicio
                    )

                anteriores[firma] = inicio

                sesiones.append((
                    i,
                    b,
                    demanda,
                    h,
                    opciones,
                    elecciones
                ))

            # =====================================
            # 4. DISTRIBUCIÓN DE ASIGNATURAS
            # =====================================

            if demanda["regla"] in (
                "REGULAR",
                "LABORATORIO"
            ):

                for xs in por_dia.values():

                    modelo.Add(sum(xs) <= 1)

        # =========================================
        # 5. RESTRICCIÓN DE CERO CHOQUES
        # =========================================

        for intervalos in recursos.values():

            modelo.AddNoOverlap(intervalos)

        def ocupado(xs, nombre):

            o = modelo.NewBoolVar(nombre)

            modelo.Add(o == sum(xs))

            return o

        # =========================================
        # 6. HORARIO ESTUDIANTIL SIN HUECOS
        # =========================================

        for g, info in G.items():

            j = info["jornada_id"]

            semana = []

            for dia in dias:

                oc = [
                    ocupado(
                        cobertura_g[g, j, dia, n],
                        f"g_{g}_{dia}_{n}"
                    )
                    for n in range(1, 9)
                ]

                modelo.Add(oc[0] == 1)

                for a, b in zip(oc, oc[1:]):

                    modelo.Add(a >= b)

                modelo.Add(sum(oc) <= 8)

                semana.extend(oc)

            modelo.Add(sum(semana) <= 40)

        # =========================================
        # 7. EXCLUSIVIDAD DOCENTE
        # =========================================

        ocup_doc = {}
        horas_doc = defaultdict(list)
        prioridad = []

        for d, j in sorted(pares_doc):

            exclusivo = (
                D[d]["tipo"] == "EXCLUSIVO"
            )

            turno = F[j, 1][2]

            for dia in dias:

                oc = []

                for n in range(1, 9):

                    o = ocupado(
                        cobertura_d[d, j, dia, n],
                        f"d_{d}_{j}_{dia}_{n}"
                    )

                    ocup_doc[d, j, dia, n] = o

                    oc.append(o)

                    horas_doc[d].append(o)

                    if not exclusivo:

                        prioridad.append(
                            (n - 1) * o
                        )

                if exclusivo:

                    for a, b in zip(oc, oc[1:]):

                        if turno == "MATUTINA":

                            modelo.Add(a <= b)

                        else:

                            modelo.Add(a >= b)

        # =========================================
        # 8. HORAS PAGADAS Y SOBRECARGA
        # =========================================

        for d, horas in horas_doc.items():

            if not D[d]["permitir_sobrecarga"]:

                modelo.Add(
                    sum(horas)
                    <= D[d]["horas_pagadas"]
                )

        # =========================================
        # 9. OBJETIVO DE OPTIMIZACIÓN
        # =========================================

        if optimizar:
            self.objetivo_optimizacion_motor(
                modelo, r, ocup_doc, sesiones,
                prioridad, propuesta_base
            )
            salida["modo"] = "OPTIMIZADO"
        else:
            modelo.Minimize(sum(prioridad))
            salida["modo"] = "GENERACION"

        solver = cp_model.CpSolver()

        solver.parameters.max_time_in_seconds = (
            float(segundos)
        )

        solver.parameters.num_search_workers = min(
            8,
            os.cpu_count() or 1
        )

        estado = solver.Solve(modelo)

        salida["estado"] = solver.StatusName(estado)

        salida["segundos"] = solver.WallTime()

        if estado not in (
            cp_model.OPTIMAL,
            cp_model.FEASIBLE
        ):

            return salida

        salida["objetivo"] = solver.ObjectiveValue()

        salida["cota"] = solver.BestObjectiveBound()

        # =========================================
        # 10. EXTRAER HORARIO GENERADO
        # =========================================

        control = defaultdict(list)

        h_grupo = Counter()
        h_doc = Counter()

        for (
            i,
            b,
            demanda,
            h,
            opciones,
            elecciones
        ) in sesiones:

            _, dia, n, ini, fin = next(
                o for o in opciones
                if solver.Value(o[0])
            )

            espacios = tuple(
                next(
                    e for e, p in vs
                    if solver.Value(p)
                )
                for vs in elecciones
            )

            g = demanda["grupo_id"]
            j = demanda["jornada_id"]

            docentes = tuple(
                demanda["docente_ids"]
            )

            salida["filas"].append(
                dict(
                    demanda_id=i,
                    bloque_id=b,
                    dia=dia,
                    grupo_id=g,
                    jornada_id=j,
                    franja_inicio=n,
                    duracion=h,
                    inicio_min=F[j, n][0],
                    fin_min=F[j, n + h - 1][1],
                    materia_ids=tuple(
                        demanda["materia_ids"]
                    ),
                    docente_ids=docentes,
                    espacio_ids=espacios,
                    regla=demanda["regla"]
                )
            )

            h_grupo[g] += h

            for d in docentes:

                h_doc[d] += h

            for recurso in [
                ("G", g),
                *[("D", d) for d in docentes],
                *[("E", e) for e in espacios]
            ]:

                control[recurso].append(
                    (ini, fin)
                )

        # =========================================
        # 11. VERIFICACIÓN ADICIONAL DEL RESULTADO
        # =========================================

        for recurso, intervalos in control.items():

            orden = sorted(intervalos)

            if any(
                a[1] > b[0]
                for a, b in zip(
                    orden,
                    orden[1:]
                )
            ):

                salida["errores"].append(
                    f"Choque detectado al extraer: "
                    f"{recurso}"
                )

        if (
            dict(h_grupo) != r["horas_grupo"]
            or dict(h_doc) != r["horas_docente"]
        ):

            salida["errores"].append(
                "La propuesta no conserva "
                "la carga semanal."
            )

        if salida["errores"]:

            salida.update(
                estado="ERROR_EXTRACCION",
                filas=[]
            )

            return salida

        # =========================================
        # 12. ALERTAS ENTRE JORNADAS
        # =========================================

        if alertar_transicion:

            for d in D:

                for dia in dias:

                    manana = any(
                        solver.Value(o)
                        for (dd, j, di, n), o
                        in ocup_doc.items()
                        if dd == d
                        and di == dia
                        and n == 8
                        and F[j, n][2] == "MATUTINA"
                    )

                    tarde = any(
                        solver.Value(o)
                        for (dd, j, di, n), o
                        in ocup_doc.items()
                        if dd == d
                        and di == dia
                        and n == 1
                        and F[j, n][2] == "VESPERTINA"
                    )

                    if manana and tarde:

                        salida["alertas"].append(
                            f"{D[d]['nombre']} · "
                            f"{DIAS[dia]}: "
                            "8ª matutina y 1ª vespertina."
                        )

        salida["filas"].sort(
            key=lambda f: (
                f["dia"],
                f["inicio_min"],
                f["grupo_id"]
            )
        )

        return salida


    def generar_horario_visual(self):

        if not self.permitir_gestion_academica():
            return
        import threading
        from queue import Queue, Empty

        if getattr(self, "_motor_en_curso", False):

            print(
                "Ya existe una generación en ejecución."
            )

            return

        valor = input(
            "Año académico "
            "(Enter = único activo): "
        ).strip()

        tiempo = input(
            "Tiempo máximo del solver en segundos "
            "(Enter = 120): "
        ).strip()

        if (
            valor and (
                not valor.isdigit()
                or not 2000 <= int(valor) <= 2100
            )
            or tiempo and (
                not tiempo.isdigit()
                or not 10 <= int(tiempo) <= 900
            )
        ):

            print("Año o tiempo inválido.")

            return

        alerta = input(
            "Alertar transición entre jornadas (S/n): "
        ).strip().casefold()

        if alerta not in ("", "s", "n"):

            print("Respuesta inválida.")

            return

        entrada = self.preparar_entrada_motor(
            int(valor) if valor else None
        )

        if entrada["errores"]:

            tabla(
                ("Diagnóstico bloqueante",),
                [
                    (e,)
                    for e in entrada["errores"]
                ]
            )

            print(
                "Generación bloqueada. "
                "Complete los datos reales."
            )

            return

        # Leer nombres reales de asignaturas.

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute(
                    "SELECT id, nombre FROM materias"
                )

                entrada["materias"] = dict(
                    cur.fetchall()
                )

        segundos = int(tiempo) if tiempo else 120

        if not hasattr(self, "area"):

            self._propuesta_motor = (
                entrada,
                self.resolver_horario_motor(
                    entrada,
                    segundos,
                    alerta != "n"
                )
            )

            self.ver_propuesta_motor()

            return

        # =========================================
        # EJECUCIÓN EN SEGUNDO PLANO
        # =========================================

        cola = Queue()

        self._motor_en_curso = True
        self._propuesta_motor = None

        etiqueta = self.ctk.CTkLabel(
            self.area,
            text=(
                "Generando propuesta académica. "
                "Puede navegar por el sistema."
            ),
            text_color=self.colores["verde"],
            wraplength=750
        )

        etiqueta.pack(
            anchor="w",
            padx=25,
            pady=12
        )

        def trabajo():

            try:

                res = self.resolver_horario_motor(
                    entrada,
                    segundos,
                    alerta != "n"
                )

            except Exception as error:

                res = dict(
                    estado="ERROR",
                    filas=[],
                    errores=[str(error)],
                    alertas=[],
                    segundos=0
                )

            cola.put(res)

        def consultar():

            try:

                res = cola.get_nowait()

            except Empty:

                self.ventana.after(
                    300,
                    consultar
                )

                return

            self._motor_en_curso = False

            self._propuesta_motor = (
                entrada,
                res
            )

            if etiqueta.winfo_exists():

                etiqueta.configure(
                    text=(
                        "Generación finalizada · "
                        f"{res['estado']}."
                    )
                )

                self.ctk.CTkButton(
                    self.area,
                    text="Consultar resultado",
                    command=self.ver_propuesta_motor,
                    fg_color=self.colores["verde"]
                ).pack(
                    anchor="w",
                    padx=25,
                    pady=10
                )

        threading.Thread(
            target=trabajo,
            daemon=True
        ).start()

        self.ventana.after(
            300,
            consultar
        )


    def ver_propuesta_motor(self):

        visual = hasattr(self, "area")

        if visual:

            self.encabezado_visual(
                "Propuesta de horario",
                "Consulta de borrador · no publicado"
            )

        propuesta = getattr(
            self,
            "_propuesta_motor",
            None
        )

        if propuesta is None:

            msj = (
                "El motor está trabajando."
                if getattr(
                    self,
                    "_motor_en_curso",
                    False
                )
                else
                "Todavía no existe una propuesta."
            )

            if visual:

                self.mostrar_resultado_visual(msj)

            else:

                print(msj)

            return

        entrada, res = propuesta

        resumen = (
            f"Periodo: {entrada['anio']} | "
            f"Estado: {res['estado']} | "
            f"Bloques: {len(res['filas'])} | "
            f"Tiempo del solver: "
            f"{res['segundos']:.1f} s"
        )

        if res.get("almacenado_id") is not None:
            resumen += (
                f" | Versión {res['version']} "
                f"· ID {res['almacenado_id']}"
            )

        if res["estado"] == "UNKNOWN":

            resumen += (
                " · Búsqueda inconclusa; "
                "no demuestra inviabilidad."
            )

        if res["estado"] == "INFEASIBLE":

            resumen += (
                " · No existe solución bajo las "
                "restricciones de este modelo."
            )

        if res["estado"] == "FEASIBLE":

            resumen += (
                " · Solución válida; "
                "optimalidad no demostrada."
            )

        if res["estado"]=="VALIDADO_MANUAL":
            resumen += " · Validación manual; no certifica optimalidad CP-SAT."
        if res["estado"] == "OPTIMAL":

            resumen += (
                " · Óptima para el objetivo de "
                "compactación y estabilidad."
                if res.get("modo") == "OPTIMIZADO"
                else
                " · Óptima para el objetivo de prioridad temprana."
            )

        if visual:

            self.mostrar_resultado_visual(resumen)

        else:

            print(resumen)

        mostrar = (
            self.tabla_visual
            if visual else tabla
        )

        aviso = getattr(
            self,
            "_ultimo_aviso_optimizacion",
            None
        )

        if aviso and aviso[0] == id(res):

            if visual:
                self.mostrar_resultado_visual(aviso[1])
            else:
                print(aviso[1])

        if res["filas"]:

            calidad = self.medir_calidad_motor(
                entrada,
                res
            )

            if res.get("comparacion"):

                mostrar(
                    ("Indicador", "Anterior", "Optimizado"),
                    res["comparacion"]
                )

            else:

                mostrar(
                    ("Indicador", "Valor"),
                    [
                        (
                            "Horas puente de docentes regulares",
                            calidad["huecos"]
                        ),
                        (
                            "Penalización de prioridad temprana",
                            calidad["prioridad"]
                        ),
                        (
                            "Jornadas-docente activas",
                            calidad["jornadas"]
                        )
                    ]
                )

        avisos = [
            ("ERROR", e)
            for e in res["errores"]
        ] + [
            ("ALERTA", a)
            for a in res["alertas"]
        ]

        if avisos:

            mostrar(
                ("Tipo", "Detalle"),
                avisos
            )

        if res["filas"]:

            filas = []

            for f in res["filas"]:

                g = entrada["grupos"][f["grupo_id"]]

                filas.append((
                    DIAS[f["dia"]],
                    g["nombre"],
                    g["turno"],
                    (
                        f"{hhmm(f['inicio_min'])} - "
                        f"{hhmm(f['fin_min'])}"
                    ),
                    f["duracion"],
                    " / ".join(
                        entrada["materias"].get(
                            m, str(m)
                        )
                        for m in f["materia_ids"]
                    ),
                    " / ".join(
                        entrada["docentes"][d]["nombre"]
                        for d in f["docente_ids"]
                    ),
                    " / ".join(
                        entrada["espacios"][e]["nombre"]
                        for e in f["espacio_ids"]
                    )
                ))

            mostrar(
                (
                    "Día",
                    "Grupo",
                    "Jornada",
                    "Horario",
                    "Horas",
                    "Materia",
                    "Docente(s)",
                    "Espacio(s)"
                ),
                filas
            )


    def preparar_entrada_motor(self, anio=None):

        from collections import defaultdict, Counter
        import unicodedata

        resultado = dict(
            anio=anio,
            periodo_id=None,
            demandas=[],
            docentes={},
            grupos={},
            franjas={},
            espacios={},
            disponibilidad={},
            errores=[],
            alertas=[],
            registros=0
        )

        errores = resultado["errores"]
        alertas = resultado["alertas"]

        def fallo(mensaje):
            errores.append(mensaje)

        def entero(x):
            if x is None or int(x) != x:
                raise ValueError(
                    "Se esperaba un número entero"
                )
            return int(x)

        def bandera(x):
            s = str(x).strip().upper()

            if s in ("1", "S", "SI", "SÍ", "TRUE"):
                return True

            if s in ("0", "N", "NO", "FALSE"):
                return False

            raise ValueError("Indicador inválido")

        def normal(texto):
            return " ".join(
                "".join(
                    c for c in unicodedata.normalize(
                        "NFKD",
                        str(texto).casefold()
                    )
                    if not unicodedata.combining(c)
                ).split()
            )

        conexion = self.conexion_academica()

        tablas = {
            "CONFIG_DOCENTES_PERIODO",
            "DISPONIBILIDAD_DOCENTE_FRANJA",
            "TIPOS_ESPACIO",
            "ESPACIOS_FISICOS",
            "REGLAS_MATERIA_PERIODO",
            "MODULOS_DOBLES_PERIODO"
        }

        # =========================================
        # 1. LECTURA DE DATOS REALES DESDE ORACLE
        # =========================================

        with self.repo.transaccion(escritura=False):
            with conexion.cursor() as cur:

                cur.execute(
                    "SELECT table_name FROM user_tables"
                )

                faltan = tablas - {
                    r[0] for r in cur.fetchall()
                }

                cur.execute(
                    "SELECT view_name FROM user_views"
                )

                faltan |= {
                    "VW_CARGA_ACADEMICA",
                    "VW_FRANJAS_ACADEMICAS"
                } - {
                    r[0] for r in cur.fetchall()
                }

                if faltan:
                    fallo(
                        "Objetos pendientes en Oracle: "
                        + ", ".join(sorted(faltan))
                    )
                    return resultado

                cur.execute("""
                    SELECT id, anio
                    FROM periodos_academicos
                    WHERE estado = 'ACTIVO'
                """)

                periodos = [
                    r for r in cur.fetchall()
                    if anio is None or r[1] == anio
                ]

                if len(periodos) != 1:
                    fallo(
                        "Debe seleccionarse un único "
                        "periodo académico activo."
                    )
                    return resultado

                periodo, anio = periodos[0]

                resultado.update(
                    periodo_id=periodo,
                    anio=anio
                )

                def leer(sql, **params):
                    cur.execute(sql, params)
                    return cur.fetchall()

                fuente = leer("""
                    SELECT v.id,
                           v.grupo_id,
                           g.nombre,
                           g.jornada_id,
                           j.turno,
                           v.grado,
                           c.modalidad_id,
                           v.seccion,
                           v.jornada,
                           v.materia_id,
                           m.nombre,
                           v.docente_id,
                           d.nombre,
                           v.horas_clase
                    FROM vw_carga_academica v
                    JOIN carga_academica c
                        ON c.id = v.id
                    LEFT JOIN grupos g
                        ON g.id = v.grupo_id
                    LEFT JOIN jornadas_config j
                        ON j.id = g.jornada_id
                    LEFT JOIN materias m
                        ON m.id = v.materia_id
                    LEFT JOIN docentes d
                        ON d.id = v.docente_id
                    WHERE v.anio = :a
                    ORDER BY v.id
                """, a=anio)

                contratos = leer("""
                    SELECT docente_id,
                           horas_pagadas,
                           tipo_docente,
                           permitir_sobrecarga
                    FROM config_docentes_periodo
                    WHERE periodo_id = :p
                """, p=periodo)

                disponibilidad = leer("""
                    SELECT docente_id,
                           jornada_id,
                           dia,
                           numero_franja,
                           disponible,
                           inicio_min,
                           fin_min
                    FROM disponibilidad_docente_franja
                    WHERE periodo_id = :p
                """, p=periodo)

                franjas = leer("""
                    SELECT jornada_id,
                           turno,
                           numero_franja,
                           inicio_min,
                           fin_min
                    FROM vw_franjas_academicas
                    WHERE anio = :a
                """, a=anio)

                reglas = leer("""
                    SELECT materia_id,
                           grado,
                           modalidad_id,
                           tipo_regla,
                           tipo_espacio_id
                    FROM reglas_materia_periodo
                    WHERE periodo_id = :p
                """, p=periodo)

                pares = leer("""
                    SELECT grupo_id,
                           materia_hogar_id,
                           docente_hogar_id,
                           tipo_hogar_id,
                           materia_multiple_id,
                           docente_multiple_id,
                           tipo_multiple_id
                    FROM modulos_dobles_periodo
                    WHERE periodo_id = :p
                """, p=periodo)

                tipos = dict(leer("""
                    SELECT id, clase
                    FROM tipos_espacio
                """))

                espacios = leer("""
                    SELECT id, nombre, tipo_id
                    FROM espacios_fisicos
                    WHERE estado = 'ACTIVO'
                """)

        resultado["registros"] = len(fuente)

        if not fuente:
            fallo(
                "No existe carga académica importada "
                "para este periodo."
            )

        F, G, D, E, A = (
            resultado[k]
            for k in (
                "franjas",
                "grupos",
                "docentes",
                "espacios",
                "disponibilidad"
            )
        )

        # =========================================
        # 2. JORNADAS Y ESPACIOS FÍSICOS
        # =========================================

        for j, turno, n, inicio, fin in franjas:

            k = (j, n)

            if k in F or not 0 <= inicio < fin <= 1440:
                fallo(
                    f"Franja inválida o duplicada: {k}"
                )

            F[k] = (inicio, fin, turno)

        for j in {j for j, _ in F}:

            secuencia = sorted(
                (n, F[j, n])
                for jj, n in F
                if jj == j
            )

            if [
                n for n, _ in secuencia
            ] != list(range(1, 9)):

                fallo(
                    f"Jornada {j}: se requieren "
                    "ocho franjas numeradas."
                )

            if (
                len({
                    f[2] for _, f in secuencia
                }) != 1
                or any(
                    x[1][1] > y[1][0]
                    for x, y in zip(
                        secuencia,
                        secuencia[1:]
                    )
                )
            ):
                fallo(
                    f"Jornada {j}: franjas superpuestas "
                    "o turnos inconsistentes."
                )

        for i, n, t in espacios:

            if t not in tipos:
                fallo(
                    f"Espacio {i}: categoría inexistente."
                )

            E[i] = dict(
                nombre=n,
                tipo_id=t,
                clase=tipos.get(t)
            )

        C = {
            d: (h, t, s)
            for d, h, t, s in contratos
        }

        R = {
            (m, g, mo): (r, t)
            for m, g, mo, r, t in reglas
        }

        P = {
            g: tuple(p)
            for g, *p in pares
        }

        if (
            len(C) != len(contratos)
            or len(R) != len(reglas)
            or len(P) != len(pares)
        ):
            fallo(
                "Hay claves duplicadas en contratos, "
                "reglas o módulos dobles."
            )

        # =========================================
        # 3. NORMALIZACIÓN DE CARGA ACADÉMICA
        # =========================================

        clases = defaultdict(Counter)
        nombres = {}
        perfiles = {}
        vistos = set()
        necesidad_docente = Counter()

        for fila in fuente:

            (
                rid, g, gn, j, turno, grado,
                mo, seccion, jornada, m,
                mn, d, dn, h
            ) = fila

            if rid in vistos:
                fallo(
                    f"Registro de carga duplicado: {rid}"
                )
                continue

            vistos.add(rid)

            if (
                None in (
                    g, gn, j, turno, grado,
                    mo, seccion, m, mn, d, dn
                )
                or turno != jornada
            ):
                fallo(
                    f"Carga {rid}: enlaces a catálogos "
                    "incompletos o jornada distinta."
                )
                continue

            try:

                h = entero(h)

                if h <= 0:
                    raise ValueError()

            except (ValueError, TypeError, OverflowError):
                fallo(
                    f"Carga {rid}: horas no válidas."
                )
                continue

            perfil = (grado, mo, seccion, j)

            grupo = dict(
                nombre=gn,
                jornada_id=j,
                turno=turno,
                grado=grado,
                modalidad_id=mo,
                seccion=seccion
            )

            if g in G and G[g] != grupo:
                fallo(
                    f"Grupo {g}: perfiles incompatibles."
                )

            if (
                perfil in perfiles
                and perfiles[perfil] != g
            ):
                fallo(
                    f"Sección {seccion}: más de un grupo "
                    "para el mismo perfil."
                )

            G[g] = grupo
            perfiles[perfil] = g
            nombres[d] = dn

            necesidad_docente[d, j] += h
            clases[g, m][d] += h

            regla = R.get((m, grado, mo))
            obligatoria = None
            n = normal(mn)

            if (
                n == "ciencias naturales"
                or (
                    n == "tecnologia"
                    and grado in (7, 8, 9)
                )
            ):
                obligatoria = "LABORATORIO"

            if (
                grado == 7
                and n.startswith(
                    ("modulos basic", "modulo basic")
                )
            ):
                obligatoria = "MODULO_DOBLE"

            if obligatoria and (
                not regla or regla[0] != obligatoria
            ):
                fallo(
                    f"Grupo {g}, materia {mn}: "
                    f"requiere regla {obligatoria}."
                )

        # =========================================
        # 4. CONTRATACIÓN DOCENTE
        # =========================================

        for d, n in nombres.items():

            try:

                h, t, s = C[d]

                h = entero(h)
                t = str(t).upper()

                if (
                    h < 0
                    or t not in ("REGULAR", "EXCLUSIVO")
                ):
                    raise ValueError()

                D[d] = dict(
                    nombre=n,
                    horas_pagadas=h,
                    tipo=t,
                    permitir_sobrecarga=bandera(s)
                )

            except (
                KeyError,
                ValueError,
                TypeError,
                OverflowError
            ):
                fallo(
                    f"{n} (ID {d}): "
                    "contrato ausente o inválido."
                )

        # =========================================
        # 5. DISPONIBILIDAD Y SOBRECARGA
        # =========================================

        for d, j, dia, n, b, ini, fin in disponibilidad:

            if d not in nombres:
                continue

            if (
                dia not in DIAS
                or (j, n) not in F
                or F[j, n][:2] != (ini, fin)
            ):
                fallo(
                    f"Docente {d}: disponibilidad "
                    f"desactualizada en jornada {j}, "
                    f"día {dia}, franja {n}."
                )
                continue

            k = (d, j, dia, n)

            if k in A:
                fallo(
                    f"Disponibilidad duplicada: {k}"
                )

            try:
                A[k] = bandera(b)

            except ValueError:
                fallo(
                    f"Disponibilidad inválida: {k}"
                )

        for d, j in necesidad_docente:

            esperadas = [
                (d, j, dia, n)
                for jj, n in F
                if jj == j
                for dia in DIAS
            ]

            if (
                not esperadas
                or any(k not in A for k in esperadas)
            ):
                fallo(
                    f"Docente {d}, jornada {j}: "
                    "disponibilidad incompleta."
                )

            cupo = sum(
                A.get(k, False)
                for k in esperadas
            )

            if necesidad_docente[d, j] > cupo:

                fallo(
                    f"Docente {d}, jornada {j}: "
                    f"requiere {necesidad_docente[d, j]} "
                    f"horas y dispone de {cupo}."
                )

        totales = Counter()

        for (d, j), h in necesidad_docente.items():
            totales[d] += h

        for d, total in totales.items():

            if d in D:

                c = D[d]

                if total > c["horas_pagadas"]:

                    msj = (
                        f"{c['nombre']}: "
                        f"{total} horas requeridas / "
                        f"{c['horas_pagadas']} pagadas."
                    )

                    if c["permitir_sobrecarga"]:

                        alertas.append(
                            "Sobrecarga autorizada: " + msj
                        )

                    else:

                        fallo(
                            "Sobrecarga no autorizada: " + msj
                        )

        # =========================================
        # 6. PATRONES PEDAGÓGICOS
        # =========================================

        def aulas(tipo=None):

            return tuple(
                i for i, e in E.items()
                if (
                    e["tipo_id"] == tipo
                    if tipo is not None
                    else e["clase"] == "AULA"
                )
            )

        def bloques(
            g,
            materias,
            docentes,
            regla,
            patrones
        ):

            for duracion, candidatos in patrones:

                if any(not c for c in candidatos):

                    fallo(
                        f"Grupo {g}, materia(s) "
                        f"{materias}: faltan espacios activos."
                    )

            resultado["demandas"].append(
                dict(
                    grupo_id=g,
                    jornada_id=G[g]["jornada_id"],
                    materia_ids=tuple(materias),
                    docente_ids=tuple(docentes),
                    regla=regla,
                    bloques=[
                        dict(
                            duracion=h,
                            espacios=tuple(c)
                        )
                        for h, c in patrones
                    ]
                )
            )

        dobles = defaultdict(dict)

        for (g, m), ds in clases.items():

            info = G[g]

            regla, t = R.get(
                (
                    m,
                    info["grado"],
                    info["modalidad_id"]
                ),
                (None, None)
            )

            if regla == "MODULO_DOBLE":

                for d, h in ds.items():
                    dobles[g][m, d] = h

                continue

            if len(ds) != 1:

                fallo(
                    f"Grupo {g}, materia {m}: "
                    "carga simple con varios docentes."
                )

                continue

            d, h = next(iter(ds.items()))

            if (
                regla == "REGULAR"
                and 1 <= h <= 5
                and (t is None or t in tipos)
            ):

                patron = [
                    (1, (aulas(t),))
                ] * h

            elif (
                regla == "LABORATORIO"
                and 2 <= h <= 6
                and tipos.get(t) in (
                    "TALLER",
                    "LABORATORIO"
                )
            ):

                patron = [
                    (2, (aulas(t),))
                ] + [
                    (1, (aulas(),))
                ] * (h - 2)

            elif (
                regla == "TALLER"
                and h > 0
                and h % 4 == 0
                and tipos.get(t) == "TALLER"
            ):

                patron = [
                    (4, (aulas(t),))
                ] * (h // 4)

            else:

                fallo(
                    f"Grupo {g}, materia {m}: "
                    "regla, espacio o carga incompatible "
                    f"({regla}, {h} h)."
                )

                continue

            bloques(
                g,
                (m,),
                (d,),
                regla,
                patron
            )

        # =========================================
        # 7. MÓDULOS DOBLES DE SÉPTIMO GRADO
        # =========================================

        for g in {
            i for i, v in G.items()
            if v["grado"] == 7
        } | dobles.keys():

            componentes = dobles.get(g, {})
            p = P.get(g)

            if not p or len(p) != 6:

                fallo(
                    f"Grupo {g}: módulo doble "
                    "sin emparejamiento."
                )

                continue

            mh, dh, th, mm, dm, tm = p

            if (
                G[g]["grado"] != 7
                or dh == dm
                or th == tm
                or componentes != {
                    (mh, dh): 12,
                    (mm, dm): 12
                }
                or tipos.get(th) != "TALLER"
                or tipos.get(tm) != "TALLER"
            ):

                fallo(
                    f"Grupo {g}: módulo doble "
                    "incompatible con la carga real."
                )

                continue

            bloques(
                g,
                (mh, mm),
                (dh, dm),
                "MODULO_DOBLE",
                [
                    (4, (aulas(th), aulas(tm)))
                ] * 3
            )

        for g in P.keys() - dobles.keys():

            fallo(
                f"Grupo {g}: emparejamiento guardado "
                "sin carga doble vigente."
            )

        # =========================================
        # 8. VALIDACIÓN DE CARGAS SEMANALES
        # =========================================

        horas_grupo = Counter()
        horas_docente_modelo = Counter()

        for demanda in resultado["demandas"]:

            h = sum(
                b["duracion"]
                for b in demanda["bloques"]
            )

            g = demanda["grupo_id"]

            horas_grupo[g] += h

            for d in demanda["docente_ids"]:
                horas_docente_modelo[d] += h

        for g, info in G.items():

            j = info["jornada_id"]

            cupo = min(
                40,
                len(DIAS) * sum(
                    jj == j for jj, _ in F
                )
            )

            if not 0 < horas_grupo[g] <= cupo:

                fallo(
                    f"Grupo {g}: {horas_grupo[g]} "
                    f"horas estudiantiles / cupo {cupo}."
                )

        if horas_docente_modelo != totales:

            fallo(
                "Las horas docentes modeladas no "
                "coinciden con la carga importada."
            )

        resultado["horas_grupo"] = dict(horas_grupo)
        resultado["horas_docente"] = dict(totales)

        return resultado


    def diagnostico_motor_visual(self):

        if hasattr(self, "area"):

            self.encabezado_visual(
                "Preparación del motor de horarios",
                "Validación de datos académicos reales "
                "antes de generar"
            )

        valor = input(
            "Año académico "
            "(Enter = único periodo activo): "
        ).strip()

        if valor and (
            not valor.isdigit()
            or not 2000 <= int(valor) <= 2100
        ):

            print("Año académico inválido.")
            return

        r = self.preparar_entrada_motor(
            int(valor) if valor else None
        )

        print(f"Periodo: {r['anio'] or 'Sin seleccionar'}")
        print(f"Registros importados: {r['registros']}")
        print(f"Grupos vinculados: {len(r['grupos'])}")
        print(
            "Docentes con configuración válida: "
            f"{len(r['docentes'])}"
        )
        print(
            f"Espacios físicos activos: "
            f"{len(r['espacios'])}"
        )
        print(
            f"Patrones de asignación: "
            f"{len(r['demandas'])}"
        )
        print(
            "Horas estudiantiles modeladas: "
            f"{sum(r.get('horas_grupo', {}).values())}"
        )
        print(
            "Horas docentes importadas vinculadas: "
            f"{sum(r.get('horas_docente', {}).values())}"
        )
        print(
            f"Errores bloqueantes: {len(r['errores'])}"
        )
        print(
            f"Advertencias: {len(r['alertas'])}"
        )

        filas = [
            ("ERROR", e)
            for e in r["errores"]
        ]

        filas += [
            ("ALERTA", a)
            for a in r["alertas"]
        ]

        if filas:
            tabla(
                ("Tipo", "Diagnóstico"),
                filas
            )

        print(
            "ENTRADA BLOQUEADA"
            if r["errores"]
            else
            "ENTRADA PREPARADA: todavía falta "
            "resolver la factibilidad con CP-SAT."
        )


    def ver_horario(self):
        anio = self.anio_activo_institucional()
        publicados = [(i, v) for i, a, v in self.listar_publicaciones_rbac() if int(a) == anio]
        if not publicados:
            print(f"Periodo {anio}: todavía no existe un horario oficial publicado.")
            print("La carga académica importada no es un horario calendarizado.")
            return
        if len(publicados) != 1:
            raise RuntimeError("Existe más de una publicación vigente. Revise Oracle.")
        i, _ = publicados[0]
        datos = self.consultar_publicacion_rbac(i)
        if int(datos["anio"]) != anio:
            raise RuntimeError("El periodo de la publicación no coincide.")
        print(f"Periodo {anio} | Versión {datos['version']} | PUBLICADO")
        def hora(m):
            return f"{int(m)//60:02d}:{int(m)%60:02d}"
        tabla(("Día", "Horario", "Jornada", "Grupo", "Materia", "Docente", "Espacio"), [
            (DIAS[f["dia"]], f"{hora(f['inicio'])}–{hora(f['fin'])}", f["turno"],
             f["grupo"], f["materia"], f["docente"], f["espacio"])
            for f in datos["filas"]
        ])


    def ver_carga(self):
        self.listar_docentes()


    # ========================================================
    # 2. PROGRAMACIÓN DE CLASES
    # ========================================================

    def menu_clases(self):

        self.menu(
            "PROGRAMACIÓN DE CLASES   /   BORRADOR",

            [
                (
                    "Agregar una clase",
                    self.agregar_clase
                ),
                (
                    "Ver y validar sin guardar",
                    self.revisar
                ),
                (
                    "Corregir una fila",
                    lambda: self.editar_fila(True)
                ),
                (
                    "Quitar una fila del borrador",
                    lambda: self.editar_fila(False)
                ),
                (
                    "Guardar en la base de datos",
                    self.guardar
                ),
                (
                    "Vaciar el borrador",
                    self.vaciar
                )
            ]
        )


    def pedir_clase(self):

        h = leer_horario(self.repo)

        grupo = elegir(
            "Grupo",
            opciones_grupos(h)
        )

        jornada = h.grupos[grupo].jornada_id

        bloques = sorted(
            (
                b for b in h.bloques
                if b.jornada_id == jornada
            ),
            key=lambda b: (
                b.inicio_min,
                b.fin_min
            )
        )

        if not bloques:
            raise ValueError(
                "Agregue un bloque a la jornada "
                "en el menú 4."
            )

        materia = elegir(
            "Materia",
            h.materias
        )

        docentes = {
            i: d.nombre
            for i, d in h.docentes.items()
            if materia in d.especialidades
        }

        if not docentes:
            raise ValueError(
                "Asigne esta especialidad a un docente "
                "en el menú 3."
            )

        docente = elegir(
            "Docente con esa especialidad",
            docentes
        )

        dia = elegir(
            "Día de la semana",
            DIAS
        )

        print(
            etiqueta_jornada(
                h.jornadas[jornada]
            )
        )

        numero = elegir(
            "Bloque de clase",
            dict(enumerate(bloques, 1))
        )

        clase = Asignacion(
            docente,
            materia,
            grupo,
            dia,
            bloques[numero - 1]
        )

        print(
            "\n" + " · ".join(
                detalle(h, clase)
            )
        )

        return clase


    def agregar_clase(self):

        self.borrador.append(
            self.pedir_clase()
        )

        print(
            "Clase agregada al borrador. "
            "Use la opción 5 para guardarla."
        )


    def mostrar_borrador(self):

        if not self.borrador:
            raise ValueError(
                "El borrador está vacío. "
                "Agregue una clase o importe un JSON."
            )

        h = leer_horario(self.repo)

        filas = []

        for n, a in enumerate(self.borrador, 1):

            try:

                filas.append(
                    (n, *detalle(h, a))
                )

            except KeyError:

                filas.append(
                    (
                        n,
                        f"Día {a.dia}",
                        str(a.bloque),
                        f"ID {a.grupo_id}",
                        f"ID {a.materia_id}",
                        f"ID {a.docente_id}"
                    )
                )

        tabla(
            (
                "Fila",
                "Día",
                "Horario",
                "Grupo",
                "Materia",
                "Docente"
            ),
            filas
        )


    def revisar(self):

        self.mostrar_borrador()

        resultado = self.servicio.validar_lote(
            self.borrador
        )

        if resultado.aceptado:

            print(
                "Validación correcta · "
                f"{resultado.cantidad} clases "
                "pendientes de guardar."
            )

        else:

            for error in resultado.errores:
                print(f"  • {error}")

            print(
                "Corrija las filas indicadas. "
                "El borrador se conserva."
            )

        return resultado.aceptado


    def editar_fila(self, corregir):

        self.mostrar_borrador()

        indice = elegir(
            "Fila",
            {
                i: f"Fila {i}"
                for i in range(
                    1,
                    len(self.borrador) + 1
                )
            }
        ) - 1

        if corregir:

            nueva = self.pedir_clase()

            if confirmar(
                "¿Reemplazar esta fila del borrador?"
            ):

                self.borrador[indice] = nueva

                print(
                    "Fila actualizada en el borrador."
                )

        elif confirmar(
            "¿Quitar esta fila del borrador?"
        ):

            self.borrador.pop(indice)

            print("Fila retirada del borrador.")


    def vaciar(self):

        if self.borrador and confirmar(
            "¿Descartar todas las clases del borrador?"
        ):

            self.borrador.clear()

        print(
            f"Clases pendientes · {len(self.borrador)}"
        )


    def guardar(self):

        if not self.revisar():
            return

        if not confirmar(
            "¿Guardar todas estas clases y su auditoría?"
        ):

            print(
                "El borrador se conserva sin guardar."
            )

            return

        with self.transaccion_academica_auditada("LOTE_LEGADO") as evento:
            evento["resultado"] = "INICIADO"

        resultado = self.servicio.guardar_lote(
            self.borrador
        )

        try:

            self.auditoria_independiente(
                "ACADEMICA",
                "RESULTADO_LOTE_LEGADO",
                "OK" if resultado.aceptado else "RECHAZADO",
                actor=evento["actor"],
                objetivo=resultado.auditoria_id
            )

        except Exception:

            print(
                "Aviso: no se registró el evento complementario. "
                "Consulte el historial del lote."
            )

        if resultado.aceptado:

            self.borrador.clear()

            print(
                f"Lote {resultado.auditoria_id} guardado · "
                f"{resultado.cantidad} clases."
            )

        else:

            print(
                f"Lote {resultado.auditoria_id} rechazado. "
                "Se conservó el borrador."
            )

            print(
                *resultado.errores,
                sep="\n"
            )


    # ========================================================
    # REGISTRO GENERAL DE CATÁLOGOS
    # ========================================================

    def registrar(
        self,
        resumen,
        operacion,
        *args
    ):

        print(resumen)

        if not confirmar(
            "¿Guardar en la base de datos?"
        ):
            return

        with self.transaccion_academica_auditada("CATALOGO") as evento:

            clave = operacion(*args)

            if type(clave) is int:
                evento["objetivo"] = clave

        print(
            "Registro guardado."
            if clave is None
            else f"Registro guardado con ID {clave}."
        )


    # ========================================================
    # 3. DOCENTES Y MATERIAS
    # ========================================================

    def menu_docentes(self):

        self.menu(
            "DOCENTES Y MATERIAS",

            [
                ("Reglas de asignaturas y bloques", self.reglas_asignaturas_visual),
                ("Disponibilidad semanal docente", self.disponibilidad_docente_visual),
                ("Contratación y exclusividad docente", self.configuracion_docente_visual),
                (
                    "Consultar docentes y carga académica",
                    self.listar_docentes
                ),
                (
                    "Consultar asignaturas importadas",
                    self.listar_materias
                ),
                (
                    "Registrar una materia",
                    self.crear_materia
                ),
                (
                    "Registrar un docente",
                    self.crear_docente
                ),
                (
                    "Agregar especialidad a un docente",
                    self.agregar_especialidad
                )
            ]
        )


    def reglas_asignaturas_visual(self):

        from tkinter import StringVar
        import unicodedata

        if not hasattr(self, "area"):

            print("Esta operación requiere la interfaz gráfica.")

            return

        ctk = self.ctk

        anio = self.anio_activo_institucional()

        self.encabezado_visual(
            "Reglas de asignaturas",
            f"Periodo académico {anio}"
        )

        conexion = self.conexion_academica()

        reglas_validas = {

            "REGULAR":
                "Máximo una hora clase por día.",

            "LABORATORIO":
                "Un bloque de dos horas y las restantes en días distintos.",

            "TALLER":
                "Bloques de cuatro horas consecutivas el mismo día.",

            "MODULO_DOBLE":
                "Séptimo: tres bloques de cuatro horas con dos docentes y dos talleres."
        }


        # ========================================================
        # LECTURA DE CATALOGOS Y CARGA REAL
        # ========================================================

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT COUNT(*)
                    FROM user_tables
                    WHERE table_name IN (
                        'REGLAS_MATERIA_PERIODO',
                        'TIPOS_ESPACIO'
                    )
                """)

                if cur.fetchone()[0] != 2:

                    print(
                        "Reglas de asignaturas pendientes "
                        "de habilitar en Oracle."
                    )

                    return

                cur.execute(
                    """
                    SELECT id
                    FROM periodos_academicos
                    WHERE anio = :anio
                    AND estado = 'ACTIVO'
                    """,
                    anio=anio
                )

                p = cur.fetchone()

                if p is None:

                    print("No hay periodo activo.")

                    return

                periodo = p[0]

                cur.execute(
                    """
                    SELECT
                        m.id,
                        m.nombre,
                        v.grado,
                        c.modalidad_id,
                        v.modalidad,
                        COUNT(DISTINCT v.grupo_id),
                        SUM(v.horas_clase)
                    FROM vw_carga_academica v
                    JOIN materias m
                        ON m.id = v.materia_id
                    JOIN carga_academica c
                        ON c.id = v.id
                    WHERE v.anio = :anio
                    GROUP BY
                        m.id,
                        m.nombre,
                        v.grado,
                        c.modalidad_id,
                        v.modalidad
                    ORDER BY m.nombre, v.grado, v.modalidad
                    """,
                    anio=anio
                )

                perfiles = cur.fetchall()

                cur.execute(
                    """
                    SELECT
                        materia_id,
                        grado,
                        modalidad_id,
                        tipo_regla,
                        tipo_espacio_id
                    FROM reglas_materia_periodo
                    WHERE periodo_id = :periodo
                    """,
                    periodo=periodo
                )

                guardadas = {
                    (m, g, mo): (r, t)
                    for m, g, mo, r, t in cur.fetchall()
                }

                cur.execute("""
                    SELECT id, nombre, clase
                    FROM tipos_espacio
                    ORDER BY nombre
                """)

                tipos = cur.fetchall()

                cur.execute(
                    """
                    SELECT
                        v.materia_id,
                        v.grado,
                        c.modalidad_id,
                        v.grupo_id,
                        COUNT(*),
                        COUNT(v.docente_id),
                        COUNT(DISTINCT v.docente_id),
                        SUM(v.horas_clase)
                    FROM vw_carga_academica v
                    JOIN carga_academica c
                        ON c.id = v.id
                    WHERE v.anio = :anio
                    AND v.materia_id IS NOT NULL
                    AND v.grupo_id IS NOT NULL
                    GROUP BY
                        v.materia_id,
                        v.grado,
                        c.modalidad_id,
                        v.grupo_id
                    """,
                    anio=anio
                )

                demandas = cur.fetchall()

                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM vw_carga_academica
                    WHERE anio = :anio
                    AND (
                        materia_id IS NULL
                        OR grupo_id IS NULL
                        OR docente_id IS NULL
                    )
                    """,
                    anio=anio
                )

                pendientes = cur.fetchone()[0]

        print(
            f"Registros pendientes de vincular: {pendientes}."
        )

        print(
            "Las horas mostradas corresponden a carga docente."
        )

        if not perfiles:

            print(
                "No hay asignaturas vinculadas al catálogo real."
            )

            return


        # ========================================================
        # TABLA DINAMICA DE REGLAS
        # ========================================================

        cat = {
            i: (n, c)
            for i, n, c in tipos
        }

        opciones = {
            f"{n} · {g}° · {modalidad} · ID {m}":
                (m, n, g, mo, modalidad, sec, h)
            for m, n, g, mo, modalidad, sec, h in perfiles
        }

        self.tabla_visual(
            (
                "Asignatura",
                "Grado",
                "Modalidad",
                "Secciones vinculadas",
                "Horas docentes",
                "Regla",
                "Tipo de espacio"
            ),
            [
                (
                    n,
                    g,
                    modalidad,
                    sec,
                    int(h),
                    guardadas.get(
                        (m, g, mo),
                        ("Sin configurar", None)
                    )[0],
                    cat.get(
                        guardadas.get(
                            (m, g, mo),
                            (None, None)
                        )[1],
                        ("—", None)
                    )[0]
                )
                for m, n, g, mo, modalidad, sec, h in perfiles
            ]
        )


        # ========================================================
        # FORMULARIO DE CLASIFICACION
        # ========================================================

        form = ctk.CTkFrame(
            self.area,
            fg_color=self.colores["blanco"],
            corner_radius=12
        )

        form.pack(
            fill="x",
            padx=25,
            pady=15
        )

        def rotulo(texto):

            ctk.CTkLabel(
                form,
                text=texto,
                text_color=self.colores["texto"]
            ).pack(
                anchor="w",
                padx=20,
                pady=(10, 3)
            )

        elegido = StringVar(
            value=next(iter(opciones))
        )

        regla = StringVar(
            value="Seleccione regla"
        )

        espacio = StringVar(
            value="Sin tipo asignado"
        )

        espacios = {
            "Sin tipo asignado": None
        }

        espacios.update({
            f"{n} · {c} · ID {i}": i
            for i, n, c in tipos
        })

        rotulo("Asignatura, grado y modalidad")

        selector = ctk.CTkOptionMenu(
            form,
            variable=elegido,
            values=list(opciones),
            fg_color=self.colores["verde"]
        )

        selector.pack(fill="x", padx=20)

        rotulo("Regla de distribución semanal")

        selector_regla = ctk.CTkOptionMenu(
            form,
            variable=regla,
            values=["Seleccione regla", *reglas_validas],
            fg_color=self.colores["verde"]
        )

        selector_regla.pack(fill="x", padx=20)

        rotulo(
            "Categoría de espacio requerido para el bloque especial"
        )

        ctk.CTkOptionMenu(
            form,
            variable=espacio,
            values=list(espacios),
            fg_color=self.colores["verde"]
        ).pack(fill="x", padx=20)

        informe = ctk.CTkLabel(
            form,
            text="",
            wraplength=750,
            justify="left"
        )

        informe.pack(
            fill="x",
            padx=20,
            pady=12
        )

        actual = {
            "opcion": None,
            "base": None
        }


        # ========================================================
        # VALIDACIONES PEDAGOGICAS
        # ========================================================

        def clave():

            m, _, g, mo, _, _, _ = opciones[elegido.get()]

            return (m, g, mo)


        def patron(h, r):

            if r == "REGULAR":

                return 1 <= h <= 5

            if r == "LABORATORIO":

                return 2 <= h <= 6

            if r == "TALLER":

                return h > 0 and h % 4 == 0

            if r == "MODULO_DOBLE":

                return h == 12

            return True


        def obligatoria(n, g):

            n = "".join(
                c for c in unicodedata.normalize(
                    "NFKD",
                    n.casefold()
                )
                if not unicodedata.combining(c)
            )

            n = " ".join(n.split())

            if (
                n == "ciencias naturales"
                or (
                    n == "tecnologia"
                    and int(g) in (7, 8, 9)
                )
            ):

                return "LABORATORIO"

            if (
                int(g) == 7
                and n.startswith(
                    ("modulos basic", "modulo basic")
                )
            ):

                return "MODULO_DOBLE"

            return None


        # ========================================================
        # DIAGNOSTICO DE INCONSISTENCIAS
        # ========================================================

        def actualizar(_=None):

            r = regla.get()

            m, n, g, mo, modalidad, sec, h = opciones[
                elegido.get()
            ]

            filas = [
                x for x in demandas
                if x[:3] == (m, g, mo)
            ]

            simples = [
                x[-1]
                for x in filas
                if x[4] == x[5]
                and x[6] == 1
            ]

            alertas = sum(
                not patron(v, r)
                for v in simples
            )

            forzada = obligatoria(n, g)

            mensaje = reglas_validas.get(
                r,
                "Seleccione la regla pedagógica correspondiente."
            )

            if forzada:

                mensaje += (
                    f"\\nRegla institucional reconocida: {forzada}."
                )

            mensaje += (
                f"\\nCombinaciones vinculadas con un docente: "
                f"{len(simples)}; incompatibles: {alertas}."
            )

            mensaje += (
                f"\\nCombinaciones con varios docentes "
                f"o enlaces incompletos: {len(filas) - len(simples)}."
            )

            if r == "MODULO_DOBLE":

                mensaje += (
                    "\\nEl emparejamiento doble se configurará por sección; "
                    "no se suman horas docentes como horas del alumno."
                )

            informe.configure(text=mensaje)


        def cargar(_=None):

            if (
                actual["opcion"] is not None
                and (
                    regla.get(),
                    espacio.get()
                ) != actual["base"]
            ):

                if not self.messagebox.askyesno(
                    "Cambios sin guardar",
                    "¿Descartar cambios de esta regla?",
                    parent=self.ventana
                ):

                    elegido.set(actual["opcion"])

                    return

            r, t = guardadas.get(
                clave(),
                ("Seleccione regla", None)
            )

            regla.set(r)

            espacio.set(
                next(
                    (
                        k for k, v in espacios.items()
                        if v == t
                    ),
                    "Sin tipo asignado"
                )
            )

            actual.update(
                opcion=elegido.get(),
                base=(regla.get(), espacio.get())
            )

            actualizar()


        def error(texto):

            self.messagebox.showwarning(
                "Revisar regla",
                texto,
                parent=self.ventana
            )


        # ========================================================
        # GUARDADO DE REGLAS EN ORACLE
        # ========================================================

        def guardar():

            m, n, g, mo, _, _, _ = opciones[
                elegido.get()
            ]

            r = regla.get()

            t = espacios[espacio.get()]

            if r not in reglas_validas:

                error("Seleccione una regla.")

                return

            forzada = obligatoria(n, g)

            if forzada and r != forzada:

                error(
                    f"La regla institucional de esta asignatura es {forzada}."
                )

                return

            if r == "MODULO_DOBLE" and (
                int(g) != 7 or t is not None
            ):

                error(
                    "El módulo doble corresponde a séptimo "
                    "y sus dos talleres se vinculan por separado."
                )

                return

            if r == "TALLER" and (
                t is None or cat[t][1] != "TALLER"
            ):

                error("Seleccione una categoría de taller.")

                return

            if r == "LABORATORIO" and (
                t is None
                or cat[t][1] not in ("LABORATORIO", "TALLER")
            ):

                error(
                    "Seleccione una categoría de laboratorio "
                    "o taller para la práctica."
                )

                return

            params = dict(
                periodo=periodo,
                materia=m,
                grado=g,
                modalidad=mo,
                regla=r,
                espacio=t
            )

            try:

                with self.transaccion_academica_auditada("REGLA_ASIGNATURA", objetivo=m, periodo=periodo) as evento:

                    with conexion.cursor() as cur:

                        cur.execute(
                            """
                            SELECT id
                            FROM periodos_academicos
                            WHERE id = :p
                            AND estado = 'ACTIVO'
                            FOR UPDATE
                            """,
                            p=periodo
                        )

                        if cur.fetchone() is None:

                            raise RuntimeError("Periodo cerrado")

                        cur.execute(
                            """
                            SELECT COUNT(*)
                            FROM vw_carga_academica v
                            JOIN carga_academica c
                                ON c.id = v.id
                            WHERE v.anio = :anio
                            AND v.materia_id = :materia
                            AND v.grado = :grado
                            AND c.modalidad_id = :modalidad
                            """,
                            anio=anio,
                            materia=m,
                            grado=g,
                            modalidad=mo
                        )

                        if cur.fetchone()[0] == 0:

                            raise RuntimeError("Perfil no vigente")

                        cur.execute(
                            """
                            SELECT tipo_regla, tipo_espacio_id
                            FROM reglas_materia_periodo
                            WHERE periodo_id = :periodo
                            AND materia_id = :materia
                            AND grado = :grado
                            AND modalidad_id = :modalidad
                            FOR UPDATE
                            """,
                            periodo=periodo,
                            materia=m,
                            grado=g,
                            modalidad=mo
                        )

                        previo = cur.fetchone()

                        if previo != guardadas.get((m, g, mo)):

                            raise RuntimeError("Regla modificada")

                        if previo is None:

                            cur.execute(
                                """
                                INSERT INTO reglas_materia_periodo (
                                    periodo_id,
                                    materia_id,
                                    grado,
                                    modalidad_id,
                                    tipo_regla,
                                    tipo_espacio_id
                                )
                                VALUES (
                                    :periodo,
                                    :materia,
                                    :grado,
                                    :modalidad,
                                    :regla,
                                    :espacio
                                )
                                """,
                                params
                            )

                        else:

                            cur.execute(
                                """
                                UPDATE reglas_materia_periodo
                                SET
                                    tipo_regla = :regla,
                                    tipo_espacio_id = :espacio
                                WHERE periodo_id = :periodo
                                AND materia_id = :materia
                                AND grado = :grado
                                AND modalidad_id = :modalidad
                                """,
                                params
                            )

                        if cur.rowcount != 1:

                            raise RuntimeError("No guardado")

            except Exception:

                error(
                    "No se pudo guardar. Verifique el periodo "
                    "y recargue el catálogo."
                )

                return

            self.messagebox.showinfo(
                "Guardado",
                "Regla registrada. Las alertas de carga deberán "
                "resolverse antes de generar horarios.",
                parent=self.ventana
            )

            self.ejecutar_visual(
                "Reglas de asignaturas",
                self.reglas_asignaturas_visual
            )


        selector.configure(command=cargar)

        selector_regla.configure(command=actualizar)

        cargar()

        ctk.CTkButton(
            form,
            text="Guardar regla",
            command=guardar,
            fg_color=self.colores["verde"],
            height=42
        ).pack(
            anchor="w",
            padx=20,
            pady=15
        )


    def disponibilidad_docente_visual(self):

        from tkinter import StringVar, BooleanVar

        if not hasattr(self, "area"):

            print("Esta operación requiere la interfaz gráfica.")

            return

        ctk = self.ctk

        anio = self.anio_activo_institucional()

        self.encabezado_visual(
            "Disponibilidad docente",
            f"Periodo académico {anio}"
        )

        conexion = self.conexion_academica()


        def leer_franjas(cur):

            cur.execute(
                """
                SELECT
                    jornada_id,
                    turno,
                    numero_franja,
                    inicio_min,
                    fin_min
                FROM vw_franjas_academicas
                WHERE anio = :anio
                ORDER BY inicio_min, turno, numero_franja
                """,
                anio=anio
            )

            return [
                (int(j), t, int(n), int(i), int(f))
                for j, t, n, i, f in cur.fetchall()
            ]


        # ========================================================
        # CONSULTAR CATALOGOS REALES
        # ========================================================

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM user_tables
                    WHERE table_name IN (
                        'CONFIG_DOCENTES_PERIODO',
                        'DISPONIBILIDAD_DOCENTE_FRANJA'
                    )
                    """
                )

                if cur.fetchone()[0] != 2:

                    print(
                        "Disponibilidad pendiente de habilitar en Oracle. "
                        "No se guardaron datos."
                    )

                    return

                cur.execute(
                    """
                    SELECT id
                    FROM periodos_academicos
                    WHERE anio = :anio
                    AND estado = 'ACTIVO'
                    """,
                    anio=anio
                )

                p = cur.fetchone()

                if p is None:

                    print("No hay periodo activo.")

                    return

                periodo = p[0]

                franjas = leer_franjas(cur)

                cur.execute(
                    """
                    SELECT d.id, d.nombre
                    FROM config_docentes_periodo c
                    JOIN docentes d
                        ON d.id = c.docente_id
                    WHERE c.periodo_id = :periodo
                    AND EXISTS (
                        SELECT 1
                        FROM vw_carga_academica v
                        WHERE v.anio = :anio
                        AND v.docente_id = d.id
                    )
                    ORDER BY d.nombre, d.id
                    """,
                    periodo=periodo,
                    anio=anio
                )

                docentes = {
                    f"{n} · ID {i}": i
                    for i, n in cur.fetchall()
                }

        if not docentes or not franjas:

            print(
                "Se requieren docentes vinculados con contratación "
                "y franjas configuradas."
            )

            return


        def leer_disponibilidad(cur, docente):

            cur.execute(
                """
                SELECT
                    jornada_id,
                    dia,
                    numero_franja,
                    disponible,
                    inicio_min,
                    fin_min
                FROM disponibilidad_docente_franja
                WHERE periodo_id = :periodo
                AND docente_id = :docente
                """,
                periodo=periodo,
                docente=docente
            )

            return {
                (int(j), int(d), int(n)): (v, int(i), int(f))
                for j, d, n, v, i, f in cur.fetchall()
            }


        def hora(m):

            return f"{m // 60:02d}:{m % 60:02d}"


        # ========================================================
        # INTERFAZ GRAFICA
        # ========================================================

        panel = ctk.CTkFrame(
            self.area,
            fg_color=self.colores["blanco"],
            corner_radius=12
        )

        panel.pack(
            fill="x",
            padx=25,
            pady=10
        )

        elegido = StringVar(
            value=next(iter(docentes))
        )

        ctk.CTkLabel(
            panel,
            text="Docente",
            font=("Arial", 15, "bold")
        ).pack(
            anchor="w",
            padx=20,
            pady=8
        )

        selector = ctk.CTkOptionMenu(
            panel,
            values=list(docentes),
            variable=elegido,
            fg_color=self.colores["verde"]
        )

        selector.pack(
            fill="x",
            padx=20,
            pady=5
        )

        estado = ctk.CTkLabel(
            panel,
            text="",
            wraplength=700,
            justify="left"
        )

        estado.pack(
            anchor="w",
            padx=20,
            pady=8
        )

        ctk.CTkLabel(
            panel,
            text="Marque únicamente las franjas en las que puede impartir clases."
        ).pack(
            anchor="w",
            padx=20
        )


        # ========================================================
        # CUADRICULA DINAMICA SEMANAL
        # ========================================================

        grilla = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        grilla.pack(
            fill="x",
            padx=15,
            pady=10
        )

        ctk.CTkLabel(
            grilla,
            text="Jornada y franja",
            font=("Arial", 13, "bold")
        ).grid(
            row=0,
            column=0,
            padx=8,
            pady=8,
            sticky="w"
        )

        dias = tuple(DIAS.items())

        for columna, (_, dia) in enumerate(dias, start=1):

            grilla.grid_columnconfigure(
                columna,
                weight=1
            )

            ctk.CTkLabel(
                grilla,
                text=dia,
                font=("Arial", 13, "bold")
            ).grid(
                row=0,
                column=columna,
                padx=5,
                pady=8
            )

        variables = {}

        horarios = {}

        turnos = {}

        for fila, (
            jornada,
            turno,
            numero,
            inicio,
            fin
        ) in enumerate(franjas, start=1):

            turnos[jornada] = turno

            ctk.CTkLabel(
                grilla,
                text=(
                    f"{turno.title()} · {numero} | "
                    f"{hora(inicio)}–{hora(fin)}"
                )
            ).grid(
                row=fila,
                column=0,
                padx=8,
                pady=3,
                sticky="w"
            )

            for columna, (dia, _) in enumerate(
                dias,
                start=1
            ):

                k = (jornada, dia, numero)

                variables[k] = BooleanVar(
                    value=False
                )

                horarios[k] = (inicio, fin)

                ctk.CTkCheckBox(
                    grilla,
                    text="",
                    variable=variables[k],
                    onvalue=True,
                    offvalue=False,
                    width=24
                ).grid(
                    row=fila,
                    column=columna,
                    pady=3
                )


        # ========================================================
        # CONTROL DE CAMBIOS
        # ========================================================

        actual = {
            "opcion": None,
            "original": {},
            "base": {}
        }


        def valores():

            return {
                k: (
                    "S" if v.get() else "N",
                    *horarios[k]
                )
                for k, v in variables.items()
            }


        def cargar(_=None):

            opcion = elegido.get()

            if (
                actual["opcion"]
                and valores() != actual["base"]
            ):

                if not self.messagebox.askyesno(
                    "Cambios sin guardar",
                    "¿Descartar los cambios actuales?",
                    parent=self.ventana
                ):

                    elegido.set(actual["opcion"])

                    return

            boton.configure(state="disabled")

            try:

                with self.repo.transaccion(escritura=False):

                    with conexion.cursor() as cur:

                        registros = leer_disponibilidad(
                            cur,
                            docentes[opcion]
                        )

            except Exception:

                for v in variables.values():

                    v.set(False)

                actual.update(
                    opcion=None,
                    original={},
                    base={}
                )

                estado.configure(
                    text="No se pudo cargar la disponibilidad."
                )

                return

            for k, v in variables.items():

                v.set(
                    registros.get(k) == ("S", *horarios[k])
                )

            actual.update(
                opcion=opcion,
                original=registros,
                base=valores()
            )

            completa = registros == actual["base"]

            estado.configure(
                text=(
                    "Disponibilidad registrada."
                    if completa else
                    "Sin configurar o franjas modificadas. "
                    "Revise y confirme todas las casillas."
                )
            )

            boton.configure(state="normal")


        def marcar(turno=None):

            if actual["opcion"] is None:

                return

            for k, v in variables.items():

                if turno is None:

                    v.set(False)

                elif turnos[k[0]] == turno:

                    v.set(True)


        # ========================================================
        # GUARDADO TRANSACCIONAL
        # ========================================================

        def guardar():

            if elegido.get() != actual["opcion"]:

                return

            nuevos = valores()

            docente = docentes[actual["opcion"]]

            if not any(v[0] == "S" for v in nuevos.values()):

                if not self.messagebox.askyesno(
                    "Sin disponibilidad",
                    "¿Guardar este docente sin ninguna franja disponible?",
                    parent=self.ventana
                ):

                    return

            try:

                with self.transaccion_academica_auditada("DISPONIBILIDAD", objetivo=docente, periodo=periodo) as evento:

                    with conexion.cursor() as cur:

                        # VALIDAR PERIODO ACTIVO

                        cur.execute(
                            """
                            SELECT id
                            FROM periodos_academicos
                            WHERE id = :periodo
                            AND estado = 'ACTIVO'
                            FOR UPDATE
                            """,
                            periodo=periodo
                        )

                        if cur.fetchone() is None:

                            raise RuntimeError("Periodo cerrado")

                        # VALIDAR DOCENTE VINCULADO

                        cur.execute(
                            """
                            SELECT c.docente_id
                            FROM config_docentes_periodo c
                            WHERE c.periodo_id = :periodo
                            AND c.docente_id = :docente
                            AND EXISTS (
                                SELECT 1
                                FROM vw_carga_academica v
                                WHERE v.anio = :anio
                                AND v.docente_id = c.docente_id
                            )
                            FOR UPDATE
                            """,
                            periodo=periodo,
                            docente=docente,
                            anio=anio
                        )

                        if cur.fetchone() is None:

                            raise RuntimeError("Docente no vinculado")

                        # VERIFICAR CAMBIOS DE FRANJAS

                        cur.execute(
                            """
                            SELECT id
                            FROM config_jornadas_periodo
                            WHERE periodo_id = :periodo
                            FOR UPDATE
                            """,
                            periodo=periodo
                        )

                        cur.fetchall()

                        if leer_franjas(cur) != franjas:

                            raise RuntimeError("Franjas modificadas")

                        if leer_disponibilidad(
                            cur,
                            docente
                        ) != actual["original"]:

                            raise RuntimeError("Disponibilidad modificada")

                        # ACTUALIZAR DISPONIBILIDAD DEL DOCENTE

                        cur.execute(
                            """
                            DELETE FROM disponibilidad_docente_franja
                            WHERE periodo_id = :periodo
                            AND docente_id = :docente
                            """,
                            periodo=periodo,
                            docente=docente
                        )

                        cur.executemany(
                            """
                            INSERT INTO disponibilidad_docente_franja (
                                periodo_id,
                                docente_id,
                                jornada_id,
                                dia,
                                numero_franja,
                                disponible,
                                inicio_min,
                                fin_min
                            )
                            VALUES (
                                :periodo,
                                :docente,
                                :jornada,
                                :dia,
                                :numero,
                                :disponible,
                                :inicio,
                                :fin
                            )
                            """,
                            [
                                dict(
                                    periodo=periodo,
                                    docente=docente,
                                    jornada=j,
                                    dia=d,
                                    numero=n,
                                    disponible=v,
                                    inicio=i,
                                    fin=f
                                )
                                for (j, d, n), (v, i, f)
                                in nuevos.items()
                            ]
                        )

            except Exception:

                self.messagebox.showerror(
                    "No guardado",
                    "No se pudo guardar. Revise si cambió la "
                    "configuración, cierre esta pantalla y vuelva a abrirla.",
                    parent=self.ventana
                )

                return

            actual.update(
                original=nuevos,
                base=nuevos
            )

            estado.configure(
                text="Disponibilidad guardada."
            )

            self.messagebox.showinfo(
                "Guardado",
                "Disponibilidad docente actualizada.",
                parent=self.ventana
            )


        # ========================================================
        # BOTONES OPERATIVOS
        # ========================================================

        acciones = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        acciones.pack(
            fill="x",
            padx=15,
            pady=10
        )

        for t in dict.fromkeys(turnos.values()):

            ctk.CTkButton(
                acciones,
                text=f"Marcar {t.title()}",
                command=lambda t=t: marcar(t),
                fg_color=self.colores["verde"]
            ).pack(
                side="left",
                padx=4
            )

        ctk.CTkButton(
            acciones,
            text="Limpiar",
            command=marcar
        ).pack(
            side="left",
            padx=4
        )

        boton = ctk.CTkButton(
            panel,
            text="Guardar disponibilidad",
            command=guardar,
            fg_color=self.colores["verde"],
            height=40,
            state="disabled"
        )

        boton.pack(
            anchor="w",
            padx=20,
            pady=15
        )

        selector.configure(command=cargar)

        cargar()


    def configuracion_docente_visual(self):

        from tkinter import StringVar, BooleanVar

        if not hasattr(self, "area"):

            print("Esta operación requiere la interfaz gráfica.")

            return

        ctk = self.ctk

        anio = self.anio_activo_institucional()

        self.encabezado_visual(
            "Contratación docente",
            f"Periodo académico {anio}"
        )

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                cur.execute(
                    """
                    SELECT id
                    FROM periodos_academicos
                    WHERE anio = :anio
                    AND estado = 'ACTIVO'
                    """,
                    anio=anio
                )

                periodo = cur.fetchone()

                if periodo is None:

                    print("No existe un periodo activo.")

                    return

                periodo_id = periodo[0]

                # DOCENTES VINCULADOS A LA CARGA REAL

                cur.execute(
                    """
                    SELECT
                        d.id,
                        d.nombre,
                        SUM(v.horas_clase)
                    FROM vw_carga_academica v
                    JOIN docentes d
                        ON d.id = v.docente_id
                    WHERE v.anio = :anio
                    GROUP BY d.id, d.nombre
                    ORDER BY d.nombre, d.id
                    """,
                    anio=anio
                )

                docentes = cur.fetchall()

                # REGISTROS PENDIENTES DE VINCULACION

                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM vw_carga_academica
                    WHERE anio = :anio
                    AND docente_id IS NULL
                    """,
                    anio=anio
                )

                pendientes = cur.fetchone()[0]

                # COMPROBAR ESTRUCTURA CONTRACTUAL

                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM user_tables
                    WHERE table_name = 'CONFIG_DOCENTES_PERIODO'
                    """
                )

                habilitado = bool(cur.fetchone()[0])

                contratos = {}

                if habilitado:

                    cur.execute(
                        """
                        SELECT
                            docente_id,
                            horas_pagadas,
                            tipo_docente,
                            permitir_sobrecarga
                        FROM config_docentes_periodo
                        WHERE periodo_id = :periodo
                        """,
                        periodo=periodo_id
                    )

                    contratos = {
                        r[0]: r[1:]
                        for r in cur.fetchall()
                    }


        # ========================================================
        # ESTADO DEL MODULO
        # ========================================================

        def etiqueta(texto, color=None):

            ctk.CTkLabel(
                self.area,
                text=texto,
                wraplength=750,
                justify="left",
                text_color=color or self.colores["gris"]
            ).pack(
                anchor="w",
                padx=25,
                pady=6
            )

        etiqueta(
            f"Registros todavía sin docente vinculado: {pendientes}"
        )

        if pendientes:

            etiqueta(
                "La carga vinculada puede estar incompleta. "
                "No se crearán contratos usando nombres importados.",
                "#B45309"
            )

        if not habilitado:

            etiqueta(
                "Configuración contractual pendiente de habilitar. "
                "El guardado permanece bloqueado.",
                "#B45309"
            )

        if not docentes:

            etiqueta(
                "No hay docentes vinculados a la carga académica."
            )

            return


        # ========================================================
        # COMPARACION DE CARGA Y HORAS PAGADAS
        # ========================================================

        def estado(carga, contrato):

            if contrato is None:

                return "Sin configurar"

            horas, tipo, permiso = contrato

            if carga > horas:

                if permiso == "S":

                    return "Exceso autorizado"

                return "Exceso no autorizado"

            if carga == horas:

                return "Igual a horas pagadas"

            return "Dentro del límite"


        filas = []

        por_opcion = {}

        for did, docente, carga in docentes:

            opcion = f"{docente} · ID {did}"

            por_opcion[opcion] = (did, carga)

            contrato = contratos.get(did)

            filas.append((
                opcion,
                int(carga),
                int(contrato[0]) if contrato else "—",
                contrato[1] if contrato else "—",
                (
                    "Sí" if contrato[2] == "S" else "No"
                ) if contrato else "—",
                estado(carga, contrato)
            ))

        self.tabla_visual(
            (
                "Docente",
                "Carga vinculada",
                "Horas pagadas",
                "Tipo",
                "Sobrecarga",
                "Estado de carga"
            ),
            filas
        )

        if not habilitado:

            return


        # ========================================================
        # FORMULARIO DE CONFIGURACION
        # ========================================================

        form = ctk.CTkFrame(
            self.area,
            fg_color=self.colores["blanco"],
            corner_radius=12
        )

        form.pack(
            fill="x",
            padx=25,
            pady=15
        )

        elegido = StringVar(
            value=next(iter(por_opcion))
        )

        tipo = StringVar(value="REGULAR")

        permiso = BooleanVar(value=False)


        def rotulo(texto):

            ctk.CTkLabel(
                form,
                text=texto,
                text_color=self.colores["texto"]
            ).pack(
                anchor="w",
                padx=20,
                pady=(10, 3)
            )


        rotulo("Docente")

        selector = ctk.CTkOptionMenu(
            form,
            values=list(por_opcion),
            variable=elegido,
            fg_color=self.colores["verde"]
        )

        selector.pack(fill="x", padx=20)

        carga_label = ctk.CTkLabel(
            form,
            text=""
        )

        carga_label.pack(
            anchor="w",
            padx=20,
            pady=6
        )

        rotulo("Horas clase pagadas por semana")

        horas = ctk.CTkEntry(
            form,
            placeholder_text="Introducir horas reales"
        )

        horas.pack(fill="x", padx=20)

        rotulo("Tipo de docente")

        ctk.CTkOptionMenu(
            form,
            values=["REGULAR", "EXCLUSIVO"],
            variable=tipo,
            fg_color=self.colores["verde"]
        ).pack(
            fill="x",
            padx=20
        )

        ctk.CTkCheckBox(
            form,
            text="Autorizar sobrecarga",
            variable=permiso,
            onvalue=True,
            offvalue=False
        ).pack(
            anchor="w",
            padx=20,
            pady=15
        )


        def seleccionar(_=None):

            did, carga = por_opcion[elegido.get()]

            contrato = contratos.get(did)

            carga_label.configure(
                text=f"Carga vinculada: {int(carga)} horas clase"
            )

            horas.delete(0, "end")

            if contrato:

                horas.insert(
                    0,
                    str(int(contrato[0]))
                )

            tipo.set(
                contrato[1] if contrato else "REGULAR"
            )

            permiso.set(
                bool(contrato and contrato[2] == "S")
            )


        # ========================================================
        # VALIDACION Y GUARDADO
        # ========================================================

        def guardar():

            valor = horas.get().strip()

            if (
                not valor.isascii()
                or not valor.isdecimal()
                or len(valor) > 4
                or not 0 <= int(valor) <= 9999
            ):

                self.messagebox.showwarning(
                    "Horas inválidas",
                    "Ingrese un entero de 0 a 9999.",
                    parent=self.ventana
                )

                return

            if tipo.get() not in ("REGULAR", "EXCLUSIVO"):

                return

            if permiso.get():

                confirmado = self.messagebox.askyesno(
                    "Confirmar sobrecarga",
                    "¿Autoriza expresamente que este docente "
                    "exceda sus horas pagadas?",
                    parent=self.ventana
                )

                if not confirmado:

                    return

            did, _ = por_opcion[elegido.get()]

            try:

                with self.transaccion_academica_auditada("CONTRATO_DOCENTE", objetivo=did, periodo=periodo_id) as evento:

                    with conexion.cursor() as cur:

                        cur.execute(
                            """
                            MERGE INTO config_docentes_periodo c

                            USING (
                                SELECT
                                    p.id AS periodo_id,
                                    :docente AS docente_id,
                                    :horas AS horas_pagadas,
                                    :tipo AS tipo_docente,
                                    :permiso AS permitir_sobrecarga
                                FROM periodos_academicos p
                                WHERE p.id = :periodo
                                AND p.estado = 'ACTIVO'
                                AND EXISTS (
                                    SELECT 1
                                    FROM vw_carga_academica v
                                    WHERE v.anio = p.anio
                                    AND v.docente_id = :docente
                                )
                            ) x

                            ON (
                                c.periodo_id = x.periodo_id
                                AND c.docente_id = x.docente_id
                            )

                            WHEN MATCHED THEN UPDATE SET
                                c.horas_pagadas = x.horas_pagadas,
                                c.tipo_docente = x.tipo_docente,
                                c.permitir_sobrecarga =
                                    x.permitir_sobrecarga

                            WHEN NOT MATCHED THEN INSERT (
                                periodo_id,
                                docente_id,
                                horas_pagadas,
                                tipo_docente,
                                permitir_sobrecarga
                            )
                            VALUES (
                                x.periodo_id,
                                x.docente_id,
                                x.horas_pagadas,
                                x.tipo_docente,
                                x.permitir_sobrecarga
                            )
                            """,
                            periodo=periodo_id,
                            docente=did,
                            horas=int(valor),
                            tipo=tipo.get(),
                            permiso="S" if permiso.get() else "N"
                        )

                        if cur.rowcount != 1:

                            raise RuntimeError(
                                "El periodo o la vinculación cambió."
                            )

            except Exception:

                self.messagebox.showerror(
                    "No guardado",
                    "No se pudo guardar la configuración. "
                    "Verifique el periodo y la vinculación docente.",
                    parent=self.ventana
                )

                return

            self.messagebox.showinfo(
                "Guardado",
                "Configuración docente guardada.",
                parent=self.ventana
            )

            self.ejecutar_visual(
                "Contratación docente",
                self.configuracion_docente_visual
            )


        selector.configure(command=seleccionar)

        seleccionar()

        ctk.CTkButton(
            form,
            text="Guardar configuración",
            command=guardar,
            fg_color=self.colores["verde"],
            height=42
        ).pack(
            anchor="w",
            padx=20,
            pady=15
        )


    def listar_docentes(self):

        resumen = {}

        for dato in self.leer_carga_academica_bd():

            nombre = " ".join(dato["docente"].split())

            clave = nombre.casefold()

            r = resumen.setdefault(clave, {
                "nombre": nombre,
                "matutina": 0,
                "vespertina": 0,
                "total": 0,
                "materias": set(),
                "secciones": set()
            })

            horas = dato["horas"]

            jornada = dato["jornada"].strip().casefold()

            if jornada in ("matutina", "vespertina"):

                r[jornada] += horas

            r["total"] += horas

            r["materias"].add(
                dato["materia_clave"]
            )

            r["secciones"].add(tuple(
                str(dato[k]).strip().casefold()
                for k in (
                    "grado",
                    "modalidad",
                    "seccion",
                    "jornada"
                )
            ))

        print(
            "Referencias docentes importadas; "
            "carga requerida, no contratada."
        )

        tabla(
            (
                "Docente / referencia",
                "Matutina",
                "Vespertina",
                "Total semanal",
                "Asignaturas",
                "Secciones por jornada"
            ),
            [
                (
                    r["nombre"],
                    r["matutina"],
                    r["vespertina"],
                    r["total"],
                    len(r["materias"]),
                    len(r["secciones"])
                )
                for _, r in sorted(resumen.items())
            ]
        )


    def listar_materias(self):
        datos = self.leer_carga_academica_bd()

        def nivel(d):
            grado = int(d["grado"])
            m = " ".join(d["modalidad"].upper().split())
            if grado == 7 and m == "III CICLO EBT":
                return "III Ciclo EBT"
            if grado in (7, 8, 9) and m == "III CICLO EDUCACIÓN BÁSICA":
                return "III Ciclo Educación Básica"
            if 10 <= grado <= 12:
                if m == "BCH":
                    return "BCH"
                if m.startswith("BTP ") or m in {"AUTOMOTRIZ", "METÁLICAS", "REFRIGERACIÓN"}:
                    return "Modalidades técnicas"
            return "Por clasificar"

        def resumir(registros):
            resumen = {}
            for d in registros:
                r = resumen.setdefault(d["materia_clave"], {
                    "nombre": d["materia"], "niveles": set(), "registros": 0,
                    "horas": 0, "docentes": set()
                })
                r["niveles"].add(nivel(d))
                r["registros"] += 1
                r["horas"] += d["horas"]
                r["docentes"].add(" ".join(d["docente"].split()).casefold())
            return [(r["nombre"], " / ".join(sorted(r["niveles"])), r["registros"],
                     r["horas"], len(r["docentes"]))
                    for r in sorted(resumen.values(), key=lambda r: r["nombre"].casefold())]

        columnas = ("Asignatura", "Nivel", "Registros", "Horas docentes", "Referencias docentes")
        if not hasattr(self, "area"):
            tabla(columnas, resumir(datos))
            return

        ctk = self.ctk
        filtros = ctk.CTkFrame(self.area, fg_color="#FFFFFF")
        filtros.pack(fill="x", padx=25, pady=10)
        opciones = [
            ("Nivel", ["Todos"] + sorted({nivel(d) for d in datos}), nivel),
            ("Grado", ["Todos"] + sorted({d["grado"] for d in datos}, key=int), lambda d: d["grado"]),
            ("Modalidad", ["Todos"] + sorted({d["modalidad"] for d in datos}), lambda d: d["modalidad"]),
            ("Jornada", ["Todos", "Matutina", "Vespertina"], lambda d: d["jornada"])
        ]
        variables = [ctk.StringVar(value="Todos") for _ in opciones]
        estado = ctk.CTkLabel(self.area, text="")
        estado.pack(anchor="w", padx=25)
        contenedor = ctk.CTkFrame(self.area, fg_color="transparent")
        contenedor.pack(fill="both", expand=True)

        def actualizar(_=None):
            for w in contenedor.winfo_children():
                w.destroy()
            registros = [d for d in datos if all(
                var.get() == "Todos" or var.get() == op[2](d)
                for var, op in zip(variables, opciones))]
            filas = resumir(registros)
            pendientes = sum(d["materia_id"] is None for d in registros)
            estado.configure(text=f"{len(filas)} asignaturas/referencias | {len(registros)} registros | "
                                  f"{sum(d['horas'] for d in registros)} horas | {pendientes} sin vincular"
                             )
            area = self.area
            self.area = contenedor
            try:
                self.tabla_visual(columnas, filas)
            finally:
                self.area = area

        for i, ((etiqueta, valores, _), var) in enumerate(zip(opciones, variables)):
            filtros.grid_columnconfigure(i, weight=1)
            ctk.CTkLabel(filtros, text=etiqueta).grid(row=0, column=i, padx=8, pady=(8, 0), sticky="w")
            ctk.CTkOptionMenu(filtros, variable=var, values=valores, command=actualizar,
                              fg_color=self.colores["verde"]).grid(row=1, column=i, padx=8, pady=8, sticky="ew")

        def limpiar():
            for var in variables:
                var.set("Todos")
            actualizar()

        ctk.CTkButton(filtros, text="Limpiar filtros", command=limpiar,
                      fg_color=self.colores["verde"]).grid(row=1, column=4, padx=8, pady=8)
        actualizar()


    def crear_materia(self):

        materia = nombre(
            "Nombre de la materia (0 para cancelar)"
        )

        self.registrar(
            materia,
            self.repo.crear_materia,
            materia
        )


    def crear_docente(self):

        materias = leer_horario(
            self.repo
        ).materias

        if not materias:
            raise ValueError(
                "Registre primero una materia."
            )

        docente = nombre(
            "Nombre del docente (0 para cancelar)"
        )

        tabla(
            ("ID", "Materia"),
            sorted(materias.items())
        )

        while True:

            valores = pedir(
                "ID de las materias separados por comas "
                "(0 para cancelar)"
            ).split(",")

            try:

                ids = sorted(
                    {
                        int(i.strip())
                        for i in valores
                    }
                )

                if set(ids) <= materias.keys():
                    break

            except ValueError:
                pass

            print(
                "Use solo los números que aparecen "
                "en la lista."
            )

        resumen = (
            f"{docente} · "
            + ", ".join(
                materias[i] for i in ids
            )
        )

        self.registrar(
            resumen,
            self.repo.crear_docente,
            docente,
            ids
        )


    def agregar_especialidad(self):

        h = leer_horario(self.repo)

        i = elegir(
            "Docente",
            opciones_docentes(h)
        )

        docente = h.docentes[i]

        opciones = {
            n: m
            for n, m in h.materias.items()
            if n not in docente.especialidades
        }

        if not opciones:

            print(
                "No quedan materias por asignar "
                "a este docente."
            )

            return

        m = elegir(
            "Nueva especialidad",
            opciones
        )

        self.registrar(
            f"{docente.nombre} · {opciones[m]}",
            self.repo.agregar_especialidad,
            i,
            m
        )


    # ========================================================
    # 4. GRUPOS, JORNADAS Y BLOQUES
    # ========================================================

    def menu_grupos(self):

        self.menu(
            "GRUPOS, JORNADAS Y BLOQUES",

            [
                ("Módulos básicos dobles", self.modulos_dobles_visual),
                ("Aulas y talleres", self.espacios_fisicos_visual),
                (
                    "Consultar secciones importadas",
                    self.listar_grupos
                ),
                (
                    "Consultar jornadas y franjas académicas",
                    self.listar_jornadas
                )
            ]
        )


    def modulos_dobles_visual(self):
        from tkinter import StringVar
        from collections import defaultdict

        if not hasattr(self, "area"):
            print("Esta opción requiere la interfaz gráfica.")
            return

        ctk = self.ctk
        anio = self.anio_activo_institucional()

        self.encabezado_visual(
            "Módulos básicos dobles",
            "Séptimo grado · dos docentes simultáneos"
        )

        conexion = self.conexion_academica()

        def leer_grupos(cur):
            cur.execute("""
                SELECT v.grupo_id, g.nombre,
                       g.jornada_id, j.turno,
                       c.modalidad_id, v.modalidad,
                       v.seccion, v.jornada,
                       v.materia_id, m.nombre,
                       v.docente_id, d.nombre,
                       r.tipo_regla, v.horas_clase
                FROM vw_carga_academica v
                JOIN carga_academica c ON c.id = v.id
                LEFT JOIN grupos g ON g.id = v.grupo_id
                LEFT JOIN jornadas_config j
                    ON j.id = g.jornada_id
                LEFT JOIN materias m
                    ON m.id = v.materia_id
                LEFT JOIN docentes d
                    ON d.id = v.docente_id
                LEFT JOIN reglas_materia_periodo r
                    ON r.periodo_id = :periodo
                    AND r.materia_id = v.materia_id
                    AND r.grado = v.grado
                    AND r.modalidad_id = c.modalidad_id
                WHERE v.anio = :anio
                AND v.grado = 7
            """, periodo=periodo, anio=anio)

            grupos = {}
            sin_grupo = 0

            for fila in cur.fetchall():
                (
                    gid, gn, jid, turno, mid,
                    modalidad, seccion, jornada,
                    mat, mn, did, dn, regla, h
                ) = fila

                if gid is None:
                    sin_grupo += 1
                    continue

                r = grupos.setdefault(
                    gid,
                    {
                        "nombre": gn,
                        "perfiles": set(),
                        "pendientes": 0,
                        "componentes": {}
                    }
                )

                r["perfiles"].add(
                    (jid, turno, mid, modalidad, seccion)
                )

                if (
                    turno != jornada
                    or mat is None
                    or did is None
                    or regla is None
                ):
                    r["pendientes"] += 1

                if (
                    regla == "MODULO_DOBLE"
                    and mat is not None
                    and did is not None
                ):
                    comp = r["componentes"].setdefault(
                        (mat, did),
                        [mn, dn, 0]
                    )

                    comp[2] += int(h)

            return grupos, sin_grupo

        def leer_tipos(cur):
            cur.execute("""
                SELECT t.id, t.nombre, COUNT(e.id)
                FROM tipos_espacio t
                LEFT JOIN espacios_fisicos e
                    ON e.tipo_id = t.id
                    AND e.estado = 'ACTIVO'
                WHERE t.clase = 'TALLER'
                GROUP BY t.id, t.nombre
                ORDER BY t.nombre
            """)

            return {
                i: (n, int(c))
                for i, n, c in cur.fetchall()
            }

        def leer_pares(cur):
            cur.execute("""
                SELECT grupo_id,
                       materia_hogar_id,
                       docente_hogar_id,
                       tipo_hogar_id,
                       materia_multiple_id,
                       docente_multiple_id,
                       tipo_multiple_id
                FROM modulos_dobles_periodo
                WHERE periodo_id = :periodo
            """, periodo=periodo)

            return {
                r[0]: tuple(r[1:])
                for r in cur.fetchall()
            }

        with self.repo.transaccion(escritura=False):
            with conexion.cursor() as cur:
                cur.execute("""
                    SELECT COUNT(*)
                    FROM user_tables
                    WHERE table_name IN (
                        'MODULOS_DOBLES_PERIODO',
                        'REGLAS_MATERIA_PERIODO',
                        'TIPOS_ESPACIO',
                        'ESPACIOS_FISICOS'
                    )
                """)

                if cur.fetchone()[0] != 4:
                    print(
                        "Módulos dobles pendientes "
                        "de habilitar en Oracle."
                    )
                    return

                cur.execute("""
                    SELECT id
                    FROM periodos_academicos
                    WHERE anio = :anio
                    AND estado = 'ACTIVO'
                """, anio=anio)

                p = cur.fetchone()

                if p is None:
                    print("No hay periodo activo.")
                    return

                periodo = p[0]

                grupos, sin_grupo = leer_grupos(cur)
                tipos = leer_tipos(cur)
                pares = leer_pares(cur)

                cur.execute("""
                    SELECT jornada_id, COUNT(*)
                    FROM vw_franjas_academicas
                    WHERE anio = :anio
                    GROUP BY jornada_id
                """, anio=anio)

                cupos = {
                    j: int(n) * len(DIAS)
                    for j, n in cur.fetchall()
                }

        def listo(g):
            c = g["componentes"]

            return (
                len(g["perfiles"]) == 1
                and g["pendientes"] == 0
                and len(c) == 2
                and len({d for _, d in c}) == 2
                and all(v[2] == 12 for v in c.values())
            )

        def etiqueta(gid, g):
            if len(g["perfiles"]) != 1:
                return f"{g['nombre']} · ID {gid}"

            j, t, mo, modalidad, s = next(
                iter(g["perfiles"])
            )

            return (
                f"{g['nombre']} · {modalidad} "
                f"· {s} · {t} · ID {gid}"
            )

        def par_valido(gid, p):
            if gid not in grupos:
                return False

            if not listo(grupos[gid]):
                return False

            mh, dh, th, mm, dm, tm = p

            return (
                {(mh, dh), (mm, dm)}
                == set(grupos[gid]["componentes"])
                and dh != dm
                and th != tm
                and th in tipos
                and tm in tipos
                and tipos[th][1] > 0
                and tipos[tm][1] > 0
            )

        listos = {
            etiqueta(i, g): i
            for i, g in sorted(grupos.items())
            if listo(g)
        }

        print(
            f"Registros sin grupo vinculado: {sin_grupo}"
        )

        print(
            "Cada componente requiere 12 horas "
            "y un docente diferente."
        )

        filas = []

        for gid, g in sorted(grupos.items()):
            comp = g["componentes"]

            if gid in pares and par_valido(gid, pares[gid]):
                estado = "Configurado"
            elif listo(g):
                estado = "Por emparejar"
            else:
                estado = "Revisar enlaces y reglas"

            filas.append((
                etiqueta(gid, g),
                len(comp),
                sum(v[2] for v in comp.values()),
                g["pendientes"],
                estado
            ))

        self.tabla_visual(
            (
                "Sección",
                "Componentes",
                "Horas docentes",
                "Pendientes",
                "Estado"
            ),
            filas
        )

        def capacidad(par_dict):
            demanda = defaultdict(int)

            for gid, p in par_dict.items():
                if par_valido(gid, p):
                    j = next(
                        iter(grupos[gid]["perfiles"])
                    )[0]

                    for t in (p[2], p[5]):
                        demanda[(t, j)] += 12

            return [
                (
                    tipos[t][0],
                    j,
                    h,
                    tipos[t][1] * cupos.get(j, 0)
                )
                for (t, j), h in demanda.items()
            ]

        resumen = capacidad(pares)

        if resumen:
            print(
                "Capacidad teórica de talleres. "
                "Pendiente de validar con otros cursos."
            )

            self.tabla_visual(
                (
                    "Categoría",
                    "Jornada ID",
                    "Horas requeridas",
                    "Cupo máximo",
                    "Estado"
                ),
                [
                    (
                        n, j, h, c,
                        "Insuficiente" if h > c
                        else "Por validar"
                    )
                    for n, j, h, c in resumen
                ]
            )

        disponibles = {
            f"{n} · {c} espacios activos · ID {i}": i
            for i, (n, c) in tipos.items()
            if c > 0
        }

        if not listos or len(disponibles) < 2:
            print(
                "Se requieren dos docentes vinculados "
                "y dos categorías distintas de taller "
                "con espacios físicos activos."
            )
            return

        form = ctk.CTkFrame(
            self.area,
            fg_color=self.colores["blanco"],
            corner_radius=12
        )

        form.pack(fill="x", padx=25, pady=15)

        def opcion(titulo, var, values):
            ctk.CTkLabel(
                form,
                text=titulo,
                text_color=self.colores["texto"]
            ).pack(anchor="w", padx=20, pady=(10, 3))

            w = ctk.CTkOptionMenu(
                form,
                variable=var,
                values=values,
                fg_color=self.colores["verde"]
            )

            w.pack(fill="x", padx=20)
            return w

        elegido = StringVar(value=next(iter(listos)))

        ph, pm, th, tm = (
            StringVar(value="Seleccione")
            for _ in range(4)
        )

        s = opcion(
            "Sección",
            elegido,
            list(listos)
        )

        oh = opcion(
            "Docente y asignatura · Taller Hogar",
            ph,
            ["Seleccione"]
        )

        opcion(
            "Categoría de Taller Hogar",
            th,
            ["Seleccione", *disponibles]
        )

        om = opcion(
            "Docente y asignatura · Taller Múltiple",
            pm,
            ["Seleccione"]
        )

        opcion(
            "Categoría de Taller Múltiple",
            tm,
            ["Seleccione", *disponibles]
        )

        componentes = {}
        actual = {"opcion": None, "base": None}

        def datos():
            return ph.get(), pm.get(), th.get(), tm.get()

        def cargar(_=None):
            if (
                actual["opcion"]
                and datos() != actual["base"]
            ):
                aceptar = self.messagebox.askyesno(
                    "Cambios sin guardar",
                    "¿Descartar los cambios actuales?",
                    parent=self.ventana
                )

                if not aceptar:
                    elegido.set(actual["opcion"])
                    return

            gid = listos[elegido.get()]

            componentes.clear()

            componentes.update({
                f"{v[0]} · {v[1]} · IDs {m}/{d}": (m, d)
                for (m, d), v
                in grupos[gid]["componentes"].items()
            })

            oh.configure(
                values=["Seleccione", *componentes]
            )

            om.configure(
                values=["Seleccione", *componentes]
            )

            p = pares.get(gid, (None,) * 6)

            ph.set(next(
                (k for k, v in componentes.items()
                 if v == p[:2]),
                "Seleccione"
            ))

            pm.set(next(
                (k for k, v in componentes.items()
                 if v == p[3:5]),
                "Seleccione"
            ))

            th.set(next(
                (k for k, v in disponibles.items()
                 if v == p[2]),
                "Seleccione"
            ))

            tm.set(next(
                (k for k, v in disponibles.items()
                 if v == p[5]),
                "Seleccione"
            ))

            actual.update(
                opcion=elegido.get(),
                base=datos()
            )

        def error(texto):
            self.messagebox.showwarning(
                "Revisar emparejamiento",
                texto,
                parent=self.ventana
            )

        def guardar():
            gid = listos[elegido.get()]

            if (
                ph.get() not in componentes
                or pm.get() not in componentes
                or th.get() not in disponibles
                or tm.get() not in disponibles
            ):
                error(
                    "Seleccione ambos docentes "
                    "y ambas categorías de taller."
                )
                return

            mh, dh = componentes[ph.get()]
            mm, dm = componentes[pm.get()]

            h = disponibles[th.get()]
            m = disponibles[tm.get()]

            nuevo = (mh, dh, h, mm, dm, m)

            if not par_valido(gid, nuevo):
                error(
                    "Se requieren dos docentes distintos "
                    "y dos categorías distintas de taller."
                )
                return

            otros = {
                i: p
                for i, p in pares.items()
                if i != gid
            }

            if any(
                h == p[5] or m == p[2]
                for p in otros.values()
            ):
                error(
                    "Una categoría ya fue vinculada "
                    "al rol opuesto en otra sección."
                )
                return

            simulacion = dict(otros)
            simulacion[gid] = nuevo

            if any(
                horas > cupo
                for _, _, horas, cupo
                in capacidad(simulacion)
            ):
                aceptar = self.messagebox.askyesno(
                    "Capacidad insuficiente",
                    "La carga supera el cupo teórico "
                    "de algún taller. ¿Guardar el vínculo "
                    "para revisión? Esto no autoriza "
                    "generar un horario inviable.",
                    parent=self.ventana
                )

                if not aceptar:
                    return

            params = dict(
                periodo=periodo,
                grupo=gid,
                mh=mh,
                dh=dh,
                th=h,
                mm=mm,
                dm=dm,
                tm=m
            )

            try:
                with self.transaccion_academica_auditada("MODULO_DOBLE", objetivo=gid, periodo=periodo) as evento:
                    with conexion.cursor() as cur:
                        cur.execute("""
                            SELECT id
                            FROM periodos_academicos
                            WHERE id = :p
                            AND estado = 'ACTIVO'
                            FOR UPDATE
                        """, p=periodo)

                        if cur.fetchone() is None:
                            raise RuntimeError("Periodo cerrado")

                        actuales, _ = leer_grupos(cur)

                        if (
                            actuales.get(gid) != grupos[gid]
                            or leer_tipos(cur) != tipos
                            or leer_pares(cur) != pares
                        ):
                            raise RuntimeError(
                                "El catálogo cambió"
                            )

                        if gid in pares:
                            cur.execute("""
                                UPDATE modulos_dobles_periodo
                                SET materia_hogar_id = :mh,
                                    docente_hogar_id = :dh,
                                    tipo_hogar_id = :th,
                                    materia_multiple_id = :mm,
                                    docente_multiple_id = :dm,
                                    tipo_multiple_id = :tm
                                WHERE periodo_id = :periodo
                                AND grupo_id = :grupo
                            """, params)

                        else:
                            cur.execute("""
                                INSERT INTO modulos_dobles_periodo (
                                    periodo_id,
                                    grupo_id,
                                    materia_hogar_id,
                                    docente_hogar_id,
                                    tipo_hogar_id,
                                    materia_multiple_id,
                                    docente_multiple_id,
                                    tipo_multiple_id
                                )
                                VALUES (
                                    :periodo,
                                    :grupo,
                                    :mh, :dh, :th,
                                    :mm, :dm, :tm
                                )
                            """, params)

                        if cur.rowcount != 1:
                            raise RuntimeError("No guardado")

            except Exception:
                error(
                    "No se pudo guardar. Recargue "
                    "la pantalla y verifique los catálogos."
                )
                return

            self.messagebox.showinfo(
                "Guardado",
                "Emparejamiento registrado. Pendiente "
                "de validar en el motor de horarios.",
                parent=self.ventana
            )

            self.ejecutar_visual(
                "Módulos básicos dobles",
                self.modulos_dobles_visual
            )

        s.configure(command=cargar)

        cargar()

        ctk.CTkButton(
            form,
            text="Guardar emparejamiento",
            command=guardar,
            fg_color=self.colores["verde"],
            height=42
        ).pack(anchor="w", padx=20, pady=15)


    def espacios_fisicos_visual(self):

        from tkinter import StringVar

        if not hasattr(self, "area"):
            print("Esta opción requiere la interfaz gráfica.")
            return

        ctk = self.ctk

        self.encabezado_visual(
            "Aulas y talleres",
            "Catálogo institucional de espacios físicos"
        )

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):
            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT COUNT(*)
                    FROM user_tables
                    WHERE table_name IN (
                        'TIPOS_ESPACIO',
                        'ESPACIOS_FISICOS'
                    )
                """)

                if cur.fetchone()[0] != 2:
                    print(
                        "Catálogo de infraestructura pendiente "
                        "de habilitar en Oracle."
                    )
                    return

                cur.execute("""
                    SELECT id, nombre, clase
                    FROM tipos_espacio
                    ORDER BY nombre, id
                """)

                tipos = cur.fetchall()

                cur.execute("""
                    SELECT id, codigo, nombre, tipo_id,
                           capacidad_estudiantes, estado
                    FROM espacios_fisicos
                    ORDER BY codigo
                """)

                espacios = cur.fetchall()

        cat = {
            i: (n, c)
            for i, n, c in tipos
        }

        self.tabla_visual(
            (
                "Código", "Espacio", "Tipo",
                "Clase", "Capacidad", "Estado"
            ),
            [
                (
                    cod, n, *cat[t],
                    cap if cap is not None else "No registrada",
                    e
                )
                for _, cod, n, t, cap, e in espacios
            ]
        )

        def error(texto):
            self.messagebox.showwarning(
                "Revisar información",
                texto,
                parent=self.ventana
            )

        def recargar():
            self.ejecutar_visual(
                "Aulas y talleres",
                self.espacios_fisicos_visual
            )

        def marco(titulo):
            f = ctk.CTkFrame(
                self.area,
                fg_color=self.colores["blanco"],
                corner_radius=12
            )
            f.pack(fill="x", padx=25, pady=10)

            ctk.CTkLabel(
                f,
                text=titulo,
                font=("Arial", 18, "bold"),
                text_color=self.colores["texto"]
            ).pack(anchor="w", padx=20, pady=12)

            return f

        def rotulo(f, texto):
            ctk.CTkLabel(
                f,
                text=texto,
                text_color=self.colores["texto"]
            ).pack(anchor="w", padx=20, pady=(9, 3))

        def entrada(f, texto):
            rotulo(f, texto)
            w = ctk.CTkEntry(f)
            w.pack(fill="x", padx=20, pady=3)
            return w

        def opcion(f, texto, var, valores, **kw):
            rotulo(f, texto)
            w = ctk.CTkOptionMenu(
                f,
                variable=var,
                values=valores,
                fg_color=self.colores["verde"],
                **kw
            )
            w.pack(fill="x", padx=20)
            return w

        def boton(f, texto, accion):
            ctk.CTkButton(
                f,
                text=texto,
                command=accion,
                fg_color=self.colores["verde"],
                height=40
            ).pack(anchor="w", padx=20, pady=15)


        # REGISTRO DE CATEGORIAS

        tipos_form = marco("Registrar tipo de espacio")

        tipo_nombre = entrada(
            tipos_form,
            "Nombre de la categoría"
        )

        categoria = StringVar(value="Seleccione una clase")

        clases = [
            "AULA",
            "TALLER",
            "LABORATORIO",
            "OTRO"
        ]

        opcion(
            tipos_form,
            "Clase de infraestructura",
            categoria,
            ["Seleccione una clase", *clases]
        )

        def crear_tipo():

            n = " ".join(tipo_nombre.get().split())

            clase = categoria.get()

            if not 1 <= len(n) <= 120 or clase not in clases:
                error("Ingrese un nombre y seleccione una clase válida.")
                return

            if any(
                n.casefold() == x[1].casefold()
                for x in tipos
            ):
                error("Ya existe una categoría con ese nombre.")
                return

            try:
                with self.transaccion_academica_auditada("CREAR_TIPO_ESPACIO") as evento:
                    with conexion.cursor() as cur:

                        cur.execute(
                            """
                            INSERT INTO tipos_espacio (
                                nombre, clase
                            )
                            VALUES (:nombre, :clase)
                            """,
                            nombre=n,
                            clase=clase
                        )

            except Exception:
                error("No se pudo registrar la categoría. Revise si ya existe.")
                return

            recargar()

        boton(
            tipos_form,
            "Registrar tipo",
            crear_tipo
        )

        if not tipos:
            print("Registre primero una categoría de espacio.")
            return


        # REGISTRO Y EDICION DE ESPACIOS FISICOS

        form = marco("Registrar o editar espacio físico")

        opciones = {"Nuevo espacio": None}

        opciones.update({
            f"{r[1]} · {r[2]} · ID {r[0]}": r
            for r in espacios
        })

        seleccionado = StringVar(value="Nuevo espacio")

        selector = opcion(
            form,
            "Espacio",
            seleccionado,
            list(opciones)
        )

        codigo = entrada(form, "Código único del espacio")

        nombre_espacio = entrada(form, "Nombre del espacio")

        tipos_op = {"Seleccione un tipo": None}

        tipos_op.update({
            f"{n} · {c} · ID {i}": i
            for i, n, c in tipos
        })

        tipo = StringVar(value="Seleccione un tipo")

        opcion(
            form,
            "Tipo de espacio",
            tipo,
            list(tipos_op)
        )

        capacidad = entrada(
            form,
            "Capacidad de estudiantes (opcional)"
        )

        estado = StringVar(value="ACTIVO")

        opcion(
            form,
            "Estado operativo",
            estado,
            ["ACTIVO", "INACTIVO"]
        )

        actual = {
            "opcion": None,
            "base": None
        }

        def datos():
            return (
                codigo.get(),
                nombre_espacio.get(),
                tipo.get(),
                capacidad.get(),
                estado.get()
            )

        def cargar(_=None):

            if (
                actual["opcion"] is not None
                and datos() != actual["base"]
            ):

                if not self.messagebox.askyesno(
                    "Cambios sin guardar",
                    "¿Descartar los cambios actuales?",
                    parent=self.ventana
                ):
                    seleccionado.set(actual["opcion"])
                    return

            r = opciones[seleccionado.get()]

            for campo in (
                codigo,
                nombre_espacio,
                capacidad
            ):
                campo.delete(0, "end")

            if r is None:

                tipo.set("Seleccione un tipo")
                estado.set("ACTIVO")

            else:

                _, cod, n, t, cap, e = r

                codigo.insert(0, cod)
                nombre_espacio.insert(0, n)

                tipo.set(
                    next(
                        k for k, v in tipos_op.items()
                        if v == t
                    )
                )

                if cap is not None:
                    capacidad.insert(0, str(int(cap)))

                estado.set(e)

            actual.update(
                opcion=seleccionado.get(),
                base=datos()
            )


        # VALIDACION Y GUARDADO

        def guardar():

            cod = codigo.get().strip().upper()

            n = " ".join(nombre_espacio.get().split())

            t = tipos_op[tipo.get()]

            e = estado.get()

            raw = capacidad.get().strip()

            if (
                not 1 <= len(cod) <= 40
                or not 1 <= len(n) <= 150
                or t is None
                or e not in ("ACTIVO", "INACTIVO")
            ):
                error("Ingrese código, nombre, tipo y estado válidos.")
                return

            if raw and (
                not raw.isascii()
                or not raw.isdecimal()
                or len(raw) > 5
                or int(raw) < 1
            ):
                error("Capacidad: entero positivo de hasta 5 cifras o vacío.")
                return

            cap = int(raw) if raw else None

            r = opciones[seleccionado.get()]

            if any(
                x[1].upper() == cod
                and (r is None or x[0] != r[0])
                for x in espacios
            ):
                error("Ese código ya identifica otro espacio físico.")
                return

            if e == "INACTIVO":

                if not self.messagebox.askyesno(
                    "Confirmar estado",
                    "¿Deshabilitar este espacio sin eliminar su historial?",
                    parent=self.ventana
                ):
                    return

            try:

                with self.transaccion_academica_auditada("GUARDAR_ESPACIO", objetivo=(r[0] if r is not None else None)) as evento:

                    with conexion.cursor() as cur:

                        if r is None:

                            cur.execute(
                                """
                                INSERT INTO espacios_fisicos (
                                    codigo, nombre, tipo_id,
                                    capacidad_estudiantes, estado
                                )
                                VALUES (
                                    :cod, :nombre, :tipo,
                                    :cap, :estado
                                )
                                """,
                                cod=cod,
                                nombre=n,
                                tipo=t,
                                cap=cap,
                                estado=e
                            )

                        else:

                            cur.execute(
                                """
                                SELECT codigo, nombre, tipo_id,
                                       capacidad_estudiantes, estado
                                FROM espacios_fisicos
                                WHERE id = :id
                                FOR UPDATE
                                """,
                                id=r[0]
                            )

                            if cur.fetchone() != tuple(r[1:]):
                                raise RuntimeError("Espacio modificado")

                            cur.execute(
                                """
                                UPDATE espacios_fisicos
                                SET codigo = :cod,
                                    nombre = :nombre,
                                    tipo_id = :tipo,
                                    capacidad_estudiantes = :cap,
                                    estado = :estado
                                WHERE id = :id
                                """,
                                cod=cod,
                                nombre=n,
                                tipo=t,
                                cap=cap,
                                estado=e,
                                id=r[0]
                            )

                        if cur.rowcount != 1:
                            raise RuntimeError("No guardado")

            except Exception:

                error(
                    "No se pudo guardar. Revise el código "
                    "y recargue el catálogo."
                )

                return

            self.messagebox.showinfo(
                "Guardado",
                "Espacio físico guardado.",
                parent=self.ventana
            )

            recargar()

        selector.configure(command=cargar)

        cargar()

        boton(
            form,
            "Guardar espacio",
            guardar
        )


    def listar_grupos(self):

        resumen = {}

        for dato in self.leer_carga_academica_bd():

            campos = tuple(
                " ".join(str(dato[k]).split())
                for k in (
                    "grado",
                    "modalidad",
                    "seccion",
                    "jornada"
                )
            )

            clave = tuple(
                x.casefold() for x in campos
            )

            r = resumen.setdefault(clave, {
                "datos": campos,
                "horas": 0,
                "registros": 0,
                "docentes": set(),
                "materias": set()
            })

            r["horas"] += dato["horas"]

            r["registros"] += 1

            r["docentes"].add(
                " ".join(dato["docente"].split()).casefold()
            )

            r["materias"].add(
                dato["materia_clave"]
            )

        print(
            f"Combinaciones de sección y jornada: {len(resumen)}"
        )

        print(
            "Las horas son carga docente, no horas del alumnado."
        )

        tabla(
            (
                "Grado",
                "Modalidad",
                "Sección",
                "Jornada",
                "Asignaturas",
                "Referencias docentes",
                "Registros",
                "Horas docentes"
            ),
            [
                (
                    *r["datos"],
                    len(r["materias"]),
                    len(r["docentes"]),
                    r["registros"],
                    r["horas"]
                )
                for _, r in sorted(
                    resumen.items(),
                    key=lambda par: (
                        int(par[0][0]),
                        par[0][1:]
                    )
                )
            ]
        )


    def listar_jornadas(self):

        # Mismo periodo que leer_carga_academica_bd().
        anio = self.anio_activo_institucional()

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cursor:

                cursor.execute(
                    """
                    SELECT
                        f.turno,
                        f.numero_franja,
                        f.inicio_min,
                        f.fin_min,
                        f.duracion_min,
                        c.receso_despues,
                        c.receso_min
                    FROM vw_franjas_academicas f
                    JOIN config_jornadas_periodo c
                        ON c.id = f.configuracion_id
                    WHERE f.anio = :anio
                    ORDER BY f.turno, f.numero_franja
                    """,
                    anio=anio
                )

                registros = cursor.fetchall()

        if not registros:

            print(
                f"No hay franjas configuradas para {anio}."
            )

            return

        def hora(minutos):

            return (
                f"{int(minutos) // 60:02d}:"
                f"{int(minutos) % 60:02d}"
            )

        filas = []

        for (
            turno,
            numero,
            inicio,
            fin,
            duracion,
            despues,
            receso
        ) in registros:

            filas.append((
                turno.title(),
                f"Hora {numero}",
                hora(inicio),
                hora(fin),
                int(duracion)
            ))

            if numero == despues:

                filas.append((
                    turno.title(),
                    "Receso",
                    hora(fin),
                    hora(fin + receso),
                    int(receso)
                ))

        print(
            f"Configuración académica {anio}: "
            f"{len(registros)} franjas diarias de clase."
        )

        tabla(
            (
                "Jornada",
                "Franja",
                "Inicio",
                "Fin",
                "Minutos"
            ),
            filas
        )


    def elegir_jornada(self):

        h = leer_horario(self.repo)

        i = elegir(
            "Jornada",

            {
                n: etiqueta_jornada(j)
                for n, j in h.jornadas.items()
            }
        )

        return i, h.jornadas[i]


    def crear_grupo(self):

        i, jornada = self.elegir_jornada()

        grupo = Grupo(
            nombre(
                "Nombre del grupo (0 para cancelar)"
            ),
            i
        )

        self.registrar(
            f"{grupo.nombre} · {jornada.turno}",
            self.repo.crear_grupo,
            grupo
        )


    def crear_jornada(self):

        usadas = {
            j.turno
            for j in leer_horario(
                self.repo
            ).jornadas.values()
        }

        disponibles = [
            turno
            for turno in TURNOS
            if turno not in usadas
        ]

        if not disponibles:

            print(
                "Ya están registradas las dos jornadas. "
                "Puede agregarles bloques."
            )

            return

        turnos = dict(
            enumerate(disponibles, 1)
        )

        turno = turnos[
            elegir("Turno", turnos)
        ]

        j = JornadaConfig(
            turno,
            leer_hora("Inicio"),
            leer_hora("Fin", final=True),
            leer_hora("Inicio del receso")
        )

        self.registrar(
            etiqueta_jornada(j),
            self.repo.crear_jornada,
            j
        )


    def crear_bloque(self):

        i, j = self.elegir_jornada()

        bloque = Bloque(
            i,
            leer_hora("Inicio"),
            leer_hora("Fin", final=True)
        )

        self.registrar(
            f"{j.turno} · {bloque}",
            self.repo.crear_bloque,
            bloque
        )


    # ========================================================
    # 5. HISTORIAL DE VALIDACIONES
    # ========================================================

    def menu_historial(self):

        self.menu(
            "HISTORIAL DE VALIDACIONES",

            [
                (
                    "Consultar todos los lotes",
                    self.historial
                ),
                (
                    "Ver un lote y sus clases o motivos de rechazo",
                    lambda: self.historial(True)
                )
            ]
        )


    def historial(self, ampliar=False):

        with self.repo.transaccion(escritura=False):

            lotes = self.repo.listar_validaciones()

        filas = {

            v.auditoria_id: (

                v.fecha_utc.strftime(
                    "%Y-%m-%d %H:%M"
                ),

                "Aceptado"
                if v.aceptado
                else "Rechazado",

                v.cantidad
            )

            for v in lotes
        }

        if not ampliar or not lotes:

            tabla(
                (
                    "Lote",
                    "Fecha UTC",
                    "Estado",
                    "Propuestas"
                ),

                [
                    (i, *f)
                    for i, f in filas.items()
                ]
            )

            return

        i = elegir(
            "Lote · Fecha UTC",

            {
                n: f"{f[0]} · {f[1]}"
                for n, f in filas.items()
            }
        )

        lote = next(
            v for v in lotes
            if v.auditoria_id == i
        )

        if lote.errores:

            print(
                *lote.errores,
                sep="\n"
            )

        else:

            h = leer_horario(self.repo)

            with self.repo.transaccion(
                escritura=False
            ):

                clases = self.repo.listar_asignaciones(i)

            tabla(
                (
                    "Día",
                    "Horario",
                    "Grupo",
                    "Materia",
                    "Docente"
                ),

                [
                    detalle(h, a)
                    for a in clases
                ]
            )


    # ========================================================
    # 6. ARCHIVOS EXCEL Y JSON
    # ========================================================

    def menu_archivos(self):

        self.menu(
            "PDF, EXCEL Y ARCHIVOS JSON",

            [
                *(
                    [
                        (
                            "Configuración institucional",
                            self.configuracion_institucional_visual
                        )
                    ]
                    if self.sesion_rbac()["rol"] == "ADMINISTRADOR"
                    else []
                ),
                (
                    "Exportar PDF de horarios oficiales",
                    self.exportar_pdf_oficial_visual
                ),
                (
                    "Exportar Excel de horarios oficiales",
                    self.exportar_excel_oficial_visual
                ),
                (
                    "Enviar horarios oficiales por correo",
                    self.notificaciones_horarios_visual
                ),
                (
                    "Exportar horario guardado a Excel",
                    self.exportar_excel
                ),
                (
                    "Exportar horario guardado a JSON",
                    lambda: self.exportar_json(False)
                ),
                (
                    "Guardar el borrador como JSON",
                    lambda: self.exportar_json(True)
                ),
                (
                    "Importar JSON al borrador",
                    self.importar_json
                )
            ]
        )


    def exportar_excel(self):

        datos = libro_excel(
            leer_horario(self.repo)
        )

        guardar_archivo(
            datos,
            "horario",
            ".xlsx"
        )


    def exportar_json(self, borrador):

        if borrador and not self.borrador:
            raise ValueError(
                "El borrador está vacío."
            )

        clases = (
            self.borrador
            if borrador
            else ordenar(
                leer_horario(
                    self.repo
                ).asignaciones
            )
        )

        texto = json.dumps(
            [
                asdict(a)
                for a in clases
            ],
            indent=2,
            ensure_ascii=False
        )

        guardar_archivo(
            (texto + "\n").encode(),
            "borrador" if borrador else "horario",
            ".json"
        )


    def importar_json(self):

        ruta = Path(
            pedir(
                "Ruta del archivo JSON (0 para cancelar)"
            )
        ).expanduser()

        if not ruta.is_absolute():
            ruta = RAIZ / ruta

        if ruta.suffix.lower() != ".json":
            raise ValueError(
                "Indique un archivo .json."
            )

        nuevas = leer_json(ruta)

        if not nuevas:

            print(
                "El archivo no tiene clases. "
                "El borrador se conserva."
            )

            return

        if confirmar(
            f"¿Agregar {len(nuevas)} clases "
            "al borrador actual?"
        ):

            self.borrador.extend(nuevas)

            self.revisar()

            print(
                "Regrese al menú principal "
                "y elija 2 para editar o guardar."
            )

    # ============================================================
    # 4.1 B - ADMINISTRACION DE USUARIOS
    # ============================================================

    def comprobar_admin_usuarios(self, cur, bloquear=False):

        p = self.sesion_rbac_cursor(cur, bloquear=bloquear)

        if not self.permiso_rbac(p, "ADMINISTRAR_USUARIOS"):

            raise PermissionError(
                "Se requiere un administrador autenticado."
            )

        return p["id"]


    def registrar_evento_usuario(self, cur, actor, objetivo, accion):

        cur.execute("""
            INSERT INTO usuarios_eventos (
                actor_id,
                usuario_id,
                accion,
                fecha_evento
            )
            VALUES (:a, :u, :t, SYSTIMESTAMP)
        """, a=actor, u=objetivo, t=accion)


    def listar_usuarios_institucionales(self):

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                self.comprobar_admin_usuarios(cur)

                cur.execute("""
                    SELECT id,
                           usuario,
                           nombre,
                           correo,
                           rol,
                           estado,
                           docente_id,
                           debe_cambiar_clave,
                           bloqueado_hasta
                    FROM usuarios_sistema
                    ORDER BY usuario
                """)

                usuarios = cur.fetchall()

                cur.execute("""
                    SELECT id, nombre
                    FROM docentes
                    ORDER BY nombre, id
                """)

                docentes = cur.fetchall()

        return usuarios, docentes


    # ============================================================
    # CREACION Y MODIFICACION DE CUENTAS
    # ============================================================

    def guardar_usuario_institucional(
        self,
        datos,
        identificador=None,
        clave=None
    ):

        import re

        u = str(datos["usuario"]).strip().casefold()
        nombre = str(datos["nombre"]).strip()
        correo = str(datos.get("correo") or "").strip()

        rol = datos["rol"]
        estado = datos["estado"]
        docente = datos.get("docente_id")

        roles = (
            "ADMINISTRADOR",
            "JEFE_HORARIOS",
            "DIRECTOR",
            "SECRETARIO",
            "CONSEJERO",
            "DOCENTE"
        )

        if not re.fullmatch(r"[a-z0-9._@-]{3,64}", u):
            raise ValueError(
                "Usuario: 3 a 64 caracteres, sin espacios."
            )

        if not 1 <= len(nombre) <= 120:
            raise ValueError("Nombre: 1 a 120 caracteres.")

        if correo and (
            len(correo) > 254
            or not re.fullmatch(
                r"[^@\s]+@[^@\s]+\.[^@\s]+",
                correo
            )
        ):
            raise ValueError("Correo electrónico inválido.")

        if rol not in roles or estado not in ("ACTIVO", "INACTIVO"):
            raise ValueError("Rol o estado inválido.")

        if rol == "DOCENTE" and (
            type(docente) is not int or docente <= 0
        ):
            raise ValueError(
                "Vincule una cuenta docente al catálogo institucional."
            )

        if rol != "DOCENTE":
            docente = None

        h = (
            self.generar_hash_clave(clave)
            if identificador is None
            else None
        )

        conexion = self.conexion_academica()

        with self.transaccion_sensible("GUARDAR_USUARIO"):

            with conexion.cursor() as cur:

                # Evitar modificaciones administrativas concurrentes.

                cur.execute("""
                    LOCK TABLE usuarios_sistema
                    IN SHARE ROW EXCLUSIVE MODE NOWAIT
                """)

                actor = self.comprobar_admin_usuarios(cur, bloquear=True)

                if docente is not None:

                    cur.execute("""
                        SELECT id FROM docentes WHERE id = :d
                    """, d=docente)

                    if cur.fetchone() is None:
                        raise ValueError(
                            "El docente ya no existe en Oracle."
                        )

                if identificador is None:

                    cur.execute("""
                        SELECT id FROM usuarios_sistema
                        WHERE usuario = :u
                    """, u=u)

                    if cur.fetchone() is not None:
                        raise ValueError(
                            "El nombre de usuario ya existe."
                        )

                    cur.execute("""
                        INSERT INTO usuarios_sistema (
                            usuario,
                            nombre,
                            correo,
                            rol,
                            estado,
                            docente_id,
                            clave_hash,
                            debe_cambiar_clave,
                            intentos_fallidos
                        )
                        VALUES (
                            :u, :n, :c, :r, :e, :d, :h, 1, 0
                        )
                    """,
                        u=u,
                        n=nombre,
                        c=correo or None,
                        r=rol,
                        e=estado,
                        d=docente,
                        h=h
                    )

                    cur.execute("""
                        SELECT id FROM usuarios_sistema
                        WHERE usuario = :u
                    """, u=u)

                    identificador = cur.fetchone()[0]

                    accion = "CREAR"

                else:

                    cur.execute("""
                        SELECT usuario, rol, estado
                        FROM usuarios_sistema
                        WHERE id = :i
                        FOR UPDATE
                    """, i=identificador)

                    anterior = cur.fetchone()

                    if anterior is None:
                        raise ValueError("La cuenta ya no existe.")

                    if u != anterior[0]:
                        raise ValueError(
                            "No se permite cambiar el identificador de usuario."
                        )

                    if identificador == actor and (
                        rol != "ADMINISTRADOR"
                        or estado != "ACTIVO"
                    ):
                        raise PermissionError(
                            "No puede desactivar ni degradar su propia cuenta."
                        )

                    if anterior[1:] == ("ADMINISTRADOR", "ACTIVO") and (
                        rol != "ADMINISTRADOR"
                        or estado != "ACTIVO"
                    ):

                        cur.execute("""
                            SELECT COUNT(*)
                            FROM usuarios_sistema
                            WHERE rol = 'ADMINISTRADOR'
                            AND estado = 'ACTIVO'
                            AND id <> :i
                        """, i=identificador)

                        if cur.fetchone()[0] < 1:
                            raise PermissionError(
                                "Debe permanecer un administrador activo."
                            )

                    cur.execute("""
                        UPDATE usuarios_sistema
                        SET nombre = :n,
        version_sesion = CASE
            WHEN rol <> :r
            OR estado <> :e
            OR NVL(docente_id,-1) <> NVL(:d,-1)
            THEN version_sesion + 1
            ELSE version_sesion
        END,
                            correo = :c,
                            rol = :r,
                            estado = :e,
                            docente_id = :d
                        WHERE id = :i
                    """,
                        n=nombre,
                        c=correo or None,
                        r=rol,
                        e=estado,
                        d=docente,
                        i=identificador
                    )

                    accion = "MODIFICAR"

                self.registrar_evento_usuario(
                    cur,
                    actor,
                    identificador,
                    accion
                )

        return identificador


    # ============================================================
    # DESBLOQUEO Y RESTABLECIMIENTO
    # ============================================================

    def desbloquear_o_restaurar_usuario(
        self,
        identificador,
        clave=None
    ):

        h = (
            self.generar_hash_clave(clave)
            if clave is not None
            else None
        )

        conexion = self.conexion_academica()

        with self.transaccion_sensible("RESTABLECER_USUARIO"):

            with conexion.cursor() as cur:

                cur.execute("""
                    LOCK TABLE usuarios_sistema
                    IN SHARE ROW EXCLUSIVE MODE NOWAIT
                """)

                actor = self.comprobar_admin_usuarios(cur, bloquear=True)

                cur.execute("""
                    SELECT id
                    FROM usuarios_sistema
                    WHERE id = :i
                    FOR UPDATE
                """, i=identificador)

                if cur.fetchone() is None:
                    raise ValueError("Cuenta inexistente.")

                if h is not None:

                    if actor == identificador:
                        raise PermissionError(
                            "Use Cambiar mi contraseña para su propia cuenta."
                        )

                    cur.execute("""
                        UPDATE usuarios_sistema
                        SET clave_hash = :h, version_sesion = version_sesion + 1,
                            debe_cambiar_clave = 1,
                            intentos_fallidos = 0,
                            bloqueado_hasta = NULL
                        WHERE id = :i
                    """, h=h, i=identificador)

                    accion = "RESTABLECER_CLAVE"

                else:

                    cur.execute("""
                        UPDATE usuarios_sistema
                        SET intentos_fallidos = 0,
                            bloqueado_hasta = NULL
                        WHERE id = :i
                    """, i=identificador)

                    accion = "DESBLOQUEAR"

                self.registrar_evento_usuario(
                    cur,
                    actor,
                    identificador,
                    accion
                )


    def cambiar_clave_propia(self, principal, antigua, nueva):

        if nueva == antigua:
            raise ValueError(
                "La nueva contraseña debe ser diferente."
            )

        h = self.generar_hash_clave(nueva)

        conexion = self.conexion_academica()

        with self.transaccion_sensible("CAMBIO_CLAVE"):

            with conexion.cursor() as cur:

                cur.execute("""
                    SELECT usuario,
                           nombre,
                           rol,
                           clave_hash,
                           estado,
                           CASE
                               WHEN bloqueado_hasta > SYSTIMESTAMP
                               THEN 1 ELSE 0
                           END, version_sesion
                    FROM usuarios_sistema
                    WHERE id = :i
                    FOR UPDATE
                """, i=principal["id"])

                fila = cur.fetchone()

                if (
                    not fila
                    or fila[4] != "ACTIVO"
                    or fila[5]
                    or fila[0] != principal.get("usuario")
                    or fila[2] != principal.get("rol")
                    or fila[6] != principal.get("version_sesion")
                    or not self.verificar_hash_clave(antigua, fila[3])
                ):
                    raise PermissionError(
                        "La identidad o la contraseña ya no es válida."
                    )

                cur.execute("""
                    UPDATE usuarios_sistema
                    SET clave_hash = :h, version_sesion = version_sesion + 1,
                        debe_cambiar_clave = 0,
                        intentos_fallidos = 0,
                        bloqueado_hasta = NULL
                    WHERE id = :i
                """, h=h, i=principal["id"])

                self.registrar_evento_usuario(
                    cur,
                    principal["id"],
                    principal["id"],
                    "CAMBIO_CLAVE"
                )

        return dict(
            id=principal["id"],
            usuario=fila[0],
            nombre=fila[1],
            rol=fila[2],
            debe_cambiar_clave=False, version_sesion=int(fila[6])+1
        )


    def cambio_clave_ingreso_visual(self, principal, antigua):

        from tkinter import simpledialog

        nueva = simpledialog.askstring(
            "Cambiar contraseña",
            "Nueva contraseña (15 a 128 caracteres):",
            show="*",
            parent=self.ventana
        )

        if nueva is None:
            return None

        repetir = simpledialog.askstring(
            "Confirmar contraseña",
            "Repita la nueva contraseña:",
            show="*",
            parent=self.ventana
        )

        if nueva != repetir:

            self.messagebox.showwarning(
                "Contraseña",
                "Las contraseñas no coinciden.",
                parent=self.ventana
            )

            return None

        try:

            return self.cambiar_clave_propia(
                principal,
                antigua,
                nueva
            )

        except (ValueError, PermissionError) as error:

            self.messagebox.showwarning(
                "Contraseña",
                str(error),
                parent=self.ventana
            )

            return None

        except Exception:

            self.messagebox.showerror(
                "Contraseña",
                "No se completó el cambio en Oracle.",
                parent=self.ventana
            )

            return None


    def cambio_clave_ingreso_consola(self, principal, antigua):

        from getpass import getpass

        nueva = getpass(
            "Nueva contraseña (15 a 128 caracteres): "
        )

        if nueva != getpass("Confirme la nueva contraseña: "):

            print("Las contraseñas no coinciden.")
            return None

        try:

            return self.cambiar_clave_propia(
                principal,
                antigua,
                nueva
            )

        except (ValueError, PermissionError) as error:

            print(str(error))
            return None


    def cambiar_mi_clave_visual(self):

        from tkinter import simpledialog

        sesion = getattr(self, "_sesion_usuario", None)

        if not sesion:
            return

        antigua = simpledialog.askstring(
            "Cambiar mi contraseña",
            "Contraseña actual:",
            show="*",
            parent=self.ventana
        )

        if antigua is None:
            return

        try:

            self.sesion_rbac()
            principal = self.autenticar_usuario(
                sesion["usuario"],
                antigua
            )

            if (
                not principal
                or principal["id"] != sesion["id"]
                or principal["version_sesion"] != sesion["version_sesion"]
            ):

                self.messagebox.showwarning(
                    "Contraseña",
                    "Identidad no verificada.",
                    parent=self.ventana
                )

                return

            nueva_sesion = self.cambio_clave_ingreso_visual(
                principal,
                antigua
            )

            if nueva_sesion:

                if not self.habilitar_sesion_inicial(nueva_sesion):

                    self._sesion_usuario = None

                    self.ventana.destroy()
                    return

                self.messagebox.showinfo(
                    "Contraseña",
                    "Contraseña actualizada.",
                    parent=self.ventana
                )

        except Exception:

            self.messagebox.showerror(
                "Contraseña",
                "No se completó la verificación.",
                parent=self.ventana
            )


    # ============================================================
    # INTERFAZ DE ADMINISTRACION DE CUENTAS
    # ============================================================

    def gestion_usuarios_visual(self):

        from tkinter import StringVar

        ctk = self.ctk

        try:

            self.listar_usuarios_institucionales()

        except Exception:

            self.messagebox.showerror(
                "Usuarios",
                "Acceso no autorizado o migración pendiente.",
                parent=self.ventana
            )

            return

        ventana = ctk.CTkToplevel(self.ventana)

        ventana.title("AsignaDoc · Usuarios institucionales")
        ventana.geometry("850x760")
        ventana.transient(self.ventana)

        panel = ctk.CTkScrollableFrame(ventana)

        panel.pack(
            fill="both",
            expand=True,
            padx=15,
            pady=15
        )

        mapa = {}
        catalogo = {"Sin vincular": None}

        rol = StringVar(master=ventana, value="DOCENTE")
        estado = StringVar(master=ventana, value="ACTIVO")
        d_var = StringVar(master=ventana, value="Sin vincular")
        seleccion = StringVar(master=ventana, value="Nueva cuenta")

        def rotulo(t):

            ctk.CTkLabel(
                panel,
                text=t
            ).pack(
                anchor="w",
                padx=12,
                pady=(7, 2)
            )

        def entrada(t, secreto=False):

            rotulo(t)

            w = ctk.CTkEntry(
                panel,
                show="*" if secreto else ""
            )

            w.pack(fill="x", padx=12, pady=2)

            return w

        def opciones(t, var, valores):

            rotulo(t)

            w = ctk.CTkOptionMenu(
                panel,
                variable=var,
                values=valores
            )

            w.pack(fill="x", padx=12, pady=2)

            return w

        selector = opciones(
            "Cuenta",
            seleccion,
            ["Nueva cuenta"]
        )

        usuario = entrada("Usuario")
        nombre = entrada("Nombre completo")
        correo = entrada("Correo electrónico")

        opciones("Rol", rol, [
            "ADMINISTRADOR",
            "JEFE_HORARIOS",
            "DIRECTOR",
            "SECRETARIO",
            "CONSEJERO",
            "DOCENTE"
        ])

        opciones("Estado", estado, [
            "ACTIVO",
            "INACTIVO"
        ])

        docente_selector = opciones(
            "Docente vinculado",
            d_var,
            ["Sin vincular"]
        )

        clave = entrada(
            "Contraseña inicial / restablecimiento",
            True
        )

        repetir = entrada(
            "Confirmar contraseña",
            True
        )

        estado_texto = ctk.CTkLabel(
            panel,
            text="",
            wraplength=750,
            justify="left"
        )

        estado_texto.pack(
            anchor="w",
            padx=12,
            pady=10
        )

        def escribir(w, v):

            w.configure(state="normal")
            w.delete(0, "end")

            if v is not None:
                w.insert(0, str(v))

        def cargar(_=None):

            f = mapa.get(seleccion.get())

            for w in (usuario, nombre, correo, clave, repetir):
                escribir(w, "")

            if f is None:

                rol.set("DOCENTE")
                estado.set("ACTIVO")
                d_var.set("Sin vincular")

                estado_texto.configure(
                    text="Nueva cuenta. La contraseña deberá cambiarse al ingresar."
                )

            else:

                escribir(usuario, f[1])
                usuario.configure(state="disabled")

                escribir(nombre, f[2])
                escribir(correo, f[3])

                rol.set(f[4])
                estado.set(f[5])

                d_var.set(
                    next(
                        (k for k, v in catalogo.items() if v == f[6]),
                        "Sin vincular"
                    )
                )

                estado_texto.configure(
                    text=(
                        ("Cambio de contraseña pendiente. " if f[7] else "")
                        + (
                            f"Bloqueo registrado hasta: {f[8]}"
                            if f[8]
                            else "Sin bloqueo registrado."
                        )
                    )
                )

        def recargar(id_elegido=None):

            us, ds = self.listar_usuarios_institucionales()

            mapa.clear()

            mapa.update({
                f"{f[1]} · {f[4]} · {f[5]}": f
                for f in us
            })

            catalogo.clear()

            catalogo["Sin vincular"] = None

            catalogo.update({
                f"{n} · ID {i}": i
                for i, n in ds
            })

            selector.configure(
                values=["Nueva cuenta"] + list(mapa)
            )

            docente_selector.configure(
                values=list(catalogo)
            )

            seleccion.set(
                next(
                    (k for k, f in mapa.items() if f[0] == id_elegido),
                    "Nueva cuenta"
                )
            )

            cargar()

        def secreto():

            a, b = clave.get(), repetir.get()

            if a != b:
                raise ValueError(
                    "Las contraseñas no coinciden."
                )

            return a

        def operar(accion):

            f = mapa.get(seleccion.get())
            i = f[0] if f else None

            try:

                if accion == "guardar":

                    if i is not None and (
                        clave.get() or repetir.get()
                    ):
                        raise ValueError(
                            "Para cambiar una clave use Restablecer contraseña."
                        )

                    datos = dict(
                        usuario=usuario.get(),
                        nombre=nombre.get(),
                        correo=correo.get(),
                        rol=rol.get(),
                        estado=estado.get(),
                        docente_id=catalogo.get(d_var.get())
                    )

                    i = self.guardar_usuario_institucional(
                        datos,
                        i,
                        secreto() if i is None else None
                    )

                else:

                    if i is None:
                        raise ValueError(
                            "Seleccione una cuenta existente."
                        )

                    if accion == "restablecer":

                        if not self.messagebox.askyesno(
                            "Restablecer contraseña",
                            "¿Invalidar la contraseña anterior?",
                            parent=ventana
                        ):
                            return

                        self.desbloquear_o_restaurar_usuario(
                            i,
                            secreto()
                        )

                    else:

                        self.desbloquear_o_restaurar_usuario(i)

                recargar(i)

                self.messagebox.showinfo(
                    "Usuarios",
                    "Operación confirmada en Oracle.",
                    parent=ventana
                )

            except (ValueError, PermissionError) as error:

                self.messagebox.showwarning(
                    "Usuarios",
                    str(error),
                    parent=ventana
                )

            except Exception:

                self.messagebox.showerror(
                    "Usuarios",
                    "No se pudo completar la operación. Verifique Oracle.",
                    parent=ventana
                )

            finally:

                clave.delete(0, "end")
                repetir.delete(0, "end")

        selector.configure(command=cargar)

        for t, a in (
            ("Guardar cuenta", "guardar"),
            ("Restablecer contraseña", "restablecer"),
            ("Desbloquear cuenta", "desbloquear")
        ):

            ctk.CTkButton(
                panel,
                text=t,
                command=lambda x=a: operar(x)
            ).pack(
                fill="x",
                padx=12,
                pady=4
            )

        ctk.CTkButton(
            panel,
            text="Cerrar",
            command=ventana.destroy
        ).pack(pady=10)

        try:

            recargar()

        except Exception:

            ventana.destroy()

            self.messagebox.showerror(
                "Usuarios",
                "No se pudieron cargar las cuentas.",
                parent=self.ventana
            )

    # ============================================================
    # 4.2 A - CONTROL DE ACCESO POR ROLES
    # ============================================================

    def sesion_rbac_cursor(self, cur, bloquear=False):

        s = getattr(self, "_sesion_usuario", None)

        if not s:
            raise PermissionError(
                "Inicie sesión nuevamente."
            )

        cur.execute("""
            SELECT id,
                   usuario,
                   nombre,
                   rol,
                   estado,
                   debe_cambiar_clave,
                   docente_id,
                   version_sesion
            FROM usuarios_sistema
            WHERE id = :i
        """ + (" FOR UPDATE" if bloquear else ""), i=s["id"])

        f = cur.fetchone()

        roles = (
            "ADMINISTRADOR",
            "JEFE_HORARIOS",
            "DIRECTOR",
            "SECRETARIO",
            "CONSEJERO",
            "DOCENTE"
        )

        if (
            not f
            or f[4] != "ACTIVO"
            or f[5] != 0
            or f[3] not in roles
            or f[1] != s["usuario"]
            or f[3] != s["rol"]
            or f[7] != s.get("version_sesion")
            or (
                "docente_id" in s
                and f[6] != s["docente_id"]
            )
        ):

            raise PermissionError(
                "Sesión revocada. Cierre el sistema "
                "y vuelva a ingresar."
            )

        if f[3] == "DOCENTE" and f[6] is None:
            raise PermissionError(
                "La cuenta docente no está vinculada."
            )

        return dict(
            id=f[0],
            usuario=f[1],
            nombre=f[2],
            rol=f[3],
            debe_cambiar_clave=False,
            docente_id=f[6],
            version_sesion=f[7]
        )


    def sesion_rbac(self):

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                return self.sesion_rbac_cursor(cur)


    def permiso_rbac(self, principal, accion):

        rol = principal["rol"]

        if accion == "CONSULTAR_PUBLICADOS":

            return rol in (
                "ADMINISTRADOR",
                "JEFE_HORARIOS",
                "DIRECTOR",
                "SECRETARIO",
                "CONSEJERO",
                "DOCENTE"
            )

        if accion in ("ADMINISTRAR_USUARIOS", "CONSULTAR_AUDITORIA", "CONFIGURAR_INSTITUCION"):

            return rol == "ADMINISTRADOR"

        if accion in (
            "GESTION_ACADEMICA",
            "ENVIAR_HORARIOS",
            "SOLICITAR_REVISION",
            "APROBAR_HORARIO",
            "RECHAZAR_HORARIO",
            "PUBLICAR_HORARIO"
        ):

            return rol in (
                "ADMINISTRADOR",
                "JEFE_HORARIOS"
            )

        return False


    def autorizar_accion_horario(self, accion):

        try:

            p = self.sesion_rbac()

            if self.permiso_rbac(p, accion):
                return int(p["id"])

        except PermissionError:
            pass

        self.auditar_denegacion("ACCION_HORARIO")

        return None


    def comprobar_publicacion_autorizada(
        self,
        cur,
        actor,
        accion
    ):

        p = self.sesion_rbac_cursor(
            cur,
            bloquear=True
        )

        if (
            p["id"] != actor
            or not self.permiso_rbac(p, accion)
        ):
            raise PermissionError(
                "Permiso de publicación revocado."
            )


    def permitir_gestion_academica(self):

        try:

            if not self.permiso_rbac(
                self.sesion_rbac(),
                "GESTION_ACADEMICA"
            ):
                raise PermissionError(
                    "Este perfil es de solo consulta."
                )

            return True

        except Exception as error:

            if isinstance(error, PermissionError):
                self.auditar_denegacion("GESTION_ACADEMICA")

            if hasattr(self, "ventana"):

                self.messagebox.showerror(
                    "Permisos",
                    str(error),
                    parent=self.ventana
                )

            else:

                print("Acceso académico no autorizado.")

            return False


    def ejecutar_administracion_autorizada(self, accion):

        if self.permitir_gestion_academica():
            return accion()


    # ============================================================
    # CONSULTA DE HORARIOS OFICIALES
    # ============================================================

    def listar_publicaciones_rbac(self):

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                p = self.sesion_rbac_cursor(cur)

                if not self.permiso_rbac(
                    p,
                    "CONSULTAR_PUBLICADOS"
                ):
                    raise PermissionError(
                        "Consulta no autorizada."
                    )

                cur.execute("""
                    SELECT h.id,
                           p.anio,
                           h.version
                    FROM horarios_generados h
                    JOIN periodos_academicos p
                        ON p.id = h.periodo_id
                    WHERE h.estado = 'PUBLICADO'
                    ORDER BY p.anio DESC,
                             h.version DESC
                """)

                return cur.fetchall()


    def consultar_publicacion_rbac(self, identificador):

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                p = self.sesion_rbac_cursor(cur)

                if not self.permiso_rbac(
                    p,
                    "CONSULTAR_PUBLICADOS"
                ):
                    raise PermissionError(
                        "Consulta no autorizada."
                    )

                cur.execute("""
                    SELECT id
                    FROM horarios_generados
                    WHERE id = :i
                    AND estado = 'PUBLICADO'
                """, i=identificador)

                if cur.fetchone() is None:

                    raise PermissionError(
                        "La versión no está publicada."
                    )

                v = self.leer_version_publicacion(
                    cur,
                    identificador
                )

                if v["estado"] != "PUBLICADO":

                    raise PermissionError(
                        "La publicación ha cambiado."
                    )

        entrada = v["entrada"]

        G, D, E, M = (
            entrada[k]
            for k in (
                "grupos",
                "docentes",
                "espacios",
                "materias"
            )
        )

        filas = []

        for f in v["filas"]:

            for materia_id, docente_id, espacio_id in zip(
                f["materia_ids"],
                f["docente_ids"],
                f["espacio_ids"]
            ):

                # Los docentes reciben exclusivamente sus asignaciones.

                if (
                    p["rol"] == "DOCENTE"
                    and docente_id != p["docente_id"]
                ):
                    continue

                filas.append(
                    dict(
                        dia=f["dia"],
                        jornada_id=f["jornada_id"],
                        grupo_id=f["grupo_id"],
                        docente_id=docente_id,
                        franja_inicio=f["franja_inicio"],
                        duracion=f["duracion"],
                        inicio=f["inicio_min"],
                        fin=f["fin_min"],
                        turno=G[f["grupo_id"]]["turno"],
                        grupo=G[f["grupo_id"]]["nombre"],
                        materia=M.get(materia_id, str(materia_id)),
                        docente=D[docente_id]["nombre"],
                        espacio=E[espacio_id]["nombre"]
                    )
                )

        filas.sort(
            key=lambda f: (
                f["dia"],
                f["inicio"],
                f["grupo"],
                f["docente"]
            )
        )

        return dict(
            anio=entrada["anio"],
            version=v["version"],
            periodo_id=v["periodo_id"],
            huella=v["huella_propuesta"],
            rol=p["rol"],
            usuario_id=p["id"],
            docente_id=p["docente_id"],
            version_sesion=p["version_sesion"],
            franjas=entrada["franjas"],
            filas=filas
        )


    # ============================================================
    # INTERFAZ INSTITUCIONAL DE SOLO CONSULTA
    # ============================================================

    def iniciar_consulta_rbac_visual(self):

        from tkinter import StringVar

        ctk = self.ctk

        panel = ctk.CTkFrame(
            self.ventana,
            fg_color=self.colores["fondo"]
        )

        panel.grid(
            row=0,
            column=0,
            columnspan=2,
            sticky="nsew"
        )

        p = self.sesion_rbac()

        ctk.CTkLabel(
            panel,
            text="AsignaDoc · Horarios oficiales",
            font=("Arial", 26, "bold")
        ).pack(
            anchor="w",
            padx=25,
            pady=(20, 4)
        )

        ctk.CTkLabel(
            panel,
            text=(
                p["nombre"]
                + " · "
                + p["rol"]
                + " · Solo consulta"
            )
        ).pack(
            anchor="w",
            padx=25,
            pady=(0, 12)
        )

        controles = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        controles.pack(
            fill="x",
            padx=25,
            pady=5
        )

        mapa = {}

        seleccion = StringVar(
            master=self.ventana,
            value="Sin publicaciones"
        )

        selector = ctk.CTkOptionMenu(
            controles,
            variable=seleccion,
            values=["Sin publicaciones"]
        )

        selector.pack(
            side="left",
            padx=5
        )

        buscar = ctk.CTkEntry(
            controles,
            placeholder_text=(
                "Buscar sección, materia, docente o espacio"
            )
        )

        buscar.pack(
            side="left",
            fill="x",
            expand=True,
            padx=5
        )

        reporte = ctk.CTkTextbox(
            panel,
            wrap="word",
            font=("Arial", 14)
        )

        reporte.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=10
        )

        reporte.configure(state="disabled")

        def mostrar(texto):

            reporte.configure(state="normal")
            reporte.delete("1.0", "end")
            reporte.insert("1.0", texto)
            reporte.configure(state="disabled")

        def hora(n):

            return f"{int(n)//60:02d}:{int(n)%60:02d}"

        def dibujar(_=None):

            mostrar("")

            i = mapa.get(seleccion.get())

            try:

                if i is None:

                    self.sesion_rbac()

                    mostrar(
                        "Todavía no hay horarios oficiales publicados."
                    )

                    return

                v = self.consultar_publicacion_rbac(i)

                termino = buscar.get().strip().casefold()

                filas = [
                    f for f in v["filas"]
                    if termino in " ".join(
                        str(f[k])
                        for k in (
                            "turno",
                            "grupo",
                            "materia",
                            "docente",
                            "espacio"
                        )
                    ).casefold()
                ]

                lineas = [
                    f"Periodo {v['anio']} · "
                    f"Versión {v['version']} · PUBLICADO",
                    ""
                ]

                for dia in sorted(DIAS):

                    lineas.append(DIAS[dia].upper())

                    for f in filas:

                        if f["dia"] == dia:

                            lineas.append(
                                f"{hora(f['inicio'])}–"
                                f"{hora(f['fin'])} | "
                                f"{f['turno']} | "
                                f"{f['grupo']} | "
                                f"{f['materia']} | "
                                f"{f['docente']} | "
                                f"{f['espacio']}"
                            )

                    lineas.append("")

                if not filas:

                    lineas.append(
                        "No hay asignaciones para esta consulta."
                    )

                mostrar(chr(10).join(lineas))

            except Exception as error:

                mostrar(
                    "Consulta no disponible: "
                    + str(error)
                )

        def recargar():

            mostrar("")

            try:

                registros = self.listar_publicaciones_rbac()

                mapa.clear()

                mapa.update({
                    f"{anio} · v{version}": i
                    for i, anio, version in registros
                })

                valores = list(mapa) or ["Sin publicaciones"]

                selector.configure(values=valores)

                if seleccion.get() not in valores:
                    seleccion.set(valores[0])

                dibujar()

            except Exception as error:

                mapa.clear()

                selector.configure(
                    values=["Sin publicaciones"]
                )

                seleccion.set("Sin publicaciones")

                mostrar(
                    "Consulta no disponible: "
                    + str(error)
                )

        selector.configure(command=dibujar)

        buscar.bind("<Return>", dibujar)

        ctk.CTkButton(
            controles,
            text="Consultar",
            command=dibujar
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            controles,
            text="Actualizar",
            command=recargar
        ).pack(side="left", padx=5)

        pie = ctk.CTkFrame(
            panel,
            fg_color="transparent"
        )

        pie.pack(
            fill="x",
            padx=25,
            pady=(0, 12)
        )

        ctk.CTkButton(
            pie,
            text="Cambiar mi contraseña",
            command=self.cambiar_mi_clave_visual
        ).pack(side="left")

        ctk.CTkButton(
            pie,
            text="Exportar PDF oficial",
            command=lambda: self.exportar_pdf_oficial_visual(
                mapa.get(seleccion.get())
            )
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            pie,
            text="Exportar Excel oficial",
            command=lambda: self.exportar_excel_oficial_visual(
                mapa.get(seleccion.get())
            )
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            pie,
            text="Cerrar sesión",
            command=self.ventana.destroy
        ).pack(side="right")

        self.ventana.protocol(
            "WM_DELETE_WINDOW",
            self.ventana.destroy
        )

        recargar()

        try:

            self.ventana.mainloop()

        finally:

            self._sesion_usuario = None



    # ============================================================
    # 4.2 B - AUDITORIA Y REVALIDACION DE PERMISOS
    # ============================================================

    def registrar_auditoria_seguridad(
        self,
        cur,
        modulo,
        accion,
        resultado,
        actor=None,
        objetivo=None,
        periodo=None
    ):

        # Registrar únicamente información operativa.
        # Nunca contraseñas, hashes ni credenciales.

        cur.execute("""
            INSERT INTO auditoria_seguridad (
                modulo,
                accion,
                resultado,
                actor_id,
                objetivo_id,
                periodo_id,
                fecha_evento
            )
            VALUES (
                :m, :a, :r, :u, :o, :p, SYSTIMESTAMP
            )
        """,
            m=modulo,
            a=accion,
            r=resultado,
            u=actor,
            o=objetivo,
            p=periodo
        )


    def auditoria_independiente(
        self,
        modulo,
        accion,
        resultado,
        actor=None,
        objetivo=None,
        periodo=None
    ):

        # Utilizar fuera de una transacción existente.

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=True):

            with conexion.cursor() as cur:

                self.registrar_auditoria_seguridad(
                    cur,
                    modulo,
                    accion,
                    resultado,
                    actor,
                    objetivo,
                    periodo
                )


    def auditar_denegacion(self, accion):

        s = getattr(
            self, "_sesion_usuario", None
        ) or {}

        try:

            self.auditoria_independiente(
                "ACCESO",
                accion,
                "DENEGADO",
                objetivo=s.get("id")
            )

        except Exception:

            # La falta de auditoría nunca concede permiso.

            print(
                "Aviso: no se pudo registrar el acceso denegado.",
                file=sys.stderr
            )


    def transaccion_sensible(self, accion):

        from contextlib import contextmanager

        @contextmanager
        def ejecutar():

            try:

                with self.repo.transaccion(escritura=True):

                    yield

            except PermissionError:

                self.auditar_denegacion(accion)

                raise

        return ejecutar()


    def transaccion_academica_auditada(
        self,
        accion,
        objetivo=None,
        periodo=None
    ):

        from contextlib import contextmanager

        @contextmanager
        def ejecutar():

            conexion = self.conexion_academica()

            try:

                with self.repo.transaccion(escritura=True):

                    with conexion.cursor() as cur:

                        p = self.sesion_rbac_cursor(
                            cur,
                            bloquear=True
                        )

                        if not self.permiso_rbac(
                            p,
                            "GESTION_ACADEMICA"
                        ):

                            raise PermissionError(
                                "Operación académica no autorizada."
                            )

                        evento = dict(
                            actor=p["id"],
                            objetivo=objetivo,
                            periodo=periodo,
                            resultado="OK"
                        )

                        yield evento

                        self.registrar_auditoria_seguridad(
                            cur,
                            "ACADEMICA",
                            accion,
                            evento["resultado"],
                            p["id"],
                            evento["objetivo"],
                            evento["periodo"]
                        )

            except PermissionError:

                # La operación ya fue revertida antes de registrar
                # la denegación en otra transacción.

                self.auditar_denegacion(accion)

                raise

        return ejecutar()


    # ============================================================
    # 7. CONSULTA UNIFICADA DE AUDITORIA
    # ============================================================

    def listar_auditoria_seguridad(self):

        conexion = self.conexion_academica()

        try:

            with self.repo.transaccion(escritura=False):

                with conexion.cursor() as cur:

                    p = self.sesion_rbac_cursor(cur)

                    if not self.permiso_rbac(
                        p,
                        "CONSULTAR_AUDITORIA"
                    ):

                        raise PermissionError(
                            "Consulta exclusiva del administrador."
                        )

                    # Conservar los historiales ya diseñados.

                    cur.execute("""
                        SELECT
                            fecha,
                            modulo,
                            actor_id,
                            objetivo_id,
                            periodo_id,
                            accion,
                            resultado
                        FROM (

                            SELECT
                                CAST(fecha_evento AS TIMESTAMP)
                                    AS fecha,
                                modulo,
                                actor_id,
                                objetivo_id,
                                periodo_id,
                                accion,
                                resultado
                            FROM auditoria_seguridad

                            UNION ALL

                            SELECT
                                CAST(fecha_evento AS TIMESTAMP),
                                'USUARIOS',
                                actor_id,
                                usuario_id,
                                CAST(NULL AS NUMBER),
                                accion,
                                'OK'
                            FROM usuarios_eventos

                            UNION ALL

                            SELECT
                                CAST(fecha_evento AS TIMESTAMP),
                                'HORARIOS',
                                actor_id,
                                horario_id,
                                CAST(NULL AS NUMBER),
                                estado_anterior || ' > ' || estado_nuevo,
                                'OK'
                            FROM horario_eventos

                        )
                        ORDER BY fecha DESC
                        FETCH FIRST 300 ROWS ONLY
                    """)

                    return cur.fetchall()

        except PermissionError:

            self.auditar_denegacion(
                "CONSULTAR_AUDITORIA"
            )

            raise


    # ============================================================
    # 8. PANEL VISUAL DE AUDITORIA
    # ============================================================

    def auditoria_seguridad_visual(self):

        try:

            filas = self.listar_auditoria_seguridad()

        except Exception:

            self.messagebox.showerror(
                "Auditoría",
                "Consulta no disponible. Verifique permisos "
                "y migraciones de Oracle.",
                parent=self.ventana
            )

            return

        self.encabezado_visual(
            "Auditoría institucional",
            "Últimos 300 eventos de acceso, gestión académica, "
            "usuarios y horarios."
        )

        self.ctk.CTkButton(
            self.area,
            text="Actualizar auditoría",
            command=self.auditoria_seguridad_visual,
            fg_color=self.colores["verde"]
        ).pack(
            anchor="w",
            padx=25,
            pady=10
        )

        self.tabla_visual(
            (
                "Fecha",
                "Módulo",
                "Actor ID",
                "Objeto ID",
                "Periodo ID",
                "Acción",
                "Resultado"
            ),
            [
                tuple(
                    "" if x is None else x
                    for x in fila
                )
                for fila in filas
            ]
        )



    # ============================================================
    # 4.3 - EXPORTACION PDF DE HORARIOS OFICIALES
    # ============================================================

    def opciones_pdf_oficial(self, v, tipo):

        if v["rol"] == "DOCENTE" and tipo != "DOCENTE":
            return {}

        opciones = {}

        for f in v["filas"]:

            if tipo == "DOCENTE":

                i = f["docente_id"]

                if (
                    v["rol"] == "DOCENTE"
                    and i != v["docente_id"]
                ):
                    continue

                opciones[i] = f["docente"]

            elif tipo == "GRUPO":

                opciones[f["grupo_id"]] = (
                    f["grupo"] + " · " + f["turno"]
                )

            elif tipo in (
                "DOCENTES_JORNADA",
                "GRUPOS_JORNADA"
            ):

                opciones[f["jornada_id"]] = f["turno"]

        return opciones


    # ============================================================
    # ORGANIZACION DE REPORTES
    # ============================================================

    def paginas_pdf_oficial(self, v, tipo, objetivo):

        opciones = self.opciones_pdf_oficial(v, tipo)

        if objetivo not in opciones:

            raise PermissionError(
                "Selección sin asignaciones autorizadas."
            )

        por_docente = tipo in (
            "DOCENTE", "DOCENTES_JORNADA"
        )

        campo = (
            "docente_id" if por_docente else "grupo_id"
        )

        paginas = {}

        for f in v["filas"]:

            if (
                v["rol"] == "DOCENTE"
                and f["docente_id"] != v["docente_id"]
            ):
                continue

            if (
                tipo in ("DOCENTE", "GRUPO")
                and f[campo] != objetivo
            ):
                continue

            if (
                tipo in (
                    "DOCENTES_JORNADA",
                    "GRUPOS_JORNADA"
                )
                and f["jornada_id"] != objetivo
            ):
                continue

            k = (f[campo], f["jornada_id"])

            paginas.setdefault(
                k,
                dict(
                    nombre=(
                        f["docente"]
                        if por_docente else f["grupo"]
                    ),
                    turno=f["turno"],
                    jornada_id=f["jornada_id"],
                    por_docente=por_docente,
                    filas=[]
                )
            )["filas"].append(f)

        if not paginas:
            raise ValueError("No hay asignaciones que exportar.")

        return sorted(
            paginas.values(),
            key=lambda x: (
                x["nombre"].casefold(),
                x["turno"]
            )
        )


    # ============================================================
    # GENERACION DEL DOCUMENTO INSTITUCIONAL
    # ============================================================

    def construir_pdf_oficial(
        self,
        v,
        tipo,
        objetivo,
        logo=None,
        configuracion=None
    ):

        from io import BytesIO
        from xml.sax.saxutils import escape
        from zoneinfo import ZoneInfo
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter, landscape
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Table,
            TableStyle,
            PageBreak
        )

        paginas = self.paginas_pdf_oficial(
            v, tipo, objetivo
        )

        from reportlab.lib.utils import ImageReader

        cfg = (
            configuracion
            if configuracion is not None
            else self.leer_configuracion_institucional()
        )

        logo = (
            ImageReader(BytesIO(cfg["logo_png"]))
            if cfg["logo_png"]
            else None
        )

        salida = BytesIO()

        ancho, alto = landscape(letter)

        fecha = datetime.now(
            ZoneInfo("America/Tegucigalpa")
        ).strftime("%d/%m/%Y %H:%M")

        documento = SimpleDocTemplate(
            salida,
            pagesize=(ancho, alto),
            leftMargin=30,
            rightMargin=30,
            topMargin=66,
            bottomMargin=76,
            title=f"AsignaDoc - Horarios oficiales {v['anio']}",
            author=cfg["nombre"]
        )

        azul = colors.HexColor("#15334C")
        verde = colors.HexColor("#087F79")
        gris = colors.HexColor("#64748B")

        titulo = ParagraphStyle(
            "TituloHorario",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=19,
            textColor=azul
        )

        texto = ParagraphStyle(
            "CeldaHorario",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=azul,
            splitLongWords=True
        )

        cabecera = ParagraphStyle(
            "CabeceraHorario",
            parent=texto,
            fontName="Helvetica-Bold",
            textColor=colors.white,
            alignment=1
        )

        def seguro(x):
            return escape(" ".join(str(x).split()))

        def hora(n):
            return f"{int(n)//60:02d}:{int(n)%60:02d}"


        # ENCABEZADO Y PIE INSTITUCIONAL

        def pie(c, doc):

            c.saveState()

            c.setFillColor(azul)

            c.rect(
                0, alto-49, ancho, 49,
                stroke=0,
                fill=1
            )

            x = 30

            if logo:

                c.drawImage(
                    logo,
                    30,
                    alto-44,
                    width=37,
                    height=37,
                    preserveAspectRatio=True,
                    anchor="c",
                    mask="auto"
                )

                x = 77

            c.setFillColor(colors.white)

            nombre = cfg["nombre"].upper()

            medida = c.stringWidth(
                nombre, "Helvetica-Bold", 13
            )

            c.setFont(
                "Helvetica-Bold",
                min(13, 13*(ancho-x-30)/max(1, medida))
            )

            c.drawString(
                x,
                alto-21,
                nombre
            )

            c.setFont("Helvetica", 9)

            c.drawString(
                x,
                alto-36,
                f"AsignaDoc 2.0 | Año lectivo {v['anio']} "
                f"| Versión {v['version']} | PUBLICADO"
            )

            c.setStrokeColor(gris)
            c.setFillColor(azul)
            c.setFont("Helvetica", 8)

            for x, cargo, firma in (
                (100, "Dirección", cfg["firma_direccion"]),
                (ancho-280, "Secretaría", cfg["firma_secretaria"])
            ):

                medida = c.stringWidth(
                    firma, "Helvetica", 8
                )

                c.setFont(
                    "Helvetica",
                    min(8, 8*180/max(1, medida))
                )

                c.drawCentredString(
                    x+90, 43, firma
                )

                c.setFont("Helvetica", 8)

                c.line(x, 35, x+180, 35)

                c.drawCentredString(
                    x+90, 23, cargo
                )

            c.setFillColor(gris)

            pie_texto = (
                f"Generado: {fecha} · "
                f"{cfg['ciudad']}, {cfg['pais']} "
                "(hora de Honduras)"
            )

            medida = c.stringWidth(
                pie_texto, "Helvetica", 8
            )

            c.setFont(
                "Helvetica",
                min(8, 8*(ancho-130)/max(1, medida))
            )

            c.drawString(30, 8, pie_texto)

            c.setFont("Helvetica", 8)

            c.drawRightString(
                ancho-30,
                8,
                f"Página {doc.page}"
            )

            c.restoreState()


        # ========================================================
        # CONSTRUCCION DE CUADRICULAS SEMANALES
        # ========================================================

        historia = []

        for indice, pagina in enumerate(paginas):

            if indice:
                historia.append(PageBreak())

            j = pagina["jornada_id"]

            franjas = sorted(
                (n, ini, fin)
                for (jj, n), (ini, fin, _)
                in v["franjas"].items()
                if jj == j
            )

            if not franjas:

                raise RuntimeError(
                    "La instantánea no contiene las franjas."
                )

            celdas = {}

            for f in pagina["filas"]:

                for n in range(
                    f["franja_inicio"],
                    f["franja_inicio"] + f["duracion"]
                ):

                    celdas.setdefault(
                        (f["dia"], n), []
                    ).append(f)

            if any(
                d not in DIAS
                or n not in {x[0] for x in franjas}
                for d, n in celdas
            ):

                raise RuntimeError(
                    "Bloque con franjas inconsistentes."
                )

            tabla = [

                [
                    Paragraph(
                        seguro(pagina["nombre"]),
                        titulo
                    )
                ] + [""] * len(DIAS),

                [
                    Paragraph(
                        seguro(pagina["turno"])
                        + " · "
                        + str(len(celdas))
                        + " horas clase semanales en esta jornada",
                        texto
                    )
                ] + [""] * len(DIAS),

                [
                    Paragraph("Franja", cabecera)
                ] + [
                    Paragraph(
                        seguro(DIAS[d]),
                        cabecera
                    )
                    for d in sorted(DIAS)
                ]

            ]

            pausas = []
            indices = {}
            fin_anterior = None

            for n, ini, fin in franjas:

                # Insertar el recreo según los datos históricos.

                if (
                    fin_anterior is not None
                    and ini > fin_anterior
                ):

                    pausas.append(len(tabla))

                    tabla.append(
                        [
                            Paragraph(
                                f"{hora(fin_anterior)} – {hora(ini)}",
                                texto
                            ),
                            Paragraph(
                                "Pausa / receso",
                                texto
                            )
                        ] + [""] * (len(DIAS)-1)
                    )

                indices[n] = len(tabla)

                fila = [

                    Paragraph(
                        f"<b>{n}.ª hora</b><br/>"
                        f"{hora(ini)} – {hora(fin)}",
                        texto
                    )

                ]

                for d in sorted(DIAS):

                    entradas = []

                    for f in celdas.get((d, n), []):

                        responsable = (
                            f["grupo"]
                            if pagina["por_docente"]
                            else f["docente"]
                        )

                        entradas.append(
                            "<b>"
                            + seguro(f["materia"])
                            + "</b><br/>"
                            + seguro(responsable)
                            + "<br/>"
                            + seguro(f["espacio"])
                        )

                    fila.append(

                        Paragraph(
                            "<br/><br/>".join(entradas)
                            or "—",
                            texto
                        )

                    )

                tabla.append(fila)

                fin_anterior = fin


            # ====================================================
            # UNION VISUAL DE BLOQUES CONTINUOS
            # ====================================================

            spans = []

            for columna, d in enumerate(
                sorted(DIAS), 1
            ):

                comienzo = None
                previo = None
                fin_previo = None

                for n, ini, fin in franjas:

                    r = indices[n]

                    actuales = celdas.get(
                        (d, n), []
                    )

                    if (
                        actuales
                        and actuales == previo
                        and ini == fin_previo
                        and comienzo is not None
                    ):

                        tabla[r][columna] = ""

                        spans.append(
                            (columna, comienzo, r)
                        )

                    else:

                        comienzo = r

                    previo = actuales
                    fin_previo = fin

            uniones = {}

            for col, inicio, fin in spans:

                uniones[col, inicio] = fin


            # ====================================================
            # FORMATO VISUAL
            # ====================================================

            contenido = documento.width - 12

            t = Table(
                tabla,
                colWidths=[84] + [
                    (contenido-84)/len(DIAS)
                ] * len(DIAS),
                repeatRows=3,
                hAlign="LEFT"
            )

            reglas = [

                ("SPAN", (0,0), (-1,0)),

                ("SPAN", (0,1), (-1,1)),

                ("BACKGROUND", (0,2), (-1,2), verde),

                ("VALIGN", (0,0), (-1,-1), "TOP"),

                (
                    "GRID",
                    (0,0),
                    (-1,-1),
                    .35,
                    colors.HexColor("#DCE5E8")
                ),

                ("TOPPADDING", (0,0), (-1,-1), 4),

                ("BOTTOMPADDING", (0,0), (-1,-1), 4),

                (
                    "BACKGROUND",
                    (0,3),
                    (0,-1),
                    colors.HexColor("#F4F7F8")
                )

            ]

            for r in pausas:

                reglas.extend([

                    ("SPAN", (1,r), (-1,r)),

                    (
                        "BACKGROUND",
                        (0,r),
                        (-1,r),
                        colors.HexColor("#E7F0EE")
                    )

                ])

            for (col, inicio), fin in uniones.items():

                reglas.append(
                    ("SPAN", (col,inicio), (col,fin))
                )

            t.setStyle(TableStyle(reglas))

            historia.append(t)

        documento.build(
            historia,
            onFirstPage=pie,
            onLaterPages=pie
        )

        return salida.getvalue()


    # ============================================================
    # EMISION PROTEGIDA Y GUARDADO DEL PDF
    # ============================================================

    def guardar_pdf_oficial(
        self, identificador, tipo, objetivo, destino
    ):

        return self.guardar_documento_oficial(
            identificador, tipo, objetivo, destino, "PDF"
        )

    def guardar_excel_oficial(
        self, identificador, tipo, objetivo, destino
    ):

        return self.guardar_documento_oficial(
            identificador, tipo, objetivo, destino, "EXCEL"
        )

    def guardar_documento_oficial(
        self, identificador, tipo, objetivo, destino, formato
    ):

        import os

        from pathlib import Path
        from tempfile import NamedTemporaryFile

        # Leer nuevamente la publicación desde Oracle.

        v = self.consultar_publicacion_rbac(
            identificador
        )

        if formato == "PDF":

            datos = self.construir_pdf_oficial(
                v, tipo, objetivo
            )

            extension = ".pdf"

        elif formato == "EXCEL":

            datos = self.construir_excel_oficial(
                v, tipo, objetivo
            )

            extension = ".xlsx"

        else:

            raise ValueError("Formato no autorizado.")

        ruta = Path(destino)

        if ruta.suffix.lower() != extension:

            raise ValueError(
                "Extensión de archivo incorrecta."
            )

        conexion = self.conexion_academica()

        # Revalidar autorización antes de emitir el archivo.

        with self.repo.transaccion(escritura=True):

            with conexion.cursor() as cur:

                p = self.sesion_rbac_cursor(
                    cur,
                    bloquear=True
                )

                if (
                    p["id"] != v["usuario_id"]
                    or p["version_sesion"] != v["version_sesion"]
                    or p["rol"] != v["rol"]
                    or p["docente_id"] != v["docente_id"]
                    or not self.permiso_rbac(
                        p,
                        "CONSULTAR_PUBLICADOS"
                    )
                ):

                    raise PermissionError(
                        "La sesión cambió."
                    )

                cur.execute("""

                    SELECT huella_propuesta
                    FROM horarios_generados
                    WHERE id = :i
                    AND estado = 'PUBLICADO'
                    FOR UPDATE

                """, i=identificador)

                fila = cur.fetchone()

                if not fila or fila[0] != v["huella"]:

                    raise RuntimeError(
                        "La publicación ya no está vigente."
                    )

                self.registrar_auditoria_seguridad(
                    cur,
                    "ACADEMICA",
                    "AUTORIZAR_" + formato + "_" + tipo,
                    "OK",
                    actor=p["id"],
                    objetivo=identificador,
                    periodo=v["periodo_id"]
                )

        # Guardado seguro: no dejar un PDF incompleto.

        temporal = None

        try:

            with NamedTemporaryFile(
                dir=ruta.parent,
                suffix=".tmp",
                delete=False
            ) as f:

                temporal = Path(f.name)

                f.write(datos)

            temporal.replace(ruta)

        finally:

            if temporal is not None and temporal.exists():

                temporal.unlink()

        return ruta


    # ============================================================
    # INTERFAZ VISUAL DE EXPORTACION
    # ============================================================

    def exportar_pdf_oficial_visual(
        self, identificador=None
    ):

        return self.exportar_documento_oficial_visual(
            identificador, "PDF"
        )

    def exportar_excel_oficial_visual(
        self, identificador=None
    ):

        return self.exportar_documento_oficial_visual(
            identificador, "EXCEL"
        )

    def exportar_documento_oficial_visual(
        self, identificador=None, formato="PDF"
    ):

        from tkinter import filedialog, StringVar

        if formato not in ("PDF", "EXCEL"):

            raise ValueError("Formato no autorizado.")

        extension = (
            ".pdf" if formato == "PDF" else ".xlsx"
        )

        etiqueta_formato = (
            "PDF" if formato == "PDF" else "Excel"
        )

        if not hasattr(self, "ventana"):

            print(
                "Use la interfaz gráfica para exportar un horario oficial."
            )

            return

        try:

            if formato == "PDF":

                import reportlab

            else:

                import openpyxl

            p = self.sesion_rbac()

            publicaciones = self.listar_publicaciones_rbac()

            if not publicaciones:

                self.messagebox.showinfo(
                    etiqueta_formato,
                    "Todavía no hay horarios oficiales publicados.",
                    parent=self.ventana
                )

                return

        except ImportError:

            self.messagebox.showerror(
                etiqueta_formato,
                "Instale la dependencia de exportación correspondiente.",
                parent=self.ventana
            )

            return

        except Exception:

            self.messagebox.showerror(
                etiqueta_formato,
                "No se pudo consultar Oracle o validar la sesión.",
                parent=self.ventana
            )

            return

        ctk = self.ctk

        w = ctk.CTkToplevel(self.ventana)

        w.title("Exportar horario oficial en " + etiqueta_formato)
        w.geometry("590x385")
        w.transient(self.ventana)

        versiones = {

            f"{anio} · versión {version} · ID {i}": i

            for i, anio, version in publicaciones

        }

        inicial = next(
            (
                k for k, i in versiones.items()
                if i == identificador
            ),
            next(iter(versiones))
        )

        modos = {
            "Por docente": "DOCENTE"
        }

        if p["rol"] != "DOCENTE":

            modos.update({

                "Por curso o sección":
                    "GRUPO",

                "Todos los docentes de una jornada":
                    "DOCENTES_JORNADA",

                "Todos los cursos de una jornada":
                    "GRUPOS_JORNADA"

            })

        sv = StringVar(master=w, value=inicial)

        sm = StringVar(
            master=w,
            value=next(iter(modos))
        )

        so = StringVar(master=w, value="")

        opciones = {}

        def etiqueta(t):

            ctk.CTkLabel(
                w,
                text=t
            ).pack(
                anchor="w",
                padx=22,
                pady=(12,2)
            )

        etiqueta("Versión oficial")

        ctk.CTkOptionMenu(
            w,
            variable=sv,
            values=list(versiones),
            command=lambda _: recargar()
        ).pack(fill="x", padx=22)

        etiqueta("Tipo de reporte")

        ctk.CTkOptionMenu(
            w,
            variable=sm,
            values=list(modos),
            command=lambda _: recargar()
        ).pack(fill="x", padx=22)

        etiqueta("Docente, sección o jornada")

        selector = ctk.CTkComboBox(
            w,
            variable=so,
            values=["Sin opciones"]
        )

        selector.pack(fill="x", padx=22)

        estado = ctk.CTkLabel(
            w,
            text="",
            wraplength=530
        )

        estado.pack(pady=12)


        def recargar():

            opciones.clear()

            so.set("")

            boton.configure(state="disabled")

            try:

                v = self.consultar_publicacion_rbac(
                    versiones[sv.get()]
                )

                disponibles = self.opciones_pdf_oficial(
                    v,
                    modos[sm.get()]
                )

                opciones.update({

                    f"{nombre} · ID {i}": i

                    for i, nombre in sorted(
                        disponibles.items(),
                        key=lambda x: x[1].casefold()
                    )

                })

                selector.configure(
                    values=list(opciones) or ["Sin opciones"]
                )

                if opciones:

                    so.set(next(iter(opciones)))

                    boton.configure(state="normal")

                    estado.configure(
                        text="Horario oficial listo para exportar."
                    )

                else:

                    estado.configure(
                        text="No hay asignaciones autorizadas."
                    )

            except Exception:

                selector.configure(
                    values=["Sin opciones"]
                )

                estado.configure(
                    text="No se pudo consultar la publicación."
                )


        def exportar():

            if so.get() not in opciones:

                estado.configure(
                    text="Seleccione una opción válida de la lista."
                )

                return

            destino = filedialog.asksaveasfilename(
                parent=w,
                defaultextension=extension,
                initialfile="horario_oficial" + extension,
                filetypes=[
                    (etiqueta_formato, "*" + extension)
                ]
            )

            if not destino:

                return

            try:

                self.guardar_documento_oficial(
                    versiones[sv.get()],
                    modos[sm.get()],
                    opciones[so.get()],
                    destino,
                    formato
                )

                self.messagebox.showinfo(
                    etiqueta_formato,
                    "El horario oficial se guardó correctamente.",
                    parent=w
                )

                w.destroy()

            except Exception:

                self.messagebox.showerror(
                    etiqueta_formato,
                    "No se pudo emitir el documento. Revise la "
                    "sesión, la publicación, la auditoría "
                    "y la ruta de destino.",
                    parent=w
                )

        boton = ctk.CTkButton(
            w,
            text="Guardar " + etiqueta_formato,
            command=exportar,
            fg_color=self.colores["verde"]
        )

        boton.pack(pady=8)

        recargar()

        if not w.winfo_viewable():
            w.wait_visibility()

        w.grab_set()

        self.ventana.wait_window(w)



    # ============================================================
    # 4.4 - EXCEL DE HORARIOS OFICIALES
    # ============================================================

    def construir_excel_oficial(
        self,
        v,
        tipo,
        objetivo
    ):

        import re

        from io import BytesIO
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from textwrap import wrap

        from openpyxl import Workbook

        from openpyxl.styles import (
            Font,
            PatternFill,
            Border,
            Side,
            Alignment
        )

        from openpyxl.utils import get_column_letter

        # Reutilizar selección y seguridad del generador PDF.

        paginas = self.paginas_pdf_oficial(
            v, tipo, objetivo
        )

        cfg = self.leer_configuracion_institucional()
        libro = Workbook()

        resumen = libro.active
        resumen.title = "Resumen"

        detalle = libro.create_sheet("Detalle")

        libro.properties.creator = (
            cfg["nombre"]
        )

        libro.properties.title = (
            f"Horario oficial {v['anio']} - v{v['version']}"
        )

        fecha = datetime.now(
            ZoneInfo("America/Tegucigalpa")
        ).strftime("%d/%m/%Y %H:%M")

        azul = "15334C"
        verde = "087F79"
        gris = "DCE5E8"
        claro = "F4F7F8"


        # ========================================================
        # UTILIDADES DE FORMATO Y SEGURIDAD
        # ========================================================

        def escribir(ws, r, c, valor):

            if isinstance(valor, str):

                valor = re.sub(
                    r"[\x00-\x08\x0B\x0C\x0E-\x1F]",
                    " ",
                    valor
                )

            celda = ws.cell(r, c, valor)

            if isinstance(valor, str):

                # Impedir que un texto se convierta
                # accidentalmente en una fórmula.

                celda.data_type = "s"

            return celda


        def estilo(
            c,
            fondo=None,
            negrita=False,
            color=azul,
            centro=False
        ):

            c.font = Font(
                name="Calibri",
                size=10,
                bold=negrita,
                color=color
            )

            c.alignment = Alignment(
                horizontal="center" if centro else "left",
                vertical="center",
                wrap_text=True
            )

            if fondo:

                c.fill = PatternFill(
                    "solid",
                    fgColor=fondo
                )

            linea = Side(
                style="thin",
                color=gris
            )

            c.border = Border(
                left=linea,
                right=linea,
                top=linea,
                bottom=linea
            )


        def banda(
            ws,
            r,
            texto,
            columnas,
            fondo=azul
        ):

            ws.merge_cells(
                start_row=r,
                start_column=1,
                end_row=r,
                end_column=columnas
            )

            c = escribir(ws, r, 1, texto)

            estilo(c, fondo, True, "FFFFFF")

            ws.row_dimensions[r].height = 25


        def encabezados(ws, r, titulos):

            for col, nombre in enumerate(titulos, 1):

                estilo(
                    escribir(ws, r, col, nombre),
                    verde,
                    True,
                    "FFFFFF",
                    True
                )

            ws.row_dimensions[r].height = 30


        def preparar(ws, columnas):

            ws.sheet_view.showGridLines = False

            ws.page_setup.orientation = "landscape"

            ws.page_setup.paperSize = (
                ws.PAPERSIZE_LETTER
            )

            ws.sheet_properties.pageSetUpPr.fitToPage = True

            ws.page_setup.fitToWidth = 1
            ws.page_setup.fitToHeight = 0

            ws.print_options.horizontalCentered = True

            ws.oddFooter.left.text = (
                "Dirección: " + (cfg["firma_direccion"][:42].replace("&", "&&") or "__________________")
            )

            ws.oddFooter.right.text = (
                "Secretaría: " + (cfg["firma_secretaria"][:42].replace("&", "&&") or "__________________")
            )

            ws.oddFooter.center.text = (
                "Página &P de &N"
            )

            for i, ancho in enumerate(columnas, 1):

                ws.column_dimensions[
                    get_column_letter(i)
                ].width = ancho


        def hora(n):

            return f"{int(n)//60:02d}:{int(n)%60:02d}"


        def ocupadas(pagina):

            resultado = {}

            for f in pagina["filas"]:

                for n in range(
                    f["franja_inicio"],
                    f["franja_inicio"] + f["duracion"]
                ):

                    resultado.setdefault(
                        (f["dia"], n), []
                    ).append(f)

            return resultado


        # ========================================================
        # HOJA 1 - RESUMEN
        # ========================================================

        preparar(
            resumen,
            [10, 48, 19, 16, 34]
        )

        banda(
            resumen,
            1,
            cfg["nombre"].upper(),
            5
        )

        banda(
            resumen,
            2,
            f"AsignaDoc 2.0 · {v['anio']} "
            f"· versión {v['version']} · PUBLICADO",
            5
        )

        banda(
            resumen,
            3,
            f"Generado: {fecha} · {cfg['ciudad']}, {cfg['pais']} (hora de Honduras)",
            5,
            verde
        )

        encabezados(
            resumen,
            4,
            [
                "No.",
                "Docente / sección",
                "Jornada",
                "Horas clase",
                "Hoja del horario"
            ]
        )

        resumen.freeze_panes = "A5"


        # ========================================================
        # HOJA 2 - DETALLE FILTRABLE
        # ========================================================

        preparar(
            detalle,
            [15, 18, 32, 30, 43, 28, 15, 15, 13, 13]
        )

        banda(
            detalle,
            1,
            "DETALLE DE ASIGNACIONES OFICIALES",
            10
        )

        banda(
            detalle,
            2,
            "Una fila por participación docente; "
            "un módulo doble tiene dos registros.",
            10,
            verde
        )

        encabezados(
            detalle,
            3,
            [
                "Día",
                "Jornada",
                "Sección",
                "Docente",
                "Asignatura",
                "Aula / taller",
                "Franja inicial",
                "Horas clase",
                "Inicio",
                "Fin"
            ]
        )

        detalle.freeze_panes = "A4"

        rd = 4


        # ========================================================
        # HOJAS DINAMICAS DE HORARIOS
        # ========================================================

        for indice, pagina in enumerate(paginas, 1):

            j = pagina["jornada_id"]

            franjas = sorted(

                (n, ini, fin)

                for (jj, n), (ini, fin, _)
                in v["franjas"].items()

                if jj == j

            )

            celdas = ocupadas(pagina)

            if not franjas or any(

                d not in DIAS
                or n not in {x[0] for x in franjas}

                for d, n in celdas

            ):

                raise RuntimeError(
                    "Franjas históricas inconsistentes."
                )

            # Nombres de hojas compatibles con Excel.

            nombre = re.sub(
                r"[\[\]:*?/\\\x00-\x1F]",
                " ",
                pagina["nombre"]
            )

            nombre = nombre.strip(" '") or "Horario"

            hoja = libro.create_sheet(
                f"{indice:03d} {nombre}"[:31]
            )


            # Registrar información en el resumen.

            for col, valor in enumerate(

                [
                    indice,
                    pagina["nombre"],
                    pagina["turno"],
                    len(celdas),
                    hoja.title
                ],

                1

            ):

                estilo(
                    escribir(
                        resumen,
                        4+indice,
                        col,
                        valor
                    )
                )

            resumen.row_dimensions[4+indice].height = max(
                30,
                14 * max(
                    1,
                    len(wrap(pagina["nombre"], 46))
                ) + 8
            )


            # ====================================================
            # ENCABEZADO DE CADA HORARIO
            # ====================================================

            preparar(
                hoja,
                [24] + [30]*len(DIAS)
            )

            columnas = 1 + len(DIAS)

            banda(
                hoja,
                1,
                cfg["nombre"].upper(),
                columnas
            )

            banda(
                hoja,
                2,
                f"ASIGNADOC · {v['anio']} "
                f"· versión {v['version']} · PUBLICADO",
                columnas
            )

            banda(
                hoja,
                3,
                pagina["nombre"],
                columnas,
                verde
            )

            banda(
                hoja,
                4,
                f"{pagina['turno']} · "
                f"{len(celdas)} horas clase semanales · {fecha}",
                columnas
            )

            encabezados(
                hoja,
                5,
                ["Franja"] + [
                    DIAS[d] for d in sorted(DIAS)
                ]
            )

            hoja.freeze_panes = "B6"

            hoja.print_title_rows = "1:5"

            indices = {}

            r = 6

            fin_previo = None


            # ====================================================
            # CUADRICULA SEMANAL
            # ====================================================

            for n, ini, fin in franjas:

                if (
                    fin_previo is not None
                    and ini > fin_previo
                ):

                    estilo(
                        escribir(
                            hoja,
                            r,
                            1,
                            f"{hora(fin_previo)} – {hora(ini)}"
                        ),
                        claro,
                        True
                    )

                    hoja.merge_cells(
                        start_row=r,
                        start_column=2,
                        end_row=r,
                        end_column=columnas
                    )

                    estilo(
                        escribir(
                            hoja, r, 2,
                            "RECESO / PAUSA"
                        ),
                        claro,
                        True,
                        centro=True
                    )

                    hoja.row_dimensions[r].height = 22

                    r += 1

                indices[n] = r

                estilo(
                    escribir(
                        hoja,
                        r,
                        1,
                        f"{n}.ª hora\n{hora(ini)} – {hora(fin)}"
                    ),
                    claro,
                    True
                )

                hoja.row_dimensions[r].height = 34

                for col, d in enumerate(
                    sorted(DIAS), 2
                ):

                    entradas = []

                    for f in celdas.get((d, n), []):

                        responsable = (

                            f["grupo"]

                            if pagina["por_docente"]

                            else f["docente"]

                        )

                        entradas.append(
                            f"{f['materia']}\n"
                            f"{responsable}\n"
                            f"{f['espacio']}"
                        )

                    valor = (
                        "\n\n".join(entradas)
                        or "—"
                    )

                    estilo(
                        escribir(
                            hoja, r, col, valor
                        )
                    )

                fin_previo = fin

                r += 1


            # ====================================================
            # FUSION DE BLOQUES TECNICOS CONTINUOS
            # ====================================================

            for col, d in enumerate(
                sorted(DIAS), 2
            ):

                anterior = None

                anterior_fin = None

                inicio = None

                uniones = {}

                for n, ini, fin in franjas:

                    actuales = celdas.get(
                        (d, n), []
                    )

                    rr = indices[n]

                    if (

                        actuales

                        and actuales == anterior

                        and ini == anterior_fin

                        and inicio is not None

                    ):

                        uniones[inicio] = rr

                    else:

                        inicio = rr

                    anterior = actuales

                    anterior_fin = fin

                for a, b in uniones.items():

                    hoja.merge_cells(
                        start_row=a,
                        start_column=col,
                        end_row=b,
                        end_column=col
                    )


            # Ajustar alturas de acuerdo con el contenido.

            for rr in indices.values():

                maximo = 34

                for col in range(2, columnas+1):

                    celda = hoja.cell(rr, col)

                    if celda.value is None:

                        continue

                    lineas_texto = sum(

                        max(1, len(wrap(x, width=28)))

                        for x in str(
                            celda.value
                        ).split("\n")

                    )

                    alto = 14 * lineas_texto + 8

                    extension = next(

                        (
                            m.max_row-m.min_row+1

                            for m in hoja.merged_cells.ranges

                            if m.min_row == rr

                            and m.min_col == col

                            and m.max_col == col

                        ),

                        1

                    )

                    maximo = max(
                        maximo, alto/extension
                    )

                hoja.row_dimensions[rr].height = min(
                    409, maximo
                )

            hoja.print_area = (
                f"A1:{get_column_letter(columnas)}{r-1}"
            )


            # ====================================================
            # REGISTRAR FILAS EN EL DETALLE GENERAL
            # ====================================================

            for f in sorted(

                pagina["filas"],

                key=lambda x: (
                    x["dia"],
                    x["inicio"],
                    x["docente_id"]
                )

            ):

                valores = [

                    DIAS[f["dia"]],

                    f["turno"],

                    f["grupo"],

                    f["docente"],

                    f["materia"],

                    f["espacio"],

                    f["franja_inicio"],

                    f["duracion"],

                    f["inicio"]/1440,

                    f["fin"]/1440

                ]

                for col, valor in enumerate(
                    valores, 1
                ):

                    celda = escribir(
                        detalle,
                        rd,
                        col,
                        valor
                    )

                    estilo(celda)

                    if col in (9, 10):

                        celda.number_format = "[h]:mm"

                detalle.row_dimensions[rd].height = max(

                    24,

                    14 * max(

                        max(
                            1,
                            len(wrap(str(valor), ancho))
                        )

                        for valor, ancho in zip(
                            valores[:6],
                            (13, 16, 30, 28, 41, 26)
                        )

                    ) + 8

                )

                rd += 1


        # ========================================================
        # FILTROS E IMPRESION
        # ========================================================

        resumen.auto_filter.ref = (
            f"A4:E{4+len(paginas)}"
        )

        resumen.print_title_rows = "1:4"

        detalle.auto_filter.ref = (
            f"A3:J{rd-1}"
        )

        detalle.print_title_rows = "1:3"

        salida = BytesIO()

        libro.save(salida)

        libro.close()

        return salida.getvalue()



    # ============================================================
    # 4.5 - NOTIFICACIONES DE HORARIOS OFICIALES
    # ============================================================

    def correo_notificacion_valido(self, valor):

        from email.headerregistry import Address
        from email.errors import HeaderParseError

        correo = str(valor or "").strip()

        if (
            not correo
            or len(correo) > 254
            or not correo.isascii()
        ):
            return None

        if any(
            c.isspace() or ord(c) < 33
            for c in correo
        ):
            return None

        try:

            a = Address(addr_spec=correo)

            if (
                not a.username
                or not a.domain
                or "." not in a.domain
                or a.addr_spec != correo
                or correo.count("@") != 1
            ):
                return None

        except (ValueError, TypeError, HeaderParseError):

            return None

        return correo


    # ============================================================
    # CONFIGURACION SMTP SEGURA
    # ============================================================

    def configurar_smtp_horarios(self):

        import os

        if os.environ.get(
            "ASIGNADOC_SMTP_HABILITADO", ""
        ).upper() != "SI":

            raise ValueError("SMTP está deshabilitado.")

        host = os.environ.get(
            "ASIGNADOC_SMTP_HOST", ""
        ).strip()

        modo = os.environ.get(
            "ASIGNADOC_SMTP_MODO", ""
        ).upper()

        usuario = os.environ.get(
            "ASIGNADOC_SMTP_USUARIO", ""
        ).strip()

        clave = os.environ.get(
            "ASIGNADOC_SMTP_CLAVE", ""
        )

        remitente = self.correo_notificacion_valido(
            os.environ.get("ASIGNADOC_SMTP_REMITENTE")
        )

        if modo not in ("SSL", "STARTTLS"):

            raise ValueError(
                "Configure SSL o STARTTLS."
                " No se admite SMTP sin cifrado."
            )

        puerto = int(
            os.environ.get(
                "ASIGNADOC_SMTP_PUERTO",
                "465" if modo == "SSL" else "587"
            )
        )

        if (
            not host
            or not usuario
            or not clave
            or not remitente
            or not 1 <= puerto <= 65535
        ):

            raise ValueError(
                "Configuración SMTP incompleta."
            )

        return dict(
            host=host,
            puerto=puerto,
            modo=modo,
            usuario=usuario,
            clave=clave,
            remitente=remitente
        )


    # ============================================================
    # DESTINATARIOS VINCULADOS A ORACLE
    # ============================================================

    def destinatarios_horarios_cursor(
        self,
        cur,
        identificador,
        v
    ):

        from collections import defaultdict

        cur.execute("""

            SELECT
                id,
                docente_id,
                correo
            FROM usuarios_sistema
            WHERE rol = 'DOCENTE'
            AND estado = 'ACTIVO'
            AND docente_id IS NOT NULL

        """)

        cuentas = defaultdict(list)
        propietarios = defaultdict(set)

        for uid, did, correo in cur.fetchall():

            correo = self.correo_notificacion_valido(
                correo
            )

            cuentas[did].append(
                (uid, correo)
            )

            if correo:

                propietarios[
                    correo.casefold()
                ].add(did)

        cur.execute("""

            SELECT docente_id, estado

            FROM notificaciones_horario

            WHERE horario_id = :h

        """, h=identificador)

        historial = dict(cur.fetchall())

        nombres = {

            f["docente_id"]: f["docente"]

            for f in v["filas"]

        }

        resultado = {}

        for did, nombre in nombres.items():

            lista = cuentas.get(did, [])

            uid = None
            correo = None

            if len(lista) != 1:

                estado = (
                    "SIN_CUENTA_ACTIVA"
                    if not lista
                    else "CUENTAS_AMBIGUAS"
                )

            else:

                uid, correo = lista[0]

                if correo is None:

                    estado = "CORREO_NO_VALIDO"

                elif len(
                    propietarios[correo.casefold()]
                ) != 1:

                    estado = "CORREO_COMPARTIDO"

                else:

                    estado = "PENDIENTE"

            if did in historial:

                estado = historial[did]

            resultado[did] = dict(
                nombre=nombre,
                usuario_id=uid,
                correo=correo,
                estado=estado
            )

        return resultado


    def listar_destinatarios_horarios(
        self,
        identificador
    ):

        p = self.sesion_rbac()

        if not self.permiso_rbac(
            p, "ENVIAR_HORARIOS"
        ):

            self.auditar_denegacion(
                "ENVIAR_HORARIOS"
            )

            raise PermissionError(
                "El envío requiere autorización administrativa."
            )

        v = self.consultar_publicacion_rbac(
            identificador
        )

        conexion = self.conexion_academica()

        with self.repo.transaccion(escritura=False):

            with conexion.cursor() as cur:

                p = self.sesion_rbac_cursor(cur)

                if (
                    not self.permiso_rbac(
                        p, "ENVIAR_HORARIOS"
                    )
                    or p["id"] != v["usuario_id"]
                    or p["version_sesion"] != v["version_sesion"]
                ):

                    raise PermissionError(
                        "Sesión cambiada."
                    )

                resultado = self.destinatarios_horarios_cursor(
                    cur,
                    identificador,
                    v
                )

        return v, resultado


    # ============================================================
    # RESERVA TRANSACCIONAL CONTRA ENVIOS DUPLICADOS
    # ============================================================

    def reservar_envio_horario(
        self,
        identificador,
        did,
        esperado,
        v,
        mensaje_id
    ):

        conexion = self.conexion_academica()

        with self.transaccion_sensible("ENVIAR_HORARIOS"):

            with conexion.cursor() as cur:

                cur.execute("""

                    LOCK TABLE usuarios_sistema
                    IN SHARE ROW EXCLUSIVE MODE NOWAIT

                """)

                p = self.sesion_rbac_cursor(
                    cur,
                    bloquear=True
                )

                if (
                    not self.permiso_rbac(
                        p, "ENVIAR_HORARIOS"
                    )
                    or p["id"] != v["usuario_id"]
                    or p["version_sesion"] != v["version_sesion"]
                ):

                    raise PermissionError(
                        "Sesión cambiada."
                    )

                cur.execute("""

                    SELECT huella_propuesta

                    FROM horarios_generados

                    WHERE id = :h
                    AND estado = 'PUBLICADO'

                    FOR UPDATE

                """, h=identificador)

                fila = cur.fetchone()

                if not fila or fila[0] != v["huella"]:

                    raise RuntimeError(
                        "La publicación dejó de estar vigente."
                    )

                actual = self.destinatarios_horarios_cursor(
                    cur,
                    identificador,
                    v
                ).get(did)

                if (
                    not actual
                    or actual["estado"] != "PENDIENTE"
                    or actual["usuario_id"] != esperado["usuario_id"]
                    or actual["correo"] != esperado["correo"]
                ):

                    raise RuntimeError(
                        "El destinatario o el historial cambió."
                    )

                # Oracle deberá tener una restricción UNIQUE
                # sobre horario_id y docente_id.

                cur.execute("""

                    INSERT INTO notificaciones_horario (
                        horario_id,
                        docente_id,
                        usuario_id,
                        actor_id,
                        correo_destino,
                        mensaje_id,
                        estado,
                        fecha_creacion
                    )

                    VALUES (
                        :h, :d, :u, :a, :c, :m,
                        'RESERVADO', SYSTIMESTAMP
                    )

                """,

                    h=identificador,
                    d=did,
                    u=actual["usuario_id"],
                    a=p["id"],
                    c=actual["correo"],
                    m=mensaje_id

                )

                self.registrar_auditoria_seguridad(
                    cur,
                    "ACADEMICA",
                    "RESERVAR_ENVIO_HORARIO",
                    "OK",
                    actor=p["id"],
                    objetivo=identificador,
                    periodo=v["periodo_id"]
                )

        return p["id"]


    # ============================================================
    # PERSISTENCIA DEL RESULTADO SMTP
    # ============================================================

    def finalizar_envio_horario(
        self,
        identificador,
        did,
        mensaje_id,
        estado,
        actor,
        periodo
    ):

        if estado not in (
            "ACEPTADO_SMTP",
            "RECHAZADO_SMTP",
            "NO_ENVIADO",
            "INCIERTO"
        ):

            raise ValueError(
                "Estado de envío inválido."
            )

        conexion = self.conexion_academica()

        # Finalizar una reserva existente no concede permiso
        # para realizar nuevos envíos.

        with self.repo.transaccion(escritura=True):

            with conexion.cursor() as cur:

                cur.execute("""

                    UPDATE notificaciones_horario

                    SET
                        estado = :e,
                        fecha_resultado = SYSTIMESTAMP

                    WHERE horario_id = :h
                    AND docente_id = :d
                    AND mensaje_id = :m
                    AND actor_id = :a
                    AND estado = 'RESERVADO'

                """,

                    e=estado,
                    h=identificador,
                    d=did,
                    m=mensaje_id,
                    a=actor

                )

                if cur.rowcount != 1:

                    raise RuntimeError(
                        "Reserva no localizada."
                    )

                self.registrar_auditoria_seguridad(
                    cur,
                    "ACADEMICA",
                    "ENVIO_" + estado,
                    "OK",
                    actor=actor,
                    objetivo=identificador,
                    periodo=periodo
                )


    # ============================================================
    # SERVICIO SMTP CON CIFRADO OBLIGATORIO
    # ============================================================

    def entregar_mensaje_smtp(
        self,
        cfg,
        mensaje,
        correo
    ):

        import ssl
        import smtplib

        servidor = None
        iniciado = False

        try:

            contexto = ssl.create_default_context()

            if cfg["modo"] == "SSL":

                servidor = smtplib.SMTP_SSL(
                    cfg["host"],
                    cfg["puerto"],
                    timeout=20,
                    context=contexto
                )

            else:

                servidor = smtplib.SMTP(
                    cfg["host"],
                    cfg["puerto"],
                    timeout=20
                )

                servidor.ehlo()

                if not servidor.has_extn("starttls"):

                    raise RuntimeError(
                        "STARTTLS no disponible."
                    )

                servidor.starttls(context=contexto)

                servidor.ehlo()

            servidor.login(
                cfg["usuario"],
                cfg["clave"]
            )

            iniciado = True

            rechazados = servidor.send_message(
                mensaje,
                from_addr=cfg["remitente"],
                to_addrs=[correo]
            )

            return (
                "RECHAZADO_SMTP"
                if rechazados
                else "ACEPTADO_SMTP"
            )

        except smtplib.SMTPRecipientsRefused:

            return "RECHAZADO_SMTP"

        except smtplib.SMTPDataError as error:

            if (
                iniciado
                and 400 <= error.smtp_code < 600
            ):

                return "RECHAZADO_SMTP"

            return (
                "INCIERTO"
                if iniciado
                else "NO_ENVIADO"
            )

        except Exception:

            return (
                "INCIERTO"
                if iniciado
                else "NO_ENVIADO"
            )

        finally:

            if servidor is not None:

                try:

                    servidor.quit()

                except Exception:

                    try:

                        servidor.close()

                    except Exception:

                        pass


    # ============================================================
    # GENERAR Y ENVIAR EL PDF INDIVIDUAL
    # ============================================================

    def enviar_horario_docente(
        self,
        identificador,
        did,
        esperado,
        huella,
        identidad,
        cfg
    ):

        import os

        from pathlib import Path
        from email.message import EmailMessage
        from email.utils import make_msgid

        v = self.consultar_publicacion_rbac(
            identificador
        )

        if (
            v["rol"] not in (
                "ADMINISTRADOR",
                "JEFE_HORARIOS"
            )
            or v["huella"] != huella
            or (
                v["usuario_id"],
                v["version_sesion"]
            ) != identidad
        ):

            raise PermissionError(
                "No se puede emitir esta publicación."
            )

        cfg_institucion = self.leer_configuracion_institucional()

        # El PDF contiene únicamente el horario del docente.

        datos = self.construir_pdf_oficial(
            v,
            "DOCENTE",
            did,
            configuracion=cfg_institucion
        )

        correo = self.correo_notificacion_valido(
            esperado["correo"]
        )

        if correo is None:

            raise ValueError("Correo inválido.")

        mensaje_id = make_msgid(
            domain=cfg["remitente"].split("@", 1)[1]
        )

        mensaje = EmailMessage()

        mensaje["From"] = cfg["remitente"]

        mensaje["To"] = correo

        mensaje["Message-ID"] = mensaje_id

        mensaje["Subject"] = (
            f"Horario oficial {v['anio']} "
            f"- versión {v['version']}"
        )

        mensaje.set_content(

            "Estimado/a docente:\n\n"

            "Adjuntamos su horario oficial publicado por el "
            f"{cfg_institucion['nombre']}.\n\n"

            f"Año lectivo: {v['anio']}\n"
            f"Versión: {v['version']}\n\n"

            "Atentamente,\n"

            "AsignaDoc - Jefatura de Horarios."

        )

        mensaje.add_attachment(
            datos,
            maintype="application",
            subtype="pdf",
            filename=(
                f"horario_{v['anio']}_docente_{did}.pdf"
            )
        )

        # Sin reserva confirmada en Oracle no se envía correo.

        actor = self.reservar_envio_horario(
            identificador,
            did,
            esperado,
            v,
            mensaje_id
        )

        estado = self.entregar_mensaje_smtp(
            cfg,
            mensaje,
            correo
        )

        try:

            self.finalizar_envio_horario(
                identificador,
                did,
                mensaje_id,
                estado,
                actor,
                v["periodo_id"]
            )

        except Exception:

            # No reenviar si no se logró persistir el resultado.

            return "RESERVADO_REVISAR"

        return estado


    # ============================================================
    # INTERFAZ DE NOTIFICACIONES
    # ============================================================

    def notificaciones_horarios_visual(self):

        from tkinter import StringVar
        from threading import Thread
        from queue import Queue, Empty

        if not hasattr(self, "ventana"):

            print(
                "Use la interfaz gráfica para enviar horarios."
            )

            return

        try:

            p = self.sesion_rbac()

            if not self.permiso_rbac(
                p, "ENVIAR_HORARIOS"
            ):

                self.auditar_denegacion(
                    "ENVIAR_HORARIOS"
                )

                raise PermissionError(
                    "Operación no autorizada."
                )

            if getattr(
                self, "_motor_en_curso", False
            ):

                raise RuntimeError(
                    "Espere a que termine el motor."
                )

            registros = self.listar_publicaciones_rbac()

            if not registros:

                self.messagebox.showinfo(
                    "Notificaciones",
                    "No hay publicaciones oficiales.",
                    parent=self.ventana
                )

                return

        except Exception:

            self.messagebox.showerror(
                "Notificaciones",
                "Operación no disponible.",
                parent=self.ventana
            )

            return

        ctk = self.ctk

        w = ctk.CTkToplevel(self.ventana)

        w.title("Envío de horarios oficiales")
        w.geometry("850x630")
        w.transient(self.ventana)

        versiones = {

            f"{a} · versión {v} · ID {i}": i

            for i, a, v in registros

        }

        sv = StringVar(
            master=w,
            value=next(iter(versiones))
        )

        sd = StringVar(master=w, value="")

        disponibles = {}
        seleccion = {}

        en_curso = False

        cola = Queue()


        def texto(t):

            ctk.CTkLabel(
                w,
                text=t
            ).pack(
                anchor="w",
                padx=18,
                pady=(10,2)
            )


        texto("Publicación oficial")

        version_menu = ctk.CTkOptionMenu(
            w,
            variable=sv,
            values=list(versiones),
            command=lambda _: recargar()
        )

        version_menu.pack(
            fill="x",
            padx=18
        )

        texto("Destinatarios")

        cuadro = ctk.CTkTextbox(
            w,
            height=250,
            wrap="word"
        )

        cuadro.pack(
            fill="both",
            expand=True,
            padx=18,
            pady=5
        )

        selector = ctk.CTkComboBox(
            w,
            variable=sd,
            values=["Sin pendientes"]
        )

        selector.pack(
            fill="x",
            padx=18,
            pady=5
        )

        estado = ctk.CTkLabel(
            w,
            text="",
            wraplength=800
        )

        estado.pack(pady=8)


        def mostrar(t):

            cuadro.configure(state="normal")

            cuadro.delete("1.0", "end")

            cuadro.insert("end", t)

            cuadro.configure(state="disabled")


        # CONSULTAR DESTINATARIOS REALES

        def recargar():

            nonlocal seleccion

            disponibles.clear()

            seleccion.clear()

            sd.set("")

            boton.configure(state="disabled")

            try:

                i = versiones[sv.get()]

                v, todos = self.listar_destinatarios_horarios(i)

                lineas = []

                for did, d in sorted(

                    todos.items(),

                    key=lambda x: x[1]["nombre"].casefold()

                ):

                    lineas.append(
                        f"{d['nombre']} · "
                        f"{d['correo'] or 'Sin correo válido'} · "
                        f"{d['estado']}"
                    )

                    if d["estado"] == "PENDIENTE":

                        disponibles[did] = dict(d)

                        seleccion[
                            f"{d['nombre']} · ID {did}"
                        ] = [did]

                mostrar(
                    "\n".join(lineas)
                    or "No hay asignaciones."
                )

                if disponibles:

                    seleccion = {

                        "TODOS LOS PENDIENTES":
                            list(disponibles),

                        **seleccion

                    }

                    selector.configure(
                        values=list(seleccion)
                    )

                    sd.set(next(iter(seleccion)))

                    boton.configure(state="normal")

                else:

                    selector.configure(
                        values=["Sin pendientes"]
                    )

                    sd.set("Sin pendientes")

                estado.configure(
                    text=(
                        f"{len(disponibles)} docentes "
                        "disponibles para envío."
                    )
                )

            except Exception:

                mostrar(
                    "Consulta no disponible. "
                    "Revise la migración de notificaciones."
                )

                estado.configure(
                    text="No se puede enviar."
                )


        def cerrar():

            if not en_curso:

                w.destroy()


        # ========================================================
        # CONFIRMACION Y ENVIO EN SEGUNDO PLANO
        # ========================================================

        def iniciar():

            nonlocal en_curso

            if (
                en_curso
                or sd.get() not in seleccion
            ):

                return

            try:

                if getattr(
                    self, "_motor_en_curso", False
                ):

                    raise RuntimeError(
                        "Motor en curso."
                    )

                cfg = self.configurar_smtp_horarios()

                i = versiones[sv.get()]

                v, actuales = self.listar_destinatarios_horarios(i)

                ids = list(
                    seleccion[sd.get()]
                )

                plan = []

                for did in ids:

                    d = actuales.get(did)

                    if (
                        not d
                        or d != disponibles[did]
                        or d["estado"] != "PENDIENTE"
                    ):

                        raise RuntimeError(
                            "Los destinatarios cambiaron."
                        )

                    plan.append(
                        (did, dict(d))
                    )

            except Exception:

                self.messagebox.showerror(
                    "Notificaciones",
                    "Revise la configuración SMTP y "
                    "actualice los destinatarios.",
                    parent=w
                )

                return

            if not self.messagebox.askyesno(

                "Confirmar envío real",

                f"¿Enviar {len(plan)} correos individuales "
                f"de la publicación {v['anio']} "
                f"versión {v['version']}?\n\n"

                "Se adjuntará exclusivamente el horario "
                "de cada destinatario.",

                parent=w

            ):

                return

            en_curso = True

            for control in (
                boton,
                refrescar,
                version_menu,
                selector
            ):

                control.configure(state="disabled")

            estado.configure(
                text="Enviando. No cierre el sistema."
            )


            def trabajo():

                resultados = []

                try:

                    for did, d in plan:

                        try:

                            resultado = self.enviar_horario_docente(
                                i,
                                did,
                                d,
                                v["huella"],
                                (
                                    v["usuario_id"],
                                    v["version_sesion"]
                                ),
                                cfg
                            )

                        except Exception:

                            resultado = "NO_PROCESADO_REVISAR"

                        resultados.append(
                            (d["nombre"], resultado)
                        )

                        cola.put(
                            (
                                "progreso",
                                len(resultados),
                                len(plan)
                            )
                        )

                        # Detener el lote ante un error
                        # para evitar repetir fallos.

                        if resultado != "ACEPTADO_SMTP":

                            break

                finally:

                    cola.put(
                        (
                            "fin",
                            resultados,
                            len(plan)
                        )
                    )

            Thread(
                target=trabajo,
                daemon=True
            ).start()

            w.after(150, revisar)


        # ========================================================
        # ACTUALIZAR INTERFAZ DESDE EL HILO PRINCIPAL
        # ========================================================

        def revisar():

            nonlocal en_curso

            try:

                while True:

                    mensaje = cola.get_nowait()

                    if mensaje[0] == "progreso":

                        estado.configure(
                            text=(
                                f"Procesados: {mensaje[1]} "
                                f"de {mensaje[2]}."
                            )
                        )

                    elif mensaje[0] == "fin":

                        en_curso = False

                        for control in (
                            refrescar,
                            version_menu,
                            selector
                        ):

                            control.configure(state="normal")

                        recargar()

                        resultados, cantidad = mensaje[1:]

                        aceptados = sum(

                            e == "ACEPTADO_SMTP"

                            for _, e in resultados

                        )

                        resumen = "\n".join(

                            f"{n}: {e}"

                            for n, e in resultados

                        )

                        mostrar(

                            cuadro.get("1.0", "end").strip()

                            + "\n\nRESULTADOS DEL ULTIMO ENVIO\n"

                            + resumen

                        )

                        estado.configure(

                            text=(
                                f"Aceptados por SMTP: "
                                f"{aceptados}/{cantidad}. "
                                "Los no procesados siguen pendientes."
                            )

                        )

                        return

            except Empty:

                pass

            if en_curso:

                w.after(150, revisar)


        # ========================================================
        # BOTONES DE ACCION
        # ========================================================

        acciones = ctk.CTkFrame(
            w,
            fg_color="transparent"
        )

        acciones.pack(pady=8)

        refrescar = ctk.CTkButton(
            acciones,
            text="Actualizar",
            command=recargar
        )

        refrescar.pack(
            side="left",
            padx=6
        )

        boton = ctk.CTkButton(
            acciones,
            text="Confirmar envío",
            command=iniciar,
            fg_color=self.colores["verde"]
        )

        boton.pack(
            side="left",
            padx=6
        )

        ctk.CTkButton(
            acciones,
            text="Cerrar",
            command=cerrar
        ).pack(
            side="left",
            padx=6
        )

        w.protocol(
            "WM_DELETE_WINDOW",
            cerrar
        )

        recargar()

        if not w.winfo_viewable():

            w.wait_visibility()

        w.grab_set()

        self.ventana.wait_window(w)


    def anio_activo_institucional(self, cur=None, esperado=None):

        if cur is None:

            with self.repo.transaccion(escritura=False):

                with self.conexion_academica().cursor() as cursor:

                    return self.anio_activo_institucional(
                        cursor, esperado
                    )

        self.sesion_rbac_cursor(cur)

        cur.execute("""
            SELECT anio
            FROM periodos_academicos
            WHERE estado = 'ACTIVO'
        """)

        filas = cur.fetchall()

        if len(filas) != 1:

            raise ValueError(
                "Debe existir exactamente un periodo académico activo."
            )

        anio = int(filas[0][0])

        if esperado is not None and anio != esperado:

            raise RuntimeError(
                "Cambió el periodo activo. "
                "Vuelva a seleccionar la operación."
            )

        return anio


    def leer_configuracion_institucional(self):

        with self.repo.transaccion(escritura=False):

            with self.conexion_academica().cursor() as cur:

                self.sesion_rbac_cursor(cur)

                cur.execute("""
                    SELECT nombre,
                           ciudad,
                           pais,
                           firma_direccion,
                           firma_secretaria,
                           logo_png,
                           revision
                    FROM configuracion_institucional
                    WHERE id = 1
                """)

                f = cur.fetchone()

                if f is None:

                    raise RuntimeError(
                        "Falta inicializar la configuración institucional."
                    )

                logo = f[5]

                if hasattr(logo, "read"):
                    logo = logo.read()

                return dict(
                    nombre=f[0],
                    ciudad=f[1],
                    pais=f[2],
                    firma_direccion=f[3] or "",
                    firma_secretaria=f[4] or "",
                    logo_png=bytes(logo) if logo is not None else None,
                    revision=int(f[6])
                )


    def normalizar_logo_institucional(self, contenido):

        from io import BytesIO
        from PIL import Image

        if contenido is None:
            return None

        if (
            not isinstance(contenido, bytes)
            or not 0 < len(contenido) <= 2_000_000
        ):

            raise ValueError(
                "El logo debe tener un máximo de 2 MB."
            )

        with Image.open(BytesIO(contenido)) as im:

            if (
                im.format not in ("PNG", "JPEG")
                or im.width * im.height > 4_000_000
            ):

                raise ValueError(
                    "Utilice PNG o JPEG de hasta "
                    "4 millones de píxeles."
                )

            im.load()

            imagen = im.convert("RGBA")

            imagen.thumbnail(
                (512, 512),
                Image.Resampling.LANCZOS
            )

            imagen.info.clear()

            salida = BytesIO()

            imagen.save(
                salida,
                format="PNG"
            )

            return salida.getvalue()


    def guardar_configuracion_institucional(
        self, datos, revision
    ):

        import oracledb

        limpiar = {}

        for campo, limite in (
            ("nombre", 120),
            ("ciudad", 80),
            ("pais", 80),
            ("firma_direccion", 120),
            ("firma_secretaria", 120)
        ):

            valor = " ".join(
                str(datos.get(campo) or "").split()
            )

            if (
                len(valor) > limite
                or any(ord(c) < 32 for c in valor)
            ):

                raise ValueError(
                    f"Valor inválido para {campo}."
                )

            if campo in ("nombre", "ciudad", "pais") and not valor:

                raise ValueError(
                    f"El campo {campo} es obligatorio."
                )

            limpiar[campo] = valor or None

        logo = self.normalizar_logo_institucional(
            datos.get("logo_png")
        )

        with self.transaccion_sensible(
            "CONFIGURAR_INSTITUCION"
        ):

            with self.conexion_academica().cursor() as cur:

                p = self.sesion_rbac_cursor(
                    cur,
                    bloquear=True
                )

                if not self.permiso_rbac(
                    p,
                    "CONFIGURAR_INSTITUCION"
                ):

                    raise PermissionError(
                        "Solo el administrador puede guardar "
                        "esta configuración."
                    )

                cur.setinputsizes(
                    logo=oracledb.DB_TYPE_BLOB
                )

                cur.execute("""
                    UPDATE configuracion_institucional
                    SET nombre = :nombre,
                        ciudad = :ciudad,
                        pais = :pais,
                        firma_direccion = :firma_direccion,
                        firma_secretaria = :firma_secretaria,
                        logo_png = :logo,
                        revision = revision + 1,
                        fecha_actualizacion = SYSTIMESTAMP,
                        actor_id = :actor
                    WHERE id = 1
                    AND revision = :revision
                """,
                    **limpiar,
                    logo=logo,
                    actor=p["id"],
                    revision=revision
                )

                if cur.rowcount != 1:

                    raise RuntimeError(
                        "La configuración cambió. "
                        "Cierre y vuelva a abrir el formulario."
                    )

                self.registrar_auditoria_seguridad(
                    cur,
                    "ACADEMICA",
                    "CONFIGURAR_INSTITUCION",
                    "OK",
                    actor=p["id"],
                    objetivo=1
                )


    def configuracion_institucional_visual(self):

        from tkinter import filedialog
        from pathlib import Path

        if not hasattr(self, "ventana"):

            print(
                "Abra la interfaz gráfica para editar "
                "la configuración."
            )

            return

        try:

            if not self.permiso_rbac(
                self.sesion_rbac(),
                "CONFIGURAR_INSTITUCION"
            ):

                raise PermissionError(
                    "Acceso exclusivo del administrador."
                )

            cfg = self.leer_configuracion_institucional()
            anio = self.anio_activo_institucional()

        except Exception as error:

            self.messagebox.showerror(
                "Configuración",
                str(error),
                parent=self.ventana
            )

            return

        ctk = self.ctk

        dialogo = ctk.CTkToplevel(self.ventana)

        dialogo.title("Configuración institucional")
        dialogo.geometry("620x650")
        dialogo.transient(self.ventana)

        cuerpo = ctk.CTkScrollableFrame(dialogo)

        cuerpo.pack(
            fill="both",
            expand=True,
            padx=16,
            pady=16
        )

        ctk.CTkLabel(
            cuerpo,
            text=f"Periodo activo: {anio}",
            font=("Arial", 21, "bold")
        ).pack(anchor="w", pady=8)

        campos = {}

        for campo, titulo in (
            ("nombre", "Nombre de la institución"),
            ("ciudad", "Ciudad"),
            ("pais", "País"),
            ("firma_direccion", "Autoridad de Dirección"),
            ("firma_secretaria", "Autoridad de Secretaría")
        ):

            ctk.CTkLabel(
                cuerpo,
                text=titulo
            ).pack(anchor="w", pady=(8, 2))

            entrada = ctk.CTkEntry(
                cuerpo,
                height=36
            )

            entrada.insert(0, cfg[campo])
            entrada.pack(fill="x")

            campos[campo] = entrada

        estado_logo = ctk.CTkLabel(
            cuerpo,
            text=(
                "Logo registrado"
                if cfg["logo_png"]
                else "Sin logo"
            )
        )

        estado_logo.pack(
            anchor="w",
            pady=10
        )

        def elegir_logo():

            ruta = filedialog.askopenfilename(
                parent=dialogo,
                title="Seleccionar logo",
                filetypes=[
                    ("Imágenes", "*.png *.jpg *.jpeg")
                ]
            )

            if not ruta:
                return

            try:

                with Path(ruta).open("rb") as f:

                    cfg["logo_png"] = (
                        self.normalizar_logo_institucional(
                            f.read(2_000_001)
                        )
                    )

                estado_logo.configure(
                    text="Nuevo logo seleccionado"
                )

            except Exception as error:

                self.messagebox.showerror(
                    "Logo",
                    str(error),
                    parent=dialogo
                )

        def quitar_logo():

            cfg["logo_png"] = None

            estado_logo.configure(
                text="Sin logo"
            )

        def guardar():

            if not self.messagebox.askyesno(
                "Confirmar",
                "¿Guardar configuración institucional?",
                parent=dialogo
            ):

                return

            try:

                datos = {
                    k: v.get()
                    for k, v in campos.items()
                }

                datos["logo_png"] = cfg["logo_png"]

                self.guardar_configuracion_institucional(
                    datos,
                    cfg["revision"]
                )

            except Exception as error:

                self.messagebox.showerror(
                    "Configuración",
                    str(error),
                    parent=dialogo
                )

                return

            if hasattr(self, "etiqueta_institucion"):

                self.etiqueta_institucion.configure(
                    text=" ".join(datos["nombre"].split())
                )

            self.messagebox.showinfo(
                "Configuración",
                "Cambios guardados en Oracle.",
                parent=dialogo
            )

            dialogo.destroy()

        ctk.CTkButton(
            cuerpo,
            text="Seleccionar logo",
            command=elegir_logo
        ).pack(fill="x", pady=4)

        ctk.CTkButton(
            cuerpo,
            text="Quitar logo",
            command=quitar_logo
        ).pack(fill="x", pady=4)

        ctk.CTkButton(
            cuerpo,
            text="Guardar cambios",
            command=guardar,
            fg_color=self.colores["verde"]
        ).pack(fill="x", pady=(16, 4))

        ctk.CTkButton(
            cuerpo,
            text="Cancelar",
            command=dialogo.destroy
        ).pack(fill="x", pady=4)

        dialogo.wait_visibility()
        dialogo.grab_set()

        self.ventana.wait_window(dialogo)


# ============================================================
# FUNCIÓN PRINCIPAL
# ============================================================

def main() -> int:

    repo = None

    try:

        repo = conectar()

        sistema = SistemaEscuelaConsola(repo)

        if "--consola" in sys.argv:
            if not sistema.iniciar_sesion_consola():
                return 1
            if sistema._sesion_usuario["rol"] not in (
                "ADMINISTRADOR", "JEFE_HORARIOS"
            ):
                print("Este perfil debe ingresar mediante la interfaz gráfica.")
                return 1
            sistema.menu_principal()
        else:
            sistema.iniciar_interfaz()

        return 0

    except (EOFError, KeyboardInterrupt):

        print(
            "\nSesión interrumpida. "
            "Las clases pendientes se descartaron."
        )

        return 130

    except Exception as error:

        print(
            mensaje_error(error),
            file=sys.stderr
        )

        return 1

    finally:

        if repo is not None:

            repo.cerrar()

            print("Conexión cerrada.")


if __name__ == "__main__":
    raise SystemExit(main())