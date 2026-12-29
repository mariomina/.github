#!/usr/bin/env python3
"""Lleva las órdenes denegadas de ~/.agents/permisos/denegar.json a Claude Code, Codex, OpenCode y Antigravity.

    python3 -I ~/.agents/permisos/instalar.py              escribe lo que falte
    python3 -I ~/.agents/permisos/instalar.py --comprobar  no escribe; sale con 1 si falta algo

Escribe solo lo suyo y conserva lo demás. Ejecutarlo dos veces deja lo mismo. Los archivos se calculan todos antes de
escribir el primero: si uno no se puede leer, no se toca ninguno. Un agente sin carpeta de configuración se omite.
"""
import json
import os
import shlex
import sys
import tempfile
from pathlib import Path

ORIGEN = Path(__file__).resolve().parents[1]


class Error(Exception):
    pass


class Plan:
    """Cambios pendientes: nada se escribe hasta `aplicar`."""

    def __init__(self):
        self.textos = {}

    def texto(self, ruta, nuevo):
        if not ruta.exists() or ruta.read_text(encoding="utf-8") != nuevo:
            self.textos[ruta] = nuevo
        else:
            self.textos.pop(ruta, None)  # dos cambios seguidos pueden dejarlo como estaba

    def pendientes(self):
        return [*self.textos]

    def aplicar(self):
        for ruta, nuevo in self.textos.items():
            escribir(ruta, nuevo)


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
    for agente in (ordenes_claude, ordenes_codex, ordenes_opencode, ordenes_antigravity):
        agente(plan, casa, d)
    return plan


def main(argv):
    if argv not in ([], ["--comprobar"]):
        print(__doc__, file=sys.stderr)
        return 2
    casa = Path.home()
    try:
        if ORIGEN != (casa / ".agents").resolve():
            raise Error(f"se ejecuta desde ~/.agents, no desde {ORIGEN}: copia ahí `permisos/`")
        plan = planear(casa)
        if not argv:
            plan.aplicar()
    except (Error, OSError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    for r in plan.pendientes():
        print(f"{'Falta' if argv else 'Escrito'}: {r}")
    if not plan.pendientes():
        print("Todo al día.")
    return 1 if argv and plan.pendientes() else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
