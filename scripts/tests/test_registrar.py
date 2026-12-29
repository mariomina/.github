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
        self.buzon = self.tmp / "home" / ".local" / "state" / "mario-nucleo" / "correcciones-pendientes.jsonl"

    def repo(self, nombre="r", origin="https://github.com/o/r.git", agentes=None):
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
        texto = (repo / ".nucleo" / "correcciones.jsonl").read_text(encoding="utf-8")
        return [json.loads(l) for l in texto.splitlines()]

    def pendientes(self):
        return [json.loads(l) for l in self.buzon.read_text(encoding="utf-8").splitlines()]

    def escribir(self, repo, filas):
        carpeta = repo / ".nucleo"
        carpeta.mkdir(exist_ok=True)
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


class Anotar(Base):
    def test_crea_el_buzon_con_una_fila_de_9_campos(self):
        repo = self.repo()
        sub = repo / "a" / "b"
        sub.mkdir(parents=True)
        r = self.anotar(sub, "  hizo X  ", "quería Y", "una-clase", "--issue", "o/r#7")
        self.assertEqual(r.returncode, 0, r.stderr)
        filas = self.pendientes()
        self.assertEqual(len(filas), 1)
        self.assertEqual(list(filas[0]), CAMPOS)
        self.assertEqual((filas[0]["repo"], filas[0]["error"], filas[0]["issue"], filas[0]["regla"]), ("o/r", "hizo X", "o/r#7", ""))
        self.assertRegex(filas[0]["fecha"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")
        self.assertIn("Anotada (1 en", r.stdout)
        self.assertEqual(sorted(p.name for p in repo.iterdir()), [".git", "a"], "anotar ensució la copia de trabajo")

    def test_quien_es_el_argumento_o_la_sesion_de_orca(self):
        repo = self.repo()
        self.anotar(repo)
        self.anotar(repo, env={"ORCA_AGENT_SESSION_ID": "s1"})
        self.anotar(repo, "a", "b", "c", "--quien", "jardinero", env={"ORCA_AGENT_SESSION_ID": "s1"})
        self.assertEqual([f["quien"] for f in self.pendientes()], ["", "s1", "jardinero"])

    def test_dos_repos_comparten_el_buzon(self):
        self.anotar(self.repo("a", origin="https://github.com/o/a.git"))
        self.anotar(self.repo("b", origin="https://github.com/o/b.git"))
        self.assertEqual([f["repo"] for f in self.pendientes()], ["o/a", "o/b"])

    def test_sin_origin_sale_2_y_no_escribe(self):
        r = self.anotar(self.repo(origin=None))
        self.assertEqual(r.returncode, 2)
        self.assertIn("origin", r.stderr)
        self.assertFalse(self.buzon.exists())

    def test_la_segunda_fila_se_añade_y_conserva_la_primera(self):
        repo = self.repo()
        self.anotar(repo, "uno")
        antes = self.buzon.read_bytes()
        r = self.anotar(repo, "dos")
        self.assertIn("Anotada (2 en", r.stdout)
        self.assertTrue(self.buzon.read_bytes().startswith(antes))

    def test_arnes_de_la_sesion_y_explicito(self):
        repo = self.repo()
        self.anotar(repo)
        self.anotar(repo, env={"CLAUDE_CODE_SESSION_ID": "x"})
        self.anotar(repo, "a", "b", "c", "--arnes", "claudian", env={"CLAUDE_CODE_SESSION_ID": "x"})
        self.assertEqual([f["arnes"] for f in self.pendientes()], ["otro", "claude", "claudian"])

    def test_repo_de_un_remoto_ssh(self):
        repo = self.repo(origin="git@github.com:o/r2.git")
        self.anotar(repo)
        self.assertEqual(self.pendientes()[0]["repo"], "o/r2")

    def test_negativas_salen_2_y_no_escriben(self):
        repo = self.repo()
        malos = [("hizo", "quería", ""), ("hizo", "quería", " "), ("hizo", "quería", "Mala Clase"),
                 ("hizo", "quería", "mala_clase"), ("", "quería", "ok"), ("  ", "quería", "ok"), ("hizo", "  ", "ok")]
        for error, correcto, cl in malos:
            with self.subTest(error=error, correcto=correcto, clase=cl):
                r = self.anotar(repo, error, correcto, cl)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertFalse(self.buzon.exists())
        r = self.anotar(repo, "hizo", "quería", "ok", "--issue", "sin-numero")
        self.assertEqual(r.returncode, 2)
        self.assertFalse(self.buzon.exists())

    def test_clase_invalida_no_cambia_un_archivo_existente(self):
        repo = self.repo()
        self.anotar(repo)
        antes = sha(self.buzon)
        self.assertEqual(self.anotar(repo, "x", "y", "No Valida").returncode, 2)
        self.assertEqual(sha(self.buzon), antes)

    def test_fuera_de_git_sale_2_y_no_escribe(self):
        fuera = self.tmp / "fuera"
        fuera.mkdir()
        r = self.anotar(fuera)
        self.assertEqual(r.returncode, 2)
        self.assertIn("repo git", r.stderr)
        self.assertEqual(list(fuera.iterdir()), [])
        self.assertFalse(self.buzon.exists())

    def nucleo_de_prueba(self, perfiles):
        """Copia de registrar.py en un núcleo de prueba con sus perfiles, para fijar `registro:`."""
        nucleo = self.tmp / "nucleo"
        (nucleo / "automejora").mkdir(parents=True)
        (nucleo / "perfiles").mkdir()
        shutil.copy(REGISTRAR, nucleo / "automejora" / "registrar.py")
        for tipo, contenido in perfiles.items():
            (nucleo / "perfiles" / f"{tipo}.json").write_text(json.dumps(contenido), encoding="utf-8")
        return nucleo / "automejora" / "registrar.py"

    def test_perfil_con_registro_false_sale_2_y_no_escribe(self):
        script = self.nucleo_de_prueba({"vault": {"registro": False}, "home": {"registro": True}})
        sin = self.repo("sin", agentes="# x\n\ntipo-repo: vault\nautonomia: 0\n")
        con = self.repo("con", agentes="# x\n\ntipo-repo: home\n")
        r = self.anotar(sin, script=script)
        self.assertEqual(r.returncode, 2)
        self.assertIn("registro: false", r.stderr)
        self.assertFalse(self.buzon.exists())
        self.assertEqual(self.anotar(con, script=script).returncode, 0)
        self.assertEqual(len(self.pendientes()), 1)

    def test_repo_sin_agentes_o_sin_perfil_anota(self):
        script = self.nucleo_de_prueba({"home": {"registro": False}})
        repo = self.repo("a")
        otro = self.repo("b", agentes="tipo-repo: web\n")
        self.assertEqual(self.anotar(repo, script=script).returncode, 0)
        self.assertEqual(self.anotar(otro, script=script).returncode, 0)

    def test_linea_rota_sale_1_nombra_la_linea_y_no_escribe(self):
        repo = self.repo()
        self.anotar(repo)
        ruta = self.buzon
        with ruta.open("a") as f:
            f.write("{esto no es json\n")
        antes = sha(ruta)
        r = self.anotar(repo)
        self.assertEqual(r.returncode, 1)
        self.assertIn("correcciones-pendientes.jsonl:2:", r.stderr)
        self.assertEqual(sha(ruta), antes)

    def test_un_anotar_espera_al_cerrojo(self):
        repo = self.repo()
        self.anotar(repo, "uno")
        ruta = self.buzon
        with (self.buzon.with_name(self.buzon.name + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            proceso = subprocess.Popen([sys.executable, "-I", str(REGISTRAR), "anotar", "dos", "--correcto", "y", "--clase", "c"],
                                       cwd=repo, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            time.sleep(1)
            self.assertIsNone(proceso.poll(), "anotar no esperó al cerrojo")
            self.assertEqual(len(ruta.read_text().splitlines()), 1)
        proceso.communicate(timeout=20)
        self.assertEqual(proceso.returncode, 0)
        self.assertEqual(len(ruta.read_text().splitlines()), 2)

    def test_varios_anotar_a_la_vez_no_mezclan_filas(self):
        repo = self.repo()
        texto = "é" * 3000  # una fila grande: un escritor sin cerrojo la partiría
        procesos = [subprocess.Popen([sys.executable, "-I", str(REGISTRAR), "anotar", f"{texto} {i}", "--correcto", "y",
                                      "--clase", "c"], cwd=repo, env=self.env, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True) for i in range(8)]
        for p in procesos:
            p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0)
        filas = self.pendientes()
        self.assertEqual(len(filas), 8)
        self.assertEqual(sorted(f["error"] for f in filas), sorted(f"{texto} {i}" for i in range(8)))
        self.assertTrue(all(list(f) == CAMPOS for f in filas))


class AnotarEnElRepo(Base):
    """Con `.automejora/correcciones/`, la fila va al registro del repo, en la copia de trabajo, y no al buzón."""

    def setUp(self):
        super().setUp()
        self.r = self.repo()
        self.carpeta = self.r / ".automejora" / "correcciones"
        self.carpeta.mkdir(parents=True)
        self.registro = self.carpeta / "correcciones.jsonl"

    def en_registro(self):
        return [json.loads(l) for l in self.registro.read_text(encoding="utf-8").splitlines()]

    def solo_el_registro(self):
        """Ni buzón, ni `.nucleo/`, ni archivo de bloqueo."""
        self.assertFalse(self.buzon.parent.exists(), "anotar tocó el buzón")
        self.assertFalse((self.r / ".nucleo").exists(), "anotar creó .nucleo/")
        self.assertEqual([p.name for p in self.carpeta.iterdir()], ["correcciones.jsonl"])

    def test_la_fila_va_al_registro_tambien_desde_una_subcarpeta(self):
        sub = self.r / "a" / "b"
        sub.mkdir(parents=True)
        r = self.anotar(sub, "uno")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"Anotada (1 en {self.registro})", r.stdout)
        filas = self.en_registro()
        self.assertEqual([(f["repo"], f["error"]) for f in filas], [("o/r", "uno")])
        self.assertEqual(list(filas[0]), CAMPOS)
        self.solo_el_registro()

    def test_conserva_las_filas_previas_aunque_falte_el_salto_final(self):
        previa = json.dumps(self.fila(), ensure_ascii=False).encode("utf-8")
        self.registro.write_bytes(previa)
        self.assertEqual(self.anotar(self.r, "dos").returncode, 0)
        self.assertTrue(self.registro.read_bytes().startswith(previa + b"\n"))
        self.assertEqual([f["error"] for f in self.en_registro()], ["e", "dos"])

    def test_en_un_worktree_escribe_en_el_y_no_en_la_copia_principal(self):
        self.registro.touch()
        git = ["git", "-C", str(self.r), "-c", "user.name=p", "-c", "user.email=p@example.com"]
        subprocess.run([*git, "add", ".automejora"], check=True, env=self.env)
        subprocess.run([*git, "commit", "-qm", "registro"], check=True, env=self.env)
        otro = self.tmp / "worktree"
        subprocess.run([*git, "worktree", "add", "-q", "-b", "rama", str(otro)], check=True, env=self.env)
        self.assertEqual(self.anotar(otro).returncode, 0)
        self.assertEqual(self.registro.read_bytes(), b"")
        self.assertEqual(len((otro / ".automejora/correcciones/correcciones.jsonl").read_text().splitlines()), 1)
        self.solo_el_registro()

    def test_linea_rota_sale_1_la_nombra_y_no_escribe(self):
        self.registro.write_text("{roto\n")
        r = self.anotar(self.r)
        self.assertEqual(r.returncode, 1)
        self.assertIn(".automejora/correcciones/correcciones.jsonl:1:", r.stderr)
        self.assertEqual(self.registro.read_text(), "{roto\n")

    def test_varios_a_la_vez_esperan_al_cerrojo_y_no_mezclan_filas(self):
        texto = "é" * 3000
        orden = [sys.executable, "-I", str(REGISTRAR), "anotar"]
        cerrojo = os.open(self.carpeta, os.O_RDONLY)
        try:
            fcntl.flock(cerrojo, fcntl.LOCK_EX)
            procesos = [subprocess.Popen([*orden, f"{texto} {i}", "--correcto", "y", "--clase", "c"], cwd=self.r,
                                         env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                        for i in range(8)]
            time.sleep(1)
            self.assertFalse(self.registro.exists(), "anotar no esperó al cerrojo")
        finally:
            os.close(cerrojo)
        for p in procesos:
            p.communicate(timeout=60)
            self.assertEqual(p.returncode, 0)
        self.assertEqual(sorted(f["error"] for f in self.en_registro()), sorted(f"{texto} {i}" for i in range(8)))
        self.solo_el_registro()

    def test_agentes_sin_la_carpeta_de_correcciones_sigue_en_el_buzon(self):
        self.carpeta.rmdir()
        self.assertEqual(self.anotar(self.r).returncode, 0)
        self.assertEqual(len(self.pendientes()), 1)
        self.assertEqual(list((self.r / ".automejora").iterdir()), [])


class RegistroPropio(unittest.TestCase):
    """La carpeta del registro propio es `.automejora/`, no la del nombre anterior."""

    def test_el_registro_propio_vive_en_automejora(self):
        spec = importlib.util.spec_from_file_location("registrar_propio", REGISTRAR)
        r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(r)
        self.assertEqual(r.REGISTRO_PROPIO, ".automejora/correcciones/correcciones.jsonl")


class ReglaComun(Base):
    """La regla de correcciones de `agentes/reglas/comunes.md` llama a la copia instalada en ~/.agents."""

    COMUNES = AQUI.parents[1] / "agentes" / "reglas" / "comunes.md"

    def test_la_regla_llama_a_la_ruta_instalada_y_no_al_nucleo(self):
        linea = next(l for l in self.COMUNES.read_text(encoding="utf-8").splitlines() if l.startswith("- **Correcciones:**"))
        self.assertIn("~/.agents/automejora/registrar.py", linea)
        self.assertNotIn("mario-nucleo", linea)
        self.assertNotIn(".agentes", linea)

    def test_la_ruta_que_nombra_la_regla_existe_en_el_origen_de_la_instalacion(self):
        self.assertTrue(REGISTRAR.is_file())
        self.assertEqual(REGISTRAR.parent.name, "automejora")
        self.assertEqual(REGISTRAR.parent.parent, self.COMUNES.parents[1])

    def test_un_repo_con_la_carpeta_del_nombre_anterior_no_escribe_ahi(self):
        r = self.repo()
        antigua = r / ".agentes" / "correcciones"
        antigua.mkdir(parents=True)
        self.assertEqual(self.anotar(r).returncode, 0)
        self.assertEqual(list(antigua.iterdir()), [], "anotar escribió en .agentes/")
        self.assertTrue(self.buzon.exists())


class Regla(Base):
    def test_pone_la_regla_en_la_fila_n_y_deja_las_demas_intactas(self):
        repo = self.repo()
        self.escribir(repo, [self.fila("a"), self.fila("b"), self.fila("c")])
        ruta = repo / ".nucleo" / "correcciones.jsonl"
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
        self.assertNotIn("regla_fecha", self.pendientes()[0])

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
        ruta = repo / ".nucleo" / "correcciones.jsonl"
        antes = sha(ruta)
        for n in ("99", "0", "-1"):
            with self.subTest(n=n):
                self.assertEqual(self.correr(repo, "regla", n, "x").returncode, 2)
                self.assertEqual(sha(ruta), antes)

    def test_sin_registro_sale_2_y_no_crea_nada(self):
        repo = self.repo()
        self.assertEqual(self.correr(repo, "regla", "1", "x").returncode, 2)
        self.assertFalse((repo / ".nucleo" / "correcciones.jsonl").exists())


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
        with (repo / ".nucleo" / "correcciones.jsonl").open("a") as f:
            f.write("roto\n")
        r = self.correr(repo, "clases")
        self.assertEqual(r.returncode, 1)
        self.assertIn(":2:", r.stderr)

    def test_todos_clase_en_2_repos_sin_regla_en_el_nucleo_sale_1(self):
        a, b = self.repo("a"), self.repo("b")
        for r in (a, b):
            self.escribir(r, [self.fila("x")])
        # `a` y `b` están bajo self.tmp; la raíz de búsqueda es esa carpeta.
        nucleo = self.nucleo_con(None)
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("el núcleo no tiene regla para esta clase, que está en 2 repos", r.stdout)
        # Una clase de un solo repo, o sin --todos, no falla.
        self.assertEqual(self.correr(a, "clases", script=nucleo).returncode, 0)
        self.escribir(b, [self.fila("z")])
        self.assertEqual(self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo).returncode, 0)

    def test_todos_2_copias_del_mismo_repo_cuentan_como_1_repo(self):
        a = self.repo("a")
        git = ["git", "-C", str(a), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=self.env)
        copia = self.tmp / "copia"
        subprocess.run([*git, "worktree", "add", "-q", str(copia), "-b", "otra"], check=True, env=self.env)
        for r in (a, copia):
            self.escribir(r, [self.fila("x")])
        nucleo = self.nucleo_con(None)
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("repos y sin regla", r.stdout)

    def test_todos_con_regla_en_el_nucleo_sale_0_y_no_copia_nada(self):
        a, b = self.repo("a"), self.repo("b")
        for r in (a, b):
            self.escribir(r, [self.fila("x")])
        nucleo = self.nucleo_con([self.fila("x", repo="o/nucleo", regla="REGLAS-GLOBALES.md")])
        antes = (sha(a / ".nucleo" / "correcciones.jsonl"), sha(b / ".nucleo" / "correcciones.jsonl"))
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((sha(a / ".nucleo" / "correcciones.jsonl"), sha(b / ".nucleo" / "correcciones.jsonl")), antes)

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

    def test_todos_regla_del_nucleo_y_2_filas_posteriores_entre_repos_sale_1(self):
        a, b = self.repo("a"), self.repo("b")
        for r in (a, b):
            self.escribir(r, [self.fila("x", fecha="2026-12-02T10:00:00+00:00")])
        nucleo = self.nucleo_con([self.fila("x", repo="o/nucleo", regla="REGLAS-GLOBALES.md")])
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("regla de núcleo (2026-12-01T10:00:00+00:00): REGLAS-GLOBALES.md; 2 filas posteriores a ella", r.stdout)
        self.assertEqual(self.correr(a, "clases", script=nucleo).returncode, 0)

    def test_todos_una_fila_en_2_copias_del_mismo_repo_cuenta_una_vez(self):
        a = self.repo("a")
        git = ["git", "-C", str(a), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True, env=self.env)
        copia = self.tmp / "copia"
        subprocess.run([*git, "worktree", "add", "-q", str(copia), "-b", "otra"], check=True, env=self.env)
        for r in (a, copia):
            self.escribir(r, [self.fila("x", fecha="2026-12-02T10:00:00+00:00")])
        nucleo = self.nucleo_con([self.fila("x", repo="o/nucleo", regla="REGLAS-GLOBALES.md")])
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_todos_2_filas_en_un_solo_repo_con_regla_del_nucleo_anterior_cuentan_la_clase_una_vez(self):
        a = self.repo("a")
        self.escribir(a, [self.fila("x", fecha="2026-12-02T10:00:00+00:00"), self.fila("x", fecha="2026-12-03T10:00:00+00:00")])
        nucleo = self.nucleo_con([self.fila("x", repo="o/nucleo", regla="REGLA-NUCLEO")])
        r = self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(r.stdout.count("✗"), 1, r.stdout)
        self.assertNotIn("sin regla:", r.stdout.split("filas ·")[0])
        self.assertIn("1 clase candidata a una regla", r.stdout)

    def test_todos_regla_local_antigua_con_regla_del_nucleo_mas_reciente_sale_0(self):
        a = self.repo("a")
        self.escribir(a, [self.fila("x", regla="REGLA-VIEJA", fecha="2026-11-02T10:00:00+00:00"),
                          self.fila("x", fecha="2026-11-03T10:00:00+00:00"), self.fila("x", fecha="2026-11-04T10:00:00+00:00")])
        nucleo = self.nucleo_con([self.fila("x", repo="o/nucleo", regla="REGLA-NUCLEO")])
        self.assertEqual(self.correr(a, "clases", "--todos", "--raiz", str(self.tmp), script=nucleo).returncode, 0)
        # Sin --todos solo se mira el repo actual, sin el núcleo: ahí la regla local sí se repite.
        self.assertEqual(self.correr(a, "clases", script=nucleo).returncode, 1)

    def test_los_repos_salen_en_el_mismo_orden_venga_como_venga_el_disco(self):
        spec = importlib.util.spec_from_file_location("registrar_orden", REGISTRAR)
        registrar = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(registrar)
        filas = [[self.fila("x", repo=f"o/{n}")] for n in "abc"]
        derecho, reves = registrar.decidir(filas, {}), registrar.decidir(filas[::-1], {})
        self.assertEqual(derecho["x"].sin_regla_en, ("o/a", "o/b", "o/c"))
        self.assertEqual(reves, derecho)

    def nucleo_con(self, filas):
        raiz = self.tmp / "nucleo-prueba"
        (raiz / "automejora").mkdir(parents=True)
        shutil.copy(REGISTRAR, raiz / "automejora" / "registrar.py")
        if filas:
            (raiz / ".nucleo").mkdir()
            (raiz / ".nucleo" / "correcciones.jsonl").write_text(
                "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas), encoding="utf-8")
        return raiz / "automejora" / "registrar.py"


class Repartir(Base):
    def global_de_prueba(self, extra=()):
        filas = [self.fila("a", repo="o/home"), self.fila("b", repo="o/boveda", error="ñandú «raro»"),
                 self.fila("c", repo="o/nucleo", error="ñandú «copiado»"),
                 self.fila("d", repo="o/home")]
        # Una fila sin `issue`, como las 2 del archivo real: se copia tal cual.
        sin_issue = self.fila("e", repo="o/nucleo")
        del sin_issue["issue"]
        crudas = [json.dumps(f, ensure_ascii=False) for f in [*filas, sin_issue]] + list(extra)
        ruta = self.tmp / "global.jsonl"
        ruta.write_text("\n".join(crudas) + "\n", encoding="utf-8")
        return ruta, crudas

    def repartir(self, destino, ruta, *repos):
        args = ["repartir", "--desde", str(ruta), "--a", str(destino)]
        for repo in repos:
            args += ["--repo", repo]
        return self.correr(destino, *args)

    def test_copia_byte_a_byte_en_orden_y_deja_el_global_intacto(self):
        ruta, crudas = self.global_de_prueba()
        destino = self.repo("destino")
        antes = sha(ruta)
        r = self.repartir(destino, ruta, "o/home", "o/nucleo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("4 filas, 0 ya estaban", r.stdout)
        esperado = [crudas[i] for i in (0, 2, 3, 4)]
        copiado = (destino / ".nucleo" / "correcciones.jsonl").read_bytes()
        self.assertEqual(copiado, ("\n".join(esperado) + "\n").encode("utf-8"))
        self.assertEqual(sha(ruta), antes)

    def test_repetir_no_añade_ninguna_fila(self):
        ruta, _ = self.global_de_prueba()
        destino = self.repo("destino")
        self.repartir(destino, ruta, "o/home", "o/nucleo")
        copiado = sha(destino / ".nucleo" / "correcciones.jsonl")
        r = self.repartir(destino, ruta, "o/home", "o/nucleo")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0 filas, 4 ya estaban", r.stdout)
        self.assertEqual(sha(destino / ".nucleo" / "correcciones.jsonl"), copiado)

    def test_un_repo_no_arrastra_las_filas_de_otro(self):
        ruta, _ = self.global_de_prueba()
        destino = self.repo("destino")
        self.repartir(destino, ruta, "o/nucleo")
        self.assertEqual({f["repo"] for f in self.filas(destino)}, {"o/nucleo"})

    def test_conserva_filas_iguales_que_ya_estaban_repetidas_en_el_global(self):
        igual = json.dumps(self.fila("a", repo="o/home"))
        ruta, _ = self.global_de_prueba(extra=[igual, igual])
        destino = self.repo("destino")
        self.repartir(destino, ruta, "o/home")
        # La fila de `global_de_prueba` más las 2 iguales del global: 3 filas idénticas, ninguna se pierde.
        self.assertEqual(sum(1 for f in self.filas(destino) if f == json.loads(igual)), 3)
        self.assertIn("0 filas, 4 ya estaban", self.repartir(destino, ruta, "o/home").stdout)

    def test_anade_solo_las_que_faltan_en_un_destino_con_filas(self):
        ruta, crudas = self.global_de_prueba()
        destino = self.repo("destino")
        self.escribir(destino, [json.loads(crudas[0])])
        r = self.repartir(destino, ruta, "o/home")
        self.assertIn("1 filas, 1 ya estaban", r.stdout)
        self.assertEqual(len(self.filas(destino)), 2)

    def test_fila_rota_en_el_global_sale_1_y_no_copia_nada(self):
        ruta, _ = self.global_de_prueba(extra=["{roto"])
        destino = self.repo("destino")
        r = self.repartir(destino, ruta, "o/home")
        self.assertEqual(r.returncode, 1)
        self.assertIn("global.jsonl:6:", r.stderr)
        self.assertFalse((destino / ".nucleo" / "correcciones.jsonl").exists())

    def test_linea_que_no_es_objeto_sale_1(self):
        ruta, _ = self.global_de_prueba(extra=["[1, 2]"])
        self.assertEqual(self.repartir(self.repo("destino"), ruta, "o/home").returncode, 1)

    def test_el_global_no_gana_archivos_ni_cerrojo(self):
        ruta, _ = self.global_de_prueba()
        estado = self.tmp / "estado"
        estado.mkdir()
        ruta = ruta.rename(estado / "correcciones.jsonl")
        self.repartir(self.repo("destino"), ruta, "o/home")
        self.assertEqual([p.name for p in estado.iterdir()], ["correcciones.jsonl"])


class Archivos(Base):
    def test_merge_union_junta_dos_ramas_que_añaden_filas_sin_conflicto(self):
        repo = self.repo(origin=None)
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                         "commit.gpgsign=false", *a], check=True, capture_output=True, text=True, env=self.env)
        (repo / ".gitattributes").write_text(".nucleo/correcciones.jsonl merge=union\n")
        self.escribir(repo, [self.fila("base")])
        git("add", ".gitattributes", ".nucleo/correcciones.jsonl")
        git("commit", "-m", "base")
        for rama in ("uno", "dos"):
            git("switch", "-c", rama, "main")
            self.escribir(repo, [self.fila("base"), self.fila(rama)])
            git("add", ".nucleo/correcciones.jsonl")
            git("commit", "-m", rama)
        git("switch", "main")
        git("merge", "uno")
        git("merge", "dos", "-m", "juntar")
        self.assertEqual([f["clase"] for f in self.filas(repo)], ["base", "uno", "dos"])


class GitHubFalso:
    """Los repos en memoria, con las rutas de la API que usa `publicar`. Un commit es su árbol {ruta: bytes}."""

    def __init__(self, r):
        self.r, self.repos, self.escrituras = r, {}, []

    def crear(self, repo, archivos=None, privado=True):
        self.repos[repo] = {"privado": privado, "commits": {"c0": dict(archivos or {})}, "refs": {"main": "c0"}, "prs": []}
        return self.repos[repo]

    def registro(self, repo, rama="main"):
        d = self.repos[repo]
        return [json.loads(l) for l in d["commits"][d["refs"][rama]].get(self.r.REGISTRO, b"").splitlines()]

    def fusionar(self, repo):
        d = self.repos[repo]
        d["refs"]["main"] = d["refs"].pop(self.r.RAMA)
        d["prs"].clear()

    def api(self, repo, ruta="", metodo="GET", cuerpo=None, crudo=False):
        d = self.repos.get(repo)
        if d is None:
            return None
        if d.get("caido"):
            raise self.r.Fallo(f"{repo}: caído")
        if metodo != "GET":
            self.escrituras.append((metodo, repo, ruta))
        sha = f"c{len(d['commits'])}"
        match metodo, ruta.split("?")[0].split("/")[1:]:
            case "GET", []:
                return {"private": d["privado"], "full_name": repo, "default_branch": "main"}
            case "GET", ["git", "ref", "heads", *rama]:
                ref = d["refs"].get("/".join(rama))
                return ref and {"object": {"sha": ref}}
            case "GET", ["contents", *archivo]:
                return d["commits"][ruta.split("ref=")[1]].get("/".join(archivo))
            case "GET", ["git", "commits", commit]:
                return {"tree": {"sha": commit}}
            case "GET", ["pulls"]:
                return list(d["prs"])
            case "POST", ["git", "trees"]:
                d["arbol"] = d["commits"][cuerpo["base_tree"]] | {
                    x["path"]: x["content"].encode() for x in cuerpo["tree"]}
                return {"sha": "arbol"}
            case "POST", ["git", "commits"]:
                d["commits"][sha] = d["arbol"]
                return {"sha": sha}
            case "POST", ["git", "refs"]:
                d["refs"][cuerpo["ref"].removeprefix("refs/heads/")] = cuerpo["sha"]
            case "PATCH", ["git", "refs", "heads", *rama]:
                d["refs"]["/".join(rama)] = cuerpo["sha"]
            case "POST", ["pulls"]:
                d["prs"].append({"html_url": f"https://github.com/{repo}/pull/1"})
                return d["prs"][-1]
            case _:
                raise AssertionError(f"ruta sin atender: {metodo} {ruta}")
        return {}


class Publicar(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("registrar", REGISTRAR)
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)
        self.gh = GitHubFalso(self.r)
        self.r.api = self.gh.api
        self.r.poner_al_dia = lambda: ""
        self.buzon.parent.mkdir(parents=True)

    def en_buzon(self, *filas):
        self.buzon.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas), encoding="utf-8")

    def publicar(self, *args):
        self.salida, self.errores = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(self.salida), contextlib.redirect_stderr(self.errores):
            return self.r.main(["publicar", "--buzon", str(self.buzon), *args])

    def test_abre_una_pr_y_el_buzon_espera_a_que_se_fusione(self):
        vieja, nueva = self.fila("vieja"), self.fila("nueva")
        # Sin salto de línea final: la fila nueva no puede pegarse a la última.
        self.gh.crear("o/r", {self.r.REGISTRO: json.dumps(vieja).encode(), "otro.md": b"x"})
        self.en_buzon(nueva)
        self.assertEqual(self.publicar(), 0, self.errores.getvalue())
        self.assertEqual(self.gh.registro("o/r"), [vieja])
        self.assertEqual(self.gh.registro("o/r", self.r.RAMA), [vieja, nueva])
        d = self.gh.repos["o/r"]
        self.assertEqual(d["commits"][d["refs"][self.r.RAMA]]["otro.md"], b"x")
        self.assertEqual(self.pendientes(), [nueva])

        self.gh.fusionar("o/r")
        self.gh.escrituras.clear()
        self.assertEqual(self.publicar(), 0)
        self.assertEqual(self.pendientes(), [])
        self.assertEqual(self.gh.escrituras, [])

    def test_repetirla_no_escribe_nada(self):
        self.gh.crear("o/r")
        self.en_buzon(self.fila("a"))
        self.publicar()
        self.gh.escrituras.clear()
        self.assertEqual(self.publicar(), 0)
        self.assertEqual(self.gh.escrituras, [])

    def test_una_fila_nueva_entra_en_la_pr_abierta(self):
        self.gh.crear("o/r")
        self.en_buzon(self.fila("a"))
        self.publicar()
        self.en_buzon(self.fila("a"), self.fila("b"))
        self.publicar()
        self.assertEqual([f["clase"] for f in self.gh.registro("o/r", self.r.RAMA)], ["a", "b"])
        self.assertEqual(len(self.gh.repos["o/r"]["prs"]), 1)

    def test_una_fila_fusionada_sale_aunque_su_regla_haya_cambiado(self):
        fila = self.fila("a")
        self.gh.crear("o/r", {self.r.REGISTRO: json.dumps(fila | {"regla": "x", "regla_fecha": "y"}).encode() + b"\n"})
        self.en_buzon(fila)
        self.assertEqual(self.publicar(), 0)
        self.assertEqual(self.pendientes(), [])

    def test_dos_filas_iguales_se_publican_las_dos(self):
        fila = self.fila("a")
        self.gh.crear("o/r", {self.r.REGISTRO: json.dumps(fila).encode() + b"\n"})
        self.en_buzon(fila, fila)
        self.publicar()
        self.assertEqual(self.gh.registro("o/r", self.r.RAMA), [fila, fila])
        self.assertEqual(self.pendientes(), [fila])

    def test_retiene_la_regla_que_no_resuelve_y_publica_lo_demas(self):
        self.gh.crear("o/r", {"tests/test_x.py": b"def test_x(): pass\n"})
        rota = self.fila("rota") | {"regla": "tests/no_esta.py"}
        buena = self.fila("buena") | {"regla": "tests/test_x.py::test_x"}
        self.en_buzon(rota, buena)
        self.assertEqual(self.publicar(), 1)
        self.assertEqual(self.gh.registro("o/r", self.r.RAMA), [buena])
        self.assertIn("fila 1 del buzón retenida", self.errores.getvalue())
        self.assertEqual(self.pendientes(), [rota, buena])

    def test_las_filas_de_un_repo_publico_van_al_nucleo(self):
        self.gh.crear("o/r", privado=False)
        self.gh.crear(self.r.REPO_NUCLEO)
        self.en_buzon(self.fila("a"))
        self.assertEqual(self.publicar(), 0, self.errores.getvalue())
        self.assertEqual(self.gh.registro(self.r.REPO_NUCLEO, self.r.RAMA), [self.fila("a")])
        self.assertNotIn(self.r.RAMA, self.gh.repos["o/r"]["refs"])

    def test_un_repo_que_falla_no_para_a_los_demas(self):
        self.gh.crear("o/caido")["caido"] = True
        self.gh.crear("o/r")
        filas = [self.fila("a") | {"repo": "o/caido"}, self.fila("b") | {"repo": "o/no-esta"}, self.fila("c")]
        self.en_buzon(*filas)
        self.assertEqual(self.publicar(), 1)
        self.assertEqual(self.gh.registro("o/r", self.r.RAMA), [filas[2]])
        self.assertIn("o/caido", self.errores.getvalue())
        self.assertIn("o/no-esta", self.errores.getvalue())
        self.assertEqual(self.pendientes(), filas)

    def test_lo_anotado_durante_la_pasada_se_queda(self):
        fila, tardia = self.fila("a"), self.fila("tardia")
        self.gh.crear("o/r", {self.r.REGISTRO: json.dumps(fila).encode() + b"\n"})
        self.en_buzon(fila)

        def api(*args, **kw):
            self.en_buzon(fila, tardia)
            return self.gh.api(*args, **kw)
        self.r.api = api
        self.publicar()
        self.assertEqual(self.pendientes(), [tardia])

    def test_aviso_sale_0_solo_si_algo_fallo(self):
        self.gh.crear("o/r")
        self.assertEqual(self.publicar("--aviso"), 3, "sin buzón no hay nada que mirar")
        self.en_buzon(self.fila("a"))
        self.assertEqual(self.publicar("--aviso"), 3)
        self.gh.repos["o/r"]["caido"] = True
        self.assertEqual(self.publicar("--aviso"), 0)
        self.buzon.write_text("rota\n")
        self.assertEqual(self.publicar("--aviso"), 0)

    def test_api_publica_como_automatizador_sin_el_token_del_entorno(self):
        falso = self.tmp / "nucleo" / "github-app" / "bin" / "gh"
        falso.parent.mkdir(parents=True)
        falso.write_text('#!/bin/sh\nprintf \'{"rol":"%s","token":"%s"}\' "$MARIO_HOME_ROL" "$GH_TOKEN"\n')
        falso.chmod(0o755)
        spec = importlib.util.spec_from_file_location("registrar_api", REGISTRAR)
        r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(r)
        r.NUCLEO = self.tmp / "nucleo"
        with mock.patch.dict(os.environ, {"GH_TOKEN": "de-mario"}):
            self.assertEqual(r.api("o/r"), {"rol": "automatizador", "token": ""})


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
    """E08-REQ-25: un `ruff:<CÓDIGO>` resuelve, y pasa la validación al escribir, si `automejora/ruff.toml`
    deja ese código activo."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("registrar", REGISTRAR)
        self.r = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.r)
        self.nucleo = Path(tempfile.mkdtemp(prefix="registrar-"))
        self.addCleanup(shutil.rmtree, self.nucleo, ignore_errors=True)
        (self.nucleo / "automejora").mkdir()

    def ruff(self, texto):
        (self.nucleo / "automejora" / "ruff.toml").write_text(texto, encoding="utf-8")

    def juzgar(self, codigo):
        return self.r.resuelve(f"ruff:{codigo}", self.nucleo, self.nucleo)

    def test_sin_ruff_toml_lo_dice(self):
        self.assertIn("no existe `automejora/ruff.toml`", self.juzgar("F811"))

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
        ruta = repo / ".nucleo" / "correcciones.jsonl"
        antes = sha(ruta)
        self.archivo_de_prueba(repo)
        for valor, trozo in (("tests/no-esta.py", "no es un archivo"),
                             ("tests/test_x.py::NoEsta", "que `tests/test_x.py` no define"),
                             ("tests/test_x.py::Caso::test_no_esta", "que `tests/test_x.py` no define"),
                             ("ruff:F811", "no existe `automejora/ruff.toml`")):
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
        self.assertFalse(self.buzon.exists())

    def test_anotar_con_check_que_resuelve_anota(self):
        repo = self.repo()
        self.archivo_de_prueba(repo)
        r = self.anotar(repo, "hizo X", "quería Y", "una-clase", "--regla", "tests/test_x.py::Caso::test_x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pendientes()[0]["regla"], "tests/test_x.py::Caso::test_x")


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
        self.assertIn(".nucleo/correcciones.jsonl:3:", r.stderr)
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
        registro = repo / ".nucleo" / "correcciones.jsonl"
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
        registro = repo / ".nucleo" / "correcciones.jsonl"
        crudas = registro.read_text(encoding="utf-8").splitlines()
        registro.write_text(crudas[0] + "\n\n" + "\n".join(crudas[1:]) + "\n", encoding="utf-8")
        r = self.correr(repo, "checks")
        self.assertEqual(r.returncode, 1, r.stdout)
        # La rota es la línea 3 del archivo y la fila 2: sin las dos cifras, `regla 3` cambia la fila de debajo.
        self.assertIn(".nucleo/correcciones.jsonl:3:", r.stderr)
        self.assertIn("regla 2", r.stderr)
        # `--lineas` toma líneas del archivo, las del diff de la PR, y la fila sigue siendo la 2.
        solo = self.correr(repo, "checks", "--lineas", "3")
        self.assertEqual(solo.returncode, 1)
        self.assertIn(".nucleo/correcciones.jsonl:3:", solo.stderr)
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

if __name__ == "__main__":
    unittest.main()
