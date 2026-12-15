"""Los dos textos que anuncian `acciones/pr` nombran todos sus pasos.

Un paso que no se nombra donde se anuncia la acción es un paso que nadie sabe que corre: así entraron en
`main` la consistencia, los secretos y las reglas resolubles. Cada entrada de `inputs:` que enciende un paso
tiene aquí su fila, y cada fila se busca en el comentario de `.github/workflows/pr.yml` y en la fila de la
tabla del `README.md`. Una entrada nueva sin fila hace fallar el test, y con fila lo hace fallar hasta que
los dos textos la nombran. Sin PyYAML: solo biblioteca estándar.
"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ACCION = RAIZ / "acciones" / "pr" / "action.yml"
PASOS = {
    "titulo": "título convencional",
    "contrato": "contrato de PR",
    "consistencia": "consistencia",
    "agents-md": "AGENTS.md",
    "secretos": "secretos",
    "reglas": "reglas resolubles",
    "python": "Python",
}
# Parámetros de un paso, no un paso que se pueda apagar.
SIN_PASO = {"token", "contrato-exentos", "contrato-ramas-exentas", "python-version"}
# Dónde empieza el texto que anuncia los pasos en cada archivo.
TEXTOS = {
    ".github/workflows/pr.yml": "# El job `pr` llama a la acción `acciones/pr`",
    "README.md": "| `acciones/pr/` |",
}
RE_ENTRADA = re.compile(r"  ([\w-]+):")


def entradas(texto):
    """Los nombres de `inputs:` del action.yml."""
    nombres, dentro = set(), False
    for linea in texto.splitlines():
        if not linea[:1].isspace():
            dentro = linea.startswith("inputs:")
        elif dentro and (m := RE_ENTRADA.fullmatch(linea)):
            nombres.add(m.group(1))
    return nombres


def anuncio(ruta, marca):
    """El texto que anuncia los pasos: el comentario entero, o la fila de la tabla."""
    lineas = (RAIZ / ruta).read_text(encoding="utf-8").splitlines()
    i = next(n for n, linea in enumerate(lineas) if linea.startswith(marca))
    fin = i + 1
    while lineas[i].startswith("#") and fin < len(lineas) and lineas[fin].startswith("#"):
        fin += 1
    return "\n".join(lineas[i:fin])


class LosTextosNombranLosPasos(unittest.TestCase):
    def test_cada_entrada_de_la_accion_tiene_su_paso_en_la_tabla(self):
        self.assertEqual(entradas(ACCION.read_text(encoding="utf-8")), set(PASOS) | SIN_PASO)

    def test_los_dos_textos_nombran_todos_los_pasos(self):
        faltan = [f"{ruta}: {paso}" for ruta, marca in TEXTOS.items() for paso in PASOS.values()
                  if paso.lower() not in anuncio(ruta, marca).lower()]
        self.assertEqual(faltan, [])


if __name__ == "__main__":
    unittest.main()
