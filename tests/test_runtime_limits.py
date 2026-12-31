"""The server can report its CPU and memory limits. No network.

    python3 tests/test_runtime_limits.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import app


def main():
    line = app.runtime_limits()
    assert "cpu_count=" in line, line
    assert "affinity=" in line, line
    assert str(os.cpu_count()) in line, line
    print("OK: runtime limits can be written to the server log.")
    print(line)


if __name__ == "__main__":
    main()
