"""Pruebas de automejora/registrar.py: el script real con `python3 -I`, en repos git de prueba bajo $TMPDIR."""
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

AQUI = Path(__file__).resolve().parent
REGISTRAR = AQUI.parents[1] / "agentes" / "automejora" / "registrar.py"
CAMPOS = ["fecha", "arnes", "repo", "error", "correcto", "regla", "clase", "issue", "quien"]


def sha(ruta):
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="registrar-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # Sin repo git por encima de $TMPDIR y sin variable de sesión: el entorno es el de la prueba.
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp / "home"),
                    "GIT_CEILING_DIRECTORIES": str(self.tmp), "GIT_CONFIG_GLOBAL": "/dev/null",
                    "GIT_CONFIG_SYSTEM": "/dev/null"}
        (self.tmp / "home").mkdir()
        self.script = REGISTRAR

    def repo(self, nombre="r", origin="https://github.com/o/r.git", agentes="# r\n\nvisibilidad: privado\n"):
        ruta = self.tmp / nombre
        ruta.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(ruta)], check=True, env=self.env)
        if origin:
            subprocess.run(["git", "-C", str(ruta), "remote", "add", "origin", origin], check=True, env=self.env)
        if agentes:
            (ruta / "AGENTS.md").write_text(agentes, encoding="utf-8")
        return ruta

    def correr(self, cwd, *args, env=None, script=None):
        return subprocess.run([sys.executable, "-I", str(script or self.script), *args], cwd=cwd, text=True,
                              capture_output=True, env={**self.env, **(env or {})}, check=False)

    def anotar(self, cwd, error="hizo X", correcto="quería Y", clase="una-clase", *extra, **kw):
        return self.correr(cwd, "anotar", error, "--correcto", correcto, "--clase", clase, *extra, **kw)

    def filas(self, repo):
        texto = (repo / ".automejora" / "correcciones" / "correcciones.jsonl").read_text(encoding="utf-8")
        return [json.loads(l) for l in texto.splitlines()]

    def escribir(self, repo, filas):
        carpeta = repo / ".automejora" / "correcciones"
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "correcciones.jsonl").write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas),
                                                     encoding="utf-8")

    @staticmethod
    def archivo_de_prueba(repo, ruta="tests/test_x.py", clase="Caso", test="test_x"):
        """Un archivo bajo una carpeta de prueba: la `regla` `tests/test_x.py[::Caso[::test_x]]` resuelve contra él."""
        destino = repo / ruta
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(f"class {clase}:\n    def {test}(self):\n        pass\n", encoding="utf-8")
        return destino

    @staticmethod
    def fila(clase="c", repo="o/r", regla="", **kw):
        return {"fecha": "2026-12-01T10:00:00+00:00", "arnes": "claude", "repo": repo, "error": "e", "correcto": "c",
                "regla": regla, "clase": clase, "issue": "", **kw}


class Regla(Base):
    def test_pone_la_regla_en_la_fila_n_y_deja_las_demas_intactas(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a"), self.fila("b"), self.fila("c")])
        ruta = repo / ".automejora" / "correcciones" / "correcciones.jsonl"
        antes = ruta.read_bytes().split(b"\n")
        self.archivo_de_prueba(repo)
        r = self.correr(repo, "regla", "1", "tests/test_x.py")
        self.assertEqual(r.returncode, 0, r.stderr)
        despues = ruta.read_bytes().split(b"\n")
        self.assertEqual(json.loads(despues[0])["regla"], "tests/test_x.py")
        self.assertEqual(despues[1:], antes[1:])

    def test_regla_n_escribe_regla_fecha_ahora_y_anotar_con_regla_no(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a"), self.fila("a")])
        self.assertEqual(self.correr(repo, "regla", "1", "REGLAS-GLOBALES.md").returncode, 0)
        fila = self.filas(repo)[0]
        ahora = datetime.now(timezone.utc)
        self.assertLess(abs((ahora - datetime.fromisoformat(fila["regla_fecha"])).total_seconds()), 60)
        self.assertNotIn("regla_fecha", self.filas(repo)[1])
        self.assertEqual(self.anotar(repo, "otro error", "otro", "b", "--regla", "REGLAS-GLOBALES.md").returncode, 0)
        self.assertNotIn("regla_fecha", self.filas(repo)[2])

    def test_poner_la_regla_a_una_clase_repetida_sin_regla_la_deja_en_verde(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x"), self.fila("x")])
        self.assertEqual(self.correr(repo, "clases").returncode, 1)
        self.assertEqual(self.correr(repo, "regla", "2", "REGLAS-GLOBALES.md").returncode, 0)
        self.assertEqual(self.correr(repo, "clases").returncode, 0)

    def test_cambiar_el_texto_de_una_regla_conserva_la_cuenta_de_recaidas(self):
        repo = self.repo()
        recaidas = [self.fila("x", fecha=f"2026-12-0{d}T10:00:00+00:00") for d in (6, 7)]
        for origen, fechas in (("regla_fecha", {"regla_fecha": "2026-12-05T10:00:00+00:00"}), ("fecha", {})):
            with self.subTest(rige_desde=origen):
                self.escribir(repo, [self.fila("x", regla="Consultar la fuente", **fechas), *recaidas])
                self.assertIn("2 filas posteriores a ella", self.correr(repo, "clases").stdout)
                self.assertEqual(self.correr(repo, "regla", "1", "Fuente").returncode, 0)
                r = self.correr(repo, "clases")
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertIn("Fuente; 2 filas posteriores a ella", r.stdout)

    def test_regla_nueva_reinicia_la_cuenta_de_recaidas(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x", regla="Consultar la fuente"),
                             *(self.fila("x", fecha=f"2026-12-0{d}T10:00:00+00:00") for d in (6, 7))])
        self.assertEqual(self.correr(repo, "clases").returncode, 1)
        self.assertEqual(self.correr(repo, "regla", "1", "Otra regla", "--nueva").returncode, 0)
        self.assertEqual(self.correr(repo, "clases").returncode, 0)

    def test_fila_inexistente_sale_2_y_no_escribe(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a"), self.fila("b"), self.fila("c")])
        ruta = repo / ".automejora" / "correcciones" / "correcciones.jsonl"
        antes = sha(ruta)
        for n in ("99", "0", "-1"):
            with self.subTest(n=n):
                self.assertEqual(self.correr(repo, "regla", n, "x").returncode, 2)
                self.assertEqual(sha(ruta), antes)

    def test_sin_registro_sale_2_y_no_crea_nada(self):
        repo = self.repo()
        self.assertEqual(self.correr(repo, "regla", "1", "x").returncode, 2)
        self.assertFalse((repo / ".automejora" / "correcciones" / "correcciones.jsonl").exists())


class Clases(Base):
    def test_clase_con_2_filas_sin_regla_sale_1(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x"), self.fila("x"), self.fila("y")])
        r = self.correr(repo, "clases")
        self.assertEqual(r.returncode, 1)
        self.assertIn("x  ✗ sin regla", r.stdout)
        self.assertNotIn("y  ✗", r.stdout)

    def test_con_regla_en_una_fila_sale_0(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x"), self.fila("x", regla="tests/test_x.py"), self.fila("y")])
        self.assertEqual(self.correr(repo, "clases").returncode, 0)

    def test_registro_vacio_o_ausente_sale_0(self):
        self.assertEqual(self.correr(self.repo(), "clases").returncode, 0)

    def test_linea_rota_sale_1_y_nombra_la_linea(self):
        repo = self.repo()
        self.escribir(repo, [self.fila()])
        with (repo / ".automejora" / "correcciones" / "correcciones.jsonl").open("a") as f:
            f.write("roto\n")
        r = self.correr(repo, "clases")
        self.assertEqual(r.returncode, 1)
        self.assertIn(":2:", r.stderr)

    def test_con_regla_y_2_filas_posteriores_sale_1_y_con_una_sale_0(self):
        repo = self.repo()
        regla = self.fila("x", regla="REGLAS-GLOBALES.md", fecha="2026-12-01T10:00:00+00:00")
        self.escribir(repo, [self.fila("x", fecha="2026-11-30T10:00:00+00:00"), regla,
                             self.fila("x", fecha="2026-12-02T10:00:00+00:00")])
        self.assertEqual(self.correr(repo, "clases").returncode, 0)
        self.escribir(repo, [regla, self.fila("x", fecha="2026-12-02T10:00:00+00:00"),
                             self.fila("x", fecha="2026-12-03T10:00:00+00:00")])
        r = self.correr(repo, "clases")
        self.assertEqual(r.returncode, 1)
        self.assertIn("x  ✗ regla de o/r (2026-12-01T10:00:00+00:00): REGLAS-GLOBALES.md; 2 filas posteriores a ella", r.stdout)
        self.assertNotIn("sin regla:", r.stdout.split("filas ·")[0])

    def test_regla_fecha_manda_sobre_la_fecha_de_la_fila(self):
        repo = self.repo()
        antiguas = [self.fila("x", fecha=f"2026-12-0{d}T10:00:00+00:00") for d in (1, 2, 3)]
        self.escribir(repo, [*antiguas, self.fila("x", regla="REGLAS-GLOBALES.md", fecha="2026-12-01T10:00:00+00:00",
                                                  regla_fecha="2026-12-05T10:00:00+00:00")])
        self.assertEqual(self.correr(repo, "clases").returncode, 0)

    def test_una_fila_con_regla_y_sin_regla_fecha_usa_su_fecha(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x", regla="REGLAS-GLOBALES.md", fecha="2026-12-01T10:00:00+00:00"),
                             self.fila("x", fecha="2026-12-02T10:00:00+00:00"),
                             self.fila("x", fecha="2026-12-03T10:00:00+00:00")])
        self.assertIn("2 filas posteriores a ella", self.correr(repo, "clases").stdout)

    def test_compara_instantes_y_no_revienta_con_una_fecha_rota_o_ausente(self):
        repo = self.repo()
        sin_fecha = self.fila("x")
        del sin_fecha["fecha"]
        self.escribir(repo, [self.fila("x", regla="REGLAS-GLOBALES.md", fecha="2026-12-01T10:00:00+00:00"),
                             self.fila("x", fecha="2026-12-01T12:30:00+02:00"),  # 10:30 UTC: posterior, como texto sería «menor»
                             self.fila("x", fecha="roto"), sin_fecha, self.fila("x", fecha=None)])
        r = self.correr(repo, "clases")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.escribir(repo, [self.fila("x", regla="REGLAS-GLOBALES.md", fecha="2026-12-01T10:00:00+00:00"),
                             self.fila("x", fecha="2026-12-01T12:30:00+02:00"), self.fila("x", fecha="2026-12-01T10:30:00"),
                             self.fila("x", fecha="roto")])
        self.assertIn("2 filas posteriores a ella", self.correr(repo, "clases").stdout)

    def test_una_regla_con_fecha_rota_no_marca_la_clase(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("x", regla="REGLAS-GLOBALES.md", fecha="roto"), self.fila("x"), self.fila("x")])
        r = self.correr(repo, "clases")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

    def test_los_repos_salen_en_el_mismo_orden_venga_como_venga_el_disco(self):
        spec = importlib.util.spec_from_file_location("registrar_orden", REGISTRAR)
        registrar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(registrar)
        filas = [[self.fila("x", repo=f"o/{n}")] for n in "abc"]
        derecho, reves = registrar.decidir(filas, {}), registrar.decidir(filas[::-1], {})
        self.assertEqual(derecho["x"].sin_regla_en, ("o/a", "o/b", "o/c"))
        self.assertEqual(reves, derecho)

class Archivos(Base):
    def test_merge_union_junta_dos_ramas_que_añaden_filas_sin_conflicto(self):
        repo = self.repo(origin=None)
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                         "commit.gpgsign=false", *a], check=True, capture_output=True, text=True, env=self.env)
        (repo / ".gitattributes").write_text(".automejora/correcciones/correcciones.jsonl merge=union\n")
        self.escribir(repo, [self.fila("base")])
        git("add", ".gitattributes", ".automejora/correcciones/correcciones.jsonl")
        git("commit", "-m", "base")
        for rama in ("uno", "dos"):
            git("switch", "-c", rama, "main")
            self.escribir(repo, [self.fila("base"), self.fila(rama)])
            git("add", ".automejora/correcciones/correcciones.jsonl")
            git("commit", "-m", rama)
        git("switch", "main")
        git("merge", "uno")
        git("merge", "dos", "-m", "juntar")
        self.assertEqual([f["clase"] for f in self.filas(repo)], ["base", "uno", "dos"])


class FormaDeLaRegla(unittest.TestCase):
    """La forma del valor dice el tipo de la regla, sin mirar el disco (contrato C4, E08-REQ-24)."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("registrar", REGISTRAR)
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)

    def test_son_de_tipo_check(self):
        for valor in ("tests/x.py", "tests/x.py::test_x", "tests/x.py::Caso::test_x",
                      "github-app/tests/test_token_app.py", "skills/sistemas/diag/tests/test_medir.py",
                      "automejora/tests/test_x.py", "adaptadores/orca/tests/test_x.py", "ruff:F811"):
            self.assertTrue(self.r.es_check(valor), valor)

    def test_son_de_tipo_linea(self):
        for valor in ("", "   ", "GLOSSARY.md", "docs/modo-de-uso.md; principio: construir solo lo necesario",
                      "skills/sistemas/find-skills", "tests", "el test tests/x.py lo cubre",
                      " tests/x.py", "tests/x.py ", "ruff:f811", "ruff:", "/tmp/tests/x.py", "../tests/x.py"):
            self.assertFalse(self.r.es_check(valor), repr(valor))

    def test_un_check_con_texto_detras_es_de_tipo_linea(self):
        """C4 pide el valor entero: una ruta de prueba con prosa alrededor sigue siendo de tipo línea."""
        for valor in ("tests/test_x.py lo cubre", "tests/test_x.py; principio: construir solo lo necesario",
                      "tests/test_x.py::Caso::test_x y la revisión", "tests/test_x.py\ty el check"):
            with self.subTest(valor=valor):
                self.assertFalse(self.r.es_check(valor), repr(valor))

    def test_la_carpeta_de_prueba_sola_no_es_un_check(self):
        """Hace falta un archivo dentro: `tests` o `automejora/tests` no nombran nada que resolver."""
        for valor in ("tests", "github-app/tests", "automejora/tests"):
            self.assertFalse(self.r.es_check(valor), valor)

class ReglaQueResuelve(unittest.TestCase):
    """E08-REQ-25: resolver es que el check tenga la forma de lo que un corredor recoge, no que el nombre
    aparezca en el archivo. Es lo que `registrar.py regla` valida al escribir."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("registrar", REGISTRAR)
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)
        self.raiz = Path(tempfile.mkdtemp(prefix="registrar-"))
        self.addCleanup(shutil.rmtree, self.raiz, ignore_errors=True)
        (self.raiz / "tests").mkdir()
        (self.raiz / "tests" / "test_x.py").write_text(
            "class Uno(unittest.TestCase):\n    def test_a(self):\n        pass\n\n\n"
            "class Dos(unittest.TestCase):\n    async def test_b(self):\n        pass\n", encoding="utf-8")

    def test_el_test_tiene_que_estar_dentro_de_su_clase(self):
        """`Uno::test_b` no lo recoge nadie, aunque las dos palabras salgan en el archivo."""
        self.assertEqual(self.r.resuelve("tests/test_x.py::Uno::test_a", self.raiz), "")
        self.assertEqual(self.r.resuelve("tests/test_x.py::Dos::test_b", self.raiz), "")
        self.assertIn("no define dentro de `Uno`", self.r.resuelve("tests/test_x.py::Uno::test_b", self.raiz))
        self.assertIn("no define como clase", self.r.resuelve("tests/test_x.py::test_a::Uno", self.raiz))

    def test_la_forma_ruta_test_resuelve_sin_nombrar_la_clase(self):
        """C4 admite `<ruta>::<test>`: quien escribe la regla no tiene por qué saber en qué clase cayó."""
        self.assertEqual(self.r.resuelve("tests/test_x.py::test_a", self.raiz), "")
        self.assertEqual(self.r.resuelve("tests/test_x.py::test_b", self.raiz), "")

    def test_un_solo_nombre_vale_como_clase_y_como_funcion_del_modulo(self):
        self.assertEqual(self.r.resuelve("tests/test_x.py::Uno", self.raiz), "")
        (self.raiz / "tests" / "test_sueltas.py").write_text("def test_suelta():\n    pass\n", encoding="utf-8")
        self.assertEqual(self.r.resuelve("tests/test_sueltas.py::test_suelta", self.raiz), "")

    def test_un_solo_nombre_que_el_archivo_no_define_no_resuelve(self):
        self.assertIn("ni como clase ni como test", self.r.resuelve("tests/test_x.py::test_z", self.raiz))

    def test_un_nombre_que_no_empieza_por_test_no_resuelve(self):
        """Un corredor solo recoge lo que empieza por `test`: `setUp` o un ayudante no son un check."""
        (self.raiz / "tests" / "test_metodos.py").write_text(
            "import unittest\n\n\nclass Uno(unittest.TestCase):\n    def setUp(self):\n        pass\n\n"
            "    def ayuda(self):\n        pass\n\n    def test_a(self):\n        pass\n\n"
            "    def testCamel(self):\n        pass\n\n    def ayuda_test(self):\n        pass\n\n\n"
            "def suelta():\n    pass\n", encoding="utf-8")
        for valor in ("tests/test_metodos.py::Uno::setUp", "tests/test_metodos.py::setUp",
                      "tests/test_metodos.py::ayuda", "tests/test_metodos.py::suelta",
                      "tests/test_metodos.py::Uno::ayuda_test", "tests/test_metodos.py::ayuda_test"):
            with self.subTest(valor=valor):
                self.assertIn("empieza por `test`", self.r.resuelve(valor, self.raiz))
        # El prefijo es `test`, el de `unittest`, no `test_`: `testCamel` también lo recoge un corredor.
        for valor in ("tests/test_metodos.py::Uno::test_a", "tests/test_metodos.py::test_a",
                      "tests/test_metodos.py::Uno::testCamel", "tests/test_metodos.py::testCamel",
                      "tests/test_metodos.py::Uno"):
            with self.subTest(valor=valor):
                self.assertEqual(self.r.resuelve(valor, self.raiz), "")

    def recogidos(self, raiz):
        """Lo que `unittest discover -s tests` recoge de verdad en ese repo, como `Clase.test`."""
        hecho = subprocess.run([sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
                               cwd=raiz, capture_output=True, text=True)
        return {f"{m.group(2).split('.')[1]}.{m.group(1)}"
                for linea in hecho.stderr.splitlines() if (m := re.match(r"^(\w+) \(([\w.]+)\)", linea))}

    def test_limites_de_lo_que_un_corredor_recoge_de_verdad(self):
        """Los límites que declara `automejora/README.md`: lo que resuelve y lo que el corredor recoge no son
        la misma lista, porque la forma se lee con `ast` y solo en el primer nivel. Lo contrasta con el
        corredor de verdad, el mismo `unittest discover` que corre el CI."""
        raiz = Path(tempfile.mkdtemp(prefix="registrar-limites-"))
        self.addCleanup(shutil.rmtree, raiz, ignore_errors=True)
        (raiz / "tests" / "sub").mkdir(parents=True)
        (raiz / "tests" / "test_limites.py").write_text(
            "import unittest\n\n\nclass Madre(unittest.TestCase):\n    def test_h(self):\n        pass\n\n\n"
            "class Hija(Madre):\n    pass\n\n\nclass Alias(Madre):\n    test_alias = Madre.test_h\n\n\n"
            "class Datos:\n    pass\n\n\ndef test_suelta():\n    pass\n\n\nif True:\n"
            "    class Cond(unittest.TestCase):\n        def test_cond(self):\n            pass\n",
            encoding="utf-8")
        (raiz / "tests" / "sub" / "test_q.py").write_text(
            "import unittest\n\n\nclass S(unittest.TestCase):\n    def test_sub(self):\n        pass\n",
            encoding="utf-8")
        self.assertEqual(self.recogidos(raiz),
                         {"Madre.test_h", "Hija.test_h", "Alias.test_h", "Alias.test_alias", "Cond.test_cond"},
                         "cambió lo que recoge el corredor: repasa los límites de `automejora/README.md`")
        # Resuelven y el corredor no los recoge: una clase que no es `TestCase`, una función del módulo y un
        # `test*.py` en una subcarpeta sin `__init__.py`.
        for valor in ("tests/test_limites.py::Datos", "tests/test_limites.py::test_suelta",
                      "tests/sub/test_q.py", "tests/sub/test_q.py::S::test_sub"):
            with self.subTest(valor=valor):
                self.assertEqual(self.r.resuelve(valor, raiz), "")
        # Al revés, corren y no resuelven: lo que nombran no está en el primer nivel del archivo ni de su clase.
        for valor, falta in (("tests/test_limites.py::Hija::test_h", "no define dentro de `Hija`"),
                             ("tests/test_limites.py::Alias::test_alias", "no define dentro de `Alias`"),
                             ("tests/test_limites.py::Cond::test_cond", "no define como clase")):
            with self.subTest(valor=valor):
                self.assertIn(falta, self.r.resuelve(valor, raiz))
        # Los dos caminos que sí resuelven: el nombre solo, que está en el primer nivel, y el archivo entero.
        self.assertEqual(self.r.resuelve("tests/test_limites.py::test_h", raiz), "")
        self.assertEqual(self.r.resuelve("tests/test_limites.py", raiz), "")

    def test_un_separador_vacio_o_de_mas_no_resuelve(self):
        for valor in ("tests/test_x.py::", "tests/test_x.py::::Uno", "tests/test_x.py::Uno::::",
                      "tests/test_x.py::Uno::test_a::mas"):
            with self.subTest(valor=valor):
                self.assertIn("tras la ruta va", self.r.resuelve(valor, self.raiz))

    def test_un_archivo_que_ningun_corredor_recoge_no_resuelve(self):
        (self.raiz / "tests" / "datos.json").write_text("{}", encoding="utf-8")
        self.assertIn("no es un `test*.py`", self.r.resuelve("tests/datos.json", self.raiz))

    def test_un_archivo_que_no_es_python_valido_lo_dice(self):
        (self.raiz / "tests" / "test_roto.py").write_text("class Uno(:\n", encoding="utf-8")
        self.assertIn("no es Python válido", self.r.resuelve("tests/test_roto.py::Uno", self.raiz))


class RuffEnLaRegla(unittest.TestCase):
    """E08-REQ-25: un `ruff:<CÓDIGO>` resuelve, y pasa la validación al escribir, si `.automejora/ruff.toml`
    deja ese código activo."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("registrar", REGISTRAR)
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)
        self.nucleo = Path(tempfile.mkdtemp(prefix="registrar-"))
        self.addCleanup(shutil.rmtree, self.nucleo, ignore_errors=True)
        (self.nucleo / ".automejora").mkdir()

    def ruff(self, texto):
        (self.nucleo / ".automejora" / "ruff.toml").write_text(texto, encoding="utf-8")

    def juzgar(self, codigo):
        return self.r.resuelve(f"ruff:{codigo}", self.nucleo)

    def test_sin_ruff_toml_lo_dice(self):
        self.assertIn("no existe `.automejora/ruff.toml`", self.juzgar("F811"))

    def test_el_prefijo_de_select_activa_el_codigo(self):
        self.ruff('[lint]\nselect = ["E", "F"]\n')
        self.assertEqual(self.juzgar("F811"), "")
        self.assertIn("no activa", self.juzgar("UP001"))

    def test_all_activa_cualquier_codigo(self):
        self.ruff('[lint]\nselect = ["ALL"]\n')
        self.assertEqual(self.juzgar("UP001"), "")

    def test_ignore_apaga_el_codigo(self):
        self.ruff('[lint]\nselect = ["ALL"]\nignore = ["F8"]\n')
        self.assertIn("apaga en `lint.ignore`", self.juzgar("F811"))

    def test_gana_el_prefijo_mas_especifico_como_en_ruff(self):
        self.ruff('[lint]\nselect = ["F811"]\nignore = ["F"]\n')
        self.assertEqual(self.juzgar("F811"), "")

    def test_extend_select_y_extend_ignore_cuentan(self):
        self.ruff('[lint]\nselect = ["E"]\nextend-select = ["F"]\nextend-ignore = ["E7"]\n')
        self.assertEqual(self.juzgar("F811"), "")
        self.assertIn("apaga", self.juzgar("E701"))

    def test_sin_la_tabla_lint_lee_la_raiz(self):
        self.ruff('select = ["F"]\n')
        self.assertEqual(self.juzgar("F811"), "")

    def test_un_ruff_toml_roto_lo_dice_en_vez_de_reventar(self):
        self.ruff("[lint\nselect =\n")
        self.assertIn("no es TOML válido", self.juzgar("F811"))


class ValidarAlEscribir(Base):
    """E08-REQ-25: un valor con forma de check que no resuelve no llega nunca al archivo."""

    def test_regla_con_check_que_no_resuelve_sale_2_y_no_escribe(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a")])
        ruta = repo / ".automejora" / "correcciones" / "correcciones.jsonl"
        antes = sha(ruta)
        self.archivo_de_prueba(repo)
        for valor, trozo in (("tests/no-esta.py", "no es un archivo"),
                             ("tests/test_x.py::NoEsta", "que `tests/test_x.py` no define"),
                             ("tests/test_x.py::Caso::test_no_esta", "que `tests/test_x.py` no define"),
                             ("ruff:F811", "no existe `.automejora/ruff.toml`")):
            with self.subTest(valor=valor):
                r = self.correr(repo, "regla", "1", valor)
                self.assertEqual(r.returncode, 2, r.stdout)
                self.assertIn(trozo, r.stderr)
                self.assertEqual(sha(ruta), antes)

    def test_regla_de_tipo_linea_pasa_aunque_no_exista_nada(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a")])
        r = self.correr(repo, "regla", "1", "docs/no-existe.md; léelo antes de proponer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.filas(repo)[0]["regla"], "docs/no-existe.md; léelo antes de proponer")

    def test_anotar_con_check_roto_sale_2_y_no_anota(self):
        repo = self.repo()
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--regla", "tests/no-esta.py")
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertFalse((repo / ".automejora" / "correcciones" / "correcciones.jsonl").exists())

    def test_anotar_con_check_que_resuelve_anota(self):
        repo = self.repo()
        self.archivo_de_prueba(repo)
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--regla", "tests/test_x.py::Caso::test_x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.filas(repo)[0]["regla"], "tests/test_x.py::Caso::test_x")


class Checks(Base):
    """E08-REQ-26: la orden juzga las reglas de tipo check, y solo las líneas que se le piden.

    Quien le pasa `--lineas` es el paso `reglas` del CI (E08-REQ-27), que vive en `mariomina/.github`."""

    def preparar(self, rota="tests/no-esta.py", sana="tests/test_x.py"):
        repo = self.repo()
        self.archivo_de_prueba(repo)
        self.escribir(repo, [self.fila("a", regla=sana), self.fila("b", regla="GLOSSARY.md"),
                             self.fila("c", regla=rota)])
        return repo

    def test_una_regla_de_check_rota_sale_1_nombrando_archivo_y_linea(self):
        r = self.correr(self.preparar(), "checks")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(".automejora/correcciones/correcciones.jsonl:3:", r.stderr)
        self.assertNotIn(":1:", r.stderr)

    def test_el_registro_sano_sale_0(self):
        repo = self.repo()
        self.archivo_de_prueba(repo)
        self.escribir(repo, [self.fila("a", regla="tests/test_x.py::Caso::test_x"), self.fila("b", regla="GLOSSARY.md")])
        r = self.correr(repo, "checks")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 regla de tipo check · 0 sin resolver", r.stdout)

    def test_la_regla_de_tipo_linea_no_se_juzga(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a", regla="skills/sistemas/no-existe"), self.fila("b", regla="GLOSSARY.md")])
        r = self.correr(repo, "checks")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0 reglas de tipo check", r.stdout)

    def test_lineas_juzga_solo_esas(self):
        repo = self.preparar()
        self.assertEqual(self.correr(repo, "checks", "--lineas", "1,2").returncode, 0)
        self.assertEqual(self.correr(repo, "checks", "--lineas", "3").returncode, 1)
        self.assertEqual(self.correr(repo, "checks", "--lineas", "1,3").returncode, 1)

    def test_lineas_no_mira_una_linea_vieja_con_el_json_roto(self):
        """El registro es de solo añadir: una línea vieja rota no es asunto de la PR que añade la 3."""
        repo = self.preparar(rota="tests/test_x.py::Caso::test_x")
        registro = repo / ".automejora" / "correcciones" / "correcciones.jsonl"
        filas = registro.read_text(encoding="utf-8").splitlines()
        filas[1] = '{"fecha": "2026-'  # la fila 2, con el JSON a medias
        registro.write_text("\n".join(filas) + "\n", encoding="utf-8")
        r = self.correr(repo, "checks", "--lineas", "3")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("1 regla de tipo check · 0 sin resolver", r.stdout)
        sin_lineas = self.correr(repo, "checks")
        self.assertEqual(sin_lineas.returncode, 1, sin_lineas.stdout)
        self.assertIn("JSON roto", sin_lineas.stderr)

    def test_nombra_la_linea_del_archivo_y_la_fila_que_toma_regla(self):
        """Con una línea en blanco, la línea del archivo y el número de fila dejan de coincidir."""
        repo = self.repo()
        self.archivo_de_prueba(repo)
        self.escribir(repo, [self.fila("a", regla="tests/test_x.py"), self.fila("b", regla="tests/no-esta.py"),
                             self.fila("c", regla="GLOSSARY.md")])
        registro = repo / ".automejora" / "correcciones" / "correcciones.jsonl"
        crudas = registro.read_text(encoding="utf-8").splitlines()
        registro.write_text(crudas[0] + "\n\n" + "\n".join(crudas[1:]) + "\n", encoding="utf-8")
        r = self.correr(repo, "checks")
        self.assertEqual(r.returncode, 1, r.stdout)
        # La rota es la línea 3 del archivo y la fila 2: sin las dos cifras, `regla 3` cambia la fila de debajo.
        self.assertIn(".automejora/correcciones/correcciones.jsonl:3:", r.stderr)
        self.assertIn("regla 2", r.stderr)
        # `--lineas` toma líneas del archivo, las del diff de la PR, y la fila sigue siendo la 2.
        solo = self.correr(repo, "checks", "--lineas", "3")
        self.assertEqual(solo.returncode, 1)
        self.assertIn(".automejora/correcciones/correcciones.jsonl:3:", solo.stderr)
        self.assertIn("regla 2", solo.stderr)
        self.assertEqual(self.correr(repo, "regla", "2", "la cubre una frase").returncode, 0)
        filas = [json.loads(l) for l in registro.read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual([f["regla"] for f in filas], ["tests/test_x.py", "la cubre una frase", "GLOSSARY.md"])
        self.assertEqual(self.correr(repo, "checks").returncode, 0)

    def test_lineas_mal_puesto_sale_2(self):
        repo = self.preparar()
        for valor in ("x", "1;2", "0", "-1", "1.5"):
            with self.subTest(valor=valor):
                self.assertEqual(self.correr(repo, "checks", "--lineas", valor).returncode, 2)

    def test_fuera_de_un_repo_git_sale_2(self):
        self.assertEqual(self.correr(self.tmp, "checks").returncode, 2)

RAIZ = AQUI.parents[1]
SPEC = RAIZ / "docs" / "registro-unico" / "spec-registro-unico.md"
FILA_BOT = ["fecha", "arnes", "bot", "error", "correcto", "regla", "clase", "item", "quien"]


class Visibilidad(Base):
    """T1-T4: privado → registro del repo; público → registro del bot, con la forma de la línea a mano; sin bot, error."""

    def setUp(self):
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        (self.bin / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(self.bin)  # sin ningún `gh` real: cada prueba pone el suyo
        self.bot = self.tmp / ".orca" / "bots" / "mi-bot"
        self.bot.mkdir(parents=True)

    def gh(self, privado=None, rc=0):
        """Un `gh` simulado que contesta a `gh api repos/<repo> --jq .private`."""
        cuerpo = f"echo {'true' if privado else 'false'}" if privado is not None else "echo no-sé"
        (self.bin / "gh").write_text(f"#!/bin/sh\n{cuerpo}\nexit {rc}\n")
        (self.bin / "gh").chmod(0o755)

    def registro_bot(self):
        return [json.loads(l) for l in (self.bot / "automejora" / "correcciones.jsonl").read_text().splitlines()]

    def test_t1_repo_privado_va_al_registro_del_repo_en_formato_repo(self):
        repo = self.repo()  # AGENTS.md con `visibilidad: privado`
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--issue", "o/r#7")
        self.assertEqual(r.returncode, 0, r.stderr)
        fila, = self.filas(repo)
        self.assertEqual(list(fila), CAMPOS)
        self.assertEqual((fila["repo"], fila["issue"]), ("o/r", "o/r#7"))
        self.assertEqual((repo / ".automejora/correcciones/.gitattributes").read_text(), "correcciones.jsonl merge=union\n")
        self.assertFalse((self.tmp / "home" / ".local").exists(), "anotar escribió fuera del repo")
        self.assertFalse(self.bot.joinpath("automejora").exists())

    def test_t1_la_carpeta_del_registro_se_crea_si_falta_y_se_anota_a_continuacion(self):
        repo = self.repo()
        self.assertEqual(self.anotar(repo).returncode, 0)
        self.assertEqual(self.anotar(repo, "otro", "otro").returncode, 0)
        self.assertEqual([f["error"] for f in self.filas(repo)], ["hizo X", "otro"])
        self.assertEqual(sorted(p.name for p in (repo / ".automejora/correcciones").iterdir()),
                         [".gitattributes", "correcciones.jsonl"], "anotar dejó un archivo de más")

    def test_t2_los_repos_publicos_de_la_lista_escriben_en_el_bot_y_no_en_el_repo(self):
        for origen in ("https://github.com/mariomina/.github.git", "git@github.com:Escala-Agencia/.github.git"):
            with self.subTest(origen=origen):
                repo = self.repo(nombre="p" + str(abs(hash(origen))), origin=origen, agentes=None)
                r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.bot), "--issue", "o/r#7")
                self.assertEqual(r.returncode, 0, r.stderr)
                fila = self.registro_bot()[-1]
                self.assertEqual(list(fila), FILA_BOT, "la fila no tiene la forma de la línea a mano del SOUL")
                self.assertEqual((fila["bot"], fila["item"], fila["quien"], fila["regla"]), ("mi-bot", "7", "Mario", ""))
                self.assertTrue(fila["error"].startswith("[") and "/.github] hizo X" in fila["error"], fila["error"])
                self.assertRegex(fila["fecha"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")
                status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True,
                                        env=self.env).stdout
                self.assertEqual(status, "", "anotar tocó la copia de trabajo de un repo público")

    def test_t2_visibilidad_publico_en_agents_md_y_gh_con_private_false(self):
        r1 = self.repo(nombre="a", agentes="# a\n\nvisibilidad: publico\n")
        self.assertEqual(self.anotar(r1, "e1", "c", "una-clase", "--bot-dir", str(self.bot)).returncode, 0)
        self.gh(privado=False)
        r2 = self.repo(nombre="b", origin="https://github.com/o/b.git", agentes=None)
        self.assertEqual(self.anotar(r2, "e2", "c", "una-clase", "--bot-dir", str(self.bot)).returncode, 0)
        self.assertEqual([f["error"] for f in self.registro_bot()], ["[o/r] e1", "[o/b] e2"])
        self.assertFalse((r1 / ".automejora").exists() or (r2 / ".automejora").exists())

    def test_gh_dice_privado_y_va_al_repo(self):
        self.gh(privado=True)
        repo = self.repo(agentes=None)
        self.assertEqual(self.anotar(repo).returncode, 0)
        self.assertEqual(len(self.filas(repo)), 1)

    def test_la_lista_de_publicos_gana_a_agents_md_privado(self):
        repo = self.repo(origin="https://github.com/mariomina/.github.git", agentes="visibilidad: privado\n")
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.bot))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((repo / ".automejora").exists())
        self.assertEqual(len(self.registro_bot()), 1)

    def test_t3_publico_sin_bot_sale_2_y_no_escribe_nada(self):
        repo = self.repo(origin="https://github.com/mariomina/.github.git", agentes=None)
        r = self.anotar(repo)
        self.assertEqual(r.returncode, 2)
        self.assertIn("qué bot", r.stderr)
        self.assertFalse((repo / ".automejora").exists())
        self.assertFalse((self.bot / "automejora").exists())

    def test_n2_sin_origin_no_se_sabe_de_que_repo_es_y_sale_2_sin_escribir(self):
        """La spec (sec. 2, visibilidad) y el código dicen lo mismo: sin `origin` no hay `owner/repo`, rc 2, nada escrito."""
        spec = SPEC.read_text(encoding="utf-8")
        self.assertIn("**sin `origin`**", spec)
        self.assertIn("`anotar` sale con 2", spec)
        self.assertNotIn("o no hay `origin`, **público**", spec)
        for agentes in ("visibilidad: privado\n", "visibilidad: publico\n", None):
            with self.subTest(agentes=agentes):
                repo = self.repo(nombre=f"s{bool(agentes)}{agentes and agentes[-8:-1]}", origin=None, agentes=agentes)
                r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.bot))
                self.assertEqual(r.returncode, 2)
                self.assertIn("no tiene remoto `origin`", r.stderr)
                self.assertFalse((repo / ".automejora").exists())
                self.assertFalse((self.bot / "automejora").exists())

    def test_t3_bot_dir_que_no_existe_sale_2(self):
        repo = self.repo(origin="https://github.com/mariomina/.github.git", agentes=None)
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.tmp / "no-hay"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no existe la carpeta del bot", r.stderr)

    def test_t3_gh_caido_y_sin_linea_se_trata_como_publico_y_avisa(self):
        self.gh(privado=None, rc=1)
        repo = self.repo(agentes=None)
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.bot))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("se trata como público", r.stderr)
        self.assertFalse((repo / ".automejora").exists())
        self.assertEqual(len(self.registro_bot()), 1)

    def test_sin_gh_en_el_path_tambien_es_publico(self):
        repo = self.repo(agentes=None)
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--bot-dir", str(self.bot))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("se trata como público", r.stderr)

    def test_el_bot_se_identifica_por_orca_bot_o_por_el_directorio(self):
        repo = self.repo(origin="https://github.com/mariomina/.github.git", agentes=None)
        r = self.anotar(repo, "e1", "c", "una-clase", env={"ORCA_BOT": str(self.bot)})
        self.assertEqual(r.returncode, 0, r.stderr)
        dentro = self.bot / "trabajo"
        dentro.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(dentro)], check=True, env=self.env)
        subprocess.run(["git", "-C", str(dentro), "remote", "add", "origin", "https://github.com/mariomina/.github.git"],
                       check=True, env=self.env)
        self.assertEqual(self.anotar(dentro, "e2", "c", "una-clase").returncode, 0)
        self.assertEqual([f["error"] for f in self.registro_bot()], ["[mariomina/.github] e1", "[mariomina/.github] e2"])

    def test_la_fila_del_bot_es_valida_para_el_conteo_y_la_clase_en_kebab(self):
        repo = self.repo(origin="https://github.com/mariomina/.github.git", agentes=None)
        self.assertEqual(self.anotar(repo, "hizo X", "quería Y", "NoKebab", "--bot-dir", str(self.bot)).returncode, 2)
        self.assertFalse((self.bot / "automejora").exists())

    def test_t5_formatos_viejos_se_leen_en_clases_y_regla(self):
        repo = self.repo()
        viejo = {"fecha": "2026-12-01T10:00:00+00:00", "arnes": "claude", "repo": "o/r", "error": "e", "correcto": "c",
                 "regla": "", "clase": "x"}  # sin `issue` ni `quien`, como las filas migradas
        con_item = {**viejo, "item": "4", "quien": "Mario"}
        self.escribir(repo, [viejo, con_item])
        self.assertEqual(self.correr(repo, "clases").returncode, 1)
        self.assertEqual(self.correr(repo, "regla", "1", "una línea que lo cubre").returncode, 0)
        self.assertEqual(self.correr(repo, "regla", "2", "otra línea").returncode, 0)
        self.assertEqual(self.correr(repo, "clases").returncode, 0)
        self.assertEqual(self.filas(repo)[1]["item"], "4")


class Importable(Base):
    """T4: la copia de un repo anota y cuenta sin ninguna pieza global."""

    def test_t4_el_codigo_no_nombra_nada_global(self):
        fuente = REGISTRAR.read_text(encoding="utf-8")
        for prohibido in ("~/.agents", ".agents", "Path.home", "expanduser(\"~", "NUCLEO", "mario-nucleo", "BUZON",
                          "publicar", "repartir", ".nucleo", "GLOBAL"):
            self.assertNotIn(prohibido, fuente, f"registrar.py vuelve a nombrar {prohibido}")

    def test_t4_solo_la_carpeta_del_repo_en_otro_home_vacio_anota_y_cuenta(self):
        origen = self.repo(nombre="origen")
        shutil.copytree(RAIZ / ".automejora", origen / ".automejora", ignore=shutil.ignore_patterns("correcciones"))
        (origen / ".automejora" / "correcciones").mkdir()
        otro_home = self.tmp / "otra-maquina"
        otro_home.mkdir()
        env = {"HOME": str(otro_home), "PATH": str(Path(shutil.which("git")).parent), "GIT_CONFIG_GLOBAL": "/dev/null",
               "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_CEILING_DIRECTORIES": str(self.tmp)}
        copia = origen / ".automejora" / "registrar.py"
        for n in (1, 2):
            r = subprocess.run([sys.executable, "-I", str(copia), "anotar", f"error {n}", "--correcto", "c", "--clase", "x"],
                               cwd=origen, text=True, capture_output=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr)
        r = subprocess.run([sys.executable, "-I", str(copia), "clases"], cwd=origen, text=True, capture_output=True, env=env)
        self.assertEqual(r.returncode, 1, r.stdout)  # 2 filas sin regla: candidata
        self.assertIn("2  x", r.stdout)
        self.assertEqual(sorted(p.name for p in otro_home.iterdir()), [], "escribió en el HOME")

    def test_n3_el_commit_del_origen_contiene_exactamente_el_registrar_copiado(self):
        origen = json.loads((RAIZ / ".automejora" / "registrar.origen").read_text(encoding="utf-8"))
        commit = origen["commit"]
        self.assertRegex(commit, r"^[0-9a-f]{40}$")
        git = ["git", "-C", str(RAIZ)]
        if subprocess.run(git + ["cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True).returncode != 0:
            self.skipTest("el commit del origen no está en este clon (checkout superficial o tras el squash)")
        blob = subprocess.run(git + ["show", f"{commit}:agentes/automejora/registrar.py"], capture_output=True, check=True).stdout
        self.assertEqual(hashlib.sha256(blob).hexdigest(), origen["sha256"], "el registrar.py de ese commit no es el copiado")
        self.assertNotEqual(commit, "a00704a52ea828cbd6dfec74be80a2a9d97e298a", "a00704a trae el registrar.py de #150, no el 1.0.0")

    def test_n3_copiar_registrar_anota_el_commit_que_contiene_el_canonico_y_no_el_head(self):
        sys.path.insert(0, str(RAIZ / "scripts"))
        import copiar_registrar
        git = lambda *a: subprocess.run(["git", "-C", str(self.tmp / "clon"), *a], check=True, capture_output=True, text=True,  # noqa: E731
                                        env={**self.env, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                                             "GIT_COMMITTER_EMAIL": "t@t"}).stdout.strip()
        clon = self.tmp / "clon"
        (clon / "agentes" / "automejora").mkdir(parents=True)
        canonico = clon / "agentes" / "automejora" / "registrar.py"
        canonico.write_text('VERSION = "1.0.0"\n')
        git("init", "-q", "-b", "main")
        git("add", "agentes")
        git("commit", "-q", "-m", "canónico")
        con_el_canonico = git("rev-parse", "HEAD")
        (clon / "otro.txt").write_text("x")
        git("add", "otro.txt")
        git("commit", "-q", "-m", "otra cosa")
        self.assertNotEqual(git("rev-parse", "HEAD"), con_el_canonico)
        self.assertEqual(copiar_registrar.commit_de(canonico), con_el_canonico)
        canonico.write_text('VERSION = "1.0.0"\n# sin confirmar\n')
        self.assertEqual(copiar_registrar.commit_de(canonico), "", "con cambios sin confirmar ningún commit contiene esos bytes")

    def test_la_copia_de_este_repo_esta_al_dia(self):
        r = subprocess.run([sys.executable, "-I", str(RAIZ / "scripts" / "copias_registrar.py"), "--repo", str(RAIZ)],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


def comando_precheck():
    """El `python3 -I -c '…'` de una línea de la sección 3 de la spec, con la carpeta del bot al final."""
    m = re.search(r"```\n(python3 -I -c '.*?') /home/mario/\.orca/bots/<bot>\n```", SPEC.read_text(encoding="utf-8"), re.S)
    assert m, "no encuentro el comando de precheck en la spec"
    return m.group(1)


def linea_del_soul():
    m = re.search(r"^> `(\{\"fecha\".*\})`$", SPEC.read_text(encoding="utf-8"), re.M)
    assert m, "no encuentro la línea de ejemplo del SOUL en la spec"
    return m.group(1)


class ContarSinPrograma(unittest.TestCase):
    """T7: una línea con el formato de la regla del SOUL se cuenta igual con el precheck y con `contar.py`."""

    REFERENCIA = AQUI / "referencia" / "contar.py"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="precheck-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.linea = linea_del_soul()

    def caso(self, nombre, texto=None):
        carpeta = self.tmp / nombre
        carpeta.mkdir()
        if texto is not None:
            (carpeta / "automejora").mkdir()
            (carpeta / "automejora" / "correcciones.jsonl").write_text(texto, encoding="utf-8")
        return carpeta

    def referencia(self, carpeta):
        return subprocess.run([sys.executable, "-I", str(self.REFERENCIA), "--bot-dir", str(carpeta), "--aviso"],
                              capture_output=True, text=True)

    def precheck(self, carpeta):
        return subprocess.run(comando_precheck() + f" {carpeta}", shell=True, capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"]})

    def igual(self, carpeta, rc):
        a, b = self.referencia(carpeta), self.precheck(carpeta)
        self.assertEqual((b.stdout, b.stderr, b.returncode), (a.stdout, a.stderr, a.returncode), str(carpeta))
        self.assertEqual(b.returncode, rc)
        return b

    def fila(self, **kw):
        return json.dumps({**json.loads(self.linea), **kw}, ensure_ascii=False) + "\n"

    def test_la_linea_del_soul_es_un_objeto_valido_con_los_9_campos_en_orden(self):
        self.assertEqual(list(json.loads(self.linea)), FILA_BOT)
        self.assertTrue(all(isinstance(v, str) for v in json.loads(self.linea).values()))

    def test_la_linea_del_soul_cuenta_igual(self):
        r = self.igual(self.caso("soul", self.linea + "\n" + self.linea + "\n"), 0)
        self.assertEqual(r.stdout, "afirmar-sin-comprobar\t2\n")
        self.igual(self.caso("una", self.linea + "\n"), 3)

    def test_casos_del_contrato(self):
        buena = self.fila()
        casos = {
            "vacio": (None, 3),
            "cerrado": (self.fila(regla="R") * 2, 3),
            "roto": (buena + "no-json\n" + buena, 0),
            "llave": (buena + '{"clase":"a",\n' + buena, 0),
            "truncado": (buena + buena + self.fila(clase="b") + '{"clase":"b"', 0),
            "sinclase": ('{"regla":""}\n{"clase":"  ","regla":""}\n{"clase":"x","regla":"R"}\n{"clase":"x"}\n\n   \n', 0),
            "mezcla": (buena + "\n\n" + self.fila(clase="otra") + buena, 0),
        }
        for nombre, (texto, rc) in casos.items():
            with self.subTest(nombre):
                self.igual(self.caso(nombre, texto), rc)

    def test_carpeta_inexistente_es_2_igual_que_contar_py(self):
        self.igual(self.tmp / "no-existe", 2)

    def test_json_roto_que_empieza_por_llave_avisa_y_no_falla(self):
        c = self.caso("llave2", self.fila() + '{"clase": "x",\n' + self.fila())
        r = self.igual(c, 0)
        self.assertIn("aviso: línea 2 no es JSON; se ignora", r.stderr)

    def test_json_valido_que_no_es_objeto_es_la_unica_diferencia(self):
        c = self.caso("nodict", self.fila() + "[1,2]\n5\n" + self.fila())
        a, b = self.referencia(c), self.precheck(c)
        self.assertEqual(a.returncode, 1)  # contar.py revienta con AttributeError
        self.assertEqual((b.returncode, b.stdout), (0, "afirmar-sin-comprobar\t2\n"))

    def test_solo_abre_la_carpeta_del_bot_y_termina_rapido(self):
        c = self.caso("rapido", self.fila() * 2)
        t0 = time.monotonic()
        r = self.precheck(c)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(r.returncode, 0)
        cmd = comando_precheck()
        for prohibido in ("subprocess", "urllib", "socket", "expanduser(\"~", ".agents"):
            self.assertNotIn(prohibido, cmd)

    def test_el_prompt_y_la_regla_del_soul_estan_en_la_spec_con_los_9_campos(self):
        texto = SPEC.read_text(encoding="utf-8")
        for campo in FILA_BOT:
            self.assertIn(f"`{campo}`", texto)



if __name__ == "__main__":
    unittest.main()
