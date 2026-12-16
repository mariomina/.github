"""Contrato de PR: el cuerpo lleva las secciones del formato de pstack (`skills/poteto-mode/worker.md`).

`## Why`, `## What changed` y `## Verification` son obligatorias y llevan texto; `## Scope`, `## Tradeoffs` y
`## Blast Radius` se omiten si están vacías. También pasa un cuerpo con el formato anterior completo.
Lee la PR del evento de GitHub (`GITHUB_EVENT_PATH`). Sale con 1 y nombra cada sección que falta o está vacía.
Lee Markdown según CommonMark (sangría de títulos, vallas). Quedan exentas las PR cuyo autor está en `CONTRATO_EXENTOS` (logins separados por comas o espacios) o cuya rama
empieza por un prefijo de `CONTRATO_RAMAS_EXENTAS`: Dependabot y release-please escriben su propio cuerpo.
Uso local: python3 -I scripts/contrato_pr.py <archivo-del-cuerpo>
"""

import json
import os
import re
import sys

SECCIONES = ("Why", "What changed", "Verification")
# Las PR abiertas antes del cambio de formato siguen pasando.
ANTERIOR = ("Objetivo", "Hecho cuando", "Prueba")
COMENTARIO = re.compile(r"<!--.*?-->", re.S)
# CommonMark: un título ATX lleva de 0 a 3 espacios de sangría (4 o más es un bloque de código indentado).
TITULO = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t#]*$")
# Una valla se abre con 3 o más ` o ~ tras 0-3 espacios; la info string de una valla de ` no lleva `.
VALLA = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def faltan(cuerpo, secciones=SECCIONES):
    """Las secciones que faltan o están vacías, en el orden de `secciones`."""
    texto = COMENTARIO.sub("", cuerpo or "").replace("\r\n", "\n")
    contenido = {}
    actual = None
    valla = None  # (carácter, longitud) de la valla abierta
    for linea in texto.split("\n"):
        v = VALLA.match(linea)
        if valla:
            # Se cierra solo con el mismo carácter, al menos igual de larga y sin info string.
            if v and v.group(1)[0] == valla[0] and len(v.group(1)) >= valla[1] and not v.group(2).strip():
                valla = None
            m = None
        elif v and not (v.group(1)[0] == "`" and "`" in v.group(2)):
            valla = (v.group(1)[0], len(v.group(1)))
            m = None
        else:
            m = TITULO.match(linea.replace("\t", "    ", 1) if linea.startswith("\t") else linea)
        # Un `###` o más es texto de la sección en curso; `#` y `##` la cierran.
        if m and len(m.group(1)) <= 2:
            actual = m.group(2).strip() if m.group(1) == "##" else None
            if actual is not None:
                contenido.setdefault(actual, "")
            continue
        if actual is not None:
            contenido[actual] += linea.strip()
    return [s for s in secciones if not contenido.get(s)]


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
    if not faltan(cuerpo, ANTERIOR):
        print("Contrato de PR completo, con el formato anterior: " + ", ".join(f"## {s}" for s in ANTERIOR))
        return 0
    falta = faltan(cuerpo)
    for s in falta:
        print(f"::error::Contrato de PR: falta la sección `## {s}` o está vacía (CONTRIBUTING.md)")
    if not falta:
        print("Contrato de PR completo: " + ", ".join(f"## {s}" for s in SECCIONES))
    return 1 if falta else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
