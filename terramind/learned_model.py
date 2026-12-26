"""Siamese U-Net change model (FC-Siam-diff style, Caye Daudt et al. 2018) for five-band Sentinel-2 pairs.

One encoder with shared weights reads both dates; the decoder receives the *signed* feature differences (after - before) at
every scale, so the direction of change matters: new construction and demolition are not the same signal."""
from __future__ import annotations

import torch
from torch import nn


def _block(i: int, o: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True),
                         nn.Conv2d(o, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))


class SiameseUNet(nn.Module):
    def __init__(self, in_channels: int = 5, width: int = 20, depth: int = 4):
        super().__init__()
        ch = [width * 2 ** i for i in range(depth)]
        self.enc = nn.ModuleList([_block(in_channels if i == 0 else ch[i - 1], c) for i, c in enumerate(ch)])
        self.pool = nn.MaxPool2d(2)
        self.up = nn.ModuleList([nn.ConvTranspose2d(ch[i], ch[i - 1], 2, stride=2) for i in range(depth - 1, 0, -1)])
        self.dec = nn.ModuleList([_block(ch[i - 1] * 2, ch[i - 1]) for i in range(depth - 1, 0, -1)])
        self.drop = nn.Dropout2d(0.15)
        self.head = nn.Conv2d(ch[0], 1, 1)
        self.multiple = 2 ** (depth - 1)

    def encode(self, x):
        feats = []
        for i, block in enumerate(self.enc):
            x = block(self.pool(x) if i else x)
            feats.append(x)
        return feats

    def forward(self, before, after):
        n = before.shape[0]
        feats = self.encode(torch.cat([before, after]))
        diff = [f[n:] - f[:n] for f in feats]
        x = self.drop(diff[-1])
        for up, dec, skip in zip(self.up, self.dec, reversed(diff[:-1])):
            x = dec(torch.cat([up(x), skip], 1))
        return self.head(x)[:, 0]
