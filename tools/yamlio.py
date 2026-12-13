"""One YAML loader for model text: libyaml's C parser when it is installed, else pure Python.

The C loader builds data with the same safe constructors as `yaml.safe_load` and is several
times faster, which matters because the checks and the ERD editor parse every model file on
each run. The two parsers agree on every model file, but not on every text: error wording
differs, libyaml allows deeper nesting, and it accepts a tab after a colon (`a:\\tb`), which
the pure-Python scanner rejects.
"""

import yaml

FAST: bool = bool(yaml.__with_libyaml__)
_LOADER = yaml.CSafeLoader if FAST else yaml.SafeLoader


def load(text: str):
    """Parse one YAML document as `yaml.safe_load` would."""
    return yaml.load(text, Loader=_LOADER)
