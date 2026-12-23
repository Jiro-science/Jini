#!/usr/bin/env bash
# Prépare et durcit un VPS neuf pour Jini (ticket #26, ADR-0002, SPEC §12). Debian 13 ou
# Ubuntu 24.04, lancé une fois en root, par le porteur, en suivant deploy/STAGING.md.
#
#   server-setup.sh <identifiant> <clé-publique-ssh>
#   server-setup.sh --close-ssh          (une fois le SSH par Cloudflare Access vérifié)
#
# Ce que fait le script (idempotent : on peut le relancer) :
#   - compte nominatif <identifiant> (sudo, clé SSH) et compte « deploiement » (Docker, clé du
#     workflow, ajoutée plus tard) ; root ne se connecte plus ; aucun mot de passe par SSH ;
#   - sudo journalisé (/var/log/sudo.log), journaux système persistants ;
#   - pare-feu : tout refusé en entrée sauf SSH, que --close-ssh ferme ensuite (le SSH passe
#     alors par le tunnel Cloudflare, aucun port ouvert sur internet) ;
#   - mises à jour de sécurité automatiques ;
#   - Docker (dépôt officiel) et cloudflared (dépôt officiel de Cloudflare) ;
#   - arborescence /opt/jini (deploy/README.md).
# Il ne touche à aucun secret : le .env, le jeton du tunnel et la clé de déploiement sont posés
# à la main par le porteur (deploy/STAGING.md).
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "À lancer en root (sudo)." >&2; exit 1; }
. /etc/os-release
case "$ID" in debian | ubuntu) ;; *) echo "Système non prévu : $ID" >&2; exit 1 ;; esac

log() { printf '[%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$*"; }

if [ "${1:-}" = "--close-ssh" ]; then
  ufw delete allow OpenSSH >/dev/null 2>&1 || true
  ufw reload
  log "Port SSH fermé sur internet : SSH par Cloudflare Access seulement."
  exit 0
fi

[ $# -eq 2 ] || { echo "Usage : $0 <identifiant> <clé-publique-ssh>" >&2; exit 2; }
ADMIN=$1
KEY=$2
[[ "$ADMIN" =~ ^[a-z][a-z0-9-]{1,30}$ ]] || { echo "Identifiant invalide" >&2; exit 2; }
[[ "$KEY" =~ ^(ssh-ed25519|sk-ssh-ed25519@openssh.com|ecdsa-sha2-nistp256)\ [A-Za-z0-9+/=]+ ]] ||
  { echo "Clé publique attendue (ed25519 de préférence)" >&2; exit 2; }

export DEBIAN_FRONTEND=noninteractive
log "Mise à jour du système"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl gnupg ufw unattended-upgrades sudo

log "Comptes : $ADMIN (nominatif, sudo) et deploiement (Docker)"
id "$ADMIN" >/dev/null 2>&1 || adduser --disabled-password --gecos "" "$ADMIN"
usermod -aG sudo "$ADMIN"
install -d -m 700 -o "$ADMIN" -g "$ADMIN" "/home/$ADMIN/.ssh"
grep -qxF "$KEY" "/home/$ADMIN/.ssh/authorized_keys" 2>/dev/null ||
  printf '%s\n' "$KEY" >> "/home/$ADMIN/.ssh/authorized_keys"
chown "$ADMIN:$ADMIN" "/home/$ADMIN/.ssh/authorized_keys"
chmod 600 "/home/$ADMIN/.ssh/authorized_keys"
# Sans mot de passe utilisable, sudo en demanderait un : le porteur en choisit un à la console
# OVH (passwd) avant de fermer la session root.
id deploiement >/dev/null 2>&1 || adduser --disabled-password --gecos "" deploiement
install -d -m 700 -o deploiement -g deploiement /home/deploiement/.ssh

log "SSH : clé seulement, root interdit, comptes nommés"
cat > /etc/ssh/sshd_config.d/10-jini.conf <<CONF
PermitRootLogin no
PasswordAuthentication no
KbdInteractiveAuthentication no
PubkeyAuthentication yes
AllowUsers $ADMIN deploiement
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding no
MaxAuthTries 3
LoginGraceTime 30
CONF
sshd -t
systemctl reload ssh 2>/dev/null || systemctl reload sshd

log "sudo journalisé, journaux persistants"
cat > /etc/sudoers.d/10-jini <<'CONF'
Defaults logfile=/var/log/sudo.log
Defaults log_year, loglinelen=0
CONF
chmod 440 /etc/sudoers.d/10-jini
visudo -cq
install -d /etc/systemd/journald.conf.d
cat > /etc/systemd/journald.conf.d/10-jini.conf <<'CONF'
[Journal]
Storage=persistent
SystemMaxUse=1G
CONF
systemctl restart systemd-journald

log "Pare-feu : tout refusé en entrée, SSH ouvert le temps de l'installation"
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw --force enable

log "Mises à jour de sécurité automatiques"
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
CONF

log "Docker (dépôt officiel)"
install -d -m 755 /etc/apt/keyrings
curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/$ID $VERSION_CODENAME stable" \
  > /etc/apt/sources.list.d/docker.list
log "cloudflared (dépôt officiel de Cloudflare)"
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /etc/apt/keyrings/cloudflare-main.gpg
echo "deb [signed-by=/etc/apt/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
  > /etc/apt/sources.list.d/cloudflared.list
apt-get update -q
apt-get install -yq docker-ce docker-ce-cli containerd.io docker-compose-plugin cloudflared
usermod -aG docker deploiement
# Docker publie ses ports en contournant ufw : Jini ne publie que sur 127.0.0.1 (compose.yaml).
cat > /etc/docker/daemon.json <<'CONF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "20m", "max-file": "5" },
  "no-new-privileges": true
}
CONF
systemctl restart docker

log "Arborescence /opt/jini"
install -d -m 755 -o root -g root /opt/jini
for env in staging production; do
  install -d -m 750 -o deploiement -g deploiement "/opt/jini/$env"
  install -d -m 700 -o deploiement -g deploiement "/opt/jini/$env/backups"
done

log "Terminé. Suite : deploy/STAGING.md, étape « Tunnel »."
