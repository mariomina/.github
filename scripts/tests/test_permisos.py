"""Las órdenes de `agentes/permisos/denegar.json` llegan a cada agente, y con-el-si.py solo fusiona con el sí de Mario."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from fnmatch import fnmatchcase
from pathlib import Path

PERMISOS = Path(__file__).resolve().parents[2] / "agentes/permisos"
# Las de la sección 3 de la propuesta, tal cual, y con argumentos alrededor.
DENEGADAS = [
    "gh repo delete", "gh repo delete o/r --yes", "gh repo archive o/r", "git push --force", "git push origin x --force",
    "git push -f", "git push -f origin x", "git push origin x -f", "git push origin main", "git push -u origin main",
    "gh release create v1", "git push --tags", "git push origin --tags", "gh secret", "gh secret set X",
    "gh api -X DELETE repos/o/r", "gh api repos/o/r -X DELETE", "gh api -X PUT x", "gh api -X PATCH x -f a=b",
    "gh pr merge", "gh pr merge 5 --squash"]
PERMITIDAS = [
    "git push", "git push -u origin rama", "git push origin maint", "git push --force-with-lease origin rama",
    "gh pr view 5", "gh pr create --title x", "gh api repos/o/r", "gh release view v1", "gh repo view", "git status",
    "python3 -I ~/.agents/permisos/con-el-si.py --item 1 --pr o/r#2"]


def modulo(nombre):
    spec = importlib.util.spec_from_file_location(nombre.replace("-", "_"), PERMISOS / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Casa(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.casa = Path(tmp.name).resolve()
        shutil.copytree(PERMISOS.parent, self.casa / ".agents")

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
        return {str(p): p.read_bytes() for p in self.casa.rglob("*") if p.is_file()}


class Instalador(Casa):
    PERFIL = ".config/orca/claude-profiles/p1/home/settings.json"

    def test_sin_automejora_no_instala_y_lo_dice(self):
        shutil.rmtree(self.casa / ".agents" / "automejora")
        self.assertIn("automejora/registrar.py", self.instalar(rc=1))

    def test_la_instalacion_trae_el_registrador(self):
        self.assertTrue((self.casa / ".agents" / "automejora" / "registrar.py").is_file())
        self.instalar()

    def setUp(self):
        super().setUp()
        self.poner(".claude/settings.json", json.dumps({
            "model": "x", "permissions": {"deny": ["Agent(claude)"]}, "autoMode": {"allow": ["$defaults", "mía"]},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}}))
        self.poner(self.PERFIL, "{}")
        (self.casa / ".codex").mkdir()
        self.poner(".config/opencode/opencode.json",
                   '{"provider": {"a": 1}, "permissions": [{"action": "shell", "resource": "*", "effect": "ask"}]}')
        self.poner(".gemini/config/hooks.json", '{"orca-status": {"Stop": []}}')

    def test_comprobar_no_escribe_y_dos_veces_deja_lo_mismo(self):
        antes = self.foto()
        self.instalar("--comprobar", rc=1)
        self.assertEqual(antes, self.foto())
        self.instalar()
        instalado = self.foto()
        self.assertIn("Todo al día", self.instalar())
        self.instalar("--comprobar")
        self.assertEqual(instalado, self.foto())

    def test_conserva_lo_ajeno(self):
        self.instalar()
        c = json.loads(self.leer(".claude/settings.json"))
        self.assertEqual((c["model"], c["permissions"]["deny"][0], c["autoMode"]["allow"][:2], len(c["autoMode"]["allow"])),
                         ("x", "Agent(claude)", ["$defaults", "mía"], 3))
        self.assertEqual([g["matcher"] for g in c["hooks"]["PreToolUse"]], ["Bash", "Edit|Write"])
        perfil = json.loads(self.leer(self.PERFIL))["autoMode"]["allow"]
        self.assertEqual((perfil[0], len(perfil)), ("$defaults", 2))
        oc = json.loads(self.leer(".config/opencode/opencode.json"))
        self.assertEqual((oc["provider"], oc["permissions"][0]["effect"]), ({"a": 1}, "ask"))
        self.assertEqual({"orca-status", "agents-denegar", "agents-ordenes"}, set(json.loads(self.leer(".gemini/config/hooks.json"))))

    def test_una_frase_vieja_se_sustituye(self):
        self.instalar()
        frase = self.casa / ".agents/permisos/frase-automode.txt"
        frase.write_text("Nueva: ~/.agents/permisos/con-el-si.py", encoding="utf-8")
        self.instalar()
        self.assertEqual(json.loads(self.leer(".claude/settings.json"))["autoMode"]["allow"],
                         ["$defaults", "mía", "Nueva: ~/.agents/permisos/con-el-si.py"])

    def test_un_archivo_malo_no_deja_escribir_ninguno(self):
        self.poner(".gemini/config/hooks.json", "{")
        antes = self.foto()
        self.instalar(rc=1)
        self.assertEqual(antes, self.foto())

    def test_agente_sin_carpeta_se_omite(self):
        shutil.rmtree(self.casa / ".codex")
        self.instalar()
        self.assertFalse((self.casa / ".codex").exists())

    def test_ordenes_en_claude_y_opencode(self):
        self.instalar()
        c = json.loads(self.leer(".claude/settings.json"))["permissions"]
        oc = json.loads(self.leer(".config/opencode/opencode.json"))["permissions"]

        def casa(orden, patron):  # un ` *` final casa sin argumentos si es el único comodín
            sola = patron.endswith(" *") and patron.count("*") == 1 and orden == patron[:-2]
            return sola or fnmatchcase(orden, patron)

        def claude(orden, lista="deny"):
            return any(casa(orden, p[5:-1]) for p in c[lista] if p.startswith("Bash("))

        def opencode(orden):
            return [r["effect"] for r in oc if r["action"] == "shell" and casa(orden, r["resource"])][-1] == "deny"
        for deniega in (claude, opencode):
            for orden in DENEGADAS:
                self.assertTrue(deniega(orden), (deniega.__name__, orden))
            for orden in PERMITIDAS:
                self.assertFalse(deniega(orden), (deniega.__name__, orden))
        self.assertTrue(claude(PERMITIDAS[-1], "allow"))
        self.assertIn("Edit(~/.agents/permisos/**)", c["deny"])

    def test_codex_deniega_cada_orden(self):
        self.instalar()
        reglas = self.leer(".codex/rules/agents-ordenes.rules")
        patrones = [json.loads(p) for p in re.findall(r"pattern = (\[.*?\])", reglas)]
        self.assertEqual(len(patrones), reglas.count('decision = "forbidden"'))
        api = ["gh api -X DELETE repos/o/r", "gh api repos/a/b -X DELETE", "gh api repos/a/b -f a=b --method PATCH",
               "gh api -XPUT repos/a/b", "gh api repos/a/b --method=DELETE"]
        # Codex mira solo el principio: con algo entre `push` y la opción, no la ve.
        casos = {o: True for o in [*DENEGADAS, *api, "gh api repos/o/r"]}
        casos.update(dict.fromkeys(("git push origin x --force", "git push origin x -f", "git push -u origin main",
                                    "git push origin --tags"), False))
        casos.update({o: False for o in PERMITIDAS if not o.startswith("gh api")})
        codex = shutil.which("codex")  # en el CI no está: allí se compara el principio aquí
        for orden, deniega in casos.items():
            palabras = orden.split()
            self.assertEqual(any(palabras[:len(p)] == p for p in patrones), deniega, orden)
            if codex and orden.startswith("gh"):
                p = subprocess.run([codex, "execpolicy", "check", "-r", str(self.casa / ".codex/rules/agents-ordenes.rules"),
                                    "--", *palabras], capture_output=True, text=True)
                self.assertEqual(json.loads(p.stdout).get("decision") == "forbidden", deniega, (orden, p.stderr))


class Hook(Casa):
    def pedir(self, agente, llamada):
        p = subprocess.run(["sh", "-c", self.orden(agente)], input=llamada if isinstance(llamada, str) else json.dumps(llamada),
                           env={**os.environ, "HOME": str(self.casa)}, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        r = json.loads(p.stdout)
        return r.get("decision") or r.get("hookSpecificOutput", {}).get("permissionDecision")

    def orden(self, agente):
        ruta, clave = {"claude": (".claude/settings.json", "hooks"),
                       "antigravity": (".gemini/config/hooks.json", "agents-ordenes")}[agente]
        if not (self.casa / ruta).exists():
            (self.casa / ruta).parent.mkdir(parents=True, exist_ok=True)
            self.instalar()
        return json.loads(self.leer(ruta))[clave]["PreToolUse"][-1]["hooks"][0]["command"]

    def agy(self, nombre, **args):
        return self.pedir("antigravity", {"toolCall": {"name": nombre, "args": args}})

    def test_ordenes_en_antigravity(self):
        for orden in DENEGADAS:
            self.assertEqual(self.agy("run_command", CommandLine=orden), "deny", orden)
        for orden in (*PERMITIDAS, "git commit -m 'explica gh pr merge'", "cat <<E\nit's gh\nE"):
            self.assertIsNone(self.agy("run_command", CommandLine=orden), orden)
        for orden in ("true && gh pr merge 5", "GH_TOKEN=x timeout 5 /usr/bin/gh pr merge 5", "x=$(gh pr merge 5)",
                      "ls\ngh pr merge 5", "gh pr \\\n merge 5", "gh 'pr' \"merge\" 5", "echo it's; gh pr merge 5"):
            self.assertEqual(self.agy("run_command", CommandLine=orden), "deny", orden)

    def test_ediciones(self):
        ajustes = self.poner("r/.claude/settings.json", '{"model": "a", "permissions": {"deny": ["x"]}}')
        comentado = self.poner("r/.vscode/settings.json", '{"a": 1, // x\n}')

        def editar(ruta, viejo, nuevo):
            c = self.pedir("claude", {"tool_name": "Edit", "cwd": str(self.casa), "tool_input": {
                "file_path": str(ruta), "old_string": viejo, "new_string": nuevo}})
            a = self.agy("edit_file", Path=str(ruta), Target=viejo, Replacement=nuevo)
            self.assertEqual(c, a, (ruta, nuevo))
            return c

        def escribir(ruta, texto):
            c = self.pedir("claude", {"tool_name": "Write", "tool_input": {"file_path": str(ruta), "content": texto}})
            self.assertEqual(c, self.agy("write_file", Path=str(ruta), Content=texto), (ruta, texto))
            return c
        self.assertIsNone(editar(ajustes, '"a"', '"b"'))
        self.assertEqual(editar(ajustes, '["x"]', "[]"), "deny")
        self.assertEqual(editar(ajustes, '"model": "a"', '"sandbox": {}'), "deny")
        self.assertEqual(editar(ajustes, '"model": "a"', '"autoMode": {"allow": ["y"]}'), "deny")
        self.assertEqual(escribir(ajustes, "{}"), "deny")
        self.assertIsNone(escribir(ajustes, '{"permissions": {"deny": ["x"]}}'))
        self.assertIsNone(escribir(self.casa / "n/settings.json", '{"model": "a"}'))
        self.assertEqual(escribir(self.casa / "n/settings.json", '{"permissions": {}}'), "deny")
        self.assertEqual(escribir(ajustes, '{"permissions": roto'), "deny")
        self.assertIsNone(editar(comentado, "1", "2"))
        self.assertIsNone(escribir(self.casa / "a.md", '"permissions"'))

    def test_carpeta_de_permisos_en_antigravity(self):
        (self.casa / "atajo").symlink_to(self.casa / ".agents")
        for ruta in ("~/.agents/permisos/denegar.json", str(self.casa / "atajo/permisos/nuevo.py")):
            self.assertEqual(self.agy("write_file", Path=ruta, Content="x"), "deny", ruta)
            self.assertIsNone(self.agy("read_file", Path=ruta), ruta)

    def test_ante_un_fallo_deniega(self):
        self.orden("claude"), self.orden("antigravity")
        for quitar in (None, "denegar.json", "hook-ordenes.py"):
            if quitar:
                (self.casa / ".agents/permisos" / quitar).unlink()
            for agente in ("claude", "antigravity"):
                self.assertEqual(self.pedir(agente, "no es json"), "deny", (quitar, agente))


HEAD, FUSION = "a" * 40, "b" * 40
# `gh` y `orca-ide` falsos: responden lo que dice estado.json y apuntan cada orden en ordenes.txt.
FALSO = """#!{python}
import json, os, sys
casa, a = {casa!r}, sys.argv[1:]
e = json.load(open(casa + "/estado.json"))
print(json.dumps([os.path.basename(sys.argv[0]), *a]), file=open(casa + "/ordenes.txt", "a"))
if a[:3] == ["bot", "item", "show"]:
    print(json.dumps({{"ok": True, "result": {{"events": e["eventos"]}}}}))
elif a[:3] == ["bot", "item", "comment"]:
    print(json.dumps({{"ok": e["comenta"], "result": {{}}, "error": "x"}}))
elif a[:3] == ["bot", "item", "set"]:
    print(json.dumps({{"ok": e["comenta"], "result": {{}}, "error": "x"}}))
elif a[:2] == ["pr", "diff"]:  # como gh: solo el nombre nuevo
    for f in e["archivos"]:
        print(f[0] if isinstance(f, list) else f)
elif a[:2] == ["pr", "view"]:
    fusionada = e["fusiona"] and '"merge"' in open(casa + "/ordenes.txt").read()
    print(json.dumps({{**e["pr"], **({{"state": "MERGED", "mergeCommit": {{"oid": {fusion!r}}}}} if fusionada else {{}})}}))
elif a[:2] == ["pr", "checks"]:
    checks = [{{"name": "c", "bucket": b}} if isinstance(b, str) else b for b in e["ci"]]
    print(json.dumps(checks))
    sys.exit(any(c["bucket"] != "pass" for c in checks))
elif a[0] == "api" and "/issues?state=open" in a[1]:
    if e["issues"] is None:
        sys.exit("HTTP 502")
    for i in e["issues"]:
        print(json.dumps(i))
elif a[0] == "api" and "/files?" in a[1]:
    for f in e["archivos"]:
        print(json.dumps(f if isinstance(f, list) else [f, None]))
elif a[0] == "api" and "/contents/AGENTS.md?ref=main" in a[1]:
    sys.exit(e["agents"]) if e["agents"].startswith("gh:") else print(e["agents"])
elif a[0] == "api":
    for v in e["veredictos"]:
        print(json.dumps(v))
elif a[:2] == ["pr", "merge"]:
    sys.exit(not e["fusiona"])
"""


def evento(texto, actor="owner", id="e9", **datos):
    return {"id": id, "kind": "commented", "actor": {"kind": actor}, "data": {"text": texto, **datos}}


def respuesta(texto, *preguntas, **datos):
    """La pregunta de un bot y la respuesta de Mario, con los campos que da `orca bot item show --json`."""
    ask = {"questions": [{"prompt": p, "options": [{"label": "Sí"}, {"label": "No"}], "recommended": 0} for p in preguntas]}
    return [evento("Contexto.\n\n" + "\n".join(preguntas), "bot", id="e8", ask=ask),
            evento(texto, requestId="needs-you:e8:0", answers="e8", **datos)]


def veredicto(cual="PASS", head=HEAD, app=5854452, hora="1", editado=None):
    return {"app": app, "body": f"## Veredicto: {cual}\nHead verificado: {head}\n", "created_at": hora,
            "updated_at": editado or hora}


def issue(titulo, pr=False):
    return {"title": titulo, "number": 9, "pr": pr}


class ConElSi(Casa):
    def setUp(self):
        super().setUp()
        for nombre in ("gh", "orca-ide"):
            self.poner(f"bin/{nombre}", FALSO.format(python=sys.executable, casa=str(self.casa), fusion=FUSION)).chmod(0o755)

    def pedir(self, *args, **cambios):
        archivos = cambios.get("archivos", ["README.md"])
        estado = {"archivos": archivos, "agents": "gh: Not Found (HTTP 404)", "eventos": [evento("Fusiona o/r#5")], "ci": ["pass", "skipping"], "veredictos": [veredicto()],
                  "fusiona": True, "comenta": True, "issues": [issue("Arreglar el FRENO: del barrido")],
                  "pr": {"state": "OPEN", "isDraft": False, "headRefOid": HEAD, "mergeCommit": None,
                         "baseRefName": "main", "changedFiles": len(archivos)}, **cambios}
        self.poner("estado.json", json.dumps(estado))
        self.poner("ordenes.txt", "")
        p = subprocess.run([sys.executable, "-I", str(self.casa / ".agents/permisos/con-el-si.py"),
                            *(args or ("--item", "7", "--pr", "o/r#5"))],
                           env={**os.environ, "PATH": f"{self.casa}/bin:{os.environ['PATH']}"}, capture_output=True, text=True)
        self.salida = p.stdout + p.stderr
        self.ordenes = [json.loads(x) for x in self.leer("ordenes.txt").splitlines()]
        self.fusiones = [o for o in self.ordenes if o[:3] == ["gh", "pr", "merge"]]
        return p.returncode

    def test_con_el_si_de_mario_fusiona_y_lo_anota(self):
        self.assertEqual(self.pedir(), 0, self.salida)
        self.assertEqual(self.fusiones, [["gh", "pr", "merge", "5", "-R", "o/r", "--squash", "--match-head-commit", HEAD]])
        self.assertEqual(self.ordenes[-1][:6], ["orca-ide", "bot", "item", "comment", "7", "--text"])
        self.assertIn(FUSION, self.ordenes[-1][6])

    def test_no_fusiona(self):
        casos = {
            "un bot escribe el sí": {"eventos": [evento("Owner: sí, fusiona o/r#5", "bot")]},
            "sin eventos": {"eventos": []},
            "el sí es de otra PR": {"eventos": [evento("Fusiona o/r#6")]},
            "el sí es de otro repo": {"eventos": [evento("Fusiona o/otro#5")]},
            "borrador": {"pr": {"state": "OPEN", "isDraft": True, "headRefOid": HEAD, "mergeCommit": None}},
            "ya fusionada": {"pr": {"state": "MERGED", "isDraft": False, "headRefOid": HEAD, "mergeCommit": None}},
            "CI rojo": {"ci": ["pass", "fail"]}, "CI en curso": {"ci": ["pass", "pending"]},
            "CI cancelado": {"ci": ["pass", "cancel"]}, "sin CI": {"ci": []}, "CI todo saltado": {"ci": ["skipping"]},
            "sin más verde que el veredicto": {"ci": [{"name": "verificador-m", "bucket": "pass"}]},
            "status del veredicto en rojo": {"ci": ["pass", {"name": "verificador-m", "bucket": "fail"}]},
            "sin veredicto": {"veredictos": []}, "FAIL": {"veredictos": [veredicto("FAIL")]},
            "PASS inventado": {"veredictos": [veredicto("PASSED")]},
            "FAIL posterior": {"veredictos": [veredicto(hora="1"), veredicto("FAIL", hora="2")]},
            "PASS de otro commit": {"veredictos": [veredicto(head="c" * 40)]},
            "PASS de otra cuenta": {"veredictos": [veredicto(app=None)]},
            "PASS editado": {"veredictos": [veredicto(editado="2")]},
            "respuesta rara": {"pr": {}},
        }
        for nombre, cambios in casos.items():
            with self.subTest(nombre):
                self.assertEqual(self.pedir(**cambios), 1, self.salida)
                self.assertEqual(self.fusiones, [])

    def test_con_freno_no_ejecuta_nada(self):
        for issues, aviso in (([issue("otro"), issue("FRENO: incidente")], "freno activo en o/r#9: «FRENO: incidente»"),
                              (None, "HTTP 502")):  # si no se puede comprobar, tampoco
            with self.subTest(aviso):
                self.assertEqual(self.pedir(issues=issues), 1)
                self.assertIn(aviso, self.salida)
                self.assertEqual([o[:2] for o in self.ordenes], [["gh", "api"]])  # solo la consulta del freno
                self.assertIn("repos/o/r/issues?state=open", self.ordenes[0][2])

    def test_sin_freno_fusiona_igual(self):
        for issues in ([], [issue("otro")], [issue("FRENO: título de una PR", pr=True)]):
            with self.subTest(issues):
                self.assertEqual(self.pedir(issues=issues), 0, self.salida)
                self.assertEqual(len(self.fusiones), 1)

    AGENTS = ("- Rutas protegidas (las fusiona Mario, `CONTRIBUTING.md`): `AGENTS.md`, `scripts/` y `git/`, por el CI.\n"
              "- Otra regla con `docs/`.")

    def test_ruta_protegida_nombrada_fusiona(self):
        si, ci = evento("Fusiona o/r#5"), ".github/workflows/ci.yml"
        casos = {
            "la carpeta, en el comentario de un bot": ([ci], [evento("Toca `.github/workflows/`.", "bot"), si]),
            "la carpeta sin barra, en el sí": ([ci], [evento("Fusiona o/r#5, toca .github/workflows")]),
            "el archivo": ([ci], [evento(f"Cambia {ci}.", "bot"), si]),
            "en la descripción": (["scripts/a.py", "scripts/b/c.py"], [
                {"id": "e1", "kind": "made", "actor": {"kind": "bot"}, "data": {"description": "Cambia scripts/"}}, si]),
            "en la pregunta": (["scripts/a.py"], respuesta("Sí", "¿Fusiono o/r#5, toca scripts/?")),
            "no toca ninguna": (["docs/a.md", "CONTRIBUTING.md", "scripts.md", "x/AGENTS.md"], [si]),
        }
        for nombre, (archivos, eventos) in casos.items():
            with self.subTest(nombre):
                self.assertEqual(self.pedir(archivos=archivos, eventos=eventos, agents=self.AGENTS), 0, self.salida)
                self.assertEqual(len(self.fusiones), 1)

    def test_ruta_protegida_sin_nombrar_no_fusiona(self):
        si, ci = evento("Fusiona o/r#5"), ".github/workflows/ci.yml"
        casos = {
            "no la nombra": ([ci], [si], ci),
            "la palabra no es la ruta": (["scripts/a.py"], [evento("Cambia los scripts.", "bot"), si], "scripts/a.py"),
            "nombra otra": ([ci, "scripts/a.py"], [evento("Toca .github/workflows/", "bot"), si], "scripts/a.py"),
            "nombra otro archivo de la carpeta": ([ci], [evento("Toca .github/workflows/otro.yml", "bot"), si], ci),
            "nombrada después del sí": ([ci], [si, evento("Toca .github/workflows/", "bot", id="e10")], ci),
            "solo en un enlace": ([ci], [{**evento("Mira", "bot"), "data": {"links": [ci]}}, si], ci),
            "renombrada desde ella": ([["a.py", "scripts/a.py"]], [si], "scripts/a.py"),
        }
        for nombre, (archivos, eventos, falta) in casos.items():
            with self.subTest(nombre):
                self.assertEqual(self.pedir(archivos=archivos, eventos=eventos, agents=self.AGENTS), 1)
                self.assertIn("rutas protegidas que el item 7 no nombra", self.salida)
                self.assertIn(falta, self.salida)
                self.assertEqual(self.fusiones, [])

    def test_rutas_protegidas_ante_la_duda_no_fusiona(self):
        pr = {"state": "OPEN", "isDraft": False, "headRefOid": HEAD, "baseRefName": "main", "changedFiles": 3001}
        for cambios, aviso in (({"agents": "gh: HTTP 502"}, "HTTP 502"), ({"pr": pr}, "3001 archivos"),
                               ({"agents": "- Rutas protegidas: las de siempre."}, "no se entiende")):
            with self.subTest(aviso):
                self.assertEqual(self.pedir(**cambios), 1)
                self.assertIn(aviso, self.salida)
                self.assertEqual(self.fusiones, [])
        # Sin AGENTS.md, los workflows siguen protegidos.
        self.assertEqual(self.pedir(archivos=[".github/workflows/ci.yml"]), 1)
        # Con freno, nombrar la ruta no cambia nada.
        self.assertEqual(self.pedir(archivos=["AGENTS.md"], eventos=[evento("Fusiona o/r#5 (AGENTS.md)")],
                                    issues=[issue("FRENO: x")]), 1)
        self.assertEqual(len(self.ordenes), 1)

    def preguntar(self, **cambios):
        """Lo que `preguntar` manda a Orca, como lo guarda el item: el evento con la pregunta."""
        self.assertEqual(self.pedir("preguntar", "--item", "7", "--pr", "o/r#5", agents=self.AGENTS, **cambios), 0, self.salida)
        orden = self.ordenes[-1]
        self.assertEqual(orden[:7], ["orca-ide", "bot", "item", "set", "7", "--status", "needs-you"])
        self.assertEqual(orden.count("--ask"), 1)
        self.assertEqual([orden[i + 1] for i, x in enumerate(orden) if x == "--option"], ["Sí"])
        self.assertEqual(self.fusiones, [])
        return orden[orden.index("--ask") + 1]

    def test_preguntar_escribe_el_texto_que_acepta_la_comprobacion(self):
        ci = ".github/workflows/ci.yml"
        for archivos, texto in ((["docs/a.md"], "¿Fusiono o/r#5?"),
                                (["scripts/a.py", "scripts/b.py", "docs/a.md"], "¿Fusiono o/r#5, toca scripts/?"),
                                (["AGENTS.md", ci, "scripts/a.py"], "¿Fusiono o/r#5, toca .github/workflows/, AGENTS.md, scripts/?"),
                                ([["a.py", "scripts/a.py"]], "¿Fusiono o/r#5, toca scripts/?")):
            with self.subTest(texto):
                pregunta = self.preguntar(archivos=archivos)
                self.assertEqual(pregunta, texto)
                for dicho, sale in (("Sí", 0), ("No", 1), ("Sí, pero espera al eval", 1)):
                    self.assertEqual(self.pedir(archivos=archivos, agents=self.AGENTS, eventos=respuesta(dicho, pregunta)),
                                     sale, self.salida)
                    self.assertEqual(len(self.fusiones), 1 - sale)

    def test_un_push_que_cambia_las_rutas_invalida_el_si(self):
        antes = ["scripts/a.py", "AGENTS.md"]
        si = respuesta("Sí", self.preguntar(archivos=antes))
        si[0]["id"], si[1]["id"], si[1]["data"]["answers"] = "e2", "e3", "e2"  # la segunda pregunta es otro evento
        for ahora, sale in ((antes, 0), ([*antes, "scripts/otro.py", "docs/a.md"], 0),  # las mismas rutas
                            ([*antes, ".github/workflows/ci.yml"], 1), (["scripts/a.py"], 1), (["docs/a.md"], 1)):
            with self.subTest(ahora):
                # Nombrar la ruta nueva en el item no salva un sí dado a otra pregunta.
                eventos = [evento("Toca .github/workflows/", "bot", id="e1"), *si]
                self.assertEqual(self.pedir(archivos=ahora, agents=self.AGENTS, eventos=eventos), sale, self.salida)
                self.assertEqual(len(self.fusiones), 1 - sale)
                if sale:
                    nueva = self.preguntar(archivos=ahora)
                    self.assertEqual(self.pedir(archivos=ahora, agents=self.AGENTS, eventos=[*si, *respuesta("Sí", nueva)]), 0,
                                     self.salida)

    def test_preguntar_no_pregunta(self):
        for cambios in ({"issues": [issue("FRENO: x")]}, {"agents": "gh: HTTP 502"}, {"comenta": False},
                        {"pr": {"state": "MERGED", "isDraft": False}}):
            with self.subTest(cambios):
                self.assertEqual(self.pedir("preguntar", "--item", "7", "--pr", "o/r#5", **cambios), 1)
                self.assertIn("No se pregunta", self.salida)
                if cambios.get("comenta") is None:
                    self.assertFalse([o for o in self.ordenes if o[0] == "orca-ide"])

    def test_repo_a_secas_es_de_mariomina(self):
        self.assertEqual(self.pedir("preguntar", "--item", "7", "--pr", ".github#5"), 0, self.salida)
        self.assertIn("¿Fusiono .github#5?", self.ordenes[-1])
        self.assertEqual(self.ordenes[1][:6], ["gh", "pr", "view", "5", "-R", "mariomina/.github"])

    def test_pass_notes_y_un_fail_anterior_valen(self):
        self.assertEqual(self.pedir(veredictos=[veredicto("PASS+NOTES", hora="2"), veredicto("FAIL", hora="1")]), 0)

    def test_opciones_malas(self):
        for args in (["--item", "7"], ["--item", "x", "--pr", "o/r#5"], ["--item", "7", "--pr", "5"],
                     ["--item", "7", "--pr", "o/..#5"], ["borrar", "--item", "7", "--pr", "o/r#5"], ["--item", "7", "--pr", "o/r#5", "--admin"]):
            self.assertEqual(self.pedir(*args), 2)
            self.assertEqual(self.ordenes, [])

    def test_fusion_fallida_o_sin_anotar(self):
        self.assertEqual(self.pedir(fusiona=False), 1)
        self.assertEqual(self.pedir(comenta=False), 3)
        self.assertIn(FUSION, self.salida)


class Aprobacion(unittest.TestCase):
    PR = ("mariomina", ".github", 5)

    PREGUNTA = "¿Fusiono .github#5, toca scripts/?"

    def aprueba(self, *eventos):
        return modulo("con-el-si").evento_del_si(list(eventos), self.PR, self.PREGUNTA)

    def test_frases_que_aprueban(self):
        for texto in ("Fusiona mariomina/.github#5", "Sí, fusiónala: https://github.com/mariomina/.github/pull/5",
                      "Sí, apruebo fusionar .github#5 y .github#6", "La .github#5, aprobada", "Sí.\nFusiona .github#5, por favor",
                      "Fusiona .github#5, toca `AGENTS.md`, scripts/ y agentes/.", "Fusiona .github#5 (.github/workflows/)",
                      "Apruebo la PR .github#5.", "Aprobada mariomina/.GitHub#5", "mergea .github#5 cuando esté en verde"):
            self.assertEqual(self.aprueba(evento(texto)), "e9", texto)
        for texto in ("Sí", "si, hazla", "Dale", "Sí, fusiona", "Sí, fusiónala.", "Apruebo"):
            # Orca copia la pregunta en `answeredText` solo a veces.
            for copia in ({}, {"answeredText": self.PREGUNTA}):
                self.assertEqual(self.aprueba(*respuesta(texto, self.PREGUNTA, **copia)), "e9", texto)

    def test_frases_que_no_aprueban(self):
        for texto in ("Sí", "Mira .github#5", "No fusiones .github#5", "¿Puedes fusionar .github#5?", "Fusiona .github#55",
                      "Fusiona escala/.github#5", "Fusiona x.github#5", "Fusiona #5", "Todavía no apruebo .github#5"):
            self.assertIsNone(self.aprueba(evento(texto)), texto)
        for pregunta, texto in (("¿Reviso .github#5?", "Sí"), ("¿Dejo .github#5 sin fusionar?", "Sí"),
                                ("¿Cierro .github#5, que fusiona dos listas?", "Sí"), ("¿Se fusionó .github#5?", "Sí"),
                                ("¿Fusionó .github#5?", "Sí"),
                                ("¿Fusiono .github#5 o la cierro?", "Sí"), ("¿Fusiono .github#5 antes de la revisión?", "Sí"),
                                ("Van .github#5 y .github#6. ¿La fusiono?", "Sí"), ("¿Fusiono .github#6?", "Sí"),
                                # Escritas a mano: no son la pregunta de `preguntar`.
                                ("¿Fusiono .github#5?", "Sí"), ("¿Fusiono .github#5, toca agentes/?", "Sí"),
                                ("¿Fusiono .github#5, toca scripts/ (nada raro)?", "Sí"), ("¿Fusiono .github#6, toca scripts/?", "Sí"),
                                (self.PREGUNTA, "No"), (self.PREGUNTA, "Luego lo veo"), (self.PREGUNTA, "Sí?"),
                                (self.PREGUNTA, "Sí, cuando acabe la revisión"), (self.PREGUNTA, "Sí, pero solo .github#6")):
            self.assertIsNone(self.aprueba(*respuesta(texto, pregunta)), (pregunta, texto))

    def test_solo_vale_un_si_explicito(self):
        si = evento("Fusiona .github#5", id="e1")
        for texto in ("Antes de fusionar .github#5 quiero ver el eval", "Hay un conflicto de merge en .github#5, arréglalo",
                      "Fusiona .github#5 cuando se fusione la .github#6", "Revisa qué fusiona .github#5 con la #6",
                      "Quiero entender cómo se fusiona .github#5", "La .github#5 fusiona dos reglas; explícame cuáles",
                      "Fusiona .github#5 si pasa el eval", "Fusiona .github#5. Espera al eval", "Fusiona .github#5, pero luego",
                      "Fusiona las listas de .github#5", "Apruebo el plan de .github#5", "Fusionaría .github#5"):
            self.assertIsNone(self.aprueba(evento(texto)), texto)
            self.assertIsNone(self.aprueba(si, evento(texto)), f"anula el sí anterior: {texto}")

    def test_numero_a_secas_vale_si_no_es_ambiguo(self):
        nombra, si = evento("Lista mariomina/.github#5", "bot"), evento("Fusiona la #5")
        self.assertEqual(self.aprueba(nombra, si), "e9")
        self.assertIsNone(self.aprueba(nombra, evento("y mariomina/otro#5", "bot"), si))
        self.assertIsNone(self.aprueba(si, nombra))

    def test_manda_lo_ultimo_que_dijo_mario(self):
        si = evento("Fusiona .github#5", id="e1")
        for no in ("No, espera con .github#5", "Para eso", "Alto"):
            self.assertIsNone(self.aprueba(si, evento(no)), no)
        for freno in ("No", "Espera", "Esperad", "Cancela", "Anula", "Retira", "Detén"):
            self.assertIsNone(self.aprueba(si, evento(f"{freno} eso")), freno)
        for duda in ("no", "ni", "nunca", "tampoco", "sin", "espera", "esperad", "todavía", "aún", "cancela", "anula",
                     "retira", "detén", "antes"):
            self.assertIsNone(self.aprueba(si, evento(f"Sobre lo de fusionar: {duda} de eso")), duda)
        for otra in ("¿Cierro .github#5?", "¿Fusiono .github#5?"):
            self.assertIsNone(self.aprueba(si, *respuesta("Mejor lo vemos", otra)), otra)
        self.assertEqual(self.aprueba(si, evento("Gracias"), *respuesta("No", "¿Hago el informe?")), "e1")
        self.assertEqual(self.aprueba(si, evento("No la fusiones", "bot"), evento("No toques .github#6")), "e1")
        self.assertEqual(self.aprueba(evento("No fusiones .github#5"), si), "e1")

    def test_varias_preguntas(self):
        p5, p6 = self.PREGUNTA, "¿Fusiono .github#6?"
        for texto, vale in ((f"{p5} → Sí\n{p6} → No", "e9"), (f"{p5} → No\n{p6} → Sí", None), ("Sí", None),
                            (f"{p5} → Sí\npero espera al eval\n{p6} → Sí", None)):
            self.assertEqual(self.aprueba(*respuesta(texto, p5, p6)), vale, texto)



if __name__ == "__main__":
    unittest.main()
