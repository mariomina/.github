---
title: Registro de correcciones: copia por repo, línea a mano por bot
type: build-spec
version: 3
status: aprobada (Director TI); preguntas abiertas cerradas por Mario
repo: mariomina/.github
base: origin/main a00704a (trae #150)
rama: spec/registro-unico
---

# Spec: registro de correcciones (v3)

**Decisión de Mario (2026-12-29), manda sobre las versiones anteriores:** un repo o un bot importado en otra máquina anota y cuenta sin ninguna pieza global. Los **repos** mantienen su copia `.automejora/registrar.py`. Los **bots no llevan ningún programa**: ni copia de `registrar.py` ni la skill `anotar-correccion`; anotan con una línea a mano y cuentan con el prompt de su rutina.

## Contexto y fuentes (leídas, sin modificar)

- `agentes/automejora/registrar.py` en main (#150): `anotar`, `regla`, `checks`, `clases [--todos]`, `repartir`, `publicar` y un buzón fuera de git. Se instala hoy en `~/.agents/automejora/` y `instalar.py` falla si falta (lo añadió #150).
- La skill `anotar-correccion` (`~/.agents/skills/anotar-correccion`, con `anotar.py` y `contar.py`) no está en ningún repo (Smithy). Se retira (sección 7).
- Formato vivo de la fila de bot (`director-de-tecnologia/automejora/correcciones.jsonl`, 7 filas): `fecha, arnes, bot, error, correcto, regla, clase, item, quien`. Formato de fila de repo: `fecha, arnes, repo, error, correcto, regla, clase, issue[, quien][, regla_fecha]`.
- Precheck: campo `precheck` de dos automatizaciones de Orca (`28772e81-87e9-483e-b9a1-86238922a352`, Director TI; `52b6d735-7cc3-4688-90b3-f0594da8d482`, Director General = `/home/mario/.orca/bots/jefe-de-gabinete`), hoy `contar.py` de `~/.agents` con `--bot-dir … --aviso`, timeout 60 s.
- **Guía de importación** (`orca skills get orca-cli --reference bot-import`, sección «4. After their answer», punto 4 «Automations»): al traer un bot, las automatizaciones se recrean con `orca automations create --bot <nombre> --name … --trigger … --timezone … --prompt … --disabled`: nombre, horario, zona y prompt. La guía **no menciona `precheck` en ninguna parte** (busqué la palabra: 0 resultados), aunque `orca automations create --help` sí ofrece `[--precheck <command>]`. Conclusión: el `precheck` no viaja, como suponía Mario. Límite: esa guía describe traer un bot de OpenClaw/Hermes/OpenBot, no mover un bot de Orca a otra máquina; para este segundo caso es una inferencia, no una comprobación (Q12).
- Filas en la máquina (solo lectura): GLOBAL 170 (89 del nombre anterior de `mario-nucleo`, 70 `mario-2-cerebro`, 11 `mario-nucleo`), buzón 7 (4 `mario-nucleo`, 3 `mario-2-cerebro`), `mario-nucleo/.nucleo` 187, `mario-2-cerebro/.nucleo` 8.

## 1. Fuente canónica y copias (solo repos)

- **Fuente canónica única:** `mariomina/.github`, `agentes/automejora/`: `registrar.py` (con `VERSION = "<semver>"`) y su README; pruebas en `scripts/tests/`. `.github` es público: solo código, nunca filas.
- **Copia de repo:** `.automejora/registrar.py` + `.automejora/registrar.origen`, junto a `.automejora/correcciones/` (con su `.gitattributes` `correcciones.jsonl merge=union`).
- **`registrar.origen`** (una línea JSON, la escribe la herramienta de copia): `{"version":"1.0.0","commit":"<sha de .github>","sha256":"<hash de registrar.py>"}`: la versión o commit de origen que delata las copias atrasadas.
- **Copiar** = `python3 -I scripts/copiar_registrar.py <repo>` en `.github` (no se instala en ninguna parte). Única forma admitida de actualizar una copia.
- **Bots: ninguna copia.** Se quita todo lo que la v2 decía de `skills/anotar-correccion/scripts/` por bot.

## 2. Programa del repo: interfaz y destino (sin buzón, sin `publicar`)

`python3 -I .automejora/registrar.py <orden>`; solo biblioteca estándar; no lee nada fuera de su carpeta ni de `$PWD`.

- `anotar "<error>" --correcto "<…>" --clase <kebab> [--bot-dir <carpeta>] [--issue owner/repo#n] [--arnes …] [--quien …] [--regla "<check>"]`; `clases`; `regla <n> …`; `checks [--lineas …]`; `--version`.
- Se quitan: `publicar`, `repartir`, `clases --todos`, buzón, `GLOBAL`, `api()`, `REPO_NUCLEO`, perfiles, `NUCLEO`/`ruff.toml`, `contar` y cualquier ruta fuera de la carpeta de la copia. Ya no hace falta `--de` (Q1, antes aceptada): este programa solo anota fallos **del código del repo**; un fallo del propio bot se anota a mano en su registro (sección 5).
- **Visibilidad (Q2, aceptada):** 1) `REPOS_PUBLICOS = {mariomina/.github, Escala-Agencia/.github}` dentro del programa, gana a todo; 2) línea `visibilidad: publico|privado` en el `AGENTS.md` del repo, junto a `tipo-repo:`; 3) sin la línea, `gh api repos/<owner/repo> --jq .private` si hay `gh`; 4) si `gh` falla o no está, **público** (falla cerrada, con aviso). Un repo **sin `origin`** no llega a decidir visibilidad: sin remoto no hay `owner/repo` que poner en la fila ni que consultar, así que `anotar` sale con 2 («el repo no tiene remoto `origin`…») y no escribe nada (corregido en #152, N2 del verificador: antes la spec decía «público»).
- **Privado** → `<raíz>/.automejora/correcciones/correcciones.jsonl`, formato repo, como hoy.
- **Público** → registro del bot que trabaja, `<bot-dir>/automejora/correcciones.jsonl`, con **exactamente el mismo formato que la línea a mano del SOUL** (sección 5): los 9 campos en el mismo orden (`fecha, arnes, bot, error, correcto, regla, clase, item, quien`), sin campos extra. El repo se anota dentro del `error` como prefijo `[<owner/repo>] …`, y `item` lleva el número de `--issue` si se dio. El bot sale de `--bot-dir`, de `ORCA_BOT` si Orca la define (Q3, aceptada; no la veo en este entorno) o del directorio actual dentro de `…/.orca/bots/<bot>/`. Si ninguno identifica un bot cuya carpeta exista: rc 2, `registrar.py: no sé qué bot trabaja; pasa --bot-dir <carpeta del bot>`, y no escribe nada. Escribir en el registro del bot es lo único que este programa hace fuera de su repo, y solo con esa carpeta indicada.
- **Q7 (aceptada):** `clases` mira un solo archivo; se pierde la capa «regla del núcleo». Lee todos los formatos viejos (campos opcionales) e ignora con aviso a stderr una línea rota.

## 3. Contar en un bot (Q6)

**Lo cuenta el agente**, porque el prompt de su rutina de automejora se lo pide. El `precheck` es solo una optimización de esta máquina: si falta (bot importado), la rutina corre, el agente cuenta y termina sin más.

**Texto exacto de esa parte del prompt de la rutina** (lo instala el Diseñador, al principio del prompt):

> Antes de nada, cuenta tus correcciones sin regla. Abre `/home/mario/.orca/bots/<tu nombre>/automejora/correcciones.jsonl`; si la carpeta `automejora` o el archivo no existen, no hay nada que revisar: termina sin hacer nada más. Si existe, lee cada línea que no esté en blanco como un objeto JSON; las que no lo sean, ignóralas y di cuáles (por número de línea). De los objetos, toma los que tengan `regla` vacía o solo con espacios y cuéntalos por `clase` (sin `clase` o con la `clase` en blanco cuenta como `(sin-clase)`). Si ninguna clase llega a 2 filas sin regla, termina sin hacer nada más. Si alguna llega, sigue con el resto de esta rutina solo para esas clases.

**`precheck` de esta máquina** (campo `precheck`, `--precheck-timeout 60`; termina en ~0,03 s, lee un solo archivo, sin red; no lee nada fuera de la carpeta del bot). Una línea; el último argumento es la carpeta del bot:

```
python3 -I -c 'import json,os,sys,collections as C;exec("def g(n,l):\n try: return json.loads(l)\n except ValueError: print(f\"aviso: línea {n} no es JSON; se ignora\",file=sys.stderr)");d=os.path.abspath(os.path.expanduser(sys.argv[1]));p=os.path.join(d,"automejora","correcciones.jsonl");os.path.isdir(d) or (print(f"error: no existe la carpeta del bot: {d}",file=sys.stderr),sys.exit(2));c=C.Counter();[c.update([str(f.get("clase","")).strip() or "(sin-clase)"]) for n,l in enumerate(open(p,encoding="utf-8") if os.path.exists(p) else [],1) if l.strip() for f in [g(n,l.strip())] if isinstance(f,dict) and not str(f.get("regla","")).strip()];k=sorted((a,b) for a,b in c.items() if b>=2);[print(f"{a}\t{b}") for a,b in k];sys.exit(0 if k else 3)' /home/mario/.orca/bots/<bot>
```

Para el Director TI el argumento es `/home/mario/.orca/bots/director-de-tecnologia`; para el Director General, `/home/mario/.orca/bots/jefe-de-gabinete`. Códigos: **0** hay alguna clase con ≥2 filas sin regla (la rutina corre), **3** ninguna (se salta), **2** la carpeta no existe; igual que `contar.py --aviso`.

**El fallo y su arreglo.** La versión del Director TI filtraba por `l.strip()[0]=="{"` y llamaba a `json.loads` sin protección: una línea que empieza por `{` pero es JSON roto lanzaba `JSONDecodeError` y salía con rc 1 (lo reproduje con la carpeta `llave`: `Expecting property name enclosed in double quotes: line 2 column 1`). Ahora `json.loads` va dentro de una función `g` definida con `exec` (la única forma de tener `try` sin salir de una línea): toda línea no JSON se ignora, empiece como empiece.

**¿Avisa por stderr?** Sí, igual que `contar.py` (`aviso: línea N no es JSON; se ignora`, con la misma numeración, que cuenta las líneas en blanco). Justificación: una línea rota es una corrección que el bot creyó anotar y que no cuenta; callarla la esconde. El aviso no cambia stdout ni rc, que es lo que Orca usa. Misma razón para el mensaje de carpeta inexistente.

**Comparación con `~/.agents/skills/anotar-correccion/scripts/contar.py --bot-dir <caso> --aviso`** (stdout y stderr comparados byte a byte con `cmp`; casos en `…/scratchpad/prueba/<caso>/automejora/correcciones.jsonl`):

| caso | contenido | stdout igual | rc contar / mío | stderr igual |
|---|---|---|---|---|
| `real` | 10 filas reales | sí | 0 / 0 | sí |
| `vacio` | la carpeta existe, sin archivo | sí | 3 / 3 | sí |
| `roto` | línea `no-json` entre dos filas | sí | 0 / 0 | sí |
| `cerrado` | clase con regla | sí | 3 / 3 | sí |
| `llave` | línea `{"clase":"a",` (empieza por `{`, JSON roto) | sí | 0 / 0 | sí |
| `truncado` | última línea cortada | sí | 0 / 0 | sí |
| `sinclase` | sin `clase`, clase en blanco, regla en blanco, líneas en blanco | sí | 0 / 0 | sí |
| `inexistente` | carpeta que no existe | sí | 2 / 2 | sí |
| `nodict` | líneas JSON válidas pero no objeto (`[1,2]`, `5`, `"hola"`) | **no** | **1 / 0** | no |

**La única diferencia, a propósito:** con una línea JSON válida que no es un objeto, `contar.py` revienta (`AttributeError: 'list' object has no attribute 'get'`, rc 1) y el precheck la ignora (rc 0 con la cuenta correcta). Un rc 1 de `contar.py` ahí es un error de `contar.py`, no un contrato que haya que conservar. El prompt de la rutina también trata esas líneas como «no objeto» y las ignora.

## 4. Check de copias separadas (solo repos)

`scripts/copias_registrar.py` (en `.github`; no se copia). Una copia **falla** si: (a) `sha256(registrar.py)` ≠ el de su `registrar.origen` (editada a mano); (b) `origen.version` ≠ `VERSION` canónica (atrasada); (c) falta `registrar.origen`. El mensaje nombra la copia y dice: `python3 -I scripts/copiar_registrar.py <repo>`.

- **CI:** paso nuevo de `acciones/pr`, `Copia de registrar.py`, con la entrada `registrar-copia`, **apagada por defecto** (Q10, aceptada: se enciende repo a repo en su PR de adopción). Compara `./.automejora/registrar.py` con el canónico que viene en la propia acción (`$GITHUB_ACTION_PATH/../../agentes/automejora/`): sin red ni token. Cuando todos hayan adoptado, un PR final quita el interruptor.
- **Bots:** no hay nada que comprobar, porque no llevan copia. Se quitan la rutina semanal del jardinero, `--bots` y `--actualizar` de la v2. Lo único que puede desviarse en un bot es el texto de su regla del SOUL y del prompt de la rutina, y eso son texto, no código: lo revisa quien lo instala (el Diseñador).

## 5. Regla común y regla del SOUL (textos exactos)

**`agentes/reglas/comunes.md`** (y el mismo texto en `AGENTS.md`, «Cómo trabajar»), línea «Correcciones»:

> - **Correcciones:** cuando Mario corrige al agente, anotarlo antes de seguir. Si el fallo es del código de un repo, con la copia que lleva ese repo: `python3 -I .automejora/registrar.py anotar "<error>" --correcto "<lo que quería Mario>" --clase <clase>` desde su raíz (mira antes `clases` y reutiliza una; en un repo público la fila va al registro de tu bot, con `--bot-dir <tu carpeta>`; sin saber qué bot eres, no se anota: dilo). Si el fallo es tuyo, de un bot, añade una línea a mano a `<tu carpeta>/automejora/correcciones.jsonl` con el formato de tu SOUL. Si el repo es público y aún no tiene `.automejora/registrar.py`, anota a mano en el registro de tu bot, con la línea de tu SOUL. Nunca se llama a un programa fuera del repo o del bot.

Se quitan el buzón, `.agentes` y `~/.local/share/mario-nucleo`.

**Repo público sin copia (Q14, cerrada):** si el repo público aún no tiene `.automejora/registrar.py`, la regla común lo dice expresamente: el bot anota **a mano** en su registro, con la línea de su SOUL, y no escribe nada en el repo. Texto añadido al final de la regla común, antes de «Nunca se llama»: «Si el repo es público y aún no tiene `.automejora/registrar.py`, anota a mano en el registro de tu bot, con la línea de tu SOUL.»

**Regla «Correcciones» para el SOUL de cada bot** (texto exacto; lo instala el Diseñador, no este trabajo):

> - **Correcciones:** cuando Mario te corrige, en tu chat o en un item, anótalo antes de seguir con el trabajo, sin ningún programa: añade **una línea** al final de `/home/mario/.orca/bots/<tu nombre>/automejora/correcciones.jsonl` (crea la carpeta y el archivo si faltan; no toques las demás líneas). La línea es un objeto JSON en una sola línea, UTF-8, con estos nueve campos, todos de texto y en este orden: `fecha` (ISO 8601 con zona, hasta segundos), `arnes` (`claude`, `codex` u `opencode`), `bot` (el nombre de tu carpeta), `error` (qué hiciste mal, en una frase), `correcto` (lo que Mario pidió, citado si puedes), `regla` (siempre `""`: la rellena el cambio que escribe la regla), `clase` (kebab-case, el tipo de error y no el caso: `afirmar-sin-fuente`, no `pr-142-sin-enlace`; mira antes las clases que ya hay en el archivo y reutiliza una), `item` (número del item donde pasó, o `""`) y `quien` (`Mario`). Ejemplo de línea válida:
>
> `{"fecha": "2026-12-29T15:22:00-05:00", "arnes": "claude", "bot": "director-de-tecnologia", "error": "Cité BMAD 7.2.1 y dije que no había otra forma, cuando ya estaba la 7.3.0", "correcto": "Comprobar la versión instalada frente a la última publicada y leer la fuente primaria antes de afirmar", "regla": "", "clase": "afirmar-sin-comprobar", "item": "", "quien": "Mario"}`
>
> Una corrección nunca va a `MEMORY.md`: allí solo van hechos estables. Cuando un error ocurre en un repo y es del código de ese repo, no va aquí: va a su registro (`.automejora/correcciones/` del repo).

Esa línea es la que escribe también `registrar.py` para un repo público (sección 2), y la que cuenta el precheck (sección 3).

## 6. Qué construye este trabajo y qué hacen otros

**Este trabajo (`mariomina/.github`, PR protegidas que fusiona Mario):**
1. `agentes/automejora/registrar.py` reducido (sección 2) con `VERSION`, y su README. Sin `anotar.py`, `contar.py` ni copias por bot.
2. `scripts/copiar_registrar.py`, `scripts/copias_registrar.py` y el paso `Copia de registrar.py` de `acciones/pr`, con sus pruebas.
3. `scripts/migrar_correcciones.py` (desechable, fuera de las copias; sección 8).
4. `comunes.md` y `AGENTS.md` de `.github` (sección 5); `.github` lleva su propia copia en `.automejora/` y activa su check.
5. `instalar.py`/README: retirada de `~/.agents/automejora` (sección 7).

**El Diseñador:** instala el texto del SOUL y el del prompt de la rutina en cada bot, y cambia los dos `precheck` al comando de la sección 3. **Smithy: no hace copias por bot ni skill por bot**; retira la skill global cuando todo lo demás esté cambiado (sección 7).

**Orden de las PR en repos:**
1. `.github` (lo anterior; al publicarse mueve `@v1`, con `registrar-copia` apagado).
2. `mario-plantilla-repo` (fuente de los repos nuevos): `.automejora/registrar.py` + `.origen` + `correcciones/.gitattributes`, `.agentes/` → `.automejora/`, arregla su `correcciones.yml`, línea de `AGENTS.md`, `registrar-copia: "true"`.
3. `mario-2-cerebro` (con `.nucleo/` → `.automejora/correcciones/` y sus filas, sección 8).
4. `mario-claude`, `mario-hermes`, `Escala-Agencia/agencia-home`, `Escala-Agencia/agencia-plantilla-cliente`, `Escala-Agencia/agencia-web`: copia + origen + `AGENTS.md` (+ `visibilidad:`) + `registrar-copia: "true"`.
5. PR final en `.github`: quita el interruptor y el `.nucleo` muerto de `github_pendientes.py`.
Cada PR de repo lleva `## What changed` y `## Verification` con la salida de `copias_registrar.py`. `mario-nucleo` está archivado y no recibe nada. Q8 cerrada: un bot nuevo solo necesita la regla en su SOUL y el prompt en su rutina.

## 7. Retirar lo que dejó #150 y la skill global (nada se ejecuta aquí)

- **PR protegida (la del paso 1):** `instalar.py` deja de exigir `automejora/registrar.py` (desaparece el `Error: falta …` y su prueba en `test_permisos.py`); el README quita `agentes/automejora` del `cp`. `agentes/automejora/` queda en el repo solo como fuente canónica. Prueba: el instalador pasa en un HOME temporal sin `automejora/`, y ningún archivo del repo nombra `~/.agents/automejora`.
- **Limpieza de la máquina (NO la ejecuto; la aprueba Mario, y solo cuando se hayan cambiado los SOUL, los prompts y los dos `precheck`, y esté fusionada la PR de `mario-2-cerebro`):** borrar `~/.agents/automejora/`; borrar `~/.agents/skills/anotar-correccion/` (`SKILL.md` y sus dos scripts, `anotar.py` y `contar.py`); y volver a ejecutar `python3 -I ~/.agents/permisos/instalar.py` para refrescar `~/.agents/reglas/comunes.md` y las reglas de los agentes. Los archivos de `~/.local/state/mario-nucleo/` no se borran: son historia.
- Antes de borrar la skill: `grep` sin resultados de `anotar-correccion`/`contar.py` en los `SOUL.md` y en el campo `precheck` de las automatizaciones (hoy los citan [la línea 63 del SOUL de `director-de-tecnologia`](/home/mario/.orca/bots/director-de-tecnologia/SOUL.md#L63), [la línea 74 del SOUL de `jefe-de-gabinete`](/home/mario/.orca/bots/jefe-de-gabinete/SOUL.md#L74) y las dos automatizaciones).

## 8. Migración de filas (sin pérdida)

`scripts/migrar_correcciones.py --desde <archivo> [--desde …] --repo-destino mariomina/mario-2-cerebro:<copia> [--aplicar]`, sin rutas por defecto.
- **Q4 (corregida en #152, N4 del verificador; la versión anterior decía «las filas del núcleo no se migran» y contradecía a Mario):** la decisión de Mario es la del item 120, evento e1858: «Migrar solo las clases que siguen recayendo», con «90 días» sin recaídas como plazo para poner una regla en revisión (citada por el verificador en la nota N4 de [#152](https://github.com/mariomina/.github/pull/152#issuecomment-8200372332); no la he leído en su fuente).
  - **«Sigue recayendo»** (criterio comprobable): la clase tiene al menos una fila, en cualquiera de los orígenes y de cualquier repo, con `fecha` dentro de los últimos 90 días contados desde `--hoy` (por defecto, hoy en UTC; 90 días justos cuentan). Se eligió porque es el mismo plazo con el que Mario da por cerrada una clase al poner una regla en revisión, así no hay dos relojes; y la clase se mira en todos los repos porque un tipo de error no es de un repo. Una fila de archivado sin `fecha` válida no cuenta y se queda archivada, contada aparte.
  - **Destino:** todas las filas de `mariomina/mario-2-cerebro` migran (son suyas). Las de `mario-nucleo` y de su nombre anterior (archivados) migran **solo si su clase sigue recayendo**, al **mismo** `mario-2-cerebro/.automejora/correcciones/correcciones.jsonl`, con su `repo` original en la fila (no se reescribe historia). Razones: es privado (en `.github`, público, no pueden ir filas, Q2) y es el repo que hereda la configuración del sistema que esas clases corrigen. Es una decisión mía que Mario puede cambiar con un solo parámetro.
  - **Lo que se queda archivado:** las filas de archivados cuya clase no recae siguen en su origen (que no se borra) y el script las cuenta por clase («N de repos archivados sin recaída en 90 días»).
  - **Hoy (`--hoy 2026-12-29`, copias en el scratchpad):** 79 filas de `mario-2-cerebro` y 104 de archivados (100 del GLOBAL y 4 del buzón), en 30 clases, sobre copias del GLOBAL, del buzón y de los tres `.nucleo`: las 104 migran y 0 quedan archivadas, porque el registro empieza el 2026-11-19 y todas las clases tienen una fila de los últimos 90 días. Con `--hoy 2027-03-01` migrarían 64 de las 100 del GLOBAL y se archivarían 36. El criterio empieza a filtrar a partir de mediados de febrero de 2027.
- Idempotente: identidad = JSON sin `regla`/`regla_fecha`, como multiconjunto (añade lo que falta, conserva repetidas legítimas); tras copiar relee y exige origen ⊆ destino, o rc 1 y nada cambia. Una línea rota detiene ese origen. Sin `--aplicar` solo informa. No borra ni renombra orígenes: lo decide Mario. El script se borra al terminar. Los registros de bot no se tocan.

## 9. Pruebas y «Hecho cuando»

Todas en `scripts/tests/`, HOME temporal vacío, sin red (`gh` simulado).

| # | Prueba | Demuestra |
|---|---|---|
| T1 | Repo privado → fila en `.automejora/correcciones/` (formato repo); nada bajo `$HOME/.local`. | Destino repo |
| T2 | ~~Destino bot de la copia~~ → **sustituida:** repo público (cada uno de `REPOS_PUBLICOS`, `visibilidad: publico` y `gh` simulado `private:false`) con `--bot-dir` → fila con **exactamente** `fecha, arnes, bot, error, correcto, regla, clase, item, quien` en ese orden, `error` con prefijo `[<owner/repo>]`; el repo queda sin cambios. | Público al bot, mismo formato |
| T3 | Sin bot decidible → rc 2, mensaje, nada escrito; `gh` caído y sin línea → público. | Error y falla cerrada |
| T4 | **Importable:** se copia solo el repo (con `.automejora/`) a un HOME vacío, sin `~/.agents`, con `PATH` mínimo: `anotar` y `clases` funcionan; el código no contiene `~/.agents`, `Path.home()`, `NUCLEO` ni `mario-nucleo`. | Independencia |
| T5 | Formatos viejos (repo y bot, con y sin `issue`/`item`/`quien`) en `clases` y `regla`. | Filas viejas |
| T6 | ~~Precheck vs `contar.py` sobre un fixture~~ → **sustituida por T7.** | — |
| T7 | **Línea del SOUL = precheck = `contar.py`:** una línea con el formato de la regla del SOUL (el ejemplo de la sección 5, validado con `json.loads` y con los 9 campos en orden) se cuenta igual con el comando de una línea de la sección 3 y con `contar.py` (copiado a `scripts/tests/` como referencia, solo para la prueba); también en los casos `roto`, `llave`, `truncado`, `sinclase`, `vacio`, `cerrado` e `inexistente` (stdout, stderr y rc iguales), y `nodict` documentado como la única diferencia. Termina en <60 s; el comando no abre nada fuera de `<bot-dir>/automejora/`. | Contar sin programa |
| T8 | `copias_registrar.py`: copia editada, atrasada o sin `.origen` → falla con el mensaje; igual → pasa. | Check de copias |
| T9 | Paso `Copia de registrar.py` de `acciones/pr`: apagado no falla; encendido con una copia distinta falla. | CI de repos |
| T10 | `migrar_correcciones.py`: sin `--aplicar` no escribe; segunda pasada añade 0; fila perdida simulada → rc 1; de los repos archivados solo migran las filas de clases que siguen recayendo (90 días, límite incluido), con su `repo` original y la tabla por clase; el resto se cuenta; origen intacto. | Migración |
| T11 | `comunes.md` y `AGENTS.md` llevan el texto de la sección 5 y no nombran `~/.agents`, `mario-nucleo`, `.agentes` ni buzón; `instalar.py` pasa sin `automejora/`. | Regla e instalador |

(Quitadas T2 y T7 en su forma de la v2.) Cada prueba nueva debe fallar contra el `registrar.py` de `a00704a` (salida en la PR).

**Hecho cuando:** (a) `python3 -B -m unittest discover -s scripts/tests` pasa con T1–T11; (b) `grep -rn "mario-nucleo\|~/.agents/automejora" agentes/ .automejora/ --exclude=instalar.py` no devuelve nada, y `instalar.py` solo nombra `mario-nucleo` en su guarda de enlaces (líneas que impiden instalar un `AGENTS.md` o una regla enlazados al núcleo, nada que ver con `automejora/`; la prueba de T11 comprueba que no nombra `~/.agents/automejora` ni `automejora/registrar.py`); (c) en un HOME vacío, copiar solo `.automejora/` de un repo de prueba permite anotar; y un bot de prueba con solo su SOUL y su prompt anota a mano y cuenta con el precheck; (d) `migrar_correcciones.py` sobre copias en el scratchpad: 0 filas perdidas, 2.ª pasada 0 añadidas; (e) `copias_registrar.py` en verde sobre copias de prueba y en rojo sobre una editada; (f) CI de cada PR en verde y PASS del verificador; (g) nada ejecutado sobre `~/.agents`, `~/.local/state` ni carpetas de bots por este trabajo.

## Preguntas cerradas por Mario (2026-12-29)

- **Q12** No hace falta comprobarlo: el bot cuenta en el prompt de su rutina y el `precheck` es solo un ahorro en esta máquina.
- **Q13** Aceptado, sin validador: el conteo ignora las líneas rotas y avisa de ellas.
- **Q14** Sí: si el repo público aún no tiene copia, el bot anota a mano en su registro, y la regla común (`comunes.md` y `AGENTS.md`, sección 5) lo dice expresamente.
- Antes: Q1 (ya no hace falta `--de`), Q2, Q3, Q7 (aceptadas), Q4 (migrar solo las clases que siguen recayendo; ver sección 8), Q5 (la skill no está en ningún repo), Q6 (precheck de una línea y prompt de la sección 3), Q8 (el bot nuevo solo necesita regla y prompt), Q9 (repos de Escala-Agencia y carpeta de `jefe-de-gabinete`), Q10 (aceptado) y Q11 (las carpetas de bot no son repos git).

Dónde están las respuestas: las de Q12–Q14 vienen en el mensaje del Director TI que aprobó la v3; las de Q1–Q11, en el hilo de la spec.

### Origen de la copia propia de este repo (N3 del verificador)

`registrar.origen` lleva el `commit` en el que el `registrar.py` canónico tiene exactamente el `sha256` copiado. Para las copias de otros repos (pasos 2–5) es el commit de `main` de `mariomina/.github` en que ese archivo cambió por última vez, que ya existe cuando se hacen. Para la copia propia de `.github`, que entra en la misma PR que el canónico, es el commit de la rama de esa PR que introduce ese contenido (`git log -1 -- agentes/automejora/registrar.py`, comprobado contra su blob). Como el repo solo permite *squash*, ese commit deja de estar en `main` al fusionar, aunque GitHub lo sigue sirviendo mientras exista `refs/pull/<n>/head`. Lo que garantiza la copia no es el commit sino el `sha256`, que `copias_registrar.py` exige en cada PR. `copiar_registrar.py` ya no escribe el `HEAD` sino ese último commit que tocó el canónico, y una prueba comprueba que, si el commit existe en el clon, su blob tiene el `sha256` del origen.

No quedan preguntas abiertas.
