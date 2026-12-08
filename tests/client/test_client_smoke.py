import subprocess


def test_client_help(python, client_script):
    """The window itself is not tested, only that the script starts (also without tkinter)."""
    result = subprocess.run([python, str(client_script), "--help"], capture_output=True, timeout=10)
    assert result.returncode == 0
    assert b"--host" in result.stdout
