# Credit-g formal admission review packet

**Status:** `FORMAL_ADMISSION_REVIEW_REQUIRED`
**Packet digest:** `45d9968fbb3f182285c76025f65704edcdcc08be753e5e728410c5a5dade54e8`
**Physical fit authority:** `0`

This packet is metadata-only. It records a review-ready rights decision and a NOT_ADMITTED contract snapshot; it does not grant dataset access, protected execution, or a fit.

## Dataset identity

OpenML dataset **31**, `credit-g` version 1; task **168757**; target `class`; source order `good,bad`.

## Rights findings

- The UCI metadata page identifies Statlog (German Credit Data), credits Hans Hofmann, and gives DOI 10.24432/C5NC77.
- The UCI metadata page states that the dataset is licensed under Creative Commons Attribution 4.0 International and permits sharing/adaptation with appropriate credit.
- The OpenML dataset-31 metadata record identifies source UCI, reports licence Public, and links its citation and original-data URLs.
- OpenML terms describe CC-BY treatment for OpenML empirical data and metadata and say individual datasets may have their own citation requests.

Required attribution:

- Hans Hofmann, Statlog (German Credit Data), UCI Machine Learning Repository, DOI 10.24432/C5NC77.
- OpenML dataset 31 and OpenML platform citation where the OpenML distribution or metadata is used.

Permitted-use assessment: UCI page supports sharing and adaptation under CC BY 4.0, subject to attribution; exact OpenML distribution rights still require an authority decision because its record says Public.
Redistribution assessment: Not approved by this packet. Resolve whether the exact OpenML distribution may be redistributed or only accessed for the bounded run.

Unresolved decisions:

- Does the owner accept the UCI CC BY 4.0 terms as the governing rights basis for the OpenML dataset-31 distribution?
- Is the proposed local snapshot and protected-worker use compatible with any upstream terms or citation requirements not represented in OpenML metadata?
- Who is the named admission authority, and what durable decision reference will be recorded?

## Exact experiment binding

Plan `30552c61ea0094dcd88cfc6b8b02bb8eb8cb9d22cb313d7a0570b12e7fa36905`; Core comparator; 17 planned coordinates; repeat 0, fold 0; official split `e31270ec6aeeea1f7f0d29aeb3d9f446d2afd93648e3294fb714faf8659b2f83`; root seed 42; derived slot seed 999734655; ROC-AUC maximize; positive class `bad`.

## Admission decision

The admission decision is intentionally absent. The owner or designated rights authority must resolve the OpenML `Public` label versus the UCI CC BY 4.0 record, name the authority, and record a durable decision reference. Until then the existing admission contract remains `NOT_ADMITTED`.

## Source evidence

- `openml_dataset_31_metadata`: https://www.openml.org/api/v1/json/data/31 (retrieved 2026-10-26; SHA-256 `0a42592519aeb3f473eac041a5b65c9054d46cf94665c489386dbe3371348f6a`; metadata_only)
- `openml_terms`: https://www.openml.org/terms (retrieved 2026-10-26; SHA-256 `817a0c03f545f6cbbe5064ba506a848cefb5fc94cfd4f336d0b3162c94590b0b`; platform_terms_and_attribution_guidance)
- `uci_statlog_german_credit_metadata`: https://archive.ics.uci.edu/dataset/144/statlog%2Bgerman%2Bcredit%2Bdata (retrieved 2026-10-26; SHA-256 `0d5823cc10f16e2146b6f45b55148ea02176aa71be20e172964985602bed8011`; metadata_and_license_page_only)

## Bounded admission verification

Procedure `vixana.stage3.b0-credit-g-admission-verification-plan/1`; plan digest `14865e222d4ecae7e6c698c1ea8ea2b882065585742e30be402129bbdd0324b4`; status `NOT_AUTHORIZED_FOR_RETRIEVAL`; explicit owner retrieval authorization is required.
Command template (do not run before authorization): `curl --fail --location --proto '=https' --tlsv1.2 --output <authorized-local-path> https://www.openml.org/data/v1/download/31/credit-g.arff`.
The procedure checks the exact OpenML dataset/task identity, pinned feature schema, positional row identity, and official fold correspondence. It emits hashes, counts, and statuses only and leaves the admission contract NOT_ADMITTED.

No ARFF, Parquet, split, row, or label content was acquired for this packet.
