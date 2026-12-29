#!/usr/bin/env python3
"""Hook PreToolUse de Antigravity: deniega leer lo que lista `denegar.json`, que está a su lado.

Recibe por stdin el JSON de la llamada y responde `{"decision": "deny", …}` o `{}`. Antigravity deja pasar si un hook
falla, así que ante cualquier error se deniega. En `run_command` mira las palabras de la orden: es una barrera contra
el descuido, no un aislamiento (una ruta construida con variables se le escapa).
"""
import json
import re
import sys
from fnmatch import fnmatchcase
from pathlib import Path

SEPARADORES = re.compile(r"[\s'\"`;|&<>(){},=:@]+")
# Texto que no es una ruta: escribir un documento que nombra `.env` no lo lee.
TEXTO = {"Content", "Target", "Replacement", "ArtifactMetadata", "Prompt", "Input", "toolSummary", "query"}


def denegada(ruta, reglas):
    partes = [p for p in ruta.replace("\\", "/").split("/")]
    if any(p in reglas["carpetas"] for p in partes[:-1]):
        return True
    nombre = partes[-1]
    if nombre in reglas["excepto"]:
        return False
    if nombre in reglas["archivos"] or any(nombre.startswith(b + ".") for b in reglas["archivos_con_sufijo"]):
        return True
    # `cat .e*`: el comodín lo resuelve el shell después de este hook.
    return any(c in nombre for c in "*?[") and any(
        nombre.startswith(a[0]) and fnmatchcase(a, nombre) for a in reglas["archivos"])


def rutas(valor, clave=""):
    if isinstance(valor, dict):
        for k, v in valor.items():
            yield from rutas(v, k)
    elif isinstance(valor, list):
        for v in valor:
            yield from rutas(v, clave)
    elif isinstance(valor, str) and clave not in TEXTO:
        yield from SEPARADORES.split(valor) if clave == "CommandLine" else [valor]


def decidir(evento, reglas):
    for ruta in rutas(evento["toolCall"].get("args") or {}):
        if denegada(ruta, reglas):
            return {"decision": "deny", "reason": f"Lectura denegada por ~/.agents/permisos/denegar.json: {ruta}"}
    return {}


def main():
    try:
        reglas = json.loads(Path(__file__).with_name("denegar.json").read_text(encoding="utf-8"))
        salida = decidir(json.load(sys.stdin), reglas)
    except Exception as e:  # cualquier fallo deniega
        salida = {"decision": "deny", "reason": f"El hook de permisos falló ({type(e).__name__}); se deniega."}
    print(json.dumps(salida, ensure_ascii=False))


if __name__ == "__main__":
    main()
