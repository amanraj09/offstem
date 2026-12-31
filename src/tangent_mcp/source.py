"""Where the commands Tangent prints install it from.

Not the PyPI name: until `tangent-mcp` is published there, anyone could
register it. Once it is, SOURCE becomes "tangent-mcp" and UI_SOURCE
"tangent-mcp[ui]".
"""

SOURCE = "git+https://github.com/amanraj09/tangent"
UI_SOURCE = f"tangent-mcp[ui] @ {SOURCE}"
UI_COMMAND = f"uvx --from '{UI_SOURCE}' tangent ui"
