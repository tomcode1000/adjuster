"""Box through the Sprites connector: the owner's inbox, record and evidence.

The connector allows folder create/list, upload, download, info and search.
It cannot edit, rename or delete, so everything Adjuster writes is a new file:
the folder is an append-only timeline, and Box's sha1 is read back as proof.
"""

from __future__ import annotations

import json
import uuid

from . import gateway

ROOT_NAME = "Adjuster"


class Box:
    def __init__(self, call=None):
        self._call = call or (lambda *a, **k: gateway.call("box", *a, **k))
        self._folders: dict[tuple[str, str], str] = {}

    def ensure_folder(self, name: str, parent: str = "0") -> str:
        key = (parent, name)
        if key in self._folders:
            return self._folders[key]
        try:
            fid = self._call("POST", "/2.0/folders", {"name": name, "parent": {"id": parent}})["id"]
        except gateway.GatewayError as e:
            if e.status != 409:
                raise
            fid = json.loads(e.body)["context_info"]["conflicts"][0]["id"]
        self._folders[key] = fid
        return fid

    def ensure_path(self, *names: str) -> str:
        fid = "0"
        for n in names:
            fid = self.ensure_folder(n, fid)
        return fid

    def list_items(self, folder_id: str) -> list[dict]:
        out, offset = [], 0
        while True:
            r = self._call("GET", f"/2.0/folders/{folder_id}/items"
                                  f"?fields=id,type,name,sha1,size,created_at&limit=200&offset={offset}")
            entries = r.get("entries", [])
            out += entries
            offset += len(entries)
            if not entries or offset >= int(r.get("total_count", 0)):
                return out

    def download(self, file_id: str) -> bytes:
        return self._call("GET", f"/2.0/files/{file_id}/content", raw=True)

    def upload(self, folder_id: str, name: str, data: bytes,
               content_type: str = "text/plain; charset=utf-8") -> dict:
        """Upload a new file; returns {id, name, sha1}. Never overwrites."""
        bd = "adj" + uuid.uuid4().hex
        attrs = json.dumps({"name": name, "parent": {"id": folder_id}})
        body = (f"--{bd}\r\nContent-Disposition: form-data; name=\"attributes\"\r\n\r\n{attrs}\r\n"
                f"--{bd}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{_safe(name)}\"\r\n"
                f"Content-Type: {content_type}\r\n\r\n").encode() + data + f"\r\n--{bd}--\r\n".encode()
        r = self._call("POST", "/upload/files/content", body,
                       headers={"Content-Type": f"multipart/form-data; boundary={bd}"})
        e = r["entries"][0]
        return {"id": e["id"], "name": e["name"], "sha1": e.get("sha1")}

    @staticmethod
    def folder_url(folder_id: str) -> str:
        return f"https://app.box.com/folder/{folder_id}"


def _safe(name: str) -> str:
    return "".join(c for c in name if c not in '"\r\n\\')
