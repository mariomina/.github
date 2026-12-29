#!/usr/bin/env python3
"""Hook PreToolUse que deniega lo que lista `denegar.json`, que está a su lado.

    hook-ordenes.py claude        ediciones de claves protegidas (las órdenes las paran sus reglas `permissions.deny`)
    hook-ordenes.py antigravity   órdenes, carpetas y claves protegidas

Recibe por stdin el JSON de la llamada. Claude Code y Antigravity dejan pasar si un hook falla, así que ante cualquier
error se deniega. Compara el texto de la orden: es una barrera contra el descuido, no un aislamiento.
"""
import json
import re
import shlex
import sys
from pathlib import Path

SEPARADOR = re.compile(r"[();<>|&`]+")


def ordenes(linea):
    """Palabras de cada orden de una línea de shell, sin comillas."""
    linea = linea.replace("\\\n", " ").replace("\n", " ; ")
    try:
        lexico = shlex.shlex(linea, posix=True, punctuation_chars="();<>|&`")
        lexico.whitespace_split, lexico.commenters = True, ""
        palabras = list(lexico)
    except ValueError:  # comillas sin cerrar, p. ej. un apóstrofo en un heredoc
        palabras = SEPARADOR.sub(" ; ", linea).split()
    actual = []
    for p in palabras:
        if SEPARADOR.fullmatch(p):
            yield actual
            actual = []
        else:
            actual.append(p)
    yield actual


def empieza(patron, palabras):
    """`*` vale por cero o más palabras; después del patrón puede venir cualquier cosa."""
    if not patron:
        return True
    if patron[0] == "*":
        return any(empieza(patron[1:], palabras[i:]) for i in range(len(palabras) + 1))
    return bool(palabras) and palabras[0] == patron[0] and empieza(patron[1:], palabras[1:])


def orden_denegada(linea, reglas):
    for palabras in ordenes(linea):
        # Desde cualquier palabra: cubre `GH_TOKEN=x gh …`, `timeout 5 gh …` y `/usr/bin/gh …`.
        for i, p in enumerate(palabras):
            resto = [p.rsplit("/", 1)[-1], *palabras[i + 1:]]
            for regla in reglas["ordenes"]:
                if empieza(regla.split(), resto):
                    return regla
    return None


def valores(texto, claves):
    """Valor de cada clave protegida, o None si el texto no es un objeto JSON."""
    try:
        datos = json.loads(texto or "{}")
    except ValueError:
        return None
    return {c: datos.get(c) for c in claves} if isinstance(datos, dict) else None


def edicion_denegada(ruta, cambiar, reglas, carpetas=True):
    """`cambiar` da el texto nuevo a partir del actual."""
    ruta = Path(ruta).expanduser().resolve()
    if carpetas:
        for c in reglas["carpetas_sin_editar"]:
            if ruta.is_relative_to(Path(c).expanduser().resolve()):
                return c
    claves = reglas["claves_sin_editar"].get(ruta.name)
    if not claves:
        return None
    antes = ruta.read_text(encoding="utf-8") if ruta.exists() else ""
    despues = cambiar(antes)
    a, b = valores(antes, claves), valores(despues, claves)
    if a is None or b is None:  # sin JSON que comparar (p. ej. con comentarios), basta con que nombre una clave
        tocada = antes != despues and any(f'"{c}"' in antes + despues for c in claves)
    else:
        tocada = a != b
    return f"{ruta.name}: {', '.join(claves)}" if tocada else None


def sustituir(texto, viejo, nuevo, todas=False):
    return texto.replace(viejo, nuevo) if todas else texto.replace(viejo, nuevo, 1)


def claude(evento, reglas):
    a = evento["tool_input"]
    if evento["tool_name"] == "Write":
        cambiar = lambda _: a["content"]
    else:
        cambiar = lambda t: sustituir(t, a["old_string"], a["new_string"], a.get("replace_all"))
    # La carpeta la para su regla `Edit(…)`.
    return edicion_denegada(Path(evento.get("cwd") or ".") / a["file_path"], cambiar, reglas, carpetas=False)


def antigravity(evento, reglas):
    nombre, a = evento["toolCall"]["name"], evento["toolCall"].get("args") or {}
    if nombre == "run_command":
        return orden_denegada(a["CommandLine"], reglas)
    if nombre == "write_file":
        return edicion_denegada(a["Path"], lambda t: t + a["Content"] if a.get("Append") else a["Content"], reglas)
    if nombre == "edit_file":
        return edicion_denegada(a["Path"], lambda t: sustituir(t, a["Target"], a["Replacement"], True), reglas)
    return None


def respuesta(agente, motivo):
    if not motivo:
        return {}
    if agente == "claude":
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": motivo}}
    return {"decision": "deny", "reason": motivo}


def main(argv):
    agente = argv[0]
    try:
        reglas = json.loads(Path(__file__).with_name("denegar.json").read_text(encoding="utf-8"))
        regla = {"claude": claude, "antigravity": antigravity}[agente](json.load(sys.stdin), reglas)
        motivo = regla and (f"Denegado por ~/.agents/permisos/denegar.json: «{regla}». Pide el sí directo de Mario; una "
                            "PR se fusiona con ~/.agents/permisos/con-el-si.py.")
    except Exception as e:  # cualquier fallo deniega
        motivo = f"El hook de permisos falló ({type(e).__name__}); se deniega."
    print(json.dumps(respuesta(agente, motivo), ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
