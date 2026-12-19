"""Wisecon Edge AI SDK prototype: package format, compile service, camera daemon."""
import os

_HERE = os.path.dirname(os.path.abspath(__file__))
try:
    __version__ = open(os.path.join(_HERE, 'VERSION')).read().strip()
except OSError:
    try:
        from importlib.metadata import version
        __version__ = version('wisecon-edge')
    except Exception:  # noqa
        __version__ = '0.0.0+unknown'
