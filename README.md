# .github de mariomina

Valores por defecto de GitHub para los repos de `mariomina` que no tienen los suyos ([docs](https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/creating-a-default-community-health-file)). Es público porque GitHub lo exige.

| Ruta | Qué hereda cada repo |
|---|---|
| `.github/ISSUE_TEMPLATE/` | 4 formularios: Épica, Tarea, Bug, Mejora |
| `CONTRIBUTING.md` · `SECURITY.md` | Forma de contribuir y aviso de seguridad |
| `.github/pull_request_template.md` | Plantilla de PR con el formato de pstack: `## Why`, `## What changed`, `## Scope`, `## Tradeoffs`, `## Blast Radius`, `## Verification` |
| `acciones/pr/` | Acción compuesta con los checks de PR en un solo job (mariomina/mario-home#134): título convencional, contrato de PR (`## Why`, `## What changed`, `## Verification`; `scripts/contrato_pr.py`), consistencia de nombres viejos y rutas (`scripts/consistencia.py`), citas con enlace al punto exacto en los `.md` (`scripts/citas.py`), `AGENTS.md` (filtro global, modo repo), secretos con gitleaks (`scripts/secretos.py`), reglas resolubles (`scripts/reglas.py`), copia de registrar.py al día (`scripts/copias_registrar.py`, apagada por defecto), marcas de conflicto sin cerrar, `Lint` (ruff con la configuración del repo, `lint-config` y `lint-version`; se saltea si el repo no tiene ninguna) y CI de Python con uv. Se llama como paso: `uses: mariomina/.github/acciones/pr@v1`. GitHub redondea cada job a 1 min, así que un job con pasos gasta menos cuota que 3 jobs |
| `.github/workflows/` | Workflows reutilizables (`ci-python`, `pr-titulo`, `release-please`, `mantenimiento`): no se heredan, se llaman con `uses: mariomina/.github/.github/workflows/<archivo>@v1`. `ci-python`, `pr-titulo` y `agents-md` quedan hasta que ningún repo los llame; los repos nuevos usan `acciones/pr` |
| `.github/workflows/proyectos.yml` + `scripts/proyectos_sync.py` | Automatizaciones de los Projects de la cuenta y de la org cada 15 min (el workflow se mantiene vivo solo frente a los 60 días sin actividad; su log solo tiene cuentas): alta de los issues de los repos enlazados, primer Status al entrar, último al cerrar, archivado a los 14 días. Secreto `PROJECTS_TOKEN` (`gh secret set PROJECTS_TOKEN -R mariomina/.github --body "$(gh auth token)"`; repetir si se renueva el token de `gh`) |
| `.github/workflows/agents-md.yml` + `scripts/filtro_global.py` | Filtro global (mariomina/mario-2-cerebro#276): el `AGENTS.md` de cada repo existe, declara `tipo-repo` y no exceptúa reglas globales. En local revisa además los duplicados frente a las reglas globales de `mario-nucleo/REGLAS-GLOBALES.md` y, con `--nombres`, que los documentos base no nombren un repo ni un check que no existe (#55) |
| Versiones | release-please + `release.yml`: cada versión mueve el tag `v<major>`. Los repos llaman a los reutilizables con `@v1`. **Decisión:** `v1` es mutable a propósito, como recomienda GitHub para el tag mayor de una acción ([releasing and maintaining actions](https://docs.github.com/en/actions/how-tos/create-and-publish-actions/release-and-maintain-actions)): un cambio llega a todos los repos sin una PR en cada uno. Se acepta porque quien publica y quien llama son el mismo dueño y el tag solo lo mueve `release.yml` tras fusionar en `main`; las acciones de terceros, en cambio, van por SHA. El reutilizable `release-please` crea la PR de versión con el token de la GitHub App (secreto `APP_PRIVATE_KEY`, que le pasa el repo que lo llama), espera su CI y la fusiona solo en verde (`github_pendientes.py --fusionar-version`); ese merge dispara la publicación (mariomina/.github#28, mariomina/mario-2-cerebro#280) |
| `agentes/` | Reglas comunes, modelos de pstack y denegación de `.env` y `secrets/` para Claude Code, Codex, OpenCode y Antigravity. Se copia a `~/.agents` y `instalar.py` lo lleva a cada agente; `--comprobar` no escribe y sale con 1 si falta algo. `agentes/automejora/` no se instala: es la fuente canónica de `registrar.py`, que cada repo lleva en su `.automejora/` (se copia con `scripts/copiar_registrar.py` y la acción `acciones/pr` comprueba que no se separe). **Instalar o actualizar**, desde la raíz: `mkdir -p ~/.agents && cp -r agentes/reglas agentes/permisos ~/.agents/ && python3 -I ~/.agents/permisos/instalar.py` |
| `verificador-m/comentar.py` | Publica un veredicto en una PR como la GitHub App `verificador-m`, como comentario y como status `verificador-m` del commit verificado (`success` con PASS o PASS+NOTES, `failure` con FAIL): `python3 -I comentar.py <dueño>/<repo>#<n> --archivo <veredicto.md>`. Pide dos tokens limitados al repo de la PR, uno con `pull_requests: write` y otro con `statuses: write`; sin clave o sin repo falla y no publica, y si solo falla el status, el comentario queda publicado y avisa. Los bots locales usan la copia instalada en `~/.agents/verificador-m/`; cómo instalarla y rotar la clave, en su docstring |
| `scripts/copiar_registrar.py`, `scripts/copias_registrar.py` | `python3 -I scripts/copiar_registrar.py <repo>` copia `agentes/automejora/registrar.py` a `<repo>/.automejora/` y escribe `registrar.origen` (versión, commit y sha256); `copias_registrar.py` falla si la copia de un repo está editada o atrasada y es lo que corre el paso `Copia de registrar.py` de `acciones/pr` (entrada `registrar-copia`, apagada por defecto) |
| `agentes/permisos/` | Órdenes que ningún agente ejecuta sin el sí directo de Mario (`denegar.json`): `instalar.py` las lleva a Claude Code, Codex, OpenCode y Antigravity, y `--comprobar` dice si falta algo sin escribir. Una PR se fusiona con `python3 -I ~/.agents/permisos/con-el-si.py --item <n> --pr <dueño/repo#n>`; antes, la misma orden con `preguntar` delante de `--item` le pide a Mario el sí en el item con el único texto que vale. Fusionar exige el sí de Mario en el item de Orca, el CI en verde y el veredicto de verificador-m; si la PR toca una ruta protegida, el item tiene que nombrarla antes de ese sí. Con un issue `FRENO:` abierto en el repo de la PR, no hace nada. **Instalar o actualizar** pide la orden directa de Mario, con la orden de la fila `agentes/`. Lo único que interpreta un modelo es `frase-automode.txt`; al cambiarla, pasar `python3 -I agentes/evals/frase_automode.py` |
| `scripts/github_pendientes.py` | Barrido de pendientes de GitHub sobre los repos de los punteros de `mario-nucleo/REGLAS-GLOBALES.md` y de su `AGENTS.md`, en cascada (mariomina/mario-2-cerebro#280). Lo programa `mario-nucleo` (`mantenimiento.yml`, cada 3 h), que es privado: el log del barrido nombra repos, PR, ramas y títulos, y aquí sería público (si corre en un repo público, solo imprime cuentas). Un repo que no dependa del núcleo llama al reutilizable `mantenimiento` de este repo, que lo barre solo a él (`--repo owner/repo`). Fusiona las PR de versión atascadas con CI en verde y las de correcciones que solo añaden filas válidas a `.nucleo/correcciones.jsonl`. Dependabot espera el veredicto de un verificador y el permiso de Mario, como una PR de trabajo (pstack, mariomina/mario-home#134); workflows desactivados, CI rojo en la rama principal (primero), ramas y PR de más de 24 h, repos con más de 3 ramas activas (DORA, mariomina/mario-home#361) e issues sin proyecto solo se avisan. En local: `python3 -I scripts/github_pendientes.py` (tabla) o `--linea` (la línea `GitHub:` de la apertura de sesión de Claudian y Hermes, desde la caché `~/.cache/mariomina-github/pendientes.json`) |

## Comprobar las citas en otro repo

El paso `Citas (enlace al punto exacto)` corre en cada repo, sobre los `.md` de su propia PR; no guarda nada fuera del repo.

- **En el CI:** el repo que ya llama a `mariomina/.github/acciones/pr@v1` lo tiene sin tocar nada. Uno que no, añade este workflow, con los demás checks de `acciones/pr`:

  ```yaml
  on:
    pull_request:
      types: [opened, edited, synchronize, reopened]
  permissions:
    contents: read
    pull-requests: read
  jobs:
    pr:
      runs-on: ubuntu-latest
      steps:
        - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        - uses: mariomina/.github/acciones/pr@v1
  ```

- **Para apagarlo:** `with: { citas: "false" }` en ese paso.
- **En local**, desde la raíz del repo: `git diff origin/main...HEAD | python3 -I <copia de este repo>/scripts/citas.py --diff`. Con `--todo` mira todos los `.md`, también lo antiguo.

Qué cuenta como cita y qué enlace vale está en el docstring de `scripts/citas.py`.

Un repo que tenga su propia carpeta `.github/ISSUE_TEMPLATE/` deja de heredar los formularios; uno con su propia plantilla de PR, la plantilla. Los repos nuevos nacen de [`mario-plantilla-repo`](https://github.com/mariomina/mario-plantilla-repo).
