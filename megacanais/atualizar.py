"""Orquestra: coleta -> resolve streams -> testa -> mescla estado -> grava M3U e relatório."""
import argparse
import logging
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import config as cfgmod
from . import estado as est
from .coletor import Sessao, coletar_tudo
from .m3u import gerar
from .navegador import fabrica
from .streams import resolver
from .testador import testar_canal
from .util import log


def _agora():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _relatorio(estado, novos, removidos, carencia, resumo, limite):
    L = ["# Relatório da última atualização", "",
         f"- Execução: {resumo['agora']} (nº {estado['execucoes']})",
         f"- Canais encontrados no site: {resumo['encontrados']}",
         f"- Streams resolvidos: {resumo['resolvidos']}",
         f"- Testes OK: {resumo['testes_ok']} / {resumo['testados']}"
         + (" (**testes ignorados: taxa de sucesso baixa demais, possível bloqueio de região/IP**)"
            if resumo["testes_ignorados"] else ""),
         f"- Na lista M3U: {resumo['listados']}",
         f"- Novos: {len(novos)} | Removidos agora: {len(removidos)} | Em carência: {len(carencia)}",
         ""]
    if resumo["categorias_falhas"]:
        L += [f"- ⚠️ Categorias que não abriram: {', '.join(sorted(resumo['categorias_falhas']))}", ""]
    L += ["## Canais por categoria", ""]
    por = {}
    for c in est.listados(estado, limite):
        por[c["categoria"]] = por.get(c["categoria"], 0) + 1
    for cat in estado["categorias"]:
        L.append(f"- {cat}: {por.get(cat, 0)}")
    if carencia:
        L += ["", f"## Em carência (inativos há menos de {limite} atualizações)", ""]
        for k in sorted(carencia)[:100]:
            c = estado["canais"][k]
            L.append(f"- {c['categoria']} / {c['nome']}: {c['falhas']}/{limite} — {c.get('motivo', '')}")
    if removidos:
        L += ["", "## Removidos nesta execução", ""] + [f"- {k}" for k in removidos]
    return "\n".join(L) + "\n"


def executar(cfg, raiz=".", forcar=False, profundo=None):
    raiz = Path(raiz)
    profundo = cfg["teste_profundo"] if profundo is None else profundo
    limite = cfg["falhas_para_remover"]
    caminho_estado = raiz / "dados" / "estado.json"
    estado = est.carregar(caminho_estado)
    ativos_antes = len(est.listados(estado, limite))
    agora = _agora()

    sess = Sessao(cfg, fabrica(cfg))
    try:
        ordem, itens, cats_falhas = coletar_tudo(sess, cfg)
    except Exception:
        sess.fechar()
        raise
    if not itens:
        raise RuntimeError("Nenhum canal coletado: abortando sem alterar a lista.")
    if (not forcar and ativos_antes >= 10
            and len(itens) < cfg["fracao_minima_coleta"] * ativos_antes):
        raise RuntimeError(f"Coleta suspeita ({len(itens)} canais contra {ativos_antes} ativos): "
                           "abortando sem alterar a lista. Use --forcar para ignorar.")
    log.info("Canais coletados: %d", len(itens))

    urls = list(dict.fromkeys(i["url"] for i in itens))
    try:
        if sess.usou_navegador:   # Playwright não é thread-safe: resolve em sequência
            log.info("Site só abre via navegador: resolvendo streams em sequência")
            resolvidos = {u: resolver(sess, u, cfg) for u in urls}
        else:
            with ThreadPoolExecutor(cfg["trabalhadores"]) as ex:
                resolvidos = dict(zip(urls, ex.map(lambda u: resolver(sess, u, cfg), urls)))
    finally:
        sess.fechar()
    com_stream = {u: r for u, r in resolvidos.items() if r.get("stream")}
    log.info("Streams resolvidos: %d de %d", len(com_stream), len(urls))

    resultados = {u: dict(r) for u, r in resolvidos.items()}
    testados = ok = 0
    ignorados = False
    if cfg["testar_links"] and com_stream:
        with ThreadPoolExecutor(cfg["trabalhadores"]) as ex:
            res = list(ex.map(lambda r: testar_canal(r, cfg, profundo), com_stream.values()))
        for u, r in zip(com_stream, res):
            resultados[u] = r
        testados = len(res)
        ok = sum(1 for r in res if r["teste"])
        if testados >= 5 and ok / testados < cfg["taxa_minima_testes"]:
            ignorados = True
            log.warning("Só %d/%d testes passaram: ignorando resultados (bloqueio de região/IP?)",
                        ok, testados)
            for u in com_stream:
                resultados[u]["teste"] = "ignorado"
        log.info("Testes OK: %d/%d", ok, testados)

    novos, removidos, carencia = est.mesclar(estado, itens, resultados, ordem, cats_falhas,
                                             limite, agora)
    estado["execucoes"] = estado.get("execucoes", 0) + 1
    lista = est.listados(estado, limite)
    est.salvar(estado, caminho_estado)
    (raiz / cfg["arquivo_m3u"]).write_text(gerar(lista, cfg), encoding="utf-8", newline="\n")
    resumo = {"agora": agora, "encontrados": len(itens), "resolvidos": len(com_stream),
              "testados": testados, "testes_ok": ok, "testes_ignorados": ignorados,
              "listados": len(lista), "categorias_falhas": cats_falhas}
    (raiz / "relatorio.md").write_text(_relatorio(estado, novos, removidos, carencia, resumo, limite),
                                       encoding="utf-8")
    log.info("M3U gravada com %d canais (novos %d, removidos %d)", len(lista), len(novos),
             len(removidos))
    return resumo


def main(argv=None):
    ap = argparse.ArgumentParser(description="Atualiza a lista M3U do megacanaisonline")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--raiz", default=".")
    ap.add_argument("--forcar", action="store_true")
    ap.add_argument("--profundo", action="store_true", help="testa com ffmpeg (decodifica)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        stream=sys.stdout)
    try:
        executar(cfgmod.carregar(a.config), a.raiz, a.forcar, True if a.profundo else None)
    except Exception as e:
        log.error("%s", e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
