"""Platform dispatcher for utils.privileges (Windows & macOS)."""

import sys

if sys.platform == "darwin":
    from utils import privileges_mac as _impl
else:
    from utils import privileges_win as _impl

globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})
