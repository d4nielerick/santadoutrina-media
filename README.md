# Santa Doutrina Media Server

Configuração de media server self-hosted (Jellyfin + *arr stack + Real-Debrid + custom dashboard).

VPS: `76.13.174.151` · Domínio: `santadoutrina.cloud`

## Estrutura

```
dashboard/        # Flask app custom (UI principal)
  app.py          # Backend
  template.html   # Frontend SPA
  Dockerfile      # Build
scripts/          # Cron jobs e helpers
DOCS.md           # Documentação completa
```

## Deploy

VPS roda `cron` que puxa esse repo a cada 2 minutos e rebuilda se houver mudanças.

Manual deploy:
```bash
ssh root@76.13.174.151
bash /opt/mediaserver/scripts/deploy-from-git.sh
```

## Para outras IAs (Codex, etc.)

Edite os arquivos neste repo e commit. O VPS vai aplicar automaticamente em ~2min.

Se precisar de comandos no servidor além de modificar arquivos, use o terminal web da Hostinger ou peça ao usuário pra colar.
