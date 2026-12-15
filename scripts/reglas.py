"""Reglas resolubles de una PR (mario-nucleo E08-REQ-27): las `regla` que la PR añade al registro.

Mira solo las filas que la PR añade a `.nucleo/correcciones.jsonl` (como `secretos.py` y `consistencia.py`):
un registro con historia vieja no rompe cada PR. El juicio lo hace `automejora/registrar.py checks` del propio
repo, que guarda la única definición de qué forma tiene una `regla` de tipo check (contrato C4 de mario-nucleo):
aquí no se reimplementa.
El paso no hace nada y sale con 0 cuando la PR no añade ninguna fila, cuando el repo no tiene
`automejora/registrar.py`, o cuando ese `registrar.py` todavía no trae la orden `checks`.
Ese `registrar.py` es código de la PR, así que corre con el mínimo privilegio: el entorno del paso sin
ninguna credencial, que para juzgar filas no necesita.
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
# Un nombre que lleve uno de estos trozos lleva una credencial: el `GH_TOKEN` del paso y los `GH_TOKEN_<DUEÑO>`
# o `GITHUB_TOKEN` que exporte el job, el `ACTIONS_RUNTIME_TOKEN` y el `ACTIONS_ID_TOKEN_REQUEST_TOKEN` del
# runner, un `APP_PRIVATE_KEY` o el `SSH_AUTH_SOCK` de un agente. Se va por el nombre, no por una lista: el job
# que llama a la acción puede exportar cualquiera.
CREDENCIALES = ("TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "KEY", "AUTH")
# La configuración de git por entorno se va entera: un `GIT_CONFIG_VALUE_<n>` puede llevar la cabecera con el
# token, y dejar `GIT_CONFIG_COUNT` sin su `GIT_CONFIG_KEY_<n>` deja a git sin arrancar (`registrar.py` lo usa).
FAMILIA_GIT = "GIT_CONFIG_"
RE_FALLO = re.compile(r"^(?P<archivo>[^\s:]+):(?P<linea>\d+): (?P<motivo>.+)$")
RE_ORDENES = re.compile(r"\{([^{}]+)\}")


def hermano(nombre):
    """Un script hermano por ruta: con `python3 -I` su carpeta no está en sys.path."""
    spec = importlib.util.spec_from_file_location(nombre, AQUI / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def sin_credenciales(entorno=None):
    """El entorno del paso sin ninguna credencial, para el `registrar.py` de la PR (mínimo privilegio)."""
    entorno = os.environ if entorno is None else entorno
    return {n: v for n, v in entorno.items()
            if not (n.upper().startswith(FAMILIA_GIT) or any(t in n.upper() for t in CREDENCIALES))}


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
                     capture_output=True, text=True, cwd=raiz, env=sin_credenciales())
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
    hecho = ejecutar(orden, capture_output=True, text=True, cwd=raiz, env=sin_credenciales())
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
