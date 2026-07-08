# Minimal by design: this workspace is driven by the ./cb CLI.
# make just points you there and shows the command list.
.DEFAULT_GOAL := help

.PHONY: help
help:
	@printf '\nThis workspace is driven by the \033[36m./cb\033[0m CLI.\n'
	@printf 'Run \033[36m./cb\033[0m with no args for the interactive selector, or a subcommand directly.\n\n'
	@./cb help

# The __force prerequisite keeps the catch-all firing for targets that match
# existing files or directories (make cb, make docs, ...), which a bare
# match-anything rule would otherwise report as "up to date".
%: __force
	@printf '\nUse \033[36m./cb %s\033[0m (this workspace is driven by ./cb).\n\n' '$@'
	@./cb help

.PHONY: __force
__force: ;

# Prevent the catch-all from applying when make re-checks this file.
Makefile: ;
