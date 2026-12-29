#!/usr/bin/env python3
"""Fusiona una PR solo si Mario dijo que sí en un item de Orca.

    python3 -I ~/.agents/permisos/con-el-si.py --item <n> --pr <dueño/repo#n>

Freno de emergencia: con un issue abierto cuyo título empiece por «FRENO:» en el repo de la PR, no hace nada y lo dice.
Si no se puede comprobar, tampoco. Reanudar es cerrar el issue.

Exige, en este orden: un evento del item con `actor.kind` igual a `owner` que apruebe esa PR; la PR abierta y el CI en
verde; y que el último veredicto de verificador-m sea PASS o PASS+NOTES sobre el commit actual. Entonces la fusiona
(squash, solo si el commit sigue siendo el mismo) y deja en el item un comentario con el commit.

Qué cuenta como sí: un comentario de Mario que nombre la PR y diga que se fusione o que la aprueba, o un «sí» a una
pregunta que la nombre y hable de fusionarla. La PR se nombra con su enlace, `dueño/repo#n`, `repo#n` (de mariomina) o
`#n`, si en el item solo hay una PR con ese número. Manda lo último que dijo Mario: un «no» posterior lo anula. Ante la
duda, no fusiona.

Sale con 0 si fusionó; 1 si no fusionó; 2 si las opciones están mal; 3 si dio la orden de fusionar y no pudo
confirmarla o anotarla en el item. Es una barrera contra el descuido, no un aislamiento.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata

DUENO = "mariomina"
FRENO = "FRENO:"  # el mismo prefijo que scripts/github_pendientes.py
APP_VERIFICADOR = 5854452  # la misma App que publica con verificador-m/comentar.py

NOMBRE = r"[A-Za-z0-9._-]+"
RE_PR = re.compile(rf"([A-Za-z0-9-]+)/({NOMBRE})#([1-9][0-9]*)")
# Enlace, dueño/repo#n, repo#n y #n.
RE_REFERENCIA = re.compile(
    rf"github\.com/([A-Za-z0-9-]+)/({NOMBRE})/pull/([0-9]+)|(?<![\w./-])(?:([A-Za-z0-9-]+)/)?({NOMBRE})?#([0-9]+)\b")

RE_ORDEN = re.compile(r"\b(?:(?:fusion|merge)(?:a|ar|en|ad)?(?:l[ao]s?)?|aprueb[oa]|aprobad[oa]s?)\b")
VERBO = r"(?:fusion|merge|aprueb|aprob)\w*"
RE_PREGUNTA = re.compile(r"\b(?:fusion|merge)(?:o|e|es|as|ar|en|amos|emos)(?:l[ao]s?)?\b")
RE_NEGACION = re.compile(r"\b(?:no|ni|nunca|tampoco|sin|espera|esperad|todavia|aun|cancel[ao]|anul[ao]|retir[ao]|deten)\b")
RE_SIN_FUSIONAR = re.compile(rf"\b(?:no|sin|evit\w+|en vez de|en lugar de|antes de)(?: \w+){{0,3}} {VERBO}")
RE_SI = re.compile(r"\W*(?:si|ok|vale|dale|adelante|claro|hazlo|de acuerdo)\b")


class Error(Exception):
    pass


def llano(texto):
    partido = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in partido if not unicodedata.combining(c))


def referencias(texto, contexto):
    """PR que nombra `texto`. Un `#n` a secas vale solo si en `contexto` hay una única PR con ese número."""
    salida = set()
    for m in RE_REFERENCIA.finditer(texto):
        dueno, repo, n = m.group(1, 2, 3) if m.group(1) else m.group(4, 5, 6)
        if repo:
            salida.add(((dueno or DUENO).lower(), repo.lower(), int(n)))
        else:
            posibles = {r for r in contexto if r[2] == int(n)}
            salida.add(posibles.pop() if len(posibles) == 1 else (None, None, int(n)))
    return salida


def partes(datos):
    """(pregunta, respuesta) de un comentario. Con varias preguntas, el texto trae una línea `pregunta → respuesta`."""
    texto, preguntas = datos["text"], (datos.get("answeredText") or "").strip()
    pares = [(p, linea[len(p) + 3:]) for linea in texto.splitlines() for p in preguntas.splitlines()
             if p.strip() and linea.startswith(p + " → ")]
    return pares or [(preguntas, texto)]


def postura(pregunta, respuesta, pr, contexto):
    """True si aprueba fusionar `pr`, False si lo niega y None si no dice nada de ella."""
    r, p = llano(respuesta), llano(pregunta)
    en_respuesta = referencias(respuesta, contexto)
    nombradas = en_respuesta or referencias(pregunta, contexto)
    if RE_NEGACION.search(r):
        return False if pr in nombradas or (not nombradas and re.search(VERBO, r)) else None
    if pr not in nombradas or "?" in r:
        return None
    if RE_ORDEN.search(r):
        return True
    return True if RE_SI.match(r) and RE_PREGUNTA.search(p) and not RE_SIN_FUSIONAR.search(p) else None


def evento_del_si(eventos, pr):
    """Id del evento donde Mario aprueba `pr`, si es lo último que dijo de ella."""
    contexto, vigente = set(), None
    for e in eventos:
        datos = e.get("data") or {}
        for campo in ("answeredText", "text"):
            if isinstance(datos.get(campo), str):
                contexto |= {r for r in referencias(datos[campo], contexto) if r[0]}
        if (e.get("actor") or {}).get("kind") != "owner" or not isinstance(datos.get("text"), str):
            continue
        posturas = [postura(p, r, pr, contexto) for p, r in partes(datos)]
        if False in posturas:
            vigente = None
        elif True in posturas:
            vigente = e["id"]
    return vigente


def ejecutar(*orden, falla=True):
    try:
        p = subprocess.run(orden, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Error(f"`{' '.join(orden[:3])}` no se pudo ejecutar: {e}") from e
    if falla and p.returncode:
        raise Error(f"`{' '.join(orden[:3])}` falló: {(p.stderr or p.stdout).strip()}")
    return p.stdout


def orca(*args):
    # En Linux, `orca` a secas puede ser el lector de pantalla.
    programa = shutil.which("orca-ide") or shutil.which("orca")
    if not programa:
        raise Error("no está el comando de Orca")
    # `local`: los items de esta máquina, aunque el entorno apunte a otro Orca.
    datos = json.loads(ejecutar(programa, "bot", "item", *args, "--environment", "local", "--json"))
    if datos.get("ok") is not True:
        raise Error(f"Orca respondió con un error: {datos.get('error')}")
    return datos["result"]


def comprobar_freno(repo):
    lineas = ejecutar("gh", "api", f"repos/{repo}/issues?state=open&per_page=100", "--paginate", "--jq",
                      '.[] | {title, number, pr: has("pull_request")} | tojson').splitlines()
    for i in (json.loads(linea) for linea in lineas if linea):
        if i["title"].startswith(FRENO) and not i["pr"]:
            raise Error(f"freno activo en {repo}#{i['number']}: «{i['title']}». Se reanuda al cerrar ese issue")


def ver_pr(repo, n):
    return json.loads(ejecutar("gh", "pr", "view", n, "-R", repo, "--json", "state,isDraft,headRefOid,mergeCommit"))


def comprobar_ci(repo, n):
    # `gh pr checks` sale con error si alguno falla o sigue en curso: se juzga por lo que lista.
    salida = ejecutar("gh", "pr", "checks", n, "-R", repo, "--json", "name,bucket", falla=False)
    checks = json.loads(salida) if salida.strip() else []
    malos = [f"{c['name']} ({c['bucket']})" for c in checks if c["bucket"] not in ("pass", "skipping")]
    if malos:
        raise Error(f"el CI no está en verde: {', '.join(malos)}")
    if not any(c["bucket"] == "pass" for c in checks):
        raise Error("el CI no tiene ningún check en verde")


def comprobar_veredicto(repo, n, head):
    lineas = ejecutar("gh", "api", f"repos/{repo}/issues/{n}/comments?per_page=100", "--paginate", "--jq",
                      ".[] | {app: .performed_via_github_app.id, body, created_at, updated_at} | tojson").splitlines()
    comentarios = [json.loads(linea) for linea in lineas if linea]
    veredictos = [c for c in comentarios if c["app"] == APP_VERIFICADOR and c["body"].startswith("## Veredicto:")]
    if not veredictos:
        raise Error("la PR no tiene veredicto de verificador-m")
    ultimo = max(veredictos, key=lambda c: c["created_at"])
    if ultimo["created_at"] != ultimo["updated_at"]:
        raise Error("el último veredicto está editado")
    m = re.match(r"## Veredicto: (\S+)\s+Head verificado: ([0-9a-f]{40})\b", ultimo["body"])
    if not m or m.group(1) not in ("PASS", "PASS+NOTES"):
        raise Error(f"el último veredicto no es PASS: {ultimo['body'].splitlines()[0]}")
    if m.group(2) != head:
        raise Error(f"el veredicto es de {m.group(2)[:7]} y la PR va por {head[:7]}")


def fusionar(item, dueno, repo, n):
    nombre = f"{dueno}/{repo}"
    comprobar_freno(nombre)
    evento = evento_del_si(orca("show", item)["events"], (dueno.lower(), repo.lower(), int(n)))
    if not evento:
        raise Error(f"en el item {item} no hay un sí vigente de Mario para {nombre}#{n}. Vale, escrito por él en el "
                    f"item: «Fusiona {nombre}#{n}»")
    pr = ver_pr(nombre, n)
    if pr["state"] != "OPEN" or pr["isDraft"]:
        raise Error(f"la PR no está lista: {'es un borrador' if pr['isDraft'] else pr['state']}")
    head = pr["headRefOid"]
    comprobar_ci(nombre, n)
    comprobar_veredicto(nombre, n, head)
    ejecutar("gh", "pr", "merge", n, "-R", nombre, "--squash", "--match-head-commit", head)
    return evento


def anotar(item, nombre, n, evento):
    pr = ver_pr(nombre, n)
    if pr["state"] != "MERGED":
        raise Error(f"la PR sigue {pr['state']}")
    texto = f"Fusionada {nombre}#{n} en {pr['mergeCommit']['oid']}, con el sí de Mario en {evento}."
    print(texto)
    orca("comment", item, "--text", texto)


def main(argv):
    a = argparse.ArgumentParser(description="Fusiona una PR solo si Mario dijo que sí en un item de Orca.",
                                allow_abbrev=False)
    a.add_argument("--item", required=True, metavar="<n>")
    a.add_argument("--pr", required=True, metavar="<dueño/repo#n>")
    op = a.parse_args(argv)
    m = RE_PR.fullmatch(op.pr)
    if not re.fullmatch(r"[1-9][0-9]*", op.item) or not m or m.group(2) in (".", ".."):
        a.error("--item es un número y --pr tiene la forma dueño/repo#n")
    dueno, repo, n = m.groups()
    raras = (ValueError, KeyError, TypeError, AttributeError)
    try:
        evento = fusionar(op.item, dueno, repo, n)
    except (Error, *raras) as e:
        print(f"No se fusiona: {e if isinstance(e, Error) else f'respuesta inesperada ({e!r})'}", file=sys.stderr)
        return 1
    try:
        anotar(op.item, f"{dueno}/{repo}", n, evento)
    except (Error, *raras) as e:
        print(f"Se dio la orden de fusionar, pero falta confirmarla o anotarla en el item {op.item}: {e!r}",
              file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
