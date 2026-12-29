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


NUCLEO = "mariomina/mario-nucleo"
ANTIGUO = "mariomina/mario-" + "home"


def fila(n, repo=DESTINO, fecha=None, **kw):
    return {"fecha": fecha or f"2026-12-0{n}T10:00:00+00:00", "arnes": "claude", "repo": repo, "error": f"e{n}", "correcto": f"c{n}",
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

    def correr(self, *origenes, aplicar=False, hoy="2026-12-29"):
        args = [sys.executable, "-I", str(MIGRAR), "--hoy", hoy]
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

    def tabla(self, r):
        """`{clase: (última, del repo, de archivados, archivadas)}` de la tabla que imprime el script."""
        filas = [l.split(" | ") for l in r.stdout.splitlines() if l.count(" | ") == 4][1:]
        return {f[0]: (f[1], *map(int, f[2:])) for f in filas}

    def test_t10_de_los_repos_archivados_solo_migran_las_clases_que_siguen_recayendo(self):
        viejo = "2026-01-05T10:00:00+00:00"
        o = self.origen("g.jsonl", [
            fila(1, clase="propia"),
            fila(2, repo=NUCLEO, fecha=viejo, clase="recae", error="n1"),  # archivada, pero su clase recayó hace 3 días
            fila(3, repo=ANTIGUO, fecha=viejo, clase="recae", error="n2"),
            fila(4, repo=DESTINO, fecha="2026-12-26T10:00:00+00:00", clase="recae", error="d1"),
            fila(5, repo=NUCLEO, fecha=viejo, clase="cerrada", error="n3"),  # sin fila en 90 días: queda archivada
            fila(6, repo=ANTIGUO, fecha="2026-02-01T10:00:00+00:00", clase="cerrada", error="n4"),
        ])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(f["error"] for f in self.filas()), ["d1", "e1", "n1", "n2"])
        self.assertEqual({f["repo"] for f in self.filas() if f["error"] in ("n1", "n2")}, {NUCLEO, ANTIGUO},
                         "las filas de archivados conservan su repo original")
        self.assertEqual(self.tabla(r), {"propia": ("2026-12-01", 1, 0, 0), "recae": ("2026-12-26", 1, 2, 0),
                                         "cerrada": ("2026-02-01", 0, 0, 2)})
        self.assertIn("2 de repos archivados con clase que sigue recayendo (se migran), 2 de repos archivados sin recaída "
                      "en 90 días (archivadas)", r.stdout)

    def test_t10_el_limite_de_90_dias_cuenta_desde_hoy(self):
        o = self.origen("g.jsonl", [fila(1, repo=NUCLEO, fecha="2026-09-30T00:00:00+00:00", clase="borde", error="n1")])
        self.assertEqual(self.correr(o, aplicar=True, hoy="2026-12-29").returncode, 0)  # 90 días justos: recae
        self.assertEqual(len(self.filas()), 1)
        self.registro.unlink()
        self.assertEqual(self.correr(o, aplicar=True, hoy="2026-12-30").returncode, 0)  # 91 días: archivada
        self.assertEqual(self.filas(), [])

    def test_t10_la_recaida_la_puede_dar_una_fila_de_cualquier_origen(self):
        viejo = fila(1, repo=NUCLEO, fecha="2026-01-05T10:00:00+00:00", clase="c", error="n1")
        a, b = self.origen("a.jsonl", [viejo]), self.origen("b.jsonl", [fila(2, clase="c")])
        self.assertEqual(self.correr(a, aplicar=True).returncode, 0)
        self.assertEqual(self.filas(), [])  # a solas, su clase no recae
        self.assertEqual(self.correr(a, b, aplicar=True).returncode, 0)
        self.assertEqual(sorted(f["error"] for f in self.filas()), ["e2", "n1"])
        self.assertIn("Añadidas 0 filas", self.correr(a, b, aplicar=True).stdout)  # idempotente

    def test_t10_fila_archivada_sin_fecha_valida_se_cuenta_aparte_y_no_se_migra(self):
        o = self.origen("g.jsonl", [fila(1, repo=NUCLEO, fecha="ayer", clase="c")])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 sin fecha válida", r.stdout)
        self.assertEqual(self.filas(), [])

    def test_las_filas_de_los_repos_archivados_no_se_migran_si_su_clase_no_recae(self):
        viejo = "2026-01-05T10:00:00+00:00"
        o = self.origen("g.jsonl", [fila(1, clase="a"), fila(2, repo=NUCLEO, fecha=viejo, clase="b"),
                                    fila(3, repo=ANTIGUO, fecha=viejo, clase="b")])
        r = self.correr(o, aplicar=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 de repos archivados sin recaída en 90 días (archivadas)", r.stdout)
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
        o = self.origen("g.jsonl", [fila(1), fila(2, repo=NUCLEO)])
        antes = o.read_bytes()
        self.correr(o, aplicar=True)
        self.assertEqual(o.read_bytes(), antes)

    def test_uso_incorrecto_sale_2(self):
        self.assertEqual(subprocess.run([sys.executable, "-I", str(MIGRAR)], capture_output=True, text=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
