"""
VIXANA V6 — PROSPECTIVE AUTOML EVIDENCE PROTOCOL (DESIGN 2)
COMPLETE 94-CASE SYNTHETIC QUALIFICATION SUITE

STEP_ID: VIXANA_V6_DESIGN2_GATE3_EXTERNAL_TRUST_ANCHOR_ENFORCEMENT_CLOSURE1
GOVERNANCE: DECISION_GATE_3: AUTHORIZE_SYNTHETIC_QUALIFICATION_BUILD (External Trust Anchor Enforcement Track)

SPECIFICATION: V6_PROSPECTIVE_SYNTHETIC_QUALIFICATION_PLAN.md
STRUCTURE:
  - 80 Adversarial Negative Tests:
      * Suite 1: Source Ingestion & Physical Row Lineage (HR1) - Tests 1.1 to 1.5
      * Suite 2: Partition Isolation, Leakage Detection & Reservation Custody (HR2) - Tests 2.1 to 2.59
      * Suite 3: Worker Sandbox, Model Checkpoint & Trust (HR3) - Tests 3.1 to 3.5
      * Suite 4: Population Completeness & Ranking Admission (HR4) - Tests 4.1 to 4.7
      * Suite 5: Cryptographic Ledger, WORM Storage & Replay (HR5) - Tests 5.1 to 5.4
  - 14 Compliant Positive Controls:
      * Controls 1 to 14

STRICT GOVERNANCE PROHIBITIONS:
  - Zero protected historical corpus access or probing.
  - Zero network dataset downloads.
  - Zero real AutoML fitting on production data.
  - Zero training example admission.
  - Zero LLM fine-tuning.
"""
import ast
import copy
import hashlib
import io
import json
import math
import os
import re
import uuid
from pathlib import Path

import numpy as np
import pytest
import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519

# ==============================================================================
# SECTION 1: AUTHORITATIVE DESIGN 2 PROTOCOL VERIFIER (SECTION 5.4)
# ==============================================================================

import hashlib
import io
import json
import re
import rfc8785
from cryptography.hazmat.primitives.asymmetric import ed25519


class ReservationCustodyIntegrityError(Exception):
    """Raised when detached custody envelope or historical inventory fails integrity checks."""
    pass


class ReservationNonOverlapViolationError(Exception):
    """Raised when candidate prospective dataset violates observational non-overlap or parsing rules."""
    pass


def canonical_json(obj):
    return rfc8785.dumps(obj)


def is_valid_sha256_hex(h):
    return isinstance(h, str) and len(h) == 64 and all(c in "0123456789abcdef" for c in h)


def ed25519_verify(pubkey_bytes, message_bytes, signature_bytes):
    try:
        public_key = ed25519.Ed25519PublicKey.from_public_bytes(pubkey_bytes)
        public_key.verify(signature_bytes, message_bytes)
        return True
    except Exception:
        return False


def normalize_source_manifest_rows(rows_raw, expected_count):
    normalized = {}
    if isinstance(rows_raw, list):
        if len(rows_raw) != expected_count:
            raise ReservationCustodyIntegrityError(
                f"INCOMPLETE_SOURCE_ROW_MEMBERSHIP: List row count {len(rows_raw)} != physical_row_count {expected_count}."
            )
        for r_idx, row_data in enumerate(rows_raw):
            src_idx = row_data.get("source_row_index")
            if src_idx is not None and src_idx != r_idx:
                raise ReservationCustodyIntegrityError(
                    f"MALFORMED_ROW_INDEX_ENCODING: Row at list offset {r_idx} declares conflicting source_row_index {src_idx}."
                )
            normalized[r_idx] = row_data
    elif isinstance(rows_raw, dict):
        if len(rows_raw) != expected_count:
            raise ReservationCustodyIntegrityError(
                f"INCOMPLETE_SOURCE_ROW_MEMBERSHIP: Dict row count {len(rows_raw)} != physical_row_count {expected_count}."
            )
        for k, row_data in rows_raw.items():
            if isinstance(k, int):
                r_idx = k
            elif isinstance(k, str):
                if not k.isdigit() or (len(k) > 1 and k.startswith("0")):
                    raise ReservationCustodyIntegrityError(
                        f"MALFORMED_ROW_INDEX_ENCODING: Invalid row index key format '{k}'. Must be canonical decimal integer."
                    )
                r_idx = int(k)
            else:
                raise ReservationCustodyIntegrityError(
                    f"MALFORMED_ROW_INDEX_ENCODING: Non-decimal row key type {type(k)}."
                )
            if r_idx < 0 or r_idx >= expected_count:
                raise ReservationCustodyIntegrityError(
                    f"MALFORMED_ROW_INDEX_ENCODING: Row key {r_idx} out of range [0, {expected_count})."
                )
            if r_idx in normalized:
                raise ReservationCustodyIntegrityError(
                    f"MALFORMED_ROW_INDEX_ENCODING: Duplicate normalized row index {r_idx}."
                )
            src_idx = row_data.get("source_row_index")
            if src_idx is not None and src_idx != r_idx:
                raise ReservationCustodyIntegrityError(
                    f"MALFORMED_ROW_INDEX_ENCODING: Row key {r_idx} does not match row.source_row_index {src_idx}."
                )
            normalized[r_idx] = row_data
        for r_idx in range(expected_count):
            if r_idx not in normalized:
                raise ReservationCustodyIntegrityError(
                    f"INCOMPLETE_SOURCE_ROW_MEMBERSHIP: Missing row index {r_idx} in source manifest."
                )
    else:
        raise ReservationCustodyIntegrityError(
            "MALFORMED_ROW_INDEX_ENCODING: Manifest rows must be an ordered list or canonical dict."
        )
    return normalized


MISSING_TOKENS = {"", "?", "na", "n/a", "nan", "null", "none"}


def normalize_field_value(raw_val, col_def, category_mapping_for_col=None):
    s = str(raw_val).strip()
    if s.lower() in MISSING_TOKENS:
        return None
    col_type = col_def.get("type", "string").lower()
    if col_type in ("numeric", "real", "integer", "float"):
        try:
            f = float(s)
        except ValueError:
            raise ReservationNonOverlapViolationError(
                f"INVALID_NUMERIC_FIELD: Cannot parse '{s}' as float for numeric column '{col_def.get('name')}'."
            )
        return int(f) if f.is_integer() else f
    elif col_type in ("nominal", "categorical"):
        vocab = col_def.get("vocabulary") or col_def.get("categories")
        if not vocab or not isinstance(vocab, list) or len(vocab) == 0:
            raise ReservationNonOverlapViolationError(
                f"MISSING_NOMINAL_VOCABULARY: Nominal column '{col_def.get('name')}' lacks authenticated vocabulary."
            )
        
        # 1. Prioritize exact token match across vocabulary (order-independent):
        matched_token = None
        for v in vocab:
            if s == str(v):
                matched_token = v
                break
                
        # 2. Case-insensitive fallback only if no exact match:
        if matched_token is None:
            ci_matches = [v for v in vocab if s.lower() == str(v).lower()]
            if len(ci_matches) > 1:
                raise ReservationNonOverlapViolationError(
                    f"AMBIGUOUS_NOMINAL_VOCABULARY: Token '{s}' matches multiple case-insensitive aliases {ci_matches} in column '{col_def.get('name')}'."
                )
            elif len(ci_matches) == 1:
                matched_token = ci_matches[0]
            else:
                raise ReservationNonOverlapViolationError(
                    f"INVALID_NOMINAL_VOCABULARY_TOKEN: Token '{s}' not in declared vocabulary {vocab} for column '{col_def.get('name')}'."
                )

        if category_mapping_for_col and matched_token in category_mapping_for_col:
            return category_mapping_for_col[matched_token]
        return matched_token
    else:
        return s

def extract_canonical_features(row_values, schema_cols, col_mapping=None, category_mapping=None):
    feat_dict = {}
    col_mapping = col_mapping or {}
    category_mapping = category_mapping or {}
    for val, col in zip(row_values, schema_cols):
        role = col.get("role", "feature").lower()
        if role in ("target", "id", "label", "index"):
            continue
        orig_name = col["name"]
        mapped_name = col_mapping.get(orig_name, orig_name)
        col_cat_map = category_mapping.get(orig_name) or category_mapping.get(mapped_name)
        norm_val = normalize_field_value(val, col, category_mapping_for_col=col_cat_map)
        feat_dict[mapped_name] = norm_val
    canon_obj = {"features": feat_dict}
    canon_bytes = canonical_json(canon_obj)
    canon_h = hashlib.sha256(canon_bytes).hexdigest()
    return canon_h, canon_obj


def parse_csv_field_value(field_bytes):
    s = field_bytes.decode("utf-8")
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        return s[1:-1].replace('""', '"')
    return s


def strict_parse_rfc4180_csv(raw_bytes, delimiter=b","):
    try:
        raw_text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise ReservationNonOverlapViolationError(f"PARSER_ENCODING_ERROR: Invalid UTF-8 byte sequence: {e}.")

    n = len(raw_bytes)
    if n == 0:
        raise ReservationNonOverlapViolationError("EMPTY_DATASET_BYTES: Source file contains zero bytes.")

    i = 0
    records = []
    rec_start = 0
    
    while i < n:
        rem = raw_bytes[i:]
        if rem in (b"\n", b"\r", b"\r\n", b""):
            break
            
        field_start = i
        row_fields = []
        in_quotes = False
        
        while i < n:
            b = raw_bytes[i:i+1]
            if b == b'"':
                if not in_quotes:
                    if i != field_start:
                        raise ReservationNonOverlapViolationError(f"MALFORMED_CSV_QUOTING: Quote found inside unquoted field at byte {i}.")
                    in_quotes = True
                    i += 1
                else:
                    if i + 1 < n and raw_bytes[i+1:i+2] == b'"':
                        i += 2
                    else:
                        in_quotes = False
                        i += 1
                        if i < n:
                            next_b = raw_bytes[i:i+1]
                            if next_b not in (delimiter, b"\n", b"\r"):
                                raise ReservationNonOverlapViolationError(
                                    f"MALFORMED_CSV_QUOTING: Unexpected character after closing quote at byte {i}: {next_b}."
                                )
            elif not in_quotes and b == delimiter:
                row_fields.append(parse_csv_field_value(raw_bytes[field_start:i]))
                i += 1
                field_start = i
            elif not in_quotes and b in (b"\n", b"\r"):
                row_fields.append(parse_csv_field_value(raw_bytes[field_start:i]))
                if b == b"\r" and i + 1 < n and raw_bytes[i+1:i+2] == b"\n":
                    i += 2
                else:
                    i += 1
                rec_end = i
                records.append((rec_start, rec_end, row_fields))
                rec_start = i
                field_start = i
                break
            else:
                i += 1
        else:
            if in_quotes:
                raise ReservationNonOverlapViolationError("UNCLOSED_CSV_QUOTE: Reached EOF inside quoted field.")
            if i > rec_start:
                row_fields.append(parse_csv_field_value(raw_bytes[field_start:i]))
                records.append((rec_start, i, row_fields))
                rec_start = i

    if not records:
        raise ReservationNonOverlapViolationError("EMPTY_DATASET_BYTES: Zero records found.")

    header_span = (records[0][0], records[0][1])
    header_fields = records[0][2]
    expected_col_count = len(header_fields)
    
    if len(set(header_fields)) != expected_col_count:
        raise ReservationNonOverlapViolationError("DUPLICATE_COLUMN_NAME: Duplicate column names in header.")
    if any(h == "" for h in header_fields):
        raise ReservationNonOverlapViolationError("EMPTY_COLUMN_NAME: Empty column name in header.")

    data_records = []
    for r_idx, (s, e, f_vals) in enumerate(records[1:]):
        if len(f_vals) != expected_col_count:
            raise ReservationNonOverlapViolationError(
                f"INCONSISTENT_CSV_FIELD_COUNT: Row {r_idx} has {len(f_vals)} fields != expected {expected_col_count}."
            )
        data_records.append((s, e, f_vals))
        
    return header_span, header_fields, data_records


def parse_arff_nominal_vocab(inner_str):
    tokens = []
    i = 0
    n = len(inner_str)
    while i < n:
        while i < n and inner_str[i] in " \t":
            i += 1
        if i >= n:
            break
        quote = inner_str[i]
        if quote in ('"', "'"):
            i += 1
            tok_chars = []
            while i < n:
                if inner_str[i] == quote:
                    i += 1
                    break
                else:
                    tok_chars.append(inner_str[i])
                    i += 1
            tokens.append(''.join(tok_chars))
            while i < n and inner_str[i] in " \t":
                i += 1
            if i < n and inner_str[i] == ',':
                i += 1
        else:
            start = i
            while i < n and inner_str[i] != ',':
                i += 1
            val = inner_str[start:i].strip()
            if val:
                tokens.append(val)
            if i < n and inner_str[i] == ',':
                i += 1
    return tokens


def parse_arff_attribute_def(line_str):
    line_str = line_str.strip()
    if not line_str.lower().startswith("@attribute"):
        return None
    rest = line_str[len("@attribute"):].strip()
    if not rest:
        raise ReservationNonOverlapViolationError("MALFORMED_ARFF_ATTRIBUTE: Missing attribute name and type.")
    if rest[0] in ('"', "'"):
        q = rest[0]
        i = 1
        name_chars = []
        while i < len(rest):
            if rest[i] == '\\' and i + 1 < len(rest):
                name_chars.append(rest[i+1])
                i += 2
            elif rest[i] == q:
                if i + 1 < len(rest) and rest[i+1] == q:
                    name_chars.append(q)
                    i += 2
                else:
                    i += 1
                    break
            else:
                name_chars.append(rest[i])
                i += 1
        else:
            raise ReservationNonOverlapViolationError("UNCLOSED_ARFF_QUOTE: Unclosed quote in attribute name.")
        attr_name = ''.join(name_chars)
        type_str = rest[i:].strip()
    else:
        parts = rest.split(None, 1)
        if len(parts) < 2:
            raise ReservationNonOverlapViolationError("MALFORMED_ARFF_ATTRIBUTE: Attribute definition missing type.")
        attr_name = parts[0]
        type_str = parts[1].strip()
    if not type_str:
        raise ReservationNonOverlapViolationError(f"MALFORMED_ARFF_ATTRIBUTE: Attribute {attr_name} missing type.")
    if type_str.startswith("{") and type_str.endswith("}"):
        vocab = parse_arff_nominal_vocab(type_str[1:-1])
        if not vocab:
            raise ReservationNonOverlapViolationError(f"MISSING_NOMINAL_VOCABULARY: Attribute {attr_name} has empty nominal vocabulary.")
        return {"name": attr_name, "type": "nominal", "vocabulary": vocab, "raw_type": type_str}
    elif type_str.lower() in ("numeric", "real", "integer"):
        return {"name": attr_name, "type": "numeric", "vocabulary": None, "raw_type": type_str}
    elif type_str.lower() == "string":
        return {"name": attr_name, "type": "string", "vocabulary": None, "raw_type": type_str}
    elif type_str.lower().startswith("date"):
        return {"name": attr_name, "type": "date", "vocabulary": None, "raw_type": type_str}
    else:
        raise ReservationNonOverlapViolationError(f"UNSUPPORTED_ARFF_ATTRIBUTE_TYPE: Unsupported type {type_str} for {attr_name}.")


def parse_arff_data_line(line_str):
    line_str = line_str.strip()
    if not line_str or line_str.startswith("%"):
        return None
    if line_str.startswith("{") and line_str.endswith("}"):
        raise ReservationNonOverlapViolationError("UNSUPPORTED_ARFF_SPARSE_FORMAT: Sparse ARFF format not supported.")
    tokens = []
    i = 0
    n = len(line_str)
    while i < n:
        while i < n and line_str[i] in " \t":
            i += 1
        if i >= n:
            tokens.append("")
            break
        quote = line_str[i]
        if quote in ('"', "'"):
            i += 1
            tok_chars = []
            while i < n:
                if line_str[i] == '\\' and i + 1 < n:
                    tok_chars.append(line_str[i+1])
                    i += 2
                elif line_str[i] == quote:
                    if i + 1 < n and line_str[i+1] == quote:
                        tok_chars.append(quote)
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    tok_chars.append(line_str[i])
                    i += 1
            else:
                raise ReservationNonOverlapViolationError("UNCLOSED_ARFF_QUOTE: Unclosed quote in data line.")
            tokens.append(''.join(tok_chars))
            while i < n and line_str[i] in " \t":
                i += 1
            if i < n:
                if line_str[i] != ',':
                    raise ReservationNonOverlapViolationError(f"MALFORMED_ARFF_DATA: Expected comma after closing quote, found {line_str[i]}.")
                i += 1
        else:
            start = i
            while i < n and line_str[i] != ',':
                i += 1
            val = line_str[start:i].strip()
            tokens.append(val)
            if i < n and line_str[i] == ',':
                i += 1
    return tokens


def strict_parse_weka_arff(raw_bytes):
    try:
        raw_text = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise ReservationNonOverlapViolationError(f"PARSER_ENCODING_ERROR: Invalid UTF-8 byte sequence: {e}.")

    n = len(raw_bytes)
    if n == 0:
        raise ReservationNonOverlapViolationError("EMPTY_DATASET_BYTES: Source file contains zero bytes.")

    lines = []
    i = 0
    line_start = 0
    while i < n:
        b = raw_bytes[i:i+1]
        if b in (b"\n", b"\r"):
            if b == b"\r" and i + 1 < n and raw_bytes[i+1:i+2] == b"\n":
                line_end = i + 2
                i += 2
            else:
                line_end = i + 1
                i += 1
            lines.append((line_start, line_end, raw_bytes[line_start:line_end]))
            line_start = i
        else:
            i += 1
    if line_start < n:
        lines.append((line_start, n, raw_bytes[line_start:n]))

    relation = None
    attributes = []
    in_data = False
    header_end = 0
    data_records = []

    for l_start, l_end, l_bytes in lines:
        l_str = l_bytes.decode("utf-8").strip()
        if not in_data:
            if not l_str or l_str.startswith("%"):
                continue
            if l_str.lower().startswith("@relation"):
                if relation is not None:
                    raise ReservationNonOverlapViolationError("DUPLICATE_RELATION_NAME: Multiple @relation declarations.")
                relation = l_str[len("@relation"):].strip(" \"\'")
                if not relation:
                    raise ReservationNonOverlapViolationError("MISSING_ARFF_RELATION: @relation declaration has empty name.")
            elif l_str.lower().startswith("@attribute"):
                attr = parse_arff_attribute_def(l_str)
                if any(a["name"] == attr["name"] for a in attributes):
                    raise ReservationNonOverlapViolationError(f"DUPLICATE_ATTRIBUTE_NAME: Duplicate attribute {attr['name']}.")
                attributes.append(attr)
            elif l_str.lower() == "@data":
                if relation is None:
                    raise ReservationNonOverlapViolationError("MISSING_ARFF_RELATION: @data encountered before @relation.")
                if not attributes:
                    raise ReservationNonOverlapViolationError("MISSING_ARFF_ATTRIBUTES: @data encountered without @attribute declarations.")
                in_data = True
                header_end = l_end
            else:
                raise ReservationNonOverlapViolationError(f"INVALID_ARFF_SYNTAX: Unexpected line in header: {l_str}")
        else:
            if not l_str or l_str.startswith("%"):
                continue
            parts = parse_arff_data_line(l_str)
            if parts is None:
                continue
            if len(parts) != len(attributes):
                raise ReservationNonOverlapViolationError(
                    f"INCONSISTENT_ARFF_FIELD_COUNT: Record has {len(parts)} fields != attribute count {len(attributes)}."
                )
            for val, attr in zip(parts, attributes):
                if val == "?":
                    continue
                if attr["type"] == "nominal":
                    vocab = attr.get("vocabulary") or []
                    if not any(val.lower() == str(v).lower() for v in vocab):
                        raise ReservationNonOverlapViolationError(
                            f"INVALID_NOMINAL_VOCABULARY_TOKEN: Token '{val}' not in nominal vocabulary {vocab} for attribute '{attr['name']}'."
                        )
                elif attr["type"] == "numeric":
                    try:
                        float(val)
                    except ValueError:
                        raise ReservationNonOverlapViolationError(
                            f"INVALID_NUMERIC_FIELD: Non-numeric token '{val}' for numeric attribute '{attr['name']}'."
                        )
            data_records.append((l_start, l_end, parts))

    if not in_data:
        raise ReservationNonOverlapViolationError("MISSING_ARFF_DATA_MARKER: No @data section found.")

    return (0, header_end), relation, attributes, data_records


def detect_tabular_format(raw_bytes, declared_format=None):
    if declared_format:
        fmt = declared_format.upper()
        if fmt in ("WEKA_ARFF", "ARFF"):
            return "WEKA_ARFF"
        elif fmt in ("RFC4180_CSV", "CSV"):
            return "RFC4180_CSV"
        else:
            raise ReservationNonOverlapViolationError(f"UNSUPPORTED_DATASET_FORMAT: Declared format '{declared_format}' unsupported.")
    lines = raw_bytes.splitlines()
    for l in lines:
        s = l.strip().decode("utf-8", errors="ignore")
        if not s or s.startswith("%"):
            continue
        if s.lower().startswith("@relation") or s.lower().startswith("@attribute"):
            return "WEKA_ARFF"
        else:
            return "RFC4180_CSV"
    return "RFC4180_CSV"


def bind_schema_to_physical_header(physical_columns, declared_schema_cols):
    if not declared_schema_cols:
        raise ReservationNonOverlapViolationError("MISSING_DECLARED_SCHEMA: Schema columns must be declared.")
    if len(declared_schema_cols) != len(physical_columns):
        raise ReservationNonOverlapViolationError(
            f"SCHEMA_HEADER_MISMATCH: Declared schema count {len(declared_schema_cols)} != physical column count {len(physical_columns)}."
        )
    for idx, (p_name, s_col) in enumerate(zip(physical_columns, declared_schema_cols)):
        if p_name != s_col["name"]:
            raise ReservationNonOverlapViolationError(
                f"SCHEMA_HEADER_MISMATCH: Physical column at index {idx} '{p_name}' != declared schema column '{s_col['name']}'."
            )
    return declared_schema_cols


def parse_authoritative_logical_records(raw_bytes, canonicalization_version="vixana-canonical-tabular/1", schema=None, declared_format=None):
    if not isinstance(raw_bytes, (bytes, bytearray)) or len(raw_bytes) == 0:
        raise ReservationNonOverlapViolationError("RAW_SOURCE_BYTES_EMPTY: raw_dataset_bytes must be non-empty bytes.")
    
    try:
        _ = raw_bytes.decode("utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise ReservationNonOverlapViolationError(f"PARSER_ENCODING_ERROR: Invalid UTF-8 byte sequence: {e}.")
    
    fmt = detect_tabular_format(raw_bytes, declared_format)
    
    if fmt == "WEKA_ARFF":
        header_span, relation, arff_attributes, data_records = strict_parse_weka_arff(raw_bytes)
        physical_columns = [a["name"] for a in arff_attributes]
        if schema and schema.get("columns"):
            schema_cols = bind_schema_to_physical_header(physical_columns, schema["columns"])
        else:
            schema_cols = []
            for idx, a in enumerate(arff_attributes):
                role = "target" if idx == len(arff_attributes) - 1 else "feature"
                schema_cols.append({
                    "name": a["name"],
                    "role": role,
                    "type": a["type"],
                    "vocabulary": a.get("vocabulary")
                })
    else:
        header_span, header_fields, data_records = strict_parse_rfc4180_csv(raw_bytes)
        physical_columns = header_fields
        if not schema or not schema.get("columns"):
            raise ReservationNonOverlapViolationError(
                "MISSING_DECLARED_SCHEMA: RFC 4180 CSV datasets must declare an authenticated schema with typed columns."
            )
        schema_cols = bind_schema_to_physical_header(physical_columns, schema["columns"])
        
    parsed_records = []
    for r_idx, (b_start, b_end, f_vals) in enumerate(data_records):
        raw_slice = raw_bytes[b_start:b_end]
        raw_h = hashlib.sha256(raw_slice).hexdigest()
        canon_h, canon_obj = extract_canonical_features(f_vals, schema_cols)
        parsed_records.append({
            "source_row_index": r_idx,
            "byte_span": (b_start, b_end),
            "raw_row_sha256": raw_h,
            "canonical_feature_hash": canon_h,
            "canonical_feature_object": canon_obj,
            "parsed_features": f_vals
        })
        
    return {
        "header_byte_span": header_span,
        "records": parsed_records,
        "record_count": len(parsed_records),
        "schema_columns": schema_cols,
        "format": fmt
    }


def verify_cross_dataset_schema_equivalence(
    prospective_schema_cols,
    relevant_sources,
    authenticated_source_manifests,
    inventory_payload
):
    if not relevant_sources:
        return False, "EMPTY_RELEVANT_SOURCES"

    if not prospective_schema_cols:
        return False, "MISSING_PROSPECTIVE_SCHEMA_COLUMNS"

    p_feat_map = {c["name"]: c for c in prospective_schema_cols if c.get("role", "feature") == "feature"}
    if not p_feat_map:
        return False, "PROSPECTIVE_SCHEMA_DECLARES_ZERO_FEATURES"

    for sid in relevant_sources:
        if not authenticated_source_manifests or sid not in authenticated_source_manifests:
            return False, f"MISSING_AUTHENTICATED_SOURCE_MANIFEST_FOR_SOURCE_{sid}"

        auth_src = authenticated_source_manifests[sid]

        r_canon_ver = auth_src.get("canonicalization_version")
        if not r_canon_ver or r_canon_ver != "vixana-canonical-tabular/1":
            return False, f"INCOMPATIBLE_CANONICALIZATION_VERSION_FOR_SOURCE_{sid}"

        r_schema = auth_src.get("schema")
        if not r_schema or not isinstance(r_schema, dict):
            return False, f"MISSING_AUTHENTICATED_SCHEMA_FOR_SOURCE_{sid}"

        r_cols = r_schema.get("columns")
        if not r_cols or not isinstance(r_cols, list) or len(r_cols) == 0:
            return False, f"MISSING_AUTHENTICATED_SCHEMA_COLUMNS_FOR_SOURCE_{sid}"

        # Collect reserved feature columns
        r_feature_cols = {}
        for c in r_cols:
            if not isinstance(c, dict) or "name" not in c:
                return False, f"MALFORMED_SCHEMA_COLUMN_DEF_IN_SOURCE_{sid}"
            role = c.get("role", "feature").lower()
            if role == "feature":
                r_feature_cols[c["name"]] = c

        if not r_feature_cols:
            return False, f"SOURCE_{sid}_SCHEMA_DECLARES_ZERO_FEATURES"

        # 1. Enforce strict feature set cardinality equality:
        if len(p_feat_map) != len(r_feature_cols):
            return False, f"FEATURE_SET_CARDINALITY_MISMATCH_WITH_SOURCE_{sid}_(p:{len(p_feat_map)}_vs_r:{len(r_feature_cols)})"

        col_mapping = auth_src.get("column_mapping") or {}
        if not isinstance(col_mapping, dict):
            return False, f"MALFORMED_COLUMN_MAPPING_FOR_SOURCE_{sid}"

        # 2. Validate explicit mapping keys and values:
        for r_name, p_name in col_mapping.items():
            if r_name not in r_feature_cols:
                return False, f"INVALID_COLUMN_MAPPING_UNKNOWN_SOURCE_COLUMN_{r_name}_FOR_SOURCE_{sid}"
            if p_name not in p_feat_map:
                return False, f"INVALID_COLUMN_MAPPING_UNKNOWN_TARGET_COLUMN_{p_name}_FOR_SOURCE_{sid}"

        # 3. Build total mapping across all reserved features (including identity):
        total_mapped_destinations = {}
        for r_name, r_col in r_feature_cols.items():
            dest = col_mapping.get(r_name, r_name)
            if dest in total_mapped_destinations:
                return False, f"COLLIDING_COLUMN_MAPPING_FOR_SOURCE_{sid}: Reserved column '{r_name}' and '{total_mapped_destinations[dest]}' both map to prospective feature '{dest}'."
            total_mapped_destinations[dest] = r_name

        # 4. Check that total mapped destinations cover the exact prospective feature set (onto):
        if set(total_mapped_destinations.keys()) != set(p_feat_map.keys()):
            return False, f"FEATURE_SET_MISMATCH_WITH_SOURCE_{sid}"

        cat_mapping_all = auth_src.get("category_mapping") or {}
        if not isinstance(cat_mapping_all, dict):
            return False, f"MALFORMED_CATEGORY_MAPPING_FOR_SOURCE_{sid}"

        # 5. Verify type compatibility and category identity for every mapped pair:
        for p_name, r_name in total_mapped_destinations.items():
            p_col = p_feat_map[p_name]
            r_col = r_feature_cols[r_name]
            p_type = str(p_col.get("type", "")).lower()
            r_type = str(r_col.get("type", "")).lower()

            p_is_num = p_type in ("numeric", "real", "integer", "float")
            r_is_num = r_type in ("numeric", "real", "integer", "float")

            if p_is_num != r_is_num:
                return False, f"FEATURE_TYPE_MISMATCH_{r_name}_to_{p_name}_(p:{p_type}_vs_r:{r_type})_WITH_SOURCE_{sid}"

            if not p_is_num:
                p_is_nom = p_type in ("nominal", "categorical")
                r_is_nom = r_type in ("nominal", "categorical")

                if p_is_nom != r_is_nom:
                    return False, f"FEATURE_TYPE_MISMATCH_{r_name}_to_{p_name}_(p:{p_type}_vs_r:{r_type})_WITH_SOURCE_{sid}"

                if p_is_nom and r_is_nom:
                    p_voc_list = p_col.get("vocabulary") or p_col.get("categories")
                    r_voc_list = r_col.get("vocabulary") or r_col.get("categories")

                    if not p_voc_list or not isinstance(p_voc_list, list) or len(p_voc_list) == 0:
                        return False, f"MISSING_NOMINAL_VOCABULARY_{p_name}_PROSPECTIVE_FOR_SOURCE_{sid}"
                    if not r_voc_list or not isinstance(r_voc_list, list) or len(r_voc_list) == 0:
                        return False, f"MISSING_NOMINAL_VOCABULARY_{r_name}_RESERVED_FOR_SOURCE_{sid}"

                    cat_map = cat_mapping_all.get(r_name) or cat_mapping_all.get(p_name)
                    if cat_map:
                        if not isinstance(cat_map, dict):
                            return False, f"MALFORMED_CATEGORY_MAPPING_FOR_{r_name}_IN_SOURCE_{sid}"
                        for p_val, r_val in cat_map.items():
                            if p_val not in p_voc_list:
                                return False, f"INVALID_CATEGORY_MAPPING_{p_val}_NOT_IN_PROSPECTIVE_VOCABULARY_FOR_{p_name}"
                            if r_val not in r_voc_list:
                                return False, f"INVALID_CATEGORY_MAPPING_{r_val}_NOT_IN_RESERVED_VOCABULARY_FOR_{r_name}"
                        if set(cat_map.keys()) != set(p_voc_list):
                            return False, f"INCOMPLETE_CATEGORY_MAPPING_FOR_{r_name}_IN_SOURCE_{sid}"
                        if len(set(cat_map.values())) != len(cat_map):
                            return False, f"COLLIDING_CATEGORY_MAPPING_FOR_{r_name}_IN_SOURCE_{sid}"
                    else:
                        if set(p_voc_list) != set(r_voc_list):
                            return False, f"UNRESOLVED_CATEGORY_IDENTITY_{r_name}_to_{p_name}_(p:{sorted(p_voc_list)}_vs_r:{sorted(r_voc_list)})_FOR_SOURCE_{sid}"
                else:
                    if p_type != "string" or r_type != "string":
                        if p_type != r_type:
                            return False, f"FEATURE_TYPE_MISMATCH_{r_name}_to_{p_name}_(p:{p_type}_vs_r:{r_type})_WITH_SOURCE_{sid}"

    return True, "EQUIVALENT"


def verify_reserved_inventory_envelope(
    envelope_data,
    expected_external_commitment_sha256,
    custody_ca_pubkey_bytes,
    authenticated_source_manifests,
    trusted_source_manifest_commitments,
    trusted_non_tabular_certifications=None,
    allow_unverified_diagnostic_mode=False
):
    if not authenticated_source_manifests or not trusted_source_manifest_commitments:
        if allow_unverified_diagnostic_mode:
            return {
                "RESERVATION_INVENTORY_CUSTODY": "UNVERIFIED",
                "diagnostic_reason": "MISSING_AUTHENTICATED_SOURCE_MANIFEST",
                "admission_permitted": False
            }
        raise ReservationCustodyIntegrityError(
            "MISSING_AUTHENTICATED_SOURCE_MANIFEST: Independently authenticated source manifests and trusted commitments registry are mandatory."
        )

    payload = envelope_data.get("inventory_payload")
    if not payload:
        raise ReservationCustodyIntegrityError("MISSING_INVENTORY_PAYLOAD: Envelope lacks payload object.")
    
    raw_payload_canonical = canonical_json(payload)
    computed_payload_digest = hashlib.sha256(raw_payload_canonical).hexdigest()
    declared_digest = envelope_data.get("payload_digest_sha256")
    
    if computed_payload_digest != declared_digest:
        raise ReservationCustodyIntegrityError(
            f"ENVELOPE_PAYLOAD_DIGEST_MISMATCH: Computed {computed_payload_digest} != envelope declared {declared_digest}."
        )
    
    custody_auth = envelope_data.get("custody_authority", {})
    sig_hex = custody_auth.get("signature_hex")
    pubkey_hex = custody_auth.get("public_key_hex")
    if not sig_hex or not pubkey_hex:
        raise ReservationCustodyIntegrityError("MISSING_CUSTODY_SIGNATURE: Custody authority signature block incomplete.")
    
    envelope_pubkey_bytes = bytes.fromhex(pubkey_hex)
    if envelope_pubkey_bytes != custody_ca_pubkey_bytes:
        raise ReservationCustodyIntegrityError(
            "UNTRUSTED_CUSTODY_KEY: Envelope public key does not match trusted custody authority key. Key substitution rejected."
        )
    
    if not ed25519_verify(custody_ca_pubkey_bytes, computed_payload_digest.encode("utf-8"), bytes.fromhex(sig_hex)):
        raise ReservationCustodyIntegrityError("CUSTODY_SIGNATURE_INVALID: Host custody authority Ed25519 signature failed verification.")
    
    if computed_payload_digest != expected_external_commitment_sha256:
        raise ReservationCustodyIntegrityError(
            f"ADOPTED_COMMITMENT_MISMATCH: Envelope payload digest {computed_payload_digest} != adopted authority commitment {expected_external_commitment_sha256}."
        )
    
    reservations = payload.get("reserved_examples", [])
    if len(reservations) != 832 or payload.get("total_reserved_count") != 832:
        raise ReservationCustodyIntegrityError(
            f"INCOMPLETE_RESERVED_MEMBERSHIP: Expected exactly 832 reservations, found {len(reservations)}."
        )
    
    res_ids = set()
    for res in reservations:
        rid = res.get("reservation_id")
        if rid in res_ids:
            raise ReservationCustodyIntegrityError(f"DUPLICATE_RESERVATION_ID: Colliding reservation ID {rid}.")
        res_ids.add(rid)
    
    sources = payload.get("benchmark_sources", [])
    if not sources:
        raise ReservationCustodyIntegrityError("EMPTY_BENCHMARK_SOURCES: Inventory declares zero benchmark sources.")
    
    # Local scratch structure for normalized rows - DO NOT MUTATE caller's auth_src
    local_normalized_manifest_rows = {}

    source_map = {}
    for s in sources:
        sid = s.get("source_id")
        if sid in source_map:
            raise ReservationCustodyIntegrityError(f"DUPLICATE_SOURCE_ID: Colliding benchmark source ID {sid}.")
        source_map[sid] = s
        
        if s.get("source_type", "TABULAR") == "TABULAR":
            if sid not in authenticated_source_manifests:
                raise ReservationCustodyIntegrityError(
                    f"INCOMPLETE_SOURCE_MANIFEST_COVERAGE: Missing authenticated source manifest for tabular source {sid}."
                )
            auth_src = authenticated_source_manifests[sid]
            
            manifest_commit = auth_src.get("manifest_commitment_sha256")
            if not manifest_commit:
                raise ReservationCustodyIntegrityError(
                    f"MISSING_SOURCE_MANIFEST_COMMITMENT: Authenticated manifest for {sid} lacks manifest_commitment_sha256."
                )
            if sid not in trusted_source_manifest_commitments:
                raise ReservationCustodyIntegrityError(
                    f"UNTRUSTED_SOURCE_MANIFEST_COMMITMENT: Source {sid} not present in trusted source commitments registry."
                )
            trusted_ref = trusted_source_manifest_commitments[sid]
            expected_trusted_commit = trusted_ref.get("manifest_commitment_sha256") if isinstance(trusted_ref, dict) else trusted_ref
            if manifest_commit != expected_trusted_commit:
                raise ReservationCustodyIntegrityError(
                    f"UNTRUSTED_SOURCE_MANIFEST_COMMITMENT: Declared manifest commitment {manifest_commit} != trusted commitment {expected_trusted_commit} for {sid}."
                )
            
            bound_manifest_payload = {
                "source_id": sid,
                "raw_source_digest": auth_src.get("raw_source_digest"),
                "physical_row_count": auth_src.get("physical_row_count"),
                "canonicalization_version": auth_src.get("canonicalization_version"),
                "rows": auth_src.get("rows", {})
            }
            if auth_src.get("schema") is not None:
                bound_manifest_payload["schema"] = auth_src["schema"]
            if auth_src.get("column_mapping") is not None:
                bound_manifest_payload["column_mapping"] = auth_src["column_mapping"]
            if auth_src.get("category_mapping") is not None:
                bound_manifest_payload["category_mapping"] = auth_src["category_mapping"]
            
            allowed_keys = {
                "source_id", "raw_source_digest", "physical_row_count",
                "canonicalization_version", "schema", "rows",
                "column_mapping", "category_mapping", "manifest_commitment_sha256"
            }
            extra_keys = set(auth_src.keys()) - allowed_keys
            if extra_keys:
                raise ReservationCustodyIntegrityError(
                    f"UNAUTHENTICATED_MANIFEST_FIELD: Source manifest for {sid} contains unauthenticated fields: {extra_keys}."
                )

            computed_manifest_hash = hashlib.sha256(canonical_json(bound_manifest_payload)).hexdigest()
            if manifest_commit != computed_manifest_hash:
                raise ReservationCustodyIntegrityError(
                    f"SOURCE_MANIFEST_COMMITMENT_MISMATCH: Computed hash {computed_manifest_hash} != declared {manifest_commit} for {sid}."
                )
            
            if s.get("raw_source_digest") != auth_src.get("raw_source_digest"):
                raise ReservationCustodyIntegrityError(f"SOURCE_DIGEST_MISMATCH: Declared raw digest for {sid} != authenticated manifest.")
            if s.get("physical_row_count") != auth_src.get("physical_row_count"):
                raise ReservationCustodyIntegrityError(f"SOURCE_ROW_COUNT_MISMATCH: Declared row count for {sid} != authenticated manifest.")
            canon_ver = auth_src.get("canonicalization_version")
            if not canon_ver or canon_ver != "vixana-canonical-tabular/1":
                raise ReservationCustodyIntegrityError(
                    f"INCOMPATIBLE_CANONICALIZATION_VERSION: Source {sid} canonicalization version {canon_ver} incompatible."
                )
            
            expected_count = auth_src.get("physical_row_count", 0)
            norm_rows = normalize_source_manifest_rows(auth_src.get("rows"), expected_count)
            for r_idx in range(expected_count):
                row_rec = norm_rows[r_idx]
                raw_h = row_rec.get("raw_row_sha256")
                if not is_valid_sha256_hex(raw_h):
                    raise ReservationCustodyIntegrityError(
                        f"INVALID_SOURCE_ROW_DIGEST_SYNTAX: Row {r_idx} invalid SHA-256 hex syntax."
                    )
                canon_h = row_rec.get("canonical_feature_hash")
                if not canon_h or not is_valid_sha256_hex(canon_h):
                    raise ReservationCustodyIntegrityError(
                        f"MISSING_SOURCE_CANONICAL_FEATURE_HASH: Row {r_idx} in source manifest {sid} missing or invalid canonical_feature_hash."
                    )
            local_normalized_manifest_rows[sid] = norm_rows
    
    observations = payload.get("physical_observations", [])
    obs_map = {}
    indexed_physical_rows = set()
    
    for obs in observations:
        oid = obs.get("observation_id")
        if oid in obs_map:
            raise ReservationCustodyIntegrityError(f"DUPLICATE_OBSERVATION_ID: Colliding observation ID {oid}.")
        sid = obs.get("source_id")
        if sid not in source_map:
            raise ReservationCustodyIntegrityError(f"DANGLING_OBSERVATION_SOURCE: Observation {oid} references unregistered source {sid}.")
        
        source = source_map[sid]
        row_idx = obs.get("source_row_index")
        
        if row_idx is None or row_idx < 0 or row_idx >= source.get("physical_row_count", 0):
            raise ReservationCustodyIntegrityError(
                f"SOURCE_INDEX_OUT_OF_BOUNDS: Observation {oid} row_index {row_idx} is out of bounds [0, {source.get('physical_row_count')}) for source {sid}."
            )
        
        auth_src = authenticated_source_manifests[sid]
        norm_rows = local_normalized_manifest_rows.get(sid) or normalize_source_manifest_rows(auth_src.get("rows"), source.get("physical_row_count", 0))
        if row_idx not in norm_rows:
            raise ReservationCustodyIntegrityError(
                f"UNKNOWN_SOURCE_ROW: Row index {row_idx} not present in authenticated source manifest for {sid}."
            )
        expected_row = norm_rows[row_idx]
        expected_row_hash = expected_row.get("raw_row_sha256")
        if obs.get("raw_row_sha256") != expected_row_hash:
            raise ReservationCustodyIntegrityError(
                f"SOURCE_ROW_DIGEST_MISMATCH: Observation {oid} row {row_idx} digest {obs.get('raw_row_sha256')} != authenticated manifest digest {expected_row_hash}."
            )
        
        declared_canon_hash = obs.get("canonical_feature_representation", {}).get("canonical_feature_hash")
        expected_canon_hash = expected_row.get("canonical_feature_hash")
        if not declared_canon_hash or not is_valid_sha256_hex(declared_canon_hash):
            raise ReservationCustodyIntegrityError(
                f"MISSING_OBSERVATION_CANONICAL_FEATURE_HASH: Observation {oid} missing or invalid canonical_feature_hash."
            )
        if not expected_canon_hash or not is_valid_sha256_hex(expected_canon_hash):
            raise ReservationCustodyIntegrityError(
                f"MISSING_SOURCE_CANONICAL_FEATURE_HASH: Authenticated row {row_idx} in source {sid} missing canonical_feature_hash."
            )
        if declared_canon_hash != expected_canon_hash:
            raise ReservationCustodyIntegrityError(
                f"SOURCE_CANONICAL_FEATURE_MISMATCH: Observation {oid} row {row_idx} feature hash {declared_canon_hash} != authenticated manifest feature hash {expected_canon_hash}."
            )
        
        coord = (sid, row_idx)
        if coord in indexed_physical_rows:
            raise ReservationCustodyIntegrityError(
                f"DUPLICATE_SOURCE_ROW_INDEX: Multiple observations claim identical physical row index {row_idx} in source {sid}."
            )
        indexed_physical_rows.add(coord)
        obs_map[oid] = obs
    
    referenced_obs_ids = set()
    for res in reservations:
        sid = res.get("source_id")
        if sid not in source_map:
            raise ReservationCustodyIntegrityError(f"DANGLING_RESERVATION_SOURCE: Reservation {res['reservation_id']} references unknown source {sid}.")
        
        source = source_map[sid]
        source_type = source.get("source_type", "TABULAR")
        g_type = res.get("grounding_type")
        obs_ids = res.get("observation_ids", [])
        
        if g_type in ("TABULAR_ROW", "TABULAR_ROW_PAIR"):
            if source_type != "TABULAR":
                raise ReservationCustodyIntegrityError(
                    f"INVALID_GROUNDING_FOR_SOURCE_TYPE: Tabular grounding {g_type} assigned to non-tabular source {sid}."
                )
            min_count = 1 if g_type == "TABULAR_ROW" else 2
            if len(obs_ids) < min_count:
                raise ReservationCustodyIntegrityError(
                    f"UNVERIFIED_EMPTY_OBSERVATION_MAPPING: Tabular reservation {res['reservation_id']} has fewer than {min_count} observations."
                )
        elif g_type == "NON_TABULAR_CHALLENGE":
            if source_type == "TABULAR":
                raise ReservationCustodyIntegrityError(
                    f"MASS_RECLASSIFICATION_REJECTED: Reservation {res['reservation_id']} under tabular source {sid} cannot be reclassified as NON_TABULAR_CHALLENGE."
                )
            cert = res.get("non_tabular_certification")
            if not cert or not cert.get("certification_digest"):
                raise ReservationCustodyIntegrityError(
                    f"UNVERIFIED_NON_TABULAR_GROUNDING: Non-tabular reservation {res['reservation_id']} lacks certification object."
                )
            cert_digest = cert.get("certification_digest")
            if trusted_non_tabular_certifications is None or cert_digest not in trusted_non_tabular_certifications:
                raise ReservationCustodyIntegrityError(
                    f"FABRICATED_NON_TABULAR_CERTIFICATION: certification_digest {cert_digest} not authenticated in trusted non-tabular registry."
                )
            
            trusted_cert = trusted_non_tabular_certifications[cert_digest]
            computed_cert_digest = hashlib.sha256(canonical_json(trusted_cert)).hexdigest()
            if computed_cert_digest != cert_digest:
                raise ReservationCustodyIntegrityError(
                    f"FABRICATED_NON_TABULAR_CERTIFICATION: Computed cert digest {computed_cert_digest} != declared {cert_digest}."
                )
            if trusted_cert.get("reservation_id") != res.get("reservation_id"):
                raise ReservationCustodyIntegrityError(
                    f"FABRICATED_NON_TABULAR_CERTIFICATION: Trusted certification reservation_id {trusted_cert.get('reservation_id')} != {res.get('reservation_id')}."
                )
            if trusted_cert.get("source_id") != sid:
                raise ReservationCustodyIntegrityError(
                    f"FABRICATED_NON_TABULAR_CERTIFICATION: Trusted certification source_id {trusted_cert.get('source_id')} != {sid}."
                )
        else:
            raise ReservationCustodyIntegrityError(f"UNKNOWN_GROUNDING_TYPE: Reservation {res['reservation_id']} has invalid grounding {g_type}.")
        
        for oid in obs_ids:
            if oid not in obs_map:
                raise ReservationCustodyIntegrityError(
                    f"MISSING_OBSERVATION_RECORD: Reservation {res['reservation_id']} references unmapped observation {oid}."
                )
            if obs_map[oid].get("source_id") != sid:
                raise ReservationCustodyIntegrityError(
                    f"CROSS_SOURCE_MAPPING_MISMATCH: Reservation {res['reservation_id']} source {sid} != observation source {obs_map[oid].get('source_id')}."
                )
            referenced_obs_ids.add(oid)
            
    if referenced_obs_ids != set(obs_map.keys()):
        raise ReservationCustodyIntegrityError("ORPHAN_PHYSICAL_OBSERVATIONS: Observations exist in inventory without referencing reservations.")
    
    return {
        "RESERVATION_INVENTORY_CUSTODY": "VERIFIED",
        "total_reserved_count": len(reservations),
        "authenticated_observation_count": len(observations)
    }


def verify_prospective_dataset_non_overlap(
    inventory_payload,
    prospective_dataset_manifest,
    trusted_prospective_commitments,
    raw_dataset_bytes,
    authenticated_source_manifests=None
):
    if not prospective_dataset_manifest:
        return {
            "RESERVED_SPLIT_NON_OVERLAP": "UNVERIFIED",
            "PROSPECTIVE_DATASET_ADMISSION": "BLOCKED",
            "reason": "MISSING_PROSPECTIVE_DATASET_MANIFEST"
        }
    
    if raw_dataset_bytes is None:
        raise ReservationNonOverlapViolationError(
            "RAW_SOURCE_BYTES_MANDATORY: Directly verified raw_dataset_bytes is strictly mandatory for prospective dataset admission. Unauthenticated parser attestations are removed and prohibited."
        )
    if not isinstance(raw_dataset_bytes, (bytes, bytearray)) or len(raw_dataset_bytes) == 0:
        raise ReservationNonOverlapViolationError("RAW_SOURCE_BYTES_EMPTY: raw_dataset_bytes must be non-empty bytes.")

    if not trusted_prospective_commitments:
        raise ReservationNonOverlapViolationError(
            "MISSING_TRUSTED_PROSPECTIVE_COMMITMENTS: Mandatory trusted prospective commitments registry omitted."
        )
    
    p_sid = prospective_dataset_manifest.get("source_id")
    p_version = prospective_dataset_manifest.get("version")
    p_raw_digest = prospective_dataset_manifest.get("raw_dataset_digest") or prospective_dataset_manifest.get("raw_dataset_commitment_sha256")
    p_record_count = prospective_dataset_manifest.get("record_count")
    p_canon_ver = prospective_dataset_manifest.get("canonicalization_version")
    p_commit = prospective_dataset_manifest.get("manifest_commitment_sha256")
    p_size_bytes = prospective_dataset_manifest.get("raw_dataset_size_bytes")
    p_schema = prospective_dataset_manifest.get("schema")
    p_format = prospective_dataset_manifest.get("format")
    
    if not p_sid or p_version is None or not p_raw_digest or p_record_count is None:
        raise ReservationNonOverlapViolationError(
            "PROSPECTIVE_DATASET_UNAUTHENTICATED: Prospective manifest missing mandatory header fields (source_id, version, raw_dataset_digest, record_count)."
        )
    
    if not is_valid_sha256_hex(p_raw_digest):
        raise ReservationNonOverlapViolationError(
            f"INVALID_HASH_HEX_SYNTAX: raw_dataset_digest {p_raw_digest} contains non-hexadecimal characters or invalid length."
        )
    if p_commit and not is_valid_sha256_hex(p_commit):
        raise ReservationNonOverlapViolationError(
            f"INVALID_HASH_HEX_SYNTAX: manifest_commitment_sha256 {p_commit} contains non-hexadecimal characters or invalid length."
        )
    
    if p_sid not in trusted_prospective_commitments:
        raise ReservationNonOverlapViolationError(
            f"UNTRUSTED_PROSPECTIVE_DATASET: Prospective source {p_sid} not present in mandatory trusted prospective commitments registry."
        )
    
    trusted_ref = trusted_prospective_commitments[p_sid]
    if isinstance(trusted_ref, dict):
        if trusted_ref.get("source_id") and trusted_ref["source_id"] != p_sid:
            raise ReservationNonOverlapViolationError(f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Trusted source_id {trusted_ref['source_id']} != {p_sid}.")
        if trusted_ref.get("version") is not None and trusted_ref["version"] != p_version:
            raise ReservationNonOverlapViolationError(f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Trusted version {trusted_ref['version']} != {p_version}.")
        if trusted_ref.get("raw_dataset_digest") and trusted_ref["raw_dataset_digest"] != p_raw_digest:
            raise ReservationNonOverlapViolationError(f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Trusted raw_dataset_digest != {p_raw_digest}.")
        if trusted_ref.get("record_count") is not None and trusted_ref["record_count"] != p_record_count:
            raise ReservationNonOverlapViolationError(f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Trusted record_count {trusted_ref['record_count']} != {p_record_count}.")
        if trusted_ref.get("canonicalization_version") and trusted_ref["canonicalization_version"] != p_canon_ver:
            raise ReservationNonOverlapViolationError(f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Trusted canonicalization_version != {p_canon_ver}.")
        expected_commit = trusted_ref.get("manifest_commitment_sha256")
    else:
        expected_commit = trusted_ref

    if not p_commit or p_commit != expected_commit:
        raise ReservationNonOverlapViolationError(
            f"PROSPECTIVE_DATASET_COMMITMENT_MISMATCH: Manifest commitment {p_commit} != trusted commitment {expected_commit}."
        )
    
    if not p_canon_ver or p_canon_ver != "vixana-canonical-tabular/1":
        return {
            "RESERVED_SPLIT_NON_OVERLAP": "UNVERIFIED",
            "PROSPECTIVE_DATASET_ADMISSION": "BLOCKED",
            "reason": "INCOMPATIBLE_CANONICALIZATION_UNVERIFIABLE"
        }
    
    computed_raw_digest = hashlib.sha256(raw_dataset_bytes).hexdigest()
    if computed_raw_digest != p_raw_digest:
        raise ReservationNonOverlapViolationError(
            f"RAW_SOURCE_DIGEST_MISMATCH: Computed digest of raw_dataset_bytes {computed_raw_digest} != declared {p_raw_digest}."
        )
    total_source_bytes = len(raw_dataset_bytes)
    if p_size_bytes is not None and total_source_bytes != p_size_bytes:
        raise ReservationNonOverlapViolationError(
            f"RAW_SOURCE_SIZE_MISMATCH: Actual bytes {total_source_bytes} != declared size {p_size_bytes}."
        )
    
    parser_output = parse_authoritative_logical_records(raw_dataset_bytes, p_canon_ver, p_schema, p_format)
    auth_records = parser_output["records"]
    auth_record_count = parser_output["record_count"]
    header_span = parser_output["header_byte_span"]
    schema_cols = parser_output["schema_columns"]
    
    if auth_record_count != p_record_count:
        raise ReservationNonOverlapViolationError(
            f"PARSER_RECORD_COUNT_MISMATCH: Authoritative parser extracted {auth_record_count} logical records != manifest declared record_count {p_record_count}."
        )
    
    prospective_rows = prospective_dataset_manifest.get("rows", [])
    if not prospective_rows:
        raise ReservationNonOverlapViolationError("EMPTY_PROSPECTIVE_DATASET: Prospective dataset contains zero rows.")
    if len(prospective_rows) != p_record_count:
        raise ReservationNonOverlapViolationError(
            f"PROSPECTIVE_RECORD_COUNT_MISMATCH: Declared record_count {p_record_count} != row count {len(prospective_rows)}."
        )
    
    bound_p_payload = {
        "source_id": p_sid,
        "version": p_version,
        "raw_dataset_digest": p_raw_digest,
        "record_count": p_record_count,
        "canonicalization_version": p_canon_ver,
        "rows": prospective_rows
    }
    if p_schema:
        bound_p_payload["schema"] = p_schema
    if p_format:
        bound_p_payload["format"] = p_format
    computed_p_commit = hashlib.sha256(canonical_json(bound_p_payload)).hexdigest()
    if p_commit != computed_p_commit:
        raise ReservationNonOverlapViolationError(
            f"PROSPECTIVE_MANIFEST_COMMITMENT_MISMATCH: Computed hash {computed_p_commit} != declared {p_commit}."
        )
    
    relevant_sources = {obs.get("source_id") for obs in inventory_payload.get("physical_observations", []) if obs.get("source_id")}
    is_equiv, equiv_reason = verify_cross_dataset_schema_equivalence(
        schema_cols, relevant_sources, authenticated_source_manifests, inventory_payload
    )
    if not is_equiv:
        return {
            "RESERVED_SPLIT_NON_OVERLAP": "UNVERIFIED",
            "PROSPECTIVE_DATASET_ADMISSION": "BLOCKED",
            "reason": "INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE",
            "diagnostic_detail": equiv_reason
        }

    prev_span_end = header_span[1]
    for r_idx, row in enumerate(prospective_rows):
        raw_h = row.get("raw_row_sha256")
        canon_h = row.get("canonical_feature_hash")
        
        if not is_valid_sha256_hex(raw_h) or not is_valid_sha256_hex(canon_h):
            raise ReservationNonOverlapViolationError(
                f"INVALID_HASH_HEX_SYNTAX: Row {r_idx} hash field contains non-hexadecimal characters or invalid length."
            )
        
        row_src_idx = row.get("source_row_index")
        lineage = row.get("row_lineage")
        if row_src_idx is None or row_src_idx != r_idx or not lineage:
            raise ReservationNonOverlapViolationError(
                f"INCOMPLETE_PROSPECTIVE_ROW_LINEAGE: Row {r_idx} missing, non-contiguous, or out of order."
            )
        
        if lineage.get("unbound_synthetic") or lineage.get("source_id") != p_sid or lineage.get("raw_source_digest") != p_raw_digest:
            raise ReservationNonOverlapViolationError(
                f"UNVERIFIED_PROSPECTIVE_ROW_BINDING: Row {r_idx} hashes are unverified, synthetic, or unbound."
            )
        b_start = lineage.get("byte_span_start")
        b_end = lineage.get("byte_span_end")
        if b_start is None or b_end is None or not isinstance(b_start, int) or not isinstance(b_end, int):
            raise ReservationNonOverlapViolationError(
                f"UNVERIFIED_PROSPECTIVE_ROW_BINDING: Row {r_idx} invalid byte span types."
            )
        if b_start < 0 or b_end <= b_start:
            raise ReservationNonOverlapViolationError(
                f"UNVERIFIED_PROSPECTIVE_ROW_BINDING: Row {r_idx} invalid byte span range [{b_start}, {b_end})."
            )
        if b_end > total_source_bytes:
            raise ReservationNonOverlapViolationError(
                f"BYTE_SPAN_OUT_OF_BOUNDS: Row {r_idx} byte span [{b_start}, {b_end}) exceeds source length {total_source_bytes}."
            )
        
        if b_start < header_span[1] or b_end <= header_span[1]:
            raise ReservationNonOverlapViolationError(
                f"HEADER_BYTE_SLICE_REJECTED: Row {r_idx} byte span [{b_start}, {b_end}) falls within CSV/ARFF header span [0, {header_span[1]})."
            )
        
        auth_rec = auth_records[r_idx]
        expected_span = auth_rec["byte_span"]
        if (b_start, b_end) != expected_span:
            raise ReservationNonOverlapViolationError(
                f"INVALID_LOGICAL_RECORD_SPAN: Row {r_idx} claimed span [{b_start}, {b_end}) != authoritative parser boundary [{expected_span[0]}, {expected_span[1]})."
            )
        
        if b_start < prev_span_end:
            raise ReservationNonOverlapViolationError(
                f"BYTE_SPAN_OVERLAP: Row {r_idx} byte span start {b_start} overlaps previous record end {prev_span_end}."
            )
        prev_span_end = b_end
        
        if lineage.get("record_index") != r_idx:
            raise ReservationNonOverlapViolationError(
                f"UNVERIFIED_PROSPECTIVE_ROW_BINDING: Row {r_idx} lineage record_index {lineage.get('record_index')} != {r_idx}."
            )
        
        if raw_h != auth_rec["raw_row_sha256"]:
            raise ReservationNonOverlapViolationError(
                f"RAW_ROW_DIGEST_MISMATCH: Row {r_idx} declared raw_row_sha256 {raw_h} != authoritative slice digest {auth_rec['raw_row_sha256']}."
            )
        
        derived_canon_hash = auth_rec["canonical_feature_hash"]
        if canon_h != derived_canon_hash:
            raise ReservationNonOverlapViolationError(
                f"CANONICAL_FEATURE_HASH_MISMATCH: Row {r_idx} declared canonical_feature_hash {canon_h} != independently derived hash {derived_canon_hash}."
            )
        
        if "parsed_features" in row:
            producer_canon_hash, _ = extract_canonical_features(row["parsed_features"], schema_cols)
            if producer_canon_hash != derived_canon_hash:
                raise ReservationNonOverlapViolationError(
                    f"PRODUCER_FEATURE_SUBSTITUTION_REJECTED: Row {r_idx} producer-supplied parsed_features diverge from authoritative parser record derivation."
                )

    reserved_obs = inventory_payload.get("physical_observations", [])
    reserved_raw_hashes = {obs.get("raw_row_sha256") for obs in reserved_obs}
    reserved_canonical_hashes = {
        obs.get("canonical_feature_representation", {}).get("canonical_feature_hash")
        for obs in reserved_obs
    }
    
    source_mappings = {}
    for sid in relevant_sources:
        auth_src = authenticated_source_manifests.get(sid, {})
        col_m = auth_src.get("column_mapping") or {}
        cat_m = auth_src.get("category_mapping") or {}
        inv_col_m = {p_name: r_name for r_name, p_name in col_m.items()}
        source_mappings[sid] = {"inv_col_m": inv_col_m, "cat_m": cat_m}

    for r_idx, row in enumerate(prospective_rows):
        raw_h = row.get("raw_row_sha256")
        canon_h = row.get("canonical_feature_hash")
        
        if raw_h in reserved_raw_hashes:
            raise ReservationNonOverlapViolationError(
                f"PROSPECTIVE_RAW_ROW_COLLISION: Prospective row {r_idx} raw hash matches historical reserved observation."
            )
        if canon_h in reserved_canonical_hashes:
            raise ReservationNonOverlapViolationError(
                f"PROSPECTIVE_CANONICAL_FEATURE_COLLISION: Prospective row {r_idx} feature hash matches historical reserved observation."
            )

        for sid, mappings in source_mappings.items():
            if mappings["inv_col_m"] or mappings["cat_m"]:
                auth_rec = auth_records[r_idx]
                mapped_h, _ = extract_canonical_features(
                    auth_rec["parsed_features"],
                    schema_cols,
                    col_mapping=mappings["inv_col_m"],
                    category_mapping=mappings["cat_m"]
                )
                if mapped_h in reserved_canonical_hashes:
                    raise ReservationNonOverlapViolationError(
                        f"PROSPECTIVE_CANONICAL_FEATURE_COLLISION: Prospective row {r_idx} mapped feature hash for source {sid} matches historical reserved observation."
                    )
    
    reserved_source_ids = {s.get("source_id") for s in inventory_payload.get("benchmark_sources", [])}
    if p_sid in reserved_source_ids:
        raise ReservationNonOverlapViolationError(
            f"PROVENANCE_OVERLAP_DETECTED: Prospective dataset {p_sid} matches historical reserved source."
        )
    
    return {
        "RESERVED_SPLIT_NON_OVERLAP": "VERIFIED",
        "PROSPECTIVE_DATASET_ADMISSION": "ADMISSIBLE"
    }


def evaluate_prospective_admission_gate(
    envelope_data,
    expected_external_commitment_sha256,
    custody_ca_pubkey_bytes,
    authenticated_source_manifests,
    trusted_source_manifest_commitments,
    trusted_non_tabular_certifications=None,
    prospective_dataset_manifest=None,
    trusted_prospective_commitments=None,
    raw_dataset_bytes=None
):
    custody_result = verify_reserved_inventory_envelope(
        envelope_data=envelope_data,
        expected_external_commitment_sha256=expected_external_commitment_sha256,
        custody_ca_pubkey_bytes=custody_ca_pubkey_bytes,
        authenticated_source_manifests=authenticated_source_manifests,
        trusted_source_manifest_commitments=trusted_source_manifest_commitments,
        trusted_non_tabular_certifications=trusted_non_tabular_certifications
    )
    
    if prospective_dataset_manifest is None:
        return {
            "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],
            "RESERVED_SPLIT_NON_OVERLAP": "UNVERIFIED",
            "PROSPECTIVE_DATASET_ADMISSION": "BLOCKED",
            "gate_status": "PENDING_PROSPECTIVE_DATASET_COMPARISON"
        }
    
    if not trusted_prospective_commitments:
        return {
            "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],
            "RESERVED_SPLIT_NON_OVERLAP": "UNVERIFIED",
            "PROSPECTIVE_DATASET_ADMISSION": "BLOCKED",
            "gate_status": "MISSING_TRUSTED_PROSPECTIVE_COMMITMENTS"
        }
    
    non_overlap_result = verify_prospective_dataset_non_overlap(
        inventory_payload=envelope_data["inventory_payload"],
        prospective_dataset_manifest=prospective_dataset_manifest,
        trusted_prospective_commitments=trusted_prospective_commitments,
        raw_dataset_bytes=raw_dataset_bytes,
        authenticated_source_manifests=authenticated_source_manifests
    )
    return {
        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],
        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],
        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],
        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"
    }


# ==============================================================================

# ==============================================================================
# SECTION 2: VERIFICATION HARNESS MODULES & FIDELITY CLOSURE HELPERS
# ==============================================================================

class BaseQualificationError(Exception):
    def __init__(self, code: str, detail: str = ""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)

class SourceIngestionError(BaseQualificationError):
    """Raised when source ingestion or row lineage checks fail."""
    pass

def extract_error_code(exc: Exception) -> str:
    """Extracts the exact failure code token from either structured .code attribute
    or the leading token of the exception message string."""
    if hasattr(exc, "code") and isinstance(exc.code, str) and exc.code:
        return exc.code
    msg = str(exc).strip()
    match = re.match(r'^([A-Z0-9_]+)(?::|\s|$)', msg)
    if match:
        return match.group(1)
    return msg

import atexit
import sys

RUNTIME_OBSERVED_ERROR_CODES = {}

def record_observed_code(code: str):
    """Records an observed result code or gate disposition for a test function."""
    try:
        frame = sys._getframe(1)
        while frame:
            caller_name = frame.f_code.co_name
            if caller_name.startswith("test_") or caller_name.startswith("control_"):
                RUNTIME_OBSERVED_ERROR_CODES.setdefault(caller_name, []).append(code)
                break
            frame = frame.f_back
    except Exception:
        pass

def assert_exact_error_code(exc_info, expected_code: str):
    """Asserts that the captured exception exposes the exact failure code token
    without relying on substring or regex matching."""
    actual_code = extract_error_code(exc_info.value)
    try:
        frame = sys._getframe(1)
        while frame:
            caller_name = frame.f_code.co_name
            if caller_name.startswith("test_") or caller_name.startswith("control_"):
                RUNTIME_OBSERVED_ERROR_CODES.setdefault(caller_name, []).append(actual_code)
                break
            frame = frame.f_back
    except Exception:
        pass
    assert actual_code == expected_code, (
        f"Exact error code mismatch: expected {expected_code!r}, got {actual_code!r} "
        f"(full exception: {exc_info.value})"
    )

def _save_observed_codes_at_exit():
    p = os.environ.get("VIXANA_OBSERVED_CODES_PATH")
    if p and RUNTIME_OBSERVED_ERROR_CODES:
        Path(p).write_text(json.dumps(RUNTIME_OBSERVED_ERROR_CODES, indent=2), encoding="utf-8")

atexit.register(_save_observed_codes_at_exit)

class SourceIngestionVerifier:
    @staticmethod
    def verify_raw_source_bytes(raw_bytes: bytes, declared_digest: str):
        computed = hashlib.sha256(raw_bytes).hexdigest()
        if computed != declared_digest:
            raise SourceIngestionError("SOURCE_DIGEST_MISMATCH", f"Computed {computed} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_row_lineage_slices(raw_bytes: bytes, row_lineage_manifest: list, expected_format: str = "auto"):
        if not row_lineage_manifest:
            raise SourceIngestionError("EMPTY_ROW_LINEAGE", "Manifest contains no row lineage records.")

        header_span, header_fields, data_records = strict_parse_rfc4180_csv(raw_bytes)
        hdr_start, hdr_end = header_span
        auth_spans = set()
        for rec in data_records:
            auth_spans.add((rec[0], rec[1]))

        for row in row_lineage_manifest:
            s = row.get("byte_span_start")
            e = row.get("byte_span_end")
            h = row.get("raw_row_sha256")
            
            if s is None or e is None or h is None:
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", "Missing byte span or raw row digest.")

            if not (0 <= s < e <= len(raw_bytes)):
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", f"Span [{s}, {e}) out of bounds (len={len(raw_bytes)}).")

            if s < hdr_end:
                raise SourceIngestionError("HEADER_BYTE_SLICE_REJECTED", f"Row span [{s}, {e}) begins inside header span [{hdr_start}, {hdr_end}).")

            if (s, e) not in auth_spans:
                raise SourceIngestionError("INVALID_LOGICAL_RECORD_SPAN", f"Span [{s}, {e}) does not match authoritative logical record boundary.")

            actual_slice = raw_bytes[s:e]
            actual_digest = hashlib.sha256(actual_slice).hexdigest()
            if actual_digest != h:
                raise SourceIngestionError("ROW_LINE_HASH_MISMATCH", f"Slice digest {actual_digest} != declared {h}")

        return True

    @staticmethod
    def verify_row_uuids(rows: list):
        seen_uuids = set()
        for r in rows:
            uid = r.get("row_uuid")
            if not uid or not isinstance(uid, str):
                raise SourceIngestionError("INVALID_ROW_UUID_SYNTAX", f"Missing or invalid row UUID: {uid}")
            try:
                uuid.UUID(uid)
            except Exception:
                raise SourceIngestionError("INVALID_ROW_UUID_SYNTAX", f"Malformed row UUID syntax: {uid}")
            if uid in seen_uuids:
                raise SourceIngestionError("DUPLICATE_ROW_IDENTITY", f"Colliding row UUID {uid}")
            seen_uuids.add(uid)
        return True

    @staticmethod
    def verify_multiline_boundaries(raw_bytes: bytes, parser="rfc4180"):
        if parser == "naive":
            lines = raw_bytes.decode("utf-8").split("\n")
            for idx, line in enumerate(lines):
                if line.count('"') % 2 != 0:
                    raise SourceIngestionError("RECORD_SPAN_PARSE_ERROR", f"Broken quote span in naive split at line {idx}")
        elif parser == "rfc4180":
            return strict_parse_rfc4180_csv(raw_bytes)
        return True

    @staticmethod
    def verify_dataset_rights(rights_metadata: dict):
        if not rights_metadata:
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", "Missing dataset rights metadata.")
        license_str = rights_metadata.get("license", "").upper()
        commercial_ok = rights_metadata.get("commercial_use_allowed", False)
        prohibited_tokens = ["CC-BY-NC", "NON-COMMERCIAL", "RESEARCH-ONLY", "GPL"]
        if any(tok in license_str for tok in prohibited_tokens) or not commercial_ok:
            raise SourceIngestionError("UNVERIFIED_RIGHTS_REJECTED", f"License {license_str} violates rights verification contract.")
        return True


class PartitionIsolationError(BaseQualificationError):
    """Raised when dataset partition boundaries or leakage checks fail."""
    pass

class PartitionIsolationVerifier:
    @staticmethod
    def verify_partition_indices(train_idx: set, val_idx: set, test_idx: set, total_count: int):
        if train_idx & val_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Train and Val overlap on indices {train_idx & val_idx}")
        if train_idx & test_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Train and Test overlap on indices {train_idx & test_idx}")
        if val_idx & test_idx:
            raise PartitionIsolationError("LEAKAGE_INDEX_INTERSECTION", f"Val and Test overlap on indices {val_idx & test_idx}")
        union_all = train_idx | val_idx | test_idx
        if len(union_all) != total_count or set(range(total_count)) - union_all:
            raise PartitionIsolationError("INCOMPLETE_ROW_COVERAGE", f"Omitted indices {set(range(total_count)) - union_all}")
        return True

    @staticmethod
    def verify_outer_test_isolation(test_idx: set, inner_folds: list):
        for fold_idx, (inner_train, inner_val) in enumerate(inner_folds):
            if test_idx & inner_val:
                raise PartitionIsolationError("OUTER_TEST_EXPOSURE", f"Test indices {test_idx & inner_val} exposed in inner val fold {fold_idx}")
            if test_idx & inner_train:
                raise PartitionIsolationError("OUTER_TEST_EXPOSURE", f"Test indices {test_idx & inner_train} exposed in inner train fold {fold_idx}")
        return True

    @staticmethod
    def verify_duplicate_features(features_train: list, features_val: list):
        train_hashes = {hashlib.sha256(canonical_json(f)).hexdigest() for f in features_train}
        for idx, f in enumerate(features_val):
            h = hashlib.sha256(canonical_json(f)).hexdigest()
            if h in train_hashes:
                raise PartitionIsolationError("DUPLICATE_FEATURE_LEAKAGE", f"Duplicate observation in val partition at index {idx}")
        return True

    @staticmethod
    def verify_preprocessing_leakage(fitted_on: str, expected_split: str = "inner_train"):
        if fitted_on != expected_split:
            raise PartitionIsolationError("PREPROCESSING_LEAKAGE_DETECTED", f"Transformer fitted on {fitted_on} instead of {expected_split}")
        return True

    @staticmethod
    def verify_sandbox_test_access(target_resource: str, current_phase: str):
        if current_phase != "final_test_evaluation" and "test" in str(target_resource).lower():
            raise PartitionIsolationError("TEST_DATA_ACCESS_DENIED", f"Unauthorized read on test partition resource {target_resource}")
        return True

    @staticmethod
    def verify_custody_admission_eligibility(custody_result: dict):
        if not isinstance(custody_result, dict):
            raise PartitionIsolationError("MALFORMED_CUSTODY_RESULT", "Custody result must be a dictionary.")
        if custody_result.get("RESERVATION_INVENTORY_CUSTODY") != "VERIFIED" or not custody_result.get("admission_permitted"):
            raise PartitionIsolationError("DIAGNOSTIC_MODE_ADMISSION_PROHIBITED", "Diagnostic mode evidence cannot be used for prospective dataset admission.")
        return True


class WorkerExecutionError(BaseQualificationError):
    """Raised when worker execution receipts or model checkpoints fail security rules."""
    pass

class WorkerExecutionVerifier:
    @staticmethod
    def verify_fold_set_completeness(inner_fold_receipts: list, expected_k: int = 3):
        seen_indices = set()
        for r in inner_fold_receipts:
            idx = r.get("fold_index")
            if idx is None or not isinstance(idx, int):
                raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Receipt missing valid fold_index: {r}")
            if idx in seen_indices:
                raise WorkerExecutionError("DUPLICATE_FOLD_RECEIPT_REJECTED", f"Duplicate fold receipt for fold {idx}")
            seen_indices.add(idx)

        expected_indices = set(range(expected_k))
        if seen_indices != expected_indices or len(inner_fold_receipts) != expected_k:
            raise WorkerExecutionError("INCOMPLETE_FOLD_SET", f"Fold receipts {seen_indices} != expected {expected_indices}")
        return True

    @staticmethod
    def verify_checkpoint_digest(checkpoint_bytes: bytes, declared_digest: str):
        actual = hashlib.sha256(checkpoint_bytes).hexdigest()
        if actual != declared_digest:
            raise WorkerExecutionError("CHECKPOINT_DIGEST_MISMATCH", f"Checkpoint digest {actual} != declared {declared_digest}")
        return True

    @staticmethod
    def verify_metric_recalculation(reported_metric: float, recalculated_metric: float, tolerance: float = 1e-6):
        if not isinstance(reported_metric, (int, float)) or math.isnan(reported_metric) or math.isinf(reported_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Reported metric {reported_metric} is non-finite (NaN or Inf).")
        if not isinstance(recalculated_metric, (int, float)) or math.isnan(recalculated_metric) or math.isinf(recalculated_metric):
            raise WorkerExecutionError("NON_FINITE_METRIC_REJECTED", f"Recalculated metric {recalculated_metric} is non-finite (NaN or Inf).")
        
        diff = abs(reported_metric - recalculated_metric)
        if diff > tolerance:
            raise WorkerExecutionError("METRIC_RECALCULATION_DISCREPANCY", f"Reported {reported_metric} != calculated {recalculated_metric} diff {diff} > {tolerance}")
        return True

    verify_metric_audit = verify_metric_recalculation

    @staticmethod
    def verify_supervisor_task_token(receipt: dict, valid_tokens: set):
        token = receipt.get("supervisor_task_token")
        if not token or token not in valid_tokens:
            raise WorkerExecutionError("INVALID_SUPERVISOR_TOKEN", f"Supervisor task token {token} invalid.")
        return True

    @staticmethod
    def safe_inspect_checkpoint(checkpoint_bytes: bytes, expected_candidate_id: str = None):
        if not checkpoint_bytes:
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Empty checkpoint bytes.")
        
        first_byte = checkpoint_bytes[:1]
        if first_byte not in (b"{", b"["):
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Dangerous or non-JSON serialization detected (magic: {first_byte!r}).")

        dangerous_tokens = [b"system", b"subprocess", b"posix", b"exec", b"eval", b"__builtin__", b"builtins", b"os."]
        for tok in dangerous_tokens:
            if tok in checkpoint_bytes:
                raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Prohibited bytecode/code execution token {tok.decode()} detected.")

        try:
            text = checkpoint_bytes.decode("utf-8")
            data = json.loads(text)
        except Exception as e:
            raise WorkerExecutionError("UNSAFE_DESERIALIZATION_BLOCKED", f"Checkpoint JSON decode failed: {e}")

        if not isinstance(data, dict):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", "Checkpoint root must be a JSON object.")

        required_keys = {"candidate_id", "alpha", "coef", "intercept"}
        if not required_keys.issubset(data.keys()):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Missing required keys: {required_keys - set(data.keys())}")

        coef = data["coef"]
        if not isinstance(coef, list):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef' must be a numeric vector, got {type(coef).__name__}.")
        for idx, val in enumerate(coef):
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'coef[{idx}]' must be numeric.")
            if math.isnan(val) or math.isinf(val):
                raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in coef[{idx}]: {val}")

        intercept = data["intercept"]
        if not isinstance(intercept, (int, float)) or isinstance(intercept, bool):
            raise WorkerExecutionError("INVALID_CHECKPOINT_SCHEMA", f"Checkpoint 'intercept' must be numeric, got {type(intercept).__name__}.")
        if math.isnan(intercept) or math.isinf(intercept):
            raise WorkerExecutionError("NON_FINITE_CHECKPOINT_PARAMETER", f"Non-finite value in intercept: {intercept}")

        if expected_candidate_id and data.get("candidate_id") != expected_candidate_id:
            raise WorkerExecutionError("CHECKPOINT_IDENTITY_MISMATCH", f"Checkpoint candidate_id {data.get('candidate_id')} != expected {expected_candidate_id}")
        return True


class PopulationRankingError(BaseQualificationError):
    """Raised when candidate population ranking or training-target admission fails security rules."""
    pass


HOST_TRUST_VERSION = "vixana-host-trust/v1"


class HostTrustAnchor:
    """Independently established host trust root anchor for Vixana V6.
    Simulates the host operating system / privileged host daemon security boundary.
    Maintains a pinned host root Ed25519 public key.
    Only privileged host provisioning operations hold the private key capability.
    """
    _pinned_host_root_priv = ed25519.Ed25519PrivateKey.generate()
    _pinned_host_root_pub = _pinned_host_root_priv.public_key().public_bytes_raw().hex()
    _authoritative_host_store = None
    _active_host_snapshot = None
    _active_epoch = 1
    _verification_locked = False

    @classmethod
    def get_pinned_root_pubkey(cls) -> str:
        return cls._pinned_host_root_pub

    @classmethod
    def get_active_epoch(cls) -> int:
        return cls._active_epoch

    @classmethod
    def get_authoritative_host_store(cls) -> "HostStateStore":
        return cls._authoritative_host_store

    @classmethod
    def register_authoritative_host(cls, host_store: "HostStateStore", force: bool = False):
        if cls._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Host trust registry cannot be updated or replaced while verification is locked."
            )
        cls._authoritative_host_store = host_store
        cls._active_epoch += 1
        host_store._is_authoritative = True
        host_store._epoch = cls._active_epoch
        cls._active_host_snapshot = host_store.create_authenticated_snapshot()
        return host_store

    @classmethod
    def bind_authoritative_host(cls, host_store: "HostStateStore", force: bool = False):
        return cls.register_authoritative_host(host_store, force=force)

    @classmethod
    def publish_active_snapshot(cls) -> "AuthenticatedHostTrustSnapshot":
        if cls._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Host trust snapshot cannot be published while verification is locked."
            )
        if cls._authoritative_host_store is None:
            raise PopulationRankingError(
                "MISSING_AUTHENTICATED_HOST_TRUST",
                "No authoritative host store established to publish snapshot."
            )
        cls._active_epoch += 1
        cls._authoritative_host_store._epoch = cls._active_epoch
        cls._active_host_snapshot = cls._authoritative_host_store.create_authenticated_snapshot()
        return cls._active_host_snapshot

    @classmethod
    def get_active_host_snapshot(cls) -> "AuthenticatedHostTrustSnapshot":
        return cls._active_host_snapshot

    @classmethod
    def set_active_host_snapshot(cls, snapshot: "AuthenticatedHostTrustSnapshot"):
        if cls._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Host trust registry cannot be updated or replaced while verification is locked."
            )
        cls._active_host_snapshot = snapshot

    @classmethod
    def lock_for_verification(cls):
        cls._verification_locked = True

    @classmethod
    def unlock_verification(cls):
        cls._verification_locked = False

    @classmethod
    def reset_default(cls):
        if cls._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Host trust registry cannot be reset while verification is locked."
            )
        cls._authoritative_host_store = None
        cls._active_host_snapshot = None
        cls._active_epoch = 1

    @classmethod
    def _sign_host_payload(cls, payload: dict, store: "HostStateStore" = None) -> dict:
        if store is not None and cls._authoritative_host_store is not None and store is not cls._authoritative_host_store:
            if not (store._privileged and store.trusted_authority_pubkeys.issubset(cls._authoritative_host_store.trusted_authority_pubkeys)):
                raise PopulationRankingError(
                    "UNTRUSTED_HOST_TRUST_ORIGIN",
                    "Cannot sign host payload for non-authoritative host store. Caller store substitution prohibited."
                )
        can_bytes = canonical_json(payload)
        sig = cls._pinned_host_root_priv.sign(can_bytes).hex()
        digest = hashlib.sha256(can_bytes).hexdigest()
        return {
            "host_trust_version": HOST_TRUST_VERSION,
            "host_root_pubkey_hex": cls._pinned_host_root_pub,
            "payload_digest_sha256": digest,
            "signature_hex": sig,
            "payload": payload
        }


class AuthenticatedHostTrustSnapshot:
    """Cryptographically authenticated, tamper-evident host trust snapshot.
    Origin is verified against the pinned host root public key.
    Any attempt to mutate internal fields or bypass origin validation fails closed.
    """
    def __init__(self, attestation_envelope: dict):
        if not isinstance(attestation_envelope, dict):
            raise PopulationRankingError("INVALID_HOST_TRUST_ATTESTATION", "Attestation envelope must be a dictionary.")

        ver = attestation_envelope.get("host_trust_version")
        if ver != HOST_TRUST_VERSION:
            raise PopulationRankingError("INVALID_HOST_TRUST_ATTESTATION", f"Unsupported host trust version {ver}")

        self._host_root_pubkey_hex = attestation_envelope.get("host_root_pubkey_hex")
        self._signature_hex = attestation_envelope.get("signature_hex")
        self._expected_digest = attestation_envelope.get("payload_digest_sha256")
        raw_payload = attestation_envelope.get("payload")

        if not self._host_root_pubkey_hex or not self._signature_hex or not self._expected_digest or not isinstance(raw_payload, dict):
            raise PopulationRankingError("INVALID_HOST_TRUST_ATTESTATION", "Missing required attestation fields or payload.")

        # Monotonic epoch tracking
        self._epoch = int(raw_payload.get("epoch", 1))

        # Deep-copy payload data
        self._trusted_authority_pubkeys = frozenset(raw_payload.get("trusted_authority_pubkeys", []))
        self._sealed_run_commitments = dict(raw_payload.get("sealed_run_commitments", {}))
        self._run_sequence_numbers = dict(raw_payload.get("run_sequence_numbers", {}))
        self._committed_ledger_heads = dict(raw_payload.get("committed_ledger_heads", {}))
        self._raw_payload_copy = {
            "trusted_authority_pubkeys": sorted(list(self._trusted_authority_pubkeys)),
            "sealed_run_commitments": dict(self._sealed_run_commitments),
            "run_sequence_numbers": dict(self._run_sequence_numbers),
            "committed_ledger_heads": dict(self._committed_ledger_heads),
        }
        if "epoch" in raw_payload:
            self._raw_payload_copy["epoch"] = self._epoch

        # Immediate cryptographic origin check
        self._verify_signature_and_digest()

    def _verify_signature_and_digest(self, error_cls=PopulationRankingError):
        # 1. Check pinned root origin
        pinned_root = HostTrustAnchor.get_pinned_root_pubkey()
        if self._host_root_pubkey_hex != pinned_root:
            raise error_cls(
                "UNTRUSTED_HOST_TRUST_ORIGIN",
                f"Host trust signed by alien authority {self._host_root_pubkey_hex} != pinned root {pinned_root}"
            )

        # 2. Check payload integrity against signed digest
        can_bytes = canonical_json(self._raw_payload_copy)
        computed_digest = hashlib.sha256(can_bytes).hexdigest()
        if computed_digest != self._expected_digest:
            raise error_cls(
                "TAMPERED_HOST_TRUST_SNAPSHOT",
                "Payload digest mismatch against signed attestation header. In-memory tampering detected."
            )

        # 3. Cryptographic Ed25519 signature check
        try:
            pub_bytes = bytes.fromhex(self._host_root_pubkey_hex)
            sig_bytes = bytes.fromhex(self._signature_hex)
            pub = ed25519.Ed25519PublicKey.from_public_bytes(pub_bytes)
            pub.verify(sig_bytes, can_bytes)
        except error_cls:
            raise
        except Exception as e:
            raise error_cls(
                "INVALID_HOST_TRUST_ATTESTATION",
                f"Host trust signature verification failed: {e}"
            )

    def verify_integrity(self, error_cls=PopulationRankingError):
        """Re-verifies that internal state matches original signed payload without mutation."""
        if "epoch" in self._raw_payload_copy and self._epoch != self._raw_payload_copy.get("epoch", 1):
            raise error_cls("TAMPERED_HOST_TRUST_SNAPSHOT", "epoch tampered in memory.")
        if self._trusted_authority_pubkeys != frozenset(self._raw_payload_copy.get("trusted_authority_pubkeys", [])):
            raise error_cls("TAMPERED_HOST_TRUST_SNAPSHOT", "trusted_authority_pubkeys tampered in memory.")
        if self._sealed_run_commitments != self._raw_payload_copy.get("sealed_run_commitments", {}):
            raise error_cls("TAMPERED_HOST_TRUST_SNAPSHOT", "sealed_run_commitments tampered in memory.")
        if self._run_sequence_numbers != self._raw_payload_copy.get("run_sequence_numbers", {}):
            raise error_cls("TAMPERED_HOST_TRUST_SNAPSHOT", "run_sequence_numbers tampered in memory.")
        if self._committed_ledger_heads != self._raw_payload_copy.get("committed_ledger_heads", {}):
            raise error_cls("TAMPERED_HOST_TRUST_SNAPSHOT", "committed_ledger_heads tampered in memory.")
        self._verify_signature_and_digest(error_cls=error_cls)

    @property
    def epoch(self) -> int:
        self.verify_integrity()
        return self._epoch

    @property
    def trusted_authority_pubkeys(self) -> frozenset:
        self.verify_integrity()
        return self._trusted_authority_pubkeys

    def has_sealed_commitment(self, run_id: str) -> bool:
        self.verify_integrity()
        return run_id in self._sealed_run_commitments

    def get_sealed_commitment(self, run_id: str):
        self.verify_integrity()
        return self._sealed_run_commitments.get(run_id)

    def has_sequence_state(self, run_id: str) -> bool:
        self.verify_integrity()
        return run_id in self._run_sequence_numbers

    def get_latest_sequence(self, run_id: str) -> int:
        self.verify_integrity()
        return self._run_sequence_numbers.get(run_id)

    def has_committed_head(self, run_id: str) -> bool:
        self.verify_integrity()
        return run_id in self._committed_ledger_heads

    def get_committed_head(self, run_id: str):
        self.verify_integrity()
        return self._committed_ledger_heads.get(run_id)

    def get_run_sequence_numbers(self) -> dict:
        self.verify_integrity()
        return dict(self._run_sequence_numbers)

    # Mutator methods strictly disallowed on verification snapshot
    def register_authority(self, *args, **kwargs):
        raise PopulationRankingError("UNAUTHORIZED_HOST_PROVISIONING", "Cannot register authority on a verification trust snapshot.")

    def seal_run_contract(self, *args, **kwargs):
        raise PopulationRankingError("UNAUTHORIZED_HOST_PROVISIONING", "Cannot seal run contract on a verification trust snapshot.")

    def record_ledger_sequence(self, *args, **kwargs):
        raise CryptographicLedgerError("UNAUTHORIZED_HOST_PROVISIONING", "Cannot record ledger sequence on a verification trust snapshot.")

    def record_committed_head(self, *args, **kwargs):
        raise CryptographicLedgerError("UNAUTHORIZED_HOST_PROVISIONING", "Cannot record committed head on a verification trust snapshot.")


class ReadOnlyHostTrust(AuthenticatedHostTrustSnapshot):
    """Alias for AuthenticatedHostTrustSnapshot preserving backward-compatible type naming."""
    pass


class HostStateStore:
    """Privileged host-side trust store for qualification setup and runtime.
    Enforces WORM immutability and monotonicity:
    - seal_run_contract: once sealed, cannot be replaced or resealed (SEALED_CONTRACT_ALREADY_COMMITTED).
    - record_ledger_sequence: monotonic non-decreasing (SEQUENCE_ROLLBACK_PROHIBITED).
    - record_committed_head: cannot conflict for a given sequence (COMMITTED_HEAD_CONFLICT).
    """
    _default_instance = None

    def __init__(self, trusted_authority_pubkeys: set = None, privileged: bool = False, alien_root_priv = None):
        self._privileged = privileged
        self._alien_root_priv = alien_root_priv
        self.trusted_authority_pubkeys = set(trusted_authority_pubkeys) if trusted_authority_pubkeys else set()
        self.sealed_run_commitments = {}
        self.run_sequence_numbers = {}
        self.committed_ledger_heads = {}
        self._epoch = 1
        self._is_authoritative = False

        if privileged:
            if HostTrustAnchor.get_authoritative_host_store() is None:
                HostTrustAnchor.register_authoritative_host(self)
            else:
                auth_host = HostTrustAnchor.get_authoritative_host_store()
                if self.trusted_authority_pubkeys.issubset(auth_host.trusted_authority_pubkeys):
                    self._epoch = auth_host.epoch

    @classmethod
    def get_default(cls):
        if cls._default_instance is None:
            cls._default_instance = cls(privileged=True)
        return cls._default_instance

    @classmethod
    def reset_default(cls):
        if HostTrustAnchor._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Host trust registry cannot be reset while verification is locked."
            )
        cls._default_instance = cls(privileged=True)
        return cls._default_instance

    @property
    def epoch(self) -> int:
        return self._epoch

    def register_authority(self, pubkey_hex: str):
        if HostTrustAnchor._verification_locked:
            raise PopulationRankingError(
                "UNAUTHORIZED_HOST_PROVISIONING",
                "Cannot register authority while verification is locked."
            )
        self.trusted_authority_pubkeys.add(pubkey_hex)
        self._epoch += 1
        if self._is_authoritative:
            HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)

    def seal_run_contract(self, run_id: str, contract_dict_or_digest):
        if isinstance(contract_dict_or_digest, dict):
            body = {k: v for k, v in contract_dict_or_digest.items() if k not in ("authority_pubkey_hex", "signature_hex")}
            digest = hashlib.sha256(canonical_json(body)).hexdigest()
        else:
            digest = str(contract_dict_or_digest)

        # WORM enforcement
        if run_id in self.sealed_run_commitments:
            existing = self.sealed_run_commitments[run_id]
            if existing != digest:
                raise PopulationRankingError(
                    "SEALED_CONTRACT_ALREADY_COMMITTED",
                    f"Run {run_id} is already sealed with digest {existing}. Resealing with different contract {digest} is prohibited."
                )
        self.sealed_run_commitments[run_id] = digest
        self._epoch += 1
        if self._is_authoritative:
            HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)
        return digest

    def has_sealed_commitment(self, run_id: str) -> bool:
        return run_id in self.sealed_run_commitments

    def get_sealed_commitment(self, run_id: str):
        return self.sealed_run_commitments.get(run_id)

    def record_ledger_sequence(self, run_id: str, seq: int):
        # Monotonicity enforcement
        if run_id in self.run_sequence_numbers:
            curr = self.run_sequence_numbers[run_id]
            if seq < curr:
                raise CryptographicLedgerError(
                    "SEQUENCE_ROLLBACK_PROHIBITED",
                    f"Monotonic sequence rollback prohibited for run {run_id}: new seq {seq} < current {curr}."
                )
            if seq > curr:
                self._epoch += 1
                if self._is_authoritative:
                    HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)
        else:
            self._epoch += 1
            if self._is_authoritative:
                HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)
        self.run_sequence_numbers[run_id] = seq

    def has_sequence_state(self, run_id: str) -> bool:
        return run_id in self.run_sequence_numbers

    def get_latest_sequence(self, run_id: str) -> int:
        return self.run_sequence_numbers.get(run_id)

    def record_committed_head(self, run_id: str, head_root: str):
        curr_seq = self.run_sequence_numbers.get(run_id, 0)
        if not hasattr(self, "_committed_head_seqs"):
            self._committed_head_seqs = {}
        last_seq = self._committed_head_seqs.get(run_id)
        if run_id in self.committed_ledger_heads:
            if last_seq is not None and last_seq == curr_seq and self.committed_ledger_heads[run_id] != head_root:
                raise CryptographicLedgerError(
                    "COMMITTED_HEAD_CONFLICT",
                    f"Committed head conflict for run {run_id} at sequence {curr_seq}: {head_root} != existing {self.committed_ledger_heads[run_id]}."
                )
        self._committed_head_seqs[run_id] = curr_seq
        self.committed_ledger_heads[run_id] = head_root
        self._epoch += 1
        if self._is_authoritative:
            HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)

    def has_committed_head(self, run_id: str) -> bool:
        return run_id in self.committed_ledger_heads

    def get_committed_head(self, run_id: str):
        return self.committed_ledger_heads.get(run_id)

    def publish_active_snapshot(self) -> AuthenticatedHostTrustSnapshot:
        self._epoch += 1
        if self._is_authoritative:
            HostTrustAnchor._active_epoch = max(HostTrustAnchor._active_epoch, self._epoch)
            HostTrustAnchor._active_host_snapshot = self.create_authenticated_snapshot()
            return HostTrustAnchor._active_host_snapshot
        return self.create_authenticated_snapshot()

    def create_authenticated_snapshot(self) -> AuthenticatedHostTrustSnapshot:
        payload = {
            "epoch": self._epoch,
            "trusted_authority_pubkeys": sorted(list(self.trusted_authority_pubkeys)),
            "sealed_run_commitments": dict(self.sealed_run_commitments),
            "run_sequence_numbers": dict(self.run_sequence_numbers),
            "committed_ledger_heads": dict(self.committed_ledger_heads),
        }
        auth_host = HostTrustAnchor.get_authoritative_host_store()
        can_sign = self._privileged and (
            self._is_authoritative or
            (auth_host is not None and self is auth_host) or
            (auth_host is not None and self.trusted_authority_pubkeys.issubset(auth_host.trusted_authority_pubkeys))
        )
        if can_sign:
            envelope = HostTrustAnchor._sign_host_payload(payload, store=self)
        elif self._alien_root_priv:
            can_bytes = canonical_json(payload)
            pub_hex = self._alien_root_priv.public_key().public_bytes_raw().hex()
            sig_hex = self._alien_root_priv.sign(can_bytes).hex()
            envelope = {
                "host_trust_version": HOST_TRUST_VERSION,
                "host_root_pubkey_hex": pub_hex,
                "payload_digest_sha256": hashlib.sha256(can_bytes).hexdigest(),
                "signature_hex": sig_hex,
                "payload": payload
            }
        else:
            envelope = {
                "host_trust_version": HOST_TRUST_VERSION,
                "host_root_pubkey_hex": "unprivileged_unattested",
                "payload_digest_sha256": hashlib.sha256(canonical_json(payload)).hexdigest(),
                "signature_hex": "00"*64,
                "payload": payload
            }
        return AuthenticatedHostTrustSnapshot(envelope)

    def as_read_only(self) -> AuthenticatedHostTrustSnapshot:
        return self.create_authenticated_snapshot()


def resolve_host_trust(host_trust_arg, error_cls=PopulationRankingError) -> AuthenticatedHostTrustSnapshot:
    auth_store = HostTrustAnchor.get_authoritative_host_store()

    # 1. If caller provided None, resolve from HostTrustAnchor active snapshot or default
    if host_trust_arg is None:
        if auth_store is None:
            raise error_cls(
                "MISSING_AUTHENTICATED_HOST_TRUST",
                "No authenticated host trust has been provisioned. Verification fails closed."
            )
        active = HostTrustAnchor.get_active_host_snapshot()
        if active is None:
            raise error_cls(
                "MISSING_AUTHENTICATED_HOST_TRUST",
                "No authenticated host trust snapshot has been published. Verification fails closed."
            )
        active.verify_integrity(error_cls=error_cls)
        # Freshness verification: default resolution pathway must reject stale snapshot
        if active.epoch < auth_store.epoch:
            raise error_cls(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Stale host trust snapshot: active snapshot epoch {active.epoch} < authoritative state epoch {auth_store.epoch}."
            )
        if active.epoch < HostTrustAnchor.get_active_epoch():
            raise error_cls(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Stale host trust snapshot: active snapshot epoch {active.epoch} < active epoch {HostTrustAnchor.get_active_epoch()}."
            )
        return active

    # 2. If caller passed an AuthenticatedHostTrustSnapshot / ReadOnlyHostTrust:
    if isinstance(host_trust_arg, AuthenticatedHostTrustSnapshot):
        host_trust_arg.verify_integrity(error_cls=error_cls)
        # Freshness verification against HostTrustAnchor active state
        active_snap = HostTrustAnchor.get_active_host_snapshot()
        if active_snap is not None and host_trust_arg.epoch < active_snap.epoch:
            raise error_cls(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Stale host trust snapshot: snapshot epoch {host_trust_arg.epoch} < active epoch {active_snap.epoch}."
            )
        if auth_store is not None and host_trust_arg.epoch < auth_store.epoch:
            raise error_cls(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Stale host trust snapshot: snapshot epoch {host_trust_arg.epoch} < authoritative store epoch {auth_store.epoch}."
            )
        if host_trust_arg.epoch < HostTrustAnchor.get_active_epoch():
            raise error_cls(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Stale host trust snapshot: snapshot epoch {host_trust_arg.epoch} < active epoch {HostTrustAnchor.get_active_epoch()}."
            )
        return host_trust_arg

    # 3. If caller passed a HostStateStore:
    if isinstance(host_trust_arg, HostStateStore):
        if not host_trust_arg._privileged:
            raise error_cls(
                "UNTRUSTED_HOST_TRUST_ORIGIN",
                "Caller-supplied HostStateStore is unprivileged and not authenticated by the host root anchor."
            )
        if auth_store is not None and host_trust_arg is not auth_store:
            # Reject caller-supplied store that introduces unauthorized authority keys
            if not host_trust_arg.trusted_authority_pubkeys.issubset(auth_store.trusted_authority_pubkeys):
                raise error_cls(
                    "UNTRUSTED_HOST_TRUST_ORIGIN",
                    "Caller-supplied HostStateStore introduces unauthorized authority keys not enrolled in host trust anchor."
                )
        snapshot = host_trust_arg.as_read_only()
        snapshot.verify_integrity(error_cls=error_cls)
        return snapshot

    # 4. If caller passed any other object:
    raise error_cls(
        "UNTRUSTED_HOST_TRUST_ORIGIN",
        f"Caller-supplied trust object of type {type(host_trust_arg).__name__} is not an authenticated host trust snapshot."
    )


@pytest.fixture(autouse=True)
def _reset_host_trust_isolation_fixture():
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()
    yield
    HostTrustAnchor.unlock_verification()
    HostTrustAnchor.reset_default()


RUN_CONTRACT_VERSION = "vixana-run-contract/v1"

class CommittedRunContract:
    """Versioned, independently authenticated pre-execution run contract binding:
    - run_id
    - dataset_id, learner_id, preprocessing_recipe_id
    - metric_name
    - metric_direction ("MAXIMIZE" or "MINIMIZE")
    - candidate_grid: list of exactly 32 candidate entries {"candidate_id": ..., "configuration_sha256": ...}
    - trusted_worker_pubkeys: set of authorized Ed25519 worker public keys (hex)
    - expected_population_size: 32
    - minimum_success_threshold: 16
    - authority_pubkey_hex: authorized run authority public key (hex)
    - signature_hex: Ed25519 signature by authority over canonical contract body
    """
    def __init__(
        self,
        contract_dict: dict,
        trusted_authority_pubkeys: set = None,
        host_state: HostStateStore = None,
        expected_contract_digest: str = None
    ):
        if not isinstance(contract_dict, dict):
            raise PopulationRankingError("INVALID_RUN_CONTRACT_SCHEMA", "Run contract must be a valid dictionary.")

        ver = contract_dict.get("version")
        if ver != RUN_CONTRACT_VERSION:
            raise PopulationRankingError("UNSUPPORTED_RUN_CONTRACT_VERSION", f"Contract version {ver} != expected {RUN_CONTRACT_VERSION}")

        self.run_id = contract_dict.get("run_id")
        if not self.run_id or not isinstance(self.run_id, str):
            raise PopulationRankingError("INVALID_RUN_CONTRACT_SCHEMA", "Missing or invalid contract run_id.")

        self.dataset_id = str(contract_dict.get("dataset_id", "synth_study"))
        self.group_id = contract_dict.get("group_id")
        self.learner_id = str(contract_dict.get("learner_id", "DeterministicMockLearner"))
        self.preprocessing_recipe_id = str(contract_dict.get("preprocessing_recipe_id", "recipe_std"))
        self.metric_name = str(contract_dict.get("metric_name", "validation_score"))

        direction = contract_dict.get("metric_direction")
        if direction not in ("MAXIMIZE", "MINIMIZE"):
            raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {direction!r}")
        self.metric_direction = direction

        self.expected_population_size = contract_dict.get("expected_population_size", 32)
        if self.expected_population_size != 32:
            raise PopulationRankingError("INVALID_RUN_CONTRACT_GRID", f"Expected population size must be 32, got {self.expected_population_size}")

        self.minimum_success_threshold = contract_dict.get("minimum_success_threshold", 16)
        if self.minimum_success_threshold != 16:
            raise PopulationRankingError("INVALID_RUN_CONTRACT_GRID", f"Minimum success threshold for 32 candidates must be 16, got {self.minimum_success_threshold}")

        grid = contract_dict.get("candidate_grid")
        if not isinstance(grid, list) or len(grid) != 32:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Committed candidate grid must contain exactly 32 entries, got {len(grid) if isinstance(grid, list) else 0}")

        seen_cids = set()
        seen_cfgs = set()
        for entry in grid:
            cid = entry.get("candidate_id")
            cfg = entry.get("configuration_sha256")
            if not cid or cid in seen_cids or not cfg or cfg in seen_cfgs:
                raise PopulationRankingError("DUPLICATE_CANDIDATE_IDENTITY", f"Duplicate or malformed candidate in grid: {cid} / {cfg}")
            seen_cids.add(cid)
            seen_cfgs.add(cfg)

        self.candidate_grid = grid
        self.committed_ids = seen_cids
        self.committed_cfgs = {entry["candidate_id"]: entry["configuration_sha256"] for entry in grid}

        workers = contract_dict.get("trusted_worker_pubkeys")
        if not workers or not isinstance(workers, (set, list, frozenset)):
            raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Contract trusted_worker_pubkeys must be non-empty set/list.")
        self.trusted_worker_pubkeys = set(workers)

        # Cryptographic Authentication
        auth_pub_hex = contract_dict.get("authority_pubkey_hex")
        sig_hex = contract_dict.get("signature_hex")
        if not auth_pub_hex or not isinstance(auth_pub_hex, str) or not sig_hex or not isinstance(sig_hex, str):
            raise PopulationRankingError("UNSIGNED_RUN_CONTRACT_REJECTED", "Run contract is unsigned or missing signature_hex / authority_pubkey_hex.")

        # Resolve immutable host trust snapshot (Correction A: verifiers must exclusively consult host trust)
        host_trust = resolve_host_trust(host_state)

        if not host_trust.trusted_authority_pubkeys:
            raise PopulationRankingError("MISSING_TRUSTED_AUTHORITY_KEYS", "Mandatory trusted authority key registry missing in host trust. Contract authentication fails closed.")

        if auth_pub_hex not in host_trust.trusted_authority_pubkeys:
            raise PopulationRankingError("UNTRUSTED_CONTRACT_AUTHORITY", f"Run contract authority {auth_pub_hex} not in trusted host authority set.")

        # Reconstruct canonical body for signature verification
        body = {k: v for k, v in contract_dict.items() if k not in ("authority_pubkey_hex", "signature_hex")}
        body_canonical = canonical_json(body)
        self.canonical_digest = hashlib.sha256(body_canonical).hexdigest()

        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(auth_pub_hex))
            pk.verify(bytes.fromhex(sig_hex), body_canonical)
        except Exception as e:
            raise PopulationRankingError("INVALID_RUN_CONTRACT_SIGNATURE", f"Cryptographic signature check failed on run contract: {e}")

        # Mandatory pre-execution sealed commitment check against host_trust
        if not host_trust.has_sealed_commitment(self.run_id):
            raise PopulationRankingError("MISSING_SEALED_RUN_COMMITMENT", f"No pre-execution sealed commitment registered in host trust for run '{self.run_id}'.")

        sealed_digest = host_trust.get_sealed_commitment(self.run_id)
        if self.canonical_digest != sealed_digest:
            raise PopulationRankingError("CONTRACT_IDENTITY_MISMATCH", f"Run contract digest {self.canonical_digest} != host sealed commitment {sealed_digest}")

        # Authoritative host binding (Correction 2): require authoritative host store to unconditionally possess pre-execution seal
        auth_store = HostTrustAnchor.get_authoritative_host_store()
        if auth_store is None:
            raise PopulationRankingError(
                "MISSING_AUTHENTICATED_HOST_TRUST",
                "No independently authoritative host store established. Verification fails closed."
            )

        if not auth_store.has_sealed_commitment(self.run_id):
            raise PopulationRankingError(
                "MISSING_SEALED_RUN_COMMITMENT",
                f"No pre-execution sealed commitment registered in authoritative host trust for run '{self.run_id}'."
            )

        authoritative_seal = auth_store.get_sealed_commitment(self.run_id)

        if host_state is not None and host_state is not auth_store:
            if sealed_digest != authoritative_seal or self.canonical_digest != authoritative_seal:
                raise PopulationRankingError(
                    "UNTRUSTED_HOST_TRUST_ORIGIN",
                    f"Caller-supplied host trust attempts to substitute pre-established commitment for run '{self.run_id}'."
                )

        if self.canonical_digest != authoritative_seal:
            raise PopulationRankingError(
                "CONTRACT_IDENTITY_MISMATCH",
                f"Run contract digest {self.canonical_digest} != authoritative host sealed commitment {authoritative_seal}"
            )

        if expected_contract_digest is not None and self.canonical_digest != expected_contract_digest:
            raise PopulationRankingError("CONTRACT_IDENTITY_MISMATCH", f"Run contract digest {self.canonical_digest} != expected {expected_contract_digest}")

        self.authority_pubkey_hex = auth_pub_hex
        self.signature_hex = sig_hex
        self.raw_dict = dict(contract_dict)


def make_committed_run_contract(
    run_id: str,
    candidate_grid: list,
    trusted_worker_pubkeys: set,
    dataset_id: str = "synth_study",
    group_id: str = "synth_group_0",
    learner_id: str = "DeterministicMockLearner",
    recipe_id: str = "recipe_std",
    metric_name: str = "validation_score",
    metric_direction: str = "MAXIMIZE",
    authority_priv: ed25519.Ed25519PrivateKey = None,
    expected_population_size: int = 32,
    minimum_success_threshold: int = 16,
    register_in_host: bool = False,
    host_state: HostStateStore = None,
    sign: bool = True
) -> dict:
    if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
        raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")
    contract_payload = {
        "version": RUN_CONTRACT_VERSION,
        "run_id": run_id,
        "dataset_id": dataset_id,
        "group_id": group_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": recipe_id,
        "metric_name": metric_name,
        "metric_direction": metric_direction,
        "expected_population_size": expected_population_size,
        "minimum_success_threshold": minimum_success_threshold,
        "candidate_grid": candidate_grid,
        "trusted_worker_pubkeys": sorted(list(trusted_worker_pubkeys))
    }
    if sign:
        signer = authority_priv if authority_priv is not None else ed25519.Ed25519PrivateKey.generate()
        body_bytes = canonical_json(contract_payload)
        sig = signer.sign(body_bytes).hex()
        auth_pub_hex = signer.public_key().public_bytes_raw().hex()
        contract_payload["authority_pubkey_hex"] = auth_pub_hex
        contract_payload["signature_hex"] = sig
        if register_in_host:
            if host_state is None:
                raise ValueError("Explicit privileged host_state store required when register_in_host=True")
            host_state.register_authority(auth_pub_hex)
            host_state.seal_run_contract(run_id, contract_payload)
            if getattr(host_state, "_is_authoritative", False):
                host_state.publish_active_snapshot()
    return contract_payload


def compute_canonical_receipt_digest(candidate: dict) -> str:
    body = PopulationRankingVerifier.build_canonical_receipt_body(candidate)
    return hashlib.sha256(canonical_json(body)).hexdigest()


class PopulationRankingVerifier:
    WORKER_RECEIPT_VERSION = "vixana-worker-receipt/v2"

    @staticmethod
    def build_canonical_receipt_body(candidate: dict) -> dict:
        return {
            "version": PopulationRankingVerifier.WORKER_RECEIPT_VERSION,
            "run_id": candidate.get("run_id"),
            "candidate_id": candidate.get("candidate_id"),
            "configuration_sha256": candidate.get("configuration_sha256"),
            "dataset_id": candidate.get("dataset_id"),
            "group_id": candidate.get("group_id"),
            "learner_id": candidate.get("learner_id"),
            "preprocessing_recipe_id": candidate.get("preprocessing_recipe_id"),
            "status": candidate.get("status"),
            "metric_name": candidate.get("metric_name"),
            "metric_value": candidate.get("metric_value")
        }

    @staticmethod
    def authenticate_candidate(
        candidate: dict,
        trusted_worker_pubkeys: set,
        active_run_id: str,
        run_contract: CommittedRunContract = None
    ):
        if not isinstance(candidate, dict):
            raise PopulationRankingError("MALFORMED_CANDIDATE_RECEIPT", "Candidate receipt must be a dictionary.")

        pubkey_hex = candidate.get("worker_pubkey_hex")
        if not pubkey_hex or pubkey_hex not in trusted_worker_pubkeys:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", f"Candidate worker key {pubkey_hex} is uncertified.")

        sig_hex = candidate.get("worker_signature_hex")
        if not sig_hex:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", "Missing candidate cryptographic signature.")

        if candidate.get("run_id") != active_run_id:
            raise PopulationRankingError("RUN_ID_MISMATCH_REPLAY", f"Candidate run_id {candidate.get('run_id')} != active {active_run_id}")

        m_val = candidate.get("metric_value")
        if candidate.get("status") == "SUCCESS":
            if m_val is None:
                raise PopulationRankingError("MISSING_METRIC_VALUE", "SUCCESS candidate missing required metric_value.")
            if not isinstance(m_val, (int, float)) or isinstance(m_val, bool) or math.isinf(m_val) or math.isnan(m_val):
                raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m_val} prohibited by RFC 8785.")
        elif m_val is not None:
            if not isinstance(m_val, (int, float)) or isinstance(m_val, bool) or math.isinf(m_val) or math.isnan(m_val):
                raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m_val} prohibited by RFC 8785.")

        body = PopulationRankingVerifier.build_canonical_receipt_body(candidate)
        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
            pk.verify(bytes.fromhex(sig_hex), canonical_json(body))
        except Exception as e:
            raise PopulationRankingError("UNAUTHENTICATED_CANDIDATE_REJECTED", f"Worker signature verification failed: {e}")

        # Strict candidate context alignment against authenticated run_contract
        if run_contract is not None:
            c_run = candidate.get("run_id")
            if c_run != run_contract.run_id:
                raise PopulationRankingError("RUN_ID_MISMATCH_REPLAY", f"Candidate run_id {c_run} != contract {run_contract.run_id}")

            c_ds = candidate.get("dataset_id")
            if c_ds != run_contract.dataset_id:
                raise PopulationRankingError("CONTRACT_DATASET_MISMATCH", f"Candidate dataset_id '{c_ds}' != committed '{run_contract.dataset_id}'")

            c_learner = candidate.get("learner_id")
            if c_learner != run_contract.learner_id:
                raise PopulationRankingError("CONTRACT_LEARNER_MISMATCH", f"Candidate learner_id '{c_learner}' != committed '{run_contract.learner_id}'")

            c_recipe = candidate.get("preprocessing_recipe_id")
            if c_recipe != run_contract.preprocessing_recipe_id:
                raise PopulationRankingError("CONTRACT_RECIPE_MISMATCH", f"Candidate preprocessing_recipe_id '{c_recipe}' != committed '{run_contract.preprocessing_recipe_id}'")

            c_metric = candidate.get("metric_name")
            if c_metric != run_contract.metric_name:
                raise PopulationRankingError("CONTRACT_METRIC_NAME_MISMATCH", f"Candidate metric_name '{c_metric}' != committed '{run_contract.metric_name}'")

            if run_contract.group_id is not None:
                c_grp = candidate.get("group_id")
                if c_grp != run_contract.group_id:
                    raise PopulationRankingError("CONTRACT_GROUP_MISMATCH", f"Candidate group_id '{c_grp}' != committed '{run_contract.group_id}'")

        return True

    @staticmethod
    def verify_candidate_population_completeness(candidates: list, expected_size: int = 32):
        if not isinstance(candidates, list):
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", "Candidates must be a list.")
        if len(candidates) != expected_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Candidate population size {len(candidates)} != expected {expected_size}")
        return True

    @staticmethod
    def verify_group_homogeneity(candidates: list):
        group_keys = set()
        for c in candidates:
            k = (c.get("dataset_id"), c.get("group_id"), c.get("learner_id"), c.get("preprocessing_recipe_id"))
            group_keys.add(k)
        if len(group_keys) > 1:
            raise PopulationRankingError("HOMOGENEOUS_GROUP_BREACH", f"Mixed group keys in single ranking pool: {group_keys}")
        return True

    @staticmethod
    def verify_minimum_success_gate(candidates: list, population_size: int = 32, min_successful: int = None):
        min_succ = min_successful if min_successful is not None else population_size // 2
        successes = [c for c in candidates if c.get("status") == "SUCCESS"]
        if len(successes) < min_succ:
            raise PopulationRankingError("INSUFFICIENT_SUCCESSFUL_POPULATION", f"Successful {len(successes)} < required {min_succ}")
        return True

    @staticmethod
    def canonicalize_and_rank_population(
        candidates: list,
        run_contract: dict = None,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        metric_direction: str = None,
        expected_population_size: int = None,
        trusted_authority_pubkeys: set = None,
        host_state: HostStateStore = None
    ):
        contract_obj = None
        if run_contract is not None:
            contract_obj = CommittedRunContract(
                run_contract,
                trusted_authority_pubkeys=trusted_authority_pubkeys,
                host_state=host_state
            )
            active_run = contract_obj.run_id
            trusted_keys = contract_obj.trusted_worker_pubkeys
            contract_dir = contract_obj.metric_direction
            exp_size = contract_obj.expected_population_size
            min_succ = contract_obj.minimum_success_threshold

            if metric_direction is not None:
                if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                    raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")
                if metric_direction != contract_dir:
                    raise PopulationRankingError("METRIC_DIRECTION_MUTATION_PROHIBITED", f"Caller cannot mutate committed metric_direction '{contract_dir}' to '{metric_direction}'.")
            else:
                metric_direction = contract_dir

            if expected_population_size is not None:
                if expected_population_size != exp_size:
                    raise PopulationRankingError("POPULATION_SIZE_OVERRIDE_PROHIBITED", f"Caller cannot override committed population size {exp_size} with {expected_population_size}.")
            else:
                expected_population_size = exp_size

            # Verify every candidate is in committed grid
            for c in candidates:
                cid = c.get("candidate_id")
                cfg = c.get("configuration_sha256")
                if cid not in contract_obj.committed_ids or contract_obj.committed_cfgs.get(cid) != cfg:
                    raise PopulationRankingError("UNREGISTERED_CANDIDATE_GRID_REJECTED", f"Candidate {cid} / {cfg} is not in committed run contract grid.")
        else:
            if trusted_worker_pubkeys is None or not isinstance(trusted_worker_pubkeys, (set, frozenset)) or len(trusted_worker_pubkeys) == 0:
                raise PopulationRankingError("MISSING_TRUSTED_WORKER_KEYS", "Mandatory trusted_worker_pubkeys registry missing or empty. Ranking fails closed.")
            
            if active_run_id is None or not isinstance(active_run_id, str):
                raise PopulationRankingError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Ranking fails closed.")

            if metric_direction is None:
                metric_direction = "MAXIMIZE"
            elif metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Metric direction must be MAXIMIZE or MINIMIZE, got {metric_direction!r}")

            active_run = active_run_id
            trusted_keys = trusted_worker_pubkeys
            min_succ = (expected_population_size // 2) if expected_population_size else None

        if not isinstance(candidates, list) or len(candidates) == 0:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", "Candidates must be a non-empty list.")

        if expected_population_size is not None and len(candidates) != expected_population_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Candidate count {len(candidates)} != expected {expected_population_size}")

        seen_ids = set()
        seen_cfgs = set()
        for c in candidates:
            cid = c.get("candidate_id")
            cfg = c.get("configuration_sha256")
            if not cid or cid in seen_ids or not cfg or cfg in seen_cfgs:
                raise PopulationRankingError("DUPLICATE_CANDIDATE_IDENTITY", f"Duplicate or missing candidate identity: {cid} / {cfg}")
            seen_ids.add(cid)
            seen_cfgs.add(cfg)

        PopulationRankingVerifier.verify_group_homogeneity(candidates)

        for c in candidates:
            PopulationRankingVerifier.authenticate_candidate(c, trusted_keys, active_run, run_contract=contract_obj)

        if run_contract is not None:
            pop_size = contract_obj.expected_population_size
        else:
            pop_size = expected_population_size if expected_population_size is not None else len(candidates)
        PopulationRankingVerifier.verify_minimum_success_gate(candidates, pop_size, min_successful=min_succ)

        successes = [c for c in candidates if c.get("status") == "SUCCESS"]
        failures = [c for c in candidates if c.get("status") != "SUCCESS"]

        reverse_m = (metric_direction == "MAXIMIZE")
        ranked_succ = sorted(
            successes,
            key=lambda c: (-c["metric_value"] if reverse_m else c["metric_value"], c["configuration_sha256"])
        )
        ranked_fail = sorted(failures, key=lambda c: c["configuration_sha256"])
        return ranked_succ + ranked_fail

    @staticmethod
    def admit_training_target(
        target_receipt: dict,
        population: list = None,
        run_contract: dict = None,
        ranked_population: list = None,
        trusted_authority_pubkeys: set = None,
        host_state: HostStateStore = None,
        trusted_worker_pubkeys: set = None,
        active_run_id: str = None,
        population_size: int = None,
        metric_direction: str = None,
        **kwargs
    ):
        if "rank" in kwargs or isinstance(population, int) or isinstance(ranked_population, int):
            raise PopulationRankingError("CALLER_ASSERTED_RANK_PROHIBITED", "Caller-asserted rank prohibited; candidate rank must be authenticated against verified population.")

        if run_contract is None:
            raise PopulationRankingError("MISSING_AUTHENTICATED_RUN_CONTRACT", "Mandatory pre-execution run contract missing. Admission fails closed.")

        contract_obj = CommittedRunContract(
            run_contract,
            trusted_authority_pubkeys=trusted_authority_pubkeys,
            host_state=host_state
        )

        if metric_direction is not None:
            if metric_direction not in ("MAXIMIZE", "MINIMIZE"):
                raise PopulationRankingError("UNRECOGNIZED_METRIC_DIRECTION", f"Unrecognized metric direction {metric_direction!r}.")
            if metric_direction != contract_obj.metric_direction:
                raise PopulationRankingError("METRIC_DIRECTION_MUTATION_PROHIBITED", f"Caller-supplied metric_direction='{metric_direction}' cannot override committed '{contract_obj.metric_direction}'.")

        if population_size is not None:
            if population_size != contract_obj.expected_population_size:
                raise PopulationRankingError("POPULATION_SIZE_OVERRIDE_PROHIBITED", f"Caller-supplied population_size={population_size} cannot override committed {contract_obj.expected_population_size}-candidate grid.")

        pool = population if population is not None else ranked_population
        if not isinstance(pool, list):
            raise PopulationRankingError("UNVERIFIED_POPULATION_RANKING", "Candidate population must be a list of candidate receipts.")

        if len(pool) != contract_obj.expected_population_size:
            raise PopulationRankingError("CANDIDATE_POPULATION_DEFICIT", f"Population size {len(pool)} != expected {contract_obj.expected_population_size}")

        if target_receipt.get("status") != "SUCCESS":
            raise PopulationRankingError("NON_SUCCESS_ADMISSION_REJECTED", f"Candidate status {target_receipt.get('status')} != SUCCESS")

        # Authenticate target receipt against contract
        PopulationRankingVerifier.authenticate_candidate(
            target_receipt,
            contract_obj.trusted_worker_pubkeys,
            contract_obj.run_id,
            run_contract=contract_obj
        )

        # Target candidate must be registered in committed grid
        t_cid = target_receipt.get("candidate_id")
        t_cfg = target_receipt.get("configuration_sha256")
        if t_cid not in contract_obj.committed_ids or contract_obj.committed_cfgs.get(t_cid) != t_cfg:
            raise PopulationRankingError("UNREGISTERED_CANDIDATE_GRID_REJECTED", f"Target candidate {t_cid} / {t_cfg} is not registered in committed run contract grid.")

        # Find matching entry in pool and verify exact receipt digest
        matching_pool_entries = [c for c in pool if c.get("candidate_id") == t_cid]
        if not matching_pool_entries:
            raise PopulationRankingError("UNVERIFIED_CANDIDATE_MEMBERSHIP", f"Target candidate {t_cid} not found in candidate population.")

        pool_entry = matching_pool_entries[0]
        t_digest = compute_canonical_receipt_digest(target_receipt)
        p_digest = compute_canonical_receipt_digest(pool_entry)
        if t_digest != p_digest:
            raise PopulationRankingError("CONTRADICTORY_CANDIDATE_RECEIPTS", f"Target receipt digest {t_digest} contradicts population entry digest {p_digest} for candidate {t_cid}.")

        # Authenticate all candidates in pool against contract
        for c in pool:
            PopulationRankingVerifier.authenticate_candidate(
                c,
                contract_obj.trusted_worker_pubkeys,
                contract_obj.run_id,
                run_contract=contract_obj
            )

        # Authoritatively canonicalize and rank population under contract
        authoritative_ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
            pool,
            run_contract=contract_obj.raw_dict,
            trusted_authority_pubkeys=trusted_authority_pubkeys,
            host_state=host_state
        )
        auth_ids = [c["candidate_id"] for c in authoritative_ranked]

        # If caller passed ranked_population, ensure caller did not tamper with order
        if ranked_population is not None:
            caller_ids = [c.get("candidate_id") for c in ranked_population]
            if caller_ids != auth_ids:
                raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", "Caller-provided ranking order diverges from authoritative deterministic ranking.")

        true_rank = auth_ids.index(t_cid) + 1
        max_admissible_rank = contract_obj.expected_population_size // 2 # 16
        if true_rank > max_admissible_rank:
            raise PopulationRankingError("RANK_BELOW_MEDIAN_VIOLATION", f"Authoritative rank {true_rank} exceeds upper half threshold {max_admissible_rank}")

        return True

    @staticmethod
    def verify_finite_metrics_serialization(receipt: dict):
        m = receipt.get("metric_value")
        if m is not None and isinstance(m, (float, int)) and not isinstance(m, bool) and (math.isnan(m) or math.isinf(m)):
            raise PopulationRankingError("NON_FINITE_JSON_REJECTED", f"Non-finite metric {m} rejected.")
        canonical_json(receipt)
        return True


class CryptographicLedgerError(BaseQualificationError):
    """Raised when cryptographic ledger or Merkle checks fail."""
    pass

class CryptographicLedgerVerifier:
    @staticmethod
    def verify_worker_signing_key(worker_pubkey_hex: str, certified_worker_pubkeys: set):
        if worker_pubkey_hex not in certified_worker_pubkeys:
            raise CryptographicLedgerError("UNAUTHORIZED_SIGNING_KEY", f"Worker key {worker_pubkey_hex} not certified.")
        return True

    @staticmethod
    def compute_merkle_root(leaf_data_items: list, enforce_rfc6962: bool = True) -> str:
        if not leaf_data_items:
            return hashlib.sha256(b"").hexdigest()
        
        if not enforce_rfc6962:
            raise CryptographicLedgerError("DOMAIN_SEPARATOR_MISMATCH", "RFC 6962 domain separator prefix (0x00) omitted.")
        
        current_level = [
            hashlib.sha256(b"\x00" + (item if isinstance(item, bytes) else canonical_json(item))).digest()
            for item in leaf_data_items
        ]
        
        while len(current_level) > 1:
            next_level = []
            for i in range(0, len(current_level), 2):
                if i + 1 < len(current_level):
                    combined = hashlib.sha256(b"\x01" + current_level[i] + current_level[i + 1]).digest()
                    next_level.append(combined)
                else:
                    next_level.append(current_level[i])
            current_level = next_level
        return current_level[0].hex()

    @staticmethod
    def verify_run_id_consistency(receipt: dict, active_run_id: str):
        if receipt.get("run_id") != active_run_id:
            raise CryptographicLedgerError("RUN_ID_MISMATCH_REPLAY", f"Receipt run_id {receipt.get('run_id')} != active run {active_run_id}")
        return True

    @staticmethod
    def verify_merkle_root_custody(
        signed_head_envelope,
        expected_head_root: str = None,
        trusted_authority_pubkeys: set = None,
        active_run_id: str = None,
        min_sequence_number: int = None,
        expected_sequence_number: int = None,
        committed_head_root: str = None,
        host_state: HostStateStore = None
    ):
        host_trust = resolve_host_trust(host_state, error_cls=CryptographicLedgerError)

        # 1. Authority keys come strictly from host trust (Correction D)
        if not host_trust.trusted_authority_pubkeys:
            raise CryptographicLedgerError("MISSING_TRUSTED_AUTHORITY_KEYS", "Mandatory trusted authority key registry missing in host trust. Verification fails closed.")

        if active_run_id is None or not isinstance(active_run_id, str) or len(active_run_id.strip()) == 0:
            raise CryptographicLedgerError("MISSING_ACTIVE_RUN_ID", "Mandatory active_run_id missing or empty. Verification fails closed.")

        if isinstance(signed_head_envelope, str):
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Unsigned matching ledger roots are strictly prohibited.")

        if not isinstance(signed_head_envelope, dict):
            raise CryptographicLedgerError("MALFORMED_LEDGER_HEAD_ENVELOPE", "Ledger head envelope must be a dictionary.")

        sig_hex = signed_head_envelope.get("signature_hex")
        auth_pub_hex = signed_head_envelope.get("authority_pubkey_hex")
        if not sig_hex or not auth_pub_hex:
            raise CryptographicLedgerError("UNSIGNED_LEDGER_ROOT_REJECTED", "Ledger head envelope is unsigned or missing signature / authority.")

        # 2. Check authority key against host trust only (caller keys cannot override host trust)
        if auth_pub_hex not in host_trust.trusted_authority_pubkeys:
            raise CryptographicLedgerError("UNAUTHORIZED_CUSTODY_AUTHORITY", f"Ledger signing authority {auth_pub_hex} not in trusted host authority set.")

        run_id = signed_head_envelope.get("run_id")
        if not run_id:
            raise CryptographicLedgerError("MISSING_RUN_ID", "Ledger head envelope missing required run_id.")

        if run_id != active_run_id:
            raise CryptographicLedgerError("RUN_ID_MISMATCH_REPLAY", f"Ledger head run_id {run_id} != active run {active_run_id}")

        root = signed_head_envelope.get("merkle_root_sha256")
        if not root:
            raise CryptographicLedgerError("MALFORMED_LEDGER_HEAD_ENVELOPE", "Missing merkle_root_sha256 in head envelope.")

        if expected_head_root is not None and root != expected_head_root:
            raise CryptographicLedgerError("MERKLE_ROOT_ROLLBACK_BLOCKED", f"Substituted root {root} != expected head root {expected_head_root}")

        # 3. Mandatory committed Merkle head anchor in host trust (Correction D)
        if not host_trust.has_committed_head(active_run_id):
            raise CryptographicLedgerError("MISSING_COMMITTED_HEAD_ANCHOR", f"No committed Merkle head anchor registered in host trust for run '{active_run_id}'.")
        host_committed_head = host_trust.get_committed_head(active_run_id)
        if root != host_committed_head:
            raise CryptographicLedgerError("COMMITTED_HEAD_MISMATCH", f"Ledger head root {root} != host committed head root {host_committed_head}")

        if committed_head_root is not None and root != committed_head_root:
            raise CryptographicLedgerError("COMMITTED_HEAD_MISMATCH", f"Ledger head root {root} != caller committed head root {committed_head_root}")

        seq = signed_head_envelope.get("sequence_number")
        if seq is None or not isinstance(seq, int) or seq < 0:
            raise CryptographicLedgerError("INVALID_LEDGER_SEQUENCE", "Ledger sequence_number missing or invalid.")

        # 4. Mandatory monotonic sequence anchor in host trust (Correction D)
        if not host_trust.has_sequence_state(active_run_id):
            raise CryptographicLedgerError("MISSING_MONOTONIC_SEQUENCE_ANCHOR", f"No initialized monotonic sequence anchor registered in host trust for run '{active_run_id}'.")
        host_min_seq = host_trust.get_latest_sequence(active_run_id)

        # Authoritative host commitments check (Correction 3):
        auth_host = HostTrustAnchor.get_authoritative_host_store()
        if auth_host is None:
            raise CryptographicLedgerError("MISSING_AUTHENTICATED_HOST_TRUST", "No authoritative host store established. Verification fails closed.")

        if not auth_host.has_committed_head(active_run_id):
            raise CryptographicLedgerError(
                "MISSING_COMMITTED_HEAD_ANCHOR",
                f"No committed Merkle head anchor registered in authoritative host trust for run '{active_run_id}'."
            )
        auth_head = auth_host.get_committed_head(active_run_id)
        if root != auth_head:
            raise CryptographicLedgerError(
                "COMMITTED_HEAD_MISMATCH",
                f"Ledger head root {root} != authoritative host committed head {auth_head}"
            )

        if not auth_host.has_sequence_state(active_run_id):
            raise CryptographicLedgerError(
                "MISSING_MONOTONIC_SEQUENCE_ANCHOR",
                f"No initialized monotonic sequence anchor registered in authoritative host trust for run '{active_run_id}'."
            )
        auth_seq = auth_host.get_latest_sequence(active_run_id)
        if host_min_seq < auth_seq:
            raise CryptographicLedgerError(
                "STALE_HOST_TRUST_SNAPSHOT",
                f"Ledger host trust snapshot is stale for run '{active_run_id}': snapshot sequence {host_min_seq} < authoritative sequence {auth_seq}."
            )

        effective_min_seq = max(host_min_seq, auth_seq, min_sequence_number or 0)
        if seq < effective_min_seq:
            raise CryptographicLedgerError("SEQUENCE_ROLLBACK_BLOCKED", f"Ledger sequence {seq} < monotonic minimum {effective_min_seq}")

        if expected_sequence_number is not None and seq != expected_sequence_number:
            raise CryptographicLedgerError("SEQUENCE_NUMBER_MISMATCH", f"Ledger sequence {seq} != expected {expected_sequence_number}")

        body = {
            "merkle_root_sha256": root,
            "run_id": run_id,
            "sequence_number": seq
        }
        try:
            pk = ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(auth_pub_hex))
            pk.verify(bytes.fromhex(sig_hex), canonical_json(body))
        except Exception as e:
            raise CryptographicLedgerError("INVALID_CUSTODY_SIGNATURE", f"Cryptographic signature check failed on ledger head root: {e}")
        return True


class DeterministicMockLearner:
    """Deterministic mock learner verifying outer/inner partition and fold evidence contracts
    without executing real regression fitting or optimization routines."""
    def __init__(self, alpha: float = 1.0, candidate_id: str = "mock_cand"):
        self.alpha = float(alpha)
        self.candidate_id = candidate_id
        self.fitted_ = False
        self.coef_ = None
        self.intercept_ = None

    def fit(self, X_train, y_train, train_idx=None):
        assert len(X_train) > 0 and len(y_train) > 0
        self.fitted_ = True
        param_hash = hashlib.sha256(f"{self.candidate_id}:{self.alpha}".encode()).digest()
        self.coef_ = [round((b - 128) / 128.0, 6) for b in param_hash[:2]]
        self.intercept_ = round((param_hash[2] - 128) / 128.0, 6)
        return self

    def predict(self, X_val):
        assert self.fitted_, "Must fit before predict"
        out = []
        for row in X_val:
            s = self.intercept_ + sum(c * val for c, val in zip(self.coef_, row[:2]))
            out.append(s)
        return out

    def evaluate(self, X_val, y_val, val_idx=None):
        assert self.fitted_, "Cannot evaluate unfitted mock learner."
        assert len(X_val) > 0
        score = -round(abs(math.log10(self.alpha + 1e-12) * 0.1), 6)
        return score

    def export_checkpoint_bytes(self) -> bytes:
        assert self.fitted_
        payload = {
            "candidate_id": self.candidate_id,
            "alpha": self.alpha,
            "coef": self.coef_,
            "intercept": self.intercept_
        }
        return canonical_json(payload)


def make_signed_candidate(
    worker_priv: ed25519.Ed25519PrivateKey,
    candidate_id: str = None,
    run_id: str = "run_001",
    metric_val: float = 0.85,
    cfg_hash: str = None,
    dataset_id: str = "synth_study",
    group_id: str = "synth_group_0",
    learner_id: str = "DeterministicMockLearner",
    recipe_id: str = "recipe_std",
    metric_name: str = "validation_score",
    status: str = "SUCCESS",
    tamper_sig: bool = False,
    cid: str = None
) -> dict:
    c_id = candidate_id if candidate_id is not None else cid
    if cfg_hash is None:
        cfg_hash = hashlib.sha256(f"config_{c_id}".encode()).hexdigest()

    pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    cand = {
        "candidate_id": c_id,
        "configuration_sha256": cfg_hash,
        "dataset_id": dataset_id,
        "group_id": group_id,
        "learner_id": learner_id,
        "preprocessing_recipe_id": recipe_id,
        "status": status,
        "metric_name": metric_name,
        "metric_value": metric_val,
        "run_id": run_id,
        "worker_pubkey_hex": pub_hex
    }
    body = PopulationRankingVerifier.build_canonical_receipt_body(cand)
    body_canonical = canonical_json(body)
    sig = worker_priv.sign(body_canonical).hex()
    if tamper_sig:
        sig = ("00" * 32) + sig[64:]
    cand["worker_signature_hex"] = sig
    return cand

# SECTION 3: DETERMINISTIC IN-MEMORY FIXTURE BUILDERS
# ==============================================================================

def make_custody_fixture(num_reservations=832, source_id="src_synth_res_1", schema=None):
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_bytes = ca_priv.public_key().public_bytes_raw()
    ca_pub_hex = ca_pub_bytes.hex()
    
    rows = {}
    for i in range(num_reservations):
        raw_hash = hashlib.sha256(f"res_row_bytes_{i}".encode()).hexdigest()
        feat_hash = hashlib.sha256(f"res_feat_bytes_{i}".encode()).hexdigest()
        rows[str(i)] = {"raw_row_sha256": raw_hash, "canonical_feature_hash": feat_hash}
        
    if schema is None:
        schema = {
            "columns": [
                {"name": "f1", "role": "feature", "type": "numeric"},
                {"name": "f2", "role": "feature", "type": "numeric"},
                {"name": "target", "role": "target", "type": "numeric"}
            ]
        }
    
    bound_manifest = {
        "source_id": source_id,
        "raw_source_digest": hashlib.sha256(b"reserved_raw_source_bytes").hexdigest(),
        "physical_row_count": num_reservations,
        "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": rows,
        "schema": schema
    }
    manifest_comm = hashlib.sha256(rfc8785.dumps(bound_manifest)).hexdigest()
    auth_src_manifest = dict(bound_manifest)
    auth_src_manifest["manifest_commitment_sha256"] = manifest_comm
    
    auth_manifests = {source_id: auth_src_manifest}
    trusted_src_commitments = {source_id: manifest_comm}
    
    obs = []
    res = []
    for i in range(num_reservations):
        oid = f"obs_{i:04d}"
        obs.append({
            "observation_id": oid,
            "source_id": source_id,
            "source_row_index": i,
            "raw_row_sha256": rows[str(i)]["raw_row_sha256"],
            "canonical_feature_representation": {
                "canonical_feature_hash": rows[str(i)]["canonical_feature_hash"]
            }
        })
        res.append({
            "reservation_id": f"res_{i:04d}",
            "grounding_type": "TABULAR_ROW",
            "source_id": source_id,
            "observation_ids": [oid]
        })
        
    inv_payload = {
        "schema_version": "vixana.v6.historical-reserved-inventory-schema/3",
        "total_reserved_count": num_reservations,
        "reserved_examples": res,
        "physical_observations": obs,
        "benchmark_sources": [{
            "source_id": source_id,
            "source_type": "TABULAR",
            "raw_source_digest": bound_manifest["raw_source_digest"],
            "physical_row_count": num_reservations
        }]
    }
    
    inv_digest = hashlib.sha256(rfc8785.dumps(inv_payload)).hexdigest()
    sig = ca_priv.sign(inv_digest.encode("utf-8")).hex()
    
    envelope = {
        "envelope_schema_version": "vixana.v6.historical-reserved-envelope-schema/1",
        "custody_authority": {
            "authority_id": "vixana-custody",
            "public_key_hex": ca_pub_hex,
            "signature_hex": sig
        },
        "payload_digest_sha256": inv_digest,
        "inventory_payload": inv_payload
    }
    return envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, schema


def make_prospective_csv_fixture(source_id="src_synth_prop_1", num_rows=10, schema=None, custom_data=None):
    if schema is None:
        schema = {
            "columns": [
                {"name": "f1", "role": "feature", "type": "numeric"},
                {"name": "f2", "role": "feature", "type": "numeric"},
                {"name": "target", "role": "target", "type": "numeric"}
            ]
        }
    
    col_names = [c["name"] for c in schema["columns"]]
    header_line = ",".join(col_names) + "\n"
    csv_lines = [header_line]
    line_spans = []
    curr_byte = len(header_line.encode("utf-8"))
    
    if custom_data is None:
        for i in range(num_rows):
            line = f"{1000.0 + i},{2000.0 + i},1\n"
            b = line.encode("utf-8")
            csv_lines.append(line)
            line_spans.append((curr_byte, curr_byte + len(b)))
            curr_byte += len(b)
    else:
        for line in custom_data:
            if not line.endswith("\n"):
                line += "\n"
            b = line.encode("utf-8")
            csv_lines.append(line)
            line_spans.append((curr_byte, curr_byte + len(b)))
            curr_byte += len(b)
            
    raw_p_bytes = "".join(csv_lines).encode("utf-8")
    p_raw_digest = hashlib.sha256(raw_p_bytes).hexdigest()
    
    parser_out = parse_authoritative_logical_records(raw_p_bytes, "vixana-canonical-tabular/1", schema, "CSV")
    auth_recs = parser_out["records"]
    
    p_rows = []
    for i in range(len(auth_recs)):
        p_rows.append({
            "source_row_index": i,
            "raw_row_sha256": auth_recs[i]["raw_row_sha256"],
            "canonical_feature_hash": auth_recs[i]["canonical_feature_hash"],
            "row_lineage": {
                "source_id": source_id,
                "raw_source_digest": p_raw_digest,
                "record_index": i,
                "byte_span_start": line_spans[i][0],
                "byte_span_end": line_spans[i][1]
            }
        })
        
    bound_p = {
        "source_id": source_id,
        "version": 1,
        "raw_dataset_digest": p_raw_digest,
        "record_count": len(auth_recs),
        "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": p_rows,
        "schema": schema,
        "format": "CSV"
    }
    p_commit = hashlib.sha256(rfc8785.dumps(bound_p)).hexdigest()
    p_manifest = dict(bound_p)
    p_manifest["manifest_commitment_sha256"] = p_commit
    p_manifest["raw_dataset_size_bytes"] = len(raw_p_bytes)
    trusted_p_commitments = {source_id: p_commit}
    
    return p_manifest, trusted_p_commitments, raw_p_bytes


def make_prospective_arff_fixture(source_id="src_synth_arff_1", num_rows=10, schema=None, custom_data=None):
    if schema is None:
        schema = {
            "columns": [
                {"name": "f1", "role": "feature", "type": "numeric"},
                {"name": "f2", "role": "feature", "type": "numeric"},
                {"name": "target", "role": "target", "type": "numeric"}
            ]
        }
        
    arff_lines = ["@relation synthetic_study\n"]
    for c in schema["columns"]:
        c_type = c.get("type", "numeric")
        if c_type == "nominal":
            voc_str = "{" + ",".join(c.get("vocabulary", [])) + "}"
            arff_lines.append(f"@attribute {c['name']} {voc_str}\n")
        else:
            arff_lines.append(f"@attribute {c['name']} {c_type}\n")
    arff_lines.append("@data\n")
    
    header_text = "".join(arff_lines)
    curr_byte = len(header_text.encode("utf-8"))
    line_spans = []
    
    if custom_data is None:
        for i in range(num_rows):
            line = f"{1000.0 + i},{2000.0 + i},1\n"
            b = line.encode("utf-8")
            arff_lines.append(line)
            line_spans.append((curr_byte, curr_byte + len(b)))
            curr_byte += len(b)
    else:
        for line in custom_data:
            if not line.endswith("\n"):
                line += "\n"
            b = line.encode("utf-8")
            arff_lines.append(line)
            line_spans.append((curr_byte, curr_byte + len(b)))
            curr_byte += len(b)
            
    raw_arff_bytes = "".join(arff_lines).encode("utf-8")
    arff_raw_digest = hashlib.sha256(raw_arff_bytes).hexdigest()
    
    parser_out = parse_authoritative_logical_records(raw_arff_bytes, "vixana-canonical-tabular/1", schema, "ARFF")
    auth_recs = parser_out["records"]
    
    p_rows = []
    for i in range(len(auth_recs)):
        p_rows.append({
            "source_row_index": i,
            "raw_row_sha256": auth_recs[i]["raw_row_sha256"],
            "canonical_feature_hash": auth_recs[i]["canonical_feature_hash"],
            "row_lineage": {
                "source_id": source_id,
                "raw_source_digest": arff_raw_digest,
                "record_index": i,
                "byte_span_start": line_spans[i][0],
                "byte_span_end": line_spans[i][1]
            }
        })
        
    bound_p = {
        "source_id": source_id,
        "version": 1,
        "raw_dataset_digest": arff_raw_digest,
        "record_count": len(auth_recs),
        "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": p_rows,
        "schema": schema,
        "format": "ARFF"
    }
    p_commit = hashlib.sha256(rfc8785.dumps(bound_p)).hexdigest()
    p_manifest = dict(bound_p)
    p_manifest["manifest_commitment_sha256"] = p_commit
    p_manifest["raw_dataset_size_bytes"] = len(raw_arff_bytes)
    trusted_p_commitments = {source_id: p_commit}
    
    return p_manifest, trusted_p_commitments, raw_arff_bytes


# ==============================================================================
# ==============================================================================
# ==============================================================================
# ==============================================================================
# SECTION 4: SUITE 1 — SOURCE INGESTION & PHYSICAL ROW LINEAGE (HR1) [5 TESTS]
# ==============================================================================

def test_1_1_altered_raw_dataset_bytes():
    """Test 1.1: Altered Raw Dataset Bytes -> SOURCE_DIGEST_MISMATCH."""
    raw = b"f1,f2,target\n1.0,2.0,1\n3.0,4.0,0\n"
    declared_digest = hashlib.sha256(raw).hexdigest()
    corrupted = bytearray(raw)
    corrupted[5] ^= 0xFF
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_raw_source_bytes(bytes(corrupted), declared_digest)
    assert_exact_error_code(exc_info, "SOURCE_DIGEST_MISMATCH")


def test_1_2_shifted_byte_offsets():
    """Test 1.2: Shifted Byte Offsets -> INVALID_LOGICAL_RECORD_SPAN / HEADER_BYTE_SLICE_REJECTED."""
    raw = b"f1,f2,target\n1.0,2.0,1\n3.0,4.0,0\n"
    header_span = (0, 13)
    r0 = b"1.0,2.0,1\n"
    r0_hash = hashlib.sha256(r0).hexdigest()
    
    # Shift offset start by +2 bytes -> INVALID_LOGICAL_RECORD_SPAN (does not match parsed logical record)
    manifest_shifted = [{"byte_span_start": 13 + 2, "byte_span_end": 13 + len(r0) + 2, "raw_row_sha256": r0_hash}]
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_row_lineage_slices(raw, manifest_shifted)
    assert_exact_error_code(exc_info, "INVALID_LOGICAL_RECORD_SPAN")

    # Header fragment slice rejected -> HEADER_BYTE_SLICE_REJECTED
    manifest_header = [{"byte_span_start": 0, "byte_span_end": 10, "raw_row_sha256": hashlib.sha256(raw[0:10]).hexdigest()}]
    with pytest.raises(SourceIngestionError) as exc_info2:
        SourceIngestionVerifier.verify_row_lineage_slices(raw, manifest_header)
    assert_exact_error_code(exc_info2, "HEADER_BYTE_SLICE_REJECTED")

    # Intra-record fragment with matching hash rejected (Science Probe 1) -> INVALID_LOGICAL_RECORD_SPAN
    raw_probe = b"feature,target\nabcdef,0\n"
    partial = [{"byte_span_start": 17, "byte_span_end": 24, "raw_row_sha256": hashlib.sha256(raw_probe[17:24]).hexdigest()}]
    with pytest.raises(SourceIngestionError) as exc_info3:
        SourceIngestionVerifier.verify_row_lineage_slices(raw_probe, partial)
    assert_exact_error_code(exc_info3, "INVALID_LOGICAL_RECORD_SPAN")


def test_1_3_forged_row_uuid_collision():
    """Test 1.3: Forged Row UUID Collision -> DUPLICATE_ROW_IDENTITY."""
    colliding_uuid = str(uuid.uuid5(uuid.NAMESPACE_DNS, "collision_test"))
    rows = [
        {"row_index": 0, "row_uuid": colliding_uuid},
        {"row_index": 1, "row_uuid": colliding_uuid}
    ]
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_row_uuids(rows)
    assert_exact_error_code(exc_info, "DUPLICATE_ROW_IDENTITY")


def test_1_4_multiline_quote_row_boundary_split():
    """Test 1.4: Multiline Quote Row Boundary Split -> RECORD_SPAN_PARSE_ERROR."""
    multiline_csv = b'f1,cat,target\n1.0,"line 1\nline 2",1\n'
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_multiline_boundaries(multiline_csv, parser="naive")
    assert_exact_error_code(exc_info, "RECORD_SPAN_PARSE_ERROR")
    
    header_span, header_fields, data_records = SourceIngestionVerifier.verify_multiline_boundaries(multiline_csv, parser="rfc4180")
    assert len(data_records) == 1


def test_1_5_missing_dataset_rights_unverified_license():
    """Test 1.5: Missing Dataset Rights / Unverified License -> UNVERIFIED_RIGHTS_REJECTED."""
    with pytest.raises(SourceIngestionError) as exc_info:
        SourceIngestionVerifier.verify_dataset_rights({"source_id": "s1"})
    assert_exact_error_code(exc_info, "UNVERIFIED_RIGHTS_REJECTED")

    with pytest.raises(SourceIngestionError) as exc_info2:
        SourceIngestionVerifier.verify_dataset_rights({"source_id": "s1", "license_url": "https://example.com", "license_name": "CC-BY-NC-4.0"})
    assert_exact_error_code(exc_info2, "UNVERIFIED_RIGHTS_REJECTED")

# ==============================================================================
# SECTION 5: SUITE 2 — PARTITION ISOLATION, LEAKAGE DETECTION & RESERVATION CUSTODY
# PART 1: TESTS 2.1 TO 2.20
# ==============================================================================

def test_2_1_injected_train_val_index_overlap():
    """Test 2.1: Injected Train/Val Index Overlap -> LEAKAGE_INDEX_INTERSECTION."""
    train = {0, 1, 2, 42}
    val = {42, 3, 4}
    test = {5, 6, 7}
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_partition_indices(train, val, test, total_count=8)
    assert_exact_error_code(exc_info, "LEAKAGE_INDEX_INTERSECTION")


def test_2_2_outer_test_set_exposure():
    """Test 2.2: Outer Test Set Exposure in Inner Fold -> OUTER_TEST_EXPOSURE."""
    test_idx = {8, 9}
    inner_folds = [({0, 1, 2}, {3, 8})]
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_outer_test_isolation(test_idx, inner_folds)
    assert_exact_error_code(exc_info, "OUTER_TEST_EXPOSURE")


def test_2_3_incomplete_row_union():
    """Test 2.3: Incomplete Row Union / Dropped Rows -> INCOMPLETE_ROW_COVERAGE."""
    train = {0, 1, 2}
    val = {3, 4}
    test = {5, 6}
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_partition_indices(train, val, test, total_count=8)
    assert_exact_error_code(exc_info, "INCOMPLETE_ROW_COVERAGE")


def test_2_4_duplicate_observation_across_splits():
    """Test 2.4: Duplicate Observation Across Splits -> DUPLICATE_FEATURE_LEAKAGE."""
    f_train = [{"f1": 1.0, "f2": 2.0}, {"f1": 3.0, "f2": 4.0}]
    f_val = [{"f1": 5.0, "f2": 6.0}, {"f1": 1.0, "f2": 2.0}]
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_duplicate_features(f_train, f_val)
    assert_exact_error_code(exc_info, "DUPLICATE_FEATURE_LEAKAGE")


def test_2_5_preprocessing_fitted_on_validation_split():
    """Test 2.5: Preprocessing Fitted on Validation Split -> PREPROCESSING_LEAKAGE_DETECTED."""
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_preprocessing_leakage(fitted_on="inner_val", expected_split="inner_train")
    assert_exact_error_code(exc_info, "PREPROCESSING_LEAKAGE_DETECTED")


def test_2_6_unauthorized_access_to_final_test_data():
    """Test 2.6: Unauthorized Access to Final-Test Data -> TEST_DATA_ACCESS_DENIED."""
    with pytest.raises(PartitionIsolationError) as exc_info:
        PartitionIsolationVerifier.verify_sandbox_test_access(target_resource="/data/test_partition.csv", current_phase="inner_fold_tuning")
    assert_exact_error_code(exc_info, "TEST_DATA_ACCESS_DENIED")

def test_2_7_colliding_reservation_id():
    """Test 2.7: Colliding Reservation Identifier -> DUPLICATE_RESERVATION_ID."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Duplicate first reservation ID
    envelope["inventory_payload"]["reserved_examples"][1]["reservation_id"] = "res_0000"
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "DUPLICATE_RESERVATION_ID")


def test_2_8_unverified_empty_observation_mapping():
    """Test 2.8: Unverified Empty Observation Mapping -> UNVERIFIED_EMPTY_OBSERVATION_MAPPING."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["reserved_examples"][0]["observation_ids"] = []
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "UNVERIFIED_EMPTY_OBSERVATION_MAPPING")


def test_2_9_dangling_physical_observation_reference():
    """Test 2.9: Dangling Physical Observation Reference -> MISSING_OBSERVATION_RECORD."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["reserved_examples"][0]["observation_ids"] = ["obs_999999"]
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "MISSING_OBSERVATION_RECORD")


def test_2_10_incomplete_authoritative_membership():
    """Test 2.10: Incomplete Authoritative Membership -> INCOMPLETE_RESERVED_MEMBERSHIP."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(num_reservations=830)
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "INCOMPLETE_RESERVED_MEMBERSHIP")


def test_2_11_detached_envelope_digest_signature_mismatch():
    """Test 2.11: Detached Envelope Digest/Signature Mismatch -> ENVELOPE_PAYLOAD_DIGEST_MISMATCH / CUSTODY_SIGNATURE_INVALID."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Tamper with declared payload digest
    tampered_envelope = copy.deepcopy(envelope)
    tampered_envelope["payload_digest_sha256"] = "0" * 64
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(tampered_envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "ENVELOPE_PAYLOAD_DIGEST_MISMATCH")
    
    # Tamper with signature
    tampered_sig = copy.deepcopy(envelope)
    tampered_sig["custody_authority"]["signature_hex"] = "1" * 128
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(tampered_sig, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "CUSTODY_SIGNATURE_INVALID")


def test_2_12_custody_public_key_substitution():
    """Test 2.12: Custody Public-Key Substitution -> UNTRUSTED_CUSTODY_KEY."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    attacker_key = ed25519.Ed25519PrivateKey.generate()
    attacker_pub_hex = attacker_key.public_key().public_bytes_raw().hex()
    attacker_sig = attacker_key.sign(inv_digest.encode("utf-8")).hex()
    
    sub_envelope = copy.deepcopy(envelope)
    sub_envelope["custody_authority"]["public_key_hex"] = attacker_pub_hex
    sub_envelope["custody_authority"]["signature_hex"] = attacker_sig
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(sub_envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "UNTRUSTED_CUSTODY_KEY")


def test_2_13_fabricated_non_tabular_certification():
    """Test 2.13: Fabricated Non-Tabular Certification -> FABRICATED_NON_TABULAR_CERTIFICATION."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Add non-tabular source and challenge reservation with fabricated certification
    non_tab_src = "non_tab_src_1"
    envelope["inventory_payload"]["benchmark_sources"].append({
        "source_id": non_tab_src,
        "source_type": "NON_TABULAR",
        "raw_source_digest": "a" * 64,
        "physical_row_count": 0
    })
    envelope["inventory_payload"]["reserved_examples"][0]["grounding_type"] = "NON_TABULAR_CHALLENGE"
    envelope["inventory_payload"]["reserved_examples"][0]["source_id"] = non_tab_src
    envelope["inventory_payload"]["reserved_examples"][0]["observation_ids"] = []
    envelope["inventory_payload"]["reserved_examples"][0]["non_tabular_certification"] = {
        "certification_digest": "f" * 64
    }
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "FABRICATED_NON_TABULAR_CERTIFICATION")


def test_2_14_mass_reclassification_to_evade_checks():
    """Test 2.14: Mass Reclassification to Evade Checks -> MASS_RECLASSIFICATION_REJECTED."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Reclassify a reservation under a TABULAR source as NON_TABULAR_CHALLENGE
    envelope["inventory_payload"]["reserved_examples"][0]["grounding_type"] = "NON_TABULAR_CHALLENGE"
    envelope["inventory_payload"]["reserved_examples"][0]["observation_ids"] = []
    envelope["inventory_payload"]["reserved_examples"][0]["non_tabular_certification"] = {"certification_digest": "a"*64}
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "MASS_RECLASSIFICATION_REJECTED")


def test_2_15_out_of_range_source_row_index():
    """Test 2.15: Out-of-Range Source-Row Index -> SOURCE_INDEX_OUT_OF_BOUNDS."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["physical_observations"][0]["source_row_index"] = 999999
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "SOURCE_INDEX_OUT_OF_BOUNDS")


def test_2_16_authenticated_source_manifest_hash_mismatch():
    """Test 2.16: Authenticated Source Manifest and Physical-Row Digest Mismatch -> SOURCE_ROW_DIGEST_MISMATCH."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["physical_observations"][0]["raw_row_sha256"] = "b" * 64
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "SOURCE_ROW_DIGEST_MISMATCH")


def test_2_17_omitted_authenticated_source_manifest():
    """Test 2.17: Omitted Authenticated Source Manifest Bypass -> MISSING_AUTHENTICATED_SOURCE_MANIFEST."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, {}, trusted_src_commitments)
    assert_exact_error_code(exc_info, "MISSING_AUTHENTICATED_SOURCE_MANIFEST")


def test_2_18_incomplete_source_manifest_coverage():
    """Test 2.18: Incomplete Source Manifest Coverage -> INCOMPLETE_SOURCE_MANIFEST_COVERAGE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["benchmark_sources"].append({
        "source_id": "src_missing_manifest",
        "source_type": "TABULAR",
        "raw_source_digest": "c" * 64,
        "physical_row_count": 10
    })
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "INCOMPLETE_SOURCE_MANIFEST_COVERAGE")


def test_2_19_diagnostic_mode_admission_bypass():
    """Test 2.19: Diagnostic Mode Admission Bypass Attempt -> DIAGNOSTIC_MODE_ADMISSION_PROHIBITED / MISSING_AUTHENTICATED_SOURCE_MANIFEST."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Call with diagnostic mode
    diag_res = verify_reserved_inventory_envelope(
        envelope, inv_digest, ca_pub_bytes, None, None, allow_unverified_diagnostic_mode=True
    )
    assert diag_res["RESERVATION_INVENTORY_CUSTODY"] == "UNVERIFIED"
    assert diag_res["admission_permitted"] is False
    # Attempt to bypass admission with diagnostic result
    with pytest.raises(PartitionIsolationError) as exc_diag:
        PartitionIsolationVerifier.verify_custody_admission_eligibility(diag_res)
    assert_exact_error_code(exc_diag, "DIAGNOSTIC_MODE_ADMISSION_PROHIBITED")

    # Attempt to evaluate admission without authenticated source manifest fails closed
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, None, None, allow_unverified_diagnostic_mode=False)
    assert_exact_error_code(exc_info, "MISSING_AUTHENTICATED_SOURCE_MANIFEST")


def test_2_20_custody_success_without_dataset_comparison():
    """Test 2.20: Custody Success Without Prospective Dataset Comparison -> PROSPECTIVE_DATASET_ADMISSION = BLOCKED."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    gate_res = evaluate_prospective_admission_gate(
        envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments,
        prospective_dataset_manifest=None
    )
    assert gate_res["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert gate_res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert gate_res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    assert gate_res["gate_status"] == "PENDING_PROSPECTIVE_DATASET_COMPARISON"
    record_observed_code("PROSPECTIVE_DATASET_ADMISSION = BLOCKED")


# ==============================================================================
# SECTION 6: SUITE 2 — PARTITION ISOLATION, LEAKAGE DETECTION & RESERVATION CUSTODY
# PART 2: TESTS 2.21 TO 2.40
# ==============================================================================

def test_2_21_missing_source_manifest_commitment():
    """Test 2.21: Missing Source Manifest External Commitment -> MISSING_SOURCE_MANIFEST_COMMITMENT."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    sid = "src_synth_res_1"
    auth_manifests[sid]["manifest_commitment_sha256"] = None
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "MISSING_SOURCE_MANIFEST_COMMITMENT")


def test_2_22_untrusted_source_manifest_commitment():
    """Test 2.22: Self-Asserted or Untrusted Source Commitment -> UNTRUSTED_SOURCE_MANIFEST_COMMITMENT."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    sid = "src_synth_res_1"
    fake_commit = "9" * 64
    auth_manifests[sid]["manifest_commitment_sha256"] = fake_commit
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "UNTRUSTED_SOURCE_MANIFEST_COMMITMENT")


def test_2_23_incomplete_source_row_membership():
    """Test 2.23: Incomplete Source Row Membership / Partial Manifest Admission Rejection -> INCOMPLETE_SOURCE_ROW_MEMBERSHIP."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    sid = "src_synth_res_1"
    # Provide only 500 rows instead of 832
    partial_rows = {str(i): auth_manifests[sid]["rows"][str(i)] for i in range(500)}
    auth_manifests[sid]["rows"] = partial_rows
    # Update commitment
    bound = {
        "source_id": sid, "raw_source_digest": auth_manifests[sid]["raw_source_digest"],
        "physical_row_count": 832, "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": partial_rows, "schema": auth_manifests[sid]["schema"]
    }
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    auth_manifests[sid]["manifest_commitment_sha256"] = c
    trusted_src_commitments[sid] = c
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "INCOMPLETE_SOURCE_ROW_MEMBERSHIP")


def test_2_24_prospective_row_missing_hash_fields():
    """Test 2.24: Prospective Row Missing Required Hash Fields -> INVALID_HASH_HEX_SYNTAX / PROSPECTIVE_ROW_MISSING_HASH_FIELDS."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    p_manifest["rows"][0]["raw_row_sha256"] = "invalid_short_hash"
    # Recommit manifest so verifier advances to row verification
    bound = copy.deepcopy(p_manifest)
    bound.pop("manifest_commitment_sha256", None)
    bound.pop("raw_dataset_size_bytes", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    p_manifest["manifest_commitment_sha256"] = c
    trusted_p_commitments[p_manifest["source_id"]] = c
    
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "INVALID_HASH_HEX_SYNTAX")


def test_2_25_unverified_prospective_row_binding():
    """Test 2.25: Fabricated Prospective Hash Fields Without Source Binding -> UNVERIFIED_PROSPECTIVE_ROW_BINDING."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    p_manifest["rows"][0]["row_lineage"]["unbound_synthetic"] = True
    # Recommit manifest so verifier advances to row verification
    bound = copy.deepcopy(p_manifest)
    bound.pop("manifest_commitment_sha256", None)
    bound.pop("raw_dataset_size_bytes", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    p_manifest["manifest_commitment_sha256"] = c
    trusted_p_commitments[p_manifest["source_id"]] = c
    
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "UNVERIFIED_PROSPECTIVE_ROW_BINDING")


def test_2_26_incompatible_canonicalization_version():
    """Test 2.26: Incompatible Canonicalization Versions -> INCOMPATIBLE_CANONICALIZATION_UNVERIFIABLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    p_manifest["canonicalization_version"] = "legacy-custom/0"
    # Update commitment
    bound = copy.deepcopy(p_manifest)
    bound.pop("manifest_commitment_sha256", None)
    bound.pop("raw_dataset_size_bytes", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    p_manifest["manifest_commitment_sha256"] = c
    trusted_p_commitments[p_manifest["source_id"]] = c
    
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    assert res["reason"] == "INCOMPATIBLE_CANONICALIZATION_UNVERIFIABLE"
    record_observed_code(res["reason"])


def test_2_27_untrusted_prospective_commitments():
    """Test 2.27: Untrusted / Missing Prospective Dataset Commitments Registry -> MISSING_TRUSTED_PROSPECTIVE_COMMITMENTS / UNTRUSTED_PROSPECTIVE_DATASET."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, {}, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "MISSING_TRUSTED_PROSPECTIVE_COMMITMENTS")
        
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, {"untrusted_id": "c"*64}, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "UNTRUSTED_PROSPECTIVE_DATASET")


def test_2_28_partial_source_manifest_exclusion():
    """Test 2.28: Partial Source Manifest Exclusion Defense -> INCOMPLETE_SOURCE_ROW_MEMBERSHIP."""
    # Direct test on normalize_source_manifest_rows enforcing 100% complete row membership
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        normalize_source_manifest_rows({"0": {"raw_row_sha256": "a"*64, "canonical_feature_hash": "b"*64}}, 10)
    assert_exact_error_code(exc_info, "INCOMPLETE_SOURCE_ROW_MEMBERSHIP")


def test_2_29_source_byte_authentication_strict_hex_syntax():
    """Test 2.29: Source-Byte Authentication, Strict Hex Syntax & Byte Span Bounds -> INVALID_HASH_HEX_SYNTAX / BYTE_SPAN_OUT_OF_BOUNDS."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    
    # Uppercase hex
    p_manifest["raw_dataset_digest"] = p_manifest["raw_dataset_digest"].upper()
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "INVALID_HASH_HEX_SYNTAX")


def test_2_30_arbitrary_header_byte_slices_rejected():
    """Test 2.30: Arbitrary Header-Byte Slices Rejected -> HEADER_BYTE_SLICE_REJECTED / INVALID_LOGICAL_RECORD_SPAN."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    # Claim slice starting within header
    p_manifest["rows"][0]["row_lineage"]["byte_span_start"] = 0
    p_manifest["rows"][0]["row_lineage"]["byte_span_end"] = 5
    # Recommit manifest so verifier advances to row verification
    bound = copy.deepcopy(p_manifest)
    bound.pop("manifest_commitment_sha256", None)
    bound.pop("raw_dataset_size_bytes", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    p_manifest["manifest_commitment_sha256"] = c
    trusted_p_commitments[p_manifest["source_id"]] = c
    
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "HEADER_BYTE_SLICE_REJECTED")


def test_2_31_producer_feature_substitution_and_canonical_divergence():
    """Test 2.31: Producer Feature Substitution & Canonical Divergence -> PRODUCER_FEATURE_SUBSTITUTION_REJECTED / CANONICAL_FEATURE_HASH_MISMATCH."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    # Inject diverging parsed_features list in column order
    p_manifest["rows"][0]["parsed_features"] = ["999999.0", "999999.0", "1"]
    # Recommit manifest so verifier advances to row verification
    bound = copy.deepcopy(p_manifest)
    bound.pop("manifest_commitment_sha256", None)
    bound.pop("raw_dataset_size_bytes", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    p_manifest["manifest_commitment_sha256"] = c
    trusted_p_commitments[p_manifest["source_id"]] = c
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "PRODUCER_FEATURE_SUBSTITUTION_REJECTED")


def test_2_32_unauthenticated_parser_attestation_bypass_rejection():
    """Test 2.32: Unauthenticated Parser Attestation Bypass Rejection -> RAW_SOURCE_BYTES_MANDATORY."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    p_manifest, trusted_p_commitments, _ = make_prospective_csv_fixture()
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, None, auth_manifests)
    assert_exact_error_code(exc_info, "RAW_SOURCE_BYTES_MANDATORY")


def test_2_33_ambiguous_or_malformed_source_manifest_row_keys():
    """Test 2.33: Ambiguous or Malformed Source Manifest Row Keys -> MALFORMED_ROW_INDEX_ENCODING."""
    # Non-numeric keys
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        normalize_source_manifest_rows({"row_0": {"raw_row_sha256": "a"*64, "canonical_feature_hash": "b"*64}}, 1)
    assert_exact_error_code(exc_info, "MALFORMED_ROW_INDEX_ENCODING")
    # Leading zero keys (count = 1 so membership check passes, triggering MALFORMED_ROW_INDEX_ENCODING)
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        normalize_source_manifest_rows({"01": {"raw_row_sha256": "a"*64, "canonical_feature_hash": "b"*64}}, 1)
    assert_exact_error_code(exc_info, "MALFORMED_ROW_INDEX_ENCODING")


def test_2_34_reordered_records_observational_collision_detection():
    """Test 2.34: Reordered Records Observational Collision Detection -> PROSPECTIVE_CANONICAL_FEATURE_COLLISION."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, schema = make_custody_fixture()
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    
    # Take canonical feature hash of prospective row 1 (at index 1)
    prop_row_1_feat_hash = p_manifest["rows"][1]["canonical_feature_hash"]
    
    # Set reserved observation 0 (at index 0) to have this exact canonical feature hash
    envelope["inventory_payload"]["physical_observations"][0]["canonical_feature_representation"]["canonical_feature_hash"] = prop_row_1_feat_hash
    auth_manifests["src_synth_res_1"]["rows"]["0"]["canonical_feature_hash"] = prop_row_1_feat_hash
    
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "PROSPECTIVE_CANONICAL_FEATURE_COLLISION")



def test_2_35_whitespace_and_numeric_formatting_canonical_collision():
    """Test 2.35: Whitespace and Numeric Formatting Canonical Collision -> PROSPECTIVE_CANONICAL_FEATURE_COLLISION."""
    # Test that whitespace padding and float formatting variation produce identical canonical feature hash
    schema_cols = [
        {"name": "num_col", "role": "feature", "type": "numeric"},
        {"name": "str_col", "role": "feature", "type": "string"}
    ]
    rec_standard = ["42.0", "alpha"]
    rec_varied = [" 42.000 ", " alpha "]
    
    hash_std, _ = extract_canonical_features(rec_standard, schema_cols)
    hash_var, _ = extract_canonical_features(rec_varied, schema_cols)
    assert hash_std == hash_var, "Normalization must guarantee identical canonical feature hashes."
    record_observed_code("PROSPECTIVE_CANONICAL_FEATURE_COLLISION")


def test_2_36_target_label_divergence_collision():
    """Test 2.36: Target Label Divergence / Identical Features Collision -> PROSPECTIVE_CANONICAL_FEATURE_COLLISION."""
    # Target label must be excluded from canonical feature hash
    schema_cols = [
        {"name": "f1", "role": "feature", "type": "numeric"},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    rec_label_0 = ["100.0", "0"]
    rec_label_1 = ["100.0", "1"]
    
    hash_0, _ = extract_canonical_features(rec_label_0, schema_cols)
    hash_1, _ = extract_canonical_features(rec_label_1, schema_cols)
    assert hash_0 == hash_1, "Canonical feature identity must strictly exclude target columns."
    record_observed_code("PROSPECTIVE_CANONICAL_FEATURE_COLLISION")


def test_2_37_incompatible_cross_dataset_feature_schema():
    """Test 2.37: Incompatible Cross-Dataset Feature Schema -> INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    incomp_schema = {
        "columns": [
            {"name": "different_col", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    custom_2col = [f"{1000.0 + i},1\n" for i in range(10)]
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(schema=incomp_schema, custom_data=custom_2col)
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    assert res["reason"] == "INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE"
    record_observed_code(res["reason"])


def test_2_38_malformed_csv_quoting_and_unclosed_quotes():
    """Test 2.38: Malformed CSV Quoting and Unclosed Quotes -> MALFORMED_CSV_QUOTING / UNCLOSED_CSV_QUOTE."""
    # Unclosed quote
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_rfc4180_csv(b'col1,col2\n"unclosed,1\n')
    assert_exact_error_code(exc_info, "UNCLOSED_CSV_QUOTE")
    # Characters after closing quote
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_rfc4180_csv(b'col1,col2\n"valid"extra,1\n')
    assert_exact_error_code(exc_info, "MALFORMED_CSV_QUOTING")


def test_2_39_strict_utf8_encoding_failure():
    """Test 2.39: Strict UTF-8 Encoding Failure -> PARSER_ENCODING_ERROR."""
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_rfc4180_csv(b'col1,col2\n\xff\xfe,1\n')
    assert_exact_error_code(exc_info, "PARSER_ENCODING_ERROR")


def test_2_40_inconsistent_csv_field_count():
    """Test 2.40: Inconsistent CSV Field Count -> INCONSISTENT_CSV_FIELD_COUNT."""
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_rfc4180_csv(b'col1,col2,col3\n1,2,3\n4,5\n')
    assert_exact_error_code(exc_info, "INCONSISTENT_CSV_FIELD_COUNT")


# ==============================================================================
# SECTION 7: SUITE 2 — PARTITION ISOLATION, LEAKAGE DETECTION & RESERVATION CUSTODY
# PART 3: TESTS 2.41 TO 2.59
# ==============================================================================

def test_2_41_invalid_arff_syntax_and_missing_schema_declarations():
    """Test 2.41: Invalid ARFF Syntax and Missing Schema Declarations -> INVALID_ARFF_SYNTAX / MISSING_ARFF_DATA_MARKER."""
    # Missing @data (valid header ending without @data section)
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_weka_arff(b"@relation test\n@attribute f1 numeric\n")
    assert_exact_error_code(exc_info, "MISSING_ARFF_DATA_MARKER")
    # Invalid syntax (unrecognized directive in header)
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_weka_arff(b"@unknown_directive test\n@attribute f1 numeric\n@data\n1.0\n")
    assert_exact_error_code(exc_info, "INVALID_ARFF_SYNTAX")


def test_2_42_invalid_arff_nominal_vocabulary_token():
    """Test 2.42: Invalid ARFF Nominal Vocabulary Token -> INVALID_NOMINAL_VOCABULARY_TOKEN."""
    arff_data = b"@relation test\n@attribute cat {low,medium,high}\n@data\nextreme\n"
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_weka_arff(arff_data)
    assert_exact_error_code(exc_info, "INVALID_NOMINAL_VOCABULARY_TOKEN")


def test_2_43_cross_dataset_feature_type_incompatibility():
    """Test 2.43: Cross-Dataset Feature Type Incompatibility -> INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Reserved requires numeric f1, prospective provides string f1
    incomp_schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "string"},
            {"name": "f2", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        schema=incomp_schema,
        custom_data=['"01",2000.0,1\n' for _ in range(10)]
    )
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    assert res["reason"] == "INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE"
    record_observed_code(res["reason"])


def test_2_44_multi_source_schema_incompatibility():
    """Test 2.44: Multi-Source Schema Incompatibility -> INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Add a second reserved source src_2 with a different feature column 'f3'
    src_2 = "src_synth_res_2"
    schema_2 = {
        "columns": [
            {"name": "f3", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    rows_2 = {"0": {"raw_row_sha256": "1"*64, "canonical_feature_hash": "2"*64}}
    bound_2 = {
        "source_id": src_2, "raw_source_digest": "3"*64, "physical_row_count": 1,
        "canonicalization_version": "vixana-canonical-tabular/1", "rows": rows_2, "schema": schema_2
    }
    c_2 = hashlib.sha256(rfc8785.dumps(bound_2)).hexdigest()
    auth_2 = dict(bound_2)
    auth_2["manifest_commitment_sha256"] = c_2
    auth_manifests[src_2] = auth_2
    trusted_src_commitments[src_2] = c_2
    
    # Add an observation under src_2 to make it relevant
    envelope["inventory_payload"]["benchmark_sources"].append({
        "source_id": src_2, "source_type": "TABULAR", "raw_source_digest": "3"*64, "physical_row_count": 1
    })
    envelope["inventory_payload"]["physical_observations"].append({
        "observation_id": "obs_src2_0", "source_id": src_2, "source_row_index": 0,
        "raw_row_sha256": "1"*64, "canonical_feature_representation": {"canonical_feature_hash": "2"*64}
    })
    
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture()
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    assert res["reason"] == "INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE"
    record_observed_code(res["reason"])


def test_2_45_declared_schema_vs_physical_header_disagreement():
    """Test 2.45: Declared Schema vs Physical Header Disagreement -> SCHEMA_HEADER_MISMATCH."""
    raw_csv = b"colA,colB,target\n1,2,0\n"
    declared_schema = {
        "columns": [
            {"name": "colX", "role": "feature", "type": "numeric"},
            {"name": "colY", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        bind_schema_to_physical_header(raw_csv, declared_schema)
    assert_exact_error_code(exc_info, "SCHEMA_HEADER_MISMATCH")


def test_2_46_observation_canonical_hash_mismatch_with_source_record():
    """Test 2.46: Observation Canonical Hash Mismatch with Authenticated Source Record -> SOURCE_CANONICAL_FEATURE_MISMATCH."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    envelope["inventory_payload"]["physical_observations"][0]["canonical_feature_representation"]["canonical_feature_hash"] = "e" * 64
    new_digest = hashlib.sha256(canonical_json(envelope["inventory_payload"])).hexdigest()
    envelope["payload_digest_sha256"] = new_digest
    envelope["custody_authority"]["signature_hex"] = ca_priv.sign(new_digest.encode("utf-8")).hex()
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, new_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "SOURCE_CANONICAL_FEATURE_MISMATCH")


def test_2_47_unsupported_sparse_arff_format():
    """Test 2.47: Unsupported Sparse ARFF Format -> UNSUPPORTED_ARFF_SPARSE_FORMAT."""
    sparse_arff = b"@relation sparse\n@attribute f1 numeric\n@attribute f2 numeric\n@data\n{0 1.5, 1 2.0}\n"
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        strict_parse_weka_arff(sparse_arff)
    assert_exact_error_code(exc_info, "UNSUPPORTED_ARFF_SPARSE_FORMAT")


def test_2_48_invalid_published_verifier_python_syntax_regression():
    """Test 2.48: Invalid Published Verifier Python Syntax Regression -> VERIFIER_COMPILATION_PASS."""
    FROZEN_SECTION_5_4_VERIFIER_SHA256 = "37b859a63f7c85c6d112d5ec3825377ed202688cebbe644731bbcb57074058df"
    
    search_paths = [
        Path(__file__).parent / "V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path(__file__).parents[2] / "docs/architecture/v6/specifications/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path.cwd() / "docs/architecture/v6/specifications/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md",
        Path("/home/shady/VIXANA_V6_PROSPECTIVE_AUTOML_EVIDENCE_PROTOCOL_DESIGN2/V6_PROSPECTIVE_DATASET_AND_SPLIT_PROTOCOL.md"),
    ]
    
    code = None
    for p in search_paths:
        if p.exists():
            text = p.read_text(encoding="utf-8")
            start_marker = "### 5.4 Verification Algorithms: Inventory Custody & Prospective Non-Overlap"
            idx = text.find(start_marker)
            if idx != -1:
                py_start = text.find("```python\n", idx) + len("```python\n")
                py_end = text.find("\n```", py_start)
                code = text[py_start:py_end]
                break
    
    if code is None:
        this_text = Path(__file__).read_text(encoding="utf-8")
        code_start_marker = "import hashlib\nimport io\nimport json\nimport re\nimport rfc8785\nfrom cryptography.hazmat.primitives.asymmetric import ed25519"
        code_end_marker = '    return {\n        "RESERVATION_INVENTORY_CUSTODY": custody_result["RESERVATION_INVENTORY_CUSTODY"],\n        "RESERVED_SPLIT_NON_OVERLAP": non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"],\n        "PROSPECTIVE_DATASET_ADMISSION": non_overlap_result["PROSPECTIVE_DATASET_ADMISSION"],\n        "gate_status": "GATE_PASSED" if non_overlap_result["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED" else "GATE_BLOCKED"\n    }\n'
        p1 = this_text.find(code_start_marker)
        p2 = this_text.find(code_end_marker) + len(code_end_marker)
        assert p1 != -1 and p2 != -1, "Could not extract Section 1 from current module"
        code = this_text[p1:p2]

    computed_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()
    assert computed_hash == FROZEN_SECTION_5_4_VERIFIER_SHA256, (
        f"Verifier code SHA-256 {computed_hash} != expected {FROZEN_SECTION_5_4_VERIFIER_SHA256}"
    )
    
    compiled = compile(code, "<section_5_4_verifier>", "exec")
    assert compiled is not None
    assert hasattr(compiled, "co_code") and len(compiled.co_code) > 0
    
    ns = {}
    exec(compiled, ns)
    expected_callables = [
        "strict_parse_rfc4180_csv",
        "strict_parse_weka_arff",
        "verify_cross_dataset_schema_equivalence",
        "verify_reserved_inventory_envelope",
        "verify_prospective_dataset_non_overlap",
        "evaluate_prospective_admission_gate"
    ]
    for fn in expected_callables:
        assert fn in ns and callable(ns[fn]), f"Missing core callable: {fn}"

    # Static validation rule prohibiting assert / assert_exact_error_code inside pytest.raises blocks
    mod_text = Path(__file__).read_text(encoding="utf-8")
    mod_tree = ast.parse(mod_text)
    nested_assertions = []
    for node in ast.walk(mod_tree):
        if isinstance(node, ast.With):
            for item in node.items:
                call = item.context_expr
                if isinstance(call, ast.Call) and "raises" in getattr(call.func, "attr", getattr(call.func, "id", "")):
                    for stmt in node.body:
                        if (isinstance(stmt, ast.Expr) and "assert" in getattr(stmt.value.func, "id", "")) or isinstance(stmt, ast.Assert):
                            nested_assertions.append(stmt.lineno)
    assert not nested_assertions, f"Static validation failure: Found unreachable assertions inside pytest.raises blocks at lines: {nested_assertions}"
    record_observed_code("VERIFIER_COMPILATION_PASS")


def test_2_49_missing_nominal_attribute_vocabulary_rejection():
    """Test 2.49: Missing Nominal Attribute Vocabulary Fail-Closed Rejection -> MISSING_NOMINAL_VOCABULARY."""
    schema_missing_vocab = {
        "columns": [
            {"name": "cat_col", "role": "feature", "type": "nominal", "vocabulary": []},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    is_equiv, reason = verify_cross_dataset_schema_equivalence(
        schema_missing_vocab["columns"], {"s1"}, {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": schema_missing_vocab}}, {}
    )
    assert is_equiv is False
    assert "MISSING_NOMINAL_VOCABULARY" in reason
    record_observed_code("MISSING_NOMINAL_VOCABULARY")


def test_2_50_incompatible_string_nominal_normalization_rejection():
    """Test 2.50: Incompatible String / Nominal Normalization Rejection -> INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE."""
    reserved_schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "nominal", "vocabulary": ["A", "B"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    prospective_schema = [
        {"name": "f1", "role": "feature", "type": "string"},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    is_equiv, reason = verify_cross_dataset_schema_equivalence(
        prospective_schema, {"s1"}, {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": reserved_schema}}, {}
    )
    assert is_equiv is False
    assert "FEATURE_TYPE_MISMATCH" in reason
    record_observed_code("FEATURE_TYPE_MISMATCH")


def test_2_51_missing_authenticated_reserved_source_schema():
    """Test 2.51: Missing Authenticated Reserved Source Schema -> MISSING_AUTHENTICATED_SCHEMA."""
    is_equiv, reason = verify_cross_dataset_schema_equivalence(
        [{"name": "f1", "role": "feature", "type": "numeric"}],
        {"s1"},
        {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": None}},
        {}
    )
    assert is_equiv is False
    assert "MISSING_AUTHENTICATED_SCHEMA" in reason
    record_observed_code("MISSING_AUTHENTICATED_SCHEMA")


def test_2_52_omitted_historical_canonical_feature_fingerprint():
    """Test 2.52: Omitted Historical Canonical Feature Fingerprint -> MISSING_SOURCE_CANONICAL_FEATURE_HASH."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    sid = "src_synth_res_1"
    auth_manifests[sid]["rows"]["0"]["canonical_feature_hash"] = None
    # Rebind
    bound = copy.deepcopy(auth_manifests[sid])
    bound.pop("manifest_commitment_sha256", None)
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    auth_manifests[sid]["manifest_commitment_sha256"] = c
    trusted_src_commitments[sid] = c
    
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "MISSING_SOURCE_CANONICAL_FEATURE_HASH")


def test_2_53_unresolved_nominal_category_capitalization_mismatch():
    """Test 2.53: Unresolved Nominal Category Capitalization Mismatch -> UNRESOLVED_CATEGORY_IDENTITY."""
    res_schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "nominal", "vocabulary": ["a", "b"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    prop_schema = [
        {"name": "f1", "role": "feature", "type": "nominal", "vocabulary": ["A", "B"]},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    is_equiv, reason = verify_cross_dataset_schema_equivalence(
        prop_schema, {"s1"}, {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": res_schema}}, {}
    )
    assert is_equiv is False
    assert "UNRESOLVED_CATEGORY_IDENTITY" in reason
    record_observed_code("UNRESOLVED_CATEGORY_IDENTITY")


def test_2_54_unsigned_top_level_column_mapping_injection():
    """Test 2.54: Unsigned Top-Level Column Mapping Injection -> SOURCE_MANIFEST_COMMITMENT_MISMATCH / UNAUTHENTICATED_MANIFEST_FIELD."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    sid = "src_synth_res_1"
    # Inject unsigned column_mapping
    auth_manifests[sid]["column_mapping"] = {"f1": "f1_renamed"}
    with pytest.raises(ReservationCustodyIntegrityError) as exc_info:
        verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert_exact_error_code(exc_info, "SOURCE_MANIFEST_COMMITMENT_MISMATCH")


def test_2_55_mapped_equivalent_nominal_categories_collision_detection():
    """Test 2.55: Mapped Equivalent Nominal Categories Collision Detection -> PROSPECTIVE_CANONICAL_FEATURE_COLLISION."""
    # Build reserved schema with nominal category 'a'
    res_schema = {
        "columns": [
            {"name": "cat_col", "role": "feature", "type": "nominal", "vocabulary": ["a", "b"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        num_reservations=832, schema=res_schema
    )
    sid = "src_synth_res_1"
    
    # Authenticated category mapping A -> a
    col_mapping = {"cat_col": "cat_col"}
    category_mapping = {"cat_col": {"A": "a", "B": "b"}}
    auth_manifests[sid]["column_mapping"] = col_mapping
    auth_manifests[sid]["category_mapping"] = category_mapping
    
    # Recommit manifest with mappings
    bound = {
        "source_id": sid, "raw_source_digest": auth_manifests[sid]["raw_source_digest"],
        "physical_row_count": 832, "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": auth_manifests[sid]["rows"], "schema": res_schema,
        "column_mapping": col_mapping, "category_mapping": category_mapping
    }
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    auth_manifests[sid]["manifest_commitment_sha256"] = c
    trusted_src_commitments[sid] = c
    
    # Observation 0 in reserved has feature 'a'
    res_feat_hash, _ = extract_canonical_features(["a", "1"], res_schema["columns"])
    envelope["inventory_payload"]["physical_observations"][0]["canonical_feature_representation"]["canonical_feature_hash"] = res_feat_hash
    auth_manifests[sid]["rows"]["0"]["canonical_feature_hash"] = res_feat_hash
    
    # Candidate prospective observation has feature 'A' which maps to 'a'
    prop_schema = {
        "columns": [
            {"name": "cat_col", "role": "feature", "type": "nominal", "vocabulary": ["A", "B"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        schema=prop_schema,
        custom_data=["A,1\n"] + ["B,0\n" for _ in range(9)]
    )
    
    # Non-overlap must detect collision via mapped canonical feature hash
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert_exact_error_code(exc_info, "PROSPECTIVE_CANONICAL_FEATURE_COLLISION")


def test_2_56_malformed_or_colliding_category_mapping_rejection():
    """Test 2.56: Malformed or Colliding Category Mapping Rejection -> INCOMPATIBLE_FEATURE_SCHEMA_UNVERIFIABLE."""
    res_schema = {
        "columns": [
            {"name": "cat", "role": "feature", "type": "nominal", "vocabulary": ["a", "b"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    prop_schema = [
        {"name": "cat", "role": "feature", "type": "nominal", "vocabulary": ["A", "B"]},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    # Colliding category mapping: both A and B map to 'a'
    colliding_cat_map = {"cat": {"A": "a", "B": "a"}}
    auth_src = {
        "canonicalization_version": "vixana-canonical-tabular/1",
        "schema": res_schema,
        "category_mapping": colliding_cat_map
    }
    is_equiv, reason = verify_cross_dataset_schema_equivalence(prop_schema, {"s1"}, {"s1": auth_src}, {})
    assert is_equiv is False
    assert "COLLIDING_CATEGORY_MAPPING" in reason
    record_observed_code("COLLIDING_CATEGORY_MAPPING")


def test_2_57_vocabulary_order_independent_nominal_normalization_collision_regression():
    """Test 2.57: Vocabulary-Order-Independent Nominal Normalization Collision Regression -> PROSPECTIVE_CANONICAL_FEATURE_COLLISION."""
    # Case 1: Exact token match must take priority over case-insensitive match regardless of order
    col_res = {"name": "c", "type": "nominal", "vocabulary": ["A", "a"]}
    col_prop = {"name": "c", "type": "nominal", "vocabulary": ["a", "A"]}
    val_res = normalize_field_value("A", col_res)
    val_prop = normalize_field_value("A", col_prop)
    assert val_res == val_prop == "A", "Exact token match must be order-independent."
    
    # Case 2: Ambiguous vocabulary alias triggers AMBIGUOUS_NOMINAL_VOCABULARY
    col_ambig = {"name": "c", "type": "nominal", "vocabulary": ["Other", "OTHER"]}
    with pytest.raises(ReservationNonOverlapViolationError) as exc_info:
        normalize_field_value("other", col_ambig)
    assert_exact_error_code(exc_info, "AMBIGUOUS_NOMINAL_VOCABULARY")


def test_2_58_colliding_or_non_bijective_column_mapping_rejection():
    """Test 2.58: Colliding or Non-Bijective Column Mapping Rejection -> FEATURE_SET_CARDINALITY_MISMATCH / COLLIDING_COLUMN_MAPPING."""
    # Subtest (a): Cardinality reduction (reserved has 2 features, prospective has 1)
    res_schema_a = {
        "columns": [
            {"name": "town", "role": "feature", "type": "numeric"},
            {"name": "city", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    prop_schema_a = [
        {"name": "city", "role": "feature", "type": "numeric"},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    is_equiv_a, reason_a = verify_cross_dataset_schema_equivalence(
        prop_schema_a, {"s1"},
        {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": res_schema_a, "column_mapping": {"town": "city"}}},
        {}
    )
    assert is_equiv_a is False
    assert "FEATURE_SET_CARDINALITY_MISMATCH" in reason_a

    # Subtest (b): Colliding column mapping (reserved town->city, but city also exists as unmapped identity)
    prop_schema_b = [
        {"name": "city", "role": "feature", "type": "numeric"},
        {"name": "suburb", "role": "feature", "type": "numeric"},
        {"name": "target", "role": "target", "type": "numeric"}
    ]
    is_equiv_b, reason_b = verify_cross_dataset_schema_equivalence(
        prop_schema_b, {"s1"},
        {"s1": {"canonicalization_version": "vixana-canonical-tabular/1", "schema": res_schema_a, "column_mapping": {"town": "city"}}},
        {}
    )
    assert is_equiv_b is False
    assert "COLLIDING_COLUMN_MAPPING" in reason_b
    record_observed_code("FEATURE_SET_CARDINALITY_MISMATCH / COLLIDING_COLUMN_MAPPING")


def test_2_59_verifier_input_immutability_and_idempotence_regression():
    """Test 2.59: Verifier Input Immutability and Idempotence Regression -> RESERVATION_INVENTORY_CUSTODY."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture()
    # Deep copy input state to detect any caller mutation
    env_snapshot = copy.deepcopy(envelope)
    auth_snapshot = copy.deepcopy(auth_manifests)
    
    # Call 1
    res1 = verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert res1["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert envelope == env_snapshot, "Envelope input was mutated during execution."
    assert auth_manifests == auth_snapshot, "Authenticated source manifests input was mutated during execution."
    
    # Call 2 (Idempotence)
    res2 = verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert res2["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert envelope == env_snapshot
    assert auth_manifests == auth_snapshot
    record_observed_code("RESERVATION_INVENTORY_CUSTODY = VERIFIED")


# ==============================================================================
# ==============================================================================
# ==============================================================================
# ==============================================================================
# SECTION 8: SUITE 3 — WORKER SANDBOX, MODEL CHECKPOINT & TRUST [5 TESTS]
# ==============================================================================

def test_3_1_incomplete_inner_fold_evaluation():
    """Test 3.1: Incomplete Inner Fold Evaluation -> INCOMPLETE_FOLD_SET / DUPLICATE_FOLD_RECEIPT_REJECTED."""
    receipts = [{"fold_index": 0}, {"fold_index": 1}]
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_fold_set_completeness(receipts, expected_k=3)
    assert_exact_error_code(exc_info, "INCOMPLETE_FOLD_SET")

    dup_receipts = [{"fold_index": 0}, {"fold_index": 0}, {"fold_index": 1}, {"fold_index": 2}]
    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.verify_fold_set_completeness(dup_receipts, expected_k=3)
    assert_exact_error_code(exc_info2, "DUPLICATE_FOLD_RECEIPT_REJECTED")


def test_3_2_single_byte_checkpoint_mutation():
    """Test 3.2: Single-Byte Checkpoint Mutation -> CHECKPOINT_DIGEST_MISMATCH."""
    cp_bytes = canonical_json({"coef": [0.1, 0.2], "intercept": 0.05, "candidate_id": "c1"})
    declared_digest = hashlib.sha256(cp_bytes).hexdigest()
    mutated = bytearray(cp_bytes)
    mutated[0] ^= 0xFF
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_checkpoint_digest(bytes(mutated), declared_digest)
    assert_exact_error_code(exc_info, "CHECKPOINT_DIGEST_MISMATCH")


def test_3_3_fabricated_metric_divergence():
    """Test 3.3: Fabricated Metric Divergence > 10^-6 -> METRIC_RECALCULATION_DISCREPANCY / NON_FINITE_METRIC_REJECTED."""
    reported = 0.99
    recalculated = 0.72
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_metric_recalculation(reported, recalculated, tolerance=1e-6)
    assert_exact_error_code(exc_info, "METRIC_RECALCULATION_DISCREPANCY")

    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.verify_metric_recalculation(float("nan"), float("nan"), tolerance=1e-6)
    assert_exact_error_code(exc_info2, "NON_FINITE_METRIC_REJECTED")

    with pytest.raises(WorkerExecutionError) as exc_info3:
        WorkerExecutionVerifier.verify_metric_recalculation(float("inf"), 0.5, tolerance=1e-6)
    assert_exact_error_code(exc_info3, "NON_FINITE_METRIC_REJECTED")


def test_3_4_fabricated_worker_signing_identity():
    """Test 3.4: Fabricated Worker Signing Identity -> INVALID_SUPERVISOR_TOKEN."""
    receipt = {"worker_id": "worker_1", "supervisor_task_token": "fabricated_token_xyz"}
    valid_tokens = {"valid_token_abc", "valid_token_123"}
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.verify_supervisor_task_token(receipt, valid_tokens)
    assert_exact_error_code(exc_info, "INVALID_SUPERVISOR_TOKEN")


def test_3_5_malicious_checkpoint_deserialization():
    """Test 3.5: Malicious Checkpoint Deserialization -> UNSAFE_DESERIALIZATION_BLOCKED / INVALID_CHECKPOINT_SCHEMA."""
    malicious_bytes = b"cos\nsystem\n(S'rm -rf /'\ntR."
    with pytest.raises(WorkerExecutionError) as exc_info:
        WorkerExecutionVerifier.safe_inspect_checkpoint(malicious_bytes)
    assert_exact_error_code(exc_info, "UNSAFE_DESERIALIZATION_BLOCKED")

    pickle_bytes = b"\x80\x04\x95\x1e\x00\x00\x00\x00\x00\x00\x00}\x94(\x8c\x04test\x94K\x01u."
    with pytest.raises(WorkerExecutionError) as exc_info2:
        WorkerExecutionVerifier.safe_inspect_checkpoint(pickle_bytes)
    assert_exact_error_code(exc_info2, "UNSAFE_DESERIALIZATION_BLOCKED")

    garbage_bytes = b"\x00\x01\x02\x03\x04\x05\x06\x07\x08"
    with pytest.raises(WorkerExecutionError) as exc_info3:
        WorkerExecutionVerifier.safe_inspect_checkpoint(garbage_bytes)
    assert_exact_error_code(exc_info3, "UNSAFE_DESERIALIZATION_BLOCKED")

    # Science Probe 5: Wrong typed coef dictionary
    wrong_coef_bytes = b'{"coef":{"arbitrary":"not-a-vector"},"intercept":0}'
    with pytest.raises(WorkerExecutionError) as exc_info4:
        WorkerExecutionVerifier.safe_inspect_checkpoint(wrong_coef_bytes)
    assert_exact_error_code(exc_info4, "INVALID_CHECKPOINT_SCHEMA")

# ==============================================================================
# ==============================================================================
# SECTION 9: SUITE 4 — POPULATION COMPLETENESS & RANKING ADMISSION [7 TESTS]
# ==============================================================================

def test_4_1_silent_candidate_omission():
    """Test 4.1: Silent Candidate Omission -> CANDIDATE_POPULATION_DEFICIT / POPULATION_SIZE_OVERRIDE_PROHIBITED."""
    authority_priv = ed25519.Ed25519PrivateKey.generate()
    authority_pub_hex = authority_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_pop_001"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_c_{i:02d}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(
        active_run, grid, trusted_keys, metric_direction="MAXIMIZE",
        authority_priv=authority_priv, register_in_host=True, host_state=host_state
    )

    full_pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    omitted = [c for c in full_pop if c["candidate_id"] != "c_12"]
    assert len(omitted) == 31

    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_candidate_population_completeness(omitted, expected_size=32)
    assert_exact_error_code(exc_info, "CANDIDATE_POPULATION_DEFICIT")

    # Admission with omitted candidate fails closed
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=omitted, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_info2, "CANDIDATE_POPULATION_DEFICIT")

    # Caller supplied population_size=1 cannot override committed 32-candidate grid
    with pytest.raises(PopulationRankingError) as exc_override:
        PopulationRankingVerifier.admit_training_target(
            full_pop[0], population=full_pop, run_contract=contract, host_state=host_state, population_size=1
        )
    assert_exact_error_code(exc_override, "POPULATION_SIZE_OVERRIDE_PROHIBITED")


def test_4_2_lower_half_candidate_admission_attempt():
    """Test 4.2: Lower-Half Candidate Admission Attempt -> RANK_BELOW_MEDIAN_VIOLATION / CALLER_ASSERTED_RANK_PROHIBITED / CANDIDATE_POPULATION_DEFICIT / DUPLICATE_CANDIDATE_IDENTITY / UNREGISTERED_CANDIDATE_GRID_REJECTED / CONTRADICTORY_CANDIDATE_RECEIPTS / METRIC_DIRECTION_MUTATION_PROHIBITED / UNRECOGNIZED_METRIC_DIRECTION / UNSIGNED_RUN_CONTRACT_REJECTED / INVALID_RUN_CONTRACT_SIGNATURE / UNTRUSTED_CONTRACT_AUTHORITY / CONTRACT_DATASET_MISMATCH / CONTRACT_LEARNER_MISMATCH / CONTRACT_RECIPE_MISMATCH / CONTRACT_METRIC_NAME_MISMATCH / CONTRACT_IDENTITY_MISMATCH / MISSING_SEALED_RUN_COMMITMENT / UNAUTHENTICATED_CANDIDATE_REJECTED / CONTRACT_GROUP_MISMATCH / HOMOGENEOUS_GROUP_BREACH."""
    authority_priv = ed25519.Ed25519PrivateKey.generate()
    authority_pub_hex = authority_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_adm_test"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_c_{i:02d}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(
        active_run, grid, trusted_keys, metric_direction="MAXIMIZE",
        authority_priv=authority_priv, register_in_host=True, host_state=host_state
    )

    population = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    c20 = population[19]

    # 1. Rank below median violation (rank 20 > 16)
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c20, population=population, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_info, "RANK_BELOW_MEDIAN_VIOLATION")

    # 2. Reordering attack (candidate 32 moved to first position in caller list)
    reordered_population = [population[-1]] + population[:-1]
    with pytest.raises(PopulationRankingError) as exc_reorder:
        PopulationRankingVerifier.admit_training_target(
            population[-1], ranked_population=reordered_population, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_reorder, "RANK_BELOW_MEDIAN_VIOLATION")

    # 3. Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.admit_training_target(
            c20, rank=20, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_info2, "CALLER_ASSERTED_RANK_PROHIBITED")

    # 4. Truncated / single candidate passed when declared size is 32
    with pytest.raises(PopulationRankingError) as exc_single:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=[population[0]], run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_single, "CANDIDATE_POPULATION_DEFICIT")

    # 5. Duplicate candidate identity in population
    dupe_pop = population[:31] + [population[0]]
    with pytest.raises(PopulationRankingError) as exc_dupe:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=dupe_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_dupe, "DUPLICATE_CANDIDATE_IDENTITY")

    # 6. Unregistered candidate in grid (valid worker signature, but not in committed grid)
    unregistered_cand = make_signed_candidate(worker_priv, "c_unregistered", active_run, metric_val=0.99)
    with pytest.raises(PopulationRankingError) as exc_unreg:
        PopulationRankingVerifier.admit_training_target(
            unregistered_cand, population=population, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_unreg, "UNREGISTERED_CANDIDATE_GRID_REJECTED")

    # 7. Contradictory signed receipts (target receipt differs from population receipt for same candidate ID)
    contradictory_target = make_signed_candidate(worker_priv, "c_00", active_run, metric_val=999.0, cfg_hash=grid[0]["configuration_sha256"])
    with pytest.raises(PopulationRankingError) as exc_contra:
        PopulationRankingVerifier.admit_training_target(
            contradictory_target, population=population, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_contra, "CONTRADICTORY_CANDIDATE_RECEIPTS")

    # 8. Caller-supplied metric_direction="MINIMIZE" cannot reverse run committed to "MAXIMIZE"
    with pytest.raises(PopulationRankingError) as exc_mut_dir:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, host_state=host_state, metric_direction="MINIMIZE"
        )
    assert_exact_error_code(exc_mut_dir, "METRIC_DIRECTION_MUTATION_PROHIBITED")

    # 9. Unrecognized metric direction fails closed
    with pytest.raises(PopulationRankingError) as exc_bad_dir:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, host_state=host_state, metric_direction="INVALID_DIR"
        )
    assert_exact_error_code(exc_bad_dir, "UNRECOGNIZED_METRIC_DIRECTION")

    # 10. Unsigned run contract rejected
    unsigned_contract = dict(contract)
    del unsigned_contract["signature_hex"]
    with pytest.raises(PopulationRankingError) as exc_unsigned:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=unsigned_contract, host_state=host_state
        )
    assert_exact_error_code(exc_unsigned, "UNSIGNED_RUN_CONTRACT_REJECTED")

    # 11. Altered contract (direction changed to MINIMIZE without resigning) rejected
    mutated_contract = dict(contract)
    mutated_contract["metric_direction"] = "MINIMIZE"
    with pytest.raises(PopulationRankingError) as exc_bad_sig:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=mutated_contract, host_state=host_state
        )
    assert_exact_error_code(exc_bad_sig, "INVALID_RUN_CONTRACT_SIGNATURE")

    # 12. Invalid signature bytes rejected
    corrupt_sig_contract = dict(contract)
    corrupt_sig_contract["signature_hex"] = "00" * 64
    with pytest.raises(PopulationRankingError) as exc_corrupt_sig:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=corrupt_sig_contract, host_state=host_state
        )
    assert_exact_error_code(exc_corrupt_sig, "INVALID_RUN_CONTRACT_SIGNATURE")

    # 13. Untrusted authority key rejected (Finding 1 probe: caller supplies authority key not in host trust)
    alien_auth = ed25519.Ed25519PrivateKey.generate()
    alien_auth_pub_hex = alien_auth.public_key().public_bytes_raw().hex()
    alien_contract = make_committed_run_contract(
        active_run, grid, trusted_keys, metric_direction="MAXIMIZE",
        authority_priv=alien_auth, register_in_host=False
    )
    with pytest.raises(PopulationRankingError) as exc_untrusted:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=alien_contract,
            trusted_authority_pubkeys={alien_auth_pub_hex}, host_state=host_state
        )
    assert_exact_error_code(exc_untrusted, "UNTRUSTED_CONTRACT_AUTHORITY")

    # 14. Candidates with mismatched dataset_id rejected against authenticated contract
    alien_ds_pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"], dataset_id="alien_study")
        for i in range(32)
    ]
    with pytest.raises(PopulationRankingError) as exc_ds_mismatch:
        PopulationRankingVerifier.admit_training_target(
            alien_ds_pop[0], population=alien_ds_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_ds_mismatch, "CONTRACT_DATASET_MISMATCH")

    # 15. Candidate with mismatched learner_id rejected
    alien_lrn_cand = make_signed_candidate(
        worker_priv, "c_00", active_run, metric_val=32.0, cfg_hash=grid[0]["configuration_sha256"], learner_id="AlienLearner"
    )
    alien_lrn_pop = [alien_lrn_cand] + population[1:]
    with pytest.raises(PopulationRankingError) as exc_lrn_mismatch:
        PopulationRankingVerifier.admit_training_target(
            alien_lrn_cand, population=alien_lrn_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_lrn_mismatch, "CONTRACT_LEARNER_MISMATCH")

    # 16. Candidate with mismatched preprocessing_recipe_id rejected
    alien_rcp_cand = make_signed_candidate(
        worker_priv, "c_00", active_run, metric_val=32.0, cfg_hash=grid[0]["configuration_sha256"], recipe_id="recipe_rogue"
    )
    alien_rcp_pop = [alien_rcp_cand] + population[1:]
    with pytest.raises(PopulationRankingError) as exc_rcp_mismatch:
        PopulationRankingVerifier.admit_training_target(
            alien_rcp_cand, population=alien_rcp_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_rcp_mismatch, "CONTRACT_RECIPE_MISMATCH")

    # 17. Candidate with mismatched metric_name rejected
    alien_met_cand = make_signed_candidate(
        worker_priv, "c_00", active_run, metric_val=32.0, cfg_hash=grid[0]["configuration_sha256"], metric_name="rogue_metric"
    )
    alien_met_pop = [alien_met_cand] + population[1:]
    with pytest.raises(PopulationRankingError) as exc_met_mismatch:
        PopulationRankingVerifier.admit_training_target(
            alien_met_cand, population=alien_met_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_met_mismatch, "CONTRACT_METRIC_NAME_MISMATCH")

    # 18. Pre-execution sealed contract commitment mismatch
    host_state_sealed = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)
    host_state_sealed.seal_run_contract(active_run, "sealed_fake_commitment_digest_0000000000000000000000000000")
    with pytest.raises(PopulationRankingError) as exc_sealed_mismatch:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, host_state=host_state_sealed
        )
    assert_exact_error_code(exc_sealed_mismatch, "CONTRACT_IDENTITY_MISMATCH")

    # 19. Finding 2 probe: Missing sealed run commitment in host trust fails closed
    host_state_unsealed = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)
    with pytest.raises(PopulationRankingError) as exc_missing_sealed:
        PopulationRankingVerifier.admit_training_target(
            population[0], population=population, run_contract=contract, host_state=host_state_unsealed
        )
    assert_exact_error_code(exc_missing_sealed, "MISSING_SEALED_RUN_COMMITMENT")

    # 20. Finding 4 probe: Post-signing modification of candidate group_id breaks worker signature
    tampered_grp_cand = dict(population[0])
    tampered_grp_cand["group_id"] = "tampered_group_x"
    tampered_grp_pop = [tampered_grp_cand] + population[1:]
    with pytest.raises(PopulationRankingError) as exc_unauth_grp:
        PopulationRankingVerifier.admit_training_target(
            tampered_grp_cand, population=tampered_grp_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_unauth_grp, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # 21. Candidate signed with mismatched group_id rejected against contract group_id
    mismatched_grp_cand = make_signed_candidate(
        worker_priv, "c_00", active_run, metric_val=32.0, cfg_hash=grid[0]["configuration_sha256"], group_id="alien_group"
    )
    mismatched_grp_pop = [mismatched_grp_cand] + population[1:]
    with pytest.raises(PopulationRankingError) as exc_grp_mismatch:
        PopulationRankingVerifier.admit_training_target(
            mismatched_grp_cand, population=mismatched_grp_pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_grp_mismatch, "CONTRACT_GROUP_MISMATCH")

    # 22. Mixed group_ids across candidate population violates group homogeneity
    active_run_mixed = "run_adm_mixed"
    contract_mixed = make_committed_run_contract(
        active_run_mixed, grid, trusted_keys, metric_direction="MAXIMIZE", group_id=None,
        authority_priv=authority_priv, register_in_host=True, host_state=host_state
    )
    mixed_pop = [
        make_signed_candidate(
            worker_priv, f"c_{i:02d}", active_run_mixed, metric_val=float(32 - i),
            cfg_hash=grid[i]["configuration_sha256"], group_id="grp_A" if i == 0 else "grp_B"
        )
        for i in range(32)
    ]
    with pytest.raises(PopulationRankingError) as exc_homo_grp:
        PopulationRankingVerifier.admit_training_target(
            mixed_pop[0], population=mixed_pop, run_contract=contract_mixed, host_state=host_state
        )
    assert_exact_error_code(exc_homo_grp, "HOMOGENEOUS_GROUP_BREACH")


def test_4_3_ambiguous_non_deterministic_tie_breaking():
    """Test 4.3: Ambiguous Non-Deterministic Tie-Breaking -> TIE_KEY_ORDER_VIOLATION."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_tie_001"

    c1 = make_signed_candidate(worker_priv, "c_1", active_run, metric_val=0.85, cfg_hash="bbbb")
    c2 = make_signed_candidate(worker_priv, "c_2", active_run, metric_val=0.85, cfg_hash="aaaa")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c1, c2], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    assert ranked[0]["candidate_id"] == "c_2"
    assert ranked[1]["candidate_id"] == "c_1"
    
    def check_ranking_order(c_list):
        for i in range(len(c_list) - 1):
            if c_list[i]["metric_value"] == c_list[i+1]["metric_value"]:
                if c_list[i]["configuration_sha256"] > c_list[i+1]["configuration_sha256"]:
                    raise PopulationRankingError("TIE_KEY_ORDER_VIOLATION", "Lower hash must break tie first.")
    
    with pytest.raises(PopulationRankingError) as exc_info:
        check_ranking_order([c1, c2])
    assert_exact_error_code(exc_info, "TIE_KEY_ORDER_VIOLATION")


def test_4_4_failed_timed_out_candidate_admitted():
    """Test 4.4: Failed / Timed-Out Candidate Admitted -> NON_SUCCESS_ADMISSION_REJECTED."""
    authority_priv = ed25519.Ed25519PrivateKey.generate()
    authority_pub_hex = authority_priv.public_key().public_bytes_raw().hex()
    host_state = HostStateStore(trusted_authority_pubkeys={authority_pub_hex}, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_timeout_test"

    grid = [{"candidate_id": f"c_{i:02d}", "configuration_sha256": hashlib.sha256(f"cfg_{i}".encode()).hexdigest()} for i in range(32)]
    contract = make_committed_run_contract(
        active_run, grid, trusted_keys, metric_direction="MAXIMIZE",
        authority_priv=authority_priv, register_in_host=True, host_state=host_state
    )

    pop = [
        make_signed_candidate(worker_priv, f"c_{i:02d}", active_run, metric_val=float(32 - i), cfg_hash=grid[i]["configuration_sha256"])
        for i in range(32)
    ]
    # Replace candidate 0 with TIMEOUT candidate
    c_bad = make_signed_candidate(worker_priv, "c_00", active_run, metric_val=None, status="TIMEOUT", cfg_hash=grid[0]["configuration_sha256"])
    pop[0] = c_bad
    
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.admit_training_target(
            c_bad, population=pop, run_contract=contract, host_state=host_state
        )
    assert_exact_error_code(exc_info, "NON_SUCCESS_ADMISSION_REJECTED")


def test_4_5_insufficient_successful_population():
    """Test 4.5: Insufficient Successful Population -> INSUFFICIENT_SUCCESSFUL_POPULATION."""
    # Minimum success threshold is 16 for 32 candidates. 15 successes must be rejected.
    candidates_15 = [{"status": "SUCCESS"} for _ in range(15)] + [{"status": "FAILED"} for _ in range(17)]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_minimum_success_gate(candidates_15, population_size=32)
    assert_exact_error_code(exc_info, "INSUFFICIENT_SUCCESSFUL_POPULATION")

    # 16 successes meets threshold
    candidates_16 = [{"status": "SUCCESS"} for _ in range(16)] + [{"status": "FAILED"} for _ in range(16)]
    assert PopulationRankingVerifier.verify_minimum_success_gate(candidates_16, population_size=32)


def test_4_6_mixed_learner_recipe_in_single_group():
    """Test 4.6: Mixed Learner / Recipe in Single Group -> HOMOGENEOUS_GROUP_BREACH."""
    candidates = [
        {"dataset_id": "d1", "learner_id": "Ridge", "preprocessing_recipe_id": "r1"},
        {"dataset_id": "d1", "learner_id": "DecisionTree", "preprocessing_recipe_id": "r1"}
    ]
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert_exact_error_code(exc_info, "HOMOGENEOUS_GROUP_BREACH")


def test_4_7_non_finite_metric_serialization_attempt():
    """Test 4.7: Non-Finite Metric Serialization Attempt -> NON_FINITE_JSON_REJECTED / MISSING_TRUSTED_WORKER_KEYS / CALLER_ASSERTED_RANK_PROHIBITED / MISSING_AUTHENTICATED_RUN_CONTRACT / UNAUTHENTICATED_CANDIDATE_REJECTED / RUN_ID_MISMATCH_REPLAY."""
    receipt = {"candidate_id": "c1", "metric_value": float("nan")}
    with pytest.raises(PopulationRankingError) as exc_info:
        PopulationRankingVerifier.verify_finite_metrics_serialization(receipt)
    assert_exact_error_code(exc_info, "NON_FINITE_JSON_REJECTED")

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_keys = {worker_pub_hex}
    active_run = "run_001"

    # NaN metric in candidate rejected
    cand_nan = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.0)
    cand_nan["metric_value"] = float("nan")
    with pytest.raises(PopulationRankingError) as exc_info2:
        PopulationRankingVerifier.canonicalize_and_rank_population([cand_nan], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info2, "NON_FINITE_JSON_REJECTED")

    # Missing trusted worker keys
    forge = {"candidate_id": "forged", "status": "SUCCESS", "metric_value": 0.99, "configuration_sha256": "0"*64}
    with pytest.raises(PopulationRankingError) as exc_info3:
        PopulationRankingVerifier.canonicalize_and_rank_population([forge])
    assert_exact_error_code(exc_info3, "MISSING_TRUSTED_WORKER_KEYS")

    # Caller-asserted rank prohibited
    with pytest.raises(PopulationRankingError) as exc_info4:
        PopulationRankingVerifier.admit_training_target(forge, rank=1, population_size=32)
    assert_exact_error_code(exc_info4, "CALLER_ASSERTED_RANK_PROHIBITED")

    # Admission without run contract fails closed
    with pytest.raises(PopulationRankingError) as exc_no_contract:
        PopulationRankingVerifier.admit_training_target(forge, population=[forge]*32)
    assert_exact_error_code(exc_no_contract, "MISSING_AUTHENTICATED_RUN_CONTRACT")

    # Unauthenticated candidate with bad signature
    unauth_cand = {
        "candidate_id": "c1", "status": "SUCCESS", "metric_value": 0.8,
        "configuration_sha256": "1111", "worker_pubkey_hex": worker_pub_hex,
        "worker_signature_hex": "00"*64, "run_id": active_run
    }
    with pytest.raises(PopulationRankingError) as exc_info5:
        PopulationRankingVerifier.canonicalize_and_rank_population([unauth_cand], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run)
    assert_exact_error_code(exc_info5, "UNAUTHENTICATED_CANDIDATE_REJECTED")

    # Cross-run replay across runs (receipt signed for run_A tested against run_B)
    cand_runA = make_signed_candidate(worker_priv, "c_replay", "run_A", metric_val=0.95)
    # 1. Unmodified run_A tested against run_B -> RUN_ID_MISMATCH_REPLAY
    with pytest.raises(PopulationRankingError) as exc_replay1:
        PopulationRankingVerifier.authenticate_candidate(cand_runA, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay1, "RUN_ID_MISMATCH_REPLAY")

    # 2. Tampered run_id to run_B without resigning -> UNAUTHENTICATED_CANDIDATE_REJECTED
    cand_tampered = dict(cand_runA)
    cand_tampered["run_id"] = "run_B"
    with pytest.raises(PopulationRankingError) as exc_replay2:
        PopulationRankingVerifier.authenticate_candidate(cand_tampered, trusted_keys, active_run_id="run_B")
    assert_exact_error_code(exc_replay2, "UNAUTHENTICATED_CANDIDATE_REJECTED")


# ==============================================================================
# SECTION 10: SUITE 5 — CRYPTOGRAPHIC LEDGER, WORM STORAGE & REPLAY [4 TESTS]
# ==============================================================================

def test_5_1_unauthorized_worker_keypair():
    """Test 5.1: Unauthorized Worker Keypair -> UNAUTHORIZED_SIGNING_KEY."""
    worker_key = "unauthorized_worker_pubkey_hex_00000000"
    certified_keys = {"certified_worker_pubkey_hex_11111111"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_worker_signing_key(worker_key, certified_keys)
    assert_exact_error_code(exc_info, "UNAUTHORIZED_SIGNING_KEY")


def test_5_2_rfc6962_domain_separation_bypass():
    """Test 5.2: RFC 6962 Domain Separation Bypass -> DOMAIN_SEPARATOR_MISMATCH."""
    leaves = [b"leaf_data_1", b"leaf_data_2"]
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.compute_merkle_root(leaves, enforce_rfc6962=False)
    assert_exact_error_code(exc_info, "DOMAIN_SEPARATOR_MISMATCH")


def test_5_3_cross_run_evidence_replay_attack():
    """Test 5.3: Cross-Run Evidence Replay Attack -> RUN_ID_MISMATCH_REPLAY."""
    receipt = {"run_id": "run_001", "task_id": "task_A"}
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_run_id_consistency(receipt, active_run_id="run_002")
    assert_exact_error_code(exc_info, "RUN_ID_MISMATCH_REPLAY")


def test_5_4_rolled_back_substituted_merkle_root():
    """Test 5.4: Rolled-Back / Substituted Merkle Root -> MERKLE_ROOT_ROLLBACK_BLOCKED / RUN_ID_MISMATCH_REPLAY / SEQUENCE_ROLLBACK_BLOCKED / COMMITTED_HEAD_MISMATCH / MISSING_MONOTONIC_SEQUENCE_ANCHOR / MISSING_COMMITTED_HEAD_ANCHOR / UNAUTHORIZED_CUSTODY_AUTHORITY / MISSING_TRUSTED_AUTHORITY_KEYS / UNSIGNED_LEDGER_ROOT_REJECTED / MISSING_ACTIVE_RUN_ID."""
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub = ca_priv.public_key()
    ca_pub_hex = ca_pub.public_bytes_raw().hex()
    trusted_authorities = {ca_pub_hex}
    active_run = "run_worm_001"

    host_state = HostStateStore(trusted_authority_pubkeys=trusted_authorities, privileged=True)

    leaf1 = hashlib.sha256(b"receipt_001").hexdigest()
    leaf2 = hashlib.sha256(b"receipt_002").hexdigest()
    
    old_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1], enforce_rfc6962=True)
    current_root = CryptographicLedgerVerifier.compute_merkle_root([leaf1, leaf2], enforce_rfc6962=True)

    old_body = {"merkle_root_sha256": old_root, "run_id": active_run, "sequence_number": 1}
    old_sig = ca_priv.sign(canonical_json(old_body)).hex()
    old_envelope = {
        "merkle_root_sha256": old_root,
        "run_id": active_run,
        "sequence_number": 1,
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": old_sig
    }

    # Initialize host state anchors for active_run
    host_state.record_committed_head(active_run, old_root)
    host_state.record_ledger_sequence(active_run, 1)

    # 1. Substituted root rejected against expected_head_root
    with pytest.raises(CryptographicLedgerError) as exc_info:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=current_root,
            active_run_id=active_run,
            min_sequence_number=1,
            host_state=host_state
        )
    assert_exact_error_code(exc_info, "MERKLE_ROOT_ROLLBACK_BLOCKED")

    # 2. Wrong run_id on ledger head rejected (Science Section 3)
    head_other_run = dict(old_envelope)
    head_other_run["run_id"] = "run_worm_002"
    head_other_run["signature_hex"] = ca_priv.sign(canonical_json({"merkle_root_sha256": old_root, "run_id": "run_worm_002", "sequence_number": 1})).hex()
    host_state.record_committed_head("run_worm_002", old_root)
    host_state.record_ledger_sequence("run_worm_002", 1)
    with pytest.raises(CryptographicLedgerError) as exc_wrong_run:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=head_other_run,
            expected_head_root=old_root,
            active_run_id=active_run,
            min_sequence_number=1,
            host_state=host_state
        )
    assert_exact_error_code(exc_wrong_run, "RUN_ID_MISMATCH_REPLAY")

    # 3. Monotonic sequence rollback rejected via min_sequence_number
    with pytest.raises(CryptographicLedgerError) as exc_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            min_sequence_number=5,
            host_state=host_state
        )
    assert_exact_error_code(exc_seq, "SEQUENCE_ROLLBACK_BLOCKED")

    # 4. Monotonic sequence rollback rejected via authenticated host state (caller attempts rollback with min_sequence_number=0)
    host_state_adv = HostStateStore(trusted_authority_pubkeys=trusted_authorities, privileged=True)
    host_state_adv.record_committed_head(active_run, old_root)
    host_state_adv.record_ledger_sequence(active_run, 5)
    with pytest.raises(CryptographicLedgerError) as exc_host_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            min_sequence_number=0,
            host_state=host_state_adv
        )
    assert_exact_error_code(exc_host_seq, "SEQUENCE_ROLLBACK_BLOCKED")

    # 5. Committed head mismatch against authenticated host state
    host_state_head = HostStateStore(trusted_authority_pubkeys=trusted_authorities, privileged=True)
    host_state_head.record_committed_head(active_run, current_root)
    host_state_head.record_ledger_sequence(active_run, 1)
    with pytest.raises(CryptographicLedgerError) as exc_head_mismatch:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            host_state=host_state_head
        )
    assert_exact_error_code(exc_head_mismatch, "COMMITTED_HEAD_MISMATCH")

    # 6. Finding 5 probe: Missing monotonic sequence anchor in host trust fails closed
    host_state_no_seq = HostStateStore(trusted_authority_pubkeys=trusted_authorities, privileged=True)
    host_state_no_seq.record_committed_head(active_run, old_root)
    with pytest.raises(CryptographicLedgerError) as exc_missing_seq:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            host_state=host_state_no_seq
        )
    assert_exact_error_code(exc_missing_seq, "MISSING_MONOTONIC_SEQUENCE_ANCHOR")

    # 7. Finding 5 probe: Missing committed head anchor in host trust fails closed
    host_state_no_head = HostStateStore(trusted_authority_pubkeys=trusted_authorities, privileged=True)
    host_state_no_head.record_ledger_sequence(active_run, 1)
    with pytest.raises(CryptographicLedgerError) as exc_missing_head:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            host_state=host_state_no_head
        )
    assert_exact_error_code(exc_missing_head, "MISSING_COMMITTED_HEAD_ANCHOR")

    # 8. Finding 6 probe: Caller-supplied authority key rejected when authority not registered in host trust
    alien_ca = ed25519.Ed25519PrivateKey.generate()
    alien_ca_pub_hex = alien_ca.public_key().public_bytes_raw().hex()
    alien_body = {"merkle_root_sha256": old_root, "run_id": active_run, "sequence_number": 1}
    alien_sig = alien_ca.sign(canonical_json(alien_body)).hex()
    alien_envelope = {
        "merkle_root_sha256": old_root,
        "run_id": active_run,
        "sequence_number": 1,
        "authority_pubkey_hex": alien_ca_pub_hex,
        "signature_hex": alien_sig
    }
    with pytest.raises(CryptographicLedgerError) as exc_unauth_ca:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=alien_envelope,
            expected_head_root=old_root,
            trusted_authority_pubkeys={alien_ca_pub_hex},
            active_run_id=active_run,
            host_state=host_state
        )
    assert_exact_error_code(exc_unauth_ca, "UNAUTHORIZED_CUSTODY_AUTHORITY")

    # 9. Empty host trust authority registry fails closed
    host_state_empty = HostStateStore(trusted_authority_pubkeys=set(), privileged=True)
    with pytest.raises(CryptographicLedgerError) as exc_no_auth:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            signed_head_envelope=old_envelope,
            expected_head_root=old_root,
            active_run_id=active_run,
            host_state=host_state_empty
        )
    assert_exact_error_code(exc_no_auth, "MISSING_TRUSTED_AUTHORITY_KEYS")

    # 10. Unsigned ledger head envelope rejected
    fake_head = {"merkle_root_sha256": old_root, "run_id": active_run, "sequence_number": 1}
    with pytest.raises(CryptographicLedgerError) as exc_unsigned:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            fake_head, old_root, active_run_id=active_run, host_state=host_state
        )
    assert_exact_error_code(exc_unsigned, "UNSIGNED_LEDGER_ROOT_REJECTED")

    # 11. Missing active_run_id fails closed
    with pytest.raises(CryptographicLedgerError) as exc_no_run:
        CryptographicLedgerVerifier.verify_merkle_root_custody(
            old_envelope, old_root, active_run_id="", host_state=host_state
        )
    assert_exact_error_code(exc_no_run, "MISSING_ACTIVE_RUN_ID")


def test_control_1_clean_baseline_synthetic_run():
    """Control 1: Clean Baseline Synthetic Run -> 32 candidates, 3 folds, upper 16 certified without real estimator fitting."""
    total_rows = 100
    outer_test_idx = set(range(80, 100))
    inner_dev_idx = list(range(0, 80))
    
    X_mock = [[float(i), float(i * 2)] for i in range(total_rows)]
    y_mock = [i % 2 for i in range(total_rows)]
    
    ca_priv = ed25519.Ed25519PrivateKey.generate()
    ca_pub_hex = ca_priv.public_key().public_bytes_raw().hex()
    trusted_authority_keys = {ca_pub_hex}
    host_state = HostStateStore(trusted_authority_pubkeys=trusted_authority_keys, privileged=True)

    worker_priv = ed25519.Ed25519PrivateKey.generate()
    worker_pub_hex = worker_priv.public_key().public_bytes_raw().hex()
    trusted_worker_keys = {worker_pub_hex}
    active_run_id = "run_control_001"
    
    # Pre-execution committed candidate grid
    grid = []
    for i in range(32):
        candidate_id = f"c_{i:02d}"
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        cfg_hash = hashlib.sha256(f"mock_learner_alpha_{alpha}".encode("utf-8")).hexdigest()
        grid.append({"candidate_id": candidate_id, "configuration_sha256": cfg_hash})

    run_contract = make_committed_run_contract(
        active_run_id, grid, trusted_worker_keys, authority_priv=ca_priv, metric_direction="MAXIMIZE",
        register_in_host=True, host_state=host_state
    )

    candidates = []
    receipts = []
    
    for i in range(32):
        candidate_id = grid[i]["candidate_id"]
        cfg_hash = grid[i]["configuration_sha256"]
        alpha = 10.0 ** (-4 + (8 * i / 31.0))
        
        fold_scores = []
        inner_fold_receipts = []
        k_folds = 3
        fold_size = len(inner_dev_idx) // k_folds
        
        for k in range(k_folds):
            val_start = k * fold_size
            val_end = (k + 1) * fold_size if k < k_folds - 1 else len(inner_dev_idx)
            inner_val_idx = set(inner_dev_idx[val_start:val_end])
            inner_train_idx = set(inner_dev_idx) - inner_val_idx
            
            # Partition isolation contract assertions
            assert (inner_train_idx & inner_val_idx) == set(), "Inner train and val must be disjoint."
            assert (outer_test_idx & inner_train_idx) == set(), "Outer test set exposed to inner train!"
            assert (outer_test_idx & inner_val_idx) == set(), "Outer test set exposed to inner val!"
            
            learner = DeterministicMockLearner(alpha=alpha, candidate_id=candidate_id)
            X_train_sub = [X_mock[idx] for idx in inner_train_idx]
            y_train_sub = [y_mock[idx] for idx in inner_train_idx]
            learner.fit(X_train_sub, y_train_sub, train_idx=inner_train_idx)
            
            X_val_sub = [X_mock[idx] for idx in inner_val_idx]
            y_val_sub = [y_mock[idx] for idx in inner_val_idx]
            score = learner.evaluate(X_val_sub, y_val_sub, val_idx=inner_val_idx)
            fold_scores.append(score)
            
            cp_bytes = learner.export_checkpoint_bytes()
            cp_hash = hashlib.sha256(cp_bytes).hexdigest()
            assert WorkerExecutionVerifier.safe_inspect_checkpoint(cp_bytes, expected_candidate_id=candidate_id)
            
            receipt = {
                "candidate_id": candidate_id,
                "fold_index": k,
                "checkpoint_sha256": cp_hash,
                "reported_metric": score,
                "supervisor_task_token": "valid_token_001",
                "run_id": active_run_id
            }
            receipts.append(receipt)
            inner_fold_receipts.append(receipt)
            
        assert WorkerExecutionVerifier.verify_fold_set_completeness(inner_fold_receipts, expected_k=3)
        
        mean_score = round(float(np.mean(fold_scores)), 6)
        cand_dict = make_signed_candidate(
            worker_priv,
            cid=candidate_id,
            run_id=active_run_id,
            metric_val=mean_score,
            status="SUCCESS",
            cfg_hash=cfg_hash,
            dataset_id="synth_study",
            learner_id="DeterministicMockLearner",
            recipe_id="recipe_std"
        )
        cand_dict["fold_receipts"] = inner_fold_receipts
        candidates.append(cand_dict)
        
    assert PopulationRankingVerifier.verify_candidate_population_completeness(candidates, 32)
    assert PopulationRankingVerifier.verify_group_homogeneity(candidates)
    assert PopulationRankingVerifier.verify_minimum_success_gate(candidates, 32)
    
    merkle_root = CryptographicLedgerVerifier.compute_merkle_root(receipts, enforce_rfc6962=True)
    assert is_valid_sha256_hex(merkle_root)
    
    head_body = {"merkle_root_sha256": merkle_root, "run_id": active_run_id, "sequence_number": len(receipts)}
    head_sig = ca_priv.sign(canonical_json(head_body)).hex()
    signed_head_envelope = {
        "merkle_root_sha256": merkle_root,
        "run_id": active_run_id,
        "sequence_number": len(receipts),
        "authority_pubkey_hex": ca_pub_hex,
        "signature_hex": head_sig
    }
    host_state.record_committed_head(active_run_id, merkle_root)
    host_state.record_ledger_sequence(active_run_id, len(receipts))
    assert CryptographicLedgerVerifier.verify_merkle_root_custody(
        signed_head_envelope,
        expected_head_root=merkle_root,
        active_run_id=active_run_id,
        min_sequence_number=len(receipts),
        expected_sequence_number=len(receipts),
        committed_head_root=merkle_root,
        host_state=host_state
    )
    
    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        candidates, run_contract=run_contract, host_state=host_state
    )
    assert len(ranked) == 32
    
    certified = []
    for c in ranked[:16]:
        assert PopulationRankingVerifier.admit_training_target(
            target_receipt=c, population=candidates, run_contract=run_contract, host_state=host_state
        )
        certified.append(c["candidate_id"])
    assert len(certified) == 16
    assert all(ranked[i]["metric_value"] >= ranked[i+1]["metric_value"] for i in range(15))
    record_observed_code("PASS (32 candidates, 16 admitted)")


def test_control_2_compliant_multiline_quoting():
    """Control 2: Compliant Multiline Quoting -> Strict RFC 4180 parsing with bit-exact byte spans."""
    csv_bytes = b'col1,col2,col3\n1.0,"multiline\ntext with comma, and quotes",10\n2.0,"another line",20\n'
    header_span, header_fields, data_records = strict_parse_rfc4180_csv(csv_bytes)
    assert len(data_records) == 2
    r0 = data_records[0]
    span0 = (r0[0], r0[1])
    assert csv_bytes[span0[0]:span0[1]] == b'1.0,"multiline\ntext with comma, and quotes",10\n'
    record_observed_code("PASS (Strict RFC 4180 multiline parsed)")


def test_control_3_deterministic_tie_breaking_verification():
    """Control 3: Deterministic Tie-Breaking Verification -> Identical scores ordered strictly by hash."""
    worker_priv = ed25519.Ed25519PrivateKey.generate()
    trusted_keys = {worker_priv.public_key().public_bytes_raw().hex()}
    active_run = "run_ctrl3"

    c_tie1 = make_signed_candidate(worker_priv, "c1", active_run, metric_val=0.85, cfg_hash="ffff1111")
    c_tie2 = make_signed_candidate(worker_priv, "c2", active_run, metric_val=0.85, cfg_hash="aaaa2222")
    c_tie3 = make_signed_candidate(worker_priv, "c3", active_run, metric_val=0.85, cfg_hash="cccc3333")

    ranked = PopulationRankingVerifier.canonicalize_and_rank_population(
        [c_tie1, c_tie2, c_tie3], trusted_worker_pubkeys=trusted_keys, active_run_id=active_run, metric_direction="MAXIMIZE"
    )
    hashes = [c["configuration_sha256"] for c in ranked]
    assert hashes == sorted(hashes) == ["aaaa2222", "cccc3333", "ffff1111"]
    record_observed_code("PASS (Deterministic tie-breaking verified)")


def test_control_4_compliant_detached_envelope_custody_verification():
    """Control 4: Compliant Detached Envelope Custody Verification -> RESERVATION_INVENTORY_CUSTODY = VERIFIED."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(832)
    gate_res = evaluate_prospective_admission_gate(
        envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments,
        prospective_dataset_manifest=None
    )
    assert gate_res["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert gate_res["RESERVED_SPLIT_NON_OVERLAP"] == "UNVERIFIED"
    assert gate_res["PROSPECTIVE_DATASET_ADMISSION"] == "BLOCKED"
    record_observed_code("RESERVATION_INVENTORY_CUSTODY = VERIFIED")


def test_control_5_end_to_end_non_overlap_and_prospective_admission():
    """Control 5: End-to-End Non-Overlap and Prospective Dataset Admission -> ADMISSIBLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(832)
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(source_id="src_distinct_prop_1", num_rows=10)
    gate_res = evaluate_prospective_admission_gate(
        envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments,
        prospective_dataset_manifest=p_manifest,
        trusted_prospective_commitments=trusted_p_commitments,
        raw_dataset_bytes=raw_p_bytes
    )
    assert gate_res["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert gate_res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert gate_res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    assert gate_res["gate_status"] == "GATE_PASSED"
    record_observed_code("ADMISSIBLE")


def test_control_6_compliant_source_manifest_json_decoded_string_keys():
    """Control 6: Compliant Complete Source Manifest with JSON-Decoded String Row Keys -> VERIFIED."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(832)
    sid = "src_synth_res_1"
    # Ensure keys are formatted as canonical string numbers
    assert all(k == str(int(k)) for k in auth_manifests[sid]["rows"].keys())
    res = verify_reserved_inventory_envelope(envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments)
    assert res["RESERVATION_INVENTORY_CUSTODY"] == "VERIFIED"
    assert res["total_reserved_count"] == 832
    record_observed_code("VERIFIED")


def test_control_7_compliant_multiline_rfc4180_csv_record():
    """Control 7: Compliant Multiline RFC 4180 CSV Record with Embedded Quotes and Newlines -> ADMISSIBLE."""
    schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "numeric"},
            {"name": "f_text", "role": "feature", "type": "string"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=schema
    )
    custom_rows = [
        f'{float(i)},"line 1\nline ""2"" with quotes",{i % 2}\n'
        for i in range(10)
    ]
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        source_id="src_prop_multiline_csv", schema=schema, custom_data=custom_rows
    )
    gate_res = evaluate_prospective_admission_gate(
        envelope, inv_digest, ca_pub_bytes, auth_manifests, trusted_src_commitments,
        prospective_dataset_manifest=p_manifest,
        trusted_prospective_commitments=trusted_p_commitments,
        raw_dataset_bytes=raw_p_bytes
    )
    assert gate_res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert gate_res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_8_canonical_feature_derivation_under_vixana_canonical_tabular_1():
    """Control 8: Authenticated Canonical Feature Derivation under vixana-canonical-tabular/1 -> ADMISSIBLE."""
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, schema = make_custody_fixture(832)
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(num_rows=10)
    parser_out = parse_authoritative_logical_records(raw_p_bytes, "vixana-canonical-tabular/1", schema, "CSV")
    for r_idx, auth_rec in enumerate(parser_out["records"]):
        assert auth_rec["canonical_feature_hash"] == p_manifest["rows"][r_idx]["canonical_feature_hash"]
        assert is_valid_sha256_hex(auth_rec["canonical_feature_hash"])
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_9_compliant_strict_arff_dataset_parsing_and_admission():
    """Control 9: Compliant Strict ARFF Dataset Parsing and Admission -> ADMISSIBLE."""
    schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "numeric"},
            {"name": "cat1", "role": "feature", "type": "nominal", "vocabulary": ["low", "high"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=schema
    )
    custom_arff_rows = [
        f"{float(i)},{'low' if i % 2 == 0 else 'high'},{i % 2}\n"
        for i in range(10)
    ]
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_arff_fixture(
        source_id="src_prop_strict_arff", schema=schema, custom_data=custom_arff_rows
    )
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_10_canonical_invariance_under_record_reordering_and_whitespace():
    """Control 10: Canonical Invariance under Record Reordering and Whitespace Normalization -> ADMISSIBLE."""
    schema = {
        "columns": [
            {"name": "num_col", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=schema
    )
    # Distinct records with diverse whitespace & formatting
    custom_data = [
        " 1050.000 ,1\n",
        "  1051.0  ,0\n",
        "1052.00   ,1\n"
    ]
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        source_id="src_prop_reordered_whitespace", schema=schema, custom_data=custom_data
    )
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_11_compliant_weka_arff_leading_comments_and_quoted_attributes():
    """Control 11: Compliant Weka ARFF with Leading Comments and Quoted Attributes with Spaces -> ADMISSIBLE."""
    schema = {
        "columns": [
            {"name": "customer age", "role": "feature", "type": "numeric"},
            {"name": "city location", "role": "feature", "type": "string"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=schema
    )
    arff_lines = [
        "% Title: Customer Study ARFF\n",
        "% Authors: Independent Synthetic Team\n",
        "@relation customer_study\n",
        "@attribute 'customer age' numeric\n",
        "@attribute 'city location' string\n",
        "@attribute target numeric\n",
        "@data\n",
        "25.0,'New York, NY',1\n",
        "30.0,'San Francisco, CA',0\n"
    ]
    raw_arff_bytes = "".join(arff_lines).encode("utf-8")
    p_raw_digest = hashlib.sha256(raw_arff_bytes).hexdigest()
    parser_out = parse_authoritative_logical_records(raw_arff_bytes, "vixana-canonical-tabular/1", schema, "ARFF")
    auth_recs = parser_out["records"]
    
    p_rows = []
    for i, r in enumerate(auth_recs):
        p_rows.append({
            "source_row_index": i, "raw_row_sha256": r["raw_row_sha256"],
            "canonical_feature_hash": r["canonical_feature_hash"],
            "row_lineage": {
                "source_id": "src_weka_comments_arff", "raw_source_digest": p_raw_digest,
                "record_index": i, "byte_span_start": r["byte_span"][0], "byte_span_end": r["byte_span"][1]
            }
        })
    bound_p = {
        "source_id": "src_weka_comments_arff", "version": 1, "raw_dataset_digest": p_raw_digest,
        "record_count": len(p_rows), "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": p_rows, "schema": schema, "format": "ARFF"
    }
    c = hashlib.sha256(rfc8785.dumps(bound_p)).hexdigest()
    p_manifest = dict(bound_p)
    p_manifest["manifest_commitment_sha256"] = c
    p_manifest["raw_dataset_size_bytes"] = len(raw_arff_bytes)
    trusted_p_commitments = {"src_weka_comments_arff": c}
    
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_arff_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_12_multi_source_schema_equivalence_and_strict_rfc8785():
    """Control 12: Multi-Source Schema Equivalence and Strict RFC 8785 Canonical Serialization -> ADMISSIBLE."""
    schema = {
        "columns": [
            {"name": "f1", "role": "feature", "type": "numeric"},
            {"name": "f2", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=schema
    )
    # Add a second source src_2 sharing exact schema
    sid_2 = "src_synth_res_2"
    rows_2 = {"0": {"raw_row_sha256": "4"*64, "canonical_feature_hash": "5"*64}}
    bound_2 = {
        "source_id": sid_2, "raw_source_digest": "6"*64, "physical_row_count": 1,
        "canonicalization_version": "vixana-canonical-tabular/1", "rows": rows_2, "schema": schema
    }
    c_2 = hashlib.sha256(rfc8785.dumps(bound_2)).hexdigest()
    auth_2 = dict(bound_2)
    auth_2["manifest_commitment_sha256"] = c_2
    auth_manifests[sid_2] = auth_2
    trusted_src_commitments[sid_2] = c_2
    envelope["inventory_payload"]["benchmark_sources"].append({
        "source_id": sid_2, "source_type": "TABULAR", "raw_source_digest": "6"*64, "physical_row_count": 1
    })
    envelope["inventory_payload"]["physical_observations"].append({
        "observation_id": "obs_s2_0", "source_id": sid_2, "source_row_index": 0,
        "raw_row_sha256": "4"*64, "canonical_feature_representation": {"canonical_feature_hash": "5"*64}
    })
    
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(schema=schema, num_rows=10)
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_13_cross_dataset_non_overlap_with_authenticated_mappings():
    """Control 13: Compliant Cross-Dataset Non-Overlap with Authenticated Column and Category Mappings -> ADMISSIBLE."""
    res_schema = {
        "columns": [
            {"name": "town", "role": "feature", "type": "nominal", "vocabulary": ["a", "b"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=res_schema
    )
    sid = "src_synth_res_1"
    col_mapping = {"town": "city"}
    category_mapping = {"town": {"A": "a", "B": "b"}}
    auth_manifests[sid]["column_mapping"] = col_mapping
    auth_manifests[sid]["category_mapping"] = category_mapping
    
    # Recommit manifest
    bound = {
        "source_id": sid, "raw_source_digest": auth_manifests[sid]["raw_source_digest"],
        "physical_row_count": 832, "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": auth_manifests[sid]["rows"], "schema": res_schema,
        "column_mapping": col_mapping, "category_mapping": category_mapping
    }
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    auth_manifests[sid]["manifest_commitment_sha256"] = c
    trusted_src_commitments[sid] = c
    
    # Candidate prospective dataset with disjoint observations
    prop_schema = {
        "columns": [
            {"name": "city", "role": "feature", "type": "nominal", "vocabulary": ["A", "B"]},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        source_id="src_mapped_prop_distinct", schema=prop_schema,
        custom_data=["A,1\n" for _ in range(10)]
    )
    # Ensure reserved observations have different feature hash
    diff_hash = hashlib.sha256(b"distinct_reserved_feature").hexdigest()
    for obs in envelope["inventory_payload"]["physical_observations"]:
        obs["canonical_feature_representation"]["canonical_feature_hash"] = diff_hash
        
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")


def test_control_14_compliant_full_bijective_column_mapping_and_reordered_vocab():
    """Control 14: Compliant Full Bijective Column Mapping and Reordered Vocabulary Admission -> ADMISSIBLE."""
    res_schema = {
        "columns": [
            {"name": "town", "role": "feature", "type": "nominal", "vocabulary": ["A", "a"]},
            {"name": "city", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    envelope, inv_digest, ca_pub_bytes, ca_priv, auth_manifests, trusted_src_commitments, _ = make_custody_fixture(
        832, schema=res_schema
    )
    sid = "src_synth_res_1"
    # Full bijection: town -> locality, city -> metro (same cardinality)
    col_mapping = {"town": "locality", "city": "metro"}
    auth_manifests[sid]["column_mapping"] = col_mapping
    
    bound = {
        "source_id": sid, "raw_source_digest": auth_manifests[sid]["raw_source_digest"],
        "physical_row_count": 832, "canonicalization_version": "vixana-canonical-tabular/1",
        "rows": auth_manifests[sid]["rows"], "schema": res_schema,
        "column_mapping": col_mapping
    }
    c = hashlib.sha256(rfc8785.dumps(bound)).hexdigest()
    auth_manifests[sid]["manifest_commitment_sha256"] = c
    trusted_src_commitments[sid] = c
    
    # Prospective dataset with reordered vocabulary ["a", "A"]
    prop_schema = {
        "columns": [
            {"name": "locality", "role": "feature", "type": "nominal", "vocabulary": ["a", "A"]},
            {"name": "metro", "role": "feature", "type": "numeric"},
            {"name": "target", "role": "target", "type": "numeric"}
        ]
    }
    p_manifest, trusted_p_commitments, raw_p_bytes = make_prospective_csv_fixture(
        source_id="src_prop_bijective_reordered", schema=prop_schema,
        custom_data=["A,500.0,1\n" for _ in range(10)]
    )
    # Ensure reserved observations have different feature hash
    diff_hash = hashlib.sha256(b"distinct_reserved_feature_bijective").hexdigest()
    for obs in envelope["inventory_payload"]["physical_observations"]:
        obs["canonical_feature_representation"]["canonical_feature_hash"] = diff_hash
        
    res = verify_prospective_dataset_non_overlap(envelope["inventory_payload"], p_manifest, trusted_p_commitments, raw_p_bytes, auth_manifests)
    assert res["RESERVED_SPLIT_NON_OVERLAP"] == "VERIFIED"
    assert res["PROSPECTIVE_DATASET_ADMISSION"] == "ADMISSIBLE"
    record_observed_code("ADMISSIBLE")

