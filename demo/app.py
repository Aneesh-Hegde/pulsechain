import os
import sys

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from esim.chain import AuditChain
from esim.config import Config
from esim.metrics import run, timeline
from esim.vitals import VITALS
from demo.live import capture, render

NAMES = {"B0": "REDC (one chain)", "B1": "Sharding only", "P": "PulseChain"}
COLORS = {"REDC (one chain)": "#9aa0a6", "Sharding only": "#e8a33d", "PulseChain": "#2e7d4f"}
VITAL_LABEL = {"rr": "Breathing rate (/min)", "spo2": "Oxygen SpO2 (%)", "sbp": "Systolic BP (mmHg)",
               "hr": "Heart rate (bpm)", "temp": "Temperature (°C)"}

st.set_page_config(page_title="PulseChain demo", layout="wide")


@st.cache_data(show_spinner=False)
def simulate(scenario, validators, patients, seconds, seed, crash, em_frac, faults):
    cfg = Config(scenario=scenario, validators=validators, patients=patients, sim_time=float(seconds),
                 seed=seed, emergency_fraction=em_frac, sensor_fault_rate=faults, anchor_s=10.0,
                 fail_at=seconds * 0.5 if crash else -1.0, fail_fraction=0.34 if crash else 0.0)
    s, sim = run(cfg)
    w = cfg.warmup
    txs = pd.DataFrame([(t.patient, t.t_gen, t.t_commit, t.truth, t.urgent, t.wu, t.shard, *t.vitals)
                        for t in sim.txs],
                       columns=["patient", "t_gen", "t_commit", "truth", "urgent", "wu", "shard", *VITALS])
    txs["latency_ms"] = (txs.t_commit - txs.t_gen) * 1000
    txs = txs[txs.t_gen >= w]
    t, tps, _ = timeline(sim, 1.0)
    shards = pd.DataFrame([(sh.name, sh.kind, len(sh.members), float(np.mean([m.L for m in sh.members])) if sh.members else 0,
                            len(sh.chain.blocks)) for sh in sim.shards],
                          columns=["shard", "kind", "validators", "avg_link_ms", "blocks"])
    proof = None
    chains = [sh.chain for sh in sim.shards]
    em = [sh for sh in sim.shards if sh.kind == "emergency"] or sim.shards
    if sim.audit.anchors:
        anc = sim.audit.anchors[-1]
        refs = [r for r in anc.block_refs if r[0] in {sh.name for sh in em}] or anc.block_refs
        shard, height, _ = refs[len(refs) // 2]
        blk = next(c for c in chains if c.shard == shard).blocks[height]
        h = blk.tx_hashes[0]
        pr = sim.audit.prove(chains, shard, height, h)
        ok = AuditChain.verify_proof(h, pr, chains, shard, height, anc.root)
        fake = "0" * len(h)
        bad = AuditChain.verify_proof(fake, pr, chains, shard, height, anc.root)
        proof = dict(shard=shard, height=height, tx=h, root=anc.root, ok=ok, tampered_ok=bad,
                     n_tx=len(blk.tx_hashes), anchors=len(sim.audit.anchors))
    return dict(summary=s, txs=txs, timeline=pd.DataFrame({"t": t, "tps": tps}), shards=shards, proof=proof,
                chains_valid=all(c.valid() for c in chains), fail_at=cfg.fail_at)


st.title("PulseChain: emergency-aware blockchain for hospital IoT")
st.markdown(
    "Hospital sensors send patients' vital signs to a blockchain so the record can never be altered. "
    "Most readings are routine, but a few mean **a patient is in danger** and must be saved within **150 ms**. "
    "This demo simulates a ward and compares the existing design, **REDC**, where every reading waits in one line, "
    "with **PulseChain**, which spots urgent readings and sends them down a fast lane.")

with st.sidebar:
    st.header("Full comparison settings")
    st.caption("For the 📊 Full comparison tab. The live view has its own settings.")
    patients = st.slider("Patients", 50, 1000, 300, 50, help="Each patient sends one reading per second.")
    validators = st.select_slider("Validators (blockchain nodes)", [10, 25, 50, 100, 150, 200], 100)
    seconds = st.slider("Simulated time (s)", 30, 180, 60, 10)
    em_frac = st.slider("Patients in an emergency at any time (%)", 1, 20, 5) / 100
    faults = st.slider("Faulty sensors (%)", 5, 30, 10, 5) / 100
    crash = st.checkbox("Crash 34% of validators halfway through")
    show_b1 = st.checkbox("Also show 'Sharding only' design")
    seed = st.number_input("Random seed", 1, 100, 1)
    go = st.button("Run simulation", type="primary", width="stretch")

live_tab, full_tab = st.tabs(["▶ Watch it live (small ward)", "📊 Full comparison"])

with live_tab:
    st.markdown(
        "A small ward in **slow motion**. Every dot is one sensor reading. Watch it leave the bed, get an "
        "urgency score at the gateway, and wait in a lane until 2/3 of that lane's validators vote; then it is "
        "sealed into a block (gold flash = new block, gold validator = the one that proposed it). "
        "Both designs see **exactly the same patients and emergencies**.")
    c1, c2, c3, c4, c5 = st.columns(5)
    lp = c1.slider("Patients", 8, 24, 16, 4, key="lp")
    lv = c2.slider("Validators", 12, 40, 20, 4, key="lv")
    le = c3.slider("Emergency rate (%)", 5, 30, 15, 5, key="le") / 100
    ls = c4.number_input("Seed", 1, 100, 8, key="ls")
    lc = c5.checkbox("Crash 34% of validators halfway", key="lc")

    @st.cache_data(show_spinner=False)
    def live_data(lp, lv, le, ls, lc):
        out = []
        for sc, title in (("B0", "REDC (today)"), ("P", "PulseChain")):
            d = capture(sc, lp, lv, 40.0, ls, le, lc)
            d["title"] = title
            d["single"] = sc == "B0"
            d["subtitle"] = ("all readings share one line; every validator votes on every block" if sc == "B0"
                             else "urgent readings take a fast lane run by the fastest validators")
            out.append(d)
        return out

    panels = live_data(lp, lv, le, ls, lc)
    page = render(panels, lp)
    if hasattr(st, "iframe"):
        st.iframe(page, height=700)
    else:
        components.html(page, height=700)
    st.caption("Slow motion: at '10× slower', one simulated second takes ten real seconds. The time shown when an "
               "emergency reading is saved is the real simulated time from sensor to blockchain. PulseChain's few late "
               "readings come from the first seconds of an emergency: the bed turns red before the vitals look "
               "abnormal, so those first dots are still blue (routine) and go to a standard lane.")

with full_tab:
    if go or "res" not in st.session_state:
        scen = ["B0", "B1", "P"] if show_b1 else ["B0", "P"]
        res = {}
        with st.spinner("Simulating the ward…"):
            for sc in scen:
                res[NAMES[sc]] = simulate(sc, validators, patients, seconds, seed, crash, em_frac, faults)
        st.session_state.res = res
    res = st.session_state.res
    pc, redc = res["PulseChain"], res["REDC (one chain)"]

    st.header("The result")
    cols = st.columns(len(res))
    for c, (name, r) in zip(cols, res.items()):
        s = r["summary"]
        em = r["txs"][r["txs"].truth]
        on_time = (em.latency_ms <= 150).mean() if len(em) else float("nan")
        with c:
            st.subheader(name)
            st.metric("Emergency readings saved within 150 ms", f"{on_time:.0%}")
            if name == "PulseChain":
                fl = r["txs"][r["txs"].urgent]
                st.metric("Readings flagged urgent saved within 150 ms", f"{(fl.latency_ms <= 150).mean():.0%}")
            st.metric("Typical emergency wait (median)", f"{em.latency_ms.median():,.0f} ms")
            st.metric("Readings saved per second", f"{s['throughput_tps']:.0f} of {patients}")
            st.metric("Energy per reading", f"{s['energy_per_tx_mj']:.2f} mJ")

    st.caption("PulseChain's misses are mostly readings from the first few seconds of an emergency, before the "
               "vital signs look abnormal, so the gateway cannot flag them yet."
               + (" With the crash switched on, some flagged readings are also late during the few seconds it takes to "
                  "detect the crashed validators and swap in reserves." if pc["fail_at"] > 0 else
                  " Once a reading is flagged urgent it is saved within 150 ms."))

    st.divider()
    st.header("Step 1: a patient goes into an emergency")
    st.markdown(
        "The gateway reads 5 sensors per vital sign, ignores faulty ones, and gives every reading an "
        "**urgency score (Wu)** from 0 to 1 using the hospital NEWS2 early-warning rules. "
        "When the score crosses the **threshold θ = 0.4** (dashed line), the reading is flagged urgent.")
    txs = pc["txs"]
    ep_patients = txs[txs.truth].patient.unique()
    if len(ep_patients):
        pid = st.selectbox("Patient with an emergency episode", sorted(ep_patients)[:30])
        pt = txs[txs.patient == pid].sort_values("t_gen")
        vit = st.radio("Vital sign", list(VITALS), index=3, horizontal=True, format_func=lambda v: VITAL_LABEL[v])
        band = pt[pt.truth]
        shade = alt.Chart(pd.DataFrame({"start": [band.t_gen.min()], "end": [band.t_gen.max()]})).mark_rect(
            opacity=0.15, color="red").encode(x="start:Q", x2="end:Q")
        line = alt.Chart(pt).mark_line(color="#1f4e79").encode(
            x=alt.X("t_gen:Q", title="time (s)"), y=alt.Y(f"{vit}:Q", title=VITAL_LABEL[vit], scale=alt.Scale(zero=False)))
        wu = alt.Chart(pt).mark_line(color="#c0392b").encode(
            x=alt.X("t_gen:Q", title="time (s)"), y=alt.Y("wu:Q", title="urgency score Wu", scale=alt.Scale(domain=[0, 1])))
        thr = alt.Chart(pd.DataFrame({"y": [0.4]})).mark_rule(strokeDash=[6, 4]).encode(y="y:Q")
        a, b = st.columns(2)
        a.altair_chart((shade + line).properties(height=260, title="What the sensors read (red band = emergency)"), width="stretch")
        b.altair_chart((shade + wu + thr).properties(height=260, title="Urgency score given by the gateway"), width="stretch")
        first = band[band.urgent]
        if len(first):
            st.success(f"Emergency started at {band.t_gen.min():.0f} s and was flagged urgent at {first.t_gen.min():.0f} s. "
                       f"Its urgent readings were saved in a median of {first.latency_ms.median():.0f} ms.")

    st.divider()
    st.header("Step 2: where the readings go")
    a, b = st.columns(2)
    with a:
        st.markdown("**REDC:** every reading joins **one line**, and **all** validators must vote on every block.")
        st.dataframe(redc["shards"].round(0).rename(columns={"avg_link_ms": "avg network delay (ms)"}), hide_index=True, width="stretch")
    with b:
        st.markdown("**PulseChain:** validators are split into **shards**. The fastest ones run the "
                    "**emergency** shards with tiny blocks; the rest handle routine data.")
        st.dataframe(pc["shards"].round(0).rename(columns={"avg_link_ms": "avg network delay (ms)"}), hide_index=True, width="stretch")
    kinds = dict(zip(pc["shards"].shard, pc["shards"].kind))
    lanes = txs.shard.map(kinds).value_counts()
    n_em, n_all = int(lanes.get("emergency", 0)), int(lanes.sum())
    a, b = st.columns(2)
    a.metric("PulseChain readings sent to the emergency lane", f"{n_em:,} ({n_em / n_all:.1%})")
    b.metric("PulseChain readings sent to standard lanes", f"{n_all - n_em:,} ({(n_all - n_em) / n_all:.1%})")

    st.divider()
    st.header("Step 3: how fast emergencies are saved")
    st.markdown("Each bar counts emergency readings by how long they took from sensor to blockchain. "
                "Anything right of the red line missed the 150 ms deadline.")
    hcols = st.columns(len(res))
    for c, (name, r) in zip(hcols, res.items()):
        e = r["txs"][r["txs"].truth]
        d = pd.DataFrame({"latency_ms": e.latency_ms.clip(upper=1000)})
        hist = alt.Chart(d).mark_bar(color=COLORS[name]).encode(
            x=alt.X("latency_ms:Q", bin=alt.Bin(step=25, extent=[0, 1025]), title="sensor → blockchain (ms, capped at 1000)"),
            y=alt.Y("count():Q", title="emergency readings"))
        rule = alt.Chart(pd.DataFrame({"x": [150]})).mark_rule(color="red", size=2).encode(x="x:Q")
        c.altair_chart((hist + rule).properties(height=220, title=name), width="stretch")

    st.divider()
    st.header("Step 4: routine data keeps flowing" + (" (even through a crash)" if pc["fail_at"] > 0 else ""))
    st.markdown("Readings saved per second. A flat line at the number of patients means nothing is piling up."
                + (" At the dashed line, a third of the validators crash; PulseChain detects them by missed "
                   "heartbeats and swaps in reserves within a few seconds." if pc["fail_at"] > 0 else ""))
    tl = pd.concat([r["timeline"].assign(design=n) for n, r in res.items()])
    tl = tl[tl.t < seconds - 1]
    ch = alt.Chart(tl).mark_line().encode(
        x=alt.X("t:Q", title="time (s)"), y=alt.Y("tps:Q", title="readings saved / s"),
        color=alt.Color("design:N", scale=alt.Scale(domain=list(res), range=[COLORS[n] for n in res])))
    if pc["fail_at"] > 0:
        ch = ch + alt.Chart(pd.DataFrame({"x": [pc["fail_at"]]})).mark_rule(strokeDash=[6, 4], color="red").encode(x="x:Q")
    st.altair_chart(ch.properties(height=260), width="stretch")

    st.divider()
    st.header("Step 5: the record cannot be changed")
    p = pc["proof"]
    if p:
        st.markdown(
            f"Every 10 s, each shard's latest blocks are summarised into one fingerprint (a Merkle root) and stored on a "
            f"shared **audit chain** ({p['anchors']} so far). Anyone can prove a reading is in the record without "
            "trusting the hospital.")
        a, b = st.columns(2)
        a.code(f"shard {p['shard']}, block {p['height']} ({p['n_tx']} reading{'s' if p['n_tx'] != 1 else ''})\nreading hash  {p['tx'][:32]}…\n"
               f"audit root    {p['root'][:32]}…", language=None)
        with b:
            if p["ok"]:
                st.success("Original reading: proof verified ✔")
            else:
                st.error("Proof failed")
            if not p["tampered_ok"]:
                st.error("Altered reading (fake fingerprint): proof rejected ✘")
            else:
                st.warning("Tampering not detected")
        st.caption(f"All shard chains valid: {pc['chains_valid']}")

    with st.expander("Words used on this page"):
        st.markdown(
            "- **Validator:** a computer that checks and votes on new blocks. A block is saved once 2/3 of its validators agree.\n"
            "- **Shard:** a small group of validators running its own chain, so many groups work in parallel.\n"
            "- **NEWS2:** the UK National Early Warning Score, used in hospitals to rate how abnormal each vital sign is.\n"
            "- **Urgency score Wu:** combines how abnormal the vitals are, how fast they are changing, how many are abnormal "
            "together, and how far they are from this patient's normal.\n"
            "- **REDC:** the earlier design PulseChain improves on. It picks block producers by energy and speed but has "
            "one chain and no notion of urgency.")
