#!/usr/bin/env python3
"""Lleva las reglas, los permisos y las órdenes denegadas de ~/.agents a Claude Code, Codex, OpenCode y Antigravity.

    python3 -I ~/.agents/permisos/instalar.py              escribe lo que falte
    python3 -I ~/.agents/permisos/instalar.py --comprobar  no escribe; sale con 1 si falta algo

Escribe solo lo suyo y conserva lo demás. Ejecutarlo dos veces deja lo mismo. Los archivos se calculan todos antes de
escribir el primero: si uno no se puede leer, no se toca ninguno. Un agente sin carpeta de configuración se omite.
Mientras Claude Code tenga rules/mario-nucleo.md, o el AGENTS.md de OpenCode sea un enlace a mario-nucleo, ese agente no
recibe comunes.md: lo dice, y --comprobar sale con 1.
Antigravity descarta la regla que no empieza por la cabecera `trigger: always_on`: también es un pendiente.
"""
import json
import os
import re
import shlex
import sys
import tempfile
import tomllib
from pathlib import Path

ORIGEN = Path(__file__).resolve().parents[1]
INICIO, FIN = "agents:inicio (lo escribe ~/.agents/permisos/instalar.py)", "agents:fin"
PERFIL = "comun"
CABECERA = "---\ntrigger: always_on\n---\n"  # sin ella, Antigravity descarta la regla


class Error(Exception):
    pass


class Plan:
    """Cambios pendientes: nada se escribe hasta `aplicar`."""

    def __init__(self):
        self.textos, self.enlaces, self.avisos, self.frenados = {}, {}, [], []

    def texto(self, ruta, nuevo):
        if not ruta.exists() or ruta.read_text(encoding="utf-8") != nuevo:
            self.textos[ruta] = nuevo
        else:
            self.textos.pop(ruta, None)  # dos cambios seguidos pueden dejarlo como estaba

    def enlace(self, ruta, destino):
        if not (ruta.is_symlink() and ruta.resolve() == destino.resolve()):
            if ruta.is_dir() and not ruta.is_symlink():
                raise Error(f"{ruta} es una carpeta")
            self.enlaces[ruta] = destino

    def frenar(self, donde, nucleo):
        self.frenados.append(f"{donde}: no se instala comunes.md mientras exista {nucleo}, porque sus reglas se "
                             "contradicen. Al quitarlo, volver a ejecutar.")

    def descartar(self, regla):
        self.frenados.append(f"{regla}: Antigravity la descarta porque no empieza por la cabecera `trigger: always_on`.")

    def pendientes(self):
        return [*self.textos, *self.enlaces]

    def aplicar(self):
        for ruta, nuevo in self.textos.items():
            escribir(ruta, nuevo)
        for ruta, destino in self.enlaces.items():
            ruta.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(ruta):
                respaldo = ruta.with_name(ruta.name + ".anterior")
                if os.path.lexists(respaldo):
                    raise Error(f"ya existe {respaldo}: revísalo antes de seguir")
                ruta.rename(respaldo)
            ruta.symlink_to(destino)


def escribir(ruta, texto):
    ruta = ruta.resolve()  # si es un enlace, se conserva el enlace
    ruta.parent.mkdir(parents=True, exist_ok=True)
    modo = ruta.stat().st_mode & 0o777 if ruta.exists() else 0o600
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texto)
        os.chmod(tmp, modo)
        os.replace(tmp, ruta)
    except BaseException:
        os.unlink(tmp)
        raise


def leer_json(plan, ruta):
    if ruta not in plan.textos and not ruta.exists():
        return {}
    try:
        # Lo ya planeado va primero: dos partes del plan pueden cambiar el mismo archivo.
        datos = json.loads(plan.textos.get(ruta) or ruta.read_text(encoding="utf-8"))
    except ValueError as e:
        raise Error(f"{ruta} no es JSON válido: {e}") from e
    if not isinstance(datos, dict):
        raise Error(f"{ruta} no es un objeto JSON")
    return datos


def cambiar_json(plan, ruta, cambio):
    datos = leer_json(plan, ruta)
    antes = json.dumps(datos)
    cambio(datos)
    if json.dumps(datos) != antes:
        plan.texto(ruta, json.dumps(datos, indent=2, ensure_ascii=False) + "\n")


def bloque(texto, marca):
    return f"{marca[0]}{INICIO}{marca[1]}\n{texto.strip()}\n{marca[0]}{FIN}{marca[1]}\n"


def sin_bloques(texto, marca):
    a, b = re.escape(marca[0] + INICIO + marca[1]), re.escape(marca[0] + FIN + marca[1])
    return re.sub(rf"\n?{a}\n.*?{b}\n", "", texto, flags=re.S)


def reglas():
    return sorted((ORIGEN / "reglas").glob("*.md"))


# --- Claude Code ---------------------------------------------------------------------------------------------------

def patrones_claude(d):
    return ([f"Read(//**/{a})" for a in d["archivos"]] + [f"Read(//**/{c}/**)" for c in d["carpetas"]]
            + [f"Read(**/{b}.*)" for b in d["archivos_con_sufijo"]] + [f"Read(!**/{e})" for e in d["excepto"]])


def claude(plan, casa, d):
    bases = [casa / ".claude", *sorted((casa / ".config/orca/claude-profiles").glob("*/home"))]
    bases = [b for b in bases if b.is_dir()]
    for carpeta in dict.fromkeys((b / "rules").resolve() for b in bases):
        for r in reglas():
            nucleo = carpeta / "mario-nucleo.md"
            if r.name == "comunes.md" and os.path.lexists(nucleo):
                plan.frenar(carpeta, nucleo)
            else:
                plan.enlace(carpeta / r.name, r)

    def cambio(datos):
        deny = datos.setdefault("permissions", {}).setdefault("deny", [])
        deny += [p for p in patrones_claude(d) if p not in deny]
    for ruta in dict.fromkeys((b / "settings.json").resolve() for b in bases):
        cambiar_json(plan, ruta, cambio)


# --- Codex ---------------------------------------------------------------------------------------------------------

def patrones_codex(d):
    """Codex no admite excepciones con comodín: se deniega todo `<base>.<sufijo>` que no sea el exceptuado."""
    pats = [f"**/{a}" for a in d["archivos"]] + [f"**/{c}/**" for c in d["carpetas"]]
    for base in d["archivos_con_sufijo"]:
        libres = [e[len(base) + 1:] for e in d["excepto"] if e.startswith(base + ".")]
        if len(libres) > 1:
            raise Error("Codex: solo se admite una excepción por base")
        if not libres:
            pats.append(f"**/{base}.*")
            continue
        s = libres[0]
        pats += [f"**/{base}.{s[:i]}[!{s[i]}]*" for i in range(len(s))]
        pats += [f"**/{base}.{s[:i]}" for i in range(len(s))] + [f"**/{base}.{s}?*"]
    return pats


def perfil_codex(d):
    pats = patrones_codex(d)
    lineas = [f"[permissions.{PERFIL}]", 'description = "Solo lectura, sin .env ni secrets/"', 'extends = ":read-only"', "",
              f"[permissions.{PERFIL}.filesystem]", "glob_scan_max_depth = 8", *(f'"~/{p}" = "deny"' for p in pats), "",
              f'[permissions.{PERFIL}.filesystem.":workspace_roots"]', *(f'"{p}" = "deny"' for p in pats)]
    return "\n".join(lineas)


def codex(plan, casa, d):
    base = casa / ".codex"
    if not base.is_dir():
        return
    marca = ("# ", "")
    ruta = base / "config.toml"
    actual = ruta.read_text(encoding="utf-8") if ruta.exists() else ""
    propio = sin_bloques(actual, marca)
    try:
        ajeno = tomllib.loads(propio)
    except tomllib.TOMLDecodeError as e:
        raise Error(f"{ruta} no es TOML válido: {e}") from e
    # Codex ignora los perfiles si hay ajustes de sandbox antiguos.
    choca = [k for k in ("sandbox_mode", "sandbox_workspace_write", "default_permissions") if k in ajeno]
    if choca or PERFIL in ajeno.get("permissions", {}):
        raise Error(f"{ruta} ya define {', '.join(choca) or 'permissions.' + PERFIL}: el perfil no se aplicaría")
    # La clave suelta va antes de la primera tabla; las tablas, al final.
    nuevo = bloque(f'default_permissions = "{PERFIL}"', marca) + propio
    nuevo = nuevo.rstrip("\n") + "\n\n" + bloque(perfil_codex(d), marca)
    esperado = tomllib.loads(nuevo)
    if {k: v for k, v in esperado.items() if k not in ("default_permissions", "permissions")} != {
            k: v for k, v in ajeno.items() if k != "permissions"}:
        raise Error(f"{ruta}: el bloque cambiaría ajustes ajenos")
    # Se comparan los datos: Codex reescribe el archivo y puede mover los comentarios.
    if not actual or tomllib.loads(actual) != esperado:
        plan.texto(ruta, nuevo)

    agentes = base / "AGENTS.md"
    if agentes.is_symlink():
        plan.avisos.append(f"{agentes} es un enlace a {os.readlink(agentes)}: no se toca, y Codex lee esas reglas "
                           "y no las de ~/.agents. Al quitar el enlace, volver a ejecutar.")
        return
    marca = ("<!-- ", " -->")
    texto = sin_bloques(agentes.read_text(encoding="utf-8"), marca) if agentes.exists() else ""
    junto = "\n\n".join(r.read_text(encoding="utf-8").removeprefix(CABECERA).strip() for r in reglas())
    plan.texto(agentes, (texto.rstrip("\n") + "\n\n" if texto.strip() else "") + bloque(junto, marca))


# --- OpenCode ------------------------------------------------------------------------------------------------------

def reglas_opencode(d):
    """Gana la última regla. `*` incluye `/`. Las de `shell` paran el `cat .env` directo, no toda forma de leerlo."""
    def regla(accion, recurso, efecto="deny"):
        return {"action": accion, "resource": recurso, "effect": efecto}

    nombres = d["archivos"] + [b + ".*" for b in d["archivos_con_sufijo"]]
    salida = [regla("read", p + n) for n in nombres for p in ("", "*/")]
    salida += [regla("read", p + e, "allow") for e in d["excepto"] for p in ("", "*/")]
    salida += [regla("read", p + c + "/*") for c in d["carpetas"] for p in ("", "*/")]
    # En shell no hay excepción: un `allow` dejaría pasar `cat .env .env.example`.
    for n in nombres:
        salida += [regla("shell", f"*{p}{n}{fin}") for p in (" ", "/", '"', "'", "<") for fin in ("", " *", '"*', "'*")]
    return salida + [regla("shell", f"*{p}{c}/*") for c in d["carpetas"] for p in (" ", "/", '"', "'", "<")]


def opencode(plan, casa, d):
    base = casa / ".config/opencode"
    if not base.is_dir():
        return
    if (base / "opencode.jsonc").exists():
        raise Error(f"{base / 'opencode.jsonc'}: solo se sabe escribir opencode.json")
    agentes = base / "AGENTS.md"
    frenado = agentes.is_symlink() and "mario-nucleo" in f"{os.readlink(agentes)} {os.path.realpath(agentes)}"
    if frenado:
        plan.frenar(base / "opencode.json", f"el enlace {agentes} a mario-nucleo")
    propias_md = [f"~/.agents/reglas/{r.name}" for r in reglas() if not (frenado and r.name == "comunes.md")]

    def cambio(datos):
        propias = reglas_opencode(d)
        permisos = datos.setdefault("permissions", [])
        if not isinstance(permisos, list):
            raise Error("opencode.json: `permissions` no es una lista (formato V2)")
        datos["permissions"] = [r for r in permisos if r not in propias] + propias
        instrucciones = datos.setdefault("instructions", [])
        instrucciones += [r for r in propias_md if r not in instrucciones]
    cambiar_json(plan, base / "opencode.json", cambio)


# --- Antigravity ---------------------------------------------------------------------------------------------------

def orden_hook():
    """Antigravity deja pasar si el hook falla: sin Python o sin el script, la envoltura deniega."""
    negar = json.dumps({"decision": "deny", "reason": "El hook de permisos no arrancó; se deniega."})
    guion = shlex.quote(str(ORIGEN / "permisos/hook-antigravity.py"))
    return f"python3 -I {guion} 2>/dev/null || printf '%s\\n' {shlex.quote(negar)}"


def antigravity(plan, casa, d):
    base = casa / ".gemini/config"
    if not base.is_dir():
        return

    def hooks(datos):
        datos["agents-denegar"] = {"PreToolUse": [
            {"matcher": "*", "hooks": [{"type": "command", "command": orden_hook(), "timeout": 10}]}]}

    def rules(datos):
        entradas = datos.setdefault("entries", [])
        if {"path": "~/.agents/reglas"} not in entradas:
            entradas.append({"path": "~/.agents/reglas"})
    cambiar_json(plan, base / "hooks.json", hooks)
    cambiar_json(plan, base / "rules.json", rules)
    for r in reglas():
        if not r.read_text(encoding="utf-8").startswith(CABECERA):
            plan.descartar(r)


# --- Órdenes denegadas ---------------------------------------------------------------------------------------------
# En `ordenes`, un `*` entre palabras vale por cero o más palabras, y después puede venir cualquier cosa.

def patrones_orden(orden):
    """La orden en patrones de texto, donde `*` vale por cualquier texto, también vacío (Claude Code y OpenCode)."""
    if " * " not in orden:
        return [f"{orden} *"]
    # Un ` *` final casa sin argumentos solo si es el único comodín: con otro en medio hace falta la forma sin cola.
    return [f"{orden.replace(' * ', ' ')} *", orden, f"{orden} *"]


def orden_hook_ordenes(agente, negar):
    """Claude Code y Antigravity dejan pasar si el hook falla: sin Python o sin el script, la envoltura deniega."""
    guion = shlex.quote(str(ORIGEN / "permisos/hook-ordenes.py"))
    return f"python3 -I {guion} {agente} 2>/dev/null || printf '%s\\n' {shlex.quote(json.dumps(negar))}"


def ordenes_claude(plan, casa, d):
    bases = [casa / ".claude", *(casa / ".config/orca/claude-profiles").glob("*/home")]
    guion = ORIGEN / "permisos/con-el-si.py"
    deny = [f"Bash({p})" for o in d["ordenes"] for p in patrones_orden(o)]
    deny += [f"Edit({c}/**)" for c in d["carpetas_sin_editar"]]
    allow = [f"Bash(python3 -I {r} *)" for r in ("~/.agents/permisos/con-el-si.py", guion)]
    frase = (ORIGEN / "permisos/frase-automode.txt").read_text(encoding="utf-8").strip()
    motivo = "El hook de permisos no arrancó; se deniega."
    grupo = {"matcher": "Edit|Write", "hooks": [{"type": "command", "timeout": 10, "command": orden_hook_ordenes(
        "claude", {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                          "permissionDecisionReason": motivo}})}]}

    def cambio(datos):
        permisos = datos.setdefault("permissions", {})
        for clave, propias in (("deny", deny), ("allow", allow)):
            lista = permisos.setdefault(clave, [])
            lista += [p for p in propias if p not in lista]
        grupos = datos.setdefault("hooks", {}).setdefault("PreToolUse", [])
        if grupo not in grupos:
            grupos[:] = [g for g in grupos if "hook-ordenes.py" not in json.dumps(g)] + [grupo]
        # Sin "$defaults", la lista propia sustituiría las excepciones de fábrica del modo automático.
        frases = datos.setdefault("autoMode", {}).setdefault("allow", ["$defaults"])
        if frase not in frases:
            frases[:] = [f for f in frases if "permisos/con-el-si.py" not in f] + [frase]
    for ruta in sorted({(b / "settings.json").resolve() for b in bases if b.is_dir()}):
        cambiar_json(plan, ruta, cambio)


def ordenes_codex(plan, casa, d):
    """Codex compara el principio de la orden, sin comodines: `git push origin x --force` se le escapa.

    En `gh api` el método va en cualquier sitio, así que se deniega entero, también para leer."""
    base = casa / ".codex"
    if not base.is_dir():
        return
    lineas = ["# Lo escribe ~/.agents/permisos/instalar.py a partir de denegar.json."]
    patrones = [["gh", "api"] if o.startswith("gh api ") else [p for p in o.split() if p != "*"] for o in d["ordenes"]]
    for palabras in dict.fromkeys(map(json.dumps, patrones)):
        lineas.append(f'prefix_rule(pattern = {palabras}, decision = "forbidden", '
                      'justification = "Pide el sí directo de Mario; una PR se fusiona con con-el-si.py")')
    plan.texto(base / "rules/agents-ordenes.rules", "\n".join(lineas) + "\n")


def ordenes_opencode(plan, casa, d):
    """Gana la última regla. OpenCode no mira claves dentro de un JSON: el settings.json de Claude se deniega entero."""
    base = casa / ".config/opencode"
    if not base.is_dir():
        return
    if (base / "opencode.jsonc").exists():
        raise Error(f"{base / 'opencode.jsonc'}: solo se sabe escribir opencode.json")
    edit = [f"{c}/*" for c in d["carpetas_sin_editar"]]
    for n in d["claves_sin_editar"]:
        edit += [f".claude/{n}", f"*/.claude/{n}", f"*/claude-profiles/*/home/{n}"]
    propias = [{"action": "shell", "resource": p, "effect": "deny"} for o in d["ordenes"] for p in patrones_orden(o)]
    propias += [{"action": "edit", "resource": r, "effect": "deny"} for r in edit]

    def cambio(datos):
        permisos = datos.setdefault("permissions", [])
        if not isinstance(permisos, list):
            raise Error("opencode.json: `permissions` no es una lista (formato V2)")
        datos["permissions"] = [r for r in permisos if r not in propias] + propias
    cambiar_json(plan, base / "opencode.json", cambio)


def ordenes_antigravity(plan, casa, d):
    base = casa / ".gemini/config"
    if not base.is_dir():
        return
    negar = {"decision": "deny", "reason": "El hook de permisos no arrancó; se deniega."}

    def cambio(datos):
        datos["agents-ordenes"] = {"PreToolUse": [{"matcher": "*", "hooks": [
            {"type": "command", "command": orden_hook_ordenes("antigravity", negar), "timeout": 10}]}]}
    cambiar_json(plan, base / "hooks.json", cambio)


def planear(casa):
    d = json.loads((ORIGEN / "permisos/denegar.json").read_text(encoding="utf-8"))
    plan = Plan()
    for agente in (claude, codex, opencode, antigravity,
                   ordenes_claude, ordenes_codex, ordenes_opencode, ordenes_antigravity):
        agente(plan, casa, d)
    return plan


def main(argv):
    if argv not in ([], ["--comprobar"]):
        print(__doc__, file=sys.stderr)
        return 2
    casa = Path.home()
    try:
        if ORIGEN != (casa / ".agents").resolve():
            raise Error(f"se ejecuta desde ~/.agents, no desde {ORIGEN}: copia ahí `reglas/`, `permisos/` y `automejora/`")
        if not (ORIGEN / "automejora" / "registrar.py").is_file():
            raise Error(f"falta {ORIGEN}/automejora/registrar.py, que la regla de correcciones llama: copia ahí `automejora/`")
        plan = planear(casa)
        if not argv:
            plan.aplicar()
    except (Error, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for a in plan.avisos:
        print(f"Aviso: {a}")
    for f in plan.frenados:
        print(f"Pendiente: {f}")
    for r in plan.pendientes():
        print(f"{'Falta' if argv else 'Escrito'}: {r}")
    if not plan.pendientes() and not plan.frenados:
        print("Todo al día.")
    return 1 if argv and (plan.pendientes() or plan.frenados) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
