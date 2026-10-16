"""Local policy only; no network calls or archive extraction."""
import pytest
from backend.automl.v6.stage2_governance.common import GovernanceError
from backend.automl.v6.controlled_review.acquisition import validate_https_resource,validate_redirect,validate_archive_inventory,acquire_live_source

URL='https://archive.ics.uci.edu/synthetic-policy-fixture'


def test_disabled_acquisition_and_redirect():
    assert validate_https_resource(URL,URL)==URL
    with pytest.raises(GovernanceError): acquire_live_source(URL,authorized=True)
    with pytest.raises(GovernanceError): validate_redirect(URL,URL)
    with pytest.raises(GovernanceError): validate_https_resource(URL,URL+'-different')


@pytest.mark.parametrize('url',['http://archive.ics.uci.edu/f','https://archive.ics.uci.edu.evil/f',
    'https://user@archive.ics.uci.edu/f','https://archive.ics.uci.edu:444/f',
    'https://archive.ics.uci.edu/f?query=x','https://archive.ics.uci.edu/f#x',
    'https://archive.ics.uci.edu/%2e%2e/f','https://archive.ics.uci.edu/../f',
    'https://archive.ics.uci.edu/white space'])
def test_source_policy_rejects_unsafe_urls(url):
    with pytest.raises(GovernanceError): validate_https_resource(url,url)


def member(**changes):
    return dict({'name':'generated.arff','size':100,'compressed_size':80,'kind':'regular','encrypted':False},**changes)


def test_inventory_positive_only_no_extraction():
    assert validate_archive_inventory([member()])['extraction_enabled'] is False


@pytest.mark.parametrize('changes',[{'name':'../escape.arff'},{'name':'/absolute.arff'},
    {'name':'nested/file.arff'},{'name':'payload.zip'},{'kind':'symlink'},{'kind':'device'},
    {'encrypted':True},{'size':524289},{'size':True},{'compressed_size':0},{'size':10001,'compressed_size':1},
    {'name':'notice.txt','size':8193}])
def test_unsafe_archive_descriptors(changes):
    with pytest.raises(GovernanceError): validate_archive_inventory([member(**changes)])


def test_duplicates_count_and_total_budget():
    for items in [[member(),member(name='GENERATED.arff')], [member(name=f'x{i}.txt') for i in range(5)],
                  [member(size=400000,compressed_size=300000),member(name='second.arff',size=400000,compressed_size=300000)]]:
        with pytest.raises(GovernanceError): validate_archive_inventory(items)
