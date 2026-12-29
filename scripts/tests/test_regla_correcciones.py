"""T11: la regla común de «Correcciones» (comunes.md y AGENTS.md) y lo que ya no debe nombrar ni exigir."""
import re
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ARCHIVOS = [RAIZ / "agentes" / "reglas" / "comunes.md", RAIZ / "AGENTS.md"]
VIEJO = ["~/.agents", "mario-nucleo", ".agentes", "buzón", "buzon", "anotar-correccion", "contar.py"]


def vineta(ruta):
    m = re.search(r"^- \*\*Correcciones:\*\*.*$", ruta.read_text(encoding="utf-8"), re.M)
    assert m, f"{ruta} no tiene la viñeta «Correcciones»"
    return m.group(0)


class ReglaDeCorrecciones(unittest.TestCase):
    def test_las_dos_copias_dicen_lo_mismo(self):
        a, b = (vineta(r) for r in ARCHIVOS)
        self.assertEqual(a, b)

    def test_trae_el_texto_de_la_seccion_5_de_la_spec(self):
        for r in ARCHIVOS:
            v = vineta(r)
            for trozo in (
                "con la copia que lleva ese repo: `python3 -I .automejora/registrar.py anotar",
                "en un repo público la fila va al registro de tu bot, con `--bot-dir <tu carpeta>`",
                "sin saber qué bot eres, no se anota: dilo",
                "Si el fallo es tuyo, de un bot, añade una línea a mano a `<tu carpeta>/automejora/correcciones.jsonl`",
                "con el formato de tu SOUL",
                "Si el repo es público y aún no tiene `.automejora/registrar.py`, anota a mano en el registro de tu bot",
                "Nunca se llama a un programa fuera del repo o del bot.",
            ):
                self.assertIn(trozo, v, f"{r.name}: falta «{trozo}»")

    def test_no_nombra_nada_del_modelo_viejo(self):
        for r in ARCHIVOS:
            v = vineta(r)
            for viejo in VIEJO:
                self.assertNotIn(viejo, v, f"{r.name} vuelve a nombrar {viejo}")

    def test_el_readme_de_automejora_tampoco(self):
        texto = (RAIZ / "agentes" / "automejora" / "README.md").read_text(encoding="utf-8")
        for viejo in ("~/.agents", "mario-nucleo", "buzón"):
            self.assertNotIn(viejo, texto)

    def test_el_instalador_no_exige_automejora(self):
        texto = (RAIZ / "agentes" / "permisos" / "instalar.py").read_text(encoding="utf-8")
        self.assertNotIn("automejora/registrar.py", texto)

    def test_n1_el_grep_del_hecho_cuando_b_sale_vacio(self):
        """La orden (b) de la spec, tal cual está escrita, no devuelve nada."""
        spec = (RAIZ / "docs" / "registro-unico" / "spec-registro-unico.md").read_text(encoding="utf-8")
        m = re.search(r"\(b\) `(grep -rn [^`]+)`", spec)
        self.assertTrue(m, "la spec no trae la orden grep del criterio (b)")
        orden = m.group(1).replace('\\|', '|')
        self.assertIn("--exclude=instalar.py", orden)
        r = subprocess.run(orden, shell=True, cwd=RAIZ, capture_output=True, text=True, executable="/bin/bash")
        self.assertEqual((r.returncode, r.stdout), (1, ""), r.stdout)  # grep sin coincidencias sale con 1

    def test_n1_instalar_py_solo_nombra_el_nucleo_en_la_guarda_de_enlaces(self):
        lineas = [l for l in (RAIZ / "agentes" / "permisos" / "instalar.py").read_text(encoding="utf-8").splitlines()
                  if "mario-nucleo" in l]
        self.assertEqual(len(lineas), 4)
        for l in lineas:
            self.assertNotIn("automejora", l)


if __name__ == "__main__":
    unittest.main()
