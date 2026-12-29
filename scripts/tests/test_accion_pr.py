"""Los dos textos que anuncian `acciones/pr` nombran todos sus pasos.

Un paso que no se nombra donde se anuncia la acción es un paso que nadie sabe que corre: así entraron en
`main` la consistencia, los secretos, las reglas resolubles y las marcas de conflicto. La lista de la que
parte el test son los pasos de `runs.steps` del `action.yml`, no sus entradas de `inputs:`: hay pasos sin
entrada propia (`Sin marcas de conflicto` se enciende con `python`) y una entrada no dice cuántos pasos
enciende. Cada paso está aquí con la palabra que los dos textos deben traer, o en la lista corta de pasos
de preparación, que no se anuncian porque no comprueban nada. Un paso nuevo que no esté en ninguna de las
dos hace fallar el test, y con palabra lo hace fallar hasta que los dos textos la traen.
`pasos()` cuenta elementos de la lista y no reconoce formas de paso una a una: el que empieza por `run:`,
`shell:`, `if:` o `id:` cuenta igual, y el que no trae `name` ni `uses` sale por su primera línea, que no
está en ninguna de las dos listas. Sin PyYAML, que `AGENTS.md` no permite en los scripts ni en los tests;
donde esté instalado, `ElMismoRecuentoQuePyYAML` contrasta el recuento con él.
"""
import re
import unittest
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

RAIZ = Path(__file__).resolve().parents[2]
ACCION = RAIZ / "acciones" / "pr" / "action.yml"
# Paso de `runs.steps` → la palabra con la que lo nombran los dos textos. Varios pasos pueden compartir
# palabra cuando los dos textos los anuncian juntos: `Detectar Python` y `Tests` son el CI de Python del repo
# que llama, y `Detectar lint` y `Lint` son el lint con ruff, que se enciende o no según la configuración.
PASOS = {
    "Título convencional": "título convencional",
    "Contrato de PR (Why, What changed, Verification)": "contrato de PR",
    "Consistencia (nombres viejos y rutas)": "consistencia",
    "Citas (enlace al punto exacto)": "citas",
    "AGENTS.md (filtro global, modo repo)": "AGENTS.md",
    "Secretos (gitleaks, líneas que añade la PR)": "secretos",
    "Reglas resolubles (filas que añade la PR)": "reglas resolubles",
    "Copia de registrar.py": "copia de registrar.py",
    "Sin marcas de conflicto": "marcas de conflicto",
    "Detectar Python": "Python",
    "Detectar lint": "ruff",
    "Lint": "ruff",
    "Tests": "Python",
}
# Pasos que no comprueban nada: montan lo que el siguiente necesita. El de `setup-uv` no lleva `name`, así
# que va por su `uses:`; otro paso sin nombre hace fallar el test hasta que se decide dónde va.
PREPARACIÓN = {"Instalar", "astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951"}
# Dónde empieza el texto que anuncia los pasos en cada archivo.
TEXTOS = {
    ".github/workflows/pr.yml": "# El job `pr` llama a la acción `acciones/pr`",
    "README.md": "| `acciones/pr/` |",
}
RE_CLAVE = re.compile(r"(?P<clave>[\w.-]+): ?(?P<valor>.*)")
# Lo que abre un escalar de varias líneas (`run: |`): su cuerpo es texto, y ahí un `- ` no abre un paso.
BLOQUE = ("|", ">", "|-", ">-", "|+", ">+")


def limpio(valor):
    """El valor de una clave: sin su comentario de línea y sin las comillas que lo envuelvan."""
    valor = valor.split(" #")[0].strip()
    if len(valor) > 1 and valor[0] == valor[-1] and valor[0] in "\"'":
        valor = valor[1:-1]
    return valor


def pasos(texto):
    """Los pasos de `runs.steps`, en orden: su `name`, su `uses` si no lleva nombre, o su primera línea.

    Cuenta los elementos de la lista, no las formas de paso que alguien previó: el que empieza por `run:`,
    `shell:`, `if:` o `id:` es un paso igual, el que deja el guion solo en su línea también, y `name` y
    `uses` se buscan en cualquiera de sus líneas. El que no trae ninguno de los dos sale por su primera
    línea, que no está en ninguna de las listas de este archivo: así un paso nuevo nunca pasa sin que
    alguien decida dónde va.
    """
    en_runs, sangria_steps, sangria_lista, bloque = False, None, None, None
    elementos = []
    for linea in texto.splitlines():
        desnuda = linea.strip()
        if not desnuda:
            continue
        sangria = len(linea) - len(linea.lstrip())
        if bloque is not None:
            if sangria > bloque:
                continue
            bloque = None
        if desnuda.startswith("#"):
            continue
        if sangria_steps is None:
            en_runs = en_runs or desnuda == "runs:"
            sangria_steps = sangria if en_runs and desnuda == "steps:" else None
            continue
        if sangria <= sangria_steps:
            break
        if desnuda == "-" or desnuda.startswith("- "):
            sangria_lista = sangria if sangria_lista is None else sangria_lista
            if sangria == sangria_lista:
                desnuda, sangria = desnuda.removeprefix("- "), sangria + 2
                elementos.append({"primera": desnuda, "claves": {}})
        if not elementos or sangria_lista is None or sangria != sangria_lista + 2:
            continue
        if m := RE_CLAVE.fullmatch(desnuda):
            elementos[-1]["claves"].setdefault(m["clave"], limpio(m["valor"]))
            if m["valor"].strip() in BLOQUE:
                bloque = sangria
    return [p["claves"].get("name") or p["claves"].get("uses") or p["primera"] for p in elementos]


def anuncio(ruta, marca):
    """El texto que anuncia los pasos: el comentario entero, o la fila de la tabla."""
    lineas = (RAIZ / ruta).read_text(encoding="utf-8").splitlines()
    i = next(n for n, linea in enumerate(lineas) if linea.startswith(marca))
    fin = i + 1
    while lineas[i].startswith("#") and fin < len(lineas) and lineas[fin].startswith("#"):
        fin += 1
    return "\n".join(lineas[i:fin])


# Un action.yml con las formas de paso que no empiezan por `- name:` ni `- uses:`, el guion solo en su
# línea incluido, y con lo que puede engañar a quien cuente elementos: un `- ` dentro de un bloque `run: |`,
# un comentario con forma de paso, comillas en el nombre, un comentario de versión detrás del `uses:` y otra
# clave de `runs:` tras los pasos.
ACCIÓN_RARA = """\
name: ejemplo
description: para el test de `pasos()`
runs:
  using: composite
  steps:
    - name: Empieza por name
      shell: bash
      run: echo 1
    # - name: Un comentario con forma de paso
    - run: |
        echo "aquí dentro hay un guion suelto:"
        - name: Esto es texto, no un paso
      shell: bash
    - shell: bash
      name: El nombre llega en la segunda línea
      run: echo 2
    - if: ${{ always() }}
      name: "Entre comillas dobles"
      shell: bash
    - id: py
      name: 'Entre comillas simples'
      shell: bash
    -
      name: El guion va solo en su línea
      shell: bash
    - uses: actions/checkout@3d3c42e # v7.0.1
    - env:
        X: "1"
      shell: bash
      run: echo 3
  post: limpiar.sh
"""
ESPERADOS = [
    "Empieza por name",
    "run: |",
    "El nombre llega en la segunda línea",
    "Entre comillas dobles",
    "Entre comillas simples",
    "El guion va solo en su línea",
    "actions/checkout@3d3c42e",
    "env:",
]


class PasosDeLaAccion(unittest.TestCase):
    """`pasos()` cuenta elementos de la lista: ninguna forma de paso se cuela sin que la prueba la vea."""

    def test_lee_el_nombre_venga_en_la_linea_que_venga_y_sin_comillas(self):
        self.assertEqual(pasos(ACCIÓN_RARA), ESPERADOS)

    def test_un_paso_sin_name_ni_uses_sale_por_su_primera_linea(self):
        """Y esa primera línea no está en ninguna de las dos listas, así que el test de abajo falla."""
        sueltos = [p for p in pasos(ACCIÓN_RARA) if p not in set(PASOS) | PREPARACIÓN]
        self.assertIn("run: |", sueltos)
        self.assertIn("env:", sueltos)

    def test_el_guion_de_un_bloque_run_no_abre_un_paso(self):
        self.assertNotIn("Esto es texto, no un paso", pasos(ACCIÓN_RARA))

    def test_un_comentario_con_forma_de_paso_no_abre_un_paso(self):
        self.assertNotIn("Un comentario con forma de paso", pasos(ACCIÓN_RARA))

    def test_lo_que_viene_despues_de_los_pasos_no_cuenta(self):
        self.assertNotIn("post: limpiar.sh", pasos(ACCIÓN_RARA))


@unittest.skipIf(yaml is None, "sin PyYAML: el contraste corre donde esté instalado (AGENTS.md no lo pide)")
class ElMismoRecuentoQuePyYAML(unittest.TestCase):
    """Donde hay un parser de YAML de verdad, el contador propio lee los mismos pasos que él."""

    def de_pyyaml(self, texto):
        return [p.get("name") or p.get("uses") or "" for p in yaml.safe_load(texto)["runs"]["steps"]]

    def test_la_accion_real_tiene_los_mismos_pasos(self):
        texto = ACCION.read_text(encoding="utf-8")
        self.assertEqual(pasos(texto), self.de_pyyaml(texto))

    def test_las_formas_raras_cuentan_igual(self):
        suyos = self.de_pyyaml(ACCIÓN_RARA)
        self.assertEqual(len(pasos(ACCIÓN_RARA)), len(suyos))
        # Los 2 pasos sin `name` ni `uses` salen con su primera línea aquí y vacíos en PyYAML.
        self.assertEqual([p for p in pasos(ACCIÓN_RARA) if p in ESPERADOS[:1] + ESPERADOS[2:7]],
                         [p for p in suyos if p])


class LosTextosNombranLosPasos(unittest.TestCase):
    def test_cada_paso_de_la_accion_tiene_palabra_o_es_de_preparacion(self):
        conocidos = set(PASOS) | PREPARACIÓN
        sin_sitio = [p for p in pasos(ACCION.read_text(encoding="utf-8")) if p not in conocidos]
        self.assertEqual(sin_sitio, [])

    def test_los_pasos_de_la_lista_siguen_en_la_accion(self):
        hay = set(pasos(ACCION.read_text(encoding="utf-8")))
        self.assertEqual([p for p in [*PASOS, *sorted(PREPARACIÓN)] if p not in hay], [])

    def test_los_dos_textos_nombran_todos_los_pasos(self):
        faltan = [f"{ruta}: {palabra}" for ruta, marca in TEXTOS.items() for palabra in PASOS.values()
                  if palabra.lower() not in anuncio(ruta, marca).lower()]
        self.assertEqual(faltan, [])


if __name__ == "__main__":
    unittest.main()
