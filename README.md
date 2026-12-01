# Claude Code in a sandbox

Scripts and configuration for running Claude Code (and the desktop app) inside a firejail
sandbox with a restricted network, instead of directly under the user's account.

## Why

Running Claude Code, or any other coding agent, on your computer gives roughly the same level
of access as an SSH login: the agent reads files, runs code and executes commands as you. The
difference is that the other end of this connection is one big corporation and its
infrastructure, and remote control of your agents from a web application is advertised as a
feature.

Given how things go nowadays, a breach is a question of when, not if. Sooner or later something
will be broken, something will leak, and someone may end up with remote code execution on your
computer through this channel, without needing any exploit on the computer itself.

And a typical computer holds a lot worth taking:

1. Secrets: passwords, API tokens, SSH keys.
2. Saved login sessions: email, Google, social networks, bank accounts.
3. Access to the home network: network cameras, printers with cameras, smart home devices and
   many other ways to learn about your life.

Information about your life is not necessarily a threat in itself, but it is the raw material
for scams and social engineering aimed at you, and nowadays everyone should take that into
account.

So the agent here gets only what its work needs: the project directory, the public internet,
and a few explicitly allowed local devices through narrow helpers, while the rest of the home
directory, the local network and the desktop session stay out of its reach.
