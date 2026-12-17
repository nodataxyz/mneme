#!/usr/bin/env bash
# Prints the owner whose folder the current one is in (common.sh's owner_of); nothing
# outside owners' folders (~/ops, home, scratch topics, test runs). Read-only.
# Usage: owner.sh
set -euo pipefail

# shellcheck source=common.sh
source "$(dirname "$(readlink -f "$0")")/common.sh"
owner_of "$PWD"
