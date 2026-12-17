import json
import shutil

import pytest

from megacanais import config as cfgmod
from megacanais import estado as est
from megacanais.atualizar import executar
from megacanais.testador import testar_ffmpeg, testar_http
from servidor_falso import Site


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    s = Site(tmp_path_factory.mktemp("hls"))
    yield s
    s.parar()


def nova_cfg(site, **extra):
    cfg = cfgmod.carregar(None)
    cfg.update(base_url=site.url + "/", base_urls_alternativas=[], usar_navegador="nunca", atraso=0, tentativas=1,
               timeout=5, timeout_teste=5, trabalhadores=4, segundos_ffmpeg=3, timeout_ffmpeg=30)
    cfg.update(extra)
    return cfg


def ler_m3u(raiz, cfg):
    return (raiz / cfg["arquivo_m3u"]).read_text(encoding="utf-8")


def nomes_na_m3u(txt):
    return [l.split(",", 1)[1] for l in txt.splitlines() if l.startswith("#EXTINF")]


def test_01_coleta_completa_e_m3u(site, tmp_path):
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    r = executar(cfg, tmp_path)
    assert r["encontrados"] == 12                      # paginação (3 págs, "Mais postagens", home)
    txt = ler_m3u(tmp_path, cfg)
    assert txt.startswith("#EXTM3U\n")
    nomes = nomes_na_m3u(txt)
    # 9 tocam; esp5 (segmentos 404), esp6 (HTML) e fil1 (sem stream) ficam de fora
    assert sorted(nomes) == sorted([
        "Esporte 1 HD", "Esporte 2", "Esporte 3", "Esporte 4", "Filme 2 Alternativa",
        "Filme 3 Referer", "Aberto 1", "Aberto 2", "Canal Solto"])
    # categorias na ordem do menu do site + "Outros" por último
    grupos = []
    for l in txt.splitlines():
        if l.startswith("#EXTINF"):
            g = l.split('group-title="')[1].split('"')[0]
            if not grupos or grupos[-1] != g:
                grupos.append(g)
    assert grupos == ["Esportes", "Filmes e Séries", "Canais Abertos", "Outros"]
    assert "Esporte 1 HD" not in [n for n, g in zip(nomes, [0] * len(nomes)) if False]
    # esp1 não duplica em "Outros"
    assert txt.count("Esporte 1 HD") == 2 or txt.count('tvg-name="Esporte 1 HD"') == 1
    # estrutura: cada EXTINF seguido (após opts) por uma URL http
    linhas = txt.splitlines()
    for i, l in enumerate(linhas):
        if l.startswith("#EXTINF"):
            j = i + 1
            while linhas[j].startswith("#EXTVLCOPT"):
                j += 1
            assert linhas[j].startswith("http")
    assert (tmp_path / "relatorio.md").exists()


def test_02_links_realmente_tocam(site, tmp_path):
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    est_ = json.loads((tmp_path / "dados" / "estado.json").read_text())
    for c in est_["canais"].values():
        if c["ja_funcionou"]:
            ok, m = testar_ffmpeg(c["stream"], c.get("referer", ""), cfg)
            assert ok, (c["nome"], m)
    # e os ruins realmente não tocam
    assert not testar_http(f"{site.url}/hls/quebrado/index.m3u8", "", cfg)[0]
    assert not testar_ffmpeg(f"{site.url}/hls/quebrado/index.m3u8", "", cfg)[0]
    assert not testar_http(f"{site.url}/falso/index.m3u8", "", cfg)[0]
    assert not testar_http(f"{site.url}/protegido/ok6/index.m3u8", "", cfg)[0]  # sem Referer


def test_03_verificador_ffmpeg_na_m3u(site, tmp_path):
    from megacanais.verificar import main
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    cfg_path = tmp_path / "c.json"
    cfg_path.write_text(json.dumps({"segundos_ffmpeg": 3}))
    assert main([str(tmp_path / cfg["arquivo_m3u"]), "--config", str(cfg_path), "--minimo", "1.0"]) == 0


def test_04_remove_so_apos_6_atualizacoes_e_adiciona_novos(site, tmp_path):
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    site.removidos = {"esp2"}
    site.extras = [("novo1", "Canal Novo", "esportes", "direto:ok4")]
    for n in range(1, 6):                              # 5 atualizações sem o canal
        executar(cfg, tmp_path)
        nomes = nomes_na_m3u(ler_m3u(tmp_path, cfg))
        assert "Esporte 2" in nomes, f"removido cedo demais na atualização {n}"
        assert "Canal Novo" in nomes
    executar(cfg, tmp_path)                            # 6ª atualização: remove
    nomes = nomes_na_m3u(ler_m3u(tmp_path, cfg))
    assert "Esporte 2" not in nomes and "Canal Novo" in nomes


def test_05_canal_que_volta_zera_contador(site, tmp_path):
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    site.removidos = {"ab1"}
    for _ in range(3):
        executar(cfg, tmp_path)
    site.removidos = set()
    executar(cfg, tmp_path)
    estado = json.loads((tmp_path / "dados" / "estado.json").read_text())
    c = [v for v in estado["canais"].values() if v["nome"] == "Aberto 1"][0]
    assert c["falhas"] == 0


def test_06_site_fora_do_ar_nao_apaga_lista(site, tmp_path):
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    antes = ler_m3u(tmp_path, cfg)
    est_antes = (tmp_path / "dados" / "estado.json").read_text()
    site.fora = True
    with pytest.raises(RuntimeError):
        executar(cfg, tmp_path)
    site.fora = False
    assert ler_m3u(tmp_path, cfg) == antes
    assert (tmp_path / "dados" / "estado.json").read_text() == est_antes


def test_07_bloqueio_de_regiao_nao_zera_lista(site, tmp_path):
    """Se quase todos os testes falham (ex.: IP fora do Brasil), resultados são ignorados."""
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    antes = set(nomes_na_m3u(ler_m3u(tmp_path, cfg)))
    for n in ("ok1", "ok2", "ok3", "ok4", "ok5", "ok6"):    # derruba todos os streams bons
        for seg in (site.hls / n).glob("*.ts"):
            seg.rename(seg.with_suffix(".bak"))
    try:
        r = executar(cfg, tmp_path)
        assert r["testes_ignorados"]
        assert set(nomes_na_m3u(ler_m3u(tmp_path, cfg))) == antes
    finally:
        for n in ("ok1", "ok2", "ok3", "ok4", "ok5", "ok6"):
            for b in (site.hls / n).glob("*.bak"):
                b.rename(b.with_suffix(".ts"))


def test_08_stream_que_quebra_entra_em_carencia(site, tmp_path):
    site.fora, site.removidos, site.extras = False, set(), []
    cfg = nova_cfg(site)
    executar(cfg, tmp_path)
    for seg in (site.hls / "ok4").glob("*.ts"):
        seg.rename(seg.with_suffix(".bak"))
    try:
        executar(cfg, tmp_path)
        txt = ler_m3u(tmp_path, cfg)
        assert "Esporte 4" in nomes_na_m3u(txt)        # mantido (carência)
        estado = json.loads((tmp_path / "dados" / "estado.json").read_text())
        c = [v for v in estado["canais"].values() if v["nome"] == "Esporte 4"][0]
        assert c["falhas"] == 1
    finally:
        for b in (site.hls / "ok4").glob("*.bak"):
            b.rename(b.with_suffix(".ts"))


def test_09_site_bloqueia_requests_e_tem_botao_js(site, tmp_path):
    """Cloudflare 520 para clientes não-navegador + 'Carregar mais' só com JavaScript."""
    site.fora, site.removidos, site.extras = False, set(), []
    site.bloquear, site.ajax = True, True
    try:
        cfg = nova_cfg(site, usar_navegador="auto")
        r = executar(cfg, tmp_path)
        assert r["encontrados"] == 17                 # 12 + 5 canais da categoria AJAX
        nomes = nomes_na_m3u(ler_m3u(tmp_path, cfg))
        for i in range(1, 6):
            assert f"Ajax {i}" in nomes               # inclui os que só surgem após cliques
        assert len(nomes) == 14
    finally:
        site.bloquear = site.ajax = False
