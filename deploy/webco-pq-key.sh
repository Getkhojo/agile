#!/usr/bin/env bash
# Makes the post-quantum (ML-DSA-65) signing key for webco licence keys, once, next to the Ed25519 key, with the same
# owner and chmod 600. Prints the PUBLIC key: send it to the webco developer (it goes into webco's source; the
# private key never leaves this server). Run on the web server:  sudo bash /var/www/agiletechexpert/deploy/webco-pq-key.sh
set -euo pipefail
SITE_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$SITE_DIR/backend/.env"
PY="$SITE_DIR/backend/venv/bin/python"
[ -x "$PY" ] || PY=python3
ED=$(grep -E '^WEBCO_LICENSE_PRIVATE_KEY_FILE=' "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2- | tr -d '"' || true)
PQ=$(grep -E '^WEBCO_LICENSE_MLDSA_KEY_FILE=' "$ENV_FILE" 2>/dev/null | tail -n 1 | cut -d= -f2- | tr -d '"' || true)
if [ -z "$PQ" ]; then
  [ -n "$ED" ] || { echo "WEBCO_LICENSE_PRIVATE_KEY_FILE is not in $ENV_FILE: set up licence signing first (docs/LICENSES.md)."; exit 1; }
  PQ="$(dirname "$ED")/webco_license_mldsa.pem"
fi
"$PY" - "$PQ" "$ED" <<'PYEOF'
import base64, os, sys
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

pq, ed = Path(sys.argv[1]), Path(sys.argv[2]) if sys.argv[2] else None
if pq.exists():
    key = serialization.load_pem_private_key(pq.read_bytes(), password=None)
    print("The post-quantum key already exists:", pq)
else:
    key = MLDSA65PrivateKey.generate()
    pq.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(pq, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    if ed and ed.exists():
        st = ed.stat()
        os.chown(pq, st.st_uid, st.st_gid)
    print("Made the post-quantum key:", pq, "(chmod 600, same owner as the Ed25519 key)")
pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
print()
print("PUBLIC key (safe to share; it goes into webco: backend/webco/license_mldsa_pubkey.txt):")
print(pub)
PYEOF
