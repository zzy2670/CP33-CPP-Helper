"""Load the sibling source checkout on volumes without directory junctions."""
from pathlib import Path as _Path

_source = _Path(__file__).resolve().parent.parent / "Gugugaga"
if not (_source / "__main__.py").is_file():
    raise ImportError(f"Qigumi source checkout is missing: {_source}")
__path__ = [str(_source)]
if __spec__ is not None:
    __spec__.submodule_search_locations = __path__
__file__ = str(_source / "__init__.py")
exec(compile(_Path(__file__).read_bytes(), __file__, "exec"), globals())
