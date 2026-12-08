import json,sys
d=json.load(open(sys.argv[1]))
cfgs=sys.argv[2].split(',') if len(sys.argv)>2 else list(d['pairs'])
if 'acc' in sys.argv:
    for s,v in d['accounting'].items(): print(s,v)
for cfg in cfgs:
    print('==',cfg)
    for k,v in d['pairs'][cfg].items():
        a=v['1e-12']; m=v['0.001']
        st=' '.join(s+':'+str(x['won'])+'/'+str(x['lost']) for s,x in a['strata'].items())
        p=a['wilcoxon_p'] or float('nan'); h=v['holm_p_all_pairs'] or float('nan')
        print(f"{k:52s} n={a['tasks']} {a['won']}-{a['lost']}-{a['tied']} med={a['median']*100:+.2f}% CI[{a['ci95'][0]*100:+.2f},{a['ci95'][1]*100:+.2f}] p={p:.2g} holm={h:.2g} |0.1%: {m['won']}-{m['lost']}-{m['tied']} | {st} imp={a['decided_by_imputation']} foldSD={a['median_within_task_fold_sd']}")
if 'fr' in sys.argv: print(json.dumps(d['friedman'],indent=0))
