import hashlib
import json

from ecdsa import SigningKey, VerifyingKey, NIST256p, BadSignatureError


def sha256(data) -> str:
    if not isinstance(data, (bytes, bytearray)):
        data = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


class DeviceKey:
    def __init__(self, sk: SigningKey = None):
        self.sk = sk or SigningKey.generate(curve=NIST256p)
        self.pk = self.sk.get_verifying_key()

    def sign(self, payload) -> bytes:
        return self.sk.sign(sha256(payload).encode())

    @property
    def public(self) -> bytes:
        return self.pk.to_string()


def verify(public: bytes, payload, sig: bytes) -> bool:
    try:
        return VerifyingKey.from_string(public, curve=NIST256p).verify(sig, sha256(payload).encode())
    except (BadSignatureError, ValueError):
        return False


def _pair(a, b):
    return hashlib.sha256(bytes.fromhex(a) + bytes.fromhex(b)).hexdigest()


def merkle_root(leaves):
    if not leaves:
        return sha256(b"")
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [_pair(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves, index):
    proof, level, i = [], list(leaves), index
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        sib = i ^ 1
        proof.append((level[sib], sib < i))
        level = [_pair(level[k], level[k + 1]) for k in range(0, len(level), 2)]
        i //= 2
    return proof


def merkle_verify(leaf, proof, root):
    h = leaf
    for sib, left in proof:
        h = _pair(sib, h) if left else _pair(h, sib)
    return h == root
