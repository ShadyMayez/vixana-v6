import sys

from backend.compat import use_windows_stand_ins

use_windows_stand_ins()  # before the engines are imported: they need the `resource` module (Unix only)

from .cli import main  # noqa: E402

sys.exit(main())
