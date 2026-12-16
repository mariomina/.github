# Contribuir

1. **La PR es la unidad de trabajo; el issue es opcional.** Un cambio se abre directamente como PR, con su contrato en el cuerpo (paso 4). Un issue sirve para anotar un problema, una épica o una dependencia antes de que haya código (Épica, Tarea, Bug o Mejora); una tarea grande va como sub-issue de su épica y las dependencias, como «bloqueado por». Si se abre, el issue nace configurado: tipo, etiqueta `area/<x>`, épica y los campos del Project `Status`, `Prioridad` y `Tamaño`.
   - **Agentes:** con `gh`, dejando el issue con el tipo, la etiqueta `area/<x>`, la épica y los campos del Project antes de empezar (mariomina/mario-home#234).
   - **Mario:** el formulario del tipo en «New issue», que fija tipo y Project; después, la etiqueta `area/<x>`, la épica y los campos del Project.
   - **Prioridad:** la calcula `scripts/prioridad.py` (`prioridad()`); para poner otra, una línea `Motivo de prioridad: <texto>` en el cuerpo.
2. **Una rama por PR**, desde `main`, con un nombre corto y descriptivo (GitHub flow). Ningún check exige un formato.
3. **Commits pequeños** con [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/) (`feat:`, `fix:`, `docs:`, `chore:`…).
4. **Una PR por rama**, con título convencional (lo comprueba el check `pr`) y el **contrato de PR** en el cuerpo: 40 líneas como máximo y las secciones de pstack, en este orden: `## Why` (qué problema resuelve y para quién), `## What changed` (qué hace ahora, en puntos comprobables), `## Scope`, `## Tradeoffs`, `## Blast Radius` y `## Verification` (cómo se comprobó cada punto). `Why`, `What changed` y `Verification` son obligatorias; las otras se borran si están vacías. La plantilla es `.github/pull_request_template.md`; el paso `Contrato de PR` de `acciones/pr` falla y nombra la sección obligatoria que falta o está vacía. Una PR abierta con el formato anterior (`## Objetivo`, `## Hecho cuando`, `## Prueba`) sigue pasando. Quedan exentas las PR de Dependabot (`contrato-exentos`) y las de release-please (rama `release-please--branches--`, `contrato-ramas-exentas`). El paso `Consistencia (nombres viejos y rutas)` falla si la PR añade un nombre de `scripts/nombres_viejos.txt` o una ruta citada que no existe, e indica archivo y línea. El verificador juzga el head contra `What changed` y `Verification` y, si la PR cierra una issue, contra su `Hecho cuando`.
   - **Con issue:** si la PR lo cierra, lleva `Closes #<n>`; si el objetivo necesita varias PR, las intermedias llevan `Refs #<n>`. Sin issue, no hace falta ninguno.
   - **Etiqueta y Project:** la PR lleva la etiqueta `area/<x>` (la de su issue, si lo hay) y entra en el Project: los agentes, con `gh`; Mario, a mano.
5. **CI en verde** antes de fusionar. **Solo squash:** una PR es un commit en `main`, con el título de la PR como mensaje; revertir es una sola operación. La rama se borra al fusionar.
6. **Versiones y changelog** los genera release-please desde los commits: no se edita un `CHANGELOG.md` a mano.

## Etiquetas

Solo `area/<x>`, una por issue: la carpeta donde cae el cambio. El tipo va en el formulario del issue y la prioridad, en el campo del Project. Las etiquetas por defecto de GitHub (`bug`, `enhancement`…) no se usan; las `autorelease: *` son de release-please.

| Repo | Áreas | Fuente |
|---|---|---|
| `.github` | `scripts`, `acciones`, `plantillas`, `ci` | Carpetas `scripts/` y `acciones/`; `plantillas` = `.github/ISSUE_TEMPLATE/` y los documentos base de la raíz; `ci` = `.github/workflows/` y `dependabot.yml` |

Un repo sin fila usa las carpetas de primer nivel de su raíz, más `ci`. Un área nueva entra aquí por PR y después se crea la etiqueta.
