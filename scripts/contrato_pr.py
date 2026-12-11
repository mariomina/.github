"""Contrato de PR (AD-12): el cuerpo de la PR lleva `## Objetivo`, `## Hecho cuando` y `## Prueba`, cada una con texto.

Lee la PR del evento de GitHub (`GITHUB_EVENT_PATH`). Sale con 1 y nombra cada sección que falta o está vacía.
Quedan exentas las PR cuyo autor está en `CONTRATO_EXENTOS` (logins separados por comas o espacios) o cuya rama
empieza por un prefijo de `CONTRATO_RAMAS_EXENTAS`: Dependabot y release-please escriben su propio cuerpo.
Uso local: python3 -I scripts/contrato_pr.py <archivo-del-cuerpo>
"""

import json
import os
import re
import sys

SECCIONES = ("Objetivo", "Hecho cuando", "Prueba")
COMENTARIO = re.compile(r"<!--.*?-->", re.S)
TITULO = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")


def faltan(cuerpo):
    """Las secciones del contrato que faltan o están vacías, en el orden del contrato."""
    texto = COMENTARIO.sub("", cuerpo or "").replace("\r\n", "\n")
    contenido = {}
    actual = None
    en_bloque = False
    for linea in texto.split("\n"):
        # Dentro de un bloque de código (``` o ~~~), un `## ...` es texto, no un título.
        if linea.strip().startswith(("```", "~~~")):
            en_bloque = not en_bloque
        m = None if en_bloque else TITULO.match(linea.strip())
        # Un `###` o más es texto de la sección en curso; `#` y `##` la cierran.
        if m and len(m.group(1)) <= 2:
            actual = m.group(2).strip() if m.group(1) == "##" else None
            if actual is not None:
                contenido.setdefault(actual, "")
            continue
        if actual is not None:
            contenido[actual] += linea.strip()
    return [s for s in SECCIONES if not contenido.get(s)]


def lista(valor):
    return [x for x in re.split(r"[\s,]+", valor or "") if x]


def exenta(autor, rama, exentos, prefijos):
    return autor in exentos or any(rama.startswith(p) for p in prefijos)


def main(argv):
    if len(argv) > 1:
        with open(argv[1], encoding="utf-8") as f:
            cuerpo, autor, rama = f.read(), "", ""
    else:
        with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
            pr = json.load(f)["pull_request"]
        cuerpo, autor, rama = pr.get("body"), pr["user"]["login"], pr["head"]["ref"]
    if exenta(autor, rama, lista(os.environ.get("CONTRATO_EXENTOS")), lista(os.environ.get("CONTRATO_RAMAS_EXENTAS"))):
        print("PR exenta del contrato (autor o rama en la lista de exentos)")
        return 0
    falta = faltan(cuerpo)
    for s in falta:
        print(f"::error::Contrato de PR: falta la sección `## {s}` o está vacía (CONTRIBUTING.md)")
    if not falta:
        print("Contrato de PR completo: " + ", ".join(f"## {s}" for s in SECCIONES))
    return 1 if falta else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
