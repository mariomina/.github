"""Registro de correcciones de un repo: `.automejora/correcciones/correcciones.jsonl`.

Cada repo lleva su propia copia de este archivo en `.automejora/registrar.py` y no depende de nada de fuera: ni de
una carpeta global instalada, ni de un buzón, ni de un repo central. La fuente canónica es `agentes/automejora/` de `mariomina/.github`;
la copia se hace con `scripts/copiar_registrar.py`, que escribe `.automejora/registrar.origen`.

`anotar` escribe una fila: en el registro del repo si es privado; si es público, en el registro del bot que trabaja
(`<carpeta del bot>/automejora/correcciones.jsonl`), con la misma forma de línea que un bot escribe a mano. Esquema y
órdenes: `agentes/automejora/README.md`. Solo biblioteca estándar.

  python3 -I .automejora/registrar.py anotar "<error>" --correcto "<qué quería Mario>" --clase <clase> \\
      [--bot-dir <carpeta del bot>] [--issue owner/repo#n] [--arnes claude|codex|opencode|claudian|otro] \\
      [--quien <texto>] [--regla "<check>"]
  python3 -I .automejora/registrar.py regla <n> "<check o línea que lo cubre>" [--nueva]
  python3 -I .automejora/registrar.py checks [--lineas n[,n…]]
  python3 -I .automejora/registrar.py clases
  python3 -I .automejora/registrar.py --version

Salidas: 0 bien; 2 uso inválido, fuera de git, repo sin `origin`, repo público sin bot identificable, fila inexistente o
`regla` con forma de check que no resuelve (no escribe nada); 1 línea rota en un registro, `regla` de tipo check sin
resolver o clase candidata (sin regla, o con una regla y 2 filas posteriores a ella).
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
import tomllib
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import NamedTuple

VERSION = "1.0.0"  # `copias_registrar.py` compara esta versión con la que anota `registrar.origen`
REGISTRO = ".automejora/correcciones/correcciones.jsonl"
REGISTRO_PROPIO = REGISTRO  # nombre de antes; lo siguen usando las pruebas
GITATTRIBUTES = "correcciones.jsonl merge=union\n"
# Repos públicos: la fila de una corrección nunca se escribe en ellos (cita a Mario y a otros repos). Gana a todo.
REPOS_PUBLICOS = frozenset({"mariomina/.github", "escala-agencia/.github"})  # en minúsculas
VISIBILIDAD = re.compile(r"^[ \t]*visibilidad:[ \t]*(p[uú]blico|privado)[ \t]*$", re.M | re.I)
CLASE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
ISSUE = re.compile(r"[\w.-]+/[\w.-]+#[1-9][0-9]*")
# La variable de sesión nombra el arnés que anota.
SESION_ARNES = (("CLAUDE_CODE_SESSION_ID", "claude"),)
# Contrato C4: la forma del valor de `regla` dice su tipo. Un `ruff:<CÓDIGO>`, o una ruta bajo una carpeta de
# prueba (con `::Clase::test` opcional), es de tipo check y tiene que resolver; cualquier otra cosa es de tipo
# línea y la juzga quien la lee.
RUFF = re.compile(r"ruff:([A-Z]+[0-9]+)")
RUFF_TOML = ".automejora/ruff.toml"
# Las mismas carpetas que recorre el bucle de tests del CI.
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
        raise argparse.ArgumentTypeError(f"{texto!r}: la issue va como owner/repo#n (p. ej. o/r#20)")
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


def _ruff_activa(codigo, raiz):
    """Vacío si `automejora/ruff.toml` activa ese código; si no, qué falta.

    Como ruff, gana el prefijo más específico y el empate lo gana `ignore`: con `select = ["F811"]` e
    `ignore = ["F"]`, el código sigue activo.

    Límite conocido: se mira el prefijo, no el catálogo de ruff. Un código inventado con un prefijo activo
    (`ruff:F99999` con `select = ["F"]`) resuelve. Saber si el código existe exige preguntárselo a ruff, que
    este repo no instala todavía: lo trae la historia 8.1 de E08 con `automejora/comprobar.py` (AD-54).
    """
    toml = raiz / RUFF_TOML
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


def resuelve(regla, raiz):
    """Vacío si esa `regla` de tipo check resuelve; si no, qué le falta, en una frase (AD-58).

    Resolver es que el check exista y tenga la forma de lo que un corredor recoge: el código de ruff activo,
    el archivo `test*.py` en disco y, si la `regla` lo nombra, la clase o el test (nombre que empieza por
    `test`) que haya tras `::`. Los límites de mirar la forma están en `agentes/automejora/README.md` de `mariomina/.github`.
    """
    valor = str(regla).strip()
    if m := RUFF.fullmatch(valor):
        return _ruff_activa(m.group(1), raiz)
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


def validar_regla(regla, raiz):
    """Corta con 2 si el valor tiene forma de check y no resuelve (E08-REQ-25); el de tipo línea pasa."""
    if es_check(regla) and (motivo := resuelve(regla, raiz)):
        salir(f"registrar.py: {motivo}; arréglalo o escribe la regla en palabras, que es de tipo línea", 2)


def checks(a):
    """Resuelve las `regla` de tipo check del registro; sale con 1 nombrando `archivo:línea` (E08-REQ-26).

    El aviso trae también el número de fila, que es lo que toma `regla <n>`: una línea en blanco separa las
    dos cuentas y, sin la segunda, quien lee `archivo:3` corrige otra fila.

    Con `--lineas` solo cuentan esas líneas, de principio a fin: una línea vieja con el JSON roto no hace
    fallar a quien pregunta por las filas que añade una PR. Sin `--lineas`, el registro entero tiene que
    ser JSON válido.
    """
    raiz = raiz_git()
    registro = raiz / REGISTRO
    nombre = registro.relative_to(raiz)
    solo = None if a.lineas is None else {int(n) for n in a.lineas.split(",") if n.strip()}
    mirados, rotas = 0, 0
    for fila in lineas(registro, solo):
        if not es_check(fila.dato.get("regla")):
            continue
        mirados += 1
        if motivo := resuelve(str(fila.dato["regla"]).strip(), raiz):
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


def visibilidad(raiz, repo):
    """`(\"publico\"|\"privado\", aviso)` del repo, sin red salvo el último paso.

    1) `REPOS_PUBLICOS`, que gana a todo; 2) la línea `visibilidad:` del `AGENTS.md`; 3) `gh api repos/<repo>`, si hay `gh`;
    4) si nada lo dice, público: falla cerrada, para no escribir nunca una fila en un repo que lo sea.
    """
    if repo.lower() in REPOS_PUBLICOS:
        return "publico", ""
    agentes = raiz / "AGENTS.md"
    if agentes.is_file() and (m := VISIBILIDAD.search(agentes.read_text(encoding="utf-8", errors="replace"))):
        return ("privado" if m.group(1).lower() == "privado" else "publico"), ""
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}", "--jq", ".private"], capture_output=True, text=True,
                           timeout=20, check=False)
        if r.returncode == 0 and r.stdout.strip() in ("true", "false"):
            return ("privado" if r.stdout.strip() == "true" else "publico"), ""
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "publico", (f"no sé si {repo} es público: se trata como público. Pon `visibilidad: privado` en su "
                       "`AGENTS.md` si no lo es")


def bot_de(bot_dir):
    """Carpeta del bot que trabaja: `--bot-dir`, `ORCA_BOT` (una carpeta) o el directorio actual dentro de
    `.orca/bots/<bot>/`. Sale con 2 si ninguno la identifica."""
    candidatas = [bot_dir, os.environ.get("ORCA_BOT")]
    for c in candidatas:
        if c:
            ruta = Path(os.path.expanduser(c)).resolve()
            if not ruta.is_dir():
                salir(f"registrar.py: no existe la carpeta del bot: {ruta}", 2)
            return ruta
    cwd = Path.cwd().resolve()
    for p in (cwd, *cwd.parents):
        if p.parent.name == "bots" and p.parent.parent.name == ".orca":
            return p
    salir("registrar.py: no sé qué bot trabaja; pasa --bot-dir <carpeta del bot>", 2)


def anotar(a):
    raiz = raiz_git()
    error, correcto = a.error.strip(), a.correcto.strip()
    if not error or not correcto:
        salir("registrar.py: el error y --correcto no pueden estar vacíos", 2)
    validar_regla(a.regla.strip(), raiz)
    repo = origin_de()
    if not repo:
        salir("registrar.py: el repo no tiene remoto `origin`; no se sabe de qué repo es la corrección", 2)
    arnes = a.arnes or arnes_de_sesion(os.environ)
    if (vis := visibilidad(raiz, repo))[1]:
        print(f"registrar.py: {vis[1]}", file=sys.stderr)
    if vis[0] == "publico":
        bot = bot_de(a.bot_dir)
        fila = {"fecha": datetime.now().astimezone().isoformat(timespec="seconds"), "arnes": arnes,
                "bot": bot.name, "error": f"[{repo}] {error}", "correcto": correcto, "regla": a.regla.strip(),
                "clase": a.clase, "item": (a.issue or "").rpartition("#")[2], "quien": a.quien.strip() or "Mario"}
        registro = bot / "automejora" / "correcciones.jsonl"
        registro.parent.mkdir(parents=True, exist_ok=True)
        with cerrojo_de_carpeta(registro.parent):
            n = añadir(registro, fila)
        print(f"Anotada ({n} en {registro}); {repo} es público y la fila no va a su repo.")
        return 0
    fila = {"fecha": datetime.now(timezone.utc).isoformat(timespec="seconds"), "arnes": arnes, "repo": repo,
            "error": error, "correcto": correcto, "regla": a.regla.strip(),
            "clase": a.clase, "issue": a.issue or "",
            "quien": a.quien.strip() or os.environ.get("ORCA_AGENT_SESSION_ID", "")}
    propio = raiz / REGISTRO
    propio.parent.mkdir(parents=True, exist_ok=True)
    if not (propio.parent / ".gitattributes").exists():
        (propio.parent / ".gitattributes").write_text(GITATTRIBUTES, encoding="utf-8")
    with cerrojo_de_carpeta(propio.parent):
        n = añadir(propio, fila)
    print(f"Anotada ({n} en {propio}); inclúyela en un commit de la PR de este trabajo.")
    return 0


def poner_regla(a):
    """Pone la regla de la fila n. Si la fila ya tenía una, el cambio es un renombre o un recorte y conserva desde
    cuándo rige, así que las recaídas siguen contando; con `--nueva` es otra regla y la cuenta empieza ahora."""
    raiz = raiz_git()
    registro = raiz / REGISTRO
    regla = a.regla.strip()
    if not regla:
        salir("registrar.py: la regla no puede estar vacía", 2)
    validar_regla(regla, raiz)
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


def clases(a):
    filas = leer(raiz_git() / REGISTRO)
    cuenta = Counter(f.get("clase") for f in filas if f.get("clase"))
    candidatas = decidir([filas], {})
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


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--version", action="version", version=VERSION)
    s = p.add_subparsers(dest="orden", required=True)
    o = s.add_parser("anotar", help="añade una fila: al registro del repo si es privado; al del bot si es público")
    o.add_argument("error", help="qué hizo mal el agente, en una frase")
    o.add_argument("--correcto", required=True, help="qué quería Mario")
    o.add_argument("--clase", type=clase, required=True, help="regla que el agente incumplió, en kebab-case; reutiliza una de `clases`")
    o.add_argument("--issue", type=issue, help="issue de la tarea en curso (owner/repo#n)")
    o.add_argument("--arnes", choices=["claude", "codex", "opencode", "claudian", "otro"],
                   help="arnés que anota; sin él, el de la sesión (CLAUDE_CODE_SESSION_ID → claude, ninguno → otro)")
    o.add_argument("--quien", default="", help="quién corrige; en un repo privado, sin él, la sesión de Orca; en el registro de un bot, Mario")
    o.add_argument("--regla", default="", help="check, test o línea que ya lo cubre")
    o.add_argument("--bot-dir", help="carpeta del bot que trabaja: solo hace falta si el repo es público")
    o = s.add_parser("regla", help="pone la regla de la fila n")
    o.add_argument("n", type=int, help="número de fila (la 1 es la primera)")
    o.add_argument("regla", help="check, test o línea que lo cubre (`ruta` o `ruta::Clase::test`)")
    o.add_argument("--nueva", action="store_true",
                   help="es otra regla, no un renombre ni un recorte: la cuenta de recaídas empieza ahora")
    o = s.add_parser("checks", help="resuelve las `regla` de tipo check; sale con 1 si una no resuelve")
    o.add_argument("--lineas", type=lineas_pedidas,
                   help="solo esas líneas del registro, separadas por comas (las que añade una PR)")
    s.add_parser("clases", help="filas por clase; sale con 1 si una clase repetida no tiene regla")
    a = p.parse_args(argv)
    return {"anotar": anotar, "regla": poner_regla, "checks": checks, "clases": clases}[a.orden](a)


if __name__ == "__main__":
    sys.exit(main())
