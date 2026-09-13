# Evidence record — FND-PARENT-1095

Run: `20260913T142629Z-e475baa`. The same pinned NGINX archive failed under ordinary tar extraction with repeated UID 502/GID 50 ownership restoration errors and exit 2; retrying the same archive with `--no-same-owner` exited 0. The owner reports the equivalent ownership failure and successful no-owner control for the Traefik archive. This is a sandbox/tooling constraint, not evidence of malformed source archives. The final run command-evidence table records the exact archive paths and commands.
