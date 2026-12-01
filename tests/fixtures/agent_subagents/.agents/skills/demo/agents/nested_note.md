# Nested helper note inside a skill

Real corpora contain `…/skills/<name>/agents/*.md` (helper notes shipped *inside* a
skill). The grandparent directory here is `demo`, not a hidden config directory, so
this must not be treated as a `subagent` target either.
