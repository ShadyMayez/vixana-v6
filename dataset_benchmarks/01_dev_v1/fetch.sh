#!/usr/bin/env bash
# Download the OpenML datasets of this benchmark into data/.
set -euo pipefail
cd "$(dirname "$0")"
for did in 1464 1494 1067 1489 23 188 1497 182 44957 44959 46931 44964 44979 41150; do
  mkdir -p data/$did
  curl -sfL -o data/$did/description.xml https://www.openml.org/api/v1/data/$did
  url=$(grep -o '<oml:parquet_url>[^<]*' data/$did/description.xml | cut -d'>' -f2)
  [ -n "$url" ] && curl -sfL -o data/$did/dataset_$did.pq "$url"
done
