"""Consistencia de una PR (E02-REQ-01, E02-REQ-02): nombres viejos y rutas que no existen.

Mira solo las líneas que añade la PR (como `secretos.py`): un repo con historia vieja no se rompe.
- Nombre viejo: cualquier entrada de `nombres_viejos.txt` (la lista vive en este repo, INV-1). Un enlace a una
  issue o PR (`dueño/nombre#134`, `nombre#134`, `github.com/.../nombre/issues/134`) no cuenta.
- Ruta inexistente: en un `.md`, un `token/con/barra` entre acentos graves cuyo primer segmento existe en la raíz
  del repo y que no existe en el checkout. Solo rutas simples: sin `~`, `/`, `$`, `.` iniciales ni URL.
No se miran `CHANGELOG.md`, `_bmad-output/`, `docs/investigaciones/`, `.nucleo/` ni `.automejora/correcciones/`
(registro de correcciones: filas copiadas byte a byte, E04 de mario-nucleo; vale con otro nombre de carpeta, `RE_REGISTRO`),
la lista, ni `scripts/tests/` (historia o datos de prueba).
Tampoco lo que BMAD escribe en la carpeta `core.output_folder` del repo (`RE_SALIDA_BMAD`): una historia nombra archivos
aún por crear. El resto de esa carpeta (`docs/guia.md`) sí se mira.
Falla con `::error file=<archivo>,line=<n>::<motivo>` y sale con 1.
Uso en CI: GH_TOKEN=… GITHUB_REPOSITORY=dueño/repo python3 -I scripts/consistencia.py <número de PR>
Uso local: git diff origin/main...HEAD | python3 -I scripts/consistencia.py --diff [archivo ...]   (raíz = cwd)
Solo biblioteca estándar.
"""
import importlib.util
import posixpath
import re
import sys
import tomllib
from pathlib import Path

AQUI = Path(__file__).resolve().parent
LISTA = AQUI / "nombres_viejos.txt"
RE_ARCHIVO = re.compile(r"^\+\+\+ (?:b/(.*)|/dev/null)$")
RE_TOKEN = re.compile(r"`([^`\s]+)`")
RE_RUTA = re.compile(r"^[\w.@+/-]+$")
RE_LINEA = re.compile(r":\d+(?:-\d+)?$")
IGNORADOS_PREFIJO = ("_bmad-output/", "docs/investigaciones/", ".nucleo/", "scripts/tests/")
# El registro de correcciones de cada repo, sin fijar el nombre de su carpeta: no todos la renombran a la vez.
RE_REGISTRO = re.compile(r"\.[\w-]+/correcciones/")
IGNORADOS_EXACTOS = ("scripts/nombres_viejos.txt",)
IGNORADOS_NOMBRE = ("CHANGELOG.md",)
# De mayor a menor prioridad: el override del repo manda sobre el archivo de `bmad setup`.
CONFIG_BMAD = ("_bmad/custom/config.toml", "_bmad/config.toml")
# Lo que BMAD 7.2 escribe bajo `output_folder`: el árbol de tickets, las carpetas fijas de sus skills, un documento
# suelto (`<id>-<slug>/<id>-<slug>.md`), los DESIGN.md y EXPERIENCE.md que las plantillas de bmad-method escriben a su
# lado (`companions`) y, sin iniciativa activa, los planes y el trabajo diferido.
RE_SALIDA_BMAD = re.compile(
    r"(?:(?:program|initiative|epic)-[^/]+|backlog|raw|notes|eval-reports|party-mode|branding)/.+"
    r"|(?:ux-system|ux-epic|ux-quick|website-design)-[^/]+/(?:DESIGN|EXPERIENCE)\.md|design-direction-[^/]+/DESIGN\.md"
    r"|([^/]+-[^/]+)/\1\.md|plan-[^/]+\.md|deferred-work\.md"
)


def hermano(nombre):
    """Un script hermano por ruta: con `python3 -I` su carpeta no está en sys.path."""
    spec = importlib.util.spec_from_file_location(nombre, AQUI / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def cargar_nombres(ruta=LISTA):
    nombres = []
    for linea in Path(ruta).read_text(encoding="utf-8").splitlines():
        entrada = linea.split("#", 1)[0].strip()
        if entrada:
            nombres.append(entrada)
    return nombres


def patron(nombre):
    """(regex que lo encuentra, regex de sus enlaces a issue o PR, que no cuentan)."""
    n = re.escape(nombre)
    if nombre.endswith("/"):
        return re.compile(rf"(?<![\w-]){n}"), None
    enlaces = re.compile(
        rf"https?://github\.com/[\w.-]+/{n}/(?:issues|pull)/\d+|(?:[\w.-]+/)?(?<![\w-]){n}#\d+"
    )
    return re.compile(rf"(?<![\w-]){n}(?![\w-])"), enlaces


def carpeta_bmad(raiz):
    """La carpeta `core.output_folder` del repo, relativa a la raíz y con `/` final; None si no la fija."""
    for config in CONFIG_BMAD:
        ruta = raiz / config
        if not ruta.is_file():
            continue
        try:
            valor = tomllib.loads(ruta.read_text(encoding="utf-8")).get("core", {}).get("output_folder")
        except tomllib.TOMLDecodeError as e:
            sys.exit(f"::error file={config}::Consistencia: TOML no válido: {e}")
        if valor:
            return posixpath.normpath(valor.removeprefix("{project-root}").lstrip("/")) + "/"
    return None


def ignorado(archivo, bmad=None):
    if bmad and archivo.startswith(bmad) and RE_SALIDA_BMAD.fullmatch(archivo[len(bmad):]):
        return True
    return (
        archivo.startswith(IGNORADOS_PREFIJO)
        or RE_REGISTRO.match(archivo)
        or archivo in IGNORADOS_EXACTOS
        or archivo.rsplit("/", 1)[-1] in IGNORADOS_NOMBRE
    )


def nombres_viejos_en(linea, patrones):
    return [nombre for nombre, (buscar, enlaces) in patrones.items()
            if buscar.search(enlaces.sub("", linea) if enlaces else linea)]


def rutas_inexistentes_en(linea, raiz):
    faltan = []
    for token in RE_TOKEN.findall(linea):
        ruta = RE_LINEA.sub("", token)
        if "/" not in ruta or ruta.startswith(("~", "/", "$", ".")) or "://" in ruta or not RE_RUTA.match(ruta):
            continue
        if ".." in ruta.split("/") or not (raiz / ruta.split("/", 1)[0]).exists():
            continue
        if not (raiz / ruta).exists():
            faltan.append(token)
    return faltan


def revisar(archivos, raiz, nombres):
    """Los errores `(archivo, línea, motivo)` de las líneas añadidas `{archivo: {n: texto}}`."""
    patrones = {n: patron(n) for n in nombres}
    bmad = carpeta_bmad(raiz)
    errores = []
    for archivo, lineas in sorted(archivos.items()):
        if ignorado(archivo, bmad):
            continue
        for n, texto in sorted(lineas.items()):
            for nombre in nombres_viejos_en(texto, patrones):
                errores.append((archivo, n, f"nombre viejo `{nombre}` (lista: scripts/nombres_viejos.txt de mariomina/.github)"))
            if archivo.endswith(".md"):
                for ruta in rutas_inexistentes_en(texto, raiz):
                    errores.append((archivo, n, f"la ruta `{ruta}` no existe en el repo"))
    return errores


def archivos_de_diff(texto):
    """De un diff unificado, `{archivo: {línea del head: texto}}` de las líneas añadidas."""
    secretos = hermano("secretos")
    archivos, actual, bloque = {}, None, []

    def cerrar():
        if actual and (lineas := secretos.lineas_añadidas("\n".join(bloque))):
            archivos[actual] = lineas

    for linea in texto.split("\n"):
        if m := RE_ARCHIVO.match(linea):
            cerrar()
            actual, bloque = m.group(1), []
        elif actual is not None and not linea.startswith(("diff --git", "index ", "--- ")):
            bloque.append(linea)
    cerrar()
    return archivos


def main(argv):
    nombres = cargar_nombres()
    if argv[1:2] == ["--diff"]:
        fuentes = argv[2:] or ["-"]
        texto = "\n".join(sys.stdin.read() if f == "-" else Path(f).read_text(encoding="utf-8") for f in fuentes)
        archivos = archivos_de_diff(texto)
    elif len(argv) == 2 and argv[1].isdigit():
        archivos, _ = hermano("secretos").añadidas(hermano("secretos").archivos_de_la_pr(argv[1]))
    else:
        sys.exit(__doc__)
    errores = revisar(archivos, Path("."), nombres)
    for archivo, n, motivo in errores:
        print(f"::error file={archivo},line={n}::Consistencia: {motivo}")
    if not errores:
        print("Consistencia: sin nombres viejos ni rutas inexistentes en las líneas que añade la PR")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
