"""The XGBoost device every NFL fit trains on: env var ``NFL_XGB_DEVICE`` (unset = ``cpu``).

Unset (or ``cpu``) leaves each trainer's params untouched, so shipped fits stay CPU and byte-identical. ``cuda`` (or
``cuda:<n>``) adds ``device`` to the params for exploratory fits on a GPU workstation (LOSO, HPO, refit sweeps). A GPU
``hist`` fit is not bit-identical to the CPU fit, so a booster grown on ``cuda`` is recorded as such on its model card
(``xgb_device``). A droplet has no GPU: leave the variable unset there.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache

ENV_VAR = "NFL_XGB_DEVICE"
_VALID = re.compile(r"^(cpu|cuda(:(0|[1-9]\d*))?)$")


def xgb_device() -> str:
    """The device from ``NFL_XGB_DEVICE``: ``cpu`` when unset or blank.

    Raises:
        ValueError: the value is not ``cpu``, ``cuda`` or ``cuda:<n>``.
    """
    dev = os.environ.get(ENV_VAR, "").strip().lower() or "cpu"
    if not _VALID.match(dev):
        raise ValueError(f"{ENV_VAR}={dev!r}: use cpu, cuda or cuda:<n>")
    return dev


def with_device(params: dict) -> dict:
    """``params`` with the ``NFL_XGB_DEVICE`` device; the same dict, unchanged, on ``cpu``.

    Raises:
        RuntimeError: a ``cuda`` device on an xgboost built without CUDA, or with no GPU visible (xgboost
            would fall back to CPU with only a warning, and the card would record a GPU fit that never ran).
    """
    dev = xgb_device()
    if dev == "cpu":
        return params
    import xgboost as xgb

    if not xgb.build_info().get("USE_CUDA"):
        raise RuntimeError(
            f"{ENV_VAR}={dev} but this xgboost {xgb.__version__} has no CUDA; unset it to train on CPU"
        )
    used = _device_used(dev)
    if used != dev and not (dev == "cuda" and used.startswith("cuda:")):
        # no visible GPU: xgboost trains on cpu; an absent ordinal (cuda:7 on one GPU): it trains on cuda:0
        raise RuntimeError(f"{ENV_VAR}={dev} but xgboost trains on {used} there; unset it or name a visible GPU")
    return {**params, "device": dev}


@lru_cache(maxsize=None)
def _device_used(dev: str) -> str:
    """The device a one-round fit asked for ``dev`` actually ran on, from the trained booster's config."""
    import json
    import warnings

    import numpy as np
    import xgboost as xgb

    dmat = xgb.DMatrix(np.array([[0.0], [1.0]]), label=np.array([0.0, 1.0]))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the fallback warning; the config below is what answers
        booster = xgb.train({"device": dev, "tree_method": "hist"}, dmat, num_boost_round=1)
    return json.loads(booster.save_config())["learner"]["generic_param"]["device"]
