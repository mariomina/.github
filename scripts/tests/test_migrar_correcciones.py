"""T10: la migración desechable de filas de `mario-2-cerebro` al registro del repo."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MIGRAR = RAIZ / "scripts" / "migrar_correcciones.py"
DESTINO = "mariomina/mario-2-cerebro"


def fila(n, repo=DESTINO, **kw):
    return {"fecha": f"2026-12-0{n}T10:00:00+00:00", "arnes": "claude", "repo": repo, "error": f"e{n}", "correcto": f"c{n}",
            "regla": "", "clase": "x", **kw}


class Migrar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.copia = self.tmp / "cerebro"
        self.copia.mkdir()
        self.registro = self.copia / ".automejora" / "correcciones" / "correcciones.jsonl"

    def origen(self, nombre, filas, crudo=None):
        ruta = self.tmp / nombre
        ruta.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas) + (crudo or ""), encoding="utf-8")
        return ruta

    def correr(self, *origenes, aplicar=False):
        args = [sys.executable, "-I", str(MIGRAR)]
        for o in origenes:
            args += ["--desde", str(o)]
        args += ["--repo-destino", f"{DESTINO}:{self.copia}"] + (["--aplicar"] if aplicar else [])
        return subprocess.run(args, capture_output=True, text=True)

    def filas(self):
        return [json.loads(l) for l in self.registro.read_text().splitlines()] if self.registro.exists() else []

    def test_sin_aplicar_no_escribe_nada_y_cuenta(self):
        o = self.origen("global.jsonl", [fila(1), fila(2)])
        antes = o.read_bytes()
        r = self.correr(o)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("añadiría 2 filas", r.stdout)
        self.assertFalse((self.copia / ".automejora").exists())
        self.assertEqual(o.read_bytes(), antes)

    def test_aplicar_escribe_y_la_segunda_pasada_anade_cero(self):
        o = self.origen("global.jsonl", [fila(1), fila(2)])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual([f["error"] for f in self.filas()], ["e1", "e2"])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Añadidas 0 filas", r.stdout)
        self.assertEqual(len(self.filas()), 2)

    def test_una_fila_en_dos_origenes_cuenta_una_vez_y_la_regla_no_cuenta_para_la_identidad(self):
        a = self.origen("a.jsonl", [fila(1), fila(2)])
        b = self.origen("b.jsonl", [fila(1, regla="check:x", regla_fecha="2026-12-02")])
        r = self.correr(a, b, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(self.filas()), 2)

    def test_filas_iguales_repetidas_en_un_origen_se_conservan(self):
        o = self.origen("g.jsonl", [fila(1), fila(1), fila(1)])
        self.assertEqual(self.correr(o, aplicar=True).returncode, 0)
        self.assertEqual(len(self.filas()), 3)

    def test_fila_perdida_en_el_destino_sale_1(self):
        o = self.origen("g.jsonl", [fila(1), fila(2)])
        self.assertEqual(self.correr(o, aplicar=True).returncode, 0)
        # El destino pierde una fila a mano; la siguiente pasada la repone, y si no pudiera, saldría 1.
        self.registro.write_text(json.dumps(fila(1)) + "\n")
        self.assertEqual(self.correr(o, aplicar=True).returncode, 0)
        self.assertEqual(len(self.filas()), 2)
        # Un destino que no admite escritura (es un directorio) no puede cumplirse: 1 o error, nunca 0.
        self.registro.unlink()
        self.registro.mkdir()
        r = subprocess.run([sys.executable, "-I", str(MIGRAR), "--desde", str(o), "--repo-destino",
                            f"{DESTINO}:{self.copia}", "--aplicar"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_las_filas_de_los_repos_archivados_no_se_migran_y_se_cuentan(self):
        o = self.origen("g.jsonl", [fila(1), fila(2, repo="mariomina/mario-nucleo"), fila(3, repo="mariomina/mario-" + "home")])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 de repos archivados (no migradas)", r.stdout)
        self.assertEqual([f["error"] for f in self.filas()], ["e1"])

    def test_filas_de_otro_repo_son_un_error_y_no_se_pierden_en_silencio(self):
        o = self.origen("g.jsonl", [fila(1), fila(2, repo="o/otro")])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("o/otro", r.stderr)
        self.assertEqual(self.filas(), [])  # de ese origen no se migra nada

    def test_linea_rota_detiene_ese_origen_y_sale_1(self):
        malo = self.origen("malo.jsonl", [fila(1)], crudo='{"fecha": roto\n')
        bueno = self.origen("bueno.jsonl", [fila(2)])
        r = self.correr(malo, bueno, aplicar=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("malo.jsonl:2: JSON roto", r.stderr)
        self.assertEqual([f["error"] for f in self.filas()], ["e2"])

    def test_no_imprime_el_contenido_de_las_filas(self):
        o = self.origen("g.jsonl", [fila(1, error="secreto-del-error")])
        r = self.correr(o, aplicar=True)
        self.assertNotIn("secreto-del-error", r.stdout + r.stderr)

    def test_los_origenes_quedan_intactos(self):
        o = self.origen("g.jsonl", [fila(1), fila(2, repo="mariomina/mario-nucleo")])
        antes = o.read_bytes()
        self.correr(o, aplicar=True)
        self.assertEqual(o.read_bytes(), antes)

    def test_uso_incorrecto_sale_2(self):
        self.assertEqual(subprocess.run([sys.executable, "-I", str(MIGRAR)], capture_output=True, text=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
