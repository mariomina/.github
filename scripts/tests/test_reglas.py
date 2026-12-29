"""El paso de reglas juzga solo las filas que la PR añade al registro, y calla donde no hay registrar.py."""
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reglas  # noqa: E402
from test_contrato_pr import valor_por_defecto  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
# Un `registrar.py` mínimo con la misma interfaz que el del núcleo: `--help` nombra `checks`, y `checks
# --lineas` sale con 1 nombrando `archivo:línea` cuando una de esas líneas está en FALLAN.
REGISTRAR = '''\
import argparse, sys
FALLAN = {7}
p = argparse.ArgumentParser()
s = p.add_subparsers(dest="orden", required=True)
c = s.add_parser("checks")
c.add_argument("--lineas")
a = p.parse_args()
malas = [int(n) for n in (a.lineas or "").split(",") if n and int(n) in FALLAN]
for n in malas:
    print(f".nucleo/correcciones.jsonl:{n}: la `regla` nombra un check que no resuelve", file=sys.stderr)
sys.exit(1 if malas else 0)
'''
VIEJO = "import sys\nsys.exit(0)\n"  # un registrar.py anterior a la historia: sin la orden `checks`
# Un registrar.py del repo que no arranca: no es lo mismo que «no trae la orden», y el paso no puede callar.
ROTO = 'import sys\nprint("SyntaxError de mentira", file=sys.stderr)\nsys.exit(2)\n'
# Un registrar.py sin la orden `checks` que usa esa palabra en su descripción: buscarla en toda la ayuda lo
# daría por compatible y el paso saldría con 1 (`invalid choice: 'checks'`) en vez de callar.
HOMÓNIMO = '''\
import argparse
p = argparse.ArgumentParser(description="registro de correcciones; los checks se resuelven a mano")
s = p.add_subparsers(dest="orden", required=True)
s.add_parser("anotar")
p.parse_args()
'''
# Un registrar.py que apunta en un archivo lo que ve, uno por orden recibida (`--help` y `checks`): el
# entorno entero, qué `git` le sale al llamarlo por el nombre y qué casa resuelve `Path.home()`, que es lo
# que el `registrar.py` de verdad hace para juzgar una fila.
ESPÍA = '''\
import argparse, json, os, subprocess, sys
from pathlib import Path
def corre(*orden):
    try:
        return subprocess.run(orden, capture_output=True, text=True).stdout.strip()
    except OSError as error:
        return f"no se pudo: {error}"
visto = {"entorno": dict(os.environ), "git": corre("git", "--version"),
         "usuario": corre("git", "config", "--get", "user.name"), "casa": str(Path.home())}
Path(f"visto-{sys.argv[1].strip('-')}.txt").write_text(json.dumps(visto), encoding="utf-8")
p = argparse.ArgumentParser()
s = p.add_subparsers(dest="orden", required=True)
c = s.add_parser("checks")
c.add_argument("--lineas")
p.parse_args()
'''
# Un registrar.py que rechaza la fila con un motivo acentuado, como los motivos de verdad.
MOTIVO = "la `regla` apunta a una línea que no está: revísala y añádela"
ACENTUADO = f'''\
import argparse, sys
p = argparse.ArgumentParser()
s = p.add_subparsers(dest="orden", required=True)
c = s.add_parser("checks")
c.add_argument("--lineas")
a = p.parse_args()
print(f".nucleo/correcciones.jsonl:{{a.lineas}}: {MOTIVO}", file=sys.stderr)
sys.exit(1)
'''
# Lo que el paso `Reglas resolubles` puede tener en su entorno: lo que le pasa `acciones/pr`, lo que exporta
# el job que la llama y lo que pone el runner sin que nadie lo declare. Los cuatro últimos no llevan ningún
# trozo de nombre que delate una credencial, y `MI_CAJA_FUERTE` no es de ninguna familia conocida: con una
# lista de lo que pasa da igual cómo se llamen.
CREDENCIALES_DEL_PASO = {
    "GH_TOKEN": "no-debe-verse-1",
    "GH_TOKEN_ESCALA_AGENCIA": "no-debe-verse-2",
    "GITHUB_TOKEN": "no-debe-verse-3",
    "ACTIONS_RUNTIME_TOKEN": "no-debe-verse-4",
    "ACTIONS_ID_TOKEN_REQUEST_TOKEN": "no-debe-verse-5",
    "APP_PRIVATE_KEY": "no-debe-verse-6",
    "SSH_AUTH_SOCK": "no-debe-verse-7",
    "GH_PAT": "no-debe-verse-8",
    "DB_PASS": "no-debe-verse-9",
    "SSH_PASSPHRASE": "no-debe-verse-10",
    "DATABASE_URL": "no-debe-verse-11",
    "MI_CAJA_FUERTE": "no-debe-verse-12",
}
# La ayuda real de `automejora/registrar.py` de mario-nucleo en la rama `e08-s3-regla`
# (mariomina/mario-nucleo#572), que es quien produce el formato que lee el paso.
AYUDA_DEL_NÚCLEO = '''\
usage: registrar.py [-h] {anotar,regla,checks,clases,repartir} ...

Registro de correcciones de Mario, un archivo por repo: `<raíz
git>/.nucleo/correcciones.jsonl`.

positional arguments:
  {anotar,regla,checks,clases,repartir}
    anotar              añade una fila al registro del repo actual
    regla               pone la regla de la fila n
    checks              resuelve las `regla` de tipo check; sale con 1 si una
                        no resuelve
    clases              filas por clase; sale con 1 si una clase repetida no
                        tiene regla
    repartir            copia las filas de un repo del archivo global a su
                        copia

options:
  -h, --help            show this help message and exit
'''

REGISTRO_PROPIO = ".automejora/correcciones/correcciones.jsonl"


def diff(archivo, primera, *lineas):
    cuerpo = "\n".join("+" + x for x in lineas)
    return (f"diff --git a/{archivo} b/{archivo}\n--- a/{archivo}\n+++ b/{archivo}\n"
            f"@@ -0,0 +{primera},{len(lineas)} @@\n{cuerpo}\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)

    def registrar(self, fuente=REGISTRAR):
        destino = self.raiz / reglas.REGISTRAR
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(fuente, encoding="utf-8")

    def correr(self, texto):
        salida = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(texto)), redirect_stdout(salida):
            codigo = reglas.main(["reglas.py", "--diff"], raiz=self.raiz)
        return codigo, salida.getvalue()


class FilasQueAñadeLaPr(unittest.TestCase):
    def filas(self, texto):
        return reglas.filas_añadidas(reglas.hermano("consistencia").archivos_de_diff(texto))

    def test_solo_las_lineas_anadidas_del_registro(self):
        self.assertEqual(self.filas(diff(reglas.REGISTRO, 7, '{"n": 7}', '{"n": 8}')), [7, 8])

    def test_otro_archivo_no_aporta_filas(self):
        self.assertEqual(self.filas(diff("README.md", 1, "hola")), [])


class RegistroPropio(Base):
    """`.automejora/correcciones/`: sin `registrar.py`, el paso juzga el formato de las filas añadidas."""
    BUENA = {"fecha": "2026-12-28T10:00:00+00:00", "arnes": "claude", "repo": "o/r", "error": "e", "correcto": "c",
             "regla": "", "clase": "alcance", "issue": ""}

    def juzgar(self, *filas):
        return self.correr(diff(REGISTRO_PROPIO, 3, *(f if isinstance(f, str) else json.dumps(f) for f in filas)))

    def test_filas_validas(self):
        codigo, salida = self.juzgar(self.BUENA, {**self.BUENA, "quien": "x", "regla_fecha": "2026-12-28T10:00:00+00:00"},
                                     {**self.BUENA, "regla_fecha": ""})
        self.assertEqual(codigo, 0, salida)
        self.assertIn("3 filas añadidas", salida)

    def test_cada_defecto_falla_en_su_linea(self):
        sin_clase = {k: v for k, v in self.BUENA.items() if k != "clase"}
        for mala, motivo in (("{", "no es JSON"), ("[]", "no es un objeto"), ("", "no es JSON"),
                             (sin_clase, "faltan campos: clase"), ({**self.BUENA, "otro": "x"}, "no son del registro: otro"),
                             ({**self.BUENA, "issue": 7}, "no son texto: issue"), ({**self.BUENA, "clase": " "}, "vacíos: clase"),
                             ({**self.BUENA, "fecha": "ayer"}, "`fecha` no es"), ({**self.BUENA, "fecha": ""}, "`fecha` no es"),
                             ({**self.BUENA, "fecha": "2026-12-28"}, "`fecha` no es"),
                             ({**self.BUENA, "regla_fecha": "hoy"}, "`regla_fecha` no es")):
            with self.subTest(motivo):
                codigo, salida = self.juzgar(self.BUENA, mala)
                self.assertEqual(codigo, 1)
                self.assertIn(f"::error file={REGISTRO_PROPIO},line=4::Reglas: ", salida)
                self.assertIn(motivo, salida)

    def test_el_registro_vale_con_otro_nombre_de_carpeta(self):
        for archivo, codigo in ((".otra/correcciones/correcciones.jsonl", 1),
                                ("visible/correcciones/correcciones.jsonl", 0),
                                (".otra/sub/correcciones/correcciones.jsonl", 0),
                                ("sub/.otra/correcciones/correcciones.jsonl", 0),
                                (".otra/correcciones/correcciones.jsonl.bak", 0)):
            with self.subTest(archivo):
                self.assertEqual(self.correr(diff(archivo, 1, "{"))[0], codigo)

    def test_una_fila_mala_en_una_carpeta_no_la_tapa_la_otra(self):
        buena = diff(REGISTRO_PROPIO, 1, json.dumps(self.BUENA))
        self.assertEqual(self.correr(diff(".otra/correcciones/correcciones.jsonl", 1, "{") + buena)[0], 1)

    def test_un_registro_no_tapa_el_fallo_del_otro(self):
        self.registrar()
        mala = diff(REGISTRO_PROPIO, 1, "{")
        self.assertEqual(self.correr(mala + diff(reglas.REGISTRO, 2, "{}"))[0], 1)
        buena = diff(REGISTRO_PROPIO, 1, json.dumps(self.BUENA))
        self.assertEqual(self.correr(buena + diff(reglas.REGISTRO, 7, "{}"))[0], 1)
        self.assertEqual(self.correr(buena + diff(reglas.REGISTRO, 2, "{}"))[0], 0)

    def test_sin_checks_que_correr_no_tapa_el_fallo_del_registro_propio(self):
        """Filas en los dos registros y un repo sin `registrar.py`, o con uno que no trae `checks`."""
        vieja = diff(reglas.REGISTRO, 2, "{}")
        for preparar in (lambda: None, lambda: self.registrar(VIEJO)):
            preparar()
            self.assertEqual(self.correr(diff(REGISTRO_PROPIO, 1, "{") + vieja)[0], 1)
            self.assertEqual(self.correr(diff(REGISTRO_PROPIO, 1, json.dumps(self.BUENA)) + vieja)[0], 0)


class SinNadaQueJuzgar(Base):
    def test_una_pr_que_no_toca_el_registro_pasa(self):
        self.registrar()
        codigo, salida = self.correr(diff("README.md", 1, "hola"))
        self.assertEqual(codigo, 0)
        self.assertIn("no añade filas", salida)

    def test_un_repo_sin_registrar_py_pasa(self):
        codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 0)
        self.assertIn(reglas.REGISTRAR, salida)

    def test_un_registrar_py_sin_la_orden_checks_pasa(self):
        self.registrar(VIEJO)
        codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 0)
        self.assertIn("`checks`", salida)

    def test_un_registrar_py_que_solo_nombra_checks_en_su_descripcion_pasa(self):
        """La orden se busca en la lista de órdenes de argparse, no en toda la ayuda."""
        self.registrar(HOMÓNIMO)
        codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 0)
        self.assertIn("no trae la orden", salida)


class ÓrdenesDeLaAyuda(unittest.TestCase):
    def test_las_ordenes_salen_de_la_ayuda_real_del_nucleo(self):
        self.assertEqual(reglas.ordenes(AYUDA_DEL_NÚCLEO),
                         {"anotar", "regla", "checks", "clases", "repartir"})


class SoloLoQueNecesita(Base):
    """`registrar.py` es código de la PR y juzga filas sin autenticarse: recibe solo lo que necesita.

    Lo que sale del entorno del paso es lo que está en la lista, se llame como se llame lo demás, y cada
    una de las dos que pasan tiene aquí la prueba de para qué le sirve al hijo. No aísla al hijo
    (`/proc/<ppid>/environ` sigue ahí): eso está escrito junto a `entorno_minimo`.
    """

    def visto(self, archivo, **del_paso):
        self.registrar(ESPÍA)
        entorno = dict(CREDENCIALES_DEL_PASO, GITHUB_REPOSITORY="mariomina/.github", **del_paso)
        with mock.patch.dict(os.environ, entorno):
            self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        return json.loads((self.raiz / archivo).read_text(encoding="utf-8"))

    def carpeta(self):
        """Una carpeta temporal fuera del checkout, para el `git` de mentira o para el `HOME` del hijo."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_no_ve_nada_del_paso_cuando_se_le_pregunta_por_la_orden(self):
        entorno = self.visto("visto-help.txt")["entorno"]
        self.assertNotIn("no-debe-verse", repr(entorno))
        self.assertNotIn("GITHUB_REPOSITORY", entorno)
        self.assertIn("PATH", entorno)

    def test_no_ve_nada_del_paso_cuando_juzga_las_filas(self):
        entorno = self.visto("visto-checks.txt")["entorno"]
        self.assertNotIn("no-debe-verse", repr(entorno))
        self.assertNotIn("GITHUB_REPOSITORY", entorno)
        self.assertIn("PATH", entorno)

    def test_solo_pasan_las_variables_de_la_lista(self):
        """Lo que git y `registrar.py` necesitan pasa; la configuración de git por entorno y el resto, no."""
        entorno = dict(CREDENCIALES_DEL_PASO, PATH="/usr/bin", HOME="/home/runner", LANG="C.UTF-8",
                       LC_ALL="C.UTF-8", GITHUB_REPOSITORY="mariomina/.github", GIT_CONFIG_COUNT="1",
                       GIT_CONFIG_KEY_0="user.name", GIT_CONFIG_VALUE_0="Mario")
        self.assertEqual(reglas.entorno_minimo(entorno), {"PATH": "/usr/bin", "HOME": "/home/runner"})

    def test_el_path_que_recibe_decide_que_git_corre(self):
        """Para qué le sirve `PATH`: `registrar.py` llama a `git` por el nombre y lo busca en el que recibe."""
        bin_falso = self.carpeta()
        (bin_falso / "git").write_text("#!/bin/sh\necho 'git de mentira'\n", encoding="utf-8")
        (bin_falso / "git").chmod(0o755)
        self.assertEqual(self.visto("visto-checks.txt", PATH=str(bin_falso))["git"], "git de mentira")

    def test_el_home_que_recibe_decide_su_casa_y_la_configuracion_global_de_git(self):
        """Para qué le sirve `HOME`: `registrar.py` resuelve `Path.home()` y git lee de ahí su global."""
        casa = self.carpeta()
        (casa / ".gitconfig").write_text("[user]\n\tname = Desde el HOME del paso\n", encoding="utf-8")
        visto = self.visto("visto-checks.txt", HOME=str(casa))
        self.assertEqual(visto["casa"], str(casa))
        self.assertEqual(visto["usuario"], "Desde el HOME del paso")

    def test_el_motivo_acentuado_del_hijo_llega_entero_sin_lang_ni_lc_all(self):
        """Por qué `LANG` y `LC_ALL` no hacen falta: el hijo sigue escribiendo en UTF-8 (PEP 538 y 540)."""
        self.registrar(ACENTUADO)
        with mock.patch.dict(os.environ, dict(CREDENCIALES_DEL_PASO, LANG="C.UTF-8", LC_ALL="C.UTF-8")):
            codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 1)
        self.assertIn(MOTIVO, salida)


class RegistrarRoto(Base):
    def test_un_registrar_py_que_no_arranca_falla_y_muestra_su_stderr(self):
        """Lo que no se ha podido juzgar no pasa por bueno: `--help` con código != 0 es un fallo del paso."""
        self.registrar(ROTO)
        codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 1)
        self.assertIn("::error", salida)
        self.assertIn("SyntaxError de mentira", salida)
        self.assertNotIn("no trae la orden", salida)


class Juicio(Base):
    def test_una_fila_con_check_roto_falla_nombrando_archivo_y_linea(self):
        self.registrar()
        codigo, salida = self.correr(diff(reglas.REGISTRO, 7, '{"n": 7}'))
        self.assertEqual(codigo, 1)
        self.assertIn(f"::error file={reglas.REGISTRO},line=7::", salida)

    def test_una_fila_rota_que_la_pr_no_anade_no_cuenta(self):
        """La fila 7 está rota en el registro, pero la PR solo añade la 8: el paso pasa (E08-REQ-27)."""
        self.registrar()
        codigo, _ = self.correr(diff(reglas.REGISTRO, 8, '{"n": 8}'))
        self.assertEqual(codigo, 0)

    def test_registrar_py_corre_en_la_raiz_del_repo_con_las_lineas_de_la_pr(self):
        self.registrar()
        visto = {}

        def espia(orden, **kw):
            visto.setdefault("ordenes", []).append((orden, kw.get("cwd")))
            return subprocess.run(orden, **kw)

        with mock.patch.object(sys, "stdin", io.StringIO(diff(reglas.REGISTRO, 7, '{"n": 7}'))), redirect_stdout(io.StringIO()):
            reglas.main(["reglas.py", "--diff"], raiz=self.raiz, ejecutar=espia)
        orden, cwd = visto["ordenes"][-1]
        self.assertEqual(cwd, self.raiz)
        self.assertEqual(orden[-3:], ["checks", "--lineas", "7"])


class ArchivosSinPatch(Base):
    """La API no da `patch` de un binario ni de un archivo enorme: el paso lo avisa en vez de callar."""

    def correr_pr(self, items):
        secretos = reglas.hermano("secretos")
        falso = types.SimpleNamespace(añadidas=secretos.añadidas, archivos_de_la_pr=lambda pr: items)
        salida = io.StringIO()
        with mock.patch.object(reglas, "hermano", lambda nombre: falso), redirect_stdout(salida):
            codigo = reglas.main(["reglas.py", "7"], raiz=self.raiz)
        return codigo, salida.getvalue()

    def test_avisa_cuando_la_api_no_trae_el_patch(self):
        self.registrar()
        codigo, salida = self.correr_pr([{"status": "modified", "filename": reglas.REGISTRO}])
        self.assertEqual(codigo, 0)
        self.assertIn("::warning::1 archivos sin patch", salida)

    def test_con_el_patch_de_todos_los_archivos_no_avisa(self):
        self.registrar()
        item = {"status": "modified", "filename": reglas.REGISTRO, "patch": '@@ -0,0 +7,1 @@\n+{"n": 7}'}
        codigo, salida = self.correr_pr([item])
        self.assertEqual(codigo, 1)
        self.assertNotIn("::warning::", salida)


class Cableado(unittest.TestCase):
    def accion(self):
        return (RAIZ / "acciones" / "pr" / "action.yml").read_text(encoding="utf-8")

    def test_la_accion_tiene_el_paso_y_el_input(self):
        accion = self.accion()
        self.assertIn("  reglas:\n", accion)
        self.assertIn("- name: Reglas resolubles (filas que añade la PR)", accion)
        self.assertIn("inputs.reglas == 'true'", accion)
        self.assertIn("scripts/reglas.py", accion)

    def test_el_paso_viene_encendido_por_defecto(self):
        """Un repo que no nombra la entrada `reglas` tiene el paso: el valor por defecto es `true`."""
        self.assertEqual(valor_por_defecto(self.accion(), "reglas"), "true")


if __name__ == "__main__":
    unittest.main()
