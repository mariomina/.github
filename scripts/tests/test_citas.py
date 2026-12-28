"""El check de citas falla ante una cita sin enlace, o con uno que no abre el punto exacto, y calla ante lo que no es cita."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import citas  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
COMMIT = "48a9a51" + "0" * 33
CITA = "«toda página carga en menos de un segundo»"
WEB = "https://docs.ejemplo.com/limites"
WEB_BUENA = WEB + "#:~:text=toda%20p%C3%A1gina%20carga"
GITHUB = "https://github.com/dueño/repo/blob/"


def motivos(texto):
    return [m for _, _, m, _ in citas.citas_mal(texto)]


class CitasBuenas(unittest.TestCase):
    def test_pasan(self):
        for texto in (
            f"La [guía de límites]({WEB_BUENA}) dice: {CITA}.",
            f"Según la [guía]({WEB}#seccion:~:text=toda%20p%C3%A1gina), {CITA}.",
            f"El límite es claro: {CITA} ([guía]({WEB_BUENA})).",
            f"La guía dice [{CITA}]({WEB_BUENA}).",
            f"La guía dice {CITA}, como se lee en [límites]({WEB_BUENA}).",
            f"{CITA} (Fuente: [guía]({WEB_BUENA}))",
            f"El [script]({GITHUB}{COMMIT}/a.py#L3-L5) dice: {CITA}.",
            f"El [README]({GITHUB}{COMMIT}/README.md#límites) dice: {CITA}.",
            f"El [README]({GITHUB}{COMMIT}/README.md?plain=1#L3-L5) dice: {CITA}.",
            f"El [README]({GITHUB}{COMMIT}/README.md?plain=1#L3) dice: {CITA}.",
            f"El informe de la PR dice: {CITA} ([comentario](https://github.com/d/r/pull/9#issuecomment-123)).",
            f"El [paper](https://ejemplo.com/a.pdf#page=4) dice: {CITA}.",
            f"El [paper](https://arxiv.org/pdf/2401.1#page=4) dice: {CITA}.",
            f"La [regla](/home/m/repo/REGLAS.md#fuente) dice: {CITA}.",
            f"La [regla](/home/m/repo/REGLAS.md#L10-L12) dice: {CITA}.",
            f"La [regla](/home/m/repo/REGLAS.md:10) de docs/a.md dice: {CITA}.",
            f"[docs/a.md](../docs/a.md#limites) dice: {CITA}.",
            f"[docs/a.md](../docs/a.md#L10) dice: {CITA}.",
            f"La guía [[Límites#Velocidad]] dice: {CITA}.",
            f"La [guía][1] dice: {CITA}.\n\n[1]: {WEB_BUENA}",
            f"> Toda página carga en menos de un segundo.\n> — [Guía de límites]({WEB_BUENA})",
            f"La [guía]({WEB_BUENA}) dice:\n\n> Toda página carga en menos de un segundo.",
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [])


class CitasMalas(unittest.TestCase):
    def test_sin_enlace(self):
        for texto in (
            f"La guía de límites dice: {CITA}.",
            "La guía de límites dice “toda página carga en menos de un segundo”.",
            'The documentation says "every page loads in under one second".',
            f"Según docs/limites.md, {CITA}.",
            f"El límite es claro: {CITA} (docs.ejemplo.com/limites).",
            f"{CITA} (Fuente: informe de rendimiento)",
            f"La guía dice: {CITA}[^1].\n\n[^1]: {WEB_BUENA}",
            "> Toda página carga en menos de un segundo.\n> — Guía de límites",
            "La documentación de X dice:\n\n> Toda página carga en menos de un segundo.",
            f"- La guía de límites dice: {CITA}.\n- Otro punto con [enlace]({WEB_BUENA}).",
            f"Orca lee la guía solo en la raíz: {CITA} (orca.dev/docs/model/orca-yaml).",
            f"La guía de límites, en su sección 3, dice: {CITA}.",
            f"| Límite | La guía dice: {CITA} |",
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [citas.SIN_ENLACE])

    def test_enlace_suelto_al_final(self):
        texto = f"La guía de límites dice: {CITA}.\n\n## Fuentes\n\n- [Guía]({WEB_BUENA})"
        self.assertEqual(motivos(texto), [citas.SIN_ENLACE])

    def test_enlace_que_no_abre_el_punto_exacto(self):
        for destino in (
            WEB, WEB + "#seccion", WEB + "#:~:text", WEB + "#:~:text=",
            f"{GITHUB}main/README.md?plain=1#L3", f"{GITHUB}{COMMIT}/README.md", f"{GITHUB}48a9a51/README.md?plain=1#L3",
            f"{GITHUB}{COMMIT}/README.md#L3", f"{GITHUB}{COMMIT}/README.md?plain=1#fuente", f"{GITHUB}{COMMIT}/a.py#main",
            "https://github.com/d/r/pull/9", "https://ejemplo.com/a.pdf", "https://ejemplo.com/a.pdf#page=",
            "/home/m/repo/REGLAS.md", "../docs/a.md", "~/repo/REGLAS.md#fuente", "/home/m/repo/REGLAS.md:3-5",
        ):
            with self.subTest(destino):
                self.assertEqual(motivos(f"La [guía]({destino}) dice: {CITA}."), [citas.SIN_ANCLA])

    def test_linea_de_la_cita(self):
        [(zona, n, _, _)] = citas.citas_mal(f"Uno.\n\nLa guía de límites\ndice: {CITA}.\nFin.")
        self.assertEqual((zona, n), ([3, 4], 4))


class LineasDeCodigo(unittest.TestCase):
    PY = f"{GITHUB}{COMMIT}/a/subir.py#L12"

    def test_pasan(self):
        for texto in (
            f"Reintenta cinco veces ([`a/subir.py:12`]({self.PY})).",
            f"Reintenta cinco veces: `subir.py:12` ([ver]({self.PY})).",
            "Reintenta cinco veces ([subir.py:12](/home/m/repo/a/subir.py#L12)).",
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [])

    def test_fallan(self):
        for texto, motivo in (
            ("Reintenta cinco veces (`a/subir.py:12`).", citas.SIN_ENLACE),
            ("Reintenta cinco veces (a/subir.py:12-14).", citas.SIN_ENLACE),
            ("Reintenta cinco veces (`subir.py:12,40`) y sale.", citas.SIN_ENLACE),
            ("Lo hace `subir.py#L12`.", citas.SIN_ENLACE),
            (f"Lo hace `subir.py:12`. Ver [subir.py]({self.PY}).", citas.SIN_ENLACE),
            (f"Lo hace [`subir.py`]({GITHUB}main/a/subir.py), en `subir.py:12`.", citas.SIN_ANCLA),
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [motivo])

    def test_no_son_una_linea_de_codigo(self):
        for texto in (
            "Edita `a/subir.py` y `b.md`.",
            "La salida es `subir.py:12: error de sintaxis`.",
            "Se escribe `ruta/archivo.py:12`.",
            "Corre `python3 subir.py:12`.",
            "Abre http://localhost:3000 a las 10:30, versión 2.0:1.",
            "```\nsubir.py:12\n```",
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [])


class NoSonCitas(unittest.TestCase):
    def test_no_se_marcan(self):
        for texto in (
            f"Ver la [guía]({WEB}) y <{WEB}>.",
            f"Más en [cómo funciona el límite de cada página]({WEB}).",
            "La guía dice «sin límite» y sigue.",
            f"Lectura: «Cómo cargar páginas en un segundo» ([blog]({WEB})).",
            f"Ver «Cómo cargar páginas en un segundo» ({WEB}).",
            "Mario dice: «cada página debe cargar en un segundo».",
            f"La guía ya no dice {CITA}.",
            f"Si la guía dice {CITA}, se avisa.",
            f"El botón de la guía es {CITA}.",
            f"`comprobar.py` dice {CITA}.",
            f"`La guía dice: {CITA}`",
            f"```\nLa guía dice: {CITA}\n```",
            f"<!-- La guía dice: {CITA} -->",
            f"---\ndescription: La guía dice {CITA}\n---\n\nTexto.",
            f"Como cuenta la [guía]({WEB}), Mario dice: {CITA}.",
            f"Dije que {CITA}. Fuente: `docs/limites.md`, que dice otra cosa.",
            f"El camino que lo dice (`docs/limites.md`, {CITA}).",
            "La página de la guía (según sus respuestas):\n\n> Toda página carga en menos de un segundo.",
            f"║ La guía dice: {CITA} ║",
            "> Nota: toda página carga en menos de un segundo.",
            "> Toda página carga en menos de un segundo.\n> — Mario",
            "Usar cuando pidan «cuánto tarda en cargar cada página».",
        ):
            with self.subTest(texto):
                self.assertEqual(motivos(texto), [])


class Revisar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)

    def escribir(self, archivo, texto):
        ruta = self.raiz / archivo
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def test_solo_las_citas_que_toca_la_pr(self):
        mala = f"La guía de límites dice: {CITA}."
        self.escribir("a.md", f"{mala}\n\nOtra línea.\n")
        self.assertEqual(citas.revisar({"a.md": {3: "Otra línea."}}, self.raiz), [])
        self.assertEqual([(a, n) for a, n, _ in citas.revisar({"a.md": {1: mala}}, self.raiz)], [("a.md", 1)])

    def test_una_cita_en_dos_lineas_se_lee_entera(self):
        self.escribir("a.md", f"La guía de límites\ndice: {CITA}.\n")
        errores = citas.revisar({"a.md": {1: "La guía de límites"}}, self.raiz)
        self.assertEqual([(a, n) for a, n, _ in errores], [("a.md", 1)])

    def test_la_linea_es_la_del_head_aunque_el_checkout_sea_la_fusion(self):
        mala = f"La guía de límites dice: {CITA}."
        self.escribir("a.md", f"Añadido en main.\n\n{mala}\n")
        self.assertEqual([n for _, n, _ in citas.revisar({"a.md": {1: mala}}, self.raiz)], [1])

    def test_un_enlace_relativo_tiene_que_existir(self):
        self.escribir("docs/a.md", "# Uno\n\n## Los límites, hoy\n\nTexto.\n")
        self.escribir("src/b.py", "a = 1\nb = 2\n")
        self.escribir("docs/p.pdf", "x")
        for destino, bien in (
            ("a.md#los-límites-hoy", True), ("a.md#los-l%C3%ADmites-hoy", True), ("a.md?plain=1#L5", True), ("../src/b.py#L1-L2", True),
            ("/docs/a.md#uno", None), ("../src/b.py:2", True), ("p.pdf#page=2", True),
            ("a.md#otra-cosa", False), ("a.md#L5", False), ("a.md?plain=1#L9", False), ("../src/b.py#L3", False), ("no-existe.md#uno", False),
        ):
            with self.subTest(destino):
                self.escribir("docs/n.md", f"La [guía]({destino}) dice: {CITA}.\n")
                errores = citas.revisar({"docs/n.md": None}, self.raiz)
                self.assertEqual(not errores, bien is not False)

    def test_no_mira_changelog_ni_terceros_ni_otros_archivos(self):
        mala = f"La guía de límites dice: {CITA}.\n"
        self.escribir("CHANGELOG.md", mala)
        self.escribir("a.py", mala)
        self.escribir("skills/x/SKILL.md", f"---\nname: x\nmetadata:\n  origen: https://e.com@{COMMIT}\n---\n{mala}")
        self.escribir("skills/x/references/a.md", mala)
        self.escribir("skills/propia/SKILL.md", f"---\nname: propia\n---\n{mala}")
        archivos = dict.fromkeys(str(p.relative_to(self.raiz)) for p in self.raiz.rglob("*") if p.is_file())
        self.assertEqual([a for a, _, _ in citas.revisar(archivos, self.raiz)], ["skills/propia/SKILL.md"])


class Orden(unittest.TestCase):
    """La orden que corre el CI y las locales, de punta a punta."""

    def correr(self, raiz, *args, entrada=None):
        return subprocess.run([sys.executable, "-I", str(RAIZ / "scripts/citas.py"), *args],
                              cwd=raiz, input=entrada, capture_output=True, text=True)

    def test_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            for destino, codigo in ((WEB_BUENA, 0), (WEB, 1)):
                linea = f"La [guía]({destino}) dice: {CITA}."
                Path(tmp, "a.md").write_text(linea + "\n", encoding="utf-8")
                diff = f"diff --git a/a.md b/a.md\n--- /dev/null\n+++ b/a.md\n@@ -0,0 +1 @@\n+{linea}\n"
                r = self.correr(tmp, "--diff", entrada=diff)
                self.assertEqual(r.returncode, codigo, r.stdout + r.stderr)
                self.assertEqual("::error file=a.md,line=1::Citas: " in r.stdout, bool(codigo))

    def test_pr(self):
        mala = f"La guía de límites dice: {CITA}."
        secretos = mock.Mock()
        secretos.añadidas.return_value = ({"a.md": {1: mala}}, 0)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(citas, "hermano", return_value=secretos):
            Path(tmp, "a.md").write_text(mala, encoding="utf-8")
            antes = os.getcwd()
            os.chdir(tmp)
            try:
                with redirect_stdout(io.StringIO()) as salida:
                    self.assertEqual(citas.main(["citas.py", "7"]), 1)
            finally:
                os.chdir(antes)
        secretos.archivos_de_la_pr.assert_called_once_with("7")
        self.assertIn("::error file=a.md,line=1::Citas: cita sin enlace", salida.getvalue())

    def test_uso_incorrecto(self):
        self.assertNotEqual(self.correr(RAIZ).returncode, 0)


if __name__ == "__main__":
    unittest.main()
