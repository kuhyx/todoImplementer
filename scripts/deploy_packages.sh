#!/bin/bash
# The Dart programs of a deploy (scripts/deploy.sh sources this file; it sets no shell options).
# It uses step and QUEUED of deploy.sh, and UNIT_DIR and install_unit of deploy/lib.sh.

# queue_packages: token-ingest.service and nolimit-nightly.service start Dart programs (scripts/token_ingest.sh,
# scripts/nolimit_nightly.sh). They are built beside the deploy and behind the other builds: until they are
# there, the services run the Python versions.
queue_packages() {
	[[ -e "${UNIT_DIR}/token-ingest.service" ]] || return 0 # deploy/install.sh --with-token-ingest puts it there
	install_unit token-ingest.service
	install_unit nolimit-nightly.service
	systemctl --user daemon-reload
	systemctl --user is-active --quiet todoimpl-packages.service && return 0
	systemctl --user reset-failed todoimpl-packages.service 2>/dev/null || true
	step "todoimpl-packages.service builds the Dart programs"
	systemd-run --user --quiet --unit=todoimpl-packages --slice=todoimpl-side.slice \
		--description="todoImplementer: the Dart programs" --setenv=PATH \
		--property=RestartForceExitStatus="$QUEUED" --property=RestartSec=5 --property=StartLimitIntervalSec=0 \
		"${REPO_DIR}/scripts/build_packages.sh" || step "not started: run scripts/build_packages.sh"
}
