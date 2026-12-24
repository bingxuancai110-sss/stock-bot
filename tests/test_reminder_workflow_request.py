"""Run the workflow's actual reminder command against a local server with synthetic credentials."""
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).parents[1]
SECRET = 'test+&?#%=/$(not-a-command)'
# Same script and HTTP calls, with the waiting between attempts skipped.
FAST_CLOCK = '''
import sys
sys.path.insert(0, 'scripts')
import check_taiex_reminder as client
elapsed = [0]
client.run(clock=lambda: elapsed[0], sleep=lambda n: elapsed.__setitem__(0, elapsed[0] + n))
'''


def workflow_command():
    source = (ROOT / '.github/workflows/taiex-reduction.yml').read_text(encoding='utf-8')
    command = shlex.split(re.search(r'(?m)^        run: (.+)$', source)[1])
    assert command[0] == 'python'
    return [sys.executable, *command[1:]]


def run_workflow(status=202, payload=None, command=None, configured=True):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body):
            self.send_response(code)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):  # GitHub's identity-token endpoint
            assert self.headers['Authorization'] == 'Bearer runner-token'
            requests.append(('token', parse_qs(urlsplit(self.path).query)))
            self.reply(200, {'value': SECRET})

        def do_POST(self):
            requests.append((self.path, self.headers['Authorization']))
            self.reply(status, payload or {})

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    base = f'http://127.0.0.1:{server.server_port}'
    try:
        env = {key: value for key, value in os.environ.items()
               if not key.startswith('ACTIONS_ID_TOKEN') and key.lower() != 'http_proxy'}
        env.update(STOCKBOT_BASE_URL=base, PYTHONIOENCODING='utf-8', PYTHONDONTWRITEBYTECODE='1')
        if configured:
            env.update(ACTIONS_ID_TOKEN_REQUEST_URL=base + '/token?api-version=2',
                       ACTIONS_ID_TOKEN_REQUEST_TOKEN='runner-token')
        result = subprocess.run(command or workflow_command(), env=env, cwd=ROOT,
                                capture_output=True, encoding='utf-8', timeout=20)
        return result, requests
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def test_credential_reaches_post_endpoint_unchanged_and_is_not_logged():
    result, requests = run_workflow(payload={'id': 'one', 'state': 'ok'})
    assert result.returncode == 0, result.stderr
    assert requests == [
        ('token', {'api-version': ['2'],
                   'audience': ['https://stock-bot-6xct.onrender.com/cron/taiex-reduction']}),
        ('/cron/taiex-reduction', 'Bearer ' + SECRET)]
    assert '"state": "ok"' in result.stdout
    assert SECRET not in result.stdout + result.stderr


def test_rejected_credentials_stop_at_the_deadline_and_name_the_status_without_secret_output():
    # A deploy can briefly answer 403, so rejection is retried, but only within the time limit.
    result, requests = run_workflow(403, command=[sys.executable, '-c', FAST_CLOCK])
    assert result.returncode != 0
    assert len([path for path, _ in requests if path != 'token']) == 420 // 15
    assert 'HTTP 403' in result.stdout and 'TimeoutError' in result.stderr
    assert SECRET not in result.stdout + result.stderr


def test_missing_identity_token_does_not_send_a_request():
    result, requests = run_workflow(configured=False)
    assert result.returncode != 0
    assert requests == []
    assert 'ACTIONS_ID_TOKEN_REQUEST_URL' in result.stderr


def test_unexpected_success_status_does_not_claim_job_was_queued():
    result, requests = run_workflow(200, {'id': 'one', 'state': 'ok'})
    assert result.returncode != 0
    assert 'HTTP 200' in result.stderr and '"state"' not in result.stdout
    assert len([path for path, _ in requests if path != 'token']) == 1
