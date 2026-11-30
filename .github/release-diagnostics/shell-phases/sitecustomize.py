"""Startup-only, opt-in import hook; wheel files and CLI entry points stay untouched."""
import importlib.abc
import importlib.machinery
import os
import sys

if os.environ.get('METABROWSER_TTFB_PHASES') == '1':
    class ProbeLoader(importlib.abc.Loader):
        def __init__(self, loader):
            self.loader = loader

        def create_module(self, spec):
            return self.loader.create_module(spec)

        def exec_module(self, module):
            self.loader.exec_module(module)
            import ttfb_probe
            ttfb_probe.install(module)

    class ProbeFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname != 'metabrowser.server':
                return None
            spec = importlib.machinery.PathFinder.find_spec(fullname, path, target)
            if spec is None or spec.loader is None:
                raise ImportError('TTFB diagnostic could not locate the installed server')
            spec.loader = ProbeLoader(spec.loader)
            return spec

    sys.meta_path.insert(0, ProbeFinder())
