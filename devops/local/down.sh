#!/usr/bin/env bash
# Удаляет локальный стенд целиком (кластер kind вместе с данными PostgreSQL и MinIO).
set -euo pipefail
kind delete cluster --name mp-local
