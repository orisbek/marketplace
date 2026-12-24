#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
docker exec -i mpdemo-db-1 psql -X -q -v ON_ERROR_STOP=1 -U mp -d mp < devops/local/fashion.sql
