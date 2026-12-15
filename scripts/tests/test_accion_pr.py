"""Los dos textos que anuncian `acciones/pr` nombran todos sus pasos.

Un paso que no se nombra donde se anuncia la acción es un paso que nadie sabe que corre: así entraron en
`main` la consistencia, los secretos, las reglas resolubles y las marcas de conflicto. La lista de la que
parte el test son los pasos de `runs.steps` del `action.yml`, no sus entradas de `inputs:`: hay pasos sin
entrada propia (`Sin marcas de conflicto` se enciende con `python`) y una entrada no dice cuántos pasos
enciende. Cada paso está aquí con la palabra que los dos textos deben traer, o en la lista corta de pasos
de preparación, que no se anuncian porque no comprueban nada. Un paso nuevo que no esté en ninguna de las
dos hace fallar el test, y con palabra lo hace fallar hasta que los dos textos la traen.
Sin PyYAML: solo biblioteca estándar.
"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ACCION = RAIZ / "acciones" / "pr" / "action.yml"
# Paso de `runs.steps` → la palabra con la que lo nombran los dos textos. `Lint` y `Tests` corren el CI de
# Python del repo que llama, y los dos textos los anuncian juntos con ese nombre.
PASOS = {
    "Título convencional": "título convencional",
    "Contrato de PR (Objetivo, Hecho cuando, Prueba)": "contrato de PR",
    "Consistencia (nombres viejos y rutas)": "consistencia",
    "AGENTS.md (filtro global, modo repo)": "AGENTS.md",
    "Secretos (gitleaks, líneas que añade la PR)": "secretos",
    "Reglas resolubles (filas que añade la PR)": "reglas resolubles",
    "Sin marcas de conflicto": "marcas de conflicto",
    "Detectar Python": "Python",
    "Lint": "Python",
    "Tests": "Python",
}
# Pasos que no comprueban nada: montan lo que el siguiente necesita. El de `setup-uv` no lleva `name`, así
# que va por su `uses:`; otro paso sin nombre hace fallar el test hasta que se decide dónde va.
PREPARACIÓN = {"Instalar", "astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2"}
# Dónde empieza el texto que anuncia los pasos en cada archivo.
TEXTOS = {
    ".github/workflows/pr.yml": "# El job `pr` llama a la acción `acciones/pr`",
    "README.md": "| `acciones/pr/` |",
}
RE_PASO = re.compile(r"    - (?:name|uses): (.+)")


def pasos(texto):
    """Los pasos de `runs.steps`, en orden: su `name`, o su `uses` cuando el paso no lleva nombre."""
    dentro, nombres = False, []
    for linea in texto.splitlines():
        if not linea[:1].isspace():
            dentro = False
        elif linea.strip() == "steps:":
            dentro = True
        elif dentro and (m := RE_PASO.fullmatch(linea)):
            nombres.append(m.group(1).split("#")[0].strip())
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
