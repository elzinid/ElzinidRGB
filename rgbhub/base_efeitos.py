"""Peças comuns aos efeitos."""
import numpy as np


def hsv(h, s=1.0, v=1.0):
    h = np.asarray(h, float)[..., None]
    k = (np.array([5.0, 3.0, 1.0]) + h * 6) % 6
    v = np.broadcast_to(np.asarray(v, float), h.shape[:-1])[..., None]
    s = np.broadcast_to(np.asarray(s, float), h.shape[:-1])[..., None]
    return v - v * s * np.clip(np.minimum(k, 4 - k), 0, 1)
