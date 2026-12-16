"""Coleta de categorias e canais (com paginação / "carregar mais")."""
import re
import time
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from .util import (decodificar, host_base, limpar_nome, limpar_texto, log,
                   nome_generico, normalizar, proxies, sem_fragmento)

RE_PAG = re.compile(r"/page/(\d+)|[?&](?:page|paged|pagina|pg|pag)=(\d+)", re.I)
RE_IGNORAR_URL = re.compile(
    r"(/wp-(admin|login|content|json)|/feed|/contato|/contact|/dmca|/sobre|/about|"
    r"/politica|/privacidade|/termos|/login|/cadastr|/register|/tag/|/author/|/autor/|"
    r"\.(jpe?g|png|gif|webp|svg|css|js|pdf|zip|xml|apk)(\?|$)|^mailto:|^tel:|^javascript:|"
    r"^https?://(t\.me|wa\.me|(www\.)?(facebook|instagram|twitter|x|youtube|tiktok)\.com))",
    re.I)


class Sessao:
    def __init__(self, cfg, fabrica_navegador=None):
        self.cfg = cfg
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": cfg["user_agent"],
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,"
                      "image/webp,*/*;q=0.8",
            "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.6,en;q=0.5",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none", "Sec-Fetch-User": "?1",
        })
        if proxies():
            self.s.proxies.update(proxies())
        self.base = cfg["base_url"]
        self._fabrica = fabrica_navegador
        self._nav = None
        self._nav_tentado = False
        self.usou_navegador = False

    def obter_navegador(self):
        if self._nav is None and not self._nav_tentado and self._fabrica \
                and self.cfg["usar_navegador"] != "nunca":
            self._nav_tentado = True
            self._nav = self._fabrica()
        return self._nav

    def fechar(self):
        if self._nav is not None:
            self._nav.fechar()
        self._nav, self._nav_tentado = None, False

    def _requests_get(self, url, referer):
        for t in range(self.cfg["tentativas"]):
            try:
                h = {"Referer": referer} if referer else {}
                r = self.s.get(url, timeout=self.cfg["timeout"], headers=h)
                if r.status_code == 200:
                    time.sleep(self.cfg["atraso"])
                    return r, False
                if r.status_code in (404, 410):
                    return None, True      # definitivo
                log.warning("HTTP %s em %s", r.status_code, url)
            except requests.RequestException as e:
                log.warning("Erro em %s: %s", url, e)
            time.sleep(1.5 * (t + 1))
        return None, False

    def get(self, url, referer=None):
        r, _ = self._requests_get(url, referer)
        return r

    def html(self, url, referer=None):
        r, definitivo = self._requests_get(url, referer)
        if r is not None:
            return decodificar(r), r.url
        if definitivo:
            return None, None
        nav = self.obter_navegador()       # bloqueado para o 'requests': tenta Chromium real
        if nav is not None:
            log.info("Tentando via navegador: %s", url)
            html, final = nav.html(url, referer)
            if html:
                self.usou_navegador = True
                return html, final
        return None, None


def numero_pagina(url):
    m = RE_PAG.search(url)
    return int(m.group(1) or m.group(2)) if m else 1


def base_sem_pagina(url):
    u = re.sub(r"/page/\d+/?", "/", url, flags=re.I)
    u = re.sub(r"([?&])(page|paged|pagina|pg|pag)=\d+&?", r"\1", u, flags=re.I)
    return u.rstrip("?&/")


def _soup(html):
    return BeautifulSoup(html, "html.parser")


# ----------------------------------------------------------------- categorias
def descobrir_categorias(sess, cfg):
    """Retorna lista [(nome, url)] na ordem do menu do site."""
    manual = cfg.get("categorias") or []
    if manual:
        html, final = sess.html(cfg["base_url"])
        if final:
            sess.base = final
        return [(c["nome"], c["url"]) for c in manual]
    html = final = None
    for base in [cfg["base_url"]] + list(cfg.get("base_urls_alternativas") or []):
        html, final = sess.html(base)
        if html:
            break
        log.warning("Não abriu %s; tentando próximo endereço, se houver", base)
    if not html:
        raise RuntimeError(f"Não foi possível abrir a página inicial: {cfg['base_url']}")
    sess.base = final
    soup = _soup(html)
    host = host_base(final)
    ign = {normalizar(x) for x in cfg["ignorar_categorias"]}
    filtro = re.compile(cfg["filtro_url_categoria"]) if cfg["filtro_url_categoria"] else None
    vistos, cats = set(), []
    for a in soup.select(cfg["seletores"]["menu"]):
        href = (a.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        url = sem_fragmento(urljoin(final, href))
        nome = limpar_texto(a.get_text(" ")) or limpar_texto(a.get("title"))
        if not (2 <= len(nome) <= 45) or normalizar(nome) in ign:
            continue
        if host_base(url) != host or RE_IGNORAR_URL.search(url):
            continue
        if url.rstrip("/") == final.rstrip("/") or url in vistos:
            continue
        if filtro and not filtro.search(url):
            continue
        vistos.add(url)
        cats.append((nome, url))
    return cats


# ---------------------------------------------------------------------- itens
def _logo(ctx, pagina):
    img = ctx.find("img") if ctx.name != "img" else ctx
    if not img:
        return ""
    for attr in ("data-src", "data-lazy-src", "data-original", "src"):
        v = (img.get(attr) or "").strip()
        if v and not v.startswith("data:"):
            return urljoin(pagina, v)
    ss = (img.get("srcset") or img.get("data-srcset") or "").strip()
    if ss:
        return urljoin(pagina, ss.split(",")[0].split()[0])
    return ""


def _escolher_link(c, sel):
    if c.name == "a":
        return c
    for s in sel["item_link"]:
        try:
            a = c.select_one(s)
        except Exception:
            a = None
        if a is not None and a.name == "a" and a.get("href"):
            return a
    return None


def _nome(a, ctx, limpar):
    cands = [a.get("title")]
    for h in ctx.select("h1, h2, h3, h4, .title, .entry-title"):
        cands.append(h.get_text(" "))
    img = ctx.find("img")
    if img:
        cands.append(img.get("alt"))
    cands.append(a.get_text(" "))
    for c in cands:
        n = limpar_texto(c)
        if n and not nome_generico(n):
            return limpar_nome(n) if limpar else n
    return ""


def _e_paginacao(url, a):
    txt = limpar_texto(a.get_text(" "))
    cls = " ".join(a.get("class") or [])
    if "page-numbers" in cls:
        return True
    return bool(RE_PAG.search(url) and re.fullmatch(
        r"\d+|pr[óo]xim\w*|next|anterior|previous|[«»‹›<>]+", txt, re.I))


def extrair_itens(html, pagina, host, cfg, urls_categorias):
    soup = _soup(html)
    sel = cfg["seletores"]
    if sel.get("remover_areas"):
        for el in soup.select(sel["remover_areas"]):
            el.decompose()
    itens, vistos = [], set()

    def adicionar(a, ctx):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:")):
            return
        url = sem_fragmento(urljoin(pagina, href))
        if (host_base(url) != host or url in vistos or RE_IGNORAR_URL.search(url)
                or url.rstrip("/") == pagina.rstrip("/") or url in urls_categorias
                or _e_paginacao(url, a)):
            return
        nome = _nome(a, ctx, cfg["limpar_nomes"])
        if not nome:
            return
        vistos.add(url)
        itens.append({"nome": nome, "url": url, "logo": _logo(ctx, pagina)})

    cont = soup.select(sel["item"])
    internos = [c for c in cont if not c.select(sel["item"])]
    for c in internos:
        a = _escolher_link(c, sel)
        if a is not None:
            adicionar(a, c)
    if not itens:
        raiz = soup.select_one("main, #content, .content, #main") or soup
        for a in raiz.select("a[href]"):
            if a.find("img"):
                adicionar(a, a)
    return itens


# ------------------------------------------------------------------ paginação
def proxima_pagina(html, url, cfg):
    soup = _soup(html)
    host = host_base(url)

    def ok(href):
        if not href or href.startswith(("#", "javascript:")):
            return None
        u = sem_fragmento(urljoin(url, href))
        return u if host_base(u) == host and u != url else None

    for t in soup.select("link[rel~=next], a[rel~=next]"):
        u = ok(t.get("href"))
        if u:
            return u
    try:
        for a in soup.select(cfg["seletores"]["proxima"]):
            u = ok(a.get("href"))
            if u:
                return u
    except Exception:
        pass
    rx = re.compile(cfg["regex_proxima"], re.I)
    for a in soup.select("a[href]"):
        txt = limpar_texto(a.get_text(" ")) or limpar_texto(a.get("aria-label")) \
            or limpar_texto(a.get("title"))
        if txt and rx.search(txt):
            u = ok(a.get("href"))
            if u:
                return u
    atual, base = numero_pagina(url), base_sem_pagina(url)
    for a in soup.select("a[href]"):
        u = ok(a.get("href"))
        if u and numero_pagina(u) == atual + 1 and base_sem_pagina(u) == base:
            return u
    return None


def tem_botao_ajax(html, cfg):
    """Botão 'carregar mais' sem href real (exige navegador)."""
    soup = _soup(html)
    rx = re.compile(cfg["regex_proxima"], re.I)
    for el in soup.select("button, a, div[role=button], [data-load-more], .load-more, "
                          ".loadmore, .btn-load-more, [data-page]"):
        txt = limpar_texto(el.get_text(" "))
        cls = " ".join(el.get("class") or []).lower()
        href = (el.get("href") or "").strip()
        sem_href = el.name != "a" or href in ("", "#") or href.startswith("javascript:")
        if sem_href and (rx.search(txt) or "load-more" in cls or "loadmore" in cls):
            return True
    return False


# ------------------------------------------------------------------ categoria
def coletar_categoria(sess, cfg, nome, url, host, urls_categorias, navegador=None):
    """Retorna lista de itens, ou None se a categoria não pôde ser aberta."""
    modo = cfg["usar_navegador"]
    if modo == "sempre" and sess.obter_navegador() is not None:
        return sess.obter_navegador().coletar(
            url, lambda h, u: extrair_itens(h, u, host, cfg, urls_categorias))
    itens, vistos, visitadas = [], set(), set()
    atual, paginas, ajax = url, 0, False
    while atual and atual not in visitadas and paginas < cfg["max_paginas"]:
        visitadas.add(atual)
        html, final = sess.html(atual, referer=url if paginas else None)
        if html is None:
            if paginas == 0:
                return None
            break
        paginas += 1
        novos = [i for i in extrair_itens(html, final, host, cfg, urls_categorias)
                 if i["url"] not in vistos]
        for i in novos:
            vistos.add(i["url"])
            itens.append(i)
        log.info("  [%s] página %d: %d novos (total %d)", nome, paginas, len(novos), len(itens))
        if paginas > 1 and not novos:
            break
        prox = proxima_pagina(html, final, cfg)
        if prox is None and tem_botao_ajax(html, cfg):
            ajax = True
        atual = prox
    if ajax and modo != "nunca" and sess.obter_navegador() is not None:
        log.info("  [%s] botão AJAX detectado: usando navegador", nome)
        extra = sess.obter_navegador().coletar(url, lambda h, u: extrair_itens(h, u, host, cfg, urls_categorias))
        for i in extra:
            if i["url"] not in vistos:
                vistos.add(i["url"])
                itens.append(i)
    elif ajax:
        log.warning("  [%s] botão AJAX detectado, mas o navegador está desativado", nome)
    return itens


def coletar_tudo(sess, cfg):
    """Retorna (ordem_categorias, itens, categorias_com_falha)."""
    cats = descobrir_categorias(sess, cfg)
    log.info("Categorias encontradas: %s", [c[0] for c in cats])
    host = host_base(sess.base)
    urls_cats = {u for _, u in cats} | {sess.base}
    if cfg["incluir_home_como_outros"]:
        cats = cats + [(cfg["nome_categoria_outros"], sess.base)]
    ordem, itens, falhas, vistos_global = [], [], set(), set()
    try:
        for nome, url in cats:
            ordem.append(nome)
            is_outros = cfg["incluir_home_como_outros"] and url == sess.base \
                and nome == cfg["nome_categoria_outros"]
            log.info("Coletando categoria: %s (%s)", nome, url)
            res = coletar_categoria(sess, cfg, nome, url, host,
                                    urls_cats)
            if res is None:
                falhas.add(nome)
                log.error("Falha ao abrir a categoria %s", nome)
                continue
            n = 0
            for i in res:
                if is_outros and i["url"] in vistos_global:
                    continue
                itens.append({**i, "categoria": nome, "ordem": n})
                n += 1
            if not is_outros:
                vistos_global.update(i["url"] for i in res)
    finally:
        pass
    return ordem, itens, falhas
