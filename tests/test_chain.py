import pytest

from esim.crypto import DeviceKey, verify, merkle_root, merkle_proof, merkle_verify, sha256
from esim.chain import Tx, DeviceRegistry, LocalChain, AuditChain


def test_signature_detects_tampering():
    k = DeviceKey()
    tx = Tx(0, 3, 0, 1.0, [16, 98, 120, 75, 36.8])
    sig = k.sign(tx.payload())
    assert verify(k.public, tx.payload(), sig)
    tx.vitals[3] = 140
    assert not verify(k.public, tx.payload(), sig)


def test_registry_rejects_unregistered_replay_and_bad_sig():
    reg, k, other = DeviceRegistry(), DeviceKey(), DeviceKey()
    reg.register(1, k.public)
    p = {"x": 1}
    assert reg.accept(9, 0) == "unregistered"
    assert reg.accept(1, 0, p, k.sign(p), check_sig=True) == "ok"
    assert reg.accept(1, 0, p, k.sign(p), check_sig=True) == "replay"
    assert reg.accept(1, 1, p, other.sign(p), check_sig=True) == "bad_signature"
    assert reg.accept(1, 1, p, k.sign(p), check_sig=True) == "ok"


@pytest.mark.parametrize("n", [1, 2, 3, 7, 50])
def test_merkle_proofs(n):
    leaves = [sha256({"i": i}) for i in range(n)]
    root = merkle_root(leaves)
    for i in range(n):
        assert merkle_verify(leaves[i], merkle_proof(leaves, i), root)
    assert not merkle_verify(sha256("fake"), merkle_proof(leaves, 0), root)


def test_chain_links_and_detects_edit():
    c = LocalChain("S1")
    for i in range(5):
        c.append(i, float(i), [sha256({"t": i, "k": k}) for k in range(3)])
    assert c.valid()
    c.blocks[2].tx_hashes[0] = sha256("evil")
    assert not c.valid()


def test_audit_anchor_proof_and_tamper():
    chains = [LocalChain("E1"), LocalChain("S1")]
    txs = {s: [sha256({"s": s, "i": i}) for i in range(10)] for s in ("E1", "S1")}
    for c in chains:
        c.append(0, 0.0, txs[c.shard][:5])
        c.append(1, 0.1, txs[c.shard][5:])
    audit = AuditChain()
    a = audit.anchor(60.0, chains)
    assert len(a.block_refs) == 4
    assert audit.anchor(61.0, chains) is None
    target = txs["S1"][7]
    proof = audit.prove(chains, "S1", 1, target)
    assert AuditChain.verify_proof(target, proof, chains, "S1", 1, a.root)
    chains[1].blocks[1].tx_hashes[2] = sha256("evil")
    assert not AuditChain.verify_proof(target, proof, chains, "S1", 1, a.root)
