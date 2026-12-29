# Contribuir

1. **La PR es la unidad de trabajo; el issue es opcional.** Un cambio se abre directamente como PR, con su contrato en el cuerpo (paso 4). Un issue sirve para anotar un problema, una épica o una dependencia antes de que haya código (Épica, Tarea, Bug o Mejora); una tarea grande va como sub-issue de su épica y las dependencias, como «bloqueado por». Si se abre, el issue nace configurado: tipo, etiqueta `area/<x>`, épica y los campos del Project `Status`, `Prioridad` y `Tamaño`.
   - **Agentes:** con `gh`, dejando el issue con el tipo, la etiqueta `area/<x>`, la épica y los campos del Project antes de empezar (mariomina/mario-home#234).
   - **Mario:** el formulario del tipo en «New issue», que fija tipo y Project; después, la etiqueta `area/<x>`, la épica y los campos del Project.
   - **Prioridad:** la calcula `scripts/prioridad.py` (`prioridad()`); para poner otra, una línea `Motivo de prioridad: <texto>` en el cuerpo.
2. **Una rama por PR**, desde `main`, con un nombre corto y descriptivo (GitHub flow). Ningún check exige un formato.
3. **Commits pequeños** con [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/) (`feat:`, `fix:`, `docs:`, `chore:`…).
4. **Una PR por rama**, con título convencional (lo comprueba el check `pr`) y el **contrato de PR** en el cuerpo: 40 líneas como máximo y las secciones de pstack, en este orden: `## Why` (qué problema resuelve y para quién), `## What changed` (qué hace ahora, en puntos comprobables), `## Scope`, `## Tradeoffs`, `## Blast Radius` y `## Verification` (cómo se comprobó cada punto). `Why`, `What changed` y `Verification` son obligatorias; las otras se borran si están vacías. La plantilla es `.github/pull_request_template.md`; el paso `Contrato de PR` de `acciones/pr` falla y nombra la sección obligatoria que falta o está vacía. Una PR abierta con el formato anterior (`## Objetivo`, `## Hecho cuando`, `## Prueba`) sigue pasando. Quedan exentas las PR de Dependabot (`contrato-exentos`) y las de release-please (rama `release-please--branches--`, `contrato-ramas-exentas`). El paso `Consistencia (nombres viejos y rutas)` falla si la PR añade un nombre de `scripts/nombres_viejos.txt` o una ruta citada que no existe, e indica archivo y línea. El paso `Citas (enlace al punto exacto)` falla si un `.md` cita una fuente o nombra una línea de código sin enlace, o con uno que no abre el punto exacto (web `#:~:text=…`; GitHub con commit y `#L3-L5`; PDF `#page=N`; archivo local con `#L3`; un `.md`, con `?plain=1#L3` o `#encabezado`). El verificador juzga el head contra `What changed` y `Verification` y, si la PR cierra una issue, contra su `Hecho cuando`.
   - **Con issue:** si la PR lo cierra, lleva `Closes #<n>`; si el objetivo necesita varias PR, las intermedias llevan `Refs #<n>`. Sin issue, no hace falta ninguno.
   - **Etiqueta y Project:** la PR lleva la etiqueta `area/<x>` (la de su issue, si lo hay) y entra en el Project: los agentes, con `gh`; Mario, a mano.
5. **CI en verde** antes de fusionar. **Solo squash:** una PR es un commit en `main`, con el título de la PR como mensaje; revertir es una sola operación. La rama se borra al fusionar.
6. **Versiones y changelog** los genera release-please desde los commits: no se edita un `CHANGELOG.md` a mano.

## Fusión

1. **Permiso.** Ninguna PR se fusiona sin el permiso de Mario. El permiso sale del nivel de autonomía de la línea `autonomia: N` del `AGENTS.md` del repo:

   | Nivel | De dónde sale el permiso |
   |---|---|
   | `0` | El trabajo que Mario aprueba en el chat, con issue o sin ella |
   | `1` | La delegación escrita del repo |
   | `2` | Lo del nivel 1 y, además, las ejecuciones sin nadie delante |

   Con el permiso, el agente termina el trabajo entero (commits, push de su rama y PR) sin preguntar en cada paso. Sin él, abre la PR y se para en «verificado».
2. **Quién fusiona.** Mario fusiona la PR que toca una ruta protegida; el agente fusiona el resto según la autonomía del repo. Cada repo lista sus rutas protegidas en su `AGENTS.md`. Toda fusión exige CI en verde y el veredicto `PASS` o `PASS+NOTES` de un verificador que no escribió el código (el agente `verificador`), sobre el head actual. Excepciones: las PR de versión de release-please con CI en verde se fusionan solas; las de correcciones (rama `correcciones/pendientes`, que abre `registrar.py publicar` de `mario-nucleo`), también, si solo añaden filas válidas a `.nucleo/correcciones.jsonl`; las de Dependabot esperan el veredicto y el permiso.
3. **Notas del verificador.** Con `PASS+NOTES`, quien fusiona es dueño de cada nota `N<k>`: se arregla en una PR de seguimiento, y va al trabajo diferido (`deferred-work.md`) solo si es irreversible, pide una decisión de producto o es anterior al cambio. El texto tiene formato fijo, para que el jefe de gabinete compruebe que nada se pierde:
   - **`[seguimiento]`:** una PR nueva cuyo cuerpo lleva, bajo `## Why`, `Nota: <owner/repo>#<n> N<k>` (la PR del veredicto).
   - **`[diferido: <motivo>]`:** una PR nueva que añade una entrada a `deferred-work.md` (`_bmad-output/<iniciativa>/`) con `source_plan` (el plan, o `<owner/repo>#<n>` si la PR no tiene plan), `summary` y una `evidence` que empieza por «Nota N<k> del verificador en <owner/repo>#<n>.».
   - Si quien fusiona discrepa del destino, lo escribe en la PR nueva que abre por esa nota.
4. **Ticket.** Una PR que entrega un ticket del árbol de BMAD lleva en su cuerpo, bajo `## Why`, la línea ``Ticket: `<ruta de la historia>` ``. Después de `gh pr create`, la misma PR pone en el frontmatter del plan del ticket (`<historia>-plan.md`) `status: done` y `pr: <owner/repo>#<n>`, y lo empuja. `tickets.py mark <ref> done` cambia solo `status` y conserva `pr:` cuando el plan lleva `ticket: <id>`; si `tickets.py` no está o `mark` falla, se edita el frontmatter a mano. `done` llega a la rama principal solo si la PR se fusiona.
5. **Después de fusionar,** el agente avanza las copias del repo (la de Mario y los worktrees de Orca): `python3 -I ~/.local/share/mario-nucleo/main/git/actualizar_copias.py <repo>`. Las copias con cambios o commits propios no se tocan; el script las nombra.

## Worktrees

Cada agente trabaja en su propio worktree, fuera de la copia de trabajo de Mario, y lo crea con la CLI de Orca (`orca worktree create`, skill `orca-cli`), nunca con `git worktree add`: Orca no ve ni limpia los worktrees que no crea ella. Excepción: una copia desechable en `$TMPDIR` que borra quien la crea. El vault `mario-2-cerebro` trabaja el contenido sin worktree, en el vault principal (la CLI de Obsidian actúa sobre él); su `AGENTS.md` lo detalla.

## Etiquetas

Solo `area/<x>`, una por issue: la carpeta donde cae el cambio. El tipo va en el formulario del issue y la prioridad, en el campo del Project. Las etiquetas por defecto de GitHub (`bug`, `enhancement`…) no se usan; las `autorelease: *` son de release-please.

| Repo | Áreas | Fuente |
|---|---|---|
| `.github` | `scripts`, `acciones`, `plantillas`, `ci` | Carpetas `scripts/` (con `agentes/`) y `acciones/`; `plantillas` = `.github/ISSUE_TEMPLATE/` y los documentos base de la raíz; `ci` = `.github/workflows/` y `dependabot.yml` |

Un repo sin fila usa las carpetas de primer nivel de su raíz, más `ci`. Un área nueva entra aquí por PR y después se crea la etiqueta.
