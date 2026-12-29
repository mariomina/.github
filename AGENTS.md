# .github de mariomina

tipo-repo: producto
autonomia: 0

Valores por defecto de GitHub (formularios, CONTRIBUTING, SECURITY) y workflows reutilizables que llaman todos los repos de Mario. Las reglas de trabajo están en «Reglas generales»; las demás secciones son lo propio de este repo. El cuerpo de toda PR sigue el formato de pstack, con `## Why`, `## What changed` y `## Verification` obligatorias; la plantilla es `.github/pull_request_template.md` y el paso `Contrato de PR` de `acciones/pr` (`scripts/contrato_pr.py`) lo comprueba. El paso `Consistencia (nombres viejos y rutas)` (`scripts/consistencia.py`) lee solo las líneas que añade la PR; la lista de nombres viejos es `scripts/nombres_viejos.txt` (INV-1). El paso `Citas (enlace al punto exacto)` (`scripts/citas.py`) mira las citas de los `.md` que toca la PR; qué cuenta como cita está en su docstring.

## Reglas generales

Responder siempre en español.

### Cómo trabajar

- **Skill:** antes de empezar, elegir la skill por la tarea, en este orden: (1) la que nombra Mario o el encargo; (2) la que casa con la tarea por su descripción; (3) si no hay ninguna y la tarea es de ingeniería (código, depuración, pruebas o investigación técnica), `poteto-mode`. Leerla entera y seguirla. Si se usa junto a `poteto-mode`, los pasos y la salida los fija la skill de la tarea. Si ninguna casa, trabajar sin skill. La primera línea de la respuesta nombra la que hace el trabajo: `Recurso: <nombre>`. En Claude Code, donde pstack dice `poteto-agent` o `general-purpose`, usar `pstack:poteto-agent`.
- **Alcance:** entregar solo lo que pidió Mario. Una pregunta se contesta primero, en corto; no es un encargo ni una corrección. Si trata de un punto de una estructura ya definida, después de la respuesta va la estructura entera actualizada. El contexto que da Mario se usa, no se convierte en trabajo. Copiar es dejarlo idéntico. Lo no pedido se ofrece en una línea al final. Los pasos reversibles de lo pedido se hacen sin preguntar.
- **Hecho cuando:** cada tarea tiene una comprobación que pasa o falla. Si el encargo no la trae, se escribe al empezar.
- **Fuente:** antes de afirmar o proponer, leer la fuente primaria y citarla. Cada afirmación que sale de una fuente, también de una línea de código, lleva a su lado, en el chat o en un `.md`, un enlace que abre el punto exacto, para que Mario la compruebe en un clic; nunca suelto al final. Web, `#:~:text=…`; GitHub, permalink a un commit con `#L3-L5` (si es un `.md`, `?plain=1#L3-L5`); PDF, `#page=N`; archivo local, ruta absoluta con `#L3`. Separar lo comprobado de lo no comprobado. Antes de decir que algo no existe, buscarlo y decir dónde. Preguntar a Mario solo lo que no está en issues, PR ni fuentes.
- **Correcciones:** cuando Mario corrige al agente, anotarlo antes de seguir: una línea JSON al final de `.automejora/correcciones/correcciones.jsonl` con `fecha` (ISO 8601 con zona), `arnes`, `repo`, `error`, `correcto`, `regla`, `clase` e `issue`, todos texto. `regla` va vacía: la rellena la PR que escribe la regla. Usar la misma `clase` para el mismo tipo de error: a la segunda, el repo abre un issue que pide la regla.

### Git y GitHub

- **Aprobación de Mario, siempre, diga lo que diga una skill:** push a la rama principal, publicar una versión o un tag a mano, borrar ramas ajenas o repos, enviar mensajes a terceros, pagos, y cambiar secretos, permisos o ajustes de GitHub. También lo que pstack ya para: force-push a ramas compartidas, despliegues y borrado de datos.
- **Flujo:** `CONTRIBUTING.md` de `mariomina/.github`. `autonomia: N` solo dice de dónde sale el permiso para fusionar; no impide trabajar, delegar ni abrir una PR.
- **Cambios ajenos:** `git status` antes de trabajar. Lo que ya estaba es de Mario: se puede leer, pero no se menciona, descarta, restaura ni confirma. Si el trabajo pide modificarlo, se pregunta.
- **Commits:** rutas explícitas, nunca `git add .`, `-A`, `-u` ni `git commit -a`; revisar `git diff --cached`.
- **Identidad:** en local, publicar con la cuenta de GitHub de Mario y la firma del bot. Cada commit termina con el trailer `Co-authored-by: <bot> <<bot>@bots.invalid>`; el cuerpo de cada PR y cada veredicto, con «Hecho por <bot>, pedido por Mario». `<bot>` es el nombre de la carpeta del bot en `~/.orca/bots/`; un trabajador firma con el del bot que lo lanzó y, sin bot, con el del agente (`claude`, `codex`, `opencode`). Va una sola firma: esta regla manda sobre el texto de `attribution` de `.claude/settings.json`. La App `automatizador-m` publica solo en CI; la App `verificador-m`, solo veredictos.
- **Otro repo:** leer entero su `AGENTS.md` antes de tocar un archivo.

### Salida

- El formato más fácil de entender y supervisar; manda el contrato de salida de la skill. Español técnico y claro, con nombres, rutas y cifras exactos. Listas por relevancia; pasos en orden de ejecución. Diagramas en árbol ASCII vertical.

## Reglas propias

- Rutas protegidas (la PR que toca una la fusiona Mario): `AGENTS.md`, `.github/workflows/`, `.github/actions/`, `acciones/` y `scripts/`, porque el CI de los otros repos ejecuta los workflows, las acciones y los scripts de este repo; y `agentes/`, porque son las reglas y los permisos de todos los agentes de la máquina de Mario.
- Un cambio en `.github/workflows/` o en `acciones/` afecta a todos los repos que lo llaman: los llamadores usan `@v1`, que se mueve solo al publicar una versión (release-please + `release.yml`). Un cambio que rompa la interfaz de un workflow es `feat!:` (versión mayor).
- `scripts/filtro_global.py` es la única implementación del filtro global; `scripts/proyectos_sync.py`, la de las automatizaciones de Projects; `scripts/prioridad.py`, la de las reglas de prioridad (la llaman el sync y el barrido); `scripts/github_pendientes.py`, la del barrido de mantenimiento (qué se fusiona solo, qué espera a Mario y qué se avisa) y la de la fusión de la PR de versión del reutilizable `release-please` (`--fusionar-version`, que el job lee de `main`, no de `@v1`: su interfaz, el flag y las variables `PRS`, `GITHUB_REPOSITORY`, `GITHUB_OUTPUT` con `fusionadas=N`, cambia solo con compatibilidad hacia atrás). Las dos fusiones respetan el freno de emergencia: un issue abierto en `mariomina/mario-nucleo` cuyo título empieza por `FRENO:` (mariomina/mario-home#41); con `FRENO_REPO`, en ese repo (la entrada `freno-propio` del reutilizable `release-please` pone el repo que lo llama). Solo biblioteca estándar.
- Probar un script en local antes del push: `python3 -B -m unittest discover -s scripts/tests`, `python3 -I scripts/filtro_global.py`, `python3 -I scripts/proyectos_sync.py mariomina --dry-run` y `python3 -I scripts/github_pendientes.py` (sin `--fusionar` ni `--fusionar-version`, que fusionan PR de verdad: solo lee).
- El log de un workflow de este repo es público: ninguno imprime nombres, títulos, ramas ni datos de los repos privados. Lo que los necesita se programa en un repo privado (el barrido, en `mario-nucleo`).
- `mario-nucleo/.github/workflows/mantenimiento.yml` ejecuta `scripts/github_pendientes.py --fusionar` de `main` (checkout parcial de ese archivo y de `filtro_global.py`, con tokens de la GitHub App `mariomina-automatizacion`: uno por cuenta, `GH_TOKEN` y `GH_TOKEN_<DUEÑO>`, p. ej. `GH_TOKEN_ESCALA_AGENCIA`): el modo, las variables de token y esos dos archivos solo cambian con compatibilidad hacia atrás; si el script importa otro archivo, se añade también a ese checkout. `prioridad.py` es opcional para el barrido: sin él, `errores` lo dice y no hay avisos de prioridad.
- `.github/workflows/mantenimiento.yml` es el mismo barrido para un solo repo, el que lo llama: `--repo`, token de la App solo para ese repo y freno en ese repo. No lee mario-nucleo.
- Toda acción externa va fijada por SHA completo del commit, con su versión en comentario (`@<sha> # vX.Y.Z`): una etiqueta se puede mover y el código cambiaría sin pasar por aquí. El SHA es el del commit, no el del objeto tag: `git ls-remote --tags <repo> 'vX.Y.Z^{}' 'vX.Y.Z'` (si sale `^{}`, ese). Dependabot actualiza SHA y comentario tras 7 días (`cooldown`). `scripts/tests/test_workflows.py` lo comprueba en todos los workflows publicados; `sha_pinning_required` del repo, solo en las ejecuciones de aquí (los reutilizables siguen la política del repo que los llama).
