#!/usr/bin/env bash
set -euo pipefail

pytest
mypy src
