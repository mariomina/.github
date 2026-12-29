"""T8 y T9: la comprobación de copias de `registrar.py` y su paso en `acciones/pr`."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
COPIAS = RAIZ / "scripts" / "copias_registrar.py"
COPIAR = RAIZ / "scripts" / "copiar_registrar.py"
ACCION = RAIZ / "acciones" / "pr" / "action.yml"
CANONICO = RAIZ / "agentes" / "automejora" / "registrar.py"


def correr(*args):
    return subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.canonico = Path(tmp.name) / "canon"
        self.canonico.mkdir()
        self.copia_canonica = self.canonico / "registrar.py"
        shutil.copy(CANONICO, self.copia_canonica)

    def copiar(self):
        r = correr(COPIAR, self.repo, "--commit", "abc123")
        self.assertEqual(r.returncode, 0, r.stderr)

    def comprobar(self):
        return correr(COPIAS, "--repo", self.repo, "--canonico", self.canonico)


class Copias(Base):
    def test_t8_copia_recien_hecha_pasa(self):
        self.copiar()
        r = self.comprobar()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("al día", r.stdout)
        origen = json.loads((self.repo / ".automejora/registrar.origen").read_text())
        self.assertEqual(sorted(origen), ["commit", "sha256", "version"])
        self.assertEqual(origen["commit"], "abc123")
        self.assertEqual((self.repo / ".automejora/correcciones/.gitattributes").read_text(),
                         "correcciones.jsonl merge=union\n")

    def test_t8_sin_copia_falla(self):
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertIn("falta la copia de registrar.py", r.stdout)

    def test_t8_sin_origen_falla(self):
        self.copiar()
        (self.repo / ".automejora/registrar.origen").unlink()
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertIn("falta registrar.origen", r.stdout)

    def test_t8_origen_roto_falla(self):
        self.copiar()
        (self.repo / ".automejora/registrar.origen").write_text("no es json\n")
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertIn("registrar.origen no es el JSON", r.stdout)

    def test_t8_copia_editada_a_mano_falla(self):
        self.copiar()
        with (self.repo / ".automejora/registrar.py").open("a") as f:
            f.write("# a mano\n")
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertIn("se editó a mano", r.stdout)
        self.assertIn("::error file=.automejora/registrar.py::", r.stdout)

    def test_t8_copia_atrasada_falla_y_dice_las_dos_versiones(self):
        self.copiar()
        s = self.copia_canonica.read_text()
        self.copia_canonica.write_text(re.sub(r'^VERSION = "[^"]+"', 'VERSION = "9.9.9"', s, flags=re.M))
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertRegex(r.stdout, r"es la versión 1\.0\.0 y la canónica es la 9\.9\.9")
        self.assertIn("copiar_registrar.py", r.stdout)

    def test_t8_mismo_version_con_contenido_distinto_falla(self):
        self.copiar()
        with self.copia_canonica.open("a") as f:
            f.write("# cambio sin subir VERSION\n")
        r = self.comprobar()
        self.assertEqual(r.returncode, 1)
        self.assertIn("difiere de la canónica sin cambiar VERSION", r.stdout)

    def test_t8_volver_a_copiar_arregla_una_copia_atrasada(self):
        self.copiar()
        self.copia_canonica.write_text(self.copia_canonica.read_text().replace('VERSION = "1.0.0"', 'VERSION = "1.1.0"'))
        self.assertEqual(self.comprobar().returncode, 1)
        r = correr(COPIAR, self.repo, "--commit", "def456")
        self.assertEqual(r.returncode, 0)  # copia del canónico real: vuelve a la 1.0.0
        self.assertEqual(correr(COPIAS, "--repo", self.repo).returncode, 0)

    def test_t8_uso_incorrecto_sale_2(self):
        self.assertEqual(correr(COPIAS, "--repo").returncode, 2)
        self.assertEqual(correr(COPIAS, "--repo", self.repo, "--canonico", self.repo / "no-hay").returncode, 2)

    def test_t8_la_copia_de_este_repo_esta_al_dia_y_es_el_canonico(self):
        r = correr(COPIAS, "--repo", RAIZ)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((RAIZ / ".automejora/registrar.py").read_bytes(), CANONICO.read_bytes())

    def test_copiar_no_toca_un_gitattributes_que_ya_existe(self):
        (self.repo / ".automejora/correcciones").mkdir(parents=True)
        (self.repo / ".automejora/correcciones/.gitattributes").write_text("lo mío\n")
        self.copiar()
        self.assertEqual((self.repo / ".automejora/correcciones/.gitattributes").read_text(), "lo mío\n")


class PasoDeLaAccion(Base):
    """T9: el paso `Copia de registrar.py` de `acciones/pr` está apagado por defecto y, encendido, usa el script."""

    def paso(self):
        texto = ACCION.read_text(encoding="utf-8")
        m = re.search(r"    - name: Copia de registrar\.py\n(.*?)(?=\n    - name: )", texto, re.S)
        self.assertTrue(m, "no está el paso `Copia de registrar.py`")
        return m.group(1)

    def test_t9_el_input_esta_apagado_por_defecto(self):
        texto = ACCION.read_text(encoding="utf-8")
        m = re.search(r"\n  registrar-copia:\n(.*?)\n    default: \"(\w+)\"", texto, re.S)
        self.assertTrue(m)
        self.assertEqual(m.group(2), "false")

    def test_t9_el_paso_solo_corre_encendido_y_llama_al_script_del_repo(self):
        paso = self.paso()
        self.assertIn("inputs.registrar-copia == 'true'", paso)
        self.assertIn('scripts/copias_registrar.py" --repo .', paso)

    def ejecutar(self, repo):
        """Ejecuta el `run:` del paso con `GITHUB_ACTION_PATH` apuntando a la acción de este repo."""
        orden = re.search(r"run: (.*)", self.paso()).group(1)
        env = {"GITHUB_ACTION_PATH": str(RAIZ / "acciones" / "pr"), "PATH": "/usr/bin:/bin"}
        return subprocess.run(orden, shell=True, cwd=repo, env=env, capture_output=True, text=True,
                              executable="/bin/bash")

    def test_t9_encendido_con_copia_distinta_falla_y_con_copia_buena_pasa(self):
        self.copiar()
        copia_buena = (self.repo / ".automejora/registrar.py").read_bytes()
        # El script de la acción compara con el canónico de ESTE repo: una copia retocada ya no es la suya.
        (self.repo / ".automejora/registrar.py").write_bytes(copia_buena + b"# otra\n")
        r = self.ejecutar(self.repo)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("::error file=.automejora/registrar.py::", r.stdout)
        (self.repo / ".automejora/registrar.py").write_bytes(copia_buena)
        r = self.ejecutar(self.repo)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_t9_pr_yml_de_este_repo_enciende_el_paso(self):
        texto = (RAIZ / ".github/workflows/pr.yml").read_text(encoding="utf-8")
        self.assertRegex(texto, r'registrar-copia: "true"')


if __name__ == "__main__":
    unittest.main()
