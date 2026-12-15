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
ARCHIVOS = {"acción": ACCION, "gemelo": GEMELO}
VERSION_RUFF = "0.17.7"
ORDEN_LINT = 'uv tool run --from "ruff==$LINT_VERSION" ruff check --config "$LINT_CONFIG" .\n'
# Condición de cada paso de Python: la acción y el gemelo llevan estas mismas, palabra por palabra.
CONDICIONES = {
    "- name: Detectar lint": "${{ !cancelled() && inputs.lint == 'true' }}",
    "- uses: astral-sh/setup-uv": (
        "${{ !cancelled() && (steps.py.outputs.hay == 'true' || steps.lint.outputs.config != '') }}"
    ),
    "- name: Lint": "${{ !cancelled() && steps.lint.outputs.config != '' }}",
    "- name: Instalar": "${{ !cancelled() && steps.py.outputs.hay == 'true' }}",
    "- name: Tests": "${{ !cancelled() && steps.instalar.outcome == 'success' }}",
}


def bloque(texto, ancla):
    """Las líneas del paso que empieza por `ancla` (`- name: X` o `- uses: X`), hasta el paso siguiente."""
    lineas = texto.splitlines()
    inicio = next(
        (i for i, linea in enumerate(lineas) if linea.strip().startswith(ancla)),
        None,
    )
    if inicio is None:
        raise AssertionError(f"no hay ningún paso que empiece por {ancla!r}")
    for i in range(inicio + 1, len(lineas)):
        if lineas[i].strip().startswith(("- name:", "- uses:")):
            return lineas[inicio:i]
    return lineas[inicio:]


def clave(texto, ancla, nombre):
    """El valor de `nombre:` en ese paso; cadena vacía si el paso no lleva esa clave."""
    for linea in bloque(texto, ancla)[1:]:
        quitada = linea.strip()
        if quitada.startswith(f"{nombre}:"):
            return quitada[len(nombre) + 1 :].strip()
    return ""


def paso(texto, nombre):
    """El `run:` del paso que se llama `nombre`, sin la sangría del archivo."""
    lineas = bloque(texto, f"- name: {nombre}")
    for i, linea in enumerate(lineas):
        quitada = linea.strip()
        if quitada == "run: |":
            sangria = len(lineas[i + 1]) - len(lineas[i + 1].lstrip())
            cuerpo = []
            for siguiente in lineas[i + 1 :]:
                if siguiente.strip() and len(siguiente) - len(siguiente.lstrip()) < sangria:
                    break
                cuerpo.append(siguiente[sangria:])
            return "\n".join(cuerpo).rstrip() + "\n"
        if quitada.startswith("run: "):
            return quitada[len("run: ") :] + "\n"
    raise AssertionError(f"el paso {nombre!r} no tiene `run:`")


def detectar(carpeta, lint_config="", archivo=ACCION):
    """Corre el paso `Detectar lint` de `archivo` sobre `carpeta` y devuelve (config, salida)."""
    guion = paso(archivo.read_text(encoding="utf-8"), "Detectar lint")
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


class OrdenDeDescubrimiento(unittest.TestCase):
    """Con varias configuraciones a la vez gana `ruff.toml`, luego `.ruff.toml` y al final `pyproject.toml`.

    Se comprueba en los dos archivos: el orden es parte del contrato, no un detalle de la acción.
    """

    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp())

    def escribir(self, *nombres):
        for nombre in nombres:
            contenido = "[tool.ruff.lint]\n" if nombre == "pyproject.toml" else ""
            (self.carpeta / nombre).write_text(contenido, encoding="utf-8")

    def comprobar(self, esperado):
        for etiqueta, archivo in ARCHIVOS.items():
            with self.subTest(etiqueta):
                self.assertEqual(detectar(self.carpeta, archivo=archivo)[0], esperado)

    def test_ruff_toml_gana_al_oculto(self):
        self.escribir("ruff.toml", ".ruff.toml")
        self.comprobar("ruff.toml")

    def test_ruff_toml_gana_a_pyproject(self):
        self.escribir("ruff.toml", "pyproject.toml")
        self.comprobar("ruff.toml")

    def test_el_oculto_gana_a_pyproject(self):
        self.escribir(".ruff.toml", "pyproject.toml")
        self.comprobar(".ruff.toml")

    def test_con_las_tres_gana_ruff_toml(self):
        self.escribir("ruff.toml", ".ruff.toml", "pyproject.toml")
        self.comprobar("ruff.toml")


class OrdenDelLint(unittest.TestCase):
    """Cómo corre ruff: versión exacta, sin instalar el repo y sin esconder sus avisos."""

    def test_la_orden_de_ruff_es_exactamente_la_fijada(self):
        # Exacta, no `assertIn`: un `|| true` o un `--exit-zero` al final dejan el lint en verde siempre.
        for etiqueta, archivo in ARCHIVOS.items():
            with self.subTest(etiqueta):
                self.assertEqual(paso(archivo.read_text(encoding="utf-8"), "Lint"), ORDEN_LINT)

    def test_la_version_por_defecto_de_ruff_es_la_fijada(self):
        texto = ACCION.read_text(encoding="utf-8")
        entrada = texto.split("  lint-version:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn(f'default: "{VERSION_RUFF}"', entrada)


class CondicionesDeLosPasos(unittest.TestCase):
    """El `if:` de cada paso de Python, palabra por palabra, en la acción y en el gemelo.

    Decide si el lint corre, si corre aunque falle un paso anterior y si los tests dependen de que
    `uv sync` saliera bien: un `if:` relajado deja pasos mudos y el CI en verde sin comprobar nada.
    """

    def test_cada_paso_lleva_la_condicion_fijada(self):
        for etiqueta, archivo in ARCHIVOS.items():
            texto = archivo.read_text(encoding="utf-8")
            for ancla, esperada in CONDICIONES.items():
                with self.subTest(etiqueta, paso=ancla):
                    self.assertEqual(clave(texto, ancla, "if"), esperada)

    def test_el_paso_instalar_se_identifica_para_que_tests_dependa_de_el(self):
        for etiqueta, archivo in ARCHIVOS.items():
            with self.subTest(etiqueta):
                texto = archivo.read_text(encoding="utf-8")
                self.assertEqual(clave(texto, "- name: Instalar", "id"), "instalar")


class GemeloAlDia(unittest.TestCase):
    """`ci-python.yml` ofrece las mismas entradas y se comporta igual que la acción (E08-REQ-04)."""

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

    def test_el_gemelo_condiciona_los_pasos_igual(self):
        gemelo = GEMELO.read_text(encoding="utf-8")
        accion = ACCION.read_text(encoding="utf-8")
        for ancla in CONDICIONES:
            with self.subTest(ancla):
                self.assertEqual(clave(gemelo, ancla, "if"), clave(accion, ancla, "if"))


if __name__ == "__main__":
    unittest.main()
