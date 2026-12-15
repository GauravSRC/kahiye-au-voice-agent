"""Local signal checks only. Do not retain any audio or produce reference labels."""

import json
from pathlib import Path

import av
import numpy as np

from kahiye.db import settings


def analyze(path):
    with av.open(str(path)) as container:
        track = container.streams.audio[0]
        rate = track.codec_context.sample_rate
        resampler = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
        samples = np.concatenate(
            [
                x.to_ndarray()
                for frame in container.decode(track)
                for x in resampler.resample(frame)
            ],
            axis=1,
        )
    step = rate // 50
    windows = samples[:, : samples.shape[1] // step * step].reshape(2, -1, step)
    db = 10 * np.log10(np.maximum(np.mean(windows**2, axis=(0, 2)), 1e-12))
    quiet = db < -42
    edges = np.diff(np.r_[0, quiet, 0])
    lengths = (np.flatnonzero(edges == -1) - np.flatnonzero(edges == 1)) / 50
    return dict(
        seconds=round(samples.shape[1] / rate, 2),
        p10_dbfs=round(float(np.percentile(db, 10)), 1),
        p90_dbfs=round(float(np.percentile(db, 90)), 1),
        quiet_pct=round(float(quiet.mean() * 100), 1),
        quiet_runs_500ms=int((lengths >= 0.5).sum()),
        longest_s=float(max(lengths, default=0)),
        near_full_scale_per_million=round(float(np.mean(np.abs(samples) >= 0.999) * 1e6), 2),
        stereo_correlation=round(float(np.corrcoef(samples)[0, 1]), 4),
    )


if __name__ == "__main__":
    data = {
        path.stem: analyze(path) for path in sorted(Path(settings().resource_dir).rglob("*.m4a"))
    }
    folder = Path("artifacts")
    folder.mkdir(exist_ok=True)
    output = json.dumps(data, indent=2)
    (folder / "signal.json").write_text(output)
    print(output)
