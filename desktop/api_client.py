"""Thin HTTP client for the local VoxNote backend."""
import os
import re
from pathlib import Path

import httpx


class ApiError(Exception):
    pass


class Api:
    def __init__(self, base: str | None = None):
        resolved = base or os.getenv("VOXNOTE_API_URL", "http://127.0.0.1:8000/api/v1")
        self.client = httpx.Client(base_url=resolved, timeout=180)

    def _ok(self, response: httpx.Response) -> httpx.Response:
        if response.status_code >= 400:
            try:
                message = response.json()["error"]["message"]
            except Exception:
                message = response.text[:200]
            raise ApiError(message)
        return response

    def health(self) -> dict:
        return self._ok(self.client.get("/health")).json()

    def meetings(self, query: str = "") -> list[dict]:
        return self._ok(self.client.get("/meetings", params={"q": query})).json()

    def meeting(self, meeting_id: str) -> dict:
        return self._ok(self.client.get(f"/meetings/{meeting_id}")).json()

    def create_meeting(self, title: str, consent: bool, language: str = "hinglish") -> str:
        body = {"title": title, "kind": "meeting", "consent": consent,
                "language": language}
        return self._ok(self.client.post("/meetings", json=body)).json()["meeting_id"]

    def upload(self, meeting_id: str, path: str, channel: str) -> None:
        with open(path, "rb") as handle:
            files = {"file": (Path(path).name, handle, "audio/wav")}
            self._ok(self.client.post(f"/meetings/{meeting_id}/recordings",
                                      files=files, data={"channel": channel}))

    def process(self, meeting_id: str, language: str | None = None) -> None:
        params = {"language": language} if language else None
        self._ok(self.client.post(f"/meetings/{meeting_id}/process", params=params))

    def mom(self, meeting_id: str) -> dict:
        return self._ok(self.client.post(f"/meetings/{meeting_id}/mom")).json()

    def export(self, meeting_id: str, fmt: str) -> tuple[bytes, str]:
        response = self._ok(self.client.get(f"/meetings/{meeting_id}/export",
                                            params={"format": fmt}))
        header = response.headers.get("content-disposition", "")
        match = re.search(r'filename="([^"]+)"', header)
        name = Path(match.group(1)).name if match else f"meeting.{fmt}"
        return response.content, name

    def delete(self, meeting_id: str) -> None:
        self._ok(self.client.delete(f"/meetings/{meeting_id}"))
