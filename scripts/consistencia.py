"""Consistencia de una PR (E02-REQ-01, E02-REQ-02): nombres viejos y rutas que no existen.

Mira solo las líneas que añade la PR (como `secretos.py`): un repo con historia vieja no se rompe.
- Nombre viejo: cualquier entrada de `nombres_viejos.txt` (la lista vive en este repo, INV-1). Un enlace a una
  issue o PR (`dueño/nombre#134`, `nombre#134`, `github.com/.../nombre/issues/134`) no cuenta.
- Ruta inexistente: en un `.md`, un `token/con/barra` entre acentos graves cuyo primer segmento existe en la raíz
  del repo y que no existe en el checkout. Solo rutas simples: sin `~`, `/`, `$`, `.` iniciales ni URL.
No se miran `CHANGELOG.md`, `_bmad-output/`, `docs/investigaciones/`, `.nucleo/` ni `.agentes/correcciones/` (registro de
correcciones: filas copiadas byte a byte, E04 de mario-nucleo), la lista, ni `scripts/tests/` (historia o datos de prueba).
Falla con `::error file=<archivo>,line=<n>::<motivo>` y sale con 1.
Uso en CI: GH_TOKEN=… GITHUB_REPOSITORY=dueño/repo python3 -I scripts/consistencia.py <número de PR>
Uso local: git diff origin/main...HEAD | python3 -I scripts/consistencia.py --diff [archivo ...]   (raíz = cwd)
Solo biblioteca estándar.
"""
import importlib.util
import re
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
LISTA = AQUI / "nombres_viejos.txt"
RE_ARCHIVO = re.compile(r"^\+\+\+ (?:b/(.*)|/dev/null)$")
RE_TOKEN = re.compile(r"`([^`\s]+)`")
RE_RUTA = re.compile(r"^[\w.@+/-]+$")
RE_LINEA = re.compile(r":\d+(?:-\d+)?$")
IGNORADOS_PREFIJO = ("_bmad-output/", "docs/investigaciones/", ".nucleo/", ".agentes/correcciones/", "scripts/tests/")
IGNORADOS_EXACTOS = ("scripts/nombres_viejos.txt",)
IGNORADOS_NOMBRE = ("CHANGELOG.md",)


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


def ignorado(archivo):
    return (
        archivo.startswith(IGNORADOS_PREFIJO)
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
    errores = []
    for archivo, lineas in sorted(archivos.items()):
        if ignorado(archivo):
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
