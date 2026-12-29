"""Las órdenes de `agentes/permisos/denegar.json` llegan a cada agente, y con-el-si.py solo fusiona con el sí de Mario."""
import importlib.util
import json
import os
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
        shutil.copytree(PERMISOS, self.casa / ".agents/permisos")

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
        self.assertLessEqual({"orca-status", "agents-ordenes"}, set(json.loads(self.leer(".gemini/config/hooks.json"))))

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
        self.assertEqual(reglas.count('decision = "forbidden"'), 12)
        self.assertIn('pattern = ["gh", "pr", "merge"]', reglas)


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
elif a[:2] == ["pr", "view"]:
    fusionada = e["fusiona"] and '"merge"' in open(casa + "/ordenes.txt").read()
    print(json.dumps({{**e["pr"], **({{"state": "MERGED", "mergeCommit": {{"oid": {fusion!r}}}}} if fusionada else {{}})}}))
elif a[:2] == ["pr", "checks"]:
    print(json.dumps([{{"name": "c", "bucket": b}} for b in e["ci"]]))
    sys.exit(any(b != "pass" for b in e["ci"]))
elif a[0] == "api" and "/issues?state=open" in a[1]:
    if e["issues"] is None:
        sys.exit("HTTP 502")
    for i in e["issues"]:
        print(json.dumps(i))
elif a[0] == "api":
    for v in e["veredictos"]:
        print(json.dumps(v))
elif a[:2] == ["pr", "merge"]:
    sys.exit(not e["fusiona"])
"""


def evento(texto, actor="owner", pregunta=None, id="e9"):
    datos = {"text": texto, **({"answeredText": pregunta} if pregunta else {})}
    return {"id": id, "kind": "commented", "actor": {"kind": actor}, "data": datos}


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
        estado = {"eventos": [evento("Fusiona o/r#5")], "ci": ["pass", "skipping"], "veredictos": [veredicto()],
                  "fusiona": True, "comenta": True, "issues": [issue("Arreglar el FRENO: del barrido")],
                  "pr": {"state": "OPEN", "isDraft": False, "headRefOid": HEAD, "mergeCommit": None}, **cambios}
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

    def test_pass_notes_y_un_fail_anterior_valen(self):
        self.assertEqual(self.pedir(veredictos=[veredicto("PASS+NOTES", hora="2"), veredicto("FAIL", hora="1")]), 0)

    def test_opciones_malas(self):
        for args in (["--item", "7"], ["--item", "x", "--pr", "o/r#5"], ["--item", "7", "--pr", "5"],
                     ["--item", "7", "--pr", "o/..#5"], ["--item", "7", "--pr", "o/r#5", "--admin"]):
            self.assertEqual(self.pedir(*args), 2)
            self.assertEqual(self.ordenes, [])

    def test_fusion_fallida_o_sin_anotar(self):
        self.assertEqual(self.pedir(fusiona=False), 1)
        self.assertEqual(self.pedir(comenta=False), 3)
        self.assertIn(FUSION, self.salida)


class Aprobacion(unittest.TestCase):
    PR = ("mariomina", ".github", 5)

    def aprueba(self, *eventos):
        return modulo("con-el-si").evento_del_si(list(eventos), self.PR)

    def test_frases_que_aprueban(self):
        for texto in ("Fusiona mariomina/.github#5", "Sí, fusiónala: https://github.com/mariomina/.github/pull/5",
                      "Apruebo la PR .github#5.", "Aprobada mariomina/.GitHub#5", "mergea .github#5 cuando esté en verde"):
            self.assertEqual(self.aprueba(evento(texto)), "e9", texto)
        for respuesta in ("Sí", "si, hazla", "Dale", "Sí, fusiona"):
            self.assertEqual(self.aprueba(evento(respuesta, pregunta="¿Fusiono mariomina/.github#5?")), "e9", respuesta)

    def test_frases_que_no_aprueban(self):
        for texto in ("Sí", "Mira .github#5", "No fusiones .github#5", "¿Puedes fusionar .github#5?", "Fusiona .github#55",
                      "Fusiona escala/.github#5", "Fusiona x.github#5", "Fusiona #5", "Todavía no apruebo .github#5"):
            self.assertIsNone(self.aprueba(evento(texto)), texto)
        for pregunta, respuesta in (("¿Reviso .github#5?", "Sí"), ("¿Dejo .github#5 sin fusionar?", "Sí"),
                                    ("¿Cierro .github#5, que fusiona dos listas?", "Sí"),
                                    ("¿Fusiono .github#5?", "No"), ("¿Fusiono .github#5?", "Luego lo veo"),
                                    ("¿Fusiono .github#5?", "Sí, pero solo .github#6")):
            self.assertIsNone(self.aprueba(evento(respuesta, pregunta=pregunta)), (pregunta, respuesta))

    def test_numero_a_secas_vale_si_no_es_ambiguo(self):
        nombra, si = evento("Lista mariomina/.github#5", "bot"), evento("Fusiona la #5")
        self.assertEqual(self.aprueba(nombra, si), "e9")
        self.assertIsNone(self.aprueba(nombra, evento("y mariomina/otro#5", "bot"), si))
        self.assertIsNone(self.aprueba(si, nombra))

    def test_manda_lo_ultimo_que_dijo_mario(self):
        si = evento("Fusiona .github#5", id="e1")
        for no in ("No, espera con .github#5", "No fusiones nada todavía"):
            self.assertIsNone(self.aprueba(si, evento(no, id="e2")), no)
        self.assertEqual(self.aprueba(si, evento("No la fusiones", "bot"), evento("No toques .github#6")), "e1")
        self.assertEqual(self.aprueba(evento("No fusiones .github#5"), si), "e1")

    def test_varias_preguntas(self):
        preguntas = "¿Fusiono .github#5?\n¿Fusiono .github#6?"
        self.assertEqual(self.aprueba(evento("¿Fusiono .github#5? → Sí\n¿Fusiono .github#6? → No", pregunta=preguntas)), "e9")
        self.assertIsNone(self.aprueba(evento("¿Fusiono .github#5? → No\n¿Fusiono .github#6? → Sí", pregunta=preguntas)))


if __name__ == "__main__":
    unittest.main()
