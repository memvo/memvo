"""Check a Minisign 2 signature (.minisig2) with Memvo's own SLH-DSA code.

usage: python verify_minisign2.py PUBLIC_KEY FILE [FILE.minisig2]
"""

import base64
import hashlib
import sys
from pathlib import Path

from memvo.pq import slhdsa

PARAMS = slhdsa.PARAMS["SLH-DSA-SHA2-128s"]
CONTEXT = b"minisign"
COMMENT = "trusted comment: "


def check(public_key: str, file_sha256: bytes, minisig2: str) -> tuple[bool, str]:
    """Returns whether the signature is valid, and the trusted comment it covers."""
    key = base64.b64decode(public_key, validate=True)
    lines = minisig2.splitlines()
    if len(key) != 42 or key[:2] != b"SL":
        raise ValueError("not a Minisign 2 public key")
    if len(lines) < 3 or not lines[2].startswith(COMMENT):
        raise ValueError("not a .minisig2 file")
    sig = base64.b64decode(lines[1], validate=True)
    if sig[:2] != b"SL" or sig[2:10] != key[2:10]:
        raise ValueError("signed with a different key")
    comment = lines[2][len(COMMENT):]
    # Minisign signs the file's SHA-256 followed by the trusted comment.
    return slhdsa.verify(PARAMS, file_sha256 + comment.encode(), sig[10:], key[10:], CONTEXT), comment


def main(args: list[str]) -> int:
    if len(args) not in (2, 3):
        print(__doc__.strip(), file=sys.stderr)
        return 1
    signature = Path(args[2] if len(args) == 3 else args[1] + ".minisig2")
    try:
        digest = hashlib.sha256(Path(args[1]).read_bytes()).digest()
        ok, comment = check(args[0], digest, signature.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"cannot check: {exc}", file=sys.stderr)
        return 1
    print(f"valid: {comment}" if ok else "NOT VALID")
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
