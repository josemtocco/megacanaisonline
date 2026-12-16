"""Modo navegador (Playwright): clica em 'mais postagens' / 'carregar mais' / 'próximo'."""
import re

from .util import log


class Navegador:
    def __init__(self, cfg):
        from playwright.sync_api import sync_playwright
        self.cfg = cfg
        self._pw = sync_playwright().start()
        from .util import proxies
        px = proxies()
        self._browser = self._pw.chromium.launch(
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
            proxy={"server": px["https"]} if px else None)
        self._ctx = self._browser.new_context(
            user_agent=cfg["user_agent"], locale="pt-BR", timezone_id="America/Sao_Paulo",
            viewport={"width": 1280, "height": 900})
        self._rx = re.compile(cfg["regex_proxima"], re.I)

    def _botao(self, page):
        cand = page.locator("a, button, [role=button], .load-more, .loadmore, [data-page]")
        for el in cand.all():
            try:
                txt = (el.inner_text(timeout=500) or "").strip()
                cls = (el.get_attribute("class") or "").lower()
                if (self._rx.search(txt) or "load-more" in cls or "loadmore" in cls) \
                        and el.is_visible() and el.is_enabled():
                    return el
            except Exception:
                continue
        return None

    def html(self, url, referer=None):
        """Abre a página num Chromium real (passa por desafios simples do Cloudflare)."""
        page = self._ctx.new_page()
        try:
            if referer:
                page.set_extra_http_headers({"Referer": referer})
            resp = page.goto(url, wait_until="domcontentloaded", timeout=60000)
            for _ in range(8):  # aguarda "Just a moment..." / checagem de navegador
                titulo = (page.title() or "").lower()
                if "just a moment" not in titulo and "attention required" not in titulo:
                    break
                page.wait_for_timeout(2500)
            else:
                return None, None
            if resp is not None and resp.status >= 400 and resp.status != 404:
                log.warning("Navegador: HTTP %s em %s", resp.status, url)
                return None, None
            if resp is not None and resp.status == 404:
                return None, None
            page.wait_for_timeout(800)
            return page.content(), page.url
        except Exception as e:
            log.warning("Navegador falhou em %s: %s", url, e)
            return None, None
        finally:
            page.close()

    def coletar(self, url, extrair):
        page = self._ctx.new_page()
        acumulado, sem_novos = {}, 0
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            for i in range(self.cfg["max_cliques"]):
                page.wait_for_timeout(1200)
                novos = 0
                for it in extrair(page.content(), page.url):
                    if it["url"] not in acumulado:
                        acumulado[it["url"]] = it
                        novos += 1
                log.info("  navegador: iteração %d, +%d (total %d)", i + 1, novos, len(acumulado))
                sem_novos = sem_novos + 1 if (novos == 0 and i > 0) else 0
                if sem_novos >= 2:
                    break
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                btn = self._botao(page)
                if btn is None:
                    break
                try:
                    btn.scroll_into_view_if_needed(timeout=3000)
                    btn.click(timeout=5000)
                except Exception:
                    break
                try:
                    page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
        finally:
            page.close()
        return list(acumulado.values())

    def fechar(self):
        try:
            self._browser.close()
            self._pw.stop()
        except Exception:
            pass


def fabrica(cfg):
    def criar():
        try:
            return Navegador(cfg)
        except Exception as e:  # playwright/chromium ausente
            log.warning("Navegador indisponível (%s). Seguindo apenas com HTTP.", e)
            return None
    return criar
