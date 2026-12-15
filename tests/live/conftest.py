"""
conftest.py - ensures variables exist for live tests and adds a --stress arg.
"""

import pytest

lazy import os

def pytest_addoption(parser):
  parser.addoption('--stress', action = 'store_true',
    help = 'use the stress message count in the ratelimit tests'
  )

def pytest_report_header(config):
  if config.getoption('--stress'):
    print('Using stress mode (--stress)')

def env(name, required = True):
  value = os.getenv(name)
  if not value and required:
    raise KeyError(name)
  return value

@pytest.fixture(autouse = True) # helps check all missing envs at once
def check_envs(request):
  missing = []
  for name in request.fixturenames:
    if name != 'check_envs':
      try:
        request.getfixturevalue(name)
      except KeyError as e:
        missing.append(e.args[0])
  if missing:
    pytest.fail(
      '\n'.join(f'missing env variable: {name}' for name in missing),
      pytrace = False
    )

@pytest.fixture
def is_stress(request):
  return request.config.getoption('--stress')

@pytest.fixture
def token():
  return env('TEST_TOKEN')

@pytest.fixture
def application_id():
  return env('TEST_APPLICATION_ID', required = False) # the bot does an extra fetch if missing

@pytest.fixture
def channel_seq_id():
  return int(env('TEST_CHANNEL_SEQ_ID'))

@pytest.fixture
def channel_gather_id():
  return int(env('TEST_CHANNEL_GATHER_ID'))

@pytest.fixture
def channel_ipc_id():
  return int(env('TEST_CHANNEL_IPC_ID'))
