"""Negotiate a real local WebRTC call with a stand-in for HTTP signaling."""

import asyncio
import io
import json
import os
import tempfile
import unittest
import wave
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from PIL import Image

from live import Live
from media import BLOCK, Voice


class LoopbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_h264_voice_data_channel_and_recording(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="loopback-only"))
        self.enterContext(patch("live.Path", return_value=Path(temp) / "test"))
        peer = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        self.addAsyncCleanup(peer.close)
        tracks = {}
        buf = io.BytesIO()
        Image.new("RGB", (640, 360), "green").save(buf, "JPEG")
        speaker = Mock()
        session = Live(buf.getvalue, speaker=speaker, mode="pi", fps=4)
        peer.addTrack(Voice())

        @peer.on("track")
        def receive(track):
            tracks[track.kind] = track

        @peer.on("datachannel")
        def opened(channel):
            @channel.on("message")
            def message(raw):
                if json.loads(raw)["type"] == "session.close":
                    channel.send(json.dumps({"type": "session.closed", "usage": {}}))

            channel.send(
                json.dumps({"type": "session.started", "session": {"model": "local"}})
            )

        async def signal(url, headers, json):
            self.assertIn("H264", json["transport"]["sdp"])
            await peer.setRemoteDescription(
                RTCSessionDescription(sdp=json["transport"]["sdp"], type="offer")
            )
            await peer.setLocalDescription(await peer.createAnswer())
            response = Mock(is_success=True)
            response.json.return_value = {
                "transport": {"sdp": peer.localDescription.sdp}
            }
            return response

        async def verify(call):
            for _ in range(15):
                call.voice.microphone(b"\x00\x25" * (BLOCK // 2))
            frame = await tracks["video"].recv()
            self.assertEqual((frame.width, frame.height), (1280, 720))
            self.assertGreater(frame.to_image().getpixel((60, 60))[1], 80)
            while True:
                audio = await tracks["audio"].recv()
                if any(bytes(audio.planes[0])[: audio.samples * 2]):
                    break
            while not speaker.write.called:
                await asyncio.sleep(0.02)

        async with asyncio.timeout(20):
            with patch("live.httpx.AsyncClient.post", side_effect=signal):
                await session.run(verify)
        self.assertTrue(session.closed.is_set())
        with wave.open(str(session.folder / "narration.wav")) as recording:
            self.assertGreater(recording.getnframes(), 0)
            self.assertEqual(recording.getframerate(), 48000)
