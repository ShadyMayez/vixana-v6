#!/usr/bin/env bash
# Download the OpenML datasets of this benchmark into data/.
set -euo pipefail
cd "$(dirname "$0")"
for did in 181 40981 41164 41143 41158 41144 41145 41156 41168 41146 40900 41169 41166 40685 42733 42734 42570 550 546 216 41540 422 416 42724 42727 42730 201 531 42563 574 43071; do
  mkdir -p data/$did
  curl -sfL -o data/$did/description.xml https://www.openml.org/api/v1/data/$did
  url=$(grep -o '<oml:parquet_url>[^<]*' data/$did/description.xml | cut -d'>' -f2)
  [ -n "$url" ] && curl -sfL -o data/$did/dataset_$did.pq "$url"
done
