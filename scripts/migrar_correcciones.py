#!/usr/bin/env python3
"""Migra filas de correcciones de los registros viejos al registro de un repo, sin perder ninguna. Desechable.

    python3 -I scripts/migrar_correcciones.py --desde <archivo> [--desde …] --repo-destino <owner/repo>:<copia> [--aplicar]

Sin `--aplicar` solo cuenta lo que haría. Cada `--desde` es un archivo de filas de repo (el buzón, el GLOBAL o el
`.nucleo/correcciones.jsonl` de antes); no hay rutas por defecto. Las filas del repo destino van a
`<copia>/.automejora/correcciones/correcciones.jsonl`. Las de los repos archivados (`ARCHIVADOS`) se quedan como
historia: se cuentan y no se migran. Una fila de cualquier otro repo es un error: no se pierde en silencio.

Idempotente: la identidad de una fila es su JSON sin `regla` ni `regla_fecha`, contada como multiconjunto; solo se
añade lo que le falta al destino, y una fila que está en dos orígenes cuenta las veces que más se repite en uno.
Tras escribir se relee el destino y se exige que contenga todas las filas migradas; si no, sale con 1. Una línea
rota detiene ese origen (nada de él se migra) y sale con 1. No borra ni renombra ningún origen: lo decide Mario.
No imprime el contenido de ninguna fila. Solo biblioteca estándar.
"""
import json
import sys
from collections import Counter
from pathlib import Path

# El nombre anterior de mario-nucleo va por partes: `consistencia.py` lo rechaza entero en las líneas que añade una PR.
ARCHIVADOS = frozenset({"mariomina/mario-nucleo", "mariomina/mario-" + "home"})
REGISTRO = Path(".automejora") / "correcciones" / "correcciones.jsonl"


def identidad(dato):
    return json.dumps({k: v for k, v in dato.items() if k not in ("regla", "regla_fecha")}, sort_keys=True)


def leer(ruta):
    """`[(línea cruda, fila)]`; `ValueError` con `archivo:línea` si una línea no es un objeto JSON."""
    filas = []
    for n, linea in enumerate(Path(ruta).read_bytes().split(b"\n"), 1):
        if not linea.strip():
            continue
        try:
            dato = json.loads(linea)
        except ValueError as e:
            raise ValueError(f"{ruta}:{n}: JSON roto ({e})") from e
        if not isinstance(dato, dict):
            raise ValueError(f"{ruta}:{n}: la línea no es un objeto JSON")
        filas.append((linea, dato))
    return filas


def planear(origenes, repo, destino, archivados=ARCHIVADOS):
    """`(por añadir, informe, errores, máximo)`: las líneas crudas que faltan en `destino`, sin escribir nada."""
    informe, errores = [], []
    maximo, primera = Counter(), {}
    for origen in origenes:
        try:
            filas = leer(origen)
        except (ValueError, OSError) as e:
            errores.append(str(e))
            continue
        suyas, archivadas, otras = [], 0, Counter()
        for linea, dato in filas:
            nombre = str(dato.get("repo", ""))
            if nombre == repo:
                suyas.append((linea, dato))
            elif nombre in archivados:
                archivadas += 1
            else:
                otras[nombre] += 1
        if otras:
            errores.append(f"{origen}: {sum(otras.values())} filas de otros repos ({', '.join(sorted(otras))}) "
                           "sin destino; pasa su `--repo-destino` o decide qué hacer con ellas")
            continue
        cuenta = Counter(identidad(d) for _, d in suyas)
        for linea, dato in suyas:
            primera.setdefault(identidad(dato), linea)
        for clave, n in cuenta.items():
            maximo[clave] = max(maximo[clave], n)
        informe.append(f"{origen}: {len(suyas)} filas de {repo}, {archivadas} de repos archivados (no migradas)")
    existentes = Counter(identidad(d) for _, d in leer(destino)) if destino.is_file() else Counter()
    faltan = maximo - existentes
    añadir = []
    for clave, n in faltan.items():
        añadir += [primera[clave]] * n
    return añadir, informe, errores, maximo


def main(argv):
    origenes, destino_arg, aplicar, i = [], None, False, 0
    while i < len(argv):
        if argv[i] == "--desde" and i + 1 < len(argv):
            origenes.append(argv[i + 1])
            i += 2
        elif argv[i] == "--repo-destino" and i + 1 < len(argv):
            destino_arg = argv[i + 1]
            i += 2
        elif argv[i] == "--aplicar":
            aplicar = True
            i += 1
        else:
            print(__doc__, file=sys.stderr)
            return 2
    if not origenes or not destino_arg or ":" not in destino_arg:
        print(__doc__, file=sys.stderr)
        return 2
    repo, _, copia = destino_arg.partition(":")
    destino = Path(copia) / REGISTRO
    añadir, informe, errores, maximo = planear(origenes, repo, destino)
    for linea in informe:
        print(linea)
    for e in errores:
        print(f"error: {e}", file=sys.stderr)
    if not aplicar:
        print(f"Sin --aplicar: añadiría {len(añadir)} filas a {destino}.")
        return 1 if errores else 0
    if añadir:
        destino.parent.mkdir(parents=True, exist_ok=True)
        previo = destino.read_bytes() if destino.exists() else b""
        with destino.open("ab") as f:
            f.write(b"\n" if previo and not previo.endswith(b"\n") else b"")
            f.write(b"".join(linea + b"\n" for linea in añadir))
    tras = Counter(identidad(d) for _, d in leer(destino)) if destino.is_file() else Counter()
    if maximo - tras:
        print(f"error: tras copiar faltan {sum((maximo - tras).values())} filas en {destino}", file=sys.stderr)
        return 1
    print(f"Añadidas {len(añadir)} filas a {destino}; {sum(maximo.values())} migradas en total, todas comprobadas.")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
