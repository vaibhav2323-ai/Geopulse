"""Turn the trained PyTorch members into ONNX files for the app, so that the app needs no PyTorch.
usage: export_model.py <folder with cnn_seed*.pt> <threshold> <version name>"""

import glob, hashlib, json, os, sys
import paths  # noqa: E402,F401
import numpy as np
import onnxruntime
import torch
from terramind.learned_change import BANDS, MODEL_DIR
from terramind.learned_model import SiameseUNet

src, threshold, version = sys.argv[1], float(sys.argv[2]), sys.argv[3]
members = []
for f in sorted(glob.glob(f"{src}/cnn_seed*.pt")):
    ck = torch.load(f, weights_only=True)
    net = SiameseUNet(width=ck["width"])
    net.load_state_dict(ck["state"])
    net.eval()
    x = torch.randn(1, len(BANDS), 64, 72)
    out = MODEL_DIR / (os.path.basename(f)[:-3] + ".onnx")
    torch.onnx.export(
        net,
        (x, x + 0.1),
        str(out),
        input_names=["before", "after"],
        output_names=["logit"],
        opset_version=17,
        dynamo=False,
        dynamic_axes={k: {2: "h", 3: "w"} for k in ("before", "after")} | {"logit": {1: "h", 2: "w"}},
    )
    a, b = np.random.default_rng(1).normal(size=(2, 1, len(BANDS), 128, 104)).astype("f4")
    with torch.no_grad():
        ref = net(torch.from_numpy(a), torch.from_numpy(b)).numpy()
    got = onnxruntime.InferenceSession(str(out)).run(None, {"before": a, "after": b})[0]
    assert np.abs(ref - got).max() < 1e-3, "the exported model gives other values"
    members.append(
        dict(
            file=out.name,
            sha256=hashlib.sha256(out.read_bytes()).hexdigest(),
            mean=ck["mean"],
            std=ck["std"],
            seed=ck["seed"],
            step=ck["step"],
            val_f1=ck["val_f1"],
            val_ap=ck["val_ap"],
        )
    )
    print(out.name, out.stat().st_size, "max difference", float(np.abs(ref - got).max()))
(MODEL_DIR / "ensemble.json").write_text(
    json.dumps(dict(version=version, threshold=threshold, bands=BANDS, members=members), indent=1)
)
