#!/usr/bin/env bash
# Download the OpenML datasets of this benchmark into data/.
set -euo pipefail
cd "$(dirname "$0")"
for did in 25 1442 463 49 1121 987 1061 40705 4153 35 329 1508 46981 1499 47063 230 46163 434 676 505 1496 40706 40910 46951 40680 1547 1460 43097 40677 46372 46944 45968 41082 46720 46265 405 227 558 46149 43180 46682 1040 42738 45037 310 44224 42493 959 46479 46745 46507 45548 45714 46760 46724 46656 46661 215 47248 46164 42252 46654 42680 45563 46684 47171 1483 43429 46697 43090; do
  mkdir -p data/$did
  curl -sfL -o data/$did/description.xml https://www.openml.org/api/v1/data/$did
  url=$(grep -o '<oml:parquet_url>[^<]*' data/$did/description.xml | cut -d'>' -f2)
  [ -n "$url" ] && curl -sfL -o data/$did/dataset_$did.pq "$url"
done
