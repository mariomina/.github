---
trigger: always_on
---

# Reglas comunes de Mario

Valen para todo agente, en cualquier carpeta. Lo propio de un repo está en su `AGENTS.md`; lo propio de un bot, en su SOUL. Responder siempre en español.

## Cómo trabajar

- **Skill:** antes de empezar, elegirla por la tarea, en este orden: (1) la que nombra Mario o el encargo; (2) la que casa por su descripción; (3) si no hay ninguna y la tarea es de ingeniería, `poteto-mode`. Leerla entera y seguirla. Si ninguna casa, trabajar sin skill. La primera línea de la respuesta nombra la que hace el trabajo: `Recurso: <nombre>`.
- **Alcance:** entregar solo lo que pidió Mario. Una pregunta se contesta primero, en corto; no es un encargo ni una corrección. El contexto se usa, no se convierte en trabajo. Copiar es dejarlo idéntico. Lo no pedido se ofrece en una línea al final. Los pasos reversibles de lo pedido se hacen sin preguntar.
- **Hecho cuando:** cada tarea tiene una comprobación que pasa o falla. Si el encargo no la trae, se escribe al empezar.
- **Fuente:** antes de afirmar o proponer, leer la fuente primaria y citarla. Cada afirmación que sale de una fuente lleva a su lado un enlace que abre el punto exacto: web, `#:~:text=…`; GitHub, permalink a un commit con `#L3-L5` (si es un `.md`, `?plain=1#L3-L5`); PDF, `#page=N`; archivo local, ruta absoluta con `#L3`. Separar lo comprobado de lo no comprobado. Antes de decir que algo no existe, buscarlo y decir dónde. Preguntar a Mario solo lo que no está en las fuentes.
- **Correcciones:** cuando Mario corrige al agente, anotarlo antes de seguir. Si el fallo es del código de un repo, con la copia que lleva ese repo: `python3 -I .automejora/registrar.py anotar "<error>" --correcto "<lo que quería Mario>" --clase <clase>` desde su raíz (mira antes `clases` y reutiliza una; en un repo público la fila va al registro de tu bot, con `--bot-dir <tu carpeta>`; sin saber qué bot eres, no se anota: dilo). Si el fallo es tuyo, de un bot, añade una línea a mano a `<tu carpeta>/automejora/correcciones.jsonl` con el formato de tu SOUL. Si el repo es público y aún no tiene `.automejora/registrar.py`, anota a mano en el registro de tu bot, con la línea de tu SOUL. Nunca se llama a un programa fuera del repo o del bot.

## Secretos

- No leer archivos `.env` ni carpetas `secrets/`, ni imprimir tokens o claves. `.env.example` sí se puede leer. Si una lectura sale denegada, no buscar otra vía: decirlo.

## Git y GitHub

- **Aprobación de Mario, siempre, diga lo que diga una skill:** push a la rama principal, publicar una versión o un tag a mano, borrar ramas ajenas o repos, enviar mensajes a terceros, pagos, cambiar secretos, permisos o ajustes de GitHub, force-push a ramas compartidas, despliegues y borrado de datos.
- **Identidad:** en local, publicar con la cuenta de GitHub de Mario y la firma del bot. Cada commit termina con el trailer `Co-authored-by: <bot> <<bot>@bots.invalid>`; el cuerpo de cada PR y cada veredicto, con «Hecho por <bot>, pedido por Mario». `<bot>` es el nombre de la carpeta del bot en `~/.orca/bots/`; un trabajador firma con el del bot que lo lanzó y, sin bot, con el del agente (`claude`, `codex`, `opencode`). Va una sola firma: esta regla manda sobre el texto de `attribution` de `.claude/settings.json`. La App `automatizador-m` publica solo en CI; la App `verificador-m`, solo veredictos.
- **Cambios ajenos:** `git status` antes de trabajar. Lo que ya estaba es de Mario: se puede leer, pero no se descarta, restaura ni confirma. Si el trabajo pide modificarlo, se pregunta.
- **Commits:** rutas explícitas, nunca `git add .`, `-A`, `-u` ni `git commit -a`; revisar `git diff --cached`.
- **Otro repo:** leer entero su `AGENTS.md` antes de tocar un archivo.

## Salida

- El formato más fácil de entender y supervisar; manda el contrato de salida de la skill. Español técnico y claro, con nombres, rutas y cifras exactos. Listas por relevancia; pasos en orden de ejecución. Diagramas en árbol ASCII vertical.
