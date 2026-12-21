#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
stage="$(mktemp -d ./lambda-stage-XXXXXXXX)"
mkdir "$stage/guard"
cp guard/*.py "$stage/guard/"
cp requirements.txt template.yaml "$stage/"
printf 'Staged private function in %s\n' "$stage"
