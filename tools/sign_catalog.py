#!/usr/bin/env python3
"""
Signs catalog.json with ECDSA P-256 / SHA-256 and writes catalog.json.sig (base64 DER signature).
The private key (base64 PKCS#8 DER) comes from the CATALOG_SIGNING_KEY environment variable —
a GitHub Actions secret, never stored in the repository. The app holds only the public key.

Usage: CATALOG_SIGNING_KEY=... python3 tools/sign_catalog.py catalog.json
       python3 tools/sign_catalog.py --verify catalog.json
       (checks catalog.json.sig against the app's public key; needs no secret; exit code 0 = valid)
"""
import base64
import json
import os
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

# The public key built into the app (CatalogSignature.PUBLIC_KEY). A signature from any other key
# would be refused by every installed app, so signing with another key stops here instead.
EXPECTED_PUBLIC_KEY = (
    "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEe6K3dkRkT8eWRiQphzXnfrF0wCnvf+PNHtphPCWdO+Yfy2AyaFijeoerrSJzKlbDBI8AhxJCHrRzcKk8qzERbQ=="
)


def verify(path):
    """True when path.sig is a valid signature of path's exact bytes by the key the app trusts."""
    public_key = serialization.load_der_public_key(base64.b64decode(EXPECTED_PUBLIC_KEY))
    try:
        data = open(path, "rb").read()
        signature = base64.b64decode(open(path + ".sig", encoding="ascii").read().strip(), validate=True)
        public_key.verify(signature, data, ec.ECDSA(hashes.SHA256()))
        return True
    except (OSError, ValueError, InvalidSignature):
        return False


def check_catalog(data):
    """Never sign a file the app could not read: it must be a catalog with sources and laws."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except ValueError as e:
        return f"not valid JSON ({e})"
    if not isinstance(doc, dict) or not isinstance(doc.get("version"), int) or doc["version"] <= 0:
        return "no positive version number"
    if not isinstance(doc.get("sources"), list) or not doc["sources"] or not isinstance(doc.get("laws"), list) or not doc["laws"]:
        return "no sources or no laws"
    return None


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--verify":
        ok = verify(sys.argv[2])
        print(f"{sys.argv[2]}.sig: {'valid' if ok else 'missing or not valid'}")
        sys.exit(0 if ok else 1)
    if len(sys.argv) != 2:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(2)
    path = sys.argv[1]
    raw_key = os.environ.get("CATALOG_SIGNING_KEY", "").strip()
    if not raw_key:
        print("ERROR: CATALOG_SIGNING_KEY is not set (add it under Settings → Secrets → Actions)", file=sys.stderr)
        sys.exit(1)
    key = serialization.load_der_private_key(base64.b64decode(raw_key), password=None)
    public_b64 = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    if public_b64 != EXPECTED_PUBLIC_KEY:
        print("ERROR: CATALOG_SIGNING_KEY is not the key the app trusts; nothing was signed.", file=sys.stderr)
        sys.exit(1)
    data = open(path, "rb").read()
    problem = check_catalog(data)
    if problem:
        print(f"ERROR: {path} is {problem}; nothing was signed.", file=sys.stderr)
        sys.exit(1)
    signature = key.sign(data, ec.ECDSA(hashes.SHA256()))
    # Verify with the public half before publishing, so a broken key never ships a bad signature.
    key.public_key().verify(signature, data, ec.ECDSA(hashes.SHA256()))
    tmp = path + ".sig.tmp"
    with open(tmp, "w", encoding="ascii") as f:
        f.write(base64.b64encode(signature).decode() + "\n")
    os.replace(tmp, path + ".sig")
    public = base64.b64encode(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
    print(f"signed {path} ({len(data)} bytes); public key {public}")


if __name__ == "__main__":
    main()
