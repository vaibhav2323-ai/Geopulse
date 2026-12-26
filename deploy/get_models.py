"""Download a model file once and check it. Files are addressed by their SHA-256, so the source cannot swap them.
usage: get_models.py chat|embed <target file>"""
import hashlib, json, os, sys, urllib.request

MODELS = {
    # Qwen3-4B-Instruct-2507, 4-bit, Apache 2.0
    "chat": ("ai/qwen3", "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597", 2497281120),
    # EmbeddingGemma 300M, 8-bit, Gemma terms of use
    "embed": ("ai/embeddinggemma", "a0f7b4e13c397a6e1b32c2de75b1f65a14c92ec524d5f674d94a4290a1c4969b", 328577056),
}


class NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """The registry redirects to a storage host, which must not get the registry token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        r.headers.pop("Authorization", None)
        return r


def main(kind: str, target: str) -> None:
    repo, sha, size = MODELS[kind]
    if os.path.exists(target) and os.path.getsize(target) == size:
        print(f"{target} is already there", flush=True)
        return
    print(f"Downloading {repo} ({size / 1e9:.1f} GB)", flush=True)
    token = json.load(urllib.request.urlopen(f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull", timeout=60))["token"]
    req = urllib.request.Request(f"https://registry-1.docker.io/v2/{repo}/blobs/sha256:{sha}", headers={"Authorization": f"Bearer {token}"})
    h, part = hashlib.sha256(), target + ".part"
    with urllib.request.build_opener(NoAuthOnRedirect).open(req, timeout=120) as r, open(part, "wb") as f:
        while block := r.read(1 << 20):
            h.update(block)
            f.write(block)
    if h.hexdigest() != sha:
        os.remove(part)
        sys.exit("The downloaded file is damaged (checksum differs). Start again.")
    os.replace(part, target)
    print("Download complete, checksum correct", flush=True)


main(*sys.argv[1:3])
