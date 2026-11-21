"""Admission of hash-bound audio for offline K1 replay."""
from __future__ import annotations

import datetime
import hashlib
import json
import math
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[2]
FIELDS = {"source_class", "source_path", "source_sha256", "pcm_sha256", "capture_device",
          "capture_date", "capture_purpose", "music_over_background_db", "captain_listened"}
CLASSES = {"master_file", "k1_microphone_capture", "other_recording"}

# Actual source and derived PCM identities from the withdrawn BOOM recordings.
QUARANTINED = {
    "019789a569613c21b2b9f73a34e47d2d8254efca9484c1f187f5be0523c9600e",
    "0ee432088935e8c7e527c61607b68cfb678933ef1b5a5f024d6ac9159f2aa957",
    "101b85c902e3ca7b2a53b88cdf942f9557f09bd56d563905844cba81db218145",
    "13c4105c98dd321b64a03ff6ddb36cb16225422ce3e3fbed72c2b7438f1dc6a1",
    "4d71ae42c244fe8abf2b0b8668b06f4e88dd7f412d5db1c48c3665109d845a59",
    "6cbcb620259faec25aa81212068f12faaa522056f9246cd5a9cfe52bbd306f0e",
    "6dca843489b5e632b8a12bef7065e5f8d2ad9ec04a82f3583b4187aaa0c7f982",
    "80dd2dc39f0e11e1c51dac66ffa8e1ea849ee24e6f0d4b8515ed212380071d79",
    "87263eb0f217c553375288e5e55d0f62fd506bb5872c2f6c14fb29a405fbc56b",
    "918a0a4855b032188a933f7d66228e586bae465d881bef5e6f7c2c994acbf33b",
    "a6902f8be882d8e52532ac3f2415126a3e26d55f2c6c2449eb975d0813beefd7",
    "a7f78f600e1a41536c77b9e921a606fb577d0ef0690d961cf2f31d349baf7275",
    "ab6bccbad0b16bf52a0cadcc0834f5073f2a4e68b81ab0a2eea95395a1d23bae",
    "ae03c82db23bc2510ad8fe110f6fed1bc27a6cf48ba68a72ce8d373f1c3fefd8",
    "c712690ca7aedf0275190e7525068ebc38bfa8cc95c5edc761ad7ec47bfc28b2",
    "cc827979f2d339c09678fc40be9280ee18028d94b2bb93ebcf52b0916071b5e5",
    "cca2c6572b29a95aa65c248ab0fd64980834828d2adaca8b5f7af2ce7e124143",
    "dd183af2f79d4bf56dfc390f27ea2bf5f8592a375458c493d260212e4be97255",
    "ea9674cadccd7084c29eb9dcddce4be3b240e1deb714fc38a47d312d421874e4",
    "ee63c27a066944baf28e007ae1fab3480efc9e1a9f5e9fad224ed6a888c81ad3",
    "fa57a606ca0e9a378d180fbbf8b342bc7d13efb9eaa1e88bee846ec365b9e17a",
}
# Only this exact repository-generated smoke control can use the diagnostic exception.
SMOKE_SOURCE = "cc586d9b05defc0f0c095c850948103c81e308c7aa2f396aa6f62af698e3bddb"
SMOKE_PCM = "cdaddc0bfd3f3bbe5796ce58f8de4f59d30bb2dcc5c4b709d93db8c2f7a3a4e4"


class ProvenanceError(ValueError):
    pass


class UnregisteredPCM(ProvenanceError):
    pass


def resolve_path(value):
    return (ROOT / Path(value).expanduser()).resolve()


def read_manifest(manifest):
    if isinstance(manifest, (str, Path)):
        try:
            manifest = json.loads(resolve_path(manifest).read_text())
        except (OSError, ValueError) as exc:
            raise ProvenanceError(f"cannot read audio manifest: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ProvenanceError("audio provenance manifest required")
    missing = FIELDS - manifest.keys()
    unexpected = manifest.keys() - FIELDS - {"k1_unit", "firmware_build"}
    if missing or unexpected:
        raise ProvenanceError(f"audio manifest missing {sorted(missing)}, unexpected {sorted(unexpected)}")
    return dict(manifest)


def _text(record, field):
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ProvenanceError(f"{field} must be nonempty text")
    return value


def validate_input(manifest, *, pcm_sha256):
    """Validate preloaded input against an independently registered source/PCM pair."""
    return _validate(manifest, pcm_sha256, decoded=False)


def _validate(manifest, pcm_sha256, *, decoded):
    """Check source bytes and actual input digest. Only this function assigns qualification."""
    record = read_manifest(manifest)
    cls = _text(record, "source_class")
    if cls not in CLASSES:
        raise ProvenanceError(f"unknown audio source class {cls!r}")
    source = resolve_path(_text(record, "source_path"))
    for field in ("source_sha256", "pcm_sha256"):
        if not re.fullmatch("[0-9a-f]{64}", _text(record, field)):
            raise ProvenanceError(f"{field} must be a SHA-256 digest")
    # Recheck on cache hits too. Replacing a source invalidates its earlier receipt.
    if not source.is_file():
        raise ProvenanceError(f"manifest source file unavailable: {source}")
    with source.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    if h.hexdigest() != record["source_sha256"]:
        raise ProvenanceError("source bytes differ from the audio manifest")
    if pcm_sha256 != record["pcm_sha256"]:
        raise ProvenanceError("input PCM bytes differ from the audio manifest")
    if QUARANTINED.intersection((pcm_sha256, h.hexdigest())):
        raise ProvenanceError("quarantined Titan phone recording; replay refused")
    for field in ("capture_device", "capture_purpose"):
        _text(record, field)
    when = record["capture_date"]
    if when is not None or cls != "master_file":
        try:
            datetime.date.fromisoformat(when)
        except (ValueError, TypeError) as exc:
            raise ProvenanceError("capture_date must be an ISO date") from exc
    if type(record["captain_listened"]) is not bool:
        raise ProvenanceError("captain_listened must be true or false")
    level = record["music_over_background_db"]
    if level is not None and (type(level) not in (int, float) or not math.isfinite(level)):
        raise ProvenanceError("music_over_background_db must be a finite number or null")
    registry = json.loads(Path(__file__).with_name("audio_sources.json").read_text())
    if cls == "master_file":
        registered = registry["masters"].get(record["source_sha256"])
        if registered is None:
            raise ProvenanceError("unregistered digital master source")
        if not decoded and pcm_sha256 not in registered["pcm_sha256"]:
            raise UnregisteredPCM("preloaded PCM has no verified derivation from this master")
    if cls == "k1_microphone_capture":
        for field in ("k1_unit", "firmware_build"):
            _text(record, field)
        if not record["captain_listened"]:
            raise ProvenanceError("K1 capture requires Captain listening confirmation")
        if level is None or level <= 0:
            raise ProvenanceError("K1 capture requires measured music above background")
        attestation = registry["k1_microphone_captures"].get(record["source_sha256"])
        fields = ("capture_device", "capture_date", "capture_purpose", "captain_listened",
                  "music_over_background_db", "k1_unit", "firmware_build")
        if not attestation or any(attestation.get(k) != record[k] for k in fields):
            raise ProvenanceError("K1 capture lacks matching independently recorded capture evidence")
        if not decoded and pcm_sha256 not in attestation["pcm_sha256"]:
            raise UnregisteredPCM("preloaded PCM has no verified derivation from this K1 capture")
    smoke = (h.hexdigest(), pcm_sha256) == (SMOKE_SOURCE, SMOKE_PCM)
    if (smoke and cls != "other_recording") or (cls == "other_recording" and not smoke):
        raise ProvenanceError("recording is not a qualified replay input")
    return {"manifest": record, "qualification": "synthetic_diagnostic" if smoke else "real_music",
            "k1_microphone_evidence": cls == "k1_microphone_capture"}
