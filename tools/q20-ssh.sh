#!/usr/bin/env bash
# SSH to a BlackBerry 10 phone as devuser, over the Development Mode USB link.
#
# Needs blackberry-connect running on the PC (it authorizes the key for the session).
# The algorithms are forced on purpose: BB10 ships OpenSSH 6.2, and a modern client that is
# only told "+ssh-rsa" still negotiates ecdh + aes-gcm, which the phone answers by closing.
#
#   Q20_HOST  phone address (default 169.254.0.1)
#   Q20_KEY   private key authorized with blackberry-connect (default ~/.ssh/id_rsa)
set -euo pipefail

exec ssh -o BatchMode=yes -o ConnectTimeout=8 \
  -o HostKeyAlgorithms=ssh-rsa -o PubkeyAcceptedAlgorithms=+ssh-rsa \
  -o KexAlgorithms=diffie-hellman-group14-sha1,diffie-hellman-group1-sha1 \
  -o Ciphers=aes128-ctr,aes128-cbc,3des-cbc -o MACs=hmac-sha1 \
  -i "${Q20_KEY:-$HOME/.ssh/id_rsa}" "devuser@${Q20_HOST:-169.254.0.1}" "$@"
