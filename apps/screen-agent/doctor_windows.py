"""Local preflight. No model requests, no persistent audio or screenshots."""

import asyncio
import io
import json
import os
import tempfile
from pathlib import Path

import sounddevice as sd
from PIL import Image

import herdr_mode
import pi_mode
from media import RATE, SAMPLES, Feed, Voice, decode
from windows_media import synthesize


async def pi_probe(folder):
    await pi_mode.check()
    cmd = pi_mode.executable(pi_mode.pi_command("preflight", folder))
    proc = await asyncio.create_subprocess_exec(
        *cmd, cwd=folder, stdin=-1, stdout=-1, stderr=-1
    )
    try:
        proc.stdin.write(b'{"id":"1","type":"get_state"}\n')
        async with asyncio.timeout(20):
            while line := await proc.stdout.readline():
                msg = json.loads(line)
                if msg.get("id") == "1" and msg.get("success"):
                    print("Pi RPC responded to get_state.")
                    return
            raise RuntimeError("Pi RPC exited before reporting state.")
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            proc.terminate()
        await proc.wait()


async def main():
    feed = Feed()
    try:
        frame = await asyncio.to_thread(feed.grab)
        with Image.open(io.BytesIO(frame)) as img:
            img.load()
            print("Primary display", img.size)
    finally:
        feed.close()
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "speech.wav"
        await asyncio.to_thread(synthesize, path, "Audio check.")
        if not any(decode(path)):
            raise RuntimeError("SAPI produced no audio.")
        print("SAPI speech decoded.")
        voice = Voice()
        settings = dict(samplerate=RATE, channels=1, dtype="int16", blocksize=SAMPLES)
        with (
            sd.RawOutputStream(**settings) as speaker,
            sd.RawInputStream(**settings, callback=voice.microphone),
        ):
            speaker.write(bytes(SAMPLES * 2))
            async with asyncio.timeout(3):
                while voice.blocks.empty():
                    await asyncio.sleep(0.02)
                if (await voice.recv()).samples != SAMPLES:
                    raise RuntimeError("Unexpected input block size.")
        print("Microphone callback and silent speaker write at 48 kHz passed.")
        await pi_probe(Path(d))
    try:
        print(await herdr_mode.check())
    except herdr_mode.HerdrError as exc:
        if exc.code != "not_running":
            raise
        print("Optional herdr server offline. Use just agent herdr for pane mode.")
    for key in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY"):
        print(key, "present" if os.getenv(key, "").strip() else "missing")


if __name__ == "__main__":
    asyncio.run(main())
