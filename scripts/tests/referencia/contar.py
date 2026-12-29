#!/usr/bin/env python3
"""Cuenta por clase las correcciones sin regla de un bot.

Uso:
  contar.py --bot-dir DIR            imprime clase<TAB>filas sin regla; sale con 0
  contar.py --bot-dir DIR --aviso    precheck: imprime las clases con 2 o más filas sin regla;
                                     sale con 0 si hay alguna y con 3 si no

Sale con 2 si la carpeta del bot no existe.
"""
import argparse
import collections
import json
import os
import sys

UMBRAL = 2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bot-dir", required=True)
    ap.add_argument("--aviso", action="store_true")
    a = ap.parse_args()

    bot_dir = os.path.abspath(os.path.expanduser(a.bot_dir))
    if not os.path.isdir(bot_dir):
        print(f"error: no existe la carpeta del bot: {bot_dir}", file=sys.stderr)
        return 2
    p = os.path.join(bot_dir, "automejora", "correcciones.jsonl")

    c = collections.Counter()
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for n, linea in enumerate(f, 1):
                linea = linea.strip()
                if not linea:
                    continue
                try:
                    fila = json.loads(linea)
                except json.JSONDecodeError:
                    print(f"aviso: línea {n} no es JSON; se ignora", file=sys.stderr)
                    continue
                if not str(fila.get("regla", "")).strip():
                    c[str(fila.get("clase", "")).strip() or "(sin-clase)"] += 1

    if a.aviso:
        pasan = sorted((k, v) for k, v in c.items() if v >= UMBRAL)
        for k, v in pasan:
            print(f"{k}\t{v}")
        return 0 if pasan else 3

    for k, v in sorted(c.items()):
        print(f"{k}\t{v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
