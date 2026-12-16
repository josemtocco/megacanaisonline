"""Mostra o que o coletor enxerga no site real (use para calibrar config.json)."""
import logging
import sys

from . import config as cfgmod
from .coletor import Sessao, coletar_categoria, descobrir_categorias
from .streams import resolver
from .testador import testar_canal
from .util import host_base


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    cfg = cfgmod.carregar("config.json")
    cfg["usar_navegador"] = "nunca"
    s = Sessao(cfg)
    cats = descobrir_categorias(s, cfg)
    print(f"\n{len(cats)} categorias:")
    for n, u in cats:
        print(f"  - {n}: {u}")
    if not cats:
        return 1
    host = host_base(s.base)
    n, u = cats[0]
    itens = coletar_categoria(s, cfg, n, u, host, {x for _, x in cats}) or []
    print(f"\nCategoria '{n}': {len(itens)} canais. Primeiros:")
    for i in itens[:5]:
        print(f"  - {i['nome']} -> {i['url']}")
    if itens:
        r = resolver(s, itens[0]["url"], cfg)
        print("\nStream do 1º canal:", r or "NÃO ENCONTRADO")
        if r:
            print("Teste:", testar_canal(r, cfg)["motivo"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
