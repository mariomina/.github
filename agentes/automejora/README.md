# Automejora

`registrar.py` es el único escritor del registro de correcciones (AD-22, AD-23). El recolector del bot `jardinero` lee
ese registro con la misma regla de clases.

## Recolector

`python3 -I ~/.orca/bots/jardinero/skills/recolector-de-correcciones/recolector.py [--aviso] [--raiz <carpeta>]` lista las clases
candidatas a regla: con 2 filas o más, o en 2 repos o más, y sin `regla` (la del núcleo cuenta para todos los repos), o con
regla y 2 filas o más **posteriores a su regla más reciente** (ver «Una clase que se repite con regla»). El informe de cada
candidata muestra los datos, sin juicio: de cada regla que existe, su sitio, su fecha y las filas posteriores a ella, y los
repos sin regla.
Lee los `.nucleo/correcciones.jsonl` bajo `--raiz` (por defecto `~/Documentos/Mario`) y no escribe nada. La regla es la
de `registrar.py clases` (`registrar.decidir`, una sola decisión por clase), sin segunda copia. Una línea rota se
nombra en stderr (archivo y línea) y se salta. Con `--aviso` y sin candidatas no imprime nada y sale 3 (0 con candidatas o sin `--aviso`; 1 es error y 2 un argumento
mal puesto), para que Orca salte la corrida. Es el `precheck` del bot `jardinero` de Orca (`~/.orca/bots/jardinero/`).

## Registro de correcciones

Cada repo lleva su registro en `<raíz git>/.nucleo/correcciones.jsonl`. `anotar` no lo toca: escribe en un buzón fuera de
git, `~/.local/state/mario-nucleo/correcciones-pendientes.jsonl`, y así ninguna copia de trabajo queda con cambios.

```
anotar ──▶ buzón ──▶ publicar ──▶ PR `correcciones/pendientes` ──▶ rama principal ──▶ la fila sale del buzón
```

**Repo con `.automejora/correcciones/`** (los que nacen de `mario-plantilla-repo`): `anotar` añade la fila a
`.automejora/correcciones/correcciones.jsonl` de la copia de trabajo actual, para que vaya en la PR del trabajo. No pasa por
el buzón ni por `publicar`, y no crea `.nucleo/`. Lo decide la carpeta; si falta el archivo, lo crea. Las demás órdenes
siguen leyendo solo `.nucleo/`.

`publicar` corre sin modelo y repetirlo no duplica nada:

- Compara el buzón con el registro de la rama principal de cada repo y deja en una sola PR por repo las filas que faltan.
  Si la PR ya está abierta, la actualiza. Escribe solo por la API de GitHub, como la App `automatizador`.
- Quita una fila del buzón cuando la ve en la rama principal, no antes.
- Las filas de un repo **público** van al registro de `mariomina/mario-nucleo`, que es privado: citan a Mario y a otros repos.
- Una fila con una `regla` de tipo check que no resuelve en la rama principal se queda en el buzón y sale como fallo.
- Al final corre `git/actualizar_copias.py` para el núcleo, que pone al día la copia de Mario si no tiene cambios.

Hasta que su PR se fusiona, una corrección no cuenta en `clases` ni en el recolector.

### Órdenes

`python3 -I ~/.agents/automejora/registrar.py <orden>`. Solo biblioteca estándar.

| Orden | Qué hace | Salida |
|---|---|---|
| `anotar "<error>" --correcto "<qué quería Mario>" --clase <clase> [--issue owner/repo#n] [--arnes claude\|claudian\|otro] [--quien <bot>] [--regla "<check>"]` | Añade una fila al buzón, o al registro de `.automejora/correcciones/` si el repo tiene esa carpeta, con el repo del directorio actual; lo crea si falta. Antes de elegir la clase, mira `clases`: se reutiliza una si es el mismo error | 0 y `Anotada (n en <archivo>)`; 2 si el directorio no es un repo git o no tiene remoto `origin`, si el perfil dice `registro: false` o si `error`, `--correcto` o `--clase` van vacíos o la clase no es kebab-case; 1 si una línea de ese archivo está rota |
| `publicar [--aviso] [--buzon <archivo>]` | Lleva las filas del buzón a su repo por una PR (ver arriba) | 0; 1 si algo no se pudo publicar, con el motivo en stderr. Con `--aviso`, para el `precheck` de Orca: 0 si algo falló y 3 si no, porque Orca solo arranca el agente con 0 |
| `regla <n> "<check>" [--nueva]` | Pone `regla` en la fila n (la 1 es la primera) y `regla_fecha`, el instante en que se pone. Si la fila ya tenía `regla`, cambia solo el texto y conserva la fecha: un renombre o un recorte no reinicia la cuenta de recaídas. Con `--nueva` es otra regla y la fecha es la de ahora. Es el único cambio que reescribe una fila | 0; 2 si la fila n no existe, o si el valor tiene forma de check y no resuelve |
| `checks [--lineas n[,n…]]` | Resuelve las `regla` de tipo check del registro del repo actual. Con `--lineas`, solo esas líneas: lo que corre el paso `reglas` del CI sobre las filas que añade la PR | 0; 1 si una no resuelve, nombrando `archivo:línea`, el número de fila y qué le falta |
| `clases [--todos [--raiz <carpeta>]]` | Cuenta las filas por clase del repo actual. Con `--todos` lee también, sin copiar nada, los `.nucleo/correcciones.jsonl` bajo `--raiz` (por defecto `~/Documentos/Mario`). Cuenta repos, no copias: dos copias o worktrees del mismo repo (mismo `git rev-parse --git-common-dir`) cuentan como uno | 1 si una clase con 2 filas o más no tiene `regla` en ninguna (`✗ sin regla en <repo>`), o si tiene regla y 2 filas o más posteriores a la más reciente (`✗ regla de <sitio> (<fecha>): <regla>; N filas posteriores a ella`); con `--todos`, también si una clase está en 2 repos o más y el núcleo no tiene `regla` para ella, o si el núcleo tiene regla para ella y entre todos los repos hay 2 filas o más posteriores a la regla vigente. Sin `--todos` solo se mira el repo actual, sin consultar el núcleo: es la vista local, y `--todos` es la que coincide con el recolector |
| `repartir --repo <owner/repo> [--repo …] --a <copia> [--desde <global>]` | Copia, byte a byte, las filas de esos repos del archivo global (por defecto `~/.local/state/mario-nucleo/correcciones.jsonl`) a `<copia>/.nucleo/correcciones.jsonl`. No toca el global. Repetirla no añade filas: compara la línea entera | 0 y `n filas, m ya estaban`; 1 si una línea del global no es un objeto JSON, o si tras copiar falta alguna fila |

**Línea del archivo y número de fila no son lo mismo.** `regla <n>` cuenta filas, y `checks` y `--lineas` cuentan
líneas del archivo, que es lo que da el diff de una PR. Una línea en blanco separa las dos cuentas, así que el aviso
de `checks` trae las dos: `archivo:<línea>` y `es la fila <n>`. Para corregir una fila rota se usa ese `<n>`.

Una línea rota en el registro de un repo hace salir con 1 a `regla`, `checks` y `clases`, y nombra `archivo:línea`; no
se repara sola. La excepción es `checks --lineas`: ahí solo se leen y se validan las líneas pedidas, porque el
registro es de solo añadir y una línea vieja rota no es asunto de la PR que añade las nuevas. `anotar` y `publicar`
bloquean `correcciones-pendientes.jsonl.lock` junto al buzón (en `.automejora/correcciones/`, `anotar` bloquea la propia
carpeta y no deja archivo), y `regla`, `.nucleo/correcciones.jsonl.lock` (`flock`, en
`.gitignore`); cada uno espera a que el otro lo suelte.

### Esquema de la fila

Una fila JSON por línea, UTF-8, `ensure_ascii=False`. Solo se añaden filas (salvo `regla <n>`).

| Campo | Tipo | Regla |
|---|---|---|
| `fecha` | ISO 8601 UTC, en segundos | la pone el escritor |
| `arnes` | `claude` \| `claudian` \| `otro` | sin `--arnes`, `CLAUDE_CODE_SESSION_ID` → `claude`; si no, `otro` |
| `repo` | `owner/repo` | `origin` del repo del directorio actual |
| `error` | texto, una frase | obligatorio |
| `correcto` | texto | obligatorio |
| `regla` | texto | vacío, o el check o la línea que la cubre; la forma del valor dice cuál de los dos es (ver abajo) |
| `regla_fecha` | ISO 8601 UTC, en segundos | solo si la puso `regla <n>` en una fila sin regla, o con `--nueva`: desde cuándo rige la regla. Cambiar el texto de una regla no la toca. `anotar --regla` no la escribe: la regla rige desde la `fecha` de la fila |
| `clase` | kebab-case | obligatorio |
| `issue` | `owner/repo#n` o vacío | opcional |
| `quien` | texto o vacío | el bot o agente de `--quien`; sin él, la sesión de Orca (`ORCA_AGENT_SESSION_ID`). Las filas anteriores al buzón no lo tienen |

Una fila sin `issue` se lee como `issue: ""`; las 2 filas migradas que no lo tienen se copiaron tal cual.

### Una clase que se repite con regla

Una clase con `regla` vuelve a ser candidata si tiene **2 filas o más con `fecha` posterior a la de su regla más
reciente**: Mario repitió la corrección con la regla ya puesta. Sin `regla`, la candidata sigue siendo la clase con
2 filas o más. La regla rige desde `regla_fecha`; la fila con `regla` y sin ese campo (las filas anteriores a él, y las que
anota `anotar --regla`) usa su `fecha`. **Es una aproximación**: en una fila antigua, `fecha` es la de la corrección, y
la regla pudo ponerse después; las filas entre las dos fechas cuentan como anteriores y no se ven. Se comparan instantes,
no texto, y una fecha ausente o que no se puede leer no cuenta como anterior ni como posterior. Con varios repos
(`clases --todos`, recolector) la clase con regla en el núcleo cuenta las filas posteriores de todos los repos; una fila
que está en dos copias del mismo repo cuenta una vez.

La decisión es una sola, por clase (`registrar.decidir`), y la comparten `clases --todos` y el recolector; cada clase sale
y cuenta una vez. **La regla vigente de una clase en un repo es la más reciente entre la de ese repo y la del núcleo**: una
regla local antigua no gana a una del núcleo más reciente, y 2 filas en un solo repo cuentan contra la regla del núcleo
si son posteriores a ella. Una regla que solo está en otro repo, que no es el núcleo, **no cubre a los demás repos**: sus
filas sin regla se juzgan como siempre (2 filas en un repo, o la clase en 2 repos o más). `clases` sin `--todos` no
consulta el núcleo, porque solo mira el repo actual; si la clase tiene ahí una regla antigua y el núcleo una más
reciente, `clases` puede marcarla y `clases --todos` no. Esa diferencia es la de la vista local frente a la global.

**Qué dice el informe.** Muestra datos y no juzga qué regla falló: `registrar.motivos` escribe, para `clases --todos` y para el
informe del recolector, una línea por cada regla que existe (la del núcleo y la de cada repo), `regla de <sitio>
(<fecha>): <regla>; N filas posteriores a ella` (`1 fila posterior` en singular; una regla sin filas posteriores se lista
con 0; la fila posterior se cuenta contra esa regla, aunque otra más reciente rija en su repo; el texto de la regla va en
una sola línea). Aparte, `sin regla en <repos>` nombra solo los repos con filas de la clase que no tienen regla vigente
(ni propia ni del núcleo), y no sale si todos la tienen; y, si el núcleo no tiene regla para la clase y está en 2 repos o
más, `el núcleo no tiene regla para esta clase, que está en N repos`. Qué clases salen no depende de lo que se muestra: el
umbral es el de arriba (con regla del núcleo cuentan las filas posteriores de todos los repos; sin ella, las de un mismo
repo).

### Las dos formas de `regla`

Una `regla` es una de dos cosas, y **la forma del valor dice cuál**: no hay campo de tipo ni etiqueta.

| Tipo | Forma del valor | Qué es | Quién la juzga |
|---|---|---|---|
| **check** | `<ruta>` a un archivo bajo una carpeta de prueba, con `::test` o `::Clase::test` detrás si acota uno; o `ruff:<CÓDIGO>` | una **restricción dura**: la máquina impide repetir el error | `registrar.py checks` y el paso `reglas` del CI; si no resuelve, la PR no entra |
| **línea** | cualquier otro texto: `GLOSSARY.md`, `docs/modo-de-uso.md; principio: construir solo lo necesario`, una frase | una línea escrita que alguien tiene que leer y aplicar | nadie; vale lo que valga quien la lea |

El valor de tipo check tiene que ser el valor entero, sin texto alrededor ni espacios: «el test `X` lo cubre» es de
tipo línea, aunque nombre un test. Las carpetas de prueba son las que recorre el bucle de tests de
`.github/workflows/pr.yml`, y los códigos de `ruff:` los que activa el `ruff.toml` de `automejora/` (lo trae la
historia 8.1 de E08; hasta entonces ningún `ruff:<CÓDIGO>` resuelve, y `registrar.py` lo dice con esas palabras).

Un valor de tipo check **tiene que resolver**, y resolver es que el check exista y tenga la forma de lo que un
corredor recoge: el archivo existe y es un `test*.py`; con `::Clase::test`, la clase está en él y el test, con
nombre que **empieza por `test`** (el prefijo que recogen `unittest` y `pytest`), está **dentro de esa clase**; con
un solo nombre detrás de `::`, el archivo lo define como clase, o como test —mismo prefijo— de cualquiera de sus
clases o del módulo; o el código de ruff está activado en ese `ruff.toml` (gana el prefijo más específico de
`select` o `ignore`, como en ruff). `anotar --regla` y `regla <n>` lo comprueban al escribir y salen con 2 si no
resuelve, así que una regla rota no llega nunca al archivo. Una regla de tipo línea pasa siempre: la forma la
declara como lo que es, una línea escrita, no una promesa de check.

**Límite conocido de `<ruta>[::<nombre>]`.** La forma se lee con `ast`; no se le pregunta al corredor, que tendría
que importar el archivo. La regla de lo que se mira: **solo las clases del primer nivel del archivo y los `def` del
primer nivel del módulo o de esas clases**. Lo demás no se ve, y nada de lo que se ve se ejecuta, así que lo que
resuelve y lo que el corredor recoge no son la misma lista. Ejemplos, ninguno con efecto en el registro de hoy:

- resuelven y `unittest discover` no los recoge: una clase que no hereda de `unittest.TestCase` y una función
  `test_*` suelta del módulo (`pytest` sí recoge la función); un `test*.py` en una subcarpeta sin `__init__.py`;
- corren y **no** resuelven, porque lo que nombran no está en ese primer nivel: un test heredado
  (`…::Hija::test_h`, con el `def` en la clase madre), una clase de prueba definida dentro de un `if` o un `try`
  (`…::Cond::test_cond`) y un test creado por asignación (`test_alias = Madre.test_h`).

Para el test heredado, escribe la `regla` con un solo nombre (`…::test_h`) o nombra la clase que lo define. Para lo
que ni siquiera se ve, nombra el archivo entero, sin `::`, que sí resuelve.

**Límite conocido de `ruff:<CÓDIGO>`.** Solo se mira el prefijo, no el catálogo de ruff: con `select = ["F"]`, un
código inventado como `ruff:F99999` resuelve igual que `ruff:F811`. Saber si el código existe exige preguntárselo a
ruff, que este repo todavía no instala; lo trae la historia 8.1 de E08 con el `comprobar.py` de `automejora/`
(AD-54). Hasta
entonces no hay ningún `ruff.toml`, así que ningún `ruff:<CÓDIGO>` resuelve y el límite no tiene efecto.

Solo una `regla` de tipo check es una restricción dura. Una de tipo línea cuenta en OKR-4 como fila con `regla`, pero
no en la segunda cifra (`con check`) que mide `medir.py`.

### Ramas que añaden filas

`.gitattributes` lleva `.nucleo/correcciones.jsonl merge=union`: en un merge o rebase local, git junta las filas
nuevas de las dos ramas sin conflicto (lo prueba `automejora/tests/test_registrar.py`).

**GitHub no aplica `merge=union` en el botón de fusión de una PR.** Comprobado con 2 PR de prueba contra la base
`prueba-union-base`, cada una con una fila distinta añadida a `.nucleo/correcciones.jsonl`: mariomina/mario-nucleo#560
y mariomina/mario-nucleo#561. Con #560 ya fusionada con squash, GitHub marcó #561 como `CONFLICTING` / `DIRTY` y
rechazó la fusión («the merge commit cannot be cleanly created»). Una fusión local de esas mismas 2 ramas salió con
rc=0 y conservó las 2 filas. Las ramas de prueba ya están borradas.

**Qué hace el agente:** si GitHub marca conflicto en este archivo, `git merge origin/main` o un rebase en local, donde
git sí aplica el driver, y push de la rama.

### Migración de las filas globales

Las filas del núcleo pasaron de `~/.local/state/mario-nucleo/correcciones.jsonl` a `.nucleo/correcciones.jsonl`
de este repo: unas con el nombre anterior del repo en `repo` y otras con `mariomina/mario-nucleo`. Las copió
`registrar.py repartir` con un `--repo` por cada nombre, en una sola ejecución para conservar el orden del archivo
global (la orden exacta está en el cuerpo de la PR #509):

```
registrar.py repartir --repo <nombre anterior> --repo mariomina/mario-nucleo --a <copia del núcleo>
```

El archivo global se queda como estaba: aún guarda las filas de `mariomina/mario-2-cerebro`, que se reparten cuando la
bóveda adopte el núcleo. Renombrarlo a `correcciones.jsonl.migrado-<fecha>` espera a que todas sus filas tengan destino
y a la aprobación de Mario.
