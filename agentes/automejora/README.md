# Automejora: registro de correcciones

`registrar.py` es la **fuente canónica** del programa que cada repo lleva en `.automejora/registrar.py`. No se instala
en ninguna carpeta global: un repo importado en otra máquina anota y cuenta sin nada de fuera. Los bots **no llevan
programa**: anotan una línea a mano en su registro y cuentan con el prompt de su rutina (`docs/registro-unico/`,
secciones 3 y 5).

## Copias

- `python3 -I scripts/copiar_registrar.py <repo>` copia este `registrar.py` a `<repo>/.automejora/` y escribe
  `.automejora/registrar.origen`: `{"version", "commit", "sha256"}`. Es la única forma de actualizar una copia.
- `python3 -I scripts/copias_registrar.py --repo <repo>` falla si la copia falta, está editada a mano, está atrasada
  o difiere del canónico con la misma `VERSION`. Lo ejecuta el paso `Copia de registrar.py` de `acciones/pr`
  (entrada `registrar-copia`, apagada por defecto: cada repo la enciende en su PR de adopción).
- Quien cambie `registrar.py` sube `VERSION`; si no, `copias_registrar.py` lo dice.

## Órdenes (`python3 -I .automejora/registrar.py <orden>`)

| Orden | Qué hace | Salida |
|---|---|---|
| `anotar "<error>" --correcto "<qué quería Mario>" --clase <clase> [--bot-dir <carpeta>] [--issue owner/repo#n] [--arnes claude\|codex\|opencode\|claudian\|otro] [--quien <texto>] [--regla "<check>"]` | Añade una fila. Repo **privado**: a `.automejora/correcciones/correcciones.jsonl` del repo (lo crea con su `.gitattributes` si falta). Repo **público**: al registro del bot, `<carpeta del bot>/automejora/correcciones.jsonl`. | 0 y `Anotada (n en <archivo>)`; 2 si no está en un repo git, no tiene `origin`, `error`, `--correcto` o `--clase` van vacíos o la clase no es kebab-case, la `regla` tiene forma de check y no resuelve, o el repo es público y no se sabe qué bot trabaja; 1 si una línea del registro está rota |
| `regla <n> "<check>" [--nueva]` | Pone `regla` y `regla_fecha` en la fila n (la 1 es la primera). Si ya tenía `regla`, cambia solo el texto y conserva la fecha; con `--nueva` es otra regla y la fecha es la de ahora. | 0; 2 si la fila no existe o el valor tiene forma de check y no resuelve |
| `checks [--lineas n[,n…]]` | Resuelve las `regla` de tipo check del registro. Con `--lineas`, solo esas líneas. | 0; 1 si una no resuelve, nombrando `archivo:línea` y el número de fila |
| `clases` | Cuenta las filas por clase del registro del repo. | 1 si una clase con 2 filas o más no tiene `regla`, o tiene regla y 2 filas o más posteriores a ella |
| `--version` | Imprime `VERSION`. | 0 |

## Destino: público o privado

La visibilidad del repo se decide así, en este orden, y la primera que responde gana:

1. `REPOS_PUBLICOS` (en `registrar.py`): `mariomina/.github` y `Escala-Agencia/.github`. Gana a todo.
2. La línea `visibilidad: publico` o `visibilidad: privado` del `AGENTS.md` del repo, junto a `tipo-repo:`.
3. `gh api repos/<owner/repo> --jq .private`, si hay `gh`.
4. Si nada lo dice, se trata como **público** y avisa por stderr: nunca se escribe una fila en un repo que lo sea.

Un repo público nunca recibe la fila. Va al registro del bot, con la misma línea que un bot escribe a mano:
`fecha, arnes, bot, error, correcto, regla, clase, item, quien`. El repo va como prefijo del `error` (`[owner/repo] …`)
y `item` lleva el número de `--issue`. El bot sale de `--bot-dir`, de `ORCA_BOT` (una carpeta) o del directorio actual
si está dentro de `.orca/bots/<bot>/`; si ninguno lo identifica, sale con 2 y no escribe nada.

## Esquema de la fila de repo

Una fila JSON por línea, UTF-8, `ensure_ascii=False`. Solo se añaden filas (salvo `regla <n>`).

| Campo | Tipo | Regla |
|---|---|---|
| `fecha` | ISO 8601 UTC, en segundos | la pone el escritor |
| `arnes` | `claude` \| `codex` \| `opencode` \| `claudian` \| `otro` | sin `--arnes`, `CLAUDE_CODE_SESSION_ID` → `claude`; si no, `otro` |
| `repo` | `owner/repo` | `origin` del repo del directorio actual |
| `error`, `correcto` | texto | obligatorios |
| `regla` | texto | vacío, o el check o la línea que la cubre |
| `regla_fecha` | ISO 8601 UTC | solo si la puso `regla <n>`: desde cuándo rige. Cambiar el texto no la toca |
| `clase` | kebab-case | obligatorio |
| `issue` | `owner/repo#n` o vacío | opcional |
| `quien` | texto | `--quien`; sin él, la sesión de Orca (`ORCA_AGENT_SESSION_ID`) |

Una fila sin `issue` o sin `quien` se lee igual (los formatos viejos siguen valiendo).

## Una clase que se repite

`clases` marca como candidata una clase sin `regla` con 2 filas o más, o con `regla` y 2 filas o más con `fecha`
posterior a la de su regla más reciente (`regla_fecha` o, si falta, la `fecha` de su fila). Es una aproximación: las
filas entre la fecha de una corrección y la de su regla cuentan como anteriores. El workflow `correcciones.yml` abre
el issue por clase.

## Las dos formas de `regla`

La forma del valor dice el tipo, sin campo aparte.

| Tipo | Forma | Quién la juzga |
|---|---|---|
| **check** | `<ruta>` a un archivo bajo una carpeta de prueba, con `::test` o `::Clase::test` si acota uno; o `ruff:<CÓDIGO>` | `registrar.py checks`: si no resuelve, la PR no entra |
| **línea** | cualquier otro texto | nadie: vale lo que valga quien la lea |

Resolver es que el archivo exista y sea un `test*.py` y, con `::`, que la clase y el test (nombre que empieza por `test`)
estén en su primer nivel (se lee con `ast`, no se ejecuta). `ruff:<CÓDIGO>` resuelve si `.automejora/ruff.toml` activa
ese código (por prefijo; no se consulta el catálogo de ruff). `anotar --regla` y `regla <n>` lo comprueban al escribir.

## Ramas que añaden filas

`.automejora/correcciones/.gitattributes` lleva `correcciones.jsonl merge=union`: en un merge o rebase local, git junta
las filas nuevas de las dos ramas. GitHub no aplica `merge=union` en el botón de fusión de una PR: si marca conflicto
en este archivo, `git merge origin/main` en local y push de la rama.
