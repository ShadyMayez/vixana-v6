"""Invented deterministic synthetic source; never reads dataset files."""
from .contracts import FEATURES


def synthetic_arff():
    header = '% invented synthetic rows; no Rice values\n@relation synthetic_b2\n'
    header += ''.join('@attribute '+name+' numeric\n' for name in FEATURES)
    header += '@attribute Class {Cammeo,Osmancik}\n@data\n'
    rows = [','.join(str((i+1)*(j+1)%10007) for j in range(7))+','+
            ('Cammeo' if i<1630 else 'Osmancik') for i in range(3810)]
    return (header+'\n'.join(rows)+'\n% terminal comment\n').encode()
