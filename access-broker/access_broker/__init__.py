"""The access broker: an MCP server on the host through which the agent in the sandbox asks for
access to what is outside it. See SPEC.md.

Layers, each using only the ones above it in this list:
  rules     what a call and a pattern are, and which calls a pattern covers
  settings  the global and the project's settings file, each with resources and rules, and
            how they merge
  curl      one HTTP call to a resource, with its credentials
  broker    the decision on a request, the requests waiting for the user, the answers
  server    the MCP tools on top of the broker
  service   the broker as the launcher runs it, in a thread: the socket Claude Code connects
            to, the prompts for the launcher and its answers

The launcher imports these:
  panel     frames with a title, drawn on a terminal (the dialog box's and the launcher's
            menus); it uses none of the others, so the launcher loads it at its start
  service   (above)
  box       draws the prompt as a box over claude's screen, and reads the answer's key; it
            uses panel, and broker's question (what of a prompt an answer is about)
The launcher also reads and checks the settings with settings, for its broker menu.
"""
