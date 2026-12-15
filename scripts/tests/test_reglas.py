"""El paso de reglas juzga solo las filas que la PR añade al registro, y calla donde no hay registrar.py."""
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reglas  # noqa: E402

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


class Cableado(unittest.TestCase):
    def test_la_accion_tiene_el_paso_y_el_input(self):
        accion = (RAIZ / "acciones" / "pr" / "action.yml").read_text(encoding="utf-8")
        self.assertIn("  reglas:\n", accion)
        self.assertIn("- name: Reglas resolubles (filas que añade la PR)", accion)
        self.assertIn("inputs.reglas == 'true'", accion)
        self.assertIn("scripts/reglas.py", accion)


if __name__ == "__main__":
    unittest.main()
