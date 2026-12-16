"""Site falso (estilo WordPress) + streams HLS reais gerados com ffmpeg."""
import base64
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def gerar_hls(destino: Path, nome: str):
    d = destino / nome
    d.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440", "-t", "8", "-c:v", "libx264",
         "-preset", "ultrafast", "-c:a", "aac", "-f", "hls", "-hls_time", "2",
         "-hls_list_size", "0", "-hls_playlist_type", "vod", str(d / "index.m3u8")],
        check=True)
    return d


class Site:
    def __init__(self, raiz: Path):
        self.raiz = raiz
        self.hls = raiz / "hls"
        for n in ("ok1", "ok2", "ok3", "ok4", "ok5", "ok6", "quebrado"):
            gerar_hls(self.hls, n)
        for seg in (self.hls / "quebrado").glob("*.ts"):
            seg.unlink()                       # playlist existe, segmentos não
        self.fora = False                      # simula site fora do ar
        self.ajax = False                      # categoria com botão JS 'Carregar mais'
        self.bloquear = False                  # 520 para clientes que não são navegador
        self.removidos = set()                 # slugs de canais que sumiram do site
        self.extras = []                       # canais novos
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.porta = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def parar(self):
        self.httpd.shutdown()

    # slug -> (nome, categoria, tipo_de_player)
    def canais(self):
        base = {
            "esp1": ("Esporte 1 HD", "esportes", "direto:ok1"),
            "esp2": ("Assistir Esporte 2 Ao Vivo Online", "esportes", "json:ok2"),
            "esp3": ("Esporte 3", "esportes", "atob:ok3"),
            "esp4": ("Esporte 4", "esportes", "rel:ok4"),
            "esp5": ("Esporte 5 Quebrado", "esportes", "direto:quebrado"),
            "esp6": ("Esporte 6 Falso", "esportes", "html"),
            "fil1": ("Filme 1 Sem Stream", "filmes", "nada"),
            "fil2": ("Filme 2 Alternativa", "filmes", "duplo:quebrado:ok5"),
            "fil3": ("Filme 3 Referer", "filmes", "ref:ok6"),
            "ab1": ("Aberto 1", "abertos", "direto:ok1"),
            "ab2": ("Aberto 2", "abertos", "direto:ok2"),
            "solto": ("Canal Solto", "home", "direto:ok3"),
        }
        if self.ajax:
            for i in range(1, 6):
                base[f"aj{i}"] = (f"Ajax {i}", "ajax", "direto:ok1")
        for slug, nome, cat, tipo in self.extras:
            base[slug] = (nome, cat, tipo)
        return {k: v for k, v in base.items() if k not in self.removidos}

    def _cards(self, slugs):
        c = self.canais()
        out = ""
        for s in slugs:
            if s in c:
                out += (f'<article class="post"><a href="/canal/{s}/"><img src="/img/{s}.png"></a>'
                        f'<h2 class="entry-title"><a href="/canal/{s}/">{c[s][0]}</a></h2>'
                        f'<a href="/categoria/{c[s][1]}/">cat</a></article>')
        return out

    def _slugs(self, cat):
        extra = [s for s, _, ct, _ in self.extras if ct == cat]
        fixos = {"esportes": ["esp1", "esp2", "esp3", "esp4", "esp5", "esp6"],
                 "filmes": ["fil1", "fil2", "fil3"], "abertos": ["ab1", "ab2"],
                 "ajax": ["aj1", "aj2", "aj3", "aj4", "aj5"]}[cat]
        return fixos + [e for e in extra if e not in fixos]

    def pagina(self, path, query):
        menu = ('<nav><ul class="menu"><li><a href="/">Início</a></li>'
                '<li><a href="/categoria/esportes/">Esportes</a></li>'
                '<li><a href="/categoria/filmes/">Filmes e Séries</a></li>'
                '<li><a href="/categoria/abertos/">Canais Abertos</a></li>'
                + ('<li><a href="/categoria/ajax/">Ajax</a></li>' if self.ajax else "") +
                '<li><a href="/contato/">Contato</a></li></ul></nav>')
        if path == "/":
            return menu + "<main>" + self._cards(["esp1", "solto"]) + "</main>"
        if path.startswith("/categoria/esportes/"):
            sl = self._slugs("esportes")
            n = int(path.rstrip("/").split("/")[-1]) if "/page/" in path else 1
            blocos = [sl[0:3], sl[3:5], sl[5:]]
            nav = ""
            if n < 3:
                nav = f'<a class="next page-numbers" href="/categoria/esportes/page/{n+1}/">Próximo »</a>'
            return menu + "<main>" + self._cards(blocos[n - 1]) + "</main>" + nav
        if path.startswith("/categoria/filmes/"):
            sl = self._slugs("filmes")
            n = int(query.get("pagina", ["1"])[0])
            blocos = {1: sl[0:2], 2: sl[2:], 3: sl[2:]}
            rot = "Mais postagens" if n == 1 else "Carregar mais"
            return (menu + "<main>" + self._cards(blocos[n]) + "</main>"
                    f'<a href="/categoria/filmes/?pagina={n+1}">{rot}</a>')
        if path.startswith("/categoria/ajax/"):
            sl = self._slugs("ajax")
            js = ("<script>let n=0;document.getElementById('lm').onclick=async()=>{n++;"
                  "const r=await fetch('/api/ajax?n='+n);const t=await r.text();"
                  "document.querySelector('main').insertAdjacentHTML('beforeend',t);"
                  "if(!t.trim()){document.getElementById('lm').remove()}}</script>")
            return (menu + "<main>" + self._cards(sl[0:2]) + "</main>"
                    '<button class="load-more" id="lm">Carregar mais</button>' + js)
        if path == "/api/ajax":
            sl = self._slugs("ajax")
            n = int(query.get("n", ["1"])[0])
            return self._cards({1: sl[2:4], 2: sl[4:]}.get(n, []))
        if path.startswith("/categoria/abertos/"):
            return menu + "<main>" + self._cards(self._slugs("abertos")) + "</main>"
        if path.startswith("/canal/"):
            slug = path.strip("/").split("/")[-1]
            if slug not in self.canais():
                return None
            tipo = self.canais()[slug][2]
            if tipo.startswith("direto"):
                return f'<html><script>var f="{self.url}/hls/{tipo.split(":")[1]}/index.m3u8";</script></html>'
            return f'<html>{menu}<iframe src="/player/{slug}.html"></iframe>' \
                   f'<iframe src="https://doubleclick.net/ad"></iframe></html>'
        if path.startswith("/player/"):
            slug = path.split("/")[-1][:-5]
            if slug not in self.canais():
                return None
            tipo = self.canais()[slug][2]
            u = lambda n: f"{self.url}/hls/{n}/index.m3u8"
            if tipo.startswith("json"):
                return '<script>var c={"src":"%s"};</script>' % u(tipo.split(":")[1]).replace("/", "\\/")
            if tipo.startswith("atob"):
                b = base64.b64encode(u(tipo.split(":")[1]).encode()).decode()
                return f'<script>player.load(atob("{b}"));</script>'
            if tipo.startswith("rel"):
                return f'<script>player.load("/hls/{tipo.split(":")[1]}/index.m3u8");</script>'
            if tipo == "html":
                return f'<script>var s="{self.url}/falso/index.m3u8";</script>'
            if tipo.startswith("duplo"):
                _, a, b = tipo.split(":")
                return f'<script>var a="{u(a)}";</script><iframe src="/player2/{slug}.html"></iframe>'
            if tipo.startswith("ref"):
                return f'<script>var s="{self.url}/protegido/{tipo.split(":")[1]}/index.m3u8";</script>'
            return "<html>sem player</html>"
        if path.startswith("/player2/"):
            slug = path.split("/")[-1][:-5]
            return f'<script>var b="{self.url}/hls/ok5/index.m3u8";</script>'
        return None

    def _handler(self):
        site = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _enviar(self, codigo, corpo, tipo="text/html; charset=utf-8"):
                if isinstance(corpo, str):
                    corpo = corpo.encode()
                self.send_response(codigo)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                from urllib.parse import parse_qs, urlparse
                u = urlparse(self.path)
                if site.fora:
                    return self._enviar(500, "erro")
                if (site.bloquear and not self.headers.get("sec-ch-ua")
                        and not u.path.startswith(("/hls/", "/protegido/"))):
                    return self._enviar(520, "origin error")
                if u.path.startswith("/falso/"):
                    return self._enviar(200, "<html>não sou playlist</html>")
                for pref, exigir in (("/hls/", False), ("/protegido/", True)):
                    if u.path.startswith(pref):
                        if exigir and "/player/" not in (self.headers.get("Referer") or ""):
                            return self._enviar(403, "proibido")
                        rel = u.path[len(pref):]
                        arq = (site.hls / rel)
                        if not arq.exists():
                            return self._enviar(404, "não existe")
                        tipo = "application/vnd.apple.mpegurl" if rel.endswith("m3u8") else "video/mp2t"
                        return self._enviar(200, arq.read_bytes(), tipo)
                corpo = site.pagina(u.path, parse_qs(u.query))
                if corpo is None:
                    return self._enviar(404, "404")
                self._enviar(200, corpo)

        return H
