"""Offline Git boundary for release publisher/identity regression tests."""

import os

import pytest


@pytest.fixture
def release_git(tmp_path, monkeypatch):
    fake = tmp_path / "git"
    fake.write_text("""#!/usr/bin/env python3
import os,sys
from pathlib import Path
with open(os.environ['TAYS_GIT_LOG'], 'a') as stream:
    stream.write(' '.join(sys.argv[1:])+'\\n')
if sys.argv[1:] == ['rev-parse','HEAD']:
    print(os.environ.get('TAYS_GIT_HEAD', 'a'*40))
elif sys.argv[1] == 'ls-remote':
    if os.environ.get('TAYS_GIT_MISSING') == '1': sys.exit(2)
    tag=sys.argv[-2]
    if os.environ.get('TAYS_GIT_ANNOTATED') == '1':
        print('b'*40+'\\t'+tag)
        print(os.environ.get('TAYS_GIT_TARGET','a'*40)+'\\t'+tag+'^{}')
    else:
        print(os.environ.get('TAYS_GIT_TARGET','a'*40)+'\\t'+tag)
else:
    sys.exit(3)
""")
    fake.chmod(0o755)
    log = tmp_path / "git-commands"
    monkeypatch.setenv("TAYS_GIT_LOG", str(log))
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return log
