"""Citas de una PR: toda cita de una fuente lleva dentro del texto un enlace que abre el punto exacto citado.

El fin es que quien lee vaya en un clic de lo afirmado a su fuente. No juzga si la fuente respalda lo afirmado.

Mira los `.md` de la PR y falla solo por las citas que tocan una línea añadida: un repo con historia no se rompe.

Qué cuenta como cita. Una de dos: una línea de código nombrada en el texto (`ruta/archivo.py:12`, `archivo.py#L12`), sola
entre acentos graves o sin ellos; o texto literal de 5 palabras o más, atribuido a una fuente que se puede abrir, que cumple a la vez:
1. Es literal: va entre «», “” o "", o en un bloque `>`.
2. El propio texto lo atribuye a una fuente, de una de estas formas:
   - un verbo o un «según» justo antes: `La guía de X dice: «…»`, `Según docs/a.md, «…»`;
   - dos puntos antes y la fuente entre paréntesis justo detrás: `El límite es claro: «…» (docs.x.com/limites)`;
   - la marca `Fuente:` justo detrás: `«…» (Fuente: X)`, o sin paréntesis si el párrafo empieza por la cita;
   - en un bloque `>`, una última línea `— X` o `Fuente: X`, o un párrafo anterior que lo presenta: `La guía de X dice:`.
   La fuente es un enlace, una URL, un dominio con ruta, un archivo de documento (`.md`, `.pdf`, `.html`…) o una clase de
   documento (guía, documentación, manual, libro, artículo, informe…), y va en la misma oración que el verbo.
Qué no: un enlace sin cita, un término o un título entre comillas, lo que dice una persona, la salida de un programa, una
negación (`la guía no dice «…»`), una hipótesis (`si la guía dice «…»`), el código, los comentarios, los dibujos con cajas, el frontmatter,
`CHANGELOG.md` y los archivos copiados de terceros (los de una skill con `origen:` en su frontmatter).
Ante la duda no se marca: `«…» (X)` sin nada que lo presente se deja pasar.

Qué enlace abre el punto exacto:
- web: `#:~:text=…`;
- GitHub: un archivo con commit de 40 y líneas (`/blob/<commit>/ruta#L3-L5`), o el ancla de un comentario o de un diff. Un
  `.md` se ve compuesto y ahí `#L3` no lleva a ningún sitio: `ruta.md?plain=1#L3` o `ruta.md#encabezado`;
- PDF: `#page=N`;
- archivo local: ruta con `#L3`, `:3` o `#encabezado`; `:3-5` no, que Orca lo toma por el nombre del archivo. Relativa si está
  en el mismo repo (la absoluta solo abre en una máquina): se comprueba que el archivo, la línea o el encabezado existen, y
  un `.md` se trata como en GitHub.

Falla con `::error file=<archivo>,line=<n>::<motivo>` y sale con 1.
Uso en CI: GH_TOKEN=… GITHUB_REPOSITORY=dueño/repo python3 -I scripts/citas.py <número de PR>
Uso local: git diff origin/main...HEAD | python3 -I scripts/citas.py --diff [archivo ...]   (raíz = cwd)
           python3 -I scripts/citas.py --todo [raíz]   (todos los .md, no solo lo añadido)
Solo biblioteca estándar.
"""
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

AQUI = Path(__file__).resolve().parent
PALABRAS = 5
SIN_ENLACE = "sin enlace"
SIN_ANCLA = "con un enlace que no abre el punto exacto"

# --- Markdown ---
RE_VALLA = re.compile(r"^\s*(?:>\s*)*(`{3,}|~{3,})")
RE_COMENTARIO = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
RE_PREFIJO = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+)")
RE_BLOQUE = re.compile(r"^\s{0,3}>\s?")
RE_CODIGO = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
RE_ENLACE = re.compile(r"\]\(\s*(?:<([^<>\n]*)>|((?:[^()\s]|\([^()\s]*\))+))(?:\s+[\"'(][^\n]*?[\"')])?\s*\)")
RE_REFERENCIA = re.compile(r"\]\[([^\]\n]+)\]")
RE_DEFINICION = re.compile(r"^\s{0,3}\[([^\]^][^\]]*)\]:\s*<?([^\s>]+)>?", re.M)
RE_WIKI = re.compile(r"\[\[([^\]|\n]+)(?:\|[^\]\n]*)?\]\]")
RE_URL = re.compile(r"(?:https?|file)://(?:[^\s<>()\[\]«»“”\"`|]|\([^\s()]*\))+")
RE_CAJA = re.compile(r"^\s*[\u2500-\u257f]")  # un dibujo con cajas de texto
RE_ORIGEN = re.compile(r"^\s*origen:", re.M)

# --- Qué es una cita ---
RE_COMILLAS = re.compile(r"«[^«»]+»|“[^“”]+”|(?<![\w=])\"[^\"]+\"(?!\w)")
RE_FIN_DE_FRASE = re.compile(r"[.;!?…][)\]*_]*\s+(?=[^\sa-záéíóúñ(])")
_VERBOS = (
    r"dice|dicen|decía|dijo|afirma|afirman|señala|señalan|indica|indican|define|definen|recomienda|recomiendan|advierte|"
    r"explica|explican|establece|sostiene|concluye|aclara|especifica|"
    r"says?|states?|recommends?|defines?|warns?|explains?|specifies|concludes?"
)
RE_VERBO = re.compile(
    rf"\b(?:{_VERBOS})\b(?P<resto>(?:(?!\b(?:{_VERBOS})\b)[^;])*)$", re.I | re.S)
RE_SEGUN = re.compile(r"\b(?:según|according to)\b[^;,:]*[,:]\s*[*_]*$", re.I | re.S)
RE_NEGADO = re.compile(r"\b(?:no|nunca|jamás|tampoco|ni|sin que|never|not|nor)\b|n['’]t\b", re.I)
RE_HIPOTESIS = re.compile(r"\b(?:si|cuando|aunque|donde|if|when|whenever|unless|where)\b", re.I)
RE_TITULO = re.compile(  # lo que sigue es un título o un ejemplo, no una cita
    r"^\W*(?:ver|véase|lee|leer|fuentes?|referencias?|lecturas?|see|sources?|references?|read|mal|bien|ejemplos?|examples?|"
    r"good|bad)\b(?!\s+(?:de|of)\b)|"
    r"\b(?:título|titulad[oa]s?|sección|secciones|apartado|capítulo|title|titled|section|chapter)\W*$", re.I)
RE_INCISO = re.compile(r"\s*(?:en|de|del|sección|apartado|página|capítulo|§|in|on|section|page|chapter)(?:\s|$)", re.I)
RE_FUENTE = re.compile(r"[\s.,]*[*_]*(?P<p>[(\[])?[*_]*(?:fuente|source)[*_]*:[*_]*\s*(?P<f>[^\n]*)", re.I)
RE_PARENTESIS = re.compile(r"[\s.,]*(?P<f>\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\))")
RE_FIRMA = re.compile(r"^\s*[*_]*(?:—|–|--|(?:fuente|source)[*_]*:)\s*(?P<f>\S.*)$", re.I)

# --- Qué es una fuente ---
RE_DOCUMENTO = re.compile(r"(?<![\w/])[~\w./@+-]*\w\.(?:md|mdx|txt|pdf|html?|rst|docx)\b(?![/\w])", re.I)
RE_DOMINIO = re.compile(r"(?<![\w./@-])(?:[a-z0-9-]+\.)+[a-z]{2,}/[\w./%#-]+", re.I)
RE_CLASE = re.compile(
    r"\b(?:documentación|docs|documentation|guía|guide|manual|libro|book|artículo|article|paper|estudio|study|informe|"
    r"report|blog|especificación|specification|spec|estándar|standard|RFC(?:\s?\d+)?|PRD|README|"
    r"tesis|whitepaper)\b", re.I)

# --- Qué es una línea de código ---
_REF = (
    r"[~\w./@+-]*\w\.(?:py|jsx?|tsx?|mjs|cjs|sh|ya?ml|json|toml|md|html|s?css|sql|go|rs|rb|java|php|cfg|ini|txt)"
    r"(?::[1-9]\d*(?:-\d+)?|#L\d+(?:-L\d+)?)(?:,\s?\d+(?:-\d+)?)*")
RE_REF = re.compile(rf"(?<![\w/@:.~+-]){_REF}(?![\w:/]|\.\w)")
RE_REF_EN_CODIGO = re.compile(rf"(`+)\s?{_REF}\s?\1(?!`)")
RE_REF_DE_EJEMPLO = re.compile(r"(?:^|/)(?:archivo|fichero|file|ruta|path|ejemplo|example|foo|x)\.\w+[:#]", re.I)

# --- Qué enlace abre el punto exacto ---
RE_COMPUESTO = re.compile(r"\.(?:md|markdown|rst|adoc)$", re.I)  # GitHub lo enseña compuesto, sin líneas
RE_COMMIT = re.compile(r"^/[^/]+/[^/]+/(?:blob|blame)/[0-9a-f]{40}/.+", re.I)
RE_LINEAS = re.compile(r"^L\d+(?:C\d+)?(?:-L\d+(?:C\d+)?)?$")
RE_ANCLA_GITHUB = re.compile(r"^(?:issuecomment-|discussioncomment-|discussion_r|issue-|pullrequestreview-|diff-|commitcomment-|r)\w*\d")
RE_PAGINA = re.compile(r"(?:^|&)page=[1-9]\d*(?:&|$)")
RE_TEXTO = re.compile(r":~:(?:.*&)?text=[^&\s]")


def hermano(nombre):
    """Un script hermano por ruta: con `python3 -I` su carpeta no está en sys.path."""
    spec = importlib.util.spec_from_file_location(nombre, AQUI / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def ancla_en_github(ruta, consulta, ancla):
    """¿Lleva esa ancla a un punto del archivo en GitHub? Un `.md` compuesto tiene encabezados; con `plain=1`, líneas."""
    lineas = bool(RE_LINEAS.match(ancla))
    if RE_COMPUESTO.search(ruta) and "/blame/" not in ruta:
        return bool(ancla) and lineas == ("plain=1" in consulta.split("&"))
    return lineas


def encabezados(texto):
    """Las anclas que GitHub da a un `.md`: las de sus encabezados y las puestas a mano con `id` o `name`."""
    texto = re.sub(r"(?ms)^\s*(`{3,}|~{3,}).*?^\s*\1", "", texto)
    anclas, veces = set(re.findall(r"<\w+[^>]*\s(?:id|name)=[\"']([^\"']+)", texto)), {}
    for titulo in re.findall(r"^ {0,3}#{1,6}\s+(.+?)\s*#*\s*$", texto, re.M) + re.findall(r"^(\S.*)\n(?:=+|-+)\s*$", texto, re.M):
        titulo = re.sub(r"\]\([^)]*\)", "", titulo)
        base = re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", titulo.strip().lower()))
        n = veces.get(base, 0)
        veces[base] = n + 1
        anclas.add(f"{base}-{n}" if n else base)
    return {a.lower() for a in anclas}


def abre_en_el_repo(destino, carpeta, raiz):
    """¿Existe lo que abre un enlace relativo? El archivo, y en él la línea o el encabezado."""
    ruta, _, ancla = destino.partition("#")
    ruta, _, consulta = ruta.partition("?")
    if m := re.search(r"^(.*?[^:]):(\d+)(?::\d+)?$", ruta):
        ruta, ancla = m.group(1), f"L{m.group(2)}"
    ruta, ancla = unquote(ruta), unquote(ancla)
    archivo = raiz / ruta.lstrip("/") if ruta.startswith("/") else carpeta / ruta
    try:
        texto = archivo.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return True  # un PDF: la página ya está en la forma
    except OSError:
        return False
    if not RE_LINEAS.match(ancla):
        return not RE_COMPUESTO.search(ruta) or ancla.lower() in encabezados(texto)
    if RE_COMPUESTO.search(ruta) and "plain=1" not in consulta.split("&"):
        return False
    return 1 <= max(int(n) for n in re.findall(r"L(\d+)", ancla)) <= len(texto.splitlines())


def exacto(destino, carpeta=None, raiz=None):
    """¿El enlace abre el punto exacto? Mira su forma; si es relativo y se sabe desde dónde (`carpeta`), también que exista."""
    if destino.startswith("[["):
        return "#" in destino
    if re.match(r"(?i)https?://", destino):
        partes = urlsplit(destino)
        ancla, host = partes.fragment, (partes.hostname or "").lower()
        if partes.path.lower().endswith(".pdf") or "/pdf/" in partes.path.lower():
            if not host.endswith("github.com"):
                return bool(RE_PAGINA.search(ancla))
        if RE_TEXTO.search(ancla):
            return True
        if host in ("github.com", "www.github.com"):
            if re.match(r"^/[^/]+/[^/]+/(?:blob|blame|tree|raw)/", partes.path):
                return bool(RE_COMMIT.match(partes.path) and ancla_en_github(partes.path, partes.query, ancla))
            return bool(RE_ANCLA_GITHUB.match(ancla))
        return False
    ruta = re.sub(r"(?i)^file://", "", destino)
    if re.match(r"(?i)[a-z][a-z0-9+.-]+:(?!\d)", ruta) or ruta.startswith("~"):
        return False
    ruta, _, ancla = ruta.partition("#")
    if ruta.lower().endswith(".pdf"):
        return bool(RE_PAGINA.search(ancla))
    if not ancla and not re.search(r"[^:]:\d+(?::\d+)?$", ruta):
        return False
    return carpeta is None or not ruta or destino.startswith(("/", "file:")) or abre_en_el_repo(destino, carpeta, raiz)


def tapar(texto, patron, grupo=0):
    """El mismo texto con lo que casa cambiado por `\\x00`: las posiciones no se mueven."""
    def tapa(m):
        ini, fin = m.start(grupo) - m.start(), m.end(grupo) - m.start()
        t = m.group()
        return t[:ini] + "".join("\n" if c == "\n" else "\x00" for c in t[ini:fin]) + t[fin:]
    return patron.sub(tapa, texto)


def enlaces(texto, definiciones):
    """Los destinos de los enlaces de un trozo: en línea, por referencia, wikilinks y URL a la vista."""
    visible = tapar(texto, RE_CODIGO)
    salida = [m.group(1) or m.group(2) for m in RE_ENLACE.finditer(visible)]
    salida += [definiciones[k] for m in RE_REFERENCIA.finditer(visible) if (k := m.group(1).lower()) in definiciones]
    salida += ["[[" + m.group(1) for m in RE_WIKI.finditer(visible)]
    return salida + [u.rstrip(".,;:!?*_'") for u in RE_URL.findall(tapar(visible, RE_ENLACE))]


def nombra_fuente(texto, definiciones, clase):
    if enlaces(texto, definiciones) or RE_DOCUMENTO.search(texto) or RE_DOMINIO.search(texto):
        return True
    return clase and bool(RE_CLASE.search(texto))


def parrafos(texto):
    """Los trozos de prosa `(es_bloque_de_cita, [(n, línea)])`: párrafo, elemento de lista, celda o bloque `>`."""
    texto = RE_COMENTARIO.sub(lambda m: re.sub(r"[^\n]", " ", m.group()), texto)
    lineas = texto.split("\n")
    inicio = 0
    if lineas and lineas[0].strip() == "---":
        inicio = next((i + 1 for i, x in enumerate(lineas[1:], 1) if x.strip() in ("---", "...")), 0)
    salida, actual, bloque, valla = [], [], False, None

    def cerrar():
        nonlocal actual
        if actual:
            salida.append((bloque, actual))
        actual = []

    for n, linea in enumerate(lineas[inicio:], inicio + 1):
        if m := RE_VALLA.match(linea):
            if valla is None:
                cerrar()
                valla = m.group(1)
                continue
            if m.group(1).startswith(valla):
                valla = None
            continue
        if valla is not None:
            continue
        if not linea.strip() or RE_DEFINICION.match(linea) or RE_CAJA.match(linea):
            cerrar()
            continue
        es_bloque = bool(RE_BLOQUE.match(linea))
        if es_bloque:
            linea = RE_BLOQUE.sub("", linea)
        if es_bloque != bloque:
            cerrar()
            bloque = es_bloque
        if not es_bloque and linea.lstrip().startswith("|"):
            cerrar()
            for celda in re.split(r"(?<!\\)\|", linea.strip().strip("|")):
                salida.append((False, [(n, celda)]))
            continue
        if not es_bloque and RE_PREFIJO.match(linea):
            cerrar()
            linea = RE_PREFIJO.sub("", linea)
            es_titulo = lineas[n - 1].lstrip().startswith("#")
            actual.append((n, linea))
            if es_titulo:
                cerrar()
            continue
        if not es_bloque and not actual and re.match(r" {4}|\t", linea) and not (salida and salida[-1][1][-1][0] >= n - 2):
            continue  # código sangrado, no la continuación de una lista
        actual.append((n, linea))
    cerrar()
    return salida


def larga(texto):
    return len(re.findall(r"\w+", texto)) >= PALABRAS


def presenta(antes):
    """¿El tramo `antes` presenta lo que sigue como lo que dice alguien? Verbo o «según» justo antes.

    Devuelve dónde empieza la oración que nombra a quien lo dice, o None. Ahí tiene que estar la fuente: en
    `Como cuenta la guía, Mario dice: «…»`, quien habla es Mario."""
    segun, verbo = RE_SEGUN.search(antes), RE_VERBO.search(antes)
    m = segun or verbo
    if not m or RE_TITULO.search(antes):
        return None
    resto = m.group().replace("\x00", "")
    if resto.count("(") != resto.count(")"):
        return None
    if segun:
        return m.start()
    # Entre el verbo y la cita solo cabe un inciso corto, o cualquier cosa si acaba en dos puntos.
    if not resto.rstrip(" *_\n").endswith(":") and len(re.findall(r"\w+", resto)) > 4:
        return None
    if RE_NEGADO.search(antes[max(0, m.start() - 25):m.start()]) or RE_HIPOTESIS.search(antes[:m.start()]):
        return None
    desde = m.start()
    while (corte := max(antes.rfind(c, 0, desde) for c in ",;:")) >= 0:
        tramo = antes[corte + 1:m.start()]
        if antes[corte] != "," or (tramo.strip() and not RE_INCISO.match(tramo)):
            return corte + 1
        desde = corte  # un inciso: `La guía, en su sección 3, dice`
    return 0


def solo_prosa(texto):
    """El texto con el código, los destinos de los enlaces y las URL tapados: ahí no se buscan comillas ni verbos."""
    for patron in (RE_CODIGO, RE_ENLACE, RE_WIKI, RE_URL):
        texto = tapar(texto, patron)
    return texto


def lineas_de_codigo(texto):
    """Las líneas de código nombradas en un párrafo: `(inicio, fin, inicio de la zona, fin de la zona, referencia)`."""
    sueltas = [m for m in RE_REF_EN_CODIGO.finditer(tapar(tapar(texto, RE_ENLACE), RE_URL))]
    sueltas += [m for m in RE_REF.finditer(solo_prosa(texto))]
    cortes = [0] + [m.end() for m in RE_FIN_DE_FRASE.finditer(solo_prosa(texto))] + [len(texto)]
    for m in sorted(sueltas, key=lambda m: m.start()):
        if not RE_REF_DE_EJEMPLO.search(m.group().strip("` ")):
            yield *m.span(), max(c for c in cortes if c <= m.start()), min(c for c in cortes if c >= m.end()), m.group()


def juzgar(zona, definiciones, carpeta=None, raiz=None):
    destinos = enlaces(zona, definiciones)
    if any(exacto(d, carpeta, raiz) for d in destinos):
        return None
    return SIN_ANCLA if destinos else SIN_ENLACE


def citas_en_prosa(texto, definiciones):
    """Las citas entre comillas de un párrafo: `(inicio, fin, inicio de la zona, fin de la zona, cita)`."""
    tapado = solo_prosa(texto)
    comillas = list(RE_COMILLAS.finditer(tapado))
    sin_citas = tapar(tapado, RE_COMILLAS)
    cortes = [0] + [m.end() for m in RE_FIN_DE_FRASE.finditer(sin_citas)] + [len(texto)]
    for i, m in enumerate(comillas):
        ini, fin = m.span()
        if not larga(m.group()):
            continue
        frase = max(c for c in cortes if c <= ini)
        fin_frase = min(c for c in cortes if c >= fin)
        previa = max(frase, comillas[i - 1].end() if i else 0)
        tapado_antes = tapado[previa:ini]
        marca = RE_FUENTE.match(texto, fin)
        # Sin paréntesis, `Fuente:` puede ser de toda la frase: solo es de la cita si el párrafo empieza por ella.
        if marca and (marca.group("p") or not re.search(r"\w", texto[:ini])):
            fin_frase = max(fin_frase, marca.end())
            es_cita = nombra_fuente(marca.group("f"), definiciones, clase=True)
        elif (sujeto := presenta(tapado_antes)) is not None:
            detras = RE_PARENTESIS.match(texto, fin)
            tras = detras.group("f") if detras else ""
            fin_frase = max(fin_frase, detras.end() if detras else 0)
            es_cita = nombra_fuente(texto[previa + sujeto:ini], definiciones, True) or nombra_fuente(tras, definiciones, True)
        else:
            detras = RE_PARENTESIS.match(texto, fin)
            es_cita = bool(
                detras and re.search(r":\s*[*_]*$", tapado_antes) and re.search(r"\w", tapado_antes)
                and not RE_TITULO.search(tapado_antes)
                and nombra_fuente(detras.group("f"), definiciones, clase=False))
            fin_frase = max(fin_frase, detras.end() if detras else 0)
        if es_cita:
            yield ini, fin, frase, fin_frase, m.group()


def citas_mal(texto, carpeta=None, raiz=None):
    """Las citas de un `.md` que no llevan un enlace al punto exacto: `(líneas de la zona, línea, motivo, cita)`.

    Con `carpeta` (la del `.md`) y `raiz` (la del repo), un enlace relativo tiene además que existir."""
    definiciones = {m.group(1).lower(): m.group(2) for m in RE_DEFINICION.finditer(texto)}
    malas, trozos = [], parrafos(texto)
    for i, (bloque, lineas) in enumerate(trozos):
        if bloque:
            cuerpo = [x for x in lineas if x[1].strip()]
            firma = RE_FIRMA.match(cuerpo[-1][1]) if len(cuerpo) > 1 else None
            citado = " ".join(x for _, x in (cuerpo[:-1] if firma else cuerpo))
            intro = trozos[i - 1] if i and not trozos[i - 1][0] else None
            zona, n_zona = None, [n for n, _ in lineas]
            if firma and nombra_fuente(firma.group("f"), definiciones, clase=True):
                zona = "\n".join(x for _, x in lineas)
            elif intro and intro[1][-1][1].rstrip(" *_").endswith(":"):
                previo = "\n".join(x for _, x in intro[1])
                tapado = solo_prosa(previo)
                corte = max([0] + [m.end() for m in RE_FIN_DE_FRASE.finditer(tapado)])
                sujeto = presenta(tapado[corte:])
                if sujeto is not None and nombra_fuente(previo[corte + sujeto:], definiciones, clase=True):
                    zona = previo[corte:] + "\n" + "\n".join(x for _, x in lineas)
                    n_zona = [n for n, _ in intro[1]] + n_zona
            if zona is not None:
                if larga(citado) and (motivo := juzgar(zona, definiciones, carpeta, raiz)):
                    malas.append((n_zona, cuerpo[0][0], motivo, citado))
                continue
        junto = "\n".join(x for _, x in lineas)

        def linea_de(pos, junto=junto, lineas=lineas):
            return lineas[min(junto.count("\n", 0, pos), len(lineas) - 1)][0]

        marcadas = []
        for ini, fin, desde, hasta, cita in [*citas_en_prosa(junto, definiciones), *lineas_de_codigo(junto)]:
            if any(a <= ini < b for a, b in marcadas):
                continue  # la frase ya tiene su error
            if motivo := juzgar(junto[desde:hasta], definiciones, carpeta, raiz):
                marcadas.append((desde, hasta))
                malas.append((list(range(linea_de(desde), linea_de(max(hasta - 1, fin - 1)) + 1)), linea_de(ini), motivo, cita))
    return malas


def de_terceros(archivo, raiz):
    """¿Es un archivo copiado de terceros? Lo dice `origen:` en su frontmatter o en el del `SKILL.md` de su carpeta."""
    ruta = Path(archivo)
    for candidato in [ruta, *(c / "SKILL.md" for c in ruta.parents)]:
        try:
            texto = (raiz / candidato).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        partes = re.split(r"^---\s*$", texto, maxsplit=2, flags=re.M)
        if len(partes) == 3 and not partes[0].strip() and RE_ORIGEN.search(partes[1]):
            return True
    return False


def revisar(archivos, raiz):
    """Los errores `(archivo, línea, motivo)`. `archivos` es `{archivo: {n: texto}}` con lo añadido, o `{archivo: None}`
    para mirarlo entero. El párrafo se lee del checkout: una cita puede ocupar líneas que la PR no toca."""
    errores = []
    for archivo, añadidas in sorted(archivos.items()):
        if not archivo.lower().endswith(".md") or archivo.rsplit("/", 1)[-1] == "CHANGELOG.md" or de_terceros(archivo, raiz):
            continue
        try:
            texto = (raiz / archivo).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            if not añadidas:
                continue
            texto = "\n".join(añadidas.get(n, "") for n in range(1, max(añadidas) + 1))
        lineas = texto.split("\n")
        # El checkout de una PR es la fusión con la base: sus números de línea pueden no ser los del head. Casa por texto.
        numeros = {} if añadidas is None else {t.rstrip("\r"): n for n, t in sorted(añadidas.items(), reverse=True) if t.strip()}
        for zona, n, motivo, cita in citas_mal(texto, (raiz / archivo).parent, raiz):
            if añadidas is not None:
                tocadas = [numeros[t] for k in [n, *zona] if (t := lineas[k - 1].rstrip("\r")) in numeros]
                if not tocadas:
                    continue
                n = tocadas[0]
            corta = " ".join(cita.split())
            errores.append((archivo, n, f"cita {motivo}: {corta[:80]}{'…' if len(corta) > 80 else ''}"))
    return errores


def main(argv):
    raiz = Path(".")
    if argv[1:2] == ["--todo"] and len(argv) <= 3:
        raiz = Path(argv[2]) if len(argv) == 3 else raiz
        r = subprocess.run(["git", "-C", str(raiz), "ls-files", "-z", "--", "*.md"], capture_output=True, text=True, check=True)
        archivos = dict.fromkeys(f for f in r.stdout.split("\0") if f)
    elif argv[1:2] == ["--diff"]:
        fuentes = argv[2:] or ["-"]
        texto = "\n".join(sys.stdin.read() if f == "-" else Path(f).read_text(encoding="utf-8") for f in fuentes)
        archivos = hermano("consistencia").archivos_de_diff(texto)
    elif len(argv) == 2 and argv[1].isdigit():
        archivos, _ = hermano("secretos").añadidas(hermano("secretos").archivos_de_la_pr(argv[1]))
    else:
        sys.exit(__doc__)
    errores = revisar(archivos, raiz)
    for archivo, n, motivo in errores:
        print(f"::error file={archivo},line={n}::Citas: {motivo}")
    if errores:
        print("El enlace va dentro del texto y abre el punto exacto: web `#:~:text=…`, GitHub `/blob/<commit>/ruta#L3-L5`, "
              "PDF `#page=N`, archivo local `ruta#L3`. En un `.md`, `ruta.md?plain=1#L3` o `ruta.md#encabezado`.")
    else:
        print(f"Citas: todas las citas revisadas abren el punto exacto ({sum(f.lower().endswith('.md') for f in archivos)} .md)")
    return 1 if errores else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
