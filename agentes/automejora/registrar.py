"""Registro de correcciones de Mario, un archivo por repo: `<raíz git>/.nucleo/correcciones.jsonl`.

`anotar` escribe en un buzón fuera de git y `publicar`, sin modelo, lleva sus filas a la rama principal por una PR.
En un repo con la carpeta `.automejora/correcciones/`, `anotar` añade la fila al registro de esa carpeta, en la copia de
trabajo, para que vaya en la PR del trabajo: ni buzón ni `publicar`.

Sale del `anotar_correccion.py` que borró #440 (`de43bfb^`) con los 3 cambios de AD-23: ruta por repo,
la orden `regla` y `clases` sin la tabla «Regla ↔ mecanismo». Solo biblioteca estándar. Esquema y órdenes:
`automejora/README.md`.

  python3 -I registrar.py anotar "<error>" --correcto "<qué quería Mario>" --clase <clase> \\
      [--issue owner/repo#n] [--arnes claude|claudian|otro] [--quien <bot>] [--regla "<check>"]
  python3 -I registrar.py regla <n> "<check o línea que lo cubre>" [--nueva]
  python3 -I registrar.py checks [--lineas n[,n…]]
  python3 -I registrar.py clases [--todos [--raiz <carpeta>]]
  python3 -I registrar.py repartir --repo <owner/repo> [--repo …] --a <copia> [--desde <global>]
  python3 -I registrar.py publicar [--aviso] [--buzon <archivo>]

Salidas: 0 bien; 2 uso inválido, fuera de git, repo sin `origin`, perfil con `registro: false`, fila inexistente o
`regla` con forma de check que no resuelve (no escribe nada); 1 línea rota en un registro, `regla` de tipo check sin
resolver, clase candidata (sin regla, o con una regla y 2 filas posteriores a ella), fila que no casa al repartir, o
algo sin publicar. `publicar --aviso` es el `precheck` de Orca, que solo arranca el agente con 0: 0 si algo falló, 3 si no.
"""
import argparse
import ast
import contextlib
import fcntl
import fnmatch
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import NamedTuple

NUCLEO = Path(__file__).resolve().parents[1]
GLOBAL = Path.home() / ".local" / "state" / "mario-nucleo" / "correcciones.jsonl"
BUZON = GLOBAL.with_name("correcciones-pendientes.jsonl")
REGISTRO = ".nucleo/correcciones.jsonl"
REGISTRO_PROPIO = ".automejora/correcciones/correcciones.jsonl"  # el del repo que no depende del núcleo
RAMA = "correcciones/pendientes"  # la conoce `github_pendientes.py` de mariomina/.github, que fusiona su PR
REPO_NUCLEO = "mariomina/mario-nucleo"
SIN_TRABAJO = 3
RAIZ = Path.home() / "Documentos" / "Mario"
CLASE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
ISSUE = re.compile(r"[\w.-]+/[\w.-]+#[1-9][0-9]*")
TIPO = re.compile(r"^[ \t]*tipo-repo:[ \t]*([a-z-]+)[ \t]*$", re.M)
# La variable de sesión nombra el arnés que anota.
SESION_ARNES = (("CLAUDE_CODE_SESSION_ID", "claude"),)
PODAR = {".git", "node_modules", ".venv", "__pycache__"}
# Contrato C4: la forma del valor de `regla` dice su tipo. Un `ruff:<CÓDIGO>`, o una ruta bajo una carpeta de
# prueba (con `::Clase::test` opcional), es de tipo check y tiene que resolver; cualquier otra cosa es de tipo
# línea y la juzga quien la lee.
RUFF = re.compile(r"ruff:([A-Z]+[0-9]+)")
RUFF_TOML = "automejora/ruff.toml"
# Las mismas carpetas que recorre el bucle de tests de `.github/workflows/pr.yml`; `tests/test_registrar.py` lo
# comprueba. Cuando S1 traiga `automejora/comprobar.py` (AD-59), la lista pasa allí y esta se borra.
CARPETAS_DE_PRUEBA = ("tests", "*/tests", "skills/*/*/tests", "bots/*/tests", "adaptadores/*/tests")


def salir(mensaje, codigo):
    print(mensaje, file=sys.stderr)
    raise SystemExit(codigo)


def arnes_de_sesion(env):
    """Arnés de la sesión: `claude` con CLAUDE_CODE_SESSION_ID, o `otro` si no está."""
    for variable, nombre in SESION_ARNES:
        if env.get(variable):
            return nombre
    return "otro"


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def origin_de(carpeta=None):
    """`owner/repo` del remoto `origin` de `carpeta` (por defecto, el directorio actual); vacío si no lo tiene.

    Es el nombre de hoy del repo: el mismo que `anotar` escribe en el campo `repo` de cada fila nueva.
    """
    donde = ("-C", str(carpeta)) if carpeta else ()
    url = git(*donde, "remote", "get-url", "origin")
    if not url:
        return ""
    return url.rstrip("/").removesuffix(".git").replace(":", "/").split("/", 1)[-1].split("github.com/")[-1]


def raiz_git():
    raiz = git("rev-parse", "--show-toplevel")
    if not raiz:
        salir("registrar.py: el directorio actual no está en un repo git; ejecútalo dentro del repo donde pasó la corrección", 2)
    return Path(raiz)


def registro_activo(raiz, nucleo):
    """False si el perfil del `tipo-repo` del repo dice `registro: false`; sin cabecera o sin perfil, True."""
    agentes = raiz / "AGENTS.md"
    tipo = TIPO.search(agentes.read_text(encoding="utf-8")) if agentes.is_file() else None
    perfil = nucleo / "perfiles" / f"{tipo.group(1)}.json" if tipo else None
    if perfil is None or not perfil.is_file():
        return True
    return json.loads(perfil.read_text(encoding="utf-8")).get("registro", True) is not False


def clase(texto):
    if not CLASE.fullmatch(texto):
        raise argparse.ArgumentTypeError(f"{texto!r}: la clase va en kebab-case (p. ej. de-dentro-afuera)")
    return texto


def lineas_pedidas(texto):
    if not all(parte.strip().isdigit() and int(parte) >= 1 for parte in texto.split(",") if parte.strip()):
        raise argparse.ArgumentTypeError(f"{texto!r}: --lineas son números de línea separados por comas (p. ej. 15,16)")
    return texto


def issue(texto):
    if texto and not ISSUE.fullmatch(texto):
        raise argparse.ArgumentTypeError(f"{texto!r}: la issue va como owner/repo#n (p. ej. mariomina/mario-nucleo#20)")
    return texto


@contextlib.contextmanager
def cerrojo(registro):
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.with_name(registro.name + ".lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


@contextlib.contextmanager
def cerrojo_de_carpeta(carpeta):
    """Como `cerrojo`, sobre la propia carpeta: no deja ningún archivo que el repo tenga que ignorar."""
    fd = os.open(carpeta, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


class Fila(NamedTuple):
    """Una fila del registro con sus dos números, que una línea en blanco separa.

    `linea` es la línea del archivo, la que nombra `checks` y la que toma `checks --lineas` del diff de la PR.
    `n` es el número de fila, el que toma `regla <n>`. Quien nombre una, nombra las dos.
    """
    linea: int
    n: int
    cruda: bytes
    dato: dict


def lineas(registro, solo=None):
    """Filas del registro en bytes, con sus dos números; sale con 1 si una no es un objeto JSON.

    Con `solo`, un conjunto de números de línea, solo se leen y se validan esas: a quien pregunta por las
    filas que una PR añade no le incumbe una línea vieja con el JSON roto, y el registro es de solo añadir.
    Las líneas que `solo` deja fuera cuentan igual para el número de fila.
    """
    if not registro.exists():
        return []
    salida, n = [], 0
    for numero, linea in enumerate(registro.read_bytes().split(b"\n"), 1):
        if not linea.strip():
            continue
        n += 1
        if solo is not None and numero not in solo:
            continue
        try:
            dato = json.loads(linea)
        except ValueError as e:
            salir(f"{registro}:{numero}: JSON roto ({e}); corrige o borra esa línea a mano", 1)
        if not isinstance(dato, dict):
            salir(f"{registro}:{numero}: la línea no es un objeto JSON; corrige o borra esa línea a mano", 1)
        salida.append(Fila(numero, n, linea, dato))
    return salida


def leer(registro):
    return [f.dato for f in lineas(registro)]


def _casa(partes, patron):
    trozos = patron.split("/")
    return len(partes) == len(trozos) and all(fnmatch.fnmatchcase(p, t) for p, t in zip(partes, trozos))


def bajo_carpeta_de_prueba(ruta, carpetas=CARPETAS_DE_PRUEBA):
    """Si `ruta` cuelga de una de las carpetas de prueba. La propia carpeta no cuenta: hace falta un archivo."""
    partes = PurePosixPath(ruta).parts
    if len(partes) < 2 or ruta.startswith("/") or ".." in partes:
        return False
    return any(_casa(partes[:i], patron) for i in range(1, len(partes)) for patron in carpetas)


def es_check(regla, carpetas=CARPETAS_DE_PRUEBA):
    """Si el valor de `regla` tiene forma de check (C4). La forma lo dice, no lo que haya detrás.

    Tiene que ser el valor entero, sin texto alrededor: «el test X lo cubre» es de tipo línea.
    """
    valor = str(regla or "")
    if not valor or valor != valor.strip() or any(c.isspace() for c in valor):
        return False
    return bool(RUFF.fullmatch(valor)) or bajo_carpeta_de_prueba(valor.split("::", 1)[0], carpetas)


def _mas_especifico(codigo, prefijos):
    """Largo del prefijo más específico que cubre a `codigo`; -1 si ninguno (`ALL` cubre con largo 0)."""
    return max((0 if p == "ALL" else len(p) for p in prefijos if p == "ALL" or codigo.startswith(p)), default=-1)


def _ruff_activa(codigo, nucleo):
    """Vacío si `automejora/ruff.toml` activa ese código; si no, qué falta.

    Como ruff, gana el prefijo más específico y el empate lo gana `ignore`: con `select = ["F811"]` e
    `ignore = ["F"]`, el código sigue activo.

    Límite conocido: se mira el prefijo, no el catálogo de ruff. Un código inventado con un prefijo activo
    (`ruff:F99999` con `select = ["F"]`) resuelve. Saber si el código existe exige preguntárselo a ruff, que
    este repo no instala todavía: lo trae la historia 8.1 de E08 con `automejora/comprobar.py` (AD-54).
    """
    toml = nucleo / RUFF_TOML
    if not toml.is_file():
        return f"la `regla` nombra `ruff:{codigo}` y no existe `{RUFF_TOML}`"
    try:
        datos = tomllib.loads(toml.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        return f"la `regla` nombra `ruff:{codigo}` y `{RUFF_TOML}` no es TOML válido ({e})"
    lint = datos.get("lint", datos)
    select = [str(x) for x in (*lint.get("select", []), *lint.get("extend-select", []))]
    ignore = [str(x) for x in (*lint.get("ignore", []), *lint.get("extend-ignore", []))]
    activa, apaga = _mas_especifico(codigo, select), _mas_especifico(codigo, ignore)
    if activa < 0:
        return f"la `regla` nombra `ruff:{codigo}`, un código que `{RUFF_TOML}` no activa"
    if apaga >= activa:
        return f"la `regla` nombra `ruff:{codigo}`, un código que `{RUFF_TOML}` apaga en `lint.ignore`"
    return ""


def _define(cuerpo, nombre):
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == nombre for n in cuerpo)


def _recogible(fuente, ruta, nombres):
    """Vacío si un corredor puede recoger ese `::…`; si no, qué le falta.

    C4 admite las dos formas: `<ruta>::<Clase>::<test>` y `<ruta>::<test>`. Con un solo nombre vale la clase,
    el test que define cualquier clase del archivo, o la función suelta del módulo: quien escribe la `regla`
    no tiene por qué saber en qué clase cayó el test.

    El nombre del test empieza por `test`, el prefijo que recogen `unittest` y `pytest`: `::Uno::setUp` nombra
    un método que existe y que ningún corredor ejecuta solo. Solo se miran las clases del primer nivel del
    archivo y los `def` del primer nivel del módulo o de esas clases; los límites de leer la forma con `ast`
    en vez de preguntárselo al corredor están en «Las dos formas de `regla`» de `automejora/README.md`.
    """
    try:
        arbol = ast.parse(fuente)
    except SyntaxError as e:
        return f"la `regla` nombra `{ruta}`, que no es Python válido ({e.msg}, línea {e.lineno})"
    clases = {n.name: n.body for n in arbol.body if isinstance(n, ast.ClassDef)}
    if len(nombres) == 2:
        clase, test = nombres
        if clase not in clases:
            return f"la `regla` nombra `{clase}`, que `{ruta}` no define como clase"
        if not test.startswith("test"):
            return f"la `regla` nombra `{test}`, que no empieza por `test` y ningún corredor recoge solo"
        if not _define(clases[clase], test):
            return f"la `regla` nombra `{test}`, que `{ruta}` no define dentro de `{clase}`"
        return ""
    solo = nombres[0]
    if solo in clases:
        return ""
    if not solo.startswith("test"):
        return (f"la `regla` nombra `{solo}`, que `{ruta}` no define como clase y que no empieza por `test`,"
                " así que ningún corredor lo recoge")
    if _define(arbol.body, solo) or any(_define(c, solo) for c in clases.values()):
        return ""
    return f"la `regla` nombra `{solo}`, que `{ruta}` no define ni como clase ni como test"


def resuelve(regla, raiz, nucleo=NUCLEO):
    """Vacío si esa `regla` de tipo check resuelve; si no, qué le falta, en una frase (AD-58).

    Resolver es que el check exista y tenga la forma de lo que un corredor recoge: el código de ruff activo,
    el archivo `test*.py` en disco y, si la `regla` lo nombra, la clase o el test (nombre que empieza por
    `test`) que haya tras `::`. Los límites de mirar la forma están en `automejora/README.md`.
    """
    valor = str(regla).strip()
    if m := RUFF.fullmatch(valor):
        return _ruff_activa(m.group(1), nucleo)
    ruta, sep, cola = valor.partition("::")
    if not (raiz / ruta).is_file():
        return f"la `regla` nombra `{ruta}`, que no es un archivo de este repo"
    if not (ruta.endswith(".py") and PurePosixPath(ruta).name.startswith("test")):
        return f"la `regla` nombra `{ruta}`, que no es un `test*.py` y ningún corredor recoge"
    if not sep:
        return ""
    nombres = cola.split("::")
    if len(nombres) > 2 or not all(n.isidentifier() for n in nombres):
        return (f"la `regla` escribe `{valor}`; tras la ruta va `::test` o `::Clase::test`,"
                " con nombres de Python")
    return _recogible((raiz / ruta).read_text(encoding="utf-8", errors="replace"), ruta, nombres)


def validar_regla(regla, raiz, nucleo=NUCLEO):
    """Corta con 2 si el valor tiene forma de check y no resuelve (E08-REQ-25); el de tipo línea pasa."""
    if es_check(regla) and (motivo := resuelve(regla, raiz, nucleo)):
        salir(f"registrar.py: {motivo}; arréglalo o escribe la regla en palabras, que es de tipo línea", 2)


def checks(a, nucleo=NUCLEO):
    """Resuelve las `regla` de tipo check del registro; sale con 1 nombrando `archivo:línea` (E08-REQ-26).

    El aviso trae también el número de fila, que es lo que toma `regla <n>`: una línea en blanco separa las
    dos cuentas y, sin la segunda, quien lee `archivo:3` corrige otra fila.

    Con `--lineas` solo cuentan esas líneas, de principio a fin: una línea vieja con el JSON roto no hace
    fallar a quien pregunta por las filas que añade una PR. Sin `--lineas`, el registro entero tiene que
    ser JSON válido.
    """
    raiz = raiz_git()
    registro = raiz / ".nucleo" / "correcciones.jsonl"
    nombre = registro.relative_to(raiz)
    solo = None if a.lineas is None else {int(n) for n in a.lineas.split(",") if n.strip()}
    mirados, rotas = 0, 0
    for fila in lineas(registro, solo):
        if not es_check(fila.dato.get("regla")):
            continue
        mirados += 1
        if motivo := resuelve(str(fila.dato["regla"]).strip(), raiz, nucleo):
            print(f'{nombre}:{fila.linea}: {motivo}; es la fila {fila.n} (`registrar.py regla {fila.n} "…"`)',
                  file=sys.stderr)
            rotas += 1
    print(f"{mirados} regla{'s' * (mirados != 1)} de tipo check · {rotas} sin resolver")
    return 1 if rotas else 0


def añadir(registro, fila):
    """Añade la fila al final de `registro`, con el cerrojo ya tomado; devuelve su número."""
    n = len(lineas(registro)) + 1
    previo = registro.read_bytes() if registro.exists() else b""
    with registro.open("ab") as f:
        f.write((b"\n" if previo and not previo.endswith(b"\n") else b"")
                + (json.dumps(fila, ensure_ascii=False) + "\n").encode("utf-8"))
    return n


def anotar(a, nucleo):
    raiz = raiz_git()
    if not registro_activo(raiz, nucleo):
        salir("registrar.py: el perfil de este repo tiene registro: false; no se anota aquí", 2)
    error, correcto = a.error.strip(), a.correcto.strip()
    if not error or not correcto:
        salir("registrar.py: el error y --correcto no pueden estar vacíos", 2)
    validar_regla(a.regla.strip(), raiz, nucleo)
    repo = origin_de()
    if not repo:
        salir("registrar.py: el repo no tiene remoto `origin`, así que la corrección no podría publicarse; anótala "
              "desde un repo con remoto", 2)
    fila = {"fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "arnes": a.arnes or arnes_de_sesion(os.environ), "repo": repo,
            "error": error, "correcto": correcto, "regla": a.regla.strip(),
            "clase": a.clase, "issue": a.issue or "",
            "quien": a.quien.strip() or os.environ.get("ORCA_AGENT_SESSION_ID", "")}
    propio = raiz / REGISTRO_PROPIO
    if propio.parent.is_dir():
        with cerrojo_de_carpeta(propio.parent):
            n = añadir(propio, fila)
        print(f"Anotada ({n} en {propio}); inclúyela en un commit de la PR de este trabajo.")
        return 0
    with cerrojo(BUZON):
        n = añadir(BUZON, fila)
    print(f"Anotada ({n} en {BUZON}); `registrar.py publicar` la lleva a {repo}.")
    return 0


def poner_regla(a, nucleo=NUCLEO):
    """Pone la regla de la fila n. Si la fila ya tenía una, el cambio es un renombre o un recorte y conserva desde
    cuándo rige, así que las recaídas siguen contando; con `--nueva` es otra regla y la cuenta empieza ahora."""
    raiz = raiz_git()
    registro = raiz / ".nucleo" / "correcciones.jsonl"
    regla = a.regla.strip()
    if not regla:
        salir("registrar.py: la regla no puede estar vacía", 2)
    validar_regla(regla, raiz, nucleo)
    with cerrojo(registro):
        filas = lineas(registro)
        if not 1 <= a.n <= len(filas):
            salir(f"registrar.py: la fila {a.n} no existe; {registro} tiene {len(filas)} filas", 2)
        fila = filas[a.n - 1]
        conserva = bool(fila.dato.get("regla")) and not a.nueva
        fila.dato["regla"] = regla
        if not conserva:
            fila.dato["regla_fecha"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        crudas = registro.read_bytes().split(b"\n")
        crudas[fila.linea - 1] = json.dumps(fila.dato, ensure_ascii=False).encode("utf-8")
        tmp = registro.with_name(registro.name + ".tmp")
        tmp.write_bytes(b"\n".join(crudas))
        tmp.replace(registro)
    print(f"Fila {a.n}: " + ("texto de la regla cambiado; conserva su fecha y sus recaídas (si es otra regla, repite "
                              "con --nueva)." if conserva else "regla puesta; rige desde ahora."))
    return 0


def registros_de(raiz):
    """`.nucleo/correcciones.jsonl` de cada copia bajo `raiz`, sin entrar en .git ni en dependencias."""
    for carpeta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas[:] = sorted(d for d in subcarpetas if d not in PODAR)  # el orden del disco cambia
        if os.path.basename(carpeta) == ".nucleo" and "correcciones.jsonl" in archivos:
            yield Path(carpeta, "correcciones.jsonl")


def identidad_de(registro):
    """Identidad del repo de una copia: su `--git-common-dir`, igual en el worktree y en la copia del mismo repo."""
    carpeta = registro.parent.parent
    comun = subprocess.run(["git", "-C", str(carpeta), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, check=False)
    return Path(comun.stdout.strip()).resolve() if comun.returncode == 0 and comun.stdout.strip() else carpeta.resolve()


def clases_con_regla(filas):
    return {f.get("clase") for f in filas if f.get("regla")}


def instante(texto):
    """El instante ISO 8601 de `texto` (sin zona, UTC); None si falta o no se puede leer. Se comparan instantes, no texto."""
    try:
        t = datetime.fromisoformat(str(texto))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


class Vigente(NamedTuple):
    """La regla más reciente de una clase: su texto y desde cuándo rige (None si ninguna fecha se puede leer)."""
    regla: str
    desde: "datetime | None"


class Regla(NamedTuple):
    """Una regla que existe para una clase: su texto, dónde está (`núcleo` o el `owner/repo`), desde cuándo rige (None si
    su fecha no se puede leer) y cuántas filas de la clase tienen fecha posterior a ella."""
    regla: str
    donde: str
    desde: "datetime | None"
    posteriores: int


def reglas_vigentes(filas):
    """{clase: Vigente} de las clases con `regla`. Una regla rige desde su `regla_fecha` (la pone `regla <n>`); la
    fila antigua que no la tiene, o la tiene rota, usa su `fecha`: es una aproximación, la de la corrección y no la de
    la regla. Con varias reglas gana la más reciente, y a igual instante la última fila."""
    vigentes = {}
    for f in filas:
        if not f.get("regla") or not f.get("clase"):
            continue
        desde = instante(f.get("regla_fecha")) or instante(f.get("fecha"))
        previa = vigentes.get(f["clase"])
        if previa is None or previa.desde is None or (desde is not None and desde >= previa.desde):
            vigentes[f["clase"]] = Vigente(str(f["regla"]), desde)
    return vigentes


def _posteriores(filas, vigente):
    """Cuántas de `filas` tienen `fecha` posterior a la de la regla vigente; 0 si una de las dos no se puede leer."""
    if vigente is None or vigente.desde is None:
        return 0
    return sum(1 for f in filas if (fecha := instante(f.get("fecha"))) and fecha > vigente.desde)


def _mas_reciente(a, b):
    """La más reciente de dos `Vigente` (o None); una sin fecha legible solo gana a la que falta."""
    if a is None or b is None:
        return a or b
    if a.desde is None or b.desde is None:
        return b if a.desde is None and b.desde is not None else a
    return b if b.desde > a.desde else a


class Decision(NamedTuple):
    """Los datos de una clase candidata, sin juicio. `reglas`: cada regla que existe (la del núcleo y la de cada repo)
    con su sitio, su fecha y sus filas posteriores. `sin_regla_en`: los repos con filas de la clase que no tienen regla
    vigente (ni propia ni del núcleo); vacío si todos la tienen. `repos`: en cuántos repos está la clase, y `sin_nucleo`:
    si el núcleo no tiene regla para ella."""
    reglas: tuple
    sin_regla_en: tuple
    repos: int
    sin_nucleo: bool


def una_linea(texto):
    return " ".join(str(texto).split())


def decidir(filas_por_repo, reglas_del_nucleo):
    """{clase: Decision} de las clases candidatas. La única decisión de `clases` y de `recolector.py`, por clase.

    `filas_por_repo`: una lista de filas por repo (las copias del mismo repo ya unidas); `reglas_del_nucleo`: las
    `reglas_vigentes` del registro del núcleo, {} si no se consulta. Cada clase sale una sola vez. Quién es candidata:

    - Cada fila posterior se asigna a la regla vigente de su repo: la más reciente entre la de ese repo y la del núcleo
      (a igual instante, la del repo). Con regla vigente, la clase es candidata con 2 filas o más posteriores a ella:
      si el núcleo tiene regla, las de todos los repos; si no, las de un mismo repo.
    - Sin regla vigente en un repo, la clase es candidata con 2 filas o más ahí, o si está en 2 repos o más y el
      núcleo no tiene regla para ella. Una regla que solo está en otro repo, que no es el núcleo, no cubre a los demás.

    Qué se muestra de ella no depende de esa decisión: son los datos (`Decision`).
    """
    nombres = {f["clase"] for filas in filas_por_repo for f in filas if f.get("clase")}
    salida = {}
    for nombre in sorted(nombres):
        repos = [fs for fs in ([f for f in filas if f.get("clase") == nombre] for filas in filas_por_repo) if fs]
        nucleo = reglas_del_nucleo.get(nombre)
        por_repo, sin_regla_en, hay_sin_regla = [], [], False
        reglas = []
        for fs in repos:
            repo = next((str(f["repo"]) for f in fs if f.get("repo")), "?")
            local = reglas_vigentes(fs).get(nombre)
            vigente = _mas_reciente(local, nucleo)
            if vigente is None:
                sin_regla_en.append(repo)
                hay_sin_regla = hay_sin_regla or len(fs) >= 2
            else:
                por_repo.append(_posteriores(fs, vigente))
            if local is not None and not (nucleo is not None and local == nucleo):
                reglas.append(Regla(local.regla, repo, local.desde, _posteriores(fs, local)))
        if nucleo is not None:
            todas = [f for fs in repos for f in fs]
            reglas.append(Regla(nucleo.regla, "núcleo", nucleo.desde, _posteriores(todas, nucleo)))
        sin_nucleo = nucleo is None and len(repos) >= 2
        falla = sum(por_repo) >= 2 if nucleo else max(por_repo, default=0) >= 2
        if falla or hay_sin_regla or sin_nucleo:
            reglas.sort(key=lambda r: (r.desde is None, r.desde, r.regla, r.donde))
            salida[nombre] = Decision(tuple(reglas), tuple(sorted(sin_regla_en)), len(repos), nucleo is None)
    return salida


def motivos(decision):
    """Las líneas con los datos de una clase candidata; las escriben `clases` y el informe del recolector."""
    frases = []
    for r in decision.reglas:
        fecha = r.desde.isoformat() if r.desde else "fecha ilegible"
        post = "1 fila posterior" if r.posteriores == 1 else f"{r.posteriores} filas posteriores"
        frases.append(f"regla de {r.donde} ({fecha}): {una_linea(r.regla)}; {post} a ella")
    if decision.sin_regla_en:
        frases.append("sin regla en " + ", ".join(decision.sin_regla_en))
    if decision.sin_nucleo and decision.repos >= 2:
        frases.append(f"el núcleo no tiene regla para esta clase, que está en {decision.repos} repos")
    return frases


def unir_copias(copias):
    """Filas de un repo que está en varias copias (cada una, una lista de `(línea cruda, fila)`). Cada fila cuenta las
    veces que más se repite en una copia, no la suma: una fila que está en dos copias es una sola."""
    vistas = {}
    for copia in copias:
        veces = {}
        for linea, fila in copia:
            veces[linea] = (veces.get(linea, (0, fila))[0] + 1, fila)
        for linea, (n, fila) in veces.items():
            if n > vistas.get(linea, (0, None))[0]:
                vistas[linea] = (n, fila)
    return [fila for n, fila in vistas.values() for _ in range(n)]


def clases(a, nucleo):
    local = raiz_git() / ".nucleo" / "correcciones.jsonl"
    filas = leer(local)
    cuenta = Counter(f.get("clase") for f in filas if f.get("clase"))
    repos, reglas_del_nucleo = {identidad_de(local): [[(f.cruda, f.dato) for f in lineas(local)]]}, {}
    if a.todos:
        for ruta in registros_de(a.raiz):
            repos.setdefault(identidad_de(ruta), []).append([(f.cruda, f.dato) for f in lineas(ruta)])
        reglas_del_nucleo = reglas_vigentes(leer(nucleo / ".nucleo" / "correcciones.jsonl"))
    candidatas = decidir([unir_copias(copias) for copias in repos.values()], reglas_del_nucleo)
    marcadas = set()
    for nombre, n in cuenta.most_common():
        d = candidatas.get(nombre)
        marca = ""
        if d:
            marca = "  ✗ " + "; ".join(motivos(d))
            marcadas.add(nombre)
        print(f"{n:3}  {nombre}{marca}")
    print(f"{len(filas)} filas · {len(cuenta)} clases · {len(clases_con_regla(filas))} clases con regla")
    for nombre, d in candidatas.items():
        if nombre not in marcadas:
            print(f"  ✗ {nombre}: " + "; ".join(motivos(d)))
    if candidatas:
        mal = len(candidatas)
        print(f"{mal} clase{'s' * (mal > 1)} candidata{'s' * (mal > 1)} a una regla: escribe otro check u otra línea "
              "y anótala con `registrar.py regla <n> \"…\" --nueva`")
    return 1 if candidatas else 0


def repartir(a):
    origen = a.desde.read_bytes().split(b"\n")
    filas = []
    for n, linea in enumerate(origen, 1):
        if not linea.strip():
            continue
        try:
            fila = json.loads(linea)
        except ValueError as e:
            salir(f"{a.desde}:{n}: la fila no casa: JSON roto ({e}); no se copia nada", 1)
        if not isinstance(fila, dict):
            salir(f"{a.desde}:{n}: la fila no casa: no es un objeto JSON; no se copia nada", 1)
        filas.append((linea, fila))
    suyas = [linea for linea, fila in filas if fila.get("repo") in a.repo]
    destino = a.a / ".nucleo" / "correcciones.jsonl"
    with cerrojo(destino):
        previas = Counter(f.cruda for f in lineas(destino))
        nuevas = []
        ya = 0
        for linea in suyas:
            if previas[linea]:
                previas[linea] -= 1
                ya += 1
            else:
                nuevas.append(linea)
        if len(nuevas) + ya != len(suyas):
            salir("registrar.py: las filas copiadas y las que ya estaban no suman las del repo", 1)
        actual = destino.read_bytes() if destino.exists() else b""
        with destino.open("ab") as f:
            f.write((b"\n" if actual and not actual.endswith(b"\n") else b"") + b"".join(l + b"\n" for l in nuevas))
        faltan = Counter(suyas) - Counter(f.cruda for f in lineas(destino))
        if faltan:
            salir(f"registrar.py: faltan {sum(faltan.values())} filas en {destino} tras copiar", 1)
    pendientes = len(filas) - len(suyas)
    print(f"{len(nuevas)} filas, {ya} ya estaban ({pendientes} del archivo global quedan para otros repos).")
    return 0


TITULO_PR = "docs(correcciones): añadir las correcciones pendientes"
CUERPO_PR = f"""## Why
Las correcciones de Mario se anotan en un buzón fuera de git. Esta PR las lleva al registro del repo.

## What changed
- `{REGISTRO}` gana al final las filas del buzón que faltaban. No cambia ninguna otra línea.

## Verification
- La abre y la actualiza `registrar.py publicar` de mario-nucleo, sin modelo. Antes comprueba que cada `regla` de tipo check resuelve.
- Se fusiona sola solo si cumple las condiciones de `CONTRIBUTING.md` de `mariomina/.github`, «Fusión».
"""


class Fallo(Exception):
    """Algo que `publicar` no pudo llevar a su repo; sus filas siguen en el buzón."""


def api(repo, ruta="", metodo="GET", cuerpo=None, crudo=False):
    """Respuesta de `repos/<repo><ruta>` como la App `automatizador`; None si una lectura da 404.

    `crudo` pide el contenido de un archivo en bytes. Sin `GH_TOKEN` del entorno: el `gh` del núcleo lo respetaría y
    la PR saldría con otra identidad.
    """
    orden = [str(NUCLEO / "github-app" / "bin" / "gh"), "api", "-X", metodo, f"repos/{repo}{ruta}"]
    if crudo:
        orden += ["-H", "Accept: application/vnd.github.raw+json"]
    if cuerpo is not None:
        orden += ["--input", "-"]
    env = {k: v for k, v in os.environ.items() if k not in ("GH_TOKEN", "GITHUB_TOKEN")}
    env |= {"MARIO_HOME_AGENTE": env.get("MARIO_HOME_AGENTE") or "publicador", "MARIO_HOME_ROL": "automatizador",
            "GH_REPO": repo}
    try:
        r = subprocess.run(orden, input=None if cuerpo is None else json.dumps(cuerpo).encode("utf-8"),
                           capture_output=True, env=env, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fallo(f"{metodo} {repo}{ruta}: {e}") from e
    if r.returncode:
        error = r.stderr.decode("utf-8", "replace").strip()
        if metodo == "GET" and "HTTP 404" in error:
            return None
        raise Fallo(f"{metodo} {repo}{ruta}: {error}")
    return r.stdout if crudo else json.loads(r.stdout or b"null")


def identidad_de_fila(dato):
    """La fila sin su regla: `regla <n>` puede cambiarla en la rama principal antes de que el buzón la suelte."""
    return json.dumps({k: v for k, v in dato.items() if k not in ("regla", "regla_fecha")}, sort_keys=True)


def sin_resolver_en(repo, sha, regla):
    """Vacío si la `regla` resuelve en ese commit del repo; si no, qué falta. Evita una PR con el CI en rojo."""
    if not es_check(regla):
        return ""
    with tempfile.TemporaryDirectory() as tmp:
        ruta = regla.split("::", 1)[0]
        contenido = None if RUFF.fullmatch(regla) else api(repo, f"/contents/{ruta}?ref={sha}", crudo=True)
        if contenido is not None:
            (Path(tmp) / ruta).parent.mkdir(parents=True)
            (Path(tmp) / ruta).write_bytes(contenido)
        return resuelve(regla, Path(tmp))


def publicar_en(repo, principal, filas):
    """Deja en la PR de `RAMA` las filas que faltan en la rama principal: (filas que ya están en ella, fallos)."""
    ref = api(repo, f"/git/ref/heads/{principal}")
    if ref is None:
        raise Fallo(f"{repo}: no existe la rama {principal}")
    sha = ref["object"]["sha"]
    actual = api(repo, f"/contents/{REGISTRO}?ref={sha}", crudo=True) or b""
    try:
        publicadas = Counter(identidad_de_fila(json.loads(l)) for l in actual.split(b"\n") if l.strip())
    except (ValueError, AttributeError) as e:
        raise Fallo(f"{repo}: `{REGISTRO}` de {principal} tiene una línea rota ({e})") from e
    vistas, nuevas, fallos = [], [], []
    for fila in filas:
        identidad = identidad_de_fila(fila.dato)
        if publicadas[identidad]:
            publicadas[identidad] -= 1
            vistas.append(identidad)
        elif motivo := sin_resolver_en(repo, sha, str(fila.dato.get("regla") or "")):
            fallos.append(f"{repo}: fila {fila.n} del buzón retenida: {motivo}")
        else:
            nuevas.append(fila.cruda)
    if not nuevas:
        return vistas, fallos
    deseado = actual + (b"\n" if actual and not actual.endswith(b"\n") else b"") + b"".join(l + b"\n" for l in nuevas)
    abiertas = api(repo, f"/pulls?state=open&base={principal}&head={repo.split('/')[0]}:{RAMA}")
    rama = api(repo, f"/git/ref/heads/{RAMA}")
    if not (abiertas and rama and api(repo, f"/contents/{REGISTRO}?ref={rama['object']['sha']}", crudo=True) == deseado):
        # Commit por la API: GitHub lo firma como la App. Un solo commit sobre la principal: sin conflictos.
        base = api(repo, f"/git/commits/{sha}")["tree"]["sha"]
        arbol = api(repo, "/git/trees", "POST", {"base_tree": base, "tree": [
            {"path": REGISTRO, "mode": "100644", "type": "blob", "content": deseado.decode("utf-8")}]})["sha"]
        commit = api(repo, "/git/commits", "POST", {"message": TITULO_PR, "tree": arbol, "parents": [sha]})["sha"]
        if rama:
            api(repo, f"/git/refs/heads/{RAMA}", "PATCH", {"sha": commit, "force": True})
        else:
            api(repo, "/git/refs", "POST", {"ref": f"refs/heads/{RAMA}", "sha": commit})
    if abiertas:
        url = abiertas[0]["html_url"]
    else:
        url = api(repo, "/pulls", "POST", {"title": TITULO_PR, "head": RAMA, "base": principal,
                                           "body": CUERPO_PR})["html_url"]
    print(f"{repo}: {len(nuevas)} filas en {url}")
    return vistas, fallos


def vaciar(buzon, vistas):
    """Quita del buzón las filas vistas en la rama principal; las anotadas mientras tanto se quedan."""
    vistas = Counter(vistas)
    with cerrojo(buzon):
        quedan = []
        for fila in lineas(buzon):
            identidad = identidad_de_fila(fila.dato)
            if vistas[identidad]:
                vistas[identidad] -= 1
            else:
                quedan.append(fila.cruda + b"\n")
        tmp = buzon.with_name(buzon.name + ".tmp")
        tmp.write_bytes(b"".join(quedan))
        tmp.replace(buzon)


def poner_al_dia():
    """Avanza las copias limpias del núcleo, la de Mario incluida; vacío si fue bien."""
    try:
        r = subprocess.run([sys.executable, "-I", str(NUCLEO / "git" / "actualizar_copias.py"), str(NUCLEO)],
                           capture_output=True, text=True, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"actualizar_copias.py: {e}"
    print(r.stdout, end="")
    return f"actualizar_copias.py: {r.stderr.strip()}" if r.returncode else ""


def publicar(buzon):
    """Una pasada: una PR por repo con lo que falta en su rama principal. Repetirla no duplica nada.

    Las filas de un repo público van al registro del núcleo, que es privado: citan a Mario y a otros repos.
    """
    with cerrojo(buzon):
        filas = lineas(buzon)
    fallos, destinos, por_destino = [], {}, {}
    for repo in dict.fromkeys(str(f.dato.get("repo")) for f in filas):
        try:
            datos = api(repo)
            if datos and not datos["private"]:
                datos = api(REPO_NUCLEO)
            if not datos:
                raise Fallo(f"{repo}: no existe o la App no lo ve")
            destinos[repo] = (datos["full_name"], datos["default_branch"])
        except Fallo as e:
            fallos.append(str(e))
    for fila in filas:
        if destino := destinos.get(str(fila.dato.get("repo"))):
            por_destino.setdefault(destino, []).append(fila)
    vistas = []
    for (repo, principal), suyas in por_destino.items():
        try:
            ya, mal = publicar_en(repo, principal, suyas)
            vistas += ya
            fallos += mal
        except Fallo as e:
            fallos.append(str(e))
    if vistas:
        vaciar(buzon, vistas)
    if mal := poner_al_dia():
        fallos.append(mal)
    print(f"{len(filas)} filas en el buzón, {len(vistas)} ya estaban en su rama principal y salen de él.")
    for fallo in fallos:
        print(f"✗ {fallo}", file=sys.stderr)
    return 1 if fallos else 0


def orden_publicar(a):
    if not a.aviso:
        return publicar(a.buzon)
    try:
        fallo = publicar(a.buzon)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - para Orca, cualquier código que no sea 0 es «nada que hacer»
        print(f"✗ {type(e).__name__}: {e}", file=sys.stderr)
        fallo = 1
    return 0 if fallo else SIN_TRABAJO


def main(argv=None, nucleo=NUCLEO):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    s = p.add_subparsers(dest="orden", required=True)
    o = s.add_parser("anotar", help="añade una fila al buzón, o al registro de `.automejora/correcciones/` si el repo lo tiene")
    o.add_argument("error", help="qué hizo mal el agente, en una frase")
    o.add_argument("--correcto", required=True, help="qué quería Mario")
    o.add_argument("--clase", type=clase, required=True, help="regla que el agente incumplió, en kebab-case; reutiliza una de `clases`")
    o.add_argument("--issue", type=issue, help="issue de la tarea en curso (owner/repo#n)")
    o.add_argument("--arnes", choices=["claude", "claudian", "otro"],
                   help="arnés que anota; sin él, el de la sesión (CLAUDE_CODE_SESSION_ID → claude, ninguno → otro)")
    o.add_argument("--quien", default="",
                   help="bot o agente que anota; sin él, la sesión de Orca (ORCA_AGENT_SESSION_ID)")
    o.add_argument("--regla", default="", help="check, test o línea que ya lo cubre")
    o = s.add_parser("regla", help="pone la regla de la fila n")
    o.add_argument("n", type=int, help="número de fila (la 1 es la primera)")
    o.add_argument("regla", help="check, test o línea que lo cubre (`ruta` o `ruta::Clase::test`)")
    o.add_argument("--nueva", action="store_true",
                   help="es otra regla, no un renombre ni un recorte: la cuenta de recaídas empieza ahora")
    o = s.add_parser("checks", help="resuelve las `regla` de tipo check; sale con 1 si una no resuelve")
    o.add_argument("--lineas", type=lineas_pedidas,
                   help="solo esas líneas del registro, separadas por comas (las que añade una PR)")
    o = s.add_parser("clases", help="filas por clase; sale con 1 si una clase repetida no tiene regla")
    o.add_argument("--todos", action="store_true", help="lee también las copias bajo --raiz, sin copiar nada")
    o.add_argument("--raiz", type=Path, default=RAIZ, help=f"carpeta donde buscar copias (por defecto {RAIZ})")
    o = s.add_parser("repartir", help="copia las filas de un repo del archivo global a su copia")
    o.add_argument("--desde", type=Path, default=GLOBAL, help=f"archivo global, solo lectura (por defecto {GLOBAL})")
    o.add_argument("--repo", action="append", required=True, help="owner/repo cuyas filas se copian; repetible")
    o.add_argument("--a", type=Path, required=True, help="raíz de la copia de destino")
    o = s.add_parser("publicar", help="lleva las filas del buzón a su repo, por una PR; sin modelo")
    o.add_argument("--aviso", action="store_true",
                   help=f"códigos para el precheck de Orca: 0 si algo falló, {SIN_TRABAJO} si no hay nada que mirar")
    o.add_argument("--buzon", type=Path, default=BUZON, help=f"por defecto {BUZON}")
    a = p.parse_args(argv)
    return {"anotar": lambda: anotar(a, nucleo), "regla": lambda: poner_regla(a, nucleo),
            "checks": lambda: checks(a, nucleo), "clases": lambda: clases(a, nucleo),
            "repartir": lambda: repartir(a), "publicar": lambda: orden_publicar(a)}[a.orden]()


if __name__ == "__main__":
    sys.exit(main())
