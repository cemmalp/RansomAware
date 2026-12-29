#!/usr/bin/env bash
# Link kontrolü makinesini hazırlar. Sanal makinede, paketin açıldığı klasörde çalıştırılır:
#   sudo bash scripts/link-vm/kur.sh
# Bitince makine kapatılır ve bilgisayarda "hazir" adlı anlık görüntü alınır (bkz. README).
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "sudo ile çalıştırın."; exit 1; }
KAYNAK=$(cd "$(dirname "$0")/../.." && pwd)
HEDEF=/opt/ransomaware
KULLANICI=ransomaware-link

echo ">> Kod kopyalanıyor"
id "$KULLANICI" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$KULLANICI"
systemctl stop ransomaware-link 2>/dev/null || true
rm -rf "$HEDEF"
mkdir -p "$HEDEF"
cp -r "$KAYNAK/src" "$KAYNAK/models" "$KAYNAK/pyproject.toml" "$KAYNAK/README.md" "$HEDEF/"

echo ">> Paketler kuruluyor"
python3 -m venv "$HEDEF/.venv"
"$HEDEF/.venv/bin/pip" install -q -e "$HEDEF[api,tlsh]" || "$HEDEF/.venv/bin/pip" install -q -e "$HEDEF[api]"

echo ">> Servis kuruluyor"
cat > /etc/systemd/system/ransomaware-link.service <<UNIT
[Unit]
Description=RansomAware link iscisi
After=network-online.target
Wants=network-online.target

[Service]
User=$KULLANICI
WorkingDirectory=/var/lib/ransomaware-link
StateDirectory=ransomaware-link
Environment=HOME=/var/lib/ransomaware-link
Environment=RANSOMAWARE_MODEL_PATH=$HEDEF/models/ransomaware.joblib
Environment=RANSOMAWARE_QUARANTINE_DIR=/var/lib/ransomaware-link/karantina
ExecStart=$HEDEF/.venv/bin/python -m ransomaware.links.worker
Restart=on-failure

# İnen dosya hiçbir koşulda çalıştırılamaz ve sistem dosyalarına yazılamaz.
NoExecPaths=/var/lib/ransomaware-link
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
NoNewPrivileges=yes
CapabilityBoundingSet=
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX

# Ev ağına ve bilgisayara erişim yok. İzinliler: makinenin kendisi, bilgisayardan gelen
# istek (10.0.2.2) ve ad çözümleme (10.0.2.3).
IPAddressDeny=10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10 fc00::/7 fe80::/10
IPAddressAllow=localhost 10.0.2.2/32 10.0.2.3/32

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q ransomaware-link
# Masaüstü gerekmez; açılış kısalır.
systemctl set-default -q multi-user.target
systemctl disable -q --now unattended-upgrades apt-daily.timer apt-daily-upgrade.timer snapd.service snapd.socket 2>/dev/null || true

echo ">> Deneniyor"
systemctl restart ransomaware-link
for _ in $(seq 1 30); do
  if curl -fsS -H 'X-RansomAware-Link: 1' http://127.0.0.1:8770/health; then
    echo; echo ">> KURULUM TAMAM"; exit 0
  fi
  sleep 1
done
journalctl -u ransomaware-link -n 30 --no-pager
echo "!! Servis açılmadı"; exit 1
