# Santa Doutrina Media Server — Documentação

> Ambiente completo de media center self-hosted construído entre 2026-05-03 e 2026-05-06.
> Domínio: `santadoutrina.cloud` · IP: `76.13.174.151` · Provedor: Hostinger

---

## 1. Visão Geral

VPS Hostinger KVM 2 rodando Ubuntu 24.04 LTS com 2 vCPU, 100 GB SSD, 8 TB de banda/mês.
Toda a stack roda em Docker Compose no diretório `/opt/mediaserver/` orquestrada por uma rede `mediaserver_default` (subnet `172.18.0.0/16`).

**Domínio principal:** `santadoutrina.cloud` (DNS via dns-parking.com — provedor da Hostinger).
**Reverse proxy:** Caddy com HTTPS automático via Let's Encrypt.

### Recursos de armazenamento
- `/opt/mediaserver/media/` (94 GB no disco da VPS) — Hot storage
- `gdrive:` (5 TB Google Drive via rclone) — Cold storage + backups

---

## 2. Arquitetura — Containers Docker

### Mídia / Reprodução
| Serviço | URL | Imagem | Porta interna |
|---|---|---|---|
| **jellyfin** | https://jellyfin.santadoutrina.cloud | jellyfin/jellyfin:latest | 8096 |
| **jellyseerr** | https://jellyseerr.santadoutrina.cloud | fallenbagel/jellyseerr:latest | 5055 |
| **bazarr** | https://bazarr.santadoutrina.cloud | lscr.io/linuxserver/bazarr | 6767 |

### Automação (*arr stack)
| Serviço | URL | Imagem | Porta |
|---|---|---|---|
| **radarr** | https://radarr.santadoutrina.cloud | lscr.io/linuxserver/radarr | 7878 |
| **sonarr** | https://sonarr.santadoutrina.cloud | lscr.io/linuxserver/sonarr | 8989 |
| **prowlarr** | https://prowlarr.santadoutrina.cloud | lscr.io/linuxserver/prowlarr | 9696 |
| **recyclarr** | (sem UI, cron @daily) | ghcr.io/recyclarr/recyclarr | — |

### Downloads
| Serviço | URL | Imagem | Porta |
|---|---|---|---|
| **qbittorrent** | https://qbit.santadoutrina.cloud | lscr.io/linuxserver/qbittorrent | 8080 |
| **rdtclient** | https://rdtclient.santadoutrina.cloud | rogerfar/rdtclient:latest | 6500 |
| **zurg** | (interno na 9999) | ghcr.io/debridmediamanager/zurg-testing | 9999 |

### Ferramentas
| Serviço | URL | Imagem | Porta |
|---|---|---|---|
| **dashboard** (custom) | https://dashboard.santadoutrina.cloud | mediaserver-dashboard (build local) | 5000 |
| **filebrowser** | https://files.santadoutrina.cloud | filebrowser/filebrowser | 80 |
| **firefox** | https://firefox.santadoutrina.cloud | jlesage/firefox | 5800 |
| **uptimekuma** | https://uptime.santadoutrina.cloud | louislam/uptime-kuma | 3001 |
| **caddy** | (proxy frontal) | caddy:latest | 80, 443, 443/udp |
| **watchtower** | (agendado 5h) | nickfedor/watchtower:latest | — |

---

## 3. Estrutura de Diretórios

```
/opt/mediaserver/
├── docker-compose.yml         # Toda a stack
├── caddy/
│   ├── Caddyfile              # Rotas reverse proxy
│   └── data/                  # Certificados Let's Encrypt
├── jellyfin/{config,cache}
├── radarr/config
├── sonarr/config
├── prowlarr/config
├── bazarr/config
├── jellyseerr/config
├── qbittorrent/config
├── rdtclient/data
├── zurg/{config.yml,data/}    # Estado dos torrents do RD
├── dashboard/
│   ├── Dockerfile
│   ├── app.py                 # Flask backend
│   ├── template.html          # Frontend SPA
│   └── .env                   # API keys (gitignore!)
├── filebrowser/{config,db}
├── firefox/config
├── uptimekuma/data
├── recyclarr/config
├── scripts/
│   ├── backup-configs.sh      # Backup diário pro Drive
│   ├── auto-archive.sh        # Move filmes não vistos há 7d pro Drive
│   ├── cold-watcher.sh        # Move qBit category=cold pro Drive
│   ├── archive.sh             # Manual archive (CLI)
│   ├── restore.sh             # Manual restore
│   └── list-cold.sh
└── media/                     # HOT storage
    ├── movies/                # Radarr root folder + Jellyfin "Movies"
    ├── tv/                    # Sonarr root folder + Jellyfin "Shows"
    ├── downloads/             # Pasta intermediária
    │   ├── radarr/
    │   ├── tv-sonarr/
    │   ├── sonarr/
    │   └── cold/              # qBit category=cold → cron move pro Drive
    └── watch/                 # Watch folder qBit (Firefox baixa aqui)
```

**Mounts FUSE no host:**
- `/mnt/realdebrid` → Zurg WebDAV (`localhost:9999/dav`) — biblioteca virtual do Real-Debrid
- `/mnt/gdrive-cold` → `gdrive:media/movies` — filmes arquivados
- `/mnt/gdrive-cold-storage` → `gdrive:media/cold-storage` — torrents categoria cold

Estes mounts são bind-montados nos containers Jellyfin e Dashboard com `propagation: slave`.

---

## 4. DNS

Provedor: **dns-parking.com** (Hostinger). Subdomínios criados (todos A → `76.13.174.151`):

```
jellyfin.santadoutrina.cloud
jellyseerr.santadoutrina.cloud
bazarr.santadoutrina.cloud
radarr.santadoutrina.cloud
sonarr.santadoutrina.cloud
prowlarr.santadoutrina.cloud
qbit.santadoutrina.cloud
rdtclient.santadoutrina.cloud
dashboard.santadoutrina.cloud
files.santadoutrina.cloud
firefox.santadoutrina.cloud
uptime.santadoutrina.cloud
```

---

## 5. Fluxos de Conteúdo

### 5.1 Fluxo padrão (RD download — público)
```
Radarr/Sonarr → Prowlarr (busca em YTS, etc) → rdtclient → Real-Debrid
  → RD baixa (ou já cached) → rdtclient HTTPS download → /opt/mediaserver/media/downloads/
  → Radarr/Sonarr move pra /media/movies ou /media/tv → Jellyfin atualiza
```

### 5.2 Fluxo BJ-Share (privado, preserva ratio)
```
Radarr/Sonarr → Prowlarr (BJ-Share via cookie do Firefox-VPS) → qBittorrent direto
  → swarm BJ → /opt/mediaserver/media/downloads/ → import → /media → Jellyfin
```
**Nota:** BJ-Share tem session-binding por IP. Cookie precisa ser obtido do Firefox rodando NA VPS (`https://firefox.santadoutrina.cloud`), senão o tracker invalida o cookie quando o IP muda.

### 5.3 Stream puro via Real-Debrid
```
Usuário adiciona magnet → RD adiciona → Zurg sincroniza
  → /mnt/realdebrid/{movies,shows}/<torrent>/ visível
  → Jellyfin biblioteca "RD Movies" / "RD Shows" → stream direto sem ocupar disco
```

### 5.4 Cold storage (qBit category=cold)
```
qBit baixa em /downloads/cold/ → cron `cold-watcher.sh` (a cada minuto)
  → rclone move pra gdrive:media/cold-storage/ → mount /mnt/gdrive-cold-storage
  → Jellyfin biblioteca "Cold Storage"
```

### 5.5 Archive automático (filmes vistos há ≥7d)
```
cron diário 3h → script `auto-archive.sh` consulta Jellyfin API (history)
  → identifica filmes assistidos há ≥7 dias → rclone move pra gdrive:media/movies/
  → some do disco da VPS → Jellyfin biblioteca "❄ Cold Storage"
```

---

## 6. Credenciais e API Keys

**Localização:** `/opt/mediaserver/dashboard/.env`

```env
RADARR_KEY=c141ad4a290e4187a2e41b68a9475c6c
SONARR_KEY=e5b5b33254394cbf883a7622d3573250
PROWLARR_KEY=61e962ec07a342f6b021b61b432847b0
JELLYFIN_KEY=d317b62ad1d8473da9bac95d86ab570d
TMDB_TOKEN=eyJhbGc...   # Bearer token (Read Access)
RD_TOKEN=6ZKUU3CL...     # Real-Debrid API
QBIT_USER=admin          # qBit
QBIT_PASS=               # vazio se "Bypass auth for localhost subnets"
```

**Telegram bot (notificações):**
- Token: `8765649275:AAEuZ_LtzTaHPNPj3TY3tVH-ez_UdoW9a0c`
- Chat ID: `1370558488`
- Configurado em: Radarr/Sonarr Connect, Watchtower

**Google Drive:** OAuth2 token em `/root/.config/rclone/rclone.conf` remote `[gdrive]`.
- Renovar com `rclone authorize "drive"` no Mac local → cola o JSON na VPS.

**SSH:** porta 22 (default). Senha root cadastrada no painel da Hostinger.
Firewall Hostinger libera 22 + portas Caddy (80/443) + qBit P2P (6881).

---

## 7. Reverse Proxy (Caddyfile)

`/opt/mediaserver/caddy/Caddyfile` — uma stanza por subdomínio:

```caddyfile
jellyfin.santadoutrina.cloud {
    reverse_proxy jellyfin:8096
}
# (idem para todos os outros subdomínios)
```

Caddy obtém HTTPS automaticamente via Let's Encrypt ACME. Container roda com DNS `8.8.8.8` pra resolver Let's Encrypt (containers Docker no Ubuntu não conseguem usar systemd-resolved nativo).

---

## 8. Dashboard Custom

Localização: `/opt/mediaserver/dashboard/`. Servido em `https://dashboard.santadoutrina.cloud`.

### Stack
- Backend: **Flask** (Python 3.12)
- Frontend: HTML/CSS/JS vanilla embutido em `template.html`
- Hospedado no container `mediaserver-dashboard` (build local via Dockerfile)

### Endpoints principais
| Método | Endpoint | Função |
|---|---|---|
| GET | `/api/stats` | Contadores de filmes/séries/cold + uso de disco |
| GET | `/api/list` | Lista hot (`/media/movies`) e cold (`gdrive:media/movies`) |
| GET | `/api/activity` | Histórico recente de Radarr/Sonarr |
| POST | `/api/action` | Arquiva (rclone move) ou restaura |
| GET | `/api/jobs` | Jobs em andamento (rclone progress) |
| GET | `/api/discover/<category>` | TMDB browse: trending, popular, top, netflix-movies, prime-tv etc. |
| GET | `/api/discover/search?q=` | Busca TMDB |
| GET | `/api/discover/details/<type>/<id>` | Detalhes TMDB |
| GET | `/api/releases?q=&ptbr=` | Busca Prowlarr (filtra software/ebooks) |
| POST | `/api/grab/rd` | Adiciona magnet ao Real-Debrid |
| POST | `/api/grab/qbit` | Adiciona magnet ao qBittorrent (privados) |
| POST | `/api/grab/radarr` | Add filme no Radarr (lookup TMDB) |
| POST | `/api/grab/sonarr` | Add série no Sonarr (lookup TVDB/TMDB) |
| GET | `/api/in-library?title=` | Verifica se já está em hot/Radarr/Sonarr |
| GET | `/api/play-info/<lib>/<name>` | Encontra arquivo de vídeo numa pasta |
| GET | `/stream/<lib>/<filepath>` | Streaming HTTP com range support |
| GET | `/api/rd/torrents-clean` | Lista torrents "suspeitos" (não-vídeo) na conta RD |
| POST | `/api/rd/delete` | Deleta torrents do RD por ID |

### LIB_PATHS (mapeamento de bibliotecas)
```python
LIB_PATHS = {
    "hot": "/media/movies",
    "tv": "/media/tv",
    "cold": "/cold",                # = /mnt/gdrive-cold no host
    "cold-storage": "/cold-storage",
    "rd": "/realdebrid/torrents",
}
```

### Views frontend
1. **🏠 Início** — Cards de stats (filmes/séries/cold/baixando), uso de disco, biblioteca hot/cold com botão ▶ play e arquivar/restaurar
2. **🔍 Descobrir** — TMDB browse com tabs de streaming services (Netflix BR, Prime, Disney+, HBO, Apple TV+, Globoplay, Anime, Brasileiro). Modal com sinopse, status na biblioteca, lista de releases com filtros (PT-BR, qualidade, indexer público/privado, BluRay/WEB-DL) e ações (Stream RD ou Download direto qBit)
3. **🧹 Limpar RD** — Lista torrents suspeitos da conta RD, permite seleção bulk e exclusão em massa via API

### Filtros de release
- Áudio PT-BR / Legenda PT-BR (heurística por keywords + indexer brasileiro)
- Público / Privado (BJ-Share = privado)
- 4K / 1080p / 720p
- BluRay / WEB-DL
- Sort: Seeders / Tamanho asc / desc

### Pegadinha histórica (resolvida)
**O bug do `app.run()`:** Em versões anteriores do `app.py`, o bloco
```python
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
```
estava no MEIO do arquivo, não no final. Como `app.run()` bloqueia, todos os `@app.route` declarados depois NUNCA eram registrados (mas apareciam quando se importava o módulo via `from app import app` — daí test client funcionar e HTTP server retornar 404).
**Lição:** sempre coloque `app.run()` na ÚLTIMA linha do arquivo Flask.

---

## 9. Automação (Cron / Systemd)

### Cron (root)
```
* * * * * /opt/mediaserver/scripts/cold-watcher.sh           # qBit cold → Drive
0 3 * * * DAYS=7 ... /opt/mediaserver/scripts/auto-archive.sh # Filmes vistos há ≥7d
0 4 * * * /opt/mediaserver/scripts/backup-configs.sh         # Backup configs pro Drive
```

### Systemd services
- `rclone-zurg.service` — Mount Zurg WebDAV em `/mnt/realdebrid`
- `rclone-gdrive-cold.service` — Mount `gdrive:media/movies` em `/mnt/gdrive-cold`
- `rclone-cold-storage.service` — Mount `gdrive:media/cold-storage` em `/mnt/gdrive-cold-storage`
- `fail2ban.service` — Anti brute-force SSH

### Watchtower
Atualiza todos os containers diariamente às 5h. Notifica via Telegram.

### Recyclarr
Sincroniza perfis de qualidade do Radarr/Sonarr com TRaSH-Guides (`@daily`).

---

## 10. Backup

Script `backup-configs.sh` (cron diário 4h):
1. tar.gz dos configs (`radarr/`, `sonarr/`, `prowlarr/`, `jellyfin/config`, `qbittorrent`, `rdtclient`, `zurg`, `dashboard`, `caddy/Caddyfile`, `docker-compose.yml`, `filebrowser`)
2. Excluindo cache, logs, MediaCover
3. Upload pra `gdrive:backups/mediaserver/`
4. Mantém últimos 7 dias (apaga mais antigos)

Logs em `/var/log/media-backup.log`.

---

## 11. Indexers Configurados (Prowlarr)

- **YTS** — filmes públicos, ótima qualidade x265, RD geralmente tem cache
- **BJ-Share** — privado BR (TAG: `private`). Cookie obtido via Firefox-VPS, dura ~horas
- **TheRARBG** — público geral (clone do RARBG)
- **TorrentGalaxy** — geral, domínio mudou pra `torrentgalaxy.info`

Bloqueados por Cloudflare (não funcionam): 1337x, EZTV.

---

## 12. Real-Debrid + Zurg

### Config Zurg (`/opt/mediaserver/zurg/config.yml`)
```yaml
zurg: v1
token: <RD_TOKEN>
port: 9999
concurrent_workers: 20
check_for_changes_every_secs: 15
ignore_renames: true
retain_rd_torrent_name: true
hide_broken_torrents: true
retry_503_errors: true

directories:
  shows:
    group_order: 20
    group: media
    filters:
      - has_episodes: true
  movies:
    group_order: 10
    group: media
    filters:
      - any_file_inside_regex: /\.(mkv|mp4|avi|mov|webm|m4v|ts|wmv|m2ts)$/i
```

**Limitação:** Go regex (RE2) não suporta lookahead negativo, então não dá pra fazer blacklist de software por nome no Zurg. Usa-se o "Limpar RD" no dashboard pra remover torrents indesejados via API.

---

## 13. Operações Comuns

### Renovar token Google Drive (expira após dias)
```bash
# No Mac local
rclone authorize "drive"
# Cola o JSON
# Na VPS, edita /root/.config/rclone/rclone.conf [gdrive] token=<novo>
```

### Resetar senha qBittorrent
```bash
docker restart qbittorrent
docker logs qbittorrent 2>&1 | grep "temporary password"
```

### Acessar SSH se rede bloqueia 22
- Use o **Browser Terminal** no painel da Hostinger
- Ou abrir porta 2222 (já configurado em `/etc/ssh/sshd_config`, libera no firewall)

### Atualizar Caddy/configs e reiniciar
```bash
cd /opt/mediaserver
docker compose restart caddy
docker logs caddy 2>&1 | grep -E 'obtained|error' | tail -5
```

### Restart completo da stack
```bash
cd /opt/mediaserver
docker compose down
docker compose up -d
```

### Forçar rebuild do dashboard custom
```bash
cd /opt/mediaserver
docker compose stop dashboard
docker rmi -f mediaserver-dashboard
docker compose up -d --build dashboard
```

### Cookie do BJ-Share expirou
1. Acessa https://firefox.santadoutrina.cloud
2. Login no BJ-Share, NÃO marca "lembrar" se for usar em outros lugares
3. F12 → Network → copia header Cookie inteiro
4. Prowlarr → Indexers → BJ-Share → cola no campo Cookie → Test → Save

---

## 14. Issues Conhecidos / Pegadinhas

1. **SSH bloqueado em redes corporativas** — porta 22 + 2222 são frequentemente bloqueadas. Plano B é o terminal web da Hostinger.
2. **DNS Docker** — sem `dns: [8.8.8.8]` nos containers, eles tentam usar `127.0.0.53` (systemd-resolved) que não funciona dentro do Docker. Sempre incluir DNS explícito.
3. **BJ-Share session IP-binding** — cookie só funciona com IP que fez login. Por isso o Firefox-VPS é necessário.
4. **Real-Debrid não funciona com tracker privado** — RD não consegue baixar de BJ-Share porque o IP deles não tá autorizado no swarm. Use qBit direto pra privados.
5. **Tokens expiram** — Google Drive OAuth (renovação automática quando refresh_token funciona, falha eventual quando refresh expira). Real-Debrid API token é fixo até regenerar manualmente.
6. **Hostinger DMCA** — VPS comercial. Torrents públicos sem RD = risco de DMCA → suspensão. Sempre usar RD ou qBit+VPN.
7. **Zurg regex** — Go RE2 não suporta lookahead. Filtros de blacklist têm que ser por outras formas.
8. **Linuxserver containers PUID/PGID** — tudo configurado como `0:0` (root) pra simplicidade. Não-recomendado em produção real.
9. **`app.run()` no Flask deve ser última linha** — bug histórico do dashboard custom.
10. **Watchtower oficial está desatualizado** — usa-se fork `nickfedor/watchtower:latest`.
11. **DMCA cache em Let's Encrypt** — quando se cria DNS novo + tenta cert antes da propagação, LE cacheia NXDOMAIN por algum tempo. Solução: aguardar ~5min ou reiniciar Caddy.

---

## 15. Histórico de Construção (cronológico)

1. VPS provisionada Ubuntu 24.04 LTS
2. Docker instalado via `get.docker.com`
3. Caddy + Jellyfin + qBittorrent + reverse proxy + Let's Encrypt
4. Real-Debrid setup: rdtclient + Zurg + rclone WebDAV mount
5. Radarr + Sonarr + Prowlarr + indexers (YTS, BJ-Share)
6. Bazarr + Jellyseerr (request system)
7. Backup automático configs → Drive
8. fail2ban + segurança SSH
9. Watchtower + Uptime Kuma + Recyclarr
10. Dashboard custom (Flask) com:
    - Stats cards estilo glassmorphism
    - Discover (TMDB) com tabs streaming Brasil
    - Busca unificada com filtros
    - Player HTML5 embedado
    - Limpar RD bulk
11. Cold storage automation (qBit category + cron + Jellyfin library)
12. Auto-archive de filmes vistos há ≥7d

