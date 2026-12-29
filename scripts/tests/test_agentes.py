"""El instalador de `agentes/` escribe solo lo suyo en cada agente, y el hook de Antigravity deniega lo de denegar.json."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from fnmatch import fnmatchcase
from pathlib import Path

AGENTES = Path(__file__).resolve().parents[2] / "agentes"
DENEGADAS = [".env", "sub/.env", "/x/.env", ".env.local", "sub/.env.e", ".env.examples", ".env.", "sub/.env.", "secrets/a", "/x/secrets/b/c"]
LEGIBLES = ["a.txt", ".env.example", "sub/.env.example", "x.env.md", "secrets.py", ".envrc"]


class Casa(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.casa = Path(tmp.name)
        shutil.copytree(AGENTES, self.casa / ".agents")

    def poner(self, ruta, texto):
        r = self.casa / ruta
        r.parent.mkdir(parents=True, exist_ok=True)
        r.write_text(texto, encoding="utf-8")
        return r

    def leer(self, ruta):
        return (self.casa / ruta).read_text(encoding="utf-8")

    def instalar(self, *args, rc=0):
        p = subprocess.run([sys.executable, "-I", str(self.casa / ".agents/permisos/instalar.py"), *args],
                           env={**os.environ, "HOME": str(self.casa)}, capture_output=True, text=True)
        self.assertEqual(p.returncode, rc, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def foto(self):
        return {str(p): os.readlink(p) if p.is_symlink() else p.read_bytes()
                for p in self.casa.rglob("*") if p.is_symlink() or p.is_file()}


class Instalador(Casa):
    def setUp(self):
        super().setUp()
        self.poner(".claude/settings.json", '{"model": "x", "permissions": {"deny": ["Agent(claude)"]}}')
        self.poner(".claude/rules/pstack-models.md", "viejo")
        perfil = self.casa / ".config/orca/claude-profiles/p1/home"
        self.poner(".config/orca/claude-profiles/p1/home/settings.json", "{}")
        (perfil / "rules").symlink_to(self.casa / ".claude/rules")
        self.poner(".codex/config.toml", 'model = "m"\n\n[tui]\nx = 1\n').chmod(0o600)
        self.poner(".config/opencode/opencode.json", '{"provider": {"a": 1}, "permissions": [{"action": "shell", "resource": "*", "effect": "ask"}]}')
        self.poner(".gemini/config/hooks.json", '{"orca-status": {"Stop": []}}')

    def test_comprobar_no_escribe_y_falla_hasta_instalar(self):
        antes = self.foto()
        self.instalar("--comprobar", rc=1)
        self.assertEqual(antes, self.foto())
        self.instalar()
        self.instalar("--comprobar")

    def test_dos_veces_deja_lo_mismo(self):
        self.instalar()
        antes = self.foto()
        self.instalar()
        self.assertEqual(antes, self.foto())

    def test_conserva_lo_ajeno(self):
        self.instalar()
        for s in (".claude/settings.json", ".config/orca/claude-profiles/p1/home/settings.json"):
            deny = json.loads(self.leer(s))["permissions"]["deny"]
            self.assertEqual([p for p in deny if p.startswith("Read(")], [
                "Read(//**/.env)", "Read(//**/secrets/**)", "Read(**/.env.*)", "Read(!**/.env.example)"])
        claude = json.loads(self.leer(".claude/settings.json"))
        self.assertEqual((claude["model"], claude["permissions"]["deny"][0]), ("x", "Agent(claude)"))
        self.assertEqual(self.leer(".claude/rules/pstack-models.md.anterior"), "viejo")
        self.assertTrue((self.casa / ".claude/rules/comunes.md").is_symlink())
        toml = tomllib.loads(self.leer(".codex/config.toml"))
        self.assertEqual((toml["model"], toml["tui"], toml["default_permissions"]), ("m", {"x": 1}, "comun"))
        self.assertEqual((self.casa / ".codex/config.toml").stat().st_mode & 0o777, 0o600)
        oc = json.loads(self.leer(".config/opencode/opencode.json"))
        self.assertEqual((oc["provider"], oc["permissions"][0]["effect"]), ({"a": 1}, "ask"))
        self.assertEqual(set(json.loads(self.leer(".gemini/config/hooks.json"))), {"orca-status", "agents-denegar", "agents-ordenes"})

    def test_falta_una_regla_y_comprobar_falla(self):
        self.instalar()
        for ruta, viejo in ((".claude/settings.json", "Read(//**/.env)"), (".codex/config.toml", "**/.env\" = \"deny"),
                            (".config/opencode/opencode.json", "*/.env.*"), (".gemini/config/hooks.json", "hook-antigravity")):
            with self.subTest(ruta):
                bueno = self.leer(ruta)
                self.poner(ruta, bueno.replace(viejo, viejo.replace("env", "otro").replace("hook-", "x-")))
                self.assertIn(ruta, self.instalar("--comprobar", rc=1))
                self.poner(ruta, bueno)

    def test_reglas_del_nucleo_en_claude_frenan_las_comunes(self):
        nucleo = self.casa / ".claude/rules/mario-nucleo.md"
        nucleo.symlink_to(self.poner("nucleo.md", "núcleo"))
        self.assertIn("no se instala comunes.md", self.instalar())
        self.assertFalse((self.casa / ".claude/rules/comunes.md").exists())
        self.assertTrue((self.casa / ".claude/rules/pstack-models.md").is_symlink())
        self.assertIn("no se instala comunes.md", self.instalar("--comprobar", rc=1))
        nucleo.unlink()
        self.instalar()
        self.assertTrue((self.casa / ".claude/rules/comunes.md").is_symlink())
        self.instalar("--comprobar")

    def test_agents_md_del_nucleo_en_opencode_frena_las_comunes(self):
        def instrucciones():
            return json.loads(self.leer(".config/opencode/opencode.json"))["instructions"]
        comunes, pstack = "~/.agents/reglas/comunes.md", "~/.agents/reglas/pstack-models.md"
        agents = self.casa / ".config/opencode/AGENTS.md"
        agents.symlink_to(self.poner("mario-nucleo/main/REGLAS-GLOBALES.md", "núcleo"))
        self.assertIn("no se instala comunes.md", self.instalar())
        self.assertEqual(instrucciones(), [pstack])
        self.assertIn("no se instala comunes.md", self.instalar("--comprobar", rc=1))
        agents.unlink()
        agents.symlink_to(self.poner("otro.md", "ajeno"))
        self.instalar()
        self.assertEqual(sorted(instrucciones()), [comunes, pstack])
        self.instalar("--comprobar")

    def test_regla_sin_trigger_no_llega_a_antigravity(self):
        self.instalar()
        self.instalar("--comprobar")
        for nombre in ("comunes.md", "pstack-models.md"):
            with self.subTest(nombre):
                ruta = f".agents/reglas/{nombre}"
                bueno = self.leer(ruta)
                for malo in (bueno.removeprefix("---\ntrigger: always_on\n---\n"), bueno.replace("always_on", "manual")):
                    self.assertNotEqual(malo, bueno)
                    self.poner(ruta, malo)
                    self.assertIn(f"{nombre}: Antigravity la descarta", self.instalar("--comprobar", rc=1))
                self.poner(ruta, bueno)
                self.instalar("--comprobar")

    def test_agents_md_enlazado_no_se_toca(self):
        nucleo = self.poner("nucleo.md", "núcleo")
        (self.casa / ".codex/AGENTS.md").symlink_to(nucleo)
        self.assertIn("Aviso", self.instalar())
        self.assertEqual(self.leer("nucleo.md"), "núcleo")
        self.instalar("--comprobar")

    def test_agents_md_propio_conserva_su_texto(self):
        self.poner(".codex/AGENTS.md", "# Mío\n")
        self.instalar()
        self.assertTrue(self.leer(".codex/AGENTS.md").startswith("# Mío\n"))
        self.assertIn("# Reglas comunes de Mario", self.leer(".codex/AGENTS.md"))
        self.assertNotIn("trigger: always_on", self.leer(".codex/AGENTS.md"))

    def test_un_archivo_malo_no_deja_escribir_ninguno(self):
        for ruta, malo in ((".gemini/config/hooks.json", "{"), (".codex/config.toml", 'sandbox_mode = "read-only"\n')):
            with self.subTest(ruta):
                bueno = self.leer(ruta)
                self.poner(ruta, malo)
                antes = self.foto()
                self.instalar(rc=1)
                self.assertEqual(antes, self.foto())
                self.poner(ruta, bueno)

    def test_patrones_de_codex_y_opencode(self):
        self.instalar()
        sistema = tomllib.loads(self.leer(".codex/config.toml"))["permissions"]["comun"]["filesystem"]
        perfil = sistema[":workspace_roots"]
        # Fuera del workspace, los mismos patrones sobre la carpeta personal.
        self.assertEqual({k: v for k, v in sistema.items() if k.startswith("~")}, {"~/" + p: "deny" for p in perfil})
        permisos = json.loads(self.leer(".config/opencode/opencode.json"))["permissions"]

        def codex(ruta):
            return any(fnmatchcase("/" + ruta.lstrip("/"), p.replace("**/", "*/", 1)) for p in perfil)

        def opencode(ruta):
            return [r["effect"] for r in permisos if r["action"] == "read" and fnmatchcase(ruta, r["resource"])][-1:] == ["deny"]
        for f in (codex, opencode):
            for ruta in DENEGADAS:
                self.assertTrue(f(ruta), (f.__name__, ruta))
            for ruta in LEGIBLES:
                self.assertFalse(f(ruta), (f.__name__, ruta))

    def test_shell_de_opencode(self):
        self.instalar()
        permisos = json.loads(self.leer(".config/opencode/opencode.json"))["permissions"]

        def shell(orden):
            return [r["effect"] for r in permisos if r["action"] == "shell" and fnmatchcase(orden, r["resource"])][-1]
        for ruta in DENEGADAS:
            for orden in (f"cat {ruta}", f"cat '{ruta}'", f'head -1 "{ruta}" a.txt'):
                self.assertEqual(shell(orden), "deny", orden)
        for orden in ("cat a.txt", "grep process.env src/a.js", "cat secrets.py"):
            self.assertEqual(shell(orden), "ask", orden)


class Hook(Casa):
    def orden(self):
        (self.casa / ".gemini/config").mkdir(parents=True)
        self.instalar()
        return json.loads(self.leer(".gemini/config/hooks.json"))["agents-denegar"]["PreToolUse"][0]["hooks"][0]["command"]

    def pedir(self, orden, entrada):
        p = subprocess.run(["sh", "-c", orden], input=entrada, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        return json.loads(p.stdout).get("decision")

    def test_decisiones(self):
        orden = self.orden()

        def llamada(nombre, **args):
            return self.pedir(orden, json.dumps({"toolCall": {"name": nombre, "args": args}}))
        for r in DENEGADAS:
            self.assertEqual(llamada("read_file", Path=r), "deny", r)
            self.assertEqual(llamada("run_command", CommandLine=f"cat a.txt && cat '{r}'"), "deny", r)
        for r in LEGIBLES:
            self.assertIsNone(llamada("read_file", Path=r), r)
            self.assertIsNone(llamada("run_command", CommandLine=f"cat {r}"), r)
        self.assertEqual(llamada("run_command", CommandLine="cat .e*"), "deny")
        self.assertIsNone(llamada("run_command", CommandLine="ls *.py"))
        self.assertIsNone(llamada("write_file", Path="a.md", Content=".env"))

    def test_ante_un_fallo_deniega(self):
        orden = self.orden()
        self.assertEqual(self.pedir(orden, "no es json"), "deny")
        (self.casa / ".agents/permisos/denegar.json").unlink()
        self.assertEqual(self.pedir(orden, '{"toolCall": {"args": {}}}'), "deny")
        (self.casa / ".agents/permisos/hook-antigravity.py").unlink()
        self.assertEqual(self.pedir(orden, "{}"), "deny")


if __name__ == "__main__":
    unittest.main()
