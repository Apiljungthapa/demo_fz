#!/usr/bin/env bash
# Put the ForthPOS demo online on an Ubuntu server, with HTTPS.
#   sudo ./deploy.sh demo.forthzen.com you@example.com
# Safe to run again after changing the code. It uses its own user, folder, port and service, and adds one nginx site;
# it does not change other websites or databases on the server.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo"; exit 1; }
DOMAIN="${1:-}"; EMAIL="${2:-}"
[[ "$DOMAIN" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ && "$EMAIL" == ?*@?*.?* ]] || { sed -n 3p "$0"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$HERE")"
APP=/opt/forthpos-demo; ENV_FILE=/etc/forthpos-demo.env
SITE=/etc/nginx/sites-available/forthpos-demo.conf; LINK=/etc/nginx/sites-enabled/forthpos-demo.conf
CERT=/etc/letsencrypt/live/$DOMAIN/fullchain.pem
[ -f "$ROOT/frontend/dist/index.html" ] || { echo "Build the website first (see README.md)"; exit 1; }
if [ -e "$SITE" ] && ! grep -q "server_name $DOMAIN;" "$SITE"; then echo "The demo is already installed for another domain: see $SITE"; exit 1; fi
if [ ! -e /etc/systemd/system/forthpos-demo.service ] && ss -ltnH 'sport = :8090' | grep -q .; then echo "Port 8090 is already used by another program"; exit 1; fi

echo "=== Programs"
need=(); for p in nginx rsync curl openssl python3-venv; do dpkg -s "$p" &>/dev/null || need+=("$p"); done
[ ${#need[@]} -eq 0 ] || { apt-get update; apt-get install -y "${need[@]}"; }
command -v certbot >/dev/null || { snap install --classic certbot; ln -sfn /snap/bin/certbot /usr/local/bin/certbot; }

echo "=== Demo"
id forthpos &>/dev/null || useradd --system --home-dir /var/lib/forthpos-demo --shell /usr/sbin/nologin forthpos
install -d -m 755 "$APP" "$APP/backend" "$APP/dist"
rsync -a --delete --chown=root:root --chmod=D755,F644 --exclude '.venv*' --exclude demo-data --exclude '.env*' --exclude __pycache__ --exclude tests \
      "$ROOT/backend/" "$APP/backend/"
rsync -a --delete --chown=root:root --chmod=D755,F644 "$ROOT/frontend/dist/" "$APP/dist/"
[ -d "$APP/backend/.venv" ] || python3 -m venv "$APP/backend/.venv"
"$APP/backend/.venv/bin/pip" install --quiet -r "$APP/backend/requirements.txt"
if [ ! -f "$ENV_FILE" ]; then
    ( umask 077; cat > "$ENV_FILE" <<ENV
ENVIRONMENT=production
COOKIE_SECURE=true
SECRET_KEY=$(openssl rand -hex 48)
CORS_ORIGINS=https://$DOMAIN
PUBLIC_SITE_URL=https://$DOMAIN
HOTEL_TIMEZONE=Asia/Kathmandu
FRONTEND_DIST=$APP/dist
DEMO_DATA_DIR=/var/lib/forthpos-demo
DEMO_PASSWORD=Demo-$(openssl rand -hex 4)
ENV
    )
fi
install -m 644 "$HERE"/forthpos-demo.service "$HERE"/forthpos-demo-daily.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable forthpos-demo
systemctl restart forthpos-demo
systemctl enable --now forthpos-demo-daily.timer

echo "=== Website address"
mkdir -p /var/www/certbot
OLD=""; [ ! -f "$SITE" ] || { OLD="$(mktemp)"; cp "$SITE" "$OLD"; }
use_site() {   # test before reloading; on a mistake put back what was there, so other websites keep working
    ln -sfn "$SITE" "$LINK"
    if ! nginx -t; then
        if [ -n "$OLD" ]; then cp "$OLD" "$SITE"; else rm -f "$LINK" "$SITE"; fi
        echo "nginx did not accept the new site, so it was not added."; exit 1
    fi
    systemctl reload-or-restart nginx
}
if [ ! -f "$CERT" ]; then
    printf 'server {\n    listen 80;\n    listen [::]:80;\n    server_name %s;\n    location /.well-known/acme-challenge/ { root /var/www/certbot; }\n    location / { return 404; }\n}\n' "$DOMAIN" > "$SITE"
    use_site
    certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" -m "$EMAIL" --agree-tos --non-interactive --deploy-hook "systemctl reload nginx" \
        || { echo "No certificate. Does $DOMAIN point to this server (DNS A record)? Fix that and run this again."; exit 1; }
fi
sed "s/DEMO_DOMAIN/$DOMAIN/g" "$HERE/nginx.conf" > "$SITE"
use_site

echo "=== Check (the first start prepares the sample hotel)"
for _ in $(seq 1 90); do
    if curl -fsS -o /dev/null --max-time 5 --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/api/health" 2>/dev/null; then
        echo; echo "Live:   https://$DOMAIN"; echo "Admin:  https://$DOMAIN/admin   admin@forthpos.demo"; echo "Staff:  https://$DOMAIN/staff   reception@ waiter@ kitchen@ store@ manager@forthpos.demo"
        echo "Password for all: $(sed -n 's/^DEMO_PASSWORD=//p' "$ENV_FILE")"; exit 0
    fi
    sleep 2
done
echo "It does not answer yet. See: journalctl -u forthpos-demo -n 50"; exit 1
