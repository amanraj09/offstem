"""Where the commands Offstem prints install it from.

Not the PyPI name: until `offstem` is published there, anyone could
register it. Once it is, SOURCE becomes "offstem" and UI_SOURCE
"offstem[ui]".
"""

SOURCE = "git+https://github.com/amanraj09/offstem"
UI_SOURCE = f"offstem[ui] @ {SOURCE}"
UI_COMMAND = f"uvx --from '{UI_SOURCE}' offstem ui"
