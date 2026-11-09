import subprocess


def test_binary_returns_zero(binary):
    result = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert result.returncode == 0
