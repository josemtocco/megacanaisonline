import logging
import re
import unicodedata
from urllib.parse import urldefrag, urlparse

log = logging.getLogger("megacanais")


def decodificar(resp):
    b = resp.content
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode(resp.apparent_encoding or "latin-1", errors="replace")


def sem_fragmento(url):
    return urldefrag(url)[0]


def host_base(url):
    h = urlparse(url).netloc.lower()
    return h[4:] if h.startswith("www.") else h


def origem(url):
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}" if p.scheme and p.netloc else ""


def limpar_texto(t):
    return re.sub(r"\s+", " ", (t or "")).strip()


def normalizar(t):
    t = unicodedata.normalize("NFKD", t or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()


_GENERICOS = re.compile(r"^(ler mais|assistir( agora)?|ver mais|saiba mais|clique aqui|"
                        r"acessar|abrir|play|assistir ao vivo)$", re.I)


def nome_generico(n):
    return not n or bool(_GENERICOS.match(n.strip()))


def limpar_nome(nome):
    n = limpar_texto(nome)
    n = re.sub(r"^assistir\s+", "", n, flags=re.I)
    prev = None
    while prev != n:
        prev = n
        n = re.sub(r"\s*[-–|]\s*mega\s*canais.*$", "", n, flags=re.I)
        n = re.sub(r"\s+(ao vivo|online|gr[áa]tis)\s*$", "", n, flags=re.I)
    return n.strip(" -–|") or nome.strip()


def proxies():
    """Proxy opcional (ex.: brasileiro) via variável de ambiente PROXY_URL."""
    import os
    u = os.environ.get("PROXY_URL", "").strip()
    return {"http": u, "https": u} if u else None
