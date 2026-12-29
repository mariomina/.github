#!/usr/bin/env python3
"""Copia `agentes/automejora/registrar.py` (la fuente canónica) a un repo y deja constancia de su origen.

    python3 -I scripts/copiar_registrar.py <carpeta del repo> [--commit <sha>]

Escribe en el repo destino, sin tocar nada más que esto:
  .automejora/registrar.py                           copia byte a byte del canónico
  .automejora/registrar.origen                       una línea JSON: {"version", "commit", "sha256"}
  .automejora/correcciones/.gitattributes            solo si falta: `correcciones.jsonl merge=union`

`version` es el `VERSION` del canónico; `commit` es el HEAD de este repo (o `--commit`; vacío si no se puede leer);
`sha256` es el del archivo copiado. `scripts/copias_registrar.py` las compara. Es la única forma admitida de
actualizar una copia: no se instala en ninguna parte, se ejecuta desde un clon de `mariomina/.github`.
Solo biblioteca estándar.
"""
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CANONICO = AQUI.parent / "agentes" / "automejora" / "registrar.py"
VERSION = re.compile(r'^VERSION = "([^"]+)"', re.M)
GITATTRIBUTES = "correcciones.jsonl merge=union\n"


def sha256(ruta):
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def version_de(ruta):
    m = VERSION.search(Path(ruta).read_text(encoding="utf-8"))
    return m.group(1) if m else ""


def commit_de(carpeta):
    r = subprocess.run(["git", "-C", str(carpeta), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def copiar(repo, commit=None, canonico=CANONICO):
    """Escribe la copia y su `registrar.origen`; devuelve el origen."""
    canonico = Path(canonico)
    version = version_de(canonico)
    if not version:
        raise SystemExit(f"copiar_registrar.py: {canonico} no declara VERSION")
    carpeta = Path(repo) / ".automejora"
    (carpeta / "correcciones").mkdir(parents=True, exist_ok=True)
    destino = carpeta / "registrar.py"
    destino.write_bytes(canonico.read_bytes())
    origen = {"version": version, "commit": commit if commit is not None else commit_de(canonico.parents[2]),
              "sha256": sha256(destino)}
    (carpeta / "registrar.origen").write_text(json.dumps(origen) + "\n", encoding="utf-8")
    atributos = carpeta / "correcciones" / ".gitattributes"
    if not atributos.exists():
        atributos.write_text(GITATTRIBUTES, encoding="utf-8")
    return origen


def main(argv):
    args = [a for a in argv if a != "--commit"]
    commit = None
    if "--commit" in argv:
        i = argv.index("--commit")
        if i + 1 >= len(argv):
            print(__doc__, file=sys.stderr)
            return 2
        commit = argv[i + 1]
        args = [a for a in argv[:i] + argv[i + 2:]]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    if not Path(args[0]).is_dir():
        print(f"copiar_registrar.py: no existe la carpeta {args[0]}", file=sys.stderr)
        return 2
    origen = copiar(args[0], commit)
    print(f"Copiado a {args[0]}/.automejora/registrar.py (versión {origen['version']}, sha256 {origen['sha256'][:12]}…)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
