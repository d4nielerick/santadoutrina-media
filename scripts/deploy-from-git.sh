#!/bin/bash
set -e
REPO_DIR=/opt/mediaserver/repo
LOG=/var/log/deploy-from-git.log

echo "[$(date)] Iniciando deploy..." >> $LOG

# Clone se não existir
if [ ! -d "$REPO_DIR" ]; then
  git clone https://github.com/d4nielerick/santadoutrina-media.git $REPO_DIR
  cd $REPO_DIR
else
  cd $REPO_DIR
  OLD_HASH=$(git rev-parse HEAD)
  git fetch origin main
  NEW_HASH=$(git rev-parse origin/main)
  if [ "$OLD_HASH" = "$NEW_HASH" ]; then
    echo "[$(date)] Sem mudanças" >> $LOG
    exit 0
  fi
  echo "[$(date)] Mudanças detectadas: $OLD_HASH → $NEW_HASH" >> $LOG
  git pull origin main
fi

# Determina o que mudou
CHANGED=$(git diff --name-only $OLD_HASH HEAD 2>/dev/null || echo "all")

# Sync dashboard
if echo "$CHANGED" | grep -q 'dashboard/' || [ "$CHANGED" = "all" ]; then
  echo "[$(date)] Atualizando dashboard..." >> $LOG
  cp -f $REPO_DIR/dashboard/app.py /opt/mediaserver/dashboard/app.py
  cp -f $REPO_DIR/dashboard/template.html /opt/mediaserver/dashboard/template.html
  cp -f $REPO_DIR/dashboard/Dockerfile /opt/mediaserver/dashboard/Dockerfile
  cd /opt/mediaserver
  docker compose up -d --build dashboard >> $LOG 2>&1
fi

# Sync scripts
if echo "$CHANGED" | grep -q 'scripts/' || [ "$CHANGED" = "all" ]; then
  echo "[$(date)] Atualizando scripts..." >> $LOG
  cp -f $REPO_DIR/scripts/*.sh /opt/mediaserver/scripts/ 2>/dev/null || true
  chmod +x /opt/mediaserver/scripts/*.sh 2>/dev/null || true
fi

# Sync zurg config
if echo "$CHANGED" | grep -q 'zurg/' || [ "$CHANGED" = "all" ]; then
  echo "[$(date)] Atualizando Zurg..." >> $LOG
  if [ -f "$REPO_DIR/zurg/config.template.yml" ]; then
    # Substitui placeholder do token pelo real
    sed "s|RD_TOKEN_PLACEHOLDER|$(grep -oP '(?<=token: )\S+' /opt/mediaserver/zurg/config.yml | head -1)|" "$REPO_DIR/zurg/config.template.yml" > /opt/mediaserver/zurg/config.yml
    docker restart zurg >> $LOG 2>&1
  fi
fi

# Sync Caddyfile
if echo "$CHANGED" | grep -q 'caddy/' || [ "$CHANGED" = "all" ]; then
  echo "[$(date)] Atualizando Caddy..." >> $LOG
  cp -f $REPO_DIR/caddy/Caddyfile /opt/mediaserver/caddy/Caddyfile
  docker restart caddy >> $LOG 2>&1
fi

echo "[$(date)] Deploy completo" >> $LOG
