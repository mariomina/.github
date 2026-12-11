"""El check del contrato de PR nombra cada sección que falta o está vacía, y respeta los exentos (AD-12)."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import contrato_pr  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
COMPLETO = "## Objetivo\nUno.\n\n## Hecho cuando\n- Dos.\n\n## Prueba\nTres.\n"


class Faltan(unittest.TestCase):
    def test_completo_pasa(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO), [])

    def test_sin_prueba_la_nombra(self):
        self.assertEqual(contrato_pr.faltan("## Objetivo\nUno.\n## Hecho cuando\nDos.\n"), ["Prueba"])

    def test_cuerpo_vacio_o_nulo_las_nombra_todas(self):
        self.assertEqual(contrato_pr.faltan(None), list(contrato_pr.SECCIONES))
        self.assertEqual(contrato_pr.faltan(""), list(contrato_pr.SECCIONES))

    def test_seccion_vacia_falla(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.\n", "\n")), ["Prueba"])

    def test_plantilla_sin_rellenar_falla(self):
        plantilla = (RAIZ / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        self.assertEqual(contrato_pr.faltan(plantilla), list(contrato_pr.SECCIONES))

    def test_plantilla_abre_con_las_tres_secciones_en_orden(self):
        plantilla = (RAIZ / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        titulos = [x for x in plantilla.splitlines() if x.startswith("## ")]
        self.assertEqual(titulos, [f"## {s}" for s in contrato_pr.SECCIONES])

    def test_titulo_de_otro_nivel_no_cuenta(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Prueba", "### Prueba")), ["Prueba"])

    def test_subtitulo_es_texto_de_la_seccion(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.", "### Caso\n- ok")), [])

    def test_titulo_dentro_de_un_bloque_de_codigo_no_cuenta(self):
        cuerpo = COMPLETO.split("## Prueba")[0] + "```\n## Prueba\nTres.\n```\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Prueba"])
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.", "```\n## Otra\n```")), [])

    def test_comentarios_y_crlf(self):
        cuerpo = COMPLETO.replace("Tres.", "<!-- pista -->").replace("\n", "\r\n")
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Prueba"])


class Exentos(unittest.TestCase):
    def test_autor_o_prefijo_de_rama(self):
        self.assertTrue(contrato_pr.exenta("dependabot[bot]", "x", ["dependabot[bot]"], []))
        self.assertTrue(contrato_pr.exenta("automatizador-m[bot]", "release-please--branches--main", [], ["release-please--"]))
        self.assertFalse(contrato_pr.exenta("automatizador-m[bot]", "feat/x", ["dependabot[bot]"], ["release-please--"]))

    def test_lista_admite_comas_y_espacios(self):
        self.assertEqual(contrato_pr.lista("a[bot], b\nc"), ["a[bot]", "b", "c"])
        self.assertEqual(contrato_pr.lista(None), [])


def valor_por_defecto(texto, entrada):
    """El `default:` de una entrada de `inputs:` en un action.yml, sin depender de PyYAML."""
    lineas = texto.splitlines()
    inicio = lineas.index(f"  {entrada}:")
    for linea in lineas[inicio + 1 :]:
        if not linea.startswith("    "):
            break
        if linea.strip().startswith("default:"):
            return linea.split(":", 1)[1].strip().strip('"')
    return None


class ExentosPorDefecto(unittest.TestCase):
    def test_la_accion_exime_por_defecto_a_dependabot_y_a_release_please(self):
        accion = (RAIZ / "acciones" / "pr" / "action.yml").read_text(encoding="utf-8")
        self.assertEqual(valor_por_defecto(accion, "contrato"), "true")
        self.assertEqual(valor_por_defecto(accion, "contrato-exentos"), "dependabot[bot]")
        self.assertEqual(valor_por_defecto(accion, "contrato-ramas-exentas"), "release-please--")


class Main(unittest.TestCase):
    def correr(self, pr, env):
        with tempfile.TemporaryDirectory() as tmp:
            evento = Path(tmp) / "evento.json"
            evento.write_text(json.dumps({"pull_request": pr}), encoding="utf-8")
            salida = io.StringIO()
            with mock.patch.dict(os.environ, {"GITHUB_EVENT_PATH": str(evento), **env}, clear=True), redirect_stdout(salida):
                return contrato_pr.main(["contrato_pr.py"]), salida.getvalue()

    def pr(self, cuerpo, autor="automatizador-m[bot]", rama="feat/x"):
        return {"body": cuerpo, "user": {"login": autor}, "head": {"ref": rama}}

    def test_sin_prueba_falla_y_nombra_la_seccion(self):
        rc, salida = self.correr(self.pr(COMPLETO.split("## Prueba")[0]), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Prueba`", salida)
        self.assertNotIn("`## Objetivo`", salida)

    def test_completo_pasa(self):
        self.assertEqual(self.correr(self.pr(COMPLETO), {})[0], 0)

    def test_exentos_por_autor_y_por_rama(self):
        env = {"CONTRATO_EXENTOS": "dependabot[bot]", "CONTRATO_RAMAS_EXENTAS": "release-please--"}
        self.assertEqual(self.correr(self.pr(None, autor="dependabot[bot]"), env)[0], 0)
        self.assertEqual(self.correr(self.pr(None, rama="release-please--branches--main"), env)[0], 0)
        self.assertEqual(self.correr(self.pr(None), env)[0], 1)


if __name__ == "__main__":
    unittest.main()
