"""El check del contrato de PR nombra cada sección que falta o está vacía, y respeta los exentos."""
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
ANTERIOR = "## Objetivo\nUno.\n\n## Hecho cuando\n- Dos.\n\n## Prueba\nTres.\n"
COMPLETO = "## Why\nUno.\n\n## What changed\n- Dos.\n\n## Verification\nTres.\n"


class Faltan(unittest.TestCase):
    def test_completo_pasa(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO), [])

    def test_sin_prueba_la_nombra(self):
        self.assertEqual(contrato_pr.faltan("## Why\nUno.\n## What changed\nDos.\n"), ["Verification"])

    def test_cuerpo_vacio_o_nulo_las_nombra_todas(self):
        self.assertEqual(contrato_pr.faltan(None), list(contrato_pr.SECCIONES))
        self.assertEqual(contrato_pr.faltan(""), list(contrato_pr.SECCIONES))

    def test_seccion_vacia_falla(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.\n", "\n")), ["Verification"])

    def test_plantilla_sin_rellenar_falla(self):
        plantilla = (RAIZ / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        self.assertEqual(contrato_pr.faltan(plantilla), list(contrato_pr.SECCIONES))

    def test_plantilla_lleva_las_seis_secciones_de_pstack_en_orden(self):
        plantilla = (RAIZ / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        titulos = [x for x in plantilla.splitlines() if x.startswith("## ")]
        self.assertEqual(titulos, ["## Why", "## What changed", "## Scope", "## Tradeoffs", "## Blast Radius", "## Verification"])

    def test_titulo_de_otro_nivel_no_cuenta(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Verification", "### Verification")), ["Verification"])

    def test_subtitulo_es_texto_de_la_seccion(self):
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.", "### Caso\n- ok")), [])

    def test_titulo_dentro_de_un_bloque_de_codigo_no_cuenta(self):
        cuerpo = COMPLETO.split("## Verification")[0] + "```\n## Verification\nTres.\n```\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Verification"])
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("Tres.", "```\n## Otra\n```")), [])

    def test_titulo_con_cuatro_espacios_de_sangria_no_cuenta(self):
        # CommonMark: 4 o más espacios son un bloque de código indentado, no un título.
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Why", "    ## Why")), ["Why"])
        self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Why", "\t## Why")), ["Why"])

    def test_titulo_con_hasta_tres_espacios_de_sangria_cuenta(self):
        for sangria in ("", " ", "  ", "   "):
            self.assertEqual(contrato_pr.faltan(COMPLETO.replace("## Why", sangria + "## Why")), [], sangria)

    def test_valla_de_acentos_no_se_cierra_con_tildes(self):
        cuerpo = "## Why\nUno.\n```\n~~~\n## What changed\nDos.\n## Verification\nTres.\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["What changed", "Verification"])
        cuerpo = "## Why\nUno.\n~~~\n```\n## What changed\nDos.\n## Verification\nTres.\n"
        self.assertEqual(contrato_pr.faltan(cuerpo), ["What changed", "Verification"])

    def test_valla_se_cierra_con_el_mismo_caracter_y_al_menos_la_misma_longitud(self):
        base = "## Why\nUno.\n{a}\ncodigo\n{c}\n## What changed\nDos.\n## Verification\nTres.\n"
        for abre, cierra in (("```", "```"), ("~~~", "~~~"), ("```", "`````"), ("~~~~", "~~~~~~"), ("```py", "```")):
            self.assertEqual(contrato_pr.faltan(base.format(a=abre, c=cierra)), [], (abre, cierra))
        # Una valla más corta no cierra; una con info string tampoco.
        for abre, cierra in (("````", "```"), ("```", "```x")):
            self.assertEqual(contrato_pr.faltan(base.format(a=abre, c=cierra)), ["What changed", "Verification"], (abre, cierra))

    def test_comentarios_y_crlf(self):
        cuerpo = COMPLETO.replace("Tres.", "<!-- pista -->").replace("\n", "\r\n")
        self.assertEqual(contrato_pr.faltan(cuerpo), ["Verification"])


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
        rc, salida = self.correr(self.pr(COMPLETO.split("## Verification")[0]), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Verification`", salida)
        self.assertNotIn("`## Why`", salida)

    def test_completo_pasa(self):
        self.assertEqual(self.correr(self.pr(COMPLETO), {})[0], 0)

    def test_formato_anterior_completo_pasa(self):
        self.assertEqual(self.correr(self.pr(ANTERIOR), {})[0], 0)

    def test_formato_anterior_incompleto_falla_y_nombra_las_secciones_nuevas(self):
        rc, salida = self.correr(self.pr(ANTERIOR.split("## Prueba")[0]), {})
        self.assertEqual(rc, 1)
        for seccion in contrato_pr.SECCIONES:
            self.assertIn(f"`## {seccion}`", salida)

    def test_mezcla_de_los_dos_formatos_falla(self):
        cuerpo = "## Why\nUno.\n\n## Hecho cuando\n- Dos.\n\n## Verification\nTres.\n"
        rc, salida = self.correr(self.pr(cuerpo), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## What changed`", salida)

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
        rc, salida = self.correr(self.pr(COMPLETO.replace("## Why", "    ## Why")), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Why`", salida)

    def test_cuerpo_con_valla_de_acentos_cerrada_con_tildes_falla(self):
        rc, salida = self.correr(self.pr("## Why\nUno.\n```\n~~~\n## What changed\nDos.\n## Verification\nTres.\n"), {})
        self.assertEqual(rc, 1)
        self.assertIn("`## Verification`", salida)


if __name__ == "__main__":
    unittest.main()
