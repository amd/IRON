# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tune an application's profile on this NPU.

``python -m iron.tune <application>`` records the application's model's
calls (``tune_calls``; a decoder's are ``iron.lm.calls``) and tunes them
with ``iron.tune.cli.tune``: coded where that gains, searched from there,
and ``profiles/<device>.json`` rewritten with the fastest profile found
that the model's battery (``iron.lm.validate``) holds; review and commit
the change with ``git diff``. Only this entry imports ``iron.lm``.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from iron.common.declare import Profile
from iron.lm.cli import application_model, parse_args
from iron.lm.validate import no_worse, validate

from .autotune import Timed
from .cli import graph_arguments, tune


def tune_parser(name: str, model: Any) -> argparse.ArgumentParser:
    """Return the command line that tunes ``name``'s profile.

    The flags ``model``'s calls follow from (``tune_arguments``), where the
    tune starts and writes, its budget, how each edit is timed, and what it
    holds, locks and records.
    """
    out = argparse.ArgumentParser(
        prog=f"python -m iron.tune {name}", description=f"Tune {name}'s profile"
    )
    if model.profile is None:
        out.error(f"{name} has no profiles directory to tune into")
    model.tune_arguments(out)
    graph_arguments(out, Path(model.profile))
    return out


def main(name: str, model: Any, argv: Sequence[str] | None = None) -> None:
    """Run the command line that tunes ``name``'s profile.

    The calls ``model`` plans (``tune_calls``) tuned by ``iron.tune.cli.tune``
    from its profiles directory (``--profiles``), held by the model's
    battery (``validate``): bit-identical to the profile the tune began
    from, or, where it kept a change held no worse, no worse than it
    (``no_worse``): a decoder's accuracy against its golden, another
    model's outputs against each version's reference.

    Raises:
        NotBitIdentical: The battery holds what the search found neither
            bit-identical nor, where it is held no worse, no worse;
            ``<device>.json`` stays as it was.
    """
    command = tune_parser(name, model)
    args = parse_args(command, argv)

    def record(profile: Profile) -> list[Timed]:
        return model.tune_calls(command, args, profile)

    def battery(origin: Profile, found: Profile) -> dict:
        report = validate(
            model, args.checkpoint, found, origin, config=dict(args.config), exact=False
        )
        return {**report, "no_worse": no_worse(report)}

    tune(args, record, args.profiles, battery)


def cli() -> None:
    """``python -m iron.tune <application>``: tune ``<application>``'s profile.

    Tunes with ``main``, its model found by ``application_model``;
    ``--help`` after ``<application>`` lists the rest of its flags.
    """
    # No -h here: an unresolved --help passes through to main's parser,
    # which knows application's own flags.
    parser = argparse.ArgumentParser(prog="python -m iron.tune", add_help=False)
    parser.add_argument(
        "application",
        help="dotted under iron.applications (e.g. llama, embedding_gemma2); "
        "the model its package exports is tuned",
    )
    args, rest = parser.parse_known_args()
    try:
        model = application_model(args.application)
    except ValueError as e:
        parser.error(str(e))
    main(args.application, model, rest)


if __name__ == "__main__":
    cli()
