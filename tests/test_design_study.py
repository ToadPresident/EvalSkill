from itertools import combinations
import numpy as np
import pytest
from evalskill.core.scripts.design_study import plan


def test_nested_balanced_risk_and_setup():
    x = np.array([[[0, 1], [0, 1], [0, 1]], [[1, 1], [1, 1], [1, 1]]],float)
    d = plan(x,"nested",20,4,12,0,1)
    assert d["raw_components"] == {"task":-.25,"run":.5}
    assert d["clipped"] == ["task"]
    assert d["selected"]["n"] == 12
    assert d["selected"]["predicted_mse"] == pytest.approx(.5*(1/12-1/80))
    d = plan(x,"nested",20,4,12,2,1)
    assert d["selected"]["k"] == 4 and d["selected"]["n"]==2
    assert d["pilot_cost"]==12 and d["cost_with_pilot"]==24


def test_judge_vs_item_dominance_and_no_variation():
    x = np.zeros((2,8,3))
    x[0,:,0] = 1
    d = plan(x,"crossed",40,5,24,0,1)
    assert d["selected"]["k"]==5
    assert d["components"]["judge"] == pytest.approx(1/3)
    same = np.swapaxes(x,1,2)
    assert plan(same,"crossed",40,5,24,0,1)["selected"]["k"]==1
    assert plan(x*0,"crossed",40,5,24,0,1)["status"]=="no_pilot_variation"


@pytest.mark.parametrize("design",["nested","crossed"])
def test_direct_method_of_moments_and_invariances(design):
    rng=np.random.default_rng(89)
    x=rng.random((6,7,4))
    p,q=x.shape[1:]
    result=plan(x,design,31,5,60,1,2)
    effects=[]
    for a,b in combinations(x,2):
        d=a-b
        if design=="crossed":
            e=np.square(d-d.mean(0)-d.mean(1,keepdims=True)+d.mean()).sum()/((p-1)*(q-1))
            effects.append([np.var(d.mean(1),ddof=1)-e/q,np.var(d.mean(0),ddof=1)-e/p,e])
        else:
            w=sum(np.var(y,axis=1,ddof=1).mean() for y in (a,b))
            effects.append([np.var(d.mean(1),ddof=1)-w/q,w])
    assert list(result["raw_components"].values())==pytest.approx(np.mean(effects,axis=0))
    assert min(c["predicted_mse"] for c in result["candidates"])==pytest.approx(result["selected"]["predicted_mse"])
    assert all(c["cost"]<=60 and c["cost"]==c["n"]*(1+2*c["k"]) for c in result["candidates"])
    v=plan(x[::-1,::-1,::-1],design,31,5,60,1,2)
    assert v["components"]==pytest.approx(result["components"])
    assert plan(x,design,10,3,60,0,1)["selected"]["predicted_mse"]==0
    if design=="nested":
        assert plan(rng.permuted(x,axis=2),design,31,5,60,1,2)["components"]==pytest.approx(result["components"])


def test_malformed_inputs_fail_closed():
    x=np.ones((2,3,2))
    for bad in [x[:1],x[:,:,:1],x*2,x*np.nan,np.ma.masked_equal(x,1),x.astype(bool)]:
        with pytest.raises(ValueError):
            plan(bad,"nested",20,4,24,0,1)
    for args in [("crossed",20,4,1,0,1),("mixed",20,4,24,0,1),("nested",True,1,24,0,1),
                 ("nested",20,2,24,-1,1),("nested",20,2,24,0,0)]:
        with pytest.raises(ValueError):
            plan(x,*args)


def test_roundoff_is_not_evidence_for_a_judge_facet():
    scores=np.array([[[(s+j)/9 for j in range(3)] for i in range(8)] for s in range(5)])
    d=plan(scores,"crossed",27,5,24,0,1)
    assert d["status"]=="no_pilot_variation" and not d["clipped"]
    assert d["same_projected_loss_depths"]==[1,2,3,4,5]
    assert d["fixed_without_pilot"]==[dict(n=27,k=1,cost=27),dict(n=24,k=2,cost=48)]
