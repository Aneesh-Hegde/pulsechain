from dataclasses import dataclass, field

from .crypto import sha256, merkle_root, merkle_proof, merkle_verify, verify


class Tx:
    __slots__ = ("tid", "patient", "seq", "t_gen", "t_arr", "wu", "truth", "urgent", "vitals",
                 "uncertain", "shard", "t_commit", "sig", "_h", "abnormal")

    def __init__(self, tid, patient, seq, t_gen, vitals, truth=False):
        self.tid, self.patient, self.seq, self.t_gen = tid, patient, seq, t_gen
        self.vitals, self.truth = vitals, truth
        self.t_arr = t_gen
        self.wu, self.urgent, self.uncertain = 0.0, False, False
        self.shard, self.t_commit, self.sig, self._h = None, None, None, None
        self.abnormal = False

    def payload(self):
        return {"p": self.patient, "s": self.seq, "t": round(self.t_gen, 6),
                "v": [None if v != v else round(float(v), 3) for v in self.vitals]}

    @property
    def hash(self):
        if self._h is None:
            self._h = sha256(self.payload())
        return self._h


class DeviceRegistry:
    def __init__(self):
        self.keys, self.last_seq = {}, {}

    def register(self, device, public):
        self.keys[device] = public
        self.last_seq[device] = -1

    def accept(self, device, seq, payload=None, sig=None, check_sig=False):
        if device not in self.keys:
            return "unregistered"
        if seq <= self.last_seq[device]:
            return "replay"
        if check_sig and not verify(self.keys[device], payload, sig):
            return "bad_signature"
        self.last_seq[device] = seq
        return "ok"


@dataclass
class Block:
    height: int
    prev: str
    shard: str
    producer: int
    t_created: float
    tx_hashes: list
    root: str = ""
    hash: str = ""

    def seal(self):
        self.root = merkle_root(self.tx_hashes)
        self.hash = sha256({"h": self.height, "p": self.prev, "s": self.shard, "m": self.producer,
                            "t": round(self.t_created, 6), "r": self.root})
        return self


class LocalChain:
    def __init__(self, shard):
        self.shard, self.blocks = shard, []

    @property
    def tip(self):
        return self.blocks[-1].hash if self.blocks else "0" * 64

    def append(self, producer, t, tx_hashes):
        b = Block(len(self.blocks), self.tip, self.shard, producer, t, list(tx_hashes)).seal()
        self.blocks.append(b)
        return b

    def valid(self):
        prev = "0" * 64
        for i, b in enumerate(self.blocks):
            chk = Block(b.height, b.prev, b.shard, b.producer, b.t_created, b.tx_hashes).seal()
            if b.prev != prev or b.height != i or chk.hash != b.hash or chk.root != b.root:
                return False
            prev = b.hash
        return True


@dataclass
class Anchor:
    t: float
    root: str
    block_refs: list = field(default_factory=list)


class AuditChain:
    def __init__(self):
        self.anchors, self._mark = [], {}

    def anchor(self, t, chains):
        refs = []
        for c in chains:
            start = self._mark.get(c.shard, 0)
            refs += [(c.shard, b.height, b.hash) for b in c.blocks[start:]]
            self._mark[c.shard] = len(c.blocks)
        if not refs:
            return None
        a = Anchor(t, merkle_root([h for _, _, h in refs]), refs)
        self.anchors.append(a)
        return a

    def prove(self, chains, shard, height, tx_hash):
        chain = next(c for c in chains if c.shard == shard)
        blk = chain.blocks[height]
        a = next(a for a in self.anchors if (shard, height, blk.hash) in a.block_refs)
        bi = blk.tx_hashes.index(tx_hash)
        ai = a.block_refs.index((shard, height, blk.hash))
        return (merkle_proof(blk.tx_hashes, bi), blk.root,
                merkle_proof([h for _, _, h in a.block_refs], ai), a.root)

    @staticmethod
    def verify_proof(tx_hash, proof, chains, shard, height, anchor_root):
        tx_proof, blk_root, anc_proof, _ = proof
        blk = next(c for c in chains if c.shard == shard).blocks[height]
        recomputed = Block(blk.height, blk.prev, blk.shard, blk.producer, blk.t_created, blk.tx_hashes).seal()
        return (merkle_verify(tx_hash, tx_proof, blk_root) and recomputed.root == blk_root
                and merkle_verify(recomputed.hash, anc_proof, anchor_root))
