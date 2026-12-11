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

    def test_titulo_con_cuatro_espacios_de_sangria_no_cuenta(self):
        # CommonMark: 4 o más espacios son un bloque de código indentado, no un título.
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Objetivo", "    ## Objetivo")), ["Objetivo"])
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Objetivo", "\t## Objetivo")), ["Objetivo"])

    def test_titulo_con_hasta_tres_espacios_de_sangria_cuenta(self):
        for sangria in ("", " ", "  ", "   "):
            self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Objetivo", sangria + "## Objetivo")), [], sangria)

    def test_valla_de_acentos_no_se_cierra_con_tildes(self):
        cuerpo = "## Objetivo\nUno.\n```\n~~~\n## Hecho cuando\nDos.\n## Prueba\nTres.\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Hecho cuando", "Prueba"])
        cuerpo = "## Objetivo\nUno.\n~~~\n```\n## Hecho cuando\nDos.\n## Prueba\nTres.\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Hecho cuando", "Prueba"])

    def test_valla_se_cierra_con_el_mismo_caracter_y_al_menos_la_misma_longitud(self):
        base = "## Objetivo\nUno.\n{a}\ncodigo\n{c}\n## Hecho cuando\nDos.\n## Prueba\nTres.\n"
        for abre, cierra in (("```", "```"), ("~~~", "~~~"), ("```", "`````"), ("~~~~", "~~~~~~"), ("```py", "```")):
            self.assertEqual(contrato_pr.faltan(base.format(a=abre, c=cierra)), [], (abre, cierra))
        # Una valla más corta no cierra; una con info string tampoco.
        for abre, cierra in (("````", "```"), ("```", "```x")):
            self.assertEqual(contrato_pr.faltan(base.format(a=abre, c=cierra)), ["Hecho cuando", "Prueba"], (abre, cierra))

    def test_comentarios_y_crlf(self):
        cuerpo = COMPLETO.replace("Tres.", "<!-- pista -->").replace("\n", "\r\n")
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Prueba"])


class Exentos(unittest.TestCase):
    def test_autor_o_prefijo_de_rama(self):
        self.assertTrue(contrato_pr.exenta("dependabot[bot]", "x", ["dependabot[bot]"], []))
        self.assertTrue(contrato_pr.exenta("automatizador-m[bot]", "release-please--branches--main", [], ["release-please--branches--"]))
        self.assertFalse(contrato_pr.exenta("automatizador-m[bot]", "feat/x", ["dependabot[bot]"], ["release-please--branches--"]))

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
        self.assertEqual(valor_por_defecto(accion, "contrato-ramas-exentas"), "release-please--branches--")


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
        env = {"CONTRATO_EXENTOS": "dependabot[bot]", "CONTRATO_RAMAS_EXENTAS": "release-please--branches--"}
        self.assertEqual(self.correr(self.pr(None, autor="dependabot[bot]"), env)[0], 0)
        self.assertEqual(self.correr(self.pr(None, rama="release-please--branches--main"), env)[0], 0)
        self.assertEqual(self.correr(self.pr(None), env)[0], 1)

    def test_rama_release_please_que_no_es_de_version_no_esta_exenta(self):
        # Con el valor por defecto de la acción, solo `release-please--branches--` queda exenta.
        accion = (RAIZ / "acciones" / "pr" / "action.yml").read_text(encoding="utf-8")
        env = {"CONTRATO_RAMAS_EXENTAS": valor_por_defecto(accion, "contrato-ramas-exentas")}
        self.assertEqual(self.correr(self.pr(None, rama="release-please--x"), env)[0], 1)
        self.assertEqual(self.correr(self.pr(None, rama="release-please--branches--main"), env)[0], 0)

    def test_cuerpo_con_titulo_sangrado_cuatro_espacios_falla(self):
        rc, salida = self.correr(self.pr(COMPLETO.replace("## Objetivo", "    ## Objetivo")), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Objetivo`", salida)

    def test_cuerpo_con_valla_de_acentos_cerrada_con_tildes_falla(self):
        rc, salida = self.correr(self.pr("## Objetivo\nUno.\n```\n~~~\n## Hecho cuando\nDos.\n## Prueba\nTres.\n"), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Prueba`", salida)


if __name__ == "__main__":
    unittest.main()
