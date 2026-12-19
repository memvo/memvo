# Checking signatures made by other software

Memvo includes a verifier for SLH-DSA-SHA2-128s, a post-quantum signature from
FIPS 205. It is plain Python with nothing but the standard library, written
for this project, so it works as a second opinion on signatures that other
programs make. Two scripts in [examples/](../examples) show how.

Get them with the source:

```bash
git clone https://github.com/memvo/memvo && cd memvo
pip install memvo
```

Exit codes: 0 valid, 2 not valid, 1 could not be checked.

## A file signed with Minisign 2

[Minisign](https://github.com/jedisct1/minisign) signs files. Version 2 uses
SLH-DSA-SHA2-128s and writes a `.minisig2` file. Here is its own 2.0.1 source
release, checked with the public key from its README:

```text
$ curl -sLO https://github.com/jedisct1/minisign/releases/download/2.0.1/minisign-2.0.1.tar.gz
$ curl -sLO https://github.com/jedisct1/minisign/releases/download/2.0.1/minisign-2.0.1.tar.gz.minisig2
$ python examples/verify_minisign2.py U0ydTozIP3s57PgrY/1q9ZDA1h28+6Yg2Omth5KCXI18cSA/YcLZe3ks minisign-2.0.1.tar.gz
valid: timestamp:1796762708	file:minisign-2.0.1.tar.gz	hashed
```

The text after `valid:` is the trusted comment, which is signed too. What is
signed is the SHA-256 of the file followed by that comment, with the context
string `minisign`.

The older `.minisig` files use Ed25519. Memvo does not check those; use
Minisign for them.

## A transfer on Aptos

Aptos can have accounts with an SLH-DSA-SHA2-128s key
([AIP-137](https://github.com/aptos-foundation/AIPs)). This is a real transfer
on its testnet, signed with such a key:

```text
$ curl -s https://fullnode.testnet.aptoslabs.com/v1/transactions/by_version/863486580 -o tx.json
$ python examples/verify_aptos.py 2 tx.json
valid: 0xb162fcbbcac42a7864bd22791a5419cffa089eb20543380024712b9aa2e8dab2 signed this transfer
```

`2` is the chain id of the testnet. The script rebuilds the signed bytes from
the fields of the transaction, so it does not take the node's word for the
sender, the recipient or the amount.

It reads `0x1::aptos_account::transfer` and nothing else. It checks that the
key in the transaction made the signature; that this key belongs to the
account is checked by the chain, not by the script.

## Your own format

You need the exact bytes that were signed, the 7,856-byte signature and the
32-byte public key:

```python
from memvo.pq import slhdsa

slhdsa.verify(slhdsa.PARAMS["SLH-DSA-SHA2-128s"], message, signature, public_key)
```

Pass `context=b"..."` if the signer uses one. Most failures are a message that
differs in a prefix, a hash or a byte order, not a bad signature.

## How far this goes

Checked on 19 December 2026: the four files of the Minisign 2.0.1 release that
have a `.minisig2` signature, and the one transfer above. Changed data was
refused each time. The verifier is tested against NIST's ACVP vectors. It has
had no outside audit, so use it next to the original tool, not instead of it.

Memvo is not affiliated with Minisign or Aptos. Memvo's own seals use
SLH-DSA-SHAKE-128s: [threat-model.md](threat-model.md).
