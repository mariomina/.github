"""`verificador-m/comentar.py`: cada token solo sirve para el repo de la PR, sin clave no se publica nada y el veredicto
queda también como status del commit verificado.

GitHub y el llavero son falsos: `GitHubFalso` aplica la regla real de los tokens de instalación (sin `repositories` en la
petición, valen para todos los repos de la instalación; sin `permissions`, para todo lo de la App; con un permiso que la
App no tiene, 422), así que una vuelta al token sin limitar falla aquí. La firma usa `openssl` con una clave desechable. Sin red ni llavero real.
"""
import base64
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

RUTA = Path(__file__).resolve().parents[2] / "verificador-m" / "comentar.py"
_spec = importlib.util.spec_from_file_location("comentar", RUTA)
c = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(c)

INSTALADOS = ("mariomina/uno", "mariomina/dos")
PERMISOS_APP = {"contents": "read", "pull_requests": "write", "statuses": "write", "metadata": "read"}
SHA = "a1" * 20
URL = "https://github.com/mariomina/uno/pull/5#issuecomment-1"


class GitHubFalso:
    """Sustituye a `urlopen`. Guarda las peticiones, los comentarios y los statuses publicados.

    `sin_limitar`: los permisos cuyo token GitHub da para todos los repos, aunque se pida para uno."""

    def __init__(self, sin_limitar=(), permisos=None, rechazo=None, permisos_app=PERMISOS_APP, rechazo_status=None):
        self.sin_limitar, self.permisos, self.rechazo = sin_limitar, permisos, rechazo
        self.permisos_app, self.rechazo_status = permisos_app, rechazo_status
        self.peticiones, self.tokens, self.comentarios, self.statuses = [], {}, [], []

    def __call__(self, peticion, timeout=None):
        ruta = peticion.full_url.removeprefix("https://api.github.com")
        cuerpo = json.loads(peticion.data) if peticion.data else {}
        credencial = peticion.get_header("Authorization").removeprefix("Bearer ")
        self.peticiones.append((peticion.method, ruta, credencial, cuerpo))
        codigo, datos = self.responder(peticion.method, ruta, credencial, cuerpo)
        if codigo >= 400:
            raise urllib.error.HTTPError(peticion.full_url, codigo, "", {}, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(datos).encode())

    def responder(self, metodo, ruta, credencial, cuerpo):
        if m := re.fullmatch(r"/repos/(.+)/installation", ruta):
            return (200, {"id": 7}) if m.group(1) in INSTALADOS else (404, {})
        if ruta == "/app/installations/7/access_tokens":
            if any(self.permisos_app.get(k) not in (v, "write") for k, v in cuerpo.get("permissions", {}).items()):
                return 422, {}
            sin_limitar = any(k in self.sin_limitar for k in cuerpo.get("permissions", {}))
            pedidos = None if sin_limitar else cuerpo.get("repositories")
            repos = [r for r in INSTALADOS if pedidos is None or r.split("/")[1] in pedidos]
            permisos = self.permisos if self.permisos is not None else {**cuerpo.get("permissions", self.permisos_app), "metadata": "read"}
            tok = f"TOKEN-{len(self.tokens)}"
            self.tokens[tok] = (repos, permisos)
            datos = {"token": tok, "permissions": permisos}
            if pedidos is not None:
                datos["repositories"] = [{"full_name": r} for r in repos]
            return 201, datos
        if m := re.fullmatch(r"/repos/(.+)/issues/(\d+)/comments", ruta):
            repos, permisos = self.tokens.get(credencial, ([], {}))
            if m.group(1) not in repos or permisos.get("pull_requests") != "write":
                return 403, {}
            if self.rechazo:
                return self.rechazo, {}
            self.comentarios.append((m.group(1), int(m.group(2)), cuerpo["body"]))
            return 201, {"html_url": f"https://github.com/{m.group(1)}/pull/{m.group(2)}#issuecomment-1"}
        if m := re.fullmatch(r"/repos/(.+)/statuses/([0-9a-f]{40})", ruta):
            repos, permisos = self.tokens.get(credencial, ([], {}))
            if m.group(1) not in repos or permisos.get("statuses") != "write":
                return 403, {}
            if self.rechazo_status:
                return self.rechazo_status, {}
            self.statuses.append((m.group(1), m.group(2), cuerpo))
            return 201, {"id": 1}
        return 404, {}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pem = subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
                                 check=True, capture_output=True, text=True).stdout

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.archivo = self.tmp / "veredicto.md"
        self.escribir("PASS")
        # Un secret-tool falso delante en el PATH: lee y guarda `valor`, solo para la cuenta del verificador.
        self.valor = self.tmp / "valor"
        falso = self.tmp / "secret-tool"
        falso.write_text('#!/bin/sh\ncase "$*" in\n'
                         f'"lookup service mario-home-github-app account verificador") cat "{self.valor}" 2>/dev/null ;;\n'
                         f'"store "*" service mario-home-github-app account verificador") cat > "{self.valor}" ;;\n'
                         '*) exit 9 ;;\nesac\n', encoding="utf-8")
        falso.chmod(0o755)
        self.entorno = {"PATH": f"{self.tmp}:{os.environ['PATH']}", "GH_TOKEN": "TOKEN-DE-MARIO",
                        "GITHUB_TOKEN": "TOKEN-DE-MARIO"}
        p = mock.patch.dict(os.environ, self.entorno)
        p.start()
        self.addCleanup(p.stop)
        self.guardar(json.dumps({"id": c.APP_ID, "pem": self.pem}))
        self.github = GitHubFalso()

    def escribir(self, veredicto, sha=SHA):
        self.texto = f"## Veredicto: {veredicto}\nHead verificado: {sha}\n\n**Evidencia.** Ninguna.\n"
        self.archivo.write_text(self.texto, encoding="utf-8")

    def guardar(self, valor):
        self.valor.write_text(valor, encoding="utf-8")

    def correr(self, pr="mariomina/uno#5"):
        """(código, stdout, stderr) de la orden entera contra `self.github`."""
        salida, error = io.StringIO(), io.StringIO()
        with mock.patch("urllib.request.urlopen", self.github), contextlib.redirect_stdout(salida), \
                contextlib.redirect_stderr(error):
            codigo = c.main([pr, "--archivo", str(self.archivo)])
        return codigo, salida.getvalue(), error.getvalue()

    def falla(self, texto, **kw):
        codigo, salida, error = self.correr(**kw)
        self.assertEqual((codigo, salida, self.github.comentarios, self.github.statuses), (1, "", [], []))
        self.assertIn(texto, error)
        self.sin_credenciales(error)

    def sin_credenciales(self, error):
        self.assertNotIn("TOKEN-", error)
        for _, _, credencial, _ in self.github.peticiones:
            self.assertNotIn(credencial, error)
        self.assertNotIn("PRIVATE KEY", error)


class RepoLimitado(Base):
    def test_publica_con_un_token_del_repo_y_permiso_minimo(self):
        codigo, salida, error = self.correr()
        self.assertEqual((codigo, salida, error), (0, URL + "\n", ""))
        self.assertEqual(self.github.comentarios, [("mariomina/uno", 5, self.texto)])
        self.assertEqual(self.github.peticiones[1][3],
                         {"repositories": ["uno"], "permissions": {"pull_requests": "write"}})

    def test_el_token_de_un_repo_no_sirve_para_otro(self):
        with mock.patch("urllib.request.urlopen", self.github):
            tok = c.token("mariomina/uno", c.PERMISOS_COMENTARIO)
            with self.assertRaisesRegex(c.ErrorVerificador, "403"):
                c.api("POST", "/repos/mariomina/dos/issues/1/comments", tok, {"body": "x"})
            c.api("POST", "/repos/mariomina/uno/issues/1/comments", tok, {"body": "x"})
        self.assertEqual([r for r, _, _ in self.github.comentarios], ["mariomina/uno"])

    def test_un_token_sin_limitar_no_se_usa(self):
        self.github = GitHubFalso(sin_limitar=("pull_requests", "statuses"))
        self.falla("no limitó el token a mariomina/uno")

    def test_un_token_con_otros_permisos_no_se_usa(self):
        for permisos in (PERMISOS_APP, {"pull_requests": "read", "metadata": "read"}, {"metadata": "read"}, {}):
            with self.subTest(permisos=permisos):
                self.github = GitHubFalso(permisos=permisos)
                self.falla("los permisos pedidos")

    def test_si_github_rechaza_el_comentario_el_error_no_lleva_el_token(self):
        for codigo in (403, 422):
            with self.subTest(codigo=codigo):
                self.github = GitHubFalso(rechazo=codigo)
                self.falla(f"GitHub respondió {codigo} a POST /repos/mariomina/uno/issues/5/comments")
                self.assertEqual(self.github.peticiones[-1][2], "TOKEN-0")  # la credencial rechazada era el token

    def test_repo_sin_la_app(self):
        self.falla("404", pr="otra/cosa#1")


class Status(Base):
    def avisa(self, texto):
        """El comentario queda publicado, no hay status, avisa por stderr y sale con 0."""
        codigo, salida, error = self.correr()
        self.assertEqual((codigo, salida, len(self.github.comentarios), self.github.statuses), (0, URL + "\n", 1, []))
        self.assertIn("el comentario está publicado, pero el status «verificador-m» no", error)
        self.assertIn(texto, error)
        self.assertNotIn("No se publicó nada", error)
        self.sin_credenciales(error)

    def test_cada_veredicto_da_su_estado_sobre_el_head_verificado(self):
        for veredicto, estado in (("PASS", "success"), ("PASS+NOTES", "success"), ("FAIL", "failure")):
            with self.subTest(veredicto=veredicto):
                self.github = GitHubFalso()
                self.escribir(veredicto)
                self.assertEqual(self.correr(), (0, URL + "\n", ""))
                self.assertEqual(self.github.statuses, [("mariomina/uno", SHA, {
                    "state": estado, "context": "verificador-m", "description": f"Veredicto: {veredicto}",
                    "target_url": URL})])

    def test_el_token_del_status_es_otro_y_solo_tiene_ese_permiso(self):
        self.correr()
        self.assertEqual([p[3] for p in self.github.peticiones if p[1].endswith("/access_tokens")],
                         [{"repositories": ["uno"], "permissions": {"pull_requests": "write"}},
                          {"repositories": ["uno"], "permissions": {"statuses": "write"}}])

    def test_un_token_del_status_sin_limitar_no_se_usa(self):
        self.github = GitHubFalso(sin_limitar=("statuses",))
        self.avisa("GitHub no limitó el token a mariomina/uno")
        self.assertFalse([p for p in self.github.peticiones if "/statuses/" in p[1]])  # ni se intenta

    def test_si_la_app_no_tiene_el_permiso_el_comentario_se_publica(self):
        for permisos_app in ({**PERMISOS_APP, "statuses": "read"}, {"pull_requests": "write", "metadata": "read"}):
            with self.subTest(permisos_app=permisos_app):
                self.github = GitHubFalso(permisos_app=permisos_app)
                self.avisa("GitHub respondió 422 a POST /app/installations/7/access_tokens")

    def test_si_github_rechaza_el_status_el_comentario_se_publica(self):
        for codigo in (403, 422):
            with self.subTest(codigo=codigo):
                self.github = GitHubFalso(rechazo_status=codigo)
                self.avisa(f"GitHub respondió {codigo} a POST /repos/mariomina/uno/statuses/{SHA}")

    def test_un_texto_sin_la_forma_exacta_no_da_status(self):
        cabeza = f"Head verificado: {SHA}\n"
        for texto in ("Un comentario.\n", "## Veredicto: PASS\n", f"## Veredicto: APROBADO\n{cabeza}",
                      f"## Veredicto: PASS con dudas\n{cabeza}", f"## Veredicto: PASS\n\n{cabeza}",
                      f"Antes.\n## Veredicto: PASS\n{cabeza}", f"## Veredicto: PASS\nHead verificado: {SHA[:7]}\n",
                      f"## Veredicto: PASS\nHead verificado: {SHA}a\n"):
            with self.subTest(texto=texto):
                self.github = GitHubFalso()
                self.archivo.write_text(texto, encoding="utf-8")
                self.avisa("las dos primeras líneas no son")

    def test_sin_comentario_no_hay_status(self):
        self.github = GitHubFalso(rechazo=403)
        self.falla("issues/5/comments")


class SinRepo(Base):
    def test_sin_repo_falla_antes_de_llamar_a_github(self):
        for pr in ("5", "#5", "uno#5", "mariomina/uno", "mariomina/..#5", "mariomina/uno/dos#5", "mariomina/uno#0", ""):
            with self.subTest(pr=pr):
                self.falla("no es una PR con su repo", pr=pr)
                self.assertEqual(self.github.peticiones, [])


class SinClave(Base):
    def sin_github(self, texto):
        self.falla(texto)
        self.assertEqual(self.github.peticiones, [])  # tampoco con el GH_TOKEN de Mario, que está en el entorno

    def test_llavero_sin_la_clave(self):
        self.valor.unlink()
        self.sin_github("sin la clave de la App verificador-m")

    def test_sin_secret_tool(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "vacia")}):
            self.sin_github("falta secret-tool")

    def test_valor_que_no_es_una_clave(self):
        for valor in ("no", self.pem, "[]", '{"id": 1}', '{"id": "5854452", "pem": null}'):
            with self.subTest(valor=valor):
                self.guardar(valor)
                self.sin_github("no es un JSON con id y pem")

    def test_clave_de_otra_app(self):
        self.guardar(json.dumps({"id": "5789671", "pem": self.pem}))
        self.sin_github("otra App")

    def test_clave_que_no_firma(self):
        self.guardar(json.dumps({"id": c.APP_ID, "pem": "-----BEGIN PRIVATE KEY-----\nno\n-----END PRIVATE KEY-----\n"}))
        self.sin_github("openssl no pudo firmar")


class Entrada(Base):
    def test_la_orden_de_rotar_de_la_docstring_deja_una_clave_que_sirve(self):
        orden = re.search(r"python3 -c .*account verificador$", c.__doc__, re.M | re.S).group(0)
        self.valor.unlink()
        (self.tmp / "clave.pem").write_text(self.pem, encoding="utf-8")
        subprocess.run(["sh", "-c", orden], cwd=self.tmp, check=True)
        self.assertEqual(json.loads(self.valor.read_text(encoding="utf-8")), {"id": c.APP_ID, "pem": self.pem})
        self.assertEqual(self.correr()[0], 0)

    def test_comentario_vacio_o_ilegible(self):
        self.archivo.write_text(" \n", encoding="utf-8")
        self.falla("vacío")
        self.archivo.unlink()
        self.falla("no se puede leer")

    def test_jwt_de_la_app_con_firma_valida(self):
        cabecera, cuerpo, firma = c.jwt(self.pem, ahora=1_000_000).split(".")
        def decodificar(t):
            return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))
        self.assertEqual(json.loads(decodificar(cuerpo)), {"iat": 999_940, "exp": 1_000_540, "iss": "5854452"})
        privada, publica, sello = self.tmp / "k.pem", self.tmp / "k.pub", self.tmp / "firma"
        privada.write_text(self.pem, encoding="utf-8")
        subprocess.run(["openssl", "pkey", "-in", privada, "-pubout", "-out", publica], check=True, capture_output=True)
        sello.write_bytes(decodificar(firma))
        r = subprocess.run(["openssl", "dgst", "-sha256", "-verify", publica, "-signature", sello],
                           input=f"{cabecera}.{cuerpo}".encode(), capture_output=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
