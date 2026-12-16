"""Gera a M3U otimizada para o SS IPTV."""
import re

from .util import origem


def _attr(v):
    return re.sub(r"\s+", " ", (v or "").replace('"', "'").replace("\n", " ")).strip()


def gerar(canais, cfg):
    """Formato: #EXTM3U na 1ª linha, EXTINF com group-title/tvg-logo, UTF-8, LF."""
    linhas = ["#EXTM3U"]
    for c in canais:
        nome = _attr(c["nome"]).replace(",", " ")
        grupo = _attr(c["categoria"])
        linhas.append(f'#EXTINF:-1 tvg-id="" tvg-name="{nome}" tvg-logo="{_attr(c.get("logo"))}" '
                      f'group-title="{grupo}",{nome}')
        if cfg["emitir_cabecalhos_http"]:
            ref = c.get("referer") or ""
            if ref:
                linhas.append(f"#EXTVLCOPT:http-referrer={ref}")
                linhas.append(f"#EXTVLCOPT:http-user-agent={cfg['user_agent']}")
        linhas.append(c["stream"])
    return "\n".join(linhas) + "\n"
