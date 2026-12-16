"""Teste de links: verificação HTTP/HLS (rápida) e decodificação real via ffmpeg."""
import re
import subprocess
from itertools import islice
from urllib.parse import urljoin

import requests

from .util import origem, proxies


def _headers(cfg, referer):
    h = {"User-Agent": cfg["user_agent"], "Accept": "*/*"}
    if referer:
        h["Referer"] = referer
        o = origem(referer)
        if o:
            h["Origin"] = o
    return h


def _ler(url, cfg, referer, limite=512 * 1024, range_=None):
    h = _headers(cfg, referer)
    if range_:
        h["Range"] = range_
    r = requests.get(url, headers=h, timeout=cfg["timeout_teste"], stream=True,
                     proxies=proxies())
    try:
        corpo = b"".join(islice(r.iter_content(65536), max(1, limite // 65536)))[:limite]
    finally:
        r.close()
    return r, corpo


def _playlist_midia(txt, url_base, cfg, referer):
    linhas = [l.strip() for l in txt.splitlines() if l.strip()]
    segs = [l for l in linhas if not l.startswith("#")]
    if not segs:
        return False, "playlist sem segmentos"
    vod = any(l.startswith("#EXT-X-ENDLIST") for l in linhas)
    seg = urljoin(url_base, segs[0] if vod else segs[-1])
    for l in linhas:  # chave AES, se houver
        m = re.match(r'#EXT-X-KEY:.*URI="([^"]+)"', l)
        if m and "METHOD=NONE" not in l:
            r, c = _ler(urljoin(url_base, m.group(1)), cfg, referer, 4096)
            if r.status_code != 200 or len(c) != 16:
                return False, f"chave AES inacessível (HTTP {r.status_code})"
            break
    r, c = _ler(seg, cfg, referer, 4096, range_="bytes=0-4095")
    if r.status_code not in (200, 206):
        return False, f"segmento HTTP {r.status_code}"
    if not c:
        return False, "segmento vazio"
    if c[:1] == b"<" or c[:15].lower().startswith((b"<!doctype", b"<html")):
        return False, "segmento é HTML"
    return True, "ok"


def testar_http(url, referer, cfg, _prof=0):
    """(ok, motivo). Valida playlist HLS/MPD e o download de um segmento real."""
    try:
        r, corpo = _ler(url, cfg, referer)
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        txt = corpo.decode("utf-8", "replace").lstrip("\ufeff")
        if url.lower().split("?")[0].endswith(".mpd") or "<MPD" in txt[:2000]:
            return ("<MPD" in txt), "MPD válido" if "<MPD" in txt else "MPD inválido"
        if not txt.lstrip().startswith("#EXTM3U"):
            return False, "resposta não é playlist HLS"
        linhas = [l.strip() for l in txt.splitlines() if l.strip()]
        for i, l in enumerate(linhas):
            if l.startswith("#EXT-X-STREAM-INF") and i + 1 < len(linhas) and _prof < 2:
                return testar_http(urljoin(r.url, linhas[i + 1]), referer, cfg, _prof + 1)
        return _playlist_midia(txt, r.url, cfg, referer)
    except requests.RequestException as e:
        return False, f"erro de rede: {type(e).__name__}"


def testar_ffmpeg(url, referer, cfg):
    """(ok, motivo). Decodifica alguns segundos do stream: prova que realmente toca."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-stats", "-user_agent", cfg["user_agent"]]
    if referer:
        cmd += ["-headers", f"Referer: {referer}\r\nOrigin: {origem(referer)}\r\n"]
    cmd += ["-t", str(cfg["segundos_ffmpeg"]), "-i", url, "-map", "0:v:0?", "-map", "0:a:0?",
            "-f", "null", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=cfg["timeout_ffmpeg"])
    except subprocess.TimeoutExpired:
        return False, "ffmpeg: timeout"
    except FileNotFoundError:
        return False, "ffmpeg não instalado"
    err = p.stderr.decode("utf-8", "replace")
    tempos = re.findall(r"time=(\d+):(\d+):(\d+\.\d+)", err)
    seg = 0.0
    if tempos:
        h, m, s = tempos[-1]
        seg = int(h) * 3600 + int(m) * 60 + float(s)
    if p.returncode == 0 and seg >= min(2.0, cfg["segundos_ffmpeg"] - 1):
        return True, f"tocou {seg:.1f}s"
    ultima = [l for l in err.splitlines() if l.strip() and "time=" not in l][-1:] or ["sem mídia"]
    return False, f"ffmpeg: {ultima[0][:120]}"


def testar_canal(res, cfg, profundo=False):
    """Testa stream principal e alternativas; devolve res atualizado com teste/motivo."""
    if not res.get("stream"):
        return {**res, "teste": None, "motivo": "stream não encontrado"}
    opcoes = [(res["stream"], res.get("referer", ""))] + [tuple(a) for a in res.get("alternativas", [])]
    motivo = ""
    for s, ref in opcoes:
        ok, motivo = testar_http(s, ref, cfg)
        if ok and profundo:
            ok, motivo = testar_ffmpeg(s, ref, cfg)
        if ok:
            alts = [list(o) for o in opcoes if o[0] != s]
            return {**res, "stream": s, "referer": ref, "alternativas": alts,
                    "teste": True, "motivo": motivo}
    return {**res, "teste": False, "motivo": motivo}
