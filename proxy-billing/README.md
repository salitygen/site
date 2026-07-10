# ProxyBilling

Веб-биллинг и промежуточный сервер для Debian 13: **VPN (WireGuard) → шейпинг трафика (tc) → балансировщик → upstream HTTP/SOCKS5 прокси**.

## Архитектура

```
Клиент WireGuard
       │
       ▼
   wg0 (10.66.66.0/24)
       │  tc HTB — лимит скорости на пользователя
       ▼
 iptables REDIRECT (TCP)
       │
       ▼
   redsocks → локальный балансировщик :1080
       │  least-connections / weight
       ▼
  Upstream прокси (HTTP / SOCKS5)
       │
       ▼
    Интернет
```

## Возможности панели

- CRUD **прокси**: название, IP, порт, логин, пароль, тип `http` / `socks5`, вес, лимит соединений
- CRUD **VPN-пользователей**: создание/редактирование/удаление, выдача WireGuard `.conf`
- **Шейпинг**: `rate_down_kbps` / `rate_up_kbps` / `burst` на пользователя
- Квота трафика и баланс (заготовка под биллинг)
- Синхронизация WireGuard + tc + конфиг балансировщика одной кнопкой

## Быстрая установка (Debian 13)

```bash
# скопируйте проект на сервер, затем:
cd proxy-billing
sudo bash scripts/install.sh
# или с явным IP:
sudo PUBLIC_IP=1.2.3.4 bash scripts/install.sh
```

После установки:

1. Откройте `http://SERVER_IP/`
2. Войдите (`admin` / пароль из вывода установщика или `/var/lib/proxy-billing/admin_password.txt`)
3. Добавьте upstream-прокси
4. Создайте пользователя → скачайте WireGuard-конфиг
5. Откройте UDP **51820** в firewall

Сервисы:

| Unit | Назначение |
|------|------------|
| `proxy-billing` | Web API + панель |
| `proxy-balancer` | SOCKS5/HTTP балансировщик |
| `redsocks` | Прозрачный TCP → SOCKS |
| `proxy-transparent` | iptables REDIRECT с wg0 |
| `wg-quick@wg0` | WireGuard |

## Локальная разработка

```bash
cd proxy-billing/backend
python3 -m venv ../venv
../venv/bin/pip install -r requirements.txt
export DRY_RUN=true
export DATABASE_URL=sqlite+aiosqlite:///./data/billing.db
export DATA_DIR=./data
export ADMIN_PASSWORD=admin123
../venv/bin/uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Панель: http://127.0.0.1:8000/  
В `DRY_RUN=true` команды `wg`/`tc` не выполняются — удобно для UI/API.

Балансировщик отдельно:

```bash
mkdir -p ./data
echo '{"proxies":[]}' > ./data/proxies.json
../venv/bin/python ../balancer/proxy_balancer.py \
  --config ./data/proxies.json --state ./data/balancer_state.json \
  --host 127.0.0.1 --socks-port 1080 --http-port 8080
```

## API (кратко)

- `POST /api/auth/login` — `{username, password}` → JWT
- `GET/POST /api/proxies`, `PATCH/DELETE /api/proxies/{id}`
- `GET/POST /api/users`, `PATCH/DELETE /api/users/{id}`
- `GET /api/users/{id}/config` — WireGuard конфиг
- `GET /api/dashboard`, `POST /api/system/sync`

Все методы кроме login требуют `Authorization: Bearer <token>`.

## Шейпинг

На интерфейсе `wg0` создаётся HTB: класс на каждого пользователя с `rate_down_kbps > 0`, фильтр по `dst = vpn_ip`.  
`0` = без ограничения.

## Балансировка

Алгоритм: **least connections / weight**. Недоступный upstream помечается `healthy=false`; при отсутствии здоровых — fallback на любой enabled.

## Важно

- Смените `SECRET_KEY` и пароль admin после установки
- UDP (кроме DNS) через SOCKS не проходит — типичное ограничение прозрачного TCP-прокси
- Для HTTPS/TCP приложений схема работает «из коробки» после подключения VPN
- Рекомендуется TLS (Let's Encrypt) перед панелью в проде

## Структура

```
proxy-billing/
  backend/          FastAPI + SQLAlchemy
  balancer/         asyncio SOCKS5/HTTP load balancer
  frontend/         админ-панель
  scripts/          install + transparent routing
  deploy/           systemd, nginx, env, redsocks
```
