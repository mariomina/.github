#!/usr/bin/env python3
"""Publica un veredicto en una PR como la GitHub App `verificador-m`: el comentario y el status de su commit.

El veredicto lleva una identidad distinta de la del autor de la PR (Mario, 2026-12-28). Por cada veredicto pide a
GitHub dos tokens nuevos, limitados al repo de esa PR: uno con `pull_requests: write` para el comentario y otro con
`statuses: write` para el status. Antes de usarlos comprueba en la respuesta que GitHub los limitó a eso. Los tokens no
se imprimen, no se guardan y no pasan a otro programa.

El status se llama `verificador-m` y va en el commit de «Head verificado»: `success` con PASS o PASS+NOTES, `failure`
con FAIL. Salen de las dos primeras líneas del archivo, que deben tener esta forma exacta:
      ## Veredicto: PASS|PASS+NOTES|FAIL
      Head verificado: <SHA de 40>
Se publica después del comentario. Si no se puede (la App no tiene el permiso, el SHA no existe, el texto no tiene esa
forma), el comentario queda publicado, avisa por stderr y sale con 0.

La clave de la App sale del llavero (`service=mario-home-github-app`, `account=verificador`) por `secret-tool`. Sin
clave, sin repo o con cualquier otro fallo antes del comentario, sale con error y no publica: no lee `GH_TOKEN` ni usa
la sesión de `gh`.

Uso:  python3 -I comentar.py <dueño>/<repo>#<n> --archivo veredicto.md     imprime la URL del comentario
Instalar o actualizar (desde la raíz del repo, en `main`):
      install -D -m 755 verificador-m/comentar.py ~/.agents/verificador-m/comentar.py
Rotar la clave (lo hace Mario; GitHub la da como PEM y se guarda como JSON con el id de la App):
      python3 -c 'import json, sys; print(json.dumps({"id": "5854452", "pem": sys.stdin.read()}))' < clave.pem |
        secret-tool store --label "GitHub App verificador-m" service mario-home-github-app account verificador
El `id` guardado dice de qué App es la clave: si es otro, falla sin llamar a GitHub. Un PEM no lleva ese dato, así que
suelto no vale; y si se guarda el PEM de otra App con este `id`, quien lo rechaza es GitHub (401).

Esto da identidad, no aislamiento: otro programa del mismo usuario también puede leer el llavero.
Solo biblioteca estándar; firma el JWT con `openssl`.
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

APP_ID = "5854452"  # verificador-m
CUENTA_LLAVERO = ("service", "mario-home-github-app", "account", "verificador")
# Un token por permiso: GitHub rechaza entera la petición de un token con un permiso que la App no tiene, y así la falta
# de `statuses` no impide el comentario.
PERMISOS_COMENTARIO = {"pull_requests": "write"}
PERMISOS_STATUS = {"statuses": "write"}
CONTEXTO = "verificador-m"
ESTADOS = {"PASS": "success", "PASS+NOTES": "success", "FAIL": "failure"}
API = "https://api.github.com"
RE_PR = re.compile(r"([A-Za-z0-9-]+)/([A-Za-z0-9._-]+)#([1-9][0-9]*)")
RE_VEREDICTO = re.compile(r"## Veredicto: (PASS|PASS\+NOTES|FAIL)[ \t]*\r?\n"
                          r"Head verificado: ([0-9a-f]{40})[ \t]*(?:\r?\n|\Z)")


class ErrorVerificador(Exception):
    """Error con mensaje para quien ejecuta. Nunca lleva la clave ni un token."""


def leer_pr(texto):
    """(dueño/repo, número) de `dueño/repo#n`."""
    m = RE_PR.fullmatch(texto)
    if not m or m.group(2) in (".", ".."):
        raise ErrorVerificador(f"«{texto}» no es una PR con su repo: se espera <dueño>/<repo>#<n>")
    return f"{m.group(1)}/{m.group(2)}", int(m.group(3))


def leer_veredicto(texto):
    """(veredicto, SHA verificado) de las dos primeras líneas del comentario."""
    m = RE_VEREDICTO.match(texto)
    if not m:
        raise ErrorVerificador("las dos primeras líneas no son «## Veredicto: PASS|PASS+NOTES|FAIL» y "
                               "«Head verificado: <SHA de 40>»")
    return m.groups()


def clave():
    """El PEM de la App: el valor del llavero es un JSON con `id` y `pem`."""
    try:
        r = subprocess.run(["secret-tool", "lookup", *CUENTA_LLAVERO], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        raise ErrorVerificador("falta secret-tool (paquete libsecret-tools): no se puede leer la clave") from None
    if r.returncode != 0 or not r.stdout.strip():
        causa = r.stderr.strip()
        raise ErrorVerificador("sin la clave de la App verificador-m en el llavero "
                               f"({' '.join(CUENTA_LLAVERO)}){': ' + causa if causa else ''}")
    try:
        datos = json.loads(r.stdout)
        app_id, pem = str(datos["id"]), datos["pem"]
    except (ValueError, KeyError, TypeError):
        app_id = pem = None
    if not isinstance(pem, str) or "PRIVATE KEY" not in pem:
        raise ErrorVerificador("el valor del llavero no es un JSON con id y pem (una clave privada)")
    if app_id != APP_ID:
        raise ErrorVerificador(f"la clave del llavero es de otra App (se espera el id {APP_ID})")
    return pem


def _b64(datos):
    return base64.urlsafe_b64encode(datos).rstrip(b"=")


def jwt(pem, ahora=None):
    """JWT RS256 de la App (GitHub acepta 10 min como máximo; 60 s de margen por desfase de reloj)."""
    ahora = int(time.time() if ahora is None else ahora)
    mensaje = b".".join(_b64(json.dumps(parte).encode()) for parte in (
        {"alg": "RS256", "typ": "JWT"}, {"iat": ahora - 60, "exp": ahora + 540, "iss": APP_ID}))
    leer, escribir = os.pipe()  # la clave va por una tubería, nunca a un archivo ni a argv
    try:
        os.write(escribir, pem.encode())
        os.close(escribir)
        r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", f"/dev/fd/{leer}"], input=mensaje,
                           capture_output=True, pass_fds=(leer,), check=False)
    except FileNotFoundError:
        raise ErrorVerificador("falta openssl: no se puede firmar") from None
    finally:
        os.close(leer)
    if r.returncode != 0:
        raise ErrorVerificador("openssl no pudo firmar con la clave de la App")
    return (mensaje + b"." + _b64(r.stdout)).decode()


def api(metodo, ruta, credencial, cuerpo=None):
    """El JSON de la respuesta de GitHub."""
    peticion = urllib.request.Request(
        API + ruta, method=metodo, data=None if cuerpo is None else json.dumps(cuerpo).encode(), headers={
            "Authorization": f"Bearer {credencial}", "Accept": "application/vnd.github+json",
            "Content-Type": "application/json", "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "verificador-m"})
    try:
        with urllib.request.urlopen(peticion, timeout=20) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as e:
        raise ErrorVerificador(f"GitHub respondió {e.code} a {metodo} {ruta}") from None
    except (OSError, ValueError) as e:
        raise ErrorVerificador(f"sin respuesta válida de GitHub a {metodo} {ruta} ({type(e).__name__})") from None


def token(repo, pedidos):
    """Un token de instalación que solo sirve para `repo` y solo tiene los permisos `pedidos`."""
    firma = jwt(clave())
    instalacion = api("GET", f"/repos/{repo}/installation", firma)["id"]
    r = api("POST", f"/app/installations/{instalacion}/access_tokens", firma,
            {"repositories": [repo.split("/")[1]], "permissions": pedidos})
    repos = [x["full_name"].lower() for x in r.get("repositories") or []]
    if repos != [repo.lower()]:
        raise ErrorVerificador(f"GitHub no limitó el token a {repo}: no se usa")
    permisos = r.get("permissions") or {}
    if not pedidos.items() <= permisos.items() <= {**pedidos, "metadata": "read"}.items():
        raise ErrorVerificador("GitHub no dio al token los permisos pedidos, y solo esos: no se usa")
    return r["token"]


def comentar(pr, texto):
    """Publica `texto` en la PR `dueño/repo#n` y devuelve la URL del comentario."""
    repo, numero = leer_pr(pr)
    if not texto.strip():
        raise ErrorVerificador("el comentario está vacío")
    return api("POST", f"/repos/{repo}/issues/{numero}/comments", token(repo, PERMISOS_COMENTARIO),
               {"body": texto})["html_url"]


def publicar_status(pr, texto, url):
    """Marca el commit verificado con el veredicto de `texto`; el status enlaza al comentario `url`."""
    repo, _ = leer_pr(pr)
    veredicto, sha = leer_veredicto(texto)
    api("POST", f"/repos/{repo}/statuses/{sha}", token(repo, PERMISOS_STATUS), {
        "state": ESTADOS[veredicto], "context": CONTEXTO, "description": f"Veredicto: {veredicto}", "target_url": url})


def main(argv=None):
    p = argparse.ArgumentParser(prog="comentar.py", description=__doc__.splitlines()[0])
    p.add_argument("pr", help="la PR con su repo: <dueño>/<repo>#<n>")
    p.add_argument("--archivo", required=True, type=Path, help="archivo con el texto del comentario")
    a = p.parse_args(argv)
    try:
        texto = a.archivo.read_text(encoding="utf-8")
        url = comentar(a.pr, texto)
    except (OSError, UnicodeDecodeError) as e:
        print(f"verificador-m: no se puede leer {a.archivo} ({type(e).__name__}). No se publicó nada.", file=sys.stderr)
        return 1
    except ErrorVerificador as e:
        print(f"verificador-m: {e}. No se publicó nada.", file=sys.stderr)
        return 1
    print(url)
    try:
        publicar_status(a.pr, texto, url)
    except ErrorVerificador as e:
        print(f"verificador-m: aviso: el comentario está publicado, pero el status «{CONTEXTO}» no: {e}. Si GitHub "
              "respondió 403 o 422, puede faltar el permiso «Commit statuses: write» de la App.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
