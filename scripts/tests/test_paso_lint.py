"""El paso `Lint` de `acciones/pr` y de `ci-python.yml`: su puerta es la configuración de ruff.

Dos clases de prueba, no una por defecto conocido:

1. `PasosDelContrato` y `EntradasDelContrato` comparan **enteros** los 6 pasos que esta PR fija y **todas**
   las entradas con su valor por defecto, en los dos archivos, contra la tabla escrita aquí abajo. Enteros
   quiere decir todas sus claves y ninguna más: así un `continue-on-error: true`, un `id:` perdido o un `env:`
   mal conectado fallan sin que nadie tenga que acordarse de escribirles una prueba. Lo que el gemelo hace
   distinto a propósito está en `DIFERENCIAS`, con su motivo; cualquier otra diferencia es un fallo.
2. `PuertaDelLint` y `OrdenDeDescubrimiento` ejecutan el `run:` de verdad, el mismo que corre en el CI,
   sobre carpetas de prueba: la puerta se comprueba corriéndola, no leyéndola.

Sin red y sin PyYAML (biblioteca estándar). Contrato: mariomina/mario-nucleo, E08 (AD-54, AD-56, contrato C3).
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

DETECTAR_PYTHON = (
    'if [ -f pyproject.toml ]; then echo "hay=true" >> "$GITHUB_OUTPUT";'
    ' else echo "hay=false" >> "$GITHUB_OUTPUT"; fi\n'
)
DETECTAR_LINT = r"""config="$LINT_CONFIG"
if [ -n "$config" ]; then
  if [ ! -f "$config" ]; then
    echo "::warning::lint-config apunta a $config, que no existe: el paso Lint no corre"
    config=""
  fi
else
  for c in ruff.toml .ruff.toml; do
    if [ -f "$c" ]; then config="$c"; break; fi
  done
  if [ -z "$config" ] && [ -f pyproject.toml ] && grep -q '^\[tool\.ruff' pyproject.toml; then
    config="pyproject.toml"
  fi
fi
if [ -z "$config" ]; then echo "Sin configuración de ruff: el paso Lint no corre"; fi
echo "config=$config" >> "$GITHUB_OUTPUT"
"""
ORDEN_LINT = 'uv tool run --from "ruff==$LINT_VERSION" ruff check --config "$LINT_CONFIG" .\n'
INSTALAR = (
    "if [ -f uv.lock ]; then uv sync --locked --all-extras --dev;"
    " else uv sync --all-extras --dev; fi\n"
)
TESTS = """if [ ! -d tests ]; then echo "Sin carpeta tests/"; exit 0; fi
# Usa la versión de pytest del proyecto si la declara; si no, la fijada aquí
rc=0; if [ -x .venv/bin/pytest ]; then uv run pytest -q || rc=$?; else uv run --with pytest==9.2.0 pytest -q || rc=$?; fi
# 5 = no se recogió ningún test (repo recién creado)
if [ "$rc" -eq 5 ]; then echo "Sin tests todavía"; exit 0; fi
exit "$rc"
"""

# Los 6 pasos que esta PR fija, enteros y en este orden. Cada paso es todas sus claves y ninguna más.
PASOS = {
    "Detectar Python": {
        "name": "Detectar Python",
        "id": "py",
        "if": "${{ !cancelled() && inputs.python == 'true' }}",
        "shell": "bash",
        "run": DETECTAR_PYTHON,
    },
    "Detectar lint": {
        "name": "Detectar lint",
        "id": "lint",
        "if": "${{ !cancelled() && inputs.lint == 'true' }}",
        "shell": "bash",
        "env": {"LINT_CONFIG": "${{ inputs.lint-config }}"},
        "run": DETECTAR_LINT,
    },
    # Va después de `Detectar lint` a propósito: lee su salida para decidir si hace falta `uv`.
    "astral-sh/setup-uv": {
        "uses": "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2",
        "if": "${{ !cancelled() && (steps.py.outputs.hay == 'true' || steps.lint.outputs.config != '') }}",
        "with": {"python-version": "${{ inputs.python-version }}"},
    },
    "Lint": {
        "name": "Lint",
        "if": "${{ !cancelled() && steps.lint.outputs.config != '' }}",
        "shell": "bash",
        "env": {
            "LINT_CONFIG": "${{ steps.lint.outputs.config }}",
            "LINT_VERSION": "${{ inputs.lint-version }}",
        },
        "run": ORDEN_LINT,
    },
    "Instalar": {
        "name": "Instalar",
        "id": "instalar",
        "if": "${{ !cancelled() && steps.py.outputs.hay == 'true' }}",
        "shell": "bash",
        "run": INSTALAR,
    },
    "Tests": {
        "name": "Tests",
        "if": "${{ !cancelled() && steps.instalar.outcome == 'success' }}",
        "shell": "bash",
        "run": TESTS,
    },
}

# Lo único que el gemelo hace distinto, cada cosa con su motivo. `None` = esa clave no existe en el gemelo.
# Fuera de esta lista, los dos archivos son iguales paso a paso: lo demás que difiera es un fallo.
# Solo una acción compuesta obliga a declarar `shell:` en cada paso; un paso de workflow usa el shell por
# defecto del runner, que en ubuntu-latest es bash:
# https://docs.github.com/en/actions/reference/workflows-and-actions/metadata-syntax#runsstepsshell
SIN_SHELL = {(nombre, "shell"): None for nombre in PASOS if "shell" in PASOS[nombre]}
DIFERENCIAS = {
    "gemelo": {
        # El gemelo no tiene la entrada `python`: el workflow entero es el CI de Python, así que no hay
        # interruptor que mirar y la condición se queda en `!cancelled()`.
        ("Detectar Python", "if"): "${{ !cancelled() }}",
        **SIN_SHELL,
    },
}

# Todas las entradas de la acción con su valor por defecto, tal como están escritas.
ENTRADAS = {
    "token": "${{ github.token }}",
    "titulo": '"true"',
    "contrato": '"true"',
    "contrato-exentos": '"dependabot[bot]"',
    "contrato-ramas-exentas": '"release-please--branches--"',
    "consistencia": '"true"',
    "citas": '"true"',
    "agents-md": '"true"',
    "secretos": '"true"',
    "reglas": '"true"',
    "registrar-copia": '"false"',
    "python": '"true"',
    "python-version": '"3.12"',
    "lint": '"true"',
    "lint-config": '""',
    "lint-version": f'"{VERSION_RUFF}"',
}
# El gemelo solo declara las entradas de los pasos que copia: título, contrato, consistencia, AGENTS.md y
# secretos no son suyos, y `python` tampoco (todo el workflow es el CI de Python).
ENTRADAS_DEL_GEMELO = ("python-version", "lint", "lint-config", "lint-version")


def sangria_de(linea):
    return len(linea) - len(linea.lstrip())


def utiles(lineas):
    """Las líneas con contenido que no son un comentario a la sangría del bloque."""
    con_texto = [l for l in lineas if l.strip()]
    if not con_texto:
        return []
    minima = min(sangria_de(l) for l in con_texto)
    return [l for l in con_texto if sangria_de(l) > minima or not l.strip().startswith("#")]


def texto_del_bloque(lineas):
    """El cuerpo de un `clave: |`, sin la sangría del archivo y con un salto de línea al final."""
    minima = min(sangria_de(l) for l in lineas if l.strip())
    return "\n".join(l[minima:] if l.strip() else "" for l in lineas).rstrip() + "\n"


def mapa(lineas):
    """Un bloque `clave: valor` como diccionario, con los bloques anidados dentro."""
    con_texto = [l for l in lineas if l.strip()]
    if not con_texto:
        return {}
    sangria = min(sangria_de(l) for l in con_texto)
    leido = {}
    i = 0
    while i < len(lineas):
        linea = lineas[i]
        if not linea.strip() or sangria_de(linea) > sangria or linea.strip().startswith("#"):
            i += 1
            continue
        nombre, _, valor = linea.strip().partition(":")
        valor = valor.strip()
        j = i + 1
        while j < len(lineas) and (not lineas[j].strip() or sangria_de(lineas[j]) > sangria):
            j += 1
        cuerpo = lineas[i + 1 : j]
        primera = next(iter(utiles(cuerpo)), "")
        if valor == "|":
            leido[nombre] = texto_del_bloque(cuerpo)
        elif valor:
            leido[nombre] = valor
        elif primera.strip().startswith("- "):
            leido[nombre] = lista(cuerpo)
        else:
            leido[nombre] = mapa(cuerpo)
        i = j
    return leido


def lista(lineas):
    """Los elementos de una lista de mapas (los pasos), en orden."""
    sangria = min(sangria_de(l) for l in utiles(lineas))
    elementos, actual = [], None
    for linea in lineas:
        if linea.strip().startswith("- ") and sangria_de(linea) == sangria:
            actual = [" " * (sangria + 2) + linea.strip()[2:]]
            elementos.append(actual)
        elif actual is None or (linea.strip() and sangria_de(linea) <= sangria):
            continue  # comentarios entre elementos o antes del primero
        else:
            actual.append(linea)
    return [mapa(e) for e in elementos]


def documento(archivo):
    return mapa(archivo.read_text(encoding="utf-8").splitlines())


def pasos(archivo):
    """Los pasos del archivo, `{nombre: {clave: valor}}`, en el orden en que corren."""
    doc = documento(archivo)
    crudos = doc["runs"]["steps"] if "runs" in doc else doc["jobs"]["ci"]["steps"]
    leidos = {}
    for crudo in crudos:
        nombre = crudo.get("name") or crudo["uses"].split("@", 1)[0]
        if "run" in crudo and not crudo["run"].endswith("\n"):
            crudo["run"] += "\n"  # un `run:` de una línea cuenta igual que uno de bloque
        leidos[nombre] = crudo
    return leidos


def entradas(archivo):
    """Las entradas del archivo con su valor por defecto; cadena vacía si no declara ninguno."""
    doc = documento(archivo)
    crudas = doc["inputs"] if "inputs" in doc else doc["on"]["workflow_call"]["inputs"]
    return {nombre: cuerpo.get("default", "") for nombre, cuerpo in crudas.items()}


def esperado(etiqueta, nombre):
    """El paso `nombre` tal como tiene que estar escrito en ese archivo, diferencias legítimas incluidas."""
    paso = dict(PASOS[nombre])
    for (de_paso, clave), valor in DIFERENCIAS.get(etiqueta, {}).items():
        if de_paso != nombre:
            continue
        if valor is None:
            paso.pop(clave, None)
        else:
            paso[clave] = valor
    return paso


def detectar(carpeta, lint_config="", archivo=ACCION):
    """Corre el paso `Detectar lint` de `archivo` sobre `carpeta` y devuelve (config, salida)."""
    guion = pasos(archivo)["Detectar lint"]["run"]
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


class PasosDelContrato(unittest.TestCase):
    """Los 6 pasos, enteros, en los dos archivos (E08-REQ-04)."""

    def test_cada_paso_es_exactamente_el_del_contrato(self):
        for etiqueta, archivo in ARCHIVOS.items():
            leidos = pasos(archivo)
            for nombre in PASOS:
                with self.subTest(etiqueta, paso=nombre):
                    self.assertIn(nombre, leidos, f"{archivo.name} no tiene el paso {nombre!r}")
                    self.assertEqual(leidos[nombre], esperado(etiqueta, nombre))

    def test_los_pasos_corren_en_este_orden(self):
        # `Lint` lee la salida de `Detectar lint` y `Tests` la de `Instalar`: un paso adelantado las lee vacías.
        for etiqueta, archivo in ARCHIVOS.items():
            with self.subTest(etiqueta):
                leidos = [n for n in pasos(archivo) if n in PASOS]
                self.assertEqual(leidos, list(PASOS))


class EntradasDelContrato(unittest.TestCase):
    """Las entradas y sus valores por defecto, en los dos archivos."""

    def test_la_accion_declara_estas_entradas_con_estos_valores_por_defecto(self):
        self.assertEqual(entradas(ACCION), ENTRADAS)

    def test_el_gemelo_declara_las_entradas_de_los_pasos_que_copia(self):
        self.assertEqual(entradas(GEMELO), {n: ENTRADAS[n] for n in ENTRADAS_DEL_GEMELO})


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

    Se corre de verdad en los dos archivos: el orden es parte del contrato, no un detalle de la acción.
    """

    def setUp(self):
        self.carpeta = Path(tempfile.mkdtemp())

    def escribir(self, *nombres):
        for nombre in nombres:
            contenido = "[tool.ruff.lint]\n" if nombre == "pyproject.toml" else ""
            (self.carpeta / nombre).write_text(contenido, encoding="utf-8")

    def comprobar(self, esperada):
        for etiqueta, archivo in ARCHIVOS.items():
            with self.subTest(etiqueta):
                self.assertEqual(detectar(self.carpeta, archivo=archivo)[0], esperada)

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


if __name__ == "__main__":
    unittest.main()
