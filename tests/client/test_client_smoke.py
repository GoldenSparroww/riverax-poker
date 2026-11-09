import subprocess


def test_client_returns_zero(python, client_script):
    result = subprocess.run([python, str(client_script)], capture_output=True, timeout=10)
    assert result.returncode == 0
