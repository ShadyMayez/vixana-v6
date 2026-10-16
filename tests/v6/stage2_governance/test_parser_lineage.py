from dataclasses import replace
import copy
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError, MAX_SOURCE_BYTES
from backend.automl.v6.stage2_governance.parser import parse_synthetic, validate_byte_account, verify_parsed
from backend.automl.v6.stage2_governance.lineage import build_lineage, verify_lineage, canonical_features, validate_bijection


@pytest.mark.parametrize('raw', [
    b'f1,f2,target\r\n"1,2,0\r\n', b'f1,f2,target\r\n1"x,2,0\r\n',
    b'f1,f2,target\r\n"1"x,2,0\r\n', b'f1,f2,target\r\n1,2\r\n',
    b'f1,f2,target\r\n1,2,0,4\r\n', b'f1,f2,target\r\n\xff,2,0\r\n',
    b'f1,f2,target\r\n1,2,"', b'x'*(MAX_SOURCE_BYTES+1),
])
def test_malformed_csv(case, raw):
    with pytest.raises(GovernanceError):
        parse_synthetic(raw, case['schema'], 'CSV')


def test_csv_multiline_and_nonrecord_accounting():
    schema = {'columns':[{'name':'category','type':'nominal','role':'feature','vocabulary':['a\nb']},
                         {'name':'target','type':'integer','role':'target'}]}
    raw = b'category,target\r\n"a\nb",0\r\n'
    parsed = parse_synthetic(raw, schema, 'CSV')
    assert validate_byte_account(parsed) == raw
    assert parsed.raw[parsed.records[0].start:parsed.records[0].end] == b'"a\nb",0'
    assert parsed.records[0].values == ('a\nb', '0')
    assert parsed == parse_synthetic(raw, schema, 'CSV')


def test_arff_comment_metadata_and_byte_coverage(case):
    raw = b'% synthetic only\n@relation demo\n@attribute f1 numeric\n@attribute f2 numeric\n@attribute target numeric\n@data\n1,2,0\n% gap\n3,4,1\n'
    parsed = parse_synthetic(raw, case['schema'], 'WEKA_ARFF')
    assert validate_byte_account(parsed) == raw
    assert {'comment','metadata','record','separator','trailing'} <= {s.kind for s in parsed.spans}
    assert parsed.records[1].start > parsed.records[0].end


@pytest.mark.parametrize('declaration', [b'@attribute f1 string', b'@attribute f1 {a,b}', b'@attribute f1 numeric\n@attribute f1 numeric'])
def test_arff_ambiguous_or_substituted_schema(case, declaration):
    raw = b'@relation x\n'+declaration+b'\n@attribute f2 numeric\n@attribute target numeric\n@data\n1,2,0\n'
    with pytest.raises(GovernanceError):
        parse_synthetic(raw, case['schema'], 'WEKA_ARFF')


def test_unaccounted_bytes_offsets_and_parsed_value_tampering(case):
    parsed = case['parsed']
    with pytest.raises(GovernanceError):
        validate_byte_account(replace(parsed, spans=parsed.spans[:-1]))
    with pytest.raises(GovernanceError):
        verify_parsed(replace(parsed, records=(replace(parsed.records[0], start=0),)+parsed.records[1:]))
    with pytest.raises(GovernanceError):
        verify_parsed(replace(parsed, records=(replace(parsed.records[0], values=('9','9','0')),)+parsed.records[1:]))


@pytest.mark.parametrize('token', ['NaN', 'Infinity', '-Infinity', '1e999', '?', ''])
def test_unsupported_numeric_values(case, token):
    with pytest.raises(GovernanceError):
        canonical_features([token, '2', '0'], case['schema'])


def test_canonical_column_reorder_identity(case):
    schema = {'columns':list(reversed(case['schema']['columns']))}
    assert canonical_features(['1','2','0'], case['schema']) == canonical_features(['0','2','1'], schema)


def test_category_collision_and_mapping():
    schema = {'columns':[{'name':'x','type':'nominal','role':'feature','vocabulary':['A','a']},
                         {'name':'y','type':'integer','role':'target'}]}
    with pytest.raises(GovernanceError, match='CATEGORY_COLLISION'):
        canonical_features(['A','0'], schema)
    with pytest.raises(GovernanceError, match='NON_BIJECTIVE_MAPPING'):
        validate_bijection({'a':'x','b':'x'}, ['a','b'], ['x','y'])
    validate_bijection({'a':'x','b':'y'}, ['a','b'], ['x','y'])


@pytest.mark.parametrize('attack', ['byte','offset','omission','reorder','feature','target','schema','chain'])
def test_lineage_mutations(case, attack):
    parsed, ledger = case['parsed'], case['ledger']
    if attack == 'byte': parsed = replace(parsed, raw=parsed.raw.replace(b'1000', b'9000', 1))
    elif attack == 'offset': parsed = replace(parsed, records=(replace(parsed.records[0], start=0),)+parsed.records[1:])
    elif attack == 'omission': ledger = replace(ledger, rows=ledger.rows[1:])
    elif attack == 'reorder': ledger = replace(ledger, rows=tuple(reversed(ledger.rows)))
    elif attack == 'feature': ledger = replace(ledger, rows=(replace(ledger.rows[0], feature_json=b'{}'),)+ledger.rows[1:])
    elif attack == 'target': ledger = replace(ledger, rows=(replace(ledger.rows[0], target_json=b'1'),)+ledger.rows[1:])
    elif attack == 'schema': ledger = replace(ledger, schema_digest='0'*64)
    else: ledger = replace(ledger, chain_head='0'*64)
    with pytest.raises(GovernanceError): verify_lineage(parsed, ledger)


def test_duplicate_census_and_contradictory_policy(case):
    raw = b'f1,f2,target\n1,2,0\n1,2,0\n1.0,2.0,0\n'
    ledger = build_lineage(parse_synthetic(raw, case['schema'], 'CSV'))
    assert ledger.physical_duplicates == ((0,1),)
    assert ledger.logical_duplicates == ((0,1,2),)
    assert len({r.physical_digest for r in ledger.rows}) == 3
    with pytest.raises(GovernanceError, match='CONTRADICTORY_OBSERVATION_REJECTED'):
        build_lineage(parse_synthetic(raw+b'1,2,1\n', case['schema'], 'CSV'))


def test_nominal_mapping_requires_complete_target_vocabulary():
    source = {'columns':[{'name':'x','type':'nominal','role':'feature','vocabulary':['red','blue']},
                         {'name':'y','type':'integer','role':'target'}]}
    target = {'columns':[{'name':'color','type':'nominal','role':'feature','vocabulary':['r','b']},
                         {'name':'y','type':'integer','role':'target'}]}
    mapped = canonical_features(['red','0'], source, {'x':'color'}, {'x':{'red':'r','blue':'b'}}, target)
    assert mapped == canonical_features(['r','0'], target)
    with pytest.raises(GovernanceError, match='NON_BIJECTIVE_MAPPING'):
        canonical_features(['red','0'], source, {'x':'color'}, {'x':{'red':'r','blue':'r'}}, target)
    with pytest.raises(GovernanceError, match='MISSING_MAPPING_TARGET_SCHEMA'):
        canonical_features(['red','0'], source, {'x':'color'}, {'x':{'red':'r','blue':'b'}})


@pytest.mark.parametrize('format', ['JSON','PARQUET','csv',None])
def test_unsupported_format_fails_closed(case, format):
    with pytest.raises(GovernanceError): parse_synthetic(case['raw'], case['schema'], format)


def test_low_class_count_rejected(case):
    from backend.automl.v6.stage2_governance.partition import partition_payload
    raw = b'f1,f2,target\n1,2,0\n3,4,1\n'
    parsed = parse_synthetic(raw, case['schema'], 'CSV')
    with pytest.raises(GovernanceError, match='CLASS_REPRESENTATION_INFEASIBLE'):
        partition_payload(parsed, build_lineage(parsed), 'synth_small', 'fixed')


@pytest.mark.parametrize('declaration', ["@attribute x {'red,blue}", '@attribute x {red,blue,}', '@attributex x {red,blue}'])
def test_arff_malformed_nominal_declaration_rejected(declaration):
    vocabulary = ['red,blue'] if "'" in declaration else ['red','blue']
    schema = {'columns':[{'name':'x','type':'nominal','role':'feature','vocabulary':vocabulary},
                         {'name':'y','type':'numeric','role':'target'}]}
    value = "'red,blue'" if "'" in declaration else 'red'
    raw = f'@relation x\n{declaration}\n@attribute y numeric\n@data\n{value},0\n'.encode()
    with pytest.raises(GovernanceError): parse_synthetic(raw, schema, 'WEKA_ARFF')


def test_arff_extra_trailing_delimiter_rejected(case):
    raw = b'@relation x\n@attribute f1 numeric\n@attribute f2 numeric\n@attribute target numeric\n@data\n1,2,0,\n'
    with pytest.raises(GovernanceError): parse_synthetic(raw, case['schema'], 'WEKA_ARFF')

@pytest.mark.parametrize('separator', [b'\r\n', b'\n', b'\r'])
def test_record_separators_are_separate_bytes(case, separator):
    raw = separator.join([b'f1,f2,target', b'1,2,0', b'3,4,1', b''])
    parsed = parse_synthetic(raw, case['schema'], 'CSV')
    assert all(not raw[r.start:r.end].endswith((b'\r', b'\n')) for r in parsed.records)
    assert validate_byte_account(parsed) == raw


def test_malformed_mapping_and_spans_have_explicit_error_types(case):
    with pytest.raises(GovernanceError): validate_bijection({'a':[]}, ['a'], ['b'])
    with pytest.raises(GovernanceError): canonical_features(None, case['schema'])
    with pytest.raises(GovernanceError): validate_byte_account(replace(case['parsed'], spans=(1,)))
