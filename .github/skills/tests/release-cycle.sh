#!/usr/bin/env bash
set -euo pipefail

ROOT=$(git rev-parse --show-toplevel)
TEST_ROOT=$(mktemp -d)
trap 'rm -rf -- "${TEST_ROOT}"' EXIT
cp "${ROOT}/buildingblocks_schema.json" "${ROOT}/README.md" "${TEST_ROOT}/"
mkdir "${TEST_ROOT}/examples"
printf '# yaml-language-server: $schema=https://experimental-software.com/buildingblocks_0_1_6.json\nbuildingblocks: "0.1.6"\ncomponents:\n  - type: Input\n    name: Search\n    properties:\n      oldName: true\n' > "${TEST_ROOT}/examples/versioned.yml"
printf '# yaml-language-server: $schema=https://raw.githubusercontent.com/experimental-software/building-blocks-specification/refs/heads/main/buildingblocks_schema.json\nbuildingblocks: "0.1.7-SNAPSHOT"\n' > "${TEST_ROOT}/examples/snapshot.yml"
printf '# yaml-language-server: $schema=https://raw.githubusercontent.com/experimental-software/building-blocks-specification/main/buildingblocks_schema.json\nbuildingblocks: "0.1.7-SNAPSHOT"\n' > "${TEST_ROOT}/examples/draft.yml"

cat > "${TEST_ROOT}/CHANGELOG.md" <<'EOF'
# Changelog

Introduction.

## [Unreleased]

### Added

- First change.

## [0.1.5] - 2026-11-07

### Added

- Older change.
EOF

release() {
  RELEASE_ROOT="${TEST_ROOT}" bash "${ROOT}/.github/skills/release/scripts/release.sh" "$@"
}
change() {
  SCHEMA_CHANGE_ROOT="${TEST_ROOT}" bash "${ROOT}/.github/skills/change-schema/scripts/schema-change.sh" "$@"
}

release -v 0.1.6
grep -Fxq "## [0.1.6] - $(date -u +%F)" "${TEST_ROOT}/CHANGELOG.md"
! grep -Fq '## [Unreleased]' "${TEST_ROOT}/CHANGELOG.md"
grep -Fq 'refs/tags/0.1.6/buildingblocks_schema.json' "${TEST_ROOT}/buildingblocks_schema.json"
grep -Fq 'refs/tags/0.1.6/buildingblocks_schema.json' "${TEST_ROOT}/README.md"
grep -Fxq 'buildingblocks: 0.1.6' "${TEST_ROOT}/README.md"
cp "${TEST_ROOT}/README.md" "${TEST_ROOT}/released-readme.md"

change -c Added "Next change."
change -c Added "Another change."
change -c Fixed -b "Breaking fix."
change -c Changed "Renamed \`oldName\` property to \`newName\` for Input components."
cmp "${TEST_ROOT}/README.md" "${TEST_ROOT}/released-readme.md"
[[ "$(jq -r '."$id"' "${TEST_ROOT}/buildingblocks_schema.json")" == 'https://raw.githubusercontent.com/experimental-software/building-blocks-specification/main/buildingblocks_schema.json' ]]
awk '
  /^## / && !first { if ($0 != "## [Unreleased]") exit 1; first = 1 }
  END { if (!first) exit 1 }
' "${TEST_ROOT}/CHANGELOG.md"
grep -Fxq -- '- Next change.' "${TEST_ROOT}/CHANGELOG.md"
grep -Fxq -- '- Another change.' "${TEST_ROOT}/CHANGELOG.md"
grep -Fxq -- '- **BREAKING:** Breaking fix.' "${TEST_ROOT}/CHANGELOG.md"
grep -Fxq -- '- First change.' "${TEST_ROOT}/CHANGELOG.md"

release -v 0.1.7
grep -Fxq "## [0.1.7] - $(date -u +%F)" "${TEST_ROOT}/CHANGELOG.md"
grep -Fq 'refs/tags/0.1.7/buildingblocks_schema.json' "${TEST_ROOT}/README.md"
grep -Fq 'buildingblocks:' "${TEST_ROOT}/examples/versioned.yml"
grep -Fq '0.1.7' "${TEST_ROOT}/examples/versioned.yml"
grep -Fxq 'buildingblocks: "0.1.7"' "${TEST_ROOT}/examples/snapshot.yml"
grep -Fq 'newName: true' "${TEST_ROOT}/examples/versioned.yml"
! grep -Fq 'oldName:' "${TEST_ROOT}/examples/versioned.yml"
grep -Fq 'refs/tags/0.1.7/buildingblocks_schema.json' "${TEST_ROOT}/examples/versioned.yml"
grep -Fq 'refs/tags/0.1.7/buildingblocks_schema.json' "${TEST_ROOT}/examples/snapshot.yml"
grep -Fq 'refs/tags/0.1.7/buildingblocks_schema.json' "${TEST_ROOT}/examples/draft.yml"
if release -v 0.1.7; then
  echo "ERROR: release without an Unreleased section succeeded" >&2
  exit 1
fi

echo "Release cycle passed"
