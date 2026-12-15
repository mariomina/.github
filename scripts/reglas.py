"""Reglas resolubles de una PR (mario-nucleo E08-REQ-27): las `regla` que la PR añade al registro.

Mira solo las filas que la PR añade a `.nucleo/correcciones.jsonl` (como `secretos.py` y `consistencia.py`):
un registro con historia vieja no rompe cada PR. El juicio lo hace `automejora/registrar.py checks` del propio
repo, que guarda la única definición de qué forma tiene una `regla` de tipo check (contrato C4 de mario-nucleo):
aquí no se reimplementa.
El paso no hace nada y sale con 0 cuando la PR no añade ninguna fila, cuando el repo no tiene
`automejora/registrar.py`, o cuando ese `registrar.py` todavía no trae la orden `checks`.
Ese `registrar.py` es código de la PR, así que no recibe el entorno del paso con su `GH_TOKEN`, sino solo
las variables que necesita para juzgar filas (`entorno_minimo`, que las lista y dice hasta dónde llega).
Falla con `::error file=<archivo>,line=<n>::<motivo>` y sale con 1, también si el `registrar.py` del repo
está roto: lo que no se ha podido juzgar no pasa por bueno.
Uso en CI: GH_TOKEN=… GITHUB_REPOSITORY=dueño/repo python3 -I scripts/reglas.py <número de PR>
Uso local: git diff origin/main...HEAD | python3 -I scripts/reglas.py --diff [archivo ...]   (raíz = cwd)
Solo biblioteca estándar.
"""
import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REGISTRO = ".nucleo/correcciones.jsonl"
REGISTRAR = "automejora/registrar.py"
ORDEN = "checks"
# Lo único que pasa al hijo. `python3 -I` ya ignora las `PYTHON*`, así que quedan dos, y cada prueba de
# `SoloLoQueNecesita` mide por qué está:
#   `PATH`:  `registrar.py` llama a `git` por el nombre, y el `PATH` que recibe decide qué `git` corre. Sin
#            él la búsqueda la hace Python con `os.defpath` (`/bin:/usr/bin`), que no tiene por qué traerlo.
#   `HOME`:  `registrar.py` resuelve `Path.home()` al importarse, y git lee de ahí la configuración global
#            que haya puesto el job. No la de `actions/checkout`, que escribe su `safe.directory` en un HOME
#            temporal y lo borra al acabar su paso.
# `LANG` y `LC_ALL` no hacen falta: sin ellas el hijo sigue leyendo y escribiendo en UTF-8 (PEP 538 y 540),
# el texto acentuado de sus fallos incluido. Es una lista de lo que pasa y no un filtro de nombres
# sospechosos, que deja entrar cualquier credencial con un nombre que no previó (`GH_PAT`, `DB_PASS`,
# `DATABASE_URL`), y el job que llama a la acción puede exportar la que quiera.
# `GIT_CONFIG_COUNT`/`KEY_<n>`/`VALUE_<n>` tampoco pasan: un `VALUE_<n>` puede llevar la cabecera con el token,
# y git arranca igual sin ellos (la configuración del repo y la global siguen en su sitio).
PERMITIDAS = ("PATH", "HOME")
RE_FALLO = re.compile(r"^(?P<archivo>[^\s:]+):(?P<linea>\d+): (?P<motivo>.+)$")
RE_ORDENES = re.compile(r"\{([^{}]+)\}")


def hermano(nombre):
    """Un script hermano por ruta: con `python3 -I` su carpeta no está en sys.path."""
    spec = importlib.util.spec_from_file_location(nombre, AQUI / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def entorno_minimo(entorno=None):
    """Solo las `PERMITIDAS`, para el `registrar.py` de la PR: el resto del entorno del paso no lo necesita.

    Hasta aquí llega: no aísla al hijo. Corre como el mismo usuario que el paso, así que puede leer
    `/proc/<ppid>/environ` y ver ahí el entorno entero del padre, con su `GH_TOKEN`. Lo que se quita es el
    camino cómodo, no el acceso; frente a un `registrar.py` hostil la defensa sigue siendo revisar la PR.
    """
    entorno = os.environ if entorno is None else entorno
    return {n: v for n, v in entorno.items() if n in PERMITIDAS}


def ordenes(ayuda):
    """Las órdenes que anuncia argparse: los grupos `{anotar,checks,…}`, no la ayuda entera.

    Buscar la orden en todo el texto da un falso positivo con una descripción que use esa palabra, y el
    paso saldría con 1 (`invalid choice`) donde no hay nada que juzgar.
    """
    return {o.strip() for grupo in RE_ORDENES.findall(ayuda) for o in grupo.split(",")}


def filas_añadidas(archivos):
    """Los números de línea que la PR añade al registro, en orden."""
    return sorted(archivos.get(REGISTRO, {}))


def soporta_checks(raiz, ejecutar=subprocess.run):
    """`(estado, mensaje)` sobre el `registrar.py` del checkout.

    `"si"`: trae la orden `checks` y se puede juzgar.
    `"calla"`: no hay nada que juzgar (el repo no tiene registrar.py, o tiene uno anterior a esta historia).
    `"roto"`: su `--help` falló. No es lo mismo «no trae la orden» que «no se ha podido preguntar»: un
    registrar.py que no arranca dejaría pasar sin mirar cualquier `regla` nueva, así que el paso falla.
    """
    registrar = raiz / REGISTRAR
    if not registrar.is_file():
        return "calla", f"Reglas: el repo no tiene {REGISTRAR}"
    hecho = ejecutar([sys.executable, "-I", str(registrar), "--help"],
                     capture_output=True, text=True, cwd=raiz, env=entorno_minimo())
    if hecho.returncode != 0:
        aviso = (f"::error file={REGISTRAR}::Reglas: `{REGISTRAR} --help` salió con {hecho.returncode};"
                 f" las filas que la PR añade a {REGISTRO} no se han podido juzgar")
        return "roto", aviso + "\n" + (hecho.stderr or "").strip()
    if ORDEN not in ordenes(hecho.stdout):
        return "calla", f"Reglas: el {REGISTRAR} del repo no trae la orden `{ORDEN}`"
    return "si", ""


def juzgar(raiz, filas, ejecutar=subprocess.run):
    """`(salida, texto)` de `registrar.py checks` sobre esas filas."""
    orden = [sys.executable, "-I", str(raiz / REGISTRAR), ORDEN, "--lineas", ",".join(str(n) for n in filas)]
    hecho = ejecutar(orden, capture_output=True, text=True, cwd=raiz, env=entorno_minimo())
    return hecho.returncode, (hecho.stdout or "") + (hecho.stderr or "")


def anotar(texto):
    """El `archivo:línea: motivo` de registrar.py, como anotación de GitHub."""
    for linea in texto.splitlines():
        if m := RE_FALLO.match(linea):
            print(f"::error file={m['archivo']},line={m['linea']}::Reglas: {m['motivo']}")
        elif linea.strip():
            print(linea)


def main(argv, raiz=None, ejecutar=subprocess.run):
    raiz = Path(".").resolve() if raiz is None else raiz
    sin_patch = 0
    if argv[1:2] == ["--diff"]:
        consistencia = hermano("consistencia")
        fuentes = argv[2:] or ["-"]
        texto = "\n".join(sys.stdin.read() if f == "-" else Path(f).read_text(encoding="utf-8") for f in fuentes)
        archivos = consistencia.archivos_de_diff(texto)
    elif len(argv) == 2 and argv[1].isdigit():
        secretos = hermano("secretos")
        archivos, sin_patch = secretos.añadidas(secretos.archivos_de_la_pr(argv[1]))
    else:
        sys.exit(__doc__)
    if sin_patch:
        print(f"::warning::{sin_patch} archivos sin patch en la API (binarios o demasiado grandes): si uno es"
              f" {REGISTRO}, las filas que la PR le añade no se juzgan")
    filas = filas_añadidas(archivos)
    if not filas:
        print(f"Reglas: la PR no añade filas a {REGISTRO}")
        return 0
    estado, motivo = soporta_checks(raiz, ejecutar)
    if estado != "si":
        print(motivo)
        return 1 if estado == "roto" else 0
    salida, texto = juzgar(raiz, filas, ejecutar)
    anotar(texto)
    return 1 if salida else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
