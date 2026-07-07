# Minimal by design: this workspace is driven by the ./cb CLI.
# make just points you there and shows the command list.
.DEFAULT_GOAL := help

.PHONY: help
help:
	@printf '\nThis workspace is driven by the \033[36m./cb\033[0m CLI.\n'
	@printf 'Run \033[36m./cb\033[0m with no args for the interactive selector, or a subcommand directly.\n\n'
	@./cb help

%:
	@printf '\nUse \033[36m./cb %s\033[0m (this workspace is driven by ./cb).\n\n' '$@'
	@./cb help
