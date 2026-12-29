"""El check de consistencia falla ante un nombre viejo o una ruta inexistente en las líneas que añade la PR."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import consistencia  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
NOMBRES = ["mario-home", "entorno/"]


def diff(archivo, *lineas):
    cuerpo = "\n".join("+" + x for x in lineas)
    return f"diff --git a/{archivo} b/{archivo}\n--- a/{archivo}\n+++ b/{archivo}\n@@ -0,0 +1,{len(lineas)} @@\n{cuerpo}\n"


def revisar(archivo, *lineas, raiz=RAIZ):
    return consistencia.revisar(consistencia.archivos_de_diff(diff(archivo, *lineas)), raiz, NOMBRES)


class NombresViejos(unittest.TestCase):
    def test_nombre_viejo_falla_con_archivo_y_linea(self):
        errores = revisar("docs/a.md", "limpio", "ver mario-home/entorno/x")
        self.assertEqual({(a, n) for a, n, _ in errores}, {("docs/a.md", 2)})
        self.assertEqual(len(errores), 2)  # mario-home y entorno/
        self.assertTrue(any("`mario-home`" in m for _, _, m in errores))
        self.assertTrue(any("`entorno/`" in m for _, _, m in errores))

    def test_enlaces_a_issue_o_pr_pasan(self):
        for linea in (
            "mariomina/mario-home#134",
            "ver mario-home#134 y mariomina/mario-home#9.",
            "https://github.com/mariomina/mario-home/issues/134",
            "https://github.com/mariomina/mario-home/pull/7",
        ):
            self.assertEqual(revisar("docs/a.md", linea), [], linea)

    def test_enlace_a_issue_no_tapa_otro_nombre_viejo_en_la_misma_linea(self):
        self.assertEqual(len(revisar("a.md", "mario-home#1 y mario-home")), 1)

    def test_palabra_distinta_no_cuenta(self):
        self.assertEqual(revisar("a.md", "mario-homepage", "mi-mario-home", "mario-home-x"), [])

    def test_archivos_de_historia_se_ignoran(self):
        for archivo in ("CHANGELOG.md", "sub/CHANGELOG.md", "_bmad-output/x/a.md", "docs/investigaciones/a.md",
                        ".nucleo/correcciones.jsonl", ".automejora/correcciones/correcciones.jsonl",
                        ".otra/correcciones/correcciones.jsonl",
                        "scripts/nombres_viejos.txt", "scripts/tests/test_x.py"):
            self.assertEqual(revisar(archivo, "mario-home/entorno/x"), [], archivo)

    def test_otros_archivos_si_se_miran(self):
        self.assertEqual(len(revisar("docs/CHANGELOG.txt", "mario-home")), 1)
        self.assertEqual(len(revisar("scripts/a.py", "mario-home")), 1)
        self.assertEqual(len(revisar("sub/.nucleo/x.jsonl", "mario-home")), 1)
        self.assertEqual(len(revisar(".automejora/otra/x.md", "mario-home")), 1)
        self.assertEqual(len(revisar("docs/correcciones/x.md", "mario-home")), 1)
        self.assertEqual(len(revisar("sub/.otra/correcciones/x.jsonl", "mario-home")), 1)

    def test_solo_lineas_añadidas(self):
        d = "+++ b/a.md\n@@ -1,2 +1,2 @@\n mario-home viejo\n-otro mario-home\n+limpio\n"
        self.assertEqual(consistencia.revisar(consistencia.archivos_de_diff(d), RAIZ, NOMBRES), [])

    def test_la_lista_del_repo_trae_los_nombres_retirados(self):
        self.assertEqual(consistencia.cargar_nombres(), [
            "mario-home", "entorno/",
            "instrucciones/", "arneses/", "llavero/", "gabinete/", "casa.json",
            "actualizar-copias.py", "automejora/recolector.py", "entornos/disponibilidad.py",
        ])

    def test_los_nombres_de_la_estructura_nueva_no_cuentan(self):
        texto = "+++ b/a.md\n@@ -0,0 +1 @@\n+`seguridad/llavero.py`, `bots/jefe-de-gabinete/gabinete.py` y `git/actualizar_copias.py`\n"
        self.assertEqual(consistencia.revisar(consistencia.archivos_de_diff(texto), RAIZ, consistencia.cargar_nombres()), [])


class Rutas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.raiz = Path(self.tmp.name)
        (self.raiz / "scripts").mkdir()
        (self.raiz / "scripts" / "a.py").write_text("")

    def rutas(self, linea, archivo="a.md"):
        return [m for _, _, m in revisar(archivo, linea, raiz=self.raiz)]

    def test_ruta_inexistente_falla_nombrandola(self):
        errores = revisar("a.md", "ok", "usa `scripts/falta.py`", raiz=self.raiz)
        self.assertEqual([(a, n) for a, n, _ in errores], [("a.md", 2)])
        self.assertIn("`scripts/falta.py`", errores[0][2])

    def test_ruta_existente_pasa_tambien_con_linea(self):
        self.assertEqual(self.rutas("`scripts/a.py` y `scripts/a.py:12` y `scripts/a.py:3-9`"), [])
        self.assertEqual(len(self.rutas("`scripts/b.py:12`")), 1)

    def test_casos_que_no_se_comprueban(self):
        for token in ("~/x/y", "/etc/x", "$HOME/x", "./scripts/falta", "https://x.io/a/b", "otra/ruta/falta",
                      "scripts", "scripts/*.py", "scripts/{a,b}", "scripts/a b"):
            self.assertEqual(self.rutas(f"`{token}`"), [], token)

    def test_solo_en_markdown(self):
        self.assertEqual(self.rutas("`scripts/falta.py`", archivo="a.py"), [])


class SalidaBmad(unittest.TestCase):
    """Nota N1 de mariomina/mario-plantilla-repo#35: con la salida en `docs/`, una historia hacía fallar el CI."""
    HISTORIA = "initiative-x/tickets/epic-y/tickets/story-z.md"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        (self.raiz / "src").mkdir()
        self.config("_bmad/config.toml", "{project-root}/_bmad-output")
        self.config("_bmad/custom/config.toml", "{project-root}/docs")

    def config(self, ruta, carpeta):
        (self.raiz / ruta).parent.mkdir(parents=True, exist_ok=True)
        (self.raiz / ruta).write_text(f'[core]\noutput_folder = "{carpeta}"\n', encoding="utf-8")

    def errores(self, archivo):
        return len(revisar(archivo, "Crear `src/nuevo.py`", raiz=self.raiz))

    def test_una_historia_puede_nombrar_un_archivo_por_crear(self):
        self.assertEqual(self.errores(f"docs/{self.HISTORIA}"), 0)

    def test_lo_que_escribe_bmad_se_ignora(self):
        for archivo in ("epic-y/epic-y.md", "program-p/program-p.md", "backlog/bug-a.md", "raw/a.md", "notes/a.md",
                        "eval-reports/a.md", "prd-x/prd-x.md", "plan-a.md", "deferred-work.md"):
            self.assertEqual(self.errores(f"docs/{archivo}"), 0, archivo)

    def test_los_companions_de_ux_se_ignoran(self):
        for archivo in ("ux-system-x/DESIGN.md", "ux-system-x/EXPERIENCE.md", "ux-epic-x/DESIGN.md",
                        "ux-epic-x/EXPERIENCE.md", "ux-quick-x/DESIGN.md", "ux-quick-x/EXPERIENCE.md",
                        "website-design-x/DESIGN.md", "website-design-x/EXPERIENCE.md", "design-direction-x/DESIGN.md"):
            self.assertEqual(self.errores(f"docs/{archivo}"), 0, archivo)

    def test_companions_fuera_de_su_plantilla_se_miran(self):
        for archivo in ("DESIGN.md", "prd-x/DESIGN.md", "design-direction-x/EXPERIENCE.md", "ux-system-x/otro.md",
                        "sub/ux-system-x/DESIGN.md"):
            self.assertEqual(self.errores(f"docs/{archivo}"), 1, archivo)

    def test_el_patron_cubre_la_ruta_entera(self):
        for archivo in ("plan-a.md/otro.md", "deferred-work.md/otro.md", "prd-x/prd-x.md/otro.md",
                        "ux-system-x/DESIGN.md/otro.md"):
            self.assertEqual(self.errores(f"docs/{archivo}"), 1, archivo)
        for archivo in ("docs/deferred-work.md.bak", "docs/plan-a.md.orig"):
            self.assertEqual(len(revisar(archivo, "Ver mario-home.", raiz=self.raiz)), 1, archivo)

    def test_el_resto_de_docs_se_mira(self):
        for archivo in ("docs/guia.md", "docs/historias/1-1.md", "docs/sub/initiative-x/a.md", "docs/prd-x/otro.md",
                        "otra/initiative-x/a.md", "initiative-x/a.md"):
            self.assertEqual(self.errores(archivo), 1, archivo)

    def test_la_carpeta_sale_de_la_configuracion(self):
        self.config("_bmad/custom/config.toml", "planes")
        self.assertEqual(self.errores(f"planes/{self.HISTORIA}"), 0)
        self.assertEqual(self.errores(f"docs/{self.HISTORIA}"), 1)

    def test_sin_override_manda_config_toml(self):
        (self.raiz / "_bmad/custom/config.toml").unlink()
        self.config("_bmad/config.toml", "{project-root}/docs")
        self.assertEqual(self.errores(f"docs/{self.HISTORIA}"), 0)

    def test_sin_bmad_se_mira_todo_docs(self):
        for ruta in consistencia.CONFIG_BMAD:
            (self.raiz / ruta).unlink()
        self.assertEqual(self.errores(f"docs/{self.HISTORIA}"), 1)

    def test_toml_roto_falla_nombrando_el_archivo(self):
        (self.raiz / "_bmad/custom/config.toml").write_text("[core", encoding="utf-8")
        with self.assertRaisesRegex(SystemExit, "file=_bmad/custom/config.toml"):
            self.errores("docs/guia.md")


class Local(unittest.TestCase):
    def correr(self, texto):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp, "d.diff")
            d.write_text(texto, encoding="utf-8")
            salida = io.StringIO()
            cwd = os.getcwd()
            os.chdir(RAIZ)
            try:
                with redirect_stdout(salida):
                    rc = consistencia.main(["consistencia.py", "--diff", str(d)])
            finally:
                os.chdir(cwd)
        return rc, salida.getvalue()

    def test_falla_con_error_de_github_y_sale_1(self):
        rc, salida = self.correr(diff("docs/a.md", "uno", "mario-home/entorno/x"))
        self.assertEqual(rc, 1)
        self.assertIn("::error file=docs/a.md,line=2::", salida)

    def test_pasa_con_enlace_y_con_changelog(self):
        self.assertEqual(self.correr(diff("docs/a.md", "mariomina/mario-home#134"))[0], 0)
        self.assertEqual(self.correr(diff("CHANGELOG.md", "mario-home/entorno/x"))[0], 0)

    def test_pr_por_la_api_usa_las_lineas_añadidas(self):
        items = [{"status": "added", "filename": "a.md", "patch": "@@ -0,0 +1,1 @@\n+mario-home"},
                 {"status": "removed", "filename": "b.md"}]
        secretos = consistencia.hermano("secretos")
        with mock.patch.object(consistencia, "hermano", return_value=secretos), \
                mock.patch.object(secretos, "archivos_de_la_pr", return_value=items), \
                redirect_stdout(io.StringIO()) as salida:
            self.assertEqual(consistencia.main(["consistencia.py", "5"]), 1)
        self.assertIn("file=a.md,line=1", salida.getvalue())


class Cableado(unittest.TestCase):
    def test_la_accion_tiene_el_paso_y_el_input(self):
        accion = (RAIZ / "acciones" / "pr" / "action.yml").read_text(encoding="utf-8")
        self.assertIn("  consistencia:\n", accion)
        self.assertIn("- name: Consistencia (nombres viejos y rutas)", accion)
        self.assertIn("inputs.consistencia == 'true'", accion)
        self.assertIn("scripts/consistencia.py", accion)

    def test_el_comentario_de_pr_yml_nombra_contrato_y_consistencia(self):
        cabecera = (RAIZ / ".github" / "workflows" / "pr.yml").read_text(encoding="utf-8").split("jobs:")[0]
        self.assertIn("Contrato de PR", cabecera)
        self.assertIn("Consistencia (nombres viejos y rutas)", cabecera)


if __name__ == "__main__":
    unittest.main()
