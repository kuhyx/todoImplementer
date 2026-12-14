"""Cards as real Claude Code terminal sessions in a detached tmux (DOCS-term.md).

Each card runs kuhy's own `claude` (his zsh wrapper, his settings and hooks) in `tmux -L todoimpl`, session
`ti-<card>`. The board types into it like he does, reads its state from his transcript and a tiny status hook,
and `tmux attach` opens it in a real terminal while it works.
"""
