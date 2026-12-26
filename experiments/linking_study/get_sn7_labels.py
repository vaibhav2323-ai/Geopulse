"""Download the SpaceNet 7 matched building labels and unusable-data masks (public bucket, no account).
usage: get_sn7_labels.py OUT_DIR"""

import os, re, sys
from concurrent.futures import ThreadPoolExecutor
import requests

BUCKET = "https://spacenet-dataset.s3.amazonaws.com/"
ROOT = "spacenet/SN7_buildings/train/"


def listing(prefix, tag, delimiter=None):
    out, token = [], None
    while True:
        q = {"list-type": "2", "prefix": prefix}
        if delimiter:
            q["delimiter"] = delimiter
        if token:
            q["continuation-token"] = token
        t = requests.get(BUCKET, params=q, timeout=60).text
        out += re.findall(rf"<{tag}>([^<]+)</{tag}>", t)
        m = re.search(r"<NextContinuationToken>([^<]+)", t)
        if not m:
            return out
        token = m.group(1)


def fetch(key, out):
    aoi, sub, name = key.split("/")[3:6]
    p = f"{out}/{'udm' if name.endswith('_UDM.geojson') else 'labels'}/{aoi}/{re.search(r'(20[0-9]{2}_[0-9]{2})', name).group(1)}.geojson"
    if os.path.exists(p):
        return
    os.makedirs(os.path.dirname(p), exist_ok=True)
    r = requests.get(BUCKET + key, timeout=120)
    r.raise_for_status()
    open(p + ".tmp", "wb").write(r.content)
    os.replace(p + ".tmp", p)


if __name__ == "__main__":
    out = sys.argv[1]
    aois = [p for p in listing(ROOT, "Prefix", "/") if p != ROOT]
    with ThreadPoolExecutor(32) as ex:
        keys = [
            k
            for ks in ex.map(
                lambda a: (
                    listing(a + "labels_match/", "Key")
                    + [k for k in listing(a + "labels/", "Key") if k.endswith("_UDM.geojson")]
                ),
                aois,
            )
            for k in ks
            if k.endswith(".geojson")
        ]
        list(ex.map(lambda k: fetch(k, out), keys))
    print(len(aois), "areas", len(keys), "files")
