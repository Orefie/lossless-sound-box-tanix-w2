#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Orefie
# LOSSLESS SOUND BOX — certificat HTTPS de la page web, fait sur la box.
#
# 1. Autorité locale (/etc/lsb/tls/ca.key, ca.crt), créée une fois, valable
#    10 ans. Elle ne peut signer que pour les adresses du réseau local
#    (contrainte de nom) : même volée, sa clé ne servirait pas ailleurs.
#    Chaque téléphone l'installe une fois : http://<box>:9080/
# 2. Certificat de la box (cert.pem, key.pem) pour ses adresses, câble et Wi-Fi,
#    refait quand une nouvelle apparaît ou 30 jours avant l'expiration (825
#    jours). Une adresse déjà couverte le reste, même absente au démarrage.
#
# Lancé avant lsb-api (ExecStartPre) : rien à faire à la main.
set -e
DIR=/etc/lsb/tls
install -d -m 0700 "$DIR"
cd "$DIR"

OLD=$(cat ca.net 2>/dev/null || true)
# toutes les adresses de la box, sauf celle du point d'accès LSB-Setup
ALL=$(ip -4 -o addr show scope global 2>/dev/null \
      | awk '$2 == "eth0" || $2 == "wlan0" { sub("/.*", "", $4); print $4 }' \
      | grep -v '^10\.42\.0\.' || true)
if [ -z "$ALL" ]; then
    echo "lsb-cert : pas encore d'adresse IP, certificat inchangé"
    exit 0
fi
# réseau : celui de l'autorité tant que la box y est encore
NET=
for a in $ALL; do [ "${a%.*}.0" = "$OLD" ] && NET=$OLD; done
[ -n "$NET" ] || { a=$(echo "$ALL" | head -n 1); NET=${a%.*}.0; }
IPS=$(echo "$ALL" | grep "^${NET%.0}\.")

# autorité : refaite seulement si le réseau change (les téléphones la réinstallent)
if [ ! -s ca.key ] || [ ! -s ca.crt ] || [ "$OLD" != "$NET" ]; then
    umask 077
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 \
        -subj "/CN=LOSSLESS SOUND BOX/O=LOSSLESS SOUND BOX" -keyout ca.key -out ca.crt \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "nameConstraints=critical,permitted;IP:$NET/255.255.255.0" 2>/dev/null
    chmod 644 ca.crt
    echo "$NET" > ca.net
    rm -f cert.pem
    echo "lsb-cert : nouvelle autorité pour $NET/24"
fi

HAVE=$(openssl x509 -in cert.pem -noout -ext subjectAltName 2>/dev/null \
       | grep -o 'IP Address:[0-9.]*' | cut -d: -f2 || true)
MISSING=
for a in $IPS; do echo "$HAVE" | grep -qxF "$a" || MISSING=1; done
if [ -z "$MISSING" ] && [ -s cert.pem ] && [ -s key.pem ] \
   && openssl x509 -in cert.pem -noout -checkend $((30 * 86400)) >/dev/null; then
    exit 0
fi
IPS=$(printf '%s\n' $IPS $HAVE | sort -u)
IP=$(echo "$IPS" | head -n 1)

umask 077
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -subj "/CN=$IP" -keyout "$TMP/key.pem" -out "$TMP/req.csr" 2>/dev/null
cat > "$TMP/ext" <<EOF
subjectAltName=$(printf 'IP:%s,' $IPS | sed 's/,$//')
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
EOF
openssl x509 -req -in "$TMP/req.csr" -CA ca.crt -CAkey ca.key \
    -set_serial "0x$(openssl rand -hex 16)" -days 825 -extfile "$TMP/ext" \
    -out "$TMP/cert.pem" 2>/dev/null
mv "$TMP/key.pem" key.pem
mv "$TMP/cert.pem" cert.pem
echo "lsb-cert : certificat fait pour" $IPS
