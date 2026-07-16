"""Jarvis voice companion: system-tray app that listens for "hey Jarvis",
records the request, and asks the Jarvis bot through the HTTP bridge.

Standalone by design - must not import from the jarvis package, so it can be
packaged as a single exe for other machines.
"""
