"""Verifica se os canais de uma M3U realmente tocam (ffmpeg decodifica alguns segundos)."""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor

from . import config as cfgmod
from .testador import testar_ffmpeg


def ler_m3u(texto):
    canais, nome, ref = [], None, ""
    for l in texto.splitlines():
        l = l.strip()
        if l.startswith("#EXTINF"):
            nome, ref = l.split(",", 1)[-1], ""
        elif l.startswith("#EXTVLCOPT:http-referrer="):
            ref = l.split("=", 1)[1]
        elif l and not l.startswith("#") and nome is not None:
            canais.append((nome, l, ref))
            nome = None
    return canais


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("m3u")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--minimo", type=float, default=0.0, help="fração mínima que deve tocar")
    a = ap.parse_args(argv)
    cfg = cfgmod.carregar(a.config)
    canais = ler_m3u(open(a.m3u, encoding="utf-8").read())
    with ThreadPoolExecutor(cfg["trabalhadores"]) as ex:
        res = list(ex.map(lambda c: testar_ffmpeg(c[1], c[2], cfg), canais))
    ok = 0
    for (nome, _, _), (b, m) in zip(canais, res):
        ok += b
        print(f"{'TOCA ' if b else 'FALHA'}  {nome}  —  {m}")
    taxa = ok / len(canais) if canais else 0
    print(f"\n{ok}/{len(canais)} tocando ({taxa:.0%})")
    return 0 if taxa >= a.minimo and canais else 1


if __name__ == "__main__":
    sys.exit(main())
