"""El paso `Lint` de `acciones/pr` y de `ci-python.yml`: su puerta es la configuración de ruff.

La prueba ejecuta el mismo `run:` que corre en el CI, extraído del archivo, sobre carpetas de prueba:
así la puerta se comprueba de verdad y no por lectura. Sin red y sin PyYAML (biblioteca estándar).
Contrato: mariomina/mario-nucleo, E08 (AD-54, AD-56, contrato C3).
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ACCION = RAIZ / "acciones" / "pr" / "action.yml"
GEMELO = RAIZ / ".github" / "workflows" / "ci-python.yml"
VERSION_RUFF = "0.17.7"


def paso(texto, nombre):
    """El `run:` del paso que se llama `nombre`, sin la sangría del archivo."""
    lineas = texto.splitlines()
    inicio = next(
        (i for i, linea in enumerate(lineas) if linea.strip() == f"- name: {nombre}"),
        None,
    )
    if inicio is None:
        raise AssertionError(f"no hay ningún paso llamado {nombre!r}")
    for i in range(inicio + 1, len(lineas)):
        quitada = lineas[i].strip()
        if quitada.startswith(("- name:", "- uses:")):
            break
        if quitada.startswith("run: ") and quitada != "run: |":
            return quitada[len("run: ") :] + "\n"
        if quitada == "run: |":
            sangria = len(lineas[i + 1]) - len(lineas[i + 1].lstrip())
            cuerpo = []
            for linea in lineas[i + 1 :]:
                if linea.strip() and len(linea) - len(linea.lstrip()) < sangria:
                    break
                cuerpo.append(linea[sangria:])
            return "\n".join(cuerpo).rstrip() + "\n"
    raise AssertionError(f"el paso {nombre!r} no tiene `run:`")


def detectar(carpeta, lint_config=""):
    """Corre el paso `Detectar lint` sobre `carpeta` y devuelve (config, salida)."""
    guion = paso(ACCION.read_text(encoding="utf-8"), "Detectar lint")
    salida_github = Path(carpeta) / "github_output"
    salida_github.write_text("", encoding="utf-8")
    entorno = dict(os.environ, LINT_CONFIG=lint_config, GITHUB_OUTPUT=str(salida_github))
    hecho = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", guion],
        cwd=carpeta,
        env=entorno,
        capture_output=True,
        text=True,
        check=False,
    )
    assert hecho.returncode == 0, hecho.stderr
    config = ""
    for linea in salida_github.read_text(encoding="utf-8").splitlines():
        if linea.startswith("config="):
            config = linea[len("config=") :]
    return config, hecho.stdout


class PuertaDelLint(unittest.TestCase):
    """Qué configuración elige el paso, que es lo que decide si el lint corre."""

    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp())

    def test_un_repo_sin_configuracion_no_corre_el_lint(self):
        config, salida = detectar(self.carpeta)
        self.assertEqual(config, "")
        self.assertIn("no corre", salida)

    def test_un_pyproject_sin_tool_ruff_no_enciende_el_lint(self):
        (self.carpeta / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
        self.assertEqual(detectar(self.carpeta)[0], "")

    def test_un_ruff_toml_en_la_raiz_enciende_el_lint(self):
        (self.carpeta / "ruff.toml").write_text("", encoding="utf-8")
        self.assertEqual(detectar(self.carpeta)[0], "ruff.toml")

    def test_un_ruff_toml_oculto_en_la_raiz_enciende_el_lint(self):
        (self.carpeta / ".ruff.toml").write_text("", encoding="utf-8")
        self.assertEqual(detectar(self.carpeta)[0], ".ruff.toml")

    def test_un_tool_ruff_en_pyproject_enciende_el_lint(self):
        (self.carpeta / "pyproject.toml").write_text("[tool.ruff.lint]\n", encoding="utf-8")
        self.assertEqual(detectar(self.carpeta)[0], "pyproject.toml")

    def test_la_configuracion_fuera_de_la_raiz_se_nombra_con_lint_config(self):
        (self.carpeta / "automejora").mkdir()
        (self.carpeta / "automejora" / "ruff.toml").write_text("", encoding="utf-8")
        config, _ = detectar(self.carpeta, lint_config="automejora/ruff.toml")
        self.assertEqual(config, "automejora/ruff.toml")

    def test_lint_config_manda_sobre_lo_descubrible(self):
        (self.carpeta / "ruff.toml").write_text("", encoding="utf-8")
        (self.carpeta / "otro.toml").write_text("", encoding="utf-8")
        self.assertEqual(detectar(self.carpeta, lint_config="otro.toml")[0], "otro.toml")

    def test_un_lint_config_que_no_existe_avisa_y_no_corre_el_lint(self):
        config, salida = detectar(self.carpeta, lint_config="automejora/ruff.toml")
        self.assertEqual(config, "")
        self.assertIn("::warning::", salida)
        self.assertIn("automejora/ruff.toml", salida)


class OrdenDelLint(unittest.TestCase):
    """Cómo corre ruff: versión exacta, sin instalar el repo y sin esconder los pasos siguientes."""

    def test_ruff_corre_con_uv_tool_run_y_la_version_exacta(self):
        orden = paso(ACCION.read_text(encoding="utf-8"), "Lint")
        self.assertIn('uv tool run --from "ruff==$LINT_VERSION"', orden)
        self.assertIn('ruff check --config "$LINT_CONFIG" .', orden)
        self.assertNotIn("uv sync", orden)
        self.assertNotIn("uv run", orden)

    def test_el_paso_lint_corre_aunque_falle_el_anterior(self):
        texto = ACCION.read_text(encoding="utf-8")
        tras_el_nombre = texto.split("- name: Lint\n", 1)[1]
        condicion = tras_el_nombre.splitlines()[0]
        self.assertIn("!cancelled()", condicion)
        self.assertIn("steps.lint.outputs.config != ''", condicion)

    def test_la_version_por_defecto_de_ruff_es_la_fijada(self):
        texto = ACCION.read_text(encoding="utf-8")
        bloque = texto.split("  lint-version:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn(f'default: "{VERSION_RUFF}"', bloque)

    def test_instalar_y_tests_siguen_dependiendo_de_pyproject(self):
        texto = ACCION.read_text(encoding="utf-8")
        esperado = {"Instalar": "steps.py.outputs.hay == 'true'", "Tests": "steps.instalar.outcome == 'success'"}
        for nombre, trozo in esperado.items():
            lineas = texto.split(f"- name: {nombre}\n", 1)[1].splitlines()
            condicion = next(linea for linea in lineas if "if:" in linea)
            self.assertIn(trozo, condicion, nombre)


class GemeloAlDia(unittest.TestCase):
    """`ci-python.yml` ofrece las mismas entradas y la misma puerta que la acción (E08-REQ-04)."""

    def test_el_gemelo_trae_las_mismas_entradas(self):
        gemelo = GEMELO.read_text(encoding="utf-8")
        for entrada in ("lint:", "lint-config:", "lint-version:"):
            self.assertIn(f"      {entrada}", gemelo)
        self.assertIn(f'default: "{VERSION_RUFF}"', gemelo)

    def test_el_gemelo_detecta_la_configuracion_igual(self):
        self.assertEqual(
            paso(GEMELO.read_text(encoding="utf-8"), "Detectar lint"),
            paso(ACCION.read_text(encoding="utf-8"), "Detectar lint"),
        )

    def test_el_gemelo_corre_la_misma_orden(self):
        self.assertEqual(
            paso(GEMELO.read_text(encoding="utf-8"), "Lint"),
            paso(ACCION.read_text(encoding="utf-8"), "Lint"),
        )


if __name__ == "__main__":
    unittest.main()
