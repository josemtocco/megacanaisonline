"""Estado persistente: mantém ativos, remove inativos após N atualizações, adiciona novos."""
import json
from pathlib import Path


def carregar(caminho):
    p = Path(caminho)
    if p.exists():
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {"versao": 1, "execucoes": 0, "categorias": [], "canais": {}}


def salvar(estado, caminho):
    p = Path(caminho)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")


def chave(categoria, url):
    return f"{categoria}|{url}"


def listados(estado, limite):
    """Canais que entram na M3U: já tocaram alguma vez e ainda não estouraram o limite."""
    cats = estado.get("categorias", [])
    ok = [c for c in estado["canais"].values()
          if c["falhas"] < limite and c.get("stream") and c.get("ja_funcionou")]
    pos = {n: i for i, n in enumerate(cats)}
    ok.sort(key=lambda c: (pos.get(c["categoria"], 999), c.get("ordem", 0), c["nome"].lower()))
    return ok


def mesclar(estado, itens, resultados, ordem_cats, cats_falhas, limite, agora):
    """Aplica uma coleta ao estado. Retorna (novos, removidos, em_carencia)."""
    canais = estado["canais"]
    estado["categorias"] = list(ordem_cats) + [c for c in estado.get("categorias", [])
                                               if c not in ordem_cats]
    vistos, novos, removidos = set(), [], []
    for it in itens:
        k = chave(it["categoria"], it["url"])
        vistos.add(k)
        r = resultados.get(it["url"], {})
        c = canais.get(k)
        eh_novo = c is None
        if eh_novo:
            c = {"primeira_vez": agora, "falhas": 0, "ja_funcionou": False}
            canais[k] = c
        c.update(nome=it["nome"], categoria=it["categoria"], url=it["url"],
                 logo=it.get("logo") or c.get("logo", ""), ordem=it["ordem"],
                 ultima_vez_no_site=agora)
        if r.get("stream"):
            c["stream"] = r["stream"]
            c["referer"] = r.get("referer", "")
            c["alternativas"] = r.get("alternativas", [])
        funcionando = bool(r.get("stream")) and r.get("teste") is not False
        if r.get("teste") == "ignorado":
            # testes não confiáveis nesta rodada: não promove canal nunca verificado,
            # e não pune nem reabilita os já conhecidos
            funcionando = None
        if funcionando is None:
            c["motivo"] = "teste ignorado (não confiável nesta execução)"
        elif funcionando:
            c["falhas"], c["ja_funcionou"], c["ultimo_ok"] = 0, True, agora
            c["motivo"] = ""
        else:
            c["falhas"] += 1
            c["motivo"] = r.get("motivo") or ("stream não encontrado" if not r.get("stream")
                                              else "teste falhou")
        if eh_novo:
            novos.append(k)
    for k, c in canais.items():
        if k in vistos or c["categoria"] in cats_falhas:
            continue  # categoria que não abriu não conta como "canal sumiu"
        c["falhas"] += 1
        c["motivo"] = "não encontrado no site"
    for k in [k for k, c in canais.items() if c["falhas"] >= limite]:
        removidos.append(k)
        del canais[k]
    carencia = [k for k, c in canais.items() if c["falhas"] > 0]
    return novos, removidos, carencia
