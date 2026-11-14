"""Entry point of the compiled release build (``packaging/build_release.sh``). Forces release mode: no tracebacks,
no internal paths, ``--debug`` disabled."""

import os
import sys

os.environ["VIXANA_RELEASE"] = "1"

from vixana_cli.cli import main  # noqa: E402 - release mode must be set before the CLI loads

sys.exit(main())
