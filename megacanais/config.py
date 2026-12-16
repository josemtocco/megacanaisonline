"""Configuração: valores padrão + sobreposição por config.json."""
import copy
import json
from pathlib import Path

PADRAO = {
    "base_url": "https://megacanaisonline.fit/",
    "base_urls_alternativas": ["https://megacanaisonline.pro/"],  # espelhos, tentados em ordem
    "arquivo_m3u": "megacanaisonline.m3u",
    "user_agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
    "timeout": 25,
    "tentativas": 3,
    "atraso": 0.3,                 # pausa (s) após cada requisição bem-sucedida
    "max_paginas": 300,            # trava de segurança por categoria
    "max_cliques": 300,            # trava de segurança no modo navegador
    "trabalhadores": 8,
    "profundidade_iframe": 3,
    "falhas_para_remover": 6,      # atualizações consecutivas inativo => remove
    "usar_navegador": "auto",      # "nunca" | "auto" | "sempre"
    "categorias": [],              # [{"nome": "...", "url": "..."}] força a lista
    "filtro_url_categoria": "",    # regex: só aceita links de menu que casem
    "ignorar_categorias": ["Início", "Inicio", "Home", "Contato", "DMCA"],
    "incluir_home_como_outros": True,
    "nome_categoria_outros": "Outros",
    "limpar_nomes": True,
    "testar_links": True,
    "timeout_teste": 12,
    "teste_profundo": False,       # ffmpeg decodifica alguns segundos de cada canal
    "timeout_ffmpeg": 40,
    "segundos_ffmpeg": 4,
    "taxa_minima_testes": 0.10,    # abaixo disso, testes são considerados não confiáveis
    "fracao_minima_coleta": 0.5,   # coleta < 50% do anterior => aborta (modo seguro)
    "emitir_cabecalhos_http": True,
    "seletores": {
        "menu": "nav a, .menu a, .sub-menu a, .navbar a, #menu a, header a",
        "item": "article, .post, .item, .card, .canal, .channel, .grid-item, li.item, .box",
        "item_link": ["h1 a", "h2 a", "h3 a", "h4 a", ".title a", ".entry-title a",
                      "a:has(img)", "a[href]"],
        "proxima": ("a.next, a.nextpostslink, .nav-next a, .next.page-numbers, "
                    "li.next a, .pagination .next a"),
        "remover_areas": "nav, footer, aside, .sidebar, .widget-area, .menu, #menu, .navbar",
    },
    "regex_proxima": (r"^[\W_]*(pr[óo]xim[ao]s?(\s+p[áa]gina)?|next(\s+page)?|mais postagens|"
                      r"mais posts|carregar mais|ver mais|mostrar mais|load more|older posts|"
                      r"posts mais antigos|mais canais)[\W_]*$|^[\s›»>]+$"),
    "ignorar_dominios_iframe": ["doubleclick", "googlesyndication", "googletagmanager",
                                "facebook.com", "twitter.com", "histats", "adsterra",
                                "popads", "youtube.com/embed", "recaptcha"],
}


def _mesclar(base, extra):
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _mesclar(base[k], v)
        else:
            base[k] = v
    return base


def carregar(caminho=None):
    cfg = copy.deepcopy(PADRAO)
    if caminho and Path(caminho).exists():
        with open(caminho, encoding="utf-8") as f:
            _mesclar(cfg, json.load(f))
    return cfg
