# megacanaisonline-m3u

Gera `megacanaisonline.m3u` (otimizada para o **SS IPTV**) a partir de https://megacanaisonline.fit/,
atualizando sozinha a cada 6 horas pelo GitHub Actions.

## Como usar

1. Crie um repositório no GitHub e envie todos estes arquivos (branch `main`).
2. Em **Settings → Actions → General → Workflow permissions**, marque *Read and write permissions*.
3. Em **Actions → Atualizar lista M3U → Run workflow** para a primeira execução.
4. No SS IPTV, adicione a playlist pela URL:
   `https://raw.githubusercontent.com/SEU_USUARIO/SEU_REPOSITORIO/main/megacanaisonline.m3u`

## Regras de atualização

- Canais ativos (encontrados no site **e** com link funcionando) são mantidos e têm o contador zerado.
- Canais inativos (sumiram do site, sem stream ou com link que não toca) ficam na lista e só são
  removidos após **6 atualizações consecutivas** inativos (`falhas_para_remover` em `config.json`).
- Canais novos entram assim que forem encontrados **e** tocarem pela primeira vez.
- Categorias na mesma ordem do menu do site; canais fora de qualquer categoria vão em **Outros**.

## Como a coleta funciona

- As categorias vêm do menu do site. Em cada uma, o coletor lê todos os canais e segue
  "Próximo", "Mais postagens", "Carregar mais", `rel=next` e paginação numerada, até não surgirem
  canais novos.
- Botões que só funcionam por JavaScript (sem link) são clicados com um navegador (Playwright),
  repetindo até não carregar mais nada.
- O stream (`.m3u8`/`.mpd`) é procurado na página do canal e em iframes (até 3 níveis), inclusive
  em JSON escapado, `atob(...)` e base64.
- Teste de link: baixa a playlist HLS e um segmento real. Com `--profundo` (ou
  `"teste_profundo": true`) o ffmpeg decodifica alguns segundos de cada canal.

## Proteções

- Site fora do ar, 0 canais coletados ou queda brusca (< 50% do anterior): a atualização é
  abortada e a lista anterior permanece.
- Categoria que não abriu não conta como "canal sumiu".
- Se quase todos os testes falham (ex.: o GitHub roda nos EUA e os streams são só para o Brasil),
  os testes são ignorados naquela rodada para não esvaziar a lista (aparece no `relatorio.md`).

## Se der "HTTP 520" / 403 / "Não foi possível abrir a página inicial"

520 é erro do Cloudflare (a frente do site): o site fora do ar, ou bloqueando o IP/cliente do GitHub.
O projeto já tenta, nesta ordem: cabeçalhos de navegador → Chromium real (Playwright) →
endereços alternativos (`base_urls_alternativas` no `config.json`). Se ainda falhar:

1. Abra o site no celular/PC. Se não abrir, o domínio caiu ou mudou: troque `base_url` no `config.json`.
2. Se abre no navegador mas falha no GitHub, é bloqueio de IP de datacenter. Soluções:
   - **Proxy brasileiro**: crie o secret `PROXY_URL` em Settings → Secrets and variables → Actions
     (formato `http://usuario:senha@host:porta`). Também ajuda quando os streams só abrem no Brasil.
   - **Runner próprio** (PC/Raspberry em casa, IP residencial): o workflow roda igual, usando
     `runs-on: self-hosted`.

## Calibrar no site real (importante na 1ª vez)

Este projeto foi testado contra um site simulado, não contra o site real. Rode:

```
pip install -r requirements.txt
python -m megacanais.diagnostico
```

Ele mostra categorias detectadas, canais da primeira categoria e o stream do primeiro canal. Se algo
vier errado, ajuste `config.json` (`categorias`, `filtro_url_categoria`, `seletores`, etc.).

## Testes

```
python -m pytest -v                                  # precisa de ffmpeg
python -m megacanais.verificar megacanaisonline.m3u  # toca cada canal da lista com ffmpeg
```
