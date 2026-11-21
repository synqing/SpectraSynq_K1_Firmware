"""Offline input admission, including the historical cache-injection entry point."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools/esp_emulator"
sys.path.insert(0, str(TOOLS))
import audio_provenance as ap
import run


def manifest(path, pcm, cls):
    return {"source_class": cls, "source_path": str(path), "source_sha256": run.sha256_file(path),
            "pcm_sha256": hashlib.sha256(pcm).hexdigest(), "capture_device": "Digital file",
            "capture_date": None, "capture_purpose": "Offline master control, no acoustic background",
            "music_over_background_db": None, "captain_listened": False}


def preload(m, pcm, folder):
    sc = {"assets": {"song": {"kind": "preloaded", "provenance": m}}, "time": {"rate_hz": 12800}}
    return run.load_asset(sc, "song", {"song": (pcm, {"qualification": "real_music"})}, folder)


def test_quarantined_titan_phone_is_rejected_before_execution(tmp_path):
    permitted = Path.home() / ("Workspace_Management/Software/SpectraSynq-PRISM/Kx-Titan/_scratch/"
                                "lightwave_native_20261012/runs/hardware-capture-preflight-20261013T141800Z/permitted")
    phone = permitted / "boom-repeat/received.wav"
    if not phone.is_file():
        pytest.skip("local archived phone recording unavailable")
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(phone), "-ac", "1",
                                   "-ar", "12800", "-f", "s16le", "-t", "0.12", "-"])
    m = dict(manifest(phone, pcm, "other_recording"), capture_device="iPhone 13 Pro (EiP)",
             capture_date="2026-10-13", capture_purpose="Titan timing check",
             music_over_background_db=18.6, captain_listened=True)
    assert m["source_sha256"] == "ae03c82db23bc2510ad8fe110f6fed1bc27a6cf48ba68a72ce8d373f1c3fefd8"
    for cls in ap.CLASSES:
        with pytest.raises(ap.ProvenanceError, match="quarantined"):
            preload(dict(m, source_class=cls), pcm, tmp_path)


def test_clean_master_hash_pair_accepted_and_forged_cache_rejected(tmp_path):
    files = list((Path.home() / "Movies/YT_Saver").glob("*Sevenn*BOOM.mp3"))
    if not files:
        pytest.skip("local BOOM master unavailable")
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "45", "-i", str(files[0]),
                                   "-ac", "1", "-ar", "12800", "-f", "s16le", "-t", "0.12", "-"])
    m = manifest(files[0], pcm, "master_file")
    _, receipt = preload(m, pcm, tmp_path)
    assert receipt["qualification"] == "real_music"
    assert receipt["k1_microphone_evidence"] is False
    forgery = pcm[::-1]
    with pytest.raises(ap.ProvenanceError, match="no verified derivation"):
        preload(manifest(files[0], forgery, "master_file"), forgery, tmp_path)
    with pytest.raises(ap.ProvenanceError, match="input PCM bytes differ"):
        preload(m, forgery, tmp_path)


def test_unknown_sources_cannot_self_certify(tmp_path):
    src = tmp_path / "unknown.wav"
    src.write_bytes(b"unregistered audio")
    pcm = b"1234"
    m = manifest(src, pcm, "master_file")
    with pytest.raises(ap.ProvenanceError, match="unregistered digital master"):
        preload(m, pcm, tmp_path)
    cap = dict(m, source_class="k1_microphone_capture", capture_date="2026-11-21",
               music_over_background_db=18.6, captain_listened=True, k1_unit="test", firmware_build="test")
    for field in ("k1_unit", "firmware_build"):
        with pytest.raises(ap.ProvenanceError, match=field):
            preload({k: v for k, v in cap.items() if k != field}, pcm, tmp_path)
    with pytest.raises(ap.ProvenanceError, match="listening"):
        preload(dict(cap, captain_listened=False), pcm, tmp_path)
    with pytest.raises(ap.ProvenanceError, match="independently recorded"):
        preload(cap, pcm, tmp_path)
    with pytest.raises(ap.ProvenanceError, match="not a qualified"):
        preload(dict(cap, source_class="other_recording"), pcm, tmp_path)
    with pytest.raises(ap.ProvenanceError, match="unknown audio source class"):
        preload(dict(m, source_class="real_music"), pcm, tmp_path)


def test_legacy_labels_and_forged_generated_cache_refused(tmp_path):
    sc = run.load_scenario(TOOLS / "s3_music_regression.json")
    sc["assets"]["zeros"] = {"kind": "concat", "segments": [{"zeros_samples": 39}]}
    pcm, receipt = run.load_asset(sc, "zeros", {}, tmp_path)
    assert pcm == bytes(78) and receipt["k1_microphone_evidence"] is False
    with pytest.raises(ap.ProvenanceError, match="differs from verified"):
        run.load_asset(sc, "zeros", {"zeros": (b"x" * 78, {})}, tmp_path)
    sc["assets"]["zeros"]["qualification"] = "real_music"
    with pytest.raises(ap.ProvenanceError, match="never a qualification"):
        run.load_asset(sc, "zeros", {}, tmp_path)
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps(sc))
    with pytest.raises(run.ScenarioError, match="qualification"):
        run.load_scenario(scenario)
