"""Regression coverage for shared admin API response decoding."""
import re
import shutil
import subprocess
from pathlib import Path

TEMPLATE = Path(__file__).parents[1] / "templates/admin-page.html.j2"


def test_admin_api_response_errors():
    script = re.search(r'<script id="admin-api-response-script">(.*?)</script>',
                       TEMPLATE.read_text(), re.S).group(1)
    harness = r"""
const assert = require('node:assert/strict');
(async () => {
  let next;
  global.fetch = async () => {
    if (next instanceof Error) throw next;
    return next;
  };
  const decode = async (status, body, method='POST') => {
    next = {status, ok:status>=200 && status<300, json:async()=>JSON.parse(body)};
    return axiomResponseJson(await axiomFetch('/api/sources',{method}));
  };
  for (const status of [502,504]) {
    await assert.rejects(decode(status,'<html>private proxy body</html>'),
      e => e.uncertain && e.status===status && /gateway/.test(e.message) && !e.message.includes('private'));
  }
  for (const body of ['', '{bad', 'null', '[]']) {
    await assert.rejects(decode(200,body), e => e.uncertain && !e.message.includes('SyntaxError'));
  }
  await assert.rejects(decode(200,'<html>','GET'), e => !e.uncertain);
  next = new Error('private connection details');
  await assert.rejects(axiomFetch('/api/sources',{method:'POST'}),
    e => e.uncertain && !e.message.includes('private'));
  assert.deepEqual(await decode(404,'{"error":"Publisher HTTP 404"}'), {error:'Publisher HTTP 404'});
  assert.deepEqual(await decode(409,'{"error":"catalog revision changed"}'), {error:'catalog revision changed'});
  assert.deepEqual(await decode(200,'{"revision":1}'), {revision:1});
  await assert.rejects(decode(502,'{"error":"Publisher HTTP 404"}'),
    e => e.uncertain && e.message.includes('Publisher HTTP 404'));
})().catch(e => { console.error(e); process.exitCode=1; });
"""
    result = subprocess.run([shutil.which("node"), "-"], input=script+harness,
                            text=True, capture_output=True, timeout=10)
    assert result.returncode == 0, result.stderr
