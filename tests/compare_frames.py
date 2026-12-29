"""Compare browser-decoded PNG and H.264 frames from tests/browser/parity.mjs."""

import json
from pathlib import Path
import cv2
import numpy as np

folder = Path(".tmp/parity")


def compare(a, b):
    assert a.shape == b.shape == (1080, 1920, 3)

    def center(im):
        mask = cv2.inRange(im, (65, 200, 0), (150, 255, 78))
        m = cv2.moments(mask, True)
        assert m["m00"] > 3200
        return np.array([m["m10"], m["m01"]]) / m["m00"]

    def y(im):
        return cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32)

    def g(im):
        return cv2.GaussianBlur(im, (11, 11), 1.5)

    x, z = y(a), y(b)
    u, v = g(x), g(z)
    ssim = (
        (2 * u * v + 6.5025)
        * (2 * (g(x * z) - u * v) + 58.5225)
        / ((u * u + v * v + 6.5025) * (g(x * x) + g(z * z) - u * u - v * v + 58.5225))
    ).mean()
    return dict(
        mae=float(cv2.absdiff(a, b).mean()),
        psnr=cv2.PSNR(a, b),
        ssim=float(ssim),
        center=float(np.linalg.norm(center(a) - center(b))),
        caption=int(np.sum(x[780:966, 500:1420] > 230)),
    )


def check():
    report = json.loads((folder / "qc.json").read_text())
    rows = []
    frames = []
    for t in report["times"]:
        a, b = [cv2.imread(str(folder / f"{name}{t}.png")) for name in ("preview", "export")]
        result = compare(a, b)
        print(t, result)
        rows.append(dict(ms=t, **result))
        strip = cv2.hconcat([cv2.resize(im, (480, 270), interpolation=cv2.INTER_AREA) for im in (a, b)])
        cv2.putText(strip, f"Preview   {t} ms", (12, 24), 0, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
        cv2.putText(strip, "Export", (492, 24), 0, 0.52, (255, 255, 255), 1, cv2.LINE_AA)
        frames.append(strip)
    (folder / "comparison.json").write_text(json.dumps(dict(**report, rows=rows), indent=2))
    cv2.imwrite(str(folder / "pairs.jpg"), cv2.vconcat(frames), [cv2.IMWRITE_JPEG_QUALITY, 93])
    for r in rows:
        assert r["mae"] < 6 and r["psnr"] > 30 and r["ssim"] > 0.95 and r["center"] < 3
        assert (r["caption"] > 400) == (500 <= r["ms"] < 2000)


if __name__ == "__main__":
    check()
