"""YouTube resumable protocol. Transport must be injected. No live publishing factory."""

from hashlib import file_digest
from pathlib import Path
import re
from urllib.parse import urlsplit

import httpx

from .grants import API, Unavailable
from .workers import SafeRetry, Unauthorized


class YouTube:
    def __init__(self, root: Path, transport: httpx.MockTransport, chunk_size=8 * 1024 * 1024):
        if not isinstance(transport, httpx.MockTransport):
            raise ValueError("External transfer disabled pending private trials")
        if chunk_size < 262144 or chunk_size % 262144:
            raise ValueError("Use multiples of 256 KiB")
        self.root, self.transport, self.chunk = root.resolve(strict=True), transport, chunk_size

    def request(self, method, url, token, headers=None, **kwargs):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != "www.googleapis.com" or parts.fragment:
            raise ValueError("Unexpected upload origin")
        with httpx.Client(
            transport=self.transport, follow_redirects=False, timeout=30, trust_env=False
        ) as client:
            res = client.request(
                method, url, headers={"Authorization": "Bearer " + token, **(headers or {})}, **kwargs
            )
        if res.status_code == 401:
            raise Unauthorized()
        if res.status_code == 429:
            after = res.headers.get("Retry-After", "60")
            raise SafeRetry(int(after) if after.isdecimal() else 60)
        return res

    def probe(self, row, token, url):
        if not url or not url.startswith("https://www.googleapis.com/upload/youtube/v3/videos?"):
            raise ValueError("Invalid resumable session")
        return self.request(
            "PUT", url, token, {"Content-Length": "0", "Content-Range": f"bytes */{row['size_bytes']}"}
        )

    def lookup(self, row, token, link):
        res = self.probe(row, token, link)
        return res.json()["id"] if res.status_code in (200, 201) else None

    def upload(self, row, token, link, save):
        folder = self.root / str(row["workspace_id"])
        path = folder / row["fingerprint"]
        total = row["size_bytes"]
        if path.resolve() != path or not path.is_file() or path.stat().st_size != total:
            raise Unavailable("Missing render")
        with path.open("rb") as media:
            if file_digest(media, "sha256").hexdigest() != row["fingerprint"]:
                raise Unavailable("Render changed")
            if not link:
                meta = row["metadata"]
                res = self.request(
                    "POST",
                    "https://www.googleapis.com/upload/youtube/v3/videos",
                    token,
                    {"X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(total)},
                    params={
                        "part": "snippet,status",
                        "uploadType": "resumable",
                        "notifySubscribers": "false",
                    },
                    json={
                        "snippet": {"title": meta["title"], "description": meta["description"]},
                        "status": {
                            "privacyStatus": "private",
                            "selfDeclaredMadeForKids": meta["made_for_kids"],
                            "containsSyntheticMedia": meta["synthetic"],
                        },
                    },
                )
                if res.status_code != 200:
                    raise Unavailable("Cannot open upload session")
                link = res.headers["Location"]
                if not link.startswith("https://www.googleapis.com/upload/youtube/v3/videos?"):
                    raise ValueError("Unexpected session URL")
                offset = 0
            else:
                res = self.probe(row, token, link)
                if res.status_code in (200, 201):
                    return res.json()["id"]
                offset = self.offset(res)
            while offset < total:
                media.seek(offset)
                data = media.read(self.chunk)
                end = offset + len(data)
                if not data:
                    raise ValueError("Interrupted media read")
                save(link, offset)
                res = self.request(
                    "PUT",
                    link,
                    token,
                    {"Content-Type": "video/mp4", "Content-Range": f"bytes {offset}-{end - 1}/{total}"},
                    content=data,
                )
                if res.status_code in (200, 201) and end == total:
                    return res.json()["id"]
                new = self.offset(res)
                if not offset < new <= end:
                    raise ValueError("Unexpected upload range")
                offset = new
                if "Retry-After" in res.headers:
                    save(link, offset)
                    raise SafeRetry(int(res.headers["Retry-After"]))
        raise ValueError("Verify upload receipt")

    @staticmethod
    def offset(res):
        if res.status_code != 308:
            raise ValueError("Probe required")
        if "Range" not in res.headers:
            return 0
        match = re.fullmatch(r"bytes=0-(\d+)", res.headers["Range"])
        if not match:
            raise ValueError("Unexpected range")
        return int(match.group(1)) + 1

    def status(self, row, token, remote):
        res = self.request(
            "GET", API + "videos", token, params={"id": remote, "part": "snippet,status,processingDetails"}
        )
        (item,) = res.json()["items"]
        state = item["processingDetails"]["processingStatus"]
        return dict(
            id=item["id"],
            channel=item["snippet"]["channelId"],
            privacy=item["status"]["privacyStatus"],
            processed=state == "succeeded" and item["status"]["uploadStatus"] == "processed",
            failed=state in ("failed", "terminated"),
        )
