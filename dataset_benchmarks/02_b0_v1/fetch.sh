#!/usr/bin/env bash
# Download the OpenML datasets of this benchmark into data/.
set -euo pipefail
cd "$(dirname "$0")"
for did in 31 43939 1596; do
  mkdir -p data/$did
  curl -sfL -o data/$did/description.xml https://www.openml.org/api/v1/data/$did
  url=$(grep -o '<oml:parquet_url>[^<]*' data/$did/description.xml | cut -d'>' -f2)
  [ -n "$url" ] && curl -sfL -o data/$did/dataset_$did.pq "$url"
done
