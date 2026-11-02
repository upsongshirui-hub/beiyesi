import json
import shutil
import subprocess
from pathlib import Path
import pytest
from app.network_lab import network, validate
from app.lesson_pipeline import _effective_changes, _default_params, validate_interaction_params

def test_known_graph_and_node_removal():
    triangle = network({'n': 3, 'edges': [[0,1],[1,2],[0,2]]})
    assert triangle['degrees'] == [2,2,2]
    assert triangle['density'] == triangle['clustering'] == triangle['path_length_largest'] == 1
    path = network({'n': 3, 'edges': [[0,1],[1,2]]})
    assert path['path_length_largest'] == pytest.approx(4/3)
    cut = network({'n': 3, 'edges': [[0,1],[1,2]], 'removed_node': 1})
    assert cut['components'] == 2 and cut['degrees'] == [0,None,0]
    assert cut['edge_count'] == 0 and cut['path_length_largest'] == 0

@pytest.mark.parametrize('params', [{'n': True}, {'n':2}, {'seed':-1}, {'neighbors':3}, {'edges':[[0,1],[1,0]]}, {'edges':[[0,0]]}, {'probability':float('nan')}])
def test_invalid_parameters(params):
    assert validate(params)
    with pytest.raises(ValueError): network(params)

def test_model_limits_and_effective_parameters():
    assert network({'model':'er','probability':0})['edge_count'] == 0
    assert network({'n':12,'model':'er','probability':1})['edge_count'] == 66
    assert network({'n':12,'model':'ws','probability':0,'neighbors':4})['edge_count'] == 24
    assert network({'n':12,'model':'ba','attachment':2})['edge_count'] == 20
    for template in ['network-structure-lab-v1','network-models-lab-v1']:
        assert not validate_interaction_params(template, _default_params(template))
    assert _effective_changes('network-models-lab-v1', {'model':'ba'}, {'probability':.9}) == []
    assert _effective_changes('network-models-lab-v1', {'model':'ba'}, {'attachment':3}) == ['attachment']

def test_browser_and_server_share_exact_network_algorithm():
    root = Path(__file__).resolve().parents[2]
    cases = [{'n':8,'model':model,'seed':seed,'removed_node':removed,'edges':[[0,1],[1,2],[2,0],[3,4]]}
             for model in ['manual','er','ws','ba'] for seed in [0,42,4294967295] for removed in [-1,0]]
    js = "import {computeNetworkLab} from './web/lesson-interactions.js'; console.log(JSON.stringify("+json.dumps(cases)+".map(computeNetworkLab)));"
    result = subprocess.run([shutil.which('node'),'--input-type=module','-e',js],cwd=root,text=True,capture_output=True,check=True)
    for params, actual in zip(cases, json.loads(result.stdout)):
        expected = network(params)
        assert actual.keys() == expected.keys()
        for key,value in expected.items():
            assert actual[key] == pytest.approx(value) if isinstance(value,float) else actual[key] == value
