#!/usr/bin/env python3
"""Comprueba que la copia de `registrar.py` de un repo no se ha separado de la canónica.

    python3 -I scripts/copias_registrar.py [--repo <carpeta, por defecto .>] [--canonico <agentes/automejora>]

Falla (rc 1, `::error file=<archivo>::<motivo>`) si la copia `.automejora/registrar.py` del repo:
  - no existe, o le falta `.automejora/registrar.origen`;
  - está editada a mano: su sha256 no es el que declara `registrar.origen`;
  - está atrasada: `version` de `registrar.origen` no es el `VERSION` del canónico;
  - difiere del canónico con la misma versión (se cambió el canónico sin subir `VERSION`).
En todos los casos la solución es la misma: `python3 -I scripts/copiar_registrar.py <repo>` desde `mariomina/.github`.
Sin red ni token: el canónico es el que viene en este mismo checkout (en el CI, junto a la acción `acciones/pr`).
Solo biblioteca estándar.
"""
import json
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from copiar_registrar import CANONICO, sha256, version_de  # noqa: E402

ARREGLO = "ejecuta `python3 -I scripts/copiar_registrar.py <repo>` desde un clon de mariomina/.github"


def juzgar(repo, canonico=CANONICO):
    """`[(archivo, motivo)]` de lo que falla en la copia de `repo`; vacío si está al día."""
    copia = Path(repo) / ".automejora" / "registrar.py"
    origen = Path(repo) / ".automejora" / "registrar.origen"
    rel = ".automejora/registrar.py"
    if not copia.is_file():
        return [(rel, f"falta la copia de registrar.py; {ARREGLO}")]
    if not origen.is_file():
        return [(".automejora/registrar.origen", f"falta registrar.origen; {ARREGLO}")]
    try:
        datos = json.loads(origen.read_text(encoding="utf-8"))
        declarada, version = str(datos["sha256"]), str(datos["version"])
    except (ValueError, KeyError, TypeError):
        return [(".automejora/registrar.origen", f"registrar.origen no es el JSON {{version, commit, sha256}}; {ARREGLO}")]
    if sha256(copia) != declarada:
        return [(rel, f"la copia se editó a mano (su sha256 no es el de registrar.origen); {ARREGLO}")]
    canonica = version_de(canonico)
    if version != canonica:
        return [(rel, f"la copia es la versión {version} y la canónica es la {canonica}; {ARREGLO}")]
    if sha256(copia) != sha256(canonico):
        return [(rel, f"la copia difiere de la canónica sin cambiar VERSION ({version}); {ARREGLO}")]
    return []


def main(argv):
    repo, canonico = Path("."), CANONICO
    i = 0
    while i < len(argv):
        if argv[i] == "--repo" and i + 1 < len(argv):
            repo = Path(argv[i + 1])
        elif argv[i] == "--canonico" and i + 1 < len(argv):
            canonico = Path(argv[i + 1]) / "registrar.py"
        else:
            print(__doc__, file=sys.stderr)
            return 2
        i += 2
    if not canonico.is_file():
        print(f"copias_registrar.py: no encuentro el canónico {canonico}", file=sys.stderr)
        return 2
    fallos = juzgar(repo, canonico)
    for archivo, motivo in fallos:
        print(f"::error file={archivo}::{motivo}")
    if not fallos:
        print(f"Copia de registrar.py: al día (versión {version_de(canonico)})")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
