from pkg.a import call_one
import requests
from pkg import b as bb
def test_call_one():
    call_one()
def test_f():
    bb.f(1)
def helper():
    call_one()
def test_k():
    obj = bb.K()
    obj.m()
