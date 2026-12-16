"""Resolve a URL de stream (m3u8/mpd) de uma página de canal."""
import base64
import html as _html
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .util import host_base, log

_FIM = r"""[^\s"'<>()\\]*?"""
RE_ABS = re.compile(r"""(?:https?:)?//[^\s"'<>()\\]+?\.(?:m3u8|mpd)(?:\?[^\s"'<>()\\]*)?""", re.I)
RE_REL = re.compile(r"""["']([^\s"'<>()\\]+?\.(?:m3u8|mpd)(?:\?[^\s"'<>()\\]*)?)["']""", re.I)
RE_ATOB = re.compile(r"""atob\(\s*["']([A-Za-z0-9+/=_-]{16,})["']\s*\)""")
RE_B64URL = re.compile(r"""["'](aHR0c[A-Za-z0-9+/=_-]{12,})["']""")


def _normalizar_texto(t):
    t = t.replace("\\/", "/").replace("\\u0026", "&").replace("\\u003d", "=")
    t = t.replace("\\x2F", "/").replace("\\x3A", ":")
    return _html.unescape(t)


def _b64(s):
    s = s.replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    try:
        return base64.b64decode(s).decode("utf-8", "ignore")
    except Exception:
        return ""


def extrair_streams(texto, base, _nivel=0):
    """Lista de URLs de stream encontradas no texto (ordem de aparição, sem duplicatas)."""
    texto = _normalizar_texto(texto)
    achados = []
    for m in RE_ABS.finditer(texto):
        u = m.group(0)
        achados.append("https:" + u if u.startswith("//") else u)
    for m in RE_REL.finditer(texto):
        achados.append(urljoin(base, m.group(1)))
    if _nivel < 2:
        for rx in (RE_ATOB, RE_B64URL):
            for m in rx.finditer(texto):
                dec = _b64(m.group(1))
                if dec:
                    achados += extrair_streams(dec, base, _nivel + 1)
    vistos, out = set(), []
    for u in achados:
        if u not in vistos:
            vistos.add(u)
            out.append(u)
    return out


def _iframes(html, base, cfg):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for el in soup.select("iframe, embed"):
        src = (el.get("src") or el.get("data-src") or el.get("data-lazy-src") or "").strip()
        if not src or src.startswith(("about:", "javascript:", "data:")):
            continue
        u = urljoin(base, src)
        if any(d in u for d in cfg["ignorar_dominios_iframe"]):
            continue
        out.append(u)
    return out


def resolver(sess, url_canal, cfg):
    """Retorna {"stream", "referer", "alternativas": [(stream, referer), ...]} ou {}."""
    candidatos, visitadas = [], set()

    def visitar(u, ref, prof):
        if u in visitadas or prof > cfg["profundidade_iframe"]:
            return
        visitadas.add(u)
        html, final = sess.html(u, referer=ref)
        if not html:
            return
        for s in extrair_streams(html, final):
            candidatos.append((s, final))
        if prof < cfg["profundidade_iframe"]:
            for f in _iframes(html, final, cfg):
                visitar(f, final, prof + 1)

    visitar(url_canal, None, 0)
    vistos, unicos = set(), []
    for s, ref in candidatos:
        if s not in vistos:
            vistos.add(s)
            unicos.append((s, ref))
    unicos.sort(key=lambda x: 0 if ".m3u8" in x[0].lower() else 1)  # estável
    if not unicos:
        return {}
    return {"stream": unicos[0][0], "referer": unicos[0][1],
            "alternativas": [list(x) for x in unicos[1:4]]}
