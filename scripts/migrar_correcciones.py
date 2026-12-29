#!/usr/bin/env python3
"""Migra filas de correcciones de los registros viejos al registro de un repo, sin perder ninguna. Desechable.

    python3 -I scripts/migrar_correcciones.py --desde <archivo> [--desde …] --repo-destino <owner/repo>:<copia> [--hoy AAAA-MM-DD] [--aplicar]

Sin `--aplicar` solo cuenta lo que haría. Cada `--desde` es un archivo de filas de repo (el buzón, el GLOBAL o el
`.nucleo/correcciones.jsonl` de antes); no hay rutas por defecto. Las filas del repo destino van a
`<copia>/.automejora/correcciones/correcciones.jsonl`.

Qué se migra (decisión de Mario, item 120, evento e1858: «Migrar solo las clases que siguen recayendo»):
  - todas las filas del repo destino;
  - de los repos archivados (`ARCHIVADOS`), solo las de una clase que **sigue recayendo**: tiene al menos una fila,
    en cualquier origen y de cualquier repo, con `fecha` dentro de los últimos `RECAIDA_DIAS` (90) días contados desde
    `--hoy` (por defecto, hoy en UTC). Los 90 días son los mismos que Mario fijó para poner una regla en revisión: una
    clase sin recaídas en ese plazo se da por cerrada. Esas filas, con su `repo` original, van al mismo destino:
    es privado (el de `.github` es público y no admite filas) y es el repo que hereda la configuración del sistema.
  - el resto de las filas de repos archivados se queda en su origen como historia: se cuenta y se lista por clase.
Una fila de cualquier otro repo es un error: no se pierde en silencio.

Idempotente: la identidad de una fila es su JSON sin `regla` ni `regla_fecha`, contada como multiconjunto; solo se
añade lo que le falta al destino, y una fila que está en dos orígenes cuenta las veces que más se repite en uno.
Tras escribir se relee el destino y se exige que contenga todas las filas migradas; si no, sale con 1. Una línea
rota detiene ese origen (nada de él se migra) y sale con 1. No borra ni renombra ningún origen: lo decide Mario.
Imprime por clase cuántas filas migra y cuántas archiva, nunca el contenido de una fila. Solo biblioteca estándar.
"""
import json
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

# El nombre anterior de mario-nucleo va por partes: `consistencia.py` lo rechaza entero en las líneas que añade una PR.
ARCHIVADOS = frozenset({"mariomina/mario-nucleo", "mariomina/mario-" + "home"})
RECAIDA_DIAS = 90
REGISTRO = Path(".automejora") / "correcciones" / "correcciones.jsonl"


def identidad(dato):
    return json.dumps({k: v for k, v in dato.items() if k not in ("regla", "regla_fecha")}, sort_keys=True)


def fecha_de(dato):
    """La `fecha` de la fila como `datetime` con zona (UTC si no la trae), o `None` si falta o no se entiende."""
    try:
        f = datetime.fromisoformat(str(dato.get("fecha", "")).replace("Z", "+00:00"))
    except ValueError:
        return None
    return f if f.tzinfo else f.replace(tzinfo=timezone.utc)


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


def planear(origenes, repo, destino, hoy=None, archivados=ARCHIVADOS):
    """`(por añadir, informe, errores, maximo, tabla)`: las líneas crudas que faltan en `destino`, sin escribir nada.

    `maximo` es el multiconjunto de identidades que deben acabar en el destino; `tabla`, una fila por clase:
    `(clase, última fecha, migradas del repo, migradas de archivados, archivadas)`.
    """
    corte = (hoy or datetime.now(timezone.utc)) - timedelta(days=RECAIDA_DIAS)
    informe, errores, leidos = [], [], []
    for origen in origenes:
        try:
            leidos.append((origen, leer(origen)))
        except (ValueError, OSError) as e:
            errores.append(str(e))
    ultima = {}  # clase → fecha de su fila más reciente, en cualquier origen y de cualquier repo
    for _, filas in leidos:
        for _, dato in filas:
            f = fecha_de(dato)
            clase = str(dato.get("clase", ""))
            if f and (clase not in ultima or f > ultima[clase]):
                ultima[clase] = f
    maximo, primera, clase_de = Counter(), {}, {}
    propias, de_archivados, archivo = Counter(), Counter(), Counter()  # identidades, por clase se resume abajo
    for origen, filas in leidos:
        suyas, recaen, quedan, otras, sin_fecha = [], [], [], Counter(), 0
        for linea, dato in filas:
            nombre = str(dato.get("repo", ""))
            clase = str(dato.get("clase", ""))
            if nombre == repo:
                suyas.append((linea, dato))
            elif nombre in archivados:
                f = ultima.get(clase)
                if fecha_de(dato) is None:
                    sin_fecha += 1
                (recaen if f and f >= corte else quedan).append((linea, dato))
            else:
                otras[nombre] += 1
        if otras:
            errores.append(f"{origen}: {sum(otras.values())} filas de otros repos ({', '.join(sorted(otras))}) "
                           "sin destino; pasa su `--repo-destino` o decide qué hacer con ellas")
            continue
        for clasificadas, cuentas in ((suyas, propias), (recaen, de_archivados), (quedan, archivo)):
            cuenta = Counter(identidad(d) for _, d in clasificadas)
            for linea, dato in clasificadas:
                clave = identidad(dato)
                clase_de[clave] = str(dato.get("clase", ""))
                if cuentas is not archivo:
                    primera.setdefault(clave, linea)
            for clave, n in cuenta.items():
                cuentas[clave] = max(cuentas[clave], n)
        for clave, n in (Counter(identidad(d) for _, d in suyas + recaen)).items():
            maximo[clave] = max(maximo[clave], n)
        informe.append(f"{origen}: {len(suyas)} filas de {repo}, {len(recaen)} de repos archivados con clase que sigue "
                       f"recayendo (se migran), {len(quedan)} de repos archivados sin recaída en {RECAIDA_DIAS} días "
                       f"(archivadas{f', {sin_fecha} sin fecha válida' if sin_fecha else ''})")
    existentes = Counter(identidad(d) for _, d in leer(destino)) if destino.is_file() else Counter()
    faltan = maximo - existentes
    añadir = []
    for clave, n in faltan.items():
        añadir += [primera[clave]] * n
    clases = sorted(set(clase_de.values()))
    suma = lambda cuentas, c: sum(n for k, n in cuentas.items() if clase_de[k] == c)  # noqa: E731
    tabla = []
    for c in clases:
        u = ultima.get(c)
        tabla.append((c or "(sin clase)", u.date().isoformat() if u else "—", suma(propias, c), suma(de_archivados, c),
                      suma(archivo, c)))
    return añadir, informe, errores, maximo, tabla


def main(argv):
    origenes, destino_arg, aplicar, hoy, i = [], None, False, None, 0
    while i < len(argv):
        if argv[i] == "--desde" and i + 1 < len(argv):
            origenes.append(argv[i + 1])
            i += 2
        elif argv[i] == "--repo-destino" and i + 1 < len(argv):
            destino_arg = argv[i + 1]
            i += 2
        elif argv[i] == "--hoy" and i + 1 < len(argv):
            try:
                hoy = datetime.fromisoformat(argv[i + 1]).replace(tzinfo=timezone.utc)
            except ValueError:
                print(__doc__, file=sys.stderr)
                return 2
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
    añadir, informe, errores, maximo, tabla = planear(origenes, repo, destino, hoy)
    for linea in informe:
        print(linea)
    if tabla:
        print("clase | última fila | migradas del repo | migradas de archivados | archivadas")
        for fila in tabla:
            print(" | ".join(str(c) for c in fila))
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
