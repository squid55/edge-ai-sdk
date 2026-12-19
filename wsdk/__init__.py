"""Wisecon Edge AI SDK prototype: package format, compile service, camera daemon."""
import os

try:
    __version__ = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'VERSION')).read().strip()
except OSError:
    __version__ = '0.0.0+unknown'
