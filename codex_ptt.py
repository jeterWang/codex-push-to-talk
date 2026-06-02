from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import os
import sys
import time
import wave
from pathlib import Path

import httpx
import numpy as np
import sounddevice as sd
from dotenv import load_dotenv


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hold-file", required=True)
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--audio-file", required=True)
    return parser.parse_args()


def getenv_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    return int(value)


def getenv_optional_int(name: str) -> int | None:
    value = os.getenv(name, "").strip()
    if not value:
        return None
    return int(value)


def record_until_release(
    hold_file: Path,
    audio_file: Path,
    sample_rate: int,
    input_device: int | None,
    max_seconds: int,
) -> float:
    frames: list[np.ndarray] = []
    started_at = time.time()

    def callback(indata: np.ndarray, frames_count: int, _time_info: object, status: sd.CallbackFlags) -> None:
        if status:
            print(f"audio status: {status}", file=sys.stderr)
        frames.append(indata.copy())

    with sd.InputStream(
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        device=input_device,
        callback=callback,
    ):
        while hold_file.exists():
            if time.time() - started_at >= max_seconds:
                break
            time.sleep(0.05)

    if not frames:
        raise RuntimeError("No audio captured. Check your microphone device and permissions.")

    audio = np.concatenate(frames, axis=0)
    duration = len(audio) / float(sample_rate)
    audio_file.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(audio_file), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio.tobytes())
    return duration


def transcribe(audio_file: Path, language: str | None, model: str) -> str:
    provider = os.getenv("ASR_PROVIDER", "tencent").strip().lower()
    if provider != "tencent":
        raise RuntimeError(f"Unsupported ASR_PROVIDER: {provider}")
    return transcribe_tencent(audio_file)


def sign_tencent_request(payload: str, secret_key: str, timestamp: int) -> str:
    service = "asr"
    host = "asr.tencentcloudapi.com"
    algorithm = "TC3-HMAC-SHA256"
    date = time.strftime("%Y-%m-%d", time.gmtime(timestamp))
    canonical_headers = f"content-type:application/json; charset=utf-8\nhost:{host}\n"
    signed_headers = "content-type;host"
    hashed_payload = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    canonical_request = "\n".join(
        [
            "POST",
            "/",
            "",
            canonical_headers,
            signed_headers,
            hashed_payload,
        ]
    )
    credential_scope = f"{date}/{service}/tc3_request"
    string_to_sign = "\n".join(
        [
            algorithm,
            str(timestamp),
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )

    def sign(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    secret_date = sign(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = sign(secret_date, service)
    secret_signing = sign(secret_service, "tc3_request")
    signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return (
        f"{algorithm} Credential={{secret_id}}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )


def transcribe_tencent(audio_file: Path) -> str:
    secret_id = os.getenv("TENCENT_SECRET_ID", "").strip()
    secret_key = os.getenv("TENCENT_SECRET_KEY", "").strip()
    if not secret_id or not secret_key:
        raise RuntimeError("TENCENT_SECRET_ID or TENCENT_SECRET_KEY is missing. Put them in .env before running.")

    engine_type = os.getenv("TENCENT_ENGINE_TYPE", "16k_zh").strip()
    voice_format = os.getenv("TENCENT_VOICE_FORMAT", "wav").strip()
    word_info = getenv_int("TENCENT_WORD_INFO", 0)
    filter_dirty = getenv_int("TENCENT_FILTER_DIRTY", 0)
    filter_modal = getenv_int("TENCENT_FILTER_MODAL", 0)
    filter_punc = getenv_int("TENCENT_FILTER_PUNC", 0)
    convert_num_mode = getenv_int("TENCENT_CONVERT_NUM_MODE", 1)

    audio_bytes = audio_file.read_bytes()
    if len(audio_bytes) > 3 * 1024 * 1024:
        raise RuntimeError("Tencent SentenceRecognition requires audio smaller than 3MB.")

    payload_obj = {
        "ProjectId": 0,
        "SubServiceType": 2,
        "EngSerViceType": engine_type,
        "SourceType": 1,
        "VoiceFormat": voice_format,
        "Data": base64.b64encode(audio_bytes).decode("utf-8"),
        "DataLen": len(audio_bytes),
        "WordInfo": word_info,
        "FilterDirty": filter_dirty,
        "FilterModal": filter_modal,
        "FilterPunc": filter_punc,
        "ConvertNumMode": convert_num_mode,
    }
    payload = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
    timestamp = int(time.time())
    authorization = sign_tencent_request(payload, secret_key, timestamp).replace("{secret_id}", secret_id)

    headers = {
        "Authorization": authorization,
        "Content-Type": "application/json; charset=utf-8",
        "Host": "asr.tencentcloudapi.com",
        "X-TC-Action": "SentenceRecognition",
        "X-TC-Version": "2019-06-14",
        "X-TC-Timestamp": str(timestamp),
    }
    response = httpx.post(
        "https://asr.tencentcloudapi.com/",
        headers=headers,
        content=payload.encode("utf-8"),
        timeout=60,
    )
    response.raise_for_status()
    data = response.json()
    body = data.get("Response", data)
    if "Error" in body:
        message = body["Error"].get("Message", "Tencent ASR error")
        code = body["Error"].get("Code", "Unknown")
        raise RuntimeError(f"{code}: {message}")
    result = str(body.get("Result", "")).strip()
    if not result:
        raise RuntimeError("Tencent ASR returned empty text.")
    return result


def write_result(result_file: Path, payload: dict[str, object]) -> None:
    result_file.parent.mkdir(parents=True, exist_ok=True)
    result_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    if "--self-test" in sys.argv:
        print("self-test-ok")
        return 0

    load_dotenv()
    args = parse_args()
    hold_file = Path(args.hold_file)
    result_file = Path(args.result_file)
    audio_file = Path(args.audio_file)

    sample_rate = getenv_int("SAMPLE_RATE", 16000)
    input_device = getenv_optional_int("INPUT_DEVICE")
    max_seconds = getenv_int("MAX_RECORD_SECONDS", 90)
    provider = os.getenv("ASR_PROVIDER", "tencent").strip().lower()

    try:
        duration = record_until_release(
            hold_file=hold_file,
            audio_file=audio_file,
            sample_rate=sample_rate,
            input_device=input_device,
            max_seconds=max_seconds,
        )
        if duration < 0.2:
            raise RuntimeError("Recording too short. Hold the hotkey a little longer.")

        transcript = transcribe(audio_file=audio_file, language=None, model=provider)
        if not transcript:
            raise RuntimeError("Transcription returned empty text.")

        write_result(
            result_file,
            {
                "ok": True,
                "duration_seconds": round(duration, 2),
                "transcript": transcript,
                "audio_file": str(audio_file),
                "provider": provider,
            },
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        write_result(
            result_file,
            {
                "ok": False,
                "error": str(exc),
                "audio_file": str(audio_file),
            },
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
