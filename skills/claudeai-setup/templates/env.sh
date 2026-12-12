# Connection settings for the local services started by claudeai/run.sh, with
# the same credentials as the CI services in __CI_FILE__. Source it before
# running tests: `. claudeai/env.sh`.
#
# An endpoint is exported only while its service answers, and unset
# otherwise, so tests skip or fall back to their default backend instead of
# hitting a dead port after a partial start or a container resume.
_up() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# EDIT: one block per service; mirror CI's env var names.
if _up __PORT__; then export __URL_VAR__="__URL__"; else unset __URL_VAR__; fi

# EDIT: credentials and paths that setup_<svc>.sh needs before its service is
# up stay unconditional. Delete if there are none.
# export __CRED_VAR__=__VALUE__

unset -f _up
