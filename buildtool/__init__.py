"""castleminerZ-nx build orchestration in Python.

The orchestration used to be PowerShell. This package replaces it stage for
stage, and keeps the native and managed tools exactly as they were: cmztool
(C++), the relinker, the AOT preparation tool, the effect compiler and the
audits (C#), and the package core (Rust or C++).

Nothing here parses the STFS package itself; package work goes through cmztool
or the built game host so there is one implementation of that format.

Run it as ``python -m buildtool <command>`` from the repository root, or through
the ``scripts/*.ps1`` shims, which forward their parameters.
"""

__version__ = "1.0.0"
