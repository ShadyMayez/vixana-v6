"""Aggregate-only Rice inspection using the unchanged frozen tabular semantics.

No partitions, target encoding, authority fixtures or model APIs are imported.
The caller must establish containment and custody before calling this module.
"""
from collections import Counter, defaultdict
import hashlib
import math
import re

from backend.automl.v6.stage2_governance.common import require, CANONICAL_VERSION
from backend.automl.v6.stage2_governance.frozen import load_verifier
from backend.automl.v6.stage2_governance.parser import parse_synthetic, validate_byte_account
from backend.automl.v6.stage2_governance.lineage import _canonical_features, build_lineage
from backend.automl.v6.stage2_governance.profile import QualificationProfile, qualification_profile

FEATURES=('Area','Perimeter','Major_Axis_Length','Minor_Axis_Length','Eccentricity','Convex_Area','Extent')
LABELS=['Cammeo','Osmancik']


def inspect_arff(raw):
    require(type(raw) is bytes and 0<len(raw)<=524288,'SOURCE_SIZE_LIMIT')
    # Only declarations may be included in error evidence; never row samples.
    columns=[]
    declarations=[]
    relations=[]
    for line in raw.decode('utf-8',errors='strict').splitlines():
        stripped=line.strip()
        if stripped.lower()=='@data': break
        if stripped.lower().startswith('@relation'):
            require(len(stripped.encode())<=512 and len(relations)==0,'RICE_RELATION_METADATA_LIMIT')
            relations.append(stripped)
        if stripped.lower().startswith('@attribute'):
            match=re.fullmatch(r'@attribute\s+([A-Za-z_][A-Za-z0-9_]*)\s+(.+)',stripped,re.I)
            require(match is not None,'RICE_UNSUPPORTED_DECLARATION_SYNTAX')
            name,kind=match.groups()
            require(name in (*FEATURES,'Class'),'RICE_UNEXPECTED_COLUMN')
            declarations.append({'name':name,'declaration':kind})
            if name=='Class':
                # Exact published vocabulary; no inferred target mapping.
                require(re.fullmatch(r'\{\s*Cammeo\s*,\s*Osmancik\s*\}',kind) is not None,
                        'RICE_CLASS_VOCABULARY_MISMATCH')
                columns.append({'name':name,'type':'nominal','role':'target','vocabulary':LABELS})
            else:
                require(kind.lower() in {'real','numeric','integer'},'RICE_NONNUMERIC_FEATURE')
                columns.append({'name':name,'type':kind.lower(),'role':'feature'})
    require([c['name'] for c in columns]==[*FEATURES,'Class'],'RICE_SCHEMA_MISMATCH')
    schema={'columns':columns}
    with qualification_profile(QualificationProfile()):
        parsed=parse_synthetic(raw,schema,'WEKA_ARFF')  # Pure existing bounded parser; no synthetic authorities.
        require(validate_byte_account(parsed)==raw,'SOURCE_RECONSTRUCTION_MISMATCH')
        verifier=load_verifier()
        physical=Counter()
        logical=defaultdict(Counter)
        class_counts=Counter()
        missing=Counter({name:0 for name in (*FEATURES,'Class')})
        invalid_numeric=0
        for row in parsed.records:
            require(row.values[-1] in LABELS,'RICE_CLASS_VALUE_MISMATCH')
            class_counts[row.values[-1]]+=1
            for name,value in zip((*FEATURES,'Class'),row.values):
                if value.strip() in {'','?'}: missing[name]+=1
            for value in row.values[:-1]:
                try: valid=math.isfinite(float(value))
                except ValueError: valid=False
                invalid_numeric+=not valid
            physical[hashlib.sha256(raw[row.start:row.end]).hexdigest()]+=1
            feature,_,target=_canonical_features(row.values,schema,None,None,None,verifier)
            logical[feature][target]+=1
        contradictions=sum(len(labels)>1 for labels in logical.values())
        # Contradictions still receive an aggregate census, never a valid ledger.
        ledger=build_lineage(parsed) if contradictions==0 else None
        spans=Counter()
        span_counts=Counter()
        for span in parsed.spans:
            spans[span.kind]+=span.end-span.start
            span_counts[span.kind]+=1
        groups=[sum(labels.values()) for labels in logical.values()]
        duplicate_groups=sum(size>1 for size in groups)
        matching_groups=sum(sum(v.values())>1 and len(v)==1 for v in logical.values())
        # Aggregate count arithmetic only; no row IDs, salt or memberships.
        feasibility={label:{'development':70*n//100,'validation':15*n//100,
                            'reserved':n-70*n//100-15*n//100} for label,n in sorted(class_counts.items())}
        all_comment_lines=[line for line in raw.decode('utf-8').splitlines() if line.lstrip().startswith('%')]
        joined_comments='\n'.join(all_comment_lines)
        require(len(joined_comments.encode())<=8192,'RICE_COMMENT_REVIEW_LIMIT')
        return {'status':'UNADMITTED_RICE_CONTENT_INSPECTED','source_bytes':len(raw),
                'source_sha256':hashlib.sha256(raw).hexdigest(),'records':len(parsed.records),
                'feature_count':7,'declarations':declarations,'target_vocabulary':LABELS,
                'class_counts':dict(class_counts),'missing_counts':dict(missing),
                'invalid_numeric_values':invalid_numeric,'span_bytes':dict(spans),'span_counts':dict(span_counts),
                'source_reconstructed_exactly':True,'schema_sha256':hashlib.sha256(parsed.schema_json).hexdigest(),
                'canonicalization_version':CANONICAL_VERSION,'canonicalization_compatible':True,
                'lineage_chain':ledger.chain_head if ledger else None,
                'physical_duplicate_groups':sum(v>1 for v in physical.values()),
                'physical_duplicate_excess_rows':sum(v-1 for v in physical.values()),
                'logical_duplicate_groups':duplicate_groups,'logical_duplicate_excess_rows':sum(v-1 for v in groups),
                'matching_label_duplicate_groups':matching_groups,'contradictory_feature_groups':contradictions,
                'unique_feature_vectors':len(logical),'largest_feature_group':max(groups),
                'theoretical_class_counts_only':feasibility,'partitions_created':False,
                'duplicate_group_feasibility':'UNCONSTRAINED_BY_EXACT_DUPLICATES' if duplicate_groups==0 else 'REQUIRES_SEPARATE_GROUP_POLICY_REVIEW',
                'target_encoding':'NONE; nominal source labels retained; frozen target identity normalization only',
                'design2_limit':'Nominal-to-binary learner mapping remains unapproved; no partition function called.',
                'comments_for_local_review':all_comment_lines,
                'relations_for_local_review':relations,
                'privacy':{'expected_columns_only':True,'numeric_features_only':True,
                           'target_values_limited_to_declared_rice_labels':True,
                           'comment_lines':len(all_comment_lines),'comment_bytes':len(joined_comments.encode()),
                           'comments_sha256':hashlib.sha256(joined_comments.encode()).hexdigest(),
                           'comment_email_pattern_count':len(re.findall(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}',joined_comments)),
                           'comment_url_pattern_count':len(re.findall(r'https?://\S+',joined_comments)),
                           'limitation':'Automated schema/comment screening is not proof of zero PII; ancillary notice reviewed separately.'}}
