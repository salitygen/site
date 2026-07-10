# site

Репозиторий содержит **ProxyBilling** — веб-биллинг и промежуточный сервер:

**VPN (WireGuard) → шейпинг (tc) → балансировщик → HTTP/SOCKS5 прокси**

См. каталог [`proxy-billing/`](./proxy-billing/) и [`proxy-billing/README.md`](./proxy-billing/README.md).

```bash
cd proxy-billing
sudo bash scripts/install.sh
```
