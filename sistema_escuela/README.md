# Sistema Escuela · Horarios

Este proyecto guarda una plantilla semanal de clases. El motor predeterminado es Oracle. Los adaptadores de PostgreSQL y SQLite usan el mismo servicio y las mismas reglas.

## Prueba en un minuto

Con Python 3.10 o posterior y SQLite 3.37 o posterior, abrí la carpeta descomprimida `sistema_escuela` y ejecutá lo siguiente desde esa carpeta.

```bash
python probar_sqlite.py
python -m unittest discover -v
```

El primer comando trabaja en memoria y termina con **3 clases y 2 auditorías**. El primer lote se guarda completo. El segundo cruza una clase e invade el receso. Solo queda registrado el rechazo. La demostración en memoria se puede repetir sin modificar una base existente.

Si el sistema usa `python3` o `py`, sustituí `python` por ese comando.

## 1. Configurar la conexión

El módulo `horarios/config.py` lee el entorno del proceso. La plantilla `.env.example` enumera las variables. Para usar un archivo local de variables, configuralo en el IDE o en el gestor de procesos. El programa por sí solo lee `os.environ`.

| Motor | Variables | Instalación del controlador |
|---|---|---|
| Oracle | `DB_ENGINE=oracle`, `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN` | `python -m pip install -r requirements-oracle.txt` |
| PostgreSQL | `DB_ENGINE=postgres`, `PGHOST`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` y, si se necesita, `PGPORT` | `python -m pip install -r requirements-postgres.txt` |
| SQLite | `DB_ENGINE=sqlite` y `SQLITE_PATH` opcional. El valor inicial es `horarios.sqlite3` | Usa la biblioteca estándar de Python |

Si falta una variable obligatoria, la fábrica indica su nombre y detiene la conexión. La selección de motor nunca cambia automáticamente a otra base. Las contraseñas se proporcionan fuera del código. No subás archivos con credenciales al repositorio.

### Oracle

El DSN puede tener la forma `host:puerto/nombre_del_servicio`. Usá una cuenta de aplicación con acceso al esquema correspondiente. Por ejemplo, en Bash se pueden solicitar los valores sin escribir la contraseña en el historial.

```bash
export DB_ENGINE=oracle
read -r -p "Usuario Oracle " ORACLE_USER
read -r -p "DSN Oracle " ORACLE_DSN
read -r -s -p "Contraseña Oracle " ORACLE_PASSWORD
printf '\n'
export ORACLE_USER ORACLE_DSN ORACLE_PASSWORD
python -m pip install -r requirements-oracle.txt
python -m horarios inicializar
```

La instalación ejecuta `sql/oracle.sql` una vez. También se puede correr ese archivo directamente en SQL Developer como script. Elegí una de las dos vías. Usá un esquema vacío con permisos y cuota para crear las tablas e índices. El DDL de Oracle puede confirmar cambios de forma implícita y se mantiene separado de las transacciones de clases.

### SQLite con persistencia en disco

En PowerShell, sobre un archivo nuevo y desde la raíz del proyecto, ejecutá lo siguiente.

```powershell
$env:DB_ENGINE = "sqlite"
$env:SQLITE_PATH = "escuela.sqlite3"
python -m horarios inicializar
python -m horarios demo
python -m horarios ver
```

En Bash, las dos variables se establecen con `export DB_ENGINE=sqlite` y `export SQLITE_PATH=escuela.sqlite3`. Usá los mismos tres comandos de Python. Reservá `:memory:` para trabajar dentro de un solo proceso.

### PostgreSQL y cambios de motor

Definí las variables de la tabla para la base destino e instalá el controlador seleccionado. Ejecutá `python -m horarios inicializar` una sola vez por esquema nuevo. Después podés usar `python -m horarios ver` para comprobar la conexión. La aplicación carga únicamente el controlador seleccionado.

Cambiar `DB_ENGINE` dirige las operaciones a la otra base. Si querés conservar registros existentes, también hay que migrar los datos al esquema destino, mantener las referencias y sincronizar los generadores de identificadores. La inicialización solo crea la estructura.

## 2. Cargar y comprobar horarios

| Comando | Efecto |
|---|---|
| `python -m horarios inicializar` | Crea las ocho tablas y sus índices. Se ejecuta una vez en un esquema vacío. |
| `python -m horarios demo` | Carga catálogos ficticios y dos lotes en tablas vacías de prueba. |
| `python -m horarios ver` | Lista los identificadores disponibles, los bloques, las clases y las auditorías. |
| `python -m horarios validar ejemplos/lote.json` | Muestra si se puede guardar el lote en ese momento. No escribe ni reserva horarios. |
| `python -m horarios guardar ejemplos/lote.json` | Bloquea las agendas, vuelve a validar y guarda todo el lote o solo los motivos del rechazo. |

El archivo de ejemplo agrega dos clases del martes después de la demostración en una base nueva con identificadores desde 1. Para otros datos, consultá los identificadores con `ver`. Cada fila se representa así.

```json
[
  {
    "docente_id": 1,
    "materia_id": 1,
    "grupo_id": 1,
    "dia": 2,
    "bloque": {"jornada_id": 1, "inicio_min": 560, "fin_min": 620}
  }
]
```

Los minutos se cuentan desde medianoche en hora local. El día 1 es lunes y el 7 es domingo. En el ejemplo, 560 es 09:20 y 620 es 10:20. Las fechas de auditoría se registran en UTC.

### Uso desde Python

Este ejemplo parte de tablas instaladas y vacías. Las altas de catálogo comparten una transacción. El servicio abre su propia transacción al guardar las clases.

```python
from horarios import Asignacion, Bloque, Grupo, JornadaConfig, ServicioHorarios
from horarios.config import crear_repositorio

repo = crear_repositorio()
try:
    with repo.transaccion():
        turno = repo.crear_jornada(JornadaConfig("MATUTINA", 420, 720, 540))
        materia = repo.crear_materia("Ciencias")
        docente = repo.crear_docente("Elena López", [materia])
        grupo = repo.crear_grupo(Grupo("8A", turno))
        bloque = Bloque(turno, 560, 620)
        repo.crear_bloque(bloque)

    servicio = ServicioHorarios(repo)
    lote = [Asignacion(docente, materia, grupo, 1, bloque)]
    resultado = servicio.guardar_lote(lote)
    if resultado.aceptado:
        print("Auditoría", resultado.auditoria_id)
        with repo.transaccion(escritura=False):
            print(repo.listar_asignaciones(resultado.auditoria_id))
    else:
        print(*resultado.errores, sep="\n")
finally:
    repo.cerrar()
```

## 3. Reglas y garantías

Se usa **una plantilla semanal activa por esquema**. Cada grupo pertenece a una jornada. Un docente puede trabajar en ambas y acumula como máximo **36 horas de reloj semanales**, equivalentes a 2.160 minutos de clase. El receso no suma carga. Para manejar varias semanas fechadas o períodos académicos simultáneos habría que agregar una clave de período al modelo, a la validación y a las restricciones únicas.

Las ventanas se guardan en `jornadas_config`. Estas son las horas de la demostración y pueden sustituirse al crear los catálogos. La duración de la clase es la diferencia entre los extremos de su bloque.

| Jornada | Ventana de ejemplo | Receso de 20 minutos |
|---|---|---|
| MATUTINA | 07:00–12:00 | 09:00–09:20 |
| VESPERTINA | 13:00–18:00 | 15:00–15:20 |

| Regla | Comprobación de Python | Respaldo de la base |
|---|---|---|
| Carga semanal | Suma los minutos guardados y propuestos por docente, en ambas jornadas. | El servicio serializa las escrituras de cada agenda antes de leer la carga. |
| Solapamiento | Compara intervalos del mismo día por docente y por grupo. Incluye las filas del lote y las anteriores. | Dos restricciones `UNIQUE` impiden repetir el inicio de una clase para el docente o el grupo en el mismo día. |
| Receso y jornada | Revisa la ventana, el bloque registrado y cualquier intersección con el receso al configurar o asignar bloques. | `CHECK` fija 20 minutos y comprueba límites. Las claves foráneas exigen el bloque exacto y la jornada del grupo. |
| Especialidad | Rechaza al docente que no esté habilitado para la materia. | La clave compuesta exige que exista el par docente y materia. |
| Integridad | Verifica los identificadores y el día. | Se aplican claves primarias, foráneas, campos obligatorios y día de 1 a 7. |

La regla de cruce es `inicio_a < fin_b and inicio_b < fin_a`. Una clase puede terminar a las 09:00 y la siguiente empezar a las 09:20. Una clase de 08:30 a 09:30 invadiría el receso.

**Todas las asignaciones de la aplicación deben pasar por `ServicioHorarios.guardar_lote`.** Una escritura SQL directa podría eludir el cálculo semanal, los cruces con distinto inicio y la comparación entre un bloque y el receso de otra tabla. Las restricciones de la base siguen protegiendo las claves y los inicios duplicados.

### Qué queda persistido

| Situación | Clases nuevas | Auditoría nueva |
|---|---:|---|
| Vista previa | 0 | Ninguna |
| Lote válido con N filas | N | Una fila `ACEPTADO` con su cantidad y lista de errores vacía |
| Rechazo de negocio, incluido un lote vacío | 0 | Una fila `RECHAZADO` con los motivos |
| Fallo al insertar el lote | 0 | Se revierte también la auditoría provisional |
| JSON mal formado o estructura ilegible | 0 | Ninguna. El error se detecta antes del servicio |

El servicio bloquea primero a los docentes y después a los grupos, por identificador ascendente. En Oracle y PostgreSQL usa `SELECT … FOR UPDATE` con `READ COMMITTED`. La lectura posterior incorpora lo confirmado por el escritor anterior. En SQLite se reserva la escritura mediante `BEGIN IMMEDIATE`. Usá una conexión independiente por operación concurrente.

El repositorio ejecuta el lote con `executemany`. La transacción hace un solo `commit()` al terminar. Ante una excepción llama a `rollback()` y propaga el error. La vista previa es informativa y el guardado vuelve a validar dentro de la transacción.

## 4. Modelo relacional

```mermaid
erDiagram
    docentes ||--o{ especialidades_docente : posee
    materias ||--o{ especialidades_docente : habilita
    jornadas_config ||--o{ grupos : organiza
    jornadas_config ||--o{ bloques_jornada : define
    especialidades_docente ||--o{ asignaciones : permite
    grupos ||--o{ asignaciones : recibe
    bloques_jornada ||--o{ asignaciones : delimita
    auditoria_validaciones ||--o{ asignaciones : registra
```

El diagrama completo con campos está en `docs/horarios.mmd` y `docs/horarios.png`. El archivo `sql/modelo.dbml` documenta las claves compuestas y las cardinalidades en un formato independiente del motor.

- **Docentes y materias** se relacionan muchos a muchos mediante `especialidades_docente`. La clave primaria es `(docente_id, materia_id)`.
- **Jornadas** definen ventanas y recesos. La clave de un bloque es `(jornada_id, inicio_min, fin_min)`, lo que admite bloques alternativos de distinta duración.
- **Grupos y bloques** comparten la misma jornada en cada asignación mediante dos claves foráneas compuestas. La combinación `(id, jornada_id)` de grupos es única para poder referenciarla.
- **Auditoría** identifica cada lote con un ID generado. Una validación aceptada vincula sus clases mediante `asignaciones.auditoria_id`. En un rechazo, los mensajes se conservan en `errores_json` sin crear clases.

## 5. Portabilidad y organización

| Decisión | Oracle | PostgreSQL | SQLite |
|---|---|---|---|
| DDL incluido | `sql/oracle.sql` | `sql/postgres.sql` | `sql/sqlite.sql` |
| Identificadores | `NUMBER(10) GENERATED BY DEFAULT AS IDENTITY` | `BIGINT GENERATED BY DEFAULT AS IDENTITY` | `INTEGER PRIMARY KEY` |
| Minutos y nombres | `NUMBER` y `VARCHAR2` | `SMALLINT` y `VARCHAR` | `INTEGER` y `TEXT` con tablas `STRICT` |
| Fecha UTC y errores | `TIMESTAMP(6)` y `CLOB` | `TIMESTAMP(6)` y `TEXT` | `TEXT` en ISO 8601 y `TEXT` para JSON |
| Parámetros | `:p_nombre` | `%(p_nombre)s` | `:p_nombre` |
| ID generado | `RETURNING id INTO :p_id_nuevo` | `RETURNING id` | `lastrowid` |

La conexión SQLite activa `PRAGMA foreign_keys = ON` en cada apertura. La traducción de marcadores de PostgreSQL opera únicamente sobre las consultas fijas de la aplicación. Los valores se envían en diccionarios separados del texto SQL.

| Módulo | Responsabilidad |
|---|---|
| `horarios/dominio.py` | Tipos, intervalos y función pura de validación. |
| `horarios/repository.py` | Contrato `HorarioRepository` definido con `Protocol`. |
| `horarios/servicio.py` | Vista previa, bloqueo, validación y guardado atómico. |
| `horarios/sql_repository.py` | Lecturas, escrituras y transacciones DB-API compartidas. |
| `horarios/adaptadores.py` | Diferencias de los tres controladores y sus dialectos SQL. |
| `horarios/config.py` | Selección de motor y credenciales del entorno. |
| `horarios/__main__.py` y `horarios/ejemplo.py` | Consola y datos ficticios para pruebas. |

El servicio lee la plantilla semanal completa para validar. En instalaciones con muchas clases se puede reducir esa lectura a las agendas de los docentes y grupos afectados, conservando toda la semana de cada docente.

## 6. Verificación

La batería local corre con `python -m unittest discover -v`. Incluye casos de 36 horas exactas y de un minuto adicional, dos solicitudes simultáneas con inicios distintos, recesos, especialidades, lecturas desde una segunda conexión, restricciones directas de la base y reversión al fallar la segunda fila. Las pruebas unitarias de Oracle usan una conexión simulada.

**Prueba con el motor real seleccionado.** En una base de pruebas vacía, definí las variables e instalá el controlador. Ejecutá estos comandos en lugar de la demostración.

```bash
python -m horarios inicializar
python -m tests.verificar_motor
python -m horarios ver
```

Si ya instalaste el DDL en las tablas vacías, omití el primer comando. La prueba conserva los catálogos ficticios, tres clases y dos auditorías para inspección. Fuerza un inicio duplicado en la segunda fila y comprueba que se reviertan el lote y su auditoría provisional.

**Batería completa sobre PostgreSQL.** Definí las variables `PG*` de una base de prueba cuyo usuario pueda crear esquemas. En Bash ejecutá `PRUEBAS_POSTGRES=1 python -m unittest discover -v`. Cada prueba de integración crea un esquema de nombre aleatorio y al terminar elimina exclusivamente ese esquema. En PowerShell usá `$env:PRUEBAS_POSTGRES = "1"` antes del comando de pruebas y retirala después con `Remove-Item Env:PRUEBAS_POSTGRES`.

### Referencias técnicas

- [Variables enlazadas en python-oracledb](https://python-oracledb.readthedocs.io/en/latest/user_guide/bind.html) y [gestión de transacciones](https://python-oracledb.readthedocs.io/en/latest/user_guide/txn_management.html).
- [Oracle SQL para crear tablas](https://docs.oracle.com/en/database/oracle/oracle-database/19/sqlrf/CREATE-TABLE.html) y [aislamiento de transacciones](https://docs.oracle.com/en/database/oracle/oracle-database/19/sqlrf/SET-TRANSACTION.html).
- [Parámetros de psycopg](https://www.psycopg.org/psycopg3/docs/basic/params.html) y [bloqueos de PostgreSQL](https://www.postgresql.org/docs/current/explicit-locking.html).
- [Transacciones de SQLite](https://www.sqlite.org/lang_transaction.html), [claves foráneas](https://www.sqlite.org/foreignkeys.html) y [tablas estrictas](https://www.sqlite.org/stricttables.html).
