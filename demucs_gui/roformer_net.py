"""Inference for the three pinned stereo RoFormer checkpoints.

Time and frequency attention use the trained tensors directly. This avoids
shipping the training framework, optimizer, and an additional audio runtime.
See THIRD_PARTY.md for the network and checkpoint sources.
"""

import numpy as np
import torch
import torch.nn.functional as F

from . import engine


def _mel_indices():
    """Positive supports of 60 Slaney mel filters at 44.1 kHz / FFT 2048."""
    log_step = np.log(6.4) / 27
    max_mel = 15 + np.log(22050 / 1000) / log_step
    mel = np.linspace(0, max_mel, 62)
    hz = np.where(mel < 15, mel * (1000 / 15), 1000 * np.exp((mel - 15) * log_step))
    bins = np.fft.rfftfreq(2048, 1 / 44100)
    active = (hz[:-2, None] < bins) & (bins < hz[2:, None])
    active[0, 0] = active[-1, -1] = True
    return np.nonzero(active)[1], active.sum(axis=1).tolist()


def _normalize(x, gamma):
    return F.normalize(x, dim=-1) * (x.size(-1) ** 0.5) * gamma


def _rotate(x, cos, sin):
    pairs = x.unflatten(-1, (-1, 2))
    rotated = torch.stack((-pairs[..., 1], pairs[..., 0]), dim=-1).flatten(-2)
    return x * cos + rotated * sin


class RoFormer:
    def __init__(self, path, model, device):
        # Files are hash-pinned and only the tensor state dictionary is loaded.
        self.weights = torch.load(path, map_location=device, weights_only=True)
        self.hop = 512 if model == "roformer_6s" else 441
        self.window = torch.hann_window(2048, device=device)
        self.mel = model == "mel_roformer"
        if self.mel:
            indices, widths = _mel_indices()
            self.indices = torch.tensor(indices, device=device)
            # Each FFT bin is covered once or twice. Gather both contributors
            # in a fixed order, duplicating the sole contributor at the edges.
            _, first = np.unique(indices, return_index=True)
            _, reverse = np.unique(indices[::-1], return_index=True)
            self.first = torch.tensor(first, device=device)
            self.last = torch.tensor(len(indices) - 1 - reverse, device=device)
        else:
            widths = [2] * 24 + [4] * 12 + [12] * 8 + [24] * 8 + [48] * 8 + [128, 129]
        self.widths = [4 * width for width in widths]  # stereo × real/imaginary

    def _linear(self, x, name):
        return F.linear(x, self.weights[name + ".weight"], self.weights.get(name + ".bias"))

    def _transform(self, x, name):
        """One attention block over the middle axis of [batch, sequence, dim]."""
        attention = name + ".layers.0.0"
        y = _normalize(x, self.weights[attention + ".norm.gamma"])
        qkv = self._linear(y, attention + ".to_qkv").unflatten(-1, (3, 8, 64))
        query, key, value = qkv.permute(2, 0, 3, 1, 4)
        freqs = self.weights[attention + ".rotary_embed.freqs"]
        angles = torch.outer(torch.arange(x.size(1), device=x.device, dtype=freqs.dtype), freqs)
        phase = angles.repeat_interleave(2, dim=-1)
        cos, sin = phase.cos(), phase.sin()
        attended = F.scaled_dot_product_attention(
            _rotate(query, cos, sin), _rotate(key, cos, sin), value
        )
        gates = self._linear(y, attention + ".to_gates").sigmoid().unsqueeze(-1)
        heads = (attended.transpose(1, 2) * gates).flatten(-2)
        x = x + self._linear(heads, attention + ".to_out.0")
        ff = name + ".layers.0.1.net"
        y = _normalize(x, self.weights[ff + ".0.gamma"])
        x = x + self._linear(F.gelu(self._linear(y, ff + ".1")), ff + ".4")
        if self.mel:
            x = _normalize(x, self.weights[name + ".norm.gamma"])
        return x

    def _mask(self, features, head):
        bands = []
        for index, band in enumerate(features.unbind(1)):
            prefix = f"mask_estimators.{head}.to_freqs.{index}.0"
            mask = self._linear(band, prefix + ".0").tanh()
            mask = self._linear(mask, prefix + ".2")
            if self.mel:
                mask = self._linear(mask.tanh(), prefix + ".4")
            bands.append(F.glu(mask, dim=-1))
        pairs = torch.cat(bands, dim=-1).reshape(len(features), -1, 2, 2)
        mask = torch.view_as_complex(pairs)
        if self.mel:
            mask = (mask[:, self.first] + mask[:, self.last]) * 0.5
        return mask.permute(2, 1, 0)

    @torch.inference_mode()
    def predict(self, stereo, heads, cancelled):
        spectrum = torch.stft(stereo, 2048, hop_length=self.hop, window=self.window, return_complex=True)
        features = torch.view_as_real(spectrum.permute(2, 1, 0))
        if self.mel:
            features = features.index_select(1, self.indices)
        bands = []
        for i, part in enumerate(features.flatten(1).split(self.widths, dim=-1)):
            name = f"band_split.to_features.{i}"
            normalized = _normalize(part, self.weights[name + ".0.gamma"])
            bands.append(self._linear(normalized, name + ".1"))
        x = torch.stack(bands, dim=1)
        for layer in range(12):
            engine._check_cancel(cancelled)
            x = self._transform(x.transpose(0, 1), f"layers.{layer}.0")
            x = self._transform(x.transpose(0, 1), f"layers.{layer}.1")
        if not self.mel:
            x = _normalize(x, self.weights["final_norm.gamma"])
        tracks = []
        for head in heads:
            engine._check_cancel(cancelled)
            masked = spectrum * self._mask(x, head)
            masked[:, 0] = 0
            tracks.append(torch.istft(masked, 2048, hop_length=self.hop,
                                      window=self.window, length=stereo.shape[-1]))
        return torch.stack(tracks)
