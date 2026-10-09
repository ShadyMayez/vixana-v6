"""Task-local Phase-1 regret, saturation, redundancy and portfolio diagnostics."""
from __future__ import annotations

from collections import Counter,defaultdict
import math
import random
import statistics


def normalize_successes(rows, *, maximize: bool):
    """Normalize within each family; failures remain missing, never worst scores."""
    by_family=defaultdict(list)
    for row in rows:
        if row['status']=='COMPLETED':
            value=row['original_metric']
            if value is None or not math.isfinite(value):
                raise ValueError('Successful evaluation has nonfinite metric')
            row['canonical_loss']=-value if maximize else value
            by_family[row['family_id']].append(row)
    for family,items in by_family.items():
        losses=[r['canonical_loss'] for r in items]
        low,high=min(losses),max(losses)
        denominator=max(high-low,1e-12)
        ordered=sorted(items,key=lambda r:(r['canonical_loss'],r['candidate_id']))
        for rank,row in enumerate(ordered,1):
            row['normalized_regret']=(row['canonical_loss']-low)/denominator
            row['within_family_rank']=rank
            row['family_candidate_count']=len(items)
    return rows


def candidate_table(rows,group_field):
    by_candidate=defaultdict(list)
    for row in rows:by_candidate[row['candidate_id']].append(row)
    output=[]
    for cid,items in sorted(by_candidate.items()):
        good=[r for r in items if r['status']=='COMPLETED']
        failures=Counter(r['status'] for r in items if r['status']!='COMPLETED')
        attempted=[r for r in items if r['status'] not in {'NOT_APPLICABLE','TIMEOUT','TIMEOUT_EXCEEDED'}]
        hard_failures=[r for r in attempted if r['status']!='COMPLETED']
        runtime=[r['elapsed_seconds'] for r in items if r['status']!='NOT_APPLICABLE' and r.get('elapsed_seconds') is not None]
        output.append({'candidate_id':cid,group_field:items[0][group_field],
          'evaluations':len(items),'completed':len(good),'status_counts':dict(failures),
          'applicable_attempts':len(attempted),'censored_timeouts':sum(r['status'] in {'TIMEOUT','TIMEOUT_EXCEEDED'} for r in items),
          'mean_within_family_rank':statistics.mean(r['within_family_rank'] for r in good) if good else None,
          'median_within_family_rank':statistics.median(r['within_family_rank'] for r in good) if good else None,
          'mean_normalized_regret':statistics.mean(r['normalized_regret'] for r in good) if good else None,
          'median_normalized_regret':statistics.median(r['normalized_regret'] for r in good) if good else None,
          'top1_frequency':sum(r['within_family_rank']<=1 for r in good)/len(good) if good else None,
          'top3_frequency':sum(r['within_family_rank']<=3 for r in good)/len(good) if good else None,
          'top5_frequency':sum(r['within_family_rank']<=5 for r in good)/len(good) if good else None,
          'near_best_frequency':sum(r['normalized_regret']<=0.05 for r in good)/len(good) if good else None,
          'failure_rate':len(hard_failures)/len(attempted) if attempted else None,
          'timeout_rate':sum(r['status']=='TIMEOUT' for r in items)/len(items),
          'median_runtime_sec':statistics.median(runtime) if runtime else None,
          'p90_runtime_sec':sorted(runtime)[min(len(runtime)-1,math.ceil(.9*len(runtime))-1)] if runtime else None,
          'peak_memory_bytes':max((r.get('peak_process_tree_rss_bytes') or 0) for r in items)})
    return output


def saturation(rows,group_field,seed=61051,repeats=80):
    by_group=defaultdict(set)
    all_families={r['family_id'] for r in rows}
    families=sorted({r['family_id'] for r in rows if r['status']=='COMPLETED'})
    if not families:
        raise ValueError('Saturation requires at least one evaluable family')
    scores={}
    for row in rows:
        by_group[row[group_field]].add(row['candidate_id'])
        if row['status']=='COMPLETED':scores[(row['family_id'],row['candidate_id'])]=row['normalized_regret']
    result={}
    for group,cids in sorted(by_group.items()):
        candidates=sorted(cids)
        m_values=sorted({m for m in (1,2,4,6,8,10,12,16,20,24,32,len(candidates)) if m<=len(candidates)})
        curve=[]
        for m in m_values:
            regrets=[];coverage=[]
            for repeat in range(repeats):
                selected=random.Random(f'{seed}:{group}:{m}:{repeat}').sample(candidates,m)
                observed=[min(scores[(f,c)] for c in selected if (f,c) in scores)
                          for f in families if any((f,c) in scores for c in selected)]
                if observed:regrets.append(statistics.mean(observed))
                coverage.append(len(observed)/len(families))
            curve.append({'m':m,'expected_normalized_regret':statistics.mean(regrets) if regrets else None,
                          'family_coverage':statistics.mean(coverage)})
        point=len(candidates)
        for i in range(2,len(curve)):
            a,b,c=curve[i-2:i+1]
            if all(x['expected_normalized_regret'] is not None for x in (a,b,c)):
                if a['expected_normalized_regret']-b['expected_normalized_regret']<.01 and b['expected_normalized_regret']-c['expected_normalized_regret']<.01 and c['family_coverage']>=.95:
                    point=b['m'];break
        result[group]={'candidate_count':len(candidates),'curve':curve,
                       'evaluable_family_count':len(families),
                       'excluded_family_ids':sorted(all_families-set(families)),
                       'provisional_saturation_point':point,
                       'point_rule':'First two successive sampled mean-regret improvements below 0.01 with >=95% family coverage; otherwise max tested m. Pilot-only estimate.'}
    return result


def redundancy(rows,minimum_shared=5,max_pairs=100):
    vectors=defaultdict(dict)
    for row in rows:
        if row['status']=='COMPLETED':vectors[row['candidate_id']][row['family_id']]=row['normalized_regret']
    ids=sorted(vectors);pairs=[]
    for i,a in enumerate(ids):
        for b in ids[i+1:]:
            shared=sorted(vectors[a].keys()&vectors[b].keys())
            if len(shared)<minimum_shared:continue
            left=[vectors[a][f] for f in shared];right=[vectors[b][f] for f in shared]
            ma,mb=statistics.mean(left),statistics.mean(right)
            numer=sum((x-ma)*(y-mb) for x,y in zip(left,right))
            da=sum((x-ma)**2 for x in left);db=sum((y-mb)**2 for y in right)
            if da<=1e-12 or db<=1e-12:continue
            corr=numer/math.sqrt(da*db)
            disagreement=statistics.mean(abs(x-y) for x,y in zip(left,right))
            if corr>=.98 and disagreement<=.05:
                pairs.append({'candidate_a':a,'candidate_b':b,'shared_families':len(shared),
                              'regret_correlation':corr,'mean_abs_regret_difference':disagreement})
    pairs.sort(key=lambda x:(-x['regret_correlation'],x['mean_abs_regret_difference'],x['candidate_a'],x['candidate_b']))
    return {'near_duplicate_pairs_count':len(pairs),'top_pairs':pairs[:max_pairs],
            'rule':'Pearson correlation >=0.98 and mean absolute normalized-regret difference <=0.05 on shared pilot families. Distinct niche wins can still justify both candidates.'}


def _select_greedy(training,candidates,scores,count):
    chosen=[]
    for _ in range(min(count,len(candidates))):
        best=None;best_key=None
        for candidate in candidates:
            if candidate in chosen:continue
            trial=chosen+[candidate]
            losses=[min(scores[(f,c)] for c in trial if (f,c) in scores)
                    for f in training if any((f,c) in scores for c in trial)]
            key=(len(losses),-statistics.mean(losses) if losses else float('-inf'),candidate)
            if best_key is None or key>best_key:best,best_key=candidate,key
        if best is None:break
        chosen.append(best)
    return chosen


def leave_one_family_out_portfolios(rows,sizes=(1,3,5,10)):
    families=sorted({r['family_id'] for r in rows});candidates=sorted({r['candidate_id'] for r in rows})
    scores={(r['family_id'],r['candidate_id']):r['normalized_regret'] for r in rows if r['status']=='COMPLETED'}
    report={}
    for size in sizes:
        holdouts=[]
        for family in families:
            training=[x for x in families if x!=family]
            chosen=_select_greedy(training,candidates,scores,size)
            observed=[scores[(family,c)] for c in chosen if (family,c) in scores]
            holdouts.append({'heldout_family_id':family,'selected_on_other_families':chosen,
                             'heldout_normalized_regret':min(observed) if observed else None,
                             'covered':bool(observed)})
        valid=[x['heldout_normalized_regret'] for x in holdouts if x['covered']]
        report[str(size)]={'mean_heldout_normalized_regret':statistics.mean(valid) if valid else None,
                           'covered_families':len(valid),'total_families':len(families),'holdouts':holdouts}
    report['oracle']={'mean_normalized_regret':0.0 if all(any(f==x[0] for x in scores) for f in families) else None,
                      'scope':'Exploratory pilot candidates on the same pilot families; optimistic design diagnostic.'}
    return report
