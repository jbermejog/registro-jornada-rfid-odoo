#!/bin/bash
# Registro de jornada sin conexión con dispositivo RFID portátil integrado en Odoo
# Trabajo Fin de Estudios del Grado en Ingeniería Informática,
# Universidad Internacional de La Rioja (UNIR).
# Copyright (C) 2026 José Javier Bermejo González
# SPDX-License-Identifier: LGPL-3.0-or-later

# Genera los secretos y los certificados de ensayo. No sobrescribe nada.
# Uso: ./preparar.sh 192.168.1.50     (IP de este equipo en la red local)
set -euo pipefail
cd "$(dirname "$0")"

ip="${1:-}"
if [[ ! "$ip" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
    echo "Uso: $0 IP_LOCAL   (en macOS: ipconfig getifaddr en0)" >&2
    exit 1
fi
if [[ -e secretos ]]; then
    echo "Ya existe secretos/. Muévela o bórrala si quieres generar otros." >&2
    exit 1
fi

# La carpeta solo la abre su dueño. Los ficheros quedan legibles porque
# dentro de cada contenedor los lee un usuario distinto.
mkdir -m 700 secretos
cd secretos
umask 022

openssl rand -hex 32 | tr -d '\n' > postgres_admin
openssl rand -hex 32 | tr -d '\n' > postgres_odoo

# Clave que oculta el UID de las tarjetas, compartida con los dispositivos.
openssl rand -hex 32 | tr -d '\n' > seudonimizacion

# Clave con la que el servidor firma los acuses (ECDSA P-256).
openssl ecparam -name prime256v1 -genkey -noout -out firma_servidor.pem
chmod 644 firma_servidor.pem

# Autoridad de certificación propia. ca.crt es lo que se fija en el dispositivo.
cat > ca.cnf <<EOF
[req]
prompt = no
distinguished_name = dn
x509_extensions = ext
[dn]
CN = CA de ensayo del TFG
[ext]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
EOF
openssl ecparam -name prime256v1 -genkey -noout -out ca.key
openssl req -new -x509 -sha256 -days 730 -key ca.key -config ca.cnf -out ca.crt

# Certificado del servidor, válido para la IP local y para este equipo.
cat > servidor.cnf <<EOF
[req]
prompt = no
distinguished_name = dn
[dn]
CN = $ip
[ext]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = IP:$ip,IP:127.0.0.1,DNS:localhost
EOF
openssl ecparam -name prime256v1 -genkey -noout -out servidor.key
openssl req -new -sha256 -key servidor.key -config servidor.cnf -out servidor.csr
openssl x509 -req -sha256 -days 365 -in servidor.csr -CA ca.crt -CAkey ca.key \
    -CAcreateserial -extfile servidor.cnf -extensions ext -out servidor.crt 2>/dev/null
rm -f ca.cnf servidor.cnf servidor.csr

openssl verify -CAfile ca.crt servidor.crt
echo "Listo. Copia .env.example en .env y arranca con docker compose."
