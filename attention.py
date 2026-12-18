"""A small transformer encoder for seven-bit codes, implemented with NumPy."""

import numpy as np


def initialize(seed, size=8, length=7, outputs=28):
    rng = np.random.default_rng(seed)

    def weights(n, m):
        return rng.normal(0, n ** -.5, (n, m))

    return {
        "tokens": weights(2 * length, size),
        "qkv": weights(size, 3 * size),
        "out": weights(size, size),
        "ff": weights(size, 2 * size),
        "bias": np.zeros(2 * size),
        "back": weights(2 * size, size),
        "read": weights(length * size, outputs),
        "intercept": np.zeros(outputs),
    }


def norm(x):
    centered = x - x.mean(-1, keepdims=True)
    scale = ((centered ** 2).mean(-1, keepdims=True) + 1e-5) ** -.5
    z = centered * scale

    def backward(g):
        return scale * (g - g.mean(-1, keepdims=True) - z * (g * z).mean(-1, keepdims=True))

    return z, backward


def forward(p, x, heads=2):
    """Pre-norm self attention, residual MLP, then position-sensitive readout."""
    batch, length = x.shape
    d = p["tokens"].shape[1]
    h = d // heads
    ids = 2 * np.arange(length) + (x > 0)
    tokens = p["tokens"][ids]
    a, undo_a = norm(tokens)
    q, k, v = (a @ p["qkv"]).reshape(batch, length, 3, heads, h).transpose(2, 0, 3, 1, 4)
    scores = (q @ k.swapaxes(-1, -2)) / h ** .5
    weights = np.exp(scores - scores.max(-1, keepdims=True))
    weights /= weights.sum(-1, keepdims=True)
    joined = (weights @ v).transpose(0, 2, 1, 3).reshape(batch, length, d)
    mid = tokens + joined @ p["out"]
    b, undo_b = norm(mid)
    hidden = np.maximum(0, b @ p["ff"] + p["bias"])
    flat = (mid + hidden @ p["back"]).reshape(batch, -1)
    logits = flat @ p["read"] + p["intercept"]

    def backward(g):
        grads = {"read": flat.T @ g, "intercept": g.sum(axis=0)}
        tail = (g @ p["read"].T).reshape(batch, length, d)
        grads["back"] = hidden.reshape(-1, 2*d).T @ tail.reshape(-1, d)
        dh = (tail @ p["back"].T) * (hidden > 0)
        grads["ff"] = b.reshape(-1, d).T @ dh.reshape(-1, 2*d)
        grads["bias"] = dh.sum(axis=(0, 1))
        dm = tail + undo_b(dh @ p["ff"].T)
        grads["out"] = joined.reshape(-1, d).T @ dm.reshape(-1, d)
        dj = (dm @ p["out"].T).reshape(batch, length, heads, h).transpose(0, 2, 1, 3)
        dv = weights.swapaxes(-1, -2) @ dj
        dw = dj @ v.swapaxes(-1, -2)
        ds = weights * (dw - (weights * dw).sum(-1, keepdims=True)) / h ** .5
        dq = ds @ k
        dk = ds.swapaxes(-1, -2) @ q
        dqkv = np.stack((dq, dk, dv), axis=3).transpose(0, 2, 3, 1, 4).reshape(-1, 3*d)
        grads["qkv"] = a.reshape(-1, d).T @ dqkv
        dt = dm + undo_a((dqkv @ p["qkv"].T).reshape(batch, length, d))
        grads["tokens"] = np.zeros_like(p["tokens"])
        np.add.at(grads["tokens"], ids, dt)
        return grads

    return logits, backward


def transformer(x, y, seed, steps=300):
    p = initialize(seed)
    m = {key: np.zeros_like(w) for key, w in p.items()}
    v = {key: np.zeros_like(w) for key, w in p.items()}
    for t in range(1, steps + 1):
        logits, backward = forward(p, x)
        grads = backward(-y / (1 + np.exp(np.clip(y * logits, -80, 80))) / y.size)
        for key, g in grads.items():
            m[key] = .9 * m[key] + .1 * g
            v[key] = .999 * v[key] + .001 * g * g
            p[key] -= .01 * (m[key] / (1 - .9 ** t)) / (np.sqrt(v[key] / (1 - .999 ** t)) + 1e-8)
    return lambda inputs: np.where(forward(p, inputs)[0] >= 0, 1., -1.)
