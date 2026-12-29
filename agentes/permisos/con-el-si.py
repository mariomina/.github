#!/usr/bin/env python3
"""Fusiona una PR solo si Mario dijo que sí en un item de Orca.

    python3 -I ~/.agents/permisos/con-el-si.py preguntar --item <n> --pr <dueño/repo#n>
    python3 -I ~/.agents/permisos/con-el-si.py --item <n> --pr <dueño/repo#n>

`preguntar` pone el item en Needs you con la única pregunta que vale: «¿Fusiono <repo>#<n>, toca <rutas protegidas>?», o
sin «toca» si no toca ninguna. La orden sin `preguntar` fusiona. En las dos, `repo#n` a secas es de mariomina.

Freno de emergencia: con un issue abierto cuyo título empiece por «FRENO:» en el repo de la PR, no hace nada y lo dice.
Si no se puede comprobar, tampoco. Reanudar es cerrar el issue.

Exige, en este orden: un evento del item con `actor.kind` igual a `owner` que apruebe esa PR; la PR abierta; que el item
nombre las rutas protegidas que toca; el CI en verde; y que el último veredicto de verificador-m sea PASS o PASS+NOTES
sobre el commit actual. Entonces la fusiona (squash, solo si el commit sigue siendo el mismo) y deja en el item un
comentario con el commit.

Qué cuenta como sí: un comentario de Mario que sea solo la orden de fusionar o aprobar la PR («Fusiona .github#5», «Sí,
apruebo fusionar .github#5 y .github#6»), o un «sí» a la pregunta de `preguntar`. Al fusionar se vuelve a componer esa
pregunta: si un push cambió las rutas protegidas, el texto ya no es el mismo, el sí no cuenta y hay que preguntar otra vez.
La frase entera tiene que tener esa forma: con una condición, una duda u otra cosa añadida, no vale. Admite detrás lo que
toca la PR («, toca scripts/») y «cuando esté en verde», que se comprueba aquí. La PR se nombra con su enlace,
`dueño/repo#n`, `repo#n` (de mariomina) o `#n`, si en el item solo hay una PR con ese número. Manda lo último que dijo Mario:
cualquier otra cosa que diga después de esa PR anula el sí. Ante la duda, no fusiona.

Rutas protegidas: `AGENTS.md`, `.github/workflows/` y `.github/actions/` en todo repo, más las que lista la línea «Rutas
protegidas» de su `AGENTS.md`, leído en la rama de destino. Cada archivo protegido que toca la PR tiene que estar nombrado
en el item, él o su carpeta protegida, antes del sí de Mario o en el propio sí: lo que se añade después no lo vio.

Sale con 0 si fusionó o preguntó; 1 si no lo hizo; 2 si las opciones están mal; 3 si dio la orden de fusionar y no pudo
confirmarla o anotarla en el item. Es una barrera contra el descuido, no un aislamiento.
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from urllib.parse import quote

DUENO = "mariomina"
FRENO = "FRENO:"  # el mismo prefijo que scripts/github_pendientes.py
PROTEGIDAS = ("AGENTS.md", ".github/workflows/", ".github/actions/")  # en todo repo, aunque su AGENTS.md no las liste
APP_VERIFICADOR = 5854452  # la misma App que publica con verificador-m/comentar.py
STATUS_VERIFICADOR = "verificador-m"  # el status que comentar.py pone en el commit verificado

NOMBRE = r"[A-Za-z0-9._-]+"
RE_PR = re.compile(rf"(?:([A-Za-z0-9-]+)/)?({NOMBRE})#([1-9][0-9]*)")
# Enlace, dueño/repo#n, repo#n y #n.
RE_REFERENCIA = re.compile(
    rf"github\.com/([A-Za-z0-9-]+)/({NOMBRE})/pull/([0-9]+)|(?<![\w./-])(?:([A-Za-z0-9-]+)/)?({NOMBRE})?#([0-9]+)\b")

# Sobre el texto de `forma`: `@` es una PR y `%`, una ruta.
SI = r"(?:si|ok|vale|dale|adelante|claro|hazlo|hazla|de acuerdo|perfecto)"
ORDEN = (r"(?:(?:fusiona|mergea)(?:l[ao]s?)?|haz(?:le)? merge(?: de| a)?|aprobad[ao]s?(?: la fusion de)?|"
         r"(?:apruebo|autorizo)(?: (?:la fusion(?: de)?|(?:fusionar|mergear)(?:l[ao]s?)?|que (?:se fusionen?|l[ao]s? fusiones)))?)")
LAS_PR = r"(?:(?:la |las )?(?:prs? )?@(?:(?:,| y|, y) (?:la |las )?(?:prs? )?@)*)"
RUTAS = r"(?:las? rutas? (?:protegidas? )?)?%(?:(?:,| y|, y) %)*"
COLA = (r"(?: ya| ahora)?(?:,? cuando (?:el ci )?este en verde)?"
        rf"(?:,? (?:que )?(?:toca|cambia) {RUTAS}| \((?:toca |cambia )?{RUTAS}\))?(?:, (?:por favor|gracias))?")
RE_ORDEN = re.compile(rf"(?:{SI},? |por favor, )?{ORDEN},? {LAS_PR}{COLA}|{LAS_PR},? (?:{SI}, )?(?:aprobadas?|fusionalas?){COLA}")
RE_SI = re.compile(rf"{SI}(?:,? (?:{ORDEN}|{SI}))?{COLA}|{ORDEN}{COLA}")
RE_DUDA = re.compile(r"\b(?:no|ni|nunca|tampoco|sin|espera|esperad|todavia|aun|cancel[ao]|anul[ao]|retir[ao]|deten|antes)\b")
RE_ALTO = re.compile(r"\W*(?:no|espera|esperad|cancel[ao]|anul[ao]|retir[ao]|deten|para|alto)\b")
RE_FUSION = re.compile(r"\b(?:fusion|merge|aprueb|aprob|autoriz)")
RE_RUTA = re.compile(r"[\w.*-]*/[\w./*-]*|[\w-]+\.[a-z]{1,5}\b")
RE_PROTEGIDAS = re.compile(r"^\s*[-*]\s+\**Rutas protegidas\**\s*(?:\([^)]*\))?(.*)$", re.M)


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


def forma(texto):
    """El texto sin tildes, con `@` por cada PR y `%` por cada ruta, y comas por puntos y saltos de línea."""
    texto = re.sub(rf"(?:https?://(?:www\.)?)?(?:{RE_REFERENCIA.pattern})(?:/(?:files|checks))?", "@", texto)
    texto = RE_RUTA.sub("%", llano(texto).replace("`", ""))
    texto = re.sub(r"\s*(?:[.,:;!]+(?:\s+|$)|\n\s*)", ", ", re.sub(r"[¡*]", "", texto.strip()))
    return re.sub(r"\s+", " ", texto).strip(" ,")


def partes(datos, preguntas):
    """(pregunta, respuesta) de un comentario. Con varias preguntas, el texto trae `pregunta → respuesta` por cada una."""
    texto = datos["text"]
    marcas = sorted((m.start(), m.end(), p) for p in preguntas if p.strip()
                    for m in re.finditer(rf"^{re.escape(p)} → ", texto, re.M))
    if marcas:
        finales = [m[0] for m in marcas[1:]] + [len(texto)]
        return [(p, texto[fin:siguiente].strip()) for (_, fin, p), siguiente in zip(marcas, finales)]
    # Varias preguntas sin decir a cuál responde: vale solo si la respuesta nombra la PR.
    return [(preguntas[0] if len(preguntas) == 1 else "", texto)]


def componer_pregunta(dueno, repo, n, rutas):
    """La única pregunta que vale para fusionar: `preguntar` la escribe y `postura` exige que sea esta."""
    nombre = repo if dueno.lower() == DUENO else f"{dueno}/{repo}"
    return f"¿Fusiono {nombre}#{n}{', toca ' + ', '.join(rutas) if rutas else ''}?"


def postura(pregunta, respuesta, pr, contexto, valida):
    """True si aprueba fusionar `pr`, False si dice otra cosa de ella y None si no habla de ella.

    `valida` es la pregunta de `componer_pregunta` con las rutas que la PR toca ahora."""
    r, en_respuesta, en_pregunta = forma(respuesta), referencias(respuesta, contexto), referencias(pregunta, contexto)
    if en_respuesta and RE_ORDEN.fullmatch(r):
        return True if pr in en_respuesta else None
    if en_respuesta & {pr, (None, None, pr[2])}:
        return False
    if pregunta.strip().lower() == valida.lower():  # GitHub no distingue mayúsculas en `dueño/repo`
        return not en_respuesta and RE_SI.fullmatch(r) is not None
    if pr in en_pregunta:
        return False
    if en_respuesta or en_pregunta:
        return None
    return False if RE_DUDA.search(r) and RE_FUSION.search(r) or not pregunta and RE_ALTO.match(r) else None


def preguntas_de(datos, eventos):
    """Las preguntas que responde un comentario: están en el evento `answers`; Orca no siempre las copia."""
    for e in eventos:
        if e["id"] == datos.get("answers"):
            return [q["prompt"] for q in ((e.get("data") or {}).get("ask") or {}).get("questions") or []]
    return []


def evento_del_si(eventos, pr, valida):
    """Id del evento donde Mario aprueba `pr`, si es lo último que dijo de ella."""
    contexto, vigente = set(), None
    for e in eventos:
        datos = e.get("data") or {}
        for campo in ("answeredText", "text"):
            if isinstance(datos.get(campo), str):
                contexto |= {r for r in referencias(datos[campo], contexto) if r[0]}
        if (e.get("actor") or {}).get("kind") != "owner" or not isinstance(datos.get("text"), str):
            continue
        posturas = [postura(p, r, pr, contexto, valida) for p, r in partes(datos, preguntas_de(datos, eventos))]
        if False in posturas:
            vigente = None
        elif True in posturas:
            vigente = e["id"]
    return vigente


def textos(dato):
    """Lo escrito en los datos de un evento: título, descripción, comentarios y preguntas. Ni enlaces ni valores viejos."""
    if isinstance(dato, dict):
        return [t for k, v in dato.items() if k not in ("links", "from") for t in textos(v)]
    if isinstance(dato, list):
        return [t for v in dato for t in textos(v)]
    return [dato] if isinstance(dato, str) else []


def nombra(texto, ruta):
    """True si `texto` nombra `ruta` entera. La barra final sobra solo si la ruta tiene otra: «scripts» es una palabra."""
    base = ruta.rstrip("/")
    barra = r"/\*{0,2}" if ruta.endswith("/") else ""
    if barra and "/" in base:
        barra = f"(?:{barra})?"
    return re.search(rf"(?<![\w./-]){re.escape(base)}{barra}(?![\w/*<{{-]|\.\w)", texto) is not None


def tocadas(archivos, protegidas):
    """Las rutas protegidas donde cae algún archivo, con barra final si son carpetas."""
    bases = {r.rstrip("/") for r in protegidas}
    carpetas = {b + "/" for b in bases if any(a.startswith(b + "/") for a in archivos)}
    return sorted(bases.intersection(archivos) | carpetas)


def sin_nombrar(archivos, protegidas, texto):
    """Archivos protegidos que `texto` no nombra: ni ellos ni una carpeta suya que esté dentro de la ruta protegida."""
    faltan = []
    for archivo in archivos:
        for ruta in protegidas:
            base = ruta.rstrip("/")
            if archivo != base and not archivo.startswith(base + "/"):
                continue
            trozos = archivo.split("/")
            carpetas = ["/".join(trozos[:i]) + "/" for i in range(base.count("/") + 1, len(trozos))]
            if not any(nombra(texto, r) for r in (archivo, *carpetas)):
                faltan.append(archivo)
                break
    return faltan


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
    return json.loads(ejecutar("gh", "pr", "view", n, "-R", repo, "--json",
                               "state,isDraft,headRefOid,mergeCommit,baseRefName,changedFiles"))


def rutas_protegidas(repo, rama):
    try:
        agents = ejecutar("gh", "api", f"repos/{repo}/contents/AGENTS.md?ref={quote(rama, safe='')}",
                          "-H", "Accept: application/vnd.github.raw")
    except Error as e:
        if "HTTP 404" not in str(e):
            raise
        agents = ""  # el repo no tiene AGENTS.md
    rutas = set(PROTEGIDAS)
    for linea in RE_PROTEGIDAS.findall(agents):
        listadas = re.findall(r"`([^`\s]+)`", linea)
        if not listadas:
            raise Error(f"no se entiende la línea «Rutas protegidas» del AGENTS.md de {repo}")
        rutas.update(re.sub(r"/\*+$", "/", r) for r in listadas)
    return rutas


def archivos_de(repo, n, pr):
    """Los archivos que cambia la PR. `gh pr diff` calla el nombre viejo de los renombrados y escapa las tildes: van de la API."""
    nombres = ejecutar("gh", "pr", "diff", n, "-R", repo, "--name-only").splitlines()
    lineas = ejecutar("gh", "api", f"repos/{repo}/pulls/{n}/files?per_page=100", "--paginate", "--jq",
                      ".[] | [.filename, .previous_filename] | tojson").splitlines()
    cambios = [json.loads(linea) for linea in lineas if linea]
    if len(cambios) != pr["changedFiles"]:  # la API lista 3000 como mucho
        raise Error(f"la PR cambia {pr['changedFiles']} archivos y GitHub solo lista {len(cambios)}")
    return sorted({*filter(None, nombres), *(a for cambio in cambios for a in cambio if a)})


def comprobar_rutas(archivos, protegidas, item, eventos):
    texto = "\n".join(t for e in eventos for t in textos(e.get("data")))
    faltan = sin_nombrar(archivos, protegidas, texto)
    if faltan:
        raise Error(f"la PR toca rutas protegidas que el item {item} no nombra antes del sí de Mario: "
                    f"{', '.join(faltan)}. Hay que nombrarlas en el item (cada archivo o su carpeta) y que Mario apruebe después")


def comprobar_ci(repo, n):
    # `gh pr checks` sale con error si alguno falla o sigue en curso: se juzga por lo que lista.
    salida = ejecutar("gh", "pr", "checks", n, "-R", repo, "--json", "name,bucket", falla=False)
    checks = json.loads(salida) if salida.strip() else []
    malos = [f"{c['name']} ({c['bucket']})" for c in checks if c["bucket"] not in ("pass", "skipping")]
    if malos:
        raise Error(f"el CI no está en verde: {', '.join(malos)}")
    # El status del veredicto sale en la misma lista y no es CI: solo con él, la PR no ha pasado ninguna prueba.
    if not any(c["bucket"] == "pass" and c["name"] != STATUS_VERIFICADOR for c in checks):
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


def leer_pr(dueno, repo, n):
    """(PR abierta, archivos que cambia, rutas protegidas del repo, pregunta que vale ahora), si no hay freno."""
    nombre = f"{dueno}/{repo}"
    comprobar_freno(nombre)
    pr = ver_pr(nombre, n)
    if pr["state"] != "OPEN" or pr["isDraft"]:
        raise Error(f"la PR no está lista: {'es un borrador' if pr['isDraft'] else pr['state']}")
    archivos, protegidas = archivos_de(nombre, n, pr), rutas_protegidas(nombre, pr["baseRefName"])
    return pr, archivos, protegidas, componer_pregunta(dueno, repo, n, tocadas(archivos, protegidas))


def preguntar(item, dueno, repo, n):
    pregunta = leer_pr(dueno, repo, n)[-1]
    orca("set", item, "--status", "needs-you", "--comment", f"https://github.com/{dueno}/{repo}/pull/{n}",
         "--ask", pregunta, "--option", "Sí")
    return pregunta


def fusionar(item, dueno, repo, n):
    nombre = f"{dueno}/{repo}"
    pr, archivos, protegidas, pregunta = leer_pr(dueno, repo, n)
    eventos = orca("show", item)["events"]
    evento = evento_del_si(eventos, (dueno.lower(), repo.lower(), int(n)), pregunta)
    if not evento:
        raise Error(f"en el item {item} no hay un sí vigente de Mario para {nombre}#{n}. La pregunta que vale ahora es "
                    f"«{pregunta}»; si las rutas cambiaron después de preguntar, hay que volver a hacerla: "
                    f"con-el-si.py preguntar --item {item} --pr {nombre}#{n}")
    head = pr["headRefOid"]
    hasta_el_si = eventos[:[e["id"] for e in eventos].index(evento) + 1]
    comprobar_rutas(archivos, protegidas, item, hasta_el_si)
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
    a.add_argument("orden", nargs="?", choices=["preguntar"], help="pide el sí en el item en vez de fusionar")
    a.add_argument("--item", required=True, metavar="<n>")
    a.add_argument("--pr", required=True, metavar="<dueño/repo#n>")
    op = a.parse_args(argv)
    m = RE_PR.fullmatch(op.pr)
    if not re.fullmatch(r"[1-9][0-9]*", op.item) or not m or m.group(2) in (".", ".."):
        a.error("--item es un número y --pr tiene la forma dueño/repo#n")
    dueno, repo, n = m.group(1) or DUENO, m.group(2), m.group(3)
    raras = (ValueError, KeyError, TypeError, AttributeError)
    try:
        if op.orden == "preguntar":
            print(f"Preguntado en el item {op.item}: {preguntar(op.item, dueno, repo, n)}")
            return 0
        evento = fusionar(op.item, dueno, repo, n)
    except (Error, *raras) as e:
        motivo = e if isinstance(e, Error) else f"respuesta inesperada ({e!r})"
        print(f"No se {'pregunta' if op.orden else 'fusiona'}: {motivo}", file=sys.stderr)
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
