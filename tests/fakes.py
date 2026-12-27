"""An in-memory Box connector that answers like the real one (incl. 409 on duplicate folders)."""

from __future__ import annotations

import hashlib
import json
import re

from adjuster import gateway


class FakeBoxAPI:
    def __init__(self):
        self.n = 100
        self.folders = {"0": {"name": "All Files", "parent": None}}
        self.files: dict[str, dict] = {}
        self.calls: list[tuple[str, str]] = []

    def _id(self) -> str:
        self.n += 1
        return str(self.n)

    def add_file(self, folder: str, name: str, data: bytes) -> str:
        fid = self._id()
        self.files[fid] = {"name": name, "parent": folder, "data": data,
                           "sha1": hashlib.sha1(data).hexdigest()}
        return fid

    def names(self, folder: str) -> list[str]:
        return [f["name"] for f in self.files.values() if f["parent"] == folder]

    def folder_id(self, *path: str) -> str:
        cur = "0"
        for p in path:
            cur = next(k for k, v in self.folders.items() if v["parent"] == cur and v["name"] == p)
        return cur

    def __call__(self, method, path, body=None, raw=False, headers=None, **_):
        self.calls.append((method, path))
        if method == "POST" and path == "/2.0/folders":
            for k, v in self.folders.items():
                if v["parent"] == body["parent"]["id"] and v["name"] == body["name"]:
                    raise gateway.GatewayError(409, json.dumps(
                        {"context_info": {"conflicts": [{"id": k, "type": "folder"}]}}))
            fid = self._id()
            self.folders[fid] = {"name": body["name"], "parent": body["parent"]["id"]}
            return {"id": fid}
        if m := re.fullmatch(r"/2\.0/folders/(\w+)/items\?.*offset=(\d+)", path):
            items = [{"id": k, "type": "file", "name": v["name"], "sha1": v["sha1"]}
                     for k, v in self.files.items() if v["parent"] == m[1]]
            items += [{"id": k, "type": "folder", "name": v["name"]}
                      for k, v in self.folders.items() if v["parent"] == m[1]]
            off = int(m[2])
            return {"entries": items[off:off + 200], "total_count": len(items)}
        if m := re.fullmatch(r"/2\.0/files/(\w+)/content", path):
            return self.files[m[1]]["data"]
        if method == "POST" and path == "/upload/files/content":
            bd = headers["Content-Type"].split("boundary=")[1]
            parts = body.split(f"--{bd}".encode())
            attrs = json.loads(parts[1].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0])
            data = parts[2].split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n", 1)[0]
            if attrs["name"] in self.names(attrs["parent"]["id"]):
                raise gateway.GatewayError(409, "item_name_in_use")
            fid = self.add_file(attrs["parent"]["id"], attrs["name"], data)
            return {"entries": [{"id": fid, "name": attrs["name"], "sha1": self.files[fid]["sha1"]}]}
        raise gateway.GatewayError(403, f"fake: {method} {path} not supported by the Box connector")
